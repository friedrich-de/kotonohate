"""Build the dictionaries for the built-in dictionary of Kobo e-readers.

    python3 export/kobo.py OUT_FOLDER REVISION

Writes dicthtml-ja-en.zip and dicthtml-ja-ja.zip, words and kanji together. The Kobo
knows a dictionary by its file name, so the names must stay as they are.
Needs marisa-trie (see requirements.txt).

The format is described at https://pgaskin.net/dictutil/dicthtml/format.html. What it
doesn't say about Japanese comes from https://github.com/cessen/kobo_jp_dict.
"""
import gzip
import zipfile
from collections import defaultdict
from html import escape

import marisa_trie

from common import LANGUAGES, NAME, load_entries, run
from lookup import lookup_table
from markup import simple_html

MOST_ENTRIES = 10  # for one text, to keep the pop-up short
# Every form holds a copy of the entry, and the Kobo reads a whole file for each look-up,
# so the longer forms are left out. It then falls back to a shorter one: 書か for 書かなかった.
FORMS = ("core", "stems")


def is_kana(char):
    return "ぁ" <= char <= "ヿ"


def to_katakana(text):
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in text)


def as_looked_up(text):
    """The Kobo looks up words in kana as katakana, however they are written."""
    return to_katakana(text) if all(map(is_kana, text)) else text


def prefix(text):
    """The name of the file in which the Kobo looks for a text."""
    start = text[:2].lower().strip()
    if not start:
        return "11"
    if is_kana(start[0]):
        return start
    if "㐀" <= start[0] <= "鿿":
        return start[0]
    if len(start) == 1:
        start += "a"
    return start if start.isalpha() else "11"


def names(text):
    """A word that starts with hiragana and has kanji is filed both ways, as お金 and オ金."""
    if "ぁ" <= text[0] <= "ゖ":
        return [text, to_katakana(text)]
    return [text]


def words_by_file(table):
    """name of the file -> [(name of the word, its entries)]"""
    words = {}
    for text, entries in table.items():
        for name in names(text):
            # ばら肉 and バラ肉 may be two entries. Both then stand under バラ肉.
            known = words.setdefault(name, [])
            known += [entry for entry in entries if entry not in known]
    files = defaultdict(list)
    for name, entries in words.items():
        files[prefix(name)].append((name, entries))
    for named in files.values():
        # Common words first, and the forms of one word side by side: that packs well.
        named.sort(key=lambda item: (
            -item[1][0].get("common", 0), [e["id"] for e in item[1]], len(item[0]), item[0]))
    return files


def export(out, revision):
    terms, kanji = load_entries()
    files = words_by_file(lookup_table(terms, kanji, FORMS, MOST_ENTRIES, as_looked_up))
    # The index also has the words in kana the way they are written.
    index = marisa_trie.Trie({*lookup_table(terms, kanji, FORMS), *(n for f in files.values() for n, _ in f)})

    for lang in LANGUAGES:
        html = {entry["id"]: simple_html(entry, lang) for entry in terms}
        html.update(("kanji " + entry["id"], simple_html(entry, lang)) for entry in kanji)
        archive = out / f"dicthtml-ja-{lang}.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as z:
            z.comment = f"{NAME} {revision}".encode()
            z.writestr("words", index.tobytes(), zipfile.ZIP_DEFLATED)
            for file_name, named in sorted(files.items()):
                # The Kobo finds a word by the exact text <a name="…" />, up to the next </w>.
                words = "".join(
                    f'<w><a name="{escape(name)}" />'
                    + "<hr/>".join(html[("kanji " if "char" in e else "") + e["id"]] for e in entries) + "</w>"
                    for name, entries in named
                )
                page = f'<?xml version="1.0" encoding="utf-8"?><html>{words}</html>'
                z.writestr(f"{file_name}.html", gzip.compress(page.encode(), 9, mtime=0))
        print(f"{archive}: {archive.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    run(export, __doc__)
