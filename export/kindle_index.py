"""Puts the index of a Kindle dictionary into the order in which a Kindle searches it.

A Kindle finds a word by halving the index over and over. It compares by fixed weights:
ア counts as あ, A as a, digits and Latin letters come before kana, and 々, ・ or ! count for
nothing. kindling-cli 0.46.4 sorts Japanese dictionaries slightly differently. With 236,000
entries that hid up to 17,000 of 2.4 million texts, among them 神々しい and 印象主義, because a
misplaced text also hides others around it.

The weights were measured on Kindles by the authors of kindling, who describe them in their
README under "How a Kindle finds a headword" and use them for other languages:
https://github.com/open-greek/kindling
"""
import struct
import unicodedata

HALF_WIDTH = "をぁぃぅぇぉゃゅょっ-あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわん"
NO_WEIGHT = (
    (0x2000, 0x206F), (0x2190, 0x23FF), (0x2500, 0x27FF), (0x2900, 0x2BFF), (0x3001, 0x3040), (0x3099, 0x309E),
    (0x30A0, 0x30A0), (0x30FB, 0x30FF), (0xAC00, 0xD7A3), (0xFF00, 0xFF0F), (0xFF1A, 0xFF20), (0xFF3B, 0xFF40),
    (0xFF5B, 0xFF65), (0xFF70, 0xFF70), (0xFF9E, 0xFF9F),
)
# ー is stored as a sign for the vowel it lengthens, ヴ ヵ ヶ count as う か け.
SPECIAL = {
    0x3094: "う", 0x3095: "あ", 0x3096: "い", 0x3097: "う", 0x3098: "え", 0x309F: "お",
    0x30F4: "う", 0x30F5: "か", 0x30F6: "け", 0x3000: " ", 0xA0: " ",
    **{ord(char): base for char, base in zip("¹²³µØøÐðĐđŁłıÞþ", "123mooddddllitt")},
}


def weight(code):
    """The character that a character counts as, or "" if it counts for nothing."""
    if code in SPECIAL:
        return SPECIAL[code]
    if any(first <= code <= last for first, last in NO_WEIGHT):
        return ""
    if 0x30A1 <= code <= 0x30F3:
        return chr(code - 0x60)
    if 0x30F7 <= code <= 0x30FA:
        return chr(code - 0x68)
    if 0xFF10 <= code <= 0xFF5A:  # full-width digits and letters
        return chr(code - 0xFEE0).lower()
    if 0xFF66 <= code <= 0xFF9D:
        return HALF_WIDTH[code - 0xFF66]
    if code < 0x300:
        base = unicodedata.normalize("NFD", chr(code))[0].lower()
        return base if base == " " or base.isascii() and base.isalnum() else ""
    return chr(code)


class Weights(dict):
    """For str.translate: what each stored character counts as, worked out when it first comes up."""

    def __init__(self, table):
        super().__init__()
        self.table = table  # kana are stored as their number in this table

    def __missing__(self, code):
        self[code] = weight(self.table[code] if code < len(self.table) else code)
        return self[code]


def records_of(raw):
    """The records of a .mobi file. The first one describes the book."""
    count, = struct.unpack(">H", raw[76:78])
    places = [struct.unpack(">L", raw[78 + 8 * i:82 + 8 * i])[0] for i in range(count)] + [len(raw)]
    return [raw[start:end] for start, end in zip(places, places[1:])]


def write_records(raw, records):
    """The file with other records. Their number stays, so their numbers do too."""
    place = struct.unpack(">L", raw[78:82])[0]
    front = bytearray(raw[:place])
    for i, record in enumerate(records):
        front[78 + 8 * i:82 + 8 * i] = struct.pack(">L", place)
        place += len(record)
    return bytes(front) + b"".join(records)


def index_place(records):
    """The number of the index's head record, and how many records of words follow it."""
    head, = struct.unpack(">L", records[0][40:44])
    return head, struct.unpack(">L", records[head][24:28])[0]


def items_of(record):
    """An index record holds items and, after the letters IDXT, the place of each."""
    end, count = struct.unpack(">LL", record[20:28])
    places = [*struct.unpack(f">{count}H", record[end + 4:end + 4 + 2 * count]), end]
    return [record[start:stop] for start, stop in zip(places, places[1:])]


def weights_of(head):
    kind, count, _, place = struct.unpack(">4L", head[164:180])
    if kind != 0 or head[place:place + 4] != b"ORDT":
        raise ValueError("this index is stored in another way than kindling 0.46.4 does it")
    return Weights(struct.unpack(f">{count}H", head[place + 4:place + 4 + 2 * count]))


def search_key(item, weights):
    """What a Kindle compares. Each item starts with the length of its text."""
    text = item[1:1 + item[0]].decode("utf-16-be", "surrogatepass")
    return text.translate(weights).encode("utf-16-be", "surrogatepass")


def with_items(record, items, start):
    """The record with these items, the first one at start."""
    places, place = [], start
    for item in items:
        places.append(place)
        place += len(item)
    front = bytearray(record[:start])
    front[20:28] = struct.pack(">LL", place, len(items))
    return bytes(front) + b"".join(items) + b"IDXT" + struct.pack(f">{len(items)}H", *places)


def with_groups(records, groups):
    """The records with each group of items in one index record, and the head that leads to them."""
    head_number, _ = index_place(records)
    head = records[head_number]
    records = list(records)
    routes = []
    for number, items in enumerate(groups, head_number + 1):
        record = with_items(records[number], items, 192)
        records[number] = record + bytes(len(record) % 2)
        last = items[-1]
        routes.append(last[:1 + last[0]] + struct.pack(">H", len(items)))
    # The head holds the last text of each record, and behind that two tables, which move.
    first, = struct.unpack(">H", head[struct.unpack(">L", head[20:24])[0] + 4:][:2])
    tables = struct.unpack(">LL", head[172:180])
    new = bytearray(with_items(head, routes, first))
    for field, start, end in ((172, tables[0], tables[1]), (176, tables[1], len(head))):
        new += bytes(-len(new) % 4)
        new[field:field + 4] = struct.pack(">L", len(new))
        new += head[start:end]
    records[head_number] = bytes(new)
    return records


def misplaced(raw):
    """How many texts of the index stand before one that a Kindle expects first."""
    records = records_of(raw)
    head, count = index_place(records)
    weights = weights_of(records[head])
    keys = [search_key(item, weights) for record in records[head + 1:head + 1 + count] for item in items_of(record)]
    return sum(one > next_one for one, next_one in zip(keys, keys[1:]))


def sort_index(raw):
    records = records_of(raw)
    head, count = index_place(records)
    weights = weights_of(records[head])
    items = [item for record in records[head + 1:head + 1 + count] for item in items_of(record)]
    items.sort(key=lambda item: search_key(item, weights))
    share = sum(len(item) + 2 for item in items) / count
    groups, filled = [[] for _ in range(count)], 0
    for item in items:
        groups[int(filled / share)].append(item)
        filled += len(item) + 2
    return write_records(raw, with_groups(records, groups))
