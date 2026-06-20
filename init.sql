-- init.sql — runs automatically on first container start
-- Creates tables and indexes for the job market pipeline

CREATE TABLE IF NOT EXISTS jobs (
    job_id        TEXT PRIMARY KEY,
    title         TEXT NOT NULL,
    company       TEXT NOT NULL,
    location      TEXT,
    search_type   TEXT,
    description   TEXT,
    skills        TEXT[],
    date_posted   DATE,
    first_seen    TIMESTAMP DEFAULT NOW(),
    last_seen     TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS run_logs (
    run_id        SERIAL PRIMARY KEY,
    run_timestamp TIMESTAMP DEFAULT NOW(),
    config_used   JSONB,
    jobs_found    INTEGER DEFAULT 0,
    jobs_new      INTEGER DEFAULT 0,
    jobs_skipped  INTEGER DEFAULT 0,
    errors        INTEGER DEFAULT 0,
    status        TEXT DEFAULT 'started'
);

CREATE INDEX IF NOT EXISTS idx_jobs_search_type ON jobs(search_type);
CREATE INDEX IF NOT EXISTS idx_jobs_date_posted ON jobs(date_posted);
CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs(company);
CREATE INDEX IF NOT EXISTS idx_jobs_location ON jobs(location);
CREATE INDEX IF NOT EXISTS idx_run_logs_timestamp ON run_logs(run_timestamp);
