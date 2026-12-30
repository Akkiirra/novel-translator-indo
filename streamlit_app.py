"""UI Streamlit — Sistem desain editorial 'Shiori 栞' untuk Akkira Novel TL."""
from __future__ import annotations

import base64
import hashlib
from html import escape
import importlib
from pathlib import Path
import re
import sys
import time

import pandas as pd
import streamlit as st

_APP_BUILD = "2026.12.30-shiori-v14"
_RELOAD_MODULES = (
    "app.config",
    "app.core.document",
    "app.core.chunker",
    "app.builders.common",
    "app.builders.epub_builder",
    "app.builders.pdf_builder",
    "app.builders",
    "app.core.cache",
    "app.parsers.common",
    "app.parsers.epub_parser",
    "app.parsers.pdf_parser",
    "app.parsers.text_parsers",
    "app.parsers",
    "app.providers.base",
    "app.providers.gemini",
    "app.providers.openai_compat",
    "app.providers",
    "app.translator.prompts",
    "app.translator.engine",
    "app.translator.bg_job",
    "app.ui_components",
)

import app as _app_pkg  # noqa: E402


def _hot_reload_submodules() -> None:
    pending = [m for m in _RELOAD_MODULES if m in sys.modules]
    for _pass in range(2):
        failed: list[str] = []
        for mname in pending:
            try:
                importlib.reload(sys.modules[mname])
            except Exception:  # noqa: BLE001
                failed.append(mname)
        pending = failed
        if not pending:
            break
    if not pending:
        _app_pkg._shiori_build = _APP_BUILD  # type: ignore[attr-defined]


_cached_mod = sys.modules.get("app.core.cache")
_stale_cache_cls = _cached_mod is not None and not hasattr(getattr(_cached_mod, "Cache", None), "list_translated_novels")
if getattr(_app_pkg, "_shiori_build", None) != _APP_BUILD or _stale_cache_cls:
    _hot_reload_submodules()

from app.builders import (  # noqa: E402
    build_output,
    build_output_filename,
    build_txt_content,
    extract_novel_title_and_volume,
    make_output_stem,
)
from app.builders.common import DEFAULT_WATERMARK, extract_series_info  # noqa: E402
from app.config import CACHE_PATH, LIBRARY_DIR, OUTPUT_DIR, UPLOAD_DIR, load_settings  # noqa: E402
from app.core.cache import Cache  # noqa: E402
from app.core.chunker import estimate_tokens, make_chunks  # noqa: E402
from app.core.document import Block  # noqa: E402
from app.parsers import file_fingerprint, load_book  # noqa: E402
from app.providers import (  # noqa: E402
    PROVIDER_LABELS,
    Provider,
    ProviderError,
    build_merged_unified_provider,
    configured_provider_names,
    normalize_provider_api_map,
    pick_auto_fallbacks,
    pick_default_model,
    rank_models,
    upsert_provider_api_map,
    verify_single_api_key,
)
from app.translator.bg_job import (  # noqa: E402
    BackgroundJobManager,
    BackgroundTranslationJob,
    fmt_duration as _fmt_duration,
)
from app.translator.engine import TranslateOptions, Translator  # noqa: E402
from app.ui_components import split_download_button  # noqa: E402

NOVELS_PER_PAGE = 8
DASHBOARD_RECENT_LIMIT = 4
CUSTOM_API_CACHE_KEY = "custom_ai_apis_v1"

HANNI_TENOR_PAGE_URL = "https://tenor.com/view/hanni-pham-new-jeans-gif-27208598"
HANNI_TENOR_EMBED_URL = "https://tenor.com/embed/27208598"
HANNI_TENOR_GIF_PRIMARY = "https://media1.tenor.com/m/-23ORgX9RD0AAAAC/hanni-pham-new-jeans.gif"
HANNI_TENOR_GIF_FALLBACK = "https://media1.tenor.com/m/-23ORgX9RD0AAAAd/hanni-pham-new-jeans.gif"

st.set_page_config(
    page_title="Akkira Novel TL — Penerjemah Novel JP/ZH/EN → ID",
    page_icon=":material/book_2:",
    layout="wide",
)
settings = load_settings()
ss = st.session_state


@st.cache_resource
def get_cache(build_ver: str = _APP_BUILD) -> Cache:
    _ = build_ver
    return Cache(CACHE_PATH)


cache = get_cache(_APP_BUILD)
if not hasattr(cache, "get_glossary") or not hasattr(cache, "list_translated_novels"):
    import app.core.cache as _fresh_cache_mod

    importlib.reload(_fresh_cache_mod)
    Cache = _fresh_cache_mod.Cache  # type: ignore[misc]
    st.cache_resource.clear()
    cache = Cache(CACHE_PATH)


def get_job_manager() -> BackgroundJobManager:
    mgr = getattr(_app_pkg, "_bg_job_manager", None)
    if mgr is None or not hasattr(mgr, "start_new"):
        mgr = BackgroundJobManager()
        _app_pkg._bg_job_manager = mgr  # type: ignore[attr-defined]
    return mgr


job_mgr = get_job_manager()


def _theme_mode() -> str:
    try:
        t = getattr(st.context.theme, "type", None)
        if t in ("light", "dark"):
            return t
    except Exception:  # noqa: BLE001
        pass
    return "light"


SHIORI_STYLE = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Cormorant+Garamond:ital,wght@0,600;0,700;1,600&family=Fraunces:ital,opsz,wght@0,9..144,500;0,9..144,600;1,9..144,500&family=Noto+Serif+JP:wght@400;600&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap');

@keyframes shiori-rise {
  from { opacity: 0; transform: translate3d(0, 10px, 0); }
  to   { opacity: 1; transform: translate3d(0, 0, 0); }
}
@keyframes shiori-draw {
  to { stroke-dashoffset: 0; }
}
@keyframes shiori-ribbon {
  from { transform: scaleY(0); }
  to   { transform: scaleY(1); }
}
@keyframes shiori-breathe {
  0%, 100% { border-color: rgba(168, 135, 63, 0.30); }
  50%      { border-color: rgba(62, 79, 138, 0.56); }
}
@keyframes shiori-shimmer {
  from { transform: translate3d(-100%, 0, 0); }
  to   { transform: translate3d(260%, 0, 0); }
}
@keyframes shiori-pulse {
  0%, 100% { opacity: 1; transform: scale(1); }
  50%      { opacity: 0.48; transform: scale(0.86); }
}
@keyframes shiori-sheen {
  0%, 65% { transform: translate3d(-130%, 0, 0); }
  100%    { transform: translate3d(130%, 0, 0); }
}
@keyframes shiori-petal {
  0%   { opacity: 0; transform: translate3d(0, -8px, 0) rotate(0deg); }
  14%  { opacity: 0.92; }
  100% { opacity: 0; transform: translate3d(var(--dx, 24px), 190px, 0) rotate(var(--rot, 220deg)); }
}

/* Looping GPU-friendly ambient animations (transform & opacity only) */
@keyframes shiori-float-loop {
  0%, 100% { transform: translate3d(0, 0, 0); }
  50%      { transform: translate3d(0, -7px, 0); }
}
@keyframes shiori-ambient-orb {
  0%, 100% { opacity: 0.34; transform: translate3d(-4%, -2%, 0) scale(1); }
  50%      { opacity: 0.62; transform: translate3d(4%, 3%, 0) scale(1.07); }
}
@keyframes shiori-badge-drift {
  0%, 100% { transform: translate3d(0, 0, 0); opacity: 0.92; }
  50%      { transform: translate3d(0, -4px, 0); opacity: 1; }
}

/* Smooth pagination transitions (fade + directional gentle slide + card stagger) */
@keyframes shiori-page-next {
  from { opacity: 0; transform: translate3d(18px, 8px, 0); }
  to   { opacity: 1; transform: translate3d(0, 0, 0); }
}
@keyframes shiori-page-prev {
  from { opacity: 0; transform: translate3d(-18px, 8px, 0); }
  to   { opacity: 1; transform: translate3d(0, 0, 0); }
}
@keyframes shiori-page-fade {
  from { opacity: 0; transform: translate3d(0, 10px, 0); }
  to   { opacity: 1; transform: translate3d(0, 0, 0); }
}

[class*="st-key-lib_page_view_next_"] {
  animation: shiori-page-next .32s cubic-bezier(.22, 1, .36, 1) both;
}
[class*="st-key-lib_page_view_prev_"] {
  animation: shiori-page-prev .32s cubic-bezier(.22, 1, .36, 1) both;
}
[class*="st-key-lib_page_view_init_"] {
  animation: shiori-page-fade .30s cubic-bezier(.22, 1, .36, 1) both;
}
[class*="st-key-novel_card_"] {
  animation: shiori-rise .34s cubic-bezier(.22, 1, .36, 1) both;
  transition: transform .22s cubic-bezier(.22, 1, .36, 1), box-shadow .22s cubic-bezier(.22, 1, .36, 1), border-color .22s ease;
}
[class*="st-key-novel_card_"]:hover {
  transform: translate3d(0, -3px, 0);
  box-shadow: 0 14px 28px -16px rgba(30, 36, 70, 0.34);
}

/* Sidebar 4-menu navigation rail styling */
.st-key-menu_dashboard button,
.st-key-menu_translate button,
.st-key-menu_novel button,
.st-key-menu_setting button {
  justify-content: flex-start !important;
  text-align: left !important;
  padding: 0.58rem 0.9rem !important;
  border-radius: 11px !important;
  font-weight: 600 !important;
  letter-spacing: 0.01em !important;
  cursor: pointer !important;
  transition: transform .18s cubic-bezier(.22, 1, .36, 1), box-shadow .18s ease, background-color .18s ease, border-color .18s ease !important;
}
.st-key-menu_dashboard button > div,
.st-key-menu_translate button > div,
.st-key-menu_novel button > div,
.st-key-menu_setting button > div {
  justify-content: flex-start !important;
  width: 100% !important;
  gap: 0.62rem !important;
}
.st-key-menu_dashboard button:hover,
.st-key-menu_translate button:hover,
.st-key-menu_novel button:hover,
.st-key-menu_setting button:hover {
  transform: translate3d(3px, 0, 0);
}

.st-key-upload_card {
  animation: shiori-rise .42s cubic-bezier(.22,1,.36,1) both, shiori-breathe 4s ease-in-out infinite;
  transition: transform .24s cubic-bezier(.22,1,.36,1), box-shadow .24s cubic-bezier(.22,1,.36,1);
}
.st-key-upload_card:hover {
  transform: translate3d(0, -2px, 0);
}
.st-key-dash_hero_card,
.st-key-book_card,
.st-key-series_banner,
.st-key-work_card,
.st-key-progress_card,
.st-key-done_card,
.st-key-empty_lib_card {
  animation: shiori-rise .40s cubic-bezier(.22,1,.36,1) both;
}
.st-key-series_banner { animation-delay: .06s; }
.st-key-work_card { animation-delay: .12s; }
.st-key-start_btn button {
  cursor: pointer !important;
  transition: transform .16s cubic-bezier(.22,1,.36,1), box-shadow .24s cubic-bezier(.22,1,.36,1) !important;
}
.st-key-start_btn button:hover:not(:disabled) {
  transform: translate3d(0, -1px, 0);
  box-shadow: 0 10px 22px -10px rgba(62, 79, 138, 0.78);
}
.st-key-start_btn button:active:not(:disabled) {
  transform: scale(0.985);
}
.st-key-dl_pdf button,
.st-key-dl_epub button,
.st-key-dl_txt button {
  cursor: pointer !important;
  transition: transform .16s cubic-bezier(.22,1,.36,1) !important;
}
.st-key-dl_pdf button:hover,
.st-key-dl_epub button:hover,
.st-key-dl_txt button:hover {
  transform: translate3d(0, -1px, 0);
}

/* Token warna Shiori light & dark (kontras tinggi >= 4.5:1) */
.shiori-wrap[data-mode="light"] {
  --sh-surface: #FFFDF9;
  --sh-surface-2: #F1ECE2;
  --sh-border: #E4DCCD;
  --sh-border-strong: #D2C7B4;
  --sh-ink: #1F1B18;
  --sh-muted: #5F564D;
  --sh-accent: #394B85;
  --sh-accent-ink: #2E3E73;
  --sh-accent-soft: #E7EBF6;
  --sh-gold: #A8873F;
  --sh-gold-ink: #72561C;
  --sh-success: #3D6B48;
  --sh-success-soft: #E3EEE5;
  --sh-error: #9E3D35;
  --sh-error-soft: #F6E1DE;
  --sh-sakura: #E9B8B4;
  --sh-glow-a: rgba(62, 79, 138, 0.16);
  --sh-glow-b: rgba(210, 181, 116, 0.20);
}
.shiori-wrap[data-mode="dark"] {
  --sh-surface: #1A1D24;
  --sh-surface-2: #232731;
  --sh-border: #2E3340;
  --sh-border-strong: #3C4252;
  --sh-ink: #F1ECE2;
  --sh-muted: #ABA498;
  --sh-accent: #6376BF;
  --sh-accent-ink: #B7C5F5;
  --sh-accent-soft: #262D42;
  --sh-gold: #D4B776;
  --sh-gold-ink: #DEC386;
  --sh-success: #8FBE9A;
  --sh-success-soft: #1E2C23;
  --sh-error: #E89087;
  --sh-error-soft: #33201E;
  --sh-sakura: #C98E8A;
  --sh-glow-a: rgba(99, 118, 191, 0.22);
  --sh-glow-b: rgba(212, 183, 118, 0.16);
}

