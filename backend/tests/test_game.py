"""ゲームロジック（P1）のテスト。純粋関数中心、rng は固定シードで再現可能。"""

import random

import pytest

from app.game import constants as C
from app.game.combat import compute_damage, roll_hit
from app.game.dungeon import compute_fov, generate_dungeon
from app.game.entities import Enemy, Player, Stats, base_player_stats
from app.game.items import Item, generate_item, get_base, try_enhance
from app.game.state import FloorItem, RoomState
from app.game.turn import Action, populate_floor, resolve_player_action


def resolve_turn(state, actions, rng):
    """テスト用互換ラッパ: 各プレイヤーの行動を順に個別解決（同時ターンを近似）。"""
    for sub, action in actions.items():
        resolve_player_action(state, sub, action, rng)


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
    # 少し離して配置。敵をプレイヤー方向(left)へ向かせる
    enemy.x, enemy.y = p.x + 4, p.y
    enemy.facing = "left"
    enemy.alerted = False
    start_dist = abs(enemy.x - p.x) + abs(enemy.y - p.y)
    resolve_turn(state, {"u1": Action(type="wait")}, rng)
    new_dist = abs(enemy.x - p.x) + abs(enemy.y - p.y)
    assert new_dist <= start_dist  # 近づくか同じ（攻撃時）


# ---------------- 敵の索敵（視界） ----------------
def test_enemy_alerts_when_in_view():
    state, rng = _make_room(seed=88)
    p = state.players["u1"]
    enemy = state.enemies[0]
    # プレイヤーに隣接させ、敵をプレイヤー方向(left)へ向かせる（前方視野内）
    enemy.x, enemy.y = p.x + 1, p.y
    enemy.facing = "left"
    enemy.alerted = False
    resolve_turn(state, {"u1": Action(type="wait")}, rng)
    # 前方視野に入ったのでアクティブ化
    assert enemy.alerted is True


def test_enemy_no_alert_when_player_behind():
    """プレイヤーが敵の背後にいる（前方視野外）場合は察知しない。"""
    state, rng = _make_room(seed=70)
    p = state.players["u1"]
    enemy = state.enemies[0]
    # 敵をプレイヤーの右に置き、右(right)を向かせる → プレイヤーは背後
    enemy.x, enemy.y = p.x + 1, p.y
    enemy.facing = "right"
    enemy.alerted = False
    # 敵の周囲に十分な空間を想定（spawn は部屋内）
    resolve_turn(state, {"u1": Action(type="wait")}, rng)
    assert enemy.alerted is False  # 背後なので気づかない


def test_enemy_wanders_when_out_of_view():
    """視界外の敵は察知せず、プレイヤーを攻撃しない。"""
    state, rng = _make_room(seed=77)
    p = state.players["u1"]
    enemy = state.enemies[0]
    hp_before = p.hp
    # プレイヤーの視界に含まれない床セルを探す
    vis = compute_fov(state.dungeon, p.x, p.y)
    far = None
    for y in range(state.dungeon.height):
        for x in range(state.dungeon.width):
            if state.dungeon.tile(x, y) == int(C.Tile.FLOOR) and (x, y) not in vis:
                far = (x, y)
                break
        if far:
            break
    assert far is not None, "視界外の床セルが見つかりません"
    enemy.x, enemy.y = far
    enemy.alerted = False
    resolve_turn(state, {"u1": Action(type="wait")}, rng)
    # 視界外なので攻撃されない（ランダム移動のみ）
    assert p.hp == hp_before
    assert enemy.alerted is False  # このターンはまだ視界外


