"""Правила риска: тег ингредиента × условие профиля -> серьёзность и пояснение.

Вердикт по ингредиентам определяют ТОЛЬКО эти правила — не LLM. Каждое правило можно
прочитать, обсудить с экспертом и покрыть тестом. Тексты источников — ориентиры для проверки
командой, а не готовые цитаты: перед выпуском в продакшен сверьте их с CosIng, CIR, SCCS
и ТР ТС 009/2011.
"""
from __future__ import annotations

from collections import defaultdict

from .schemas import Profile, ProductType

SRC_EU_ALLERGENS = "Reg. (EC) 1223/2009, Annex III (обязательная маркировка 26 ароматических аллергенов)"
SRC_DERM = "Обзоры по контактному дерматиту (проверить актуальные источники)"
SRC_SCCS = "Научные заключения SCCS (проверить актуальную редакцию)"
SRC_PREG = "Общие клинические рекомендации; решение принимает врач"
SRC_PROFILE = "Ваш профиль"

RULES: list[dict] = [
    # --- отдушки и аллергены
    {"tag": "fragrance", "when": "avoid:fragrance", "sev": "high",
     "reason": "Вы исключили отдушки, а в составе есть ароматическая композиция (Parfum).", "src": SRC_PROFILE},
    {"tag": "fragrance", "when": "sensitive", "sev": "medium",
     "reason": "Отдушки — одна из самых частых причин раздражения и контактной аллергии, особенно на чувствительной коже.",
     "src": SRC_DERM},
    {"tag": "eu_fragrance_allergen", "when": "avoid:fragrance", "sev": "medium",
     "reason": "Ароматическое вещество — относится к отдушкам, которые вы исключили.", "src": SRC_PROFILE},
    {"tag": "eu_fragrance_allergen", "when": "sensitive", "sev": "medium",
     "reason": "Известный аллерген из списка ЕС; на чувствительной коже реакции встречаются чаще.", "src": SRC_EU_ALLERGENS},
    {"tag": "essential_oil", "when": "avoid:essential_oils", "sev": "high",
     "reason": "Вы исключили эфирные масла.", "src": SRC_PROFILE},
    {"tag": "essential_oil", "when": "sensitive", "sev": "medium",
     "reason": "Эфирные масла содержат ароматические аллергены и нередко раздражают чувствительную кожу.", "src": SRC_DERM},
    {"tag": "essential_oil", "when": "pregnant", "sev": "medium",
     "reason": "При беременности и кормлении эфирные масла применяют с осторожностью — уточните у врача.", "src": SRC_PREG},
    {"tag": "cooling_irritant", "when": "sensitive", "sev": "medium",
     "reason": "Охлаждающий компонент (мята/ментол) может раздражать чувствительную кожу.", "src": SRC_DERM},
    {"tag": "phototoxic", "when": "always", "sev": "low",
     "reason": "При нанесении перед выходом на солнце возможна фототоксическая реакция.", "src": SRC_SCCS},
    # --- спирты, ПАВ
    {"tag": "drying_alcohol", "when": "avoid:drying_alcohol", "sev": "high",
     "reason": "Вы исключили «сушащие» спирты.", "src": SRC_PROFILE},
    {"tag": "drying_alcohol", "when": "sensitive", "sev": "medium",
     "reason": "Летучие спирты могут сушить кожу и усиливать раздражение.", "src": SRC_DERM},
    {"tag": "drying_alcohol", "when": "dry", "sev": "low",
     "reason": "При сухой коже спирт в составе может усиливать сухость.", "src": SRC_DERM},
    {"tag": "sulfate", "when": "avoid:sulfates", "sev": "high",
     "reason": "Вы исключили сульфаты.", "src": SRC_PROFILE},
    {"tag": "strong_surfactant", "when": "sensitive", "sev": "medium",
     "reason": "Сильное очищающее вещество — может сушить и раздражать чувствительную кожу.", "src": SRC_DERM},
    {"tag": "strong_surfactant", "when": "dry", "sev": "medium",
     "reason": "Сильное очищающее вещество — может усиливать сухость кожи.", "src": SRC_DERM},
    # --- консерванты
    {"tag": "paraben", "when": "avoid:parabens", "sev": "high",
     "reason": "Вы исключили парабены.", "src": SRC_PROFILE},
    {"tag": "formaldehyde_releaser", "when": "avoid:formaldehyde_releasers", "sev": "high",
     "reason": "Вы исключили консерванты, выделяющие формальдегид.", "src": SRC_PROFILE},
    {"tag": "formaldehyde_releaser", "when": "sensitive", "sev": "medium",
     "reason": "Консерванты, выделяющие формальдегид, — частая причина контактной аллергии.", "src": SRC_DERM},
    {"tag": "isothiazolinone", "when": "always", "sev": "low",
     "reason": "Изотиазолиноны — частые контактные аллергены; в ЕС их использование ограничено.", "src": SRC_SCCS},
    {"tag": "isothiazolinone", "when": "sensitive", "sev": "high",
     "reason": "Изотиазолиноны — одни из самых частых аллергенов в косметике; при чувствительной коже лучше избегать.",
     "src": SRC_SCCS},
    {"tag": "mi_leave_on", "when": "leave_on", "sev": "high",
     "reason": "Метилизотиазолинон запрещён в несмываемой косметике ЕС.", "src": SRC_SCCS},
    {"tag": "mi_leave_on", "when": "unknown_type", "sev": "medium",
     "reason": "Метилизотиазолинон запрещён в несмываемой косметике ЕС. Вы не указали, смывается ли средство: "
               "если оно остаётся на коже, лучше его не использовать.", "src": SRC_SCCS},
    {"tag": "common_sensitizer", "when": "sensitive", "sev": "low",
     "reason": "Компонент, который у части людей вызывает контактное раздражение или аллергию.", "src": SRC_DERM},
    # --- активные вещества
    {"tag": "retinoid", "when": "pregnant", "sev": "high",
     "reason": "При беременности и кормлении ретиноиды обычно не рекомендуют — обсудите с врачом.", "src": SRC_PREG},
    {"tag": "retinoid", "when": "sensitive", "sev": "medium",
     "reason": "Ретиноиды часто вызывают сухость и раздражение, особенно на чувствительной коже.", "src": SRC_DERM},
    {"tag": "hydroquinone", "when": "pregnant", "sev": "high",
     "reason": "При беременности и кормлении гидрохинон лучше не использовать без назначения врача.", "src": SRC_PREG},
    {"tag": "hydroquinone", "when": "always", "sev": "medium",
     "reason": "Гидрохинон в косметике ЕС ограничен; проверьте разрешённое применение.", "src": SRC_SCCS},
    {"tag": "salicylic", "when": "pregnant", "sev": "medium",
     "reason": "Применение салициловой кислоты в косметике при беременности лучше обсудить с врачом.", "src": SRC_PREG},
    {"tag": "acid_active", "when": "sensitive", "sev": "medium",
     "reason": "Кислота-эксфолиант может раздражать чувствительную кожу и повышает чувствительность к солнцу.",
     "src": SRC_DERM},
    {"tag": "acne_active", "when": "sensitive", "sev": "medium",
     "reason": "Сильное средство от акне: сушит и может раздражать чувствительную кожу.", "src": SRC_DERM},
    {"tag": "uv_filter_irritant", "when": "sensitive", "sev": "medium",
     "reason": "Химический УФ-фильтр, известный как фотоаллерген.", "src": SRC_DERM},
    # --- акне-склонная кожа
    {"tag": "comedogenic_high", "when": "acne_prone", "sev": "medium",
     "reason": "Ингредиент часто относят к комедогенным (могут забивать поры); рейтинги приблизительны.", "src": SRC_DERM},
    # --- предпочтения
    {"tag": "silicone", "when": "avoid:silicones", "sev": "high",
     "reason": "Вы исключили силиконы.", "src": SRC_PROFILE},
    {"tag": "mineral_oil", "when": "avoid:mineral_oils", "sev": "high",
     "reason": "Вы исключили минеральные масла.", "src": SRC_PROFILE},
    # --- запреты
    {"tag": "banned_eu", "when": "always", "sev": "medium",
     "reason": "Вещество запрещено в косметике ЕС; для продукции на рынке РФ проверьте требования ТР ТС 009/2011.",
     "src": SRC_SCCS},
]

RULES_BY_TAG: dict[str, list[dict]] = defaultdict(list)
for _r in RULES:
    RULES_BY_TAG[_r["tag"]].append(_r)


def condition_met(cond: str, profile: Profile, product_type: ProductType) -> bool:
    if cond == "always":
        return True
    if cond == "sensitive":
        return profile.sensitive
    if cond == "pregnant":
        return profile.pregnant_or_nursing
    if cond == "acne_prone":
        return profile.acne_prone
    if cond == "dry":
        return profile.skin_type == "dry"
    if cond == "leave_on":
        return product_type == "leave_on"
    if cond == "unknown_type":
        return product_type == "unknown"
    if cond.startswith("avoid:"):
        return cond.split(":", 1)[1] in profile.avoid
    raise ValueError(f"Неизвестное условие правила: {cond}")
