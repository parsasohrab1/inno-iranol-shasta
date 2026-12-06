"""LDPO API and dashboard."""

from __future__ import annotations

import sys
import time
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ldpo.live import live_state  # noqa: E402
from ldpo.pipeline import build_snapshot  # noqa: E402

app = FastAPI(title="LDPO", version="1.0.0")
app.state.started = time.time()
app.state.snap = None


def snapshot():
    if app.state.snap is None:
        app.state.snap = build_snapshot()
        app.state.started = time.time()
    return app.state.snap


@app.get("/api/health")
def health():
    return {"ok": True, "product": "LDPO", "trl": 5}


@app.get("/api/snapshot")
def api_snapshot():
    return snapshot()


@app.get("/api/live")
def api_live():
    return live_state(snapshot(), time.time(), app.state.started)


@app.get("/")
def index():
    return FileResponse(ROOT / "frontend" / "dashboard.html")
