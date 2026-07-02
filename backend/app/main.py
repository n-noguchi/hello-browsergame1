"""FastAPI アプリ本体: 残響の地下迷宮 バックエンド。

- lifespan で DB 初期化と Keycloak OIDC 初期化を行う。
- REST API（auth / character / rooms）と静的リソースを提供。
- プレイ中のリアルタイム同期は /ws/rooms/{code}（app/ws.py, P4）。
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from .auth import init_oauth
from .config import settings
from .db import init_db
from .routers import auth, character, inventory, rooms

STATIC_DIR = os.getenv("STATIC_DIR", "static")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """起動時: テーブル作成 → Keycloak discovery 取得（起動待ち含む）。"""
    init_db()
    init_oauth()
    yield


app = FastAPI(title="残響の地下迷宮 — Echoes of the Abyss", lifespan=lifespan)

app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret,
    same_site="lax",
    https_only=False,
)

# 静的リソース（JS/CSS/画像）
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# REST ルータ
app.include_router(auth.router)
app.include_router(character.router)
app.include_router(rooms.router)
app.include_router(inventory.router)

# WebSocket ルータ（Co-op 同期）
from .ws import router as ws_router  # noqa: E402

app.include_router(ws_router)


@app.get("/")
async def index():
    """ゲームのルート画面（SPA エントリ）。"""
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/health")
async def health():
    return {"status": "ok"}
