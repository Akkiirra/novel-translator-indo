"""Tes end-to-end tanpa internet memakai provider palsu."""
from __future__ import annotations

import json

import fitz
import pytest
from ebooklib import epub

from app.builders import build_output
from app.core.cache import Cache
from app.core.chunker import make_chunks
from app.parsers import load_book
from app.providers.base import ModelInfo, ModelNotFoundError, Provider
from app.translator.engine import TranslateOptions, Translator, parse_json


class FakeProvider(Provider):
    name = "fake"

    def __init__(self, missing=()):
        self.missing = set(missing)
        self.calls = []

    def list_models(self):
        return [ModelInfo("fake-a"), ModelInfo("fake-b")]

    def generate(self, model, system, prompt, json_mode=True, temperature=0.3):
        self.calls.append(model)
        if model in self.missing:
            raise ModelNotFoundError(f"{model} not found")
        if prompt.lstrip().startswith("{"):
            data = json.loads(prompt)
            if "p" in data or "paragraf" in data:
                items = data.get("p") or data.get("paragraf")
                return json.dumps({"t": [{"id": p["id"], "text": "[ID] " + p["text"]} for p in items],
                                   "s": "ringkasan"})
        return json.dumps({"entries": [{"source": "Alice", "target": "Alice", "type": "karakter", "note": "perempuan"}]})

    def generate_with_image(self, model, prompt, image, mime="image/png"):
        return ""


def make_epub(path):
    b = epub.EpubBook()
    b.set_identifier("x")
    b.set_title("Test Novel")
    b.set_language("en")
    b.add_author("Someone")
    png = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 60), 0)
    png.clear_with(200)
    b.add_item(epub.EpubImage(uid="i1", file_name="images/pic.png", media_type="image/png", content=png.tobytes("png")))
    chs = []
    for i in range(1, 3):
        c = epub.EpubHtml(title=f"Chapter {i}", file_name=f"c{i}.xhtml")
        c.content = (f"<h1>Chapter {i}</h1><p>Alice walked in. <b>Hello</b>, she said.</p>"
                     f"<div>Loose div text {i}.</div><p><img src='images/pic.png'/></p>")
        b.add_item(c)
        chs.append(c)
    b.toc = chs
    b.spine = ["nav"] + chs
    b.add_item(epub.EpubNcx())
    b.add_item(epub.EpubNav())
    epub.write_epub(str(path), b)


def test_parse_json_with_fence():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}


def test_chunker():
    chunks = make_chunks(["a" * 400] * 10, max_tokens=250)
    assert all(len(c) <= 3 for c in chunks) and sum(len(c) for c in chunks) == 10


def test_epub_roundtrip(tmp_path):
    src = tmp_path / "in.epub"
    make_epub(src)
    book = load_book(src)
    assert book.language == "en"
    assert len(book.chapters) == 2
    assert any(b.kind == "img" for b in book.chapters[0].blocks)

    prov = FakeProvider(missing={"old-model"})
    tr = Translator(prov, "old-model", ["fake-a"], cache=Cache(tmp_path / "c.sqlite"), rpm=0)
    gloss = tr.build_glossary(book, "en")
    assert gloss[0]["source"] == "Alice"
    stats = tr.translate_book(book, TranslateOptions(source_lang="en"), gloss)
    assert tr.router.current == "fake-a"  # fallback otomatis karena model lama 404
    assert stats.failed_paragraphs == 0
    assert all(b.translated.startswith("[ID] ") for b in book.text_blocks())
    assert book.chapters[0].translated_title == "[ID] Chapter 1"

    out_epub = build_output(book, tmp_path / "out.epub", "epub", bilingual=True)
    out_pdf = build_output(book, tmp_path / "out.pdf", "pdf")
    again = load_book(out_epub)
    epub_texts = "\n".join(b.text for b in again.text_blocks())
    assert "[ID] Alice walked in" in epub_texts
    assert "Akkira Novel TL" in epub_texts
    doc = fitz.open(out_pdf)
    assert doc.page_count >= 3
    pdf_texts = "".join(p.get_text() for p in doc)
    assert "[ID] Alice walked in" in pdf_texts
    assert "Akkira Novel TL" in pdf_texts

    # Resume: jalankan ulang -> semua dari cache, tanpa request baru
    prov.calls.clear()
    book2 = load_book(src)
    stats2 = tr.translate_book(book2, TranslateOptions(source_lang="en"), gloss)
    assert prov.calls == [] and stats2.cached > 0


def test_pdf_and_txt_parse(tmp_path):
    pdf = tmp_path / "in.pdf"
    doc = fitz.open()
    for i in range(3):
        page = doc.new_page()
        page.insert_text((72, 72), f"Chapter {i + 1}", fontsize=16)
        page.insert_text((72, 110), "It was a dark and stormy night.", fontsize=11)
        page.insert_text((72, 800), f"{i + 1}", fontsize=9)
    doc.save(str(pdf))
    book = load_book(pdf)
    assert len(book.chapters) == 3
    assert all("1" != b.text.strip() for b in book.text_blocks())

    txt = tmp_path / "in.txt"
    txt.write_text("第一章 始まり\n\n「こんにちは」と彼女は言った。\n\n第二章 旅\n\n空は青い。\n", encoding="utf-8")
    book = load_book(txt)
    assert book.language == "ja" and len(book.chapters) == 2


def test_pdf_fullbleed_portrait_and_landscape(tmp_path):
    from app.core.document import Block, Book, Chapter

    port = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 420, 600), 0)
    port.clear_with(180)
    land = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 640, 440), 0)
    land.clear_with(150)

    book = Book(
        title="Novel HP",
        author="Penulis",
        cover="p.png",
        images={"p.png": port.tobytes("png"), "l.png": land.tobytes("png")},
        chapters=[
            Chapter(title="Sampul", blocks=[Block("img", src="p.png")], translate_title=False),
            Chapter(title="Ilustrasi Warna", blocks=[Block("img", src="l.png")], translate_title=False),
            Chapter(
                title="Chapter 1",
                blocks=[
                    Block("h", "Chapter 1", level=1),
                    Block("p", "Paragraf pembuka sebelum ilustrasi."),
                    Block("img", src="l.png"),
                    Block("p", "Paragraf lanjutan sesudah ilustrasi."),
                ],
            ),
        ],
    )
    pdf_out = build_output(book, tmp_path / "mobile.pdf", "pdf", page_size="a5")
    doc = fitz.open(str(pdf_out))
    # Hal 1: cover portrait (tanpa teks), Hal 2: halaman judul, Hal 3: ilustrasi pembuka landscape (tanpa teks),
    # Hal 4: teks pembuka, Hal 5: ilustrasi landscape di tengah bab (tanpa teks), Hal 6: teks lanjutan
    assert doc.page_count == 6
    assert doc[0].rect.height > doc[0].rect.width and doc[0].get_text().strip() == ""
    tp_text = doc[1].get_text().replace("\xa0", " ")
    assert "Novel HP" in tp_text and "Akkira Novel TL" in tp_text
    assert doc[2].rect.width > doc[2].rect.height and doc[2].get_text().strip() == ""
    assert "Paragraf pembuka" in doc[3].get_text() and "Akkira Novel TL" in doc[3].get_text()
    assert doc[4].rect.width > doc[4].rect.height and doc[4].get_text().strip() == ""
    assert "Paragraf lanjutan" in doc[5].get_text() and "Akkira Novel TL" in doc[5].get_text()
    doc.close()


