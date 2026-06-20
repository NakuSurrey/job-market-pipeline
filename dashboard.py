# dashboard.py
# ============================================================
# Job Market Intelligence Dashboard — V2
# ============================================================
# Category-based view: filter by Graduate / Entry / Internship / Mid
# Shows: job descriptions, employer requirements, companies hiring
# Connects via DATABASE_URL (Docker PostgreSQL or Supabase)
# ============================================================

import streamlit as st
import pandas as pd
import psycopg2
import plotly.express as px
from dotenv import load_dotenv
import os
import re

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL")

# ============================================================
# PAGE CONFIG — must be first Streamlit call
# ============================================================

st.set_page_config(
    page_title="Job Market Dashboard",
    page_icon="📊",
    layout="wide",
)

# ============================================================
# DATABASE CONNECTION
# ============================================================

if not DATABASE_URL:
    try:
        DATABASE_URL = st.secrets["DATABASE_URL"]
    except (KeyError, FileNotFoundError):
        st.error("DATABASE_URL not found. Set it as an environment variable or in Streamlit secrets.")
        st.stop()


@st.cache_data(ttl=3600)
def run_query(query, params=None):
    """Fresh connection per query, cache results for 1 hour."""
    conn = psycopg2.connect(DATABASE_URL)
    try:
        if params:
            df = pd.read_sql(query, conn, params=params)
        else:
            df = pd.read_sql(query, conn)
    finally:
        conn.close()
    return df


# ============================================================
# REQUIREMENTS EXTRACTION HELPER
# ============================================================

def extract_requirements(description):
    """
    Extracts the requirements/qualifications section from a job description.
    Looks for common section headers and grabs content until the next section.
    Returns None if no clear requirements section is found.
    """
    if not description:
        return None

    # Common headers that introduce requirements
    header_patterns = [
        r'requirements?\s*[:：\-\n]',
        r'qualifications?\s*[:：\-\n]',
        r'what\s+we\'?re\s+looking\s+for\s*[:：\-\n]?',
        r'what\s+you\'?ll\s+(?:need|bring)\s*[:：\-\n]?',
        r'about\s+you\s*[:：\-\n]?',
        r'who\s+you\s+are\s*[:：\-\n]?',
        r'essential\s+(?:skills|experience|criteria)\s*[:：\-\n]?',
        r'(?:must|should)\s+have\s*[:：\-\n]?',
        r'ideal\s+candidate\s*[:：\-\n]?',
        r'you\s+(?:will|should)\s+have\s*[:：\-\n]?',
        r'your\s+(?:skills|experience|background)\s*[:：\-\n]?',
        r'key\s+skills?\s*[:：\-\n]?',
        r'skills?\s+(?:and|&)\s+experience\s*[:：\-\n]?',
    ]

    # Patterns that typically END a requirements section
    end_patterns = r'(?:benefits?|what\s+we\s+offer|perks?|about\s+(?:us|the\s+company|the\s+team|the\s+role)|responsibilit|how\s+to\s+apply|salary|compensation|package|why\s+join|nice\s+to\s+have|desirable|bonus\s+(?:skills|points))\s*[:：\-\n]?'

    for header in header_patterns:
        pattern = re.compile(
            r'(?:^|\n)\s*(?:#+\s*)?' + header + r'\s*\n?(.*?)(?=\n\s*(?:#+\s*)?' + end_patterns + r'|\Z)',
            re.IGNORECASE | re.DOTALL
        )
        match = pattern.search(description)
        if match:
            text = match.group(1).strip()
            if len(text) > 30:
                return text[:2000]

    return None


# ============================================================
# TITLE
# ============================================================

st.title("📊 Job Market Intelligence Dashboard")
st.caption("Filter by category to explore what employers are looking for")

# ============================================================
# SIDEBAR — CATEGORY CHECKBOXES + FILTERS
# ============================================================

st.sidebar.header("🔍 Filters")

# Get available categories from database
try:
    categories_df = run_query(
        "SELECT DISTINCT search_type FROM jobs WHERE search_type IS NOT NULL ORDER BY search_type"
    )
    available_categories = categories_df["search_type"].tolist()
except Exception:
    available_categories = []

if not available_categories:
    st.warning("No job data found in the database. Run the pipeline first to populate data.")
    st.stop()

