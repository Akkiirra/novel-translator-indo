from __future__ import annotations

from datetime import datetime
import re
import unicodedata
from html import escape

from app.core.document import Block, Book, Chapter

DEFAULT_WATERMARK = "Akkira Novel TL"

INDONESIAN_MONTHS = (
    "Januari",
    "Februari",
    "Maret",
    "April",
    "Mei",
    "Juni",
    "Juli",
    "Agustus",
    "September",
    "Oktober",
    "November",
    "Desember",
)

_META_NOISE_RE = re.compile(
    r"\s*(?:"
    r"【[^】]*】"
    r"|\[[^\]]*(?:bonus|edisi|digital|e-?book|elektronik|khusus|spesial|terbatas|z-?lib|1lib|ilustrasi|illustration)[^\]]*\]"
    r"|\([^\)]*(?:bonus|edisi|digital|e-?book|elektronik|khusus|spesial|terbatas|z-?lib|1lib)[^\)]*\)"
    r")\s*",
    re.IGNORECASE,
)
_CJK_RE = re.compile(r"[\u3000-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uff00-\uffef]+")
_CJK_PAREN_RE = re.compile(r"\s*\([\s\u3000-\u30ff\u3400-\u9fff,、・]+\)\s*")
_VOL_WORD_RE = re.compile(
    r"(?:[\s.\-–—:,_(/]+|^)(?:vol(?:ume)?\.?|jilid|buku)\s*#?0*(?P<vol>\d+(?:[.,]\d+)?)\b\.?",
    re.IGNORECASE,
)
_VOL_JA_RE = re.compile(r"(?:第\s*0*(\d+(?:[.,]\d+)?)\s*[巻卷册冊部]|0*(\d+(?:[.,]\d+)?)\s*[巻卷册冊])")
_CN_NUM_MAP = {
    "一": "1", "二": "2", "两": "2", "三": "3", "四": "4", "五": "5",
    "六": "6", "七": "7", "八": "8", "九": "9", "十": "10",
}
_VOL_CN_WORD_RE = re.compile(r"第\s*([一二两三四五六七八九十]{1,3})\s*[巻卷册冊部]")
_VOL_END_RE = re.compile(
    r"^(?P<base>.+?)(?:[\s.\-–—:,_]+|(?<=[\u3000-\u9fff]))#?0*(?P<vol>\d{1,3}(?:[.,]\d+)?)\s*$"
)
_NON_VOL_TAIL_WORDS = {"bagian", "bab", "chapter", "part", "tahun", "year", "hari", "day", "level", "lv"}
_LOWER_PARTICLES = {
    "di", "ke", "dari", "dan", "atau", "yang", "untuk", "pada", "dalam", "dengan", "tanpa",
    "of", "the", "in", "on", "to", "and", "a", "an",
}


def truncate_label(text: str, limit: int = 40) -> str:
    t = " ".join(text.split())
    return t if len(t) <= limit else t[: limit - 3].rstrip() + "..."


def text_html(t: str) -> str:
    return "<br/>".join(escape(line) for line in t.split("\n"))


def block_html(b: Block, bilingual: bool, img_prefix: str = "", img_attrs: str = "") -> str:
    if b.kind == "img":
        return f'<div class="img"><img src="{img_prefix}{escape(b.src)}" alt=""{img_attrs}/></div>'
    main = b.translated or b.text
    tag = f"h{min(max(b.level, 1), 6)}" if b.kind == "h" else "p"
    html = f"<{tag}>{text_html(main)}</{tag}>"
    if bilingual and b.translated and b.translated != b.text:
        html += f'<p class="orig">{text_html(b.text)}</p>'
    return html


def chapter_needs_title(ch: Chapter) -> bool:
    if not ch.translate_title:
        return False
    return not any(b.kind == "h" for b in ch.blocks[:3])


def _strip_noise(text: str, author: str = "") -> str:
    s = unicodedata.normalize("NFKC", text or "")
    s = _META_NOISE_RE.sub(" ", s)
    s = _CJK_PAREN_RE.sub(" ", s)
    if author:
        first_auth = unicodedata.normalize("NFKC", author).split(",")[0].strip()
        if first_auth:
            s = re.sub(rf"\s*\([^)]*{re.escape(first_auth)}[^)]*\)\s*", " ", s, flags=re.IGNORECASE)
    return " ".join(s.split()).strip()


