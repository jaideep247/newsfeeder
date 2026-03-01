# ingestion/email_parser.py
"""
Post-processing step that enriches raw email dicts with structured metadata
extracted from the email content before they enter the triage pipeline.
"""
import re
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Dict, Optional


# SAP system-level patterns for pre-triage enrichment
_SAP_SYSTEM_PATTERN = re.compile(
    r'\b(?:System|SID|Production|PRD|QAS|DEV)[:\s]+([A-Z0-9]{2,10})\b', re.I
)
_TRANSACTION_PATTERN = re.compile(
    r'\b(SM\d{2}|SE\d{2}|WE\d{2}|BD\d{2}|ST\d{2}|FB\d{2}|SXM\w+|STMS)\b'
)
_OBJECT_TYPE_PATTERN = re.compile(
    r'\b(IDoc|RFC|BAPI|ABAP|XI|PI|PO|CCMS|SolMan|BRF\+|WebService)\b', re.I
)


class EmailParser:
    """
    Enriches raw email dicts with derived, structured metadata so that the
    triage rule engine has richer inputs without touching business logic.
    """

    def enrich(self, raw_email: Dict) -> Dict:
        """
        Accepts a raw email dict (from EmailReader) and returns a new dict
        with extra fields added.  Original fields are preserved unchanged.
        """
        text = f"{raw_email.get('subject', '')} {raw_email.get('body', '')}"

        enriched = dict(raw_email)
        enriched["parsed_at"]         = datetime.utcnow().isoformat()
        enriched["received_dt"]       = self._parse_date(raw_email.get("received_at", ""))
        enriched["sender_domain"]     = self._extract_sender_domain(raw_email.get("sender", ""))
        enriched["sap_system_id"]     = self._find(text, _SAP_SYSTEM_PATTERN)
        enriched["sap_transactions"]  = _TRANSACTION_PATTERN.findall(text)
        enriched["sap_object_types"]  = list({m.upper() for m in _OBJECT_TYPE_PATTERN.findall(text)})
        enriched["subject_word_count"] = len(raw_email.get("subject", "").split())
        enriched["body_word_count"]    = len(raw_email.get("body", "").split())
        enriched["has_attachment_hint"] = self._check_attachment_hint(raw_email)
        return enriched

    # ── Private helpers ────────────────────────────────────────────────────

    def _parse_date(self, date_str: str) -> Optional[str]:
        """Parse RFC 2822 date string to ISO-8601."""
        try:
            return parsedate_to_datetime(date_str).isoformat()
        except Exception:
            return None

    def _extract_sender_domain(self, sender: str) -> str:
        """Return the domain portion of the sender address."""
        match = re.search(r'@([\w.\-]+)', sender)
        return match.group(1).lower() if match else ""

    def _find(self, text: str, pattern: re.Pattern) -> Optional[str]:
        m = pattern.search(text)
        return m.group(1) if m and m.lastindex else (m.group(0) if m else None)

    def _check_attachment_hint(self, raw_email: Dict) -> bool:
        """
        Heuristic: check raw headers for Content-Disposition attachment hints
        (actual MIME parsing happens in EmailReader; this is a fast header scan).
        """
        headers = raw_email.get("raw_headers", {})
        content_type = str(headers.get("Content-Type", ""))
        return "attachment" in content_type.lower() or "multipart/mixed" in content_type.lower()
