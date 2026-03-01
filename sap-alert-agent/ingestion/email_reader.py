# ingestion/email_reader.py
import imaplib
import email
import ssl
from datetime import datetime, timedelta
from typing import List, Dict, Optional
from email.header import decode_header
import logging

logger = logging.getLogger(__name__)


class EmailReader:
    """
    Connects to mailbox via IMAP.
    Fetches unread emails from last N minutes.
    """

    def __init__(self, config: dict):
        self.host     = config["imap_host"]        # e.g. outlook.office365.com
        self.port     = config.get("imap_port", 993)
        self.username = config["email_username"]
        self.password = config["email_password"]
        self.folder   = config.get("folder", "INBOX")
        self.conn: Optional[imaplib.IMAP4_SSL] = None

    def connect(self):
        """Establish secure IMAP connection."""
        context = ssl.create_default_context()
        self.conn = imaplib.IMAP4_SSL(self.host, self.port, ssl_context=context)
        self.conn.login(self.username, self.password)
        self.conn.select(self.folder)
        logger.info(f"Connected to mailbox: {self.username}")

    def disconnect(self):
        if self.conn:
            try:
                self.conn.logout()
            except Exception:
                pass
            self.conn = None

    def fetch_recent_emails(self, since_minutes: int = 5) -> List[Dict]:
        """
        Fetch emails received in last N minutes.
        Returns a structured list of email dicts.
        """
        since_time = datetime.utcnow() - timedelta(minutes=since_minutes)
        date_str   = since_time.strftime("%d-%b-%Y")

        status, messages = self.conn.search(
            None,
            f'(UNSEEN SINCE "{date_str}")'
        )

        if status != "OK" or not messages[0]:
            return []

        email_ids = messages[0].split()
        logger.info(f"Found {len(email_ids)} new emails to process")

        parsed_emails = []
        for eid in email_ids:
            try:
                parsed = self._fetch_and_parse(eid)
                if parsed:
                    parsed_emails.append(parsed)
            except Exception as e:
                logger.error(f"Failed to parse email {eid}: {e}")

        return parsed_emails

    def _fetch_and_parse(self, email_id: bytes) -> Optional[Dict]:
        """Fetch a single email and extract key fields."""
        status, data = self.conn.fetch(email_id, "(RFC822)")
        if status != "OK":
            return None

        raw = email.message_from_bytes(data[0][1])

        # Decode subject
        subject_parts = decode_header(raw.get("Subject", ""))
        subject = " ".join([
            part.decode(enc or "utf-8") if isinstance(part, bytes) else part
            for part, enc in subject_parts
        ])

        body = self._extract_body(raw)

        return {
            "email_id":    email_id.decode(),
            "subject":     subject.strip(),
            "sender":      raw.get("From", ""),
            "recipients":  raw.get("To", ""),
            "body":        body[:5000],          # Limit to 5 KB for processing
            "received_at": raw.get("Date", ""),
            "raw_headers": dict(raw.items()),
        }

    def _extract_body(self, msg) -> str:
        """Extract plain-text body from email (handles multipart)."""
        body = ""
        if msg.is_multipart():
            for part in msg.walk():
                if part.get_content_type() == "text/plain":
                    try:
                        body += part.get_payload(decode=True).decode(
                            part.get_content_charset() or "utf-8",
                            errors="replace",
                        )
                    except Exception:
                        pass
        else:
            try:
                body = msg.get_payload(decode=True).decode(
                    msg.get_content_charset() or "utf-8",
                    errors="replace",
                )
            except Exception:
                body = str(msg.get_payload())
        return body
