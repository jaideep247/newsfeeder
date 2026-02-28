from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import Literal
from firebase_admin import firestore
from core.deps import get_current_user, CurrentUser
from core.redis_client import get_redis

router = APIRouter()

ActionType = Literal["like", "dislike", "read", "save", "share", "skip"]


class InteractionRequest(BaseModel):
    article_id: str
    action: ActionType
    dwell_time_seconds: int = 0
    session_id: str = ""


@router.post("/interaction", status_code=201)
def log_interaction(
    body: InteractionRequest,
    user: CurrentUser = Depends(get_current_user),
):
    db = firestore.client()
    db.collection("interaction_logs").add(
        {
            "user_id": user.uid,
            "article_id": body.article_id,
            "action": body.action,
            "dwell_time_seconds": body.dwell_time_seconds,
            "timestamp": firestore.SERVER_TIMESTAMP,
            "session_id": body.session_id,
        }
    )
    # Invalidate user feed cache so next fetch reflects new signal
    cache = get_redis()
    for key in cache.scan_iter(f"feed:{user.uid}:*"):
        cache.delete(key)
    return {"status": "ok"}
