"""Build the dictionaries for the built-in dictionary of Kindle e-readers.

    python3 export/kindle.py OUT_FOLDER REVISION

Writes kotonohate-kindle-en.mobi and kotonohate-kindle-ja.mobi, words and kanji together.
Needs kindling-cli, version 0.46.4 or later (https://github.com/open-greek/kindling), on
the PATH or named in the environment variable KINDLING.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

from common import LANGUAGES, NAME, NAME_LATIN, date_of, load_entries, run
from kindle_index import sort_index
from lookup import home_texts, lookup_table
from markup import simple_html

MOST_ENTRIES = 10  # for one text, to keep the pop-up short
ENTRIES_PER_FILE = 10_000
TITLES = {"en": f"{NAME} Kotonohate (Japanese-English)", "ja": f"{NAME} Kotonohate（国語）"}
COVER = Path(__file__).resolve().parent.parent / "assets" / "cover.jpg"

PAGE = """<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE html>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:idx="http://www.mobipocket.com/idx" \
xmlns:mbp="http://www.mobipocket.com" xml:lang="{lang}" lang="{lang}">
<head><meta http-equiv="Content-Type" content="text/html; charset=utf-8"/><title>{title}</title></head>
<body><mbp:frameset>
{body}</mbp:frameset></body></html>
"""
PACKAGE = """<?xml version="1.0" encoding="utf-8"?>
<package version="2.0" xmlns="http://www.idpf.org/2007/opf" unique-identifier="uid">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">
<dc:title>{title}</dc:title><dc:language>ja</dc:language>
<dc:identifier id="uid">{name}</dc:identifier>
<dc:creator>{author}</dc:creator><dc:date>{date}</dc:date>
<meta name="cover" content="cover"/>
<x-metadata><DictionaryInLanguage>ja</DictionaryInLanguage>\
<DictionaryOutLanguage>{lang}</DictionaryOutLanguage><DefaultLookupIndex>word</DefaultLookupIndex></x-metadata>
</metadata>
<manifest><item id="cover" href="cover.jpg" media-type="image/jpeg" properties="cover-image"/>
{items}</manifest>
<spine>{spine}</spine>
<guide><reference type="index" title="{title}" href="entries-1.html"/></guide>
</package>
"""


def find_kindling():
    program = os.environ.get("KINDLING") or shutil.which("kindling-cli")
    if not program:
        sys.exit("kindling-cli is missing. See https://github.com/open-greek/kindling")
    return program


def entry_blocks(table):
    """(text, other texts, entries) for each set of entries that some text leads to.

    A Kindle opens a single article for a word. So words that are written or read alike
    are put into one article, and every text stands in the index only once.
    """
    home = home_texts(table)
    blocks = {text: ([], entries) for text, entries in table.items()
              if home[tuple(e["id"] for e in entries)] == text}
    for text, entries in table.items():
        main = home[tuple(e["id"] for e in entries)]
        if main != text:
            blocks[main][0].append(text)

    def by_reading(item):
        text, (_, entries) = item
        return entries[0].get("reading") or entries[0].get("word") or "ヿ", text

    return [(text, others, entries) for text, (others, entries) in sorted(blocks.items(), key=by_reading)]


def write_source(folder, blocks, terms, kanji, lang, revision):
    html = {("kanji " if "char" in e else "") + e["id"]: simple_html(e, lang) for e in [*terms, *kanji]}
    title = TITLES[lang]
    names = []
    for start in range(0, len(blocks), ENTRIES_PER_FILE):
        parts = []
        for text, others, entries in blocks[start:start + ENTRIES_PER_FILE]:
            forms = "".join(f'<idx:iform value="{escape(other)}"/>' for other in others)
            article = "<hr/>".join(html[("kanji " if "char" in e else "") + e["id"]] for e in entries)
            parts.append(
                f'<idx:entry name="word" scriptable="yes"><idx:orth value="{escape(text)}">'
                + (f"<idx:infl>{forms}</idx:infl>" if forms else "") + f"</idx:orth>{article}</idx:entry><mbp:pagebreak/>\n"
            )
        names.append(f"entries-{start // ENTRIES_PER_FILE + 1}")
        page = PAGE.format(lang=lang, title=title, body="".join(parts))
        (folder / f"{names[-1]}.html").write_text(page, encoding="utf-8")
    shutil.copy(COVER, folder / "cover.jpg")
    package = PACKAGE.format(
        title=title, name=f"{NAME_LATIN}-{lang}", author=NAME, date=date_of(revision).replace(".", "-"), lang=lang,
        items="\n".join(f'<item id="{n}" href="{n}.html" media-type="application/xhtml+xml"/>' for n in names),
        spine="".join(f'<itemref idref="{n}"/>' for n in names),
    )
    (folder / "dictionary.opf").write_text(package, encoding="utf-8")


def build(kindling, source, book):
    command = [kindling, "build", str(source / "dictionary.opf"), "-o", str(book), "--no-embed-source"]
    # Strict: a word without an article is an error, not an empty pop-up.
    strict = {**os.environ, "KINDLING_STRICT_ENTRIES": "1"}
    done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=strict)
    if done.returncode:
        sys.exit(f"kindling-cli could not build {book}:\n{done.stdout[-3000:]}")
    book.write_bytes(sort_index(book.read_bytes()))


def export(out, revision):
    kindling = find_kindling()
    with tempfile.TemporaryDirectory() as folder:
        sources = {lang: Path(folder) / lang for lang in LANGUAGES}
        terms, kanji = load_entries()
        blocks = entry_blocks(lookup_table(terms, kanji, ("core", "more", "stems"), MOST_ENTRIES))
        for lang, source in sources.items():
            source.mkdir()
            write_source(source, blocks, terms, kanji, lang, revision)
        # kindling needs more than 2 GB, so make room, and build one book after the other.
        del terms, kanji, blocks
        for lang, source in sources.items():
            book = out / f"{NAME_LATIN}-kindle-{lang}.mobi"
            build(kindling, source, book)
            print(f"{book}: {book.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    run(export, __doc__)
