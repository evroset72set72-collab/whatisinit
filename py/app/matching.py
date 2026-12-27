"""Сопоставление разобранных элементов с базой ингредиентов.

Принцип «лучше воздержаться, чем ошибиться»: точное совпадение принимаем сразу,
исправление опечатки — только при высокой уверенности и однозначности, а сомнительные
совпадения помечаем как «tentative» — они не считаются проверенными.

Для нечёткого поиска есть несколько методов (см. eval/eval_ml.py, где они сравниваются):
  difflib      — похожесть написания (SequenceMatcher);
  vector       — ML: символьные n-граммы + TF-IDF + косинусная близость (app/vectors.py);
  hybrid       — минимум из двух оценок: исправляем, только если согласны оба метода;
  hybrid_mean  — среднее из двух оценок.
Метод выбирается переменной окружения MATCHER; пороги лежат в THRESHOLDS.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from .knowledge import Ingredient, KnowledgeBase
from .parsing import ParsedItem

METHODS = ("difflib", "vector", "hybrid", "hybrid_mean")
DEFAULT_METHOD = "difflib"

# accept — порог автоисправления, tentative — порог «похоже, но проверьте», margin — отрыв от второго кандидата.
# Значения подобраны в eval/eval_ml.py на настроечной выборке и проверены на отдельной (см. eval/report_ml.md).
# Используется difflib: векторные и обученные варианты при безопасных порогах оказались не лучше.
THRESHOLDS: dict[str, dict[str, float]] = {
    "difflib":     {"accept": 0.90, "tentative": 0.80, "margin": 0.06},
    "vector":      {"accept": 0.85, "tentative": 0.75, "margin": 0.03},
    "hybrid":      {"accept": 0.85, "tentative": 0.75, "margin": 0.03},
    "hybrid_mean": {"accept": 0.85, "tentative": 0.75, "margin": 0.06},
}

MIN_FUZZY_LEN = 5        # очень короткие названия сравниваем только точно

_COLORANT = re.compile(r"^ci ?\d{5}$")
_OCR_DIGITS = {"0": "o", "1": "l", "5": "s", "8": "b", "6": "g"}


@dataclass
class Match:
    item: ParsedItem
    status: str                       # exact | corrected | tentative | colorant | unrecognized
    ingredient: Ingredient | None = None
    score: float = 1.0
    suggestion: str | None = None     # для tentative / unrecognized: на что похоже
    part: str | None = None           # если элемент «A/B» разделён, какая часть

    @property
    def recognized(self) -> bool:
        return self.status in ("exact", "corrected", "colorant")


def default_method() -> str:
    m = os.getenv("MATCHER", DEFAULT_METHOD).lower()
    return m if m in METHODS else DEFAULT_METHOD


def _ocr_variants(text: str) -> list[str]:
    """Варианты строки с типичными ошибками OCR.

    * цифры вместо букв внутри слов: «1inalool» -> «linalool»;
    * «rn» вместо «m» и «vv» вместо «w»: «rnethylparaben» -> «methylparaben».
      Без этого «rnethylparaben» ближе всего к другому веществу — «ethylparaben».
    """
    out = [text]

    def add(cand: str) -> None:
        if cand and cand not in out:
            out.append(cand)

    words = text.split(" ")
    if any(re.search(r"[a-z]", w) and re.search(r"\d", w) for w in words):
        for one in ("l", "i"):
            mapped = []
            for w in words:
                if re.search(r"[a-z]", w) and re.search(r"\d", w):
                    w = "".join(one if ch == "1" else _OCR_DIGITS.get(ch, ch) for ch in w)
                mapped.append(w)
            add(" ".join(mapped))
    for base in list(out):
        if "rn" in base:
            add(base.replace("rn", "m"))
        if "vv" in base:
            add(base.replace("vv", "w"))
    return out


def _difflib_scores(kb: KnowledgeBase, text: str) -> dict[str, float]:
    best: dict[str, float] = {}
    floor = 0.5  # ниже — заведомо не кандидат; фильтры ускоряют перебор
    for key in kb.keys:
        if abs(len(key) - len(text)) > max(4, int(0.3 * len(text))):
            continue
        sm = SequenceMatcher(None, text, key, autojunk=False)
        if sm.real_quick_ratio() < floor or sm.quick_ratio() < floor:
            continue
        r = sm.ratio()
        iid = kb.index[key]
        if r > best.get(iid, 0.0):
            best[iid] = r
    return best


def _scores_for(kb: KnowledgeBase, text: str, method: str) -> dict[str, float]:
    if method == "difflib":
        return _difflib_scores(kb, text)
    vec = kb.name_index.scores(text)
    if method == "vector":
        return vec
    dif = _difflib_scores(kb, text)
    if method == "hybrid":          # оба метода должны быть уверены
        return {i: min(vec.get(i, 0.0), dif.get(i, 0.0)) for i in set(vec) | set(dif)}
    if method == "hybrid_mean":
        return {i: (vec.get(i, 0.0) + dif.get(i, 0.0)) / 2 for i in set(vec) | set(dif)}
    raise ValueError(f"Неизвестный метод: {method}")


def rank_candidates(kb: KnowledgeBase, variants: list[str], method: str) -> list[tuple[str, float]]:
    """Кандидаты (id, оценка) по убыванию. Берётся лучшая оценка по всем вариантам написания."""
    best: dict[str, float] = {}
    for v in variants:
        if len(v) < MIN_FUZZY_LEN:
            continue
        for cand in _ocr_variants(v):
            for iid, sc in _scores_for(kb, cand, method).items():
                if sc > best.get(iid, 0.0):
                    best[iid] = sc
    return sorted(best.items(), key=lambda kv: -kv[1])


def decide(ranked: list[tuple[str, float]], th: dict[str, float]) -> tuple[str, str, float] | None:
    """Возвращает ('corrected'|'tentative', id, оценка) или None, если кандидатов нет."""
    if not ranked:
        return None
    top_id, top = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    if top < th["tentative"]:
        return None
    if top >= th["accept"] and top - second >= th["margin"]:
        return "corrected", top_id, top
    return "tentative", top_id, top


def _exact(kb: KnowledgeBase, variants: list[str]) -> Ingredient | None:
    for v in variants:
        ing = kb.lookup(v)
        if ing:
            return ing
    return None


def resolve(item: ParsedItem, kb: KnowledgeBase, method: str | None = None) -> list[Match]:
    # 1. точное совпадение по любому варианту написания
    ing = _exact(kb, item.variants)
    if ing:
        return [Match(item, "exact", ing)]

    # 2. «A/B/C»: либо языковые варианты одного ингредиента, либо несколько ингредиентов
    if item.slash_parts:
        resolved: dict[str, tuple[Ingredient, str]] = {}
        unresolved: list[str] = []
        for part in item.slash_parts:
            p = kb.lookup(part)
            if p:
                resolved.setdefault(p.id, (p, part))
            else:
                unresolved.append(part)
        if len(resolved) == 1:
            ing, _ = next(iter(resolved.values()))
            return [Match(item, "exact", ing)]
        if len(resolved) >= 2:
            out = [Match(item, "exact", i, part=p) for i, p in resolved.values()]
            out += [Match(item, "unrecognized", part=u) for u in unresolved]
            return out

    # 3. цветовые индексы (CI 77491 ...) — распознаём как красители без данных о рисках
    for v in item.variants:
        if _COLORANT.match(v):
            return [Match(item, "colorant", None)]

    # 3б. точное совпадение после исправления типичной ошибки OCR («rnethylparaben» -> «methylparaben»).
    # Если разные исправления дают разные вещества — это неоднозначность, идём осторожным путём ниже.
    ocr_hits: dict[str, Ingredient] = {}
    for v in item.variants:
        for cand in _ocr_variants(v)[1:]:
            hit = kb.lookup(cand)
            if hit:
                ocr_hits[hit.id] = hit
    if len(ocr_hits) == 1:
        return [Match(item, "corrected", next(iter(ocr_hits.values())), score=0.99)]

    # 4. нечёткое совпадение выбранным методом
    method = method or default_method()
    d = decide(rank_candidates(kb, item.variants, method), THRESHOLDS[method])
    if d:
        status, iid, score = d
        ing = kb.by_id[iid]
        if status == "corrected":
            return [Match(item, "corrected", ing, score=score)]
        return [Match(item, "tentative", ing, score=score, suggestion=ing.inci)]

    return [Match(item, "unrecognized", score=0.0)]
