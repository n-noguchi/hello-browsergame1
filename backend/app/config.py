"""アプリケーション設定（環境変数から読み込み）。"""

from __future__ import annotations

import os


class Settings:
    def __init__(self) -> None:
        # Keycloak: ブラウザから見た URL（認可リダイレクト先）
        self.keycloak_url = os.getenv("KEYCLOAK_URL", "http://localhost:8080")
        # バックエンドコンテナから見た URL（トークン交換/userinfo 用）
        self.keycloak_internal_url = os.getenv(
            "KEYCLOAK_INTERNAL_URL", "http://localhost:8080")
        self.keycloak_realm = os.getenv("KEYCLOAK_REALM", "game")
        self.keycloak_client_id = os.getenv("KEYCLOAK_CLIENT_ID", "game-client")
        self.keycloak_client_secret = os.getenv(
            "KEYCLOAK_CLIENT_SECRET", "game-client-secret")

        # ゲームクライアント（このサーバー）の公開URL
        self.client_base_url = os.getenv("CLIENT_BASE_URL", "http://localhost:8000")

        # Starlette SessionMiddleware 用シークレット
        self.session_secret = os.getenv("SESSION_SECRET", "dev-session-secret")

        # DB
        self.database_url = os.getenv("DATABASE_URL", "sqlite:///./data/game.db")

    @property
    def redirect_uri(self) -> str:
        return f"{self.client_base_url}/callback"

    @property
    def post_logout_uri(self) -> str:
        return f"{self.client_base_url}/"

    @property
    def realm_internal_discovery(self) -> str:
        return (
            f"{self.keycloak_internal_url}/realms/{self.keycloak_realm}"
            f"/.well-known/openid-configuration"
        )


settings = Settings()
