"""同時ターン解決と敵AI。

Co-op の整合性: 全プレイヤーの行動を集めて同時解決し、その後に敵が行動する。
"""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass
from typing import Optional

from . import constants as C
from .combat import apply_attack, compute_damage, roll_crit, roll_hit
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


# ---- ターン解決（個別進行） ----
def resolve_player_action(state: RoomState, sub: str, action: Action,
                          rng: random.Random) -> None:
    """単一プレイヤーの行動を即時解決し、関連する敵を行動させる。

    他プレイヤーの入力は待たない（個別ターン進行）。敵は「このプレイヤーに
    隣接している（交戦中）」または「このプレイヤーが最寄り担当」のものだけ動く。
    """
    if state.status != "playing":
        return
    p = state.players.get(sub)
    if p is None or p.downed:
        return

    state.turn += 1
    _apply_player_action(state, p, action, rng)
    if state.status != "playing":
        return

    _enemies_turn_for_player(state, p, rng)

    if state.all_downed():
        state.status = "failed"
        state.add_log("全員が戦闘不能になった…街へ強制帰還する。", "fail")


def _enemies_turn_for_player(state: RoomState, p: Player,
                             rng: random.Random) -> None:
    """プレイヤー p の行動後に、p に関連する敵を SPD 順に行動させる。"""
    enemies = sorted([e for e in state.enemies if e.hp > 0],
                     key=lambda e: -e.stats.spd)
    for enemy in enemies:
        if state.all_downed():
            break
        if not _should_enemy_act(state, enemy, p):
            continue
        _update_enemy_alert(state, enemy)
        _enemy_act(state, enemy, rng)


def _should_enemy_act(state: RoomState, enemy: Enemy, p: Player) -> bool:
    """敵がこのプレイヤーのターンで動くべきか。

    - 誰かに隣接（交戦中）＝ 隣接プレイヤーのターンでのみ動く
    - 誰にも隣接しない ＝ 最寄りプレイヤーのターンでのみ動く
    """
    adjacents = [m for m in state.alive_players() if _adjacent(enemy, m)]
    if adjacents:
        return p in adjacents
    nearest = _nearest_player(state, enemy)
    return nearest is not None and nearest.sub == p.sub


def _adjacent(a, b) -> bool:
    return abs(a.x - b.x) + abs(a.y - b.y) == 1


def _nearest_player(state: RoomState, enemy: Enemy):
    alive = state.alive_players()
    if not alive:
        return None
    return min(alive, key=lambda m: (abs(m.x - enemy.x) + abs(m.y - enemy.y), m.sub))


def _update_enemy_alert(state: RoomState, enemy: Enemy) -> None:
    """敵の前方視野に生存プレイヤーがいれば alerted。背後・側面は気づかない。"""
    cells = _enemy_fov_cells(enemy)
    for m in state.alive_players():
        if (m.x, m.y) in cells:
            enemy.alerted = True
            return


def _apply_player_action(state: RoomState, p: Player, act: Action,
                         rng: random.Random) -> None:
    t = act.type
    if t == "wait":
        return
    if t == "ranged":
        _do_ranged(state, p, rng)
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
    if t in ("move", "attack"):
        if not act.direction:
            return
        dx, dy = C.DIRECTIONS.get(act.direction, (0, 0))
        _face_delta(p, dx, dy)
        # 移動先に敵がいれば攻撃（bump attack）。attack アクションは常に攻撃を試みる。
        if t == "attack" or state.enemy_at(p.x + dx, p.y + dy) is not None:
            if _do_melee(state, p, dx, dy, rng):
                return
            if t == "attack":
                state.add_log(f"{p.name}は攻撃したが、敵はいなかった。", "info")
                return
        # 移動
        nx, ny = p.x + dx, p.y + dy
        if not state.dungeon.is_walkable(nx, ny):
            return
        if state.enemy_at(nx, ny) or state.player_at(nx, ny):
            return
        p.x, p.y = nx, ny
        return


def _do_melee(state: RoomState, p: Player, dx: int, dy: int,
              rng: random.Random) -> bool:
    """指定方向への近接攻撃。敵がいれば攻撃して True、いなければ False。"""
    tx, ty = p.x + dx, p.y + dy
    enemy = state.enemy_at(tx, ty)
    if enemy is None:
        return False
    res = apply_attack(rng, p, enemy)
    if not res.hit:
        state.add_log(f"{p.name}の攻撃は外れた！", "bad")
        return True
    tags = []
    if res.backstab:
        tags.append("背後！")
    if res.crit:
        tags.append("クリティカル！")
    label = f"（{' '.join(tags)}）" if tags else ""
    state.add_log(f"{p.name}は {enemy.name} に {res.damage} ダメージ{label}", "attack")
    if res.lifesteal:
        state.add_log(f"{p.name}は {res.lifesteal} 吸血回復した。", "good")
    if enemy.hp <= 0:
        _on_enemy_killed(state, p, enemy, rng)
    return True


def _is_bow(p: Player) -> bool:
    """プレイヤーが弓（遠距離武器）を装備しているか。"""
    return p.weapon is not None and getattr(p.weapon.base, "ranged", False)


