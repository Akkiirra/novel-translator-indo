from __future__ import annotations

import json

LANG_NAMES = {
    "ja": "bahasa Jepang",
    "zh": "bahasa Mandarin (China)",
    "en": "bahasa Inggris",
    "unknown": "bahasa asing",
}

HONORIFIC_RULES = {
    "keep": "Pertahankan honorifik Jepang apa adanya (-san, -kun, -chan, -sama, -dono, senpai, sensei, onii-chan, dll).",
    "localize": (
        "Lokalisasikan honorifik Jepang ke padanan Indonesia yang wajar sesuai konteks "
        "(mis. senpai → Kak/Senior, onii-chan → Kakak, -sama → Tuan/Nona, -san biasanya dihilangkan)."
    ),
}

ZH_HONORIFIC_RULES = {
    "localize": (
        "Lokalisasikan sapaan & gelar Mandarin ke bahasa Indonesia yang luwes sesuai konteks cerita "
        "(mis. 师父/师尊 → Guru, 师兄/师姐 → Kakak Senior, 师弟/师妹 → Adik Junior, 公子/少爷 → Tuan Muda, "
        "小姐/姑娘 → Nona, 前辈 → Senior, 道友 → Rekan Dao, 陛下 → Yang Mulia, 哥哥/姐姐 → Kakak)."
    ),
    "keep": (
        "Pertahankan sapaan khas novel Mandarin yang lazim dalam Pinyin bila terasa alami "
        "(seperti Shixiong, Shijie, Shidi, Shimei, Shizun, Shifu, Gege, Jiejie, Gongzi, Xiaojie), "
        "dan terjemahkan gelar resmi secara konsisten sesuai glosarium."
    ),
}


def translate_system(source_lang: str, honorific: str = "keep", style_notes: str = "") -> str:
    src = LANG_NAMES.get(source_lang, "bahasa asing")
    rules = [
        "Terjemahkan ke bahasa Indonesia yang natural dan mengalir seperti novel terbitan resmi, bukan kata per kata.",
        "Jaga nada, emosi, dan gaya bicara tiap karakter (dialog harus alami).",
        "Patuhi glosarium (g) secara konsisten. Gunakan konteks (ctx) hanya sebagai referensi, jangan diterjemahkan.",
        "Jangan menambah, mengurangi, atau menyensor isi. Setiap item di p harus punya TEPAT 1 hasil dengan id sama.",
        "Terjemahkan onomatope dan ungkapan idiomatik secara wajar.",
    ]
    if source_lang == "ja":
        rules.append(HONORIFIC_RULES.get(honorific, HONORIFIC_RULES["keep"]))
        rules.append("Ubah 「」→“ ” dan 『』→‘ ’. Nama orang Jepang pakai romanisasi Hepburn (kecuali di glosarium).")
    elif source_lang == "zh":
        rules.append(ZH_HONORIFIC_RULES.get(honorific, ZH_HONORIFIC_RULES["localize"]))
        rules.append("Ubah 「」/“”→“ ” dan 『』→‘ ’. Idiom (chengyu) diterjemahkan maknanya secara luwes; nama/istilah ikuti glosarium.")
    if style_notes.strip():
        rules.append(f"Gaya: {style_notes.strip()}")
    numbered = "\n".join(f"{i}. {r}" for i, r in enumerate(rules, 1))
    return (
        f"Penerjemah novel profesional {src}→Indonesia.\n{numbered}\n"
        "Balas HANYA baris bernomor persis sesuai id di p (tanpa pengantar/markdown), diakhiri 1 baris ringkasan singkat:\n"
        "@@1@@ <terjemahan id 1>\n"
        "@@2@@ <terjemahan id 2>\n"
        "@@S@@ <ringkasan ≤18 kata: tokoh & situasi terakhir>"
    )


def translate_user(paragraphs: list[str], glossary: list[dict], context: str, chapter_title: str) -> str:
    payload: dict = {"bab": chapter_title, "p": [{"id": str(i + 1), "text": t} for i, t in enumerate(paragraphs)]}
    if glossary:
        payload["g"] = [
            {"a": g["source"], "t": g["target"], **({"n": g["note"]} if g.get("note") else {})}
            for g in glossary
        ]
    if context:
        payload["ctx"] = context
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def glossary_system(source_lang: str) -> str:
    src = LANG_NAMES.get(source_lang, "bahasa asing")
    extra_zh = ""
    if source_lang == "zh":
        extra_zh = (
            "- Khusus teks sumber Bahasa Mandarin: HINDARI transliterasi Pinyin literal jika entitas tersebut adalah "
            "adaptasi nama Jepang atau Barat (contoh: 希耶斯塔 -> Siesta, bukan Xiasta; 丽露 -> Rill, bukan Lilu; "
            "丽露黛德 -> Reloaded, bukan Lilutede). Gunakan Pinyin standar tanpa tanda nada hanya untuk entitas asli Tionghoa.\n"
        )
    elif source_lang == "ja":
        extra_zh = "- Untuk nama asli Jepang: gunakan romanisasi Hepburn standar; untuk nama Barat/asing di Katakana gunakan ejaan Inggris/asli kanonnya.\n"
    return (
        f"Kamu asisten ekstraksi glosarium novel {src}→Indonesia.\n"
        "- Ekstrak HANYA entitas inti cerita (nama karakter, tempat, istilah/organisasi khas novel); abaikan kata umum.\n"
        "- Petakan entitas ke nama resmi/kanon yang umum dipakai pembaca (standar Romaji/Inggris light novel).\n"
        f"{extra_zh}"
        "- Jika entitas tidak dikenali atau karakter baru, JANGAN mengarang nama; gunakan transliterasi paling wajar secara konsisten.\n"
        "- 'note' berisi keterangan singkat (gender/peran/konteks).\n"
        'Balas HANYA JSON: {"entries":[{"source":"...","target":"...","type":"karakter|tempat|organisasi|istilah","note":"..."}]}'
    )


def glossary_user(text: str, known: list[str], book_title: str = "") -> str:
    title_part = f"Judul novel: {book_title.strip()}\n" if book_title.strip() else ""
    known_part = ""
    if known:
        known_part = "Istilah berikut SUDAH ada, jangan diulang: " + ", ".join(known[:200]) + "\n\n"
    return f"{title_part}{known_part}Cuplikan novel:\n\n{text}"


OCR_PROMPT = (
    "Transkripsikan semua teks pada halaman buku ini PERSIS seperti aslinya (jangan diterjemahkan). "
    "Untuk teks Jepang atau Mandarin vertikal tradisional, baca kolom dari kanan ke kiri, atas ke bawah. "
    "Abaikan furigana/pinyin kecil, nomor halaman, dan header/footer. Pisahkan setiap paragraf dengan satu baris kosong. "
    "Jika halaman hanya berisi ilustrasi tanpa teks cerita, balas dengan string kosong."
)
