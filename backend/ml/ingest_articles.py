"""
Fetches articles from NewsAPI and stores them in Firestore with content vectors.
Usage:
    python -m ml.ingest_articles --sources techcrunch,bbc-news
Schedule via Celery beat every 30 minutes.
"""
import argparse
import hashlib
import re
from datetime import datetime, timezone

import httpx
import numpy as np
from firebase_admin import firestore
from sklearn.feature_extraction.text import TfidfVectorizer

from core.config import settings
from core.firebase import init_firebase

NEWS_API_URL = "https://newsapi.org/v2/top-headlines"
EMBED_DIM = 128


def _sha256(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:20]


def _vectorize(texts: list[str], dim: int = EMBED_DIM) -> list[list[float]]:
    """
    Lightweight TF-IDF → truncated SVD to produce dim-dimensional vectors.
    Replace with sentence-transformers for production quality.
    """
    from sklearn.decomposition import TruncatedSVD
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import Normalizer

    if not texts:
        return []
    pipeline = make_pipeline(
        TfidfVectorizer(max_features=10_000, stop_words="english"),
        TruncatedSVD(n_components=min(dim, len(texts) - 1) if len(texts) > 1 else 1),
        Normalizer(norm="l2"),
    )
    matrix = pipeline.fit_transform(texts)
    # Pad or truncate to exactly dim dimensions
    result = np.zeros((len(texts), dim), dtype=np.float32)
    cols = min(matrix.shape[1], dim)
    result[:, :cols] = matrix[:, :cols]
    return result.tolist()


def ingest(sources: str = "", page_size: int = 100):
    init_firebase()
    db = firestore.client()

    params: dict = {"apiKey": settings.news_api_key, "pageSize": page_size, "language": "en"}
    if sources:
        params["sources"] = sources
    else:
        params["country"] = "us"

    with httpx.Client() as client:
        resp = client.get(NEWS_API_URL, params=params, timeout=15)
    resp.raise_for_status()
    raw_articles = resp.json().get("articles", [])

    texts = [
        f"{a.get('title', '')} {a.get('description', '')} {a.get('content', '')}"
        for a in raw_articles
    ]
    vectors = _vectorize(texts)

    batch = db.batch()
    for i, article in enumerate(raw_articles):
        url = article.get("url", "")
        if not url:
            continue
        doc_id = _sha256(url)
        ref = db.collection("articles").document(doc_id)

        # Simple topic tagging via keyword matching
        text_lower = texts[i].lower()
        topics = [
            t for t in [
                "technology", "business", "politics", "science",
                "sports", "culture", "health", "environment",
            ]
            if t in text_lower
        ]
        if not topics:
            topics = ["general"]

        source = article.get("source", {})
        batch.set(
            ref,
            {
                "article_id": doc_id,
                "title": article.get("title", ""),
                "summary": (article.get("description") or "")[:500],
                "url": url,
                "source": {
                    "id": source.get("id") or "",
                    "name": source.get("name") or "",
                    "credibility_score": 0.75,  # default; override via editorial whitelist
                },
                "published_at": article.get("publishedAt") or datetime.now(timezone.utc).isoformat(),
                "topics": topics,
                "content_vector": vectors[i],
                "trending_score": 0.5,
                "thumbnail_url": article.get("urlToImage") or "",
                "engagement_stats": {"views": 0, "likes": 0, "shares": 0},
            },
            merge=True,
        )

    batch.commit()
    print(f"Ingested {len(raw_articles)} articles.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sources", default="")
    parser.add_argument("--page_size", type=int, default=100)
    args = parser.parse_args()
    ingest(sources=args.sources, page_size=args.page_size)
