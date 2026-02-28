"""
Hybrid Recommendation Engine
─────────────────────────────
Blend:  50% Collaborative Filtering  (user-user similarity)
        30% Content-Based             (cosine similarity on TF-IDF / embedding vectors)
        20% Trending Discovery        (novelty / cold-start guard)
"""

from __future__ import annotations

import logging
import os
from typing import Optional

import numpy as np
from firebase_admin import firestore
from sklearn.metrics.pairwise import cosine_similarity

logger = logging.getLogger(__name__)

ALL_TOPICS = {
    "politics", "science", "sports", "culture",
    "health", "environment", "technology", "business",
}

# Action weights used when scoring interaction history
ACTION_WEIGHTS: dict[str, float] = {
    "like": 1.0,
    "save": 0.9,
    "share": 0.8,
    "read": 0.4,
    "skip": -0.3,
    "dislike": -1.0,
}


class HybridRecommendationEngine:
    def __init__(self, novelty_weight: float = 0.20):
        self.novelty_weight = novelty_weight
        self._cf_model = None       # loaded lazily
        self._encoder = None        # loaded lazily

    # ──────────────────────────────────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────────────────────────────────

    def get_recommendations(
        self,
        user_id: str,
        limit: int = 20,
        cursor: Optional[str] = None,
    ) -> list[dict]:
        db = firestore.client()
        user_doc = db.collection("users").document(user_id).get()
        if not user_doc.exists:
            return []

        user = user_doc.to_dict()

        if user.get("cold_start", True):
            return self._cold_start_recs(user, limit)

        cf_scores      = self._collaborative_scores(user_id, user, db)
        content_scores = self._content_scores(user, db)
        trending       = self._trending_scores(db)

        # Weighted blend
        article_ids = set(cf_scores) | set(content_scores)
        blended: dict[str, float] = {}
        for aid in article_ids:
            blended[aid] = (
                0.50 * cf_scores.get(aid, 0.0)
                + 0.30 * content_scores.get(aid, 0.0)
                + 0.20 * trending.get(aid, 0.0)
            )

        n_novel    = max(1, int(limit * self.novelty_weight))
        n_personal = limit - n_novel

        ranked     = sorted(blended.items(), key=lambda x: x[1], reverse=True)
        personal   = [aid for aid, _ in ranked[: n_personal * 2]]
        novel_ids  = self._discovery_recs(user, n_novel, db)

        final_ids = self._filter_seen(
            user_id, personal[:n_personal] + novel_ids, db
        )

        # Cursor-based pagination: skip articles before cursor
        if cursor and cursor in final_ids:
            idx = final_ids.index(cursor) + 1
            final_ids = final_ids[idx:]

        return self._fetch_articles(final_ids[:limit], db)

    # ──────────────────────────────────────────────────────────────────────────
    # Collaborative Filtering
    # ──────────────────────────────────────────────────────────────────────────

    def _collaborative_scores(
        self, user_id: str, user: dict, db: firestore.Client
    ) -> dict[str, float]:
        user_vec = np.array(user.get("embedding_vector", [0.0] * 128), dtype=np.float32).reshape(1, -1)
        similar_users = self._nearest_users(user_vec, user_id, db, k=30)

        scores: dict[str, float] = {}
        for sim_uid, sim_score in similar_users:
            logs = (
                db.collection("interaction_logs")
                .where("user_id", "==", sim_uid)
                .where("action", "in", ["like", "save"])
                .limit(20)
                .stream()
            )
            for log in logs:
                aid = log.to_dict()["article_id"]
                scores[aid] = scores.get(aid, 0.0) + sim_score
        return scores

    def _nearest_users(
        self,
        user_vec: np.ndarray,
        exclude_uid: str,
        db: firestore.Client,
        k: int = 30,
    ) -> list[tuple[str, float]]:
        """
        In production replace with FAISS / Vertex AI ANN index.
        This naive implementation fetches up to 200 active users for demo purposes.
        """
        docs = db.collection("users").where("cold_start", "==", False).limit(200).stream()
        results: list[tuple[str, float]] = []
        for doc in docs:
            if doc.id == exclude_uid:
                continue
            data = doc.to_dict()
            vec = np.array(data.get("embedding_vector", [0.0] * 128), dtype=np.float32).reshape(1, -1)
            sim = float(cosine_similarity(user_vec, vec)[0][0])
            results.append((doc.id, sim))
        results.sort(key=lambda x: x[1], reverse=True)
        return results[:k]

    # ──────────────────────────────────────────────────────────────────────────
    # Content-Based Filtering
    # ──────────────────────────────────────────────────────────────────────────

    def _content_scores(self, user: dict, db: firestore.Client) -> dict[str, float]:
        user_topics = user.get("preferences", {}).get("topics", [])
        if not user_topics:
            return {}

        user_vec = np.array(user.get("embedding_vector", [0.0] * 128), dtype=np.float32).reshape(1, -1)
        candidates = (
            db.collection("articles")
            .where("topics", "array_contains_any", user_topics)
            .order_by("published_at", direction=firestore.Query.DESCENDING)
            .limit(200)
            .stream()
        )
        scores: dict[str, float] = {}
        for doc in candidates:
            article = doc.to_dict()
            art_vec = np.array(
                article.get("content_vector", [0.0] * 128), dtype=np.float32
            ).reshape(1, -1)
            sim = float(cosine_similarity(user_vec, art_vec)[0][0])
            scores[doc.id] = sim
        return scores

    # ──────────────────────────────────────────────────────────────────────────
    # Trending
    # ──────────────────────────────────────────────────────────────────────────

    def _trending_scores(self, db: firestore.Client) -> dict[str, float]:
        docs = (
            db.collection("articles")
            .order_by("trending_score", direction=firestore.Query.DESCENDING)
            .limit(50)
            .stream()
        )
        return {doc.id: float(doc.to_dict().get("trending_score", 0.0)) for doc in docs}

    # ──────────────────────────────────────────────────────────────────────────
    # Cold-Start (new users → onboarding quiz prefs)
    # ──────────────────────────────────────────────────────────────────────────

    def _cold_start_recs(self, user: dict, limit: int) -> list[dict]:
        db = firestore.client()
        topics = user.get("preferences", {}).get("topics") or ["general"]
        docs = (
            db.collection("articles")
            .where("topics", "array_contains_any", topics)
            .order_by("trending_score", direction=firestore.Query.DESCENDING)
            .limit(limit)
            .stream()
        )
        return [doc.to_dict() for doc in docs]

    # ──────────────────────────────────────────────────────────────────────────
    # Discovery / Novelty (20 % of feed)
    # ──────────────────────────────────────────────────────────────────────────

    def _discovery_recs(
        self, user: dict, n: int, db: firestore.Client
    ) -> list[str]:
        user_topics = set(user.get("preferences", {}).get("topics", []))
        novel_topics = list(ALL_TOPICS - user_topics)[:3] or ["science"]
        docs = (
            db.collection("articles")
            .where("topics", "array_contains_any", novel_topics)
            .order_by("trending_score", direction=firestore.Query.DESCENDING)
            .limit(n * 3)
            .stream()
        )
        return [doc.id for doc in docs][:n]

    # ──────────────────────────────────────────────────────────────────────────
    # Helpers
    # ──────────────────────────────────────────────────────────────────────────

    def _filter_seen(
        self, user_id: str, ids: list[str], db: firestore.Client
    ) -> list[str]:
        seen = {
            log.to_dict()["article_id"]
            for log in db.collection("interaction_logs")
            .where("user_id", "==", user_id)
            .where("action", "in", ["read", "skip", "dislike"])
            .limit(500)
            .stream()
        }
        return [aid for aid in ids if aid not in seen]

    def _fetch_articles(self, ids: list[str], db: firestore.Client) -> list[dict]:
        results = []
        for aid in ids:
            doc = db.collection("articles").document(aid).get()
            if doc.exists:
                results.append({**doc.to_dict(), "article_id": doc.id})
        return results
