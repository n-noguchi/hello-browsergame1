"""戦闘計算（純粋関数）。プレイヤー/敵の両方から利用される。

確率処理はすべて rng(random.Random) を経由し、テストで再現可能。
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from . import constants as C
from .entities import Enemy, Player, Stats

CRIT_CHANCE = 0.12
CRIT_MULT = 1.5
LIFESTEAL_RATE = 0.10


@dataclass
class AttackResult:
    hit: bool
    damage: int
    crit: bool
    killed: bool
    lifesteal: int = 0  # 攻撃者が回復した量
    backstab: bool = False  # 背後攻撃か


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def roll_hit(rng: random.Random, acc: int, eva: int) -> bool:
    """命中判定。命中率 = clamp(acc - eva, 5%, 95%)。"""
    chance = _clamp(acc - eva, 5.0, 95.0) / 100.0
    return rng.random() < chance


def roll_crit(rng: random.Random) -> bool:
    return rng.random() < CRIT_CHANCE


def compute_damage(rng: random.Random, atk: int, df: int, crit: bool) -> int:
    """ダメージ = max(1, atk - df)、クリティカルで CRIT_MULT 倍（端数切り上げ）。"""
    base = max(1, atk - df)
    if crit:
        base = -(-base * 3 // 2)  # 切り上げで1.5倍
    return base


def attack(rng: random.Random, attacker_stats: Stats, attacker_specials: list[str],
           defender) -> AttackResult:
    """攻撃を解決する。defender は .stats(Stats) と .hp を持つ Combatant。

    HPの減算・lifesteal回復は呼び出し側で行う（純粋関数を保つため、ここでは結果のみ返す）。
    ただし killed は defender.hp と damage から判定する。
    """
    hit = roll_hit(rng, attacker_stats.acc, defender.stats.eva)
    if not hit:
        return AttackResult(hit=False, damage=0, crit=False, killed=False)
    crit = roll_crit(rng)
    damage = compute_damage(rng, attacker_stats.atk, defender.stats.df, crit)
    killed = damage >= defender.hp
    lifesteal = 0
    if "lifesteal" in attacker_specials and not killed:
        lifesteal = max(1, int(damage * LIFESTEAL_RATE))
    return AttackResult(hit=True, damage=damage, crit=crit, killed=killed,
                        lifesteal=lifesteal)


def _is_backstab(attacker, defender) -> bool:
    """attacker が defender の背後（facing の逆方向の隣接セル）にいれば真。"""
    dfx, dfy = C.DIRECTIONS.get(getattr(defender, "facing", "down"), (0, 0))
    dx, dy = attacker.x - defender.x, attacker.y - defender.y
    return (dx, dy) == (-dfx, -dfy)


def apply_attack(rng: random.Random, attacker, defender) -> AttackResult:
    """attack() を計算し、実際に HP に反映した上で結果を返す。

    背後攻撃の場合: 命中確定 + クリティカル率アップ + ダメージ倍。
    attacker がプレイヤーの場合は lifesteal 回復も適用する。
    attacker/defender は .stats(Stats), .hp を持つこと。
    """
    specials: list[str] = []
    if isinstance(attacker, Player):
        for it in (attacker.weapon, attacker.armor, attacker.accessory):
            if it:
                specials.extend(it.specials)

    if _is_backstab(attacker, defender):
        # 背後攻撃: 命中確定・クリティカル率大幅アップ・ダメージ倍
        crit = rng.random() < (CRIT_CHANCE + C.BACKSTAB_CRIT_BONUS)
        damage = compute_damage(rng, attacker.stats.atk, defender.stats.df, crit)
        damage = -(-damage * 3 // 2)  # x1.5（切り上げ）
        killed = damage >= defender.hp
        lifesteal = 0
        if "lifesteal" in specials and not killed:
            lifesteal = max(1, int(damage * LIFESTEAL_RATE))
        defender.hp -= damage
        if defender.hp < 0:
            defender.hp = 0
        if isinstance(attacker, Player) and lifesteal and not attacker.downed:
            attacker.hp = min(attacker.effective_stats().max_hp, attacker.hp + lifesteal)
        return AttackResult(hit=True, damage=damage, crit=crit, killed=killed,
                            lifesteal=lifesteal, backstab=True)

    res = attack(rng, attacker.stats, specials, defender)
    if res.hit:
        defender.hp -= res.damage
        if defender.hp < 0:
            defender.hp = 0
        if isinstance(attacker, Player) and res.lifesteal and not attacker.downed:
            attacker.hp = min(attacker.effective_stats().max_hp, attacker.hp + res.lifesteal)
    return res