# Category checkboxes
st.sidebar.subheader("Job Category")
selected_categories = []
for cat in available_categories:
    display_name = {
        "internship": "🎓 Internship / Placement",
        "graduate": "🎯 Graduate Roles",
        "entry": "💼 Entry Level",
        "mid": "🚀 Mid Level",
    }.get(cat, cat.title())
    if st.sidebar.checkbox(display_name, value=True, key=f"cat_{cat}"):
        selected_categories.append(cat)

if not selected_categories:
    st.warning("Select at least one category from the sidebar.")
    st.stop()

# Location filter
locations_df = run_query(
    "SELECT DISTINCT location FROM jobs WHERE location IS NOT NULL AND search_type = ANY(%s) ORDER BY location",
    (selected_categories,)
)
location_options = ["All Locations"] + locations_df["location"].tolist()
selected_location = st.sidebar.selectbox("📍 Location", location_options)

# Build filter
if selected_location == "All Locations":
    location_filter = ""
    query_params = (selected_categories,)
else:
    location_filter = " AND location = %s"
    query_params = (selected_categories, selected_location)


# ============================================================
# SUMMARY METRICS
# ============================================================

base_where = f"WHERE search_type = ANY(%s){location_filter}"

total_jobs = run_query(f"SELECT COUNT(*) AS n FROM jobs {base_where}", query_params)
total_companies = run_query(f"SELECT COUNT(DISTINCT company) AS n FROM jobs {base_where}", query_params)
total_locations = run_query(f"SELECT COUNT(DISTINCT location) AS n FROM jobs {base_where}", query_params)

# Per-category counts
category_counts = run_query(
    f"SELECT search_type, COUNT(*) AS n FROM jobs {base_where} GROUP BY search_type ORDER BY n DESC",
    query_params
)

col1, col2, col3 = st.columns(3)
col1.metric("Total Jobs", int(total_jobs["n"].iloc[0]))
col2.metric("Companies", int(total_companies["n"].iloc[0]))
col3.metric("Locations", int(total_locations["n"].iloc[0]))

# Show per-category counts as small badges
if not category_counts.empty:
    badge_cols = st.columns(len(category_counts))
    for i, row in category_counts.iterrows():
        cat_emoji = {"internship": "🎓", "graduate": "🎯", "entry": "💼", "mid": "🚀"}.get(row["search_type"], "📋")
        badge_cols[i].metric(f"{cat_emoji} {row['search_type'].title()}", int(row["n"]))

st.divider()

# ============================================================
# TABS — Job Listings | Companies | Requirements Overview
# ============================================================

tab1, tab2, tab3 = st.tabs(["📋 Job Listings", "🏢 Companies", "📊 Requirements Overview"])

# ---- TAB 1: JOB LISTINGS ----
with tab1:
    # Search within results
    search_term = st.text_input("🔎 Search jobs by title, company, or keyword", "")

    search_filter = ""
    if search_term:
        search_filter = " AND (title ILIKE %s OR company ILIKE %s OR description ILIKE %s)"
        search_pattern = f"%{search_term}%"
        if selected_location == "All Locations":
            listing_params = (selected_categories, search_pattern, search_pattern, search_pattern)
        else:
            listing_params = (selected_categories, selected_location, search_pattern, search_pattern, search_pattern)
    else:
        listing_params = query_params

    jobs_df = run_query(
        f"""SELECT title, company, location, search_type, description, skills, date_posted
            FROM jobs {base_where}{search_filter}
            ORDER BY first_seen DESC
            LIMIT 100""",
        listing_params
    )

    if jobs_df.empty:
        st.info("No jobs match the current filters.")
    else:
        st.caption(f"Showing {len(jobs_df)} jobs (most recent first)")

        for idx, job in jobs_df.iterrows():
            cat_badge = {
                "internship": "🎓 Internship",
                "graduate": "🎯 Graduate",
                "entry": "💼 Entry",
                "mid": "🚀 Mid",
            }.get(job["search_type"], job["search_type"] or "")

            with st.expander(f"**{job['title']}** — {job['company']}  |  {job['location'] or 'N/A'}  |  {cat_badge}"):

                # Skills as tags
                skills = job["skills"]
                if skills and isinstance(skills, list) and len(skills) > 0:
                    st.markdown("**🛠 Skills Required:** " + "  •  ".join(skills))
                elif skills and isinstance(skills, str):
                    # Handle case where skills come as string representation
                    st.markdown(f"**🛠 Skills Required:** {skills}")

                if job["date_posted"]:
                    st.caption(f"📅 Posted: {job['date_posted']}")

                # Try to extract requirements section
                if job["description"]:
                    requirements = extract_requirements(job["description"])
                    if requirements:
                        st.markdown("**📋 What They're Looking For:**")
                        st.text(requirements[:1500])
                        st.divider()

                    st.markdown("**Full Description:**")
                    st.text(job["description"][:3000])
                else:
                    st.caption("No description available")


