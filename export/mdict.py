"""Build the MDict dictionaries, for GoldenDict, MDict, Eudic and other apps.

    python3 export/mdict.py OUT_FOLDER REVISION

Writes mdict-en.zip and mdict-ja.zip. Each holds two dictionaries, words and kanji,
as an .mdx file with the entries and an .mdd file with the style sheet.

The format is described at https://github.com/zhansliu/writemdict/blob/master/fileformat.md
"""
import struct
import zipfile
import zlib
from html import escape

from common import LANGUAGES, NAME, NAME_LATIN, TITLES, date_of, load_entries, run
from lookup import home_texts, lookup_table
from markup import CSS, full_html

KEY_BLOCK = 32 * 1024
RECORD_BLOCK = 64 * 1024
STYLE_SHEET = f"{NAME_LATIN}.css"
MOST_ENTRIES = 40  # for one text, such as a single kana


def pack(data):
    return b"\x02\0\0\0" + struct.pack(">L", zlib.adler32(data)) + zlib.compress(data, 9)


def blocks_of(items, limit):
    """Group (size, item) pairs into blocks of about limit bytes."""
    block, size = [], 0
    for item_size, item in items:
        if block and size + item_size > limit:
            yield block
            block, size = [], 0
        block.append(item)
        size += item_size
    if block:
        yield block


def mdict_file(header, records, encoding):
    """records: sorted (key, content in bytes) pairs. encoding: that of the keys."""
    unit = len("a".encode(encoding))
    end = "\0".encode(encoding)
    header = (header + "\r\n\0").encode("utf-16-le")
    parts = [struct.pack(">L", len(header)), header, struct.pack("<L", zlib.adler32(header))]

    keys, position = [], 0
    for key, content in records:
        raw = key.encode(encoding)
        keys.append((len(raw) + 8 + unit, (raw, position)))
        position += len(content)
    key_index, key_blocks = bytearray(), []
    for block in blocks_of(keys, KEY_BLOCK):
        data = b"".join(struct.pack(">Q", place) + raw + end for raw, place in block)
        packed = pack(data)
        key_index += struct.pack(">Q", len(block))
        for raw in (block[0][0], block[-1][0]):
            key_index += struct.pack(">H", len(raw) // unit) + raw + end
        key_index += struct.pack(">QQ", len(packed), len(data))
        key_blocks.append(packed)
    packed_index = pack(bytes(key_index))
    summary = struct.pack(
        ">5Q", len(key_blocks), len(records), len(key_index), len(packed_index), sum(map(len, key_blocks)))
    parts += [summary, struct.pack(">L", zlib.adler32(summary)), packed_index, *key_blocks]

    record_index, record_blocks = bytearray(), []
    for block in blocks_of(((len(content), content) for _, content in records), RECORD_BLOCK):
        data = b"".join(block)
        packed = pack(data)
        record_index += struct.pack(">QQ", len(packed), len(data))
        record_blocks.append(packed)
    parts += [
        struct.pack(">4Q", len(record_blocks), len(records), len(record_index), sum(map(len, record_blocks))),
        bytes(record_index), *record_blocks,
    ]
    return b"".join(parts)


def attributes(title, revision, **more):
    year, month, day = date_of(revision).split(".")
    values = {
        "GeneratedByEngineVersion": "2.0", "RequiredEngineVersion": "2.0", "Encrypted": "No",
        "CreationDate": f"{int(year)}-{int(month)}-{int(day)}", "Compact": "No", "Compat": "No",
        "KeyCaseSensitive": "No", "StripKey": "No", "Title": title, "Description": f"{NAME} {revision}",
        "DataSourceFormat": "106", "StyleSheet": "", **more,
    }
    return " ".join(f'{name}="{escape(value)}"' for name, value in values.items())


def article_records(table, lang):
    """One record for each text.

    Texts that lead to the same entries share one article, and all but one of them are
    links to it. So each link has a single target, which every app can follow.
    """
    home = home_texts(table)

    def link(word):
        return f"entry://{word}" if word in table else None

    html = {}
    records = []
    for text in sorted(table, key=lambda text: (text.lower(), text)):
        entries = table[text]
        target = home[tuple(entry["id"] for entry in entries)]
        if target != text:
            content = f"@@@LINK={target}\r\n"
        else:
            for entry in entries:
                if entry["id"] not in html:
                    html[entry["id"]] = full_html(entry, lang, link)
            content = f'<link rel="stylesheet" href="{STYLE_SHEET}">' + "".join(html[e["id"]] for e in entries) + "\r\n"
        records.append((text, content.encode() + b"\0"))
    return records


def export(out, revision):
    terms, kanji = load_entries()
    contents = {
        "words": lookup_table(terms, forms=("core", "more"), most=MOST_ENTRIES),
        "kanji": {entry["char"]: [entry] for entry in kanji},
    }
    for lang in LANGUAGES:
        archive = out / f"mdict-{lang}.zip"
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_STORED) as z:
            for content, table in contents.items():
                name = f"{NAME_LATIN}-{content}-{lang}"
                title = TITLES[content, lang]
                mdx = f'<Dictionary {attributes(title, revision, Encoding="UTF-8", Format="Html")}/>'
                mdd = f'<Library_Data {attributes(title, revision, Encoding="", Format="")}/>'
                z.writestr(f"{name}.mdx", mdict_file(mdx, article_records(table, lang), "utf-8"))
                z.writestr(f"{name}.mdd", mdict_file(mdd, [(f"\\{STYLE_SHEET}", CSS.encode())], "utf-16-le"))
        print(f"{archive}: {archive.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    run(export, __doc__)
