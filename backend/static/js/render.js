// Canvas 描画: タイル + スプライト画像（キャラ/モンスター/遺物）

export const TS = 32; // タイルサイズ(px) = スプライトサイズ

const C_FOG = "#050608";
const C_WALL = "#2a2f3a";
const C_FLOOR = "#1a1d24";
const C_FLOOR_EDGE = "#23272f";
const C_STAIRS = "#3b2f5a";
const C_CHEST = "#5a4a2a";

const C_ME = "#9ece6a";
const C_ALLY = "#7aa2f7";
const C_ENEMY = "#f7768e";
const C_ITEM = "#e0af68";

// ---- スプライト画像 ----
const IMAGE_PATHS = {
  player_self: "/static/assets/player_self.png",
  player_ally: "/static/assets/player_ally.png",
  echo_rat: "/static/assets/echo_rat.png",
  echo_bat: "/static/assets/echo_bat.png",
  skeleton: "/static/assets/skeleton.png",
  shadow_wolf: "/static/assets/shadow_wolf.png",
  stone_golem: "/static/assets/stone_golem.png",
  echo_mage: "/static/assets/echo_mage.png",
  relic: "/static/assets/relic.png",
};

const IMG = {};
let _preloadStarted = false;

/** スプライトを先読みする。二重呼び出し无害。 */
export function preloadImages(onReady) {
  if (!_preloadStarted) {
    _preloadStarted = true;
    const keys = Object.keys(IMAGE_PATHS);
    let loaded = 0;
    keys.forEach((k) => {
      const img = new Image();
      const done = () => {
        loaded += 1;
        if (loaded >= keys.length && onReady) onReady();
      };
      img.onload = done;
      img.onerror = done;
      img.src = IMAGE_PATHS[k];
      IMG[k] = img;
    });
  } else if (onReady) {
    onReady();
  }
}

/** 敵の日本語名 -> スプライトキー。 */
const ENEMY_IMG = {
  "響鼠": "echo_rat",
  "残響蝙蝠": "echo_bat",
  "腐食骸骨": "skeleton",
  "影狼": "shadow_wolf",
  "石巨人": "stone_golem",
  "残響術師": "echo_mage",
};

function drawSprite(ctx, key, x, y, alpha = 1, facing = "down") {
  const img = IMG[key];
  if (img && img.complete && img.naturalWidth > 0) {
    ctx.globalAlpha = alpha;
    if (facing === "left") {
      // 左向きは水平反転して描画
      ctx.save();
      ctx.translate((x + 1) * TS, 0);
      ctx.scale(-1, 1);
      ctx.drawImage(img, 0, y * TS, TS, TS);
      ctx.restore();
    } else {
      ctx.drawImage(img, x * TS, y * TS, TS, TS);
    }
    ctx.globalAlpha = 1;
    return true;
  }
  return false;
}

export function drawGame(ctx, game) {
  if (!game) return;
  const { tiles, width, height } = game;
  const cw = width * TS;
  const ch = height * TS;
  if (ctx.canvas.width !== cw) ctx.canvas.width = cw;
  if (ctx.canvas.height !== ch) ctx.canvas.height = ch;
  ctx.clearRect(0, 0, cw, ch);
  ctx.font = `${TS - 10}px "Segoe UI", monospace`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";

  // タイル
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      drawTile(ctx, x, y, tiles[y][x]);
    }
  }

  // 床の遺物
  for (const fi of (game.floor_items || [])) {
    if (!drawSprite(ctx, "relic", fi.x, fi.y)) {
      drawChar(ctx, fi.x, fi.y, "◆", C_ITEM);
    }
  }

  // 敵
  for (const e of (game.enemies || [])) {
    drawEnemy(ctx, e);
  }

  // プレイヤー（自分を最後に描画して手前に）
  const others = (game.players || []).filter((p) => p.sub !== game.viewer);
  const me = (game.players || []).find((p) => p.sub === game.viewer);
  for (const p of others) drawPlayer(ctx, p, false);
  if (me) drawPlayer(ctx, me, true);
}

function drawTile(ctx, x, y, t) {
  const px = x * TS;
  const py = y * TS;
  if (t === -1) {
    ctx.fillStyle = C_FOG;
    ctx.fillRect(px, py, TS, TS);
    return;
  }
  // +10 は「踏破済みだが視界外」→ 薄く描画
  const dim = t >= 10;
  const tt = dim ? t - 10 : t;
  ctx.globalAlpha = dim ? 0.35 : 1.0;
  ctx.fillStyle = C_FLOOR;
  ctx.fillRect(px, py, TS, TS);
  ctx.fillStyle = C_FLOOR_EDGE;
  ctx.fillRect(px + TS / 2 - 1, py + TS / 2 - 1, 2, 2);

  if (tt === 0) {
    ctx.fillStyle = C_WALL;
    ctx.fillRect(px, py, TS, TS);
    ctx.fillStyle = "#353c4a";
    ctx.fillRect(px, py, TS, 2);
  } else if (tt === 2) {
    ctx.fillStyle = C_STAIRS;
    ctx.fillRect(px, py, TS, TS);
    drawChar(ctx, x, y, ">", "#cdb4ff");
  } else if (tt === 3) {
    ctx.fillStyle = C_CHEST;
    ctx.fillRect(px, py, TS, TS);
    drawChar(ctx, x, y, "□", "#ffe08a");
  }
  ctx.globalAlpha = 1.0;
}

function drawChar(ctx, x, y, ch, color) {
  ctx.fillStyle = color;
  ctx.fillText(ch, x * TS + TS / 2, y * TS + TS / 2 + 1);
}

function drawPlayer(ctx, p, isMe) {
  const key = isMe ? "player_self" : "player_ally";
  const alpha = p.downed ? 0.4 : 1;
  if (!drawSprite(ctx, key, p.x, p.y, alpha, p.facing)) {
    // フォールバック: 文字
    drawChar(ctx, p.x, p.y, "@", p.downed ? "#555" : (isMe ? C_ME : C_ALLY));
  }
  if (!p.downed) {
    drawBar(ctx, p.x, p.y, p.hp / p.stats.max_hp, isMe ? C_ME : C_ALLY);
  }
}

function drawEnemy(ctx, e) {
  const key = ENEMY_IMG[e.name] || "echo_rat";
  if (!drawSprite(ctx, key, e.x, e.y, 1, e.facing)) {
    drawChar(ctx, e.x, e.y, enemyGlyph(e.name), C_ENEMY);
  }
  drawBar(ctx, e.x, e.y, e.hp / e.max_hp, C_ENEMY);
}

function drawBar(ctx, x, y, ratio, color) {
  const w = TS - 6;
  const px = x * TS + 3;
  const py = y * TS + 2;
  ctx.fillStyle = "rgba(0,0,0,.6)";
  ctx.fillRect(px, py, w, 3);
  ctx.fillStyle = color;
  ctx.fillRect(px, py, Math.max(0, w * Math.min(1, ratio)), 3);
}

function enemyGlyph(name) {
  const map = {
    "響鼠": "r", "残響蝙蝠": "b", "腐食骸骨": "S",
    "影狼": "w", "石巨人": "G", "残響術師": "M",
  };
  return map[name] || "?";
}

// レアリティ -> CSS クラス/色
export function rarityClass(r) {
  return `r-${r}`;
}
export function rarityDotClass(r) {
  return `dot-${r}`;
}
