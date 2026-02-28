"""
Celery worker + beat schedule.
Pre-warms Redis feed caches for active users every 4 minutes,
and ingests fresh articles from NewsAPI every 30 minutes.

Start:
    celery -A jobs.precompute_feeds worker --loglevel=info --beat
"""
import json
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
}


@app.task(bind=True, max_retries=3)
def precompute_user_feed(self, user_id: str):
    from core.firebase import init_firebase
    from ml.recommendation_engine import HybridRecommendationEngine

    init_firebase()
    engine = HybridRecommendationEngine()
    try:
        articles = engine.get_recommendations(user_id, limit=50)
        payload = json.dumps({"articles": articles, "next_cursor": None})
        get_redis().setex(f"feed:{user_id}:start", settings.feed_cache_ttl, payload)
    except Exception as exc:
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

    init_firebase()
    ingest(page_size=100)
