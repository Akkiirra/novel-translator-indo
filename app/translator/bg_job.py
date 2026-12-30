"""Manajer proses terjemahan latar belakang agar tetap berjalan mulus saat berpindah halaman UI."""
from __future__ import annotations

from pathlib import Path
import threading
import time
import uuid

from app.builders import (
    build_output,
    build_output_filename,
    extract_novel_title_and_volume,
)
from app.core.cache import Cache
from app.core.document import Book
from app.providers.base import ProviderError
from app.translator.engine import TranslateOptions, TranslationCancelled, Translator


def fmt_duration(seconds: float) -> str:
    sec = max(0, int(round(seconds)))
    if sec < 60:
        return f"{sec} dtk"
    mins, rem = divmod(sec, 60)
    if mins < 60:
        return f"{mins} mnt {rem} dtk" if rem else f"{mins} mnt"
    hrs, mins = divmod(mins, 60)
    return f"{hrs} jam {mins} mnt"


class BackgroundTranslationJob:
    """Satu tugas terjemahan buku yang berjalan di thread daemon terpisah dari siklus rerun halaman."""

    def __init__(
        self,
        *,
        book: Book,
        book_key: str,
        source_path: Path,
        source_stem: str,
        series_key: str,
        series_name: str,
        glossary: list[dict],
        opts: TranslateOptions,
        translator: Translator,
        formats: list[str],
        page_size: str,
        bilingual: bool,
        watermark: str,
        rpm: int,
        cache: Cache,
        output_dir: Path,
        library_dir: Path,
    ):
        self.job_id = uuid.uuid4().hex[:12]
        self.book = book
        self.book_key = book_key
        self.source_path = source_path
        self.source_stem = source_stem
        self.series_key = series_key
        self.series_name = series_name
        self.glossary = list(glossary or [])
        self.opts = opts
        self.translator = translator
        self.formats = list(formats)
        self.page_size = page_size
        self.bilingual = bilingual
        self.watermark = watermark
        self.rpm = int(rpm)
        self.cache = cache
        self.output_dir = output_dir
        self.library_dir = library_dir

        self._lock = threading.Lock()
        self.status = "running"  # running | building | done | paused | error
        self.done = 0
        self.total = 0
        self.msg = "Menyiapkan terjemahan…"
        self.t0 = time.time()
        self.last_t = self.t0
        self.last_done = 0
        self.live_steps = 0
        self.live_time = 0.0
        self.logs: list[str] = []
        self.outputs: dict[str, Path] = {}
        self.saved_library_id: str | None = None
        self.last_stats: dict | None = None
        self.error_title = ""
        self.error_msg = ""
        self.unseen_completion = False
        self._thread: threading.Thread | None = None

    def append_log(self, msg: str) -> None:
        line = f"{time.strftime('%H:%M:%S')}  {msg}"
        with self._lock:
            self.logs.append(line)

    def _on_progress(self, done: int, total: int, msg: str) -> None:
        now = time.time()
        with self._lock:
            tot = max(int(total), 1)
            dn = max(0, min(int(done), tot))
            dd = dn - self.last_done
            dt = now - self.last_t
            if dd > 0:
                if dt > 0.35:
                    self.live_steps += dd
                    self.live_time += dt
                self.last_done = dn
                self.last_t = now
            self.done = dn
            self.total = tot
            self.msg = msg

    def start(self) -> None:
        self.translator.log_fn = self.append_log
        if self.glossary:
            self.append_log(f"♻ Glosarium aktif · {len(self.glossary)} istilah")
        self._thread = threading.Thread(
            target=self._worker,
            name=f"akkira-bg-tl-{self.job_id}",
            daemon=True,
        )
        self._thread.start()

    def cancel(self) -> None:
        self.translator.cancel()

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self.status in ("running", "building")

    def snapshot(self) -> dict:
        now = time.time()
        base_step_sec = max(8.0, 60.0 / max(self.rpm, 1)) if self.rpm else 8.0
        with self._lock:
            st = self.status
            dn = self.done
            tot = self.total
            msg = self.msg
            logs_copy = list(self.logs)
            outs_copy = dict(self.outputs)
            stats_copy = dict(self.last_stats) if self.last_stats else None
            err_title = self.error_title
            err_msg = self.error_msg
            saved_id = self.saved_library_id

            if tot > 0:
                ratio = max(0.0, min(1.0, dn / tot))
                pct = int(round(ratio * 100))
                rem = max(0, tot - dn)
                if self.live_steps >= 2:
                    avg_sec = self.live_time / self.live_steps
                elif self.live_steps == 1:
                    avg_sec = 0.65 * self.live_time + 0.35 * base_step_sec
                else:
                    avg_sec = base_step_sec
                eta_sec = max(1.0, rem * avg_sec)
            else:
                ratio = 0.0
                pct = 0
                eta_sec = 0.0
            elapsed_sec = now - self.t0

        try:
            active_mod = self.translator.router.current
        except Exception:  # noqa: BLE001
            active_mod = ""

        return {
            "job_id": self.job_id,
            "status": st,
            "done": dn,
            "total": tot,
            "ratio": ratio,
            "pct": pct,
            "msg": msg,
            "eta_sec": eta_sec,
            "eta_clock": time.strftime("%H:%M", time.localtime(now + eta_sec)) if eta_sec > 0 else "",
            "elapsed_str": fmt_duration(elapsed_sec),
            "active_model": active_mod,
            "logs": logs_copy,
            "outputs": outs_copy,
            "last_stats": stats_copy,
            "saved_library_id": saved_id,
            "error_title": err_title,
            "error_msg": err_msg,
            "book_title": self.book.translated_title or self.book.title,
        }

    def consume_completion_flag(self) -> bool:
        with self._lock:
            if self.unseen_completion:
                self.unseen_completion = False
                return True
            return False

    def _worker(self) -> None:
        try:
            stats = self.translator.translate_book(
                self.book,
                self.opts,
                self.glossary,
                progress=self._on_progress,
            )
            with self._lock:
                self.status = "building"
                self.msg = "Menyusun file PDF / EPUB…"

            _, det_vol = extract_novel_title_and_volume(self.book, source_name=self.source_stem)
            self.book.volume = det_vol
            built: dict[str, Path] = {}
            for fmt in self.formats:
                with self._lock:
                    self.msg = f"Menyusun file {fmt.upper()}…"
                fname = build_output_filename(
                    self.book,
                    fmt,
                    source_name=self.source_stem,
                    watermark=self.watermark,
                )
                out = self.output_dir / fname
                build_output(
                    self.book,
                    out,
                    fmt,
                    bilingual=self.bilingual,
                    page_size=self.page_size,
                    watermark=self.watermark,
                )
                built[fmt] = out

            saved_id: str | None = None
            is_comp = self.book.is_complete()
            if is_comp:
                with self._lock:
                    self.msg = "Menyimpan ke Translated Novel…"
                rec = self.cache.save_translated_novel(
                    self.book,
                    library_dir=self.library_dir,
                    source_name=self.source_stem,
                    page_size=self.page_size,
                    bilingual=self.bilingual,
                    watermark=self.watermark,
                    prebuilt_pdf=built.get("pdf"),
                )
                saved_id = rec["id"]

            elapsed = fmt_duration(time.time() - self.t0)
            with self._lock:
                self.outputs = built
                self.saved_library_id = saved_id
                self.last_stats = {
                    "chunks": stats.chunks_total,
                    "requests": stats.requests,
                    "cached": stats.cached,
                    "failed": stats.failed_paragraphs,
                    "elapsed": elapsed,
                    "page_size": self.page_size.upper(),
                    "saved_to_library": is_comp,
                }
                self.done = max(self.done, self.total)
                self.msg = "Terjemahan selesai"
                self.unseen_completion = True
                self.status = "done"
        except TranslationCancelled:
            with self._lock:
                self.status = "paused"
                self.msg = "Terjemahan dijeda sementara"
        except ProviderError as e:
            with self._lock:
                self.status = "error"
                self.error_title = "Server AI sedang tidak dapat dihubungi"
                self.error_msg = (
                    f"{e}\n\nProgres sudah aman tersimpan di cache — klik **Lanjutkan terjemahan** "
                    "kapan saja untuk meneruskan dari bagian terakhir."
                )
        except Exception as e:  # noqa: BLE001
            with self._lock:
                self.status = "error"
                self.error_title = "Terjadi gangguan jaringan / koneksi AI"
                self.error_msg = (
                    f"{type(e).__name__}: {e}\n\nProgres sudah aman tersimpan di cache — klik "
                    "**Lanjutkan terjemahan** untuk meneruskan dari bagian terakhir."
                )


class BackgroundJobManager:
    """Penyimpan singleton job aktif agar tahan terhadap perpindahan menu dan hot-reload."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._job: BackgroundTranslationJob | None = None

    @property
    def current(self) -> BackgroundTranslationJob | None:
        with self._lock:
            return self._job

    def start_new(self, job: BackgroundTranslationJob) -> BackgroundTranslationJob:
        with self._lock:
            if self._job is not None and self._job.is_active:
                self._job.cancel()
            self._job = job
        job.start()
        return job

    def clear_if_book_changed(self, book_key: str) -> None:
        with self._lock:
            if self._job is not None and not self._job.is_active and self._job.book_key != book_key:
                self._job = None
