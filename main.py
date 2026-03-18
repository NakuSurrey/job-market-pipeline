# main.py
# ============================================================
# Pipeline Orchestrator — Connects all phases and runs them
# ============================================================

import logging
import os
from datetime import datetime

from src.config_loader import load_config
from src.scraper import scrape_jobs
from src.processor import process_jobs
from src.db import (
    get_connection,
    create_tables,
    upsert_job,
    start_run_log,
    finish_run_log,
    close_connection,
)
from src.alerter import send_alert


# ---- Logging Setup ----

os.makedirs("logs", exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler("logs/pipeline.log"),
        logging.StreamHandler(),
    ],
)

logger = logging.getLogger(__name__)


def main():
    logger.info("=" * 60)
    logger.info("Pipeline run starting at %s", datetime.now().isoformat())
    logger.info("=" * 60)

    conn = None
    run_id = None
    jobs_found = 0
    jobs_new = 0
    jobs_skipped = 0
    errors = 0
    status = "failed"          # assume worst — overwrite on success

    try:
        # ---- Step 1: Load config ----
        config = load_config()
        logger.info(
            "Config loaded: %s | %s | %s | dict=%s",
            config.get("search_type"),
            config.get("keywords"),
            config.get("location"),
            config.get("skill_dictionary"),
        )

        # ---- Step 2: Connect to database ----
        conn = get_connection(config)
        create_tables(conn)

        # ---- Step 3: Start run log ----
        run_id = start_run_log(conn, config)

        # ---- Step 4: Scrape ----
        raw_jobs = scrape_jobs(config)
        jobs_found = len(raw_jobs)
        logger.info("Scraper returned %d raw jobs", jobs_found)

        if jobs_found == 0:
            logger.warning("No jobs found — skipping processing")
            status = "success"       # not an error, just empty results
        else:
            # ---- Step 5: Process ----
            result = process_jobs(raw_jobs, config)
            valid_jobs = result["valid_jobs"]
            failed_count = result["failed_count"]
            errors += failed_count

            # ---- Step 6: Save to database ----
            for job_data in valid_jobs:
                outcome = upsert_job(conn, job_data)
                if outcome == "inserted":
                    jobs_new += 1
                elif outcome == "skipped":
                    jobs_skipped += 1
                elif outcome == "error":
                    errors += 1

            status = "success" if errors == 0 else "partial"

    except Exception as e:
        logger.error("Pipeline failed with exception: %s", e, exc_info=True)
        status = "failed"
        errors += 1

    finally:
        # ---- Step 7: Finish run log (ALWAYS) ----
        if conn and run_id:
            try:
                finish_run_log(conn, run_id, jobs_found, jobs_new, jobs_skipped, errors, status)
            except Exception as e:
                logger.error("Failed to finish run log: %s", e)

        # ---- Step 8: Send alert (ALWAYS) ----
        try:
            alert_message = (
                f"Pipeline Run — {datetime.now().strftime('%B %d, %Y %H:%M')}\n"
                f"Status: {status.upper()}\n"
                f"Config: {config.get('search_type', '?')} | "
                f"{config.get('keywords', '?')} | {config.get('location', '?')}\n"
                f"Jobs found: {jobs_found}\n"
                f"New: {jobs_new} | Skipped: {jobs_skipped} | Errors: {errors}"
            )
            send_alert(config, alert_message)
        except Exception as e:
            logger.error("Failed to send alert: %s", e)

        # ---- Step 9: Close connection (ALWAYS) ----
        if conn:
            close_connection(conn)

        logger.info("Pipeline finished with status: %s", status)


if __name__ == "__main__":
    main()
