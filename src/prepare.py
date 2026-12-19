"""Очистка и нормализация данных о вакансиях."""
from __future__ import annotations
import re
import pandas as pd

SKILL_PATTERNS = {
    "SQL": r"\bsql\b|postgresql|postgres|mysql|ms sql|t-sql|clickhouse|кликхаус",
    "Python": r"\bpython\b|\bpandas\b",
    "Excel": r"\bexcel\b|ms excel|сводн(?:ые|ых) таблиц",
    "Power BI": r"power\s*bi",
    "Tableau": r"\btableau\b",
    "Статистика": r"статистик|мат\.?\s*стат",
    "Визуализация данных": r"визуализ|data visualization|дашборд|dashboard",
    "Английский язык": r"английск|\benglish\b",
    "A/B-тесты": r"a/b.?тест|ab.?тест|а/б.?тест",
    "Google Sheets": r"google sheets|гугл таблиц",
    "1С": r"\b1с\b|\b1c\b",
    "Git": r"\bgit\b",
    "Высшее образование": r"высш(?:ее|его)\s+образован",
}

ENTRY_TITLE = re.compile(
    r"junior|младш|стаж[её]р|стажер|intern|\btrainee\b",
    re.IGNORECASE,
)
HTML_TAG = re.compile(r"<[^>]+>")


def _is_monthly(mode) -> bool:
    if mode is None or (isinstance(mode, float) and pd.isna(mode)):
        return True
    text = str(mode).strip().upper()
    return text in ("", "MONTH", "NAN", "NONE", "<NA>")


def _salary_midpoint(row):
    """Середина вилки в рублях за месяц. Почасовые и сменные ставки сюда не входят."""
    if not _is_monthly(row.get("salary_mode")):
        return None

    currency = row.get("salary_currency")
    if currency not in ("RUR", "RUB"):
        return None

    low, high = row.get("salary_from"), row.get("salary_to")

    if pd.notna(low) and pd.notna(high):
        return (float(low) + float(high)) / 2
    if pd.notna(low):
        return float(low)
    if pd.notna(high):
        return float(high)

    return None


def clean_vacancies(raw: pd.DataFrame) -> pd.DataFrame:
    df = raw.copy()
    df = df.drop_duplicates(subset=["id"])
    text_cols = [
        "name", "employer", "area", "experience_name", "employment", "schedule",
        "snippet_requirement", "snippet_responsibility", "key_skills", "search_term"
    ]
    for col in text_cols:
        if col in df:
            df[col] = (
                df[col]
                .fillna("")
                .astype(str)
                .map(lambda value: HTML_TAG.sub(" ", value))
                .str.replace(r"\s+", " ", regex=True)
                .str.strip()
            )

    if "salary_mode" not in df.columns:
        df["salary_mode"] = pd.NA
    df["salary_mid_rub"] = df.apply(_salary_midpoint, axis=1)
    df["salary_plausible_rub"] = df["salary_mid_rub"].between(15_000, 800_000)
    df["salary_available_rub"] = df["salary_mid_rub"].notna()
    df["experience_name"] = df["experience_name"].replace("", "Не указано")
    df["experience_group"] = df["experience_name"].replace({
        "Нет опыта": "Без опыта",
        "От 1 года до 3 лет": "1–3 года",
        "От 3 до 6 лет": "3–6 лет",
        "Более 6 лет": "Более 6 лет",
    }).fillna("Не указано")

    df["description_text"] = (
        df["name"] + " " + df["snippet_requirement"] + " " +
        df["snippet_responsibility"] + " " + df["key_skills"]
    ).str.lower()

    for skill, pattern in SKILL_PATTERNS.items():
        df[f"skill_{skill}"] = df["description_text"].str.contains(
            pattern, regex=True, case=False, na=False
        )

    # Простая прозрачная эвристика релевантности; не заменяет ручную проверку.
    relevant_pattern = r"аналитик данных|data analyst|data analytics|аналитик.*(?:данн|отчет|отчёт)"
    df["is_relevant_by_text"] = df["description_text"].str.contains(
        relevant_pattern, regex=True, case=False, na=False
    )
    df["is_no_experience"] = df["experience_group"].eq("Без опыта")
    df["is_entry_title"] = df["name"].str.contains(ENTRY_TITLE, na=False)
    df["is_junior_candidate"] = df["is_no_experience"] | df["experience_group"].eq("1–3 года")
    df["is_entry_level"] = df["is_no_experience"] | df["is_entry_title"]
    df["is_remote"] = df["schedule"].str.contains(
        r"удал[её]н|remote", case=False, na=False
    ) | df["name"].str.contains(r"удал[её]н|remote", case=False, na=False)
    return df
