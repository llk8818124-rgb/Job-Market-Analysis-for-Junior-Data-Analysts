"""Тестовый веб-интерфейс для просмотра результатов анализа вакансий.

Запуск: python web/app.py (по умолчанию http://127.0.0.1:5000).
Данные читаются из уже сформированных CSV в data/processed.
"""
from __future__ import annotations

import argparse
import math
import re
from functools import lru_cache
from pathlib import Path

import pandas as pd
import plotly.express as px
from flask import (
    Flask, abort, jsonify, render_template, request, send_file, url_for,
)

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "data" / "processed"
VISUALIZATIONS = ROOT / "visualizations"
REPORTS = ROOT / "reports"

EXPERIENCE_ORDER = ["Без опыта", "1–3 года", "3–6 лет", "Более 6 лет", "Не указано"]
TRUE_VALUES = {"true", "1", "yes"}
PER_PAGE = 25

app = Flask(__name__)
app.json.ensure_ascii = False
px.defaults.color_discrete_sequence = [
    "#9c3d2b", "#3f5a4c", "#b98a54", "#5f6f7a", "#7d6b91",
]


@lru_cache(maxsize=32)
def _read_csv_cached(name: str, _mtime_ns: int) -> pd.DataFrame:
    return pd.read_csv(PROCESSED / name, encoding="utf-8-sig")


def load_csv(name: str) -> pd.DataFrame | None:
    path = PROCESSED / name
    if not path.exists():
        return None
    return _read_csv_cached(name, path.stat().st_mtime_ns)


def _require_csv(name: str) -> pd.DataFrame:
    frame = load_csv(name)
    if frame is None:
        abort(
            503,
            description=f"Нет data/processed/{name} — сначала запустите run_pipeline.py.",
        )
    return frame


def _require_clean() -> pd.DataFrame:
    return _require_csv("vacancies_clean.csv")


def _truthy(series: pd.Series) -> pd.Series:
    if series.dtype == bool:
        return series
    return series.astype(str).str.strip().str.lower().isin(TRUE_VALUES)


def _is_true(value) -> bool:
    if pd.isna(value):
        return False
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in TRUE_VALUES


def _text(value) -> str:
    return "" if pd.isna(value) else str(value)


def _share(part: int, total: int):
    return round(100 * part / total, 1) if total else 0


def _int_arg(raw: str | None, default: int) -> int:
    try:
        return int(raw) if raw is not None else default
    except ValueError:
        return default


def _fmt_money(value) -> str:
    if value is None or pd.isna(value):
        return "н/д"
    return f"{float(value):,.0f}".replace(",", " ")


app.jinja_env.filters["money"] = _fmt_money


def _records(frame: pd.DataFrame) -> list[dict]:
    if frame.empty:
        return []
    return frame.to_dict(orient="records")


def _fig_html(fig, first: bool = False) -> str:
    fig.update_layout(
        height=360,
        margin=dict(l=14, r=14, t=50, b=34),
        paper_bgcolor="#faf8f3",
        plot_bgcolor="#f3efe6",
        font=dict(family="Segoe UI, Arial, sans-serif", color="#201e1a", size=12),
        title_font=dict(family="Georgia, serif", size=16, color="#201e1a"),
    )
    fig.update_xaxes(
        rangemode="tozero", gridcolor="#e2dbcd", linecolor="#c4bbaa",
    )
    fig.update_yaxes(
        rangemode="tozero", gridcolor="#e2dbcd", linecolor="#c4bbaa",
    )
    return fig.to_html(
        full_html=False,
        include_plotlyjs="cdn" if first else False,
        config={"responsive": True, "displaylogo": False},
    ).replace("height:100%", "height:360px")


