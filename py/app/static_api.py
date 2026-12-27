"""Точка входа для браузерной версии (Pyodide): JSON на входе, JSON на выходе.

Здесь нет сервера и базы данных: всё считается на устройстве пользователя.
Вердикты и правила те же самые (app/pipeline.py), что и на сервере.
"""
from __future__ import annotations

import json

from .config import Settings
from .knowledge import get_kb
from .pipeline import run_analysis
from .rag import ask as rag_ask
from .rag import get_retriever
from .schemas import Profile

_AVOID = {"fragrance", "essential_oils", "drying_alcohol", "sulfates", "parabens", "silicones",
          "mineral_oils", "formaldehyde_releasers"}
_SKIN = {"normal", "dry", "oily", "combination"}
_PTYPE = {"leave_on", "rinse_off", "unknown"}
_CATEGORY = {"cream", "serum", "toner", "cleanser", "sunscreen", "shampoo", "other"}


def _settings() -> Settings:
    s = Settings()
    s.llm_provider = "none"      # в браузере нет ключей и нет LLM: объяснения по шаблону
    return s


def _profile(raw: dict) -> Profile:
    allergens = []
    for a in raw.get("allergens") or []:
        a = str(a).strip()
        if 2 <= len(a) <= 60 and a not in allergens:
            allergens.append(a)
    return Profile(
        skin_type=raw.get("skin_type") if raw.get("skin_type") in _SKIN else "normal",
        sensitive=bool(raw.get("sensitive")),
        acne_prone=bool(raw.get("acne_prone")),
        pregnant_or_nursing=bool(raw.get("pregnant_or_nursing")),
        avoid=[a for a in (raw.get("avoid") or []) if a in _AVOID][:10],
        allergens=allergens[:20],
    )


def analyze(payload_json: str) -> str:
    p = json.loads(payload_json)
    text = str(p.get("text") or "")
    if len(text.strip()) < 2:
        return json.dumps({"error": "Вставьте состав с упаковки или загрузите фото этикетки."}, ensure_ascii=False)
    if len(text) > 20_000:
        return json.dumps({"error": "Текст слишком длинный (не больше 20 000 символов)."}, ensure_ascii=False)
    ptype = p.get("product_type") if p.get("product_type") in _PTYPE else "unknown"
    cat = p.get("product_category") if p.get("product_category") in _CATEGORY else None
    conf = p.get("ocr_confidence")
    result, _core, _block = run_analysis(
        _settings(), text, _profile(p.get("profile") or {}), ptype, cat,
        with_explanation=bool(p.get("with_explanation", True)),
        ocr_confidence=float(conf) if conf is not None else None,
        extracted_text=p.get("extracted_text"),
    )
    return json.dumps(result.model_dump(), ensure_ascii=False)


def ask(question: str) -> str:
    q = str(question or "").strip()
    if not 3 <= len(q) <= 300:
        return json.dumps({"error": "Вопрос должен быть от 3 до 300 символов."}, ensure_ascii=False)
    a = rag_ask(q, _settings())
    return json.dumps({"answered": a.answered, "answer": a.answer, "sources": a.sources, "source": a.source,
                       "disclaimer": "Справочная информация, не медицинская рекомендация."}, ensure_ascii=False)


def warm_up() -> str:
    get_kb()
    get_retriever()
    return "ok"
