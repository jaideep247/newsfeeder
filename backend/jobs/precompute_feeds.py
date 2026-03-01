"""
Celery worker + beat schedule.
Pre-warms Redis feed caches for active users every 4 minutes,
and ingests fresh articles from NewsAPI every 30 minutes.

Enterprise additions:
  - Every job records start/success/failure events to the SQLite state store.
  - `scan_overdue_acks`  runs every 15 minutes to detect silent failures.
  - `render_dashboard`   runs every 30 minutes to refresh the HTML report.
  - `send_heartbeat`     runs daily at 08:00 to confirm the agent is alive.

Start:
    celery -A jobs.precompute_feeds worker --loglevel=info --beat
"""
import json
import uuid
from celery import Celery
from celery.schedules import crontab
from core.config import settings
from core.redis_client import get_redis

app = Celery("newsfeeder", broker=settings.redis_url, backend=settings.redis_url)

app.conf.beat_schedule = {
    "precompute-active-feeds": {
        "task": "jobs.precompute_feeds.precompute_active_feeds",
        "schedule": 240.0,  # every 4 minutes
    },
    "ingest-articles": {
        "task": "jobs.precompute_feeds.ingest_articles_task",
        "schedule": 1800.0,  # every 30 minutes
    },
    # ── Enterprise monitoring tasks ──────────────────────────────────
    "scan-overdue-acks": {
        "task": "jobs.precompute_feeds.scan_overdue_acks_task",
        "schedule": 900.0,  # every 15 minutes
    },
    "render-dashboard": {
        "task": "jobs.precompute_feeds.render_dashboard_task",
        "schedule": 1800.0,  # every 30 minutes
    },
    "daily-heartbeat": {
        "task": "jobs.precompute_feeds.send_heartbeat_task",
        "schedule": crontab(hour=8, minute=0),  # 08:00 server time daily
    },
}


def _agent():
    """Lazily build the support agent to avoid import-time side-effects."""
    from monitoring.agent import build_agent
    return build_agent()


# ── Existing tasks (instrumented) ────────────────────────────────────────────

@app.task(bind=True, max_retries=3)
def precompute_user_feed(self, user_id: str):
    from core.firebase import init_firebase
    from ml.recommendation_engine import HybridRecommendationEngine

    event_id = f"feed-{user_id}-{uuid.uuid4().hex[:8]}"
    agent = _agent()
    agent.on_job_start("precompute_user_feed", event_id)

    init_firebase()
    engine = HybridRecommendationEngine()
    try:
        articles = engine.get_recommendations(user_id, limit=50)
        payload = json.dumps({"articles": articles, "next_cursor": None})
        get_redis().setex(f"feed:{user_id}:start", settings.feed_cache_ttl, payload)
        agent.on_job_success("precompute_user_feed", event_id)
    except Exception as exc:
        agent.on_job_failure(
            "precompute_user_feed",
            event_id,
            message=str(exc),
            error_log=repr(exc),
        )
        raise self.retry(exc=exc, countdown=30)


@app.task
def precompute_active_feeds():
    """Schedule individual feed pre-computation for all recently active users."""
    from firebase_admin import firestore
    from core.firebase import init_firebase
    from datetime import datetime, timedelta, timezone

    init_firebase()
    db = firestore.client()
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    logs = (
        db.collection("interaction_logs")
        .where("timestamp", ">=", cutoff)
        .stream()
    )
    seen: set[str] = set()
    for log in logs:
        uid = log.to_dict().get("user_id", "")
        if uid and uid not in seen:
            seen.add(uid)
            precompute_user_feed.delay(uid)


@app.task
def ingest_articles_task():
    from ml.ingest_articles import ingest
    from core.firebase import init_firebase

    event_id = f"ingest-{uuid.uuid4().hex[:12]}"
    agent = _agent()
    agent.on_job_start("ingest_articles_task", event_id)

    init_firebase()
    try:
        ingest(page_size=100)
        agent.on_job_success("ingest_articles_task", event_id)
    except Exception as exc:
        agent.on_job_failure(
            "ingest_articles_task",
            event_id,
            message=str(exc),
            error_log=repr(exc),
        )
        raise


# ── Enterprise monitoring tasks ───────────────────────────────────────────────

@app.task
def scan_overdue_acks_task():
    """Detect jobs that started but never completed (silent failures)."""
    _agent().scan_overdue_acks()


@app.task
def render_dashboard_task():
    """Refresh the HTML dashboard report."""
    _agent().render_dashboard()


@app.task
def send_heartbeat_task():
    """Daily 08:00 health-check ping — proves the agent is still alive."""
    _agent().send_heartbeat()
