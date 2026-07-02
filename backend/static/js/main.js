// 残響の地下迷宮 — メインアプリ（状態管理・API・WebSocket・画面制御）

import { drawGame, preloadImages } from "./render.js";
import * as ui from "./ui.js";
import { attachInput } from "./input.js";

const $ = (id) => document.getElementById(id);
const escapeHtml = (s) => String(s).replace(/[&<>"']/g, (c) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[c]));

const state = {
  user: null,
  character: null,
  room: null,
  game: null,
  ws: null,
  code: null,
};

const ctx = $("board").getContext("2d");

// ---------- API ----------
async function api(path, method = "GET", body = null) {
  const opts = { method, headers: {} };
  if (body) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const r = await fetch(path, opts);
  // 401（未ログイン/セッション切れ）は例外で伝播させ、呼び出し側で
  // ログイン画面へ遷移させる。location.reload() すると無限リロードになる。
  if (r.status === 401) throw new Error("unauth");
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
}

// ---------- 画面遷移 ----------
function showScreen(name) {
  for (const s of ["loading", "login", "lobby", "inventory", "room", "game"]) {
    $(`screen-${s}`).classList.toggle("hidden", s !== name);
  }
}

// ---------- 初期化 ----------
async function init() {
  // スプライト画像を先読み（描画は未ロード時フォールバックするので待機不要）
  preloadImages();
  const params = new URLSearchParams(location.search);
  const err = params.get("auth_error");
  if (err) {
    $("auth-error").textContent = `認証エラー: ${err}`;
    $("auth-error").classList.remove("hidden");
  }
  try {
    const me = await api("/api/me");
    state.user = me.user;
    $("userbox").classList.remove("hidden");
    $("username").textContent = state.user.name;
    showScreen("lobby");
    await loadLobby();
  } catch {
    showScreen("login");
  }
}

// ---------- ロビー ----------
async function loadLobby() {
  state.character = await api("/api/character");
  ui.updateCharPanel(state.character);
  await refreshRooms();
}

// ---------- 所持品・装備・強化（響刻） ----------
$("btn-inventory").addEventListener("click", showInventory);
$("inv-back").addEventListener("click", async () => {
  showScreen("lobby");
  await loadLobby();
});

async function showInventory() {
  showScreen("inventory");
  await refreshInventory();
}

async function refreshInventory() {
  try {
    const data = await api("/api/inventory");
    ui.updateInventory(data, {
      onEquip: (id) => invAction("equip", id),
      onUnequip: (id) => invAction("unequip", id),
      onEnhance: (id) => invAction("enhance", id),
      onDiscard: (id) => invAction("discard", id),
    });
  } catch {
    ui.toast("所持品の取得に失敗しました");
    showScreen("lobby");
  }
}

async function invAction(kind, id) {
  try {
    if (kind === "discard" && !confirm("この遺物を捨てますか？ 元に戻せません。")) return;
    if (kind === "enhance") {
      const r = await api(`/api/inventory/${id}/enhance`, "POST");
      if (!r.ok) {
        ui.toast(r.reason === "no_gold" ? "響片が足りません" :
                 r.reason === "max" ? "これ以上強化できません" : "強化できません");
        return;
      }
      if (r.success) {
        ui.toast(`響刻成功！ +${r.before} → +${r.after}（−${r.cost} 響片）`, 2800);
      } else {
        ui.toast(`響刻失敗… +${r.before} → +${r.after}（−${r.cost} 響片）`, 2800);
      }
    } else if (kind === "equip") {
      await api(`/api/inventory/${id}/equip`, "POST");
    } else if (kind === "unequip") {
      await api(`/api/inventory/${id}/unequip`, "POST");
    } else if (kind === "discard") {
      await api(`/api/inventory/${id}`, "DELETE");
      ui.toast("遺物を捨てました");
    }
    await refreshInventory();
  } catch {
    ui.toast("操作に失敗しました");
  }
}

async function refreshRooms() {
  const data = await api("/api/rooms");
  const list = $("room-list");
  const rooms = data.rooms || [];
  if (!rooms.length) {
    list.innerHTML = "<li>公開中の部屋はありません</li>";
    return;
  }
  list.innerHTML = rooms.map((r) =>
    `<li><span>部屋 ${r.code}（${r.members.length}人）</span>
       <button class="btn small" data-code="${r.code}">参加</button></li>`).join("");
  list.querySelectorAll("button").forEach((b) =>
    b.addEventListener("click", () => joinRoom(b.dataset.code)));
}

$("btn-create").addEventListener("click", async () => {
  try {
    const room = await api("/api/rooms", "POST");
    enterRoom(room);
  } catch {
    ui.toast("部屋を作れませんでした");
  }
});

$("btn-join").addEventListener("click", async () => {
  const code = $("join-code").value.trim().toUpperCase();
  if (code) joinRoom(code);
});

async function joinRoom(code) {
  try {
    const room = await api(`/api/rooms/${code}/join`, "POST");
    enterRoom(room);
  } catch {
    ui.toast("参加できませんでした（部屋が存在しないか満員です）");
  }
}

function enterRoom(room) {
  state.room = room;
  state.code = room.code;
  showRoomScreen(room);
  connectWS(room.code);
}

// ---------- ルーム待機画面 ----------
function showRoomScreen(room) {
  showScreen("room");
  $("room-code-display").textContent = room.code;
  renderMembers(room);
  $("btn-start").disabled = (room.host !== state.user.sub);
}

function renderMembers(room) {
  $("room-members").innerHTML = room.members.map((m) =>
    `<li><span>${escapeHtml(m.name)}</span>${
      m.sub === room.host ? "<span class='hint'>ホスト</span>" : ""}</li>`).join("");
}

$("btn-start").addEventListener("click", async () => {
  try {
    const data = await api(`/api/rooms/${state.code}/start`, "POST");
    if (data.game) onGameState(data.game);
  } catch {
    ui.toast("開始できませんでした");
  }
});

$("btn-leave").addEventListener("click", async () => {
  try { await api(`/api/rooms/${state.code}/leave`, "POST"); } catch {}
  if (state.ws) state.ws.close();
  location.reload();
});

// ---------- WebSocket ----------
function connectWS(code) {
  if (state.ws) { try { state.ws.close(); } catch {} state.ws = null; }
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/rooms/${code}`);
  state.ws = ws;
  ws.onmessage = (ev) => {
    let msg;
    try { msg = JSON.parse(ev.data); } catch { return; }
    handleWS(msg);
  };
  ws.onclose = () => {
    // プレイ中でなければロビーへ戻す選択肢（ここでは何もしない; ユーザーが再操作）
  };
}

function send(msg) {
  if (state.ws && state.ws.readyState === 1) {
    state.ws.send(JSON.stringify(msg));
  }
}

// ダンジョン中所持品操作のハンドラ（WS 送信）
const invHandlers = {
  onEquip: (i) => send({ type: "equip", index: i }),
  onUnequip: (slot) => send({ type: "unequip", slot }),
  onEnhance: ({ what, index }) => {
    const msg = { type: "enhance", what };
    if (index !== undefined) msg.index = index;
    send(msg);
  },
  onDiscard: (i) => {
    if (confirm("この遺物を捨てますか？ 元に戻せません。")) {
      send({ type: "discard", index: i });
    }
  },
};

function handleWS(msg) {
  switch (msg.type) {
    case "state": onGameState(msg.state); break;
    case "members":
      // プレイ中でなければ待機画面のメンバーを更新
      if (!state.game || $("screen-game").classList.contains("hidden")) {
        state.room = msg.room;
        renderMembers(msg.room);
      }
      break;
    case "info": ui.toast(msg.text, 1800); break;
    case "error": ui.toast(msg.message, 3000); break;
    case "enhance_result": onEnhanceResult(msg.result); break;
    case "finished": onFinished(msg); break;
  }
}

function onGameState(game) {
  state.game = game;
  showScreen("game");
  drawGame(ctx, game);
  ui.updateGameHead(game);
  ui.updatePlayersPanel(game);
  ui.updateEquipPanel(game, invHandlers);
  ui.updateInvPanel(game, invHandlers);
  ui.updateLog(game);
}

function onEnhanceResult(r) {
  if (!r || !r.ok) {
    const reason = r && r.reason;
    ui.toast(reason === "no_gold" ? "響片が足りません"
      : reason === "max" ? "これ以上強化できません"
      : "強化できません", 2500);
    return;
  }
  if (r.success) {
    ui.toast(`響刻成功！ +${r.before} → +${r.after}（−${r.cost}響片）`, 2800);
  } else {
    ui.toast(`響刻失敗… +${r.before} → +${r.after}（−${r.cost}響片）`, 2800);
  }
}

function onFinished(msg) {
  ui.toast(`遠征失敗… 最深 ${msg.deepest_floor} 響層。響片半減。`, 4000);
  setTimeout(() => location.reload(), 3000);
}

// ---------- 入力 ----------
attachInput({
  onAction: (action) => send({ type: "action", action }),
  onEquip: (i) => send({ type: "equip", index: i }),
  onPotion: () => send({ type: "action", action: { type: "use_potion" } }),
  onRanged: () => send({ type: "action", action: { type: "ranged" } }),
  onPickup: () => send({ type: "action", action: { type: "pickup" } }),
  onDescend: () => send({ type: "descend" }),
});

// ---------- 起動 ----------
init();
