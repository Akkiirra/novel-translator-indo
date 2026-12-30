from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import re

from app.config import Settings

from .base import (  # noqa: F401
    AuthError,
    BlockedError,
    ModelInfo,
    ModelNotFoundError,
    Provider,
    ProviderError,
    RateLimitError,
    TransientError,
)

PROVIDERS = ("auto", "gemini", "openai", "openrouter", "cloudflare", "ollama")
PROVIDER_LABELS = {
    "gemini": "Gemini",
    "openai": "OpenAI",
    "openrouter": "OpenRouter",
    "cloudflare": "Cloudflare",
    "ollama": "Ollama",
    "groq": "Groq",
    "deepseek": "DeepSeek",
    "mistral": "Mistral",
    "xai": "xAI",
    "together": "Together",
    "fireworks": "Fireworks",
    "cerebras": "Cerebras",
    "nvidia": "Nvidia",
    "siliconflow": "SiliconFlow",
    "perplexity": "Perplexity",
    "sambanova": "SambaNova",
    "cohere": "Cohere",
    "hyperbolic": "Hyperbolic",
    "novita": "Novita",
    "chutes": "Chutes",
    "lmstudio": "LM Studio",
    "custom": "Custom AI",
}

KNOWN_OPENAI_URLS: dict[str, tuple[str, str]] = {
    "openai": ("https://api.openai.com/v1", "OpenAI"),
    "chatgpt": ("https://api.openai.com/v1", "OpenAI"),
    "groq": ("https://api.groq.com/openai/v1", "Groq"),
    "deepseek": ("https://api.deepseek.com/v1", "DeepSeek"),
    "mistral": ("https://api.mistral.ai/v1", "Mistral"),
    "mistralai": ("https://api.mistral.ai/v1", "Mistral"),
    "xai": ("https://api.x.ai/v1", "xAI"),
    "grok": ("https://api.x.ai/v1", "xAI"),
    "together": ("https://api.together.xyz/v1", "Together"),
    "togetherai": ("https://api.together.xyz/v1", "Together"),
    "fireworks": ("https://api.fireworks.ai/inference/v1", "Fireworks"),
    "fireworksai": ("https://api.fireworks.ai/inference/v1", "Fireworks"),
    "cerebras": ("https://api.cerebras.ai/v1", "Cerebras"),
    "nvidia": ("https://integrate.api.nvidia.com/v1", "Nvidia"),
    "nim": ("https://integrate.api.nvidia.com/v1", "Nvidia"),
    "nvidianim": ("https://integrate.api.nvidia.com/v1", "Nvidia"),
    "siliconflow": ("https://api.siliconflow.cn/v1", "SiliconFlow"),
    "perplexity": ("https://api.perplexity.ai", "Perplexity"),
    "sambanova": ("https://api.sambanova.ai/v1", "SambaNova"),
    "cohere": ("https://api.cohere.ai/compatibility/v1", "Cohere"),
    "hyperbolic": ("https://api.hyperbolic.xyz/v1", "Hyperbolic"),
    "novita": ("https://api.novita.ai/v3/openai", "Novita"),
    "novitaai": ("https://api.novita.ai/v3/openai", "Novita"),
    "chutes": ("https://llm.chutes.ai/v1", "Chutes"),
    "ollama": ("http://localhost:11434/v1", "Ollama"),
    "lmstudio": ("http://localhost:1234/v1", "LM Studio"),
}


class PinnedModelProvider(Provider):
    """Bungkus provider dengan model pilihan manual agar tetap bisa dipakai meski endpoint tidak punya /models."""

    def __init__(self, inner: Provider, pinned_models: list[str] | None = None):
        self.inner = inner
        self.name = inner.name
        self.pinned_models = [m.strip() for m in (pinned_models or []) if m and m.strip()]

    def list_models(self) -> list[ModelInfo]:
        fetched: list[ModelInfo] = []
        try:
            fetched = self.inner.list_models()
        except Exception:  # noqa: BLE001
            if not self.pinned_models:
                raise
        seen: set[str] = set()
        out: list[ModelInfo] = []
        for pm in self.pinned_models:
            if pm not in seen:
                seen.add(pm)
                out.append(ModelInfo(id=pm, display_name=pm))
        for m in fetched:
            if m.id not in seen:
                seen.add(m.id)
                out.append(m)
        return out

    def generate(self, model: str, system: str, prompt: str, json_mode: bool = True, temperature: float = 0.3) -> str:
        return self.inner.generate(model, system, prompt, json_mode=json_mode, temperature=temperature)

    def generate_with_image(self, model: str, prompt: str, image: bytes, mime: str = "image/png") -> str:
        return self.inner.generate_with_image(model, prompt, image, mime=mime)


