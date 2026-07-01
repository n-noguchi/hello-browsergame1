"""ルーム管理 API（REST）。実際のプレイ同期は WebSocket（/ws/rooms/{code}）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import rooms as room_mgr
from ..auth import require_user
from ..db import get_db

router = APIRouter(prefix="/api/rooms", tags=["rooms"])


class RoomOut(BaseModel):
    code: str
    status: str
    floor: int
    members: list


@router.get("")
def list_rooms(user: dict = Depends(require_user)):
    """参加可能なロビーのルーム一覧。"""
    return {"rooms": [s.to_summary() for s in room_mgr.list_open_rooms()]}


@router.post("")
def create_room(user: dict = Depends(require_user)):
    """新しいルームを作成し、ホストとして参加する。"""
    session = room_mgr.create_room(user["sub"], user.get("name", user["sub"]))
    return session.to_summary()


class JoinIn(BaseModel):
    name: str | None = None


@router.post("/{code}/join")
def join_room(code: str, user: dict = Depends(require_user)):
    session = room_mgr.join_room(code, user["sub"], user.get("name", user["sub"]))
    if session is None:
        raise HTTPException(status_code=404, detail="room not found / not joinable")
    return session.to_summary()


@router.post("/{code}/leave")
def leave_room(code: str, user: dict = Depends(require_user)):
    session = room_mgr.leave_room(code, user["sub"])
    if session is None:
        return {"disbanded": True}
    return session.to_summary()


@router.get("/{code}")
def room_state(code: str, user: dict = Depends(require_user)):
    session = room_mgr.get_room(code)
    if session is None:
        raise HTTPException(status_code=404, detail="room not found")
    summary = session.to_summary()
    if session.state is not None:
        summary["game"] = session.state.to_view(user["sub"])
    return summary


@router.post("/{code}/start")
def start_room(code: str, user: dict = Depends(require_user),
               db: Session = Depends(get_db)):
    session = room_mgr.get_room(code)
    if session is None:
        raise HTTPException(status_code=404, detail="room not found")
    if session.host_sub != user["sub"]:
        raise HTTPException(status_code=403, detail="only host can start")
    if session.status != "lobby":
        raise HTTPException(status_code=400, detail="room not in lobby")
    state = room_mgr.start_dungeon(session, db)
    return {"code": session.code, "started": True,
            "game": state.to_view(user["sub"])}
