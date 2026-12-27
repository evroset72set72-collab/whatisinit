"""Ядро анализа: разбор -> сопоставление -> правила риска -> вердикт. Без БД, сети и LLM."""
from __future__ import annotations

from dataclasses import dataclass, field

from .config import Settings, get_settings
from .knowledge import KnowledgeBase, get_kb
from .matching import Match, resolve
from .parsing import parse_inci
from .risk import evaluate, prepare_allergens
from .schemas import FlagOut, ItemOut, ProductType, Profile

VERDICT_TITLES = {
    "avoid": "Не подходит",
    "caution": "С осторожностью",
    "uncertain": "Не удалось проверить",
    "ok": "Явных рисков не найдено",
}


@dataclass
class CoreResult:
    matches: list[Match]
    flags: list[FlagOut]
    items: list[ItemOut]
    verdict: str
    verdict_reason: str
    coverage: float
    recognized: int
    total: int
    unrecognized: list[str]
    notes: list[str] = field(default_factory=list)

    @property
    def recognized_ids(self) -> set[str]:
        return {m.ingredient.id for m in self.matches if m.recognized and m.ingredient}


def _decide(flags: list[FlagOut], coverage: float, total: int, tentative_count: int,
            ocr_confidence: float | None, settings: Settings,
            unchecked_allergens: list[str] | None = None) -> tuple[str, str]:
    high = [f for f in flags if f.severity == "high" and not f.tentative]
    medium = [f for f in flags if f.severity in ("medium", "high")]
    if high:
        return "avoid", f"Найдено компонентов с высоким риском для вашего профиля: {len(high)}."
    if medium:
        return "caution", f"Есть компоненты, требующие внимания: {len(medium)}."
    if total == 0:
        return "uncertain", "Не удалось выделить список ингредиентов из текста."
    if unchecked_allergens:
        names = ", ".join(f"«{a}»" for a in unchecked_allergens)
        return "uncertain", (f"По аллергену {names} в базе нет данных: проверено только совпадение названий, "
                             "поэтому вывод «всё в порядке» был бы ненадёжным.")
    if ocr_confidence is not None and ocr_confidence < settings.min_ocr_confidence:
        return "uncertain", ("Низкое качество распознавания фото: часть названий могла быть прочитана неверно, "
                             "поэтому вывод «всё в порядке» был бы ненадёжным.")
    if coverage < settings.min_coverage:
        return "uncertain", (f"Проверено только {round(coverage * 100)}% ингредиентов — остальных нет в базе, "
                             "поэтому вывод «всё в порядке» был бы ненадёжным.")
    if tentative_count:
        return "uncertain", "Часть названий распознана неуверенно — проверьте их вручную."
    return "ok", "Среди распознанных ингредиентов нет компонентов, подходящих под ваш профиль риска."


def run_core(
    text: str,
    profile: Profile,
    product_type: ProductType = "unknown",
    ocr_confidence: float | None = None,
    settings: Settings | None = None,
    kb: KnowledgeBase | None = None,
) -> CoreResult:
    settings = settings or get_settings()
    kb = kb or get_kb()

    parsed = parse_inci(text)
    matches = [m for it in parsed for m in resolve(it, kb)]
    flags, sev_by_pos = evaluate(matches, profile, product_type, kb)

    total = len(matches)
    recognized = sum(1 for m in matches if m.recognized)
    tentative = sum(1 for m in matches if m.status == "tentative")
    coverage = recognized / total if total else 0.0
    unrecognized = [(m.part or m.item.raw) for m in matches if m.status == "unrecognized"]

    items: list[ItemOut] = []
    for m in matches:
        ing = m.ingredient
        items.append(ItemOut(
            position=m.item.position, raw=m.part or m.item.raw, status=m.status,
            ingredient_id=ing.id if ing and m.status != "tentative" else None,
            inci=ing.inci if ing and m.status != "tentative" else (
                "Краситель (Colour Index)" if m.status == "colorant" else None),
            ru_name=ing.ru_name if ing and m.status != "tentative" else None,
            category=ing.category if ing and m.status != "tentative" else None,
            description=ing.description if ing and m.status != "tentative" else None,
            suggestion=m.suggestion, severity=sev_by_pos.get(m.item.position),
            may_contain=m.item.may_contain, pct=m.item.pct,
        ))

    _, no_data = prepare_allergens(profile, kb)
    verdict, reason = _decide(flags, coverage, total, tentative, ocr_confidence, settings, no_data)

    notes: list[str] = []
    if tentative:
        notes.append(f"Названий, распознанных неуверенно: {tentative}. Они не считаются проверенными.")
    if unrecognized:
        notes.append(f"Ингредиентов нет в базе: {len(unrecognized)}. По ним проверка не выполнена.")
    if ocr_confidence is not None and ocr_confidence < settings.min_ocr_confidence:
        notes.append(f"Уверенность распознавания фото низкая ({round(ocr_confidence)}%). Сверьте текст с упаковкой.")
    for term in no_data:
        notes.append(f"Для аллергена «{term}» нет данных в базе — проверено только прямое совпадение названия.")
    if any(m.item.may_contain for m in matches):
        notes.append("В составе есть блок «может содержать» — эти компоненты проверены так же, как основные.")

    return CoreResult(
        matches=matches, flags=flags, items=items, verdict=verdict, verdict_reason=reason,
        coverage=coverage, recognized=recognized, total=total, unrecognized=unrecognized, notes=notes,
    )