def normalize_custom_api_rows(rows: list[dict] | None) -> list[dict]:
    """Bersihkan baris Tabel API AI yang aktif dan valid."""
    valid: list[dict] = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        active = r.get("active", True)
        if isinstance(active, str):
            active = active.strip().lower() not in ("false", "0", "no", "")
        if not bool(active):
            continue
        prov_name = str(r.get("provider") or "").strip()
        api_key = str(r.get("api_key") or "").strip()
        base_url = str(r.get("base_url") or "").strip()
        model_hint = str(r.get("model") or "").strip()
        p_slug = re.sub(r"[^a-z0-9]+", "", prov_name.lower())
        is_local = p_slug in ("ollama", "lmstudio") or base_url.startswith(("http://localhost", "http://127.0.0.1"))
        if not api_key and not is_local:
            continue
        valid.append(
            {
                "active": True,
                "provider": prov_name,
                "api_key": api_key,
                "base_url": base_url,
                "model": model_hint,
            }
        )
    return valid


def _detect_custom_row_target(row: dict) -> tuple[str, str, str]:
    """Deteksi `(jenis_driver, base_url, label_tampilan)` dari nama AI, prefix API key, atau Base URL."""
    prov_raw = row["provider"]
    key = row["api_key"]
    burl = row["base_url"]
    p_slug = re.sub(r"[^a-z0-9]+", "", prov_raw.lower())

    if burl:
        if "generativelanguage.googleapis.com" in burl and "openai" not in burl:
            return "gemini", "", prov_raw or "Gemini"
        if "openrouter.ai" in burl:
            return "openrouter", burl, prov_raw or "OpenRouter"
        return "openai_compat", burl.rstrip("/"), prov_raw or "Custom AI"

    if p_slug in ("gemini", "google", "googleai", "googleaistudio", "aistudio"):
        return "gemini", "", prov_raw or "Gemini"
    if p_slug in ("openrouter", "or"):
        return "openrouter", "", prov_raw or "OpenRouter"
    if p_slug in ("cloudflare", "cf", "workersai", "cloudflareai"):
        return "cloudflare", "", prov_raw or "Cloudflare"
    if p_slug in KNOWN_OPENAI_URLS:
        u, lbl = KNOWN_OPENAI_URLS[p_slug]
        return "openai_compat", u, prov_raw or lbl

    # Deteksi otomatis dari awalan (prefix) API key bila nama provider kosong atau kustom
    if key.startswith(("AIza", "AQ.")):
        return "gemini", "", prov_raw or "Gemini"
    if key.startswith("sk-or-"):
        return "openrouter", "", prov_raw or "OpenRouter"
    if key.startswith("cfk_"):
        return "cloudflare", "", prov_raw or "Cloudflare"
    if key.startswith("gsk_"):
        return "openai_compat", KNOWN_OPENAI_URLS["groq"][0], prov_raw or "Groq"
    if key.startswith("xai-"):
        return "openai_compat", KNOWN_OPENAI_URLS["xai"][0], prov_raw or "xAI"
    if key.startswith("csk-"):
        return "openai_compat", KNOWN_OPENAI_URLS["cerebras"][0], prov_raw or "Cerebras"
    if key.startswith("nvapi-"):
        return "openai_compat", KNOWN_OPENAI_URLS["nvidia"][0], prov_raw or "Nvidia"
    if key.startswith("fw_"):
        return "openai_compat", KNOWN_OPENAI_URLS["fireworks"][0], prov_raw or "Fireworks"
    if key.startswith("pplx-"):
        return "openai_compat", KNOWN_OPENAI_URLS["perplexity"][0], prov_raw or "Perplexity"
    if key.startswith("sk-"):
        return "openai_compat", KNOWN_OPENAI_URLS["openai"][0], prov_raw or "OpenAI"

    raise AuthError(
        f"Provider '{prov_raw or 'Custom'}' belum dikenal otomatis — silakan isi kolom Base URL "
        "(contoh: https://api.deepseek.com/v1 atau endpoint OpenAI-compatible milikmu)."
    )


