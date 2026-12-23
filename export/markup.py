"""Entries as HTML: the full look for apps with style sheets, and a plain one for e-readers."""
from html import escape

from common import FURIGANA, KANJI_LABELS, KIND_LABELS, furigana_parts, headwords

READING_LABELS = {"en": ("On", "Kun"), "ja": ("音", "訓")}
MOST_OTHER_SPELLINGS = 6

# Colours come from the app, so the entries fit its light and dark themes.
CSS = """\
.kotonohate { line-height: 1.6; margin: 0.4em 0 1em; }
.kotonohate .head { margin-bottom: 0.15em; }
.kotonohate .word { font-size: 1.35em; font-weight: bold; }
.kotonohate .reading { margin-left: 0.5em; }
.kotonohate .also, .kotonohate .facts, .kotonohate .related { font-size: 0.85em; }
.kotonohate .also { margin-left: 0.6em; opacity: 0.75; }
.kotonohate .kind { font-size: 0.75em; margin-left: 0.6em; padding: 0 0.45em; border: 1px solid; border-radius: 0.3em; opacity: 0.75; }
.kotonohate .facts { opacity: 0.85; }
.kotonohate .related { margin-top: 0.3em; }
.kotonohate .related a { text-decoration: none; }
.kotonohate rt { font-size: 0.55em; }
"""


def with_ruby(text):
    """Readings over the kanji. Where an app can't do that, they show in brackets instead."""
    return "".join(
        escape(part, quote=False) if isinstance(part, str)
        else f"<ruby>{escape(part[0])}<rp>(</rp><rt>{escape(part[1])}</rt><rp>)</rp></ruby>"
        for part in furigana_parts(text)
    )


def without_ruby(text):
    """召(め)し上(あ)がる: no space before the bracket, because readings often stand inside a word."""
    return escape(FURIGANA.sub(r"\1(\2)", text), quote=False)


def other_spellings(entry):
    """The ways to write the entry besides the leading one, a differing reading in brackets."""
    first, *others = headwords(entry)
    shown = [
        word if reading in ("", first[1]) or reading == first[0] else f"{word} ({reading})"
        for word, reading in others
    ]
    return list(dict.fromkeys(shown))[:MOST_OTHER_SPELLINGS]


def kanji_facts(entry, lang):
    on, kun = READING_LABELS[lang]
    labels = KANJI_LABELS[lang]
    facts = []
    if entry["on"]:
        facts.append(f"{on} {'・'.join(entry['on'])}")
    if entry["kun"]:
        facts.append(f"{kun} {'・'.join(entry['kun'])}")
    if entry.get("strokes"):
        facts.append(f"{entry['strokes']} strokes" if lang == "en" else f"{entry['strokes']}画")
    if entry.get("level"):
        facts.append(entry["level"])
    if entry.get("similar"):
        facts.append(f"{labels['similar']} {' '.join(entry['similar'])}")
    return facts


def full_html(entry, lang, link):
    """link turns a related word into its address in the app, or None if there is no such entry."""
    if "char" in entry:
        facts = "".join(f"<div>{escape(fact, quote=False)}</div>" for fact in kanji_facts(entry, lang))
        return (
            f'<div class="kotonohate"><div class="head"><span class="word" lang="ja">{entry["char"]}</span></div>'
            f'<div class="text" lang="{lang}">{with_ruby(entry["text"][lang])}</div>'
            f'<div class="facts" lang="{lang}">{facts}</div></div>'
        )
    word, reading = headwords(entry)[0]
    head = f'<span class="word" lang="ja">{escape(word, quote=False)}</span>'
    if reading:
        head += f' <span class="reading" lang="ja">{escape(reading, quote=False)}</span>'
    others = other_spellings(entry)
    if others:
        head += f' <span class="also" lang="ja">{escape("・".join(others), quote=False)}</span>'
    if entry["kind"] in KIND_LABELS[lang]:
        head += f' <span class="kind" lang="{lang}">{KIND_LABELS[lang][entry["kind"]][0]}</span>'
    html = f'<div class="kotonohate"><div class="head">{head}</div>'
    if "facts" in entry:
        html += f'<div class="facts" lang="{lang}">{with_ruby(entry["facts"][lang])}</div>'
    html += f'<div class="text" lang="{lang}">{with_ruby(entry["text"][lang])}</div>'
    if entry.get("related"):
        related = []
        for other in entry["related"]:
            address = link(other)
            shown = escape(other, quote=False)
            related.append(f'<a href="{escape(address)}">{shown}</a>' if address else f"<span>{shown}</span>")
        html += f'<div class="related" lang="ja">{"　".join(related)}</div>'
    return html + "</div>"


def simple_html(entry, lang):
    """For the pop-ups of e-readers: no style sheet, no links, readings in brackets."""
    if "char" in entry:
        facts = " · ".join(kanji_facts(entry, lang))
        return (
            f"<p><b>{entry['char']}</b></p><p>{without_ruby(entry['text'][lang])}</p>"
            + (f"<p><small>{escape(facts, quote=False)}</small></p>" if facts else "")
        )
    word, reading = headwords(entry)[0]
    head = f"<b>{escape(word, quote=False)}</b>"
    if reading:
        head += f" {escape(reading, quote=False)}"
    small = [escape("・".join(other_spellings(entry)), quote=False)]
    if "facts" in entry:
        small.append(without_ruby(entry["facts"][lang]))
    elif entry["kind"] in KIND_LABELS[lang]:
        small.append(KIND_LABELS[lang][entry["kind"]][0])
    if any(small):
        head += f" <small>{' · '.join(filter(None, small))}</small>"
    html = f"<p>{head}</p><p>{without_ruby(entry['text'][lang])}</p>"
    if entry.get("related"):
        html += f"<p><small>→ {escape(' · '.join(entry['related']), quote=False)}</small></p>"
    return html
