"""Нормализация строк: общий вид для названий из базы и из пользовательского ввода."""
from __future__ import annotations

import re
import unicodedata

# Кириллические буквы, визуально неотличимые от латинских (частая ошибка OCR и ручного ввода).
_CYR_TO_LAT = {
    "а": "a", "в": "b", "с": "c", "е": "e", "к": "k", "м": "m", "н": "h",
    "о": "o", "р": "p", "т": "t", "х": "x", "у": "y",
}
_CYR_TO_LAT.update({k.upper(): v.upper() for k, v in _CYR_TO_LAT.items()})

_LAT = re.compile(r"[A-Za-z]")
_CYR = re.compile(r"[А-Яа-яЁё]")
_WORD = re.compile(r"\w+", re.UNICODE)


def _fix_word(m: re.Match) -> str:
    w = m.group(0)
    # Правим только «смешанные» слова: часть букв латинские, часть кириллические.
    if _LAT.search(w) and _CYR.search(w):
        return "".join(_CYR_TO_LAT.get(ch, ch) for ch in w)
    return w


def fix_homoglyphs(s: str) -> str:
    return _WORD.sub(_fix_word, s)


def _strip_latin_accents(s: str) -> str:
    out = []
    for ch in s:
        if ord(ch) < 0x250:  # латиница с диакритикой (é, ü ...)
            decomposed = unicodedata.normalize("NFKD", ch)
            out.append("".join(c for c in decomposed if not unicodedata.combining(c)))
        else:
            out.append(ch)  # кириллицу не трогаем (иначе «й» превратится в «и»)
    return "".join(out)


def normalize(s: str) -> str:
    """Приводит название к канонической форме для сравнения."""
    s = unicodedata.normalize("NFKC", s)
    s = fix_homoglyphs(s)
    s = s.casefold().replace("ё", "е")
    s = _strip_latin_accents(s)
    s = s.replace("sulphate", "sulfate")        # британское написание
    s = re.sub(r"[.'’`´]", "", s)              # точки и апострофы удаляем: "Alcohol Denat." == "alcohol denat"
    s = re.sub(r"[\-‐-―_/]", " ", s)           # дефисы и косые -> пробел: "PEG-40" == "peg 40"
    s = re.sub(r"[^\w\s]", " ", s)             # прочая пунктуация -> пробел
    s = re.sub(r"\s+", " ", s).strip()
    return s


def stem_ru(word: str) -> str:
    """Очень грубый стеммер для поиска по названиям аллергенов: «миндаль» ~ «миндального»."""
    w = normalize(word)
    if _CYR.search(w) and len(w) > 5:
        return w[: max(4, len(w) - 2)]
    return w
