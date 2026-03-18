# src/db.py

import psycopg2
from psycopg2.extras import Json
import logging

logger = logging.getLogger(__name__)


def get_connection(config):
    """
    Creates and returns a database connection using credentials from config.
    
    Under the hood:
    - psycopg2 opens a TCP socket to the PostgreSQL server
    - Performs authentication (username + password)
    - Negotiates SSL (required for cloud databases)
    - Returns a connection object for sending SQL commands
    """
    
    db_config = config["database"]
    
    try:
        conn = psycopg2.connect(
            host=db_config["host"],
            port=db_config["port"],
            dbname=db_config["name"],
            user=db_config["user"],
            password=db_config["password"],
            sslmode="require",
            connect_timeout=10
        )
        logger.info("Database connection established successfully.")
        return conn
    
    except psycopg2.OperationalError as e:
        logger.error(f"Failed to connect to database: {e}")
        raise


def create_tables(conn):
    """
    Creates the jobs and run_logs tables if they don't already exist.
    Safe to run every time — IF NOT EXISTS is a no-op if tables exist.
    """
    
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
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
        """)
        
        cursor.execute("""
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
        """)
        
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_jobs_search_type ON jobs(search_type);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_jobs_date_posted ON jobs(date_posted);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs(company);")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_run_logs_timestamp ON run_logs(run_timestamp);")
        
        conn.commit()
        logger.info("Database tables and indexes verified/created.")
    
    except Exception as e:
        conn.rollback()
        logger.error(f"Failed to create tables: {e}")
        raise
    
    finally:
        cursor.close()


def upsert_job(conn, job_data):
    """
    Inserts a new job OR updates last_seen if the job already exists.
    
    UPSERT = "Update or Insert"
    - job_id does NOT exist → INSERT a new row
    - job_id ALREADY exists → UPDATE only last_seen timestamp
    
    Uses PostgreSQL's ON CONFLICT for atomic operation (no race conditions).
    The xmax=0 trick tells us if this was a new insert or an update.
    
    Returns: "inserted", "skipped", or "error"
    """
    
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            INSERT INTO jobs (job_id, title, company, location, search_type,
                            description, skills, date_posted)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (job_id)
            DO UPDATE SET last_seen = NOW()
            RETURNING (xmax = 0) AS is_new;
        """, (
            job_data["job_id"],
            job_data["title"],
            job_data["company"],
            job_data.get("location"),
            job_data.get("search_type"),
            job_data.get("description"),
            job_data.get("skills", []),
            job_data.get("date_posted"),
        ))
        
        result = cursor.fetchone()
        is_new = result[0] if result else True
        
        conn.commit()
        return "inserted" if is_new else "skipped"
    
    except Exception as e:
        conn.rollback()
        logger.error(f"Failed to upsert job {job_data.get('job_id')}: {e}")
        return "error"
    
    finally:
        cursor.close()


def start_run_log(conn, config):
    """
    Creates a new run_log entry at the START of a pipeline run.
    Returns run_id so we can update it when the run finishes.
    
    If the pipeline crashes, this row stays as status='started'
    forever — which is a crash detector.
    
    Config snapshot excludes secrets (no passwords stored).
    """
    
    cursor = conn.cursor()
    
    try:
        config_snapshot = {
            "search_type": config.get("search_type"),
            "keywords": config.get("keywords"),
            "location": config.get("location"),
            "job_type": config.get("job_type"),
            "skill_dictionary": config.get("skill_dictionary"),
            "max_pages": config.get("max_pages"),
        }
        
        cursor.execute("""
            INSERT INTO run_logs (config_used, status)
            VALUES (%s, 'started')
            RETURNING run_id;
        """, (Json(config_snapshot),))
        
        run_id = cursor.fetchone()[0]
        conn.commit()
        
        logger.info(f"Pipeline run started. Run ID: {run_id}")
        return run_id
    
    except Exception as e:
        conn.rollback()
        logger.error(f"Failed to create run log: {e}")
        raise
    
    finally:
        cursor.close()


def finish_run_log(conn, run_id, jobs_found, jobs_new, jobs_skipped, errors, status):
    """
    Updates the run_log entry when the pipeline finishes (or fails).
    
    Status values:
    - "success" — everything worked
    - "partial" — some jobs processed, some errors
    - "failed"  — critical failure, nothing processed
    """
    
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            UPDATE run_logs
            SET jobs_found = %s,
                jobs_new = %s,
                jobs_skipped = %s,
                errors = %s,
                status = %s
            WHERE run_id = %s;
        """, (jobs_found, jobs_new, jobs_skipped, errors, status, run_id))
        
        conn.commit()
        logger.info(f"Run {run_id} completed with status: {status}")
    
    except Exception as e:
        conn.rollback()
        logger.error(f"Failed to update run log {run_id}: {e}")
    
    finally:
        cursor.close()


def close_connection(conn):
    """
    Cleanly closes the database connection.
    Cloud databases have connection limits. Orphaned connections
    pile up and block new connections. Always close what you open.
    """
    
    if conn and not conn.closed:
        conn.close()
        logger.info("Database connection closed.")
