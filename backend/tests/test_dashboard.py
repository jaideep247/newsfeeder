"""Tests for monitoring/dashboard.py — Jinja2 HTML generation."""
import os

import pytest

from monitoring.dashboard import DashboardGenerator


@pytest.fixture()
def dashboard(state_db, tmp_path):
    return DashboardGenerator(
        state_db=state_db,
        output_path=str(tmp_path / "reports" / "dashboard.html"),
    )


class TestDashboardGenerator:
    def test_renders_html_file(self, dashboard):
        path = dashboard.render()
        assert os.path.isfile(path)
        assert path.endswith(".html")

    def test_html_contains_summary_section(self, dashboard):
        path = dashboard.render()
        with open(path) as fh:
            html = fh.read()
        assert "Events Processed" in html
        assert "Successes" in html
        assert "Failures" in html
        assert "Silent Failures" in html

    def test_failure_rows_appear_in_table(self, state_db, dashboard):
        from datetime import datetime, timedelta, timezone
        state_db.record_event("dash-1", "ingest_job", "failure", "P1", "Timeout at 08:15")
        path = dashboard.render()
        with open(path) as fh:
            html = fh.read()
        assert "ingest_job" in html
        assert "Timeout at 08:15" in html

    def test_no_failures_shows_empty_message(self, dashboard):
        path = dashboard.render()
        with open(path) as fh:
            html = fh.read()
        assert "No failures recorded" in html

    def test_overdue_section_present(self, state_db, dashboard):
        import sqlite3
        from datetime import datetime, timedelta, timezone
        past = datetime.now(timezone.utc) - timedelta(hours=3)
        conn = sqlite3.connect(state_db.db_path)
        conn.execute(
            "INSERT INTO ack_tracker (event_id, job_name, sent_at, ack_deadline, alerted) "
            "VALUES (?, ?, ?, ?, 0)",
            ("ov-1", "silent_job", past.isoformat(), past.isoformat()),
        )
        conn.commit()
        conn.close()

        path = dashboard.render()
        with open(path) as fh:
            html = fh.read()
        assert "silent_job" in html
        assert "Overdue ACK" in html

    def test_copy_button_present_for_failure(self, state_db, dashboard):
        state_db.record_event("copy-test-evt", "some_job", "failure", "P2", "err")
        path = dashboard.render()
        with open(path) as fh:
            html = fh.read()
        assert "copy-btn" in html

    def test_auto_refresh_script_present(self, dashboard):
        path = dashboard.render()
        with open(path) as fh:
            html = fh.read()
        assert "location.reload()" in html

    def test_renders_without_data(self, dashboard):
        # Should not raise even with an empty DB
        path = dashboard.render()
        assert os.path.getsize(path) > 0