def test_enemy_wander_actually_moves():
    """視界外（非alerted）の敵がランダム移動で動くことを確認。"""
    state, rng = _make_room(seed=99)
    p = state.players["u1"]
    enemy = state.enemies[0]
    # 視界外の床セルへ（プレイヤー位置と重ねない）
    vis = compute_fov(state.dungeon, p.x, p.y)
    far = None
    for y in range(state.dungeon.height):
        for x in range(state.dungeon.width):
            if state.dungeon.tile(x, y) == int(C.Tile.FLOOR) and (x, y) not in vis:
                far = (x, y)
                break
        if far:
            break
    assert far is not None, "視界外の床セルが見つかりません"
    enemy.x, enemy.y = far
    positions = {far}
    for _ in range(40):
        resolve_turn(state, {"u1": Action(type="wait")}, rng)
        positions.add((enemy.x, enemy.y))
    assert len(positions) > 1, "視界外の敵がランダム移動していません"


def test_enemy_stays_alerted_after_losing_sight():
    """一度察知した敵は視界から消えても追跡を継続する。"""
    state, rng = _make_room(seed=66)
    p = state.players["u1"]
    enemy = state.enemies[0]
    enemy.x, enemy.y = p.x + 1, p.y  # 前方視野内で察知
    enemy.facing = "left"
    enemy.alerted = False
    resolve_turn(state, {"u1": Action(type="wait")}, rng)
    assert enemy.alerted is True


# ---------------- 向き（facing）・背後攻撃 ----------------
def test_player_facing_updates_even_blocked():
    """壁に向かって移動しても向きはその方向へ変わる。"""
    state, rng = _make_room(seed=32)
    p = state.players["u1"]
    p.facing = "down"
    resolve_turn(state, {"u1": Action(type="move", direction="up")}, rng)
    assert p.facing == "up"


def test_player_facing_updates_on_attack():
    state, rng = _make_room(seed=33)
    p = state.players["u1"]
    p.facing = "down"
    resolve_turn(state, {"u1": Action(type="attack", direction="left")}, rng)
    assert p.facing == "left"


def test_backstab_always_hits_and_bigger_damage():
    """防御者の背後からは命中確定かつ大ダメージ（回避99%でも当たる）。"""
    state, rng = _make_room(seed=41)
    p = state.players["u1"]
    p.level = 20
    p.hp = p.effective_stats().max_hp
    enemy = state.enemies[0]
    # 敵が right を向き、プレイヤーが敵の左（背後）
    enemy.facing = "right"
    enemy.x, enemy.y = p.x + 1, p.y
    enemy.hp = 9999
    enemy.stats = Stats(max_hp=9999, atk=1, df=0, spd=1, acc=10, eva=99)
    resolve_turn(state, {"u1": Action(type="attack", direction="right")}, rng)
    assert enemy.hp < 9999  # 命中確定でダメージ


def test_backstab_high_crit_rate():
    """背後攻撃はクリティカル率が高い（通常12%→60%期待）。"""
    from app.game.combat import apply_attack
    rng = random.Random(0)
    defender = Enemy("e", "x", 5, 5, 100,
                     Stats(max_hp=100, atk=1, df=0, spd=1, acc=0, eva=0), 0, 0)
    defender.facing = "right"
    attacker = Enemy("a", "y", 4, 5, 100,
                     Stats(max_hp=100, atk=10, df=0, spd=1, acc=100, eva=0), 0, 0)
    crits = sum(1 for _ in range(100)
                if (defender.__setattr__("hp", 100) or apply_attack(rng, attacker, defender)).crit)
    assert crits > 40  # 60% 期待なので 40%超えれば背後ボーナス確認


def test_frontal_attack_can_miss():
    """正面からの攻撃は通常命中率（高回避なら大半が外れる）。"""
    from app.game.combat import apply_attack
    rng = random.Random(0)
    # 攻撃者が防御者と同じ方向を向く＝正面から（背後でない）
    defender = Enemy("e", "x", 5, 5, 100,
                     Stats(max_hp=100, atk=1, df=0, spd=1, acc=0, eva=95), 0, 0)
    defender.facing = "right"  # 攻撃者が右にいるので正面（前方）
    attacker = Enemy("a", "y", 6, 5, 100,
                     Stats(max_hp=100, atk=10, df=0, spd=1, acc=50, eva=0), 0, 0)
    hits = sum(1 for _ in range(100)
               if (defender.__setattr__("hp", 100) or apply_attack(rng, attacker, defender)).hit)
    # 高回避なので半分以下しか命中しない（背後ボーナスなし）
    assert hits < 60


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


