"""
SQLite-backed state management for the enterprise support agent.

Responsibilities:
  - Record every job event (start, success, failure) with a unique event_id.
  - Implement the Acknowledgment Tracker: if a job's "sent/started" event has no
    matching "success/ack" within `ack_timeout_seconds`, surface it as a silent failure.
  - Store flapping counters (failures-per-job in a sliding window) so the
    FlatppingDetector can group repeated alerts instead of spamming.
  - Provide a clean summary query used by the daily heartbeat.
"""
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional


class StateDB:
    """Thread-safe SQLite wrapper.  One file, multiple connections via a lock."""

    def __init__(self, db_path: str = "monitoring_state.db"):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._init_schema()

    # ------------------------------------------------------------------
    # Schema bootstrap
    # ------------------------------------------------------------------
    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS job_events (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id    TEXT    NOT NULL,   -- caller-supplied idempotency key
                    job_name    TEXT    NOT NULL,
                    event_type  TEXT    NOT NULL,          -- 'start' | 'success' | 'failure'
                    severity    TEXT    NOT NULL DEFAULT 'INFO',  -- P1 | P2 | INFO
                    message     TEXT,
                    created_at  TEXT    NOT NULL,          -- ISO-8601 UTC
                    UNIQUE (event_id, event_type)          -- allow same id for start+success
                );

                CREATE INDEX IF NOT EXISTS idx_job_events_job
                    ON job_events (job_name, event_type, created_at);

                CREATE TABLE IF NOT EXISTS ack_tracker (
                    id              INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id        TEXT    NOT NULL UNIQUE,  -- references job_events.event_id
                    job_name        TEXT    NOT NULL,
                    sent_at         TEXT    NOT NULL,         -- ISO-8601 UTC
                    acked_at        TEXT,                     -- NULL until ACK received
                    ack_deadline    TEXT    NOT NULL,         -- sent_at + timeout
                    alerted         INTEGER NOT NULL DEFAULT 0  -- 1 once silence-alert fired
                );

                CREATE TABLE IF NOT EXISTS flap_counters (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_name    TEXT    NOT NULL,
                    window_start TEXT   NOT NULL,  -- ISO-8601 UTC start of current window
                    count       INTEGER NOT NULL DEFAULT 0,
                    last_seen   TEXT    NOT NULL,
                    UNIQUE (job_name, window_start)
                );
                """
            )

    # ------------------------------------------------------------------
    # Context manager for connections
    # ------------------------------------------------------------------
    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path, isolation_level=None, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        try:
            yield conn
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Job Events
    # ------------------------------------------------------------------
    def record_event(
        self,
        event_id: str,
        job_name: str,
        event_type: str,
        severity: str = "INFO",
        message: str = "",
    ) -> None:
        """Insert a single job lifecycle event (idempotent on event_id)."""
        now = _utcnow()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO job_events
                    (event_id, job_name, event_type, severity, message, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (event_id, job_name, event_type, severity, message, now),
            )

    def get_recent_failures(
        self, since: datetime, severity_filter: Optional[str] = None
    ) -> list[sqlite3.Row]:
        """Return failure events newer than `since`, optionally filtered by severity."""
        with self._connect() as conn:
            if severity_filter:
                rows = conn.execute(
                    """
                    SELECT * FROM job_events
                    WHERE event_type = 'failure'
                      AND severity    = ?
                      AND created_at >= ?
                    ORDER BY created_at DESC
                    """,
                    (severity_filter, since.isoformat()),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM job_events
                    WHERE event_type = 'failure'
                      AND created_at >= ?
                    ORDER BY created_at DESC
                    """,
                    (since.isoformat(),),
                ).fetchall()
        return rows

    def summary_counts(self, since: datetime) -> dict:
        """Return start/success/failure counts since a given time (used by heartbeat)."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT event_type, COUNT(*) as cnt
                FROM job_events
                WHERE created_at >= ?
                GROUP BY event_type
                """,
                (since.isoformat(),),
            ).fetchall()
        return {r["event_type"]: r["cnt"] for r in rows}

    # ------------------------------------------------------------------
    # ACK Tracker
    # ------------------------------------------------------------------
    def register_sent(
        self,
        event_id: str,
        job_name: str,
        ack_timeout_seconds: int = 7200,
    ) -> None:
        """Mark a job as "sent / in-flight".  Start the ACK countdown."""
        now_dt = datetime.now(timezone.utc)
        deadline = now_dt + timedelta(seconds=ack_timeout_seconds)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO ack_tracker
                    (event_id, job_name, sent_at, acked_at, ack_deadline, alerted)
                VALUES (?, ?, ?, NULL, ?, 0)
                """,
                (event_id, job_name, now_dt.isoformat(), deadline.isoformat()),
            )

    def record_ack(self, event_id: str) -> None:
        """Mark an in-flight job as acknowledged / completed successfully."""
        now = _utcnow()
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE ack_tracker SET acked_at = ? WHERE event_id = ?",
                (now, event_id),
            )

    def get_overdue_unacked(self) -> list[sqlite3.Row]:
        """
        Return all jobs that are past their ACK deadline and have not yet fired a
        silence-alert.  Caller should call `mark_alerted` for each returned row.
        """
        now = _utcnow()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM ack_tracker
                WHERE acked_at   IS NULL
                  AND ack_deadline < ?
                  AND alerted      = 0
                ORDER BY sent_at ASC
                """,
                (now,),
            ).fetchall()
        return rows

    def mark_alerted(self, event_id: str) -> None:
        """Prevent duplicate silence-alerts for the same event."""
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE ack_tracker SET alerted = 1 WHERE event_id = ?",
                (event_id,),
            )

    # ------------------------------------------------------------------
    # Flap Counters
    # ------------------------------------------------------------------
    def increment_flap(self, job_name: str, window_seconds: int = 3600) -> int:
        """
        Increment failure count for `job_name` within the current window.
        Returns the new running total so callers can decide whether to fire a grouped alert.
        """
        now_dt = datetime.now(timezone.utc)
        window_start = (
            now_dt - timedelta(seconds=now_dt.timestamp() % window_seconds)
        ).replace(microsecond=0)

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO flap_counters (job_name, window_start, count, last_seen)
                VALUES (?, ?, 1, ?)
                ON CONFLICT (job_name, window_start)
                DO UPDATE SET count = count + 1, last_seen = excluded.last_seen
                """,
                (job_name, window_start.isoformat(), now_dt.isoformat()),
            )
            row = conn.execute(
                "SELECT count FROM flap_counters WHERE job_name = ? AND window_start = ?",
                (job_name, window_start.isoformat()),
            ).fetchone()
        return row["count"] if row else 1

    def get_flap_count(self, job_name: str, window_seconds: int = 3600) -> int:
        """Return current flap count for a job in the active window."""
        now_dt = datetime.now(timezone.utc)
        window_start = (
            now_dt - timedelta(seconds=now_dt.timestamp() % window_seconds)
        ).replace(microsecond=0)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT count FROM flap_counters WHERE job_name = ? AND window_start = ?",
                (job_name, window_start.isoformat()),
            ).fetchone()
        return row["count"] if row else 0

    def reset_flap(self, job_name: str, window_seconds: int = 3600) -> None:
        """Reset the flap counter (e.g. after a grouped alert has been sent)."""
        now_dt = datetime.now(timezone.utc)
        window_start = (
            now_dt - timedelta(seconds=now_dt.timestamp() % window_seconds)
        ).replace(microsecond=0)
        with self._lock, self._connect() as conn:
            conn.execute(
                "DELETE FROM flap_counters WHERE job_name = ? AND window_start = ?",
                (job_name, window_start.isoformat()),
            )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def total_events_since(self, since: datetime) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) as cnt FROM job_events WHERE created_at >= ?",
                (since.isoformat(),),
            ).fetchone()
        return row["cnt"] if row else 0


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()
