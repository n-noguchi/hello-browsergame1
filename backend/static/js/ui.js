// DOM パネル更新

import { rarityClass, rarityDotClass } from "./render.js";

const $ = (id) => document.getElementById(id);

const RARITY_JA = { common: "通常", rare: "希少", epic: "英雄", legendary: "伝説" };

export function toast(msg, ms = 2500) {
  const t = $("toast");
  t.textContent = msg;
  t.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add("hidden"), ms);
}

export function updateCharPanel(char) {
  const box = $("char-panel");
  if (!char) {
    box.innerHTML = "<p>キャラクター情報がありません。</p>";
    return;
  }
  const s = char.stats;
  box.innerHTML = `
    <div class="player-card me">
      <div class="stat-row"><b>${escapeHtml(char.name)}</b> <span>Lv.${char.level}</span></div>
      <div class="stat-row"><span>最深到達</span><span>${char.deepest_floor} 響層</span></div>
      <div class="stat-row"><span>経験値</span><span>${char.xp} / ${char.xp_next}</span></div>
      <div class="stat-row"><span>響片</span><span>${char.gold}</span></div>
      <div class="stat-row"><span>HP</span><span>${s.max_hp}</span></div>
      <div class="stat-row"><span>攻/防/速</span><span>${s.atk} / ${s.df} / ${s.spd}</span></div>
      <div class="stat-row"><span>命中/回避</span><span>${s.acc}% / ${s.eva}%</span></div>
    </div>
    ${equippedHtml(char.equipped)}
  `;
}

function equippedHtml(eq) {
  const row = (label, it) => `
    <div class="stat-row">
      <span>${label}</span>
      <span class="${it ? rarityClass(it.rarity) : "muted"}">
        ${it ? escapeHtml(it.name) : "—"}
      </span>
    </div>`;
  return row("武器", eq.weapon) + row("防具", eq.armor) + row("装身具", eq.accessory);
}

export function updatePlayersPanel(game) {
  const box = $("players-panel");
  const players = game.players || [];
  box.innerHTML = "<h3>パーティー</h3>" + players.map((p) => {
    const me = p.sub === game.viewer ? " me" : "";
    const down = p.downed ? " downed" : "";
    const ratio = Math.max(0, Math.min(1, p.hp / p.stats.max_hp));
    return `
      <div class="player-card${me}${down}">
        <div class="stat-row"><b>${escapeHtml(p.name)}</b><span>Lv.${p.level}</span></div>
        <div class="bar"><div style="width:${ratio * 100}%"></div></div>
        <div class="stat-row"><span>HP</span><span>${p.hp}/${p.stats.max_hp}</span></div>
        <div class="stat-row"><span>攻/防</span><span>${p.stats.atk}/${p.stats.df}</span></div>
      </div>`;
  }).join("");
}

export function updateEquipPanel(game, handlers) {
  const me = (game.players || []).find((p) => p.sub === game.viewer);
  const box = $("equip-panel");
  if (!me) { box.innerHTML = ""; return; }
  const eq = me.equipped || {};
  box.innerHTML = `
    <h3>装備</h3>
    ${equipLine("武器", eq.weapon, "weapon")}
    ${equipLine("防具", eq.armor, "armor")}
    ${equipLine("装身具", eq.accessory, "accessory")}
    <div class="stat-row"><span>回復薬</span><span>${me.potions}</span></div>
    <div class="stat-row"><span>響片</span><span>${me.gold}</span></div>
  `;
  box.querySelectorAll("[data-unequip]").forEach((b) =>
    b.addEventListener("click", () => handlers?.onUnequip?.(b.dataset.unequip)));
  box.querySelectorAll("[data-enhance-eq]").forEach((b) =>
    b.addEventListener("click", () => handlers?.onEnhance?.({ what: b.dataset.enhanceEq })));
}

function equipLine(label, it, slot) {
  if (!it) {
    return `<div class="stat-row"><span>${label}</span><span class="muted">—</span></div>`;
  }
  const atMax = it.enhance >= it.enhance_max;
  const info = atMax ? "(強化上限)" : `+${it.enhance} / +${it.enhance_max}`;
  return `<div class="inv-slot">
    <span><b>${label}</b> <span class="${rarityClass(it.rarity)}">${escapeHtml(it.short_name || it.name)}</span>
      <span class="meta">${itemStatsText(it)} ${info}</span></span>
    <span>
      <button class="btn small" data-enhance-eq="${slot}" ${atMax ? "disabled" : ""}>強化</button>
      <button class="btn small" data-unequip="${slot}">解除</button>
    </span>
  </div>`;
}

export function updateInvPanel(game, handlers) {
  const me = (game.players || []).find((p) => p.sub === game.viewer);
  const box = $("inv-panel");
  if (!me) { box.innerHTML = ""; return; }
  const items = me.picked || [];
  if (!items.length) {
    box.innerHTML = "<h3>所持品</h3><p class='hint'>なし（拾った遺物が並びます）</p>";
    return;
  }
  box.innerHTML = "<h3>所持品</h3>" + items.map((it, i) => {
    const atMax = it.enhance >= it.enhance_max;
    const sub = atMax ? "(強化上限)" : `+${it.enhance}/+${it.enhance_max}　次:${it.enhance_cost}響片/率${it.enhance_rate}%`;
    return `<div class="inv-item">
      <div class="top">
        <span><span class="rarity-dot ${rarityDotClass(it.rarity)}"></span>
          <span class="${rarityClass(it.rarity)}">${escapeHtml(it.short_name || it.name)}</span></span>
        <span class="meta">${itemStatsText(it)}</span>
      </div>
      <div class="sub">${sub}</div>
      <div class="acts">
        <button class="btn" data-equip="${i}">装備</button>
        <button class="btn" data-enhance="${i}" ${atMax ? "disabled" : ""}>強化</button>
        <button class="btn" data-discard="${i}">捨てる</button>
      </div>
    </div>`;
  }).join("");
  box.querySelectorAll("[data-equip]").forEach((b) =>
    b.addEventListener("click", () => handlers?.onEquip?.(parseInt(b.dataset.equip, 10))));
  box.querySelectorAll("[data-enhance]").forEach((b) =>
    b.addEventListener("click", () => handlers?.onEnhance?.({ what: "picked", index: parseInt(b.dataset.enhance, 10) })));
  box.querySelectorAll("[data-discard]").forEach((b) =>
    b.addEventListener("click", () => handlers?.onDiscard?.(parseInt(b.dataset.discard, 10))));
}

