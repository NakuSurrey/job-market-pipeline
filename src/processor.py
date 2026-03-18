# src/processor.py
# ============================================================
# Phase 3: NLP Processing, Validation & Skill Extraction
# ============================================================

import re
import os
import logging
from datetime import date, datetime
from typing import Optional, List

import yaml
import spacy
from bs4 import BeautifulSoup
from pydantic import BaseModel, field_validator, ValidationError

from src.scraper import fetch_page

logger = logging.getLogger(__name__)


# ---- Pydantic Model ----

class JobRecord(BaseModel):
    job_id: str
    title: str
    company: str
    location: Optional[str] = None
    search_type: Optional[str] = None
    description: Optional[str] = None
    skills: List[str] = []
    date_posted: Optional[date] = None
    job_url: Optional[str] = None
    
    @field_validator("title", "company")
    @classmethod
    def must_not_be_empty(cls, v, info):
        if not v or not v.strip():
            raise ValueError(f"{info.field_name} cannot be empty")
        return v.strip()
    
    @field_validator("skills", mode="before")
    @classmethod
    def ensure_skills_list(cls, v):
        if v is None:
            return []
        if isinstance(v, str):
            return [v]
        return v
    
    @field_validator("date_posted", mode="before")
    @classmethod
    def parse_date(cls, v):
        if v is None or v == "":
            return None
        if isinstance(v, date):
            return v
        if isinstance(v, str):
            try:
                return datetime.strptime(v, "%Y-%m-%d").date()
            except ValueError:
                logger.warning(f"Unparseable date: '{v}' — storing as None")
                return None
        return None


# ---- spaCy Model (Lazy Loaded) ----

_nlp = None

def _get_nlp():
    global _nlp
    if _nlp is None:
        try:
            _nlp = spacy.load("en_core_web_sm")
            logger.info("spaCy model 'en_core_web_sm' loaded successfully")
        except OSError:
            logger.error(
                "spaCy model not found. Install it with: "
                "python -m spacy download en_core_web_sm"
            )
            raise
    return _nlp


# ---- Skill Dictionary ----

def load_skill_dictionary(config):
    """
    Reads the skill dictionary name from config,
    builds the file path, and loads the skills into a synonym map.
    """
    dict_name = config.get("skill_dictionary", "web_dev")
    path = f"skill_dicts/{dict_name}.yaml"
    
    if not os.path.exists(path):
        available = [f for f in os.listdir("skill_dicts/") if f.endswith(".yaml")]
        logger.error(f"Skill dictionary '{dict_name}' not found. Available: {available}")
        raise FileNotFoundError(f"No skill dictionary named '{dict_name}'.")
    
    with open(path, "r") as file:
        skill_data = yaml.safe_load(file)
    
    synonym_map = build_synonym_map(skill_data)
    logger.info(f"Loaded skill dictionary '{dict_name}' with {len(synonym_map)} entries")
    return synonym_map


def build_synonym_map(skill_data):
    """
    Builds a lowercased synonym → canonical name mapping.
    Example: {"reactjs": "React", "react.js": "React", "react": "React"}
    """
    synonym_map = {}
    for skill in skill_data.get("skills", []):
        canonical = skill["name"]
        synonym_map[canonical.lower()] = canonical
        for syn in skill.get("synonyms", []):
            synonym_map[syn.lower()] = canonical
    return synonym_map


# ---- Skill Extraction ----

def extract_skills(description, synonym_map):
    """
    Two-layer NLP skill extraction:
    Layer 1: Dictionary matching with word-boundary regex (precise)
    Layer 2: spaCy NER for supplementary discovery (flexible)
    Returns sorted list of canonical skill names.
    """
    if not description:
        return []
    
    found_skills = set()
    desc_lower = description.lower()
    
    # Layer 1: Dictionary matching
    for synonym, canonical in synonym_map.items():
        pattern = r'\b' + re.escape(synonym) + r'\b'
        if re.search(pattern, desc_lower):
            found_skills.add(canonical)
    
    # Layer 2: spaCy NER (supplementary)
    try:
        nlp = _get_nlp()
        doc = nlp(description[:5000])
        for ent in doc.ents:
            ent_lower = ent.text.lower().strip()
            if ent_lower in synonym_map:
                found_skills.add(synonym_map[ent_lower])
    except Exception as e:
        logger.warning(f"spaCy processing failed (dictionary results preserved): {e}")
    
    result = sorted(found_skills)
    logger.debug(f"Extracted {len(result)} skills: {result}")
    return result


# ---- Job Description Fetching ----

def fetch_job_description(job_url):
    """
    Fetches the full job description from a job's detail page.
    Uses the same stealth fetch_page from scraper.
    """
    if not job_url:
        return None
    
    html = fetch_page(job_url)
    if not html:
        return None
    
    soup = BeautifulSoup(html, "html.parser")
    
    # Try multiple selectors (LinkedIn changes these)
    description_div = soup.find("div", class_="show-more-less-html__markup")
    if not description_div:
        description_div = soup.find("div", class_="description__text")
    if not description_div:
        description_div = soup.find("section", class_="description")
    
    if not description_div:
        logger.warning(f"No description found at {job_url}")
        return None
    
    return description_div.get_text(separator=" ", strip=True)


# ---- Main Processing Function ----

def process_jobs(raw_jobs, config):
    """
    Processes raw job dicts: fetches descriptions, extracts skills,
    validates with Pydantic, returns clean records.
    """
    synonym_map = load_skill_dictionary(config)
    
    valid_jobs = []
    failed_count = 0
    total_skills = 0
    
    logger.info(f"Processing {len(raw_jobs)} raw jobs...")
    
    for i, raw_job in enumerate(raw_jobs, 1):
        try:
            # Fetch full job description
            description = fetch_job_description(raw_job.get("job_url"))
            raw_job["description"] = description
            
            # Extract skills using two-layer NLP
            skills = extract_skills(description, synonym_map)
            raw_job["skills"] = skills
            total_skills += len(skills)
            
            # Validate with Pydantic
            job_record = JobRecord(**raw_job)
            valid_jobs.append(job_record.model_dump())
            
            if i % 10 == 0:
                logger.info(f"Processed {i}/{len(raw_jobs)} jobs...")
        
        except ValidationError as e:
            failed_count += 1
            logger.warning(
                f"Validation failed for job '{raw_job.get('title', 'unknown')}' "
                f"at '{raw_job.get('company', 'unknown')}': {e}"
            )
            continue
        
        except Exception as e:
            failed_count += 1
            logger.error(
                f"Unexpected error processing job "
                f"'{raw_job.get('title', 'unknown')}': {e}"
            )
            continue
    
    logger.info(
        f"Processing complete. "
        f"Valid: {len(valid_jobs)} | Failed: {failed_count} | "
        f"Total skills extracted: {total_skills}"
    )
    
    return {
        "valid_jobs": valid_jobs,
        "failed_count": failed_count,
        "total_skills": total_skills,
    }
