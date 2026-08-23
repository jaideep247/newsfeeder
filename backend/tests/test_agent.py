"""
Integration tests for monitoring/agent.py — SupportAgent end-to-end flows.

These tests wire real sub-components (StateDB, FlappingDetector, PatternExtractor,
DashboardGenerator) together with mocked HTTP adapters (AlertDispatcher, ITSMRouter)
so no network calls leave the process.
"""
import os
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from monitoring.agent import SupportAgent, build_agent
from monitoring.alerting import AlertDispatcher
from monitoring.audit_logger import get_audit_logger
from monitoring.dashboard import DashboardGenerator
from monitoring.flapping_detector import FlappingDetector
from monitoring.heartbeat import HeartbeatReporter
from monitoring.itsm import ITSMRouter
from monitoring.pattern_extractor import PatternExtractor
from monitoring.state_db import StateDB


@pytest.fixture()
def mock_dispatcher():
    d = MagicMock(spec=AlertDispatcher)
    d.dispatch.return_value = {}
    return d


@pytest.fixture()
def mock_itsm():
    i = MagicMock(spec=ITSMRouter)
    i.submit.return_value = {}
    return i


@pytest.fixture()
def agent(state_db, tmp_path, mock_dispatcher, mock_itsm):
    detector = FlappingDetector(state_db=state_db, threshold=3, window_seconds=3600)
    extractor = PatternExtractor()
    dashboard = DashboardGenerator(
        state_db=state_db,
        output_path=str(tmp_path / "reports" / "dashboard.html"),
    )
    heartbeat = HeartbeatReporter(state_db=state_db, dispatcher=mock_dispatcher)
    log = get_audit_logger(log_dir=str(tmp_path / "logs"))

    return SupportAgent(
        state_db=state_db,
        detector=detector,
        extractor=extractor,
        dispatcher=mock_dispatcher,
        itsm=mock_itsm,
        dashboard=dashboard,
        heartbeat=heartbeat,
        audit_log=log,
        ack_timeout=7200,
        keywords={"critical": ["CRITICAL"], "warning": ["timeout"], "info": []},
    )


class TestJobLifecycle:
    def test_start_and_success(self, agent, state_db):
        agent.on_job_start("my_job", "evt-1")
        agent.on_job_success("my_job", "evt-1")

        since = datetime.now(timezone.utc) - timedelta(minutes=5)
        counts = state_db.summary_counts(since)
        assert counts.get("start") == 1
        assert counts.get("success") == 1

    def test_start_then_failure_dispatches_alert(self, agent, mock_dispatcher):
        agent.on_job_start("bad_job", "evt-2")
        agent.on_job_failure("bad_job", "evt-2", message="timeout during ingest")
        mock_dispatcher.dispatch.assert_called_once()

    def test_success_cancels_ack_timer(self, agent, state_db):
        agent.on_job_start("j", "evt-ack")
        agent.on_job_success("j", "evt-ack")
        overdue = state_db.get_overdue_unacked()
        assert all(r["event_id"] != "evt-ack" for r in overdue)

    def test_p1_failure_triggers_itsm(self, agent, mock_itsm):
        agent.on_job_failure("critical_job", "evt-p1", message="CRITICAL database gone", error_log="stack...")
        mock_itsm.submit.assert_called_once()

    def test_info_failure_no_itsm(self, agent, mock_itsm):
        agent.on_job_failure("ok_job", "evt-info", message="something mild")
        mock_itsm.submit.assert_not_called()


class TestFlappingIntegration:
    def test_below_threshold_no_alert(self, agent, mock_dispatcher):
        # threshold=3; first failure fires single alert, second accumulates
        agent.on_job_failure("flap_job", "f1", "err")  # SingleAlert → dispatch called
        mock_dispatcher.dispatch.reset_mock()
        agent.on_job_failure("flap_job", "f2", "err")  # below threshold → no dispatch
        mock_dispatcher.dispatch.assert_not_called()

    def test_at_threshold_fires_grouped_alert(self, agent, mock_dispatcher):
        agent.on_job_failure("flap_job2", "g1", "err")  # SingleAlert
        mock_dispatcher.dispatch.reset_mock()
        agent.on_job_failure("flap_job2", "g2", "err")  # accumulating
        agent.on_job_failure("flap_job2", "g3", "err")  # → FlapAlert
        mock_dispatcher.dispatch.assert_called_once()
        alert_arg = mock_dispatcher.dispatch.call_args[0][0]
        assert "Flapping" in alert_arg.title


class TestScanOverdueAcks:
    def test_detects_and_alerts_silent_failure(self, agent, state_db, mock_dispatcher):
        import sqlite3
        past = datetime.now(timezone.utc) - timedelta(hours=3)
        conn = sqlite3.connect(state_db.db_path)
        conn.execute(
            "INSERT INTO ack_tracker (event_id, job_name, sent_at, ack_deadline, alerted) "
            "VALUES (?, ?, ?, ?, 0)",
            ("silent-1", "ghost_job", past.isoformat(), past.isoformat()),
        )
        conn.commit()
        conn.close()

        fired = agent.scan_overdue_acks()
        assert len(fired) == 1
        assert fired[0]["job_name"] == "ghost_job"
        mock_dispatcher.dispatch.assert_called_once()

    def test_no_duplicate_alerts(self, agent, state_db, mock_dispatcher):
        import sqlite3
        past = datetime.now(timezone.utc) - timedelta(hours=3)
        conn = sqlite3.connect(state_db.db_path)
        conn.execute(
            "INSERT INTO ack_tracker (event_id, job_name, sent_at, ack_deadline, alerted) "
            "VALUES (?, ?, ?, ?, 0)",
            ("silent-2", "ghost_job2", past.isoformat(), past.isoformat()),
        )
        conn.commit()
        conn.close()

        agent.scan_overdue_acks()
        mock_dispatcher.dispatch.reset_mock()
        agent.scan_overdue_acks()  # second call — already marked alerted
        mock_dispatcher.dispatch.assert_not_called()


class TestRenderDashboard:
    def test_returns_existing_file_path(self, agent):
        path = agent.render_dashboard()
        assert os.path.isfile(path)

    def test_html_has_expected_content(self, agent, state_db):
        state_db.record_event("d1", "test_job", "failure", "P2", "err msg")
        path = agent.render_dashboard()
        with open(path) as fh:
            html = fh.read()
        assert "test_job" in html


class TestSendHeartbeat:
    def test_returns_stats_dict(self, agent):
        stats = agent.send_heartbeat()
        assert "total_events" in stats
        assert "failures" in stats

    def test_heartbeat_dispatches_alert(self, agent, mock_dispatcher):
        agent.send_heartbeat()
        mock_dispatcher.dispatch.assert_called_once()


class TestBuildAgent:
    def test_build_with_missing_config_does_not_crash(self, tmp_path):
        """build_agent() should fall back to defaults when config file is absent."""
        nonexistent = str(tmp_path / "no_config.yaml")
        agent = build_agent(config_path=nonexistent)
        assert isinstance(agent, SupportAgent)

    def test_build_with_valid_config(self):
        """build_agent() should succeed with the real agent_config.yaml."""
        config_path = os.path.join(
            os.path.dirname(__file__), "..", "agent_config.yaml"
        )
        if not os.path.isfile(config_path):
            pytest.skip("agent_config.yaml not present")
        agent = build_agent(config_path=config_path)
        assert isinstance(agent, SupportAgent)
