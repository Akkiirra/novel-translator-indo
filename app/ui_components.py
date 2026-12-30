"""Komponen UI kustom (Streamlit Custom Components v2) untuk Akkira Novel TL."""
from __future__ import annotations

import base64
from functools import partial
from pathlib import Path
from typing import Callable

import streamlit as st
from streamlit import runtime

_SPLIT_HTML = """
<div class="split-root" id="root">
  <div class="split-bar" id="split-bar" role="group" aria-label="Unduh novel">
    <button type="button" id="main-btn" class="btn-main" aria-label="Download novel dalam format PDF">
      <span class="spinner" id="spin" aria-hidden="true"></span>
      <svg class="ic-dl" id="ic-dl" viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <path d="M10 3.5v8.5m0 0 3.25-3.25M10 12 6.75 8.75M4 14.5v1a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1v-1"
              stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/>
      </svg>
      <span id="main-lbl">Download</span>
    </button>
    <button type="button" id="chev-btn" class="btn-chev"
            aria-label="Pilih format unduhan"
            aria-haspopup="menu" aria-expanded="false">
      <svg class="ic-chev" viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <path d="M5.75 7.75 10 12l4.25-4.25" stroke="currentColor" stroke-width="1.85"
              stroke-linecap="round" stroke-linejoin="round"/>
      </svg>
    </button>
  </div>
</div>
"""

_SPLIT_CSS = """
:host {
  display: block;
  width: 100%;
  height: 40px;
  font-family: var(--st-font, "Plus Jakarta Sans", system-ui, -apple-system, sans-serif);
}
* {
  box-sizing: border-box;
}
.split-root {
  width: 100%;
  height: 40px;
  position: relative;
}
.split-bar {
  display: flex;
  width: 100%;
  height: 40px;
  align-items: stretch;
  border-radius: 10px;
  overflow: hidden;
  box-shadow: 0 2px 8px -3px rgba(30, 34, 65, 0.25);
}
.btn-main,
.btn-chev {
  appearance: none;
  border: none;
  background: var(--st-primary-color, #3E4F8A);
  color: #FFFFFF;
  font-family: inherit;
  font-size: 13.5px;
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 40px;
  transition: filter 0.16s ease, opacity 0.16s ease, background-color 0.16s ease;
}
.btn-main {
  flex: 1 1 auto;
  gap: 8px;
  padding: 0 14px;
  border-right: 1px solid rgba(255, 255, 255, 0.22);
}
.btn-chev {
  flex: 0 0 40px;
  width: 40px;
  padding: 0;
}
.btn-main:hover:not(:disabled),
.btn-chev:hover:not(:disabled) {
  filter: brightness(1.08);
}
.btn-main:active:not(:disabled),
.btn-chev:active:not(:disabled) {
  filter: brightness(0.95);
}
.btn-main:focus-visible,
.btn-chev:focus-visible {
  outline: 2px solid var(--st-primary-color, #3E4F8A);
  outline-offset: 2px;
  z-index: 2;
}
.btn-main:disabled,
.btn-chev:disabled {
  opacity: 0.68;
  cursor: not-allowed;
}
.ic-dl {
  width: 17px;
  height: 17px;
  flex: none;
}
.ic-chev {
  width: 17px;
  height: 17px;
  transition: transform 0.18s cubic-bezier(0.22, 1, 0.36, 1);
}
.split-root.is-open .ic-chev {
  transform: rotate(180deg);
}
.spinner {
  display: none;
  width: 15px;
  height: 15px;
  border-radius: 50%;
  border: 2px solid rgba(255, 255, 255, 0.35);
  border-top-color: #FFFFFF;
  animation: split-spin 0.75s linear infinite;
  flex: none;
}
.split-root.is-loading .spinner {
  display: inline-block;
}
.split-root.is-loading .ic-dl {
  display: none;
}
@keyframes split-spin {
  to { transform: rotate(360deg); }
}
"""

