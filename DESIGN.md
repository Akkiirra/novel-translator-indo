# DESIGN.md — Akkira Novel TL
### Sistem desain **"Shiori 栞"** — tenang seperti kertas, tegas seperti tinta

> *Shiori* (栞) artinya **pembatas buku** dalam bahasa Jepang. Aplikasinya harus terasa seperti itu: selalu ada, menandai progres, tapi tidak pernah mengganggu bacaan.

| | |
|---|---|
| **Produk** | Novel Translator JP/EN → ID (Akkira Novel TL) |
| **Karakter** | Minimalis, hangat, literer, menenangkan mata |
| **Mood** | Kertas washi di pagi hari ☀️ · tinta sumi di malam hari 🌙 |
| **Platform** | Web (Streamlit) desktop & HP |
| **Prototipe** | [prototype.html](file:///d:/Kuliah/Gabut/novel-translator/design/prototype.html) |

---

## 1. Filosofi desain

**Kertas & Tinta (Washi & Sumi).** Semua warna diambil dari benda yang ada di meja baca: kertas krem, tinta nila (*ai-iro*), aksen emas (*kin*) seperti garis bab di PDF Akkira, dan sedikit merah muda sakura untuk momen perayaan.

Tiga prinsip yang wajib dipegang:

1. **Tenang** — latar krem/arang yang lembut, bukan putih atau hitam pekat. Kontras cukup tinggi untuk dibaca, tapi tidak menyilaukan.
2. **Satu fokus per layar** — setiap tahap hanya punya **satu tombol utama** (nila). Sisanya tombol sekunder atau teks.
3. **Bergerak secukupnya** — animasi hanya untuk *memberi kabar* (sedang proses, berhasil, pindah tahap), bukan sekadar hiasan. Semua animasi mati otomatis bila pengguna memilih *reduce motion*.

---

## 2. Warna

### 2.1 Mode terang — "Washi"

| Token | Hex | Peran | Kontras |
|---|---|---|---|
| `bg` | `#F6F2EA` | Latar halaman (kertas) | — |
| `surface` | `#FFFDF8` | Kartu, sidebar | — |
| `surface-2` | `#EFE9DE` | Input, latar sekunder, konsol log | — |
| `border` | `#E4DCCD` | Garis pembatas | — |
| `border-strong` | `#D6CCBA` | Garis hover, garis putus dropzone | — |
| `ink` | `#2A2521` | Teks utama | ≈13:1 di `bg` |
| `ink-muted` | `#6F665C` | Teks sekunder, label | ≈5:1 di `bg` |
| `accent` *(Ai-iro)* | `#3E4F8A` | Tombol utama, tautan, fokus | ≈6.9:1 di `bg` · teks putih ≈7.8:1 |
| `accent-hover` | `#33437A` | Hover tombol utama | — |
| `accent-soft` | `#E6E9F4` | Latar terpilih, chip aktif | — |
| `gold` *(Kin)* | `#A8873F` | **Dekoratif saja**: garis bab, gradasi progres | — |
| `gold-ink` | `#7A5E22` | Teks *eyebrow* emas | ≈5:1 di `gold-soft` |
| `success` *(Matcha)* | `#477352` | Berhasil, glosarium seri | ≈4.6:1 di `success-soft` |
| `warning` *(Kohaku)* | `#8A5E14` | Retry, server sibuk | ≈4.8:1 di `warning-soft` |
| `error` *(Beni)* | `#A3443C` | Galat, ikon PDF | ≈4.9:1 di `error-soft` |
| `sakura` | `#E9B8B4` | Kelopak animasi selesai | — |

### 2.2 Mode gelap — "Sumi"

| Token | Hex | Peran | Kontras |
|---|---|---|---|
| `bg` | `#141519` | Latar halaman (arang) | — |
| `surface` | `#1C1E24` | Kartu, sidebar | — |
| `surface-2` | `#24272F` | Input, konsol log | — |
| `border` | `#2E323C` | Garis | — |
| `ink` | `#ECE6DB` | Teks utama (krem, bukan putih) | ≈14:1 |
| `ink-muted` | `#A39D92` | Teks sekunder | ≈6.8:1 |
| `accent` | `#5B6DB3` | Isi tombol utama | teks putih ≈5:1 |
| `accent-ink` | `#A9B8EC` | Tautan, teks aksen, fokus | ≈9:1 |
| `gold` | `#D2B574` | Dekoratif | — |
| `success` / `warning` / `error` | `#8DBC98` / `#E0B160` / `#E58C82` | Status | ≥6:1 di latar soft |

> [!IMPORTANT]
> Di mode gelap, **warna isi tombol (`accent`) dan warna teks aksen (`accent-ink`) dipisah**. Nila terang enak untuk teks, tapi terlalu terang sebagai latar tombol berteks putih.

### 2.3 Badge provider

Setiap model di dropdown **"Model utama"** diberi badge supaya asal API langsung terlihat. Badge selalu berisi **teks nama provider** (warna bukan satu-satunya penanda).

| Provider | Latar | Teks |
|---|---|---|
| Gemini | `accent-soft` | `accent-ink` |
| OpenRouter | `success-soft` | `success` |
| Cloudflare | `warning-soft` | `warning` |
| OpenAI | `surface-2` + garis | `ink-muted` |

### 2.4 Aturan pemakaian

- **60 / 30 / 10** — 60% kertas (`bg`), 30% permukaan (`surface`, `surface-2`), maksimal 10% aksen (nila + emas).
- **Emas tidak pernah dipakai untuk teks panjang**, hanya garis, ornamen, dan gradasi progres.
- **Sakura hanya muncul sekali**: saat terjemahan selesai.
- Hindari putih murni `#FFFFFF` dan hitam murni `#000000` sebagai latar.

---

## 3. Tipografi

| Peran | Font | Alasan |
|---|---|---|
| **Judul & momen literer** | **Fraunces** (serif variabel, opsz 9–144) | Hangat dan "berasa buku". Italic-nya cantik untuk penekanan. |
| **Antarmuka & teks** | **Plus Jakarta Sans** | Dibuat oleh **Tokotype (foundry Indonesia)**, sangat jelas di layar kecil, cocok untuk Bahasa Indonesia. |
| **Teks Jepang** | **Noto Serif JP** | Mincho yang rapi untuk judul asli & pratinjau naskah JP. |
| **Angka, log, nama model** | **JetBrains Mono** | Angka tabular, sehingga ETA & progres tidak "goyang" saat berubah. |

### Skala tipe (basis 15px)

| Nama | Ukuran / tinggi baris | Bobot | Font | Contoh pemakaian |
|---|---|---|---|---|
| Display | 40 / 1.12 | 600 | Fraunces | Judul hero |
| H1 | 26 / 1.2 | 600 | Fraunces | Judul halaman |
| H2 | 20 / 1.3 | 600 | Fraunces | Judul kartu, dropzone |
| H3 | 17 / 1.35 | 600 | Fraunces | Judul sidebar |
| Body | 15 / 1.55 | 400 | Plus Jakarta Sans | Teks umum |
| Small | 13.5 / 1.5 | 500 | Plus Jakarta Sans | Tombol, tab, tabel |
| Caption | 12–12.5 / 1.45 | 500–600 | Plus Jakarta Sans | Label, badge |
| Eyebrow | 12 · huruf kapital · spasi 0.14em | 600 | Plus Jakarta Sans | Penanda bagian (warna `gold-ink`) |
| Mono | 12.5 / 1.7 | 400–500 | JetBrains Mono | Log, ETA, nama model |

**Aturan:** teks minimum **12px**; paragraf maksimal **65 karakter per baris**; angka yang berubah (progres, ETA, jumlah token) **selalu** memakai `font-variant-numeric: tabular-nums`.

---

## 4. Ruang, grid & bentuk

- **Skala spasi (kelipatan 4px):** `4 · 8 · 12 · 16 · 20 · 24 · 32 · 48 · 64`
- **Layout desktop:** sidebar **296px** + konten fleksibel, maksimal lebar **1240px**, jarak antarkolom **28px**.
- **Radius:** `8px` (chip kecil, item menu) · `12px` (input, banner) · `18px` (kartu) · `999px` (pill, badge, switch).
- **Bayangan:** sangat lembut, berwarna cokelat hangat (bukan abu-abu):
  - `shadow-sm` → `0 1px 2px rgba(60,45,30,.06)`
  - `shadow-md` → `0 1px 2px rgba(60,45,30,.05), 0 8px 24px -12px rgba(60,45,30,.18)`
  - `shadow-lg` → `0 2px 4px rgba(60,45,30,.05), 0 24px 48px -20px rgba(60,45,30,.28)`
- **Garis:** 1px `border` di semua kartu. Garis putus-putus hanya untuk dropzone & pemisah CTA.

---

## 5. Ikon

Gaya **garis 1.6px, sudut membulat** (di Streamlit pakai Material Symbols bawaan). Emoji hanya untuk aksen khusus (♻️ glosarium seri, 🌸 selesai).

| Fungsi | Material Symbol |
|---|---|
| Unggah novel | `:material/upload_file:` |
| Glosarium | `:material/menu_book:` |
| Terjemahkan | `:material/translate:` |
| Pratinjau | `:material/visibility:` |
| Unduh | `:material/download:` |
| Pengaturan AI | `:material/tune:` |
| Glosarium seri | `:material/autorenew:` |
| Estimasi waktu | `:material/schedule:` |

---

## 6. Komponen

### 6.1 Top bar
Sticky, latar kertas 82% + *blur* 12px. Kiri: logo buku terbuka + pita emas, wordmark **Akkira** (Fraunces) dan **NOVEL TL** (kapital kecil). Kanan: pill status **"4 API aktif"** (titik hijau berdenyut pelan) + tombol tema matahari/bulan.

### 6.2 Sidebar "Pengaturan AI"
1. **Model utama** — satu dropdown berisi model dari semua API, dikelompokkan per provider, ada kolom cari, nama model ditulis mono + badge provider + label kecil (*Cepat, Gratis, Gratis harian, Saldo*).
2. **Cadangan otomatis** — switch + keterangan "12 model cadangan lintas API".
3. **Lanjutan** (tertutup default) — req/menit, ukuran chunk, temperature.
4. Barisan chip API aktif di bagian bawah.

### 6.3 Stepper 4 tahap
`Unggah → Glosarium → Terjemahkan → Unduh`. Garis penghubung terisi gradasi **nila → emas** sesuai tahap. Tahap aktif diberi cincin halo; tahap selesai berubah jadi lingkaran nila dengan centang.

### 6.4 Dropzone unggah
Garis putus-putus yang **"bernapas"** pelan (warna garis berdenyut 4 detik). Saat file diseret masuk: latar berubah `accent-soft`, ikon buku naik & miring sedikit. Saat membaca file: bar *indeterminate* tipis.

### 6.5 Kartu buku
Sampul mini (gradasi nila + judul Jepang vertikal + nomor volume italic emas), miring −2° dan lurus saat di-hover, dengan kilau cahaya lewat sesekali. Di kanan: judul asli (Noto Serif JP), judul Indonesia, dan statistik mono (**Bab · Karakter · Gambar · Estimasi**).

### 6.6 Banner glosarium seri
Latar `success-soft`, ikon ♻️ berputar sekali saat muncul: **"Glosarium seri ditemukan — 102 istilah dari Vol 4–6 dimuat otomatis. Hemat ±3 request."**

### 6.7 Tabs
`Glosarium (102) · Terjemahkan · Pratinjau` dengan garis indikator yang **meluncur** ke tab aktif.

### 6.8 Tabel glosarium
Kolom: **Asli** (Noto Serif JP) → **Terjemahan** → **Jenis** (chip) → **Catatan**. Ada kolom cari dan tombol "Tambah istilah". Baris disorot lembut saat hover.

### 6.9 Form terjemahan
Segmented control untuk **Honorifik** & **Ukuran PDF** (A5 diberi keterangan "HP"), chip pilihan-ganda untuk **Format** (PDF/EPUB), textarea **Catatan gaya**, input **Kredit**. Baris CTA di bawah garis putus: kiri ringkasan estimasi (mono), kanan tombol utama **Mulai terjemahkan**.

### 6.10 Progress + ETA
- Kiri atas: pill status (**Berjalan / Dijeda / Selesai**) + `32/71 (45%) · Menerjemahkan 【第三章】`
- Kanan atas: `⏱ Estimasi sisa ±7 mnt 15 dtk · selesai ±22:18`
- Bar 10px dengan gradasi nila→emas dan kilau yang menyapu pelan.
- Di bawahnya chip **model aktif** yang beranimasi "pop" saat pindah model cadangan, dan jumlah bagian dari memori seri.

### 6.11 Konsol log
Latar `surface-2`, font mono 12.5px, maksimal 6 baris terakhir, setiap baris baru **meluncur masuk dari kiri**. Ikon + warna per jenis: ✓ hijau (berhasil), ⏳/⚠ kuning (retry), ⇄ nila (pindah model), ♻️ nila (memori seri). Teks pesan dibuat manusiawi, bukan dump error mentah.

### 6.12 Kartu unduhan
Muncul dengan efek "pop" + **12–14 kelopak sakura** jatuh sekali (±3 detik). Dua kartu file: ikon **PDF** (merah Beni) & **EPUB** (nila), nama file format `Nama Novel Vol X - Akkira TL`, ukuran + keterangan (*A5 · ramah HP*), tombol unduh bulat yang terisi nila saat hover.

### 6.13 Tombol

| Varian | Tampilan | Dipakai untuk |
|---|---|---|
| **Primary** | Isi nila, teks putih, bayangan nila tipis, efek riak tinta saat ditekan | Maksimal 1 per layar |
| **Secondary** | Isi `surface`, garis `border` | Aksi pendamping |
| **Ghost** | Teks nila, latar `accent-soft` saat hover | Aksi ringan ("Coba contoh") |

State: hover naik 1px · tekan mengecil 0.98 · fokus garis 2px `accent-ink` dengan jarak 2px · nonaktif opasitas 55%.

### 6.14 Badge, chip & pill
Badge 12px/600, radius penuh. Chip aktif menampilkan centang yang "melompat" masuk. Pill status memiliki titik berwarna di kiri.

---

## 7. Gerak (motion)

### 7.1 Token

| Token | Nilai | Dipakai untuk |
|---|---|---|
| `dur-fast` | 140ms | Hover warna, tekan tombol |
| `dur` | 240ms | Menu, tab, chip |
| `dur-slow` | 420ms | Kartu muncul, indikator meluncur |
| `ease-out` | `cubic-bezier(.22,1,.36,1)` | Hampir semua transisi |
| `ease-in-out` | `cubic-bezier(.65,0,.35,1)` | Animasi berulang (napas, kilau) |
| `ease-spring` | `cubic-bezier(.34,1.56,.64,1)` | Switch, ikon, centang (sedikit memantul) |

### 7.2 Koreografi

| Momen | Animasi | Durasi | Tujuan |
|---|---|---|---|
| Halaman dibuka | Kartu naik 10px + memudar, bergantian (jeda 60ms) | 420ms | Memberi alur baca atas → bawah |
| Logo | Garis buku "digambar", lalu pita emas turun | 1.1s + 0.6s | Identitas, hanya sekali |
| Dropzone diam | Garis putus bernapas | 4s berulang | Mengundang aksi tanpa mengganggu |
| File diseret | Naik 2px, latar nila lembut, ikon miring | 240ms | Umpan balik langsung |
| Pindah tab / segmen | Indikator meluncur | 420ms | Orientasi |
| Tombol utama ditekan | Riak tinta dari titik sentuh | 600ms | Konfirmasi taktil |
| Progres berjalan | Lebar bar halus + kilau menyapu | 500ms / 1.8s | Menandakan aplikasi masih hidup |
| Baris log baru | Meluncur dari kiri | 420ms | Menarik perhatian ke kabar terbaru |
| Pindah model cadangan | Chip model "pop" | 500ms | Memberi tahu tanpa panik |
| Selesai | Kartu pop + kelopak sakura + centang tergambar | ±3s, sekali | Perayaan kecil |
| Ganti tema | Warna transisi + ikon matahari/bulan berputar | 420ms | Halus, tidak berkedip |

### 7.3 Aturan gerak
- Maksimal **2 animasi berjalan bersamaan** di area pandang.
- Animasi berulang tanpa henti **hanya** untuk indikator status (titik pill, kilau progres, napas dropzone).
- Hanya animasikan `transform` dan `opacity` (ringan untuk HP).
- `@media (prefers-reduced-motion: reduce)` → semua durasi menjadi ~0 dan kelopak sakura tidak ditampilkan.

---

## 8. Layout & responsif

| Lebar | Perilaku |
|---|---|
| **≥ 920px** | Sidebar sticky 296px di kiri + konten |
| **640–919px** | Sidebar pindah ke atas konten sebagai kartu |
| **< 640px (HP)** | Satu kolom; form 2 kolom jadi 1; pratinjau JP/ID ditumpuk; kartu unduhan ditumpuk; tabel bisa digeser horizontal |

Area sentuh minimum **36×36px**; tombol utama minimal tinggi **44px** di HP.

---

## 9. Gaya bahasa (UX writing)

Santai, singkat, sopan, bahasa Indonesia sehari-hari. Kalimat aktif, kata kerja di depan.

| Hindari | Gunakan |
|---|---|
| `TransientError: 503 UNAVAILABLE {...}` | ⏳ Server sedang ramai, mencoba lagi dalam 2 detik |
| `RateLimitError 429 RESOURCE_EXHAUSTED` | ⇄ Kuota gemini-4-helium habis → pindah ke model gratis lain |
| Proses selesai. | Selesai! Novelmu siap dibaca 🌸 |
| Upload file | Seret novel ke sini |
| Error parsing JSON | Balasan AI terpotong, mencoba lagi… |

Detail teknis (kode error lengkap) tetap tersedia di expander **"Log lengkap"**.

---

## 10. Aksesibilitas
- Target kontras **AA**: teks normal ≥ 4.5:1 (lihat tabel warna di atas).
- Status tidak pernah hanya ditunjukkan warna; selalu ada ikon + teks.
- Semua kontrol bisa dipakai dengan keyboard; garis fokus tidak boleh dihapus.
- Label input selalu terlihat (bukan hanya *placeholder*).
- Mendukung *reduce motion* dan zoom 200% tanpa layout rusak.

---

## 11. Implementasi di Streamlit

### 11.1 `.streamlit/config.toml`

Warna & font cukup lewat config (tanpa CSS), dan toggle terang/gelap bawaan Streamlit tetap berfungsi:

```toml
[theme]
font = "'Plus Jakarta Sans':https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap"
headingFont = "Fraunces:https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500;9..144,600&display=swap"
codeFont = "'JetBrains Mono':https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500&display=swap"
baseFontSize = 15
baseRadius = "12px"
buttonRadius = "10px"
showSidebarBorder = false
headingFontSizes = ["40px", "26px", "20px", "17px", "15px", "13px"]
headingFontWeights = [600, 600, 600, 600, 600, 600]
linkUnderline = false

[theme.light]
primaryColor = "#3E4F8A"
backgroundColor = "#F6F2EA"
secondaryBackgroundColor = "#EFE9DE"
textColor = "#2A2521"
borderColor = "#E4DCCD"
linkColor = "#3E4F8A"
codeBackgroundColor = "#EFE9DE"
codeTextColor = "#2A2521"
blueColor = "#3E4F8A"
greenColor = "#477352"
orangeColor = "#8A5E14"
redColor = "#A3443C"
yellowColor = "#A8873F"

[theme.light.sidebar]
backgroundColor = "#FFFDF8"
secondaryBackgroundColor = "#F6F2EA"
textColor = "#2A2521"
borderColor = "#E4DCCD"
primaryColor = "#3E4F8A"
linkColor = "#3E4F8A"
codeBackgroundColor = "#F6F2EA"
codeTextColor = "#2A2521"

[theme.dark]
primaryColor = "#5B6DB3"
backgroundColor = "#141519"
secondaryBackgroundColor = "#24272F"
textColor = "#ECE6DB"
borderColor = "#2E323C"
linkColor = "#A9B8EC"
codeBackgroundColor = "#24272F"
codeTextColor = "#ECE6DB"
blueColor = "#A9B8EC"
greenColor = "#8DBC98"
orangeColor = "#E0B160"
redColor = "#E58C82"
yellowColor = "#D2B574"

[theme.dark.sidebar]
backgroundColor = "#1C1E24"
secondaryBackgroundColor = "#141519"
textColor = "#ECE6DB"
borderColor = "#2E323C"
primaryColor = "#5B6DB3"
linkColor = "#A9B8EC"
codeBackgroundColor = "#141519"
codeTextColor = "#ECE6DB"
```

### 11.2 Pemetaan komponen → widget bawaan Streamlit

| Komponen desain | Widget Streamlit |
|---|---|
| Kartu | `st.container(border=True)` |
| Dropzone | `st.file_uploader` |
| Model utama + badge | `st.selectbox(format_func=...)` |
| Cadangan otomatis | `st.toggle` |
| Honorifik / Ukuran PDF | `st.segmented_control` |
| Format PDF/EPUB | `st.pills(selection_mode="multi")` |
| Banner seri | `st.success(..., icon=":material/autorenew:")` |
| Statistik buku | `st.metric` di `st.container(horizontal=True)` |
| Tabs | `st.tabs` |
| Tabel glosarium | `st.data_editor` |
| Progress + ETA | `st.progress` + teks kiri/kanan |
| Konsol log | `st.code` (6 baris) + `st.expander("Log lengkap")` |
| Kartu unduhan | `st.download_button(icon=":material/download:")` |
| Badge provider | `st.badge` |

### 11.3 Animasi (CSS ringan, opsional)

Streamlit tidak punya animasi bawaan, jadi animasi kecil ditambahkan lewat satu blok `st.html` yang **hanya menargetkan kelas `.st-key-<key>`** (bukan kelas internal Streamlit) supaya aman saat Streamlit di-update:

```python
st.html("""
<style>
@keyframes shiori-rise { from {opacity:0; transform:translateY(10px)} to {opacity:1; transform:none} }
@keyframes shiori-shimmer { from {transform:translateX(-100%)} to {transform:translateX(250%)} }
.st-key-book_card, .st-key-series_banner, .st-key-progress_card, .st-key-done_card {
  animation: shiori-rise .42s cubic-bezier(.22,1,.36,1) both;
}
.st-key-series_banner { animation-delay: .06s; }
.st-key-start_btn button { transition: transform .14s cubic-bezier(.22,1,.36,1), box-shadow .24s; }
.st-key-start_btn button:hover { transform: translateY(-1px); box-shadow: 0 10px 22px -10px rgba(62,79,138,.8); }
@media (prefers-reduced-motion: reduce) {
  [class*="st-key-"] { animation: none !important; transition: none !important; }
}
</style>
""")
```

Elemen yang tidak punya parameter `key` (mis. `st.markdown`, `st.metric`) dibungkus dulu dengan `st.container(key="...")`.

### 11.4 Urutan pengerjaan yang disarankan
1. Pasang `config.toml` (warna + font) → sudah ±70% tampilan baru.
2. Rapikan struktur: kartu buku, banner seri, tabs, progress + ETA, kartu unduhan.
3. Ganti emoji di label dengan Material Symbols, terapkan gaya bahasa bagian 9.
4. Tambahkan blok animasi CSS ringan (11.3).
5. Uji di HP (lebar 360px), mode gelap, dan *reduce motion*.

---

## 12. File

| File | Isi |
|---|---|
| [DESIGN.md](file:///d:/Kuliah/Gabut/novel-translator/DESIGN.md) | Dokumen ini |
| [design/prototype.html](file:///d:/Kuliah/Gabut/novel-translator/design/prototype.html) | Prototipe interaktif (buka di browser) — termasuk tab **Panduan gaya** berisi palet, tipografi, komponen, dan demo gerak |
