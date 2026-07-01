"""ドット絵スプライトを生成して PNG として出力する。

16x16 のピクセルアート（文字列パターン）→ 32x32（2倍拡大・最近傍）で保存。
実行:  python scripts/generate_sprites.py
出力:  backend/static/assets/*.png
"""

from __future__ import annotations

import os
from PIL import Image

# ---- 共通パレット（文字 -> RGBA） ----
PAL: dict[str, tuple[int, int, int, int]] = {
    ".": (0, 0, 0, 0),        # 透明
    "k": (20, 18, 26, 255),   # 輪郭 黒
    "w": (240, 240, 235, 255),# 白（骨）
    "s": (232, 188, 144, 255),# 肌
    "h": (92, 60, 38, 255),   # 髪茶
    "g": (58, 138, 64, 255),  # 緑服（自分）
    "G": (36, 92, 44, 255),   # 暗緑
    "b": (58, 96, 186, 255),  # 青服（味方）
    "B": (36, 60, 120, 255),  # 暗青
    "r": (204, 64, 64, 255),  # 赤
    "R": (168, 36, 36, 255),  # 暗赤（目）
    "y": (224, 184, 64, 255), # 黄
    "o": (208, 128, 56, 255), # オレンジ（靴）
    "p": (148, 84, 176, 255), # 紫
    "P": (96, 48, 128, 255),  # 暗紫
    "m": (138, 130, 122, 255),# 灰（鼠・岩）
    "M": (78, 74, 70, 255),   # 暗灰
    "l": (176, 170, 162, 255),# 明灰（巨人）
    "a": (190, 190, 200, 255),# 銀（剣）
    "f": (240, 230, 210, 255),# 牙（明）
    "c": (184, 138, 74, 255), # 杖（木）
    "C": (40, 40, 48, 255),   # ベルト暗
}

