"""Pydantic-схемы запросов и ответов API."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Severity = Literal["high", "medium", "low"]
Verdict = Literal["avoid", "caution", "uncertain", "ok"]
MatchStatus = Literal["exact", "corrected", "tentative", "colorant", "unrecognized"]
ProductType = Literal["leave_on", "rinse_off", "unknown"]
ProductCategory = Literal["cream", "serum", "toner", "cleanser", "sunscreen", "shampoo", "other"]
AvoidOption = Literal[
    "fragrance", "essential_oils", "drying_alcohol", "sulfates",
    "parabens", "silicones", "mineral_oils", "formaldehyde_releasers",
]

Allergen = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]


class Profile(BaseModel):
    skin_type: Literal["normal", "dry", "oily", "combination"] = "normal"
    sensitive: bool = False
    acne_prone: bool = False
    pregnant_or_nursing: bool = False
    avoid: list[AvoidOption] = Field(default_factory=list, max_length=10)
    allergens: list[Allergen] = Field(default_factory=list, max_length=20)


class AnalyzeRequest(BaseModel):
    text: str = Field(min_length=2, max_length=20_000)
    profile: Profile = Field(default_factory=Profile)
    product_type: ProductType = "unknown"
    product_category: ProductCategory | None = None
    with_explanation: bool = True


class FlagOut(BaseModel):
    ingredient_id: str | None
    name: str
    severity: Severity
    reasons: list[str]
    sources: list[str]
    tentative: bool = False
    positions: list[int]


class ItemOut(BaseModel):
    position: int
    raw: str
    status: MatchStatus
    ingredient_id: str | None = None
    inci: str | None = None
    ru_name: str | None = None
    category: str | None = None
    description: str | None = None
    suggestion: str | None = None
    severity: Severity | None = None
    may_contain: bool = False
    pct: float | None = None


class Explanation(BaseModel):
    summary: str
    per_flag: dict[str, str] = Field(default_factory=dict)
    source: Literal["template", "llm"] = "template"


class Alternative(BaseModel):
    id: str
    name: str
    category: str
    shared: list[str]
    note: str


class AnalysisResult(BaseModel):
    scan_id: str | None = None
    verdict: Verdict
    verdict_title: str
    verdict_reason: str
    coverage: float
    total_items: int
    recognized_items: int
    flags: list[FlagOut]
    items: list[ItemOut]
    unrecognized: list[str]
    notes: list[str]
    ocr_confidence: float | None = None
    extracted_text: str | None = None
    explanation: Explanation | None = None
    alternatives: list[Alternative] = Field(default_factory=list)
    disclaimer: str = (
        "Справочная информация, не медицинская рекомендация. "
        "При аллергии, беременности или заболеваниях кожи проконсультируйтесь с врачом."
    )
    latency_ms: int = 0


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=300)


class AskSource(BaseModel):
    id: str
    title: str
    text: str
    score: float


class AskResponse(BaseModel):
    answered: bool
    answer: str
    sources: list[AskSource]
    source: Literal["template", "llm"] = "template"
    disclaimer: str = "Справочная информация, не медицинская рекомендация."


class FeedbackIn(BaseModel):
    scan_id: str = Field(min_length=8, max_length=64)
    helpful: bool
    issue: Literal["missed_risk", "false_alarm", "wrong_recognition", "other"] | None = None
    comment: str | None = Field(default=None, max_length=1000)
