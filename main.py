# main.py
# ============================================================
# Pipeline Orchestrator — Multi-Category Job Search
# ============================================================
# Loops through search_profiles in config.yaml, scraping and
# processing each category (graduate, entry, internship, mid)
# separately. Results tagged with search_type for dashboard filtering.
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


def _format_job_list(conn, run_start_time, max_jobs=20):
    """
    Queries jobs inserted/updated during this run and formats them
    as a readable bullet list: Company — skill1, skill2, skill3
    """
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT DISTINCT company, skills
            FROM jobs
            WHERE first_seen >= %s
              AND skills IS NOT NULL
              AND array_length(skills, 1) > 0
            ORDER BY company ASC
            LIMIT %s;
            """,
            (run_start_time, max_jobs)
        )
        rows = cursor.fetchall()
        cursor.close()

        if not rows:
            return ""

        lines = []
        for company, skills in rows:
            skill_str = ", ".join(skills) if skills else "—"
            lines.append(f"• {company} — {skill_str}")

        return "\n".join(lines)

    except Exception as e:
        logger.warning("Could not fetch job list for alert: %s", e)
        return ""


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
    status = "failed"
    run_start_time = datetime.now()

    try:
        # ---- Step 1: Load config ----
        config = load_config()

        # ---- Step 2: Connect to database ----
        conn = get_connection(config)
        create_tables(conn)

        # ---- Step 3: Start run log ----
        run_id = start_run_log(conn, config)

        # ---- Step 4: Multi-profile scraping ----
        profiles = config.get("search_profiles", [])

        # Backward compatibility: if no profiles, treat whole config as one profile
        if not profiles:
            profiles = [{
                "name": config.get("search_type", "default"),
                "search_type": config.get("search_type", ""),
                "keywords": config.get("keywords", []),
            }]

        all_valid_jobs = []

        for profile in profiles:
            profile_name = profile.get("name", profile.get("search_type", "unknown"))
            logger.info("=" * 40)
            logger.info("Searching profile: %s", profile_name)
            logger.info("=" * 40)

            # Build a config for this profile (inherit global settings)
            profile_config = {
                **config,
                "keywords": profile["keywords"],
                "search_type": profile["search_type"],
            }

            # Scrape
            raw_jobs = scrape_jobs(profile_config)
            profile_found = len(raw_jobs)
            jobs_found += profile_found
            logger.info("Profile '%s': %d raw jobs found", profile_name, profile_found)

            if profile_found == 0:
                logger.warning("Profile '%s': no jobs found — skipping processing", profile_name)
                continue

            # Process
            result = process_jobs(raw_jobs, profile_config)
            valid_jobs = result["valid_jobs"]
            failed_count = result["failed_count"]
            errors += failed_count

            logger.info(
                "Profile '%s': %d valid, %d failed",
                profile_name, len(valid_jobs), failed_count
            )
            all_valid_jobs.extend(valid_jobs)

        # ---- Step 5: Save all jobs to database ----
        logger.info("Saving %d total valid jobs to database", len(all_valid_jobs))

        for job in all_valid_jobs:
            job_dict = job.model_dump() if hasattr(job, "model_dump") else job.dict()
            result_status = upsert_job(conn, job_dict)

            if result_status == "inserted":
                jobs_new += 1
            elif result_status == "skipped":
                jobs_skipped += 1
            else:
                errors += 1

        # ---- Step 6: Determine status ----
        if errors == 0:
            status = "success"
        elif jobs_new > 0:
            status = "partial"
        else:
            status = "failed"

        logger.info(
            "Pipeline complete: found=%d, new=%d, skipped=%d, errors=%d, status=%s",
            jobs_found, jobs_new, jobs_skipped, errors, status
        )

    except Exception as e:
        logger.error("Pipeline crashed: %s", e, exc_info=True)
        status = "failed"

    finally:
        # ---- Update run log ----
        if conn and run_id:
            try:
                finish_run_log(conn, run_id, jobs_found, jobs_new, jobs_skipped, errors, status)
            except Exception as e:
                logger.error("Failed to update run log: %s", e)

        # ---- Send alert ----
        try:
            job_list = ""
            if conn:
                job_list = _format_job_list(conn, run_start_time)

            # Build profile summary
            profiles = config.get("search_profiles", []) if 'config' in dir() else []
            profile_names = ", ".join(p.get("name", "?") for p in profiles) if profiles else "default"

            message = (
                f"📊 **Pipeline Run Complete**\n"
                f"🕐 {datetime.now().strftime('%Y-%m-%d %H:%M')}\n"
                f"📂 Profiles: {profile_names}\n"
                f"🔍 Found: {jobs_found} | ✅ New: {jobs_new} | "
                f"⏭ Skipped: {jobs_skipped} | ❌ Errors: {errors}\n"
                f"📌 Status: {status}"
            )

            if job_list:
                message += f"\n\n**Companies & Skills (this run):**\n{job_list}"

            send_alert(message)
        except Exception as e:
            logger.error("Failed to send alert: %s", e)

        # ---- Close database ----
        if conn:
            try:
                close_connection(conn)
            except Exception as e:
                logger.error("Failed to close connection: %s", e)

    logger.info("Pipeline run finished.")


if __name__ == "__main__":
    main()
