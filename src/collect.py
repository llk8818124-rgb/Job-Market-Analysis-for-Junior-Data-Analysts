
"""Сбор вакансий из авторизованного API hh.ru."""
from __future__ import annotations

import json
import os
import time
import requests
import pandas as pd

from datetime import datetime, timezone

TOKEN_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".hh_token.json")

BASE_URL = "https://api.hh.ru"

SEARCH_TERMS = [
    "Junior Data Analyst",
    "Data Analyst",
    "аналитик данных",
    "стажер аналитик",
]

HEADERS = {
    "User-Agent": "JuniorDataAnalystResearch/1.0 (llk.8818.124@gmail.com)",
    "HH-User-Agent": "JuniorDataAnalystResearch/1.0 (llk.8818.124@gmail.com)",
}


def load_credentials():
    """Читает Client ID и Client Secret из локального файла .env."""
    env_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")

    credentials = {}

    try:
        with open(env_path, encoding="utf-8") as file:
            for line in file:
                line = line.strip()

                if not line or line.startswith("#") or "=" not in line:
                    continue

                key, value = line.split("=", 1)
                credentials[key.strip()] = value.strip().strip('"').strip("'")
    except OSError as exc:
        raise RuntimeError(
            f"Не удалось прочитать {env_path}. Создайте .env по образцу .env.example."
        ) from exc

    client_id = credentials.get("HH_CLIENT_ID")
    client_secret = credentials.get("HH_CLIENT_SECRET")

    if not client_id or not client_secret:
        raise RuntimeError("В файле .env не найдены Client ID или Client Secret.")

    return client_id, client_secret


def get_access_token(session: requests.Session) -> str:
    """Получает токен приложения HH.ru и переиспользует его, пока он жив."""
    if os.path.exists(TOKEN_PATH):
        try:
            with open(TOKEN_PATH, encoding="utf-8") as file:
                cached = json.load(file)
            expires_at = float(cached.get("expires_at") or 0)
            token = cached.get("access_token")
        except (OSError, ValueError, TypeError, AttributeError):
            token, expires_at = None, 0
        if token and expires_at > time.time() + 60:
            print("Используется сохранённый токен HH.ru.")
            return token

    client_id, client_secret = load_credentials()

    response = session.post(
        f"{BASE_URL}/token",
        data={
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
        },
        headers=HEADERS,
        timeout=30,
    )

    if response.status_code == 403 and "too early" in response.text:
        print("HH.ru ограничивает выпуск токена. Повтор через 5 минут...")
        time.sleep(310)
        response = session.post(
            f"{BASE_URL}/token",
            data={
                "grant_type": "client_credentials",
                "client_id": client_id,
                "client_secret": client_secret,
            },
            headers=HEADERS,
            timeout=30,
        )

    if response.status_code != 200:
        raise RuntimeError(
            f"Не удалось получить токен HH.ru: "
            f"{response.status_code}: {response.text}"
        )

    payload = response.json()
    token = payload.get("access_token")

    if not token:
        raise RuntimeError("HH.ru не вернул access_token.")

    expires_in = int(payload.get("expires_in") or 3600)
    with open(TOKEN_PATH, "w", encoding="utf-8") as file:
        json.dump(
            {"access_token": token, "expires_at": time.time() + expires_in},
            file,
        )

    return token


def _extract_salary(item: dict) -> dict:
    """Берёт вилку из salary_range, а если его нет — из устаревшего поля salary."""
    salary = item.get("salary_range") or item.get("salary") or {}
    if not isinstance(salary, dict):
        salary = {}
    mode = salary.get("mode") or {}
    mode_id = mode.get("id") if isinstance(mode, dict) else None
    return {
        "salary_from": salary.get("from"),
        "salary_to": salary.get("to"),
        "salary_currency": salary.get("currency"),
        "salary_gross": salary.get("gross"),
        "salary_mode": mode_id,
    }