def build_custom_unified_provider(rows: list[dict], settings: Settings) -> tuple[UnifiedProvider, list[str]]:
    """Bangun UnifiedProvider dari Tabel API AI yang diisi user, kembalikan `(provider, daftar_model_prioritas)`."""
    from .gemini import GeminiProvider
    from .openai_compat import CloudflareProvider, OpenAICompatProvider, OpenRouterProvider

    clean_rows = normalize_custom_api_rows(rows)
    sub_provs: dict[str, Provider] = {}
    labels: dict[str, str] = {}
    errors: dict[str, str] = {}
    pinned_full_ids: list[str] = []
    used_keys: dict[str, int] = {}

    for row in clean_rows:
        try:
            driver, burl, disp_lbl = _detect_custom_row_target(row)
            base_id = re.sub(r"[^a-z0-9]+", "", disp_lbl.lower()) or "custom"
            cnt = used_keys.get(base_id, 0) + 1
            used_keys[base_id] = cnt
            slot = base_id if cnt == 1 else f"{base_id}_{cnt}"
            slot_lbl = disp_lbl if cnt == 1 else f"{disp_lbl} #{cnt}"

            if driver == "gemini":
                p_inst: Provider = GeminiProvider(row["api_key"])
            elif driver == "openrouter":
                p_inst = OpenRouterProvider(row["api_key"], free_only=False)
            elif driver == "cloudflare":
                p_inst = CloudflareProvider(
                    row["api_key"],
                    account_id=settings.cloudflare_account_id,
                    email=settings.cloudflare_email,
                    base_url=burl or settings.cloudflare_base_url,
                )
            else:
                p_inst = OpenAICompatProvider(row["api_key"] or "not-needed", base_url=burl, name=slot)

            pinned = [m.strip() for m in row["model"].split(",") if m.strip()] if row["model"] else []
            if pinned:
                p_inst = PinnedModelProvider(p_inst, pinned)
                for pm in pinned:
                    pinned_full_ids.append(f"{slot}::{pm}")

            sub_provs[slot] = p_inst
            labels[slot] = slot_lbl
        except Exception as e:  # noqa: BLE001
            err_lbl = row.get("provider") or "API Kustom"
            errors[err_lbl] = f"{type(e).__name__}: {e}"

    if not sub_provs and errors:
        msg = "; ".join(f"{k}: {v}" for k, v in errors.items())
        raise AuthError(msg)

    uni = UnifiedProvider(settings, sub_providers=sub_provs, custom_labels=labels)
    uni.errors.update(errors)
    return uni, pinned_full_ids


def verify_single_api_key(raw_input: str, settings: Settings) -> tuple[dict, list[ModelInfo], str]:
    """Deteksi & validasi langsung 1 API Key dari textbox tunggal; lempar AuthError/ProviderError bila gagal."""
    raw = (raw_input or "").strip()
    if not raw:
        raise AuthError("API Key tidak boleh kosong.")

    prov_hint = ""
    base_url = ""
    api_key = raw
    # Opsional: dukung format "https://endpoint/v1|API_KEY" atau "deepseek:API_KEY" bila user memakai endpoint khusus
    if "|" in raw:
        left, right = raw.split("|", 1)
        left, right = left.strip(), right.strip()
        if left.startswith(("http://", "https://")):
            base_url, api_key = left, right
        else:
            prov_hint, api_key = left, right

    candidates: list[dict] = [
        {"active": True, "provider": prov_hint, "api_key": api_key, "base_url": base_url, "model": ""}
    ]
    # Bila key berawalan "sk-" (tanpa sk-or-) gagal di OpenAI, coba otomatis ke DeepSeek & SiliconFlow
    if not prov_hint and not base_url and api_key.startswith("sk-") and not api_key.startswith("sk-or-"):
        candidates.append({"active": True, "provider": "DeepSeek", "api_key": api_key, "base_url": "", "model": ""})
        candidates.append({"active": True, "provider": "SiliconFlow", "api_key": api_key, "base_url": "", "model": ""})

    last_err: Exception | None = None
    for cand in candidates:
        try:
            uni, _ = build_custom_unified_provider([cand], settings)
            models = uni.list_models()
            if not models:
                raise AuthError("API Key tersambung tetapi tidak ada model teks yang tersedia.")
            first_slot = next(iter(uni.providers.keys()), "custom")
            prov_label = uni.labels.get(first_slot, cand["provider"] or "AI")
            cand["provider"] = prov_label
            return cand, models, prov_label
        except Exception as e:  # noqa: BLE001
            last_err = e
            continue

    raise AuthError(str(last_err) if last_err else "API Key tidak valid atau tidak dikenali.")


