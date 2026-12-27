"""Настройки приложения (из переменных окружения)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "sqlite:///./inci.db"))

    # Порог «вердикт возможен»: доля распознанных ингредиентов и уверенность OCR.
    min_coverage: float = field(default_factory=lambda: _env_float("MIN_COVERAGE", 0.8))
    min_ocr_confidence: float = field(default_factory=lambda: _env_float("MIN_OCR_CONFIDENCE", 60.0))

    max_text_chars: int = 20_000
    max_image_bytes: int = field(default_factory=lambda: int(_env_float("MAX_IMAGE_BYTES", 8 * 1024 * 1024)))
    max_image_pixels: int = 40_000_000

    # LLM: провайдер anthropic | openai | none | auto (по наличию ключей)
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "auto").lower())
    anthropic_api_key: str = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY", ""))
    anthropic_model: str = field(default_factory=lambda: os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"))
    anthropic_base_url: str = field(default_factory=lambda: os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com"))
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    openai_model: str = field(default_factory=lambda: os.getenv("OPENAI_MODEL", ""))
    openai_base_url: str = field(default_factory=lambda: os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    llm_timeout_s: float = field(default_factory=lambda: _env_float("LLM_TIMEOUT_S", 20.0))

    ocr_langs: str = field(default_factory=lambda: os.getenv("OCR_LANGS", "rus+eng"))

    # Приватность: аллергены и аналогичные данные профиля — чувствительные. По умолчанию в БД
    # сохраняются только агрегаты (вердикт, число флагов, задержка), без текста и профиля.
    store_inputs: bool = field(default_factory=lambda: os.getenv("STORE_INPUTS", "0") == "1")

    # Ограничение частоты запросов с одного IP в минуту (0 — выключено).
    rate_limit_per_min: int = field(default_factory=lambda: int(_env_float("RATE_LIMIT_PER_MIN", 30)))


def get_settings() -> Settings:
    return Settings()
