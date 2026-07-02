# 残響の地下迷宮 — Echoes of the Abyss

ブラウザで遊ぶ**ターン制ローグライク・ハクスラ（Co-op 協力プレイ対応）**。

地底の「根源の鐘」を沈黙させるため、最大4人の「潜り手」がランダム生成される地下迷宮を階層ごとに攻略する。敵を倒して遺物（装備）を集め、強くなって深層を目指す。

```
┌────────────┐   OIDC(認可コード)    ┌───────────────┐
│  ブラウザ   │ ───────────────────▶ │   Keycloak    │
│ Canvas+WS  │                       │   :8080       │
│  :8000     │ ◀──── トークン ────── │  realm: game  │
└─────┬──────┘                       └───────────────┘
      │ HTTP(REST) + WebSocket(Co-op同期)
      ▼
┌──────────────────────────────────────┐
│  FastAPI バックエンド  :8000         │
│  ・OIDC認証 / REST API / WebSocket   │
│  ・ゲームロジック(純粋層)            │
│  ・SQLite(進行状況・装備の永続化)    │
└──────────────────────────────────────┘
```

## 特長

- **ハクスラのコア**: ランダム生成ダンジョン / ターン制戦闘 / アイテムドロップ / 経験値成長
- **ランダムアフィックス**: 遺物は「鋭い」「頑丈な」「吸血の」等の接辞と4段階レアリティで個体差が生まれ、付け替え動機になる
- **響刻（強化）システム**: 遺物は強化値 `+N` で性能アップ（+1毎に +8%）。街でもダンジョン中でも強化・装備解除・破棄が可能。失敗リスク（-1）付きの王道ギャンブル強化
- **Co-op 協力プレイ**: 同時ターン制で2〜4人が同じダンジョンを同時探索（WebSocket 同期）
- **Keycloak でアカウント管理**: OIDC 認可コードフロー。進行状況・所持品はアカウント毎に永続化
- **サーバー権威モデル**: ゲーム状態は全てサーバー側で計算（チート耐性）

## 前提条件

| 必要なもの | 確認コマンド | 備考 |
|---|---|---|
| Docker | `docker --version` | Rancher Desktop / Docker Desktop 等 |
| Docker Compose | `docker compose version` | v2 |

> バックエンド/フロントは全てコンテナで動くため、ホスト側の Python/Node は不要です。テスト実行時のみ Python 3.11 が必要です。

## ディレクトリ構成

```
hello-browsergame1/
├── docker-compose.yml          # keycloak + backend の一括起動
├── docs/
│   └── design.md               # ストーリー/システム/アーキテクチャ設計
├── keycloak/
│   └── import/realm-game.json  # レルム game / クライアント / テストユーザー
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py             # FastAPI 本体
│   │   ├── auth.py             # OIDC(Keycloak) 認証
│   │   ├── ws.py               # WebSocket(Co-op 同期)
│   │   ├── rooms.py            # ルーム管理(メモリ)
│   │   ├── services.py         # DB⇔Player 変換・永続化
│   │   ├── models.py / db.py / config.py
│   │   │   ├── routers/            # REST(auth/character/rooms/inventory)
│   │   │   └── game/               # 純粋なゲームロジック(テスト容易)
│   │   │       ├── constants.py / items.py / entities.py
│   │   │       ├── combat.py / dungeon.py / state.py / turn.py
│   ├── tests/                  # pytest(game/backend/api/e2e 計56件)
│   └── static/                 # フロント(HTML5 Canvas + バニラJS)
├── scripts/
│   └── generate_sprites.py     # ドット絵スプライト生成(Pillow)
└── README.md
```

---

## クイックスタート

### 1. 起動

プロジェクトルートで実行します。

```bash
docker compose up -d --build
```

- 初回はイメージ取得＋ビルドで数分かかります。
- Keycloak 起動 → レルム `game` の自動インポート → バックエンドが Keycloak を待ち受けて起動、の順で進みます。

起動完了の確認:

```bash
docker compose logs --tail 20 backend
# 「Application startup complete.」が見えれば起動完了
curl http://localhost:8000/health
# {"status":"ok"}
```

### 2. 遊ぶ

ブラウザで <http://localhost:8000> を開く。

1. **「Keycloak でログイン」** をクリック。
2. テストアカウントでサインイン:

   | ユーザー名 | パスワード |
   |---|---|
   | `testuser` | `password` |
   | `alice` | `alicepass` |
   | `bob` | `bobpass` |

3. ロビーで **「新しい部屋を作る」** → 表示される **部屋コード** を仲間に共有。
4. 仲間は別ブラウザ/シークレットウィンドウで別アカウントでログインし、コードを入力して **参加**。
5. ホストが **「遠征を開始する」** でダンジョン突入。

