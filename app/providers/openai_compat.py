"""Provider untuk API yang kompatibel dengan OpenAI (OpenAI, OpenRouter, Cloudflare Workers AI, Ollama, dll)."""
from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request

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


_OPENAI_EXCLUDE = (
    "embedding", "whisper", "tts", "dall-e", "moderation", "babbage", "davinci",
    "image", "sora", "realtime", "audio", "transcribe", "codex", "search-preview",
    "flux", "stable-diffusion", "rerank", "bge-", "melotts", "resnet", "detr", "unet", "guard",
    "toolcall", "clef", "sqlcoder", "bart-", "m2m100", "vision-instruct",
)


class OpenAICompatProvider(Provider):
    def __init__(
        self,
        api_key: str,
        base_url: str | None = None,
        name: str = "openai",
        default_headers: dict[str, str] | None = None,
    ):
        from openai import OpenAI, Timeout

        self.name = name
        self._api_key = api_key
        self._base_url = base_url
        self.client = OpenAI(
            api_key=api_key or "not-needed",
            base_url=base_url or None,
            timeout=Timeout(22.0, connect=10.0, read=22.0, write=15.0, pool=10.0),
            max_retries=0,
            default_headers=default_headers,
        )

    def _wrap(self, fn):
        import openai

        net_cls: list[type[BaseException]] = [OSError, ConnectionError, TimeoutError]
        for mod_name in ("httpx", "httpx2"):
            try:
                mod = __import__(mod_name)
                exc_t = getattr(mod, "HTTPError", None)
                if isinstance(exc_t, type) and issubclass(exc_t, BaseException):
                    net_cls.append(exc_t)
            except ImportError:
                pass
        net_errors = tuple(net_cls)

        try:
            return fn()
        except ProviderError:
            raise
        except openai.NotFoundError as e:
            raise ModelNotFoundError(str(e)) from e
        except openai.RateLimitError as e:
            raise RateLimitError(str(e)) from e
        except (openai.AuthenticationError, openai.PermissionDeniedError) as e:
            raise AuthError(str(e)) from e
        except (openai.APIConnectionError, openai.APITimeoutError, openai.InternalServerError) as e:
            raise TransientError(str(e)) from e
        except openai.APIStatusError as e:
            sc = getattr(e, "status_code", None)
            if sc == 402:
                raise RateLimitError(f"402 insufficient_quota: {e}") from e
            if sc and sc >= 500:
                raise TransientError(str(e)) from e
            raise ProviderError(str(e)) from e
        except openai.APIError as e:
            raise TransientError(str(e)) from e
        except net_errors as e:
            raise TransientError(f"Koneksi {self.name} timeout/terputus: {e}") from e
        except Exception as e:  # noqa: BLE001
            sig = f"{type(e).__name__} {e}".lower()
            if any(k in sig for k in ("timeout", "timed out", "connection", "network", "eof", "reset")):
                raise TransientError(f"Koneksi {self.name} bermasalah ({type(e).__name__}): {e}") from e
            raise ProviderError(f"{type(e).__name__}: {e}") from e

    def list_models(self) -> list[ModelInfo]:
        def _list():
            out = []
            for m in self.client.models.list():
                mid = getattr(m, "id", "") or ""
                if not mid:
                    continue
                low_id = mid.lower()
                # Abaikan model eksperimental '~...' (seperti ~recursive/flint-latest) dan model non-teks/tool-only
                if low_id.startswith("~") or "/~" in low_id:
                    continue
                if self.name in ("openai", "openrouter", "cloudflare") and any(
                    x in low_id for x in _OPENAI_EXCLUDE
                ):
                    continue
                disp = getattr(m, "name", None) or mid
                out.append(ModelInfo(mid, str(disp)))
            return out

        return self._wrap(_list)

    def _chat(self, model, messages, json_mode, temperature) -> str:
        import time
        import openai

        first_token_limit = 20.0
        wall_clock_limit = 55.0

        kwargs: dict = {"model": model, "messages": messages, "stream": True}
        if self.name == "cloudflare":
            kwargs["max_tokens"] = 4096
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if temperature is not None:
            kwargs["temperature"] = temperature

        def call_streaming() -> str:
            for _ in range(3):
                t0 = time.monotonic()
                stream = None
                try:
                    resp_obj = self.client.chat.completions.create(**kwargs)
                    if not kwargs.get("stream"):
                        choice = resp_obj.choices[0] if resp_obj.choices else None
                        txt = (choice.message.content if choice else None) or ""
                        return txt
                    stream = resp_obj
                    parts: list[str] = []
                    got_first = False
                    for chunk in stream:
                        now = time.monotonic()
                        choices = getattr(chunk, "choices", None) or []
                        delta_txt = ""
                        if choices:
                            delta = getattr(choices[0], "delta", None)
                            delta_txt = (getattr(delta, "content", None) or "") if delta is not None else ""
                        if delta_txt:
                            if not got_first and delta_txt.strip():
                                got_first = True
                            parts.append(delta_txt)
                        if not got_first and (now - t0) > first_token_limit:
                            raise TransientError(
                                f"Model '{model}' terlalu lambat (belum mengeluarkan teks dalam {first_token_limit:.0f} dtk)"
                            )
                        if (now - t0) > wall_clock_limit:
                            raise TransientError(
                                f"Model '{model}' melewati batas waktu {wall_clock_limit:.0f} dtk"
                            )
                    return "".join(parts)
                except openai.BadRequestError as e:
                    msg_low = str(e).lower()
                    if "response_format" in kwargs and (
                        "response_format" in msg_low
                        or "json" in msg_low
                        or self.name in ("openrouter", "cloudflare")
                    ):
                        kwargs.pop("response_format", None)
                        continue
                    if "stream" in kwargs and "stream" in msg_low:
                        kwargs.pop("stream", None)
                        continue
                    if "max_tokens" in kwargs and "max_tokens" in msg_low:
                        kwargs.pop("max_tokens", None)
                        continue
                    if "temperature" in kwargs and "temperature" in msg_low:
                        kwargs.pop("temperature", None)
                        continue
                    raise
                finally:
                    if stream is not None and hasattr(stream, "close"):
                        try:
                            stream.close()
                        except Exception:  # noqa: BLE001
                            pass
            return ""

        text = self._wrap(call_streaming)
        if not text or not text.strip():
            raise BlockedError("Respons kosong dari model AI.")
        return text

    def generate(self, model, system, prompt, json_mode=True, temperature=0.3) -> str:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        return self._chat(model, messages, json_mode, temperature)

    def generate_with_image(self, model, prompt, image, mime="image/png") -> str:
        url = f"data:{mime};base64,{base64.b64encode(image).decode()}"
        messages = [{
            "role": "user",
            "content": [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": url}}],
        }]
        try:
            return self._chat(model, messages, False, 0.0)
        except BlockedError:
            return ""


class OpenRouterProvider(OpenAICompatProvider):
    def __init__(self, api_key: str, free_only: bool = True):
        if not api_key:
            raise AuthError("OPENROUTER_API_KEY belum diisi.")
        self.free_only = free_only
        super().__init__(
            api_key=api_key,
            base_url="https://openrouter.ai/api/v1",
            name="openrouter",
            default_headers={
                "HTTP-Referer": "http://localhost:8501",
                "X-Title": "Akkira Novel Translator",
            },
        )

    def list_models(self) -> list[ModelInfo]:
        models = super().list_models()
        if not self.free_only:
            return models
        return [m for m in models if ":free" in m.id.lower() or m.id.lower() == "openrouter/free"]


def _cf_auth_headers(api_key: str, email: str = "") -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if email.strip():
        headers["X-Auth-Email"] = email.strip()
        headers["X-Auth-Key"] = api_key.strip()
    else:
        headers["Authorization"] = f"Bearer {api_key.strip()}"
    return headers


def _cf_api_request(
    url: str,
    api_key: str,
    email: str = "",
    payload: dict | None = None,
    timeout: int = 180,
) -> dict:
    body_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=body_bytes,
        headers=_cf_auth_headers(api_key, email),
        method="POST" if payload is not None else "GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="ignore")[:320]
        except Exception:  # noqa: BLE001
            pass
        if e.code == 404:
            raise ModelNotFoundError(f"Cloudflare (404): {body or e.reason}") from e
        if e.code in (401, 403):
            raise AuthError(f"Cloudflare ({e.code}): {body or e.reason}") from e
        if e.code == 429:
            raise RateLimitError(f"Cloudflare (429): {body or e.reason}") from e
        if e.code >= 500:
            raise TransientError(f"Cloudflare ({e.code}): {body or e.reason}") from e
        raise ProviderError(f"Cloudflare ({e.code}): {body or e.reason}") from e
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
        raise TransientError(f"Masalah jaringan Cloudflare: {e}") from e


def discover_cloudflare_account_id(api_key: str, email: str = "") -> str:
    """Ambil Account ID otomatis dari Cloudflare API bila CLOUDFLARE_ACCOUNT_ID belum diisi."""
    try:
        data = _cf_api_request(
            "https://api.cloudflare.com/client/v4/accounts?per_page=5", api_key, email=email, timeout=20
        )
        res = data.get("result") or []
        if isinstance(res, list) and res and isinstance(res[0], dict):
            return str(res[0].get("id") or "").strip()
    except ProviderError:
        return ""
    return ""


class CloudflareProvider(OpenAICompatProvider):
    def __init__(self, api_key: str, account_id: str = "", email: str = "", base_url: str = ""):
        if not api_key:
            raise AuthError("CLOUDFLARE_API_KEY belum diisi.")
        self.email = (email or "").strip()
        if api_key.strip().startswith("cfk_") and not self.email:
            raise AuthError(
                "Key 'cfk_...' adalah Global API Key Cloudflare yang membutuhkan email akun Cloudflare "
                "(isi CLOUDFLARE_EMAIL di .env), atau gunakan API Token Workers AI."
            )
        acc = (account_id or "").strip()
        burl = (base_url or "").strip().rstrip("/")
        if not burl:
            if not acc:
                acc = discover_cloudflare_account_id(api_key, email=self.email)
            if not acc:
                raise AuthError(
                    "CLOUDFLARE_ACCOUNT_ID belum diisi di .env (dibutuhkan untuk endpoint Cloudflare Workers AI)."
                )
            burl = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/v1"
        self.account_id = acc
        super().__init__(api_key=api_key, base_url=burl, name="cloudflare")

    def list_models(self) -> list[ModelInfo]:
        if self.account_id:
            url = (
                f"https://api.cloudflare.com/client/v4/accounts/{self.account_id}"
                "/ai/models/search?task=Text%20Generation&per_page=100"
            )
            data = _cf_api_request(url, self._api_key, email=self.email, timeout=25)
            items = data.get("result") or []
            out: list[ModelInfo] = []
            for m in items:
                if not isinstance(m, dict):
                    continue
                mid = str(m.get("name") or m.get("id") or "").strip()
                if not mid or any(x in mid.lower() for x in _OPENAI_EXCLUDE):
                    continue
                desc = str(m.get("description") or "")
                out.append(ModelInfo(mid, mid, desc))
            if out:
                return out
        return super().list_models()

    def _chat(self, model, messages, json_mode, temperature) -> str:
        # Bila memakai Global API Key (X-Auth-Email + X-Auth-Key), panggil langsung agar tidak bentrok header Authorization
        if self.email:
            url = f"{self._base_url}/chat/completions"
            payload: dict = {"model": model, "messages": messages, "max_tokens": 4096}
            if temperature is not None:
                payload["temperature"] = temperature
            try:
                data = _cf_api_request(url, self._api_key, email=self.email, payload=payload, timeout=45)
            except ProviderError as e:
                if "max_tokens" in str(e).lower() or "400" in str(e):
                    payload.pop("max_tokens", None)
                    data = _cf_api_request(url, self._api_key, email=self.email, payload=payload, timeout=45)
                else:
                    raise
            # Cloudflare /ai/v1/chat/completions bisa mengembalikan format OpenAI langsung atau dibungkus {"result": ...}
            inner = data.get("result") if isinstance(data.get("result"), dict) and "choices" not in data else data
            choices = (inner or {}).get("choices") or []
            text = ""
            if choices and isinstance(choices[0], dict):
                msg = choices[0].get("message") or {}
                text = str(msg.get("content") or "")
            elif isinstance((inner or {}).get("response"), str):
                text = inner["response"]
            if not text.strip():
                raise BlockedError("Respons kosong dari Cloudflare Workers AI.")
            return text
        return super()._chat(model, messages, json_mode, temperature)
