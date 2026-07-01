"""同時ターン解決と敵AI。

Co-op の整合性: 全プレイヤーの行動を集めて同時解決し、その後に敵が行動する。
"""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass
from typing import Optional

from . import constants as C
from .combat import apply_attack
from .entities import Enemy, Player, make_enemy, pick_enemy_template
from .items import generate_item
from .state import FloorItem, RoomState

POTION_HEAL_RATIO = 0.4
NEIGHBORS = [(0, -1), (0, 1), (-1, 0), (1, 0)]


@dataclass
class Action:
    """プレイヤー1行動。"""

    type: str  # move / attack / wait / use_potion / pickup
    direction: Optional[str] = None  # move/attack 用 (up/down/left/right)

    def to_dict(self) -> dict:
        return {"type": self.type, "direction": self.direction}

    @staticmethod
    def from_dict(d: dict) -> "Action":
        return Action(type=d.get("type", "wait"), direction=d.get("direction"))


# ---- フロア初期化 ----
def populate_floor(state: RoomState, rng: random.Random) -> None:
    """現在の floor に敵・宝・落ちている遺物を配置する。"""
    avoid: set[tuple[int, int]] = set()
    avoid.add(state.dungeon.spawn)
    avoid.add(state.dungeon.stairs)
    for p in state.players.values():
        avoid.add((p.x, p.y))

    # 敵
    n_enemies = 4 + state.floor + rng.randint(0, 2)
    cells = _free_floor(state, rng, avoid, n_enemies)
    for i, (x, y) in enumerate(cells):
        tmpl = pick_enemy_template(rng, state.floor)
        enemy = make_enemy(rng, tmpl, state.floor, x, y, i)
        state.enemies.append(enemy)
        avoid.add((x, y))

    # 宝箱（遺物）
    n_chests = rng.randint(1, 3)
    chest_cells = _free_floor(state, rng, avoid, n_chests)
    for (x, y) in chest_cells:
        state.dungeon.set_tile(x, y, int(C.Tile.CHEST))
        avoid.add((x, y))

    # 落ちている遺物（床）
    n_loose = rng.randint(1, 3)
    loose_cells = _free_floor(state, rng, avoid, n_loose)
    for (x, y) in loose_cells:
        item = generate_item(rng, state.floor)
        state.floor_items.append(FloorItem(item=item, x=x, y=y))


def _free_floor(state: RoomState, rng: random.Random,
                avoid: set[tuple[int, int]], count: int) -> list[tuple[int, int]]:
    cands = []
    for y in range(state.dungeon.height):
        for x in range(state.dungeon.width):
            if state.dungeon.tile(x, y) == int(C.Tile.FLOOR) and (x, y) not in avoid:
                cands.append((x, y))
    rng.shuffle(cands)
    return cands[:count]


# ---- ターン解決 ----
def resolve_turn(state: RoomState, actions: dict[str, Action],
                 rng: random.Random) -> None:
    """1ターンを進行する（state を直接更新）。"""
    if state.status != "playing":
        return

    state.turn += 1

    # プレイヤー行動: SPD 降順
    players = sorted(state.alive_players(),
                     key=lambda p: -p.effective_stats().spd)
    for p in players:
        act = actions.get(p.sub)
        if act is None or p.downed:
            continue
        _apply_player_action(state, p, act, rng)
        if state.status != "playing":
            return

    # 敵行動: SPD 降順
    enemies = sorted([e for e in state.enemies if e.hp > 0],
                     key=lambda e: -e.stats.spd)
    for e in enemies:
        if e.hp <= 0:
            continue
        if state.all_downed():
            break
        _enemy_act(state, e, rng)

    # 敗北判定
    if state.all_downed():
        state.status = "failed"
        state.add_log("全員が戦闘不能になった…街へ強制帰還する。", "fail")


