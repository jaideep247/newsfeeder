"""Tests for monitoring/state_db.py — SQLite state management & ACK tracker."""
from datetime import datetime, timedelta, timezone

import pytest

from monitoring.state_db import StateDB


class TestRecordEvent:
    def test_inserts_event(self, state_db):
        state_db.record_event("evt-1", "my_job", "start")
        since = datetime.now(timezone.utc) - timedelta(hours=1)
        counts = state_db.summary_counts(since)
        assert counts["start"] == 1

    def test_idempotent_on_duplicate_event_id(self, state_db):
        state_db.record_event("evt-dup", "job", "failure", "P1", "boom")
        state_db.record_event("evt-dup", "job", "failure", "P1", "boom")  # duplicate
        since = datetime.now(timezone.utc) - timedelta(hours=1)
        assert state_db.summary_counts(since).get("failure", 0) == 1

    def test_severity_stored(self, state_db):
        state_db.record_event("evt-p1", "job", "failure", severity="P1", message="critical")
        since = datetime.now(timezone.utc) - timedelta(hours=1)
        rows = state_db.get_recent_failures(since, severity_filter="P1")
        assert len(rows) == 1
        assert rows[0]["message"] == "critical"


class TestGetRecentFailures:
    def test_returns_only_failures(self, state_db):
        state_db.record_event("e1", "job", "start")
        state_db.record_event("e2", "job", "success")
        state_db.record_event("e3", "job", "failure", "P2", "err")
        since = datetime.now(timezone.utc) - timedelta(hours=1)
        rows = state_db.get_recent_failures(since)
        assert len(rows) == 1

    def test_excludes_old_events(self, state_db):
        state_db.record_event("e-old", "job", "failure", "P1", "old")
        future_cutoff = datetime.now(timezone.utc) + timedelta(hours=1)
        rows = state_db.get_recent_failures(future_cutoff)
        assert rows == []

    def test_severity_filter(self, state_db):
        state_db.record_event("e-p1", "job", "failure", "P1", "bad")
        state_db.record_event("e-p2", "job", "failure", "P2", "warn")
        since = datetime.now(timezone.utc) - timedelta(hours=1)
        p1_rows = state_db.get_recent_failures(since, severity_filter="P1")
        assert len(p1_rows) == 1
        assert p1_rows[0]["severity"] == "P1"


class TestAckTracker:
    def test_register_and_ack(self, state_db):
        state_db.register_sent("e1", "job_a", ack_timeout_seconds=3600)
        state_db.record_ack("e1")
        overdue = state_db.get_overdue_unacked()
        assert all(r["event_id"] != "e1" for r in overdue)

    def test_overdue_detected(self, state_db):
        # Register with a deadline already in the past
        from datetime import datetime, timedelta, timezone
        past = datetime.now(timezone.utc) - timedelta(hours=3)

        # Directly write a row with an expired deadline
        import sqlite3
        conn = sqlite3.connect(state_db.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute(
            "INSERT INTO ack_tracker (event_id, job_name, sent_at, ack_deadline, alerted) "
            "VALUES (?, ?, ?, ?, 0)",
            ("e-overdue", "silent_job", past.isoformat(), past.isoformat()),
        )
        conn.commit()
        conn.close()

        overdue = state_db.get_overdue_unacked()
        assert any(r["event_id"] == "e-overdue" for r in overdue)

    def test_mark_alerted_suppresses_repeat(self, state_db):
        import sqlite3
        from datetime import datetime, timedelta, timezone
        past = datetime.now(timezone.utc) - timedelta(hours=3)
        conn = sqlite3.connect(state_db.db_path)
        conn.execute(
            "INSERT INTO ack_tracker (event_id, job_name, sent_at, ack_deadline, alerted) "
            "VALUES (?, ?, ?, ?, 0)",
            ("e-mark", "job", past.isoformat(), past.isoformat()),
        )
        conn.commit()
        conn.close()

        state_db.mark_alerted("e-mark")
        overdue = state_db.get_overdue_unacked()
        assert all(r["event_id"] != "e-mark" for r in overdue)


class TestFlapCounters:
    def test_increment_and_read(self, state_db):
        count = state_db.increment_flap("job_x")
        assert count == 1
        count = state_db.increment_flap("job_x")
        assert count == 2

    def test_independent_jobs(self, state_db):
        state_db.increment_flap("job_a")
        state_db.increment_flap("job_a")
        state_db.increment_flap("job_b")
        assert state_db.get_flap_count("job_a") == 2
        assert state_db.get_flap_count("job_b") == 1

    def test_reset(self, state_db):
        state_db.increment_flap("job_r")
        state_db.increment_flap("job_r")
        state_db.reset_flap("job_r")
        assert state_db.get_flap_count("job_r") == 0


class TestSummaryCounts:
    def test_all_event_types(self, state_db):
        state_db.record_event("s1", "j", "start")
        state_db.record_event("s2", "j", "success")
        state_db.record_event("s3", "j", "failure", "P2")
        since = datetime.now(timezone.utc) - timedelta(hours=1)
        counts = state_db.summary_counts(since)
        assert counts == {"start": 1, "success": 1, "failure": 1}

    def test_total_events_since(self, state_db):
        for i in range(5):
            state_db.record_event(f"te-{i}", "j", "start")
        since = datetime.now(timezone.utc) - timedelta(hours=1)
        assert state_db.total_events_since(since) == 5