def test_output_filename_formatting():
    from app.builders import build_output_filename
    from app.core.document import Book

    b4 = Book(
        title="探偵はもう、死んでいる。４【電子特典付き】",
        author="二語十",
        translated_title="Sang Detektif Sudah Mati. 4 [Dengan Bonus Digital]",
    )
    assert build_output_filename(b4, "pdf") == "Sang Detektif Sudah Mati Vol 4 - Akkira TL.pdf"

    b5 = Book(
        title="探偵はもう、死んでいる。５【電子特典付き】",
        author="二語十",
        translated_title="Detektif itu sudah mati. 5 [Dengan Bonus Digital]",
    )
    assert build_output_filename(b5, "epub") == "Detektif Itu Sudah Mati Vol 5 - Akkira TL.epub"

    b_vol = Book(title="Otonari", translated_title="Malaikat Tetangga Sebelah Volume 01")
    assert build_output_filename(b_vol, "pdf") == "Malaikat Tetangga Sebelah Vol 1 - Akkira TL.pdf"

    b_fb = Book(title="探偵はもう、死んでいる。６【電子特典付き】", translated_title="Sang Detektif Sudah Mati")
    assert build_output_filename(b_fb, "pdf") == "Sang Detektif Sudah Mati Vol 6 - Akkira TL.pdf"


def test_pdf_daftar_isi_leaders_and_single_line(tmp_path):
    from app.core.document import Block, Book, Chapter

    long_sub = "Sampai Suatu Saat Nanti, Aku Akan Membawa Semuanya Pulang ke Rumah Kita Bersama"
    book = Book(
        title="Novel Daftar Isi",
        author="Penulis",
        chapters=[
            Chapter(
                title="Daftar Isi",
                blocks=[
                    Block("p", "Daftar Isi"),
                    Block("p", "【Bab 1】", href="c1.xhtml#b1"),
                    Block("p", long_sub, href="c1.xhtml#sub1"),
                    Block("p", "【Bab 2】", href="c2.xhtml#b2"),
                ],
            ),
            Chapter(
                title="【Bab 1】",
                blocks=[
                    Block("h", "【Bab 1】", level=1, anchor="c1.xhtml|c1.xhtml#b1"),
                    *[Block("p", f"Paragraf isi pertama bagian ke-{i}. " * 6) for i in range(45)],
                    Block("p", f"◆{long_sub}", anchor="c1.xhtml#sub1"),
                    *[Block("p", f"Paragraf lanjutan bagian ke-{i}. " * 6) for i in range(20)],
                ],
            ),
            Chapter(
                title="【Bab 2】",
                blocks=[
                    Block("h", "【Bab 2】", level=1, anchor="c2.xhtml|c2.xhtml#b2"),
                    Block("p", "Isi bab kedua dimulai di halaman baru."),
                ],
            ),
        ],
    )
    pdf_out = build_output(book, tmp_path / "toc_test.pdf", "pdf", page_size="a5")
    doc = fitz.open(str(pdf_out))
    # Hal 1: Title page, Hal 2: Daftar Isi, Hal 3+: Bab 1 (multi-halaman), Bab 2
    toc_pg = doc[1]
    toc_txt = toc_pg.get_text()
    assert "Daftar Isi" in toc_txt
    assert "..." in toc_txt
    links = toc_pg.get_links()
    assert len(links) == 3
    # Target halaman tiap link harus naik secara berurutan (Bab 1 < Subbab tengah Bab 1 < Bab 2)
    pages = [lk["page"] + 1 for lk in links]
    assert pages[0] == 3 and pages[0] < pages[1] < pages[2]
    assert "【Bab 2】" in doc[pages[2] - 1].get_text().replace("\xa0", " ")
    doc.close()


def test_series_glossary_and_translation_memory(tmp_path):
    from app.builders.common import extract_series_info
    from app.core.document import Block, Book, Chapter

    k4, n4 = extract_series_info("探偵はもう、死んでいる。４【電子特典付き】", "二語十")
    k5, _ = extract_series_info("探偵はもう、死んでいる。５【電子特典付き】", "二語十")
    k7, _ = extract_series_info("探偵はもう、死んでいる。７【電子特典付き】 (z-library.sk)", "二語十")
    assert k4 == k5 == k7 == "探偵はもう死んでいる"
    assert "探偵はもう" in n4

    ke1, _ = extract_series_info("The Angel Next Door Spoils Me Rotten, Vol. 1")
    ke2, _ = extract_series_info("The Angel Next Door Spoils Me Rotten Volume 02: After the Rain")
    assert ke1 == ke2 == "theangelnextdoorspoilsmerotten"

    cache = Cache(tmp_path / "series.sqlite")
    g_v4 = [{"source": "シエスタ", "target": "Siesta", "type": "karakter", "note": "detektif"}]
    cache.save_glossary("fp_vol4", g_v4, series_key=k4)

    # Saat upload Vol 7 (fingerprint baru!), glosarium seri otomatis terambil tanpa request AI baru
    loaded_v7, origin = cache.get_glossary("fp_vol7", series_key=k7)
    assert origin == "series" and len(loaded_v7) == 1 and loaded_v7[0]["target"] == "Siesta"

    # Paragraf/heading identik antarvolume di seri yang sama otomatis memakai Translation Memory (0 request baru)
    prov = FakeProvider()
    tr = Translator(prov, "fake-a", cache=cache, rpm=0)
    shared_caution = "本電子書籍を示すサムネイルなどのイメージ画像は、再ダウンロード時に変更される場合があります。"
    vol4_book = Book(
        title="探偵はもう、死んでいる。４",
        chapters=[Chapter(title="【第一章】", blocks=[Block("h", "【第一章】"), Block("p", shared_caution)])],
    )
    tr.translate_book(vol4_book, TranslateOptions(source_lang="ja"), loaded_v7)
    calls_after_v4 = len(prov.calls)
    assert calls_after_v4 >= 1

    # Vol 7 punya bab yang berisi heading & kalimat disclaimer identik -> hanya judul buku Vol 7 yang butuh 1 request!
    prov.calls.clear()
    vol7_book = Book(
        title="探偵はもう、死んでいる。７",
        chapters=[
            Chapter(title="【第一章】", blocks=[Block("h", "【第一章】"), Block("p", shared_caution)]),
            Chapter(title="【シエスタ】", blocks=[Block("h", "【シエスタ】")]),
        ],
    )
    stats7 = tr.translate_book(vol7_book, TranslateOptions(source_lang="ja"), loaded_v7)
    assert len(prov.calls) == 1  # hanya untuk menerjemahkan judul buku baru "探偵はもう、死んでいる。７"
    assert stats7.cached >= 2
    assert vol7_book.chapters[1].blocks[0].translated == "【Siesta】"
    cache.close()


