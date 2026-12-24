"""The inflected forms of verbs and adjectives, for apps that can't undo them.

    inflect("書く", "godan-ku")
        .core   the plain forms: 書きます, 書かない, 書いて, 書いた, 書けば, 書ける …
        .more   the longer ones: 書きました, 書かなかった, 書いている, 書かれない …
        .stems  the parts of forms that an e-reader may select: 書か in 書かなかった
"""
from typing import NamedTuple

# ending: the sounds before ない, ます, ば and う, then the て and た forms
GODAN = {
    "う": ("わ", "い", "え", "お", "って", "った"),
    "つ": ("た", "ち", "て", "と", "って", "った"),
    "る": ("ら", "り", "れ", "ろ", "って", "った"),
    "く": ("か", "き", "け", "こ", "いて", "いた"),
    "ぐ": ("が", "ぎ", "げ", "ご", "いで", "いだ"),
    "ぬ": ("な", "に", "ね", "の", "んで", "んだ"),
    "ぶ": ("ば", "び", "べ", "ぼ", "んで", "んだ"),
    "む": ("ま", "み", "め", "も", "んで", "んだ"),
    "す": ("さ", "し", "せ", "そ", "して", "した"),
}
# 行って, not 行いて
IKU = ("行く", "いく", "逝く", "往く", "ゆく")
# 問うて, not 問って
TOU = ("問う", "訪う", "乞う", "請う", "恋う", "とう", "こう", "給う", "たまう", "のたまう")
# くださいます and ください, not くださります and くだされ
HONORIFIC = ("くださる", "下さる", "なさる", "いらっしゃる", "おっしゃる", "仰る", "ござる", "御座る")
ARU = ("ある", "有る", "在る")
AFTER_PARTICLE = tuple(particle + aru for particle in "がでもは" for aru in ARU)
# Polite endings don't inflect like the verbs they look like.
FIXED = {
    "だ": ["だった", "だったら"],
    "だろう": ["だろ"],
    "です": ["でした", "でしょう", "でして"],
    "ます": ["ました", "ません", "ませんでした", "ましょう", "まして"],
}

AFTER_MASU_STEM = (
    "ました", "ません", "ませんでした", "ましょう", "まして", "たい", "たかった", "たくない", "たく", "ながら", "そう", "なさい",
)
AFTER_NAI_STEM = ("なかった", "なくて", "なければ", "なきゃ", "なく", "ず", "ずに", "ぬ")
AFTER_TE = ("いる", "いた", "る", "た")
AFTER_TA = ("ら", "り")
# The potential, passive and causative are verbs of their own that end in る.
AFTER_NEW_VERB = ("た", "て", "ない", "ます")


class Forms(NamedTuple):
    core: list
    more: list
    stems: list


def _verb(masu, nai, te, ta, ba, volitional, imperatives, new_verbs):
    chau = te[:-1] + ("ちゃう" if te[-1] == "て" else "じゃう")
    core = [masu, masu + "ます", nai + "ない", te, ta, ba + "ば", volitional, *imperatives]
    core += [verb + "る" for verb in new_verbs]
    more = [masu + end for end in AFTER_MASU_STEM] + [nai + end for end in AFTER_NAI_STEM]
    more += [te + end for end in AFTER_TE] + [ta + end for end in AFTER_TA] + [chau, chau[:-1] + "った"]
    more += [verb + end for verb in new_verbs for end in AFTER_NEW_VERB]
    return Forms(core, more, [masu, nai, te[:-1], ba, volitional[:-1], *new_verbs])


def _godan(word):
    root = word[:-1]
    a, i, e, o, te, ta = GODAN[word[-1]]
    if word.endswith(IKU):
        te, ta = "って", "った"
    elif word.endswith(TOU):
        te, ta = "うて", "うた"
    imperative = e
    if word.endswith(HONORIFIC):
        i = imperative = "い"
    return _verb(root + i, root + a, root + te, root + ta, root + e, root + o + "う", [root + imperative],
                 [root + e, root + a + "れ", root + a + "せ"])


