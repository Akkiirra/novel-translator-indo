"""Cache SQLite: hasil terjemahan per chunk, OCR, glosarium seri, dan katalog Translated Novel."""
from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import sqlite3
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

import fitz

from app.builders import build_output
from app.builders.common import (
    DEFAULT_WATERMARK,
    build_library_filename,
    extract_novel_title_and_volume,
    extract_series_info,
    format_indonesian_date,
)
from app.core.document import Block, Book, Chapter


def _extract_raw_cover(book: Book) -> bytes | None:
    """Ambil bytes cover dari cover buku atau halaman sampul pertama; kembalikan None bila buku tanpa cover."""
    if book.cover and book.cover in book.images:
        return book.images[book.cover]
    if book.chapters:
        ch0 = book.chapters[0]
        has_para = any(b.kind == "p" and (b.translated or b.text).strip() for b in ch0.blocks)
        if not has_para:
            for b in ch0.blocks:
                if b.kind == "img" and b.src in book.images:
                    return book.images[b.src]
    return None


def _make_cover_thumbnail(raw: bytes, max_dim: int = 520, quality: int = 85) -> tuple[bytes, str] | tuple[None, str]:
    """Kompres sampul ke JPEG ringan untuk ditampilkan di grid card Translated Novel."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(raw)) as im:
            has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
            if has_alpha:
                bg = Image.new("RGB", im.size, (255, 253, 248))
                rgba = im.convert("RGBA")
                bg.paste(rgba, mask=rgba.split()[3])
                im = bg
            else:
                im = im.convert("RGB")
            w, h = im.size
            if max(w, h) > max_dim:
                scale = max_dim / max(w, h)
                im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=quality, optimize=True)
            return buf.getvalue(), "image/jpeg"
    except Exception:  # noqa: BLE001
        try:
            pix = fitz.Pixmap(raw)
            if pix.alpha:
                pix = fitz.Pixmap(fitz.csRGB, pix)
            return pix.tobytes("jpg", jpg_quality=quality), "image/jpeg"
        except Exception:  # noqa: BLE001
            return None, ""


def _serialize_book_to_dir(book: Book, images_dir: Path) -> str:
    """Simpan struktur lengkap buku + hasil terjemahan/edit ke JSON dan aset gambar ke folder lokal."""
    if images_dir.exists():
        shutil.rmtree(images_dir, ignore_errors=True)
    images_dir.mkdir(parents=True, exist_ok=True)

    image_map: dict[str, str] = {}
    for idx, (src_name, raw_bytes) in enumerate(book.images.items()):
        ext = Path(src_name).suffix.lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif"):
            ext = ".bin"
        disk_name = f"img_{idx:04d}{ext}"
        (images_dir / disk_name).write_bytes(raw_bytes)
        image_map[src_name] = disk_name

    payload = {
        "title": book.title,
        "author": book.author,
        "language": book.language,
        "cover": book.cover,
        "fingerprint": book.fingerprint,
        "translated_title": book.translated_title,
        "volume": book.volume,
        "warnings": list(book.warnings),
        "image_map": image_map,
        "chapters": [
            {
                "title": ch.title,
                "translated_title": ch.translated_title,
                "translate_title": ch.translate_title,
                "blocks": [
                    {
                        "kind": b.kind,
                        "text": b.text,
                        "src": b.src,
                        "level": b.level,
                        "translated": b.translated,
                        "anchor": b.anchor,
                        "href": b.href,
                    }
                    for b in ch.blocks
                ],
            }
            for ch in book.chapters
        ],
    }
    return json.dumps(payload, ensure_ascii=False)


def _deserialize_book_from_dir(book_json: str, images_dir: Path) -> Book:
    data = json.loads(book_json)
    images: dict[str, bytes] = {}
    for src_name, disk_name in (data.get("image_map") or {}).items():
        fp = images_dir / disk_name
        if fp.exists():
            images[src_name] = fp.read_bytes()

    chapters: list[Chapter] = []
    for ch_d in data.get("chapters") or []:
        blocks = [
            Block(
                kind=b_d.get("kind", "p"),
                text=b_d.get("text", ""),
                src=b_d.get("src", ""),
                level=int(b_d.get("level", 1)),
                translated=b_d.get("translated"),
                anchor=b_d.get("anchor", ""),
                href=b_d.get("href", ""),
            )
            for b_d in (ch_d.get("blocks") or [])
        ]
        chapters.append(
            Chapter(
                title=ch_d.get("title", ""),
                blocks=blocks,
                translated_title=ch_d.get("translated_title"),
                translate_title=bool(ch_d.get("translate_title", True)),
            )
        )

    return Book(
        title=data.get("title", "Novel"),
        author=data.get("author", ""),
        language=data.get("language", "unknown"),
        chapters=chapters,
        images=images,
        cover=data.get("cover"),
        fingerprint=data.get("fingerprint", ""),
        translated_title=data.get("translated_title"),
        volume=data.get("volume", ""),
        warnings=list(data.get("warnings") or []),
    )


def _validate_exported_file(path: Path, fmt: str) -> int:
    """Validasi file unduhan tidak kosong/rusak; kembalikan jumlah halaman untuk PDF atau jumlah bab XHTML untuk EPUB."""
    if not path.exists() or path.stat().st_size <= 0:
        raise RuntimeError(f"File {fmt.upper()} gagal dibuat atau kosong.")
    fmt_low = fmt.lower().lstrip(".")
    if fmt_low == "pdf":
        doc = fitz.open(str(path))
        try:
            n_pages = doc.page_count
        finally:
            doc.close()
        if n_pages < 1:
            raise RuntimeError("File PDF hasil terjemahan tidak memiliki halaman yang valid.")
        return n_pages
    if fmt_low == "epub":
        if not zipfile.is_zipfile(path):
            raise RuntimeError("File EPUB tidak valid (struktur arsip rusak).")
        with zipfile.ZipFile(path, "r") as zf:
            names = zf.namelist()
            if "META-INF/container.xml" not in names:
                raise RuntimeError("File EPUB tidak memiliki metadata container yang valid.")
            xhtml_count = sum(1 for n in names if n.endswith((".xhtml", ".html")))
            if xhtml_count < 1:
                raise RuntimeError("File EPUB tidak memiliki bab terjemahan.")
            return xhtml_count
    raise ValueError(f"Format unduhan tidak didukung: {fmt}")


class Cache:
    def __init__(self, path: Path | str):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), timeout=30.0, check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS kv ("
                "key TEXT PRIMARY KEY, value TEXT NOT NULL, model TEXT, created REAL)"
            )
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS translated_novels ("
                "id TEXT PRIMARY KEY, "
                "dedup_key TEXT UNIQUE NOT NULL, "
                "series_vol_key TEXT NOT NULL DEFAULT '', "
                "title TEXT NOT NULL, "
                "volume TEXT NOT NULL, "
                "author TEXT NOT NULL DEFAULT '', "
                "cover_blob BLOB, "
                "cover_mime TEXT NOT NULL DEFAULT '', "
                "total_pages INTEGER NOT NULL, "
                "translated_at REAL NOT NULL, "
                "page_size TEXT NOT NULL DEFAULT 'a5', "
                "bilingual INTEGER NOT NULL DEFAULT 0, "
                "watermark TEXT NOT NULL DEFAULT 'Akkira Novel TL', "
                "book_json TEXT NOT NULL, "
                "images_dir TEXT NOT NULL DEFAULT ''"
                ")"
            )
            self._conn.commit()

    @staticmethod
    def make_key(*parts: Any) -> str:
        raw = json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def get(self, key: str) -> Any | None:
        with self._lock:
            row = self._conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def set(self, key: str, value: Any, model: str = "") -> None:
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO kv (key, value, model, created) VALUES (?,?,?,?)",
                (key, json.dumps(value, ensure_ascii=False), model, time.time()),
            )
            self._conn.commit()

    @staticmethod
    def merge_glossaries(base: list[dict], extra: list[dict], overwrite: bool = False) -> list[dict]:
        merged: dict[str, dict] = {}
        for item in base or []:
            if not isinstance(item, dict):
                continue
            src = str(item.get("source") or "").strip()
            if src:
                merged[src] = {
                    "source": src,
                    "target": str(item.get("target") or src).strip() or src,
                    "type": str(item.get("type") or "").strip(),
                    "note": str(item.get("note") or "").strip(),
                }
        for item in extra or []:
            if not isinstance(item, dict):
                continue
            src = str(item.get("source") or "").strip()
            if not src:
                continue
            norm_item = {
                "source": src,
                "target": str(item.get("target") or src).strip() or src,
                "type": str(item.get("type") or "").strip(),
                "note": str(item.get("note") or "").strip(),
            }
            if src not in merged or overwrite:
                merged[src] = norm_item
            else:
                if not merged[src]["type"] and norm_item["type"]:
                    merged[src]["type"] = norm_item["type"]
                if not merged[src]["note"] and norm_item["note"]:
                    merged[src]["note"] = norm_item["note"]
        return list(merged.values())

    def get_glossary(self, fingerprint: str, series_key: str = "") -> tuple[list[dict], str]:
        """Ambil glosarium buku ini; bila belum ada, otomatis ambil dari glosarium seri novel yang sama."""
        b_gl = self.get(self.make_key("glossary", fingerprint)) if fingerprint else None
        s_gl = self.get(self.make_key("glossary-series", series_key)) if series_key else None
        if b_gl and s_gl:
            return self.merge_glossaries(b_gl, s_gl, overwrite=False), "book"
        if s_gl:
            return list(s_gl), "series"
        if b_gl:
            if series_key:
                self.set(self.make_key("glossary-series", series_key), b_gl)
            return list(b_gl), "book"
        return [], ""

    def save_glossary(
        self,
        fingerprint: str,
        entries: list[dict],
        series_key: str = "",
        overwrite_series: bool = False,
    ) -> list[dict]:
        """Simpan glosarium untuk file ini sekaligus perbarui bank glosarium seri novel yang sama."""
        clean = self.merge_glossaries([], entries, overwrite=True)
        if fingerprint:
            self.set(self.make_key("glossary", fingerprint), clean)
        if series_key:
            prev_s = self.get(self.make_key("glossary-series", series_key)) or []
            merged_s = self.merge_glossaries(prev_s, clean, overwrite=overwrite_series)
            self.set(self.make_key("glossary-series", series_key), merged_s)
            return merged_s
        return clean

    # ------------------------------------------------- Translated Novel Library
    @staticmethod
    def _row_to_meta(row: tuple) -> dict:
        ts = float(row[9])
        return {
            "id": row[0],
            "dedup_key": row[1],
            "series_vol_key": row[2],
            "title": row[3],
            "volume": row[4],
            "author": row[5],
            "cover_blob": row[6],
            "cover_mime": row[7],
            "total_pages": int(row[8]),
            "translated_at": ts,
            "translated_date_id": format_indonesian_date(ts),
            "page_size": row[10],
            "bilingual": bool(row[11]),
            "watermark": row[12],
            "images_dir": row[13],
        }

    def save_translated_novel(
        self,
        book: Book,
        *,
        library_dir: Path | str,
        source_name: str = "",
        page_size: str = "a5",
        bilingual: bool = False,
        watermark: str = DEFAULT_WATERMARK,
        translated_at: float | None = None,
        novel_id: str | None = None,
        prebuilt_pdf: Path | str | None = None,
    ) -> dict:
        """Simpan atau perbarui novel yang sudah 100% diterjemahkan ke Translated Novel (tanpa duplikat)."""
        clean_title, volume = extract_novel_title_and_volume(book, source_name=source_name)
        book.volume = volume

        norm_title = re.sub(r"[^0-9a-z\u3040-\u30ff\u3400-\u9fff]+", "", clean_title.lower()) or "novel"
        norm_vol = re.sub(r"[^0-9a-z.]+", "", volume.lower()) or "1"
        dedup_key = f"{norm_title}::vol::{norm_vol}"
        s_key, _ = extract_series_info(book.title, book.author, source_name)
        series_vol_key = f"{s_key}::vol::{norm_vol}" if s_key else ""

        with self._lock:
            existing_id: str | None = None
            if novel_id:
                r = self._conn.execute("SELECT id FROM translated_novels WHERE id=?", (novel_id,)).fetchone()
                if r:
                    existing_id = r[0]
            if not existing_id:
                r = self._conn.execute("SELECT id FROM translated_novels WHERE dedup_key=?", (dedup_key,)).fetchone()
                if r:
                    existing_id = r[0]
            if not existing_id and series_vol_key:
                r = self._conn.execute(
                    "SELECT id FROM translated_novels WHERE series_vol_key=?",
                    (series_vol_key,),
                ).fetchone()
                if r:
                    existing_id = r[0]

        rec_id = existing_id or hashlib.sha1(dedup_key.encode("utf-8")).hexdigest()[:16]
        rec_dir = Path(library_dir) / rec_id
        rec_dir.mkdir(parents=True, exist_ok=True)
        for old_export in rec_dir.glob("*"):
            if old_export.is_file() and old_export.suffix.lower() in (".pdf", ".epub"):
                old_export.unlink(missing_ok=True)

        images_dir = rec_dir / "images"
        book_json = _serialize_book_to_dir(book, images_dir)

        raw_cover = _extract_raw_cover(book)
        cover_blob: bytes | None = None
        cover_mime = ""
        if raw_cover:
            cover_blob, cover_mime = _make_cover_thumbnail(raw_cover)

        pdf_fname = build_library_filename(clean_title, volume, "pdf")
        lib_pdf = rec_dir / pdf_fname
        if prebuilt_pdf and Path(prebuilt_pdf).exists() and Path(prebuilt_pdf).stat().st_size > 0:
            shutil.copy2(Path(prebuilt_pdf), lib_pdf)
        else:
            build_output(
                book,
                lib_pdf,
                "pdf",
                page_size=page_size,
                bilingual=bilingual,
                watermark=watermark,
            )
        total_pages = _validate_exported_file(lib_pdf, "pdf")
        ts = float(translated_at) if translated_at is not None else time.time()

        with self._lock:
            # Bila judul berubah sehingga bertabrakan dengan baris lain, hapus baris duplikat sebelum upsert id utama
            self._conn.execute(
                "DELETE FROM translated_novels WHERE dedup_key=? AND id<>?",
                (dedup_key, rec_id),
            )
            self._conn.execute(
                "INSERT OR REPLACE INTO translated_novels ("
                "id, dedup_key, series_vol_key, title, volume, author, cover_blob, cover_mime, "
                "total_pages, translated_at, page_size, bilingual, watermark, book_json, images_dir"
                ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    rec_id,
                    dedup_key,
                    series_vol_key,
                    clean_title,
                    volume,
                    book.author or "",
                    cover_blob,
                    cover_mime,
                    int(total_pages),
                    ts,
                    page_size,
                    1 if bilingual else 0,
                    watermark,
                    book_json,
                    str(images_dir),
                ),
            )
            self._conn.commit()
        return self.get_translated_novel(rec_id)  # type: ignore[return-value]

    def list_translated_novels(self) -> list[dict]:
        cols = (
            "id, dedup_key, series_vol_key, title, volume, author, cover_blob, cover_mime, "
            "total_pages, translated_at, page_size, bilingual, watermark, images_dir"
        )
        with self._lock:
            rows = self._conn.execute(
                f"SELECT {cols} FROM translated_novels ORDER BY translated_at DESC, title ASC"
            ).fetchall()
        return [self._row_to_meta(r) for r in rows]

    def get_translated_novel(self, novel_id: str) -> dict | None:
        cols = (
            "id, dedup_key, series_vol_key, title, volume, author, cover_blob, cover_mime, "
            "total_pages, translated_at, page_size, bilingual, watermark, images_dir"
        )
        with self._lock:
            row = self._conn.execute(f"SELECT {cols} FROM translated_novels WHERE id=?", (novel_id,)).fetchone()
        return self._row_to_meta(row) if row else None

    def load_translated_book(self, novel_id: str) -> Book | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT book_json, images_dir, volume FROM translated_novels WHERE id=?",
                (novel_id,),
            ).fetchone()
        if not row:
            return None
        book = _deserialize_book_from_dir(row[0], Path(row[1]))
        if not book.volume:
            book.volume = row[2] or "1"
        return book

    def export_library_file(self, novel_id: str, fmt: str, library_dir: Path | str) -> Path:
        """Buat/ambil file unduhan `Judul-Novel-Vol-X.<pdf|epub>` yang tervalidasi dari Translated Novel."""
        fmt_low = fmt.lower().lstrip(".")
        if fmt_low not in ("pdf", "epub"):
            raise RuntimeError(f"Format unduhan '{fmt}' tidak didukung. Pilih PDF atau EPUB.")
        meta = self.get_translated_novel(novel_id)
        if not meta:
            raise RuntimeError("Data novel terjemahan tidak ditemukan di penyimpanan.")

        rec_dir = Path(library_dir) / novel_id
        rec_dir.mkdir(parents=True, exist_ok=True)
        out_path = rec_dir / build_library_filename(meta["title"], meta["volume"], fmt_low)

        if out_path.exists() and out_path.stat().st_size > 0 and out_path.stat().st_mtime >= meta["translated_at"] - 2.0:
            try:
                _validate_exported_file(out_path, fmt_low)
                return out_path
            except Exception:  # noqa: BLE001
                out_path.unlink(missing_ok=True)

        book = self.load_translated_book(novel_id)
        if not book:
            raise RuntimeError("Isi terjemahan novel tidak dapat dimuat dari penyimpanan.")
        book.volume = meta["volume"]

        try:
            build_output(
                book,
                out_path,
                fmt_low,
                page_size=meta["page_size"],
                bilingual=meta["bilingual"],
                watermark=meta["watermark"],
            )
            _validate_exported_file(out_path, fmt_low)
        except Exception as e:  # noqa: BLE001
            out_path.unlink(missing_ok=True)
            raise RuntimeError(f"Gagal membuat file {fmt_low.upper()}: {e}") from e
        return out_path

    def close(self) -> None:
        with self._lock:
            self._conn.close()