# ---- スプライトパターン（16x16） ----
PATTERNS: dict[str, list[str]] = {
    # プレイヤー（自分・緑の冒険者）
    "player_self": [
        "................",
        ".....hhhhh......",
        "....hhhhhhh.....",
        "...hsssssssh....",
        "...sssssssss....",
        "...swkssswks....",
        "...sssssssss....",
        "....sssssss.....",
        "...CCCCCCCCC....",
        "..gggggggggg....",
        ".gggggggggggg...",
        ".gggggggggggg...",
        "..GG..gg..GG....",
        "..GG..GG.GG.....",
        "..oo..oo.oo.....",
        "................",
    ],
    # プレイヤー（味方・青）
    "player_ally": [
        "................",
        ".....hhhhh......",
        "....hhhhhhh.....",
        "...hsssssssh....",
        "...sssssssss....",
        "...swkssswks....",
        "...sssssssss....",
        "....sssssss.....",
        "...CCCCCCCCC....",
        "..bbbbbbbbbb....",
        ".bbbbbbbbbbbb...",
        ".bbbbbbbbbbbb...",
        "..BB..bb..BB....",
        "..BB..BB.BB.....",
        "..oo..oo.oo.....",
        "................",
    ],
    # 響鼠（ネズミ）
    "echo_rat": [
        "................",
        "....m....m......",
        "...mmm..mmm.....",
        "...mmmmmmmm.....",
        "..mmmRmmRmmm....",
        "..mmmmmmmmmm....",
        "..mmmpppppmm....",
        "..mmmmppppmm....",
        "..mmmmmmmmmm....",
        "...mmmmmmmm.....",
        "....mm..mm......",
        "....m....m......",
        "....m....mm.....",
        ".....m....m.....",
        "................",
        "................",
    ],
    # 残響蝙蝠
    "echo_bat": [
        "................",
        ".PP........PP...",
        "PPPP......PPPP..",
        "PPPPP....PPPPP..",
        "PPPPPPPPPPPPP...",
        ".PPPPPPPPPPP....",
        "..ppppppppp.....",
        "..pRpppppRp.....",
        "...ppppppp......",
        "....ppppp.......",
        ".....ppp........",
        "....p.p.p.......",
        "................",
        "................",
        "................",
        "................",
    ],
    # 腐食骸骨（剣持ち）
    "skeleton": [
        "................",
        "....wwwwww......",
        "...wwwwwwww.....",
        "...wkwwwwkw.....",
        "...wwwwwwww.....",
        "....wwwwww......",
        ".....yyyy.......",
        "....y.y.y.y.....",
        "...yyyyyyyy.....",
        "....y.y.y.y.....",
        "...a............",
        "..aa.a.a.a......",
        ".aaa.a.a.a......",
        "..a..a.a.a......",
        ".....a.a.a......",
        "................",
    ],
    # 影狼
    "shadow_wolf": [
        "................",
        "....MM..MM......",
        "...MMMMMMMM.....",
        "..MMMMMMMMMM....",
        "..MMMMMMMMMM....",
        "..MRMMRRMMMR....",
        "..MMffffffMM....",
        "..MMfkfkfkMM....",
        "..MMMfffffMM....",
        "...MMMMMMMM.....",
        "....MM..MM......",
        "....M....M......",
        "...k......k.....",
        "...M......M.....",
        "................",
        "................",
    ],
    # 石巨人
    "stone_golem": [
        "...llllllllll...",
        "..llllllllllll..",
        "..lMMllllllMMl..",
        "..llllyyyyllll..",
        "..llllyyyyllll..",
        "..llllllllllll..",
        "..lMMMMMMMMMMl..",
        "..llllllllllll..",
        ".llllllllllllll.",
        ".llllllllllllll.",
        ".llllllllllllll.",
        ".ll.kk.ll.kk.ll.",
        ".ll.kk.ll.kk.ll.",
        "..MM.MM.MM.MM...",
        "................",
        "................",
    ],
    # 残響術師（杖）
    "echo_mage": [
        "................",
        "......ppp.......",
        ".....pPPPp......",
        "....pPPyyPPp....",
        "....pPPyyPPp....",
        ".....pPPPPp.....",
        "....ppppppp.....",
        "...ppppppppp....",
        "..ppppppppppp...",
        ".ppppppppppppp..",
        ".pppppppppppppc.",
        "..ppppppppppp.c.",
        "...ppppppppp..c.",
        "....ppp.p.....k.",
        "..............k.",
        "................",
    ],
    # 床の遺物（宝石）
    "relic": [
        "................",
        "................",
        "................",
        ".....kkkkk......",
        "....kyyyyyk.....",
        "...kyyyyyyyk....",
        "...yyyyyyyyy....",
        "...yyyyyyyyy....",
        "...yyyyyyyyy....",
        "....yyyyyyy.....",
        ".....yyyyy......",
        "......yyy.......",
        ".......y........",
        "................",
        "................",
        "................",
    ],
}


def render(pattern: list[str], scale: int = 2) -> Image.Image:
    h = len(pattern)
    w = len(pattern[0]) if h else 0
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = img.load()
    for y, row in enumerate(pattern):
        for x, ch in enumerate(row):
            color = PAL.get(ch)
            if color is None:
                continue
            px[x, y] = color
    if scale != 1:
        img = img.resize((w * scale, h * scale), Image.NEAREST)
    return img


def main() -> None:
    out_dir = os.path.join(os.path.dirname(__file__), "..", "backend", "static", "assets")
    out_dir = os.path.abspath(out_dir)
    os.makedirs(out_dir, exist_ok=True)
    for name, pattern in PATTERNS.items():
        img = render(pattern, scale=2)
        path = os.path.join(out_dir, f"{name}.png")
        img.save(path)
        print(f"  wrote {path} ({img.size[0]}x{img.size[1]})")
    print(f"\n生成完了: {len(PATTERNS)} スプライト -> {out_dir}")


if __name__ == "__main__":
    main()