/* Sidebar Brand & Status */
.shiori-sb-head {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 2px 2px 14px 2px;
  margin-bottom: 10px;
  border-bottom: 1px solid var(--sh-border);
}
.shiori-sb-nav-lbl {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--sh-muted);
  margin: 4px 2px 6px 2px;
}
.shiori-sb-foot {
  margin-top: 14px;
  padding: 11px 12px;
  border-radius: 11px;
  background: var(--sh-surface);
  border: 1px solid var(--sh-border);
  font-size: 12px;
  color: var(--sh-muted);
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.shiori-sb-foot-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.shiori-sb-model {
  font-family: "JetBrains Mono", monospace;
  font-size: 11.5px;
  color: var(--sh-ink);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.shiori-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding-bottom: 12px;
  margin-bottom: 12px;
  border-bottom: 1px solid var(--sh-border);
}
.shiori-brand {
  display: flex;
  align-items: center;
  gap: 11px;
}
.shiori-logo { width: 38px; height: 38px; flex: none; }
.shiori-logo-bg { fill: var(--sh-surface); stroke: var(--sh-border); }
.shiori-logo-stroke {
  fill: none;
  stroke: var(--sh-ink);
  stroke-width: 1.65;
  stroke-linejoin: round;
  stroke-linecap: round;
  stroke-dasharray: 1;
  stroke-dashoffset: 1;
  animation: shiori-draw 1.05s cubic-bezier(.22,1,.36,1) .1s forwards;
}
.shiori-logo-ribbon {
  fill: var(--sh-gold);
  transform-box: fill-box;
  transform-origin: top;
  animation: shiori-ribbon .55s cubic-bezier(.34,1.56,.64,1) .85s both;
}
.shiori-bname {
  font-family: "Fraunces", "Cormorant Garamond", Georgia, serif;
  font-weight: 600;
  font-size: 19px;
  line-height: 1.05;
  color: var(--sh-ink);
}
.shiori-bsub {
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  color: var(--sh-muted);
  margin-top: 3px;
}
.shiori-pill {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12.5px;
  font-weight: 500;
  padding: 5px 12px;
  border-radius: 999px;
  background: var(--sh-surface);
  border: 1px solid var(--sh-border);
  color: var(--sh-muted);
}
.shiori-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--sh-success);
  will-change: transform, opacity;
  animation: shiori-pulse 2.4s ease-in-out infinite;
}
.shiori-eyebrow {
  font-size: 11.5px;
  font-weight: 700;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--sh-gold-ink);
}
.shiori-h1 {
  font-family: "Fraunces", "Cormorant Garamond", Georgia, serif;
  font-weight: 600;
  font-size: clamp(26px, 3.1vw, 36px);
  line-height: 1.15;
  letter-spacing: -0.02em;
  margin: 6px 0 8px 0;
  color: var(--sh-ink);
}
.shiori-h1 em {
  font-style: italic;
  font-weight: 500;
  color: var(--sh-accent-ink);
}
.shiori-lead {
  margin: 0 0 14px 0;
  color: var(--sh-muted);
  font-size: 15px;
  line-height: 1.62;
  max-width: 64ch;
}

/* Dashboard Hero & Ambient Showcase */
.shiori-dash-intro {
  position: relative;
  overflow: hidden;
  border-radius: 16px;
  padding: 10px 6px 6px 6px;
}
.shiori-dash-orb {
  position: absolute;
  top: -32px;
  right: -24px;
  width: 240px;
  height: 240px;
  border-radius: 50%;
  background: radial-gradient(circle, var(--sh-glow-a) 0%, var(--sh-glow-b) 48%, transparent 72%);
  pointer-events: none;
  will-change: transform, opacity;
  animation: shiori-ambient-orb 7.5s ease-in-out infinite;
}
.shiori-feat-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 14px 0 6px 0;
}
.shiori-feat-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 11px;
  border-radius: 999px;
  background: var(--sh-surface-2);
  border: 1px solid var(--sh-border);
  font-size: 12.5px;
  font-weight: 500;
  color: var(--sh-ink);
  will-change: transform, opacity;
  animation: shiori-badge-drift 5.4s ease-in-out infinite;
}
.shiori-feat-chip:nth-child(2) { animation-delay: .8s; }
.shiori-feat-chip:nth-child(3) { animation-delay: 1.6s; }
.shiori-feat-ic {
  width: 14px;
  height: 14px;
  color: var(--sh-accent-ink);
  flex: none;
}

.shiori-gif-stage {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 10px 6px 4px 6px;
}
.shiori-gif-aura {
  position: absolute;
  inset: 6% 10%;
  border-radius: 24px;
  background: radial-gradient(circle at 50% 45%, var(--sh-glow-a), var(--sh-glow-b) 58%, transparent 78%);
  pointer-events: none;
  will-change: transform, opacity;
  animation: shiori-ambient-orb 6.2s ease-in-out infinite;
}
.shiori-gif-card {
  position: relative;
  z-index: 1;
  width: 100%;
  max-width: 285px;
  border-radius: 16px;
  overflow: hidden;
  background: var(--sh-surface);
  border: 1px solid var(--sh-border-strong);
  box-shadow: 0 16px 34px -18px rgba(28, 34, 68, 0.42);
  will-change: transform;
  animation: shiori-float-loop 4.8s ease-in-out infinite;
}
.shiori-gif-media {
  display: block;
  width: 100%;
  aspect-ratio: 1 / 1;
  object-fit: cover;
  background: var(--sh-surface-2);
}
.shiori-gif-embed {
  display: none;
  width: 100%;
  height: 285px;
  border: 0;
  background: var(--sh-surface-2);
}
.shiori-gif-cap {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 12px;
  font-size: 11.5px;
  color: var(--sh-muted);
  background: var(--sh-surface);
  border-top: 1px solid var(--sh-border);
}
.shiori-gif-cap a {
  color: var(--sh-accent-ink);
  text-decoration: none;
  font-weight: 600;
}
.shiori-gif-cap a:hover {
  text-decoration: underline;
}

.shiori-sec-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  margin: 8px 0 4px 0;
}
.shiori-sec-title {
  font-family: "Fraunces", "Cormorant Garamond", Georgia, serif;
  font-size: 22px;
  font-weight: 600;
  color: var(--sh-ink);
  margin: 0;
}
.shiori-sec-sub {
  font-size: 13.5px;
  color: var(--sh-muted);
  margin: 2px 0 10px 0;
}

.shiori-stepper {
  position: relative;
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  list-style: none;
  margin: 8px 0 6px 0;
  padding: 0;
}
.shiori-stepper::before {
  content: "";
  position: absolute;
  top: 15px;
  left: 12.5%;
  right: 12.5%;
  height: 2px;
  background: var(--sh-border);
  border-radius: 2px;
}
.shiori-stepper-fill {
  position: absolute;
  top: 15px;
  left: 12.5%;
  height: 2px;
  border-radius: 2px;
  background: linear-gradient(90deg, var(--sh-accent), var(--sh-gold));
  transition: width .6s cubic-bezier(.22,1,.36,1);
}
.shiori-step {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--sh-muted);
}
.shiori-sdot {
  width: 31px;
  height: 31px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  background: var(--sh-surface);
  border: 1.5px solid var(--sh-border-strong);
  font-family: "JetBrains Mono", monospace;
  font-size: 12.5px;
}
.shiori-step.active { color: var(--sh-ink); font-weight: 600; }
.shiori-step.active .shiori-sdot {
  border-color: var(--sh-accent);
  color: var(--sh-accent-ink);
  box-shadow: 0 0 0 4px rgba(62, 79, 138, 0.14);
}
.shiori-step.done .shiori-sdot {
  background: var(--sh-accent);
  border-color: var(--sh-accent);
  color: #FFFFFF;
}

.shiori-cover {
  position: relative;
  width: 96px;
  height: 138px;
  border-radius: 5px 11px 11px 5px;
  background: linear-gradient(155deg, #4A5C9A 0%, #2B3463 55%, #1E2241 100%);
  box-shadow: inset 4px 0 0 rgba(255,255,255,.09), 0 8px 20px -10px rgba(30,34,65,.45);
  overflow: hidden;
  display: flex;
  justify-content: center;
  padding: 14px 6px;
  transform: rotate(-1.6deg);
  transition: transform .38s cubic-bezier(.34,1.56,.64,1);
}
.shiori-cover:hover { transform: rotate(0deg) translate3d(0, -2px, 0); }
.shiori-cover::after {
  content: "";
  position: absolute;
  inset: 0;
  background: linear-gradient(115deg, transparent 38%, rgba(255,255,255,.16) 50%, transparent 62%);
  transform: translate3d(-130%, 0, 0);
  animation: shiori-sheen 4.2s ease-in-out 1s infinite;
}
.shiori-cover-jp {
  writing-mode: vertical-rl;
  font-family: "Noto Serif JP", Georgia, serif;
  color: #F6F2EA;
  font-size: 12.5px;
  letter-spacing: 0.12em;
  font-weight: 600;
  max-height: 92px;
  overflow: hidden;
}
.shiori-cover-rule {
  position: absolute;
  left: 10px;
  right: 10px;
  bottom: 30px;
  height: 1px;
  background: #D2B574;
  opacity: 0.65;
}
.shiori-cover-mark {
  position: absolute;
  bottom: 7px;
  left: 10px;
  font-family: "Fraunces", Georgia, serif;
  font-style: italic;
  color: #D2B574;
  font-size: 17px;
  line-height: 1;
}

.shiori-jp-title {
  font-family: "Noto Serif JP", "Fraunces", Georgia, serif;
  font-size: 21px;
  font-weight: 600;
  line-height: 1.35;
  color: var(--sh-ink);
  margin: 3px 0 2px 0;
}
.shiori-sub {
  font-size: 13.5px;
  color: var(--sh-muted);
}

.shiori-pg-wrap { padding: 4px 0 2px 0; }
.shiori-pg-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 8px;
  font-size: 13.5px;
}
.shiori-pg-left {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
  color: var(--sh-ink);
}
.shiori-pg-right {
  font-family: "JetBrains Mono", monospace;
  font-variant-numeric: tabular-nums;
  font-size: 12.5px;
  color: var(--sh-muted);
  white-space: nowrap;
}
.shiori-pg-right b { color: var(--sh-ink); }
.shiori-bar {
  height: 10px;
  border-radius: 999px;
  background: var(--sh-surface-2);
  border: 1px solid var(--sh-border);
  overflow: hidden;
}
.shiori-bar-fill {
  position: relative;
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, var(--sh-accent), var(--sh-gold));
  transition: width .45s cubic-bezier(.22,1,.36,1);
  overflow: hidden;
}
.shiori-bar-shine {
  position: absolute;
  inset: 0;
  width: 38%;
  background: linear-gradient(90deg, transparent, rgba(255,255,255,.38), transparent);
  will-change: transform;
  animation: shiori-shimmer 1.8s ease-in-out infinite;
}
.shiori-pg-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 10px;
  font-size: 12.5px;
  color: var(--sh-muted);
}
.shiori-mchip {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 2px 9px;
  border-radius: 999px;
  background: var(--sh-surface-2);
  border: 1px solid var(--sh-border);
  font-family: "JetBrains Mono", monospace;
  font-size: 12px;
  color: var(--sh-ink);
}

.shiori-done-banner {
  position: relative;
  overflow: hidden;
  padding: 16px 18px;
  border-radius: 14px;
  background: var(--sh-success-soft);
  border: 1px solid var(--sh-border);
  margin-bottom: 12px;
}
.shiori-done-title {
  font-family: "Fraunces", Georgia, serif;
  font-size: 20px;
  font-weight: 600;
  color: var(--sh-ink);
  margin: 0;
}
.shiori-done-sub {
  font-family: "JetBrains Mono", monospace;
  font-size: 12.5px;
  color: var(--sh-muted);
  margin: 3px 0 0 0;
}
.shiori-petal {
  position: absolute;
  top: -10px;
  width: 11px;
  height: 9px;
  background: var(--sh-sakura);
  border-radius: 11px 0 11px 0;
  opacity: 0;
  pointer-events: none;
  animation: shiori-petal 2.8s cubic-bezier(.3,.6,.4,1) forwards;
}
.shiori-fcard {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 4px 6px 4px;
}
.shiori-fic {
  flex: none;
  width: 40px;
  height: 46px;
  border-radius: 7px;
  display: grid;
  place-items: center;
  font-family: "JetBrains Mono", monospace;
  font-size: 12px;
  font-weight: 700;
}
.shiori-fic.pdf { background: var(--sh-error-soft); color: var(--sh-error); }
.shiori-fic.epub { background: var(--sh-accent-soft); color: var(--sh-accent-ink); }
.shiori-fic.txt { background: var(--sh-surface-2); color: var(--sh-gold-ink); }
.shiori-fname { font-size: 13.5px; font-weight: 600; color: var(--sh-ink); word-break: break-word; }
.shiori-fmeta { font-size: 12px; color: var(--sh-muted); }

.shiori-pv-jp {
  font-family: "Noto Serif JP", "Noto Serif SC", "Microsoft YaHei", Georgia, serif;
  font-size: 15px;
  line-height: 1.9;
  color: var(--sh-ink);
}
.shiori-pv-id {
  font-family: "Fraunces", Georgia, serif;
  font-size: 15.5px;
  line-height: 1.75;
  color: var(--sh-ink);
}