# ---- TAB 2: COMPANIES ----
with tab2:
    companies_df = run_query(
        f"""SELECT company, search_type, COUNT(*) AS job_count
            FROM jobs {base_where}
            GROUP BY company, search_type
            ORDER BY job_count DESC
            LIMIT 30""",
        query_params
    )

    if not companies_df.empty:
        fig = px.bar(
            companies_df,
            x="job_count",
            y="company",
            color="search_type",
            orientation="h",
            title="Top Companies Hiring — by Category",
            labels={"job_count": "Number of Jobs", "company": "", "search_type": "Category"},
            color_discrete_map={
                "internship": "#636EFA",
                "graduate": "#EF553B",
                "entry": "#00CC96",
                "mid": "#AB63FA",
            },
        )
        fig.update_layout(
            yaxis={"categoryorder": "total ascending"},
            height=max(400, len(companies_df) * 25),
            showlegend=True,
        )
        st.plotly_chart(fig, use_container_width=True)

        # Also show as table
        st.subheader("Company Details")
        company_summary = run_query(
            f"""SELECT company, COUNT(*) as total_jobs,
                       COUNT(DISTINCT search_type) as categories,
                       COUNT(DISTINCT location) as locations,
                       array_agg(DISTINCT search_type) as types
                FROM jobs {base_where}
                GROUP BY company
                ORDER BY total_jobs DESC
                LIMIT 20""",
            query_params
        )
        if not company_summary.empty:
            st.dataframe(company_summary, use_container_width=True, hide_index=True)
    else:
        st.info("No company data for selected filters.")


# ---- TAB 3: REQUIREMENTS OVERVIEW ----
with tab3:
    st.subheader("Most In-Demand Skills by Category")

    skills_df = run_query(
        f"""SELECT search_type, unnest(skills) AS skill, COUNT(*) AS demand
            FROM jobs {base_where}
            WHERE skills IS NOT NULL AND array_length(skills, 1) > 0
            GROUP BY search_type, skill
            ORDER BY demand DESC""",
        query_params
    )

    if not skills_df.empty:
        # Overall top skills
        overall_skills = skills_df.groupby("skill")["demand"].sum().sort_values(ascending=False).head(20)

        fig_skills = px.bar(
            overall_skills.reset_index(),
            x="demand",
            y="skill",
            orientation="h",
            title="Top 20 Most Demanded Skills (across selected categories)",
            labels={"demand": "Times Mentioned", "skill": ""},
            color="demand",
            color_continuous_scale="Viridis",
        )
        fig_skills.update_layout(
            yaxis={"categoryorder": "total ascending"},
            height=600,
            showlegend=False,
        )
        st.plotly_chart(fig_skills, use_container_width=True)

        # Per-category breakdown
        st.subheader("Skills Breakdown by Category")
        for cat in selected_categories:
            cat_skills = skills_df[skills_df["search_type"] == cat].head(10)
            if not cat_skills.empty:
                cat_emoji = {"internship": "🎓", "graduate": "🎯", "entry": "💼", "mid": "🚀"}.get(cat, "📋")
                st.markdown(f"**{cat_emoji} {cat.title()}** — Top skills:")
                skill_text = "  •  ".join(
                    f"{row['skill']} ({int(row['demand'])})"
                    for _, row in cat_skills.iterrows()
                )
                st.markdown(skill_text)
                st.caption("")
    else:
        st.info("No skill data for selected filters. Run the pipeline to extract skills from job descriptions.")


# ============================================================
# PIPELINE HEALTH (bottom)
# ============================================================

with st.expander("⚙️ Pipeline Health"):
    try:
        health_df = run_query(
            """SELECT run_timestamp, status, jobs_found, jobs_new, errors
               FROM run_logs
               ORDER BY run_timestamp DESC
               LIMIT 10"""
        )
        if health_df.empty:
            st.caption("No pipeline runs recorded yet.")
        else:
            st.dataframe(health_df, use_container_width=True, hide_index=True)
    except Exception as e:
        st.caption(f"Could not load pipeline health: {e}")
