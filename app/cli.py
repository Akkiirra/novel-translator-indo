"""CLI: `python -m app.cli models | test | translate <file>`"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from app.builders import build_output, build_output_filename
from app.builders.common import DEFAULT_WATERMARK, extract_series_info
from app.config import CACHE_PATH, OUTPUT_DIR, load_settings
from app.core.cache import Cache
from app.parsers import load_book
from app.providers import PROVIDERS, ProviderError, get_provider, pick_auto_fallbacks, pick_default_model, rank_models
from app.translator.engine import TranslateOptions, Translator


def _provider(args, settings):
    return get_provider(args.provider or "auto", settings)


def _resolve_model(args, settings, provider) -> str:
    if args.model:
        return args.model
    models = provider.list_models()
    m = pick_default_model(models, settings.model)
    if not m:
        sys.exit("Tidak ada model yang tersedia untuk API key ini.")
    if settings.model and m != settings.model:
        print(f"⚠️ Model '{settings.model}' di .env tidak tersedia, memakai '{m}'.")
    return m


def cmd_models(args, settings):
    provider = _provider(args, settings)
    models = provider.list_models()
    default = pick_default_model(models, settings.model)
    print(f"Model tersedia untuk provider '{provider.name}' ({len(models)}):")
    for m in models:
        mark = " ← default" if m.id == default else ""
        print(f"  {m.id:45s} {m.display_name}{mark}")
    if settings.model and settings.model not in [m.id for m in models]:
        print(f"\n⚠️ MODEL='{settings.model}' di .env TIDAK ada di daftar (kemungkinan sudah dipensiunkan).")


def cmd_test(args, settings):
    provider = _provider(args, settings)
    models = provider.list_models()
    ranked = rank_models(models, settings.model)
    model = args.model or (ranked[0] if ranked else _resolve_model(args, settings, provider))
    fbs = settings.fallback_models or pick_auto_fallbacks(ranked, model)
    tr = Translator(provider, model, fbs, rpm=0, log_fn=print)
    print(f"Model: {tr.router.current}")
    print("Hasil: ", tr.test_connection())


def cmd_translate(args, settings):
    provider = _provider(args, settings)
    models = provider.list_models()
    ranked = rank_models(models, settings.model)
    model = args.model or (ranked[0] if ranked else _resolve_model(args, settings, provider))
    fbs = settings.fallback_models or pick_auto_fallbacks(ranked, model)
    cache = Cache(CACHE_PATH)
    tr = Translator(provider, model, fbs, cache=cache, rpm=args.rpm or settings.rpm, log_fn=print)

    def bar(done, total, msg):
        pct = done / total * 100 if total else 100
        print(f"\r[{pct:5.1f}%] {msg[:70]:70s}", end="", flush=True)

    src = Path(args.input)
    print(f"Membaca {src.name} …")
    book = load_book(src, ocr=tr.ocr_image if args.ocr else None, progress=bar)
    print()
    for w in book.warnings:
        print("⚠️", w)
    lang = args.lang or (book.language if book.language != "unknown" else "en")
    print(f"Judul: {book.title} | Bahasa: {lang} | Bab: {len(book.chapters)} | Karakter: {book.char_count():,}")

    series_key, series_name = extract_series_info(book.title, book.author, src.stem)
    glossary, gl_origin = cache.get_glossary(book.fingerprint, series_key)
    if args.glossary and args.glossary != "auto":
        glossary = json.loads(Path(args.glossary).read_text(encoding="utf-8"))
        glossary = cache.save_glossary(book.fingerprint, glossary, series_key=series_key, overwrite_series=True)
    elif args.glossary == "auto":
        if gl_origin == "series" and glossary:
            print(f"♻️ Memakai glosarium seri '{series_name}' ({len(glossary)} istilah dari volume sebelumnya).")
        else:
            built = tr.build_glossary(book, lang, progress=bar, existing=glossary)
            print()
            glossary = cache.save_glossary(book.fingerprint, built, series_key=series_key, overwrite_series=False)
            gpath = OUTPUT_DIR / f"{src.stem}.glossary.json"
            gpath.write_text(json.dumps(glossary, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"Glosarium ({len(glossary)} entri) disimpan di {gpath} & bank seri '{series_name}'.")
    elif glossary:
        print(f"♻️ Otomatis memuat glosarium '{series_name}' ({len(glossary)} istilah).")

    opts = TranslateOptions(source_lang=lang, honorific=args.honorific, style_notes=args.style or "",
                            chunk_tokens=settings.chunk_tokens, concurrency=args.concurrency or settings.concurrency,
                            use_cache=not args.fresh, series_key=series_key)
    stats = tr.translate_book(book, opts, glossary, progress=bar)
    print(f"\nSelesai. Request: {stats.requests}, dari cache: {stats.cached}, paragraf gagal: {stats.failed_paragraphs}")

    fmts = [f.strip() for f in args.format.split(",") if f.strip()]
    for fmt in fmts:
        if args.output and len(fmts) == 1:
            out = Path(args.output)
        else:
            out = OUTPUT_DIR / build_output_filename(book, fmt, source_name=src.stem, watermark=args.watermark)
        build_output(book, out, fmt, bilingual=args.bilingual, page_size=args.page_size, watermark=args.watermark)
        print(f"✅ {fmt.upper()}: {out}")


def main(argv=None):
    logging.basicConfig(level=logging.WARNING)
    settings = load_settings()
    p = argparse.ArgumentParser(prog="novel-translator", description="Penerjemah novel JP/ZH/EN → Indonesia")
    p.add_argument("--provider", choices=list(PROVIDERS))
    p.add_argument("--model", help="Nama model (default: dari .env / otomatis dari daftar)")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("models", help="Tampilkan model yang tersedia untuk API key kamu")
    sub.add_parser("test", help="Tes koneksi dengan menerjemahkan satu kalimat")

    t = sub.add_parser("translate", help="Terjemahkan file novel")
    t.add_argument("input")
    t.add_argument("-o", "--output")
    t.add_argument("-f", "--format", default="epub", help="epub, pdf, atau epub,pdf")
    t.add_argument("--lang", choices=["ja", "zh", "en"], help="Paksa bahasa sumber")
    t.add_argument("--glossary", help="'auto' atau path file JSON glosarium")
    t.add_argument("--honorific", choices=["keep", "localize"], default="keep")
    t.add_argument("--style", help="Catatan gaya tambahan")
    t.add_argument("--ocr", action="store_true", help="OCR halaman PDF hasil scan memakai AI")
    t.add_argument("--bilingual", action="store_true", help="Sertakan teks asli di bawah terjemahan")
    t.add_argument("--page-size", default="a5", choices=["a5", "a4", "b6", "letter"])
    t.add_argument("--watermark", default=DEFAULT_WATERMARK, help="Teks watermark/header-footer (kosongkan '' untuk polos)")
    t.add_argument("--rpm", type=int)
    t.add_argument("--concurrency", type=int)
    t.add_argument("--fresh", action="store_true", help="Abaikan cache, terjemahkan ulang")

    args = p.parse_args(argv)
    try:
        {"models": cmd_models, "test": cmd_test, "translate": cmd_translate}[args.cmd](args, settings)
    except ProviderError as e:
        sys.exit(f"\n❌ {type(e).__name__}: {e}")
    except KeyboardInterrupt:
        sys.exit("\nDihentikan. Progres tersimpan di cache — jalankan ulang perintah yang sama untuk melanjutkan.")


if __name__ == "__main__":
    main()
