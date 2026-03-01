"""
Enterprise Agent Factory.

``build_agent()`` reads ``agent_config.yaml``, wires up all monitoring
subsystems, and returns a ready-to-use ``SupportAgent`` instance.

The ``SupportAgent`` is the single entry point used by Celery tasks and the
FastAPI ``/monitoring`` endpoints.  It exposes:
  - agent.on_job_start(job_name, event_id)
  - agent.on_job_success(job_name, event_id)
  - agent.on_job_failure(job_name, event_id, message, error_log)
  - agent.scan_overdue_acks()
  - agent.render_dashboard()
  - agent.send_heartbeat()

CPU priority throttling: the Celery worker is already started with
`--concurrency=1` in docker-compose; for bare-metal deployments the process
nice level is set to +10 inside ``build_agent()`` to avoid competing with
SAP GUI / Excel sessions.
"""
from __future__ import annotations

import logging
import os

import yaml

from monitoring.alerting import Alert, AlertDispatcher, SlackAlerter, TeamsAlerter
from monitoring.audit_logger import audit_error, audit_info, audit_warning, get_audit_logger
from monitoring.dashboard import DashboardGenerator
from monitoring.flapping_detector import FlapAlert, FlappingDetector, SingleAlert
from monitoring.heartbeat import HeartbeatReporter
from monitoring.itsm import ITSMRouter, JiraAdapter, ServiceNowAdapter, TicketDraft
from monitoring.pattern_extractor import PatternExtractor
from monitoring.state_db import StateDB

logger = logging.getLogger(__name__)

_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "agent_config.yaml")


def build_agent(config_path: str = _CONFIG_PATH) -> "SupportAgent":
    """
    Parse ``agent_config.yaml`` and return a fully-wired ``SupportAgent``.
    Safe to call multiple times — returns a fresh instance each time.
    """
    cfg = _load_config(config_path)
    mon = cfg.get("monitoring", {})
    al  = cfg.get("alerting", {})
    it  = cfg.get("itsm", {})

    # Optionally lower process priority so the agent doesn't compete with
    # foreground apps (SAP GUI, Excel, etc.)
    _throttle_cpu()

    # --- State DB ---------------------------------------------------------
    db_path = mon.get("state_db_path", "monitoring_state.db")
    state_db = StateDB(db_path=db_path)

    # --- Audit logger -----------------------------------------------------
    audit_log = get_audit_logger(
        log_dir=mon.get("log_dir", "logs"),
        max_bytes=mon.get("log_max_bytes", 10 * 1024 * 1024),
        backup_count=mon.get("log_backup_count", 5),
    )

    # --- Flapping detector ------------------------------------------------
    detector = FlappingDetector(
        state_db=state_db,
        threshold=mon.get("flapping_threshold", 5),
        window_seconds=mon.get("flapping_window_seconds", 3600),
    )

    # --- Pattern extractor ------------------------------------------------
    extractor = PatternExtractor(patterns=cfg.get("patterns"))

    # --- Alerting ---------------------------------------------------------
    slack_cfg = al.get("slack", {})
    teams_cfg = al.get("teams", {})

    slack = SlackAlerter(
        webhook_url=slack_cfg.get("webhook_url", ""),
        channel=slack_cfg.get("channel", "#newsfeeder-alerts"),
        min_severity=slack_cfg.get("min_severity", "P1"),
    ) if slack_cfg.get("enabled") else None

    teams = TeamsAlerter(
        webhook_url=teams_cfg.get("webhook_url", ""),
        min_severity=teams_cfg.get("min_severity", "P1"),
    ) if teams_cfg.get("enabled") else None

    dispatcher = AlertDispatcher(slack=slack, teams=teams)

    # --- ITSM -------------------------------------------------------------
    snow_cfg  = it.get("servicenow", {})
    jira_cfg  = it.get("jira", {})

    snow = ServiceNowAdapter(
        instance_url=snow_cfg.get("instance_url", ""),
        username=snow_cfg.get("username", ""),
        assignment_group=snow_cfg.get("assignment_group", "L2-Support"),
    ) if snow_cfg.get("enabled") else None

    jira = JiraAdapter(
        base_url=jira_cfg.get("base_url", ""),
        email=jira_cfg.get("email", ""),
        project_key=jira_cfg.get("project_key", "SUPP"),
        issue_type=jira_cfg.get("issue_type", "Bug"),
    ) if jira_cfg.get("enabled") else None

    itsm = ITSMRouter(snow=snow, jira=jira)

    # --- Dashboard --------------------------------------------------------
    dashboard = DashboardGenerator(
        state_db=state_db,
        output_path=mon.get("dashboard_output", "reports/dashboard.html"),
    )

    # --- Heartbeat --------------------------------------------------------
    heartbeat = HeartbeatReporter(state_db=state_db, dispatcher=dispatcher)

    return SupportAgent(
        state_db=state_db,
        detector=detector,
        extractor=extractor,
        dispatcher=dispatcher,
        itsm=itsm,
        dashboard=dashboard,
        heartbeat=heartbeat,
        audit_log=audit_log,
        ack_timeout=mon.get("ack_timeout_seconds", 7200),
        keywords=cfg.get("keywords", {}),
    )


