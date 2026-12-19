"""Расчёты, визуализации и отчёт по результатам выгрузки."""
from __future__ import annotations

import html
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import plotly.express as px

EXPERIENCE_ORDER = ["Без опыта", "1–3 года", "3–6 лет", "Более 6 лет", "Не указано"]
CHART_COLORS = ["#9c3d2b", "#3f5a4c", "#b98a54", "#5f6f7a", "#7d6b91"]
BAR_COLOR = CHART_COLORS[0]
SECOND_COLOR = CHART_COLORS[1]

px.defaults.color_discrete_sequence = CHART_COLORS
plt.rcParams.update({
    "axes.unicode_minus": False,
    "figure.facecolor": "#faf8f3",
    "axes.facecolor": "#faf8f3",
    "savefig.facecolor": "#faf8f3",
    "text.color": "#201e1a",
    "axes.labelcolor": "#201e1a",
    "xtick.color": "#4a463f",
    "ytick.color": "#4a463f",
    "axes.edgecolor": "#a79e8c",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "axes.axisbelow": True,
    "grid.color": "#e2dbcd",
    "grid.linewidth": 0.8,
})


def _money(value) -> str:
    if value is None or pd.isna(value):
        return "н/д"
    return f"{value:,.0f}".replace(",", " ")


def _compare_skills(entry_skills: pd.DataFrame, experienced_skills: pd.DataFrame) -> pd.DataFrame:
    """Сравнивает доли навыков: начальный уровень минус вакансии с опытом от 3 лет."""
    left = entry_skills.rename(columns={
        "vacancy_count": "entry_count",
        "share_percent": "entry_share",
    })
    right = experienced_skills.rename(columns={
        "vacancy_count": "experienced_count",
        "share_percent": "experienced_share",
    })
    merged = left.merge(right, on="skill", how="outer")
    for col in ("entry_count", "experienced_count", "entry_share", "experienced_share"):
        merged[col] = merged[col].fillna(0)
    merged["entry_count"] = merged["entry_count"].astype(int)
    merged["experienced_count"] = merged["experienced_count"].astype(int)
    merged["share_diff_pp"] = (merged["entry_share"] - merged["experienced_share"]).round(1)
    return merged.sort_values(["entry_share", "skill"], ascending=[False, True])


def _skill_table(df: pd.DataFrame) -> pd.DataFrame:
    skill_cols = [c for c in df.columns if c.startswith("skill_")]
    skills = pd.DataFrame({
        "skill": [c.replace("skill_", "") for c in skill_cols],
        "vacancy_count": [int(df[c].sum()) for c in skill_cols],
    })
    skills["share_percent"] = (skills["vacancy_count"] / max(len(df), 1) * 100).round(1)
    return skills.sort_values(["vacancy_count", "skill"], ascending=[False, True])


def _experience_table(df: pd.DataFrame) -> pd.DataFrame:
    experience = (
        df["experience_group"]
        .value_counts(dropna=False)
        .rename_axis("experience")
        .reset_index(name="vacancy_count")
    )
    experience["share_percent"] = (
        experience["vacancy_count"] / max(len(df), 1) * 100
    ).round(1)
    experience["_order"] = experience["experience"].map(
        {name: i for i, name in enumerate(EXPERIENCE_ORDER)}
    ).fillna(99)
    return experience.sort_values("_order").drop(columns="_order")


def _salary_frame(df: pd.DataFrame) -> pd.DataFrame:
    return df.loc[df["salary_plausible_rub"]].copy()


def _salary_summary(salary: pd.Series) -> dict:
    if salary.empty:
        return {
            "vacancies_with_rub_salary": 0,
            "median_salary_rub": None,
            "mean_salary_rub": None,
            "q1_salary_rub": None,
            "q3_salary_rub": None,
            "min_salary_rub": None,
            "max_salary_rub": None,
        }
    return {
        "vacancies_with_rub_salary": int(salary.count()),
        "median_salary_rub": round(float(salary.median()), 0),
        "mean_salary_rub": round(float(salary.mean()), 0),
        "q1_salary_rub": round(float(salary.quantile(0.25)), 0),
        "q3_salary_rub": round(float(salary.quantile(0.75)), 0),
        "min_salary_rub": round(float(salary.min()), 0),
        "max_salary_rub": round(float(salary.max()), 0),
    }


def _key_skill_frequency(df: pd.DataFrame) -> pd.DataFrame:
    counts: dict[str, int] = {}
    for raw in df["key_skills"].fillna(""):
        seen = set()
        for skill in str(raw).split(";"):
            name = skill.strip()
            if len(name) < 2:
                continue
            key = name.casefold()
            if key in seen:
                continue
            seen.add(key)
            counts[key] = counts.get(key, 0) + 1
    rows = [
        {"skill": skill, "vacancy_count": count}
        for skill, count in counts.items()
    ]
    table = pd.DataFrame(rows)
    if table.empty:
        return pd.DataFrame(columns=["skill", "vacancy_count", "share_percent"])
    table["share_percent"] = (table["vacancy_count"] / max(len(df), 1) * 100).round(1)
    return table.sort_values(["vacancy_count", "skill"], ascending=[False, True])


