"""Применение правил к распознанным ингредиентам с учётом профиля пользователя."""
from __future__ import annotations

from dataclasses import dataclass

from .knowledge import KnowledgeBase
from .matching import Match
from .normalize import normalize, stem_ru
from .rules import RULES_BY_TAG, SRC_PROFILE, condition_met
from .schemas import FlagOut, ProductType, Profile

SEV_RANK = {"low": 1, "medium": 2, "high": 3}
_RANK_SEV = {v: k for k, v in SEV_RANK.items()}


@dataclass
class UserAllergen:
    term: str
    ids: set[str]
    stem: str


def prepare_allergens(profile: Profile, kb: KnowledgeBase) -> tuple[list[UserAllergen], list[str]]:
    """Возвращает аллергены пользователя и список тех, по которым в базе нет данных."""
    result: list[UserAllergen] = []
    no_data: list[str] = []
    for term in profile.allergens:
        norm = normalize(term)
        if not norm:
            continue
        ids = kb.search_term(term)
        stem = stem_ru(norm) if len(norm) >= 4 else norm
        result.append(UserAllergen(term=term, ids=ids, stem=stem))
        if not ids:
            no_data.append(term)
    return result, no_data


def _raw_matches_allergen(texts: list[str], allergen: UserAllergen) -> bool:
    if len(allergen.stem) < 4:
        return False
    return any(w.startswith(allergen.stem) for t in texts for w in t.split())


def evaluate(
    matches: list[Match], profile: Profile, product_type: ProductType, kb: KnowledgeBase,
) -> tuple[list[FlagOut], dict[int, str]]:
    allergens, _ = prepare_allergens(profile, kb)
    merged: dict[str, dict] = {}

    # Аллергия на ароматическое вещество: состав отдушки (Parfum) и эфирных масел не раскрывается,
    # поэтому они могут содержать это вещество, даже если оно не указано в списке отдельно.
    fragrance_allergies = [
        a for a in allergens
        if any(kb.by_id[i].tags & {"eu_fragrance_allergen"} for i in a.ids)
    ]

    for m in matches:
        ing = m.ingredient if m.status in ("exact", "corrected", "tentative") else None
        found: list[tuple[str, str, str]] = []  # (severity, reason, source)

        if ing and ing.tags & {"fragrance", "essential_oil"}:
            for a in fragrance_allergies:
                if ing.id not in a.ids:
                    found.append((
                        "medium",
                        f"Состав не раскрывается полностью: здесь может быть вещество, на которое вы указали аллергию («{a.term}»).",
                        SRC_PROFILE,
                    ))

        if ing:
            for tag in sorted(ing.tags):
                for rule in RULES_BY_TAG.get(tag, []):
                    if condition_met(rule["when"], profile, product_type):
                        found.append((rule["sev"], rule["reason"], rule["src"]))
            for a in allergens:
                if ing.id in a.ids:
                    found.append(("high", f"Вы указали аллерген «{a.term}»: ингредиент с ним связан.", SRC_PROFILE))

        # Прямое совпадение названия в тексте с аллергеном — работает и для нераспознанных ингредиентов.
        texts = [m.part] if m.part else m.item.variants
        for a in allergens:
            if ing and ing.id in a.ids:
                continue
            if _raw_matches_allergen(texts, a):
                found.append(("high", f"Название в составе совпадает с указанным вами аллергеном «{a.term}».", SRC_PROFILE))

        if not found:
            continue

        found.sort(key=lambda x: -SEV_RANK[x[0]])  # самые важные причины — первыми
        tentative = m.status == "tentative"
        sev_rank = max(SEV_RANK[s] for s, _, _ in found)
        reasons = list(dict.fromkeys(r for _, r, _ in found))
        sources = list(dict.fromkeys(s for _, _, s in found))
        if tentative:
            sev_rank = min(sev_rank, SEV_RANK["medium"])
            reasons = [f"Возможное совпадение с «{ing.inci}» (название распознано неуверенно) — проверьте вручную."] + reasons
        if m.item.may_contain:
            reasons.append("Указан в блоке «может содержать» — возможны следы.")

        key = ing.id if ing else f"raw:{m.item.position}:{m.part or ''}"
        name = ing.inci if ing else (m.part or m.item.raw)
        entry = merged.get(key)
        if entry is None:
            merged[key] = {
                "ingredient_id": ing.id if ing else None, "name": name, "sev_rank": sev_rank,
                "reasons": reasons, "sources": sources, "tentative": tentative,
                "positions": [m.item.position],
            }
        else:
            entry["sev_rank"] = max(entry["sev_rank"], sev_rank)
            entry["reasons"] = list(dict.fromkeys(entry["reasons"] + reasons))
            entry["sources"] = list(dict.fromkeys(entry["sources"] + sources))
            entry["tentative"] = entry["tentative"] and tentative
            entry["positions"].append(m.item.position)

    flags = [
        FlagOut(
            ingredient_id=e["ingredient_id"], name=e["name"], severity=_RANK_SEV[e["sev_rank"]],
            reasons=e["reasons"], sources=e["sources"], tentative=e["tentative"], positions=e["positions"],
        )
        for e in merged.values()
    ]
    flags.sort(key=lambda f: (-SEV_RANK[f.severity], f.positions[0]))

    sev_by_position: dict[int, str] = {}
    for f in flags:
        for p in f.positions:
            cur = sev_by_position.get(p)
            if cur is None or SEV_RANK[f.severity] > SEV_RANK[cur]:
                sev_by_position[p] = f.severity
    return flags, sev_by_position
