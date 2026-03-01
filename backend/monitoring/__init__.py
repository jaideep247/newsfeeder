"""
Enterprise Monitoring Package for the NewsFeed support agent.

Modules
-------
state_db          — SQLite-backed state & ACK tracker
audit_logger      — Rotating structured audit logs
flapping_detector — Deduplication & alert grouping
pattern_extractor — Regex engine for extracting object IDs
alerting          — Slack / Teams webhook dispatch
itsm              — ServiceNow / Jira ticket integration
heartbeat         — Daily health-check summary
dashboard         — Jinja2 HTML report generator
"""
from monitoring.agent import build_agent  # noqa: F401  (lazy import)

__all__ = ["build_agent"]