def test_unified_multi_provider_routing_and_fallback():
    from app.config import Settings
    from app.providers import UnifiedProvider, pick_auto_fallbacks, rank_models
    from app.providers.base import TransientError

    class BusyGemini(FakeProvider):
        name = "gemini"

        def list_models(self):
            return [ModelInfo("gemini-3.5-flash", "Gemini 3.5 Flash")]

        def generate(self, model, system, prompt, json_mode=True, temperature=0.3):
            self.calls.append(f"gemini::{model}")
            raise TransientError("503 high demand")

    class ReadyOpenRouter(FakeProvider):
        name = "openrouter"

        def list_models(self):
            return [
                ModelInfo("deepseek/deepseek-chat-v3:free", "DeepSeek V3 Free"),
                ModelInfo("anthropic/claude-opus-paid", "Claude Paid"),
            ]

    class ReadyCloudflare(FakeProvider):
        name = "cloudflare"

        def list_models(self):
            return [ModelInfo("@cf/meta/llama-3.3-70b-instruct-fp8-fast", "Llama 3.3 70B")]

    g_prov = BusyGemini()
    or_prov = ReadyOpenRouter()
    cf_prov = ReadyCloudflare()
    unified = UnifiedProvider(Settings(), sub_providers={"gemini": g_prov, "openrouter": or_prov, "cloudflare": cf_prov})
    models = unified.list_models()
    ranked = rank_models(models)
    assert "gemini::gemini-3.5-flash" in ranked
    assert "openrouter::deepseek/deepseek-chat-v3:free" in ranked
    assert "cloudflare::@cf/meta/llama-3.3-70b-instruct-fp8-fast" in ranked

    # Cadangan otomatis memasukkan SELURUH model AI yang tersedia lintas provider, dan otomatis lompat saat Gemini 503
    fbs = pick_auto_fallbacks(ranked, "gemini::gemini-3.5-flash")
    assert len(fbs) == len(ranked) - 1
    assert "openrouter::deepseek/deepseek-chat-v3:free" in fbs
    assert "openrouter::anthropic/claude-opus-paid" in fbs
    assert "cloudflare::@cf/meta/llama-3.3-70b-instruct-fp8-fast" in fbs

    tr = Translator(unified, "gemini::gemini-3.5-flash", fbs, rpm=0)
    res = tr.test_connection()
    assert res.startswith("[ID] ")
    assert tr.router.current in (
        "openrouter::deepseek/deepseek-chat-v3:free",
        "cloudflare::@cf/meta/llama-3.3-70b-instruct-fp8-fast",
    )


