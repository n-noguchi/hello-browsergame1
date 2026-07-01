"""永続化サービス: DB モデルとゲーム内 Player オブジェクトの相互変換。"""

from __future__ import annotations

import json
from typing import Optional

from sqlalchemy.orm import Session

from .game import constants as C
from .game.entities import Player
from .game.items import AffixDef, Item, get_base
from .models import Character, OwnedItem, User


# ---- 変換ヘルパ ----
def owned_to_item(owned: OwnedItem) -> Item:
    base = get_base(owned.base_id)
    affixes = [AffixDef(**a) for a in json.loads(owned.affixes_json or "[]")]
    affix_values = json.loads(owned.affix_values_json or "{}")
    specials = json.loads(owned.specials_json or "[]")
    return Item(base=base, rarity=owned.rarity, affixes=affixes,
                affix_values=affix_values, specials=specials)


def item_to_owned_data(item: Item) -> dict:
    return {
        "base_id": item.base.id,
        "rarity": item.rarity,
        "affixes_json": json.dumps(
            [{"name": a.name, "stat": a.stat, "min": a.min, "max": a.max,
              "special": a.special} for a in item.affixes], ensure_ascii=False),
        "affix_values_json": json.dumps(item.affix_values, ensure_ascii=False),
        "specials_json": json.dumps(item.specials, ensure_ascii=False),
    }


# ---- User / Character 取得・作成 ----
def get_or_create_user(db: Session, sub: str, name: str) -> User:
    user = db.query(User).filter(User.sub == sub).first()
    if user is None:
        user = User(sub=sub, name=name or sub)
        db.add(user)
        db.commit()
        db.refresh(user)
    elif user.name != name and name:
        user.name = name
        db.commit()
    return user


def get_or_create_character(db: Session, sub: str, name: str) -> Character:
    get_or_create_user(db, sub, name)
    char = db.query(Character).filter(Character.user_sub == sub).first()
    if char is None:
        char = Character(user_sub=sub, name=name or sub)
        db.add(char)
        db.commit()
        db.refresh(char)
    return char


def get_character(db: Session, sub: str) -> Optional[Character]:
    return db.query(Character).filter(Character.user_sub == sub).first()


# ---- Player 構築・保存 ----
def character_to_player(character: Character) -> Player:
    """保存済みキャラから、フロア開始用の Player を構築する（HP全回復）。"""
    p = Player(
        sub=character.user_sub,
        name=character.name or character.user_sub,
        level=character.level,
        xp=character.xp,
        gold=character.gold,
        potions=character.potions,
    )
    for owned in character.items:
        item = owned_to_item(owned)
        if owned.equipped_slot == "weapon":
            p.weapon = item
        elif owned.equipped_slot == "armor":
            p.armor = item
        elif owned.equipped_slot == "accessory":
            p.accessory = item
        else:
            # 未装備の所持品は picked へ
            p.picked.append(item)
    p.hp = p.effective_stats().max_hp
    return p


def persist_player(db: Session, player: Player, deepest_floor: int) -> None:
    """ゲーム終了時に Player の状態を DB へ保存する。

    装備中3枠 + picked（未装備所持品）を OwnedItem として保存する。
    """
    char = db.query(Character).filter(Character.user_sub == player.sub).first()
    if char is None:
        char = get_or_create_character(db, player.sub, player.name)

    char.name = player.name
    char.level = player.level
    char.xp = player.xp
    char.gold = player.gold
    char.potions = player.potions
    char.deepest_floor = max(char.deepest_floor, deepest_floor)

    # 所持品を一旦全て破棄して再構築
    char.items.clear()

    def _add(item: Item, slot: Optional[str]) -> None:
        data = item_to_owned_data(item)
        char.items.append(OwnedItem(equipped_slot=slot, **data))

    if player.weapon:
        _add(player.weapon, "weapon")
    if player.armor:
        _add(player.armor, "armor")
    if player.accessory:
        _add(player.accessory, "accessory")
    for it in player.picked:
        _add(it, None)

    db.commit()


def character_summary(db: Session, sub: str) -> Optional[dict]:
    """ロビー表示用のキャラ概要。"""
    char = get_character(db, sub)
    if char is None:
        return None
    p = character_to_player(char)
    s = p.effective_stats()
    return {
        "sub": char.user_sub,
        "name": char.name,
        "level": char.level,
        "xp": char.xp,
        "xp_next": C.xp_for_level(char.level + 1),
        "gold": char.gold,
        "potions": char.potions,
        "deepest_floor": char.deepest_floor,
        "stats": {
            "max_hp": s.max_hp, "atk": s.atk, "df": s.df,
            "spd": s.spd, "acc": s.acc, "eva": s.eva,
        },
        "equipped": {
            "weapon": p.weapon.to_dict() if p.weapon else None,
            "armor": p.armor.to_dict() if p.armor else None,
            "accessory": p.accessory.to_dict() if p.accessory else None,
        },
        "picked": [it.to_dict() for it in p.picked],
    }
