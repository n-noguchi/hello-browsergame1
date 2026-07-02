"""バックエンド統合テスト: services（永続化）と rooms（ルーム/フロア管理）。

認証フローは除外し、DB + ルーム管理 + ゲーム進行の統合を検証する。
"""

import random

import pytest

from app import rooms as room_mgr
from app.db import SessionLocal, init_db
from app.game.turn import Action, resolve_player_action


def resolve_turn(state, actions, rng):
    """テスト用互換ラッパ: 各プレイヤーの行動を順に個別解決（同時ターンを近似）。"""
    for sub, action in actions.items():
        resolve_player_action(state, sub, action, rng)
from app.services import (character_summary, character_to_player,
                          discard_item, enhance_item, equip_item,
                          get_or_create_character, inventory_view,
                          item_to_owned_data, persist_player, unequip_item)


@pytest.fixture(scope="module", autouse=True)
def _setup_db():
    init_db()
    yield


@pytest.fixture
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


# ---------------- 永続化サービス ----------------
def test_get_or_create_character_idempotent(db):
    c1 = get_or_create_character(db, "sub-int-1", "Alice")
    c2 = get_or_create_character(db, "sub-int-1", "Alice")
    assert c1.id == c2.id
    assert c2.name == "Alice"


def test_persist_and_load_roundtrip(db):
    char = get_or_create_character(db, "sub-int-2", "Bob")
    p = character_to_player(char)
    # 経験値とゴールドを増やす
    p.gain_xp(1000)
    p.gold = 77
    p.potions = 5
    deepest = 4
    persist_player(db, p, deepest_floor=deepest)

    summary = character_summary(db, "sub-int-2")
    assert summary["level"] > 1
    assert summary["gold"] == 77
    assert summary["potions"] == 5
    assert summary["deepest_floor"] == 4


def test_persist_equipment_and_reload(db):
    from app.game.items import generate_item

    char = get_or_create_character(db, "sub-int-3", "Carol")
    p = character_to_player(char)
    rng = random.Random(1)
    weapon = generate_item(rng, floor=2, slot="weapon", forced_rarity="rare")
    p.weapon = weapon
    accessory = generate_item(rng, floor=2, slot="accessory")
    p.picked.append(accessory)
    persist_player(db, p, deepest_floor=2)

    summary = character_summary(db, "sub-int-3")
    assert summary["equipped"]["weapon"] is not None
    assert summary["equipped"]["weapon"]["slot"] == "weapon"
    # picked（未装備）も復元される
    assert len(summary["picked"]) >= 1


# ---------------- ルーム管理 ----------------
def test_room_create_join_leave():
    s = room_mgr.create_room("sub-r1", "Host")
    code = s.code
    assert s.host_sub == "sub-r1"
    assert s.status == "lobby"

    s2 = room_mgr.join_room(code, "sub-r2", "Mate")
    assert s2 is not None
    assert len(s2.members) == 2

    # 満員でない限り参加可能
    room_mgr.join_room(code, "sub-r3", "Mate3")
    room_mgr.join_room(code, "sub-r4", "Mate4")
    s_full = room_mgr.join_room(code, "sub-r5", "Overflow")
    assert s_full is None  # 5人目は拒否

    # ホスト以外の退出
    after = room_mgr.leave_room(code, "sub-r2")
    assert after is not None
    assert "sub-r2" not in after.members


def test_host_leave_transfers_or_disbands():
    s = room_mgr.create_room("sub-h1", "Host1")
    code = s.code
    # 単独ホストが退出 -> 解散
    assert room_mgr.leave_room(code, "sub-h1") is None
    assert room_mgr.get_room(code) is None


def test_start_dungeon_and_turn(db):
    s = room_mgr.create_room("sub-g1", "Solo")
    state = room_mgr.start_dungeon(s, db)
    assert state.floor == 1
    assert len(state.players) == 1
    assert len(state.enemies) > 0

    # wait で1ターン進行
    actions = {sub: Action(type="wait") for sub in state.players}
    resolve_turn(state, actions, s.rng)
    assert state.turn == 1
    assert state.status == "playing"


