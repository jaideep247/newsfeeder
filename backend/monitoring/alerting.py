"""
Webhook-based alerting for Slack and Microsoft Teams.

Design:
  - Both adapters share the same `Alert` dataclass.
  - Severity determines colour-coding (P1 = red, P2 = yellow, INFO = green).
  - Requests are made with `httpx` (already in requirements.txt).
  - Failures are logged but never re-raised so a dead webhook can't crash the agent.
  - Webhook URLs are read from environment variables as a security fallback:
        SLACK_WEBHOOK_URL  and  TEAMS_WEBHOOK_URL
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

# Severity → hex colour
_COLOURS = {"P1": "#FF0000", "P2": "#FFA500", "INFO": "#36A64F"}


@dataclass
class Alert:
    """Canonical alert payload shared by all adapters."""
    title: str
    message: str
    severity: str = "INFO"         # P1 | P2 | INFO
    job_name: str = ""
    entities: dict = field(default_factory=dict)   # extracted IDs from PatternExtractor
    occurred_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    @property
    def colour(self) -> str:
        return _COLOURS.get(self.severity, "#36A64F")

    @property
    def emoji(self) -> str:
        return {"P1": ":red_circle:", "P2": ":large_yellow_circle:"}.get(
            self.severity, ":large_green_circle:"
        )


class SlackAlerter:
    """
    Posts alerts to a Slack Incoming Webhook.

    Parameters
    ----------
    webhook_url   : Full Slack webhook URL.  Falls back to $SLACK_WEBHOOK_URL.
    channel       : Target channel (informational; webhook determines channel).
    min_severity  : Minimum level to actually send ('P1', 'P2', 'INFO').
    """

    _SEVERITY_RANK = {"P1": 3, "P2": 2, "INFO": 1}

    def __init__(
        self,
        webhook_url: str = "",
        channel: str = "#newsfeeder-alerts",
        min_severity: str = "P1",
    ) -> None:
        self._url = webhook_url or os.getenv("SLACK_WEBHOOK_URL", "")
        self._channel = channel
        self._min_rank = self._SEVERITY_RANK.get(min_severity, 3)

    def send(self, alert: Alert) -> bool:
        """Send alert.  Returns True on HTTP 200, False otherwise."""
        if not self._url:
            logger.debug("Slack webhook URL not configured — skipping.")
            return False

        if self._SEVERITY_RANK.get(alert.severity, 1) < self._min_rank:
            return False

        payload = self._build_payload(alert)
        return self._post(payload)

    def _build_payload(self, alert: Alert) -> dict:
        fields = [
            {"title": "Severity", "value": alert.severity, "short": True},
            {"title": "Job", "value": alert.job_name or "—", "short": True},
            {"title": "Occurred", "value": alert.occurred_at, "short": True},
        ]
        if alert.entities:
            for k, v in alert.entities.items():
                if v:
                    fields.append({"title": k.replace("_", " ").title(), "value": ", ".join(v), "short": False})

        return {
            "channel": self._channel,
            "username": "NewsFeed Support Agent",
            "icon_emoji": ":robot_face:",
            "attachments": [
                {
                    "color": alert.colour,
                    "title": f"{alert.emoji} {alert.title}",
                    "text": alert.message,
                    "fields": fields,
                    "footer": "NewsFeed Enterprise Agent",
                    "ts": int(datetime.now(timezone.utc).timestamp()),
                }
            ],
        }

    def _post(self, payload: dict) -> bool:
        try:
            resp = httpx.post(self._url, json=payload, timeout=10)
            resp.raise_for_status()
            logger.info("SLACK_ALERT_SENT status=%s", resp.status_code)
            return True
        except Exception as exc:
            logger.error("SLACK_ALERT_FAILED error=%s", exc)
            return False


class TeamsAlerter:
    """
    Posts alerts to a Microsoft Teams Incoming Webhook via Adaptive Card.

    Parameters
    ----------
    webhook_url  : Connector URL.  Falls back to $TEAMS_WEBHOOK_URL.
    min_severity : Minimum level to send.
    """

    _SEVERITY_RANK = {"P1": 3, "P2": 2, "INFO": 1}

    def __init__(
        self,
        webhook_url: str = "",
        min_severity: str = "P1",
    ) -> None:
        self._url = webhook_url or os.getenv("TEAMS_WEBHOOK_URL", "")
        self._min_rank = self._SEVERITY_RANK.get(min_severity, 3)

    def send(self, alert: Alert) -> bool:
        if not self._url:
            logger.debug("Teams webhook URL not configured — skipping.")
            return False

        if self._SEVERITY_RANK.get(alert.severity, 1) < self._min_rank:
            return False

        payload = self._build_payload(alert)
        return self._post(payload)

    def _build_payload(self, alert: Alert) -> dict:
        facts = [
            {"name": "Severity", "value": alert.severity},
            {"name": "Job",      "value": alert.job_name or "—"},
            {"name": "Time",     "value": alert.occurred_at},
        ]
        if alert.entities:
            for k, v in alert.entities.items():
                if v:
                    facts.append({"name": k.replace("_", " ").title(), "value": ", ".join(v)})

        # Teams MessageCard format (legacy; widely supported)
        return {
            "@type": "MessageCard",
            "@context": "http://schema.org/extensions",
            "themeColor": alert.colour.lstrip("#"),
            "summary": alert.title,
            "sections": [
                {
                    "activityTitle": f"**{alert.title}**",
                    "activitySubtitle": alert.message,
                    "facts": facts,
                    "markdown": True,
                }
            ],
        }

    def _post(self, payload: dict) -> bool:
        try:
            resp = httpx.post(self._url, json=payload, timeout=10)
            resp.raise_for_status()
            logger.info("TEAMS_ALERT_SENT status=%s", resp.status_code)
            return True
        except Exception as exc:
            logger.error("TEAMS_ALERT_FAILED error=%s", exc)
            return False


class AlertDispatcher:
    """
    Fan-out: send one ``Alert`` to all configured channels.

    Usage:
        dispatcher = AlertDispatcher(slack=SlackAlerter(...), teams=TeamsAlerter(...))
        dispatcher.dispatch(alert)
    """

    def __init__(
        self,
        slack: Optional[SlackAlerter] = None,
        teams: Optional[TeamsAlerter] = None,
    ) -> None:
        self._adapters = [a for a in (slack, teams) if a is not None]

    def dispatch(self, alert: Alert) -> dict[str, bool]:
        """Send to all adapters.  Returns name → success mapping."""
        results: dict[str, bool] = {}
        for adapter in self._adapters:
            name = type(adapter).__name__
            results[name] = adapter.send(alert)
        return results
