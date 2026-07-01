"""ダンジョン（響層）のランダム生成と視界計算。

古典的ローグライク生成: ランダムに部屋を配置し、順に通路で接続する。
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Optional

from . import constants as C


@dataclass
class Rect:
    x: int
    y: int
    w: int
    h: int

    @property
    def cx(self) -> int:
        return self.x + self.w // 2

    @property
    def cy(self) -> int:
        return self.y + self.h // 2

    def intersects(self, other: "Rect", pad: int = 1) -> bool:
        return (
            self.x - pad <= other.x + other.w
            and self.x + self.w + pad >= other.x
            and self.y - pad <= other.y + other.h
            and self.y + self.h + pad >= other.y
        )

    def cells(self):
        for y in range(self.y, self.y + self.h):
            for x in range(self.x, self.x + self.w):
                yield x, y


@dataclass
class Dungeon:
    width: int
    height: int
    tiles: list[list[int]]  # Tile値の2次元配列
    rooms: list[Rect] = field(default_factory=list)
    spawn: tuple[int, int] = (0, 0)
    stairs: tuple[int, int] = (0, 0)

    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def tile(self, x: int, y: int) -> int:
        if not self.in_bounds(x, y):
            return int(C.Tile.WALL)
        return self.tiles[y][x]

    def is_walkable(self, x: int, y: int) -> bool:
        t = self.tile(x, y)
        return t != int(C.Tile.WALL)

    def set_tile(self, x: int, y: int, value: int) -> None:
        if self.in_bounds(x, y):
            self.tiles[y][x] = value


def _carve_h(tiles, x1, x2, y):
    for x in range(min(x1, x2), max(x1, x2) + 1):
        tiles[y][x] = int(C.Tile.FLOOR)


def _carve_v(tiles, y1, y2, x):
    for y in range(min(y1, y2), max(y1, y2) + 1):
        tiles[y][x] = int(C.Tile.FLOOR)


def generate_dungeon(rng: random.Random, floor: int,
                     width: int = 32, height: int = 22) -> Dungeon:
    """ダンジョンを1階層分生成する。"""
    tiles = [[int(C.Tile.WALL) for _ in range(width)] for _ in range(height)]
    rooms: list[Rect] = []

    # 階層が少し進むと部屋数が増える
    target_rooms = rng.randint(6, 9) + min(3, floor // 3)
    attempts = 0
    max_attempts = target_rooms * 12

    while len(rooms) < target_rooms and attempts < max_attempts:
        attempts += 1
        rw = rng.randint(4, 8)
        rh = rng.randint(3, 6)
        rx = rng.randint(1, width - rw - 2)
        ry = rng.randint(1, height - rh - 2)
        room = Rect(rx, ry, rw, rh)
        if any(room.intersects(r) for r in rooms):
            continue
        # 部屋を掘る
        for x, y in room.cells():
            tiles[y][x] = int(C.Tile.FLOOR)
        # 通路で前の部屋と接続
        if rooms:
            prev = rooms[-1]
            if rng.random() < 0.5:
                _carve_h(tiles, prev.cx, room.cx, prev.cy)
                _carve_v(tiles, prev.cy, room.cy, room.cx)
            else:
                _carve_v(tiles, prev.cy, room.cy, prev.cx)
                _carve_h(tiles, prev.cx, room.cx, room.cy)
        rooms.append(room)

    if not rooms:
        # フォールバック: 中央に1部屋
        rooms.append(Rect(width // 2 - 3, height // 2 - 2, 6, 4))
        for x, y in rooms[0].cells():
            tiles[y][x] = int(C.Tile.FLOOR)

    spawn = (rooms[0].cx, rooms[0].cy)
    stairs = (rooms[-1].cx, rooms[-1].cy)
    tiles[stairs[1]][stairs[0]] = int(C.Tile.STAIRS_DOWN)

    return Dungeon(width=width, height=height, tiles=tiles,
                   rooms=rooms, spawn=spawn, stairs=stairs)


# ---- 視界（霧の戦争） ----
def _bresenham(x0: int, y0: int, x1: int, y1: int):
    """整数版 Bresenham 線分上のセルを列挙（始点含む）。"""
    dx = abs(x1 - x0)
    dy = abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx - dy
    x, y = x0, y0
    while True:
        yield x, y
        if x == x1 and y == y1:
            break
        e2 = 2 * err
        if e2 > -dy:
            err -= dy
            x += sx
        if e2 < dx:
            err += dx
            y += sy


def compute_fov(dungeon: Dungeon, ox: int, oy: int,
                radius: int = C.VISION_RADIUS) -> set[tuple[int, int]]:
    """原点から指定半径の可視タイル集合を返す（壁で遮る）。"""
    visible: set[tuple[int, int]] = {(ox, oy)}
    # 境界円上の点へ向けて線分を引き、壁に当たるまで可視
    r = radius
    for angle_target in _circle_points(ox, oy, r):
        blocked = False
        for x, y in _bresenham(ox, oy, angle_target[0], angle_target[1]):
            if blocked:
                break
            if dungeon.in_bounds(x, y):
                visible.add((x, y))
                if dungeon.tile(x, y) == int(C.Tile.WALL):
                    blocked = True
            else:
                break
    return visible


def _circle_points(cx: int, cy: int, r: int):
    """円周上の整数点を列挙（FOV の ray 終端用）。"""
    pts = set()
    for deg in range(0, 360, 6):
        x = cx + int(round(math.cos(math.radians(deg)) * r))
        y = cy + int(round(math.sin(math.radians(deg)) * r))
        pts.add((x, y))
    return pts


def open_floor_cells(dungeon: Dungeon, rng: random.Random,
                     avoid: set[tuple[int, int]], count: int) -> list[tuple[int, int]]:
    """avoid を避けた空き床セルを count 個ランダム抽出する。"""
    candidates = []
    for y in range(dungeon.height):
        for x in range(dungeon.width):
            if dungeon.tile(x, y) == int(C.Tile.FLOOR) and (x, y) not in avoid:
                candidates.append((x, y))
    rng.shuffle(candidates)
    return candidates[:count]
