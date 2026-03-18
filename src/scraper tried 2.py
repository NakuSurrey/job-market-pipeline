# src/scraper.py
# ============================================================
# Phase 2: Stealth Job Extraction from LinkedIn
# ============================================================
# UPDATED: Switched from /jobs/search/ to the guest API endpoint
# /jobs-guest/jobs/api/seeMoreJobPostings/search
# which returns server-rendered HTML fragments (no JS needed).
# Added: login wall detection, short response detection,
# tiered fallback selectors, auto debug HTML dump.
# ============================================================

from curl_cffi import requests as crl
from bs4 import BeautifulSoup
from urllib.parse import urlencode
import re
import os
import time
import random
import logging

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


# ---- URL Builder ----

def build_search_url(config, page=0):
    # CHANGED: Using LinkedIn's guest API endpoint instead of /jobs/search/
    # This returns server-rendered HTML fragments — just the job cards,
    # no page shell, no JavaScript needed.
    base = "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"

    keywords = config.get("keywords", [])
    if isinstance(keywords, list):
        keywords = " ".join(keywords)

    params = {
        "keywords": keywords,
        "location": config.get("location", ""),
        "start": page * 25,
        # ADDED: trk parameter tells LinkedIn this request came from the
        # public job search bar — prevents login wall redirects.
        "trk": "public_jobs_jobs-search-bar_search-submit",
    }

    search_type = config.get("search_type", "")
    
    # if search_type in EXPERIENCE_MAP:
    #     params["f_E"] = EXPERIENCE_MAP[search_type]
    # if search_type in JOB_TYPE_MAP:
    #     params["f_JT"] = JOB_TYPE_MAP[search_type]

    if search_type in JOB_TYPE_MAP:
        params["f_JT"] = JOB_TYPE_MAP[search_type]
    elif search_type in EXPERIENCE_MAP:
        params["f_E"] = EXPERIENCE_MAP[search_type]
    
    job_type = config.get("job_type", "any")
    if job_type in WORK_MODE_MAP:
        params["f_WT"] = WORK_MODE_MAP[job_type]

    url = base + "?" + urlencode(params)
    logger.debug(f"Built URL: {url}")
    return url


# ---- HTTP Fetch Layer ----

def fetch_page(url, retries=3):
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

            html = response.text
            logger.info(
                f"Page fetched successfully (attempt {attempt}), "
                f"length={len(html)} chars"
            )

            # ADDED: Health check 1 — Login wall detection
            # LinkedIn sometimes returns 200 but the body is a login page.
            # We check for "login" in the first 2000 chars AND absence of
            # job links in first 5000 chars. Both must be true.
            if "login" in html[:2000].lower() and "jobs/view" not in html[:5000]:
                logger.warning("Response looks like a login wall — not job data")
                continue

            # ADDED: Health check 2 — Suspiciously short response
            # A single job card is ~300-500 chars. A page with 25 jobs
            # should be 8000+ chars. Under 500 means something is wrong.
            logger.warning(f"Response preview: {repr(html[:200])}")
            if len(html) < 500:
                logger.warning(
                    f"Suspiciously short response ({len(html)} chars) "
                    f"— may be empty or blocked"
                )
                continue

            return html

        except Exception as e:
            logger.error(f"Request exception on attempt {attempt}: {e}")
            if attempt < retries:
                backoff = 10 * attempt
                logger.debug(f"Backing off {backoff}s before next attempt")
                time.sleep(backoff)

    logger.error(f"All {retries} attempts failed for: {url}")
    return None


# ---- Extraction Helpers ----

def _extract_text(element, selectors):
    """Try multiple CSS selectors in priority order. Return first match."""
    for tag, attrs in selectors:
        found = element.find(tag, **attrs)
        if found and found.get_text(strip=True):
            return found.get_text(strip=True)
    return None


def extract_single_card(card):
    """Extract job data from a single job card element."""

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


# ---- HTML Parser ----

def parse_job_cards(html):
    """Parse job cards from HTML using tiered fallback selectors."""
    soup = BeautifulSoup(html, "html.parser")

    # Strategy 1: div with class "base-search-card"
    # This is the primary class used in LinkedIn's guest API response.
    # BeautifulSoup's class_ does token matching, so a div with classes
    # "base-card base-search-card job-search-card" still matches.
    job_cards = soup.find_all("div", class_="base-search-card")

    # Strategy 2: div with class "job-search-card"
    # Some LinkedIn responses use this class without base-search-card.
    if not job_cards:
        job_cards = soup.find_all("div", class_="job-search-card")

    # Strategy 3: div with data-entity-urn attribute
    # LinkedIn uses URNs like "urn:li:jobPosting:12345" for internal tracking.
    # More stable than class names because it's functional, not decorative.
    if not job_cards:
        job_cards = soup.find_all("div", attrs={"data-entity-urn": True})

    # Strategy 4: Content-based detection
    # Find any <li> that contains a link to /jobs/view/ — because no matter
    # how the page is styled, a job card will always link to a job posting.
    if not job_cards:
        all_lis = soup.find_all("li")
        job_cards = [
            li for li in all_lis
            if li.find("a", href=re.compile(r"/jobs/view/"))
        ]

    if not job_cards:
        logger.warning("No job cards found in HTML — structure may have changed.")
        # Auto-dump first 5000 chars for debugging
        debug_path = os.path.join("logs", "debug_page.html")
        try:
            os.makedirs("logs", exist_ok=True)
            with open(debug_path, "w", encoding="utf-8") as f:
                f.write(html[:5000])
            logger.info(f"First 5000 chars of HTML saved to {debug_path}")
        except Exception as dump_err:
            logger.debug(f"Could not save debug HTML: {dump_err}")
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


# ---- Main Orchestrator ----

def scrape_jobs(config):
    """Scrape multiple pages of job listings from LinkedIn."""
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
