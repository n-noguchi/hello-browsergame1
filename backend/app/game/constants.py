"""ゲーム全体で共有する定数・列挙体。"""

from __future__ import annotations

from enum import IntEnum


class Tile(IntEnum):
    """タイル種別。"""

    WALL = 0
    FLOOR = 1
    STAIRS_DOWN = 2
    CHEST = 3


class Rarity(str):
    """遺物のレアリティ（文字列Enum的に扱う）。"""


RARITIES = ("common", "rare", "epic", "legendary")
RARITY_WEIGHTS = (60, 25, 12, 3)  # ドロップ時の重み（合計100）
RARITY_AFFIX_COUNT = {"common": 0, "rare": 1, "epic": 2, "legendary": 3}
RARITY_MULTIPLIER = {"common": 1.0, "rare": 1.3, "epic": 1.7, "legendary": 2.3}
RARITY_LABEL_JA = {
    "common": "通常",
    "rare": "希少",
    "epic": "英雄",
    "legendary": "伝説",
}


class Slot(str):
    """装備スロット。"""


SLOTS = ("weapon", "armor", "accessory")

# 移動方向（dx, dy）。y は下方向が正。
DIRECTIONS = {
    "up": (0, -1),
    "down": (0, 1),
    "left": (-1, 0),
    "right": (1, 0),
}
DIRECTION_KEYS = list(DIRECTIONS.keys())

# プレイヤー視界半径（マンハッタン距離ではなくチビビウス実装は重いので半径ベース）
VISION_RADIUS = 5

# ---- 向き・背後 ----
BACKSTAB_MULT = 1.5        # 背後攻撃のダメージ倍率
BACKSTAB_CRIT_BONUS = 0.48 # 背後攻撃時のクリティカル率上乗せ（通常12% → 背後60%）
ENEMY_FOV_RADIUS = 5       # 敵の前方視野の長さ
ENEMY_FOV_HALF_WIDTH = 1   # 敵の前方視野の左右幅（±これ → 幅3セル）

# ---- 遠距離攻撃（弓） ----
RANGED_RANGE = 6           # 矢の最大射程（マス）
RANGED_FALLOFF = 0.10      # 1マス毎の威力減衰率
RANGED_MIN_MULT = 0.30     # 減衰下限（最低でも30%の威力）

# Co-op ルームの定員
MAX_PLAYERS_PER_ROOM = 4

# 基礎成長設定
BASE_PLAYER_MAX_HP = 30
BASE_PLAYER_ATK = 6
BASE_PLAYER_DEF = 2
BASE_PLAYER_SPD = 10
BASE_PLAYER_ACC = 90  # %
BASE_PLAYER_EVA = 8   # %

# レベルアップに必要な経験値（次の式: xp_for_level(n) 参照）
XP_BASE = 20
XP_GROWTH = 1.5


def xp_for_level(level: int) -> int:
    """指定レベルに到達するために必要な累計経験値を返す（level>=2）。"""
    if level <= 1:
        return 0
    total = 0
    for n in range(1, level):
        total += int(XP_BASE * (XP_GROWTH ** (n - 1)))
    return total


def level_from_xp(xp: int) -> int:
    """経験値から現在のレベルを計算する。"""
    level = 1
    while xp >= xp_for_level(level + 1):
        level += 1
    return level


# ============================================================================
# 強化（響刻）システム
# ============================================================================
ENHANCE_RATE = 0.08            # 強化値1毎の性能倍率（+8%/+1）
ENHANCE_BASE_COST = 50         # 強化コスト基準値（響片）
ENHANCE_MIN_RATE = 15          # 最低成功率（%）

# レアリティ毎の強化上限
ENHANCE_MAX = {"common": 3, "rare": 5, "epic": 7, "legendary": 10}
# レアリティ毎のコスト係数
ENHANCE_COST_FACTOR = {"common": 1, "rare": 2, "epic": 4, "legendary": 7}


def enhance_max(rarity: str) -> int:
    return ENHANCE_MAX.get(rarity, 0)


def enhance_cost(rarity: str, current_enhance: int) -> int:
    """強化1回の響片コスト。"""
    return ENHANCE_BASE_COST * (current_enhance + 1) * ENHANCE_COST_FACTOR.get(rarity, 1)


def enhance_success_rate(current_enhance: int) -> int:
    """成功率（%）。強化値が進むほど下がる。"""
    return max(ENHANCE_MIN_RATE, 100 - current_enhance * 12)