> ロビーの **「所持品（響刻）」** ボタンから、装備・強化・破棄が行えます（街の設備）。拾った遺物を響刻（強化）して強力な装備を揃えましょう。

### 3. 操作

**移動・戦闘（キーボード）**

| キー | 操作 |
|---|---|
| 矢印 / WASD | 移動（敵がいる方向へ押すと攻撃 = bump attack） |
| Space | 向いている方向に攻撃（弓を装備していると矢が飛んで遠距離攻撃、距離で威力減衰） |
| Q | 回復薬を使用 |
| E | 足元の遺物/宝箱を拾う・開ける |
| 1〜9 | 所持品を装備（パネルクリックも可） |
| R | 下降点で次の階層へ（全員集結時） |

**所持品・強化（マウス操作。街・ダンジョン両方で可能）**

右側の「装備」「所持品」パネルの各アイテムのボタンから:
- **装備 / 解除**: 装備スロットへの着脱
- **強化（響刻）**: 響片を消費して強化値 `+N` を上げる（成功率は進むほど低下、失敗で -1）。結果はトーストで表示
- **捨てる**: 未装備の遺物を破棄（確認ダイアログ付き）

> ダンジョン中の所持品操作は**ターンを消費しない**（立ち止まって整備可能）。変更内容はルーム終了時に自動でDBへ保存されます。

> Co-op は**同時ターン制**: 全員が行動を入力すると1ターンが進行します（タイムアウト約20秒で自動進行）。

---

## テスト（ゲームロジック）

```bash
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1   # Windows
pip install -r requirements.txt
python -m pytest tests/ -v
```

- `tests/test_game.py`: ダンジョン生成 / 戦闘 / アイテム / ターン解決 / 敵AI / 強化ロジック（26件）
- `tests/test_backend.py`: 永続化 / ルーム管理 / インベントリ操作 / ダンジョン内所持品操作（21件）
- `tests/test_api_flow.py`: API結合テスト（認証モックで全APIフロー）（7件）
- `tests/test_e2e_keycloak.py`: **Keycloakログインを含むE2E**（Keycloak(:8080)起動時のみ実行）（3件）

計 **56件**（Keycloak が未起動の環境では E2E が自動的にスキップされます）。

---

## 管理コンソール（Keycloak 設定のGUI確認）

- URL: <http://localhost:8080/admin>
- ユーザー: `admin` / パスワード: `admin`
- レルム `game` → `Clients` → `game-client` でリダイレクトURI等を確認可能。

## 主な設定値

| 項目 | 値 |
|---|---|
| レルム名 | `game` |
| クライアントID | `game-client` |
| クライアントシークレット | `game-client-secret` |
| 認可コールバックURL | `http://localhost:8000/callback` |
| Discovery | <http://localhost:8080/realms/game/.well-known/openid-configuration> |
| バックエンド | `http://localhost:8000` |

---

## 終了方法

```bash
docker compose down
# レルムを再インポートして完全リセットする場合
docker compose down -v
```

## トラブルシューティング

- **ポート 8080 が既に使われている**
  別の Keycloak（例: `hello-keycloak`）が起動中の可能性があります。停止するか、本プロジェクトの `docker-compose.yml` と `realm-game.json`(KC_HOSTNAME_PORT)・`backend/.env` のポートを変更してください。

- **ログイン後に `redirect_uri mismatch`**
  `realm-game.json` の `redirectUris` とアクセスURL（`http://localhost:8000/callback`）が完全一致している必要があります。

- **バックエンドが起動しない / `Keycloak discovery が取得できません`**
  Keycloak の起動が未完了です。`docker compose logs keycloak` で `started in` を確認してください。バックエンドは起動時に最大120秒リトライします。

- **Co-op で相手の操作が反映されない**
  同じ部屋コードで WebSocket(`/ws/rooms/{code}`)に接続できているか確認してください。ルーム待機画面を経由せず直接アクセスすると認証エラーになります。

- **`/api/character` 等で 500 / `no such column` 系のエラー**
  バックエンド起動時にスキーマの自動マイグレーション（`enhance` カラム等の追加）が走ります。それでも解決しない場合は学習用途のローカルDBなので `backend/data/game.db` を削除して `docker compose restart backend` してください。

## セキュリティ上の注意

本設定は**学習/ローカル用途**です。本番では以下を行ってください:
- HTTPS 化（`KC_HTTP_ENABLED` を無効化、リバースプロキシでTLS終端）
- シークレットの外部管理（`game-client-secret`, `SESSION_SECRET`, `admin/admin` 等の固定値を廃止）
- Keycloak を PostgreSQL 等へ移行（`KC_DB=dev-file` は本番非適用）
- PKCE 有効化、最小権限スコープ設定

詳細な設計（世界観・ゲームシステム・アーキテクチャ・同期方式）は [`docs/design.md`](docs/design.md) を参照してください。