def test_translated_novel_library_upsert_edit_and_exports(tmp_path):
    from app.builders import (
        build_library_filename,
        build_txt_content,
        format_indonesian_date,
    )

    # 1) Buat EPUB sumber dengan cover + 2 bab
    src_epub = tmp_path / "kisah_bintang_vol2.epub"
    eb = epub.EpubBook()
    eb.set_identifier("lib-test-1")
    eb.set_title("Starlight Chronicle Vol. 2: Forbidden Sky?")
    eb.set_language("en")
    eb.add_author("Ren Akatsuki")
    cov_pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 360, 540), 0)
    cov_pix.clear_with(120)
    eb.set_cover("images/cover.png", cov_pix.tobytes("png"), create_page=True)
    chs = []
    for idx in (1, 2):
        ch_item = epub.EpubHtml(title=f"Chapter {idx}", file_name=f"ch{idx}.xhtml")
        ch_item.content = f"<h1>Chapter {idx}</h1><p>Paragraph {idx}A about stars.</p><p>Paragraph {idx}B in the night.</p>"
        eb.add_item(ch_item)
        chs.append(ch_item)
    eb.toc = chs
    eb.spine = ["cover", "nav"] + chs
    eb.add_item(epub.EpubNcx())
    eb.add_item(epub.EpubNav())
    epub.write_epub(str(src_epub), eb)

    db_path = tmp_path / "cache.sqlite"
    lib_dir = tmp_path / "library"
    cache = Cache(db_path)
    prov = FakeProvider()
    tr = Translator(prov, "fake-a", cache=cache, rpm=0)

    book = load_book(src_epub)
    assert book.cover is not None and book.cover in book.images

    # Pilihan bab sebagian (hanya bab indeks 1) -> belum 100% selesai
    non_img_indices = [i for i, c in enumerate(book.chapters) if any(b.kind in ("p", "h") and b.text.strip() for b in c.blocks)]
    tr.translate_book(book, TranslateOptions(source_lang="en", chapter_indices={non_img_indices[0]}))
    assert 0.0 < book.translated_ratio() < 1.0
    assert not book.is_complete()

    # Lanjutkan sisa bab -> selesai 100% -> simpan ke Translated Novel
    tr.translate_book(book, TranslateOptions(source_lang="en"))
    assert book.is_complete()
    book.translated_title = "Kronik Cahaya Bintang: Langit Terlarang? Vol. 2"

    rec1 = cache.save_translated_novel(
        book,
        library_dir=lib_dir,
        source_name=src_epub.stem,
        translated_at=1798160000.0,
    )
    assert rec1["title"] == "Kronik Cahaya Bintang: Langit Terlarang?"
    assert rec1["volume"] == "2"
    assert rec1["cover_blob"] is not None and len(rec1["cover_blob"]) > 100
    assert rec1["translated_date_id"] == format_indonesian_date(1798160000.0)
    assert any(bln in rec1["translated_date_id"] for bln in ("Desember", "Januari"))

    # 2) Simulasi hasil edit user + terjemah ulang judul & volume sama -> update data lama, TANPA duplikat
    target_ch = book.chapters[non_img_indices[0]]
    first_p = next(b for b in target_ch.blocks if b.kind == "p")
    first_p.translated = "Paragraf hasil suntingan manual pembaca yang tersimpan utuh."
    rec2 = cache.save_translated_novel(book, library_dir=lib_dir, source_name=src_epub.stem)
    assert rec2["id"] == rec1["id"]
    cache.close()

    # 3) Buka ulang koneksi database baru (simulasi refresh halaman)
    cache_reloaded = Cache(db_path)
    tr.cache = cache_reloaded
    novels = cache_reloaded.list_translated_novels()
    assert len(novels) == 1
    assert novels[0]["id"] == rec1["id"]

    # 4) Verifikasi unduhan PDF & EPUB: nama file, total halaman presisi, page break antarbab, nomor halaman, isi edit
    pdf_file = cache_reloaded.export_library_file(rec1["id"], "pdf", lib_dir)
    epub_file = cache_reloaded.export_library_file(rec1["id"], "epub", lib_dir)
    assert pdf_file.name == "Kronik-Cahaya-Bintang-Langit-Terlarang-Vol-2.pdf"
    assert epub_file.name == "Kronik-Cahaya-Bintang-Langit-Terlarang-Vol-2.epub"
    assert build_library_filename('A/B:C*D?"<E>|F', "03", "pdf") == "A-B-C-D-E-F-Vol-3.pdf"

    pdf_doc = fitz.open(str(pdf_file))
    assert pdf_doc.page_count == novels[0]["total_pages"]
    assert pdf_doc.metadata.get("subject") == "Volume 2"
    # Halaman 1 adalah cover full-bleed tanpa teks
    assert pdf_doc[0].get_text().strip() == "" and len(pdf_doc[0].get_images()) >= 1
    full_pdf_text = "\n".join(p.get_text().replace("\xa0", " ") for p in pdf_doc)
    assert "Kronik Cahaya Bintang" in full_pdf_text
    assert "Volume 2" in full_pdf_text or "Vol. 2" in full_pdf_text
    assert "Paragraf hasil suntingan manual pembaca" in full_pdf_text
    # Pastikan page break antarbab: Chapter 1 dan Chapter 2 berada di halaman berbeda, serta ada nomor halaman
    ch1_pages = [i for i, p in enumerate(pdf_doc) if "[ID] Chapter 1" in p.get_text().replace("\xa0", " ") and "Daftar Isi" not in p.get_text()]
    ch2_pages = [i for i, p in enumerate(pdf_doc) if "[ID] Chapter 2" in p.get_text().replace("\xa0", " ") and "Daftar Isi" not in p.get_text()]
    assert ch1_pages and ch2_pages and ch1_pages[0] != ch2_pages[0]
    assert "- " in pdf_doc[ch1_pages[0]].get_text()
    pdf_doc.close()

    parsed_epub = load_book(epub_file)
    epub_all_text = "\n".join(b.text for b in parsed_epub.text_blocks())
    assert any(v in (parsed_epub.title + "\n" + epub_all_text) for v in ("Volume 2", "Vol. 2"))
    assert "Paragraf hasil suntingan manual pembaca" in epub_all_text
    assert parsed_epub.cover is not None

    # Unduh .txt tetap bekerja dan memuat hasil edit
    txt_out = build_txt_content(cache_reloaded.load_translated_book(rec1["id"]))
    assert "Paragraf hasil suntingan manual pembaca" in txt_out

    # 5) PDF sumber mendapat cover dari halaman pertama; TXT sumber tanpa cover memakai placeholder (cover_blob=None)
    src_pdf = tmp_path / "novel_pdf.pdf"
    d_in = fitz.open()
    p0 = d_in.new_page()
    p0.insert_text((72, 100), "Chapter 1", fontsize=16)
    p0.insert_text((72, 140), "Opening line from PDF novel.", fontsize=12)
    d_in.save(str(src_pdf))
    d_in.close()
    b_pdf = load_book(src_pdf)
    assert b_pdf.cover == "pdf_cover_p1.jpg" and "pdf_cover_p1.jpg" in b_pdf.images
    tr.translate_book(b_pdf, TranslateOptions(source_lang="en"))
    rec_pdf = cache_reloaded.save_translated_novel(b_pdf, library_dir=lib_dir, source_name="Novel PDF Vol 1")
    assert rec_pdf["cover_blob"] is not None

    src_txt = tmp_path / "novel_polos.txt"
    src_txt.write_text("Chapter 1\n\nPlain text story without cover.\n", encoding="utf-8")
    b_txt = load_book(src_txt)
    assert b_txt.cover is None
    tr.translate_book(b_txt, TranslateOptions(source_lang="en"))
    rec_txt = cache_reloaded.save_translated_novel(b_txt, library_dir=lib_dir, source_name="Novel Polos")
    assert rec_txt["cover_blob"] is None
    txt_pdf = cache_reloaded.export_library_file(rec_txt["id"], "pdf", lib_dir)
    d_txt_pdf = fitz.open(str(txt_pdf))
    assert "Volume 1" in "\n".join(p.get_text().replace("\xa0", " ") for p in d_txt_pdf)
    d_txt_pdf.close()
    assert len(cache_reloaded.list_translated_novels()) == 3
    cache_reloaded.close()


def test_split_download_trigger_and_active_format(tmp_path):
    """Verifikasi mekanisme split button Download: pilihan PDF/EPUB mengubah format aktif & menyiapkan file valid."""
    from streamlit.testing.v1 import AppTest

    from app.core.document import Block, Book, Chapter

    db_path = tmp_path / "ui_split.sqlite"
    lib_dir = tmp_path / "ui_lib"
    cache = Cache(db_path)
    book = Book(
        title="Kisah Senja",
        author="Aoi",
        translated_title="Kisah Senja",
        chapters=[
            Chapter(
                title="Bab 1",
                translated_title="Bab 1",
                blocks=[Block("h", "Bab 1", translated="Bab 1"), Block("p", "Hello", translated="Halo dunia senja.")],
            )
        ],
    )
    rec = cache.save_translated_novel(book, library_dir=lib_dir, source_name="Kisah Senja Vol 3")
    nid = rec["id"]
    cache.close()

    script = f"""
from pathlib import Path
import streamlit as st
from app.core.cache import Cache
from app.ui_components import split_download_button

c = Cache(Path(r"{db_path}"))
err = split_download_button(
    novel_id="{nid}",
    title="Kisah Senja",
    volume="3",
    export_fn=lambda target_id, fmt: c.export_library_file(target_id, fmt, Path(r"{lib_dir}")),
)
st.markdown(f"ERR={{err}}")
ready = st.session_state.get("_ready_split_dl_{nid}") or {{}}
st.markdown(f"READY={{ready.get('fmt','')}}|{{ready.get('filename','')}}|{{bool(ready.get('url'))}}")
c.close()
"""
    at = AppTest.from_string(script, default_timeout=35)
    at.run()
    assert not list(at.exception)

    # Simulasi klik opsi EPUB pada dropdown -> format aktif menjadi EPUB dan file EPUB disiapkan
    at.session_state[f"split_dl_{nid}"] = {
        "active_format": "epub",
        "request_dl": {"fmt": "epub", "req_id": "req_epub_1"},
    }
    at.run()
    assert not list(at.exception)
    mds = [m.value for m in at.markdown]
    assert "ERR=" in mds
    assert "READY=epub|Kisah-Senja-Vol-3.epub|True" in mds

    # Simulasi klik tombol utama Download (memakai format aktif terakhir = EPUB, atau PDF saat awal)
    at.session_state[f"split_dl_{nid}"] = {
        "active_format": "pdf",
        "request_dl": {"fmt": "pdf", "req_id": "req_pdf_2"},
    }
    at.run()
    assert not list(at.exception)
    mds2 = [m.value for m in at.markdown]
    assert "READY=pdf|Kisah-Senja-Vol-3.pdf|True" in mds2


