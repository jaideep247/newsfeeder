"""Tests for monitoring/itsm.py — ServiceNow & Jira ticket creation."""
from unittest.mock import MagicMock, patch

import pytest

from monitoring.itsm import ITSMRouter, JiraAdapter, ServiceNowAdapter, TicketDraft


@pytest.fixture()
def draft():
    return TicketDraft(
        title="Ingestion failed",
        description="The ingest_articles_task crashed at 08:15.",
        severity="P1",
        job_name="ingest_articles_task",
        error_log="TimeoutError: read timed out",
        entities={"article_ids": ["abc123def456"]},
    )


class TestTicketDraftRender:
    def test_render_includes_key_fields(self, draft):
        rendered = draft.render()
        assert "Ingestion failed" in rendered
        assert "P1" in rendered
        assert "ingest_articles_task" in rendered
        assert "TimeoutError" in rendered


class TestServiceNowAdapter:
    def test_creates_incident_on_success(self, mock_snow_url, draft):
        adapter = ServiceNowAdapter(instance_url=mock_snow_url, username="svc")
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {"result": {"number": "INC0001234", "sys_id": "abc123"}}
        with patch("monitoring.itsm.httpx.post", return_value=mock_resp):
            result = adapter.create_incident(draft)
        assert result["number"] == "INC0001234"
        assert "abc123" in result["url"]   # URL is built from sys_id, not number

    def test_returns_error_dict_on_http_failure(self, mock_snow_url, draft):
        adapter = ServiceNowAdapter(instance_url=mock_snow_url, username="svc")
        with patch("monitoring.itsm.httpx.post", side_effect=Exception("connection reset")):
            result = adapter.create_incident(draft)
        assert "error" in result
        assert "connection reset" in result["error"]

    def test_returns_error_when_no_instance_url(self, draft):
        adapter = ServiceNowAdapter(instance_url="")
        result = adapter.create_incident(draft)
        assert "error" in result

    def test_priority_mapped_correctly(self, mock_snow_url, draft):
        adapter = ServiceNowAdapter(instance_url=mock_snow_url)
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {"result": {"number": "INC0000001", "sys_id": "x"}}
        with patch("monitoring.itsm.httpx.post", return_value=mock_resp) as mock_post:
            adapter.create_incident(draft)
        body = mock_post.call_args.kwargs["json"]
        assert body["priority"] == "1"   # P1 → "1"


class TestJiraAdapter:
    def test_creates_issue_on_success(self, mock_jira_url, draft):
        adapter = JiraAdapter(base_url=mock_jira_url, email="svc@co.com", project_key="SUPP")
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {"key": "SUPP-42", "id": "10001"}
        with patch("monitoring.itsm.httpx.post", return_value=mock_resp):
            result = adapter.create_issue(draft)
        assert result["key"] == "SUPP-42"
        assert "/browse/SUPP-42" in result["url"]

    def test_returns_error_when_no_base_url(self, draft):
        adapter = JiraAdapter(base_url="")
        result = adapter.create_issue(draft)
        assert "error" in result

    def test_returns_error_on_network_failure(self, mock_jira_url, draft):
        adapter = JiraAdapter(base_url=mock_jira_url, email="svc@co.com")
        with patch("monitoring.itsm.httpx.post", side_effect=Exception("timeout")):
            result = adapter.create_issue(draft)
        assert "error" in result


class TestITSMRouter:
    def test_routes_to_all_adapters(self, mock_snow_url, mock_jira_url, draft):
        snow = ServiceNowAdapter(instance_url=mock_snow_url)
        jira = JiraAdapter(base_url=mock_jira_url, email="svc@co.com")
        router = ITSMRouter(snow=snow, jira=jira)

        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.side_effect = [
            {"result": {"number": "INC001", "sys_id": "s1"}},
            {"key": "SUPP-1", "id": "99"},
        ]
        with patch("monitoring.itsm.httpx.post", return_value=mock_resp):
            results = router.submit(draft)
        assert "servicenow" in results
        assert "jira" in results

    def test_empty_router_returns_empty(self, draft):
        router = ITSMRouter()
        assert router.submit(draft) == {}
