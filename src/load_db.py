
"""Загрузка очищенных вакансий в PostgreSQL."""
from __future__ import annotations

import os
import pandas as pd

ENV_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"
)


def _load_db_env() -> None:
    """Подхватывает DB_* из .env, не переопределяя переменные окружения."""
    if not os.path.exists(ENV_PATH):
        return
    try:
        with open(ENV_PATH, encoding="utf-8") as file:
            for line in file:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                if key.startswith("DB_"):
                    os.environ.setdefault(
                        key, value.strip().strip('"').strip("'")
                    )
    except OSError:
        return


def _empty_to_none(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if text == "" or text.lower() in {"nan", "none", "<na>", "nat"}:
        return None
    return value


def _as_bool(value):
    value = _empty_to_none(value)
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"true", "1", "yes"}:
        return True
    if text in {"false", "0", "no"}:
        return False
    return None


def load_vacancies(df: pd.DataFrame) -> int:
    """Загружает вакансии в PostgreSQL и обновляет записи по ID."""

    if df.empty:
        print("Нет данных для загрузки.")
        return 0

    required_columns = [
        "id", "search_term", "name", "published_at", "created_at",
        "alternate_url", "employer", "area", "experience_id",
        "experience_name", "employment", "schedule", "salary_from",
        "salary_to", "salary_currency", "salary_gross", "salary_mode",
        "salary_mid_rub", "key_skills", "snippet_requirement",
        "snippet_responsibility", "collected_at"
    ]

    missing = [col for col in required_columns if col not in df.columns]
    if missing:
        raise ValueError(f"В DataFrame отсутствуют столбцы: {missing}")

    _load_db_env()
    password = os.getenv("DB_PASSWORD")
    if not password:
        print(
            "DB_PASSWORD не задан: загрузка в PostgreSQL пропущена. "
            "Схема и запросы лежат в sql/schema.sql и sql/analysis_queries.sql."
        )
        return 0

    try:
        import psycopg
        from psycopg import sql
    except ImportError as exc:
        print(
            f"Пакет psycopg недоступен ({exc}). Загрузка в PostgreSQL пропущена."
        )
        return 0

    connection_params = {
        "host": os.getenv("DB_HOST", "localhost"),
        "port": os.getenv("DB_PORT", "5432"),
        "dbname": os.getenv("DB_NAME", "vacancy_research"),
        "user": os.getenv("DB_USER", "postgres"),
        "password": password,
    }

    records = df[required_columns].copy()
    records["id"] = pd.to_numeric(records["id"], errors="raise").astype("int64")
    for col in ("salary_from", "salary_to", "salary_mid_rub"):
        records[col] = pd.to_numeric(records[col], errors="coerce")
    records["salary_gross"] = records["salary_gross"].map(_as_bool)
    for col in ("published_at", "created_at", "collected_at", "salary_mode"):
        records[col] = records[col].map(_empty_to_none)
    records = records.astype(object).where(pd.notna(records), None)

    columns = sql.SQL(", ").join(map(sql.Identifier, required_columns))
    placeholders = sql.SQL(", ").join(
        sql.Placeholder() for _ in required_columns
    )

    update_columns = [
        col for col in required_columns if col != "id"
    ]
    updates = sql.SQL(", ").join(
        sql.SQL("{} = EXCLUDED.{}").format(
            sql.Identifier(col), sql.Identifier(col)
        )
        for col in update_columns
    )

    query = sql.SQL("""
        INSERT INTO vacancies ({columns})
        VALUES ({values})
        ON CONFLICT (id) DO UPDATE SET {updates}
    """).format(
        columns=columns,
        values=placeholders,
        updates=updates
    )

    values = [
        tuple(row)
        for row in records.itertuples(index=False, name=None)
    ]

    try:
        with psycopg.connect(**connection_params) as connection:
            with connection.cursor() as cursor:
                cursor.executemany(query, values)
    except (psycopg.Error, OSError) as exc:
        print(f"PostgreSQL недоступен ({exc}). Анализ продолжится по CSV.")
        return 0

    print(f"Загружено или обновлено вакансий: {len(values)}")
    return len(values)
