"""
TensorFlow model definitions.
Run train_cf.py and train_encoder.py to produce saved models.
"""
import tensorflow as tf


class CollaborativeFilterModel(tf.keras.Model):
    """
    Matrix-factorisation model via dot-product of learned user/article embeddings.
    Trained on (user_id, article_id, implicit_score) triples.
    """

    def __init__(self, n_users: int, n_articles: int, embed_dim: int = 128):
        super().__init__()
        self.user_embed    = tf.keras.layers.Embedding(n_users, embed_dim, name="user_embed")
        self.article_embed = tf.keras.layers.Embedding(n_articles, embed_dim, name="article_embed")
        self.dot           = tf.keras.layers.Dot(axes=1, normalize=True, name="dot")

    def call(self, inputs: tuple[tf.Tensor, tf.Tensor]) -> tf.Tensor:  # type: ignore[override]
        user_id, article_id = inputs
        u = self.user_embed(user_id)
        a = self.article_embed(article_id)
        return self.dot([u, a])


def build_content_encoder(vocab_size: int = 50_000, embed_dim: int = 128) -> tf.keras.Model:
    """
    Simple bag-of-words encoder that projects article text into the shared embedding space.
    Replace GlobalAveragePooling with a Transformer encoder for higher quality.
    """
    return tf.keras.Sequential(
        [
            tf.keras.layers.Embedding(vocab_size, embed_dim, mask_zero=True),
            tf.keras.layers.GlobalAveragePooling1D(),
            tf.keras.layers.Dense(embed_dim, activation="relu"),
            tf.keras.layers.Lambda(
                lambda x: tf.math.l2_normalize(x, axis=1),
                name="l2_norm",
            ),
        ],
        name="content_encoder",
    )
