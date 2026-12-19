-- 1. Распределение вакансий по требуемому опыту
SELECT
    experience_name,
    COUNT(*) AS vacancy_count,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 1) AS share_percent
FROM vacancies
GROUP BY experience_name
ORDER BY vacancy_count DESC;

-- 2. Количество вакансий с зарплатой в рублях за месяц в диапазоне 15–800 тыс.
SELECT COUNT(*) AS vacancies_with_salary
FROM vacancies
WHERE salary_currency IN ('RUR', 'RUB')
  AND (salary_mode IS NULL OR salary_mode = 'MONTH')
  AND salary_mid_rub BETWEEN 15000 AND 800000;

-- 3. Медианная и средняя оценка зарплаты в рублях за месяц (15–800 тыс.)
WITH salary_values AS (
    SELECT salary_mid_rub AS salary_mid
    FROM vacancies
    WHERE salary_currency IN ('RUR', 'RUB')
      AND (salary_mode IS NULL OR salary_mode = 'MONTH')
      AND salary_mid_rub BETWEEN 15000 AND 800000
)
SELECT
    ROUND(AVG(salary_mid), 0) AS average_salary,
    PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY salary_mid) AS median_salary
FROM salary_values;

-- 4. Вакансии без опыта
SELECT name, employer, area, alternate_url
FROM vacancies
WHERE experience_name = 'Нет опыта'
ORDER BY published_at DESC;

-- 5. Частота навыков в текстовых данных (приближённый поиск)
SELECT
    COUNT(*) FILTER (WHERE LOWER(COALESCE(key_skills, '') || ' ' || COALESCE(snippet_requirement, '')) ~ '\msql\M') AS sql_mentions,
    COUNT(*) FILTER (WHERE LOWER(COALESCE(key_skills, '') || ' ' || COALESCE(snippet_requirement, '')) LIKE '%python%') AS python_mentions,
    COUNT(*) FILTER (WHERE LOWER(COALESCE(key_skills, '') || ' ' || COALESCE(snippet_requirement, '')) LIKE '%excel%') AS excel_mentions
FROM vacancies;

-- 6. Медианная оценка месячной зарплаты по требуемому опыту
SELECT
    experience_name,
    COUNT(*) AS vacancies_with_salary,
    ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY salary_mid_rub)::numeric, 0) AS median_salary
FROM vacancies
WHERE salary_mid_rub BETWEEN 15000 AND 800000
  AND (salary_mode IS NULL OR salary_mode = 'MONTH')
GROUP BY experience_name
ORDER BY median_salary;

-- 7. Города с наибольшим числом вакансий
SELECT area, COUNT(*) AS vacancy_count
FROM vacancies
GROUP BY area
ORDER BY vacancy_count DESC
LIMIT 10;

-- 8. Доля вакансий, где зарплата в рублях указана
SELECT
    COUNT(*) AS vacancies_total,
    COUNT(*) FILTER (
        WHERE salary_currency IN ('RUR', 'RUB')
          AND (salary_from IS NOT NULL OR salary_to IS NOT NULL)
    ) AS vacancies_with_rub_salary
FROM vacancies;

-- 9. Ключевые навыки, которые работодатели указывают в поле key_skills
SELECT
    LOWER(TRIM(skill)) AS skill,
    COUNT(DISTINCT id) AS vacancy_count
FROM vacancies,
LATERAL regexp_split_to_table(COALESCE(key_skills, ''), ';') AS skill
WHERE LENGTH(TRIM(skill)) >= 2
GROUP BY LOWER(TRIM(skill))
ORDER BY vacancy_count DESC, skill
LIMIT 15;
