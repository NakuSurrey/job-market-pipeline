# src/config_loader.py

import yaml
import os
from dotenv import load_dotenv


def load_config(config_path="config.yaml"):
    """
    Loads the YAML config file and injects environment secrets.
    
    WHY this function exists:
    - Single source of truth for all settings
    - Every other module calls this instead of reading files themselves
    - Secrets from .env are merged in here, so no module ever touches .env directly
    """
    
    # Step 1: Load secrets from .env file into environment variables
    load_dotenv()
    
    # Step 2: Read the YAML config
    with open(config_path, "r") as file:
        config = yaml.safe_load(file)
    
    # Step 3: Set defaults for anything the user forgot to write
    defaults = {
        "search_type": "fulltime",
        "keywords": [],
        "location": "Remote",
        "job_type": "any",
        "skill_dictionary": "web_dev",
        "platform": "linkedin",
        "max_pages": 4,
    }
    
    for key, default_value in defaults.items():
        if key not in config:
            config[key] = default_value
    
    # Step 4: Inject secrets from environment
    config["database"] = {
        "host": os.getenv("DB_HOST"),
        "port": os.getenv("DB_PORT", "5432"),
        "name": os.getenv("DB_NAME"),
        "user": os.getenv("DB_USER"),
        "password": os.getenv("DB_PASSWORD"),
    }
    config["webhook_url"] = os.getenv("WEBHOOK_URL")
    
    return config
