# dispatcher/ticket_creator.py
"""
Auto-creates incident tickets in ServiceNow or Jira for CRITICAL priority alerts.
Only one backend is used per run — determined by which config block is populated.
"""
import logging
from typing import Dict, Optional

import requests
from requests.auth import HTTPBasicAuth

from triage.rule_engine import Priority, TriageResult

logger = logging.getLogger(__name__)

# ServiceNow urgency / impact mappings
_SNOW_PRIORITY_MAP = {
    Priority.CRITICAL: {"urgency": "1", "impact": "1"},
    Priority.HIGH:     {"urgency": "2", "impact": "2"},
    Priority.MEDIUM:   {"urgency": "3", "impact": "3"},
}


class TicketCreator:
    """
    Creates incident tickets in ServiceNow or Jira.
    Pass the relevant config dict; whichever has a non-empty instance_url / base_url
    is used.  If both are configured, ServiceNow takes precedence.
    """

    def __init__(self, servicenow_config: Dict = None, jira_config: Dict = None):
        self._snow = servicenow_config or {}
        self._jira = jira_config or {}

    def create_ticket(self, email: Dict, triage: TriageResult) -> Optional[str]:
        """
        Create a ticket for CRITICAL / HIGH alerts.
        Returns the ticket URL/ID on success, None otherwise.
        """
        if triage.priority not in (Priority.CRITICAL, Priority.HIGH):
            return None

        if self._snow.get("instance_url"):
            return self._create_snow_ticket(email, triage)
        if self._jira.get("base_url"):
            return self._create_jira_ticket(email, triage)

        logger.debug("No ticket backend configured — skipping ticket creation")
        return None

    # ── ServiceNow ────────────────────────────────────────────────────────

    def _create_snow_ticket(self, email: Dict, triage: TriageResult) -> Optional[str]:
        instance_url = self._snow["instance_url"].rstrip("/")
        url = f"{instance_url}/api/now/table/{self._snow.get('table', 'incident')}"

        mapping = _SNOW_PRIORITY_MAP.get(triage.priority, {"urgency": "3", "impact": "3"})

        payload = {
            "short_description":   f"[SAP Alert] {email['subject'][:160]}",
            "description": (
                f"Category: {triage.category}\n"
                f"Recommended Action: {triage.action_required}\n"
                f"SLA Risk: {triage.sla_breach_risk}\n"
                f"Confidence: {round(triage.confidence * 100)}%\n\n"
                f"--- Original Email ---\n"
                f"From: {email['sender']}\n"
                f"Subject: {email['subject']}\n\n"
                f"{email['body'][:1000]}"
            ),
            "category":   "Software",
            "subcategory": "SAP",
            "urgency":    mapping["urgency"],
            "impact":     mapping["impact"],
        }

        try:
            resp = requests.post(
                url,
                json=payload,
                auth=HTTPBasicAuth(self._snow["username"], self._snow["password"]),
                headers={"Content-Type": "application/json", "Accept": "application/json"},
                timeout=10,
            )
            resp.raise_for_status()
            sys_id = resp.json()["result"]["sys_id"]
            ticket_url = f"{instance_url}/nav_to.do?uri=incident.do?sys_id={sys_id}"
            logger.info(f"ServiceNow ticket created: {ticket_url}")
            return ticket_url
        except requests.RequestException as e:
            logger.error(f"ServiceNow ticket creation failed: {e}")
            return None

    # ── Jira ──────────────────────────────────────────────────────────────

    def _create_jira_ticket(self, email: Dict, triage: TriageResult) -> Optional[str]:
        base_url = self._jira["base_url"].rstrip("/")
        url = f"{base_url}/rest/api/3/issue"

        priority_name = {
            Priority.CRITICAL: "Highest",
            Priority.HIGH:     "High",
            Priority.MEDIUM:   "Medium",
        }.get(triage.priority, "Medium")

        payload = {
            "fields": {
                "project":   {"key": self._jira.get("project", "SAP")},
                "summary":   f"[SAP Alert] {email['subject'][:255]}",
                "issuetype": {"name": "Bug"},
                "priority":  {"name": priority_name},
                "description": {
                    "type":    "doc",
                    "version": 1,
                    "content": [{
                        "type":    "paragraph",
                        "content": [{
                            "type": "text",
                            "text": (
                                f"Category: {triage.category}\n"
                                f"Action: {triage.action_required}\n"
                                f"SLA Risk: {triage.sla_breach_risk}\n\n"
                                f"From: {email['sender']}\n"
                                f"{email['body'][:800]}"
                            ),
                        }],
                    }],
                },
            }
        }

        try:
            resp = requests.post(
                url,
                json=payload,
                auth=HTTPBasicAuth(self._jira["email"], self._jira["api_token"]),
                headers={"Content-Type": "application/json"},
                timeout=10,
            )
            resp.raise_for_status()
            issue_key = resp.json()["key"]
            ticket_url = f"{base_url}/browse/{issue_key}"
            logger.info(f"Jira ticket created: {ticket_url}")
            return ticket_url
        except requests.RequestException as e:
            logger.error(f"Jira ticket creation failed: {e}")
            return None