def _cn_num_to_str(cn: str) -> str:
    if cn in _CN_NUM_MAP:
        return _CN_NUM_MAP[cn]
    if len(cn) == 2 and cn[0] == "十" and cn[1] in _CN_NUM_MAP:
        return str(10 + int(_CN_NUM_MAP[cn[1]]))
    if len(cn) == 2 and cn[1] == "十" and cn[0] in _CN_NUM_MAP:
        return str(int(_CN_NUM_MAP[cn[0]]) * 10)
    if len(cn) == 3 and cn[1] == "十" and cn[0] in _CN_NUM_MAP and cn[2] in _CN_NUM_MAP:
        return str(int(_CN_NUM_MAP[cn[0]]) * 10 + int(_CN_NUM_MAP[cn[2]]))
    return ""


def _extract_vol_from_raw(raw: str) -> str | None:
    if not raw:
        return None
    m = _VOL_WORD_RE.search(raw)
    if m:
        return (m.group("vol") or "0").replace(",", ".")
    m = _VOL_JA_RE.search(raw)
    if m:
        return (m.group(1) or m.group(2) or "0").replace(",", ".")
    m_cn = _VOL_CN_WORD_RE.search(raw)
    if m_cn:
        conv = _cn_num_to_str(m_cn.group(1))
        if conv:
            return conv
    m = _VOL_END_RE.match(raw)
    if m:
        base_raw = m.group("base").strip(" .,-–—:;_")
        last_word = base_raw.rsplit(None, 1)[-1].lower() if base_raw else ""
        if base_raw and last_word not in _NON_VOL_TAIL_WORDS:
            return m.group("vol").replace(",", ".")
    return None


def _smart_title_case(text: str) -> str:
    words = text.split()
    if len(words) < 2:
        return text[:1].upper() + text[1:] if text and text[:1].islower() else text
    tail_alpha = [w for w in words[1:] if any(c.isalpha() for c in w)]
    if not tail_alpha or not all(w[0].islower() for w in tail_alpha if w[0].isalpha()):
        return text
    out: list[str] = []
    for idx, w in enumerate(words):
        low = w.lower()
        if 0 < idx < len(words) - 1 and low in _LOWER_PARTICLES:
            out.append(low)
        else:
            out.append(w[:1].upper() + w[1:])
    return " ".join(out)


def make_output_stem(
    book: Book,
    source_name: str = "",
    watermark: str = DEFAULT_WATERMARK,
) -> str:
    """Bentuk nama file output bersih: `<Nama Novel> Vol <N> - Akkira TL`."""
    cand = _strip_noise(book.translated_title or "", book.author)
    if _CJK_RE.search(cand):
        cand = " ".join(_CJK_RE.sub(" ", cand).split()).strip()
    if not cand:
        alt = _strip_noise(book.title or source_name, book.author)
        cand = " ".join(_CJK_RE.sub(" ", alt).split()).strip() or "Novel"

    m_word = _VOL_WORD_RE.search(cand)
    if m_word:
        vol = (m_word.group("vol") or "0").replace(",", ".")
        before = cand[: m_word.start()].strip(" .,-–—:;_(")
        after = cand[m_word.end() :].strip(" .,-–—:;_)")
        if before and after:
            core = f"{_smart_title_case(before)} Vol {vol} - {_smart_title_case(after)}"
        elif before:
            core = f"{_smart_title_case(before)} Vol {vol}"
        elif after:
            core = f"Vol {vol} - {_smart_title_case(after)}"
        else:
            core = f"Novel Vol {vol}"
    else:
        m_end = _VOL_END_RE.match(cand)
        base_raw = m_end.group("base").strip(" .,-–—:;_") if m_end else ""
        last_word = base_raw.rsplit(None, 1)[-1].lower() if base_raw else ""
        if m_end and base_raw and any(c.isalpha() for c in base_raw) and last_word not in _NON_VOL_TAIL_WORDS:
            vol = m_end.group("vol").replace(",", ".")
            core = f"{_smart_title_case(base_raw)} Vol {vol}"
        else:
            base_clean = _smart_title_case(cand.strip(" .,-–—:;_"))
            fallback_vol = _extract_vol_from_raw(_strip_noise(book.title, book.author)) or _extract_vol_from_raw(
                _strip_noise(source_name, book.author)
            )
            core = f"{base_clean} Vol {fallback_vol}" if fallback_vol else base_clean

    core = core.replace(":", " -")
    wm = (watermark or "").strip()
    tag = "Akkira TL" if wm.lower() == "akkira novel tl" else wm
    full = f"{core} - {tag}" if tag else core
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", full)
    safe = " ".join(safe.split()).strip(" .")[:120].strip(" .")
    return safe or "Novel - Akkira TL"


