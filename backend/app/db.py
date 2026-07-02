"""データベース（SQLAlchemy）セットアップ。SQLite + 永続化用。"""

from __future__ import annotations

import os
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import settings


def _ensure_sqlite_dir() -> None:
    """SQLite のファイル置き場（./data）を保証する。"""
    if settings.database_url.startswith("sqlite"):
        # sqlite:///./data/game.db -> data
        path = settings.database_url.split("///")[-1]
        dirname = os.path.dirname(path)
        if dirname and not os.path.exists(dirname):
            os.makedirs(dirname, exist_ok=True)


_ensure_sqlite_dir()

# SQLite はスレッド跨ぎアクセスを許可（FastAPI のスレッドプル対応）
_connect_args = {"check_same_thread": False} \
    if settings.database_url.startswith("sqlite") else {}

engine = create_engine(settings.database_url, connect_args=_connect_args,
                       future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False,
                            future=True)

Base = declarative_base()


def init_db() -> None:
    """テーブルを作成し、軽量マイグレーションを適用する。

    create_all は既存テーブルを更新しないため、スキーマ追加（enhance 等）は
    個別に ALTER で補完する（学習用途の簡易マイグレーション）。
    """
    from . import models  # noqa: F401  モデルをインポートしてメタデータ登録
    Base.metadata.create_all(bind=engine)
    _migrate(engine)


def _migrate(eng) -> None:
    """既存DBへカラム追加等を冪等に適用。"""
    if not settings.database_url.startswith("sqlite"):
        return
    with eng.connect() as conn:
        try:
            cols = conn.execute(text("PRAGMA table_info(owned_items)")).fetchall()
        except Exception:  # noqa: BLE001  テーブル未作成等
            return
        if not cols:
            return
        names = {c[1] for c in cols}
        if "enhance" not in names:
            conn.execute(
                text("ALTER TABLE owned_items ADD COLUMN enhance INTEGER NOT NULL DEFAULT 0"))
            conn.commit()


def get_db():
    """FastAPI 依存性注入用: DB セッションを提供。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
