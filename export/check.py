"""Read finished dictionaries back and check that the entries are found in them.

    python3 export/check.py OUT_FOLDER FORMAT [FORMAT ...]

The readers here know nothing of the exporters, only of the file formats: they open a
file the way an app does and look every spelling and reading up.
"""
import gzip
import json
import os
import re
import struct
import subprocess
import sys
import zipfile
import zlib
from html import unescape
from pathlib import Path

from common import FURIGANA, LANGUAGES, NAME_LATIN, as_hiragana, as_katakana, headwords, load_entries

# Conjugated forms that must lead to the word behind them.
SAMPLE_FORMS = {
    "食べた": "食べる", "行った": "行く", "書いて": "書く", "読まない": "読む", "高かった": "高い", "来ます": "来る",
    "できた": "できる", "拳を握った": "拳を握る", "乗した": "乗す",
}
# Yomitan undoes conjugation itself and needs the right code for it on each row: (word, reading) -> code.
SAMPLE_RULES = {
    ("できる", ""): "v1", ("出来る", "できる"): "v1", ("握る", "にぎる"): "v5", ("乗せる", "のせる"): "v1",
    ("乗す", "のす"): "v5", ("信ずる", "しんずる"): "vz", ("為る", "する"): "vs", ("来る", "くる"): "vk",
    ("高い", "たかい"): "adj-i", ("もう", ""): "",
}
KANJI = re.compile("[㐀-䶿一-鿿]")
IN_BRACKETS = re.compile(r"<rp>.*?</rp>|<rt>.*?</rt>")
KATAKANA = re.compile("[ァ-ヴヷ-ヺ][ァ-ヴヷ-ヺー]*")
TAG = re.compile(r"<[^>]*>")
LINK = re.compile(r'href="(?:entry|bword)://([^"]*)"')


def visible(html):
    """The text of an article, without the readings over the kanji."""
    return unescape(TAG.sub("", IN_BRACKETS.sub("", html)))


def entries_in(article):
    return article.count('<div class="kotonohate">') or article.count("<hr/>") + 1


def expected_text(entry, lang, brackets):
    return FURIGANA.sub(r"\1(\2)" if brackets else r"\1", entry["text"][lang])


def expected_entries(entries):
    """text -> the entries that are written or read that way."""
    expected = {}
    for entry in entries:
        texts = [entry["char"]] if "char" in entry else [t for pair in headwords(entry) for t in pair if t]
        for text in dict.fromkeys(texts):
            expected.setdefault(text, []).append(entry)
    return expected


def check_articles(find, entries, lang, forms=False, brackets=False, most=None, texts=None):
    """Look the texts up, or all there are. find(text) returns the article, or None. Returns what is wrong."""
    wrong = []
    expected = expected_entries(entries)
    for text in texts or expected:
        there = expected[text]
        article = find(text) or ""
        shown = visible(article)
        missing = [e["id"] for e in there if expected_text(e, lang, brackets) not in shown]
        # Of very many homophones only the most common are shown.
        if missing and not (most and entries_in(article) >= most):
            wrong.append(f"{text} doesn't show {', '.join(missing[:5])}")
    if forms:
        for form, word in SAMPLE_FORMS.items():
            shown = visible(find(form) or "")
            if not any(expected_text(e, lang, brackets) in shown for e in expected.get(word, [])):
                wrong.append(f"{form} doesn't lead to {word}")
    return wrong


def check_links(articles, words):
    links = {unescape(link) for article in articles for link in LINK.findall(article)}
    return [f"link to {link}, which isn't there" for link in sorted(links - set(words))]


