from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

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


# ── Enterprise monitoring endpoints ──────────────────────────────────────────

@app.get("/monitoring/dashboard", response_class=HTMLResponse, tags=["monitoring"])
def monitoring_dashboard():
    """Serve the live HTML support dashboard."""
    from monitoring.agent import build_agent
    agent = build_agent()
    path = agent.render_dashboard()
    with open(path, "r", encoding="utf-8") as fh:
        return HTMLResponse(content=fh.read())


@app.get("/monitoring/heartbeat", tags=["monitoring"])
def monitoring_heartbeat():
    """Trigger an on-demand heartbeat and return the stats JSON."""
    from monitoring.agent import build_agent
    agent = build_agent()
    return JSONResponse(content=agent.send_heartbeat())


@app.get("/monitoring/overdue-acks", tags=["monitoring"])
def monitoring_overdue_acks():
    """Return jobs that have exceeded the ACK timeout (silent failures)."""
    from monitoring.agent import build_agent
    agent = build_agent()
    fired = agent.scan_overdue_acks()
    return JSONResponse(content={"silent_failures": fired})
