"""Keycloak ログインを含む E2E（実サーバー統合テスト）。

Keycloak(:8080) と バックエンド(:8000) が起動している環境でのみ実行される。
httpx は Secure 属性等の理由でフォーム POST 時に認証クッキーを自動送付しない
ことがあるため、Cookie ヘッダーを手動で補って送る。
"""

import re

import httpx
import pytest

BASE = "http://localhost:8000"
KC = "http://localhost:8080"


def _up(url: str) -> bool:
    try:
        return httpx.get(url, timeout=2.0).status_code == 200
    except Exception:  # noqa: BLE001
        return False


pytestmark = pytest.mark.skipif(
    not (_up(f"{KC}/realms/game/.well-known/openid-configuration") and _up(f"{BASE}/health")),
    reason="Keycloak(:8080)/Backend(:8000) が起動していません",
)


def _login(client: httpx.Client, username: str, password: str) -> None:
    """Keycloak のログイン画面フォームを処理してアプリへログインする。"""
    r = client.get(f"{BASE}/login")
    html = r.text
    action_m = (re.search(r'<form[^>]+id="kc-form-login"[^>]+action="([^"]+)"', html)
                or re.search(r'<form[^>]+action="([^"]+)"', html))
    assert action_m, "ログインフォームが見つかりません"
    action = action_m.group(1).replace("&amp;", "&")
    inputs = dict(re.findall(r'<input[^>]+name="([^"]+)"[^>]*value="([^"]*)"', html))
    data = dict(inputs, username=username, password=password)

    # 認証クッキーを手動で補って送信（httpx の自動送信漏れ対策）
    cookie = "; ".join(
        f"{n}={client.cookies.get(n)}"
        for n in ("AUTH_SESSION_ID", "KC_RESTART")
        if client.cookies.get(n)
    )
    r = client.post(action, data=data, headers={
        "Referer": str(r.url), "Origin": KC, "Cookie": cookie,
    })
    assert str(r.url).startswith(BASE), f"ログイン失敗: {r.url}"


@pytest.fixture
def alice():
    client = httpx.Client(
        follow_redirects=True, timeout=15.0,
        headers={"User-Agent": "Mozilla/5.0 (echo-e2e)", "Accept-Language": "ja,en;q=0.9"},
    )
    _login(client, "alice", "alicepass")
    yield client


def test_login_and_character(alice):
    """ログイン → /api/me → /api/character → /api/inventory が全て成功すること。"""
    r = alice.get(f"{BASE}/api/me")
    assert r.status_code == 200
    assert r.json()["user"]["name"]  # 表示名が取れる

    r = alice.get(f"{BASE}/api/character")
    assert r.status_code == 200
    assert r.json()["level"] >= 1

    r = alice.get(f"{BASE}/api/inventory")
    assert r.status_code == 200
    assert set(r.json()["equipped"].keys()) == {"weapon", "armor", "accessory"}


def test_inventory_ops_when_items_exist(alice):
    """所持品があれば装備/解除が動くこと（無ければ前提不一致で軽くスキップ）。"""
    r = alice.get(f"{BASE}/api/inventory")
    items = r.json().get("items", [])
    if not items:
        pytest.skip("所持品がないため装備/解除の検証をスキップ")
    item_id = items[0]["id"]

    r = alice.post(f"{BASE}/api/inventory/{item_id}/equip")
    assert r.status_code == 200
    equipped = r.json()["equipped"]
    slot = items[0]["slot"]
    assert equipped[slot] is not None

    r = alice.post(f"{BASE}/api/inventory/{item_id}/unequip")
    assert r.status_code == 200
    assert r.json()["equipped"][slot] is None


def test_room_create_and_start_after_login(alice):
    """ログイン後にルーム作成→開始できること。"""
    r = alice.post(f"{BASE}/api/rooms")
    assert r.status_code == 200
    code = r.json()["code"]
    assert len(code) == 4

    r = alice.post(f"{BASE}/api/rooms/{code}/start")
    assert r.status_code == 200
    assert r.json()["started"] is True
    assert r.json()["game"]["floor"] == 1
