// キーボード入力 -> 行動

// handlers: { onAction, onEquip, onPotion, onPickup, onDescend, onMode }
export function attachInput(handlers) {
  let attackMode = false;

  const setMode = (m) => {
    attackMode = m;
    handlers.onMode?.(m);
  };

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
      const type = (e.shiftKey || attackMode) ? "attack" : "move";
      handlers.onAction?.({ type, direction: dir });
      return;
    }
    if (key === "f") {
      e.preventDefault();
      setMode(!attackMode);
      return;
    }
    if (key === "q") { e.preventDefault(); handlers.onPotion?.(); return; }
    if (key === "e") { e.preventDefault(); handlers.onPickup?.(); return; }
    if (key === "r") { e.preventDefault(); handlers.onDescend?.(); return; }
    if (/^[1-9]$/.test(key)) {
      e.preventDefault();
      handlers.onEquip?.(parseInt(key, 10) - 1);
      return;
    }
  });

  return { setAttackMode: setMode, isAttackMode: () => attackMode };
}