def _authorized_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(HEADERS)
    try:
        print("Получение токена HH.ru...")
        token = get_access_token(session)
        session.headers.update({"Authorization": f"Bearer {token}"})
        print("Авторизация успешна.")
    except (RuntimeError, OSError) as exc:
        print(f"Токен приложения недоступен ({exc}). Сбор пойдёт через публичный API.")
    return session


def _get_json(
    session: requests.Session,
    url: str,
    params=None,
    retries: int = 4,
):
    """GET с повторными попытками при временных ошибках."""
    for attempt in range(retries):
        response = session.get(
            url,
            params=params,
            timeout=30,
        )

        if response.status_code == 429 or response.status_code >= 500:
            time.sleep(2 ** attempt)
            continue

        if response.status_code >= 400:
            raise RuntimeError(
                f"Ошибка HH.ru {response.status_code}: {response.text}"
            )

        return response.json()

    raise RuntimeError(
        "Не удалось получить ответ от API после повторных попыток."
    )


def search_vacancies(
    limit: int = 500,
    period: int = 30,
    area: str = "113",
) -> pd.DataFrame:
    """Собирает вакансии по нескольким запросам и удаляет дубликаты."""

    session = _authorized_session()
    print("Начинаем сбор вакансий...")

    rows = []
    seen_ids = set()
    per_page = 100
    collected_at = datetime.now(timezone.utc).isoformat()
    n_terms = len(SEARCH_TERMS)
    quotas = [
        limit // n_terms + (1 if i < limit % n_terms else 0)
        for i in range(n_terms)
    ]

    for term, quota in zip(SEARCH_TERMS, quotas):
        page = 0
        collected_for_term = 0
        print(f"Запрос «{term}»: цель {quota} новых вакансий")

        while collected_for_term < quota and page < 20:
            params = {
                "text": term,
                "area": area,
                "period": period,
                "per_page": per_page,
                "page": page,
                "order_by": "publication_time",
            }

            payload = _get_json(
                session,
                f"{BASE_URL}/vacancies",
                params=params,
            )

            items = payload.get("items", [])

            if not items:
                break

            for item in items:
                vacancy_id = str(item.get("id"))
                if vacancy_id in seen_ids:
                    continue

                salary = _extract_salary(item)
                employment_form = (item.get("employment_form") or {}).get("name")
                work_formats = item.get("work_format") or []
                work_format = "; ".join(
                    x.get("name", "") for x in work_formats if x.get("name")
                )

                seen_ids.add(vacancy_id)
                rows.append({
                    "id": vacancy_id,
                    "search_term": term,
                    "name": item.get("name"),
                    "published_at": item.get("published_at"),
                    "created_at": item.get("created_at"),
                    "alternate_url": item.get("alternate_url"),
                    "employer": (item.get("employer") or {}).get("name"),
                    "area": (item.get("area") or {}).get("name"),
                    "experience_id": (item.get("experience") or {}).get("id"),
                    "experience_name": (item.get("experience") or {}).get("name"),
                    "employment": employment_form or (item.get("employment") or {}).get("name"),
                    "schedule": work_format or (item.get("schedule") or {}).get("name"),
                    "salary_from": salary["salary_from"],
                    "salary_to": salary["salary_to"],
                    "salary_currency": salary["salary_currency"],
                    "salary_gross": salary["salary_gross"],
                    "salary_mode": salary["salary_mode"],
                    "snippet_requirement": (item.get("snippet") or {}).get("requirement"),
                    "snippet_responsibility": (item.get("snippet") or {}).get("responsibility"),
                    "collected_at": collected_at,
                })
                collected_for_term += 1
                if collected_for_term >= quota:
                    break

            if page >= payload.get("pages", 1) - 1:
                break

            page += 1
            time.sleep(0.25)

        print(f"  собрано новых: {collected_for_term}")

    df = pd.DataFrame(rows)

    if df.empty:
        raise RuntimeError(
            "API не вернул вакансии. Проверьте подключение и параметры запроса."
        )

    df = (
        df.drop_duplicates(subset=["id"], keep="first")
        .head(limit)
        .reset_index(drop=True)
    )

    print(f"Получено уникальных вакансий: {len(df)}")
    print("Получение подробных карточек вакансий...")

    skills = {}
    salary_by_id = {}

    for i, vacancy_id in enumerate(df["id"].tolist(), start=1):
        try:
            detail = _get_json(
                session,
                f"{BASE_URL}/vacancies/{vacancy_id}",
            )

            skills[vacancy_id] = "; ".join(
                x.get("name", "")
                for x in detail.get("key_skills", [])
                if x.get("name")
            )
            salary_by_id[vacancy_id] = _extract_salary(detail)

        except Exception as exc:
            print(
                f"[WARN] Не удалось получить детали вакансии "
                f"{vacancy_id}: {exc}"
            )
            skills[vacancy_id] = ""

        if i % 25 == 0:
            print(f"Получены подробности: {i}/{len(df)}")

        time.sleep(0.15)

    df["key_skills"] = df["id"].map(skills).fillna("")
    df = _fill_missing_salary(df, salary_by_id)
    return df