def _filter_vacancies(clean: pd.DataFrame, args) -> tuple[pd.DataFrame, dict]:
    q = (args.get("q") or "").strip()
    experience = (args.get("experience") or "").strip()
    city = (args.get("city") or "").strip()
    remote = args.get("remote") == "1"
    salary_only = args.get("salary") == "1"

    mask = pd.Series(True, index=clean.index)
    if q:
        pattern = re.escape(q)
        text_cols = ["name", "employer", "area", "key_skills", "description_text"]
        search_mask = pd.Series(False, index=clean.index)
        for col in text_cols:
            if col in clean.columns:
                search_mask |= clean[col].fillna("").astype(str).str.contains(
                    pattern, case=False, regex=True, na=False
                )
        mask &= search_mask
    if experience:
        mask &= clean["experience_group"].fillna("").eq(experience)
    if city:
        mask &= clean["area"].fillna("").eq(city)
    if remote and "is_remote" in clean.columns:
        mask &= _truthy(clean["is_remote"])
    if salary_only:
        mask &= pd.to_numeric(clean["salary_mid_rub"], errors="coerce").notna()

    filtered = clean.loc[mask].copy()
    if "published_at" in filtered.columns:
        filtered = filtered.sort_values("published_at", ascending=False)
    params = {
        "q": q,
        "experience": experience,
        "city": city,
        "remote": remote,
        "salary_only": salary_only,
    }
    return filtered, params


def _salary_text(row) -> str:
    low, high = row.salary_from, row.salary_to
    if pd.isna(low) and pd.isna(high):
        return "не указана"
    if pd.notna(low) and pd.notna(high):
        base = f"{_fmt_money(low)} – {_fmt_money(high)}"
    elif pd.notna(low):
        base = f"от {_fmt_money(low)}"
    else:
        base = f"до {_fmt_money(high)}"
    currency = row.salary_currency if pd.notna(row.salary_currency) else ""
    mode = str(row.salary_mode).upper() if pd.notna(row.salary_mode) else ""
    suffix = f" {currency}".rstrip()
    if mode and mode not in ("MONTH", "NAN", "NONE", "<NA>"):
        suffix += f" / {mode.lower()}"
    if _is_true(row.salary_gross):
        suffix += " до вычета"
    if pd.notna(row.salary_mid_rub):
        suffix += f" (≈ {_fmt_money(row.salary_mid_rub)} RUB/мес)"
    return f"{base}{suffix}"


@app.context_processor
def inject_meta():
    updated_at = "нет данных"
    clean = load_csv("vacancies_clean.csv")
    if clean is not None and "collected_at" in clean.columns:
        values = clean["collected_at"].dropna()
        if len(values):
            updated_at = str(values.iloc[0])[:10]
    return {"updated_at": updated_at}


@app.get("/")
def index():
    clean = load_csv("vacancies_clean.csv")
    if clean is None:
        return render_template("index.html", missing=True)

    salary_summary = _require_csv("salary_summary.csv")
    skills = _require_csv("skills_frequency.csv")
    experience = _require_csv("experience_distribution.csv")
    by_exp = _require_csv("salary_by_experience.csv")

    total = len(clean)
    entry = int(_truthy(clean["is_entry_level"]).sum())
    no_exp = int(_truthy(clean["is_no_experience"]).sum())
    remote = _share(int(_truthy(clean["is_remote"]).sum()), total)
    relevant = int(_truthy(clean["is_relevant_by_text"]).sum())
    sal = salary_summary.iloc[0] if len(salary_summary) else None
    salary_count = int(sal["vacancies_with_rub_salary"]) if sal is not None else 0
    salary_share = _share(salary_count, total)
    median_salary = _fmt_money(sal["median_salary_rub"]) if sal is not None else "н/д"

    cards = [
        ("Вакансий в выборке", str(total)),
        ("Начальный уровень", f"{entry} ({_share(entry, total)}%)"),
        ("Без опыта", f"{no_exp} ({_share(no_exp, total)}%)"),
        ("С зарплатой в RUB", f"{salary_count} ({salary_share}%)"),
        ("Медианная зарплата", f"{median_salary} ₽"),
        ("Удалённый формат", f"{remote}%"),
        ("Релевантны по тексту", f"{relevant} ({_share(relevant, total)}%)"),
    ]
    return render_template(
        "index.html",
        missing=False,
        cards=cards,
        top_skills=_records(skills.head(8)),
        experience=_records(experience),
        by_exp=_records(by_exp),
        salary=sal.to_dict() if sal is not None else None,
    )


