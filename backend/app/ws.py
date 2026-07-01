"""Co-op リアルタイム同期（WebSocket）。

プロトコル（クライアント -> サーバー）:
  {"type": "action", "action": {"type": "move", "direction": "up"}}
  {"type": "equip",  "index": 0}        # picked[index] を装備（ターン消費なし）
  {"type": "descend"}                    # 下降点で次階層へ（全員集結時）

プロトコル（サーバー -> クライアント）:
  {"type": "state",    "state": {...}}   # 自視点の盤面
  {"type": "members",  "room": {...}}    # ルーム参加者
  {"type": "info",     "text": "..."}    # 軽い通知
  {"type": "error",    "message": "..."}
"""

from __future__ import annotations

import asyncio
import time

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from . import rooms as room_mgr
from .db import SessionLocal
from .game import constants as C
from .game.turn import Action, resolve_turn
from .services import persist_player

router = APIRouter()


@router.websocket("/ws/rooms/{code}")
async def room_ws(websocket: WebSocket, code: str):
    await websocket.accept()

    # 認証: ハンドシェイク cookie からセッション復元（SessionMiddleware が設定）
    session_data = websocket.scope.get("session") or {}
    user = session_data.get("user")
    if not user:
        await _safe_send(websocket, {"type": "error", "message": "not authenticated"})
        await websocket.close(code=4401)
        return
    sub = user["sub"]

    session = room_mgr.get_room(code)
    if session is None or sub not in session.members:
        await _safe_send(websocket, {"type": "error", "message": "ルームのメンバーではありません"})
        await websocket.close(code=4403)
        return

    session.connections[sub] = websocket
    # 初期状態を送信
    if session.state is not None:
        await _safe_send(websocket, {"type": "state",
                                     "state": session.state.to_view(sub)})
    await _broadcast_members(session)

    try:
        while True:
            msg = await websocket.receive_json()
            await _handle_message(session, sub, msg)
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        # 不正メッセージ等
        pass
    finally:
        session.connections.pop(sub, None)
        session.pending_actions.pop(sub, None)
        await _broadcast_members(session)


async def _handle_message(session: room_mgr.RoomSession, sub: str, msg: dict) -> None:
    mtype = msg.get("type")
    if mtype == "action":
        action = Action.from_dict(msg.get("action") or {})
        session.pending_actions[sub] = action
        await _maybe_advance(session)
    elif mtype == "equip":
        _do_equip(session, sub, int(msg.get("index", -1)))
        await _broadcast_state(session)
    elif mtype == "descend":
        await _do_descend(session, sub)
    elif mtype == "ping":
        await _safe_send(session.connections.get(sub), {"type": "pong"})


def _do_equip(session: room_mgr.RoomSession, sub: str, index: int) -> None:
    state = session.state
    if state is None:
        return
    p = state.players.get(sub)
    if p is None or p.downed:
        return
    if 0 <= index < len(p.picked):
        item = p.picked.pop(index)
        old = p.equip(item)
        state.add_log(f"{p.name}は {item.display_name} を装備した。", "good")


async def _do_descend(session: room_mgr.RoomSession, sub: str) -> None:
    state = session.state
    if state is None or state.status != "playing":
        return
    p = state.players.get(sub)
    if p is None:
        return
    if (p.x, p.y) != state.dungeon.stairs:
        await _safe_send(session.connections.get(sub),
                         {"type": "info", "text": "下降点の上にいません"})
        return
    at = state.at_stairs()
    if len(at) < len(state.alive_players()):
        await _safe_send(session.connections.get(sub),
                         {"type": "info", "text": "全員が下降点に集結する必要があります"})
        return
    new_state = room_mgr.descend_floor(session)
    if new_state is not None:
        await _broadcast_state(session)


async def _maybe_advance(session: room_mgr.RoomSession) -> None:
    state = session.state
    if state is None or state.status != "playing":
        return
    alive = state.alive_players()
    if not alive:
        return
    pending = session.pending_actions
    # 全員の行動が揃った、またはタイムアウトで進行
    all_ready = all(p.sub in pending for p in alive)
    timed_out = (time.time() - session.last_advance) > C.TURN_TIMEOUT
    if all_ready or timed_out:
        await _advance(session)


async def _advance(session: room_mgr.RoomSession) -> None:
    state = session.state
    if state is None:
        return
    pending = session.pending_actions
    actions = {p.sub: pending.get(p.sub, Action(type="wait"))
               for p in state.alive_players()}
    pending.clear()
    session.last_advance = time.time()

    # resolve_turn は純粋な同期関数。グリッドが小さいため非同期コンテキストでも軽量。
    resolve_turn(state, actions, session.rng)

    if state.status == "failed":
        await _on_failed(session)
    await _broadcast_state(session)


async def _on_failed(session: room_mgr.RoomSession) -> None:
    """全員ダウン時: ゴールド半減ペナルティで永続化し、ロビーへ戻す。"""
    if session.state is None:
        return
    deepest = session.state.floor
    db = SessionLocal()
    try:
        for p in session.state.players.values():
            p.gold = p.gold // 2
            persist_player(db, p, deepest)
    finally:
        db.close()
    session.status = "finished"
    session.state = None
    # 全員へロビー復帰を通知
    for ws in list(session.connections.values()):
        await _safe_send(ws, {"type": "finished",
                              "reason": "wiped",
                              "deepest_floor": deepest})


async def _broadcast_state(session: room_mgr.RoomSession) -> None:
    if session.state is None:
        return
    for sub, ws in list(session.connections.items()):
        payload = {"type": "state", "state": session.state.to_view(sub)}
        await _safe_send(ws, payload)


async def _broadcast_members(session: room_mgr.RoomSession) -> None:
    payload = {"type": "members", "room": session.to_summary()}
    for ws in list(session.connections.values()):
        await _safe_send(ws, payload)


async def _safe_send(websocket, payload: dict) -> None:
    if websocket is None:
        return
    try:
        await websocket.send_json(payload)
    except Exception:  # noqa: BLE001
        pass
