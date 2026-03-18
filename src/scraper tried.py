# src/scraper.py
# ============================================================
# Phase 2: Stealth Job Extraction from LinkedIn
# ============================================================

from curl_cffi import requests as crl
from bs4 import BeautifulSoup
from urllib.parse import urlencode
import re
import time
import random
import logging
import os

logger = logging.getLogger(__name__)


# ---- Translation Maps ----

EXPERIENCE_MAP = {
    "internship": "1",
    "entry": "2",
    "mid": "3",
    "senior": "4",
}

JOB_TYPE_MAP = {
    "internship": "I",
    "fulltime": "F",
    "contract": "C",
    "parttime": "P",
}

WORK_MODE_MAP = {
    "remote": "2",
    "onsite": "1",
    "hybrid": "3",
}


# def build_search_url(config, page=0):
#     """
#     Builds a LinkedIn search URL from config values.
#     Translates human-readable config into LinkedIn's internal parameters.
#     """
#     base = "https://www.linkedin.com/jobs/search/"

#     keywords = config.get("keywords", [])
#     if isinstance(keywords, list):
#         keywords = " ".join(keywords)

#     params = {
#         "keywords": keywords,
#         "location": config.get("location", ""),
#         "start": page * 25,
#     }

#     search_type = config.get("search_type", "")
#     if search_type in EXPERIENCE_MAP:
#         params["f_E"] = EXPERIENCE_MAP[search_type]
#     if search_type in JOB_TYPE_MAP:
#         params["f_JT"] = JOB_TYPE_MAP[search_type]

#     job_type = config.get("job_type", "any")
#     if job_type in WORK_MODE_MAP:
#         params["f_WT"] = WORK_MODE_MAP[job_type]

#     url = base + "?" + urlencode(params)
#     logger.debug(f"Built URL: {url}")
#     return url

def build_search_url(config, page=0):
    base = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"

    keywords = config.get("keywords", [])
    if isinstance(keywords, list):
        keywords = " ".join(keywords)

    params = {
        "keywords": keywords,
        "location": config.get("location", ""),
        "start": page * 25,
        "trk": "public_jobs_jobs-search-bar_search-submit",
    }

    search_type = config.get("search_type", "")
    if search_type in EXPERIENCE_MAP:
        params["f_E"] = EXPERIENCE_MAP[search_type]
    if search_type in JOB_TYPE_MAP:
        params["f_JT"] = JOB_TYPE_MAP[search_type]

    job_type = config.get("job_type", "any")
    if job_type in WORK_MODE_MAP:
        params["f_WT"] = WORK_MODE_MAP[job_type]

    url = base + "?" + urlencode(params)
    logger.debug(f"Built URL: {url}")
    return url
# ```

# **What changed and why — line by line:**

# **Change 1 — the `base` URL:**
# ```
# OLD: "https://www.linkedin.com/jobs/search/"
# NEW: "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"


def fetch_page(url, retries=3):
    """
    Fetches a single URL with Chrome TLS impersonation.
    Returns raw HTML string or None on failure.
    Implements retry with backoff and jitter.
    """
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
    }

    for attempt in range(1, retries + 1):
        try:
            delay = random.uniform(2, 5)
            logger.debug(f"Waiting {delay:.1f}s before request (attempt {attempt}/{retries})")
            time.sleep(delay)

            response = crl.get(
                url,
                headers=headers,
                impersonate="chrome",
                timeout=30,
            )

            if response.status_code == 429:
                wait_time = 60 * attempt
                logger.warning(f"Rate limited (429). Waiting {wait_time}s before retry...")
                time.sleep(wait_time)
                continue

            if response.status_code != 200:
                logger.warning(f"Unexpected status {response.status_code} on attempt {attempt}")
                continue

            logger.info(f"Page fetched successfully (attempt {attempt})")
            return response.text

        except Exception as e:
            logger.error(f"Request exception on attempt {attempt}: {e}")
            if attempt < retries:
                backoff = 10 * attempt
                logger.debug(f"Backing off {backoff}s before next attempt")
                time.sleep(backoff)

    logger.error(f"All {retries} attempts failed for: {url}")
    return None


def _extract_text(element, selectors):
    """
    Tries multiple CSS selectors in order and returns the first match's text.
    DRY helper — avoids repeating fallback logic for every field.
    Leading underscore = private/internal function.
    """
    for tag, attrs in selectors:
        found = element.find(tag, **attrs)
        if found and found.get_text(strip=True):
            return found.get_text(strip=True)
    return None