def _apply_player_action(state: RoomState, p: Player, act: Action,
                         rng: random.Random) -> None:
    t = act.type
    if t == "wait":
        return
    if t == "use_potion":
        if p.potions > 0 and p.hp < p.effective_stats().max_hp:
            p.potions -= 1
            heal = max(1, int(p.effective_stats().max_hp * POTION_HEAL_RATIO))
            p.hp = min(p.effective_stats().max_hp, p.hp + heal)
            state.add_log(f"{p.name}は回復薬を使い HP{heal} 回復した。", "good")
        return
    if t == "pickup":
        for i, fi in enumerate(state.floor_items):
            if fi.x == p.x and fi.y == p.y:
                p.picked.append(fi.item)
                state.add_log(f"{p.name}は {fi.item.display_name} を拾った。", "good")
                state.floor_items.pop(i)
                # 宝箱を開けた場合、床に戻す
                if state.dungeon.tile(p.x, p.y) == int(C.Tile.CHEST):
                    state.dungeon.set_tile(p.x, p.y, int(C.Tile.FLOOR))
                return
        # 宝箱を開ける（中身は即生成）
        if state.dungeon.tile(p.x, p.y) == int(C.Tile.CHEST):
            item = generate_item(rng, state.floor)
            p.picked.append(item)
            state.add_log(f"{p.name}は宝箱を開け {item.display_name} を得た。", "good")
            state.dungeon.set_tile(p.x, p.y, int(C.Tile.FLOOR))
        return
    if t == "move":
        if not act.direction:
            return
        dx, dy = C.DIRECTIONS.get(act.direction, (0, 0))
        nx, ny = p.x + dx, p.y + dy
        if not state.dungeon.is_walkable(nx, ny):
            return
        if state.enemy_at(nx, ny) or state.player_at(nx, ny):
            return
        p.x, p.y = nx, ny
        return
    if t == "attack":
        if not act.direction:
            return
        dx, dy = C.DIRECTIONS.get(act.direction, (0, 0))
        tx, ty = p.x + dx, p.y + dy
        enemy = state.enemy_at(tx, ty)
        if enemy is None:
            state.add_log(f"{p.name}は攻撃したが、敵はいなかった。", "info")
            return
        res = apply_attack(rng, p, enemy)
        if not res.hit:
            state.add_log(f"{p.name}の攻撃は外れた！", "bad")
            return
        label = "（クリティカル！）" if res.crit else ""
        state.add_log(
            f"{p.name}は {enemy.name} に {res.damage} ダメージ{label}", "attack")
        if res.lifesteal:
            state.add_log(f"{p.name}は {res.lifesteal} 吸血回復した。", "good")
        if enemy.hp <= 0:
            _on_enemy_killed(state, p, enemy, rng)
        return


def _on_enemy_killed(state: RoomState, killer: Player, enemy: Enemy,
                     rng: random.Random) -> None:
    state.add_log(f"{enemy.name} を倒した！", "good")
    # 経験値は全生存プレイヤーへ共有
    share = enemy.xp_reward
    for mate in state.players.values():
        if not mate.downed:
            ups = mate.gain_xp(share)
            if ups:
                state.add_log(f"{mate.name} は Lv.{mate.level} になった！", "levelup")
    # ゴールドは倒した者へ
    killer.gold += enemy.gold_reward
    state.add_log(f"{killer.name} は {enemy.gold_reward} 響片を得た。", "good")
    # ドロップ
    if rng.random() < enemy.drop_rate:
        item = generate_item(rng, state.floor)
        state.floor_items.append(FloorItem(item=item, x=enemy.x, y=enemy.y))
        state.add_log(f"{enemy.name} は {item.display_name} を落とした。", "drop")


# ---- 敵AI ----
def _enemy_act(state: RoomState, enemy: Enemy, rng: random.Random) -> None:
    targets = state.alive_players()
    if not targets:
        return
    # 最寄りの生存プレイヤー（マンハッタン距離）
    target = min(targets, key=lambda pl: abs(pl.x - enemy.x) + abs(pl.y - enemy.y))
    dist = abs(target.x - enemy.x) + abs(target.y - enemy.y)

    # 隣接なら攻撃
    if dist == 1:
        res = apply_attack(rng, enemy, target)
        if res.hit:
            state.add_log(f"{enemy.name}の攻撃！ {target.name}は {res.damage} ダメージ", "enemy")
        else:
            state.add_log(f"{enemy.name}の攻撃は {target.name} に当たらなかった。", "info")
        if target.hp <= 0:
            target.hp = 0
            target.downed = True
            state.add_log(f"{target.name} は倒れた！", "bad")
        return

    # そうでなければ target へ1歩接近（BFS）
    blocked: set[tuple[int, int]] = set()
    for e in state.enemies:
        if e.hp > 0:
            blocked.add((e.x, e.y))
    for pl in state.players.values():
        if not pl.downed:
            blocked.add((pl.x, pl.y))
    blocked.discard((enemy.x, enemy.y))  # 自分の現在地は移動可

    step = _bfs_next_step(state, blocked, (enemy.x, enemy.y),
                          (target.x, target.y))
    if step is not None:
        nx, ny = enemy.x + step[0], enemy.y + step[1]
        # 念のため再チェック
        if state.dungeon.is_walkable(nx, ny) and not state.enemy_at(nx, ny) \
                and not state.player_at(nx, ny):
            enemy.x, enemy.y = nx, ny


def _bfs_next_step(state: RoomState, blocked: set[tuple[int, int]],
                   start: tuple[int, int],
                   target: tuple[int, int]) -> Optional[tuple[int, int]]:
    """target へ向かう最短経路の『最初の1歩』を返す。target 自体は通行不可。"""
    if start == target:
        return None
    visited = {start}
    q: deque = deque()
    q.append((start, None))  # (pos, first_step_from_start)
    while q:
        pos, first = q.popleft()
        for dx, dy in NEIGHBORS:
            nx, ny = pos[0] + dx, pos[1] + dy
            if (nx, ny) in visited:
                continue
            if not state.dungeon.is_walkable(nx, ny):
                continue
            if (nx, ny) == target:
                continue  # target のセルには入らない（隣で止まる）
            if (nx, ny) in blocked:
                continue
            visited.add((nx, ny))
            nxt_first = (dx, dy) if first is None else first
            # target の隣に到達したら、その1歩を採用
            if abs(nx - target[0]) + abs(ny - target[1]) == 1:
                return nxt_first
            q.append(((nx, ny), nxt_first))
    return None
