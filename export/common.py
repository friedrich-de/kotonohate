"""What every exporter shares: reading the entry files, readings over kanji, labels."""
import json
import re
import sys
from pathlib import Path

ENTRIES = Path(__file__).resolve().parent.parent / "entries"
NAME = "言ノ果テ"
NAME_LATIN = "kotonohate"
LANGUAGES = ("en", "ja")
TITLES = {
    ("words", "en"): f"{NAME} Words (English)",
    ("words", "ja"): f"{NAME} ことば",
    ("kanji", "en"): f"{NAME} Kanji (English)",
    ("kanji", "ja"): f"{NAME} 漢字",
}

# Label shown beside an entry: kind -> (name, tooltip). Plain words get none.
KIND_LABELS = {
    "en": {
        "culture": ("culture", "Culture, customs, history"),
        "place": ("place", "Place"),
        "work": ("work", "Book, film or other work"),
        "person": ("person", "Person"),
        "idiom": ("saying", "Idiom, saying or set phrase"),
    },
    "ja": {
        "culture": ("文化", "文化・風習・歴史"),
        "place": ("地名", "地名"),
        "work": ("作品", "本や映画などの作品"),
        "person": ("人物", "人名"),
        "idiom": ("成句", "慣用句・ことわざ・決まり文句"),
    },
}
KANJI_LABELS = {
    "en": {"level": "Level", "strokes": "Strokes", "similar": "Easily confused with"},
    "ja": {"level": "級", "strokes": "画数", "similar": "似た字"},
}

FURIGANA = re.compile(r"\{([^|{}]+)\|([^{}]+)\}")
MARKS = "〜！!？?…。、"
SEPARATORS = "・＝="  # between the parts of a name

# How the letters are called, in hiragana, for telling them apart from what stands next to them.
_NAMES = {
    "a": "えー|えい", "b": "びー", "c": "しー", "d": "でぃー|でー", "e": "いー", "f": "えふ", "g": "じー", "h": "えいち|えっち",
    "i": "あい", "j": "じぇー|じぇい", "k": "けー|けい", "l": "える", "m": "えむ", "n": "えぬ", "o": "おー", "p": "ぴー",
    "q": "きゅー", "r": "あーる", "s": "えす", "t": "てぃー|てー", "u": "ゆー", "v": "ぶい|ゔぃー", "w": "だぶりゅー|だぶる",
    "x": "えっくす", "y": "わい", "z": "ぜっと|ずぃー|ぜーた",
}
_GREEK_NAMES = {
    "α": "あるふぁ", "β": "べーた", "γ": "がんま", "δ": "でるた", "ε": "いぷしろん|えぷしろん", "ζ": "ぜーた|つぇーた",
    "η": "いーた|えーた", "θ": "しーた|てーた", "ι": "いおた", "κ": "かっぱ", "λ": "らむだ", "μ": "みゅー", "ν": "にゅー",
    "ξ": "ぐざい|くさい|くしー", "ο": "おみくろん", "π": "ぱい", "ρ": "ろー", "σ": "しぐま", "τ": "たう",
    "υ": "うぷしろん|ゆぷしろん", "φ": "ふぁい|ふぃー", "χ": "かい", "ψ": "ぷさい|ぷしー", "ω": "おめが",
}
LETTER_NAMES = {
    letter: names
    for small, names in _NAMES.items()
    for letter in (small, small.upper(), chr(ord(small) + 0xFEE0), chr(ord(small.upper()) + 0xFEE0))
}
LETTER_NAMES.update({letter: names for small, names in _GREEK_NAMES.items() for letter in (small, small.upper())})


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def load_entries():
    terms = [e for path in ENTRIES.glob("terms/*.jsonl") for e in read_jsonl(path)]
    kanji = read_jsonl(ENTRIES / "kanji.jsonl")
    return sorted(terms, key=lambda e: e["id"]), sorted(kanji, key=lambda e: e["id"])


def without_marks(text):
    return "".join(c for c in text if c not in MARKS)


def reading_of(word, reading):
    """A spelling without the 〜 or ! of the leading form gets its reading without them too."""
    for mark in MARKS:
        if mark not in word:
            reading = reading.replace(mark, "")
    return "" if reading == word else reading


def headwords(entry):
    """Every way to write the entry, the leading one first, as (word, reading or "")."""
    reading = entry.get("reading", "")
    # A word in kana has no reading of its own, yet it is the reading of its spellings in kanji: 事 under こと.
    itself = "" if reading else as_hiragana(kana_of(entry["word"]) or "")
    pairs = [(w, reading or (itself if kana_of(w) is None else "")) for w in [entry["word"], *entry.get("spellings", [])]]
    pairs += [(f["word"], f["reading"]) for f in entry.get("forms", [])]
    return [(word, reading_of(word, kana)) for word, kana in pairs]


def conjugations(entry):
    """How each of the headwords() inflects: the entry's `pos`, unless a form has one of its own."""
    pos = entry.get("pos")
    same_reading = 1 + len(entry.get("spellings", []))
    return [pos] * same_reading + [form.get("pos", pos) or None for form in entry.get("forms", [])]


def as_hiragana(text):
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


def as_katakana(text):
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in text)


def _runs(word):
    """Split a word into stretches of one kind: katakana, hiragana, letters, other (kanji, digits) and signs."""
    runs = []
    for c in word:
        if c == "ー" and runs and runs[-1][0] in ("katakana", "hiragana"):
            kind = runs[-1][0]
        elif "ァ" <= c <= "ヴ" or "ヷ" <= c <= "ヺ":  # ヵ and ヶ are read like kanji: 三ヶ月
            kind = "katakana"
        elif "ぁ" <= c <= "ゖ":
            kind = "hiragana"
        elif c in LETTER_NAMES:
            kind = "letters"
        elif c.isalnum() or c in "々〆ヵヶ":
            kind = "other"
        else:
            kind = "signs"
        if runs and runs[-1][0] == kind:
            runs[-1][1] += c
        else:
            runs.append([kind, c])
    return runs


