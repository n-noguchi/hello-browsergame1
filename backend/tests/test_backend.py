"""バックエンド統合テスト: services（永続化）と rooms（ルーム/フロア管理）。

認証フローは除外し、DB + ルーム管理 + ゲーム進行の統合を検証する。
"""

import random

import pytest

from app import rooms as room_mgr
from app.db import SessionLocal, init_db
from app.game.turn import Action, resolve_turn
from app.services import (character_summary, character_to_player,
                          get_or_create_character, persist_player)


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
