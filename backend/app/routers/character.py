"""キャラクター状態 API。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import require_user
from ..db import get_db
from ..services import character_summary, get_or_create_character

router = APIRouter(prefix="/api", tags=["character"])


@router.get("/character")
def get_my_character(user: dict = Depends(require_user),
                     db: Session = Depends(get_db)):
    char = character_summary(db, user["sub"])
    if char is None:
        # まだ無い場合は即作成して返す
        get_or_create_character(db, user["sub"], user.get("name", user["sub"]))
        char = character_summary(db, user["sub"])
    if char is None:
        raise HTTPException(status_code=500, detail="character init failed")
    return char
