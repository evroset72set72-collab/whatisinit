"""База знаний об ингредиентах: загрузка из data/ingredients.json и индексы для поиска."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
from pathlib import Path

from .normalize import normalize, stem_ru

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# Слова пользователя -> группа аллергенов в базе
GROUP_ALIASES: dict[str, list[str]] = {
    "tree_nuts": ["орех", "орехи", "орехов", "nut", "nuts", "tree nuts", "tree nut"],
    "coconut": ["кокос", "coconut"],
    "citrus": ["цитрус", "цитрусовые", "citrus"],
    "soy": ["соя", "соевый", "soy", "soya"],
    "wheat": ["пшеница", "пшеницу", "глютен", "gluten", "wheat"],
    "asteraceae": ["астровые", "амброзия", "полынь", "ragweed", "asteraceae"],
    "bee_products": ["пчелиные продукты", "продукты пчеловодства", "мёд", "мед", "прополис", "bee"],
    "wool": ["шерсть", "ланолин", "wool", "lanolin"],
    "salicylates": ["салицилат", "салицилаты", "аспирин", "salicylate", "salicylates"],
}


@dataclass
class Ingredient:
    id: str
    inci: str
    names: list[str]
    category: str
    description: str
    tags: set[str] = field(default_factory=set)
    groups: set[str] = field(default_factory=set)

    @property
    def ru_name(self) -> str | None:
        for n in self.names:
            if re.search(r"[А-Яа-яЁё]", n):
                return n
        return None

    def public(self) -> dict:
        return {
            "id": self.id, "inci": self.inci, "ru_name": self.ru_name,
            "category": self.category, "description": self.description,
        }


class KnowledgeBase:
    def __init__(self, items: list[Ingredient]):
        self.items = items
        self.by_id: dict[str, Ingredient] = {i.id: i for i in items}
        self.index: dict[str, str] = {}            # нормализованное имя -> id
        self.collisions: list[tuple[str, str, str]] = []
        for ing in items:
            for name in [ing.inci, *ing.names]:
                key = normalize(name)
                if not key:
                    continue
                if key in self.index and self.index[key] != ing.id:
                    self.collisions.append((key, self.index[key], ing.id))
                    continue
                self.index[key] = ing.id
        self.keys = list(self.index.keys())

    @cached_property
    def name_index(self):
        """Векторный индекс названий (строится при первом обращении; sklearn подгружается лениво)."""
        from .vectors import NameIndex
        return NameIndex(self.keys, [self.index[k] for k in self.keys])

    def lookup(self, normalized: str) -> Ingredient | None:
        iid = self.index.get(normalized)
        return self.by_id[iid] if iid else None

    def search_term(self, term: str) -> set[str]:
        """Какие ингредиенты соответствуют слову пользователя (аллерген, свободный текст)."""
        t = normalize(term)
        if not t:
            return set()
        found: set[str] = set()
        exact = self.index.get(t)
        if exact:
            found.add(exact)
        # группы («орехи», «кокос» ...)
        for group, aliases in GROUP_ALIASES.items():
            if any(t == normalize(a) or stem_ru(t) == stem_ru(a) for a in aliases):
                found |= {i.id for i in self.items if group in i.groups}
        # вхождение слова в названия
        st = stem_ru(t)
        if len(st) >= 4:
            for key, iid in self.index.items():
                if any(w.startswith(st) for w in key.split()):
                    found.add(iid)
        return found


@lru_cache(maxsize=1)
def get_kb() -> KnowledgeBase:
    raw = json.loads((DATA_DIR / "ingredients.json").read_text(encoding="utf-8"))
    items = [
        Ingredient(
            id=r["id"], inci=r["inci"], names=r.get("syn", []), category=r.get("cat", "other"),
            description=r.get("desc", ""), tags=set(r.get("tags", [])), groups=set(r.get("groups", [])),
        )
        for r in raw
    ]
    return KnowledgeBase(items)
