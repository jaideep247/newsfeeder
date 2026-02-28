"""
Train the collaborative filtering model on interaction logs from Firestore.
Usage:
    python -m ml.train_cf --epochs 10 --embed_dim 128
"""
import argparse
import numpy as np
import tensorflow as tf
from firebase_admin import firestore
from core.firebase import init_firebase
from ml.models import CollaborativeFilterModel

# Implicit feedback weights
ACTION_WEIGHTS = {
    "like": 1.0, "save": 0.9, "share": 0.8,
    "read": 0.4, "skip": -0.3, "dislike": -1.0,
}


def load_interactions(db: firestore.Client):
    logs = db.collection("interaction_logs").stream()
    user_ids, article_ids, scores = [], [], []
    uid_map: dict[str, int] = {}
    aid_map: dict[str, int] = {}

    for log in logs:
        data = log.to_dict()
        uid = data["user_id"]
        aid = data["article_id"]
        weight = ACTION_WEIGHTS.get(data.get("action", "read"), 0.0)
        if weight == 0:
            continue
        if uid not in uid_map:
            uid_map[uid] = len(uid_map)
        if aid not in aid_map:
            aid_map[aid] = len(aid_map)
        user_ids.append(uid_map[uid])
        article_ids.append(aid_map[aid])
        scores.append(weight)

    return (
        np.array(user_ids, dtype=np.int32),
        np.array(article_ids, dtype=np.int32),
        np.array(scores, dtype=np.float32),
        uid_map,
        aid_map,
    )


def train(epochs: int = 10, embed_dim: int = 128, batch_size: int = 512):
    init_firebase()
    db = firestore.client()
    user_ids, article_ids, scores, uid_map, aid_map = load_interactions(db)

    if len(user_ids) == 0:
        print("No interactions found — skipping training.")
        return

    model = CollaborativeFilterModel(
        n_users=len(uid_map) + 1,
        n_articles=len(aid_map) + 1,
        embed_dim=embed_dim,
    )
    model.compile(optimizer="adam", loss="mse")
    model.fit(
        x=(user_ids, article_ids),
        y=scores,
        batch_size=batch_size,
        epochs=epochs,
        validation_split=0.1,
    )
    model.save("models/collaborative_filter")
    print("Model saved to models/collaborative_filter")

    # Update user embedding vectors in Firestore
    _update_user_embeddings(model, uid_map, db)


def _update_user_embeddings(
    model: CollaborativeFilterModel,
    uid_map: dict[str, int],
    db: firestore.Client,
):
    user_embed_layer = model.user_embed
    for uid, idx in uid_map.items():
        vec = user_embed_layer(tf.constant([idx])).numpy()[0].tolist()
        db.collection("users").document(uid).update({"embedding_vector": vec})
    print(f"Updated embeddings for {len(uid_map)} users.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--embed_dim", type=int, default=128)
    args = parser.parse_args()
    train(epochs=args.epochs, embed_dim=args.embed_dim)