@app.get("/vacancies")
def vacancies():
    clean = load_csv("vacancies_clean.csv")
    if clean is None:
        return render_template("vacancies.html", missing=True)

    filtered, params = _filter_vacancies(clean, request.args)
    total = len(filtered)
    pages = max(1, math.ceil(total / PER_PAGE))
    page = _int_arg(request.args.get("page"), 1)
    page = min(max(page, 1), pages)
    part = filtered.iloc[(page - 1) * PER_PAGE: page * PER_PAGE]

    rows = []
    for row in part.itertuples(index=False):
        rows.append({
            "name": _text(row.name),
            "url": _text(row.alternate_url),
            "employer": _text(row.employer),
            "area": _text(row.area),
            "experience": _text(row.experience_group),
            "salary": _salary_text(row),
            "schedule": _text(row.schedule),
            "skills": _text(row.key_skills),
            "published": _text(row.published_at)[:10],
            "entry": _is_true(row.is_entry_level),
            "remote": _is_true(row.is_remote),
        })

    base_args = {
        "q": params["q"],
        "experience": params["experience"],
        "city": params["city"],
        "remote": "1" if params["remote"] else "",
        "salary": "1" if params["salary_only"] else "",
    }
    base_args = {k: v for k, v in base_args.items() if v}
    page_links = [
        {
            "num": p,
            "url": url_for("vacancies", page=p, **base_args),
            "current": p == page,
        }
        for p in range(1, pages + 1)
    ]
    experience_options = [
        group for group in EXPERIENCE_ORDER if group in set(clean["experience_group"].dropna())
    ]
    city_options = sorted(c for c in clean["area"].dropna().unique().tolist() if str(c).strip())

    return render_template(
        "vacancies.html",
        missing=False,
        rows=rows,
        total=total,
        page=page,
        pages=pages,
        page_links=page_links,
        params=params,
        experience_options=experience_options,
        city_options=city_options,
        from_row=(page - 1) * PER_PAGE + 1 if total else 0,
        to_row=min(page * PER_PAGE, total),
    )


@app.get("/analytics")
def analytics():
    clean = load_csv("vacancies_clean.csv")
    if clean is None:
        return render_template("analytics.html", missing=True)

    skills = _require_csv("skills_frequency.csv")
    tagged = _require_csv("key_skills_raw.csv")
    experience = _require_csv("experience_distribution.csv")
    by_exp = _require_csv("salary_by_experience.csv")
    cities = _require_csv("top_cities.csv")
    gap = _require_csv("skills_entry_vs_experienced.csv")

    figures = []
    if len(skills):
        top = skills.head(12).sort_values("vacancy_count")
        figures.append(("skills", "Навыки", px.bar(
            top, x="vacancy_count", y="skill", orientation="h",
            title="Навыки по словарю",
            labels={"vacancy_count": "Вакансий", "skill": ""},
        )))
    if len(tagged):
        top_tagged = tagged.head(12).sort_values("vacancy_count")
        figures.append(("key-skills", "key_skills", px.bar(
            top_tagged, x="vacancy_count", y="skill", orientation="h",
            title="Ключевые навыки от работодателей",
            labels={"vacancy_count": "Вакансий", "skill": ""},
        )))
    if len(experience):
        figures.append(("experience", "Опыт", px.bar(
            experience, x="experience", y="vacancy_count",
            title="Требуемый опыт",
            labels={"experience": "", "vacancy_count": "Вакансий"},
        )))
    paid = clean.loc[_truthy(clean["salary_plausible_rub"])]
    if len(paid):
        figures.append(("salary", "Зарплаты", px.histogram(
            paid, x="salary_mid_rub", nbins=20,
            title="Распределение зарплат, RUB",
            labels={"salary_mid_rub": "Оценка зарплаты в месяц"},
        )))
    if len(by_exp):
        figures.append(("salary-experience", "По опыту", px.bar(
            by_exp, x="experience", y="median_salary_rub",
            title="Медианная зарплата по опыту",
            labels={"experience": "", "median_salary_rub": "Медиана, RUB"},
        )))
    if len(gap):
        gap_long = gap.copy()
        gap_long["max_share"] = gap_long[["entry_share", "experienced_share"]].max(axis=1)
        gap_long = gap_long.sort_values("max_share", ascending=False).head(8)
        gap_long = gap_long.melt(
            id_vars="skill",
            value_vars=["entry_share", "experienced_share"],
            var_name="group",
            value_name="share_percent",
        )
        gap_long["group"] = gap_long["group"].map({
            "entry_share": "Начальный уровень",
            "experienced_share": "Опыт от 3 лет",
        })
        figures.append(("gap", "Сравнение", px.bar(
            gap_long, x="share_percent", y="skill", color="group",
            barmode="group", orientation="h",
            title="Навыки: начинающие и опыт от 3 лет",
            labels={"share_percent": "Доля в группе, %", "skill": "", "group": ""},
            category_orders={"skill": gap_long["skill"].drop_duplicates().tolist()[::-1]},
        )))
    if len(cities):
        figures.append(("cities", "Города", px.bar(
            cities.sort_values("vacancy_count"), x="vacancy_count", y="city",
            orientation="h", title="Города",
            labels={"vacancy_count": "Вакансий", "city": ""},
        )))

    charts = [
        {"id": key, "label": label, "html": _fig_html(fig, first=(i == 0))}
        for i, (key, label, fig) in enumerate(figures)
    ]
    return render_template("analytics.html", missing=False, charts=charts)


