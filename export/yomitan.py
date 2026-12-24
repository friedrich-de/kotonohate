"""Build the four Yomitan dictionaries from the entry files.

    python3 export/yomitan.py OUT_FOLDER REVISION

REVISION is a date such as 2026.12.22. For each dictionary this writes the plain
files to OUT_FOLDER/<name>/, the importable archive to OUT_FOLDER/<name>.zip and
a copy of its index to OUT_FOLDER/<name>-index.json. Yomitan reads that copy from
the latest release to see whether there is a newer version.
Only the Python standard library is needed.
"""
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path
from urllib.parse import quote

from common import (
    KANJI_LABELS, KIND_LABELS, LANGUAGES, NAME, as_hiragana, as_katakana, conjugations, furigana_parts, headwords,
    kana_of, load_entries, plain_furigana, reading_key,
)
from inflect import inflects

ROWS_PER_FILE = 10_000
REPOSITORY = "https://github.com/friedrich-de/kotonohate"
LATEST_RELEASE = f"{REPOSITORY}/releases/latest/download"

TITLE = {
    ("terms", "en"): f"{NAME} Words (English)",
    ("terms", "ja"): f"{NAME} ことば",
    ("kanji", "en"): f"{NAME} Kanji (English)",
    ("kanji", "ja"): f"{NAME} 漢字",
}
DESCRIPTION = {
    ("terms", "en"): "One short explanation in English for each Japanese word, name and saying.",
    ("terms", "ja"): "ことば一つに短い説明を一つ。日本語で読む人のための辞書。",
    ("kanji", "en"): "One short explanation in English for each kanji.",
    ("kanji", "ja"): "漢字一字に短い説明を一つ。",
}
# Shown below the description in Yomitan's list of dictionaries.
HELP = {
    "en": "For a newer version, press “Check for Updates” in the list of dictionaries.\n"
          f"Found a mistake? Tell us at {REPOSITORY}/issues",
    "ja": "新しい版は、辞書一覧の「Check for Updates」から入手できます。\n"
          f"誤りにお気づきの際は、こちらでお知らせください。{REPOSITORY}/issues",
}

# Yomitan's category for each label, which sets its colour.
KIND_CATEGORIES = {
    "culture": "expression", "place": "name", "work": "name", "person": "name", "idiom": "expression",
}

# Yomitan shows a kanji in three columns: explanation, readings, and facts (level, strokes and, in
# the last row, the look-alikes). It makes the last two so narrow that they break after any
# character, and leaves no space between a fact and its label. Here they stay whole where the
# pop-up has room for them, measured in letters. The readings are never narrower than their
# heading, which some readers hide. A word of the explanation that is too long for its line
# breaks, or it would push the facts out of the pop-up.
KANJI_STYLES = """\
.kanji-glyph-data {
    container-type: inline-size;
}
.kanji-gloss-content {
    overflow-wrap: anywhere;
}
.kanji-readings {
    min-width: 4.6em;
}
.kanji-info-table th {
    white-space: nowrap;
}
.kanji-info-table td {
    padding-left: 0.75em;
}
@container (min-width: 24em) {
    .kanji-info-table td {
        word-break: keep-all;
    }
    .kanji-info-table tr:last-child td {
        white-space: nowrap;
    }
}
@container (min-width: 27em) {
    .kanji-reading {
        white-space: nowrap;
    }
}
"""


def conjugation_rule(pos, word, reading):
    """Yomitan's code for how a row inflects, so that conjugated forms are found.

    Yomitan trusts the code: with a wrong one できた doesn't lead to できる, and with one on a
    word that doesn't inflect, other words are taken for its forms.
    """
    if not inflects(word, pos) and not inflects(reading, pos):
        return ""
    if pos.startswith("godan"):
        return "v5"
    if pos == "suru" and (reading or word).endswith("ずる"):
        return "vz"  # 信じて comes from 信ずる
    return {"ichidan": "v1", "i-adjective": "adj-i", "suru": "vs", "kuru": "vk"}[pos]


def with_ruby(text):
    """Turn {漢字|かんじ} into ruby elements."""
    parts = [
        part if isinstance(part, str)
        else {"tag": "ruby", "content": [part[0], {"tag": "rt", "content": part[1]}]}
        for part in furigana_parts(text)
    ]
    return parts[0] if len(parts) == 1 else parts


def as_searched(text):
    """The texts under which Yomitan looks a text up: as it is, and all in hiragana or in katakana."""
    return {text, as_hiragana(text), as_katakana(text)}


def search_keys(entry):
    """The rows of an entry as (word, reading) -> pos: every spelling with its reading the way Yomitan's dictionaries write it.

    Yomitan finds a row by its word or its reading. A reading that keeps the katakana of its
    word (ゴミぶくろ) is no longer found by a text in hiragana alone, so where no other row
    answers to it, the plain reading gets a row of its own.
    """
    spellings = list(zip(headwords(entry), conjugations(entry)))
    keys = {}
    for (word, reading), pos in spellings:
        keys.setdefault((word, reading_key(word, reading)), pos)
    found = {text for pair in keys for text in pair}
    for (word, reading), pos in spellings:
        if reading and not as_searched(reading) & found:
            # In katakana if the word is: アイスクリーム・ソーダ is also looked up as アイスクリームソーダ.
            plain = kana_of(word) if kana_of(word) == as_katakana(reading) else reading
            keys[plain, ""] = pos
            found.add(plain)
    return keys