class SupportAgent:
    """
    Orchestrator — coordinates all monitoring subsystems for a single job event.
    """

    def __init__(
        self,
        state_db: StateDB,
        detector: FlappingDetector,
        extractor: PatternExtractor,
        dispatcher: AlertDispatcher,
        itsm: ITSMRouter,
        dashboard: DashboardGenerator,
        heartbeat: HeartbeatReporter,
        audit_log: logging.Logger,
        ack_timeout: int = 7200,
        keywords: dict | None = None,
    ) -> None:
        self._db        = state_db
        self._detector  = detector
        self._extractor = extractor
        self._dispatcher = dispatcher
        self._itsm      = itsm
        self._dashboard = dashboard
        self._heartbeat = heartbeat
        self._log       = audit_log
        self._ack_timeout = ack_timeout
        self._keywords  = keywords or {}

    # ------------------------------------------------------------------
    # Job lifecycle hooks (call from Celery tasks)
    # ------------------------------------------------------------------

    def on_job_start(self, job_name: str, event_id: str) -> None:
        """Register that a job has started and begin the ACK countdown."""
        self._db.record_event(event_id, job_name, "start")
        self._db.register_sent(event_id, job_name, self._ack_timeout)
        audit_info("JOB_START", f"job={job_name} event_id={event_id}", self._log)

    def on_job_success(self, job_name: str, event_id: str) -> None:
        """Mark a job as successfully completed; cancel the ACK timer."""
        self._db.record_event(event_id, job_name, "success")
        self._db.record_ack(event_id)
        audit_info("JOB_SUCCESS", f"job={job_name} event_id={event_id}", self._log)

    def on_job_failure(
        self,
        job_name: str,
        event_id: str,
        message: str = "",
        error_log: str = "",
    ) -> None:
        """
        Handle a job failure end-to-end:
          1. Persist event to SQLite.
          2. Extract entity IDs (article IDs, error codes, etc.).
          3. Run through FlappingDetector — may suppress or group the alert.
          4. Dispatch alert via Slack / Teams.
          5. Draft ITSM ticket for P1 events.
          6. Write to audit log.
        """
        severity = self._extractor.classify_severity(message, self._keywords)
        entities = self._extractor.extract(message + " " + error_log)

        self._db.record_event(event_id, job_name, "failure", severity, message)
        audit_warning(
            "JOB_FAILURE",
            f"job={job_name} sev={severity} event_id={event_id} msg={message[:120]}",
            self._log,
        )

        result = self._detector.record_failure(job_name, event_id, message, severity)

        if result is None:
            # Accumulating; below threshold — no alert yet
            audit_info(
                "ALERT_SUPPRESSED",
                f"job={job_name} count={self._detector.current_flap_count(job_name)}",
                self._log,
            )
            return

        if isinstance(result, FlapAlert):
            alert = Alert(
                title=f"Flapping Detected: {job_name}",
                message=result.message,
                severity=result.severity,
                job_name=job_name,
                entities=entities.to_dict(),
            )
            audit_warning("FLAP_ALERT", result.message, self._log)
        else:
            alert = Alert(
                title=f"Job Failure: {job_name}",
                message=message or f"Job [{job_name}] failed.",
                severity=severity,
                job_name=job_name,
                entities=entities.to_dict(),
            )

        self._dispatcher.dispatch(alert)

        # Draft ITSM ticket for P1 only (auto-submit if adapters are enabled)
        if severity == "P1":
            draft = TicketDraft(
                title=alert.title,
                description=alert.message,
                severity=severity,
                job_name=job_name,
                error_log=error_log[:2000],
                entities=entities.to_dict(),
            )
            ticket_results = self._itsm.submit(draft)
            if ticket_results:
                audit_info("ITSM_TICKET_DRAFTED", str(ticket_results), self._log)

    # ------------------------------------------------------------------
    # Scheduled scans (call from Celery beat)
    # ------------------------------------------------------------------

    def scan_overdue_acks(self) -> list[dict]:
        """
        Check for jobs that exceeded the ACK timeout (silent failures).
        Fires an alert and marks each as alerted to prevent duplicates.
        """
        overdue = self._db.get_overdue_unacked()
        fired: list[dict] = []

        for row in overdue:
            self._db.mark_alerted(row["event_id"])
            msg = (
                f"Job [{row['job_name']}] sent at {row['sent_at']} "
                f"has not been acknowledged. ACK deadline was {row['ack_deadline']}."
            )
            alert = Alert(
                title=f"Silent Failure: {row['job_name']}",
                message=msg,
                severity="P1",
                job_name=row["job_name"],
            )
            self._dispatcher.dispatch(alert)
            audit_error("SILENT_FAILURE", msg, self._log)
            fired.append({"job_name": row["job_name"], "event_id": row["event_id"]})

        return fired

    def render_dashboard(self, window_hours: int = 24) -> str:
        """Re-render the HTML dashboard and return the output path."""
        path = self._dashboard.render(window_hours=window_hours)
        audit_info("DASHBOARD_RENDERED", f"path={path}", self._log)
        return path

    def send_heartbeat(self) -> dict:
        """Fire the daily heartbeat summary."""
        stats = self._heartbeat.send()
        audit_info("HEARTBEAT_SENT", str(stats), self._log)
        return stats


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _load_config(path: str) -> dict:
    try:
        with open(path, "r") as fh:
            return yaml.safe_load(fh) or {}
    except FileNotFoundError:
        logger.warning("agent_config.yaml not found at %s — using defaults.", path)
        return {}
    except yaml.YAMLError as exc:
        logger.error("Failed to parse agent_config.yaml: %s", exc)
        return {}


def _throttle_cpu() -> None:
    """Lower process nice level on POSIX systems for resource throttling."""
    try:
        os.nice(10)   # +10 = low priority; won't affect Windows (raises OSError)
    except (OSError, AttributeError):
        pass  # Windows or restricted environment — silently skip
