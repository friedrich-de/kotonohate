"""Build the StarDict dictionaries, for KOReader and other StarDict apps.

    python3 export/stardict.py OUT_FOLDER REVISION

Writes stardict-en.zip and stardict-ja.zip. Each holds two dictionaries, words and
kanji, in a folder of its own. Inflected forms are not listed: KOReader finds them by
itself, and each look-up stays quick on an e-reader.
"""
import struct
import zipfile
import zlib

from common import LANGUAGES, NAME, NAME_LATIN, TITLES, date_of, load_entries, run
from lookup import lookup_table
from markup import CSS, full_html

# KOReader doesn't put readings over the kanji but in brackets behind them, where they can be larger.
STYLE_SHEET = CSS + ".kotonohate rt { font-size: 0.8em; }\n"
CHUNK = 58315  # the usual chunk of dictzip, which must stay below 64 KB when it doesn't compress


def dictzip(data):
    """gzip with an index of its chunks, so that an app can unpack a single entry."""
    packer = zlib.compressobj(9, zlib.DEFLATED, -zlib.MAX_WBITS)
    chunks = []
    for start in range(0, len(data), CHUNK):
        chunks.append(packer.compress(data[start:start + CHUNK]) + packer.flush(zlib.Z_FULL_FLUSH))
    sizes = b"".join(struct.pack("<H", len(chunk)) for chunk in chunks)
    index = struct.pack("<HHH", 1, CHUNK, len(chunks)) + sizes
    extra = b"RA" + struct.pack("<H", len(index)) + index
    header = b"\x1f\x8b\x08\x04" + bytes(4) + b"\x02\x03" + struct.pack("<H", len(extra)) + extra
    return header + b"".join(chunks) + packer.flush() + struct.pack("<LL", zlib.crc32(data), len(data) & 0xFFFFFFFF)


def sort_key(word):
    """StarDict's order: bytes with A to Z as a to z, then bytes as they are."""
    raw = word.encode()
    return raw.lower(), raw


def dictionary_files(name, title, revision, entries, table, lang):
    """The files of one dictionary, as {name: content}."""
    def link(word):
        return f"bword://{word}" if word in table else None

    data = bytearray()
    places = {}
    for entry in entries:
        html = full_html(entry, lang, link).encode()
        places[entry["id"]] = struct.pack(">LL", len(data), len(html))
        data += html
    index = bytearray()
    rows = 0
    # A text with several entries gets several rows, and apps keep their order.
    for word in sorted(table, key=sort_key):
        for entry in table[word]:
            index += word.encode() + b"\0" + places[entry["id"]]
            rows += 1
    info = (
        "StarDict's dict ifo file\nversion=2.4.2\n"
        f"bookname={title}\nwordcount={rows}\nidxfilesize={len(index)}\n"
        f"author={NAME}\ndate={date_of(revision)}\nsametypesequence=h\n"
    )
    return {f"{name}.ifo": info.encode(), f"{name}.idx": bytes(index), f"{name}.dict.dz": dictzip(bytes(data)),
            f"{name}.css": STYLE_SHEET.encode()}


def export(out, revision):
    terms, kanji = load_entries()
    contents = {
        "words": (terms, lookup_table(terms)),
        "kanji": (kanji, {entry["char"]: [entry] for entry in kanji}),
    }
    for lang in LANGUAGES:
        archive = out / f"stardict-{lang}.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for content, (entries, table) in contents.items():
                name = f"{NAME_LATIN}-{content}-{lang}"
                files = dictionary_files(name, TITLES[content, lang], revision, entries, table, lang)
                for file_name, data in files.items():
                    z.writestr(f"{name}/{file_name}", data)
        print(f"{archive}: {archive.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    run(export, __doc__)
