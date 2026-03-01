"""
Interactive HTML Dashboard generator.

Renders an HTML file from a Jinja2 template.  The output contains:
  - Summary counters (events processed, failures, silent failures)
  - A filterable table of recent failure events with extracted entity IDs
  - Flapping-job indicators
  - Overdue ACK warnings
  - Quick-copy article/source IDs (no SAP GUI, but links to the Firestore console)

Usage:
    from monitoring.dashboard import DashboardGenerator
    gen = DashboardGenerator(output_path="reports/dashboard.html")
    gen.render(stats, failure_rows, overdue_rows)
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from monitoring.state_db import StateDB

# Resolve templates directory relative to this file
_TEMPLATES_DIR = os.path.join(os.path.dirname(__file__), "..", "templates")


class DashboardGenerator:
    """
    Pulls data from ``StateDB`` and renders ``dashboard.html.j2``.

    Parameters
    ----------
    state_db     : Live SQLite state store.
    output_path  : Destination HTML file path.
    template_dir : Override Jinja2 template search path (for testing).
    """

    def __init__(
        self,
        state_db: StateDB,
        output_path: str = "reports/dashboard.html",
        template_dir: str | None = None,
    ) -> None:
        self._db = state_db
        self._output = output_path
        tdir = template_dir or os.path.abspath(_TEMPLATES_DIR)
        self._env = Environment(
            loader=FileSystemLoader(tdir),
            autoescape=select_autoescape(["html"]),
        )

    def render(self, window_hours: int = 24) -> str:
        """
        Build the dashboard and write it to disk.

        Returns the absolute path of the written file.
        """
        now = datetime.now(timezone.utc)
        since = now - timedelta(hours=window_hours)

        # --- Gather data -------------------------------------------------
        counts = self._db.summary_counts(since)
        total  = self._db.total_events_since(since)
        failure_rows = self._db.get_recent_failures(since)
        overdue_rows = self._db.get_overdue_unacked()

        failures_list = [dict(row) for row in failure_rows]
        overdue_list  = [dict(row) for row in overdue_rows]

        stats = {
            "generated_at":   now.strftime("%Y-%m-%d %H:%M UTC"),
            "window_hours":   window_hours,
            "window_start":   since.strftime("%Y-%m-%d %H:%M UTC"),
            "total_events":   total,
            "successes":      counts.get("success", 0),
            "failures":       counts.get("failure", 0),
            "starts":         counts.get("start", 0),
            "silent_failures":len(overdue_list),
        }

        # --- Render -------------------------------------------------------
        template = self._env.get_template("dashboard.html.j2")
        html = template.render(
            stats=stats,
            failures=failures_list,
            overdue=overdue_list,
        )

        os.makedirs(os.path.dirname(os.path.abspath(self._output)), exist_ok=True)
        with open(self._output, "w", encoding="utf-8") as fh:
            fh.write(html)

        return os.path.abspath(self._output)
