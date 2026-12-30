from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


class ProviderError(Exception):
    """Error umum dari provider AI."""


class ModelNotFoundError(ProviderError):
    """Model tidak ada / sudah dipensiunkan (HTTP 404)."""


class RateLimitError(ProviderError):
    """Kena batas kuota / request per menit (HTTP 429)."""


class TransientError(ProviderError):
    """Error sementara (server 5xx, jaringan). Aman untuk di-retry."""


class BlockedError(ProviderError):
    """Respons diblokir filter keamanan atau kosong."""


class AuthError(ProviderError):
    """API key salah / tidak punya akses."""


@dataclass
class ModelInfo:
    id: str
    display_name: str = ""
    description: str = ""


class Provider(ABC):
    name: str = "base"

    @abstractmethod
    def list_models(self) -> list[ModelInfo]:
        """Daftar model yang BENAR-BENAR tersedia untuk API key ini."""

    @abstractmethod
    def generate(
        self, model: str, system: str, prompt: str, json_mode: bool = True, temperature: float = 0.3
    ) -> str: ...

    @abstractmethod
    def generate_with_image(
        self, model: str, prompt: str, image: bytes, mime: str = "image/png"
    ) -> str: ...