def _do_ranged(state: RoomState, p: Player, rng: random.Random) -> None:
    """向いている方向（facing）に攻撃。

    弓装備時: 矢を直線で飛ばし、最初に命中した敵に距離減衰ダメージ。
    弓非装備時: facing 方向の隣接敵に近接攻撃。
    """
    dx, dy = C.DIRECTIONS.get(p.facing, (0, 0))
    if dx == 0 and dy == 0:
        return
    if not _is_bow(p):
        _do_melee(state, p, dx, dy, rng)
        return
    # 矢の飛翔: facing 方向に直線走査
    for dist in range(1, C.RANGED_RANGE + 1):
        tx, ty = p.x + dx * dist, p.y + dy * dist
        if not state.dungeon.in_bounds(tx, ty):
            break
        if state.dungeon.tile(tx, ty) == int(C.Tile.WALL):
            break  # 壁で遮断
        enemy = state.enemy_at(tx, ty)
        if enemy is not None:
            mult = max(C.RANGED_MIN_MULT, 1 - (dist - 1) * C.RANGED_FALLOFF)
            _do_ranged_hit(state, p, enemy, mult, dist, rng)
            return
    state.add_log(f"{p.name}は矢を放ったが、誰にも当たらなかった。", "info")


def _do_ranged_hit(state: RoomState, p: Player, enemy: Enemy, mult: float,
                   dist: int, rng: random.Random) -> None:
    """矢の命中処理。距離減衰倍率を適用。背後ボーナスは対象外。"""
    stats = p.effective_stats()
    if not roll_hit(rng, stats.acc, enemy.stats.eva):
        state.add_log(f"{p.name}の矢は {enemy.name} に当たらなかった。", "bad")
        return
    crit = roll_crit(rng)
    base = compute_damage(rng, stats.atk, enemy.stats.df, crit)
    dmg = max(1, int(base * mult))
    enemy.hp -= dmg
    if enemy.hp < 0:
        enemy.hp = 0
    fall = int(round((1 - mult) * 100))
    label = "（クリティカル！）" if crit else ""
    suffix = f"（距離減衰 -{fall}%）" if fall > 0 else ""
    state.add_log(
        f"{p.name}の矢が {enemy.name} に命中（{dist}マス） {dmg} ダメージ{label}{suffix}",
        "attack")
    if enemy.hp <= 0:
        _on_enemy_killed(state, p, enemy, rng)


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


def _enemy_fov_cells(enemy: Enemy) -> set:
    """敵の前方視野セル集合（facing 方向の幅3×長さRのストリップ）。"""
    fx, fy = C.DIRECTIONS.get(enemy.facing, (0, 0))
    perpx, perpy = -fy, fx  # facing に垂直
    cells: set = set()
    for d in range(1, C.ENEMY_FOV_RADIUS + 1):
        for w in range(-C.ENEMY_FOV_HALF_WIDTH, C.ENEMY_FOV_HALF_WIDTH + 1):
            cells.add((enemy.x + fx * d + perpx * w,
                       enemy.y + fy * d + perpy * w))
    return cells


_DELTA_TO_DIR = {(0, -1): "up", (0, 1): "down", (-1, 0): "left", (1, 0): "right"}


def _face_delta(entity, dx: int, dy: int) -> None:
    """移動/攻撃の差分で向きを更新する（0,0 の場合は維持）。"""
    d = _DELTA_TO_DIR.get((dx, dy))
    if d:
        entity.facing = d


def _enemy_wander(state: RoomState, enemy: Enemy, rng: random.Random) -> None:
    """視界に入っていない敵はランダムにうろつく（攻撃はしない）。

    上下左右いずれか、またはその場（待機）を等確率で選ぶ。
    移動先が歩行不可・他エンティティと重なる場合は動かない。
    """
    directions = [(0, -1), (0, 1), (-1, 0), (1, 0), (0, 0)]
    dx, dy = rng.choice(directions)
    if dx == 0 and dy == 0:
        return
    _face_delta(enemy, dx, dy)
    nx, ny = enemy.x + dx, enemy.y + dy
    if not state.dungeon.is_walkable(nx, ny):
        return
    if state.enemy_at(nx, ny) or state.player_at(nx, ny):
        return
    enemy.x, enemy.y = nx, ny


# ---- 敵AI ----
def _enemy_act(state: RoomState, enemy: Enemy, rng: random.Random) -> None:
    # プレイヤーの視界に入っていない敵はランダムにうろつく（攻撃なし）
    if not enemy.alerted:
        _enemy_wander(state, enemy, rng)
        return
    targets = state.alive_players()
    if not targets:
        return
    # 最寄りの生存プレイヤー（マンハッタン距離）
    target = min(targets, key=lambda pl: abs(pl.x - enemy.x) + abs(pl.y - enemy.y))
    dist = abs(target.x - enemy.x) + abs(target.y - enemy.y)

    # 隣接なら攻撃
    if dist == 1:
        _face_delta(enemy, target.x - enemy.x, target.y - enemy.y)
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
        _face_delta(enemy, step[0], step[1])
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
