"""Подбор альтернатив из каталога.

ВАЖНО: data/products_demo.json — демонстрационные выдуманные продукты, а не реальные товары.
Для настоящего сервиса замените каталог реальными данными (например, Open Beauty Facts —
проверьте условия лицензии) и сохраните тот же формат.
"""
from __future__ import annotations

import json
from functools import lru_cache

from .config import Settings
from .core import CoreResult, run_core
from .knowledge import DATA_DIR, KnowledgeBase, get_kb
from .schemas import Alternative, ProductCategory, Profile, ProductType

_BORING = {"aqua", "citric-acid", "sodium-hydroxide", "sodium-chloride"}


@lru_cache(maxsize=1)
def _catalog() -> list[dict]:
    return json.loads((DATA_DIR / "products_demo.json").read_text(encoding="utf-8"))


def suggest_alternatives(
    current: CoreResult,
    profile: Profile,
    category: ProductCategory | None,
    settings: Settings | None = None,
    kb: KnowledgeBase | None = None,
    limit: int = 3,
) -> list[Alternative]:
    kb = kb or get_kb()
    wanted = {i for i in current.recognized_ids if i not in _BORING}
    scored: list[tuple[float, Alternative]] = []

    for p in _catalog():
        if category and category != "other" and p["category"] != category:
            continue
        res = run_core(p["inci"], profile, p.get("type", "unknown"), settings=settings, kb=kb)
        # Берём только продукты, по которым вердикт — «ок» и нет даже слабых предупреждений.
        if res.verdict != "ok" or any(f.severity in ("medium", "high") for f in res.flags):
            continue
        ids = {i for i in res.recognized_ids if i not in _BORING}
        union = wanted | ids
        sim = len(wanted & ids) / len(union) if union else 0.0
        shared = [kb.by_id[i].ru_name or kb.by_id[i].inci for i in sorted(wanted & ids)][:5]
        note = ("Без компонентов, не подходящих вашему профилю"
                + (f"; общие с вашим средством: {', '.join(shared)}." if shared else "."))
        scored.append((sim, Alternative(id=p["id"], name=p["name"], category=p["category"], shared=shared, note=note)))

    scored.sort(key=lambda x: -x[0])
    return [a for _, a in scored[:limit]]
