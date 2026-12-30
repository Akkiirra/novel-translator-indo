"""Mesin penerjemah: rate limit, retry, fallback model, glosarium, konteks, cache/resume."""
from __future__ import annotations

import hashlib
import json
import logging
import queue
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

from app.builders.common import extract_series_info
from app.core.cache import Cache
from app.core.chunker import make_chunks
from app.core.document import Book, Chapter
from app.providers.base import (
    AuthError,
    BlockedError,
    ModelNotFoundError,
    Provider,
    ProviderError,
    RateLimitError,
    TransientError,
)

from . import prompts

log = logging.getLogger(__name__)

ProgressFn = Callable[[int, int, str], None]


class TranslationCancelled(Exception):
    pass


class ChunkFailed(Exception):
    pass


@dataclass
class TranslateOptions:
    source_lang: str = "en"
    honorific: str = "keep"  # keep | localize
    style_notes: str = ""
    chunk_tokens: int = 2500
    temperature: float = 0.3
    concurrency: int = 1
    use_cache: bool = True  # False = terjemahkan ulang (hasil baru tetap disimpan)
    series_key: str = ""  # kunci seri novel untuk berbagi memori terjemahan antarvolume
    chapter_indices: set[int] | None = None  # None = semua bab; set indeks = hanya bab terpilih


@dataclass
class TranslateStats:
    chunks_total: int = 0
    chunks_done: int = 0
    cached: int = 0
    requests: int = 0
    failed_paragraphs: int = 0
    warnings: list[str] = field(default_factory=list)


def parse_json(text: str):
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        s, e = t.find("{"), t.rfind("}")
        if s != -1 and e > s:
            return json.loads(t[s:e + 1])
        raise


_TAG_MARKER_RE = re.compile(r"(?:^|\n)\s*@@\s*([0-9]+|[sS])\s*@@[ \t]*")
_BRACKET_MARKER_RE = re.compile(r"(?:^|\n)\s*\[([0-9]+|[sS])\][ \t]+")
_PARTIAL_JSON_ITEM_RE = re.compile(r'"id"\s*:\s*"?(\d+)"?\s*,\s*"text"\s*:\s*"((?:[^"\\]|\\.)*)"')


def parse_translations(text: str) -> tuple[dict[str, str], str, set[str]]:
    """Parse balasan terjemahan ringkas `@@id@@ teks` maupun JSON.

    Mengembalikan `(mapping_id_ke_teks, ringkasan, set_id_yang_pasti_utuh_tidak_terpotong)`.
    """
    t = (text or "").strip()
    t = re.sub(r"^```(?:[a-zA-Z0-9_-]+)?\s*", "", t)
    t = re.sub(r"\s*```$", "", t)
    if not t:
        raise ValueError("Balasan kosong")

    # 1) Format utama hemat-token: @@1@@ ... @@2@@ ... @@S@@ ...
    matches = list(_TAG_MARKER_RE.finditer(t))
    if not matches and not t.lstrip().startswith("{"):
        matches = list(_BRACKET_MARKER_RE.finditer(t))
    if matches:
        out: dict[str, str] = {}
        confirmed_complete: set[str] = set()
        summary = ""
        for idx, m in enumerate(matches):
            tag = m.group(1).upper()
            seg_start = m.end()
            has_following_marker = (idx + 1) < len(matches)
            seg_end = matches[idx + 1].start() if has_following_marker else len(t)
            val = t[seg_start:seg_end].strip()
            if tag == "S":
                summary = val
            elif val:
                out[tag] = val
                if has_following_marker:
                    confirmed_complete.add(tag)
        if out:
            return out, summary, confirmed_complete

    # 2) Fallback format JSON penuh atau JSON terpotong (kompatibel penuh dengan provider lama & tes)
    try:
        data = parse_json(t)
        if isinstance(data, dict):
            trs = data.get("t") or data.get("translations") or []
            out = {
                str(x.get("id")): str(x.get("text")).strip()
                for x in trs
                if isinstance(x, dict) and x.get("id") is not None and str(x.get("text") or "").strip()
            }
            if out:
                summary = str(data.get("s") or data.get("summary") or "")
                return out, summary, set(out.keys())
    except ValueError:
        out = {}
        for m in _PARTIAL_JSON_ITEM_RE.finditer(t):
            try:
                unesc = json.loads(f'"{m.group(2)}"').strip()
            except ValueError:
                unesc = m.group(2).strip()
            if unesc:
                out[m.group(1)] = unesc
        if out:
            return out, "", set(out.keys())

    raise ValueError("Format balasan terjemahan tidak valid")


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


