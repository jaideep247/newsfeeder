"""Tests for monitoring/alerting.py — Slack/Teams webhook dispatch.

HTTP calls are intercepted with `unittest.mock.patch` on httpx.post so no
real network traffic occurs.
"""
from unittest.mock import MagicMock, patch

import pytest

from monitoring.alerting import Alert, AlertDispatcher, SlackAlerter, TeamsAlerter


@pytest.fixture()
def p1_alert():
    return Alert(title="Test Failure", message="Job blew up", severity="P1", job_name="test_job")


@pytest.fixture()
def info_alert():
    return Alert(title="All Good", message="Job succeeded", severity="INFO", job_name="test_job")


class TestSlackAlerter:
    def test_sends_on_p1(self, mock_slack_url, p1_alert):
        alerter = SlackAlerter(webhook_url=mock_slack_url, min_severity="P1")
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.status_code = 200
        with patch("monitoring.alerting.httpx.post", return_value=mock_resp) as mock_post:
            result = alerter.send(p1_alert)
        assert result is True
        mock_post.assert_called_once()
        payload = mock_post.call_args.kwargs["json"]
        assert "Test Failure" in str(payload)

    def test_suppresses_below_min_severity(self, mock_slack_url, info_alert):
        alerter = SlackAlerter(webhook_url=mock_slack_url, min_severity="P1")
        with patch("monitoring.alerting.httpx.post") as mock_post:
            result = alerter.send(info_alert)
        assert result is False
        mock_post.assert_not_called()

    def test_returns_false_when_no_url(self, p1_alert):
        alerter = SlackAlerter(webhook_url="")
        result = alerter.send(p1_alert)
        assert result is False

    def test_handles_http_error_gracefully(self, mock_slack_url, p1_alert):
        alerter = SlackAlerter(webhook_url=mock_slack_url, min_severity="P1")
        with patch("monitoring.alerting.httpx.post", side_effect=Exception("connection refused")):
            result = alerter.send(p1_alert)
        assert result is False

    def test_colour_coding(self):
        assert Alert(title="x", message="y", severity="P1").colour == "#FF0000"
        assert Alert(title="x", message="y", severity="P2").colour == "#FFA500"
        assert Alert(title="x", message="y", severity="INFO").colour == "#36A64F"

    def test_entities_included_in_payload(self, mock_slack_url):
        alert = Alert(
            title="Failure",
            message="err",
            severity="P1",
            job_name="j",
            entities={"article_ids": ["abc123"]},
        )
        alerter = SlackAlerter(webhook_url=mock_slack_url, min_severity="P1")
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        with patch("monitoring.alerting.httpx.post", return_value=mock_resp) as mock_post:
            alerter.send(alert)
        payload = mock_post.call_args.kwargs["json"]
        assert "abc123" in str(payload)


class TestTeamsAlerter:
    def test_sends_on_p1(self, mock_teams_url, p1_alert):
        alerter = TeamsAlerter(webhook_url=mock_teams_url, min_severity="P1")
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        with patch("monitoring.alerting.httpx.post", return_value=mock_resp) as mock_post:
            result = alerter.send(p1_alert)
        assert result is True
        payload = mock_post.call_args.kwargs["json"]
        assert payload["@type"] == "MessageCard"

    def test_suppresses_info_when_min_p1(self, mock_teams_url, info_alert):
        alerter = TeamsAlerter(webhook_url=mock_teams_url, min_severity="P1")
        with patch("monitoring.alerting.httpx.post") as mock_post:
            result = alerter.send(info_alert)
        assert result is False
        mock_post.assert_not_called()

    def test_returns_false_on_network_error(self, mock_teams_url, p1_alert):
        alerter = TeamsAlerter(webhook_url=mock_teams_url, min_severity="P1")
        with patch("monitoring.alerting.httpx.post", side_effect=Exception("timeout")):
            result = alerter.send(p1_alert)
        assert result is False


class TestAlertDispatcher:
    def test_dispatches_to_both_adapters(self, mock_slack_url, mock_teams_url, p1_alert):
        slack = SlackAlerter(webhook_url=mock_slack_url, min_severity="P1")
        teams = TeamsAlerter(webhook_url=mock_teams_url, min_severity="P1")
        dispatcher = AlertDispatcher(slack=slack, teams=teams)

        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        with patch("monitoring.alerting.httpx.post", return_value=mock_resp):
            results = dispatcher.dispatch(p1_alert)

        assert "SlackAlerter" in results
        assert "TeamsAlerter" in results
        assert results["SlackAlerter"] is True
        assert results["TeamsAlerter"] is True

    def test_none_adapters_skipped(self, p1_alert):
        dispatcher = AlertDispatcher(slack=None, teams=None)
        results = dispatcher.dispatch(p1_alert)
        assert results == {}
