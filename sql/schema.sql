CREATE TABLE IF NOT EXISTS vacancies (
    id BIGINT PRIMARY KEY,
    search_term TEXT,
    name TEXT,
    published_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ,
    alternate_url TEXT,
    employer TEXT,
    area TEXT,
    experience_id TEXT,
    experience_name TEXT,
    employment TEXT,
    schedule TEXT,
    salary_from NUMERIC,
    salary_to NUMERIC,
    salary_currency TEXT,
    salary_gross BOOLEAN,
    salary_mode TEXT,
    salary_mid_rub NUMERIC,
    key_skills TEXT,
    snippet_requirement TEXT,
    snippet_responsibility TEXT,
    collected_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_vacancies_published_at ON vacancies(published_at);
CREATE INDEX IF NOT EXISTS idx_vacancies_experience ON vacancies(experience_name);
CREATE INDEX IF NOT EXISTS idx_vacancies_salary ON vacancies(salary_mid_rub);
