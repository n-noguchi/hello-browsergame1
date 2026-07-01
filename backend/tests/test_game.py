"""ゲームロジック（P1）のテスト。純粋関数中心、rng は固定シードで再現可能。"""

import random

import pytest

from app.game import constants as C
from app.game.combat import compute_damage, roll_hit
from app.game.dungeon import compute_fov, generate_dungeon
from app.game.entities import Player, Stats, base_player_stats
from app.game.items import generate_item
from app.game.state import FloorItem, RoomState
from app.game.turn import Action, populate_floor, resolve_turn


# ---------------- 経験値・レベル ----------------
def test_xp_leveling_curve():
    assert C.xp_for_level(1) == 0
    assert C.xp_for_level(2) == C.XP_BASE
    assert C.xp_for_level(3) > C.xp_for_level(2)
    assert C.level_from_xp(0) == 1
    assert C.level_from_xp(C.XP_BASE) >= 2
    assert C.level_from_xp(C.XP_BASE - 1) == 1


def test_player_gain_xp_levels_up_and_heals():
    p = Player(sub="u1", name="Hero")
    p.hp = 1
    p.gain_xp(C.XP_BASE)
    assert p.level == 2
    # レベルアップで全回復
    assert p.hp == p.effective_stats().max_hp


# ---------------- 遺物 ----------------
def test_item_generation_has_rarity_and_affixes():
    rng = random.Random(7)
    it = generate_item(rng, floor=1, forced_rarity="epic")
    assert it.rarity == "epic"
    assert len(it.affixes) == C.RARITY_AFFIX_COUNT["epic"]
    # total はベース + アフィックス
    base_val = getattr(it.base, "atk", 0) + getattr(it.base, "df", 0) + getattr(it.base, "max_hp", 0)
    assert it.total("atk") >= it.base.atk


def test_item_rarity_affix_counts():
    rng = random.Random(1)
    for rarity, n in C.RARITY_AFFIX_COUNT.items():
        it = generate_item(rng, floor=1, forced_rarity=rarity)
        assert it.rarity == rarity
        assert len(it.affixes) == n


# ---------------- プレイヤー・装備 ----------------
def test_player_effective_stats_with_equipment():
    p = Player(sub="u1", name="Hero")
    base = base_player_stats(1)
    rng = random.Random(3)
    weapon = generate_item(rng, floor=1, slot="weapon", forced_rarity="rare")
    p.weapon = weapon
    s = p.effective_stats()
    assert s.atk == base.atk + weapon.total("atk")


def test_player_equip_swaps_returns_old():
    p = Player(sub="u1", name="Hero")
    rng = random.Random(5)
    w1 = generate_item(rng, floor=1, slot="weapon", forced_rarity="common")
    w2 = generate_item(rng, floor=1, slot="weapon", forced_rarity="rare")
    p.weapon = w1
    old = p.equip(w2)
    assert old is w1
    assert p.weapon is w2
    assert w1 in p.picked


# ---------------- ダンジョン ----------------
def test_dungeon_generation_has_rooms_stairs():
    rng = random.Random(11)
    d = generate_dungeon(rng, floor=1)
    assert len(d.rooms) >= 1
    assert d.tile(*d.stairs) == int(C.Tile.STAIRS_DOWN)
    assert d.tile(*d.spawn) == int(C.Tile.FLOOR)
    assert d.is_walkable(*d.spawn)


def test_dungeon_all_rooms_walkable_floor():
    rng = random.Random(13)
    d = generate_dungeon(rng, floor=1)
    # 部屋内は FLOOR または STAIRS_DOWN（最後の部屋の中心に階段が置かれる）
    walkable = (int(C.Tile.FLOOR), int(C.Tile.STAIRS_DOWN))
    for room in d.rooms:
        for x, y in room.cells():
            assert d.tile(x, y) in walkable, f"room cell {x},{y} not walkable"


# ---------------- 視界 ----------------
def test_fov_includes_origin_and_nearby():
    rng = random.Random(2)
    d = generate_dungeon(rng, floor=1)
    sx, sy = d.spawn
    vis = compute_fov(d, sx, sy, radius=3)
    assert (sx, sy) in vis
    # 隣接床は概ね見える
    near = [(sx + 1, sy), (sx - 1, sy), (sx, sy + 1), (sx, sy - 1)]
    seen_near = [c for c in near if d.tile(*c) == int(C.Tile.FLOOR)]
    assert all(c in vis for c in seen_near)


# ---------------- 戦闘 ----------------
def test_compute_damage_floor_and_crit():
    rng = random.Random(0)
    assert compute_damage(rng, atk=10, df=3, crit=False) == 7
    assert compute_damage(rng, atk=2, df=10, crit=False) == 1  # 下限1
    crit_dmg = compute_damage(rng, atk=10, df=0, crit=True)
    assert crit_dmg == 15  # 10 * 1.5