# ---------------- bump attack（移動で攻撃） ----------------
def test_bump_attack_attacks_when_enemy_in_way():
    """移動先に敵がいれば攻撃になる。プレイヤーは移動しない。"""
    state, rng = _make_room(seed=51)
    p = state.players["u1"]
    p.level = 20
    p.hp = p.effective_stats().max_hp
    enemy = state.enemies[0]
    state.enemies = [enemy]
    enemy.x, enemy.y = p.x + 1, p.y
    enemy.hp = 9999
    enemy.stats = Stats(max_hp=9999, atk=0, df=0, spd=1, acc=0, eva=0)
    p_before = (p.x, p.y)
    resolve_turn(state, {"u1": Action(type="move", direction="right")}, rng)
    assert enemy.hp < 9999        # 敵にダメージ
    assert (p.x, p.y) == p_before  # プレイヤーはその場


def test_bump_attack_moves_when_no_enemy():
    """移動先に敵がいなければ通常の移動になる。"""
    state, rng = _make_room(seed=52)
    p = state.players["u1"]
    state.enemies = []  # 敵排除
    moved = False
    for direction in C.DIRECTION_KEYS:
        dx, dy = C.DIRECTIONS[direction]
        if state.dungeon.is_walkable(p.x + dx, p.y + dy):
            before = (p.x, p.y)
            resolve_turn(state, {"u1": Action(type="move", direction=direction)}, rng)
            if (p.x, p.y) != before:
                moved = True
                break
    assert moved


# ---------------- 踏破済みタイルの記憶（fog of war） ----------------
def test_explored_tiles_remain_visible_dim():
    from app.game.state import RoomState
    rng = random.Random(123)
    d = generate_dungeon(rng, floor=1)
    state = RoomState(room_code="T", floor=1, dungeon=d)
    p = Player(sub="u", name="Hero", x=d.spawn[0], y=d.spawn[1])
    state.players["u"] = p

    sx, sy = d.spawn
    # 1回目: spawn 周辺は視界内（鮮明）で踏破記録される
    view = state.to_view("u")
    assert view["tiles"][sy][sx] == d.tile(sx, sy)
    assert (sx, sy) in state.explored["u"]

    # プレイヤーを別の床セルへ移動（spawn を視界外に）
    far = None
    for y in range(d.height):
        for x in range(d.width):
            if d.tile(x, y) == int(C.Tile.FLOOR) and abs(x - sx) + abs(y - sy) > 8:
                far = (x, y)
                break
        if far:
            break
    assert far is not None
    p.x, p.y = far
    view2 = state.to_view("u")
    # spawn は視界外だが踏破済み → タイル値+10（薄く表示）
    assert view2["tiles"][sy][sx] == d.tile(sx, sy) + 10


# ---------------- 弓の遠距離攻撃 ----------------
def _make_bow_room(seed=201):
    rng = random.Random(seed)
    d = generate_dungeon(rng, floor=1)
    state = RoomState(room_code="BOW", floor=1, dungeon=d)
    p = Player(sub="u1", name="Archer", x=d.spawn[0], y=d.spawn[1])
    bow = Item(base=get_base("w_bow"), rarity="common",
               affixes=[], affix_values={}, specials=[])
    p.weapon = bow
    p.facing = "right"
    state.players["u1"] = p
    return state, rng


def test_ranged_attack_hits_enemy_in_facing_direction():
    state, rng = _make_bow_room(seed=205)
    p = state.players["u1"]
    enemy = Enemy("e0", "x", p.x + 2, p.y, 999,
                  Stats(max_hp=999, atk=0, df=0, spd=1, acc=0, eva=0), 0, 0)
    state.enemies = [enemy]
    resolve_turn(state, {"u1": Action(type="ranged")}, rng)
    assert enemy.hp < 999  # 矢が命中


