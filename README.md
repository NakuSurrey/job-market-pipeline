# Job Market Intelligence Pipeline

A fully automated, configurable pipeline that scrapes job platforms daily, extracts skills using NLP, stores clean data in a cloud PostgreSQL database, alerts on status, and displays live analytics on a public dashboard.

## Setup

```bash
# 1. Clone the repo
git clone <your-repo-url>
cd job-market-pipeline

# 2. Create and activate virtual environment
python -m venv venv
source venv/bin/activate        # Mac/Linux
# venv\Scripts\activate         # Windows

# 3. Install dependencies
pip install -r requirements.txt

# 4. Download spaCy language model
python -m spacy download en_core_web_sm

# 5. Create .env file with your credentials (see .env.example)
cp .env.example .env
# Edit .env with your database and webhook credentials

# 6. Edit config.yaml with your search preferences

# 7. Run the pipeline
python main.py
```

## Configuration

Edit `config.yaml` to change what the pipeline searches for — no code changes needed.

## Project Structure

```
job-market-pipeline/
├── config.yaml              ← Your search preferences
├── main.py                  ← Orchestrator (runs everything)
├── requirements.txt         ← Python dependencies
├── .gitignore               ← Files Git should ignore
├── .env                     ← Secrets (NEVER on GitHub)
├── src/
│   ├── __init__.py          ← Makes src a Python package
│   ├── config_loader.py     ← Reads config + secrets
│   ├── scraper.py           ← Stealth web extraction
│   ├── processor.py         ← NLP skill extraction + validation
│   ├── db.py                ← Database operations
│   └── alerter.py           ← Discord/Telegram alerts
├── skill_dicts/
│   ├── web_dev.yaml         ← Skills for web dev jobs
│   ├── data_science.yaml    ← Skills for data/ML jobs
│   └── research.yaml        ← Skills for PhD/research
├── logs/
│   └── pipeline.log
└── tests/
    └── test_processor.py
```
