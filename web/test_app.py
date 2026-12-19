"""Тесты границ тестового сайта: HTTP-страницы и JSON API."""
from __future__ import annotations

import unittest

import pandas as pd

from web.app import PROCESSED, app

OUTPUT_FILES = (
    "vacancies_clean.csv",
    "skills_frequency.csv",
    "key_skills_raw.csv",
    "experience_distribution.csv",
    "salary_summary.csv",
    "salary_by_experience.csv",
    "top_cities.csv",
    "skills_entry_vs_experienced.csv",
    "search_terms.csv",
)
HAS_DATA = all((PROCESSED / name).exists() for name in OUTPUT_FILES)


@unittest.skipUnless(HAS_DATA, "нет data/processed — сначала запустите run_pipeline.py")
class SiteTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)
        cls.client = app.test_client()
        cls.clean = pd.read_csv(
            PROCESSED / "vacancies_clean.csv", encoding="utf-8-sig"
        )
        cls.skills = pd.read_csv(
            PROCESSED / "skills_frequency.csv", encoding="utf-8-sig"
        )

    def test_pages_render(self):
        pages = {
            "/": "Анализ рынка вакансий Junior Data Analyst",
            "/vacancies": "Найдено вакансий",
            "/analytics": "Plotly.newPlot",
            "/dashboard": "Анализ рынка вакансий Junior Data Analyst",
            "/report": "Отчёт: рынок вакансий Junior Data Analyst",
        }
        for url, marker in pages.items():
            with self.subTest(url=url):
                response = self.client.get(url)
                try:
                    self.assertEqual(response.status_code, 200)
                    text = response.get_data(as_text=True)
                    self.assertIn(marker, text)
                    self.assertNotIn('class="lead"', text)
                finally:
                    response.close()

    def test_index_cards_match_clean_data(self):
        html = self.client.get("/").get_data(as_text=True)
        total = len(self.clean)
        entry = int(self.clean["is_entry_level"].astype(bool).sum())
        no_exp = int(self.clean["is_no_experience"].astype(bool).sum())
        self.assertIn("Вакансий в выборке", html)
        self.assertIn(f"<b>{total}</b>", html)
        self.assertIn("Начальный уровень", html)
        self.assertIn(f"{entry} (", html)
        self.assertIn("Без опыта", html)
        self.assertIn(f"{no_exp} (", html)
        self.assertIn("Медианная зарплата", html)

    def test_vacancies_pagination_and_filters(self):
        total = len(self.clean)
        html = self.client.get("/vacancies").get_data(as_text=True)
        self.assertIn(f"Найдено вакансий: <b>{total}</b>", html)
        self.assertIn("показаны 1–25", html)

        page_two = self.client.get("/vacancies?page=2").get_data(as_text=True)
        self.assertIn("показаны 26–50", page_two)
        self.assertIn('class="page current">2</span>', page_two)

        no_exp = int((self.clean["experience_group"] == "Без опыта").sum())
        no_exp_html = self.client.get(
            "/vacancies", query_string={"experience": "Без опыта"}
        ).get_data(as_text=True)
        self.assertIn(f"Найдено вакансий: <b>{no_exp}</b>", no_exp_html)

        with_salary = int(self.clean["salary_mid_rub"].notna().sum())
        salary_html = self.client.get(
            "/vacancies", query_string={"salary": "1"}
        ).get_data(as_text=True)
        self.assertIn(f"Найдено вакансий: <b>{with_salary}</b>", salary_html)

        out_of_range = self.client.get("/vacancies?page=999")
        self.assertEqual(out_of_range.status_code, 200)
        self.assertIn("показаны", out_of_range.get_data(as_text=True))

    def test_analytics_builds_all_charts(self):
        html = self.client.get("/analytics").get_data(as_text=True)
        self.assertEqual(html.count("Plotly.newPlot"), 7)
        self.assertIn("cdn.plot.ly", html)

    def test_api_stats_contract(self):
        response = self.client.get("/api/stats")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(
            set(data),
            {
                "generated_from",
                "total_vacancies",
                "entry_level",
                "no_experience",
                "remote_share_percent",
                "relevant_by_text",
                "experience_distribution",
                "skills_frequency",
                "key_skills_raw_top",
                "salary_summary",
                "salary_by_experience",
                "top_cities",
                "search_terms",
            },
        )
        self.assertEqual(data["total_vacancies"], len(self.clean))
        self.assertEqual(
            data["entry_level"], int(self.clean["is_entry_level"].astype(bool).sum())
        )
        self.assertEqual(data["skills_frequency"][0]["skill"], self.skills.iloc[0]["skill"])
        self.assertEqual(len(data["salary_summary"]), 1)
        self.assertLessEqual(len(data["key_skills_raw_top"]), 20)

    def test_api_vacancies_filters_and_limits(self):
        response = self.client.get("/api/vacancies?limit=2")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["total"], len(self.clean))
        self.assertEqual(data["limit"], 2)
        self.assertEqual(len(data["items"]), 2)
        self.assertEqual(
            set(data["items"][0]),
            {
                "id", "name", "employer", "area", "experience_name",
                "experience_group", "salary_from", "salary_to",
                "salary_currency", "salary_gross", "salary_mode",
                "salary_mid_rub", "schedule", "key_skills", "alternate_url",
                "published_at", "search_term", "is_entry_level", "is_remote",
                "is_relevant_by_text",
            },
        )

        expected_no_exp = int((self.clean["experience_group"] == "Без опыта").sum())
        filtered = self.client.get(
            "/api/vacancies", query_string={"experience": "Без опыта", "limit": 500}
        ).get_json()
        self.assertEqual(filtered["total"], expected_no_exp)
        self.assertEqual(len(filtered["items"]), min(expected_no_exp, 500))
        self.assertTrue(
            all(item["experience_group"] == "Без опыта" for item in filtered["items"])
        )

        clamped = self.client.get("/api/vacancies?limit=0").get_json()
        self.assertEqual(clamped["limit"], 1)
        self.assertEqual(len(clamped["items"]), 1)

        invalid = self.client.get("/api/vacancies?limit=abc").get_json()
        self.assertEqual(invalid["limit"], 50)


if __name__ == "__main__":
    unittest.main()
