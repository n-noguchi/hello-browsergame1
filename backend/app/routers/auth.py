"""OIDC 認証ルート: /login /callback /logout と /api/me。"""

from __future__ import annotations

from urllib.parse import urlencode

from authlib.integrations.starlette_client import OAuthError
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..auth import oauth, require_user
from ..config import settings
from ..db import get_db
from ..services import get_or_create_character

router = APIRouter()


@router.get("/login")
async def login(request: Request):
    """Keycloak の認可エンドポイントへリダイレクト。"""
    return await oauth.keycloak.authorize_redirect(request, settings.redirect_uri)


@router.get("/callback")
async def callback(request: Request, db: Session = Depends(get_db)):
    """認可コードをトークンと交換し、セッションにユーザー情報を保存。"""
    try:
        token = await oauth.keycloak.authorize_access_token(request)
    except OAuthError as exc:
        return RedirectResponse(url=f"/?auth_error={exc.error}")
    user = token.get("userinfo") or {}
    sub = user.get("sub")
    name = user.get("name") or user.get("preferred_username") or sub
    request.session["user"] = {
        "sub": sub,
        "name": name,
        "email": user.get("email"),
    }
    # id_token_hint 用に保存
    if token.get("id_token"):
        request.session["id_token"] = token["id_token"]
    # 初回ログイン時に User/Character を作成
    if sub:
        get_or_create_character(db, sub, name)
    return RedirectResponse(url="/")


@router.get("/logout")
async def logout(request: Request):
    """Keycloak のエンドセッションへ遷移し、ローカルセッションも破棄。"""
    request.session.pop("user", None)
    id_token = request.session.pop("id_token", None)
    metadata = oauth.keycloak.server_metadata
    end_session = metadata.get("end_session_endpoint") if metadata else None
    if not end_session:
        return RedirectResponse(url="/")
    params: dict[str, str] = {"post_logout_redirect_uri": settings.post_logout_uri}
    if id_token:
        params["id_token_hint"] = id_token
    return RedirectResponse(url=f"{end_session}?{urlencode(params)}")


@router.get("/api/me")
def me(user: dict = Depends(require_user)):
    return {"user": user}