_DIALOGUE_START = ("「", "『", "“", '"', "‘", "'", "（", "(")
_HEAD_LIKE_RE = re.compile(
    r"^(?:【[^】]{1,60}】|[◆◇■□●○★☆❖]\s*.{1,70}|"
    r"(?:chapter|bab|part|prologue|epilogue|afterword|contents|table\s+of\s+contents)\b.{0,50}|"
    r"(?:目次|目录|目錄|プロローグ|エピローグ|あとがき|序章|終章|终章|幕間|間章|番外編|番外|奥付|楔子|引子|序言|序幕|尾声|尾聲|后记|後記)|"
    r"第[0-9０-９一二三四五六七八九十百千万两〇零]+\s*[章話话幕部巻卷節节回集篇册冊].{0,40})$",
    re.IGNORECASE,
)


def _is_tm_reusable(text: str) -> bool:
    """Paragraf yang aman dipakai ulang lintas bab/volume tanpa merusak alur pergantian dialog pendek."""
    t = (text or "").strip()
    if not t:
        return False
    if _HEAD_LIKE_RE.match(t):
        return True
    if len(t) >= 20 and not t.startswith(_DIALOGUE_START) and "「" not in t:
        return True
    return False


def _match_exact_glossary(text: str, gloss_map: dict[str, str]) -> str | None:
    t = (text or "").strip()
    if not t or not gloss_map:
        return None
    if t in gloss_map:
        return gloss_map[t]
    if t.startswith("【") and t.endswith("】") and t[1:-1].strip() in gloss_map:
        return f"【{gloss_map[t[1:-1].strip()]}】"
    for pref in ("◆", "◇", "■", "★"):
        if t.startswith(pref):
            rest = t[1:].strip()
            if rest in gloss_map:
                sep = " " if t[1:2] == " " else ""
                return f"{pref}{sep}{gloss_map[rest]}"
    return None


class RateLimiter:
    """Rate limiter per-provider agar saat pindah API (Gemini → OpenRouter/Cloudflare) tidak ikut antre."""

    def __init__(self, rpm: int):
        self.interval = 60.0 / rpm if rpm and rpm > 0 else 0.0
        self._lock = threading.Lock()
        self._next_by_bucket: dict[str, float] = {}

    def wait(self, cancel: threading.Event, bucket: str = "default") -> None:
        if not self.interval:
            return
        with self._lock:
            now = time.monotonic()
            prev_next = self._next_by_bucket.get(bucket, 0.0)
            t = max(now, prev_next)
            self._next_by_bucket[bucket] = t + self.interval
        delay = t - now
        if delay > 0 and cancel.wait(delay):
            raise TranslationCancelled()


