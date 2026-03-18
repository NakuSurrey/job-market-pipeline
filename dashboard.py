# dashboard.py
# ============================================================
# Phase 5: Job Market Intelligence Dashboard (Polished)
# ============================================================
#
# PURPOSE:
#   Reads from the PostgreSQL database populated by the pipeline
#   and displays interactive Plotly charts, delta metrics, and tables.
#   This is the "glass-walled showroom" — the visible face of
#   everything Phases 1-4 built behind the scenes.
#
# HOW TO RUN:
#   streamlit run dashboard.py
#
# EXECUTION MODEL:
#   Streamlit re-runs this ENTIRE script on every user interaction.
#   Caching (cache_data) prevents expensive database queries from
#   repeating unnecessarily. Per-query connections avoid Supabase
#   idle timeout issues.
#
# CHANGES FROM PREVIOUS VERSION:
#   - Plotly Express replaces st.bar_chart / st.line_chart
#   - Horizontal bar charts for skills and locations
#   - Line chart with markers and unified hover
#   - Delta indicator on "New Today" metric (vs yesterday)
#   - New "Top Locations" chart section
#   - Per-query DB connections (Supabase idle timeout fix)
#   - Three-row layout: charts → locations → tables
#
# ============================================================

import streamlit as st
import pandas as pd
import psycopg2
import plotly.express as px
from dotenv import load_dotenv
import os

# ---- Load secrets ----
# Works in BOTH environments:
#   Local:  load_dotenv() reads .env file → os.getenv() finds it
#   Cloud:  no .env file (load_dotenv silently does nothing) →
#           os.getenv() finds it from Streamlit Cloud's secrets injection
#           Falls back to st.secrets if os.getenv returns None
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    try:
        DATABASE_URL = st.secrets["DATABASE_URL"]
    except (KeyError, FileNotFoundError):
        st.error("DATABASE_URL not found. Set it in .env (local) or Streamlit Cloud secrets.")
        st.stop()


# ============================================================
# DATABASE LAYER — Per-Query Connection + Cached Results
# ============================================================

@st.cache_data(ttl=3600)
def run_query(query):
    """
    Run a SQL query and return results as a pandas DataFrame.

    Opens a fresh connection per query, then closes it immediately.
    This avoids Supabase free-tier idle timeout (kills connections
    after ~30-60 seconds of inactivity).

    Results are cached for 1 hour (3600s). Since our pipeline runs
    daily, data changes at most once per day — 1 hour TTL means:
    - Users get fast interactions (cache hits)
    - Data refreshes within an hour of a pipeline run
    - Database gets hit at most once/hour per unique query

    The cache key is the exact query string — same SQL = cache hit,
    different SQL (e.g., new WHERE clause) = cache miss + fresh query.
    """
    conn = psycopg2.connect(DATABASE_URL)
    try:
        df = pd.read_sql(query, conn)
    finally:
        conn.close()
    return df


# ============================================================
# PAGE CONFIG — Must be the FIRST Streamlit call
# ============================================================

st.set_page_config(
    page_title="Job Market Dashboard",
    page_icon="📊",
    layout="wide",
)

st.title("📊 Job Market Intelligence Dashboard")


# ============================================================
# SUMMARY METRICS — The big numbers at the top
# ============================================================

total_jobs = run_query("SELECT COUNT(*) AS n FROM jobs")
today_jobs = run_query(
    "SELECT COUNT(*) AS n FROM jobs "
    "WHERE first_seen::date = CURRENT_DATE"
)
yesterday_jobs = run_query(
    "SELECT COUNT(*) AS n FROM jobs "
    "WHERE first_seen::date = CURRENT_DATE - INTERVAL '1 day'"
)
unique_companies = run_query(
    "SELECT COUNT(DISTINCT company) AS n FROM jobs"
)
unique_skills = run_query(
    "SELECT COUNT(DISTINCT skill) AS n FROM jobs, unnest(skills) AS skill"
)

today_count = int(today_jobs["n"][0])
yesterday_count = int(yesterday_jobs["n"][0])

col1, col2, col3, col4 = st.columns(4)
col1.metric("Total Jobs", int(total_jobs["n"][0]))
col2.metric(
    "New Today",
    today_count,
    delta=f"{today_count - yesterday_count} vs yesterday",
)
col3.metric("Companies", int(unique_companies["n"][0]))
col4.metric("Unique Skills", int(unique_skills["n"][0]))

st.divider()


# ============================================================
# SIDEBAR FILTERS — User controls that slice all chart data
# ============================================================

st.sidebar.header("🔍 Filters")

# Populate dropdown options from the database
all_locations = run_query(
    "SELECT DISTINCT location FROM jobs "
    "WHERE location IS NOT NULL ORDER BY location"
)
all_companies = run_query(
    "SELECT DISTINCT company FROM jobs ORDER BY company"
)

selected_location = st.sidebar.selectbox(
    "Location",
    options=["All"] + all_locations["location"].tolist(),
)