_SPLIT_JS = """
const INSTANCES = new WeakMap();
let NEXT_MENU_ID = 1;

function ensureGlobalPopoutStyle() {
  if (document.getElementById("akkira-split-popout-style")) return;
  const st = document.createElement("style");
  st.id = "akkira-split-popout-style";
  st.textContent = `
    @keyframes akkira-pop-in {
      from { opacity: 0; transform: translateY(-4px) scale(0.97); }
      to   { opacity: 1; transform: translateY(0) scale(1); }
    }
    .akkira-dl-popout {
      position: fixed;
      z-index: 999999;
      padding: 5px;
      border-radius: 11px;
      background: var(--ak-bg, #1C1E24);
      border: 1px solid var(--ak-bdr, rgba(160, 160, 175, 0.26));
      box-shadow: 0 14px 34px -8px rgba(10, 12, 22, 0.48), 0 4px 12px -2px rgba(10, 12, 22, 0.26);
      display: flex;
      flex-direction: column;
      gap: 2px;
      font-family: var(--ak-font, "Plus Jakarta Sans", system-ui, -apple-system, sans-serif);
      animation: akkira-pop-in 0.14s cubic-bezier(0.22, 1, 0.36, 1) both;
      backdrop-filter: blur(10px);
    }
    .akkira-dl-popout[hidden] {
      display: none !important;
    }
    .akkira-dl-item {
      appearance: none;
      border: none;
      background: transparent;
      color: var(--ak-fg, #ECE6DB);
      font-family: inherit;
      font-size: 13.5px;
      font-weight: 600;
      padding: 8px 12px;
      border-radius: 7px;
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: space-between;
      text-align: left;
      width: 100%;
      transition: background-color 0.13s ease, color 0.13s ease;
    }
    .akkira-dl-item:hover {
      background: rgba(91, 109, 179, 0.18);
    }
    .akkira-dl-item:focus-visible {
      outline: 2px solid var(--ak-pri, #5B6DB3);
      outline-offset: -2px;
    }
    .akkira-dl-item[aria-checked="true"] {
      color: var(--ak-pri, #7C8FD9);
      background: rgba(91, 109, 179, 0.13);
    }
    .akkira-dl-check {
      font-size: 13px;
      opacity: 0;
      margin-left: 10px;
    }
    .akkira-dl-item[aria-checked="true"] .akkira-dl-check {
      opacity: 1;
    }
  `;
  document.head.appendChild(st);
}

export default function (component) {
  const { data, parentElement, setStateValue, setTriggerValue } = component;
  const root = parentElement.querySelector("#root");
  const splitBar = parentElement.querySelector("#split-bar");
  const mainBtn = parentElement.querySelector("#main-btn");
  const mainLbl = parentElement.querySelector("#main-lbl");
  const chevBtn = parentElement.querySelector("#chev-btn");
  if (!root || !splitBar || !mainBtn || !chevBtn) return;

  ensureGlobalPopoutStyle();

  let inst = INSTANCES.get(parentElement);
  if (!inst) {
    const menuId = `akkira-dl-menu-${NEXT_MENU_ID++}`;
    const portal = document.createElement("div");
    portal.id = menuId;
    portal.className = "akkira-dl-popout";
    portal.setAttribute("role", "menu");
    portal.setAttribute("aria-label", "Pilihan format unduhan");
    portal.hidden = true;
    portal.innerHTML = `
      <button type="button" class="akkira-dl-item" data-fmt="pdf" role="menuitemradio" aria-checked="true">
        <span>PDF</span>
        <span class="akkira-dl-check" aria-hidden="true">✓</span>
      </button>
      <button type="button" class="akkira-dl-item" data-fmt="epub" role="menuitemradio" aria-checked="false">
        <span>EPUB</span>
        <span class="akkira-dl-check" aria-hidden="true">✓</span>
      </button>
    `;
    document.body.appendChild(portal);
    chevBtn.setAttribute("aria-controls", menuId);

    inst = {
      open: false,
      busy: false,
      activeFmt: "pdf",
      lastHandledReqId: "",
      portal,
      items: Array.from(portal.querySelectorAll(".akkira-dl-item")),
      docCleanup: null,
    };
    INSTANCES.set(parentElement, inst);
  }

  const { portal, items } = inst;
  const novelTitle = (data && data.title) ? String(data.title) : "Novel";
  const volume = (data && data.volume) ? String(data.volume) : "1";
  const incomingFmt = ((data && data.active_format) ? String(data.active_format) : "pdf").toLowerCase();
  if (!inst.busy && (incomingFmt === "pdf" || incomingFmt === "epub")) {
    inst.activeFmt = incomingFmt;
  }

  function syncPortalThemeAndPosition() {
    if (!inst.open) return;
    const cs = getComputedStyle(root);
    const bg = cs.getPropertyValue("--st-secondary-background-color").trim() || "#1C1E24";
    const fg = cs.getPropertyValue("--st-text-color").trim() || "#ECE6DB";
    const pri = cs.getPropertyValue("--st-primary-color").trim() || "#5B6DB3";
    const bdr = cs.getPropertyValue("--st-border-color").trim() || "rgba(160, 160, 175, 0.26)";
    const fnt = cs.getPropertyValue("--st-font").trim() || '"Plus Jakarta Sans", system-ui, sans-serif';
    portal.style.setProperty("--ak-bg", bg);
    portal.style.setProperty("--ak-fg", fg);
    portal.style.setProperty("--ak-pri", pri);
    portal.style.setProperty("--ak-bdr", bdr);
    portal.style.setProperty("--ak-font", fnt);

    const r = splitBar.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) {
      closeMenu(false);
      return;
    }
    const popW = Math.max(148, Math.min(r.width, 210));
    portal.style.width = `${Math.round(popW)}px`;

    let left = r.right - popW;
    if (left < 8) left = 8;
    if (left + popW > window.innerWidth - 8) left = window.innerWidth - popW - 8;
    portal.style.left = `${Math.round(left)}px`;

    const menuH = portal.offsetHeight || 86;
    const spaceBelow = window.innerHeight - r.bottom;
    if (spaceBelow < menuH + 12 && r.top > menuH + 12) {
      portal.style.top = `${Math.round(r.top - menuH - 6)}px`;
    } else {
      portal.style.top = `${Math.round(r.bottom + 6)}px`;
    }
  }

  function syncUi() {
    const fmtUpper = inst.activeFmt.toUpperCase();
    splitBar.setAttribute("aria-label", `Unduh ${novelTitle} Volume ${volume}`);
    mainBtn.setAttribute(
      "aria-label",
      `Download ${novelTitle} Volume ${volume} (format aktif ${fmtUpper})`
    );
    mainBtn.setAttribute("title", `Format aktif: ${fmtUpper}`);
    mainBtn.setAttribute("aria-busy", inst.busy ? "true" : "false");
    chevBtn.setAttribute(
      "aria-label",
      `Pilih format unduhan untuk ${novelTitle} Volume ${volume}`
    );
    chevBtn.setAttribute("aria-expanded", inst.open ? "true" : "false");

    root.classList.toggle("is-open", inst.open);
    root.classList.toggle("is-loading", inst.busy);
    portal.hidden = !inst.open;
    mainBtn.disabled = inst.busy;
    chevBtn.disabled = inst.busy;
    mainLbl.textContent = inst.busy ? "Menyiapkan…" : "Download";

    items.forEach((btn) => {
      const f = btn.getAttribute("data-fmt");
      btn.setAttribute("aria-checked", f === inst.activeFmt ? "true" : "false");
    });

    if (inst.open) {
      syncPortalThemeAndPosition();
    }
  }

  function closeMenu(returnFocus) {
    if (!inst.open) return;
    inst.open = false;
    syncUi();
    if (returnFocus) {
      chevBtn.focus();
    }
  }

  function requestDownload(fmt) {
    if (inst.busy) return;
    const cleanFmt = fmt === "epub" ? "epub" : "pdf";
    inst.open = false;
    inst.busy = true;
    if (inst.activeFmt !== cleanFmt) {
      inst.activeFmt = cleanFmt;
    }
    setStateValue("active_format", cleanFmt);
    syncUi();
    const reqId = `${cleanFmt}_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    setTriggerValue("request_dl", { fmt: cleanFmt, req_id: reqId });
  }

  const ready = data && data.ready;
  if (ready && ready.req_id && ready.req_id !== inst.lastHandledReqId) {
    inst.lastHandledReqId = ready.req_id;
    inst.busy = false;
    if (ready.fmt === "pdf" || ready.fmt === "epub") {
      inst.activeFmt = ready.fmt;
    }
    syncUi();
    if (ready.url && !ready.error) {
      const resolvedUrl = ready.url.startsWith("data:")
        ? ready.url
        : new URL(ready.url, window.location.href).href;
      const a = document.createElement("a");
      a.href = resolvedUrl;
      a.download = ready.filename || `Novel-Vol-${volume}.${inst.activeFmt}`;
      a.rel = "noopener";
      a.style.display = "none";
      document.body.appendChild(a);
      a.click();
      setTimeout(() => a.remove(), 250);
    }
  } else {
    syncUi();
  }

  mainBtn.onclick = () => {
    requestDownload(inst.activeFmt);
  };

  chevBtn.onclick = (e) => {
    e.stopPropagation();
    if (inst.busy) return;
    inst.open = !inst.open;
    syncUi();
    if (inst.open) {
      const currentItem = items.find((b) => b.getAttribute("data-fmt") === inst.activeFmt) || items[0];
      currentItem.focus();
    }
  };

  chevBtn.onkeydown = (e) => {
    if (inst.busy) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      inst.open = true;
      syncUi();
      const target = e.key === "ArrowUp" ? items[items.length - 1] : items[0];
      target.focus();
    } else if (e.key === "Escape" && inst.open) {
      e.preventDefault();
      closeMenu(true);
    }
  };

  items.forEach((btn, idx) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      const fmt = btn.getAttribute("data-fmt") || "pdf";
      requestDownload(fmt);
    };
    btn.onkeydown = (e) => {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        items[(idx + 1) % items.length].focus();
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        items[(idx - 1 + items.length) % items.length].focus();
      } else if (e.key === "Home") {
        e.preventDefault();
        items[0].focus();
      } else if (e.key === "End") {
        e.preventDefault();
        items[items.length - 1].focus();
      } else if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        closeMenu(true);
      }
    };
  });

  if (!inst.docCleanup) {
    const onDocPointerDown = (e) => {
      if (!inst.open) return;
      const path = typeof e.composedPath === "function" ? e.composedPath() : [];
      if (!path.includes(root) && !portal.contains(e.target)) {
        closeMenu(false);
      }
    };
    const onDocKeyDown = (e) => {
      if (inst.open && e.key === "Escape") {
        e.preventDefault();
        closeMenu(true);
      }
    };
    const onViewportChange = () => {
      if (inst.open) {
        syncPortalThemeAndPosition();
      }
    };
    document.addEventListener("pointerdown", onDocPointerDown, true);
    document.addEventListener("keydown", onDocKeyDown, true);
    window.addEventListener("resize", onViewportChange, true);
    window.addEventListener("scroll", onViewportChange, true);
    inst.docCleanup = () => {
      document.removeEventListener("pointerdown", onDocPointerDown, true);
      document.removeEventListener("keydown", onDocKeyDown, true);
      window.removeEventListener("resize", onViewportChange, true);
      window.removeEventListener("scroll", onViewportChange, true);
    };
  }

  return () => {
    if (inst.docCleanup) {
      inst.docCleanup();
      inst.docCleanup = null;
    }
    if (inst.portal && inst.portal.parentNode) {
      inst.portal.remove();
    }
    INSTANCES.delete(parentElement);
  };
}
"""

