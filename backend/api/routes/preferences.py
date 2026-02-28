from fastapi import APIRouter, Depends
from pydantic import BaseModel
from firebase_admin import firestore
from core.deps import get_current_user, CurrentUser
from core.redis_client import get_redis

router = APIRouter()


class PreferencesRequest(BaseModel):
    topics: list[str]
    sources: list[str]
    novelty_weight: float = 0.2
    bias_slider: float = 0.5


@router.put("/preferences")
def update_preferences(
    body: PreferencesRequest,
    user: CurrentUser = Depends(get_current_user),
):
    db = firestore.client()
    db.collection("users").document(user.uid).update(
        {
            "preferences": body.model_dump(),
            "onboarding_complete": True,
            "cold_start": False,
        }
    )
    cache = get_redis()
    for key in cache.scan_iter(f"feed:{user.uid}:*"):
        cache.delete(key)
    return {"status": "updated"}
