"""戦闘参加者（プレイヤー・敵）のデータ構造。

設計方針:
- Stats は装備なし・成長込みの実効ステータスを表す。
- Player は装備込みで effective_stats() を計算する。
- Enemy は生成時に固定 stats を持つ。
- 循環参照を避けるため Player/Enemy を1ファイルにまとめる。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from . import constants as C
from .items import Item


@dataclass
class Stats:
    """実効ステータス。"""

    max_hp: int = 1
    atk: int = 0
    df: int = 0
    spd: int = 0
    acc: int = 0  # 命中 %
    eva: int = 0  # 回避 %


def base_player_stats(level: int) -> Stats:
    """レベルに応じた素のプレイヤーステータス（装備なし）。"""
    growth = level - 1
    return Stats(
        max_hp=C.BASE_PLAYER_MAX_HP + growth * 8,
        atk=C.BASE_PLAYER_ATK + growth * 2,
        df=C.BASE_PLAYER_DEF + growth,
        spd=C.BASE_PLAYER_SPD,
        acc=C.BASE_PLAYER_ACC,
        eva=C.BASE_PLAYER_EVA,
    )


@dataclass
class Player:
    """協力プレイの参加者（潜り手）。"""

    # 識別
    sub: str          # Keycloak subject (ユーザー一意ID)
    name: str         # 表示名
    # 位置
    x: int = 0
    y: int = 0
    # 状態
    hp: int = C.BASE_PLAYER_MAX_HP
    level: int = 1
    xp: int = 0
    gold: int = 0
    downed: bool = False  # 戦闘不能
    potions: int = 3  # 回復薬（消耗品）
    facing: str = "down"  # 向き (up/down/left/right)
    # 装備
    weapon: Optional[Item] = None
    armor: Optional[Item] = None
    accessory: Optional[Item] = None
    # 所持（フロア内で拾ったもの）。永続化はインベントリ層で別途。
    picked: list[Item] = field(default_factory=list)

    def effective_stats(self) -> Stats:
        """ベース(成長) + 装備ボーナスの実効ステータス。"""
        base = base_player_stats(self.level)
        atk = base.atk
        df = base.df
        max_hp = base.max_hp
        spd = base.spd
        acc = base.acc
        eva = base.eva
        for it in (self.weapon, self.armor, self.accessory):
            if it is None:
                continue
            atk += it.total("atk")
            df += it.total("df")
            max_hp += it.total("max_hp")
            spd += it.total("spd")
            acc += it.total("acc")
            eva += it.total("eva")
        return Stats(max_hp=max_hp, atk=max(0, atk), df=max(0, df),
                     spd=max(0, spd), acc=acc, eva=eva)

    @property
    def stats(self) -> Stats:
        """combat 統一インターフェース用（= effective_stats）。"""
        return self.effective_stats()

    def equip(self, item: Item) -> Optional[Item]:
        """装備を付け替え、外した旧装備を返す（拾ったものに戻す）。"""
        slot = item.base.slot
        old: Optional[Item] = None
        if slot == "weapon":
            old, self.weapon = self.weapon, item
        elif slot == "armor":
            old, self.armor = self.armor, item
        elif slot == "accessory":
            old, self.accessory = self.accessory, item
        if old is not None:
            self.picked.append(old)
        # HP 上限が変わっても現在HPは据え置き（回復しない）
        self.hp = min(self.hp, self.effective_stats().max_hp)
        return old

    def gain_xp(self, amount: int) -> int:
        """経験値加算。レベルアップ回数を返す。"""
        self.xp += amount
        ups = 0
        while self.xp >= C.xp_for_level(self.level + 1):
            self.level += 1
            ups += 1
        if ups:
            # レベルアップで全回復
            self.hp = self.effective_stats().max_hp
            self.downed = False
        return ups

    def to_dict(self) -> dict:
        s = self.effective_stats()
        return {
            "sub": self.sub,
            "name": self.name,
            "x": self.x,
            "y": self.y,
            "hp": self.hp,
            "level": self.level,
            "xp": self.xp,
            "xp_next": C.xp_for_level(self.level + 1),
            "gold": self.gold,
            "downed": self.downed,
            "potions": self.potions,
            "facing": self.facing,
            "stats": {
                "max_hp": s.max_hp, "atk": s.atk, "df": s.df,
                "spd": s.spd, "acc": s.acc, "eva": s.eva,
            },
            "equipped": {
                "weapon": self.weapon.to_dict() if self.weapon else None,
                "armor": self.armor.to_dict() if self.armor else None,
                "accessory": self.accessory.to_dict() if self.accessory else None,
            },
            "picked": [it.to_dict() for it in self.picked],
        }


@dataclass
class Enemy:
    """残響（敵）。"""

    id: str
    name: str
    x: int
    y: int
    hp: int
    stats: Stats
    xp_reward: int
    gold_reward: int
    drop_rate: float = 0.15
    alerted: bool = False  # プレイヤーの視界に入り察知状態になったか
    facing: str = "down"  # 向き (up/down/left/right)

    @property
    def max_hp(self) -> int:
        return self.stats.max_hp

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "x": self.x,
            "y": self.y,
            "hp": self.hp,
            "max_hp": self.stats.max_hp,
            "atk": self.stats.atk,
            "df": self.stats.df,
            "alerted": self.alerted,
            "facing": self.facing,
        }


# ---- 敵テンプレート（階層でスケーリング） ----
@dataclass(frozen=True)
class EnemyTemplate:
    name: str
    hp: int
    atk: int
    df: int
    spd: int
    acc: int
    eva: int
    xp: int
    gold: int
    drop_rate: float


_ENEMY_TEMPLATES: list[EnemyTemplate] = [
    EnemyTemplate("響鼠", hp=8, atk=3, df=0, spd=8, acc=85, eva=10, xp=6, gold=3, drop_rate=0.10),
    EnemyTemplate("残響蝙蝠", hp=7, atk=4, df=0, spd=14, acc=80, eva=20, xp=8, gold=2, drop_rate=0.10),
    EnemyTemplate("腐食骸骨", hp=14, atk=6, df=2, spd=6, acc=80, eva=5, xp=12, gold=6, drop_rate=0.15),
    EnemyTemplate("影狼", hp=16, atk=8, df=1, spd=12, acc=88, eva=15, xp=16, gold=5, drop_rate=0.18),
    EnemyTemplate("石巨人", hp=40, atk=9, df=6, spd=4, acc=70, eva=2, xp=30, gold=15, drop_rate=0.30),
    EnemyTemplate("残響術師", hp=20, atk=12, df=1, spd=9, acc=90, eva=8, xp=28, gold=12, drop_rate=0.25),
]


def make_enemy(rng, template: EnemyTemplate, floor: int, x: int, y: int, idx: int) -> Enemy:
    """テンプレートを階層倍率でスケーリングして敵を生成する。"""
    scale = 1.0 + (floor - 1) * 0.15
    hp = int(template.hp * scale)
    atk = max(1, int(template.atk * scale))
    df = max(0, int(template.df * scale))
    spd = template.spd
    acc = min(99, template.acc)
    eva = min(60, template.eva)
    stats = Stats(max_hp=hp, atk=atk, df=df, spd=spd, acc=acc, eva=eva)
    return Enemy(
        id=f"e{idx}",
        name=template.name,
        x=x, y=y,
        hp=hp,
        stats=stats,
        xp_reward=int(template.xp * scale),
        gold_reward=int(template.gold * scale),
        drop_rate=template.drop_rate,
    )


def pick_enemy_template(rng, floor: int) -> EnemyTemplate:
    """階層に応じたテンプレートを抽出。深層ほど上位テンプレートを混ぜる。"""
    n = len(_ENEMY_TEMPLATES)
    # 浅層は前半、深層は後半寄り
    offset = min(n - 1, max(0, (floor - 1) // 3))
    end = min(n, offset + 3)
    return rng.choice(_ENEMY_TEMPLATES[offset:end])
