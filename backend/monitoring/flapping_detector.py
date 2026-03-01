"""
Deduplication & Flapping Detector.

Problem: If the `ingest_articles` task fails 50 times in an hour, you don't want
50 individual P1 alerts — you want one grouped message:
    "Task [ingest_articles_task] failed 50 times since 08:00."

How it works:
  1. Every failure calls `record_failure(job_name)`.
  2. The detector increments the SQLite flap counter for the current hour-window.
  3. When the counter reaches `threshold`, it returns a `FlapAlert` and resets the counter.
  4. Failures below the threshold are returned as individual `SingleAlert` objects.
  5. If `threshold` is 1 (default-off), every failure is individual — backwards-compatible.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from monitoring.state_db import StateDB


@dataclass
class SingleAlert:
    """A lone failure event that has not yet hit the flapping threshold."""
    job_name: str
    event_id: str
    message: str
    severity: str
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    is_flap: bool = False


@dataclass
class FlapAlert:
    """A grouped alert fired when a job exceeds the failure threshold in one window."""
    job_name: str
    count: int
    window_start: str          # human-readable, e.g. "08:00"
    severity: str = "P1"
    is_flap: bool = True

    @property
    def message(self) -> str:
        return (
            f"Task [{self.job_name}] failed {self.count} times "
            f"since {self.window_start}. (Flapping detected)"
        )


class FlappingDetector:
    """
    Wraps StateDB to provide threshold-based grouping of repeated failures.

    Parameters
    ----------
    state_db          : Shared SQLite state store.
    threshold         : Number of failures per window before grouping (default 5).
    window_seconds    : Sliding window length in seconds (default 3600 = 1 h).
    """

    def __init__(
        self,
        state_db: StateDB,
        threshold: int = 5,
        window_seconds: int = 3600,
    ) -> None:
        self._db = state_db
        self._threshold = threshold
        self._window_seconds = window_seconds

    def record_failure(
        self,
        job_name: str,
        event_id: str,
        message: str = "",
        severity: str = "P2",
    ) -> Optional[SingleAlert | FlapAlert]:
        """
        Record one failure for `job_name`.

        Returns:
          - ``None``         — failure logged; not yet at threshold.
          - ``SingleAlert``  — threshold == 1 or first failure; individual alert.
          - ``FlapAlert``    — threshold crossed; send a grouped alert.
        """
        count = self._db.increment_flap(job_name, self._window_seconds)

        if self._threshold <= 1:
            # Thresholding disabled — every failure fires immediately
            return SingleAlert(
                job_name=job_name,
                event_id=event_id,
                message=message,
                severity=severity,
            )

        if count == 1:
            # First failure in window — emit single alert
            return SingleAlert(
                job_name=job_name,
                event_id=event_id,
                message=message,
                severity=severity,
            )

        if count >= self._threshold:
            # Threshold crossed — emit grouped alert and reset counter
            window_start = _current_window_label()
            self._db.reset_flap(job_name, self._window_seconds)
            return FlapAlert(
                job_name=job_name,
                count=count,
                window_start=window_start,
                severity="P1" if severity in ("P1",) else "P2",
            )

        # Accumulating — don't alert yet
        return None

    def current_flap_count(self, job_name: str) -> int:
        return self._db.get_flap_count(job_name, self._window_seconds)


def _current_window_label() -> str:
    """Return the start of the current clock-hour, e.g. '08:00'."""
    now = datetime.now(timezone.utc)
    return now.replace(minute=0, second=0, microsecond=0).strftime("%H:%M")
