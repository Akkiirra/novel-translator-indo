from __future__ import annotations

import mimetypes
import uuid
from html import escape
from pathlib import Path

from ebooklib import epub

from app.core.document import Book

from .common import DEFAULT_WATERMARK, block_html, chapter_needs_title, truncate_label

CSS = """
body { font-family: Georgia, "Noto Serif", serif; line-height: 1.65; margin: 0 0.6em; }
p { text-indent: 1.5em; margin: 0 0 0.45em 0; text-align: justify; }
h1, h2, h3 { text-align: center; margin: 0.4em 0 0.9em 0; line-height: 1.3; }
h1 { font-size: 1.45em; padding-bottom: 0.45em; border-bottom: 1px solid #b9afa6; }
.orig { color: #777; font-size: 0.85em; text-indent: 0; margin-bottom: 0.9em; }
.img { text-align: center; margin: 1em 0; page-break-inside: avoid; }
.img img { max-width: 100%; max-height: 92vh; }

/* Header, footer & hiasan bab */
.ch-header {
  font-size: 0.76em;
  color: #7a7067;
  border-bottom: 1px solid #cfc7be;
  padding: 0.25em 0.1em 0.35em 0.1em;
  margin-bottom: 1.2em;
  text-align: center;
  letter-spacing: 0.04em;
}
.ch-ornament {
  text-align: center;
  color: #8c7f73;
  font-size: 0.9em;
  letter-spacing: 0.3em;
  text-indent: 0;
  margin: 0.6em 0 0.2em 0;
}
.ch-end {
  text-align: center;
  color: #8c7f73;
  font-size: 0.95em;
  letter-spacing: 0.25em;
  text-indent: 0;
  margin: 1.8em 0 0.6em 0;
}
.ch-footer {
  font-size: 0.76em;
  color: #7a7067;
  border-top: 1px solid #cfc7be;
  padding-top: 0.4em;
  margin-top: 0.4em;
  text-align: center;
  letter-spacing: 0.06em;
}

/* Halaman judul berornamen */
.tp-outer {
  border: 2px solid #8c7f73;
  padding: 4px;
  margin: 1.2em 0.4em;
}
.tp-inner {
  border: 1px solid #bfb5aa;
  padding: 2.4em 1.2em;
  text-align: center;
}
.tp-orn { color: #8c7f73; letter-spacing: 0.35em; font-size: 0.95em; text-indent: 0; margin: 0.5em 0; }
.tp-title { font-size: 1.7em; font-weight: bold; margin: 0.8em 0 0.4em 0; text-indent: 0; text-align: center; }
.tp-author { font-size: 1.05em; color: #555; margin: 0.2em 0 1.4em 0; text-indent: 0; text-align: center; }
.tp-wm {
  font-size: 0.85em;
  color: #6e645b;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  margin-top: 2.2em;
  text-indent: 0;
  text-align: center;
}
"""


def build_epub(
    book: Book,
    out_path: Path | str,
    bilingual: bool = False,
    watermark: str = DEFAULT_WATERMARK,
) -> Path:
    out_path = Path(out_path)
    wm = (watermark or "").strip()
    book_title = book.translated_title or book.title
    vol_str = (book.volume or "").strip()
    vol_in_title = bool(vol_str) and (
        f"vol {vol_str}".lower() in book_title.lower()
        or f"volume {vol_str}".lower() in book_title.lower()
        or f"vol. {vol_str}".lower() in book_title.lower()
    )
    meta_title = f"{book_title} - Volume {vol_str}" if (vol_str and not vol_in_title) else book_title

    eb = epub.EpubBook()
    eb.set_identifier(str(uuid.uuid4()))
    eb.set_title(meta_title)
    eb.set_language("id")
    if book.author:
        eb.add_author(book.author)
    if vol_str:
        eb.add_metadata("DC", "description", f"Volume {vol_str}")

    css = epub.EpubItem(uid="style", file_name="style/main.css", media_type="text/css", content=CSS)
    eb.add_item(css)

    for i, (name, data) in enumerate(book.images.items()):
        mt = mimetypes.guess_type(name)[0] or "image/jpeg"
        eb.add_item(epub.EpubImage(uid=f"img{i}", file_name=f"images/{name}", media_type=mt, content=data))

    spine: list = []
    has_cover_page = bool(book.cover and book.cover in book.images)
    if has_cover_page:
        eb.set_cover(f"images/cover{Path(book.cover).suffix}", book.images[book.cover], create_page=True)
        spine.append("cover")

    # Halaman judul berhias
    vol_html = f'<p class="tp-author">Volume {escape(vol_str)}</p>' if (vol_str and not vol_in_title) else ""
    author_html = f'<p class="tp-author">{escape(book.author)}</p>' if book.author else ""
    wm_badge = f'<p class="tp-wm">&#10022; {escape(wm)} &#10022;</p>' if wm else ""
    tp = epub.EpubHtml(title="Halaman Judul", file_name="text/titlepage.xhtml", lang="id")
    tp.content = (
        '<div class="tp-outer"><div class="tp-inner">'
        '<p class="tp-orn">&#10022; &middot; &#10022;</p>'
        f'<p class="tp-title">{escape(book_title)}</p>'
        f"{vol_html}"
        f"{author_html}"
        '<p class="tp-orn">&mdash; &#10022; &mdash;</p>'
        f"{wm_badge}"
        "</div></div>"
    )
    tp.add_item(css)
    eb.add_item(tp)
    spine.append(tp)
    spine.append("nav")

    short_book = escape(truncate_label(book_title, 42))
    chapters = []
    for i, ch in enumerate(book.chapters):
        title = ch.display_title
        has_text = any(b.kind == "p" and (b.translated or b.text).strip() for b in ch.blocks)
        if i == 0 and has_cover_page and not has_text:
            rem_imgs = [b for b in ch.blocks if b.kind == "img" and b.src != book.cover]
            if not rem_imgs:
                continue
        parts: list[str] = []
        if has_text:
            if wm:
                parts.append(f'<div class="ch-header">{short_book} &nbsp;&bull;&nbsp; &#10022; {escape(wm)}</div>')
            else:
                parts.append(f'<div class="ch-header">{short_book}</div>')
            parts.append('<p class="ch-ornament">&#10022; &middot; &#10022;</p>')
            if chapter_needs_title(ch):
                parts.append(f"<h1>{escape(title)}</h1>")
        parts += [
            block_html(b, bilingual, img_prefix="../images/")
            for b in ch.blocks
            if has_text or b.kind == "img"
        ]
        if has_text:
            parts.append('<p class="ch-end">&mdash; &#10022; &mdash;</p>')
            if wm:
                parts.append(
                    f'<div class="ch-footer">&#10022; {escape(wm)} &nbsp;&middot;&nbsp; '
                    f"{escape(truncate_label(title, 36))} &#10022;</div>"
                )
        c = epub.EpubHtml(title=title, file_name=f"text/ch{i:04d}.xhtml", lang="id")
        c.content = "\n".join(parts) or "<p></p>"
        c.add_item(css)
        eb.add_item(c)
        chapters.append(c)

    eb.toc = chapters
    eb.spine = spine + chapters
    eb.add_item(epub.EpubNcx())
    eb.add_item(epub.EpubNav())
    out_path.parent.mkdir(parents=True, exist_ok=True)
    epub.write_epub(str(out_path), eb)
    return out_path
