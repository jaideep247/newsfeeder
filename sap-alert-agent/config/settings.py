# config/settings.py
# All configuration & credentials — copy .env.example and fill in your values.
# Never commit real credentials to source control.

import os
from dotenv import load_dotenv

load_dotenv()

CONFIG = {
    # ── Email (IMAP) ──────────────────────────────────────────────────────────
    "email": {
        "imap_host":      os.getenv("IMAP_HOST", "outlook.office365.com"),
        "imap_port":      int(os.getenv("IMAP_PORT", "993")),
        "email_username": os.getenv("EMAIL_USERNAME", "your-email@company.com"),
        "email_password": os.getenv("EMAIL_PASSWORD", "YOUR_APP_PASSWORD"),
        "folder":         os.getenv("EMAIL_FOLDER", "INBOX"),
    },

    # ── AI (used only for ambiguous emails, ~15% of volume) ──────────────────
    "openai_api_key": os.getenv("OPENAI_API_KEY", "sk-..."),
    "openai_model":   os.getenv("OPENAI_MODEL", "gpt-4o-mini"),

    # ── Slack — paste your Incoming Webhook URL here ──────────────────────────
    # Create one at: https://api.slack.com/messaging/webhooks
    "slack_webhook": os.getenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/..."),

    # ── Scheduler ─────────────────────────────────────────────────────────────
    "poll_interval_minutes": int(os.getenv("POLL_INTERVAL_MINUTES", "2")),
    "digest_times":          os.getenv("DIGEST_TIMES", "08:00,16:00").split(","),

    # ── Storage ───────────────────────────────────────────────────────────────
    "db_path":    os.getenv("DB_PATH", "data/alert_db.sqlite"),
    "rules_path": os.getenv("RULES_PATH", "config/sap_rules.yaml"),
}
