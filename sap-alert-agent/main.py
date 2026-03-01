# main.py
"""
SAP Alert Intelligence Agent — main orchestrator.

Runs on a 2-minute poll cycle:
  1. Fetch recent emails via IMAP
  2. Enrich with EmailParser
  3. Triage with RuleEngine (fast, no API cost)
  4. Escalate ambiguous emails to AIClassifier (OpenAI)
  5. Score with PriorityScorer
  6. Dispatch CRITICAL/HIGH alerts to Slack
  7. Auto-create tickets for CRITICAL alerts
  8. Persist to SQLite
  9. Build and send HTML digest at configured times
"""
import logging
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import schedule
import time

# ── Path setup (allow running from any working directory) ──────────────────────
ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from config.settings import CONFIG
from ingestion.email_reader import EmailReader
from ingestion.email_parser import EmailParser
from triage.rule_engine import RuleEngine, Priority
from triage.ai_classifier import AIClassifier
from triage.priority_scorer import PriorityScorer
from dispatcher.slack_notifier import SlackNotifier
from dispatcher.digest_builder import DigestBuilder
from dispatcher.ticket_creator import TicketCreator

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(ROOT / "data" / "agent.log"),
    ],
)
logger = logging.getLogger(__name__)


class SAPAlertAgent:
    """Main orchestrator — runs every 2 minutes."""

    def __init__(self):
        self.email_reader  = EmailReader(CONFIG["email"])
        self.email_parser  = EmailParser()
        self.rule_engine   = RuleEngine(CONFIG["rules_path"])
        self.ai_classifier = AIClassifier(
            api_key=CONFIG["openai_api_key"],
            model=CONFIG.get("openai_model", "gpt-4o-mini"),
        )
        self.scorer        = PriorityScorer()
        self.slack         = SlackNotifier(CONFIG["slack_webhook"])
        self.digest        = DigestBuilder()
        self.ticket        = TicketCreator(
            servicenow_config=CONFIG.get("servicenow", {}),
            jira_config=CONFIG.get("jira", {}),
        )
        self.db            = self._init_db()
        self.daily_alerts  = []   # Buffer for digest

    # ── DB setup ──────────────────────────────────────────────────────────────

    def _init_db(self) -> sqlite3.Connection:
        db_path = ROOT / CONFIG["db_path"]
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(db_path, check_same_thread=False)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS alerts (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                email_id     TEXT UNIQUE,
                subject      TEXT,
                sender       TEXT,
                priority     TEXT,
                category     TEXT,
                action       TEXT,
                sla_risk     INTEGER,
                confidence   REAL,
                score        REAL,
                ticket_url   TEXT,
                processed_at TEXT
            )
        """)
        conn.commit()
        return conn

    # ── Main processing cycle ─────────────────────────────────────────────────

    def process_cycle(self):
        """Main processing cycle — invoked every N minutes by the scheduler."""
        logger.info("Starting email processing cycle...")

        try:
            self.email_reader.connect()
            raw_emails = self.email_reader.fetch_recent_emails(
                since_minutes=CONFIG["poll_interval_minutes"] + 1
            )
            self.email_reader.disconnect()
        except Exception as e:
            logger.error(f"Email fetch failed: {e}")
            return

        if not raw_emails:
            logger.info("No new emails")
            return

        for raw in raw_emails:
            try:
                if self._is_processed(raw["email_id"]):
                    continue

                # Enrich
                email = self.email_parser.enrich(raw)

                # Triage — Stage 1: fast rule engine
                triage = self.rule_engine.triage(email)

                # Triage — Stage 2: AI for ambiguous cases
                if triage.confidence < 0.6:
                    triage = self.ai_classifier.classify(email, triage)

                # Score for ranking within buckets
                scored = self.scorer.score(triage, email.get("received_at", ""))

                # Dispatch
                ticket_url = None
                if triage.priority in (Priority.CRITICAL, Priority.HIGH):
                    self.slack.send_alert(email, triage)
                    logger.warning(
                        f"{triage.priority}: {email['subject'][:60]} "
                        f"(score={scored.score}) → {triage.action_required}"
                    )

                if triage.priority == Priority.CRITICAL:
                    ticket_url = self.ticket.create_ticket(email, triage)

                # Persist and buffer
                self._save_alert(email, triage, scored.score, ticket_url)
                self.daily_alerts.append((email, triage))

            except Exception as e:
                logger.error(f"Error processing email {raw.get('email_id')}: {e}")

    # ── Digest ────────────────────────────────────────────────────────────────

    def send_digest(self):
        """Send daily digest at configured times."""
        if not self.daily_alerts:
            logger.info("Digest: no alerts to summarise")
            return

        html = self.digest.build_html_digest(self.daily_alerts)
        logger.info(f"Digest built: {len(self.daily_alerts)} alerts")

        # If SMTP config is provided, send it
        smtp_cfg = CONFIG.get("smtp", {})
        if smtp_cfg.get("host"):
            self.digest.send_via_smtp(
                alerts    = self.daily_alerts,
                smtp_host = smtp_cfg["host"],
                smtp_port = int(smtp_cfg.get("port", 587)),
                username  = smtp_cfg["username"],
                password  = smtp_cfg["password"],
                from_addr = smtp_cfg["from"],
                to_addrs  = smtp_cfg["to"],
            )
        else:
            # Fall back to writing digest to disk
            digest_path = ROOT / "data" / f"digest_{datetime.utcnow().strftime('%Y%m%d_%H%M')}.html"
            digest_path.write_text(html, encoding="utf-8")
            logger.info(f"Digest saved to {digest_path}")

        self.daily_alerts.clear()

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _is_processed(self, email_id: str) -> bool:
        cur = self.db.execute(
            "SELECT 1 FROM alerts WHERE email_id = ?", (email_id,)
        )
        return cur.fetchone() is not None

    def _save_alert(self, email: dict, triage, score: float, ticket_url=None):
        self.db.execute("""
            INSERT OR IGNORE INTO alerts
            (email_id, subject, sender, priority, category, action,
             sla_risk, confidence, score, ticket_url, processed_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            email["email_id"],
            email["subject"][:200],
            email["sender"],
            triage.priority,
            str(triage.category),
            triage.action_required,
            int(triage.sla_breach_risk),
            round(triage.confidence, 4),
            round(score, 2),
            ticket_url,
            datetime.utcnow().isoformat(),
        ))
        self.db.commit()


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Ensure data dir exists before FileHandler tries to write
    (ROOT / "data").mkdir(exist_ok=True)

    agent = SAPAlertAgent()
    logger.info("SAP Alert Agent started")

    poll = CONFIG["poll_interval_minutes"]
    schedule.every(poll).minutes.do(agent.process_cycle)

    for digest_time in CONFIG["digest_times"]:
        schedule.every().day.at(digest_time.strip()).do(agent.send_digest)

    # Run one cycle immediately on startup
    agent.process_cycle()

    while True:
        schedule.run_pending()
        time.sleep(30)