def check_yomitan(out, terms, kanji):
    for lang in LANGUAGES:
        for content, entries in (("terms", terms), ("kanji", kanji)):
            name = f"{content}-{lang}.zip"
            wrong = []
            with zipfile.ZipFile(out / name) as z:
                files = {n: json.loads(z.read(n)) for n in z.namelist() if n.endswith(".json")}
            if files["index.json"]["format"] != 3:
                wrong.append("index.json is not of format 3")
            wrong += wrong_updates(out, name, files["index.json"])
            tags = {tag[0] for tag in files["tag_bank_1.json"]}
            rows = [row for n, bank in files.items() if n.startswith(("term_bank", "kanji_bank")) for row in bank]
            found = {}
            if content == "terms":
                # Only a leading word may be without a reading in kana: an emoticon, or letters.
                unread = {entry["word"] for entry in entries if "reading" not in entry}
                rules = {}
                for row in rows:
                    word, reading, tag, rule, _, content_, _, _ = row
                    if tag and tag not in tags:
                        wrong.append(f"{word} has the unknown tag {tag}")
                    for text in {word, reading}:
                        found.setdefault(text, []).append(content_)
                    problem = wrong_reading(word, reading)
                    if problem:
                        wrong.append(problem)
                    if not reading and KANJI.search(word) and word not in unread:
                        wrong.append(f"{word} has no reading")
                    rules.setdefault((word, reading), set()).add(rule)
                for key, rule in SAMPLE_RULES.items():
                    if rules.get(key) != {rule}:
                        wrong.append(f"{key[0]} has the code {sorted(rules.get(key, []))}, not {rule or 'none'}")
                text_of = {}
                under = {text: "".join(text_of.setdefault(id(c), plain_content(c)) for c in contents)
                         for text, contents in found.items()}
                # Yomitan also looks a text up all in hiragana and all in katakana.
                shown = {text: "".join(under.get(t, "") for t in dict.fromkeys((text, as_hiragana(text), as_katakana(text))))
                         for text in expected_entries(entries)}
            else:
                for char, _, _, _, meanings, stats in rows:
                    wrong += [f"{char} has the unknown tag {tag}" for tag in set(stats) - tags]
                    found[char] = meanings
                shown = {char: re.sub(r" \([ぁ-ヿ]+\)", "", "".join(meanings)) for char, meanings in found.items()}
            for text, there in expected_entries(entries).items():
                for entry in there:
                    plain = expected_text(entry, lang, False)
                    if plain not in shown.get(text, "") and re.sub(r" \([ぁ-ヿ]+\)", "", plain) not in shown.get(text, ""):
                        wrong.append(f"{text} doesn't show {entry['id']}")
            yield name, len(rows), wrong


def wrong_reading(word, reading):
    """Yomitan joins our entry with other dictionaries, pitch accents and frequencies only where
    word and reading are exactly the same, and the others write the reading with the word's katakana."""
    if not reading:
        return None
    if as_hiragana(reading) == as_hiragana(word):
        return f"{word} has the reading {reading}, which only repeats it"
    for part in KATAKANA.findall(word):
        # ケ alone stands for ヶ and is read が or か: 剣ケ峰.
        if part != "ケ" and part not in reading and as_hiragana(part) in reading:
            return f"{word} has the reading {reading}, which should keep {part}"
    return None


def wrong_updates(out, name, index):
    """What would keep Yomitan from updating this dictionary from the files of a release."""
    if index.get("isUpdatable") is not True:
        return ["index.json doesn't allow updates"]
    wrong = []
    if index["downloadUrl"].rpartition("/")[2] != name:
        wrong.append(f"updates would download {index['downloadUrl']}")
    published = out / index["indexUrl"].rpartition("/")[2]
    if not published.is_file() or json.loads(published.read_text(encoding="utf-8")) != index:
        wrong.append(f"{published.name} is missing or differs from the index.json in the archive")
    return wrong


