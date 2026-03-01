# config/settings.py
# All configuration & credentials — copy .env.example and fill in your values.
# Never commit real credentials to source control.

import os
from dotenv import load_dotenv

load_dotenv()

CONFIG = {
    "email": {
        "imap_host":      os.getenv("IMAP_HOST", "outlook.office365.com"),
        "imap_port":      int(os.getenv("IMAP_PORT", "993")),
        "email_username": os.getenv("EMAIL_USERNAME", "your-email@company.com"),
        "email_password": os.getenv("EMAIL_PASSWORD", "YOUR_APP_PASSWORD"),
        "folder":         os.getenv("EMAIL_FOLDER", "INBOX"),
    },
    "openai_api_key":  os.getenv("OPENAI_API_KEY", "sk-..."),
    "openai_model":    os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
    "slack_webhook":   os.getenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/..."),

    # Optional: ServiceNow ticket creation
    "servicenow": {
        "instance_url": os.getenv("SNOW_INSTANCE_URL", ""),
        "username":     os.getenv("SNOW_USERNAME", ""),
        "password":     os.getenv("SNOW_PASSWORD", ""),
        "table":        os.getenv("SNOW_TABLE", "incident"),
    },

    # Optional: Jira ticket creation
    "jira": {
        "base_url":  os.getenv("JIRA_BASE_URL", ""),
        "email":     os.getenv("JIRA_EMAIL", ""),
        "api_token": os.getenv("JIRA_API_TOKEN", ""),
        "project":   os.getenv("JIRA_PROJECT_KEY", "SAP"),
    },

    # Poll interval in minutes
    "poll_interval_minutes": int(os.getenv("POLL_INTERVAL_MINUTES", "2")),

    # Digest schedule (24h format)
    "digest_times": os.getenv("DIGEST_TIMES", "08:00,16:00").split(","),

    # Database path
    "db_path": os.getenv("DB_PATH", "data/alert_db.sqlite"),

    # Rules file path
    "rules_path": os.getenv("RULES_PATH", "config/sap_rules.yaml"),
}