def extract_single_card(card):
    """
    Extracts job data from a single HTML job card.
    Returns a dict if successful, None if required fields are missing.
    """
    title = _extract_text(card, [
        ("h3", {"class_": "base-search-card__title"}),
        ("span", {"class_": "job-title-text"}),
        ("h3", {"class_": "job-card-list__title"}),
        ("a", {"class_": "job-card-list__title--link"}),
    ])

    if not title:
        logger.debug("Skipping card — no title found")
        return None

    company = _extract_text(card, [
        ("h4", {"class_": "base-search-card__subtitle"}),
        ("span", {"class_": "company-name-text"}),
        ("a", {"class_": "job-card-container__company-name"}),
        ("a", {"class_": "hidden-nested-link"}),
    ])

    if not company:
        logger.debug(f"Skipping card — no company found for '{title}'")
        return None

    location = _extract_text(card, [
        ("span", {"class_": "job-search-card__location"}),
        ("span", {"class_": "job-card-container__metadata-item"}),
        ("div", {"class_": "base-search-card__metadata"}),
    ])

    date_posted = None
    time_tag = card.find("time")
    if time_tag and time_tag.get("datetime"):
        date_posted = time_tag["datetime"]

    job_id = None
    job_url = None

    link = card.find("a", class_="base-card__full-link")
    if not link:
        link = card.find("a", href=re.compile(r"/jobs/view/"))

    if link and link.get("href"):
        job_url = link["href"].split("?")[0]
        id_match = re.search(r"/jobs/view/(\d+)", job_url)
        if id_match:
            job_id = id_match.group(1)

    if not job_id:
        logger.debug(f"Skipping card — no job ID found for '{title}' at '{company}'")
        return None

    return {
        "job_id": job_id,
        "title": title.strip(),
        "company": company.strip(),
        "location": location.strip() if location else None,
        "date_posted": date_posted,
        "job_url": job_url,
    }


def parse_job_cards(html):
    """
    Parses full HTML page and extracts all job cards.
    Uses fallback selectors for finding card containers.
    Each card is parsed independently (fault isolation).
    """
    # soup = BeautifulSoup(html, "html.parser")

    # job_cards = soup.find_all("div", class_="base-search-card")

    # if not job_cards:
    #     job_cards = soup.find_all("div", attrs={"data-entity-urn": True})

    # if not job_cards:
    #     job_cards = soup.find_all("li", class_=re.compile(r"job"))

    # if not job_cards:
    #     logger.warning("No job cards found in HTML — structure may have changed.")
    #     return []
    
    # def parse_job_cards(html):
    soup = BeautifulSoup(html, "html.parser")

    # Strategy 1: Guest API returns <li> elements at top level
    # Each <li> contains a div.base-search-card with all the job data
    job_cards = soup.find_all("div", class_="base-search-card")

    # Strategy 2: Some responses use "job-search-card" instead
    if not job_cards:
        job_cards = soup.find_all("div", class_="job-search-card")

    # Strategy 3: Look for any div with a data-entity-urn (unique job identifier)
    if not job_cards:
        job_cards = soup.find_all("div", attrs={"data-entity-urn": True})

    # Strategy 4: Fall back to <li> elements containing job links
    if not job_cards:
        all_lis = soup.find_all("li")
        job_cards = [
            li for li in all_lis
            if li.find("a", href=re.compile(r"/jobs/view/"))
        ]

    if not job_cards:
        logger.warning("No job cards found in HTML — structure may have changed.")
        # Save debug HTML for inspection
        debug_path = os.path.join("logs", "debug_page.html")
        try:
            with open(debug_path, "w", encoding="utf-8") as f:
                f.write(html[:5000])
            logger.info(f"First 5000 chars of HTML saved to {debug_path}")
        except Exception:
            pass
        return []

    logger.info(f"Found {len(job_cards)} raw job cards on page")

    jobs = []
    parse_failures = 0

    for card in job_cards:
        try:
            job = extract_single_card(card)
            if job:
                jobs.append(job)
        except Exception as e:
            parse_failures += 1
            logger.warning(f"Failed to parse a job card: {e}")
            continue

    if parse_failures > 0:
        logger.warning(f"{parse_failures} cards failed to parse")

    logger.info(f"Successfully extracted {len(jobs)}/{len(job_cards)} job cards")
    return jobs

    # logger.info(f"Found {len(job_cards)} raw job cards on page")

    # jobs = []
    # parse_failures = 0

    # for card in job_cards:
    #     try:
    #         job = extract_single_card(card)
    #         if job:
    #             jobs.append(job)
    #     except Exception as e:
    #         parse_failures += 1
    #         logger.warning(f"Failed to parse a job card: {e}")
    #         continue

    # if parse_failures > 0:
    #     logger.warning(f"{parse_failures} cards failed to parse")

    # logger.info(f"Successfully extracted {len(jobs)}/{len(job_cards)} job cards")
    # return jobs


def scrape_jobs(config):
    """
    Main scraping orchestrator.
    Builds URLs, fetches pages, parses cards, deduplicates within run.
    Returns list of unique job dicts.
    """
    max_pages = config.get("max_pages", 4)
    all_jobs = {}

    logger.info(
        f"Starting scrape: {config.get('search_type')} | "
        f"{config.get('keywords')} | {config.get('location')} | "
        f"max_pages={max_pages}"
    )

    for page in range(max_pages):
        url = build_search_url(config, page=page)
        logger.info(f"Fetching page {page + 1}/{max_pages}...")

        html = fetch_page(url)

        if html is None:
            logger.warning(f"Page {page + 1} failed — skipping to next page")
            continue

        jobs = parse_job_cards(html)

        if not jobs:
            logger.info(f"No jobs found on page {page + 1} — likely reached end of results")
            break

        for job in jobs:
            job["search_type"] = config.get("search_type")
            all_jobs[job["job_id"]] = job

        logger.info(
            f"Page {page + 1}: {len(jobs)} jobs extracted | "
            f"Running unique total: {len(all_jobs)}"
        )

    result = list(all_jobs.values())
    logger.info(f"Scrape complete. Total unique jobs: {len(result)}")
    return result