def test_hot_reload_recovers_stale_cache_and_common_modules():
    """Pastikan server Streamlit yang sudah berjalan dari versi lama otomatis me-reload urutan modul tanpa AttributeError."""
    from pathlib import Path
    import sys
    from streamlit.testing.v1 import AppTest

    import app
    import app.builders.common as common_mod
    import app.core.cache as cache_mod

    # Simulasikan kondisi server lama di mana modul di memori belum punya fungsi baru
    class OldStaleCache:
        def __init__(self, path):
            pass

    if hasattr(common_mod, "build_library_filename"):
        delattr(common_mod, "build_library_filename")
    cache_mod.Cache = OldStaleCache  # type: ignore[misc]
    app._shiori_build = "2026.12.25-shiori-v3"  # type: ignore[attr-defined]

    app_entry = Path(__file__).resolve().parent.parent / "streamlit_app.py"
    at = AppTest.from_file(app_entry, default_timeout=45)
    at.run()
    assert not list(at.exception), f"Hot-reload gagal: {list(at.exception)}"
    assert hasattr(sys.modules["app.core.cache"].Cache, "list_translated_novels")


def test_per_provider_rate_limiter_and_fast_model_ranking():
    import threading
    import time

    from app.providers import rank_models
    from app.translator.engine import RateLimiter

    # Per-provider limiter: request pertama ke gemini lalu langsung ke cloudflare & openrouter tidak boleh saling antre
    limiter = RateLimiter(rpm=6)  # 10 detik per provider jika global
    cancel = threading.Event()
    t0 = time.monotonic()
    limiter.wait(cancel, bucket="gemini")
    limiter.wait(cancel, bucket="cloudflare")
    limiter.wait(cancel, bucket="openrouter")
    elapsed = time.monotonic() - t0
    assert elapsed < 0.5, f"Rate limiter seharusnya per-provider, bukan menunggu global ({elapsed:.2f}s)"

    # Model besar/cepat (llama-3.3-70b, deepseek:free) harus di atas model lebih kecil (mistral-small-3.1-24b)
    models = [
        ModelInfo("cloudflare::@cf/mistralai/mistral-small-3.1-24b-instruct"),
        ModelInfo("cloudflare::@cf/meta/llama-3.3-70b-instruct-fp8-fast"),
        ModelInfo("openrouter::google/gemma-4-26b-a4b-it:free"),
        ModelInfo("openrouter::deepseek/deepseek-chat-v3:free"),
    ]
    ranked = rank_models(models)
    assert ranked.index("cloudflare::@cf/meta/llama-3.3-70b-instruct-fp8-fast") < ranked.index(
        "cloudflare::@cf/mistralai/mistral-small-3.1-24b-instruct"
    )
    assert ranked.index("openrouter::deepseek/deepseek-chat-v3:free") < ranked.index(
        "openrouter::google/gemma-4-26b-a4b-it:free"
    )


def test_gemini_httpx2_read_timeout_triggers_instant_fallback():
    """Pastikan httpx2.ReadTimeout dari SDK google-genai tertangkap sebagai TransientError dan langsung pindah model."""
    import httpx2

    from app.config import Settings
    from app.providers import UnifiedProvider
    from app.providers.base import TransientError
    from app.providers.gemini import GeminiProvider

    g_prov = GeminiProvider.__new__(GeminiProvider)
    with pytest.raises(TransientError):
        g_prov._wrap(lambda: (_ for _ in ()).throw(httpx2.ReadTimeout("The read operation timed out")))

    class TimeoutGemini(FakeProvider):
        name = "gemini"

        def list_models(self):
            return [ModelInfo("gemini-4-hydrogen")]

        def generate(self, model, system, prompt, json_mode=True, temperature=0.3):
            return g_prov._wrap(lambda: (_ for _ in ()).throw(httpx2.ReadTimeout("The read operation timed out")))

    class HealthyFallback(FakeProvider):
        name = "openrouter"

        def list_models(self):
            return [ModelInfo("deepseek/deepseek-chat-v3:free")]

    unified = UnifiedProvider(Settings(), sub_providers={"gemini": TimeoutGemini(), "openrouter": HealthyFallback()})
    tr = Translator(
        unified,
        "gemini::gemini-4-hydrogen",
        ["openrouter::deepseek/deepseek-chat-v3:free"],
        rpm=0,
    )
    out = tr.test_connection()
    assert out.startswith("[ID] ")
    assert tr.router.current == "openrouter::deepseek/deepseek-chat-v3:free"