def test_descend_floor_requires_all_at_stairs(db):
    s = room_mgr.create_room("sub-g2", "Solo")
    state = room_mgr.start_dungeon(s, db)
    # 全員が階段にいなければ下降不可
    assert room_mgr.descend_floor(s) is None
    # 階段へ移動
    sx, sy = state.dungeon.stairs
    for p in state.alive_players():
        p.x, p.y = sx, sy
    new = room_mgr.descend_floor(s)
    assert new is not None
    assert new.floor == 2


def test_failed_room_persists_penalty(db):
    s = room_mgr.create_room("sub-g3", "Solo")
    state = room_mgr.start_dungeon(s, db)
    p = state.players["sub-g3"]
    p.gold = 100
    # 全員ダウン状態を強制設定
    from app.game.entities import Stats
    p.hp = 0
    p.downed = True
    # 敗北時の永続化を直接呼ぶ（ws._on_failed 相当）
    from app.services import persist_player
    p.gold = p.gold // 2
    persist_player(db, p, deepest_floor=state.floor)
    summary = character_summary(db, "sub-g3")
    assert summary["gold"] == 50
    assert summary["deepest_floor"] == state.floor


# ---------------- 所持品・装備・強化 ----------------
import random as _random
from app.models import OwnedItem
from app.game.items import generate_item


def _add_item(db, char, slot="weapon", rarity="rare", seed=1):
    it = generate_item(_random.Random(seed), floor=1, slot=slot, forced_rarity=rarity)
    owned = OwnedItem(character_id=char.id, equipped_slot=None,
                      **item_to_owned_data(it))
    db.add(owned)
    db.commit()
    db.refresh(owned)
    return owned


def test_inventory_view_structure(db):
    char = get_or_create_character(db, "sub-iv1", "Tester")
    _add_item(db, char, slot="weapon", rarity="rare", seed=11)
    view = inventory_view(db, "sub-iv1")
    assert view is not None
    assert set(view["equipped"].keys()) == {"weapon", "armor", "accessory"}
    assert view["equipped"]["weapon"] is None
    assert len(view["items"]) == 1
    assert view["gold"] == 0
    assert "atk" in view["stats"]


def test_equip_then_unequip(db):
    char = get_or_create_character(db, "sub-iv2", "Tester")
    owned = _add_item(db, char, slot="armor", rarity="epic", seed=12)
    assert equip_item(db, "sub-iv2", owned.id) is not None
    view = inventory_view(db, "sub-iv2")
    assert view["equipped"]["armor"] is not None
    assert view["equipped"]["armor"]["id"] == owned.id
    # 同スロット未装備アイテム一覧から消える
    assert all(it["id"] != owned.id for it in view["items"])
    # 解除
    assert unequip_item(db, "sub-iv2", owned.id) is not None
    view = inventory_view(db, "sub-iv2")
    assert view["equipped"]["armor"] is None
    assert any(it["id"] == owned.id for it in view["items"])


def test_equip_same_slot_swaps(db):
    char = get_or_create_character(db, "sub-iv3", "Tester")
    a = _add_item(db, char, slot="weapon", rarity="common", seed=21)
    b = _add_item(db, char, slot="weapon", rarity="rare", seed=22)
    equip_item(db, "sub-iv3", a.id)
    # b を装備すると a はインベントリへ戻る
    equip_item(db, "sub-iv3", b.id)
    view = inventory_view(db, "sub-iv3")
    assert view["equipped"]["weapon"]["id"] == b.id
    assert any(it["id"] == a.id for it in view["items"])


def test_discard_blocked_when_equipped(db):
    char = get_or_create_character(db, "sub-iv4", "Tester")
    owned = _add_item(db, char, slot="accessory", rarity="rare", seed=31)
    equip_item(db, "sub-iv4", owned.id)
    # 装備中は破棄不可
    res = discard_item(db, "sub-iv4", owned.id)
    assert res["ok"] is False and res["reason"] == "equipped"
    # 解除すれば破棄可
    unequip_item(db, "sub-iv4", owned.id)
    res = discard_item(db, "sub-iv4", owned.id)
    assert res["ok"] is True
    view = inventory_view(db, "sub-iv4")
    assert view["items"] == []