def canonical_provider_id(row: dict) -> tuple[str, str]:
    """Kembalikan `(provider_id_kanon, label_tampilan)` agar 1 provider memiliki 1 slot di map konfigurasi."""
    driver, _burl, disp_lbl = _detect_custom_row_target(row)
    if driver in ("gemini", "openrouter", "cloudflare"):
        return driver, PROVIDER_LABELS.get(driver, disp_lbl)
    slug = re.sub(r"[^a-z0-9]+", "", disp_lbl.lower()) or "custom"
    for k, (_u, std_lbl) in KNOWN_OPENAI_URLS.items():
        if slug == k or slug == re.sub(r"[^a-z0-9]+", "", std_lbl.lower()):
            canon = re.sub(r"[^a-z0-9]+", "", std_lbl.lower())
            return canon, std_lbl
    return slug, disp_lbl


def normalize_provider_api_map(stored: object) -> dict[str, dict]:
    """Normalisasi penyimpanan API ke struktur map per-provider: `{provider_id: {provider, api_key, base_url, model}}`."""
    out: dict[str, dict] = {}
    if isinstance(stored, dict):
        items = list(stored.items())
        for k, val in items:
            if isinstance(val, str):
                row = {"active": True, "provider": str(k), "api_key": val.strip(), "base_url": "", "model": ""}
            elif isinstance(val, dict):
                row = {
                    "active": val.get("active", True),
                    "provider": str(val.get("provider") or k).strip(),
                    "api_key": str(val.get("api_key") or "").strip(),
                    "base_url": str(val.get("base_url") or "").strip(),
                    "model": str(val.get("model") or "").strip(),
                }
            else:
                continue
            cleaned = normalize_custom_api_rows([row])
            if not cleaned:
                continue
            r0 = cleaned[0]
            try:
                pid, lbl = canonical_provider_id(r0)
            except Exception:  # noqa: BLE001
                pid = re.sub(r"[^a-z0-9]+", "", str(k).lower()) or "custom"
                lbl = r0["provider"] or pid.capitalize()
            r0["provider"] = lbl
            out[pid] = r0
    elif isinstance(stored, list):
        for r0 in normalize_custom_api_rows(stored):
            try:
                pid, lbl = canonical_provider_id(r0)
            except Exception:  # noqa: BLE001
                pid = re.sub(r"[^a-z0-9]+", "", r0["provider"].lower()) or "custom"
                lbl = r0["provider"] or pid.capitalize()
            r0["provider"] = lbl
            out[pid] = r0
    return out


def upsert_provider_api_map(stored_map: dict | None, verified_row: dict) -> tuple[dict[str, dict], str, bool]:
    """Tambahkan atau perbarui API Key untuk satu provider tanpa menghapus provider lain."""
    merged = normalize_provider_api_map(stored_map or {})
    pid, lbl = canonical_provider_id(verified_row)
    was_existing = pid in merged
    entry = dict(verified_row)
    entry["active"] = True
    entry["provider"] = lbl
    merged[pid] = entry
    return merged, pid, was_existing


