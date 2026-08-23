"""
Shared pytest fixtures for the monitoring test suite.

Key design decisions:
  - Every test gets an isolated in-memory SQLite DB via `state_db` fixture.
  - HTTP calls (Slack, Teams, ITSM) are intercepted by `respx` so no real
    network traffic occurs and credentials are never needed.
  - The Jinja2 dashboard writes to a `tmp_path`-scoped temp directory.
"""
import os
import sys

import pytest

# Make `backend/` importable when running pytest from backend/
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from monitoring.state_db import StateDB


@pytest.fixture()
def state_db(tmp_path):
    """Fresh in-memory-backed SQLite DB for every test."""
    db_path = str(tmp_path / "test_state.db")
    return StateDB(db_path=db_path)


@pytest.fixture()
def mock_slack_url():
    return "https://hooks.slack.com/services/TEST/TEST/TEST"


@pytest.fixture()
def mock_teams_url():
    return "https://outlook.office.com/webhook/TEST"


@pytest.fixture()
def mock_snow_url():
    return "https://mycompany.service-now.com"


@pytest.fixture()
def mock_jira_url():
    return "https://mycompany.atlassian.net"