def test_skip_gated_403_and_broken_models_automatically():
    """Pastikan model yang terkena 403 Model Agreement / AuthError / ProviderError langsung dilewati permanen."""
    from app.config import Settings
    from app.providers import UnifiedProvider
    from app.providers.base import AuthError, BlockedError, ProviderError

    class GatedCloudflare(FakeProvider):
        name = "cloudflare"

        def list_models(self):
            return [
                ModelInfo("@cf/meta/llama-3.2-11b-vision-instruct"),
                ModelInfo("@cf/broken/bad-request-model"),
            ]

        def generate(self, model, system, prompt, json_mode=True, temperature=0.3):
            self.calls.append(model)
            if "vision" in model:
                raise AuthError(
                    "Cloudflare (403): AiError: Model Agreement: Prior to using this model, you must submit 'agree'"
                )
            raise ProviderError("Cloudflare (400): unsupported parameter")

    class FlakyThenGoodProvider(FakeProvider):
        name = "gemini"

        def list_models(self):
            return [ModelInfo("gemini-empty"), ModelInfo("gemini-3.1-flash-lite")]

        def generate(self, model, system, prompt, json_mode=True, temperature=0.3):
            self.calls.append(model)
            if model == "gemini-empty":
                raise BlockedError("Respons kosong")
            return super().generate(model, system, prompt, json_mode=json_mode, temperature=temperature)

    cf = GatedCloudflare()
    gm = FlakyThenGoodProvider()
    unified = UnifiedProvider(Settings(), sub_providers={"cloudflare": cf, "gemini": gm})
    logs: list[str] = []
    tr = Translator(
        unified,
        "cloudflare::@cf/meta/llama-3.2-11b-vision-instruct",
        [
            "cloudflare::@cf/broken/bad-request-model",
            "gemini::gemini-empty",
            "gemini::gemini-3.1-flash-lite",
        ],
        rpm=0,
        log_fn=logs.append,
    )
    res = tr.test_connection()
    assert res.startswith("[ID] ")
    assert tr.router.current == "gemini::gemini-3.1-flash-lite"
    # Model 403 & 400 masuk daftar exhausted sehingga tidak akan pernah dipanggil ulang di chunk berikutnya
    assert "cloudflare::@cf/meta/llama-3.2-11b-vision-instruct" in tr.router.exhausted
    assert "cloudflare::@cf/broken/bad-request-model" in tr.router.exhausted
    assert any("butuh persetujuan lisensi (403)" in lg for lg in logs)

    # Panggilan ke-2 langsung memakai gemini-3.1-flash-lite tanpa menyentuh model Cloudflare yang bermasalah lagi
    cf.calls.clear()
    res2 = tr.test_connection()
    assert res2.startswith("[ID] ")
    assert cf.calls == []


def test_custom_api_table_detection_and_background_translation(tmp_path):
    """Verifikasi Tabel API AI kustom (provider apa pun) + terjemahan latar belakang yang tidak terputus."""
    from pathlib import Path
    import time

    from app.config import Settings
    from app.core.document import Block, Book, Chapter
    from app.providers import (
        PinnedModelProvider,
        _detect_custom_row_target,
        build_custom_unified_provider,
        normalize_custom_api_rows,
    )
    from app.translator.bg_job import BackgroundJobManager, BackgroundTranslationJob

    # 1) Verifikasi deteksi otomatis berbagai provider & Base URL kustom pada Tabel API AI
    rows = normalize_custom_api_rows(
        [
            {"active": True, "provider": "Groq", "api_key": "gsk_test123", "base_url": "", "model": "llama-3.3-70b"},
            {"active": True, "provider": "DeepSeek", "api_key": "sk-ds123", "base_url": "", "model": "deepseek-chat"},
            {"active": True, "provider": "AI Pribadi", "api_key": "secret", "base_url": "https://ai.example.com/v1", "model": "my-llm"},
            {"active": False, "provider": "Nonaktif", "api_key": "ignored", "base_url": "", "model": ""},
        ]
    )
    assert len(rows) == 3
    assert _detect_custom_row_target(rows[0]) == ("openai_compat", "https://api.groq.com/openai/v1", "Groq")
    assert _detect_custom_row_target(rows[1]) == ("openai_compat", "https://api.deepseek.com/v1", "DeepSeek")
    assert _detect_custom_row_target(rows[2]) == ("openai_compat", "https://ai.example.com/v1", "AI Pribadi")

    uni, pinned_ids = build_custom_unified_provider(rows, Settings())
    assert "groq::llama-3.3-70b" in pinned_ids
    assert "deepseek::deepseek-chat" in pinned_ids
    assert "aipribadi::my-llm" in pinned_ids

    # PinnedModelProvider tetap mengembalikan model manual meski endpoint /models gagal dihubungi
    class NoModelsListProvider(FakeProvider):
        def list_models(self):
            raise RuntimeError("Endpoint does not expose /v1/models")

    wrapped = PinnedModelProvider(NoModelsListProvider(), ["custom-model-v1"])
    listed = wrapped.list_models()
    assert [m.id for m in listed] == ["custom-model-v1"]

    # 2) Verifikasi BackgroundTranslationJob tetap berjalan sampai selesai & menyimpan ke Translated Novel
    class SlowFakeProvider(FakeProvider):
        def generate(self, model, system, prompt, json_mode=True, temperature=0.3):
            time.sleep(0.06)
            return super().generate(model, system, prompt, json_mode=json_mode, temperature=temperature)

    db_path = tmp_path / "bg.sqlite"
    out_dir = tmp_path / "out"
    lib_dir = tmp_path / "lib"
    out_dir.mkdir()
    lib_dir.mkdir()
    cache = Cache(db_path)

    book = Book(
        title="Petualangan Lintas Halaman Vol 1",
        author="Penulis",
        chapters=[
            Chapter(title="Bab 1", blocks=[Block("h", "Bab 1"), Block("p", "First paragraph.")]),
            Chapter(title="Bab 2", blocks=[Block("h", "Bab 2"), Block("p", "Second paragraph.")]),
        ],
    )
    src_dummy = tmp_path / "petualangan.txt"
    src_dummy.write_text("dummy", encoding="utf-8")

    tr = Translator(SlowFakeProvider(), "fake-a", cache=cache, rpm=0)
    mgr = BackgroundJobManager()
    job = BackgroundTranslationJob(
        book=book,
        book_key="bk_1",
        source_path=src_dummy,
        source_stem="Petualangan Lintas Halaman Vol 1",
        series_key="petualanganlintashalaman",
        series_name="Petualangan Lintas Halaman",
        glossary=[],
        opts=TranslateOptions(source_lang="en", chunk_tokens=500),
        translator=tr,
        formats=["pdf", "epub"],
        page_size="a5",
        bilingual=False,
        watermark="Akkira Novel TL",
        rpm=0,
        cache=cache,
        output_dir=out_dir,
        library_dir=lib_dir,
    )
    mgr.start_new(job)

    # Simulasi user berpindah ke halaman Translated Novel saat job masih aktif berjalan di background
    saw_active = False
    for _ in range(150):
        snap = mgr.current.snapshot()
        if snap["status"] in ("running", "building"):
            saw_active = True
        if snap["status"] == "done":
            break
        time.sleep(0.03)

    assert saw_active
    final_snap = mgr.current.snapshot()
    assert final_snap["status"] == "done"
    assert Path(final_snap["outputs"]["pdf"]).exists()
    assert Path(final_snap["outputs"]["epub"]).exists()
    saved_novels = cache.list_translated_novels()
    assert len(saved_novels) == 1
    assert saved_novels[0]["id"] == final_snap["saved_library_id"]
    cache.close()