_SPLIT_COMPONENT_VER = "v2_popout"
if getattr(st, "_akkira_split_dl_ver", None) != _SPLIT_COMPONENT_VER:
    st._akkira_split_dl_renderer = st.components.v2.component(  # type: ignore[attr-defined]
        "akkira_split_download_popout",
        html=_SPLIT_HTML,
        css=_SPLIT_CSS,
        js=_SPLIT_JS,
        isolate_styles=True,
    )
    st._akkira_split_dl_ver = _SPLIT_COMPONENT_VER  # type: ignore[attr-defined]

_SPLIT_DL_RENDERER = st._akkira_split_dl_renderer  # type: ignore[attr-defined]


def _build_download_url(out_path: Path, fmt: str, coordinates: str) -> str:
    mime = "application/epub+zip" if fmt == "epub" else "application/pdf"
    if runtime.exists():
        return runtime.get_instance().media_file_mgr.add(
            str(out_path),
            mime,
            coordinates,
            file_name=out_path.name,
            is_for_static_download=True,
        )
    raw = out_path.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _process_dl_request(
    *,
    comp_key: str,
    novel_id: str,
    export_fn: Callable[[str, str], Path],
    req: dict | None = None,
) -> bool:
    if req is None:
        comp_state = st.session_state.get(comp_key)
        if isinstance(comp_state, dict):
            req = comp_state.get("request_dl")
        elif comp_state is not None:
            req = getattr(comp_state, "request_dl", None)
    if not isinstance(req, dict):
        return False
    req_id = str(req.get("req_id") or "").strip()
    if not req_id or st.session_state.get(f"_handled_{comp_key}") == req_id:
        return False

    st.session_state[f"_handled_{comp_key}"] = req_id
    fmt = "epub" if str(req.get("fmt") or "").lower() == "epub" else "pdf"
    try:
        out_path = export_fn(novel_id, fmt)
        if not out_path.exists() or out_path.stat().st_size <= 0:
            raise RuntimeError(f"File {fmt.upper()} kosong atau gagal dibuat.")
        dl_url = _build_download_url(out_path, fmt, coordinates=f"akkira_lib.{novel_id}.{fmt}")
        st.session_state[f"_ready_{comp_key}"] = {
            "req_id": req_id,
            "fmt": fmt,
            "url": dl_url,
            "filename": out_path.name,
            "error": "",
        }
    except Exception as e:  # noqa: BLE001
        st.session_state[f"_ready_{comp_key}"] = {
            "req_id": req_id,
            "fmt": fmt,
            "url": "",
            "filename": "",
            "error": f"Gagal mengunduh file {fmt.upper()}: {e}",
        }
    return True


