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
from .game.items import try_enhance
from .game.turn import Action, resolve_player_action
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
        async with session.lock:
            resolve_player_action(session.state, sub, action, session.rng)
            if session.state and session.state.status == "failed":
                await _on_failed(session)
        await _broadcast_state(session)
    elif mtype == "equip":
        _do_equip(session, sub, int(msg.get("index", -1)))
        await _broadcast_state(session)
    elif mtype == "unequip":
        _do_unequip(session, sub, msg.get("slot"))
        await _broadcast_state(session)
    elif mtype == "enhance":
        result = _do_enhance(session, sub, msg)
        await _safe_send(session.connections.get(sub),
                         {"type": "enhance_result", "result": result})
        await _broadcast_state(session)
    elif mtype == "discard":
        _do_discard(session, sub, int(msg.get("index", -1)))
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
        p.equip(item)
        state.add_log(f"{p.name}は {item.display_name} を装備した。", "good")


def _do_unequip(session: room_mgr.RoomSession, sub: str, slot) -> None:
    state = session.state
    if state is None or slot not in ("weapon", "armor", "accessory"):
        return
    p = state.players.get(sub)
    if p is None or p.downed:
        return
    item = getattr(p, slot, None)
    if item is None:
        return
    setattr(p, slot, None)
    p.picked.append(item)
    # 装備解除で max_hp が下がる場合を反映
    p.hp = min(p.hp, p.effective_stats().max_hp)
    state.add_log(f"{p.name}は {item.display_name} の装備を解除した。", "info")


def _do_enhance(session: room_mgr.RoomSession, sub: str, msg: dict) -> dict:
    """ダンジョン中の響刻。picked または装備中を強化し、Player.gold を消費する。"""
    state = session.state
    if state is None:
        return {"ok": False, "reason": "no_game"}
    p = state.players.get(sub)
    if p is None or p.downed:
        return {"ok": False, "reason": "no_player"}

    what = msg.get("what")
    item = None
    if what == "picked":
        idx = int(msg.get("index", -1))
        if 0 <= idx < len(p.picked):
            item = p.picked[idx]
    elif what in ("weapon", "armor", "accessory"):
        item = getattr(p, what, None)
    if item is None:
        return {"ok": False, "reason": "not_found"}

    result = try_enhance(session.rng, item, p.gold)
    if result.get("ok"):
        p.gold -= result["cost"]
        outcome = "成功" if result["success"] else "失敗"
        state.add_log(
            f"{p.name}は {item.display_name} を響刻した（{outcome}: +{result['before']}→+{result['after']}）",
            "good" if result["success"] else "bad")
    return result


def _do_discard(session: room_mgr.RoomSession, sub: str, index: int) -> None:
    state = session.state
    if state is None:
        return
    p = state.players.get(sub)
    if p is None or p.downed:
        return
    if 0 <= index < len(p.picked):
        item = p.picked.pop(index)
        state.add_log(f"{p.name}は {item.display_name} を捨てた。", "info")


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
