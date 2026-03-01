# dispatcher/slack_notifier.py
import logging
import requests
from datetime import datetime
from typing import Dict

from triage.rule_engine import Priority, TriageResult

logger = logging.getLogger(__name__)


class SlackNotifier:
    """Sends formatted Slack/Teams alerts for CRITICAL and HIGH priority."""

    PRIORITY_EMOJI = {
        Priority.CRITICAL: "🚨",
        Priority.HIGH:     "🟠",
        Priority.MEDIUM:   "🟡",
        Priority.LOW:      "🟢",
    }

    PRIORITY_COLOR = {
        Priority.CRITICAL: "#FF0000",
        Priority.HIGH:     "#FF6600",
        Priority.MEDIUM:   "#FFD700",
        Priority.LOW:      "#00AA00",
    }

    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url

    def send_alert(self, email: Dict, triage: TriageResult) -> bool:
        """
        Send a rich Slack block message for CRITICAL / HIGH priority alerts.
        Returns True on success, False on failure.
        """
        if triage.priority not in (Priority.CRITICAL, Priority.HIGH):
            return False

        emoji    = self.PRIORITY_EMOJI[triage.priority]
        color    = self.PRIORITY_COLOR[triage.priority]
        sla_flag = "⏰ *SLA AT RISK*" if triage.sla_breach_risk else ""

        blocks = [
            {
                "type": "header",
                "text": {
                    "type": "plain_text",
                    "text": f"{emoji} {triage.priority} SAP Alert",
                },
            },
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*Category:*\n{triage.category}"},
                    {"type": "mrkdwn", "text": f"*Received:*\n{datetime.now().strftime('%H:%M:%S')}"},
                    {"type": "mrkdwn", "text": f"*Subject:*\n{email['subject'][:100]}"},
                    {"type": "mrkdwn", "text": f"*From:*\n{email['sender']}"},
                ],
            },
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*Recommended Action:*\n```{triage.action_required}```",
                },
            },
        ]

        if sla_flag:
            blocks.append({
                "type": "section",
                "text": {"type": "mrkdwn", "text": sla_flag},
            })

        blocks += [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": (
                        f"*SAP Details:* "
                        f"SID: `{triage.extracted_info.get('system_id', 'N/A')}` | "
                        f"Error: `{triage.extracted_info.get('error_code', 'N/A')}` | "
                        f"Job: `{triage.extracted_info.get('job_name', 'N/A')}`"
                    ),
                },
            },
            {"type": "divider"},
        ]

        payload = {
            "attachments": [{"color": color, "blocks": blocks}]
        }

        try:
            resp = requests.post(self.webhook_url, json=payload, timeout=5)
            resp.raise_for_status()
            return True
        except requests.RequestException as e:
            logger.error(f"Slack notification failed: {e}")
            return False