def _aru(word):
    """ある has no ない form of its own (that is the word ない) and doesn't take ている."""
    root = word[:-1]
    core = ("り", "ります", "って", "った", "れば", "ろう")
    more = (
        "りました", "りません", "りませんでした", "りましょう", "りまして", "りたい", "りながら", "りそう", "ったら", "ったり",
    )
    return Forms([root + end for end in core], [root + end for end in more], [root + end for end in "りっれろ"])


def _ichidan(word):
    root = word[:-1]
    imperative = root if word in ("くれる", "呉れる") else root + "ろ"
    return _verb(root, root, root + "て", root + "た", root + "れ", root + "よう", [imperative, root + "よ"],
                 [root + "られ", root + "れ", root + "させ"])


def _suru(word):
    root = word[:-2]
    if word.endswith("ずる"):
        return _verb(root + "じ", root + "じ", root + "じて", root + "じた", root + "ずれ", root + "じよう",
                     [root + "じろ", root + "ぜよ"], [root + "じられ", root + "ぜられ", root + "じさせ"])
    core, more, stems = _verb(root + "し", root + "し", root + "して", root + "した", root + "すれ", root + "しよう",
                              [root + "しろ", root + "せよ"], [root + "でき", root + "され", root + "させ"])
    # しず, しずに and しぬ don't exist.
    old = {root + "し" + end: root + "せ" + end for end in ("ず", "ずに", "ぬ")}
    more = [old.get(form, form) for form in more]
    if len(root) == 1:
        # 愛する and its like are also used as 愛す: 愛さない, 愛せる.
        core += [root + end for end in ("さない", "せる")]
        more += [root + end for end in ("さなかった", "さなければ", "さず", "さずに", "さぬ", "せない", "そう")]
        stems.append(root + "さ")
    return Forms(core, more, stems)


def _kuru(word):
    root, sounds = word[:-2], ("き", "こ", "く")
    if word[-2] in "来來":
        sounds = (word[-2],) * 3
    ki, ko, ku = (root + sound for sound in sounds)
    return _verb(ki, ko, ki + "て", ki + "た", ku + "れ", ko + "よう", [ko + "い"], [ko + "られ", ko + "れ", ko + "させ"])


def _adjective(word):
    root = word[:-1]
    if word.endswith("いい") and not word.endswith("かわいい") and word != "かいい":
        # いい borrows its forms from よい: かっこいい, かっこよかった.
        root = word[:-2] + "よ"
    core = ("く", "くて", "くない", "かった", "ければ")
    more = ("くなかった", "くなく", "くなる", "くなった", "かったら", "さ", "そう", "すぎる", "き")
    if word.endswith("ない"):
        more += ("さそう", "きゃ")
    return Forms([root + end for end in core], [root + end for end in more], [root, root + "け", root + "かっ"])


ENDINGS = {
    "ichidan": ("る",), "suru": ("する", "ずる"), "kuru": ("くる", "来る", "來る"), "i-adjective": ("い",),
    **{f"godan-{name}": (kana,) for name, kana in (
        ("u", "う"), ("tsu", "つ"), ("ru", "る"), ("ku", "く"), ("gu", "ぐ"),
        ("nu", "ぬ"), ("bu", "ぶ"), ("mu", "む"), ("su", "す"),
    )},
}
RULES = {"ichidan": _ichidan, "suru": _suru, "kuru": _kuru, "i-adjective": _adjective}


def inflects(word, pos):
    """Whether a text ends the way its `pos` needs. Some spellings leave the ending out (乗る as 乗) or use the old one (祓ふ)."""
    return bool(pos) and word.endswith(ENDINGS[pos])


def inflect(word, pos):
    if word in FIXED:
        forms = Forms(FIXED[word], [], [])
    elif word == "する":
        forms = _suru(word)
    elif not inflects(word, pos):
        return Forms([], [], [])
    elif word in ARU or word.endswith(AFTER_PARTICLE):
        forms = _aru(word)
    else:
        forms = RULES.get(pos, _godan)(word)
    # Single kana are left out: they would match everywhere.
    return Forms(*(
        [f for f in dict.fromkeys(group) if f and f != word and (len(f) > 1 or not "ぁ" <= f <= "ヿ")] for group in forms
    ))