def build_output_filename(
    book: Book,
    fmt: str,
    source_name: str = "",
    watermark: str = DEFAULT_WATERMARK,
) -> str:
    ext = fmt.lower().lstrip(".")
    return f"{make_output_stem(book, source_name=source_name, watermark=watermark)}.{ext}"


def extract_series_info(title: str, author: str = "", source_name: str = "") -> tuple[str, str]:
    """Ekstrak `(series_key, series_name)` agar volume berbeda dari novel yang sama berbagi glosarium & memori."""
    raw = (title or source_name or "").strip()
    raw = re.sub(r"^[0-9a-f]{16}_", "", raw)
    s = _strip_noise(raw, author)
    s = re.sub(r"\s*\([^)]*(?:z-?lib|1lib)[^)]*\)\s*", " ", s, flags=re.IGNORECASE).strip()

    m_w = _VOL_WORD_RE.search(s)
    if m_w and m_w.start() > 0:
        s = s[: m_w.start()]
    else:
        m_j = _VOL_JA_RE.search(s) or _VOL_CN_WORD_RE.search(s)
        if m_j and m_j.start() > 0:
            s = s[: m_j.start()]
        else:
            m_e = _VOL_END_RE.match(s)
            if m_e:
                base_raw = m_e.group("base").strip(" .,-–—:;_。、")
                last_word = base_raw.rsplit(None, 1)[-1].lower() if base_raw else ""
                if base_raw and last_word not in _NON_VOL_TAIL_WORDS:
                    s = base_raw

    s = re.sub(r"(?:[\s.\-–—:,_]+)[IVXLCDM]{1,6}\s*$", "", s)
    series_name = " ".join(s.split()).strip(" .,-–—:;_。、【】[]()")
    series_key = re.sub(r"[^0-9a-z\u3040-\u30ff\u3400-\u9fff]+", "", series_name.lower())
    if len(series_key) < 2:
        return "", series_name or raw
    return series_key, series_name


_CREDIT_SUFFIX_RE = re.compile(r"\s*[-–—]\s*akkira(?:\s+novel)?\s+tl\s*$", re.IGNORECASE)


def _clean_vol_number(vol_raw: str | None) -> str:
    if not vol_raw:
        return ""
    v = vol_raw.strip().replace(",", ".")
    if "." in v:
        head, tail = v.split(".", 1)
        head = head.lstrip("0") or "0"
        return f"{head}.{tail}" if tail else head
    return v.lstrip("0") or "0"