def related_links(words, known):
    content = []
    for word in words:
        if content:
            content.append("　")
        if as_searched(word) & known:
            query = re.sub("[%&+#]", lambda sign: quote(sign[0]), word)
            content.append({"tag": "a", "href": f"?query={query}&wildcards=off", "content": word})
        else:
            content.append(word)
    return content


def term_content(entry, lang, known):
    blocks = []
    if "facts" in entry:
        blocks.append({
            "tag": "div", "data": {"part": "facts"}, "lang": lang,
            "style": {"fontSize": "0.85em"}, "content": with_ruby(entry["facts"][lang]),
        })
    blocks.append({
        "tag": "div", "data": {"part": "text"}, "lang": lang,
        "content": with_ruby(entry["text"][lang]),
    })
    links = related_links(entry.get("related", []), known)
    if links:
        blocks.append({
            "tag": "div", "data": {"part": "related"}, "lang": "ja",
            "style": {"fontSize": "0.85em", "marginTop": "0.25em"}, "content": links,
        })
    return {"type": "structured-content", "content": blocks}


def term_rows(terms, lang):
    keys = [search_keys(entry) for entry in terms]
    # Every text that a search finds: spellings and readings.
    known = {text for entry_keys in keys for pair in entry_keys for text in pair if text}
    rows = []
    for number, (entry, entry_keys) in enumerate(zip(terms, keys), 1):
        content = [term_content(entry, lang, known)]
        tag = KIND_LABELS[lang].get(entry["kind"], ("",))[0]
        common = entry.get("common", 0)
        for i, ((word, reading), pos) in enumerate(entry_keys.items()):
            # Common words sort first; the leading spelling wins over the others, and
            # a word seldom written this way comes after all that usually are.
            score = common - (1 if i else 0) - (200 if word in entry.get("seldom", ()) else 0)
            rows.append([word, reading, tag, conjugation_rule(pos, word, reading), score, content, number, ""])
    return rows


def kanji_rows(kanji, lang):
    rows = []
    for entry in kanji:
        stats = {
            "level": entry.get("level"),
            "strokes": str(entry.get("strokes") or ""),
            "similar": "、".join(entry.get("similar") or []),
        }
        rows.append([
            entry["char"], " ".join(entry["on"]), " ".join(entry["kun"]), "",
            [plain_furigana(entry["text"][lang])],
            {name: value for name, value in stats.items() if value},
        ])
    return rows


def write_dictionary(out, content, lang, revision, rows, tags, styles=""):
    name = f"{content}-{lang}"
    files = {"index.json": {
        "title": TITLE[content, lang], "revision": revision, "format": 3, "sequenced": True,
        "author": NAME, "description": f"{DESCRIPTION[content, lang]}\n\n{HELP[lang]}",
        "sourceLanguage": "ja", "targetLanguage": lang, "url": REPOSITORY,
        "isUpdatable": True, "indexUrl": f"{LATEST_RELEASE}/{name}-index.json",
        "downloadUrl": f"{LATEST_RELEASE}/{name}.zip",
    }}
    stem = "term_bank" if content == "terms" else "kanji_bank"
    for start in range(0, len(rows), ROWS_PER_FILE):
        files[f"{stem}_{start // ROWS_PER_FILE + 1}.json"] = rows[start:start + ROWS_PER_FILE]
    files["tag_bank_1.json"] = tags
    if styles:
        files["styles.css"] = styles

    folder = out / name
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    archive = out / f"{name}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for file_name, data in files.items():
            path = folder / file_name
            text = data if file_name.endswith(".css") else json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            path.write_text(text, encoding="utf-8")
            z.write(path, file_name)
    shutil.copyfile(folder / "index.json", out / f"{name}-index.json")
    print(f"{archive}: {len(rows):,} rows, {archive.stat().st_size / 1e6:.1f} MB")


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    out, revision = Path(sys.argv[1]), sys.argv[2]
    terms, kanji = load_entries()
    for lang in LANGUAGES:
        kind_tags = [
            [name, KIND_CATEGORIES[kind], 0, tooltip, 0] for kind, (name, tooltip) in KIND_LABELS[lang].items()
        ]
        stat_tags = [[key, "misc", i, label, 0] for i, (key, label) in enumerate(KANJI_LABELS[lang].items())]
        write_dictionary(out, "terms", lang, revision, term_rows(terms, lang), kind_tags)
        write_dictionary(out, "kanji", lang, revision, kanji_rows(kanji, lang), stat_tags, KANJI_STYLES)


if __name__ == "__main__":
    main()