def test_ui_four_menu_routing_setting_modal_and_eight_pagination():
    """Verifikasi 4 menu sidebar (Dashboard, Translate, Novel, Setting modal) & pagination maks 8 novel."""
    from pathlib import Path
    from streamlit.testing.v1 import AppTest

    from app.config import CACHE_PATH

    c = Cache(CACHE_PATH)
    total = len(c.list_translated_novels())
    c.close()

    app_entry = Path(__file__).resolve().parent.parent / "streamlit_app.py"
    at = AppTest.from_file(app_entry, default_timeout=45)
    at.run()
    assert not list(at.exception)

    # 1) Default di halaman Dashboard, 4 tombol sidebar tersedia
    assert at.session_state["active_page"] == "dashboard"
    for menu_key in ("menu_dashboard", "menu_translate", "menu_novel", "menu_setting"):
        assert at.button(key=menu_key) is not None

    # 2) Pindah ke Translate, lalu buka Setting modal -> tetap berada di halaman Translate tanpa pindah halaman
    at.button(key="menu_translate").click().run()
    assert not list(at.exception)
    assert at.session_state["active_page"] == "translate"

    at.button(key="menu_setting").click().run()
    assert not list(at.exception)
    assert at.session_state["active_page"] == "translate"
    assert at.button(key="btn_validate_api_key") is not None

    # 3) Pindah ke Novel -> pagination maks 8 per halaman + pencarian reset ke halaman 1
    at.button(key="menu_novel").click().run()
    assert not list(at.exception)
    assert at.session_state["active_page"] == "novel"

    if total > 8:
        assert at.button(key="lib_pg_next").disabled is False
        at.button(key="lib_pg_next").click().run()
        assert not list(at.exception)
        assert at.session_state["lib_page"] == 2
        assert at.session_state["_lib_nav_dir"] == "next"
        at.text_input(key="lib_search_input").set_value("Detektif").run()
        assert not list(at.exception)
        assert at.session_state["lib_page"] == 1
    elif total > 0:
        at.text_input(key="lib_search_input").set_value("Detektif").run()
        assert not list(at.exception)
        assert at.session_state["lib_page"] == 1


def test_chinese_novel_detection_gbk_chapters_volumes_and_prompts(tmp_path):
    """Pastikan novel bahasa China (UTF-8 maupun GB18030/GBK) terdeteksi 'zh', tidak tertukar dengan Jepang, dan bisa diterjemahkan."""
    from app.builders import build_output, extract_novel_title_and_volume
    from app.builders.common import extract_series_info
    from app.core.document import detect_language
    from app.translator import prompts

    zh_sample = (
        "楔子 陨落的天才\n\n"
        "“萧炎，斗之力，三段！级别：低级！”测验魔石碑之旁，一位中年男子看了一眼碑上所显示出来的信息，语气漠然地将之公布了出来。\n\n"
        "第一章 青云宗的试炼\n\n"
        "林动站在山巅之上，望着远方翻涌的云海，心中暗暗发誓一定要踏入筑基期。哈利・波特的名字也出现在古籍之中。\n\n"
        "番外 十年之后\n\n"
        "清风拂过竹林，师兄微笑着递来一杯清茶。\n"
    )
    ja_sample = "第一章 始まり\n\n「こんにちは」と彼女は静かに言った。探偵はもう、死んでいる。"

    assert detect_language(zh_sample) == "zh"
    assert detect_language(ja_sample) == "ja"

    # Uji file .txt ber-encoding GB18030 (umum pada file novel web China)
    gbk_txt = tmp_path / "青云仙途 第二卷.txt"
    gbk_txt.write_bytes(zh_sample.encode("gb18030"))
    book = load_book(gbk_txt)
    assert book.language == "zh"
    assert len(book.chapters) == 3
    assert book.chapters[0].title.startswith("楔子")
    assert book.chapters[1].title.startswith("第一章")
    assert book.chapters[2].title.startswith("番外")

    # Ekstraksi seri & nomor volume China ("第二卷" -> Volume 2, seri sama dengan "第一卷")
    sk1, _ = extract_series_info("青云仙途 第一卷")
    sk2, _ = extract_series_info("青云仙途 第二卷")
    assert sk1 == sk2 == "青云仙途"
    book.translated_title = "Jalan Abadi Qingyun"
    clean_t, vol = extract_novel_title_and_volume(book, source_name=gbk_txt.stem)
    assert clean_t == "Jalan Abadi Qingyun" and vol == "2"

    # Pastikan aturan entitas kanon & anti-Pinyin literal untuk nama Jepang/Barat ada di glossary_system (bukan diulang di tiap chunk)
    sys_tr = prompts.translate_system("zh", honorific="localize")
    sys_gl = prompts.glossary_system("zh")
    assert "bahasa Mandarin (China)" in sys_tr and "Tuan Muda" in sys_tr
    assert "希耶斯塔 -> Siesta" in sys_gl and "Xiasta" in sys_gl
    assert "希耶斯塔" not in sys_tr

    # Validasi satu textbox API Key (gagal bila kosong/invalid)
    from app.config import Settings
    from app.providers import verify_single_api_key
    from app.providers.base import AuthError

    with pytest.raises(AuthError):
        verify_single_api_key("", Settings())

    # Terjemahkan end-to-end ke PDF & EPUB
    tr = Translator(FakeProvider(), "fake-a", cache=Cache(tmp_path / "zh.sqlite"), rpm=0)
    stats = tr.translate_book(book, TranslateOptions(source_lang="zh", honorific="localize"))
    assert stats.failed_paragraphs == 0 and book.is_complete()
    out_pdf = build_output(book, tmp_path / "zh_out.pdf", "pdf")
    out_epub = build_output(book, tmp_path / "zh_out.epub", "epub")
    assert out_pdf.exists() and out_epub.exists()


