from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
OUTPUT_DIR = DATA_DIR / "output"
LIBRARY_DIR = DATA_DIR / "library"
CACHE_PATH = DATA_DIR / "cache.sqlite"
FONTS_DIR = ROOT / "fonts"


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


@dataclass
class Settings:
    provider: str = "auto"
    gemini_api_key: str = ""
    openai_api_key: str = ""
    openai_base_url: str = ""
    openrouter_api_key: str = ""
    cloudflare_api_key: str = ""
    cloudflare_email: str = ""
    cloudflare_account_id: str = ""
    cloudflare_base_url: str = ""
    ollama_base_url: str = "http://localhost:11434/v1"
    model: str = ""
    fallback_models: list[str] = field(default_factory=list)
    rpm: int = 6
    concurrency: int = 1
    chunk_tokens: int = 4500


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env", override=True)
    for d in (UPLOAD_DIR, OUTPUT_DIR, LIBRARY_DIR):
        d.mkdir(parents=True, exist_ok=True)
    return Settings(
        provider=_env("PROVIDER", "auto").lower(),
        gemini_api_key=_env("GEMINI_API_KEY") or _env("GOOGLE_API_KEY"),
        openai_api_key=_env("OPENAI_API_KEY"),
        openai_base_url=_env("OPENAI_BASE_URL"),
        openrouter_api_key=_env("OPENROUTER_API_KEY"),
        cloudflare_api_key=_env("CLOUDFLARE_API_KEY") or _env("CLOUDFLARE_API_TOKEN"),
        cloudflare_email=_env("CLOUDFLARE_EMAIL"),
        cloudflare_account_id=_env("CLOUDFLARE_ACCOUNT_ID"),
        cloudflare_base_url=_env("CLOUDFLARE_BASE_URL"),
        ollama_base_url=_env("OLLAMA_BASE_URL", "http://localhost:11434/v1"),
        model=_env("MODEL"),
        fallback_models=[m.strip() for m in _env("FALLBACK_MODELS").split(",") if m.strip()],
        rpm=_env_int("REQUESTS_PER_MINUTE", 6),
        concurrency=max(1, _env_int("CONCURRENCY", 1)),
        chunk_tokens=_env_int("CHUNK_TOKENS", 4500),
    )
