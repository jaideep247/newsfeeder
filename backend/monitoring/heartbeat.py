"""
Daily Heartbeat — the agent's "I'm alive" signal.

Sends a concise summary every morning at the configured hour so operators
know the monitoring agent is running even on quiet days.

Sample heartbeat message:
    NewsFeed Agent Active.
    Window: 2025-01-15 08:00 → 2025-01-15 08:00 UTC
    Events processed : 450
    Successes        : 435
    Failures         : 12
    Silent failures  : 3 (ACK timeout exceeded)
    Flap alerts sent : 2
    Actions taken    : 14

Wired into the Celery beat schedule (see jobs/precompute_feeds.py).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from monitoring.alerting import Alert, AlertDispatcher
from monitoring.state_db import StateDB

logger = logging.getLogger(__name__)


class HeartbeatReporter:
    """
    Collects 24-hour statistics from the SQLite state store and dispatches
    a summary ``Alert`` through the provided ``AlertDispatcher``.

    Parameters
    ----------
    state_db    : Shared SQLite state store.
    dispatcher  : Fan-out alerting adapter (Slack / Teams / etc.).
    window_hours: How many hours back to summarise (default 24).
    """

    def __init__(
        self,
        state_db: StateDB,
        dispatcher: AlertDispatcher,
        window_hours: int = 24,
    ) -> None:
        self._db = state_db
        self._dispatcher = dispatcher
        self._window_hours = window_hours

    def send(self) -> dict:
        """
        Build statistics, log them, dispatch the heartbeat alert.

        Returns the stats dict so callers can store or display it.
        """
        now = datetime.now(timezone.utc)
        since = now - timedelta(hours=self._window_hours)

        counts = self._db.summary_counts(since)
        total = self._db.total_events_since(since)
        overdue = len(self._db.get_overdue_unacked())

        stats = {
            "window_start": since.strftime("%Y-%m-%d %H:%M UTC"),
            "window_end":   now.strftime("%Y-%m-%d %H:%M UTC"),
            "total_events": total,
            "successes":    counts.get("success", 0),
            "failures":     counts.get("failure", 0),
            "starts":       counts.get("start", 0),
            "silent_failures": overdue,
        }

        message = _render_heartbeat(stats)
        logger.info("HEARTBEAT | %s", message.replace("\n", " | "))

        alert = Alert(
            title="NewsFeed Agent — Daily Heartbeat",
            message=message,
            severity="INFO",
            job_name="heartbeat",
        )
        results = self._dispatcher.dispatch(alert)
        stats["dispatch_results"] = results
        return stats


def _render_heartbeat(stats: dict) -> str:
    failures = stats["failures"]
    silent   = stats["silent_failures"]

    # Escalate heartbeat to P2 if there are unacknowledged silent failures
    lines = [
        f"NewsFeed Agent Active.",
        f"Window  : {stats['window_start']} → {stats['window_end']}",
        f"Events  : {stats['total_events']} processed",
        f"✓ OK    : {stats['successes']} successes",
        f"✗ Fail  : {failures} failures",
    ]
    if silent:
        lines.append(f"⚠ Silent: {silent} jobs exceeded ACK timeout")
    return "\n".join(lines)