def plain_content(content):
    """The text of Yomitan's structured content, without the readings over the kanji."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(map(plain_content, content))
    return "" if content.get("tag") == "rt" else plain_content(content.get("content", ""))


def unpack(block):
    """A block of an MDict file: 4 bytes that say how it is packed, a checksum, the data."""
    data = zlib.decompress(block[8:])
    if block[:4] != b"\x02\0\0\0" or struct.unpack(">L", block[4:8])[0] != zlib.adler32(data):
        raise ValueError("damaged block")
    return data


def read_mdict(raw, encoding):
    """All (key, record) pairs of an .mdx or .mdd file, version 2.0."""
    end = "\0".encode(encoding)
    unit = len(end)
    place = 4 + struct.unpack(">L", raw[:4])[0] + 4
    _, count, _, index_size, blocks_size = struct.unpack(">5Q", raw[place:place + 40])
    place += 44
    index, sizes, at = unpack(raw[place:place + index_size]), [], 0
    while at < len(index):
        at += 8
        for _ in range(2):  # the first and the last key of the block
            at += 2 + (struct.unpack(">H", index[at:at + 2])[0] + 1) * unit
        sizes.append(struct.unpack(">Q", index[at:at + 8])[0])
        at += 16
    place += index_size
    keys = []
    for size in sizes:
        data, at = unpack(raw[place:place + size]), 0
        while at < len(data):
            stop = data.index(end, at + 8)
            while (stop - at) % unit:
                stop = data.index(end, stop + 1)
            keys.append((struct.unpack(">Q", data[at:at + 8])[0], data[at + 8:stop].decode(encoding)))
            at = stop + unit
        place += size
    blocks, _, _, _ = struct.unpack(">4Q", raw[place:place + 32])
    place += 32
    sizes = [struct.unpack(">Q", raw[place + 16 * i:place + 16 * i + 8])[0] for i in range(blocks)]
    place += 16 * blocks
    records = []
    for size in sizes:
        records.append(unpack(raw[place:place + size]))
        place += size
    records = b"".join(records)
    if len(keys) != count or place != len(raw):
        raise ValueError("the sizes in the file don't add up")
    stops = [start for start, _ in keys[1:]] + [len(records)]
    return [(key, records[start:stop]) for (start, key), stop in zip(keys, stops)]


def check_mdict(out, terms, kanji):
    for lang in LANGUAGES:
        with zipfile.ZipFile(out / f"mdict-{lang}.zip") as z:
            for content, entries in (("words", terms), ("kanji", kanji)):
                name = f"{NAME_LATIN}-{content}-{lang}"
                pairs = read_mdict(z.read(f"{name}.mdx"), "utf-8")
                articles = {key: record.rstrip(b"\r\n\0").decode() for key, record in pairs}
                wrong = [] if len(articles) == len(pairs) else ["a key stands in the file twice"]

                def find(text):
                    article = articles.get(text, "")
                    return articles.get(article[8:]) if article.startswith("@@@LINK=") else article

                wrong += [f"{key} leads nowhere" for key in articles if not visible(find(key) or "")]
                wrong += check_articles(find, entries, lang, forms=content == "words", most=40)
                wrong += check_links(articles.values(), articles)
                styles = dict(read_mdict(z.read(f"{name}.mdd"), "utf-16-le"))
                sheets = {s for a in articles.values() for s in re.findall(r'stylesheet" href="([^"]*)"', a)}
                wrong += [f"the style sheet {s} is missing" for s in sheets if f"\\{s}" not in styles]
                yield f"mdict-{lang}.zip, {content}", len(articles), wrong


def check_stardict(out, terms, kanji):
    for lang in LANGUAGES:
        with zipfile.ZipFile(out / f"stardict-{lang}.zip") as z:
            for content, entries in (("words", terms), ("kanji", kanji)):
                name = f"{NAME_LATIN}-{content}-{lang}"
                index = z.read(f"{name}/{name}.idx")
                data = gzip.decompress(z.read(f"{name}/{name}.dict.dz"))
                info = dict(line.split("=", 1) for line in z.read(f"{name}/{name}.ifo").decode().splitlines()[1:])
                articles, words, at = {}, [], 0
                while at < len(index):
                    stop = index.index(b"\0", at)
                    start, size = struct.unpack(">LL", index[stop + 1:stop + 9])
                    words.append(index[at:stop])
                    word = index[at:stop].decode()
                    articles[word] = articles.get(word, "") + data[start:start + size].decode()
                    at = stop + 9
                wrong = []
                if int(info["wordcount"]) != len(words) or int(info["idxfilesize"]) != len(index):
                    wrong.append("the sizes in the .ifo file are wrong")
                # Apps search the index by halving it, so its order matters.
                if words != sorted(words, key=lambda word: (word.lower(), word)):
                    wrong.append("the index is not sorted")
                wrong += check_articles(articles.get, entries, lang)
                wrong += check_links(articles.values(), articles)
                yield f"stardict-{lang}.zip, {content}", len(words), wrong


def kobo_file(text):
    """The file in which a Kobo looks for a word, for the kinds of words we have most of."""
    kana = "ぁ" <= text[0] <= "ヿ"
    return text[:2].lower().strip() if kana else text[0] if "一" <= text[0] <= "鿿" else None


def check_kobo(out, terms, kanji):
    import marisa_trie
    as_katakana = {ord(c): ord(c) + 0x60 for c in map(chr, range(0x3041, 0x3097))}

    def looked_up(text):
        return text.translate(as_katakana) if re.fullmatch("[ぁ-ヿ]+", text) else text

    for lang in LANGUAGES:
        articles, wrong = {}, []
        with zipfile.ZipFile(out / f"dicthtml-ja-{lang}.zip") as z:
            index = marisa_trie.Trie()
            index.frombytes(z.read("words"))
            for file_name in z.namelist():
                if file_name == "words":
                    continue
                page = gzip.decompress(z.read(file_name)).decode()
                for name, article in re.findall(r'<a name="([^"]*)" />(.*?)</w>', page, re.DOTALL):
                    name = unescape(name)
                    if name in articles:
                        wrong.append(f"{name} stands there twice")
                    articles[name] = article
                    if kobo_file(name) not in (None, file_name[:-5]):
                        wrong.append(f"{name} stands in {file_name}")
        wrong += [f"{name} is not in the index" for name in articles if name not in index]
        wrong += check_articles(lambda text: articles.get(looked_up(text)), [*terms, *kanji], lang,
                                forms=True, brackets=True, most=10)
        yield f"dicthtml-ja-{lang}.zip", len(articles), wrong


def unpack_palmdoc(data):
    out = bytearray()
    at = 0
    while at < len(data):
        byte = data[at]
        at += 1
        if 1 <= byte <= 8:
            out += data[at:at + byte]
            at += byte
        elif byte < 0x80:
            out.append(byte)
        elif byte >= 0xC0:
            out += bytes((32, byte ^ 0x80))
        else:
            pair = byte << 8 | data[at]
            at += 1
            distance = pair >> 3 & 0x7FF
            for _ in range((pair & 7) + 3):
                out.append(out[-distance])
    return bytes(out)


def kindle_text(raw, start, size):
    """size bytes of the text of a .mobi file."""
    records, = struct.unpack(">H", raw[76:78])
    places = [struct.unpack(">L", raw[78 + 8 * i:82 + 8 * i])[0] for i in range(records)] + [len(raw)]
    header = raw[places[0]:places[1]]
    packing, _, _, text_records, record_size = struct.unpack(">HHLHH", header[:12])
    trailers = struct.unpack(">H", header[242:244])[0]
    text = b""
    for number in range(start // record_size, min(text_records, (start + size) // record_size + 1)):
        record = raw[places[number + 1]:places[number + 2]]
        for bit in range(15, 0, -1):
            if trailers >> bit & 1:  # its size stands at the end, 7 bits to a byte
                length = 0
                for byte in record[-4:]:
                    length = (0 if byte & 0x80 else length) << 7 | byte & 0x7F
                record = record[:-length]
        if trailers & 1:
            record = record[:-((record[-1] & 3) + 1)]
        text += unpack_palmdoc(record) if packing == 2 else record
    skip = start % record_size
    return text[skip:skip + size].decode("utf-8", "ignore")


def check_kindle(out, terms, kanji):
    """Asks kindling's copy of the Kindle's own search, which takes a moment for each word."""
    from kindle import find_kindling
    from kindle_index import misplaced
    kindling = find_kindling()
    words = ["言葉", "ことば", "生", "こうしょう", "スーパー", "龍", "召し上がる", "銀河鉄道の夜", "神々しい", "印象主義",
             "PC", "Tシャツ"]
    for lang in LANGUAGES:
        book = out / f"{NAME_LATIN}-kindle-{lang}.mobi"
        raw = book.read_bytes()

        def find(word):
            said = subprocess.run([kindling, "lookup", str(book), word], capture_output=True, text=True).stdout
            place = re.search(r"resolves .* at text position (\d+)", said)
            return place and kindle_text(raw, int(place[1]), 60_000).split("<mbp:pagebreak")[0]

        wrong = check_articles(find, [*terms, *kanji], lang, forms=True, brackets=True, most=10, texts=words)
        if misplaced(raw):
            wrong.append("the index is not in the order in which a Kindle searches it")
        yield book.name, len(words) + len(SAMPLE_FORMS), wrong


def main():
    checks = {"yomitan": check_yomitan, "mdict": check_mdict, "stardict": check_stardict, "kobo": check_kobo,
              "kindle": check_kindle}
    if len(sys.argv) < 3 or not set(sys.argv[2:]) <= set(checks):
        sys.exit(__doc__)
    terms, kanji = load_entries()
    failed = False
    for name in sys.argv[2:]:
        for file_name, count, wrong in checks[name](Path(sys.argv[1]), terms, kanji):
            print(f"{file_name}: {count:,} looked through, {f'{len(wrong):,} WRONG' if wrong else 'fine'}")
            for line in wrong[:10]:
                print(f"  {line}")
            failed = failed or bool(wrong)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