def build_merged_unified_provider(
    settings: Settings,
    api_map: dict | list | None = None,
) -> tuple[UnifiedProvider, list[str]]:
    """Gabungkan semua provider aktif dari `.env` DAN map API Key user (additive merge + override per provider)."""
    from .gemini import GeminiProvider
    from .openai_compat import CloudflareProvider, OpenAICompatProvider, OpenRouterProvider

    norm_map = normalize_provider_api_map(api_map)
    sub_provs: dict[str, Provider] = {}
    labels: dict[str, str] = dict(PROVIDER_LABELS)
    errors: dict[str, str] = {}
    pinned_full_ids: list[str] = []

    # 1) Muat seluruh provider bawaan dari .env yang tidak di-override oleh key baru di api_map
    for pname in configured_provider_names(settings):
        if pname in norm_map:
            continue
        try:
            sub_provs[pname] = get_provider(pname, settings)
        except Exception as e:  # noqa: BLE001
            errors[pname] = f"{type(e).__name__}: {e}"

    # 2) Gabungkan (merge/override) seluruh provider dari api_map milik user dengan key masing-masing
    for pid, row in norm_map.items():
        try:
            driver, burl, disp_lbl = _detect_custom_row_target(row)
            if driver == "gemini":
                p_inst: Provider = GeminiProvider(row["api_key"])
            elif driver == "openrouter":
                p_inst = OpenRouterProvider(row["api_key"], free_only=False)
            elif driver == "cloudflare":
                p_inst = CloudflareProvider(
                    row["api_key"],
                    account_id=settings.cloudflare_account_id,
                    email=settings.cloudflare_email,
                    base_url=burl or settings.cloudflare_base_url,
                )
            else:
                p_inst = OpenAICompatProvider(row["api_key"] or "not-needed", base_url=burl, name=pid)

            pinned = [m.strip() for m in row.get("model", "").split(",") if m.strip()]
            if pinned:
                p_inst = PinnedModelProvider(p_inst, pinned)
                for pm in pinned:
                    pinned_full_ids.append(f"{pid}::{pm}")

            sub_provs[pid] = p_inst
            labels[pid] = disp_lbl
            errors.pop(pid, None)
        except Exception as e:  # noqa: BLE001
            err_lbl = row.get("provider") or pid
            errors[pid] = f"{type(e).__name__}: {e}"
            labels.setdefault(pid, err_lbl)

    if not sub_provs and not errors:
        raise AuthError(
            "Belum ada API key yang aktif. Tambahkan API Key melalui Pengaturan AI atau isi di .env."
        )
    if not sub_provs and errors:
        msg = "; ".join(f"{labels.get(k, k)}: {v}" for k, v in errors.items())
        raise AuthError(msg)

    uni = UnifiedProvider(settings, sub_providers=sub_provs, custom_labels=labels)
    uni.errors.update(errors)
    return uni, pinned_full_ids


def configured_provider_names(settings: Settings) -> list[str]:
    """Daftar provider yang API key-nya sudah terisi di .env."""
    names: list[str] = []
    if settings.gemini_api_key:
        names.append("gemini")
    if settings.openrouter_api_key:
        names.append("openrouter")
    if settings.cloudflare_api_key:
        names.append("cloudflare")
    if settings.openai_api_key:
        names.append("openai")
    if not names and settings.provider == "ollama":
        names.append("ollama")
    return names