def _ways(runs):
    """How the stretches may stand in the reading, the likeliest way first.

    Letters are spelled out (Ｔ, てぃー) or read as a word (ＶＩＰ, びっぷ), and both are written
    in katakana. A single letter read another way is a sign for a Japanese word (ｗ, わら). Next to
    kanji or digits only spelling tells where the letters end (ＡＢ型, えーびーがた). At last,
    kanji and letters may have no part in the reading at all (好ハオ, はお).
    """
    kinds = [kind for kind, _ in runs]
    ways = []
    for single, long, other in (("spelled", "spelled", "other"), ("spelled", "word", "other"),
                                ("other", "word", "other"), ("other", "word", "signs"), ("signs", "signs", "signs")):
        way = []
        for i, (kind, text) in enumerate(runs):
            if kind == "letters":
                kind = single if len(text) == 1 else long
                if kind == "word" and "other" in kinds[max(i - 1, 0):i + 2]:
                    kind = other
            elif kind == "other":
                kind = other
            way.append(kind)
        if way not in ways:
            ways.append(way)
    return ways


def _aligned(runs, way, reading):
    """The part of the reading that belongs to each stretch, or None if they don't fit together."""
    pattern = ""
    for (_, text), kind in zip(runs, way):
        if kind in ("katakana", "hiragana"):
            part = re.escape(as_hiragana(text))
        elif kind == "spelled":
            part = "".join(f"(?:{LETTER_NAMES[c]})" for c in text)
        elif kind == "signs":
            part = "[^ぁ-ゖ]*?"  # not read, or in the reading as they are
        else:
            part = ".+?"
        pattern += f"({part})"
    match = re.fullmatch(pattern, reading)
    return match and match.groups()


def reading_key(word, reading):
    """The reading as dictionaries for Yomitan write it: the word's katakana stays, and letters are read in katakana.

    ゴミ袋 ごみぶくろ -> ゴミぶくろ, Ｔシャツ てぃーしゃつ -> ティーシャツ, アルバイト あるばいと -> "" (same as the word).

    Yomitan joins an entry with those of other dictionaries, and with pitch accents and
    frequencies, only where word and reading are exactly the same, so ours must be written
    the way theirs are. Where word and reading can't be matched up, the reading stays as it is.
    """
    if not reading or reading == word:
        return ""
    runs = _runs(word)
    for way in _ways(runs):
        parts = _aligned(runs, way, reading)
        if parts is not None:
            key = ""
            for i, ((kind, text), now, part) in enumerate(zip(runs, way, parts)):
                beside = {*way[max(i - 1, 0):i], *way[i + 1:i + 2]}
                if kind == "katakana":
                    key += text
                elif (kind == "signs" and not part and 0 < i < len(way) - 1 and set(text) <= set(SEPARATORS)
                      and beside <= {"katakana", "hiragana", "spelled", "word"} and beside != {"word"}):
                    key += text  # the dot of a name stays as well: サン・マリノきょうわこく
                else:
                    key += as_katakana(part) if now in ("spelled", "word") else part
            break
    else:
        kinds = {kind for kind, _ in runs}
        if "katakana" in kinds and kinds <= {"katakana", "signs"}:
            # A katakana word whose reading spells a sound another way: ルームメイト, るーむめーと.
            key = as_katakana(reading)
        else:
            # No fit, as when a spelling leaves out part of what is read. Keep the katakana that is found, in order.
            key, done, skipped = "", 0, 0
            for kind, text in runs:
                if kind in ("katakana", "hiragana"):
                    at = reading.find(as_hiragana(text), done + skipped)
                    if at >= 0:
                        key += reading[done:at] + (text if kind == "katakana" else reading[at:at + len(text)])
                        done, skipped = at + len(text), 0
                elif kind != "signs":
                    skipped = 1  # kanji and letters take up at least one sound
            key += reading[done:]
    # A word in kana needs no reading, with or without its signs: ラブライブ！, ダライ・ラマ.
    return "" if key in (word, kana_of(word)) else key


def kana_of(word):
    """A word without its signs if it is all kana, else nothing: アイスクリーム・ソーダ -> アイスクリームソーダ."""
    runs = _runs(word)
    if any(kind not in ("katakana", "hiragana", "signs") for kind, _ in runs):
        return None
    return "".join(text for kind, text in runs if kind != "signs")


def furigana_parts(text):
    """Split at {漢字|かんじ}: plain strings, and (kanji, reading) pairs."""
    parts = []
    end = 0
    for match in FURIGANA.finditer(text):
        if match.start() > end:
            parts.append(text[end:match.start()])
        parts.append((match[1], match[2]))
        end = match.end()
    if end < len(text):
        parts.append(text[end:])
    return parts


def plain_furigana(text):
    """For apps that can't put a reading over a word: 漢字 (かんじ)."""
    return FURIGANA.sub(r"\1 (\2)", text)


def date_of(revision):
    """2026.12.23.3 -> 2026.12.23"""
    return ".".join(revision.split(".")[:3])


def run(export, usage):
    """Start an exporter from the command line: OUT_FOLDER REVISION."""
    if len(sys.argv) != 3 or not re.fullmatch(r"\d{4}\.\d{1,2}\.\d{1,2}(\.\d+)?", sys.argv[2]):
        sys.exit(usage)
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    export(out, sys.argv[2])
