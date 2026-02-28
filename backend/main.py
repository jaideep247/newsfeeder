from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes import feed, interactions, preferences, auth
from core.firebase import init_firebase

app = FastAPI(title="NewsFeed API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

init_firebase()

app.include_router(auth.router, prefix="/auth", tags=["auth"])
app.include_router(feed.router, tags=["feed"])
app.include_router(interactions.router, tags=["interactions"])
app.include_router(preferences.router, tags=["preferences"])


@app.get("/health")
def health():
    return {"status": "ok"}