class ModelRouter:
    """Mengelola model utama + cadangan. Bila model 404 (dihapus), otomatis pindah."""

    def __init__(self, provider: Provider, primary: str, fallbacks=(), on_switch=None):
        seen, cands = set(), []
        for m in [primary, *fallbacks]:
            if m and m not in seen:
                seen.add(m)
                cands.append(m)
        if not cands:
            raise ValueError("Belum ada model yang dipilih. Pilih model dari daftar terlebih dahulu.")
        self.provider = provider
        self.candidates = cands
        self.exhausted: set[str] = set()
        self.cooldown_until: dict[str, float] = {}
        self.idx = 0
        self._lock = threading.Lock()
        self._discovered = False
        self.on_switch = on_switch

    @property
    def current(self) -> str:
        return self.candidates[self.idx]

    def mark_missing(self, model: str) -> None:
        with self._lock:
            if self.current != model:
                return  # thread lain sudah memindahkan
            if self.idx + 1 < len(self.candidates):
                self.idx += 1
            elif not self._discovered:
                self._discovered = True
                try:
                    available = [m.id for m in self.provider.list_models()]
                except ProviderError:
                    available = []
                new = [m for m in available if m not in self.candidates]
                stable = [m for m in new if not re.search(r"preview|exp", m, re.I)] or new
                if not stable:
                    raise ModelNotFoundError(
                        f"Model '{model}' tidak tersedia dan tidak ada model pengganti. Periksa daftar model."
                    )
                self.candidates.append(stable[0])
                self.idx += 1
            else:
                raise ModelNotFoundError("Semua model yang dicoba tidak tersedia: " + ", ".join(self.candidates))
            new_model = self.current
        if self.on_switch:
            self.on_switch(model, new_model, "tidak tersedia")

    def rotate(
        self,
        model: str,
        permanent: bool = False,
        reason: str = "sedang sibuk",
        cooldown_sec: float = 0.0,
    ) -> bool:
        """Pindah ke model cadangan sehat berikutnya (melewati model yang mati atau sedang masa cooldown)."""
        now = time.monotonic()
        with self._lock:
            if permanent:
                self.exhausted.add(model)
            elif cooldown_sec > 0:
                self.cooldown_until[model] = max(self.cooldown_until.get(model, 0.0), now + cooldown_sec)
            if self.current != model:
                return len(self.exhausted) < len(self.candidates)
            n = len(self.candidates)
            chosen_idx: int | None = None
            # Prioritas 1: pilih model yang tidak exhausted DAN tidak sedang cooldown
            for step in range(1, n + 1):
                nxt = (self.idx + step) % n
                cand = self.candidates[nxt]
                if cand in self.exhausted or (nxt == self.idx and (permanent or cooldown_sec > 0)):
                    continue
                if self.cooldown_until.get(cand, 0.0) <= now:
                    if nxt != self.idx:
                        chosen_idx = nxt
                    break
            # Prioritas 2: bila semua model sedang cooldown sementara, pilih yang masa cooldown-nya paling cepat selesai
            if chosen_idx is None:
                avail = [
                    (self.cooldown_until.get(self.candidates[(self.idx + s) % n], 0.0), (self.idx + s) % n)
                    for s in range(1, n)
                    if self.candidates[(self.idx + s) % n] not in self.exhausted
                ]
                if avail:
                    avail.sort(key=lambda pair: pair[0])
                    chosen_idx = avail[0][1]
            if chosen_idx is None or chosen_idx == self.idx:
                return False
            self.idx = chosen_idx
            new_model = self.current
        if self.on_switch:
            self.on_switch(model, new_model, reason)
        return True


def _pretty_model(mid: str) -> str:
    if "::" in mid:
        pname, raw = mid.split("::", 1)
        return f"{raw} [{pname.capitalize()}]"
    return mid


