"""Which entries a looked-up text leads to.

Yomitan and KOReader undo conjugation and match readings by themselves. The other
apps only find what is listed, so every spelling, reading and inflected form of
every entry goes into one table: text -> entries, the best match first.
"""
from collections import defaultdict

from common import conjugations, headwords, without_marks
from inflect import inflect

SPELLING, SELDOM, READING, FORM = range(4)


def lookup_table(terms, kanji=(), forms=(), most=None, normalize=str):
    """text -> list of entries.

    Entries written that way come first, then the ones seldom written that way, then the
    ones read that way, then the ones with such a form; within each group the common words
    lead. forms names the groups of inflected forms to add (see inflect.py). most limits
    the entries for one text; the ones written that way always stay. normalize changes
    each text to how the app looks it up.
    """
    found = defaultdict(dict)  # text -> {number of the entry: how good the match is}
    entries = [*terms, *kanji]

    def add(text, number, match):
        text = normalize(text)
        if text:
            known = found[text].get(number)
            if known is None or match < known:
                found[text][number] = match

    for number, entry in enumerate(terms):
        for (word, reading), pos in zip(headwords(entry), conjugations(entry)):
            spelling = SELDOM if word in entry.get("seldom", ()) else SPELLING
            for text, match in ((word, spelling), (reading, READING)):
                if not text:
                    continue
                add(text, number, match)
                # はぁ? is also found as はぁ, and 〜星人 as 星人.
                add(without_marks(text), number, max(match, READING))
                inflected = inflect(text, pos)
                for group in forms:
                    for form in getattr(inflected, group):
                        add(form, number, FORM)
    for number, entry in enumerate(kanji, len(terms)):
        add(entry["char"], number, SELDOM)

    table = {}
    for text, matches in found.items():
        # A kanji comes after the words written with it alone, and of two words that are
        # equally common, the one that leads with this spelling comes first.
        numbers = sorted(matches, key=lambda n: (
            matches[n], "char" in entries[n],
            (normalize(entries[n].get("word", "")) != text) - entries[n].get("common", 0), n))
        if most:
            numbers = [n for place, n in enumerate(numbers) if place < most or matches[n] <= SELDOM]
        table[text] = [entries[n] for n in numbers]
    return table


def home_texts(table):
    """ids of the entries -> the text to file them under: the word itself, or the shortest that leads there."""
    home = {}
    for text, entries in table.items():
        ids = tuple(entry["id"] for entry in entries)
        rank = text != entries[0].get("word"), len(text), text
        if ids not in home or rank < home[ids]:
            home[ids] = rank
    return {ids: text for ids, (_, _, text) in home.items()}
