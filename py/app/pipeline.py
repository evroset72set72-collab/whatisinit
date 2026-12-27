"""Разбор состава от текста до готового ответа (без базы данных).

Этим модулем пользуются и сервер (service.py), и браузерная версия (static_api.py).
"""
from __future__ import annotations

import time
import uuid

from .alternatives import suggest_alternatives
from .config import Settings
from .core import VERDICT_TITLES, CoreResult, run_core
from .llm import explain, template_explanation
from .parsing import extract_composition_block
from .schemas import AnalysisResult, ProductCategory, ProductType, Profile


def run_analysis(
    settings: Settings,
    text: str,
    profile: Profile,
    product_type: ProductType = "unknown",
    product_category: ProductCategory | None = None,
    with_explanation: bool = True,
    ocr_confidence: float | None = None,
    extracted_text: str | None = None,
) -> tuple[AnalysisResult, CoreResult, str]:
    t0 = time.perf_counter()

    block = extract_composition_block(text)
    core = run_core(block, profile, product_type, ocr_confidence=ocr_confidence, settings=settings)

    alternatives = []
    if core.verdict in ("avoid", "caution"):
        alternatives = suggest_alternatives(core, profile, product_category, settings=settings)

    explanation = explain(core, settings) if with_explanation else template_explanation(core)

    result = AnalysisResult(
        scan_id=str(uuid.uuid4()), verdict=core.verdict, verdict_title=VERDICT_TITLES[core.verdict],
        verdict_reason=core.verdict_reason, coverage=round(core.coverage, 3), total_items=core.total,
        recognized_items=core.recognized, flags=core.flags, items=core.items,
        unrecognized=core.unrecognized, notes=core.notes, ocr_confidence=ocr_confidence,
        extracted_text=extracted_text, explanation=explanation, alternatives=alternatives,
        latency_ms=int((time.perf_counter() - t0) * 1000),
    )
    return result, core, block