def test_enhance_consumes_gold_and_updates(db):
    char = get_or_create_character(db, "sub-iv5", "Tester")
    char.gold = 1_000_000
    db.commit()
    owned = _add_item(db, char, slot="weapon", rarity="epic", seed=41)
    gold_before = char.gold
    r = enhance_item(db, "sub-iv5", owned.id, _random.Random(0))
    assert r["ok"] is True
    assert r["after"] in (0, 1)
    # gold 減少・enhance 反映
    char2 = get_or_create_character(db, "sub-iv5", "Tester")
    assert char2.gold == gold_before - r["cost"]
    # DB 上の enhance も更新されている
    db.refresh(owned)
    assert owned.enhance == r["after"]


def test_enhance_blocked_when_maxed(db):
    from app.game import constants as GC
    char = get_or_create_character(db, "sub-iv6", "Tester")
    char.gold = 1_000_000
    db.commit()
    owned = _add_item(db, char, slot="weapon", rarity="common", seed=51)
    owned.enhance = GC.enhance_max("common")
    db.commit()
    r = enhance_item(db, "sub-iv6", owned.id, _random.Random(0))
    assert r["ok"] is False and r["reason"] == "max"
    # gold は消費されない
    char2 = get_or_create_character(db, "sub-iv6", "Tester")
    assert char2.gold == 1_000_000


def test_enhance_blocked_when_no_gold(db):
    char = get_or_create_character(db, "sub-iv7", "Tester")
    char.gold = 0
    db.commit()
    owned = _add_item(db, char, slot="weapon", rarity="legendary", seed=61)
    r = enhance_item(db, "sub-iv7", owned.id, _random.Random(0))
    assert r["ok"] is False and r["reason"] == "no_gold"


# ---------------- ダンジョン内（WS）所持品操作 ----------------
from app.ws import _do_discard, _do_enhance, _do_unequip


def _room_with_player(db, sub, name):
    s = room_mgr.create_room(sub, name)
    room_mgr.start_dungeon(s, db)
    return s


def test_ws_unequip_moves_to_picked(db):
    s = _room_with_player(db, "sub-ws1", "Tester")
    p = s.state.players["sub-ws1"]
    w = generate_item(_random.Random(1), floor=1, slot="weapon", forced_rarity="rare")
    p.weapon = w
    _do_unequip(s, "sub-ws1", "weapon")
    assert p.weapon is None
    assert w in p.picked


def test_ws_enhance_picked_consumes_gold(db):
    s = _room_with_player(db, "sub-ws2", "Tester")
    p = s.state.players["sub-ws2"]
    p.gold = 1_000_000
    it = generate_item(_random.Random(2), floor=1, slot="armor", forced_rarity="epic")
    p.picked.append(it)
    r = _do_enhance(s, "sub-ws2", {"what": "picked", "index": 0})
    assert r["ok"] is True
    assert r["after"] in (0, 1)
    assert p.gold < 1_000_000


def test_ws_enhance_equipped(db):
    s = _room_with_player(db, "sub-ws3", "Tester")
    p = s.state.players["sub-ws3"]
    p.gold = 1_000_000
    w = generate_item(_random.Random(3), floor=1, slot="weapon", forced_rarity="rare")
    p.weapon = w
    r = _do_enhance(s, "sub-ws3", {"what": "weapon"})
    assert r["ok"] is True
    assert w.enhance == r["after"]


def test_ws_enhance_no_gold(db):
    s = _room_with_player(db, "sub-ws4", "Tester")
    p = s.state.players["sub-ws4"]
    p.gold = 0
    it = generate_item(_random.Random(4), floor=1, slot="weapon", forced_rarity="legendary")
    p.picked.append(it)
    r = _do_enhance(s, "sub-ws4", {"what": "picked", "index": 0})
    assert r["ok"] is False and r["reason"] == "no_gold"


def test_ws_discard_removes_from_picked(db):
    s = _room_with_player(db, "sub-ws5", "Tester")
    p = s.state.players["sub-ws5"]
    it = generate_item(_random.Random(5), floor=1, slot="accessory")
    p.picked.append(it)
    _do_discard(s, "sub-ws5", 0)
    assert p.picked == []


def test_ws_downed_player_cannot_operate(db):
    s = _room_with_player(db, "sub-ws6", "Tester")
    p = s.state.players["sub-ws6"]
    p.downed = True
    it = generate_item(_random.Random(6), floor=1, slot="accessory")
    p.picked.append(it)
    # downed 中は操作無効（何も起きない）
    before = list(p.picked)
    _do_discard(s, "sub-ws6", 0)
    assert p.picked == before
