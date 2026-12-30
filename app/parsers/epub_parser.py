from __future__ import annotations

import posixpath
import re
from pathlib import Path
from urllib.parse import unquote

import ebooklib
from bs4 import BeautifulSoup, NavigableString, Tag
from ebooklib import epub

from app.core.document import Block, Book, Chapter

HEADINGS = {f"h{i}" for i in range(1, 7)}
TEXT_TAGS = {"p", "li", "blockquote", "dt", "dd", "pre", "figcaption", "td", "th", "caption"}
BLOCKISH = list(HEADINGS | TEXT_TAGS | {"div", "section", "article", "ul", "ol", "table", "img", "image",
                                         "svg", "figure", "body", "main", "aside", "header", "footer"})
SKIP = {"script", "style", "head", "title", "nav", "rt", "rp"}


def _clean(text: str) -> str:
    lines = [re.sub(r"[ \t\r\f\v\xa0]+", " ", ln).strip() for ln in text.split("\n")]
    return "\n".join(ln for ln in lines if ln)


def _text_of(tag: Tag) -> str:
    for br in tag.find_all("br"):
        br.replace_with("\n")
    return _clean(tag.get_text(""))


def _collect_toc(toc, out: dict[str, str]) -> None:
    for entry in toc:
        if isinstance(entry, tuple) and len(entry) == 2:
            section, children = entry
            href = getattr(section, "href", None)
            if href:
                out.setdefault(unquote(href.split("#")[0]), section.title)
            _collect_toc(children, out)
        elif isinstance(entry, epub.Link):
            out.setdefault(unquote(entry.href.split("#")[0]), entry.title)
        elif isinstance(entry, list):
            _collect_toc(entry, out)


def parse_epub(path: Path | str) -> Book:
    eb = epub.read_epub(str(path), options={"ignore_ncx": False})

    def meta(field: str) -> str:
        vals = eb.get_metadata("DC", field)
        return str(vals[0][0]).strip() if vals else ""

    book = Book(title=meta("title") or Path(path).stem, author=meta("creator"))

    # Gambar
    name_map: dict[str, str] = {}
    id_map: dict[str, str] = {}
    for item in eb.get_items():
        if item.get_type() in (ebooklib.ITEM_IMAGE, ebooklib.ITEM_COVER):
            ext = Path(item.get_name()).suffix.lower() or ".jpg"
            safe = f"img{len(book.images):04d}{ext}"
            book.images[safe] = item.get_content()
            name_map[unquote(item.get_name())] = safe
            id_map[item.get_id()] = safe

    # Sampul
    for _, attrs in eb.get_metadata("OPF", "cover"):
        cid = (attrs or {}).get("content")
        if cid in id_map:
            book.cover = id_map[cid]
    if not book.cover:
        for item in eb.get_items_of_type(ebooklib.ITEM_COVER):
            book.cover = id_map.get(item.get_id())

    toc_map: dict[str, str] = {}
    _collect_toc(eb.toc, toc_map)

    for idref, _linear in eb.spine:
        item = eb.get_item_with_id(idref)
        if item is None or item.get_type() != ebooklib.ITEM_DOCUMENT:
            continue
        if isinstance(item, epub.EpubNav):
            continue
        soup = BeautifulSoup(item.get_content(), "lxml")
        for t in soup.find_all(["rt", "rp"]):  # buang furigana
            t.decompose()
        doc_path = posixpath.normpath(unquote(item.get_name()))
        base = posixpath.dirname(doc_path)
        blocks: list[Block] = []
        pending_ids: list[str] = [doc_path]

        def attach_meta(blk: Block, tag: Tag | None = None) -> Block:
            if tag is not None:
                tid = tag.get("id")
                if tid:
                    pending_ids.append(f"{doc_path}#{tid}")
                for sub in tag.find_all(id=True):
                    sid = sub.get("id")
                    if sid:
                        pending_ids.append(f"{doc_path}#{sid}")
                a_tag = tag if (tag.name or "").lower() == "a" and tag.get("href") else tag.find("a", href=True)
                if a_tag is not None:
                    raw_href = (a_tag.get("href") or "").strip()
                    if raw_href and not raw_href.lower().startswith(("http://", "https://", "mailto:", "javascript:")):
                        fp, _, frag = raw_href.partition("#")
                        td = posixpath.normpath(posixpath.join(base, unquote(fp))) if fp else doc_path
                        blk.href = f"{td}#{unquote(frag)}" if frag else td
            if pending_ids:
                blk.anchor = "|".join(dict.fromkeys(pending_ids))
                pending_ids.clear()
            return blk

        def add_img(tag: Tag) -> None:
            src = tag.get("src") or tag.get("xlink:href") or tag.get("href") or ""
            if not src:
                return
            full = posixpath.normpath(posixpath.join(base, unquote(src.split("#")[0])))
            safe = name_map.get(full) or name_map.get(unquote(src))
            if safe:
                blocks.append(attach_meta(Block("img", src=safe), tag))

        def walk(node: Tag) -> None:
            for child in node.children:
                if isinstance(child, NavigableString):
                    if child.__class__.__name__ in ("Comment", "Doctype", "ProcessingInstruction"):
                        continue
                    txt = _clean(str(child))
                    if txt:
                        blocks.append(attach_meta(Block("p", txt)))
                    continue
                if not isinstance(child, Tag):
                    continue
                name = (child.name or "").lower()
                if name in SKIP:
                    continue
                cid = child.get("id")
                if cid:
                    pending_ids.append(f"{doc_path}#{cid}")
                if name in ("img", "image"):
                    add_img(child)
                elif name in HEADINGS:
                    for im in child.find_all(["img", "image"]):
                        add_img(im)
                    txt = _text_of(child)
                    if txt:
                        blocks.append(attach_meta(Block("h", txt, level=int(name[1])), child))
                elif name in TEXT_TAGS or not child.find(BLOCKISH):
                    for im in child.find_all(["img", "image"]):
                        add_img(im)
                    txt = _text_of(child)
                    if txt:
                        blocks.append(attach_meta(Block("p", txt), child))
                else:
                    walk(child)

        walk(soup.body or soup)
        if not blocks:
            continue
        title = toc_map.get(unquote(item.get_name()))
        if not title:
            first_h = next((b for b in blocks if b.kind == "h"), None)
            title = first_h.text if first_h else ""
        if title:
            book.chapters.append(Chapter(title=title.strip(), blocks=blocks))
        else:
            book.chapters.append(
                Chapter(title=f"Bagian {len(book.chapters) + 1}", blocks=blocks, translate_title=False)
            )
    return book
