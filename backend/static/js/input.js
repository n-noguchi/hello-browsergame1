// キーボード入力 -> 行動
// 方向キーは常に move を送る。移動先に敵がいればサーバー側で攻撃に変換（bump attack）。

// handlers: { onAction, onEquip, onPotion, onPickup, onDescend }
export function attachInput(handlers) {
  window.addEventListener("keydown", (e) => {
    // フォーカスが input/textarea の時は無視
    const tag = (e.target.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea") return;

    const key = e.key.toLowerCase();

    let dir = null;
    if (key === "arrowup" || key === "w") dir = "up";
    else if (key === "arrowdown" || key === "s") dir = "down";
    else if (key === "arrowleft" || key === "a") dir = "left";
    else if (key === "arrowright" || key === "d") dir = "right";

    if (dir) {
      e.preventDefault();
      // 敵がいればサーバーが攻撃へ変換する。常に move を送る。
      handlers.onAction?.({ type: "move", direction: dir });
      return;
    }
    if (key === " " || key === "space") { e.preventDefault(); handlers.onRanged?.(); return; }
    if (key === "q") { e.preventDefault(); handlers.onPotion?.(); return; }
    if (key === "e") { e.preventDefault(); handlers.onPickup?.(); return; }
    if (key === "r") { e.preventDefault(); handlers.onDescend?.(); return; }
    if (/^[1-9]$/.test(key)) {
      e.preventDefault();
      handlers.onEquip?.(parseInt(key, 10) - 1);
      return;
    }
  });
}
