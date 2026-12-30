"""Provider Gemini memakai SDK resmi terbaru `google-genai`."""
from __future__ import annotations

from .base import (
    AuthError,
    BlockedError,
    ModelInfo,
    ModelNotFoundError,
    Provider,
    ProviderError,
    RateLimitError,
    TransientError,
)

# Model non-teks yang tidak cocok untuk menerjemahkan
_EXCLUDE = ("embedding", "tts", "image", "audio", "live", "aqa", "imagen", "veo", "robotics",
            "computer-use", "native-audio", "lyria", "deep-research", "nano-banana")

_SAFETY_CATEGORIES = (
    "HARM_CATEGORY_HARASSMENT",
    "HARM_CATEGORY_HATE_SPEECH",
    "HARM_CATEGORY_SEXUALLY_EXPLICIT",
    "HARM_CATEGORY_DANGEROUS_CONTENT",
)


class GeminiProvider(Provider):
    name = "gemini"

    def __init__(self, api_key: str):
        if not api_key:
            raise AuthError("GEMINI_API_KEY belum diisi.")
        from google import genai
        from google.genai import types

        self._types = types
        http_opts = types.HttpOptions(
            timeout=45_000,
            retry_options=types.HttpRetryOptions(attempts=1),
        )
        self.client = genai.Client(api_key=api_key, http_options=http_opts)

    def _wrap(self, fn):
        from google.genai import errors

        net_cls: list[type[BaseException]] = [OSError, ConnectionError, TimeoutError]
        for mod_name, attr_name in (
            ("httpx", "HTTPError"),
            ("httpx2", "HTTPError"),
            ("httpcore", "NetworkError"),
            ("httpcore", "TimeoutException"),
            ("httpcore2", "NetworkError"),
            ("httpcore2", "TimeoutException"),
        ):
            try:
                mod = __import__(mod_name)
                exc_t = getattr(mod, attr_name, None)
                if isinstance(exc_t, type) and issubclass(exc_t, BaseException):
                    net_cls.append(exc_t)
            except ImportError:
                pass
        net_errors = tuple(net_cls)

        try:
            return fn()
        except ProviderError:
            raise
        except errors.ClientError as e:
            code = getattr(e, "code", None)
            msg = str(e)
            if code == 404:
                raise ModelNotFoundError(msg) from e
            if code == 429:
                raise RateLimitError(msg) from e
            if code in (401, 403) or (code == 400 and "api key" in msg.lower()):
                raise AuthError(msg) from e
            raise ProviderError(msg) from e
        except errors.ServerError as e:
            raise TransientError(str(e)) from e
        except net_errors as e:
            raise TransientError(f"Koneksi Gemini timeout/terputus: {e}") from e
        except Exception as e:  # noqa: BLE001
            sig = f"{type(e).__name__} {e}".lower()
            if any(k in sig for k in ("timeout", "timed out", "connection", "network", "eof", "reset", "unavailable")):
                raise TransientError(f"Koneksi Gemini bermasalah ({type(e).__name__}): {e}") from e
            raise ProviderError(f"{type(e).__name__}: {e}") from e

    def list_models(self) -> list[ModelInfo]:
        def _list():
            out = []
            for m in self.client.models.list():
                actions = getattr(m, "supported_actions", None) or []
                if actions and "generateContent" not in actions:
                    continue
                mid = (m.name or "").removeprefix("models/")
                if not mid or any(x in mid.lower() for x in _EXCLUDE):
                    continue
                out.append(ModelInfo(mid, m.display_name or mid, m.description or ""))
            return out

        return self._wrap(_list)

    def _config(self, system: str | None, json_mode: bool, temperature: float | None):
        t = self._types
        return t.GenerateContentConfig(
            system_instruction=system or None,
            temperature=temperature,
            response_mime_type="application/json" if json_mode else None,
            safety_settings=[t.SafetySetting(category=c, threshold="BLOCK_NONE") for c in _SAFETY_CATEGORIES],
        )

    @staticmethod
    def _text(resp) -> str:
        text = None
        try:
            text = resp.text
        except Exception:  # noqa: BLE001 - SDK bisa melempar bila tidak ada kandidat
            text = None
        if not text:
            reason = None
            fb = getattr(resp, "prompt_feedback", None)
            if fb is not None and getattr(fb, "block_reason", None):
                reason = fb.block_reason
            elif getattr(resp, "candidates", None):
                reason = resp.candidates[0].finish_reason
            raise BlockedError(f"Respons kosong/diblokir (alasan: {reason})")
        return text

    def generate(self, model, system, prompt, json_mode=True, temperature=0.3) -> str:
        cfg = self._config(system, json_mode, temperature)
        resp = self._wrap(lambda: self.client.models.generate_content(model=model, contents=prompt, config=cfg))
        return self._text(resp)

    def generate_with_image(self, model, prompt, image, mime="image/png") -> str:
        part = self._types.Part.from_bytes(data=image, mime_type=mime)
        cfg = self._config(None, False, 0.0)
        resp = self._wrap(
            lambda: self.client.models.generate_content(model=model, contents=[part, prompt], config=cfg)
        )
        try:
            return self._text(resp)
        except BlockedError:
            return ""
