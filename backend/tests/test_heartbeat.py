"""Tests for monitoring/heartbeat.py — daily health-check summary."""
from unittest.mock import MagicMock, patch

import pytest

from monitoring.alerting import Alert, AlertDispatcher
from monitoring.heartbeat import HeartbeatReporter


@pytest.fixture()
def dispatcher():
    d = MagicMock(spec=AlertDispatcher)
    d.dispatch.return_value = {"SlackAlerter": True}
    return d


class TestHeartbeatReporter:
    def test_returns_stats_dict(self, state_db, dispatcher):
        from datetime import datetime, timedelta, timezone
        # Pre-populate some events
        since = datetime.now(timezone.utc) - timedelta(hours=1)
        state_db.record_event("h1", "job", "start")
        state_db.record_event("h2", "job", "success")
        state_db.record_event("h3", "job", "failure", "P2")

        reporter = HeartbeatReporter(state_db=state_db, dispatcher=dispatcher)
        stats = reporter.send()

        assert stats["total_events"] == 3
        assert stats["successes"] == 1
        assert stats["failures"] == 1
        assert "window_start" in stats
        assert "window_end" in stats

    def test_dispatches_alert(self, state_db, dispatcher):
        reporter = HeartbeatReporter(state_db=state_db, dispatcher=dispatcher)
        reporter.send()
        dispatcher.dispatch.assert_called_once()
        alert_arg = dispatcher.dispatch.call_args[0][0]
        assert isinstance(alert_arg, Alert)
        assert alert_arg.severity == "INFO"
        assert "NewsFeed Agent" in alert_arg.title

    def test_silent_failures_in_stats(self, state_db, dispatcher):
        import sqlite3
        from datetime import datetime, timedelta, timezone
        past = datetime.now(timezone.utc) - timedelta(hours=3)
        conn = sqlite3.connect(state_db.db_path)
        conn.execute(
            "INSERT INTO ack_tracker (event_id, job_name, sent_at, ack_deadline, alerted) "
            "VALUES (?, ?, ?, ?, 0)",
            ("hb-silent", "ghost_job", past.isoformat(), past.isoformat()),
        )
        conn.commit()
        conn.close()

        reporter = HeartbeatReporter(state_db=state_db, dispatcher=dispatcher)
        stats = reporter.send()
        assert stats["silent_failures"] == 1

    def test_dispatch_results_included(self, state_db, dispatcher):
        reporter = HeartbeatReporter(state_db=state_db, dispatcher=dispatcher)
        stats = reporter.send()
        assert "dispatch_results" in stats
        assert stats["dispatch_results"] == {"SlackAlerter": True}
