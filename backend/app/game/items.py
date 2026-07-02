"""遺物（装備アイテム）の定義・生成。

ハクスラの中核: ベース性能 + ランダムアフィックスで個体差を生む。
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Optional

from . import constants as C


# ---- ベース遺物定義 ----
@dataclass(frozen=True)
class ItemBase:
    """遺物の「種類」定義（不変マスタ）。"""

    id: str
    name: str
    slot: str  # weapon / armor / accessory
    atk: int = 0
    df: int = 0  # 'def' は予約語回避
    max_hp: int = 0
    spd: int = 0
    acc: int = 0
    eva: int = 0
    ranged: bool = False  # 遠距離武器（弓）なら True


# 武器・防具・装身具のベース定義（ID -> ItemBase）
_ITEM_BASES: dict[str, ItemBase] = {
    b.id: b for b in [
        # --- 武器 ---
        ItemBase("w_dagger", "短剣", "weapon", atk=4),
        ItemBase("w_sword", "剣", "weapon", atk=6),
        ItemBase("w_axe", "斧", "weapon", atk=8, spd=-1),
        ItemBase("w_spear", "槍", "weapon", atk=7, acc=3),
        ItemBase("w_greatsword", "大剣", "weapon", atk=11, spd=-2),
        ItemBase("w_bow", "弓", "weapon", atk=6, acc=8, ranged=True),
        # --- 防具 ---
        ItemBase("a_cloth", "布の服", "armor", df=2),
        ItemBase("a_leather", "革鎧", "armor", df=4),
        ItemBase("a_chain", "鎖帷子", "armor", df=6, spd=-1),
        ItemBase("a_plate", "板金鎧", "armor", df=9, spd=-2),
        # --- 装身具 ---
        ItemBase("c_ring", "指輪", "accessory", max_hp=5),
        ItemBase("c_amulet", "首飾り", "accessory", max_hp=8, df=1),
        ItemBase("c_cape", "外套", "accessory", eva=5, spd=1),
        ItemBase("c_charm", "魔除け", "accessory", acc=6, max_hp=3),
    ]
}


# ---- アフィックス ----
@dataclass(frozen=True)
class AffixDef:
    """アフィックス（接辞）の定義。"""

    name: str         # 日本語接辞名「鋭い」
    stat: str         # 適用先ステータスキー
    min: int          # 最小値
    max: int          # 最大値
    special: Optional[str] = None  # 特殊効果キー（"lifesteal" 等）


# stat キー: atk, df, max_hp, spd, acc, eva
_AFFIXES: list[AffixDef] = [
    AffixDef("鋭い", "atk", 1, 3),
    AffixDef("殺傷の", "atk", 3, 6),
    AffixDef("頑丈な", "df", 1, 3),
    AffixDef("守護の", "df", 3, 6),
    AffixDef("丈夫な", "max_hp", 5, 12),
    AffixDef("活力の", "max_hp", 12, 25),
    AffixDef("素早い", "spd", 1, 3),
    AffixDef("疾風の", "spd", 3, 5),
    AffixDef("命中の", "acc", 3, 8),
    AffixDef("回避の", "eva", 3, 8),
    AffixDef("吸血の", "atk", 1, 2, special="lifesteal"),
]


# ---- 生成済み遺物インスタンス ----
@dataclass
class Item:
    """生成済みの遺物（個体）。装備可能・ボーナス集計済み。

    affix_values / specials は generate_item() で生成時に埋められる。
    enhance（強化値）は 0 以上。total() に強化倍率が乗る。
    """

    base: ItemBase
    rarity: str
    affixes: list[AffixDef]
    affix_values: dict[str, int] = field(default_factory=dict)
    specials: list[str] = field(default_factory=list)
    enhance: int = 0

    @property
    def name(self) -> str:
        """表示名 = 接辞 + ベース名 (+強化値)。"""
        prefix = self.affixes[0].name if self.affixes else ""
        base = f"{prefix}{self.base.name}" if prefix else self.base.name
        if self.enhance > 0:
            base += f" +{self.enhance}"
        return base

    @property
    def display_name(self) -> str:
        return f"[{C.RARITY_LABEL_JA[self.rarity]}] {self.name}"

    def raw(self, stat: str) -> int:
        """強化抜きの素の値（ベース + アフィックス）。"""
        base_val = getattr(self.base, stat, 0) or 0
        return base_val + self.affix_values.get(stat, 0)

    def total(self, stat: str) -> int:
        """実効値 = (ベース + アフィックス) × 強化倍率。"""
        raw = self.raw(stat)
        if raw <= 0:
            return 0
        return int(raw * (1 + self.enhance * C.ENHANCE_RATE))

    def to_dict(self) -> dict:
        return {
            "base_id": self.base.id,
            "name": self.display_name,
            "short_name": self.name,
            "slot": self.base.slot,
            "rarity": self.rarity,
            "enhance": self.enhance,
            "enhance_max": C.enhance_max(self.rarity),
            "enhance_cost": C.enhance_cost(self.rarity, self.enhance),
            "enhance_rate": C.enhance_success_rate(self.enhance),
            "atk": self.total("atk"),
            "df": self.total("df"),
            "max_hp": self.total("max_hp"),
            "spd": self.total("spd"),
            "acc": self.total("acc"),
            "eva": self.total("eva"),
            "specials": list(self.specials),
            "affixes": [{"name": a.name, "stat": a.stat, "value": self.affix_values.get(a.stat, 0)} for a in self.affixes],
        }


def try_enhance(rng: random.Random, item: Item, gold: int) -> dict:
    """遺物の強化を1回試行する。

    gold は所持響片。成功で item.enhance+1、失敗で -1（0未満にならない）。
    レスポンスに成功/失敗・前後値・コスト・成功率を含む。呼び出し側で gold を減らすこと。
    """
    rarity = item.rarity
    cur = item.enhance
    mx = C.enhance_max(rarity)
    if cur >= mx:
        return {"ok": False, "reason": "max"}
    cost = C.enhance_cost(rarity, cur)
    if gold < cost:
        return {"ok": False, "reason": "no_gold"}
    rate = C.enhance_success_rate(cur)
    success = (rng.random() * 100) < rate
    before = cur
    if success:
        item.enhance += 1
    else:
        item.enhance = max(0, item.enhance - 1)
    return {
        "ok": True,
        "success": success,
        "before": before,
        "after": item.enhance,
        "cost": cost,
        "rate": rate,
        "max": mx,
    }


# ---- 生成関数 ----
def roll_rarity(rng: random.Random, luck: float = 0.0) -> str:
    """レアリティを抽選。luck が高いほど高レアが出やすい（将来拡張）。"""
    weights = list(C.RARITY_WEIGHTS)
    # luck > 0 で高レア寄り（legendary を増やす）
    if luck > 0:
        weights[-1] = int(weights[-1] * (1 + luck))
        weights[-2] = int(weights[-2] * (1 + luck * 0.5))
    return rng.choices(C.RARITIES, weights=weights, k=1)[0]


def generate_item(rng: random.Random, floor: int, slot: Optional[str] = None,
                  forced_rarity: Optional[str] = None, luck: float = 0.0) -> Item:
    """遺物を1個生成する。

    floor: 階層が深いほど強いベースが出やすい（簡易的にスロット内で重み付け）。
    """
    # スロット決定
    if slot is None:
        slot = rng.choice(C.SLOTS)
    candidates = [b for b in _ITEM_BASES.values() if b.slot == slot]
    base = rng.choice(candidates)

    rarity = forced_rarity or roll_rarity(rng, luck=luck)
    n_affix = C.RARITY_AFFIX_COUNT[rarity]
    affixes: list[AffixDef] = []
    if n_affix > 0:
        pool = list(_AFFIXES)
        rng.shuffle(pool)
        for a in pool[:n_affix]:
            affixes.append(a)

    # アフィックス値を固定生成（post_init で再計算されないよう明示）
    mult = C.RARITY_MULTIPLIER.get(rarity, 1.0)
    affix_values: dict[str, int] = {}
    specials: list[str] = []
    for a in affixes:
        raw = rng.randint(a.min, a.max)
        v = max(1, int(round(raw * mult)))
        affix_values[a.stat] = affix_values.get(a.stat, 0) + v
        if a.special and a.special not in specials:
            specials.append(a.special)

    item = Item(base=base, rarity=rarity, affixes=affixes,
                affix_values=affix_values, specials=specials)
    return item


def get_base(base_id: str) -> ItemBase:
    return _ITEM_BASES[base_id]
