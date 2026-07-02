"""SQLAlchemy ORM モデル: User / Character / OwnedItem。

- User は Keycloak の subject(sub) で識別。
- Character はユーザー毎に1件（第1フェーズ: 単一職業）。
- OwnedItem は所持遺物。equipped_slot で装備枠を表現（None=未装備）。
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from .db import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    sub = Column(String, primary_key=True)  # Keycloak subject
    name = Column(String, nullable=False)
    created_at = Column(DateTime, default=_utcnow, nullable=False)

    character = relationship(
        "Character", uselist=False, back_populates="user",
        cascade="all, delete-orphan")


class Character(Base):
    __tablename__ = "characters"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_sub = Column(String, ForeignKey("users.sub"), unique=True,
                      nullable=False)
    name = Column(String, nullable=False)
    level = Column(Integer, default=1, nullable=False)
    xp = Column(Integer, default=0, nullable=False)
    gold = Column(Integer, default=0, nullable=False)
    potions = Column(Integer, default=3, nullable=False)
    deepest_floor = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=_utcnow, nullable=False)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow,
                        nullable=False)

    user = relationship("User", back_populates="character")
    items = relationship(
        "OwnedItem", back_populates="character",
        cascade="all, delete-orphan")


class OwnedItem(Base):
    __tablename__ = "owned_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    character_id = Column(Integer, ForeignKey("characters.id"),
                          nullable=False)
    base_id = Column(String, nullable=False)
    rarity = Column(String, nullable=False)
    # 装備スロット（None / weapon / armor / accessory）
    equipped_slot = Column(String, nullable=True)
    # 強化値（響刻）
    enhance = Column(Integer, default=0, nullable=False)
    # アフィックス情報は JSON 文字列で保存
    affixes_json = Column(Text, default="[]", nullable=False)
    affix_values_json = Column(Text, default="{}", nullable=False)
    specials_json = Column(Text, default="[]", nullable=False)
    created_at = Column(DateTime, default=_utcnow, nullable=False)

    character = relationship("Character", back_populates="items")