selected_company = st.sidebar.selectbox(
    "Company",
    options=["All"] + all_companies["company"].tolist(),
)

# ---- Build dynamic WHERE clause from filter selections ----
where_clauses = []
if selected_location != "All":
    where_clauses.append(f"location = '{selected_location}'")
if selected_company != "All":
    where_clauses.append(f"company = '{selected_company}'")

where_sql = "WHERE " + " AND ".join(where_clauses) if where_clauses else ""


# ============================================================
# CHARTS ROW — Top Skills (bar) + Jobs Over Time (line)
# ============================================================

chart_left, chart_right = st.columns(2)

# ---- Top Skills Bar Chart (Plotly) ----
with chart_left:
    st.subheader("🏆 Top 20 In-Demand Skills")
    top_skills = run_query(
        f"SELECT skill, COUNT(*) AS demand "
        f"FROM jobs, unnest(skills) AS skill "
        f"{where_sql} "
        f"GROUP BY skill "
        f"ORDER BY demand DESC "
        f"LIMIT 20"
    )
    if top_skills.empty:
        st.info("No data matches the current filters.")
    else:
        fig_skills = px.bar(
            top_skills,
            x="demand",
            y="skill",
            orientation="h",
            color="demand",
            color_continuous_scale="Viridis",
            labels={"demand": "Job Count", "skill": "Skill"},
        )
        fig_skills.update_layout(
            yaxis=dict(autorange="reversed"),
            showlegend=False,
            coloraxis_showscale=False,
            height=500,
            margin=dict(l=10, r=10, t=10, b=10),
        )
        st.plotly_chart(fig_skills, use_container_width=True)

# ---- Jobs Over Time Line Chart (Plotly) ----
with chart_right:
    st.subheader("📈 New Jobs Per Day")
    jobs_over_time = run_query(
        f"SELECT first_seen::date AS day, COUNT(*) AS new_jobs "
        f"FROM jobs "
        f"{where_sql} "
        f"GROUP BY day "
        f"ORDER BY day"
    )
    if jobs_over_time.empty:
        st.info("No data matches the current filters.")
    else:
        fig_time = px.line(
            jobs_over_time,
            x="day",
            y="new_jobs",
            markers=True,
            labels={"new_jobs": "New Jobs", "day": "Date"},
        )
        fig_time.update_traces(
            line=dict(width=3, color="#636EFA"),
            marker=dict(size=8),
        )
        fig_time.update_layout(
            height=500,
            margin=dict(l=10, r=10, t=10, b=10),
            hovermode="x unified",
        )
        st.plotly_chart(fig_time, use_container_width=True)


# ============================================================
# LOCATIONS ROW — Top Hiring Locations (full width)
# ============================================================

st.subheader("📍 Top Hiring Locations")
top_locations = run_query(
    f"SELECT location, COUNT(*) AS job_count "
    f"FROM jobs "
    f"WHERE location IS NOT NULL "
    f"{('AND ' + ' AND '.join(where_clauses)) if where_clauses else ''} "
    f"GROUP BY location "
    f"ORDER BY job_count DESC "
    f"LIMIT 10"
)

if top_locations.empty:
    st.info("No location data available.")
else:
    fig_locations = px.bar(
        top_locations,
        x="job_count",
        y="location",
        orientation="h",
        color="job_count",
        color_continuous_scale="Tealrose",
        labels={"job_count": "Job Count", "location": "Location"},
    )
    fig_locations.update_layout(
        yaxis=dict(autorange="reversed"),
        showlegend=False,
        coloraxis_showscale=False,
        height=400,
        margin=dict(l=10, r=10, t=10, b=10),
    )
    st.plotly_chart(fig_locations, use_container_width=True)

st.divider()


# ============================================================
# TABLES ROW — Top Companies + Pipeline Health
# ============================================================

table_left, table_right = st.columns(2)

# ---- Top Hiring Companies ----
with table_left:
    st.subheader("🏢 Top Hiring Companies")
    top_companies = run_query(
        f"SELECT company, COUNT(*) AS total_jobs "
        f"FROM jobs "
        f"{where_sql} "
        f"GROUP BY company "
        f"ORDER BY total_jobs DESC "
        f"LIMIT 10"
    )
    if top_companies.empty:
        st.info("No data matches the current filters.")
    else:
        st.dataframe(top_companies, use_container_width=True)

# ---- Pipeline Health (no filters — always shows all runs) ----
with table_right:
    st.subheader("🩺 Recent Pipeline Runs")
    health = run_query(
        "SELECT run_timestamp, status, jobs_found, jobs_new, errors "
        "FROM run_logs ORDER BY run_timestamp DESC LIMIT 10"
    )
    if health.empty:
        st.info("No pipeline runs recorded yet.")
    else:
        st.dataframe(health, use_container_width=True)


# ============================================================
# FOOTER
# ============================================================

st.divider()
st.caption(
    "Data collected by Job Market Intelligence Pipeline · "
    "Dashboard refreshes cached data every hour · "
    "Charts powered by Plotly"
)