function itemStatsText(it) {
  const parts = [];
  if (it.atk) parts.push(`攻${it.atk}`);
  if (it.df) parts.push(`防${it.df}`);
  if (it.max_hp) parts.push(`HP${it.max_hp}`);
  if (it.spd) parts.push(`速${it.spd}`);
  if (it.acc) parts.push(`命${it.acc}`);
  if (it.eva) parts.push(`回${it.eva}`);
  return parts.join(" ");
}

export function updateLog(game) {
  const box = $("log");
  const lines = (game.log || []).slice(-30);
  box.innerHTML = lines.map((l) =>
    `<div class="l ${l.kind || "info"}">${escapeHtml(l.text)}</div>`).join("");
  box.scrollTop = box.scrollHeight;
}

export function updateGameHead(game) {
  $("floor-label").textContent = `響層 ${game.floor}`;
  $("turn-label").textContent = `ターン ${game.turn}`;
}

// ---------- 所持品画面 ----------
export function updateInventory(data, handlers) {
  // data: { name, level, gold, stats, equipped:{weapon,armor,accessory}, items:[...] }
  // handlers: { onEquip, onUnequip, onEnhance, onDiscard }
  const SLOT_LABEL = { weapon: "武器", armor: "防具", accessory: "装身具" };

  // 装備スロット
  const eqBox = $("inv-equipped");
  eqBox.innerHTML = ["weapon", "armor", "accessory"].map((slot) => {
    const it = data.equipped[slot];
    if (!it) {
      return `<div class="inv-slot empty"><span>${SLOT_LABEL[slot]}</span><span class="meta">—</span></div>`;
    }
    return `<div class="inv-slot">
      <span><b>${SLOT_LABEL[slot]}</b> <span class="${rarityClass(it.rarity)}">${escapeHtml(it.short_name)}</span></span>
      <span class="meta">${itemStatsText(it)} <button class="btn small" data-unequip="${it.id}">解除</button></span>
    </div>`;
  }).join("");

  // 実効ステータス
  const s = data.stats;
  $("inv-stats").innerHTML = `
    <div class="stat-row"><span>HP</span><b>${s.max_hp}</b></div>
    <div class="stat-row"><span>攻 / 防</span><b>${s.atk} / ${s.df}</b></div>
    <div class="stat-row"><span>速 / 命中 / 回避</span><b>${s.spd} / ${s.acc}% / ${s.eva}%</b></div>`;
  $("inv-gold").textContent = `${data.gold} 響片`;

  // インベントリ一覧
  const listBox = $("inv-list");
  if (!data.items.length) {
    listBox.innerHTML = "<p class='hint'>所持品はありません。ダンジョンで遺物を集めよう。</p>";
  } else {
    listBox.innerHTML = data.items.map((it) => invItemHtml(it, data.gold)).join("");
  }

  // ボタン紐付け
  listBox.querySelectorAll("[data-equip]").forEach((b) =>
    b.addEventListener("click", () => handlers.onEquip?.(parseInt(b.dataset.equip, 10))));
  listBox.querySelectorAll("[data-enhance]").forEach((b) =>
    b.addEventListener("click", () => handlers.onEnhance?.(parseInt(b.dataset.enhance, 10))));
  listBox.querySelectorAll("[data-discard]").forEach((b) =>
    b.addEventListener("click", () => handlers.onDiscard?.(parseInt(b.dataset.discard, 10))));
  eqBox.querySelectorAll("[data-unequip]").forEach((b) =>
    b.addEventListener("click", () => handlers.onUnequip?.(parseInt(b.dataset.unequip, 10))));
}

function invItemHtml(it, gold) {
  const atMax = it.enhance >= it.enhance_max;
  const canAfford = gold >= it.enhance_cost;
  const enhanceInfo = atMax
    ? "（強化上限）"
    : `次: コスト ${it.enhance_cost} 響片 / 成功率 ${it.enhance_rate}%${canAfford ? "" : "（響片不足）"}`;
  return `<div class="inv-item">
    <div class="top">
      <span><span class="rarity-dot ${rarityDotClass(it.rarity)}"></span>
        <b class="${rarityClass(it.rarity)}">${escapeHtml(it.short_name)}</b></span>
      <span class="meta">${itemStatsText(it)}</span>
    </div>
    <div class="sub">強化 +${it.enhance} / +${it.enhance_max}　${enhanceInfo}</div>
    <div class="acts">
      <button class="btn" data-equip="${it.id}">装備</button>
      <button class="btn" data-enhance="${it.id}" ${(atMax || !canAfford) ? "disabled" : ""}>強化</button>
      <button class="btn" data-discard="${it.id}">捨てる</button>
    </div>
  </div>`;
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}