def extract_novel_title_and_volume(book: Book, source_name: str = "") -> tuple[str, str]:
    """Kembalikan `(nama_novel_bersih, nomor_volume)` untuk kartu & file Translated Novel."""
    raw_tr = _CREDIT_SUFFIX_RE.sub("", (book.translated_title or "").strip())
    raw_src = _CREDIT_SUFFIX_RE.sub("", (source_name or "").strip())
    cand = _strip_noise(raw_tr, book.author)
    if _CJK_RE.search(cand):
        cand = " ".join(_CJK_RE.sub(" ", cand).split()).strip()
    if not cand:
        alt = _strip_noise(_CREDIT_SUFFIX_RE.sub("", book.title or raw_src), book.author)
        cand = " ".join(_CJK_RE.sub(" ", alt).split()).strip() or (book.title or "Novel").strip()

    vol = _clean_vol_number(book.volume)
    m_word = _VOL_WORD_RE.search(cand)
    if m_word:
        det_vol = _clean_vol_number(m_word.group("vol"))
        if not vol:
            vol = det_vol
        before = cand[: m_word.start()].strip(" .,-–—:;_(")
        after = _CREDIT_SUFFIX_RE.sub("", cand[m_word.end() :]).strip(" .,-–—:;_)")
        if before and after:
            clean_title = f"{_smart_title_case(before)} - {_smart_title_case(after)}"
        elif before:
            clean_title = _smart_title_case(before)
        elif after:
            clean_title = _smart_title_case(after)
        else:
            clean_title = "Novel"
    else:
        m_end = _VOL_END_RE.match(cand)
        base_raw = m_end.group("base").strip(" .,-–—:;_") if m_end else ""
        last_word = base_raw.rsplit(None, 1)[-1].lower() if base_raw else ""
        if m_end and base_raw and any(c.isalpha() for c in base_raw) and last_word not in _NON_VOL_TAIL_WORDS:
            if not vol:
                vol = _clean_vol_number(m_end.group("vol"))
            clean_title = _smart_title_case(base_raw)
        else:
            clean_title = _smart_title_case(cand.strip(" .,-–—:;_"))

    if not vol:
        fb = _extract_vol_from_raw(_strip_noise(book.title, book.author)) or _extract_vol_from_raw(
            _strip_noise(raw_src, book.author)
        )
        vol = _clean_vol_number(fb) or "1"

    clean_title = " ".join(clean_title.split()).strip(" .,-–—:;_") or "Novel"
    return clean_title, vol


def build_library_filename(title: str, volume: str, fmt: str) -> str:
    """Bentuk nama file unduhan: `Judul-Novel-Vol-X.pdf` atau `Judul-Novel-Vol-X.epub`."""
    ext = fmt.lower().lstrip(".")
    vol_clean = _clean_vol_number(volume) or "1"
    vol_safe = re.sub(r'[<>:"/\\|?*\x00-\x1f\s]+', "-", vol_clean).strip("-.") or "1"

    base = _CREDIT_SUFFIX_RE.sub("", (title or "Novel").strip())
    base = re.sub(rf"(?:[\s\-–—]+)(?:vol(?:ume)?\.?|jilid)\s*0*{re.escape(vol_safe)}\s*$", "", base, flags=re.I)
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f\[\]()]+', " ", base)
    slug = re.sub(r"[\s_–—]+", "-", base.strip(" .,-–—"))
    slug = re.sub(r"-{2,}", "-", slug).strip("-.")
    slug = slug[:100].rstrip("-.") or "Novel"
    return f"{slug}-Vol-{vol_safe}.{ext}"


def format_indonesian_date(ts: float) -> str:
    """Format timestamp ke tanggal bahasa Indonesia, mis. `25 Desember 2026`."""
    dt = datetime.fromtimestamp(float(ts))
    return f"{dt.day} {INDONESIAN_MONTHS[dt.month - 1]} {dt.year}"


def build_txt_content(book: Book, bilingual: bool = False) -> str:
    """Susun seluruh isi terjemahan novel ke format teks polos (.txt) UTF-8."""
    lines: list[str] = []
    main_title = (book.translated_title or book.title or "Novel").strip()
    lines.append(main_title)
    if book.volume and f"vol {book.volume}".lower() not in main_title.lower() and f"volume {book.volume}".lower() not in main_title.lower():
        lines.append(f"Volume {book.volume}")
    if book.author:
        lines.append(f"Penulis: {book.author}")
    lines.append("=" * min(60, max(24, len(main_title))))
    lines.append("")

    for ch in book.chapters:
        ch_blocks = [b for b in ch.blocks if b.kind in ("p", "h") and (b.translated or b.text).strip()]
        if not ch_blocks:
            continue
        if chapter_needs_title(ch) and ch.display_title.strip():
            lines.append(ch.display_title.strip())
            lines.append("-" * min(48, max(12, len(ch.display_title.strip()))))
            lines.append("")
        for b in ch_blocks:
            main = (b.translated or b.text).strip()
            lines.append(main)
            if bilingual and b.translated and b.text.strip() and b.translated.strip() != b.text.strip():
                lines.append(f"[Asli] {b.text.strip()}")
            lines.append("")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