class UnifiedProvider(Provider):
    """Gabungkan semua provider aktif (.env) menjadi satu daftar model tunggal + fallback lintas-provider."""

    name = "auto"

    def __init__(
        self,
        settings: Settings,
        sub_providers: dict[str, Provider] | None = None,
        custom_labels: dict[str, str] | None = None,
    ):
        self.settings = settings
        self.providers: dict[str, Provider] = {}
        self.labels: dict[str, str] = dict(PROVIDER_LABELS)
        if custom_labels:
            self.labels.update(custom_labels)
        self.errors: dict[str, str] = {}
        if sub_providers is not None:
            self.providers = dict(sub_providers)
            return
        for pname in configured_provider_names(settings):
            try:
                self.providers[pname] = get_provider(pname, settings)
            except Exception as e:  # noqa: BLE001
                self.errors[pname] = f"{type(e).__name__}: {e}"
        if not self.providers and not self.errors:
            raise AuthError(
                "Belum ada API key yang diisi di .env (isi minimal salah satu: GEMINI_API_KEY, "
                "OPENROUTER_API_KEY, CLOUDFLARE_API_KEY, atau OPENAI_API_KEY)."
            )
        if not self.providers and self.errors:
            msg = "; ".join(f"{PROVIDER_LABELS.get(k, k)}: {v}" for k, v in self.errors.items())
            raise AuthError(msg)

    def _resolve(self, model: str) -> tuple[Provider, str]:
        if "::" in model:
            pname, raw_id = model.split("::", 1)
            prov = self.providers.get(pname)
            if prov is None:
                err = self.errors.get(pname)
                raise ModelNotFoundError(f"Provider '{pname}' tidak aktif ({err or 'belum dikonfigurasi'}).")
            return prov, raw_id
        if self.providers:
            first_prov = next(iter(self.providers.values()))
            return first_prov, model
        raise AuthError("Tidak ada provider aktif.")

    def list_models(self) -> list[ModelInfo]:
        if not self.providers:
            return []
        merged: list[ModelInfo] = []

        def _fetch(item: tuple[str, Provider]) -> tuple[str, list[ModelInfo], str | None]:
            pname, prov = item
            try:
                return pname, prov.list_models(), None
            except Exception as e:  # noqa: BLE001
                return pname, [], f"{type(e).__name__}: {e}"

        with ThreadPoolExecutor(max_workers=max(1, len(self.providers))) as ex:
            results = list(ex.map(_fetch, self.providers.items()))

        for pname, models, err in results:
            if err:
                self.errors[pname] = err
                continue
            self.errors.pop(pname, None)
            badge = self.labels.get(pname, PROVIDER_LABELS.get(pname, pname))
            for m in models:
                raw_disp = m.display_name if (m.display_name and m.display_name != m.id) else m.id
                label = f"[{badge}] {m.id}"
                desc = m.description or raw_disp
                merged.append(ModelInfo(id=f"{pname}::{m.id}", display_name=label, description=desc))

        if not merged and self.errors:
            msg = "; ".join(f"{self.labels.get(k, PROVIDER_LABELS.get(k, k))}: {v}" for k, v in self.errors.items())
            raise ProviderError(msg)
        return merged

    def generate(self, model, system, prompt, json_mode=True, temperature=0.3) -> str:
        prov, raw_id = self._resolve(model)
        return prov.generate(raw_id, system, prompt, json_mode=json_mode, temperature=temperature)

    def generate_with_image(self, model, prompt, image, mime="image/png") -> str:
        prov, raw_id = self._resolve(model)
        return prov.generate_with_image(raw_id, prompt, image, mime=mime)


def get_provider(
    name: str,
    settings: Settings,
    api_key: str | None = None,
    base_url: str | None = None,
) -> Provider:
    name = (name or "auto").lower()
    if name in ("auto", "all", "unified"):
        return UnifiedProvider(settings)
    if name == "gemini":
        from .gemini import GeminiProvider

        return GeminiProvider(api_key if api_key is not None else settings.gemini_api_key)
    if name == "openai":
        from .openai_compat import OpenAICompatProvider

        key = api_key if api_key is not None else settings.openai_api_key
        if not key:
            raise AuthError("OPENAI_API_KEY belum diisi.")
        return OpenAICompatProvider(key, base_url or settings.openai_base_url or None, name="openai")
    if name == "openrouter":
        from .openai_compat import OpenRouterProvider

        key = api_key if api_key is not None else settings.openrouter_api_key
        return OpenRouterProvider(key)
    if name == "cloudflare":
        from .openai_compat import CloudflareProvider

        key = api_key if api_key is not None else settings.cloudflare_api_key
        return CloudflareProvider(
            key,
            account_id=settings.cloudflare_account_id,
            email=settings.cloudflare_email,
            base_url=base_url or settings.cloudflare_base_url,
        )
    if name == "ollama":
        from .openai_compat import OpenAICompatProvider

        return OpenAICompatProvider("ollama", base_url or settings.ollama_base_url, name="ollama")
    raise ValueError(f"Provider tidak dikenal: {name}")


