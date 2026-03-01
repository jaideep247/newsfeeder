"""
ITSM Integration — ServiceNow & Jira ticket drafting.

Design principles (enterprise compliance):
  - Tickets are DRAFTED, not auto-created.  An operator must approve before
    the ticket is opened, so the agent never spams your ITSM.
  - Credentials are never stored in config files; always read from env vars
    (SNOW_PASSWORD, JIRA_TOKEN) or a secrets manager.
  - Both adapters use HTTP Basic / Token auth — no OAuth dance required for
    service accounts.
  - Failures are logged and returned as error strings; never re-raised, so a
    broken ITSM connection can't take the monitoring agent down.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Optional

import httpx

logger = logging.getLogger(__name__)


@dataclass
class TicketDraft:
    """Proposed ITSM ticket waiting for operator approval."""
    title: str
    description: str
    severity: str
    job_name: str
    error_log: str = ""
    entities: dict = None

    def __post_init__(self):
        if self.entities is None:
            self.entities = {}

    def render(self) -> str:
        """Human-readable summary shown to operator before approval."""
        lines = [
            f"DRAFT TICKET",
            f"  Title    : {self.title}",
            f"  Severity : {self.severity}",
            f"  Job      : {self.job_name}",
        ]
        if self.entities:
            lines.append(f"  Entities : {self.entities}")
        if self.error_log:
            lines.append(f"  Log      : {self.error_log[:300]}{'…' if len(self.error_log) > 300 else ''}")
        lines.append(f"\n  Description:\n{self.description}")
        return "\n".join(lines)


class ServiceNowAdapter:
    """
    Submits incidents to ServiceNow Table API.

    Environment variables:
        SNOW_PASSWORD  — service-account password (never in config)
    """

    _PRIORITY_MAP = {"P1": "1", "P2": "2", "INFO": "4"}

    def __init__(
        self,
        instance_url: str = "",
        username: str = "",
        password: str = "",
        assignment_group: str = "L2-Support",
    ) -> None:
        self._instance = instance_url.rstrip("/")
        self._auth = (username, password or os.getenv("SNOW_PASSWORD", ""))
        self._group = assignment_group

    def create_incident(self, draft: TicketDraft) -> dict:
        """
        Open an incident in ServiceNow.

        Returns:
            {"number": "INC0001234", "sys_id": "...", "url": "..."}
            or {"error": "..."} on failure.
        """
        if not self._instance:
            return {"error": "ServiceNow instance_url not configured"}

        url = f"{self._instance}/api/now/table/incident"
        body = {
            "short_description": draft.title,
            "description": self._format_body(draft),
            "urgency": self._PRIORITY_MAP.get(draft.severity, "3"),
            "priority": self._PRIORITY_MAP.get(draft.severity, "3"),
            "assignment_group": self._group,
            "caller_id": "newsfeeder-agent",
        }
        try:
            resp = httpx.post(
                url,
                json=body,
                auth=self._auth,
                headers={"Accept": "application/json", "Content-Type": "application/json"},
                timeout=15,
            )
            resp.raise_for_status()
            result = resp.json().get("result", {})
            number = result.get("number", "")
            sys_id = result.get("sys_id", "")
            logger.info("SNOW_INCIDENT_CREATED number=%s sys_id=%s", number, sys_id)
            return {
                "number": number,
                "sys_id": sys_id,
                "url": f"{self._instance}/nav_to.do?uri=incident.do?sys_id={sys_id}",
            }
        except Exception as exc:
            logger.error("SNOW_INCIDENT_FAILED error=%s", exc)
            return {"error": str(exc)}

    def _format_body(self, draft: TicketDraft) -> str:
        parts = [draft.description, ""]
        if draft.entities:
            parts.append("Extracted Identifiers:")
            for k, v in draft.entities.items():
                if v:
                    parts.append(f"  {k}: {', '.join(v) if isinstance(v, list) else v}")
        if draft.error_log:
            parts += ["", "Error Log Excerpt:", draft.error_log[:2000]]
        return "\n".join(parts)


class JiraAdapter:
    """
    Creates issues in Jira Cloud/Server using the REST API v3.

    Environment variables:
        JIRA_TOKEN  — API token (never in config)
    """

    def __init__(
        self,
        base_url: str = "",
        email: str = "",
        api_token: str = "",
        project_key: str = "SUPP",
        issue_type: str = "Bug",
    ) -> None:
        self._base = base_url.rstrip("/")
        self._auth = (email, api_token or os.getenv("JIRA_TOKEN", ""))
        self._project = project_key
        self._issue_type = issue_type

    _PRIORITY_MAP = {"P1": "Highest", "P2": "High", "INFO": "Medium"}

    def create_issue(self, draft: TicketDraft) -> dict:
        """
        Open a Jira issue.

        Returns:
            {"key": "SUPP-42", "id": "...", "url": "..."}
            or {"error": "..."} on failure.
        """
        if not self._base:
            return {"error": "Jira base_url not configured"}

        url = f"{self._base}/rest/api/3/issue"
        body = {
            "fields": {
                "project": {"key": self._project},
                "summary": draft.title,
                "description": {
                    "type": "doc",
                    "version": 1,
                    "content": [
                        {
                            "type": "paragraph",
                            "content": [{"type": "text", "text": self._format_body(draft)}],
                        }
                    ],
                },
                "issuetype": {"name": self._issue_type},
                "priority": {"name": self._PRIORITY_MAP.get(draft.severity, "Medium")},
                "labels": ["newsfeeder-agent", draft.severity.lower()],
            }
        }
        try:
            resp = httpx.post(
                url,
                json=body,
                auth=self._auth,
                headers={"Accept": "application/json", "Content-Type": "application/json"},
                timeout=15,
            )
            resp.raise_for_status()
            result = resp.json()
            key = result.get("key", "")
            issue_id = result.get("id", "")
            logger.info("JIRA_ISSUE_CREATED key=%s id=%s", key, issue_id)
            return {
                "key": key,
                "id": issue_id,
                "url": f"{self._base}/browse/{key}",
            }
        except Exception as exc:
            logger.error("JIRA_ISSUE_FAILED error=%s", exc)
            return {"error": str(exc)}

    def _format_body(self, draft: TicketDraft) -> str:
        parts = [draft.description, ""]
        if draft.entities:
            parts.append("Extracted Identifiers:")
            for k, v in draft.entities.items():
                if v:
                    parts.append(f"  {k}: {', '.join(v) if isinstance(v, list) else v}")
        if draft.error_log:
            parts += ["", "Error Log Excerpt:", draft.error_log[:2000]]
        return "\n".join(parts)


class ITSMRouter:
    """
    Routes a ``TicketDraft`` to whichever ITSM backends are enabled.

    Usage:
        router = ITSMRouter(snow=ServiceNowAdapter(...), jira=JiraAdapter(...))
        results = router.submit(draft)
    """

    def __init__(
        self,
        snow: Optional[ServiceNowAdapter] = None,
        jira: Optional[JiraAdapter] = None,
    ) -> None:
        self._adapters = {}
        if snow:
            self._adapters["servicenow"] = snow
        if jira:
            self._adapters["jira"] = jira

    def submit(self, draft: TicketDraft) -> dict[str, dict]:
        """Submit to all adapters.  Returns adapter_name → result mapping."""
        results: dict[str, dict] = {}
        for name, adapter in self._adapters.items():
            if isinstance(adapter, ServiceNowAdapter):
                results[name] = adapter.create_incident(draft)
            elif isinstance(adapter, JiraAdapter):
                results[name] = adapter.create_issue(draft)
        return results
