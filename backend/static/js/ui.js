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

export function updateEquipPanel(game) {
  const me = (game.players || []).find((p) => p.sub === game.viewer);
  const box = $("equip-panel");
  if (!me) { box.innerHTML = ""; return; }
  const eq = me.equipped || {};
  box.innerHTML = `
    <h3>装備</h3>
    ${equipLine("武器", eq.weapon)}
    ${equipLine("防具", eq.armor)}
    ${equipLine("装身具", eq.accessory)}
    <div class="stat-row"><span>回復薬</span><span>${me.potions}</span></div>
  `;
}

function equipLine(label, it) {
  if (!it) {
    return `<div class="stat-row"><span>${label}</span><span class="muted">—</span></div>`;
  }
  const stats = itemStatsText(it);
  return `<div class="stat-row"><span>${label}</span>
    <span class="${rarityClass(it.rarity)}">${escapeHtml(it.name)} ${stats}</span></div>`;
}

export function updateInvPanel(game, onEquip) {
  const me = (game.players || []).find((p) => p.sub === game.viewer);
  const box = $("inv-panel");
  if (!me) { box.innerHTML = ""; return; }
  const items = me.picked || [];
  if (!items.length) {
    box.innerHTML = "<h3>所持品</h3><p class='hint'>なし（拾った遺物が並びます。クリックで装備）</p>";
    return;
  }
  box.innerHTML = "<h3>所持品</h3>" + items.map((it, i) => `
    <div class="item" data-i="${i}">
      <span><span class="rarity-dot ${rarityDotClass(it.rarity)}"></span>
      <span class="${rarityClass(it.rarity)}">${escapeHtml(it.name)}</span></span>
      <span class="muted">${itemStatsText(it)}</span>
    </div>`).join("");
  box.querySelectorAll(".item").forEach((node) => {
    node.addEventListener("click", () => onEquip(parseInt(node.dataset.i, 10)));
  });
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

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}