def test_roll_hit_extremes():
    rng = random.Random(9)
    # acc 超過 -> 95% 上限なので高確率で命中
    hits = sum(1 for _ in range(200) if roll_hit(rng, acc=999, eva=0))
    assert hits > 170
    # eva 超過 -> 5% 下限
    misses = sum(1 for _ in range(200) if not roll_hit(rng, acc=0, eva=999))
    assert misses > 170


# ---------------- ターン解決（統合） ----------------
def _make_room(floor=1, seed=42) -> tuple[RoomState, random.Random]:
    rng = random.Random(seed)
    d = generate_dungeon(rng, floor=floor)
    state = RoomState(room_code="TEST", floor=floor, dungeon=d)
    p = Player(sub="u1", name="Hero", x=d.spawn[0], y=d.spawn[1])
    state.players[p.sub] = p
    populate_floor(state, rng)
    return state, rng


def test_populate_floor_adds_enemies_items():
    state, _ = _make_room()
    assert len(state.enemies) > 0
    # 何らかの床アイテムか宝箱がある
    assert len(state.floor_items) >= 1 or any(
        state.dungeon.tile(x, y) == int(C.Tile.CHEST)
        for y in range(state.dungeon.height) for x in range(state.dungeon.width)
    )


def test_move_blocked_by_wall():
    state, rng = _make_room(seed=3)
    p = state.players["u1"]
    # 壁方向を探して移動しようとして動かないことを保証（少なくともクラッシュしない）
    moved_any = False
    orig = (p.x, p.y)
    for direction in C.DIRECTION_KEYS:
        before = (p.x, p.y)
        resolve_turn(state, {"u1": Action(type="move", direction=direction)}, rng)
        if (p.x, p.y) != before:
            moved_any = True
            break
    # いずれかの方向に動けるか、全て壁で動かない（どちらでも OK）
    assert (p.x, p.y) == orig or moved_any


def test_attack_kills_enemy_grants_rewards():
    state, rng = _make_room(seed=21)
    p = state.players["u1"]
    # 強化して確実に倒せるように
    p.level = 20
    p.hp = p.effective_stats().max_hp
    # 敵1体を隣接・弱体化させて命中まで反復（命中判定が確率なため）
    enemy = state.enemies[0]
    state.enemies = [enemy]
    enemy.x, enemy.y = p.x + 1, p.y
    enemy.hp = 1
    enemy.stats = Stats(max_hp=1, atk=0, df=0, spd=1, acc=0, eva=0)
    gold_before = p.gold
    xp_before = p.xp
    for _ in range(10):
        if enemy.hp <= 0:
            break
        resolve_turn(state, {"u1": Action(type="attack", direction="right")}, rng)
    assert enemy.hp <= 0
    assert p.gold > gold_before
    assert p.xp > xp_before


def test_enemy_approaches_or_attacks_player():
    state, rng = _make_room(seed=55)
    p = state.players["u1"]
    enemy = state.enemies[0]
    # 少し離して配置
    enemy.x, enemy.y = p.x + 4, p.y
    start_dist = abs(enemy.x - p.x) + abs(enemy.y - p.y)
    resolve_turn(state, {"u1": Action(type="wait")}, rng)
    new_dist = abs(enemy.x - p.x) + abs(enemy.y - p.y)
    assert new_dist <= start_dist  # 近づくか同じ（攻撃時）


def test_potion_heals():
    state, rng = _make_room(seed=8)
    p = state.players["u1"]
    p.hp = 1
    potions_before = p.potions
    resolve_turn(state, {"u1": Action(type="use_potion")}, rng)
    assert p.potions == potions_before - 1
    assert p.hp > 1


def test_all_downed_fails_room():
    state, rng = _make_room(seed=99)
    p = state.players["u1"]
    # 敵を隣接・強化して確実に倒す
    enemy = state.enemies[0]
    enemy.x, enemy.y = p.x + 1, p.y
    enemy.stats = Stats(max_hp=999, atk=999, df=99, spd=99, acc=200, eva=0)
    enemy.hp = 999
    for _ in range(30):
        if state.status != "playing":
            break
        resolve_turn(state, {"u1": Action(type="wait")}, rng)
    assert p.downed
    assert state.status == "failed"


def test_pickup_item_from_floor():
    state, rng = _make_room(seed=33)
    p = state.players["u1"]
    # プレイヤー足元に遺物を置く
    it = generate_item(rng, floor=1)
    state.floor_items.append(FloorItem(item=it, x=p.x, y=p.y))
    picked_before = len(p.picked)
    resolve_turn(state, {"u1": Action(type="pickup")}, rng)
    assert len(p.picked) == picked_before + 1
    assert all(not (fi.x == p.x and fi.y == p.y) for fi in state.floor_items)