@app.get("/api/stats")
def api_stats():
    clean = _require_clean()
    experience = _require_csv("experience_distribution.csv")
    skills = _require_csv("skills_frequency.csv")
    tagged = _require_csv("key_skills_raw.csv")
    salary_summary = _require_csv("salary_summary.csv")
    by_exp = _require_csv("salary_by_experience.csv")
    cities = _require_csv("top_cities.csv")
    terms = _require_csv("search_terms.csv")

    total = len(clean)
    return jsonify({
        "generated_from": "data/processed",
        "total_vacancies": total,
        "entry_level": int(_truthy(clean["is_entry_level"]).sum()),
        "no_experience": int(_truthy(clean["is_no_experience"]).sum()),
        "remote_share_percent": _share(
            int(_truthy(clean["is_remote"]).sum()), total
        ),
        "relevant_by_text": int(_truthy(clean["is_relevant_by_text"]).sum()),
        "experience_distribution": _records(experience),
        "skills_frequency": _records(skills),
        "key_skills_raw_top": _records(tagged.head(20)),
        "salary_summary": _records(salary_summary),
        "salary_by_experience": _records(by_exp),
        "top_cities": _records(cities),
        "search_terms": _records(terms),
    })


@app.get("/api/vacancies")
def api_vacancies():
    clean = _require_clean()
    filtered, params = _filter_vacancies(clean, request.args)
    limit = min(max(_int_arg(request.args.get("limit"), 50), 1), 500)
    columns = [
        "id", "name", "employer", "area", "experience_name", "experience_group",
        "salary_from", "salary_to", "salary_currency", "salary_gross",
        "salary_mode", "salary_mid_rub", "schedule", "key_skills",
        "alternate_url", "published_at", "search_term",
        "is_entry_level", "is_remote", "is_relevant_by_text",
    ]
    cols = [c for c in columns if c in filtered.columns]
    part = filtered.head(limit)[cols]
    return jsonify({
        "total": int(len(filtered)),
        "limit": limit,
        "filters": params,
        "items": _records(part),
    })


@app.get("/dashboard")
def dashboard():
    path = VISUALIZATIONS / "dashboard.html"
    if not path.exists():
        abort(404, description="dashboard.html ещё не сформирован.")
    return send_file(path)


@app.get("/report")
def report():
    path = REPORTS / "final_report.md"
    if not path.exists():
        abort(404, description="final_report.md ещё не сформирован.")
    return render_template(
        "report.html",
        content=path.read_text(encoding="utf-8"),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Тестовый сайт с результатами анализа вакансий")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()
    app.run(host=args.host, port=args.port, debug=False)