/* Card Buku (Dashboard & Halaman Novel) */
.shiori-lib-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-bottom: 4px;
}
.shiori-lib-cover-box {
  position: relative;
  width: 100%;
  aspect-ratio: 2 / 3;
  border-radius: 7px 12px 12px 7px;
  overflow: hidden;
  background: var(--sh-surface-2);
  border: 1px solid var(--sh-border);
  box-shadow: inset 4px 0 0 rgba(255,255,255,.12), 0 10px 24px -12px rgba(24,26,42,.38);
}
.shiori-lib-cover-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  transition: transform .32s cubic-bezier(.22,1,.36,1);
}
.shiori-lib-cover-box:hover .shiori-lib-cover-img {
  transform: scale(1.028);
}
.shiori-lib-placeholder {
  background: linear-gradient(155deg, #435591 0%, #29335E 56%, #1B203B 100%);
  display: flex;
  align-items: stretch;
  justify-content: center;
  padding: 18px 16px;
}
.shiori-lib-ph-inner {
  width: 100%;
  border: 1px solid rgba(210, 181, 116, 0.42);
  border-radius: 6px;
  padding: 16px 12px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  align-items: center;
  text-align: center;
}
.shiori-lib-ph-vol {
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: #D2B574;
}
.shiori-lib-ph-title {
  font-family: "Fraunces", Georgia, serif;
  font-size: 17px;
  font-weight: 600;
  line-height: 1.35;
  color: #F6F2EA;
  display: -webkit-box;
  -webkit-line-clamp: 4;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}
.shiori-lib-ph-mark {
  font-family: "Fraunces", Georgia, serif;
  font-style: italic;
  color: #D2B574;
  font-size: 18px;
}
.shiori-lib-info {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.shiori-lib-title {
  font-family: "Fraunces", Georgia, serif;
  font-size: 17px;
  font-weight: 600;
  line-height: 1.32;
  color: var(--sh-ink);
  margin: 0;
  min-height: 2.64em;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.shiori-lib-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 13px;
  font-weight: 600;
  color: var(--sh-accent-ink);
}
.shiori-lib-vol {
  padding: 2px 9px;
  border-radius: 999px;
  background: var(--sh-accent-soft);
  color: var(--sh-accent-ink);
  font-size: 12px;
}
.shiori-lib-pages {
  font-family: "JetBrains Mono", monospace;
  font-size: 12.5px;
  font-weight: 500;
  color: var(--sh-ink);
}
.shiori-lib-date {
  font-size: 12.5px;
  color: var(--sh-muted);
}
.shiori-page-info {
  text-align: center;
  font-size: 13px;
  color: var(--sh-muted);
  margin: 14px 0 6px 0;
}
.shiori-bg-strip {
  padding: 12px 16px;
  border-radius: 12px;
  background: var(--sh-surface);
  border: 1px solid var(--sh-border-strong);
  margin-bottom: 14px;
}
.shiori-empty-box {
  text-align: center;
  padding: 32px 20px 16px 20px;
}
.shiori-empty-title {
  font-family: "Fraunces", Georgia, serif;
  font-size: 21px;
  font-weight: 600;
  color: var(--sh-ink);
  margin: 12px 0 6px 0;
}
.shiori-empty-sub {
  font-size: 14.5px;
  color: var(--sh-muted);
  max-width: 48ch;
  margin: 0 auto 12px auto;
}

@media (prefers-reduced-motion: reduce) {
  [class*="st-key-"], .shiori-logo-stroke, .shiori-logo-ribbon,
  .shiori-dot, .shiori-cover::after, .shiori-bar-shine, .shiori-petal,
  .shiori-lib-cover-img, .shiori-gif-card, .shiori-gif-aura,
  .shiori-dash-orb, .shiori-feat-chip {
    animation: none !important;
    transition: none !important;
  }
  .shiori-logo-stroke { stroke-dashoffset: 0 !important; }
}
</style>
"""

st.html(SHIORI_STYLE)
mode = _theme_mode()


def _backfill_series_glossaries() -> None:
    """Gabungkan glosarium dari file upload lama ke bank glosarium seri (sekali jalan)."""
    if ss.get("_series_gloss_migrated") or not UPLOAD_DIR.exists():
        return
    ss._series_gloss_migrated = True
    for up in sorted(UPLOAD_DIR.iterdir()):
        if not up.is_file() or up.suffix.lower() not in (".epub", ".pdf", ".txt", ".md", ".docx"):
            continue
        try:
            fp = file_fingerprint(up)
            b_gl = cache.get(Cache.make_key("glossary", fp))
            if not b_gl:
                continue
            s_key, _ = extract_series_info("", "", up.stem)
            if s_key:
                prev_s = cache.get(Cache.make_key("glossary-series", s_key)) or []
                merged = Cache.merge_glossaries(prev_s, b_gl, overwrite=False)
                if len(merged) != len(prev_s):
                    cache.set(Cache.make_key("glossary-series", s_key), merged)
        except Exception:  # noqa: BLE001
            continue


def _backfill_completed_outputs() -> None:
    """Impor novel yang sudah selesai di folder data/output ke Translated Novel (sekali jalan)."""
    if cache.get("library_output_backfill_v1") or not OUTPUT_DIR.exists():
        return
    for ep_file in sorted(OUTPUT_DIR.glob("*.epub")):
        try:
            b = load_book(ep_file)
            b.translated_title = b.title
            for bl in b.text_blocks():
                bl.translated = bl.text
            for ch in b.chapters:
                ch.translated_title = ch.title
            pdf_pair = ep_file.with_suffix(".pdf")
            cache.save_translated_novel(
                b,
                library_dir=LIBRARY_DIR,
                source_name=ep_file.stem,
                translated_at=ep_file.stat().st_mtime,
                prebuilt_pdf=pdf_pair if pdf_pair.exists() else None,
            )
        except Exception:  # noqa: BLE001
            continue
    cache.set("library_output_backfill_v1", True)


_backfill_series_glossaries()
_backfill_completed_outputs()

if "custom_api_map" not in ss:
    ss.custom_api_map = normalize_provider_api_map(cache.get(CUSTOM_API_CACHE_KEY))

# Sinkronkan state halaman navigasi (4 menu: dashboard, translate, novel + modal setting)
if "active_page" not in ss:
    legacy_nav = ss.get("nav_page")
    if legacy_nav == "translated_novel":
        ss.active_page = "novel"
    elif legacy_nav == "translator":
        ss.active_page = "translate"
    else:
        ss.active_page = "dashboard"


def _go_page(target: str, **extra) -> None:
    ss.active_page = target
    for k, v in extra.items():
        ss[k] = v


# Sinkronkan state buku & hasil dari background job (tetap utuh walau user berpindah halaman atau refresh browser)
active_bg_job = job_mgr.current
if active_bg_job is not None:
    if "book" not in ss or active_bg_job.is_active:
        ss.book = active_bg_job.book
        ss.book_key = active_bg_job.book_key
        ss.source_path = active_bg_job.source_path
        ss.series_key = active_bg_job.series_key
        ss.series_name = active_bg_job.series_name
        if "glossary" not in ss:
            ss.glossary = active_bg_job.glossary
    if active_bg_job.status == "done" and ss.get("book_key") == active_bg_job.book_key:
        snap_done = active_bg_job.snapshot()
        ss.outputs = snap_done["outputs"]
        ss.last_stats = snap_done["last_stats"]
        ss.saved_library_id = snap_done["saved_library_id"]
        ss.logs = snap_done["logs"]
        ss.last_page_size = active_bg_job.page_size
        ss.last_bilingual = active_bg_job.bilingual
        ss.last_watermark = active_bg_job.watermark
        if active_bg_job.consume_completion_flag():
            ss.just_finished = True


def _build_active_provider() -> tuple[Provider, list[str], dict[str, str], bool]:
    """Gabungkan seluruh provider valid dari `.env` dan API Key tambahan user secara additive."""
    cmap = normalize_provider_api_map(ss.get("custom_api_map"))
    uni, pinned_ids = build_merged_unified_provider(settings, cmap)
    return uni, pinned_ids, dict(uni.labels), bool(cmap)


def _format_model_chip(mid: str, label_map: dict[str, str] | None = None) -> str:
    if not mid:
        return "-"
    lmap = label_map or PROVIDER_LABELS
    if "::" in mid:
        pname, raw = mid.split("::", 1)
        return f"{raw} · {lmap.get(pname, PROVIDER_LABELS.get(pname, pname))}"
    return mid


def _provider_badge_md(provs: list[str], label_map: dict[str, str] | None = None) -> str:
    lmap = label_map or PROVIDER_LABELS
    cmap = {
        "gemini": "blue",
        "openrouter": "green",
        "cloudflare": "orange",
        "openai": "gray",
        "ollama": "violet",
        "groq": "violet",
        "deepseek": "blue",
        "mistral": "orange",
        "xai": "gray",
    }
    out = []
    for p in provs:
        base_p = p.split("_", 1)[0]
        lbl = lmap.get(p, PROVIDER_LABELS.get(base_p, p))
        out.append(f":{cmap.get(base_p, 'violet')}-badge[{lbl}]")
    return " ".join(out)


def _sync_ai_models_and_config(*, force_refresh: bool = False) -> tuple[list[str], dict[str, str]]:
    """Pastikan daftar model & konfigurasi AI selalu siap di session_state tanpa harus membuka modal Setting."""
    cmap = normalize_provider_api_map(ss.get("custom_api_map"))
    ss.custom_api_map = cmap
    custom_sig = repr(sorted((k, v.get("api_key", ""), v.get("base_url", "")) for k, v in cmap.items()))
    env_sig = "|".join(
        [
            custom_sig,
            settings.gemini_api_key,
            settings.openai_api_key,
            settings.openrouter_api_key,
            settings.cloudflare_api_key,
            settings.cloudflare_email,
            settings.cloudflare_account_id,
            settings.cloudflare_base_url,
            settings.openai_base_url,
        ]
    )
    m_key = hashlib.sha1(env_sig.encode()).hexdigest()

    if force_refresh or ss.get("models_key") != m_key:
        ss.models_key = m_key
        ss.models, ss.models_error, ss.prov_warnings = [], None, {}
        ss.pinned_model_ids, ss.active_label_map, ss.using_custom_api = [], dict(PROVIDER_LABELS), False
        ss.active_provider_keys = []
        try:
            prov, pinned_ids, lbl_map, is_custom = _build_active_provider()
            ss.active_label_map = lbl_map
            ss.using_custom_api = is_custom
            ss.pinned_model_ids = pinned_ids
            ss.models = prov.list_models()
            ss.prov_warnings = dict(getattr(prov, "errors", {}) or {})
            ss.active_provider_keys = list(getattr(prov, "providers", {}).keys())
        except Exception as e:  # noqa: BLE001
            ss.models_error = f"{type(e).__name__}: {e}"

    model_objs = ss.get("models", [])
    m_labels = {m.id: (m.display_name or m.id) for m in model_objs}
    preferred_m = ss.pinned_model_ids[0] if ss.get("pinned_model_ids") else settings.model
    m_ids = rank_models(model_objs, preferred_m)
    for p_mid in reversed(ss.get("pinned_model_ids") or []):
        if p_mid in m_ids:
            m_ids.remove(p_mid)
            m_ids.insert(0, p_mid)

    if m_ids:
        default_m = m_ids[0] if ss.get("pinned_model_ids") else pick_default_model(model_objs, preferred_m)
        if ss.get("cfg_model") not in m_ids:
            ss.cfg_model = default_m if default_m in m_ids else m_ids[0]
    else:
        ss.cfg_model = None

    if "cfg_auto_fallback" not in ss:
        ss.cfg_auto_fallback = True
    if "cfg_manual_fallbacks" not in ss:
        ss.cfg_manual_fallbacks = [m for m in settings.fallback_models if m in m_ids and m != ss.cfg_model]
    else:
        ss.cfg_manual_fallbacks = [m for m in ss.cfg_manual_fallbacks if m in m_ids and m != ss.cfg_model]

    if "cfg_rpm" not in ss:
        ss.cfg_rpm = int(settings.rpm)
    if "cfg_concurrency" not in ss:
        ss.cfg_concurrency = int(settings.concurrency)
    if "cfg_chunk_tokens" not in ss:
        ss.cfg_chunk_tokens = int(settings.chunk_tokens)
    if "cfg_temperature" not in ss:
        ss.cfg_temperature = 0.30

    return m_ids, m_labels


def _get_active_fallbacks(m_ids: list[str]) -> list[str]:
    cur_m = ss.get("cfg_model")
    if not cur_m or not m_ids:
        return []
    if ss.get("cfg_auto_fallback", True):
        return pick_auto_fallbacks(m_ids, cur_m)
    return [m for m in (ss.get("cfg_manual_fallbacks") or []) if m in m_ids and m != cur_m]


model_ids, model_labels = _sync_ai_models_and_config()


def make_translator(log_fn=None) -> Translator:
    m_ids_now, _ = _sync_ai_models_and_config()
    cur_model = ss.get("cfg_model")
    cur_fbs = _get_active_fallbacks(m_ids_now)
    cur_rpm = int(ss.get("cfg_rpm", settings.rpm))
    prov, _, _, _ = _build_active_provider()
    return Translator(prov, cur_model, cur_fbs, cache=cache, rpm=cur_rpm, log_fn=log_fn)


# ============================================================== MODAL POP-OUT: SETTING
@st.dialog("Setting — Pengaturan AI", width="large", dismissible=True, icon=":material/tune:")
def open_setting_modal() -> None:
    """Pop-out modal Pengaturan AI di atas halaman aktif (tutup via X, klik backdrop, atau Esc)."""
    m_ids_dlg, m_labels_dlg = _sync_ai_models_and_config()
    custom_api_map = normalize_provider_api_map(ss.get("custom_api_map"))
    lbl_map_now = ss.get("active_label_map") or PROVIDER_LABELS

    st.caption(
        "Kelola API Key multi-provider, pemilihan model utama & cadangan otomatis, serta parameter penerjemahan "
        "tanpa meninggalkan halaman yang sedang dibuka."
    )

    key_input_ver = ss.get("_api_key_ver", 0)
    in_col, btn_col = st.columns([2.6, 1.1], vertical_alignment="bottom")
    with in_col:
        raw_api_input = st.text_input(
            "Tambah / Perbarui API Key",
            value="",
            type="password",
            placeholder="Tempel API Key baru (Gemini / Groq / OpenRouter / DeepSeek…)",
            help="Menambahkan provider baru ke daftar model tanpa menghapus provider yang sudah aktif. Memasukkan key untuk provider yang sama akan memperbarui key provider tersebut saja.",
            key=f"direct_api_key_input_{key_input_ver}",
        )
    with btn_col:
        validate_api_clicked = st.button(
            "Simpan & Validasi",
            type="primary",
            icon=":material/verified:",
            width="stretch",
            key="btn_validate_api_key",
        )

    if validate_api_clicked:
        candidate_key = (raw_api_input or "").strip()
        if not candidate_key:
            msg_empty = "Masukkan API Key terlebih dahulu sebelum melakukan validasi."
            st.toast(msg_empty, icon=":material/error:")
            ss.api_key_feedback = ("error", "API Key kosong", msg_empty)
        else:
            with st.spinner("Memvalidasi & menggabungkan API Key…"):
                try:
                    verified_row, verified_models, prov_lbl = verify_single_api_key(candidate_key, settings)
                    env_provs = set(configured_provider_names(settings))
                    updated_map, pid, existed_in_map = upsert_provider_api_map(custom_api_map, verified_row)
                    was_update = existed_in_map or (pid in env_provs)
                    ss.custom_api_map = updated_map
                    cache.set(CUSTOM_API_CACHE_KEY, updated_map)
                    ss._api_key_ver = key_input_ver + 1
                    ss.models_key = ""
                    if verified_models:
                        ss.cfg_model = f"{pid}::{verified_models[0]}"
                    action_word = "diperbarui" if was_update else "ditambahkan"
                    ok_msg = f"**{prov_lbl}** berhasil {action_word} ({len(verified_models)} model digabungkan)."
                    ss.api_key_toast = ("ok", f"API Key {prov_lbl} berhasil {action_word}!")
                    ss.api_key_feedback = ("ok", f"Provider {prov_lbl} aktif", ok_msg)
                    st.rerun(scope="fragment")
                except Exception as e:  # noqa: BLE001
                    err_txt = str(e)
                    st.toast("API Key tidak valid atau gagal diverifikasi.", icon=":material/error:")
                    ss.api_key_feedback = ("error", "Validasi API Key gagal", err_txt)

    if ss.get("api_key_toast"):
        t_kind, t_msg = ss.pop("api_key_toast")
        st.toast(t_msg, icon=":material/check_circle:" if t_kind == "ok" else ":material/info:")

    if ss.get("api_key_feedback"):
        fb_kind, fb_title, fb_body = ss.api_key_feedback
        if fb_kind == "ok":
            st.success(fb_body, title=fb_title, icon=":material/check_circle:")
        else:
            st.error(fb_body, title=fb_title, icon=":material/error:")

    active_p_keys = ss.get("active_provider_keys") or configured_provider_names(settings)
    if active_p_keys:
        st.caption(f"Provider aktif ({len(active_p_keys)})")
        st.markdown(_provider_badge_md(active_p_keys, lbl_map_now))
        if custom_api_map:
            with st.container(horizontal=True):
                for c_pid, c_entry in list(custom_api_map.items()):
                    c_lbl = c_entry.get("provider") or lbl_map_now.get(c_pid, c_pid)
                    if st.button(
                        f"{c_lbl} ✕",
                        key=f"rm_api_prov_{c_pid}",
                        help=f"Hapus API Key kustom {c_lbl}",
                    ):
                        new_map = dict(custom_api_map)
                        new_map.pop(c_pid, None)
                        ss.custom_api_map = new_map
                        cache.set(CUSTOM_API_CACHE_KEY, new_map)
                        ss.models_key = ""
                        ss.api_key_toast = ("info", f"API Key kustom {c_lbl} dihapus.")
                        ss.api_key_feedback = None
                        st.rerun(scope="fragment")
    else:
        st.warning("Belum ada API key — tambahkan pada kotak **API Key** di atas atau di `.env`.", icon=":material/key_off:")

    with st.container(horizontal=True):
        refresh_clicked = st.button(
            "Segarkan model",
            icon=":material/refresh:",
            width="stretch",
            key="dlg_btn_refresh_models",
        )
        test_clicked = st.button(
            "Tes AI",
            icon=":material/bolt:",
            width="stretch",
            disabled=not ss.get("cfg_model"),
            key="dlg_btn_test_ai",
        )

    if refresh_clicked:
        m_ids_dlg, m_labels_dlg = _sync_ai_models_and_config(force_refresh=True)
        lbl_map_now = ss.get("active_label_map") or PROVIDER_LABELS
        st.toast(f"Daftar model diperbarui ({len(m_ids_dlg)} model tersedia).", icon=":material/refresh:")

    if ss.get("models_error"):
        st.error(ss.models_error, title="Gagal mengambil daftar model", icon=":material/error:")
    for pk, perr in (ss.get("prov_warnings") or {}).items():
        st.caption(f":orange-badge[{lbl_map_now.get(pk, pk)}] {perr[:110]}")

    if m_ids_dlg:
        preferred_m = ss.pinned_model_ids[0] if ss.get("pinned_model_ids") else settings.model
        default_m = m_ids_dlg[0] if ss.get("pinned_model_ids") else pick_default_model(ss.get("models", []), preferred_m)
        if settings.model and default_m and settings.model not in (
            default_m,
            default_m.split("::")[-1],
        ):
            st.warning(f"Model `{settings.model}` di .env tidak tersedia, dialihkan otomatis.", icon=":material/warning:")

        cur_sel = ss.get("cfg_model")
        sel_idx = m_ids_dlg.index(cur_sel) if cur_sel in m_ids_dlg else 0
        picked_model = st.selectbox(
            "Model utama",
            m_ids_dlg,
            index=sel_idx,
            format_func=lambda mid: m_labels_dlg.get(mid, mid),
            help="Seluruh model dari API yang sedang aktif digabung di sini.",
            key="dlg_selectbox_model",
        )
        ss.cfg_model = picked_model

        auto_fb = st.toggle(
            "Cadangan otomatis",
            value=bool(ss.get("cfg_auto_fallback", True)),
            help="Otomatis memakai seluruh model AI lain yang tersedia bila model utama sibuk (503) atau kena batas kuota (429).",
            key="dlg_toggle_auto_fb",
        )
        ss.cfg_auto_fallback = auto_fb

        if auto_fb:
            auto_fbs = pick_auto_fallbacks(m_ids_dlg, picked_model)
            st.caption(f"Siap memakai seluruh **{len(auto_fbs)} model AI** lainnya secara otomatis")
        else:
            cand_fbs = [m for m in m_ids_dlg if m != picked_model]
            cur_man = [m for m in (ss.get("cfg_manual_fallbacks") or []) if m in cand_fbs]
            picked_man = st.multiselect(
                "Model cadangan",
                cand_fbs,
                default=cur_man,
                format_func=lambda mid: m_labels_dlg.get(mid, mid),
                help="Dipakai otomatis bila model utama sibuk atau mencapai batas kuota.",
                key="dlg_multiselect_fbs",
            )
            ss.cfg_manual_fallbacks = picked_man

    if test_clicked and ss.get("cfg_model"):
        try:
            with st.spinner("Menghubungi AI…"):
                tr_test = make_translator()
                result = tr_test.test_connection()
            st.success(
                f"“Hello! Nice to meet you.” → “{result}”\n\nModel: `{_format_model_chip(tr_test.router.current, lbl_map_now)}`",
                title="Koneksi berhasil",
                icon=":material/check_circle:",
            )
        except Exception as e:  # noqa: BLE001
            st.error(f"{type(e).__name__}: {e}", title="Koneksi gagal", icon=":material/error:")

    with st.expander("Lanjutan", icon=":material/settings:", expanded=False):
        adv_c1, adv_c2 = st.columns(2)
        with adv_c1:
            ss.cfg_rpm = int(
                st.number_input(
                    "Maks request / menit",
                    0,
                    1000,
                    int(ss.get("cfg_rpm", settings.rpm)),
                    help="0 = tanpa batas",
                    key="dlg_num_rpm",
                )
            )
            ss.cfg_chunk_tokens = int(
                st.number_input(
                    "Ukuran chunk (token)",
                    500,
                    12000,
                    int(ss.get("cfg_chunk_tokens", settings.chunk_tokens)),
                    step=250,
                    key="dlg_num_chunk",
                )
            )
        with adv_c2:
            ss.cfg_concurrency = int(
                st.number_input(
                    "Bab paralel",
                    1,
                    16,
                    int(ss.get("cfg_concurrency", settings.concurrency)),
                    key="dlg_num_conc",
                )
            )
            ss.cfg_temperature = float(
                st.slider(
                    "Temperature",
                    0.0,
                    1.0,
                    float(ss.get("cfg_temperature", 0.30)),
                    0.05,
                    key="dlg_slider_temp",
                )
            )


@st.fragment
def _render_sidebar_setting_trigger() -> None:
    """Fragment khusus tombol Setting agar klik membuka modal tanpa me-reload halaman yang sedang aktif."""
    if st.button(
        "Setting",
        icon=":material/tune:",
        type="secondary",
        width="stretch",
        key="menu_setting",
    ):
        open_setting_modal()


# ============================================================== SIDEBAR KIRI (4 MENU)
translated_novels = cache.list_translated_novels()
current_page = ss.get("active_page", "dashboard")
if current_page not in ("dashboard", "translate", "novel"):
    current_page = "dashboard"
    ss.active_page = "dashboard"

n_api = len(ss.get("active_provider_keys") or configured_provider_names(settings))
model = ss.get("cfg_model")
fallbacks = _get_active_fallbacks(model_ids)
rpm = int(ss.get("cfg_rpm", settings.rpm))
concurrency = int(ss.get("cfg_concurrency", settings.concurrency))
chunk_tokens = int(ss.get("cfg_chunk_tokens", settings.chunk_tokens))
temperature = float(ss.get("cfg_temperature", 0.30))

with st.sidebar:
    st.html(
        f'<div class="shiori-wrap" data-mode="{mode}">'
        '<div class="shiori-sb-head">'
        '<svg class="shiori-logo" viewBox="0 0 40 40" aria-hidden="true">'
        '<rect class="shiori-logo-bg" x="1.5" y="1.5" width="37" height="37" rx="11"/>'
        '<path class="shiori-logo-stroke" pathLength="1" d="M10.5 13h6.5a3 3 0 0 1 3 3v12a2.5 2.5 0 0 0-2.5-2.5h-7z"/>'
        '<path class="shiori-logo-stroke" pathLength="1" d="M29.5 13H23a3 3 0 0 0-3 3v12a2.5 2.5 0 0 1 2.5-2.5h7z"/>'
        '<path class="shiori-logo-ribbon" d="M24.2 13v8.4l1.8-1.5 1.8 1.5V13z"/>'
        "</svg>"
        '<div><div class="shiori-bname">Akkira</div><div class="shiori-bsub">Novel TL</div></div>'
        "</div>"
        '<div class="shiori-sb-nav-lbl">Navigasi</div>'
        "</div>"
    )

    st.button(
        "Dashboard",
        icon=":material/space_dashboard:",
        type="primary" if current_page == "dashboard" else "secondary",
        width="stretch",
        key="menu_dashboard",
        on_click=_go_page,
        args=("dashboard",),
    )
    st.button(
        "Translate",
        icon=":material/translate:",
        type="primary" if current_page == "translate" else "secondary",
        width="stretch",
        key="menu_translate",
        on_click=_go_page,
        args=("translate",),
    )
    st.button(
        "Novel",
        icon=":material/library_books:",
        type="primary" if current_page == "novel" else "secondary",
        width="stretch",
        key="menu_novel",
        on_click=_go_page,
        args=("novel",),
    )
    _render_sidebar_setting_trigger()

    active_chip_short = _format_model_chip(model or "", ss.get("active_label_map"))
    st.html(
        f'<div class="shiori-wrap" data-mode="{mode}">'
        '<div class="shiori-sb-foot">'
        '<div class="shiori-sb-foot-row">'
        f'<span style="display:inline-flex;align-items:center;gap:6px;"><span class="shiori-dot"></span>{n_api} API aktif</span>'
        f"<span><b>{len(model_ids)}</b> model</span>"
        "</div>"
        f'<div class="shiori-sb-model" title="{escape(active_chip_short)}">{escape(active_chip_short)}</div>'
        '<div class="shiori-sb-foot-row">'
        "<span>Koleksi selesai</span>"
        f"<span><b>{len(translated_novels)}</b> novel</span>"
        "</div>"
        "</div></div>"
    )


# ============================================================== HELPER UI & FRAGMENT PROGRES
def _render_progress_html(
    *,
    left_html: str,
    right_html: str,
    ratio: float,
    active_model_chip: str = "",
    done_flag: bool = False,
) -> str:
    pct_w = max(0.0, min(100.0, ratio * 100.0))
    shine = "" if done_flag else '<span class="shiori-bar-shine"></span>'
    pill_txt = "Selesai" if done_flag else "Berjalan"
    mod_html = (
        f'<div class="shiori-pg-meta"><span>Model aktif</span>'
        f'<span class="shiori-mchip">{escape(active_model_chip)}</span></div>'
        if active_model_chip and active_model_chip != "-"
        else ""
    )
    return (
        f'<div class="shiori-wrap shiori-pg-wrap" data-mode="{mode}">'
        '<div class="shiori-pg-head">'
        f'<div class="shiori-pg-left"><span class="shiori-pill"><span class="shiori-dot"></span>{pill_txt}</span>'
        f"<span>{left_html}</span></div>"
        f'<div class="shiori-pg-right">{right_html}</div>'
        "</div>"
        f'<div class="shiori-bar"><div class="shiori-bar-fill" style="width:{pct_w:.1f}%">{shine}</div></div>'
        f"{mod_html}"
        "</div>"
    )


def _make_shiori_progress(rpm_val: int, get_active_model=None, initial_text: str = "Menyiapkan…"):
    """Kartu progres sinkron untuk pembacaan file / pemindaian glosarium."""
    slot = st.empty()
    state = {
        "t0": time.time(),
        "last_t": time.time(),
        "last_done": 0,
        "live_steps": 0,
        "live_time": 0.0,
    }
    base_step_sec = max(8.0, 60.0 / max(int(rpm_val), 1)) if rpm_val else 8.0

    def render(left_html: str, right_html: str, ratio: float, done_flag: bool = False) -> None:
        cur_mod = _format_model_chip(get_active_model() if get_active_model else "", ss.get("active_label_map"))
        slot.html(
            _render_progress_html(
                left_html=left_html,
                right_html=right_html,
                ratio=ratio,
                active_model_chip=cur_mod,
                done_flag=done_flag,
            )
        )

    render(escape(initial_text), "Menghitung estimasi…", 0.0)

    def update(done: int, total: int, msg: str) -> None:
        now = time.time()
        tot = max(int(total), 1)
        dn = max(0, min(int(done), tot))
        dd = dn - state["last_done"]
        dt = now - state["last_t"]
        if dd > 0:
            if dt > 0.35:
                state["live_steps"] += dd
                state["live_time"] += dt
            state["last_done"] = dn
            state["last_t"] = now

        pct = int(round(dn / tot * 100))
        left = f"<b>{dn}/{tot}</b> ({pct}%) · {escape(msg)}"
        is_done = dn >= tot and total > 0
        if is_done:
            right = f"Selesai dalam <b>{_fmt_duration(now - state['t0'])}</b>"
        else:
            rem = max(0, tot - dn)
            if state["live_steps"] >= 2:
                avg_sec = state["live_time"] / state["live_steps"]
            elif state["live_steps"] == 1:
                avg_sec = 0.65 * state["live_time"] + 0.35 * base_step_sec
            else:
                avg_sec = base_step_sec
            eta_sec = max(1.0, rem * avg_sec)
            eta_clock = time.strftime("%H:%M", time.localtime(now + eta_sec))
            right = f"Estimasi sisa <b>±{_fmt_duration(eta_sec)}</b> · selesai ±{eta_clock}"
        render(left, right, dn / tot, done_flag=is_done)

    def clear() -> None:
        slot.empty()

    return update, clear


def _render_novel_cards_grid(novels_slice: list[dict], *, card_prefix: str = "novel_card") -> None:
    """Render grid kartu novel terjemahan beserta cover rasio buku & tombol split Download PDF/EPUB."""
    with st.grid(min_column_width=220, gap="medium"):
        for nov in novels_slice:
            nid = nov["id"]
            n_title = nov["title"]
            n_vol = nov["volume"]
            n_pages = nov["total_pages"]
            n_date = nov["translated_date_id"]
            cov_blob = nov.get("cover_blob")
            cov_mime = nov.get("cover_mime") or "image/jpeg"

            with st.container(border=True, key=f"{card_prefix}_{nid}"):
                if cov_blob:
                    b64_img = base64.b64encode(cov_blob).decode("ascii")
                    cover_html = (
                        '<div class="shiori-lib-cover-box">'
                        f'<img class="shiori-lib-cover-img" src="data:{escape(cov_mime)};base64,{b64_img}" '
                        f'alt="Sampul {escape(n_title)} Volume {escape(n_vol)}" loading="lazy"/>'
                        "</div>"
                    )
                else:
                    cover_html = (
                        f'<div class="shiori-lib-cover-box shiori-lib-placeholder" role="img" '
                        f'aria-label="Placeholder sampul {escape(n_title)}">'
                        '<div class="shiori-lib-ph-inner">'
                        f'<span class="shiori-lib-ph-vol">Volume {escape(n_vol)}</span>'
                        f'<div class="shiori-lib-ph-title">{escape(n_title)}</div>'
                        '<span class="shiori-lib-ph-mark">栞</span>'
                        "</div></div>"
                    )

                st.html(
                    f'<div class="shiori-wrap shiori-lib-card" data-mode="{mode}">'
                    f"{cover_html}"
                    '<div class="shiori-lib-info">'
                    f'<h3 class="shiori-lib-title" title="{escape(n_title)}">{escape(n_title)}</h3>'
                    '<div class="shiori-lib-meta">'
                    f'<span class="shiori-lib-vol">Volume {escape(n_vol)}</span>'
                    f'<span class="shiori-lib-pages">{n_pages} halaman</span>'
                    "</div>"
                    f'<div class="shiori-lib-date">Diterjemahkan pada {escape(n_date)}</div>'
                    "</div></div>"
                )

                dl_err = split_download_button(
                    novel_id=nid,
                    title=n_title,
                    volume=n_vol,
                    export_fn=lambda target_id, fmt: cache.export_library_file(target_id, fmt, LIBRARY_DIR),
                )
                if dl_err:
                    st.error(dl_err, icon=":material/error:")


@st.fragment(run_every=1.5)
def _render_library_bg_banner() -> None:
    job = job_mgr.current
    if job is None:
        return
    snap = job.snapshot()
    if snap["status"] in ("running", "building"):
        ss._lib_watching_job = snap["job_id"]
        tot = max(snap["total"], 1)
        left = (
            f"<b>Menerjemahkan di latar belakang:</b> {escape(snap['book_title'][:38])} · "
            f"<b>{snap['done']}/{tot}</b> ({snap['pct']}%)"
        )
        right = (
            f"Estimasi sisa <b>±{_fmt_duration(snap['eta_sec'])}</b> · selesai ±{snap['eta_clock']}"
            if snap["total"] > 0
            else "Menyiapkan…"
        )
        chip = _format_model_chip(snap["active_model"], ss.get("active_label_map"))
        st.html(
            f'<div class="shiori-wrap shiori-bg-strip" data-mode="{mode}">'
            + _render_progress_html(
                left_html=left,
                right_html=right,
                ratio=snap["ratio"],
                active_model_chip=chip,
                done_flag=False,
            )
            + "</div>"
        )
    elif ss.get("_lib_watching_job") == snap["job_id"]:
        ss._lib_watching_job = None
        st.rerun()


@st.fragment(run_every=1.2)
def _render_translator_bg_progress() -> None:
    job = job_mgr.current
    if job is None:
        return
    snap = job.snapshot()
    if snap["status"] in ("running", "building"):
        ss._tr_watching_job = snap["job_id"]
        with st.container(border=True, key="progress_card"):
            if st.button(
                "Berhenti sementara (simpan progres)",
                icon=":material/pause_circle:",
                key="stop_active_tr",
            ):
                job.cancel()
                st.rerun()

            if snap["total"] > 0:
                left = f"<b>{snap['done']}/{snap['total']}</b> ({snap['pct']}%) · {escape(snap['msg'])}"
                right = f"Estimasi sisa <b>±{_fmt_duration(snap['eta_sec'])}</b> · selesai ±{snap['eta_clock']}"
            else:
                left = escape(snap["msg"])
                right = "Menghitung estimasi…"
            chip = _format_model_chip(snap["active_model"], ss.get("active_label_map"))
            st.html(
                _render_progress_html(
                    left_html=left,
                    right_html=right,
                    ratio=snap["ratio"],
                    active_model_chip=chip,
                    done_flag=False,
                )
            )
            if snap["logs"]:
                st.code("\n".join(snap["logs"][-6:]), language=None)
    elif ss.get("_tr_watching_job") == snap["job_id"]:
        ss._tr_watching_job = None
        st.rerun()


# ============================================================== TOP BAR RINGKAS
st.html(
    f'<div class="shiori-wrap" data-mode="{mode}">'
    '<div class="shiori-top">'
    '<div class="shiori-brand">'
    '<svg class="shiori-logo" viewBox="0 0 40 40" aria-hidden="true">'
    '<rect class="shiori-logo-bg" x="1.5" y="1.5" width="37" height="37" rx="11"/>'
    '<path class="shiori-logo-stroke" pathLength="1" d="M10.5 13h6.5a3 3 0 0 1 3 3v12a2.5 2.5 0 0 0-2.5-2.5h-7z"/>'
    '<path class="shiori-logo-stroke" pathLength="1" d="M29.5 13H23a3 3 0 0 0-3 3v12a2.5 2.5 0 0 1 2.5-2.5h7z"/>'
    '<path class="shiori-logo-ribbon" d="M24.2 13v8.4l1.8-1.5 1.8 1.5V13z"/>'
    "</svg>"
    '<div><div class="shiori-bname">Akkira Novel TL</div><div class="shiori-bsub">Editorial Light Novel Studio</div></div>'
    "</div>"
    f'<span class="shiori-pill"><span class="shiori-dot"></span>{n_api} API aktif · {len(model_ids)} model siap</span>'
    "</div></div>"
)


# ============================================================== 1. HALAMAN: DASHBOARD
if current_page == "dashboard":
    with st.container(border=True, key="dash_hero_card"):
        hero_l, hero_r = st.columns([1.55, 1.0], vertical_alignment="center")
        with hero_l:
            st.html(
                f'<div class="shiori-wrap shiori-dash-intro" data-mode="{mode}">'
                '<div class="shiori-dash-orb" aria-hidden="true"></div>'
                '<div class="shiori-eyebrow">Akkira Novel TL · Studio Penerjemah Novel</div>'
                '<h1 class="shiori-h1">Ruang baca &amp; penerjemah light novel <em>lintas bahasa.</em></h1>'
                '<p class="shiori-lead">Akkira Novel TL menerjemahkan light novel dan webnovel berbahasa '
                "<b>Jepang, Mandarin, dan Inggris ke Bahasa Indonesia</b> dengan gaya sastra yang luwes. "
                "Dilengkapi ekstraksi glosarium kanon lintas volume, memori terjemahan hemat token, rotasi multi-AI "
                "otomatis tanpa putus, serta hasil unduhan <b>PDF ramah layar HP</b> dan <b>EPUB berilustrasi</b>.</p>"
                '<div class="shiori-feat-row">'
                '<span class="shiori-feat-chip">'
                '<svg class="shiori-feat-ic" viewBox="0 0 20 20" fill="none" aria-hidden="true">'
                '<path d="M3 5h8M7 3v2m1.5 0c-.5 3.2-2.4 6-5 7.5M5.5 8.5c1.1 1.4 2.6 2.7 4.3 3.5M11.5 16.5l3-7 3 7m-5-2h4" '
                'stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>'
                "JP · ZH · EN → Indonesia</span>"
                '<span class="shiori-feat-chip">'
                '<svg class="shiori-feat-ic" viewBox="0 0 20 20" fill="none" aria-hidden="true">'
                '<path d="M4.5 4.5h5a2 2 0 0 1 2 2v9a1.5 1.5 0 0 0-1.5-1.5h-5.5zm11 0h-5a2 2 0 0 0-2 2v9a1.5 1.5 0 0 1 1.5-1.5h5.5z" '
                'stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/></svg>'
                "Glosarium Kanon &amp; Memori Seri</span>"
                '<span class="shiori-feat-chip">'
                '<svg class="shiori-feat-ic" viewBox="0 0 20 20" fill="none" aria-hidden="true">'
                '<path d="M6 3.5h5.5L15.5 7.5V16a1 1 0 0 1-1 1h-8.5a1 1 0 0 1-1-1v-11.5a1 1 0 0 1 1-1z" '
                'stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/>'
                '<path d="M11 3.5v4h4" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/></svg>'
                "PDF A5 HP &amp; EPUB Valid</span>"
                "</div></div>"
            )
            with st.container(horizontal=True):
                st.button(
                    "Mulai Translate Novel",
                    type="primary",
                    icon=":material/translate:",
                    key="dash_cta_translate",
                    on_click=_go_page,
                    args=("translate",),
                )
                st.button(
                    f"Lihat Koleksi Novel ({len(translated_novels)})",
                    type="secondary",
                    icon=":material/library_books:",
                    key="dash_cta_novel",
                    on_click=_go_page,
                    args=("novel",),
                )

        with hero_r:
            st.html(
                f'<div class="shiori-wrap shiori-gif-stage" data-mode="{mode}">'
                '<div class="shiori-gif-aura" aria-hidden="true"></div>'
                '<div class="shiori-gif-card">'
                f'<img class="shiori-gif-media" src="{escape(HANNI_TENOR_GIF_PRIMARY)}" '
                'alt="GIF Hanni Pham NewJeans" '
                f'onerror="if(!this.dataset.fb){{this.dataset.fb=\'1\';this.src=\'{escape(HANNI_TENOR_GIF_FALLBACK)}\';}}'
                'else{this.style.display=\'none\';this.nextElementSibling.style.display=\'block\';}" />'
                f'<iframe class="shiori-gif-embed" src="{escape(HANNI_TENOR_EMBED_URL)}" '
                'title="Hanni Pham NewJeans Tenor GIF" loading="lazy" allowfullscreen></iframe>'
                '<div class="shiori-gif-cap">'
                "<span>Hanni Pham · Reading Companion</span>"
                f'<a href="{escape(HANNI_TENOR_PAGE_URL)}" target="_blank" rel="noopener noreferrer">Tenor ↗</a>'
                "</div></div></div>"
            )

    total_pdf_pages = sum(int(n.get("total_pages") or 0) for n in translated_novels)
    with st.grid(4):
        st.metric("Novel Selesai", f"{len(translated_novels)}", border=True)
        st.metric("Total Halaman PDF", f"{total_pdf_pages:,}", border=True)
        st.metric("Model AI Siap", f"{len(model_ids)}", border=True)
        st.metric("Provider Aktif", f"{n_api}", border=True)

    if active_bg_job is not None and (
        active_bg_job.is_active or ss.get("_lib_watching_job") == active_bg_job.job_id
    ):
        _render_library_bg_banner()

    sec_l, sec_r = st.columns([3.0, 1.1], vertical_alignment="bottom")
    with sec_l:
        st.html(
            f'<div class="shiori-wrap" data-mode="{mode}">'
            '<div class="shiori-sec-head"><h2 class="shiori-sec-title">Hasil Terjemahan Terbaru</h2></div>'
            '<p class="shiori-sec-sub">Novel yang baru saja selesai diterjemahkan dan siap diunduh kapan saja dalam format PDF maupun EPUB.</p>'
            "</div>"
        )
    with sec_r:
        if len(translated_novels) > 0:
            st.button(
                "Lihat semua novel",
                icon=":material/arrow_forward:",
                width="stretch",
                key="dash_view_all_novels",
                on_click=_go_page,
                args=("novel",),
            )

    if not translated_novels:
        with st.container(border=True, key="empty_lib_card"):
            st.html(
                f'<div class="shiori-wrap shiori-empty-box" data-mode="{mode}">'
                '<svg width="52" height="52" viewBox="0 0 48 48" fill="none" aria-hidden="true">'
                '<rect x="6" y="8" width="10" height="32" rx="2.5" stroke="currentColor" stroke-width="1.8" opacity="0.65"/>'
                '<rect x="18" y="8" width="10" height="32" rx="2.5" stroke="currentColor" stroke-width="1.8" opacity="0.85"/>'
                '<path d="M31 9.5 39.5 8l3.5 30.5-8.5 1.5z" stroke="currentColor" stroke-width="1.8"/>'
                "</svg>"
                '<h3 class="shiori-empty-title">Belum ada terjemahan selesai</h3>'
                '<p class="shiori-empty-sub">Buka menu <b>Translate</b> di sidebar kiri untuk mengunggah file EPUB, PDF, '
                "TXT, atau DOCX pertamamu.</p>"
                "</div>"
            )
    else:
        _render_novel_cards_grid(translated_novels[:DASHBOARD_RECENT_LIMIT], card_prefix="novel_card_dash")


# ============================================================== 2. HALAMAN: NOVEL (PAGINATION MAKS 8)
elif current_page == "novel":
    st.html(
        f'<div class="shiori-wrap" data-mode="{mode}">'
        '<div class="shiori-eyebrow">Rak Koleksi Terjemahan</div>'
        '<h1 class="shiori-h1">Koleksi <em>Novel</em></h1>'
        '<p class="shiori-lead">Setiap novel yang selesai diterjemahkan 100% otomatis tersimpan di sini beserta '
        "sampul, hitungan halaman PDF presisi, dan hasil suntingan terakhirmu.</p>"
        "</div>"
    )

    if active_bg_job is not None and (
        active_bg_job.is_active or ss.get("_lib_watching_job") == active_bg_job.job_id
    ):
        _render_library_bg_banner()

    if not translated_novels:
        with st.container(border=True, key="empty_lib_card"):
            st.html(
                f'<div class="shiori-wrap shiori-empty-box" data-mode="{mode}">'
                '<svg width="56" height="56" viewBox="0 0 48 48" fill="none" aria-hidden="true">'
                '<rect x="6" y="8" width="10" height="32" rx="2.5" stroke="currentColor" stroke-width="1.8" opacity="0.65"/>'
                '<rect x="18" y="8" width="10" height="32" rx="2.5" stroke="currentColor" stroke-width="1.8" opacity="0.85"/>'
                '<path d="M31 9.5 39.5 8l3.5 30.5-8.5 1.5z" stroke="currentColor" stroke-width="1.8"/>'
                "</svg>"
                '<h2 class="shiori-empty-title">Belum ada novel yang diterjemahkan</h2>'
                '<p class="shiori-empty-sub">Unggah dan selesaikan terjemahan novel pertamamu hingga 100% di menu '
                "<b>Translate</b>. Novel yang sudah selesai akan otomatis tersimpan di halaman ini.</p>"
                "</div>"
            )
            c_l, c_m, c_r = st.columns([1.2, 1.4, 1.2])
            with c_m:
                st.button(
                    "Mulai menerjemahkan novel",
                    type="primary",
                    icon=":material/translate:",
                    width="stretch",
                    on_click=_go_page,
                    args=("translate",),
                )
    else:
        search_col, _ = st.columns([1.8, 2.2])
        with search_col:
            lib_query = (
                st.text_input(
                    "Cari novel terjemahan",
                    placeholder="Cari nama novel…",
                    type="search",
                    live=True,
                    icon=":material/search:",
                    label_visibility="collapsed",
                    key="lib_search_input",
                )
                or ""
            )
        q_norm = lib_query.strip().lower()
        if ss.get("_prev_lib_query", "") != q_norm:
            ss._prev_lib_query = q_norm
            ss.lib_page = 1
            ss._lib_nav_dir = "init"

        filtered_novels = (
            [
                n
                for n in translated_novels
                if q_norm in n["title"].lower() or q_norm in f"volume {n['volume']}".lower()
            ]
            if q_norm
            else translated_novels
        )

        if not filtered_novels:
            st.info(
                f"Tidak ditemukan novel dengan kata kunci **“{lib_query.strip()}”**.",
                icon=":material/search_off:",
            )
        else:
            total_novels = len(filtered_novels)
            total_pages = max(1, (total_novels + NOVELS_PER_PAGE - 1) // NOVELS_PER_PAGE)
            cur_lib_page = max(1, min(int(ss.get("lib_page", 1)), total_pages))
            ss.lib_page = cur_lib_page
            start_idx = (cur_lib_page - 1) * NOVELS_PER_PAGE
            end_idx = min(start_idx + NOVELS_PER_PAGE, total_novels)
            page_novels = filtered_novels[start_idx:end_idx]
            q_sig = hashlib.md5(q_norm.encode("utf-8")).hexdigest()[:6]
            nav_dir = ss.get("_lib_nav_dir", "init")
            if nav_dir not in ("next", "prev", "init"):
                nav_dir = "init"

            def _switch_novel_page(target_p: int, cur_p: int = cur_lib_page) -> None:
                ss._lib_nav_dir = "next" if target_p > cur_p else ("prev" if target_p < cur_p else "init")
                ss.lib_page = target_p

            with st.container(key=f"lib_page_view_{nav_dir}_{cur_lib_page}_{q_sig}"):
                _render_novel_cards_grid(page_novels, card_prefix="novel_card")

            # Kontrol Pagination (maksimal 8 novel per halaman)
            st.html(
                f'<div class="shiori-wrap shiori-page-info" data-mode="{mode}">'
                f"Menampilkan <b>{start_idx + 1}–{end_idx}</b> dari <b>{total_novels}</b> novel · "
                f"Halaman <b>{cur_lib_page}</b> / <b>{total_pages}</b> (maks. {NOVELS_PER_PAGE} per halaman)"
                "</div>"
            )
            if total_pages > 1:
                _, pg_mid, _ = st.columns([1.2, 2.4, 1.2])
                with pg_mid:
                    with st.container(horizontal=True):
                        st.button(
                            "Sebelumnya",
                            icon=":material/chevron_left:",
                            disabled=cur_lib_page <= 1,
                            width="stretch",
                            key="lib_pg_prev",
                            on_click=_switch_novel_page,
                            args=(max(1, cur_lib_page - 1), cur_lib_page),
                        )
                        for p_no in range(1, total_pages + 1):
                            st.button(
                                str(p_no),
                                type="primary" if p_no == cur_lib_page else "secondary",
                                key=f"lib_pg_num_{p_no}",
                                on_click=_switch_novel_page,
                                args=(p_no, cur_lib_page),
                            )
                        st.button(
                            "Berikutnya",
                            icon=":material/chevron_right:",
                            disabled=cur_lib_page >= total_pages,
                            width="stretch",
                            key="lib_pg_next",
                            on_click=_switch_novel_page,
                            args=(min(total_pages, cur_lib_page + 1), cur_lib_page),
                        )


# ============================================================== 3. HALAMAN: TRANSLATE
else:
    job_running_now = active_bg_job is not None and active_bg_job.is_active
    has_book = "book" in ss and bool(ss.get("source_path"))
    has_outputs = bool(ss.get("outputs")) and any(Path(p).exists() for p in (ss.get("outputs") or {}).values())
    has_gloss = bool(ss.get("glossary"))

    if not has_book:
        cur_step = 1
    elif has_outputs:
        cur_step = 4
    elif has_gloss or job_running_now:
        cur_step = 3
    else:
        cur_step = 2

    step_fill_pct = (cur_step - 1) / 3 * 75.0
    steps_meta = [(1, "Unggah"), (2, "Glosarium"), (3, "Terjemahkan"), (4, "Unduh")]
    steps_li = []
    for num, lbl in steps_meta:
        cls = "done" if num < cur_step else ("active" if num == cur_step else "")
        dot_inner = "✓" if num < cur_step else str(num)
        steps_li.append(f'<li class="shiori-step {cls}"><span class="shiori-sdot">{dot_inner}</span><span>{lbl}</span></li>')

    st.html(
        f'<div class="shiori-wrap" data-mode="{mode}">'
        '<div class="shiori-eyebrow">Jepang / Mandarin / Inggris → Indonesia</div>'
        '<h1 class="shiori-h1">Terjemahkan novel favoritmu, <em>tetap terasa seperti novel.</em></h1>'
        '<p class="shiori-lead">Unggah EPUB, PDF, TXT, atau DOCX. Glosarium seri, memori terjemahan, '
        "dan rotasi seluruh model cadangan bekerja otomatis di belakang layar.</p>"
        '<ol class="shiori-stepper">'
        f'<span class="shiori-stepper-fill" style="width:{step_fill_pct:.1f}%"></span>'
        + "".join(steps_li)
        + "</ol></div>"
    )

    # ============================================================== UPLOAD
    with st.container(border=True, key="upload_card"):
        uploaded = st.file_uploader(
            "Seret novel ke sini",
            type=["epub", "pdf", "txt", "md", "docx"],
            help="Mendukung format EPUB, PDF, TXT, MD, dan DOCX.",
            disabled=job_running_now,
        )
        use_ocr = False
        if uploaded and uploaded.name.lower().endswith(".pdf"):
            use_ocr = st.toggle(
                "Gunakan OCR AI untuk halaman PDF hasil scan (memakai kuota tambahan)",
                disabled=job_running_now,
            )
        if job_running_now:
            st.caption("Proses terjemahan sedang berjalan di latar belakang — kamu bebas berpindah ke **Dashboard** atau **Novel** tanpa mengganggu prosesnya.")

    if uploaded and not job_running_now:
        data = uploaded.getvalue()
        fhash = hashlib.sha256(data).hexdigest()[:16]
        book_key = f"{fhash}|{use_ocr}|{_APP_BUILD}"
        if ss.get("book_key") != book_key:
            path = UPLOAD_DIR / f"{fhash}_{Path(uploaded.name).name}"
            path.write_bytes(data)
            if use_ocr and not model:
                st.error("Pilih model terlebih dahulu di menu **Setting** untuk menjalankan OCR.", icon=":material/error:")
                st.stop()
            r_upd, r_clr = _make_shiori_progress(int(rpm), initial_text="Membaca struktur novel…")
            try:
                ocr_fn = make_translator().ocr_image if use_ocr else None
                book = load_book(path, ocr=ocr_fn, progress=r_upd)
            except Exception as e:  # noqa: BLE001
                r_clr()
                st.error(f"Gagal membaca file: {e}", icon=":material/error:")
                st.stop()
            r_clr()
            job_mgr.clear_if_book_changed(book_key)
            s_key, s_name = extract_series_info(book.title, book.author, Path(uploaded.name).stem)
            gl_entries, gl_origin = cache.get_glossary(book.fingerprint, s_key)
            ss.book, ss.book_key, ss.source_path = book, book_key, path
            ss.series_key, ss.series_name = s_key, s_name
            ss.glossary, ss.glossary_origin = gl_entries, gl_origin
            ss.outputs, ss.logs, ss.just_finished, ss.last_stats = {}, [], False, None
            ss.saved_library_id = None
            st.rerun()

    # ============================================================== BOOK WORKSPACE
    if has_book:
        book = ss.book
        source_stem = Path(ss.source_path).stem.split("_", 1)[-1]
        for w in book.warnings:
            st.warning(w, icon=":material/warning:")

        texts = [b.text for b in book.text_blocks()]
        n_chunks = len(make_chunks(texts, int(chunk_tokens)))
        in_tokens = sum(estimate_tokens(t) for t in texts)
        est_mins = max(1, round(n_chunks / max(int(rpm), 1))) if rpm else max(1, round(n_chunks * 0.15))

        lang_opts = {"ja": "Jepang", "zh": "Mandarin (China)", "en": "Inggris"}
        detected = book.language if book.language in lang_opts else "en"

        # Kartu Buku (Sampul mini + Judul + Statistik)
        with st.container(border=True, key="book_card"):
            col_cov, col_meta = st.columns([1, 5.2], vertical_alignment="center")
            with col_cov:
                cov_bytes = book.images.get(book.cover) if book.cover else None
                if not cov_bytes and book.chapters:
                    first_img = next((b.src for b in book.chapters[0].blocks if b.kind == "img" and b.src in book.images), None)
                    cov_bytes = book.images.get(first_img) if first_img else None
                if cov_bytes:
                    st.image(cov_bytes, alt=f"Sampul novel {book.title}", width=112)
                else:
                    short_cov = escape((book.title or "Novel")[:14])
                    st.html(
                        f'<div class="shiori-wrap" data-mode="{mode}">'
                        '<div class="shiori-cover" aria-hidden="true">'
                        f'<span class="shiori-cover-jp">{short_cov}</span>'
                        '<span class="shiori-cover-rule"></span>'
                        '<span class="shiori-cover-mark">栞</span>'
                        "</div></div>"
                    )
            with col_meta:
                det_lbl = f"{lang_opts.get(detected, 'Asing')} · terdeteksi otomatis"
                sub_parts = [p for p in (ss.get("series_name"), book.author) if p]
                sub_line = " · ".join(dict.fromkeys(sub_parts)) or Path(ss.source_path).name.split("_", 1)[-1]
                st.html(
                    f'<div class="shiori-wrap" data-mode="{mode}">'
                    f'<div class="shiori-eyebrow">{escape(det_lbl)}</div>'
                    f'<div class="shiori-jp-title">{escape(book.title)}</div>'
                    f'<div class="shiori-sub">{escape(sub_line)}</div>'
                    "</div>"
                )
                picked_lang = st.segmented_control(
                    "Bahasa sumber",
                    list(lang_opts),
                    default=detected,
                    format_func=lambda k: lang_opts[k] + (" (terdeteksi)" if k == book.language else ""),
                    disabled=job_running_now,
                )
                source_lang = picked_lang or detected

            with st.grid(4):
                st.metric("Bab", f"{len(book.chapters)}", border=True)
                st.metric("Karakter", f"{book.char_count():,}", border=True)
                st.metric("Gambar", f"{len(book.images)}", border=True)
                st.metric("Estimasi", f"±{est_mins} mnt", border=True)

        # Banner Glosarium Seri
        if ss.get("glossary_origin") == "series" and ss.glossary:
            with st.container(key="series_banner"):
                st.success(
                    f"**{len(ss.glossary)} istilah** dari volume sebelumnya (**{ss.get('series_name') or book.title}**) "
                    "dimuat otomatis. Hemat ±3 request — kamu bisa langsung ke tab **Terjemahkan**.",
                    title="Glosarium seri ditemukan",
                    icon=":material/autorenew:",
                )

        # Panel Utama Bertab
        with st.container(border=True, key="work_card"):
            gl_count = len(ss.glossary or [])
            tab_gloss, tab_tr, tab_prev = st.tabs(
                [
                    f":material/menu_book: Glosarium ({gl_count})",
                    ":material/translate: Terjemahkan",
                    ":material/visibility: Pratinjau & Edit",
                ]
            )

            # ---------------------------------------------------------- Tab 1: Glosarium
            with tab_gloss:
                st.caption(
                    "Glosarium menjaga nama tokoh (Romanji / Pinyin), tempat, sekte/organisasi, dan istilah cerita tetap konsisten di seluruh volume seri yang sama."
                )
                gt1, gt2, gt3 = st.columns([2.2, 1.4, 1.3], vertical_alignment="bottom")
                with gt1:
                    gl_query = st.text_input(
                        "Cari istilah glosarium",
                        placeholder="Cari karakter atau istilah…",
                        icon=":material/search:",
                    )
                with gt2:
                    default_calls = 1 if ss.glossary else 3
                    max_calls = st.slider("Bagian buku yang dipindai", 1, 10, default_calls, disabled=job_running_now)
                with gt3:
                    btn_lbl = "Cari istilah baru" if ss.glossary else "Buat glosarium"
                    gen_gloss = st.button(
                        btn_lbl,
                        icon=":material/auto_awesome:",
                        width="stretch",
                        disabled=not ss.get("cfg_model") or job_running_now,
                    )

                if gen_gloss:
                    tr_g = make_translator(log_fn=st.caption)
                    g_upd, g_clr = _make_shiori_progress(
                        int(ss.get("cfg_rpm", rpm)),
                        get_active_model=lambda: tr_g.router.current,
                        initial_text="Memindai nama tokoh & istilah…",
                    )
                    try:
                        built = tr_g.build_glossary(
                            book,
                            source_lang,
                            max_calls=max_calls,
                            existing=ss.glossary,
                            progress=g_upd,
                        )
                        ss.glossary = cache.save_glossary(
                            book.fingerprint, built, series_key=ss.get("series_key", ""), overwrite_series=False
                        )
                        ss.glossary_origin = "book"
                        g_clr()
                        st.rerun()
                    except ProviderError as e:
                        g_clr()
                        st.error(f"{type(e).__name__}: {e}", title="Gagal memindai glosarium", icon=":material/error:")

                full_gloss = list(ss.glossary or [])
                q_low = gl_query.strip().lower()
                if q_low:
                    shown_gloss = [
                        g
                        for g in full_gloss
                        if q_low in " ".join(str(g.get(k, "")) for k in ("source", "target", "type", "note")).lower()
                    ]
                else:
                    shown_gloss = full_gloss

                df = pd.DataFrame(shown_gloss, columns=["source", "target", "type", "note"])
                edited = st.data_editor(
                    df,
                    num_rows="dynamic",
                    alt="Tabel glosarium karakter dan istilah novel",
                    key=f"gloss_{book.fingerprint}_{len(full_gloss)}_{q_low}",
                    column_config={
                        "source": "Asli",
                        "target": "Terjemahan",
                        "type": "Jenis",
                        "note": "Catatan",
                    },
                )
                if st.button("Simpan glosarium", icon=":material/save:", disabled=job_running_now):
                    edited_rows = [
                        {k: ("" if pd.isna(v) else str(v)) for k, v in row.items()}
                        for row in edited.to_dict("records")
                        if str(row.get("source") or "").strip()
                    ]
                    if q_low:
                        shown_sources = {str(g.get("source") or "").strip() for g in shown_gloss}
                        untouched = [g for g in full_gloss if str(g.get("source") or "").strip() not in shown_sources]
                        final_rows = untouched + edited_rows
                    else:
                        final_rows = edited_rows
                    ss.glossary = cache.save_glossary(
                        book.fingerprint, final_rows, series_key=ss.get("series_key", ""), overwrite_series=True
                    )
                    ss.glossary_origin = "book"
                    st.success(
                        f"{len(ss.glossary)} istilah tersimpan untuk novel ini & seluruh volume seri yang sama.",
                        title="Glosarium disimpan",
                        icon=":material/check_circle:",
                    )

            # ---------------------------------------------------------- Tab 2: Terjemahkan
            with tab_tr:
                r1_c1, r1_c2 = st.columns(2)
                honorific = "localize" if source_lang == "zh" else "keep"
                with r1_c1:
                    if source_lang == "ja":
                        picked_hon = st.segmented_control(
                            "Honorifik Jepang",
                            ["keep", "localize"],
                            default="keep",
                            format_func=lambda k: {
                                "keep": "Pertahankan (-san, -kun)",
                                "localize": "Lokalisasi (Kak, Tuan)",
                            }[k],
                            disabled=job_running_now,
                        )
                        honorific = picked_hon or "keep"
                    elif source_lang == "zh":
                        picked_hon = st.segmented_control(
                            "Sapaan & gelar Mandarin",
                            ["localize", "keep"],
                            default="localize",
                            format_func=lambda k: {
                                "localize": "Lokalisasi (Guru, Tuan Muda)",
                                "keep": "Pinyin (Shixiong, Gongzi)",
                            }[k],
                            disabled=job_running_now,
                        )
                        honorific = picked_hon or "localize"
                    else:
                        st.caption("Bahasa sumber Inggris — aturan honorifik Jepang/Mandarin tidak diperlukan.")
                with r1_c2:
                    formats = st.pills(
                        "Format output",
                        ["pdf", "epub"],
                        selection_mode="multi",
                        default=["pdf", "epub"],
                        format_func=lambda f: f.upper(),
                        disabled=job_running_now,
                    ) or []

                ch_options = list(range(len(book.chapters)))
                picked_chapters = st.multiselect(
                    "Pilihan bab (kosongkan untuk menerjemahkan semua bab)",
                    ch_options,
                    default=[],
                    format_func=lambda i: f"{i + 1}. {book.chapters[i].display_title}",
                    disabled=job_running_now,
                )

                picked_ps = st.segmented_control(
                    "Ukuran halaman PDF",
                    ["a5", "a4", "b6", "letter"],
                    default="a5",
                    format_func=lambda s: {"a5": "A5 · HP", "a4": "A4", "b6": "B6", "letter": "Letter"}[s],
                    disabled=job_running_now,
                )
                page_size = picked_ps or "a5"

                style = st.text_area(
                    "Catatan gaya (opsional)",
                    placeholder='Contoh: Gaya light novel Indonesia yang luwes dan ringan. Dialog antarteman pakai "aku-kamu", ke orang asing/atasan pakai "saya-Anda".',
                    disabled=job_running_now,
                )

                r2_c1, r2_c2 = st.columns(2, vertical_alignment="bottom")
                with r2_c1:
                    watermark = st.text_input(
                        "Kredit header & footer",
                        value=DEFAULT_WATERMARK,
                        help="Ditampilkan pada halaman judul dan footer buku. Kosongkan bila ingin polos.",
                        disabled=job_running_now,
                    )
                with r2_c2:
                    with st.container(horizontal=True):
                        bilingual = st.toggle("Bilingual", disabled=job_running_now)
                        fresh = st.toggle("Terjemahkan ulang", disabled=job_running_now)

                tr_ratio = book.translated_ratio()
                is_partial = 0.0 < tr_ratio < 1.0 and not job_running_now
                if is_partial:
                    st.info(
                        f"Progres terjemahan tersimpan (**{int(round(tr_ratio * 100))}%** selesai). "
                        "Klik **Lanjutkan terjemahan** untuk meneruskan dari potongan terakhir tanpa mengulang.",
                        icon=":material/play_circle:",
                    )

                live_chunk_tokens = int(ss.get("cfg_chunk_tokens", chunk_tokens))
                live_rpm = int(ss.get("cfg_rpm", rpm))
                sel_texts = (
                    [
                        b.text
                        for ci in picked_chapters
                        for b in book.chapters[ci].blocks
                        if b.kind in ("p", "h") and b.text.strip()
                    ]
                    if picked_chapters
                    else texts
                )
                sel_chunks = len(make_chunks(sel_texts, live_chunk_tokens)) if sel_texts else 0
                sel_in_tokens = sum(estimate_tokens(t) for t in sel_texts)
                out_mult = 1.8 if source_lang == "zh" else (1.6 if source_lang == "ja" else 1.3)
                out_tokens = int(sel_in_tokens * out_mult)
                cta_left, cta_right = st.columns([2.2, 1.2], vertical_alignment="center")
                with cta_left:
                    gl_note = f" · `{len(ss.glossary)} istilah glosarium`" if ss.glossary else ""
                    st.caption(
                        f"`±{sel_chunks} request` · `±{sel_in_tokens:,} token in` (`±{out_tokens:,} out`) · `{live_rpm} req/mnt`{gl_note}"
                    )
                with cta_right:
                    if job_running_now:
                        cta_label = "Sedang menerjemahkan…"
                        cta_icon = ":material/autorenew:"
                    elif is_partial and not fresh:
                        cta_label = "Lanjutkan terjemahan"
                        cta_icon = ":material/play_arrow:"
                    else:
                        cta_label = "Mulai terjemahkan"
                        cta_icon = ":material/auto_awesome:"
                    start_clicked = st.button(
                        cta_label,
                        type="primary",
                        icon=cta_icon,
                        width="stretch",
                        disabled=not ss.get("cfg_model") or not formats or job_running_now,
                        key="start_btn",
                    )

            # ---------------------------------------------------------- Tab 3: Pratinjau, Edit, Salin & Unduh TXT
            with tab_prev:
                titles = [f"{i + 1}. {c.display_title}" for i, c in enumerate(book.chapters)]
                if titles:
                    tb_c1, tb_c2, tb_c3, tb_c4 = st.columns([2.3, 1.1, 1.1, 1.2], vertical_alignment="bottom")
                    with tb_c1:
                        idx = st.selectbox("Pilih bab", range(len(titles)), format_func=lambda i: titles[i])
                    with tb_c2:
                        edit_mode = st.toggle(
                            "Edit hasil",
                            value=False,
                            key="toggle_edit_result",
                            disabled=job_running_now,
                        )
                    ch = book.chapters[idx]
                    ch_text_blocks = [b for b in ch.blocks if b.kind in ("p", "h") and (b.translated or b.text).strip()]
                    ch_plain_text = "\n\n".join((b.translated or b.text).strip() for b in ch_text_blocks)
                    full_txt_str = build_txt_content(book, bilingual=False)
                    txt_fname = f"{make_output_stem(book, source_name=source_stem, watermark=watermark)}.txt"

                    with tb_c3:
                        with st.popover("Salin hasil", icon=":material/content_copy:", width="stretch"):
                            st.caption("Klik ikon salin di pojok kanan atas kotak teks:")
                            copy_scope = st.segmented_control(
                                "Cakupan salin",
                                ["chapter", "all"],
                                default="chapter",
                                format_func=lambda s: "Bab ini" if s == "chapter" else "Seluruh novel",
                                label_visibility="collapsed",
                            )
                            st.code(
                                ch_plain_text if copy_scope != "all" else full_txt_str[:120000],
                                language=None,
                            )
                    with tb_c4:
                        st.download_button(
                            "Unduh .txt",
                            full_txt_str.encode("utf-8"),
                            file_name=txt_fname,
                            mime="text/plain; charset=utf-8",
                            icon=":material/description:",
                            width="stretch",
                            key="dl_txt_preview",
                        )

                    if edit_mode and not job_running_now:
                        with st.form(f"edit_chapter_form_{idx}"):
                            st.caption("Sunting judul atau isi terjemahan bab ini. Pisahkan antarparagraf dengan satu baris kosong.")
                            ed_book_title = st.text_input(
                                "Judul novel (terjemahan)",
                                value=book.translated_title or book.title,
                            )
                            ed_ch_title = st.text_input(
                                "Judul bab (terjemahan)",
                                value=ch.display_title,
                            )
                            ed_body = st.text_area(
                                "Isi terjemahan bab",
                                value=ch_plain_text,
                                height=340,
                            )
                            save_edit = st.form_submit_button(
                                "Simpan hasil edit",
                                type="primary",
                                icon=":material/save:",
                            )
                        if save_edit:
                            if ed_book_title.strip():
                                book.translated_title = ed_book_title.strip()
                            if ed_ch_title.strip():
                                ch.translated_title = ed_ch_title.strip()
                            new_paras = [p.strip() for p in re.split(r"\n\s*\n", ed_body.strip()) if p.strip()]
                            if ch_text_blocks and new_paras:
                                if len(new_paras) == len(ch_text_blocks):
                                    for blk, np in zip(ch_text_blocks, new_paras):
                                        blk.translated = np
                                elif len(new_paras) < len(ch_text_blocks):
                                    for k, blk in enumerate(ch_text_blocks):
                                        blk.translated = new_paras[k] if k < len(new_paras) else " "
                                    ch.blocks = [
                                        b
                                        for b in ch.blocks
                                        if not (b in ch_text_blocks and (b.translated or "") == " ")
                                    ]
                                else:
                                    for blk, np in zip(ch_text_blocks, new_paras[: len(ch_text_blocks)]):
                                        blk.translated = np
                                    for extra_p in new_paras[len(ch_text_blocks) :]:
                                        ch.blocks.append(Block("p", text=extra_p, translated=extra_p))

                            cur_ps = ss.get("last_page_size", page_size)
                            cur_bi = ss.get("last_bilingual", bilingual)
                            cur_wm = ss.get("last_watermark", watermark)
                            _, det_vol = extract_novel_title_and_volume(book, source_name=source_stem)
                            book.volume = det_vol
                            for fmt_k in list((ss.get("outputs") or {}).keys()):
                                fname_k = build_output_filename(book, fmt_k, source_name=source_stem, watermark=cur_wm)
                                out_k = OUTPUT_DIR / fname_k
                                build_output(book, out_k, fmt_k, bilingual=cur_bi, page_size=cur_ps, watermark=cur_wm)
                                ss.outputs[fmt_k] = out_k

                            if book.is_complete() or ss.get("saved_library_id"):
                                rec = cache.save_translated_novel(
                                    book,
                                    library_dir=LIBRARY_DIR,
                                    source_name=source_stem,
                                    page_size=cur_ps,
                                    bilingual=cur_bi,
                                    watermark=cur_wm,
                                    novel_id=ss.get("saved_library_id"),
                                    prebuilt_pdf=(ss.get("outputs") or {}).get("pdf"),
                                )
                                ss.saved_library_id = rec["id"]
                            st.success(
                                "Hasil edit tersimpan dan otomatis diperbarui pada file unduhan & koleksi Novel.",
                                icon=":material/check_circle:",
                            )
                    else:
                        h_left, h_right = st.columns(2)
                        h_left.caption(":gray-badge[Naskah asli]")
                        h_right.caption(":blue-badge[Terjemahan Indonesia]")
                        shown = 0
                        for b in ch.blocks:
                            if b.kind == "img":
                                if b.src in book.images:
                                    st.image(book.images[b.src], alt=f"Ilustrasi pada {ch.display_title}", width=260)
                                continue
                            col_a, col_b = st.columns(2)
                            src_cls = "shiori-pv-jp" if source_lang in ("ja", "zh") else ""
                            orig_esc = escape(b.text)
                            tr_esc = escape(b.translated) if b.translated else ""
                            if b.kind == "h":
                                col_a.markdown(f"**{b.text}**")
                                col_b.markdown(f"**{b.translated}**" if b.translated else "_(belum diterjemahkan)_")
                            else:
                                col_a.html(
                                    f'<div class="shiori-wrap {src_cls}" data-mode="{mode}">{orig_esc}</div>'
                                )
                                if tr_esc:
                                    col_b.html(
                                        f'<div class="shiori-wrap shiori-pv-id" data-mode="{mode}">{tr_esc}</div>'
                                    )
                                else:
                                    col_b.caption("_(belum diterjemahkan)_")
                            shown += 1
                            if shown >= 40:
                                st.caption("Menampilkan 40 paragraf pertama pada bab ini.")
                                break

        # ============================================================== PROSES TERJEMAHAN LATAR BELAKANG
        if start_clicked and not job_running_now:
            ss.outputs = {}
            ss.just_finished = False
            ss.last_page_size = page_size
            ss.last_bilingual = bilingual
            ss.last_watermark = watermark
            run_rpm = int(ss.get("cfg_rpm", rpm))
            run_conc = int(ss.get("cfg_concurrency", concurrency))
            run_chunk = int(ss.get("cfg_chunk_tokens", chunk_tokens))
            run_temp = float(ss.get("cfg_temperature", temperature))
            opts = TranslateOptions(
                source_lang=source_lang,
                honorific=honorific,
                style_notes=style,
                chunk_tokens=run_chunk,
                temperature=run_temp,
                concurrency=run_conc,
                use_cache=not fresh,
                series_key=ss.get("series_key", ""),
                chapter_indices=set(picked_chapters) if picked_chapters else None,
            )
            new_job = BackgroundTranslationJob(
                book=book,
                book_key=ss.get("book_key", ""),
                source_path=Path(ss.source_path),
                source_stem=source_stem,
                series_key=ss.get("series_key", ""),
                series_name=ss.get("series_name", ""),
                glossary=list(ss.glossary or []),
                opts=opts,
                translator=make_translator(),
                formats=list(formats),
                page_size=page_size,
                bilingual=bilingual,
                watermark=watermark,
                rpm=run_rpm,
                cache=cache,
                output_dir=OUTPUT_DIR,
                library_dir=LIBRARY_DIR,
            )
            job_mgr.start_new(new_job)
            st.rerun()

        if active_bg_job is not None and (
            active_bg_job.is_active or ss.get("_tr_watching_job") == active_bg_job.job_id
        ):
            _render_translator_bg_progress()
        elif active_bg_job is not None and active_bg_job.book_key == ss.get("book_key"):
            snap_term = active_bg_job.snapshot()
            ss.logs = snap_term["logs"]
            if snap_term["status"] == "paused":
                st.warning(
                    "Dijeda — seluruh bagian yang sudah selesai tersimpan di cache. Klik **Lanjutkan terjemahan** kapan saja.",
                    title="Terjemahan dijeda",
                    icon=":material/pause_circle:",
                )
            elif snap_term["status"] == "error":
                st.error(
                    snap_term["error_msg"],
                    title=snap_term["error_title"] or "Terjadi kesalahan koneksi AI",
                    icon=":material/error:",
                )

        # ============================================================== KARTU UNDUHAN (DONE)
        existing_outputs = (
            {fmt: Path(p) for fmt, p in (ss.get("outputs") or {}).items() if Path(p).exists()}
            if not job_running_now
            else {}
        )
        if existing_outputs:
            with st.container(border=True, key="done_card"):
                st_info = ss.get("last_stats") or {}
                stats_line = (
                    f"{st_info.get('chunks', '-')} bagian · {st_info.get('requests', 0)} request AI · "
                    f"{st_info.get('cached', 0)} dari memori seri · {st_info.get('elapsed', '-')}"
                    if st_info
                    else "File siap diunduh"
                )
                petals_html = ""
                if ss.get("just_finished"):
                    ss.just_finished = False
                    specs = [
                        (6, -24, 210, 0.05), (14, 30, -190, 0.20), (23, -18, 260, 0.35),
                        (32, 36, -240, 0.12), (42, -30, 195, 0.45), (51, 22, 280, 0.25),
                        (60, -26, -210, 0.55), (69, 32, 230, 0.15), (78, -20, -260, 0.40),
                        (86, 26, 200, 0.30), (93, -28, -180, 0.50),
                    ]
                    petals_html = "".join(
                        f'<span class="shiori-petal" style="left:{lf}%;--dx:{dx}px;--rot:{rt}deg;animation-delay:{dl}s"></span>'
                        for lf, dx, rt, dl in specs
                    )

                banner_title = (
                    "Selesai! Novelmu siap dibaca & tersimpan di halaman Novel"
                    if st_info.get("saved_to_library")
                    else "Selesai! Bab terpilih siap diunduh"
                )
                st.html(
                    f'<div class="shiori-wrap" data-mode="{mode}">'
                    '<div class="shiori-done-banner">'
                    f"{petals_html}"
                    f'<h3 class="shiori-done-title">{escape(banner_title)}</h3>'
                    f'<p class="shiori-done-sub">{escape(stats_line)}</p>'
                    "</div></div>"
                )

                dl_cols = st.columns(len(existing_outputs) + 1)
                for col, (fmt, fpath) in zip(dl_cols, existing_outputs.items()):
                    size_mb = fpath.stat().st_size / (1024 * 1024)
                    meta_extra = (
                        f"{st_info.get('page_size', 'A5')} · ramah HP & Daftar Isi aktif"
                        if fmt == "pdf"
                        else "E-book dengan ilustrasi"
                    )
                    with col:
                        with st.container(border=True):
                            st.html(
                                f'<div class="shiori-wrap" data-mode="{mode}">'
                                '<div class="shiori-fcard">'
                                f'<span class="shiori-fic {escape(fmt)}">{escape(fmt.upper())}</span>'
                                f'<div><div class="shiori-fname">{escape(fpath.name)}</div>'
                                f'<div class="shiori-fmeta">{size_mb:.2f} MB · {escape(meta_extra)}</div></div>'
                                "</div></div>"
                            )
                            st.download_button(
                                f"Unduh {fmt.upper()}",
                                fpath.read_bytes(),
                                file_name=fpath.name,
                                mime="application/epub+zip" if fmt == "epub" else "application/pdf",
                                icon=":material/download:",
                                width="stretch",
                                key=f"dl_{fmt}",
                            )

                txt_bytes = build_txt_content(book, bilingual=ss.get("last_bilingual", False)).encode("utf-8")
                txt_out_name = f"{make_output_stem(book, source_name=source_stem, watermark=ss.get('last_watermark', DEFAULT_WATERMARK))}.txt"
                with dl_cols[-1]:
                    with st.container(border=True):
                        st.html(
                            f'<div class="shiori-wrap" data-mode="{mode}">'
                            '<div class="shiori-fcard">'
                            '<span class="shiori-fic txt">TXT</span>'
                            f'<div><div class="shiori-fname">{escape(txt_out_name)}</div>'
                            f'<div class="shiori-fmeta">{len(txt_bytes) / 1024:.1f} KB · Teks polos UTF-8</div></div>'
                            "</div></div>"
                        )
                        st.download_button(
                            "Unduh TXT",
                            txt_bytes,
                            file_name=txt_out_name,
                            mime="text/plain; charset=utf-8",
                            icon=":material/description:",
                            width="stretch",
                            key="dl_txt",
                        )

                if st_info.get("saved_to_library"):
                    st.button(
                        "Buka halaman Novel",
                        icon=":material/library_books:",
                        on_click=_go_page,
                        args=("novel",),
                        kwargs={"lib_page": 1},
                    )

        if ss.get("logs") and not job_running_now:
            with st.expander("Log lengkap", icon=":material/terminal:"):
                st.code("\n".join(ss.logs), language=None)