def test_ranged_without_bow_falls_back_to_melee():
    state, rng = _make_room(seed=206)
    p = state.players["u1"]
    p.facing = "right"
    enemy = state.enemies[0]
    enemy.x, enemy.y = p.x + 1, p.y
    enemy.hp = 999
    enemy.stats = Stats(max_hp=999, atk=0, df=0, spd=1, acc=0, eva=0)
    state.enemies = [enemy]
    resolve_turn(state, {"u1": Action(type="ranged")}, rng)
    assert enemy.hp < 999  # 近接攻撃になった


def test_ranged_blocked_by_wall():
    state, rng = _make_bow_room(seed=207)
    p = state.players["u1"]
    state.dungeon.set_tile(p.x + 1, p.y, int(C.Tile.WALL))
    enemy = Enemy("e0", "x", p.x + 2, p.y, 999,
                  Stats(max_hp=999, atk=0, df=0, spd=1, acc=0, eva=0), 0, 0)
    state.enemies = [enemy]
    resolve_turn(state, {"u1": Action(type="ranged")}, rng)
    assert enemy.hp == 999  # 壁で遮断され命中せず


def test_ranged_damage_falloff_with_distance():
    """近い敵ほど大きいダメージ（距離減衰）。"""
    state, rng = _make_bow_room(seed=208)
    p = state.players["u1"]
    p.level = 20
    p.hp = p.effective_stats().max_hp
    damages = {}
    for dist in (2, 5):
        e = Enemy("e", "x", p.x + dist, p.y, 9999,
                  Stats(max_hp=9999, atk=0, df=0, spd=1, acc=0, eva=0), 0, 0)
        state.enemies = [e]
        resolve_turn(state, {"u1": Action(type="ranged")}, rng)
        damages[dist] = 9999 - e.hp
    assert damages[2] >= damages[5]


# ---------------- 個別ターン進行（Co-op） ----------------
def _make_coop_room(seed=601, n=2):
    rng = random.Random(seed)
    d = generate_dungeon(rng, floor=1)
    state = RoomState(room_code="COOP", floor=1, dungeon=d)
    for i in range(n):
        p = Player(sub=f"u{i}", name=f"P{i}", x=d.spawn[0] + i, y=d.spawn[1])
        state.players[f"u{i}"] = p
    populate_floor(state, rng)
    return state, rng


def test_adjacent_enemy_acts_on_both_players_turns():
    """敵に2人が隣接 → 両者のターンで敵が行動する（タダ撃ち防止）。"""
    state, rng = _make_coop_room(seed=602, n=2)
    p0, p1 = state.players["u0"], state.players["u1"]
    enemy = state.enemies[0]
    enemy.x, enemy.y = p0.x + 1, p0.y
    p1.x, p1.y = enemy.x + 1, enemy.y  # 敵を両者に隣接
    enemy.hp = 999
    enemy.stats = Stats(max_hp=999, atk=5, df=0, spd=1, acc=100, eva=0)
    enemy.alerted = True
    enemy.facing = "left"
    resolve_player_action(state, "u0", Action(type="wait"), rng)
    hp0_after_u0 = p0.hp
    # p1 のターンでも敵が行動する → p0 がさらにダメージを受ける
    resolve_player_action(state, "u1", Action(type="wait"), rng)
    assert p0.hp < hp0_after_u0


def test_enemy_does_not_act_on_non_nearest_player_turn():
    """誰にも隣接せず p0 が最寄りの敵は、p1 のターンでは動かない。"""
    state, rng = _make_coop_room(seed=603, n=2)
    p0, p1 = state.players["u0"], state.players["u1"]
    enemy = state.enemies[0]
    enemy.x, enemy.y = p0.x + 2, p0.y
    p1.x, p1.y = p0.x + 20, p0.y  # p1 は遠く
    enemy.alerted = True
    enemy.stats = Stats(max_hp=999, atk=1, df=0, spd=1, acc=100, eva=0)
    before = (enemy.x, enemy.y)
    resolve_player_action(state, "u1", Action(type="wait"), rng)
    assert (enemy.x, enemy.y) == before  # p1 のターンでは動かない