class Translator:
    def __init__(
        self,
        provider: Provider,
        model: str,
        fallbacks=(),
        cache: Cache | None = None,
        rpm: int = 10,
        max_retries: int = 10,
        log_fn: Callable[[str], None] | None = None,
    ):
        self.provider = provider
        self.cache = cache
        self.limiter = RateLimiter(rpm)
        self.max_retries = max_retries
        self.log_fn = log_fn or log.info
        self.router = ModelRouter(
            provider,
            model,
            fallbacks,
            on_switch=lambda old, new, reason="sedang sibuk": self._log(
                f"⇄ {_pretty_model(old)} {reason} → pindah ke {_pretty_model(new)}"
            ),
        )
        self._cancel = threading.Event()
        self._stats_lock = threading.Lock()
        self._events: queue.Queue | None = None
        self.stats = TranslateStats()

    # ------------------------------------------------------------------ util
    def _log(self, msg: str) -> None:
        if self._events is not None:
            self._events.put(("log", msg))
        else:
            self.log_fn(msg)

    def cancel(self) -> None:
        self._cancel.set()

    def _call(self, fn: Callable[[str], str]) -> str:
        """Panggil provider dengan rate limit, retry, dan lompat otomatis bila suatu model bermasalah/terkunci."""
        attempt = 0
        model_tries = 0
        blocked_tries = 0
        max_total_attempts = max(self.max_retries, len(self.router.candidates) * 3 + 10)
        while True:
            if self._cancel.is_set():
                raise TranslationCancelled()
            model = self.router.current
            bucket = model.split("::", 1)[0] if "::" in model else "default"
            self.limiter.wait(self._cancel, bucket=bucket)
            with self._stats_lock:
                self.stats.requests += 1
            t_call0 = time.monotonic()
            try:
                res_txt = fn(model)
                call_dt = time.monotonic() - t_call0
                # Bila model terlalu lambat (>35 dtk) padahal ada model cadangan lain, karantina sementara agar chunk berikutnya cepat
                if call_dt > 35.0 and len(self.router.candidates) > 1:
                    self.router.rotate(
                        model,
                        permanent=False,
                        cooldown_sec=150.0,
                        reason=f"terlalu lambat ({call_dt:.0f} dtk)",
                    )
                return res_txt
            except ModelNotFoundError:
                model_tries = 0
                if not self.router.rotate(model, permanent=True, reason="tidak ditemukan (404)"):
                    self.router.mark_missing(model)
            except (RateLimitError, TransientError) as e:
                attempt += 1
                model_tries += 1
                msg = str(e)
                daily_limit = isinstance(e, RateLimitError) and bool(
                    re.search(
                        r"per day|RequestsPerDay|retry in \d+h|insufficient_quota|\b402\b|billing details|neuron",
                        msg,
                        re.I,
                    )
                )
                if daily_limit:
                    if self.router.rotate(model, permanent=True, reason="kuota habis"):
                        model_tries = 0
                        continue
                    raise
                if attempt > max_total_attempts:
                    raise
                has_fallbacks = len(self.router.candidates) > 1
                is_timeout = bool(re.search(r"timed?\s*out|timeout|terputus|terlalu lambat|batas waktu", msg, re.I))
                reason = "lambat/timeout" if is_timeout else "sedang sibuk"
                cd_sec = 180.0 if is_timeout else 75.0
                if ((has_fallbacks and model_tries >= 1) or is_timeout or model_tries >= 2) and self.router.rotate(
                    model, permanent=False, reason=reason, cooldown_sec=cd_sec
                ):
                    model_tries = 0
                    if self.router.idx == 0 and self._cancel.wait(3.0):
                        raise TranslationCancelled()
                    continue
                delay = min(45.0, (2.0 ** model_tries) * (2.5 if isinstance(e, RateLimitError) else 1.0)) + random.uniform(0, 0.8)
                kind_msg = "Batas request tercapai" if isinstance(e, RateLimitError) else "Server sedang ramai"
                self._log(f"⏳ {kind_msg} ({_pretty_model(model)}), mencoba lagi dalam {delay:.0f} dtk…")
                if self._cancel.wait(delay):
                    raise TranslationCancelled()
            except BlockedError:
                blocked_tries += 1
                model_tries = 0
                if blocked_tries <= 3 and self.router.rotate(
                    model, permanent=False, reason="respons kosong/diblokir", cooldown_sec=90.0
                ):
                    continue
                raise
            except (AuthError, ProviderError) as e:
                # Model butuh persetujuan lisensi (403 Model Agreement), parameter tidak didukung (400), atau akses ditolak -> lewati permanen
                msg = str(e)
                short_reason = (
                    "butuh persetujuan lisensi (403)"
                    if "agreement" in msg.lower() or "license" in msg.lower()
                    else "tidak dapat diakses"
                )
                if self.router.rotate(model, permanent=True, reason=short_reason):
                    model_tries = 0
                    continue
                raise

    def generate(self, system: str, prompt: str, json_mode: bool = True, temperature: float = 0.3) -> str:
        return self._call(lambda m: self.provider.generate(m, system, prompt, json_mode=json_mode, temperature=temperature))

    def ocr_image(self, image: bytes) -> str:
        key = Cache.make_key("ocr", hashlib.sha256(image).hexdigest())
        if self.cache:
            hit = self.cache.get(key)
            if hit is not None:
                return hit
        text = self._call(lambda m: self.provider.generate_with_image(m, prompts.OCR_PROMPT, image))
        if self.cache:
            self.cache.set(key, text, model=self.router.current)
        return text

    def test_connection(self) -> str:
        sys_prompt = prompts.translate_system("en")
        raw = self.generate(
            sys_prompt,
            prompts.translate_user(["Hello! Nice to meet you."], [], "", "Test"),
            json_mode=False,
        )
        out, _, _ = parse_translations(raw)
        return out["1"]

    # -------------------------------------------------------------- glossary
    def build_glossary(
        self, book: Book, source_lang: str, max_calls: int = 3, window_tokens: int = 6000,
        progress: ProgressFn | None = None, existing: list[dict] | None = None,
    ) -> list[dict]:
        texts = [b.text for b in book.text_blocks()]
        windows = make_chunks(texts, window_tokens, max_items=10**6)
        if not windows:
            return list(existing or [])
        n = min(max_calls, len(windows))
        picks = sorted({round(i * (len(windows) - 1) / max(1, n - 1)) for i in range(n)}) if n > 1 else [0]
        entries: dict[str, dict] = {e["source"]: dict(e) for e in (existing or []) if e.get("source")}
        system = prompts.glossary_system(source_lang)
        for k, idx in enumerate(picks, 1):
            if progress:
                progress(k - 1, len(picks), f"Menganalisis nama & istilah ({k}/{len(picks)})…")
            text = "\n".join(windows[idx])
            key = Cache.make_key("glossary-window", source_lang, text)
            data = self.cache.get(key) if self.cache else None
            if data is None:
                try:
                    data = parse_json(
                        self.generate(
                            system,
                            prompts.glossary_user(text, list(entries), book_title=book.title),
                            temperature=0.2,
                        )
                    )
                except (ValueError, BlockedError) as e:
                    self._log(f"⚠️ Gagal membaca glosarium dari bagian {k}: {e}")
                    continue
                if self.cache:
                    self.cache.set(key, data, model=self.router.current)
            for e in (data.get("entries") or []) if isinstance(data, dict) else []:
                if not isinstance(e, dict):
                    continue
                src = str(e.get("source", "")).strip()
                if src and src not in entries:
                    entries[src] = {
                        "source": src,
                        "target": str(e.get("target", "")).strip() or src,
                        "type": str(e.get("type", "")).strip(),
                        "note": str(e.get("note", "")).strip(),
                    }
        if progress:
            progress(len(picks), len(picks), "Glosarium selesai")
        return list(entries.values())

    # ----------------------------------------------------------- translation
    def _translate_items(self, items: list[str], opts: TranslateOptions, glossary: list[dict],
                         context: str, title: str) -> tuple[list[str], str]:
        joined = "\n".join(items)
        relevant = [g for g in glossary if g.get("source") and g["source"] in joined][:100]
        key = Cache.make_key("tr", opts.source_lang, opts.honorific, opts.style_notes, items,
                             [(g["source"], g["target"]) for g in relevant])
        if self.cache and opts.use_cache:
            hit = self.cache.get(key)
            if hit:
                with self._stats_lock:
                    self.stats.cached += 1
                return hit["t"], hit.get("s", "")

        tm_scope = opts.series_key or "default"
        gloss_map = {g["source"].strip(): g["target"].strip() for g in glossary if g.get("source") and g.get("target")}
        prefilled: dict[int, str] = {}
        if opts.use_cache:
            for idx, it in enumerate(items):
                g_hit = _match_exact_glossary(it, gloss_map)
                if g_hit:
                    prefilled[idx] = g_hit
                    continue
                if self.cache and _is_tm_reusable(it):
                    tm_key = Cache.make_key("tm-para", tm_scope, opts.source_lang, opts.honorific, it.strip())
                    tm_val = self.cache.get(tm_key)
                    if isinstance(tm_val, str) and tm_val.strip():
                        prefilled[idx] = tm_val

        if len(prefilled) == len(items) and items:
            full_cached = [prefilled[i] for i in range(len(items))]
            if self.cache:
                self.cache.set(key, {"t": full_cached, "s": context}, model="tm-cache")
            with self._stats_lock:
                self.stats.cached += 1
            return full_cached, context

        system = prompts.translate_system(opts.source_lang, opts.honorific, opts.style_notes)
        last_summary = context
        for _attempt in range(3):
            pending_indices = [i for i in range(len(items)) if i not in prefilled]
            if not pending_indices:
                break
            pending_items = [items[i] for i in pending_indices]
            pending_joined = "\n".join(pending_items)
            pending_rel = [g for g in relevant if g["source"] in pending_joined]
            user = prompts.translate_user(pending_items, pending_rel, last_summary, title)

            used_model = self.router.current
            raw = self.generate(system, user, json_mode=False, temperature=opts.temperature)
            try:
                out, summary, confirmed_ids = parse_translations(raw)
            except ValueError:
                cur_m = self.router.current
                if len(self.router.candidates) > 1 and self.router.rotate(
                    cur_m, reason="format balasan rusak", cooldown_sec=120.0
                ):
                    pass
                else:
                    self._log("⚠ Balasan AI tidak valid, mencoba lagi…")
                continue

            if summary:
                last_summary = summary

            # Cek apakah seluruh item yang diminta sudah lengkap
            all_present = all(
                isinstance(out.get(str(i + 1)), str) and out[str(i + 1)].strip()
                for i in range(len(pending_items))
            )
            if all_present:
                for p_pos, orig_idx in enumerate(pending_indices):
                    tr_val = out[str(p_pos + 1)].strip()
                    prefilled[orig_idx] = tr_val
                    if self.cache and _is_tm_reusable(items[orig_idx]):
                        tm_key = Cache.make_key(
                            "tm-para", tm_scope, opts.source_lang, opts.honorific, items[orig_idx].strip()
                        )
                        self.cache.set(tm_key, tr_val, model=used_model)
                result = [prefilled[i] for i in range(len(items))]
                if self.cache:
                    self.cache.set(key, {"t": result, "s": last_summary}, model=used_model)
                return result, last_summary

            # Penyelamatan parsial (hemat token!): simpan semua paragraf yang sudah pasti utuh, minta ulang sisanya saja
            salvaged = 0
            for p_pos, orig_idx in enumerate(pending_indices):
                pid = str(p_pos + 1)
                val = out.get(pid, "").strip()
                if val and pid in confirmed_ids:
                    prefilled[orig_idx] = val
                    salvaged += 1
                    if self.cache and _is_tm_reusable(items[orig_idx]):
                        tm_key = Cache.make_key(
                            "tm-para", tm_scope, opts.source_lang, opts.honorific, items[orig_idx].strip()
                        )
                        self.cache.set(tm_key, val, model=used_model)

            rem_missing = len(items) - len(prefilled)
            cur_m = self.router.current
            if len(self.router.candidates) > 1:
                self.router.rotate(cur_m, reason=f"terpotong (kurang {rem_missing} paragraf)", cooldown_sec=90.0)
            if salvaged > 0:
                self._log(f"♻ {salvaged} paragraf diselamatkan, melanjutkan {rem_missing} paragraf sisa…")
            else:
                self._log(f"⚠ {rem_missing} paragraf belum lengkap, mencoba lagi…")

        if len(prefilled) == len(items):
            result = [prefilled[i] for i in range(len(items))]
            if self.cache:
                self.cache.set(key, {"t": result, "s": last_summary}, model=self.router.current)
            return result, last_summary
        raise ChunkFailed()

    def _translate_robust(self, items: list[str], opts, glossary, context, title) -> tuple[list[str | None], str]:
        try:
            res, summary = self._translate_items(items, opts, glossary, context, title)
            return list(res), summary
        except (ChunkFailed, BlockedError) as e:
            if len(items) == 1:
                with self._stats_lock:
                    self.stats.failed_paragraphs += 1
                reason = "diblokir filter" if isinstance(e, BlockedError) else "respons tidak valid"
                self._log(f"❌ 1 paragraf gagal ({reason}), teks asli dipertahankan: {items[0][:50]}…")
                return [None], context
            mid = len(items) // 2
            r1, s1 = self._translate_robust(items[:mid], opts, glossary, context, title)
            r2, s2 = self._translate_robust(items[mid:], opts, glossary, s1 or context, title)
            return r1 + r2, s2

    def translate_book(self, book: Book, opts: TranslateOptions, glossary: list[dict] | None = None,
                       progress: ProgressFn | None = None) -> TranslateStats:
        self._cancel.clear()
        self.stats = TranslateStats()
        if not opts.series_key:
            opts.series_key = extract_series_info(book.title, book.author)[0]
        glossary = [g for g in (glossary or []) if g.get("source") and g.get("target")]

        plans = []
        for ch_idx, ch in enumerate(book.chapters):
            if opts.chapter_indices is not None and ch_idx not in opts.chapter_indices:
                continue
            title_in_heading = any(b.kind == "h" and _norm(b.text) == _norm(ch.title) for b in ch.blocks)
            refs = []
            if ch.translate_title and ch.title.strip() and not title_in_heading:
                refs.append(("title", ch, ch.title))
            for b in ch.blocks:
                if b.kind in ("p", "h") and b.text.strip():
                    refs.append(("block", b, b.text))
            plans.append((ch, make_chunks(refs, opts.chunk_tokens, key=lambda r: r[2]), title_in_heading))
        total = sum(len(p[1]) for p in plans) + 1
        self.stats.chunks_total = total

        events: queue.Queue = queue.Queue()
        self._events = events

        def run_chapter(ch: Chapter, chunks, title_in_heading: bool) -> None:
            context = ""
            for chunk in chunks:
                if self._cancel.is_set():
                    raise TranslationCancelled()
                texts = [r[2] for r in chunk]
                results, summary = self._translate_robust(texts, opts, glossary, context, ch.title)
                context = summary or context
                for ref, res in zip(chunk, results):
                    if res is None:
                        continue
                    if ref[0] == "title":
                        ref[1].translated_title = res
                    else:
                        ref[1].translated = res
                events.put(("chunk", ch.title))
            if title_in_heading:
                for b in ch.blocks:
                    if b.kind == "h" and _norm(b.text) == _norm(ch.title) and b.translated:
                        ch.translated_title = b.translated
                        break

        done = 0
        try:
            if book.title.strip() and (not opts.use_cache or not book.translated_title):
                res, _ = self._translate_robust([book.title], opts, glossary, "", "Judul buku")
                book.translated_title = res[0]
            done += 1
            self.stats.chunks_done = done
            if progress:
                progress(done, total, "Judul buku diterjemahkan")
            with ThreadPoolExecutor(max_workers=max(1, opts.concurrency)) as ex:
                futures = [ex.submit(run_chapter, *p) for p in plans]
                while True:
                    try:
                        kind, payload = events.get(timeout=0.3)
                        if kind == "log":
                            self.log_fn(payload)
                        else:
                            done += 1
                            self.stats.chunks_done = done
                            if progress:
                                progress(done, total, f"Menerjemahkan: {payload}")
                    except queue.Empty:
                        pass
                    for f in futures:
                        if f.done() and f.exception() is not None:
                            self._cancel.set()
                            raise f.exception()  # type: ignore[misc]
                    if all(f.done() for f in futures) and events.empty():
                        break
        except BaseException:
            self._cancel.set()
            raise
        finally:
            self._events = None
            while not events.empty():
                kind, payload = events.get_nowait()
                if kind == "log":
                    self.log_fn(payload)
        return self.stats
