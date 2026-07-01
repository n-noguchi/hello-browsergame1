"""協力プレイルームの管理（メモリ上）。

シングルプロセス前提。第1フェーズの個人利用ではこれで十分。
（スケールアウト時は Redis 等の共有ストアへ移行）
"""

from __future__ import annotations

import random
import string
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from fastapi import WebSocket

from .game import constants as C
from .game.dungeon import generate_dungeon
from .game.state import RoomState
from .game.turn import Action, populate_floor
from .services import character_to_player, get_character, get_or_create_character

_ROOM_CODE_LEN = 4
_ROOM_CODE_ALPHABET = string.ascii_uppercase.replace("O", "").replace("I", "")


@dataclass
class RoomSession:
    """1つの協力セッション。"""

    code: str
    host_sub: str
    members: list[str]  # 参加中プレイヤーの sub（ホスト含む）
    names: dict[str, str] = field(default_factory=dict)  # sub -> 表示名
    status: str = "lobby"  # lobby / playing / finished
    state: Optional[RoomState] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # ---- Co-op 同期用（P4 で使用） ----
    connections: dict[str, WebSocket] = field(default_factory=dict)
    pending_actions: dict[str, Action] = field(default_factory=dict)
    rng: random.Random = field(default_factory=random.Random)
    last_advance: float = 0.0  # ターン進行時刻（タイムアウト判定用）

    def is_full(self) -> bool:
        return len(self.members) >= C.MAX_PLAYERS_PER_ROOM

    def to_summary(self) -> dict:
        return {
            "code": self.code,
            "host": self.host_sub,
            "host_name": self.names.get(self.host_sub, self.host_sub),
            "members": [
                {"sub": s, "name": self.names.get(s, s)} for s in self.members
            ],
            "status": self.status,
            "floor": self.state.floor if self.state else 0,
            "created_at": self.created_at.isoformat(),
        }


# グローバルレジストリ（プロセス内）
_ROOMS: dict[str, RoomSession] = {}


def _gen_code() -> str:
    for _ in range(50):
        code = "".join(random.choice(_ROOM_CODE_ALPHABET) for _ in range(_ROOM_CODE_LEN))
        if code not in _ROOMS:
            return code
    raise RuntimeError("ルームコードの生成に失敗しました")


def create_room(host_sub: str, host_name: str) -> RoomSession:
    code = _gen_code()
    session = RoomSession(code=code, host_sub=host_sub,
                          members=[host_sub],
                          names={host_sub: host_name})
    _ROOMS[code] = session
    return session


def get_room(code: str) -> Optional[RoomSession]:
    return _ROOMS.get(code.upper())


def join_room(code: str, sub: str, name: str) -> Optional[RoomSession]:
    session = get_room(code)
    if session is None:
        return None
    if session.status != "lobby":
        return None
    if sub not in session.members:
        if session.is_full():
            return None
        session.members.append(sub)
    session.names[sub] = name
    return session


def leave_room(code: str, sub: str) -> Optional[RoomSession]:
    session = get_room(code)
    if session is None:
        return None
    if sub in session.members:
        session.members.remove(sub)
        session.names.pop(sub, None)
        session.connections.pop(sub, None)
        session.pending_actions.pop(sub, None)
    # ホスト退出時は残存者へ移譲、いなければ解散
    if not session.members:
        _ROOMS.pop(session.code, None)
        return None
    if session.host_sub == sub:
        session.host_sub = session.members[0]
    return session


def list_open_rooms() -> list[RoomSession]:
    return [s for s in _ROOMS.values() if s.status == "lobby"]


def _spawn_positions(dungeon, count: int) -> list[tuple[int, int]]:
    """spawn の周辺の空き床セルを count 個返す。"""
    sx, sy = dungeon.spawn
    positions = [(sx, sy)]
    # 右/下/左/上 へ順に広げる
    for dx, dy in [(1, 0), (0, 1), (-1, 0), (0, -1), (1, 1), (-1, 1)]:
        nx, ny = sx + dx, sy + dy
        if dungeon.tile(nx, ny) == int(C.Tile.FLOOR) and (nx, ny) not in positions:
            positions.append((nx, ny))
        if len(positions) >= count:
            break
    # 足りなければ spawn で重ねる
    while len(positions) < count:
        positions.append((sx, sy))
    return positions[:count]


def start_dungeon(session: RoomSession, db) -> RoomState:
    """ルームの全メンバーでダンジョンを開始する。"""
    session.rng = random.Random()
    dungeon = generate_dungeon(session.rng, floor=1)
    state = RoomState(room_code=session.code, floor=1, dungeon=dungeon)
    positions = _spawn_positions(dungeon, len(session.members))
    for i, sub in enumerate(session.members):
        char = get_character(db, sub)
        if char is None:
            char = get_or_create_character(db, sub, session.names.get(sub, sub))
        player = character_to_player(char)
        player.x, player.y = positions[i]
        state.players[sub] = player
    populate_floor(state, session.rng)
    state.add_log(f"響層 {state.floor} に降り立った。パーティーは {len(session.members)} 人。", "info")
    session.state = state
    session.status = "playing"
    return state


def descend_floor(session: RoomSession) -> Optional[RoomState]:
    """次の階層へ（全員が下降点にいる必要がある）。"""
    if session.state is None:
        return None
    at = session.state.at_stairs()
    alive = session.state.alive_players()
    if len(at) < len(alive):
        return None
    next_floor = session.state.floor + 1
    dungeon = generate_dungeon(session.rng, floor=next_floor)
    new_state = RoomState(room_code=session.code, floor=next_floor, dungeon=dungeon)
    positions = _spawn_positions(dungeon, len(alive))
    for i, p in enumerate(alive):
        # 引き継ぎ: レベル/装備/HP は維持、位置はリセット
        p.x, p.y = positions[i]
        new_state.players[p.sub] = p
    populate_floor(new_state, session.rng)
    new_state.add_log(f"響層 {next_floor} へ降りた。空気が重い…", "info")
    session.state = new_state
    return new_state