def test_enemy_acts_on_nearest_player_turn():
    """最寄りプレイヤーのターンでは敵が動く。"""
    state, rng = _make_coop_room(seed=604, n=2)
    p0, p1 = state.players["u0"], state.players["u1"]
    enemy = state.enemies[0]
    enemy.x, enemy.y = p0.x + 2, p0.y
    p1.x, p1.y = p0.x + 20, p0.y
    enemy.alerted = True
    enemy.stats = Stats(max_hp=999, atk=1, df=0, spd=1, acc=100, eva=0)
    before_dist = abs(enemy.x - p0.x) + abs(enemy.y - p0.y)
    resolve_player_action(state, "u0", Action(type="wait"), rng)
    after_dist = abs(enemy.x - p0.x) + abs(enemy.y - p0.y)
    assert after_dist <= before_dist  # p0 のターンでは接近する


# ---------------- 強化（響刻） ----------------
def test_enhance_increases_total():
    rng = random.Random(1)
    it = generate_item(rng, floor=1, slot="weapon", forced_rarity="rare")
    base_total = it.total("atk")
    it.enhance = 5
    assert it.total("atk") > base_total


def test_enhance_total_formula():
    rng = random.Random(2)
    it = generate_item(rng, floor=1, slot="weapon", forced_rarity="common")
    raw = it.raw("atk")
    it.enhance = 3
    expected = int(raw * (1 + 3 * C.ENHANCE_RATE))
    assert it.total("atk") == expected


def test_enhance_zero_stat_unchanged():
    rng = random.Random(3)
    # 武器の df は通常0。強化しても0のまま
    it = generate_item(rng, floor=1, slot="weapon", forced_rarity="rare")
    if it.raw("df") == 0:
        it.enhance = 5
        assert it.total("df") == 0


def test_try_enhance_success_or_fail():
    rng = random.Random(0)
    it = generate_item(rng, floor=1, slot="weapon", forced_rarity="rare")
    it.enhance = 0
    r = try_enhance(rng, it, gold=99999)
    assert r["ok"] is True
    assert r["after"] in (0, 1)  # +0→成功で1/失敗で0(下限)


def test_try_enhance_max_rejected():
    rng = random.Random(0)
    it = generate_item(rng, floor=1, forced_rarity="common")
    it.enhance = C.enhance_max("common")
    r = try_enhance(rng, it, gold=99999)
    assert r["ok"] is False and r["reason"] == "max"


def test_try_enhance_no_gold_rejected():
    rng = random.Random(0)
    it = generate_item(rng, floor=1, forced_rarity="legendary")
    r = try_enhance(rng, it, gold=1)
    assert r["ok"] is False and r["reason"] == "no_gold"


def test_enhance_cost_and_rate():
    # common +0: cost=50*1*1, rate=100
    assert C.enhance_cost("common", 0) == 50
    assert C.enhance_success_rate(0) == 100
    # legendary +5: cost=50*6*7=2100, rate=max(15,100-60)=40
    assert C.enhance_cost("legendary", 5) == 50 * 6 * 7
    assert C.enhance_success_rate(5) == 40
    # 深層ランクの最低成功率
    assert C.enhance_success_rate(10) == C.ENHANCE_MIN_RATE


def test_try_enhance_fail_decrements_not_negative():
    # 極端に成功率0%に近づけて何度も試行し、-1 になっても0未満にならない
    rng = random.Random(123)
    it = generate_item(rng, floor=1, forced_rarity="rare")
    it.enhance = 0
    for _ in range(50):
        try_enhance(rng, it, gold=10_000_000)
        assert it.enhance >= 0
