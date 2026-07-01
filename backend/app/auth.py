"""OIDC 認証（Keycloak）。

コンテナ間通信の課題をここで解決する:
- ブラウザ向けリダイレクトURL(authorization/end_session)は公開URL(localhost)
- バックエンドが叩くURL(token/userinfo/jwks)は内部URL(host.docker.internal)
- issuer は Keycloak の KC_HOSTNAME=localhost 設定で localhost:8080 に固定 →
  discovery を取得後、内部向けエンドポイントだけ内部URLに置換して Authlib へ渡す。
"""

from __future__ import annotations

import logging
import time

import httpx
from authlib.integrations.starlette_client import OAuth
from fastapi import HTTPException, Request

from .config import settings

logger = logging.getLogger("echo.auth")

oauth = OAuth()

# バックエンドが直接叩くエンドポイント（内部URLへ置換対象）
_SERVER_SIDE_ENDPOINTS = (
    "token_endpoint",
    "userinfo_endpoint",
    "jwks_uri",
    "revocation_endpoint",
    "introspection_endpoint",
)


def _fetch_metadata(url: str, timeout: float = 120.0) -> dict:
    """Keycloak の起動を待ちながら discovery を取得（リトライ付き）。"""
    deadline = time.time() + timeout
    last_err: Exception | None = None
    while time.time() < deadline:
        try:
            resp = httpx.get(url, timeout=5.0)
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            logger.warning("Keycloak discovery 取得リトライ: %s", exc)
            time.sleep(2.0)
    raise RuntimeError(
        f"Keycloak の discovery が取得できません: {url} ({last_err})")


def init_oauth() -> None:
    """OAuth クライアントを初期化（main.py の lifespan で呼ぶ）。"""
    metadata = _fetch_metadata(settings.realm_internal_discovery)
    pub = settings.keycloak_url.rstrip("/")
    internal = settings.keycloak_internal_url.rstrip("/")
    # バックエンドが直接呼ぶエンドポイントを内部URLへ置換
    for key in _SERVER_SIDE_ENDPOINTS:
        val = metadata.get(key)
        if val and pub in val:
            metadata[key] = val.replace(pub, internal)
    logger.info("Keycloak OIDC 初期化完了 issuer=%s", metadata.get("issuer"))

    # register() は server_metadata(dict) 引数を受け付けないため、
    # 登録後に client の server_metadata(dict属性) を直接セットする。
    oauth.register(
        name="keycloak",
        client_id=settings.keycloak_client_id,
        client_secret=settings.keycloak_client_secret,
        client_kwargs={"scope": "openid profile email"},
    )
    oauth.keycloak.server_metadata = metadata


def require_user(request: Request) -> dict:
    """認証必須の依存性。未ログインなら 401。"""
    user = request.session.get("user")
    if not user:
        raise HTTPException(status_code=401, detail="not authenticated")
    return user


def current_user_sub(request: Request) -> str | None:
    return (request.session.get("user") or {}).get("sub")