def _fill_missing_salary(df: pd.DataFrame, salary_by_id: dict) -> pd.DataFrame:
    """Дописывает вилку из карточки, если в поисковой выдаче её не было."""
    out = df.copy()
    for col in ("salary_from", "salary_to", "salary_currency", "salary_gross", "salary_mode"):
        if col not in out.columns:
            out[col] = pd.NA
    for col in ("salary_currency", "salary_gross", "salary_mode"):
        out[col] = out[col].astype("object")

    missing = out["salary_from"].isna() & out["salary_to"].isna()
    if not missing.any() or not salary_by_id:
        return out

    for col in ("salary_from", "salary_to", "salary_currency", "salary_gross", "salary_mode"):
        mapped = out["id"].astype(str).map(
            {str(vacancy_id): fields.get(col) for vacancy_id, fields in salary_by_id.items()}
        )
        out.loc[missing, col] = mapped.loc[missing].to_numpy()
    return out


def enrich_salaries(df: pd.DataFrame) -> pd.DataFrame:
    """Дозагружает salary_range из карточек уже собранных вакансий."""
    out = df.copy()
    if out.empty:
        return out

    for col in ("salary_from", "salary_to", "salary_currency", "salary_gross", "salary_mode"):
        if col not in out.columns:
            out[col] = pd.NA

    missing_idx = out.index[out["salary_from"].isna() & out["salary_to"].isna()]
    if len(missing_idx) == 0:
        print("Зарплаты уже заполнены, дозагрузка не нужна.")
        return out

    session = _authorized_session()
    print(f"Дозагрузка зарплат из карточек: {len(missing_idx)} вакансий...")
    salary_by_id = {}

    for i, idx in enumerate(missing_idx, start=1):
        vacancy_id = str(out.at[idx, "id"])
        try:
            detail = _get_json(session, f"{BASE_URL}/vacancies/{vacancy_id}")
            salary_by_id[vacancy_id] = _extract_salary(detail)
            current_skills = out.at[idx, "key_skills"] if "key_skills" in out.columns else ""
            if pd.isna(current_skills) or not str(current_skills).strip() or str(current_skills).strip().lower() == "nan":
                skills = "; ".join(
                    x.get("name", "")
                    for x in detail.get("key_skills", [])
                    if x.get("name")
                )
                if skills and "key_skills" in out.columns:
                    out.at[idx, "key_skills"] = skills
        except Exception as exc:
            print(f"[WARN] Не удалось получить детали вакансии {vacancy_id}: {exc}")

        if i % 25 == 0:
            print(f"Проверены карточки: {i}/{len(missing_idx)}")
        time.sleep(0.15)

    filled = sum(
        1
        for fields in salary_by_id.values()
        if fields.get("salary_from") is not None or fields.get("salary_to") is not None
    )
    out = _fill_missing_salary(out, salary_by_id)
    print(f"Карточек с указанной зарплатой: {filled} из {len(missing_idx)}")
    return out