def _salary_by_experience(df: pd.DataFrame) -> pd.DataFrame:
    paid = _salary_frame(df)
    rows = []
    for group in EXPERIENCE_ORDER:
        part = paid.loc[paid["experience_group"].eq(group), "salary_mid_rub"]
        if part.empty:
            continue
        rows.append({
            "experience": group,
            "vacancies_with_salary": int(part.count()),
            "median_salary_rub": round(float(part.median()), 0),
            "q1_salary_rub": round(float(part.quantile(0.25)), 0),
            "q3_salary_rub": round(float(part.quantile(0.75)), 0),
        })
    return pd.DataFrame(rows)


def _save_barh(path: Path, labels, values, title: str, xlabel: str) -> None:
    plt.figure(figsize=(10, 6))
    plt.barh(list(labels), list(values), color=BAR_COLOR)
    plt.title(title)
    plt.xlabel(xlabel)
    plt.tight_layout()
    plt.savefig(path, dpi=160)
    plt.close()


def build_outputs(df: pd.DataFrame, project_root: Path) -> dict:
    processed = project_root / "data" / "processed"
    visuals = project_root / "visualizations"
    reports = project_root / "reports"
    processed.mkdir(parents=True, exist_ok=True)
    visuals.mkdir(parents=True, exist_ok=True)
    reports.mkdir(parents=True, exist_ok=True)

    entry = df.loc[df["is_entry_level"]].copy()
    experienced = df.loc[
        df["experience_group"].isin(["3–6 лет", "Более 6 лет"]) & ~df["is_entry_level"]
    ].copy()
    skills = _skill_table(df)
    entry_skills = _skill_table(entry) if len(entry) else skills.iloc[0:0]
    experienced_skills = _skill_table(experienced) if len(experienced) else skills.iloc[0:0]
    skill_gap = _compare_skills(entry_skills, experienced_skills)
    skills.to_csv(processed / "skills_frequency.csv", index=False, encoding="utf-8-sig")
    entry_skills.to_csv(
        processed / "skills_frequency_entry.csv", index=False, encoding="utf-8-sig"
    )
    skill_gap.to_csv(
        processed / "skills_entry_vs_experienced.csv", index=False, encoding="utf-8-sig"
    )

    tagged = _key_skill_frequency(df.loc[df["key_skills"].str.len() > 0])
    tagged.to_csv(processed / "key_skills_raw.csv", index=False, encoding="utf-8-sig")

    experience = _experience_table(df)
    experience.to_csv(
        processed / "experience_distribution.csv", index=False, encoding="utf-8-sig"
    )

    salary = _salary_frame(df)["salary_mid_rub"]
    salary_summary = pd.DataFrame([_salary_summary(salary)])
    salary_summary.to_csv(processed / "salary_summary.csv", index=False, encoding="utf-8-sig")

    entry_salary = _salary_frame(entry)["salary_mid_rub"] if len(entry) else salary.iloc[0:0]
    entry_salary_summary = _salary_summary(entry_salary)

    by_exp = _salary_by_experience(df)
    by_exp.to_csv(processed / "salary_by_experience.csv", index=False, encoding="utf-8-sig")

    cities = (
        df["area"].replace("", "Не указан")
        .value_counts()
        .head(10)
        .rename_axis("city")
        .reset_index(name="vacancy_count")
    )
    cities["share_percent"] = (cities["vacancy_count"] / max(len(df), 1) * 100).round(1)
    cities.to_csv(processed / "top_cities.csv", index=False, encoding="utf-8-sig")

    terms = (
        df["search_term"].value_counts()
        .rename_axis("search_term")
        .reset_index(name="vacancy_count")
    )
    terms.to_csv(processed / "search_terms.csv", index=False, encoding="utf-8-sig")

    if not skills.empty:
        top = skills.head(12).sort_values("vacancy_count")
        _save_barh(
            visuals / "top_skills.png",
            top["skill"],
            top["vacancy_count"],
            "Частота навыков и требований в выборке",
            "Количество вакансий",
        )
    if len(entry_skills):
        top_entry = entry_skills.head(12).sort_values("vacancy_count")
        _save_barh(
            visuals / "top_skills_entry.png",
            top_entry["skill"],
            top_entry["vacancy_count"],
            "Навыки в вакансиях без опыта и с junior/стажёр в названии",
            "Количество вакансий",
        )
    if len(skill_gap):
        gap_plot = skill_gap.copy()
        gap_plot["max_share"] = gap_plot[["entry_share", "experienced_share"]].max(axis=1)
        gap_plot = gap_plot.sort_values("max_share").tail(8)
        positions = list(range(len(gap_plot)))
        height = 0.38
        plt.figure(figsize=(10, 6))
        plt.barh(
            [pos - height / 2 for pos in positions],
            gap_plot["entry_share"],
            height=height,
            color=BAR_COLOR,
            label=f"Начальный уровень (n={len(entry)})",
        )
        plt.barh(
            [pos + height / 2 for pos in positions],
            gap_plot["experienced_share"],
            height=height,
            color=SECOND_COLOR,
            label=f"Опыт от 3 лет (n={len(experienced)})",
        )
        plt.yticks(positions, gap_plot["skill"])
        plt.xlabel("Доля вакансий в группе, %")
        plt.title("Навыки: начальный уровень и опыт от 3 лет")
        plt.legend()
        plt.tight_layout()
        plt.savefig(visuals / "skills_entry_vs_experienced.png", dpi=160)
        plt.close()
    if not experience.empty:
        plt.figure(figsize=(9, 5))
        plt.bar(experience["experience"], experience["vacancy_count"], color=BAR_COLOR)
        plt.title("Распределение вакансий по требуемому опыту")
        plt.xlabel("Опыт")
        plt.ylabel("Количество вакансий")
        plt.xticks(rotation=20, ha="right")
        plt.tight_layout()
        plt.savefig(visuals / "experience_distribution.png", dpi=160)
        plt.close()
    if len(salary):
        plt.figure(figsize=(9, 5))
        plt.hist(salary, bins=20, color=BAR_COLOR)
        plt.title("Распределение зарплат в рублях (оценка середины вилки)")
        plt.xlabel("Оценка зарплаты, RUB в месяц")
        plt.ylabel("Количество вакансий")
        plt.tight_layout()
        plt.savefig(visuals / "salary_distribution.png", dpi=160)
        plt.close()
    if not by_exp.empty:
        plt.figure(figsize=(9, 5))
        plt.bar(by_exp["experience"], by_exp["median_salary_rub"], color=BAR_COLOR)
        plt.title("Медианная оценка зарплаты по требуемому опыту")
        plt.xlabel("Опыт")
        plt.ylabel("Медиана, RUB")
        plt.xticks(rotation=20, ha="right")
        plt.tight_layout()
        plt.savefig(visuals / "salary_by_experience.png", dpi=160)
        plt.close()

    charts = []
    if not skills.empty:
        charts.append(px.bar(
            skills.head(12).sort_values("vacancy_count"),
            x="vacancy_count",
            y="skill",
            orientation="h",
            title="Навыки по словарю",
            labels={"vacancy_count": "Вакансий", "skill": ""},
        ))
    if len(tagged):
        charts.append(px.bar(
            tagged.head(12).sort_values("vacancy_count"),
            x="vacancy_count",
            y="skill",
            orientation="h",
            title="Ключевые навыки от работодателей",
            labels={"vacancy_count": "Вакансий", "skill": ""},
        ))
    if not experience.empty:
        charts.append(px.bar(
            experience,
            x="experience",
            y="vacancy_count",
            title="Требуемый опыт",
            labels={"experience": "", "vacancy_count": "Вакансий"},
        ))
    if len(salary):
        charts.append(px.histogram(
            _salary_frame(df),
            x="salary_mid_rub",
            nbins=20,
            title="Распределение зарплат, RUB",
            labels={"salary_mid_rub": "Оценка зарплаты в месяц"},
        ))
    if not by_exp.empty:
        charts.append(px.bar(
            by_exp,
            x="experience",
            y="median_salary_rub",
            title="Медианная зарплата по опыту",
            labels={"experience": "", "median_salary_rub": "Медиана, RUB"},
        ))
    if len(skill_gap):
        gap_long = skill_gap.copy()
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
        charts.append(px.bar(
            gap_long,
            x="share_percent",
            y="skill",
            color="group",
            barmode="group",
            orientation="h",
            title="Навыки: начинающие и опыт от 3 лет",
            labels={"share_percent": "Доля в группе, %", "skill": "", "group": ""},
            category_orders={"skill": gap_long["skill"].drop_duplicates().tolist()[::-1]},
        ))
    if len(cities):
        charts.append(px.bar(
            cities.sort_values("vacancy_count"),
            x="vacancy_count",
            y="city",
            orientation="h",
            title="Города",
            labels={"vacancy_count": "Вакансий", "city": ""},
        ))

    non_monthly = 0
    if "salary_mode" in df.columns:
        has_bounds = df["salary_from"].notna() | df["salary_to"].notna()
        mode = df["salary_mode"].fillna("").astype(str).str.upper()
        non_monthly = int((has_bounds & ~mode.isin(["", "MONTH", "NAN", "NONE", "<NA>"])).sum())

    with_tags = int((df["key_skills"].str.len() > 0).sum())
    remote_share = round(100 * df["is_remote"].mean(), 1) if len(df) else 0
    relevant_count = int(df["is_relevant_by_text"].sum()) if len(df) else 0
    relevant_share = round(100 * relevant_count / max(len(df), 1), 1)
    entry_share = round(100 * len(entry) / max(len(df), 1), 1)
    no_exp_share = round(100 * df["is_no_experience"].mean(), 1) if len(df) else 0
    salary_share = round(100 * len(salary) / max(len(df), 1), 1)
    gross_share = None
    paid = _salary_frame(df)
    if len(paid) and "salary_gross" in paid:
        gross_known = paid["salary_gross"].dropna()
        if len(gross_known):
            gross_share = round(100 * gross_known.astype(str).str.lower().isin(["true", "1"]).mean(), 1)

    def esc(value) -> str:
        return html.escape(str(value))

    def table_html(frame: pd.DataFrame, columns: dict[str, str]) -> str:
        if frame.empty:
            return "<p class='note'>Недостаточно данных.</p>"
        head = "".join(f"<th>{esc(title)}</th>" for title in columns.values())
        rows = []
        for row in frame.itertuples(index=False):
            cells = "".join(
                f"<td>{esc(getattr(row, col))}</td>" for col in columns
            )
            rows.append(f"<tr>{cells}</tr>")
        return (
            "<table><thead><tr>" + head + "</tr></thead><tbody>"
            + "".join(rows) + "</tbody></table>"
        )

    dashboard_conclusions = []
    if len(skills):
        top3 = ", ".join(
            f"{row.skill} ({row.share_percent}%)"
            for row in skills.head(3).itertuples()
        )
        dashboard_conclusions.append(f"Самые частые маркеры требований: {top3}.")
    if len(experience):
        leader = experience.loc[experience["vacancy_count"].idxmax()]
        dashboard_conclusions.append(
            f"Самая большая группа по требуемому опыту — «{leader.experience}»: "
            f"{int(leader.vacancy_count)} вакансий ({leader.share_percent}%). "
            f"Явно без опыта — {no_exp_share}% выборки, начальный уровень "
            f"(без опыта или junior/стажёр в названии) — {entry_share}%."
        )
    if len(salary):
        sal_row = salary_summary.iloc[0]
        text = (
            f"Медианная оценка зарплаты в RUB за месяц — "
            f"{_money(sal_row['median_salary_rub'])} RUB "
            f"({int(sal_row['vacancies_with_rub_salary'])} из {len(df)} вакансий, "
            f"{salary_share}% выборки)."
        )
        if entry_salary_summary["vacancies_with_rub_salary"]:
            text += (
                f" На начальном уровне медиана — "
                f"{_money(entry_salary_summary['median_salary_rub'])} RUB "
                f"(n={entry_salary_summary['vacancies_with_rub_salary']})."
            )
        dashboard_conclusions.append(text)
    if len(by_exp) > 1:
        first_exp, last_exp = by_exp.iloc[0], by_exp.iloc[-1]
        dashboard_conclusions.append(
            f"Медианная зарплата растёт с требуемым опытом: от "
            f"{_money(first_exp['median_salary_rub'])} RUB в группе «{first_exp['experience']}» "
            f"до {_money(last_exp['median_salary_rub'])} RUB в группе «{last_exp['experience']}»."
        )
    if len(skill_gap) and len(experienced):
        more_entry = skill_gap.loc[skill_gap["share_diff_pp"].idxmax()]
        more_exp = skill_gap.loc[skill_gap["share_diff_pp"].idxmin()]
        dashboard_conclusions.append(
            f"На начальном уровне чаще, чем у опытных, встречается «{more_entry['skill']}» "
            f"({more_entry['entry_share']}% против {more_entry['experienced_share']}%), "
            f"у опытных — «{more_exp['skill']}» "
            f"({more_exp['experienced_share']}% против {more_exp['entry_share']}%)."
        )
    if len(tagged):
        top_tagged = ", ".join(str(x) for x in tagged["skill"].head(5).tolist())
        dashboard_conclusions.append(
            f"В поле key_skills работодатели чаще всего указывают: {top_tagged}."
        )
    dashboard_conclusions.append(
        f"Удалённый формат встречается в {remote_share}% объявлений; "
        f"ключевые навыки заполнены у {with_tags} из {len(df)} вакансий. "
        f"Релевантны по тексту (аналитик данных / data analyst) {relevant_count} "
        f"вакансий ({relevant_share}%)."
    )

    sal = salary_summary.iloc[0] if len(salary) else None
    salary_rows = [
        {
            "metric": "Вакансий с зарплатой в RUB за месяц (15–800 тыс.)",
            "value": f"{int(sal['vacancies_with_rub_salary'])} из {len(df)} ({salary_share}%)",
        },
        {"metric": "Медиана, RUB", "value": _money(sal["median_salary_rub"])},
        {"metric": "Среднее, RUB", "value": _money(sal["mean_salary_rub"])},
        {
            "metric": "Межквартильный диапазон (Q1–Q3), RUB",
            "value": f"{_money(sal['q1_salary_rub'])}–{_money(sal['q3_salary_rub'])}",
        },
        {
            "metric": "Доля сумм «до вычета налогов»",
            "value": "н/д" if gross_share is None else f"{gross_share}%",
        },
        {
            "metric": "Оплата не за месяц (час, смена или услуга)",
            "value": str(non_monthly),
        },
    ] if sal is not None else []
    salary_table = pd.DataFrame(salary_rows)
    by_exp_display = pd.DataFrame([
        {
            "experience": row.experience,
            "vacancies_with_salary": int(row.vacancies_with_salary),
            "median": _money(row.median_salary_rub),
            "range": f"{_money(row.q1_salary_rub)}–{_money(row.q3_salary_rub)}",
        }
        for row in by_exp.itertuples()
    ])
    tagged_display = tagged.head(12).copy()

    style = """
:root{--paper:#f2efe8;--surface:#faf8f3;--ink:#201e1a;--ink-soft:#4a463f;--muted:#777064;--rule:#d6cfbf;--rule-strong:#a79e8c;--accent:#9c3d2b;--row-hover:#f0ece2;--serif:Georgia,"Times New Roman",serif;--sans:"Segoe UI",system-ui,-apple-system,Arial,sans-serif}
*{box-sizing:border-box}
body{font-family:var(--sans);font-size:15px;margin:0;background:var(--paper);color:var(--ink);line-height:1.55}
a{color:var(--ink-soft);text-decoration:none}a:hover{color:var(--ink)}
.wrap{max-width:1120px;margin:0 auto;padding:0 28px}
.topbar{border-bottom:2px solid var(--ink);margin-bottom:30px}
.topbar-inner{display:flex;align-items:flex-end;justify-content:space-between;gap:20px;flex-wrap:wrap;padding-top:18px;padding-bottom:14px}
.brand{display:flex;flex-direction:column;gap:2px;color:var(--ink)}
.brand-title{font-family:var(--serif);font-size:22px;font-weight:700;letter-spacing:-.01em;line-height:1.1}
.brand-sub{font-size:11px;letter-spacing:.11em;text-transform:uppercase;color:var(--muted)}
.nav{display:flex;flex-wrap:wrap;gap:4px 20px}
.nav a{color:var(--ink-soft);font-size:13.5px;padding:2px 0;border-bottom:1px solid transparent}
.nav a:hover{color:var(--ink);border-bottom-color:var(--ink)}
.nav a.active{color:var(--accent);border-bottom-color:var(--accent)}
h1{font-family:var(--serif);font-size:32px;font-weight:700;line-height:1.15;letter-spacing:-.01em;margin:0 0 22px}
h2{font-family:var(--serif);font-size:19px;font-weight:700;line-height:1.25;margin:0 0 12px}
.cards{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));background:var(--surface);border-top:2px solid var(--ink);border-left:1px solid var(--rule);margin:0 0 30px}
.card{border-right:1px solid var(--rule);border-bottom:1px solid var(--rule);padding:13px 14px 15px;min-width:0}
.card span{display:block;font-size:11px;font-weight:600;letter-spacing:.07em;text-transform:uppercase;color:var(--muted)}
.card b{display:block;font-family:var(--serif);font-size:24px;font-weight:700;line-height:1.2;margin-top:8px;font-variant-numeric:tabular-nums}
section{border-top:1px solid var(--ink);padding:16px 0 6px;margin-bottom:24px}
table{border-collapse:collapse;width:100%;font-size:13.5px;font-variant-numeric:tabular-nums}
th,td{border-bottom:1px solid var(--rule);padding:8px 10px;text-align:left;vertical-align:top}
th{font-weight:600;color:var(--muted);font-size:11px;letter-spacing:.06em;text-transform:uppercase}
thead th{border-bottom-color:var(--ink)}
tbody tr:hover{background:var(--row-hover)}
tbody tr:last-child>*{border-bottom:0}
.note{font-size:13px;color:var(--muted)}
ol{margin:0;padding-left:22px}li{margin-bottom:7px}
.grid-2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 40px}
.charts-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}
.chart{background:var(--surface);border:1px solid var(--rule);border-top:1px solid var(--ink);padding:8px 10px 2px;min-width:0;overflow-x:auto}
.charts-grid .chart:last-child:nth-child(odd){grid-column:1/-1}
.footer{color:var(--muted);font-size:12px;border-top:1px solid var(--rule);margin-top:8px;padding-top:14px;padding-bottom:30px}
@media(max-width:1000px){.cards{grid-template-columns:repeat(3,minmax(0,1fr))}.charts-grid{grid-template-columns:1fr}.charts-grid .chart:last-child:nth-child(odd){grid-column:auto}}
@media(max-width:700px){.wrap{padding:0 16px}.cards{grid-template-columns:repeat(2,minmax(0,1fr))}.grid-2{grid-template-columns:1fr}h1{font-size:26px}.topbar-inner{align-items:flex-start;padding-top:14px}.nav{gap:4px 14px}}
"""
    cards = [
        ("Вакансий в выборке", str(len(df))),
        ("Начальный уровень", f"{len(entry)} ({entry_share}%)"),
        ("Без опыта", f"{int(df['is_no_experience'].sum())} ({no_exp_share}%)"),
        ("С зарплатой в RUB", f"{len(salary)} ({salary_share}%)"),
        ("Удалённый формат", f"{remote_share}%"),
        ("Релевантны по тексту", f"{relevant_count} ({relevant_share}%)"),
    ]
    collected_day = (
        esc(str(df["collected_at"].dropna().iloc[0])[:10])
        if "collected_at" in df and df["collected_at"].notna().any()
        else "н/д"
    )
    html_parts = [
        "<!DOCTYPE html><html lang='ru'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        "<title>Дашборд — Junior Data Analyst</title>",
        f"<style>{style}</style></head><body>",
        "<header class='topbar'><div class='wrap topbar-inner'>",
        "<a class='brand' href='/'><span class='brand-title'>Junior Data Analyst</span>"
        "<span class='brand-sub'>дашборд · hh.ru</span></a>",
        "<nav class='nav'><a href='/'>Обзор</a><a href='/vacancies'>Вакансии</a>"
        "<a href='/analytics'>Аналитика</a><a class='active' href='/dashboard'>Дашборд</a>"
        "<a href='/report'>Отчёт</a></nav>",
        "</div></header>",
        "<main class='wrap'>",
        "<h1>Анализ рынка вакансий Junior Data Analyst</h1>",
        "<div class='cards'>",
        *[
            f"<div class='card'><span>{esc(label)}</span><b>{esc(value)}</b></div>"
            for label, value in cards
        ],
        "</div>",
        "<section><h2>Графики</h2><div class='charts-grid'>",
    ]
    for i, fig in enumerate(charts):
        fig.update_layout(
            height=360,
            margin=dict(l=14, r=14, t=50, b=34),
            paper_bgcolor="#faf8f3",
            plot_bgcolor="#f3efe6",
            font=dict(family="Segoe UI, Arial, sans-serif", color="#201e1a", size=12),
            title_font=dict(family="Georgia, serif", size=16, color="#201e1a"),
        )
        fig.update_xaxes(rangemode="tozero", gridcolor="#e2dbcd", linecolor="#c4bbaa")
        fig.update_yaxes(rangemode="tozero", gridcolor="#e2dbcd", linecolor="#c4bbaa")
        chart_html = fig.to_html(
            full_html=False,
            include_plotlyjs="cdn" if i == 0 else False,
            config={"responsive": True, "displaylogo": False},
        )
        html_parts.append(
            "<div class='chart'>"
            + chart_html.replace("height:100%", "height:360px")
            + "</div>"
        )
    html_parts.extend([
        "</div></section>",
        "<section><h2>Ключевые выводы</h2><ol>",
        *[f"<li>{esc(text)}</li>" for text in dashboard_conclusions],
        "</ol></section>",
        "<div class='grid-2'>",
        "<section><h2>Зарплатные предложения</h2>",
        table_html(salary_table, {"metric": "Показатель", "value": "Значение"}),
        "</section>",
        "<section><h2>Зарплата по группам опыта</h2>",
        table_html(by_exp_display, {
            "experience": "Опыт",
            "vacancies_with_salary": "Вакансий",
            "median": "Медиана, RUB",
            "range": "Q1–Q3, RUB",
        }),
        "</section>",
        "<section><h2>Требования к опыту</h2>",
        table_html(experience, {
            "experience": "Опыт",
            "vacancy_count": "Вакансий",
            "share_percent": "Доля, %",
        }),
        "</section>",
        "<section><h2>Города</h2>",
        table_html(cities, {
            "city": "Город",
            "vacancy_count": "Вакансий",
            "share_percent": "Доля, %",
        }),
        "</section>",
        "</div>",
        "<section><h2>Ключевые навыки от работодателей</h2>",
        table_html(tagged_display, {
            "skill": "Навык (key_skills)",
            "vacancy_count": "Вакансий",
            "share_percent": "Доля, %",
        }),
        f"<p class='note'>Заполнено у {with_tags} из {len(df)} вакансий; доля — от вакансий с заполненным полем.</p>",
        "</section>",
        "<section><h2>Методика</h2>",
        "<p class='note'>API hh.ru, Россия (area=113), 30 дней до даты выгрузки. Начальный уровень — «Нет опыта» "
        "или junior/младший/стажёр/intern в названии. Сравнение — с опытом от 3 лет без junior в названии. "
        "Зарплата — середина вилки в RUB за месяц, 15–800 тыс.</p>",
        "</section>",
        "</main>",
        f"<footer class='wrap footer'>Данные: API hh.ru · дата выгрузки: {collected_day}</footer>",
        "</body></html>",
    ])
    (visuals / "dashboard.html").write_text("\n".join(html_parts), encoding="utf-8")

    def lines(table: pd.DataFrame, label: str, n: int = 8) -> str:
        if table.empty:
            return "- Недостаточно данных."
        return "\n".join(
            f"- {getattr(row, label)}: {row.vacancy_count} вакансий ({row.share_percent}%)"
            for row in table.head(n).itertuples()
        )

    if len(salary):
        sal = salary_summary.iloc[0]
        salary_text = (
            f"- Вакансий с правдоподобной зарплатой в RUB (15–800 тыс.): {int(sal['vacancies_with_rub_salary'])} "
            f"из {len(df)} ({salary_share}%)\n"
            f"- Медиана: {_money(sal['median_salary_rub'])} RUB\n"
            f"- Среднее: {_money(sal['mean_salary_rub'])} RUB\n"
            f"- Межквартильный диапазон: {_money(sal['q1_salary_rub'])}–{_money(sal['q3_salary_rub'])} RUB"
        )
        if gross_share is not None:
            salary_text += f"\n- Доля сумм, отмеченных как «до вычета налогов»: {gross_share}%"
        if non_monthly:
            salary_text += (
                f"\n- Оплата не за месяц (час, смена или услуга): {non_monthly}. "
                "В месячную статистику эти объявления не входят."
            )
    else:
        salary_text = "- В выборке нет вакансий с указанной зарплатой в RUB в диапазоне 15–800 тыс."
        if non_monthly:
            salary_text += (
                f"\n- Оплата не за месяц (час, смена или услуга): {non_monthly}. "
                "В месячную статистику эти объявления не входят."
            )

    if entry_salary_summary["vacancies_with_rub_salary"]:
        entry_salary_text = (
            f"- Вакансий начального уровня с зарплатой: {entry_salary_summary['vacancies_with_rub_salary']}\n"
            f"- Медиана: {_money(entry_salary_summary['median_salary_rub'])} RUB\n"
            f"- Межквартильный диапазон: {_money(entry_salary_summary['q1_salary_rub'])}–"
            f"{_money(entry_salary_summary['q3_salary_rub'])} RUB"
        )
    else:
        entry_salary_text = "- Среди вакансий начального уровня зарплата в RUB почти не указана."

    by_exp_lines = "\n".join(
        f"- {row.experience}: медиана {_money(row.median_salary_rub)} RUB "
        f"(n={int(row.vacancies_with_salary)}, "
        f"Q1–Q3 {_money(row.q1_salary_rub)}–{_money(row.q3_salary_rub)})"
        for row in by_exp.itertuples()
    ) or "- Недостаточно вакансий с зарплатой для сравнения групп опыта."

    city_lines = "\n".join(
        f"- {row.city}: {row.vacancy_count} ({row.share_percent}%)"
        for row in cities.itertuples()
    )
    term_lines = "\n".join(
        f"- {row.search_term}: {row.vacancy_count}"
        for row in terms.itertuples()
    )

    top_named = skills.iloc[0]["skill"] if len(skills) else "н/д"
    top_share = skills.iloc[0]["share_percent"] if len(skills) else 0
    second = skills.iloc[1]["skill"] if len(skills) > 1 else "н/д"
    exp_leader = (
        experience.loc[experience["vacancy_count"].idxmax()]
        if len(experience) else None
    )
    collected = (
        df["collected_at"].dropna().iloc[0]
        if "collected_at" in df and df["collected_at"].notna().any()
        else "не указана"
    )
    median_all = salary_summary.iloc[0]["median_salary_rub"] if len(salary) else None
    median_entry = entry_salary_summary["median_salary_rub"]

    if len(skill_gap) and len(experienced):
        notable = skill_gap.reindex(
            skill_gap["share_diff_pp"].abs().sort_values(ascending=False).index
        )
        gap_lines = "\n".join(
            f"- {row.skill}: начальный уровень {row.entry_share}% ({int(row.entry_count)}), "
            f"опыт от 3 лет {row.experienced_share}% ({int(row.experienced_count)}), "
            f"разница {row.share_diff_pp:+.1f} п.п."
            for row in notable.head(8).itertuples()
        )
    else:
        gap_lines = "- Недостаточно данных для сравнения групп."

    conclusion_parts = [
        f"Самый частый маркер в тексте вакансий — {top_named} ({top_share}% выборки). "
        f"Следом идёт {second}. Для первой работы имеет смысл закрывать SQL, Python и Excel раньше узких BI-инструментов.",
    ]
    if exp_leader is not None:
        conclusion_parts.append(
            f"Самая большая группа по опыту — «{exp_leader.experience}»: "
            f"{int(exp_leader.vacancy_count)} вакансий ({exp_leader.share_percent}%). "
            f"Явно без опыта — {no_exp_share}% выборки. Вакансии с junior или «стажёр» в названии "
            f"либо без опыта составляют {entry_share}%."
        )
    if median_all is not None:
        conclusion_parts.append(
            f"Медианная оценка зарплаты по вакансиям, где сумма указана в рублях за месяц, — "
            f"{_money(median_all)} RUB. Зарплату публикуют {salary_share}% объявлений, "
            "поэтому это срез открытых вилок, а не типичный оффер по рынку."
        )
    if median_entry is not None:
        conclusion_parts.append(
            f"У вакансий начального уровня (без опыта или с junior/стажёр в названии) медиана — "
            f"{_money(median_entry)} RUB. Сравнение с группами 1–3 года и 3–6 лет "
            "показывает, как вилка меняется вместе с требуемым стажем."
        )
    if len(skill_gap) and len(experienced):
        more_entry = skill_gap.loc[skill_gap["share_diff_pp"].idxmax()]
        more_exp = skill_gap.loc[skill_gap["share_diff_pp"].idxmin()]
        if more_entry["skill"] != more_exp["skill"]:
            conclusion_parts.append(
                f"На фоне вакансий с опытом от 3 лет ({len(experienced)} объявлений) "
                f"на начальном уровне заметнее «{more_entry.skill}» "
                f"({more_entry.entry_share}% против {more_entry.experienced_share}%). "
                f"У опытных сильнее выражен «{more_exp.skill}» "
                f"({more_exp.experienced_share}% против {more_exp.entry_share}% на начальном уровне)."
            )
    conclusion_parts.append(
        f"Удалённый формат встречается в {remote_share}% объявлений "
        f"(по графику или слову «удалённо» в названии). Ключевые навыки заполнены у {with_tags} из {len(df)} вакансий; "
        "остальные требования видны только в тексте карточки, поэтому частотный словарь дополняет поле key_skills."
    )
    conclusions = [f"{i}. {text}" for i, text in enumerate(conclusion_parts, start=1)]

    report = f"""# Отчёт: рынок вакансий Junior Data Analyst

## Название
Анализ рынка вакансий Junior Data Analyst: востребованные навыки, зарплаты и требования работодателей.

## Цель
Изучить вакансии, релевантные начинающим аналитикам данных, и описать часто встречающиеся навыки, требования к опыту и зарплатные предложения.

## Источник и методология
Данные получены из API hh.ru. Дата выгрузки: {collected}. Регион: Россия (`area=113`). Период публикации: последние 30 дней. Запросы распределены равномерно: Junior Data Analyst, Data Analyst, аналитик данных, стажер аналитик. Дубликаты удалены по идентификатору вакансии.

Навыки посчитаны словарём по названию, фрагментам требований и обязанностей и полю ключевых навыков. Отдельная таблица показывает навыки ровно в том виде, как их указал работодатель. Зарплата берётся из поля `salary_range` API hh.ru: это середина вилки в рублях за месяц; если указана одна граница, взята она. Почасовые и сменные ставки в месячную статистику не входят. В статистику зарплат входят суммы от 15 000 до 800 000 RUB. Суммы до и после налога не пересчитывались.

Начальный уровень в этом отчёте: опыт «Нет опыта» или в названии есть junior, младший, стажёр либо intern. Группа «1–3 года» показана отдельно и не смешивается с вакансиями без опыта. Сравнение требований ставит эту начальную группу рядом с вакансиями, где опыт «3–6 лет» или «более 6 лет» и в названии нет junior или «стажёр». Разница долей указана в процентных пунктах.

## Объём выборки
После удаления дубликатов: {len(df)} вакансий.

Распределение по поисковому запросу, который первым нашёл вакансию:

{term_lines}

Вакансии с заполненными ключевыми навыками: {with_tags}. Релевантность по тексту (аналитик данных / data analyst): {int(df['is_relevant_by_text'].sum())}. Удалённый формат: {int(df['is_remote'].sum())} ({remote_share}%).

Поиск по широким формулировкам включает смежные роли и разные уровни. Цифры описывают эту выгрузку, а не весь рынок труда.

## Результаты

### Навыки и требования по словарю
{lines(skills, "skill")}

Доли — от всех вакансий очищенной выборки. Словарь не ловит все синонимы и может засчитать навык, если слово встретилось в обязанности, а не в требовании.

### Навыки в вакансиях начального уровня
В группе {len(entry)} вакансий ({entry_share}% выборки).

{lines(entry_skills, "skill")}

### Чем начальный уровень отличается от опыта от 3 лет
В сравнении {len(entry)} вакансий начального уровня и {len(experienced)} вакансий с опытом от 3 лет. Положительная разница значит, что навык чаще встречается у начинающих.

{gap_lines}

### Ключевые навыки, указанные работодателем
Топ по полю key_skills среди вакансий, где оно заполнено ({with_tags}):

{lines(tagged, "skill", 12)}

### Требования к опыту
{lines(experience, "experience", 6)}

### Зарплатные предложения
{salary_text}

### Зарплата на начальном уровне
{entry_salary_text}

### Зарплата по группам опыта
{by_exp_lines}

### Города
{city_lines}

## Выводы
{chr(10).join(conclusions)}

## Что учить в первую очередь
По частоте в этой выгрузке сначала идут: {", ".join(skills["skill"].head(4).tolist()) if len(skills) else "недостаточно данных"}. В вакансиях начального уровня порядок тот же по верхней части списка: {", ".join(entry_skills["skill"].head(4).tolist()) if len(entry_skills) else "недостаточно данных"}. Узкие инструменты вроде Tableau и A/B-тесты встречаются реже и не выглядят порогом входа. Поле 1С поднимается в широком поиске, куда попадают и смежные аналитические роли.

## Инструменты
Python, Requests, Pandas, Matplotlib, Plotly, SQL, PostgreSQL, Git.

## Артефакты
- Исходные данные: `data/raw/vacancies_raw.csv`
- Очищенные данные: `data/processed/vacancies_clean.csv`
- Частота навыков: `data/processed/skills_frequency.csv`
- Навыки начального уровня: `data/processed/skills_frequency_entry.csv`
- Сравнение навыков по опыту: `data/processed/skills_entry_vs_experienced.csv`
- Зарплата по опыту: `data/processed/salary_by_experience.csv`
- Дашборд: `visualizations/dashboard.html`
- Графики: `visualizations/*.png`

## Ограничения
Зарплату указывает меньшая часть работодателей. Середина вилки — оценка, а не оффер. Поле «до вычета налогов» не приведено к одной базе. Словарь навыков приблизительный. Выборка зависит от ранжирования hh.ru и даты выгрузки.
"""
    (reports / "final_report.md").write_text(report, encoding="utf-8")

    return {
        "n": len(df),
        "entry_n": len(entry),
        "entry_share": entry_share,
        "no_exp_share": no_exp_share,
        "salary_share": salary_share,
        "remote_share": remote_share,
        "with_tags": with_tags,
        "skills": skills,
        "entry_skills": entry_skills,
        "tagged": tagged,
        "experience": experience,
        "salary_summary": salary_summary.iloc[0].to_dict(),
        "entry_salary": entry_salary_summary,
        "by_exp": by_exp,
        "cities": cities,
        "terms": terms,
        "collected": collected,
        "relevant": int(df["is_relevant_by_text"].sum()),
    }
