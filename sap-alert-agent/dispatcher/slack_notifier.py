# dispatcher/slack_notifier.py
import logging
import requests
from datetime import datetime
from typing import Dict, List, Tuple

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

    def send_digest(self, alerts: List[Tuple[dict, TriageResult]]) -> None:
        """
        Post a digest summary to Slack at the end of each digest window.
        Sends:
          1. One header/stats message
          2. A compact block per CRITICAL alert
          3. One condensed list for HIGH alerts
          4. One condensed list for MEDIUM alerts (subjects only)
        """
        critical = [(e, t) for e, t in alerts if t.priority == Priority.CRITICAL]
        high     = [(e, t) for e, t in alerts if t.priority == Priority.HIGH]
        medium   = [(e, t) for e, t in alerts if t.priority == Priority.MEDIUM]
        skipped  = sum(1 for _, t in alerts if t.priority == Priority.SKIP)
        timestamp = datetime.now().strftime("%d %b %Y %H:%M")

        # ── 1. Summary header ─────────────────────────────────────────────
        self._post({
            "blocks": [
                {
                    "type": "header",
                    "text": {"type": "plain_text", "text": f"📧 SAP Alert Digest — {timestamp}"},
                },
                {
                    "type": "section",
                    "fields": [
                        {"type": "mrkdwn", "text": f"*Total processed:*\n{len(alerts)}"},
                        {"type": "mrkdwn", "text": f"*🚨 Critical:*\n{len(critical)}"},
                        {"type": "mrkdwn", "text": f"*🟠 High:*\n{len(high)}"},
                        {"type": "mrkdwn", "text": f"*🟡 Medium:*\n{len(medium)}"},
                        {"type": "mrkdwn", "text": f"*⚪ Auto-archived:*\n{skipped}"},
                    ],
                },
                {"type": "divider"},
            ]
        })

        # ── 2. One block per CRITICAL alert ───────────────────────────────
        for email_data, triage in critical:
            sla = " ⏰ *SLA AT RISK*" if triage.sla_breach_risk else ""
            self._post({
                "attachments": [{
                    "color": "#FF0000",
                    "blocks": [
                        {
                            "type": "section",
                            "fields": [
                                {"type": "mrkdwn", "text": f"*🚨 CRITICAL{sla}*\n{email_data['subject'][:80]}"},
                                {"type": "mrkdwn", "text": f"*Category:*\n{triage.category}"},
                            ],
                        },
                        {
                            "type": "section",
                            "text": {
                                "type": "mrkdwn",
                                "text": f"*Action:* `{triage.action_required}`",
                            },
                        },
                    ],
                }]
            })

        # ── 3. Condensed HIGH list ─────────────────────────────────────────
        if high:
            lines = "\n".join(
                f"• *{e['subject'][:70]}* — _{t.category}_\n  `{t.action_required}`"
                for e, t in high[:20]          # cap at 20 to stay within Slack limits
            )
            suffix = f"\n_...and {len(high) - 20} more_" if len(high) > 20 else ""
            self._post({
                "attachments": [{
                    "color": "#FF6600",
                    "blocks": [{
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f"*🟠 HIGH — Action within 30 min ({len(high)})*\n\n{lines}{suffix}",
                        },
                    }],
                }]
            })

        # ── 4. Condensed MEDIUM list (subjects only) ───────────────────────
        if medium:
            lines = "\n".join(
                f"• {e['subject'][:80]}"
                for e, _ in medium[:30]
            )
            suffix = f"\n_...and {len(medium) - 30} more_" if len(medium) > 30 else ""
            self._post({
                "attachments": [{
                    "color": "#FFD700",
                    "blocks": [{
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f"*🟡 MEDIUM — Review within 2 hrs ({len(medium)})*\n\n{lines}{suffix}",
                        },
                    }],
                }]
            })

    # ── Internal helper ───────────────────────────────────────────────────────

    def _post(self, payload: dict) -> bool:
        """POST a payload to the Slack webhook. Returns True on success."""
        try:
            resp = requests.post(self.webhook_url, json=payload, timeout=5)
            resp.raise_for_status()
            return True
        except requests.RequestException as e:
            logger.error(f"Slack post failed: {e}")
            return False
