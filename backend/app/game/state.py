"""プレイ中のルーム状態（ゲーム盤面）。

純粋なゲーム状態を保持し、シリアライズ（クライアント送信用）を担う。
WebSocket/接続管理は app/rooms.py（P4）が担い、ここはゲームロジック層。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from . import constants as C
from .dungeon import Dungeon, compute_fov
from .entities import Enemy, Player
from .items import Item


@dataclass
class FloorItem:
    """床に落ちている遺物。"""

    item: Item
    x: int
    y: int


@dataclass
class RoomState:
    """1つの協力セッションの現在のゲーム状態。"""

    room_code: str
    floor: int
    dungeon: Dungeon
    players: dict[str, Player] = field(default_factory=dict)  # sub -> Player
    enemies: list[Enemy] = field(default_factory=list)
    floor_items: list[FloorItem] = field(default_factory=list)
    turn: int = 0
    status: str = "playing"  # playing / cleared / failed
    log: list[dict] = field(default_factory=list)
    # 各プレイヤーの踏破済みセル（一度でも視界に入ったマス）。sub -> set[(x,y)]
    explored: dict = field(default_factory=dict)
    # 全プレイヤーが下降点に到達し次階層へ移動中か
    pending_descend: bool = False

    # ---- ヘルパ ----
    def add_log(self, text: str, kind: str = "info") -> None:
        self.log.append({"turn": self.turn, "text": text, "kind": kind})
        # ログは肥大化しないよう直近100件
        if len(self.log) > 100:
            self.log = self.log[-100:]

    def enemy_at(self, x: int, y: int) -> Optional[Enemy]:
        for e in self.enemies:
            if e.hp > 0 and e.x == x and e.y == y:
                return e
        return None

    def player_at(self, x: int, y: int) -> Optional[Player]:
        for p in self.players.values():
            if not p.downed and p.x == x and p.y == y:
                return p
        return None

    def alive_players(self) -> list[Player]:
        return [p for p in self.players.values() if not p.downed]

    def all_downed(self) -> bool:
        return all(p.downed for p in self.players.values())

    def at_stairs(self) -> list[Player]:
        sx, sy = self.dungeon.stairs
        return [p for p in self.alive_players() if p.x == sx and p.y == sy]

    # ---- シリアライズ ----
    def to_view(self, viewer_sub: str) -> dict:
        """viewer 視点の状態を返す（霧の戦争: 自分の視界のみ）。"""
        viewer = self.players.get(viewer_sub)
        if viewer is None:
            # 視点プレイヤーが不明なら全体を薄く返さない（空マップ）
            return self._empty_view()

        visible = compute_fov(self.dungeon, viewer.x, viewer.y)
        # 一度でも視界に入ったセルは踏破済みとして記憶する
        explored = self.explored.setdefault(viewer_sub, set())
        explored.update(visible)

        # タイル値: 視界内=鮮明(0-3) / 踏破済みで視界外=薄い(+10) / 未踏破=-1
        tiles = []
        for y in range(self.dungeon.height):
            row = []
            for x in range(self.dungeon.width):
                if (x, y) in visible:
                    row.append(self.dungeon.tile(x, y))
                elif (x, y) in explored:
                    row.append(self.dungeon.tile(x, y) + 10)  # 薄く表示
                else:
                    row.append(-1)  # 未踏破
            tiles.append(row)

        # 敵・アイテムは可視範囲のみ。プレイヤー（味方）は全員表示。
        enemies = [e.to_dict() for e in self.enemies
                   if e.hp > 0 and (e.x, e.y) in visible]
        floor_items = [{"x": fi.x, "y": fi.y, "item": fi.item.to_dict()}
                       for fi in self.floor_items if (fi.x, fi.y) in visible]
        players = [p.to_dict() for p in self.players.values()]

        return {
            "room_code": self.room_code,
            "floor": self.floor,
            "width": self.dungeon.width,
            "height": self.dungeon.height,
            "tiles": tiles,
            "visible": sorted([list(c) for c in visible]),
            "stairs": list(self.dungeon.stairs),
            "players": players,
            "enemies": enemies,
            "floor_items": floor_items,
            "turn": self.turn,
            "status": self.status,
            "log": self.log[-20:],
            "viewer": viewer_sub,
        }

    def _empty_view(self) -> dict:
        return {
            "room_code": self.room_code,
            "floor": self.floor,
            "width": self.dungeon.width,
            "height": self.dungeon.height,
            "tiles": [[-1] * self.dungeon.width for _ in range(self.dungeon.height)],
            "visible": [],
            "stairs": list(self.dungeon.stairs),
            "players": [p.to_dict() for p in self.players.values()],
            "enemies": [],
            "floor_items": [],
            "turn": self.turn,
            "status": self.status,
            "log": self.log[-20:],
            "viewer": None,
        }
