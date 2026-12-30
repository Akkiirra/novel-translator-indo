# Akkira Novel TL — Penerjemah Novel JP / ZH / EN → Indonesia

Aplikasi Streamlit (plus CLI) untuk menerjemahkan light novel/webnovel berbahasa **Jepang, Mandarin, dan Inggris** ke **Bahasa Indonesia** memakai AI.

> [!WARNING]
> **Disclaimer penting.** Seluruh hasil terjemahan dibuat oleh AI. Hasilnya **tetap berpotensi mengandung kesalahan terjemahan, nuansa/konteks yang kurang tepat, serta salah penulisan nama tokoh atau istilah**. Selalu periksa ulang (terutama nama, istilah, dan dialog penting) sebelum dibaca atau dibagikan. Gunakan hanya pada novel yang kamu berhak olah, dan hormati hak cipta.

## Fitur Utama
- **Input:** EPUB, PDF (teks, atau hasil scan dengan OCR AI), TXT, MD, DOCX. Bahasa sumber (JP/ZH/EN) terdeteksi otomatis.
- **Output:** PDF (ukuran A5/A4/B6/Letter, ramah HP, cover, daftar isi, ilustrasi penuh), EPUB, dan TXT. Opsi bilingual.
- **Multi-provider AI:** Gemini, OpenAI/kompatibel OpenAI (Groq, DeepSeek, Mistral, xAI, dll.), OpenRouter, Cloudflare Workers AI, Ollama. Daftar model diambil langsung dari API.
- **Cadangan otomatis:** bila model sibuk/kena kuota/timeout, otomatis pindah ke model lain yang tersedia.
- **Glosarium:** nama tokoh, tempat, dan istilah diekstrak otomatis, bisa diedit, dan dipakai ulang antarvolume pada seri yang sama.
- **Cache & resume:** hasil per potongan teks disimpan di SQLite, jadi terjemahan yang terputus bisa dilanjutkan tanpa mengulang.
- **Terjemahan latar belakang:** tetap berjalan walau berpindah halaman di aplikasi.
- **Koleksi Novel:** novel yang selesai 100% otomatis tersimpan (cover, jumlah halaman PDF, hasil edit) dan bisa diunduh ulang sebagai PDF/EPUB; ada pencarian dan pagination.
- **Pratinjau & edit** hasil per bab, salin hasil, unduh TXT.
- **Halaman aplikasi:** Dashboard, Translate, Novel, dan Setting (modal pengaturan AI).

## Prasyarat
- Python **3.11+** (diuji di 3.12)
- Minimal satu API key AI (mis. Gemini gratis dari https://aistudio.google.com/apikey) atau Ollama lokal

## Pemasangan
```powershell
git clone https://github.com/USERNAME/novel-translator.git
cd novel-translator
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                # Linux/macOS: cp .env.example .env
```
Isi `.env` dengan API key (opsional jika key dimasukkan lewat menu **Setting** di aplikasi). Jangan pernah meng-commit `.env`.

## Cara Penggunaan
Jalankan aplikasi:
```powershell
streamlit run streamlit_app.py
```
1. **Masukkan API key:** klik **Setting** di sidebar → tempel key di kolom *Tambah / Perbarui API Key* → **Simpan & Validasi**. Provider terdeteksi otomatis, key ditambahkan tanpa menghapus provider lain, dan semua model digabung. Provider kustom bisa dihapus dengan tombol `✕`.
2. **Pilih model:** di **Setting**, pilih *Model utama*. Aktifkan *Cadangan otomatis* agar seluruh model lain dipakai saat model utama bermasalah. Tombol **Tes AI** untuk uji koneksi.
3. **Unggah novel:** menu **Translate** → seret file EPUB/PDF/TXT/DOCX.
4. **Glosarium:** tab *Glosarium* → **Buat glosarium** (atau muat otomatis dari volume sebelumnya), edit tabel, lalu **Simpan glosarium**.
5. **Terjemahkan:** tab *Terjemahkan* → atur honorifik, bab, format output, ukuran PDF, catatan gaya, kredit header/footer → **Mulai terjemahkan**. Bisa dijeda dan dilanjutkan.
6. **Ekspor:** unduh PDF/EPUB/TXT di kartu hasil, atau kapan saja dari menu **Novel**.

Pengaturan lanjutan (di **Setting → Lanjutan**): maks request/menit, bab paralel, ukuran chunk (token), temperature.

### CLI (opsional)
```powershell
python -m app.cli models                       # daftar model tersedia
python -m app.cli test                         # tes koneksi
python -m app.cli translate novel.epub -f epub,pdf --glossary auto
```
Opsi lain: `--lang`, `--honorific`, `--style`, `--ocr`, `--bilingual`, `--page-size`, `--watermark`, `--rpm`, `--concurrency`, `--fresh`.

## Tips Hemat Token API
- **Pakai glosarium seri:** volume berikutnya memuat glosarium otomatis sehingga tidak perlu memindai ulang (hemat request) dan nama tetap konsisten.
- **Biarkan cache bekerja:** jangan aktifkan *Terjemahkan ulang* kecuali perlu; potongan/paragraf identik (termasuk antarvolume seri) dipakai dari memori tanpa request baru.
- **Pilih bab:** terjemahkan hanya bab yang dibutuhkan lewat *Pilihan bab*.
- **Ukuran chunk:** chunk lebih besar = lebih sedikit request tetapi lebih berisiko terpotong/timeout; sekitar 2500–4500 token cukup seimbang.
- **Batasi request/menit** sesuai kuota tier gratis agar tidak kena 429 berulang.
- **Model gratis/cepat dulu:** jadikan model gratis/efisien sebagai model utama, dan andalkan cadangan otomatis saat kuota habis.
- **Hindari OCR AI** untuk PDF yang sudah berupa teks (OCR memakai kuota tambahan).
- Format output ringkas dan *partial rescue* sudah dipakai: bila respons terpotong, hanya paragraf yang kurang yang dikirim ulang.

## Struktur Singkat
```
streamlit_app.py   # UI Streamlit
app/               # cli, config, parsers, builders, providers, translator, core (cache SQLite)
tests/             # pytest
data/              # (lokal, di-ignore git) cache, upload, output, library
```

## Pengujian
```powershell
pytest tests/test_pipeline.py -v
```

## Keamanan
- API key hanya disimpan lokal: di `.env` dan/atau cache SQLite `data/cache.sqlite`. Keduanya sudah masuk `.gitignore`.
- Jika key pernah terlanjur terbagikan, buat ulang (rotate) di dashboard provider.
