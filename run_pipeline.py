
from __future__ import annotations
import argparse
from pathlib import Path
import pandas as pd
from src.collect import enrich_salaries, search_vacancies
from src.prepare import clean_vacancies
from src.analyze import build_outputs
from src.load_db import load_vacancies

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="Сбор и анализ вакансий hh.ru")
    parser.add_argument("--limit", type=int, default=500, help="Максимум уникальных вакансий")
    parser.add_argument("--period", type=int, default=30, help="Период публикации в днях")
    parser.add_argument("--area", default="113", help="Код региона hh.ru (113 — Россия)")
    parser.add_argument("--skip-fetch", action="store_true", help="Обработать уже имеющийся raw CSV")
    args = parser.parse_args()

    raw_path = ROOT / "data" / "raw" / "vacancies_raw.csv"
    clean_path = ROOT / "data" / "processed" / "vacancies_clean.csv"

    if not args.skip_fetch:
        print("Шаг 1/4: сбор вакансий из API hh.ru...")
        raw = search_vacancies(limit=args.limit, period=args.period, area=args.area)
        raw.to_csv(raw_path, index=False, encoding="utf-8-sig")
        print(f"Сохранено исходных вакансий: {len(raw)}")
    else:
        if not raw_path.exists():
            raise FileNotFoundError(f"Нет файла {raw_path}. Сначала запустите без --skip-fetch.")
        raw = pd.read_csv(raw_path)

    salary_missing = (
        "salary_from" not in raw.columns
        or (raw["salary_from"].isna() & raw["salary_to"].isna()).all()
    )
    if salary_missing:
        print("В исходной выгрузке нет зарплат: читаем salary_range из карточек hh.ru...")
        raw = enrich_salaries(raw)
        raw.to_csv(raw_path, index=False, encoding="utf-8-sig")

    print("Шаг 2/4: очистка и подготовка...")
    clean = clean_vacancies(raw)
    clean.to_csv(clean_path, index=False, encoding="utf-8-sig")
    print(f"После очистки: {len(clean)} строк")

    print("Шаг 3/4: загрузка данных в PostgreSQL...")
    try:
        load_vacancies(clean)
    except Exception as exc:
        print(f"Загрузка в PostgreSQL не выполнена ({exc}). Анализ продолжится по CSV.")

    print("Шаг 4/4: анализ, графики, дашборд и отчёт...")
    build_outputs(clean, ROOT)
    print("Готово. Проверьте папки data/processed, visualizations и reports.")


if __name__ == "__main__":
    main()