def rank_models(models: list[ModelInfo], preferred: str = "") -> list[str]:
    """Urutkan model teks lintas provider (cepat, stabil & hemat/gratis di atas)."""
    ids = [m.id for m in models]

    def score(mid: str) -> tuple[int, str]:
        pname, raw = mid.split("::", 1) if "::" in mid else ("", mid)
        low = raw.lower()
        if preferred and (mid == preferred or raw == preferred):
            return (0, mid)

        is_preview = bool(re.search(r"preview|exp|beta", low)) and ":free" not in low
        # Model reasoning / thinking panjang atau eksperimental ditaruh paling belakang karena lambat untuk terjemahan novel
        is_slow_thinker = bool(
            re.search(r"(?:^|[-_/])(r1|qwq|thinking|reasoner|flint|toolcall|clef)(?:$|[-_/:.])|nemotron.*ultra", low)
        ) or low.startswith("~")
        if is_slow_thinker:
            return (9, mid)

        # OpenRouter: utamakan model :free besar & cepat (lebih stabil untuk JSON panjang)
        if pname == "openrouter":
            is_free = ":free" in low
            top_strong = bool(
                re.search(r"deepseek|qwen.*(?:72b|32b|235b|max|plus)|llama-3\.3-70b|gemini.*flash|gemma-3-27b", low)
            )
            strong = bool(re.search(r"gemini|deepseek|qwen|llama-3\.[13]|mistral|claude|gpt-4", low))
            if is_free and top_strong:
                return (1, mid)
            if is_free and strong:
                return (3, mid)
            if is_free:
                return (5, mid)
            if strong and any(x in low for x in ("flash", "mini", "haiku", "v3", "turbo")):
                return (6, mid)
            return (7, mid)

        # Cloudflare Workers AI: utamakan model besar (70B/72B/32B) dulu sebelum model kecil (24B/12B)
        if pname == "cloudflare":
            if re.search(r"llama-3\.3-70b|qwen2\.5-72b|qwen.*32b|gemma-3-27b", low):
                return (2, mid)
            if re.search(r"mistral-small-3\.1|gemma-3-12b|llama-3\.1-70b|llama-3\.2-90b", low):
                return (3, mid)
            if re.search(r"llama-3\.[12]|qwen|mistral|gemma", low) and not re.search(r"-1b|-3b", low):
                return (5, mid)
            return (7, mid)

        if "gemma" in low:
            return (8, mid)
        if not is_preview:
            if re.search(r"gemini-4.*hydrogen", low):
                return (1, mid)
            if re.search(r"gemini-4.*helium", low):
                return (2, mid)
            if re.search(r"gemini.*flash$", low) or re.search(r"gemini-[0-9.]+-flash\b", low):
                return (3, mid)
            if re.search(r"gemini.*flash-lite", low):
                return (4, mid)
            if "gemini-" in low:
                return (5, mid)
            if re.search(r"^gpt-4\.1-mini|^gpt-4o-mini|^gpt-.*mini", low):
                return (2, mid)
            if re.search(r"^gpt-.*nano", low):
                return (3, mid)
            if re.search(r"^gpt-", low):
                return (5, mid)
            return (6, mid)
        return (7, mid)

    return sorted(ids, key=score)


def pick_auto_fallbacks(ranked_ids: list[str], primary: str) -> list[str]:
    """Susun antrean model cadangan memakai SELURUH model AI yang tersedia, diselang-seling antar provider."""
    buckets: dict[str, list[str]] = {}
    for mid in ranked_ids:
        if mid == primary:
            continue
        pname = mid.split("::", 1)[0] if "::" in mid else ""
        buckets.setdefault(pname, []).append(mid)

    # Selang-seling antar provider (round-robin) sesuai urutan ranking agar saat 1 server sibuk/limit
    # langsung lompat ke API lain, namun tetap mencakup 100% semua model AI yang ada.
    interleaved: list[str] = []
    p_order = list(buckets.keys())
    idx = 0
    while True:
        added = False
        for pk in p_order:
            if idx < len(buckets[pk]):
                interleaved.append(buckets[pk][idx])
                added = True
        if not added:
            break
        idx += 1
    return interleaved


def pick_default_model(models: list[ModelInfo], preferred: str = "") -> str | None:
    """Pilih model default terbaik dari daftar yang tersedia (tanpa hardcode nama model)."""
    ranked = rank_models(models, preferred)
    return ranked[0] if ranked else None
