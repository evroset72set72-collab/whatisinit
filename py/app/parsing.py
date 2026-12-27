"""Разбор строки состава (INCI) на отдельные ингредиенты.

Задача этого модуля — превратить «грязный» текст (из OCR или копипаста) в список
элементов с вариантами написания для сопоставления. Он ничего не знает про базу ингредиентов.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from .normalize import normalize

MAX_ITEM_LEN = 120

_HEADER = re.compile(
    r"^\s*(?:ingredients?|ingr[eé]dients?|composition|inci|состав(?:\s+продукта)?)\s*[:：\-–—]?\s*",
    re.IGNORECASE,
)
_MAY_CONTAIN = re.compile(
    r"\(\s*\+\s*/?\s*-\s*\)|\+\s*/\s*-|may\s+contain|peut\s+contenir|может\s+содержать",
    re.IGNORECASE,
)
_PCT = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
_LEADING_NUM = re.compile(r"^\s*\d{1,2}\s*[.)]\s+")
_FOOTNOTE = re.compile(r"[*†‡°•]+")
_SEPARATORS = ",;•·|"
_PAREN_OPEN = "(["
_PAREN_CLOSE = ")]"


@dataclass
class ParsedItem:
    position: int
    raw: str
    variants: list[str] = field(default_factory=list)       # нормализованные варианты для точного поиска
    slash_parts: list[str] = field(default_factory=list)    # нормализованные части «A/B/C», если есть
    may_contain: bool = False
    pct: float | None = None


def _join_wrapped_lines(text: str) -> str:
    # «Cetea-\nryl» -> «Cetearyl», «PEG-\n40» -> «PEG-40»
    text = re.sub(r"(?<=\w)-\s*\n\s*(?=[a-zа-яё])", "", text)
    text = re.sub(r"(?<=\w)-\s*\n\s*(?=[A-ZА-ЯЁ0-9])", "-", text)
    return text


def _split_top_level(text: str, respect_parens: bool = True) -> list[str]:
    parts, buf, depth = [], [], 0
    for ch in text:
        if respect_parens:
            if ch in _PAREN_OPEN:
                depth += 1
            elif ch in _PAREN_CLOSE:
                depth = max(0, depth - 1)
        if ch in _SEPARATORS and depth == 0:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    if respect_parens and depth != 0:
        # Скобки не закрыты (ошибка OCR) — режем без учёта скобок, чтобы ничего не потерять.
        return _split_top_level(text, respect_parens=False)
    return parts


_HEADER_ANYWHERE = re.compile(
    r"(?:ingredients?|ingr[eé]dients?|composition|inci|состав(?:\s+продукта)?)\s*[:：]", re.IGNORECASE
)
_TAIL_MARKERS = re.compile(
    r"\b(?:best\s+before|use\s+by|expiry|срок\s+годности|годен\s+до|хранить|условия\s+хранения|store\s+in|"
    r"made\s+in|произведено|изготовитель|manufacturer|штрих|батч|batch|lot\s*[:№#])",
    re.IGNORECASE,
)


def extract_composition_block(text: str) -> str:
    """Из «сырого» текста (фото всей упаковки, копипаст описания) вырезает блок состава.

    Если заголовок «Состав:» / «Ingredients:» найден — берём текст после него и обрезаем по
    служебным маркерам (срок годности, производитель и т. п.). Если не найден — возвращаем как есть.
    """
    if not text:
        return text
    m = _HEADER_ANYWHERE.search(text)
    if not m:
        return text
    block = text[m.end():]
    tail = _TAIL_MARKERS.search(block)
    if tail and tail.start() > 10:
        block = block[: tail.start()]
    return block


def _strip_header(text: str) -> str:
    return _HEADER.sub("", text, count=1)


def _build_variants(piece: str) -> tuple[list[str], list[str]]:
    """Варианты написания: без скобок / со скобками «вшитыми» / только содержимое скобок."""
    inner = re.findall(r"[(\[]([^()\[\]]*)[)\]]", piece)
    without = re.sub(r"[(\[][^()\[\]]*[)\]]", " ", piece)
    inlined = re.sub(r"[()\[\]]", " ", piece)
    variants: list[str] = []
    for cand in [without, inlined, *inner]:
        n = normalize(cand)
        if n and n not in variants:
            variants.append(n)
    slash_parts: list[str] = []
    base = re.sub(r"[(\[][^()\[\]]*[)\]]", " ", piece)
    if "/" in base:
        for part in base.split("/"):
            n = normalize(part)
            if n and n not in slash_parts:
                slash_parts.append(n)
    return variants, slash_parts


def parse_inci(text: str) -> list[ParsedItem]:
    if not text or not text.strip():
        return []
    text = unicodedata.normalize("NFKC", text).replace("\u00a0", " ").replace("\r", "\n")
    text = _join_wrapped_lines(text)
    text = _strip_header(text)

    has_separators = any(c in text for c in _SEPARATORS)
    if not has_separators and "\n" in text:
        # Нет запятых — значит, ингредиенты записаны по одному на строке.
        text = text.replace("\n", ",")
    else:
        text = re.sub(r"\s*\n\s*", " ", text)

    # «может содержать» — отдельный блок
    m = _MAY_CONTAIN.search(text)
    main, extra = (text[: m.start()], text[m.end():]) if m else (text, "")

    items: list[ParsedItem] = []
    seen: set[str] = set()
    for chunk, may in ((main, False), (extra, True)):
        for piece in _split_top_level(chunk):
            piece = piece.strip(" \t\n.:")
            if not piece:
                continue
            pct = None
            pm = _PCT.search(piece)
            if pm:
                pct = float(pm.group(1).replace(",", "."))
                piece = _PCT.sub(" ", piece)
            piece = _LEADING_NUM.sub("", piece)
            piece = _FOOTNOTE.sub(" ", piece)
            piece = re.sub(r"\s+", " ", piece).strip(" .:")
            if not re.search(r"[A-Za-zА-Яа-яЁё]", piece):
                continue
            if len(piece) > MAX_ITEM_LEN:
                piece = piece[:MAX_ITEM_LEN]
            variants, slash_parts = _build_variants(piece)
            if not variants:
                continue
            key = variants[0]
            if key in seen:
                continue
            seen.add(key)
            items.append(
                ParsedItem(position=len(items) + 1, raw=piece, variants=variants,
                           slash_parts=slash_parts, may_contain=may, pct=pct)
            )
    return items
