"""API 結合テスト: 認証後のフロー全体（TestClient + 認証モック）。

Keycloak 不要。require_user をスタブ化し、/api/* の一連の流れを検証する。
"""

import random

import pytest

# init_oauth をスタブ化（Keycloak discovery を呼ばない）
import app.auth
app.auth.init_oauth = lambda: None  # type: ignore[assignment]

from fastapi.testclient import TestClient  # noqa: E402

from app.auth import require_user  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Character, OwnedItem, User  # noqa: E402

TEST_USER = {"sub": "e2e-user", "name": "E2E Tester", "email": "e2e@test"}
app.dependency_overrides[require_user] = lambda: TEST_USER


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture(autouse=True)
def clean_db(db):
    """各テスト前にユーザー/キャラ/所持品を掃除して冪等にする。"""
    db.query(OwnedItem).delete()
    db.query(Character).delete()
    db.query(User).delete()
    db.commit()
    yield
    db.query(OwnedItem).delete()
    db.query(Character).delete()
    db.query(User).delete()
    db.commit()


def _add_owned(db, sub, slot="weapon", rarity="rare", seed=1):
    from app.game.items import generate_item
    from app.services import item_to_owned_data
    char = db.query(Character).filter_by(user_sub=sub).first()
    assert char is not None, "先に /api/character でキャラ作成しておくこと"
    it = generate_item(random.Random(seed), floor=1, slot=slot, forced_rarity=rarity)
    owned = OwnedItem(character_id=char.id, equipped_slot=None,
                      **item_to_owned_data(it))
    db.add(owned)
    db.commit()
    db.refresh(owned)
    return owned


# ---------------- 認証前提のAPI ----------------
def test_character_created_on_first_access(client):
    r = client.get("/api/character")
    assert r.status_code == 200
    data = r.json()
    assert data["level"] == 1
    assert data["name"] == "E2E Tester"


def test_me(client):
    r = client.get("/api/me")
    assert r.status_code == 200
    assert r.json()["user"]["sub"] == TEST_USER["sub"]


# ---------------- 所持品・装備・強化フロー ----------------
def test_inventory_equip_unequip_discard(client, db):
    # まずキャラ生成
    client.get("/api/character")
    # 空
    r = client.get("/api/inventory")
    assert r.status_code == 200
    assert r.json()["items"] == []

    owned = _add_owned(db, TEST_USER["sub"], slot="weapon", rarity="rare", seed=11)
    r = client.get("/api/inventory")
    assert len(r.json()["items"]) == 1
    item_id = r.json()["items"][0]["id"]

    # 装備 -> 同スロットに反映、一覧から消える
    r = client.post(f"/api/inventory/{item_id}/equip")
    assert r.status_code == 200
    assert r.json()["equipped"]["weapon"]["id"] == item_id
    assert all(it["id"] != item_id for it in r.json()["items"])

    # 装備中は破棄不可
    r = client.delete(f"/api/inventory/{item_id}")
    assert r.status_code == 400

    # 解除 -> 一覧に戻る
    r = client.post(f"/api/inventory/{item_id}/unequip")
    assert r.status_code == 200
    assert r.json()["equipped"]["weapon"] is None

    # 破棄
    r = client.delete(f"/api/inventory/{item_id}")
    assert r.status_code == 200
    assert r.json()["items"] == []


def test_enhance_flow(client, db):
    client.get("/api/character")
    # ゴールド付与
    char = db.query(Character).filter_by(user_sub=TEST_USER["sub"]).first()
    char.gold = 1_000_000
    db.commit()
    owned = _add_owned(db, TEST_USER["sub"], slot="armor", rarity="epic", seed=21)

    r = client.post(f"/api/inventory/{owned.id}/enhance")
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    assert data["after"] in (0, 1)
    # レスポンスに残響片と更新アイテム情報
    assert "gold" in data and "item" in data


def test_enhance_max_rejected(client, db):
    from app.game import constants as GC
    client.get("/api/character")
    char = db.query(Character).filter_by(user_sub=TEST_USER["sub"]).first()
    char.gold = 1_000_000
    db.commit()
    owned = _add_owned(db, TEST_USER["sub"], slot="weapon", rarity="common", seed=31)
    owned.enhance = GC.enhance_max("common")
    db.commit()
    r = client.post(f"/api/inventory/{owned.id}/enhance")
    assert r.status_code == 200
    assert r.json()["ok"] is False and r.json()["reason"] == "max"


# ---------------- ルームフロー ----------------
def test_room_create_inspect_start(client):
    r = client.post("/api/rooms")
    assert r.status_code == 200
    code = r.json()["code"]
    assert len(code) == 4

    r = client.get(f"/api/rooms/{code}")
    assert r.status_code == 200
    assert r.json()["status"] == "lobby"
    assert r.json()["host"] == TEST_USER["sub"]

    r = client.post(f"/api/rooms/{code}/start")
    assert r.status_code == 200
    body = r.json()
    assert body["started"] is True
    assert body["game"]["floor"] == 1


def test_room_not_found(client):
    r = client.get("/api/rooms/ZZZZ")
    assert r.status_code == 404
    r = client.post("/api/rooms/ZZZZ/join")
    assert r.status_code == 404
