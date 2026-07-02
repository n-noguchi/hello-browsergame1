"""所持品・装備・強化 API（ロビー/街での操作）。"""

from __future__ import annotations

import random

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import require_user
from ..db import get_db
from ..services import (discard_item, enhance_item, equip_item,
                        inventory_view, unequip_item)

router = APIRouter(prefix="/api/inventory", tags=["inventory"])


@router.get("")
def get_inventory(user: dict = Depends(require_user),
                  db: Session = Depends(get_db)):
    view = inventory_view(db, user["sub"])
    if view is None:
        raise HTTPException(status_code=404, detail="character not found")
    return view


@router.post("/{item_id}/equip")
def equip(item_id: int, user: dict = Depends(require_user),
          db: Session = Depends(get_db)):
    if equip_item(db, user["sub"], item_id) is None:
        raise HTTPException(status_code=404, detail="item not found")
    return inventory_view(db, user["sub"])


@router.post("/{item_id}/unequip")
def unequip(item_id: int, user: dict = Depends(require_user),
            db: Session = Depends(get_db)):
    if unequip_item(db, user["sub"], item_id) is None:
        raise HTTPException(status_code=404, detail="item not found / not equipped")
    return inventory_view(db, user["sub"])


@router.post("/{item_id}/enhance")
def enhance(item_id: int, user: dict = Depends(require_user),
            db: Session = Depends(get_db)):
    rng = random.Random()
    result = enhance_item(db, user["sub"], item_id, rng)
    if result.get("reason") == "not_found":
        raise HTTPException(status_code=404, detail="item not found")
    return result


@router.delete("/{item_id}")
def discard(item_id: int, user: dict = Depends(require_user),
            db: Session = Depends(get_db)):
    result = discard_item(db, user["sub"], item_id)
    if result is None:
        raise HTTPException(status_code=404, detail="item not found")
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("reason", "cannot discard"))
    return inventory_view(db, user["sub"])
