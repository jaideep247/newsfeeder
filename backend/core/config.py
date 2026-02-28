from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    redis_url: str = "redis://localhost:6379/0"
    firebase_credentials: str = "firebase-adminsdk.json"
    news_api_key: str = ""
    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24 * 7  # 1 week
    feed_cache_ttl: int = 300  # seconds
    feed_page_size: int = 20

    class Config:
        env_file = ".env"


settings = Settings()
