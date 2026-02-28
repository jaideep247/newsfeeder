import json
from fastapi import APIRouter, Depends, Query
from core.deps import get_current_user, CurrentUser
from core.redis_client import get_redis
from core.config import settings
from ml.recommendation_engine import HybridRecommendationEngine

router = APIRouter()
_engine: HybridRecommendationEngine | None = None


def get_engine() -> HybridRecommendationEngine:
    global _engine
    if _engine is None:
        _engine = HybridRecommendationEngine()
    return _engine


@router.get("/feed")
def get_feed(
    limit: int = Query(default=20, le=50),
    cursor: str | None = Query(default=None),
    user: CurrentUser = Depends(get_current_user),
    engine: HybridRecommendationEngine = Depends(get_engine),
):
    cache = get_redis()
    cache_key = f"feed:{user.uid}:{cursor or 'start'}"
    cached = cache.get(cache_key)
    if cached:
        return json.loads(cached)

    articles = engine.get_recommendations(user.uid, limit=limit, cursor=cursor)
    next_cursor = articles[-1]["article_id"] if articles else None
    response = {"articles": articles, "next_cursor": next_cursor}
    cache.setex(cache_key, settings.feed_cache_ttl, json.dumps(response))
    return response