def split_download_button(
    *,
    novel_id: str,
    title: str,
    volume: str,
    export_fn: Callable[[str, str], Path],
) -> str:
    """Render split button Download + floating pop-out dropdown (PDF / EPUB) tanpa menggeser card lain."""
    comp_key = f"split_dl_{novel_id}"
    comp_state = st.session_state.get(comp_key)
    active_fmt = "pdf"
    if isinstance(comp_state, dict):
        cand = str(comp_state.get("active_format") or "pdf").lower()
        if cand in ("pdf", "epub"):
            active_fmt = cand
    elif comp_state is not None:
        cand = str(getattr(comp_state, "active_format", None) or "pdf").lower()
        if cand in ("pdf", "epub"):
            active_fmt = cand

    on_dl_cb = partial(
        _process_dl_request,
        comp_key=comp_key,
        novel_id=novel_id,
        export_fn=export_fn,
    )
    ready_payload = st.session_state.get(f"_ready_{comp_key}")

    result = _SPLIT_DL_RENDERER(
        key=comp_key,
        data={
            "title": title,
            "volume": volume,
            "active_format": active_fmt,
            "ready": ready_payload,
        },
        default={"active_format": "pdf"},
        on_active_format_change=lambda: None,
        on_request_dl_change=on_dl_cb,
    )

    trig = getattr(result, "request_dl", None)
    if isinstance(trig, dict) and _process_dl_request(
        comp_key=comp_key,
        novel_id=novel_id,
        export_fn=export_fn,
        req=trig,
    ):
        st.rerun()

    latest_ready = st.session_state.get(f"_ready_{comp_key}") or {}
    return str(latest_ready.get("error") or "")