def test_compact_line_format_partial_rescue_and_smart_cooldown():
    """Verifikasi format output ringkas @@id@@, penyelamatan parsial hemat token, smart cooldown, & filter model lambat."""
    from app.core.document import Block, Book, Chapter
    from app.providers import rank_models
    from app.translator.engine import ModelRouter, parse_translations

    # 1) Parser format @@id@@ hemat token (kebal tanda kutip dialog tanpa escape JSON)
    sample_raw = (
        '@@1@@ "Halo, Siesta!" seru Kimizuka.\n'
        '@@2@@ Gadis berambut perak itu hanya tersenyum tipis.\n'
        '@@S@@ Kimizuka menyapa Siesta.'
    )
    out, summary, confirmed = parse_translations(sample_raw)
    assert out["1"] == '"Halo, Siesta!" seru Kimizuka.'
    assert out["2"] == "Gadis berambut perak itu hanya tersenyum tipis."
    assert summary == "Kimizuka menyapa Siesta."
    assert confirmed == {"1", "2"}

    # 2) Penyelamatan parsial: model pertama terpotong di item ke-3 -> item 1 & 2 diselamatkan, retry HANYA kirim 2 item sisa!
    sent_batch_sizes: list[int] = []

    class TruncatingThenFastProvider(FakeProvider):
        def generate(self, model, system, prompt, json_mode=True, temperature=0.3):
            payload = json.loads(prompt)
            p_list = payload.get("p") or []
            sent_batch_sizes.append(len(p_list))
            if model == "slow-trunc":
                # Hanya item 1 dan 2 yang diikuti marker berikutnya; item 3 terpotong di tengah kalimat
                return "@@1@@ Kalimat satu beres.\n@@2@@ Kalimat dua beres.\n@@3@@ Kalimat tiga terpot"
            return "\n".join(f"@@{it['id']}@@ [OK] {it['text']}" for it in p_list) + "\n@@S@@ beres"

    tr = Translator(TruncatingThenFastProvider(), "slow-trunc", ["fast-good"], rpm=0)
    b = Book(
        title="",
        chapters=[
            Chapter(
                title="",
                translate_title=False,
                blocks=[
                    Block("p", "One"),
                    Block("p", "Two"),
                    Block("p", "Three"),
                    Block("p", "Four"),
                ],
            )
        ],
    )
    stats = tr.translate_book(b, TranslateOptions(source_lang="en"))
    assert stats.failed_paragraphs == 0
    # Batch pertama kirim 4 paragraf, batch kedua HANYA kirim 2 paragraf sisa (hemat 50% token!)
    assert sent_batch_sizes == [4, 2]
    assert [blk.translated for blk in b.chapters[0].blocks] == [
        "Kalimat satu beres.",
        "Kalimat dua beres.",
        "[OK] Three",
        "[OK] Four",
    ]

    # 3) Smart cooldown melewati model yang sedang masa jeda/lambat
    router = ModelRouter(FakeProvider(), "m1", ["m2", "m3"])
    assert router.rotate("m1", cooldown_sec=120.0, reason="lambat/timeout")
    assert router.current == "m2"
    assert router.rotate("m2", cooldown_sec=120.0, reason="sedang sibuk")
    assert router.current == "m3"
    # Saat m3 ikut pindah, m1 & m2 masih cooldown tetapi tidak membuat buntu (tetap pilih cooldown terdekat)
    assert router.rotate("m3", cooldown_sec=300.0)
    assert router.current in ("m1", "m2")

    # 4) Model lambat/eksperimental (~recursive/flint-latest, toolcall, clef) ditaruh paling belakang
    ranked = rank_models(
        [
            ModelInfo("openrouter::~recursive/flint-latest:free"),
            ModelInfo("openrouter::scaledown/toolcall:free"),
            ModelInfo("cloudflare::@cf/cloudflare/clef-2"),
            ModelInfo("openrouter::deepseek/deepseek-chat-v3:free"),
        ]
    )
    assert ranked[0] == "openrouter::deepseek/deepseek-chat-v3:free"


def test_additive_api_key_map_merge_and_provider_bound_routing():
    """Pastikan penyimpanan API bersifat additive per-provider, update hanya provider sama, dan model digabung beserta prefix [Provider]."""
    from app.config import Settings
    from app.providers import (
        UnifiedProvider,
        build_merged_unified_provider,
        normalize_provider_api_map,
        upsert_provider_api_map,
    )

    # 1) Tambah provider pertama (Groq), lalu tambah provider kedua (DeepSeek) -> keduanya tetap aktif (tidak overwrite)
    m0: dict = {}
    m1, pid1, existed1 = upsert_provider_api_map(
        m0, {"provider": "Groq", "api_key": "gsk_old_key", "base_url": "", "model": ""}
    )
    assert pid1 == "groq" and existed1 is False and set(m1.keys()) == {"groq"}

    m2, pid2, existed2 = upsert_provider_api_map(
        m1, {"provider": "DeepSeek", "api_key": "sk-ds-111", "base_url": "", "model": ""}
    )
    assert pid2 == "deepseek" and existed2 is False and set(m2.keys()) == {"groq", "deepseek"}
    assert m2["groq"]["api_key"] == "gsk_old_key"

    # 2) Masukkan key baru untuk provider yang sama (Groq) -> update key Groq saja, DeepSeek tetap utuh
    m3, pid3, existed3 = upsert_provider_api_map(
        m2, {"provider": "Groq", "api_key": "gsk_new_key", "base_url": "", "model": ""}
    )
    assert pid3 == "groq" and existed3 is True
    assert set(m3.keys()) == {"groq", "deepseek"}
    assert m3["groq"]["api_key"] == "gsk_new_key"
    assert m3["deepseek"]["api_key"] == "sk-ds-111"

    # Mendukung juga format dict ringkas {provider: api_key}
    norm_simple = normalize_provider_api_map({"groq": "gsk_abc", "openrouter": "sk-or-xyz"})
    assert set(norm_simple.keys()) == {"groq", "openrouter"}

    # 3) Penggabungan model dengan penanda "[Provider] ..." dan routing terikat ke provider masing-masing
    st_cfg = Settings(gemini_api_key="AIza_env_gemini_key")
    merged_uni, _ = build_merged_unified_provider(st_cfg, m3)
    assert set(merged_uni.providers.keys()) == {"gemini", "groq", "deepseek"}
    assert merged_uni.providers["groq"]._api_key == "gsk_new_key"  # type: ignore[attr-defined]
    assert merged_uni.providers["deepseek"]._api_key == "sk-ds-111"  # type: ignore[attr-defined]

    class KeyedFakeProvider(FakeProvider):
        def __init__(self, pname: str, key_tag: str, model_id: str):
            super().__init__()
            self.name = pname
            self.key_tag = key_tag
            self.model_id = model_id

        def list_models(self):
            return [ModelInfo(self.model_id)]

        def generate(self, model, system, prompt, json_mode=True, temperature=0.3):
            return f"@@1@@ [{self.key_tag}] {model}\n@@S@@ ok"

    uni_live = UnifiedProvider(
        Settings(),
        sub_providers={
            "gemini": KeyedFakeProvider("gemini", "KEY_GM", "gemini-3.5-flash"),
            "groq": KeyedFakeProvider("groq", "KEY_GQ", "llama-3.3-70b-versatile"),
        },
        custom_labels={"gemini": "Gemini", "groq": "Groq"},
    )
    all_models = uni_live.list_models()
    disp_names = {m.id: m.display_name for m in all_models}
    assert disp_names["gemini::gemini-3.5-flash"] == "[Gemini] gemini-3.5-flash"
    assert disp_names["groq::llama-3.3-70b-versatile"] == "[Groq] llama-3.3-70b-versatile"
    assert "[KEY_GM]" in uni_live.generate("gemini::gemini-3.5-flash", "", "hi")
    assert "[KEY_GQ]" in uni_live.generate("groq::llama-3.3-70b-versatile", "", "hi")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
