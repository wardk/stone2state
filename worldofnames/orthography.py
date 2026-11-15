"""Orthography: turning phonological forms into written names.

Each family has a spelling *style* (digraph-heavy, diacritic-heavy, ...). Each tradition picks
graphemes per phoneme, biased by that style, keeping graphemes distinct. Spelling operates on the
tradition's *spelling form*, which skips sound changes the tradition never wrote down, so
historical spellings (silent letters, lagging vowels) arise naturally.
"""
from __future__ import annotations

import random
import unicodedata

from .phonetics.segments import LONG, SEGMENTS, TILDE

STYLES = ["plain", "slavic", "germanic", "celtic", "romance", "polish", "nordic", "turkic",
          "latin", "hungarian"]

ANY = "*"

# phoneme -> [(grapheme, styles, weight)]
OPTIONS: dict[str, list[tuple[str, str, float]]] = {
    "p": [("p", ANY, 1)], "b": [("b", ANY, 1)], "t": [("t", ANY, 1)], "d": [("d", ANY, 1)],
    "k": [("k", ANY, 1), ("c", "romance celtic latin", 2)], "g": [("g", ANY, 1)],
    "ʈ": [("ṭ", ANY, 1), ("rt", "nordic", 1)], "ɖ": [("ḍ", ANY, 1), ("rd", "nordic", 1)],
    "c": [("ky", ANY, 1), ("ty", "hungarian", 2), ("ć", "polish slavic", 2), ("tj", "nordic", 2)],
    "ɟ": [("gy", ANY, 1), ("dź", "polish", 2), ("dj", "nordic slavic", 2)],
    "q": [("q", ANY, 1)], "ʔ": [("'", ANY, 1)],
    "ts": [("ts", ANY, 1), ("c", "slavic polish hungarian", 2), ("tz", "germanic romance", 2),
           ("z", "germanic", 1)],
    "dz": [("dz", ANY, 1), ("z", "romance", 1)],
    "tʃ": [("ch", "plain romance celtic latin", 2), ("č", "slavic", 3), ("cz", "polish", 3),
           ("tsch", "germanic", 3), ("ç", "turkic", 3), ("cs", "hungarian", 3),
           ("tj", "nordic", 3), ("tch", ANY, 1), ("ch", ANY, 1)],
    "dʒ": [("j", "plain latin", 2), ("dž", "slavic", 3), ("dż", "polish", 3),
           ("dsch", "germanic", 3), ("c", "turkic", 3), ("dzs", "hungarian", 3),
           ("dj", "nordic", 3), ("dj", ANY, 1), ("j", ANY, 1)],
    "ɸ": [("f", ANY, 1), ("ph", "latin celtic", 2)], "β": [("v", ANY, 1), ("bh", "celtic", 3),
                                                           ("b", "romance", 1), ("w", ANY, .5)],
    "f": [("f", ANY, 2), ("ph", "latin", 1)], "v": [("v", ANY, 2), ("w", "germanic polish", 3),
                                                     ("bh", "celtic", 1)],
    "θ": [("th", ANY, 2), ("þ", "nordic", 3), ("z", "romance", 1)],
    "ð": [("dh", ANY, 2), ("ð", "nordic", 3), ("dd", "celtic", 3)],
    "s": [("s", ANY, 1)], "z": [("z", ANY, 1)],
    "ʃ": [("sh", "plain", 3), ("š", "slavic", 3), ("sz", "polish", 3), ("sch", "germanic", 3),
          ("ş", "turkic", 3), ("ch", "romance", 2), ("sj", "nordic", 3), ("x", "latin", 2),
          ("s", "hungarian", 3), ("sh", ANY, 1)],
    "ʒ": [("zh", "plain", 2), ("ž", "slavic", 3), ("ż", "polish", 3), ("j", "romance turkic", 3),
          ("zj", "nordic", 3), ("zs", "hungarian", 3), ("zh", ANY, 1)],
    "ʂ": [("ṣ", ANY, 1), ("rs", "nordic", 2), ("sz", "polish", 1)],
    "ʐ": [("ẓ", ANY, 1), ("rz", "polish", 3)],
    "ç": [("hy", ANY, 1), ("ch", "germanic", 1)], "ʝ": [("yh", ANY, 1), ("gj", ANY, 1)],
    "x": [("kh", "plain", 2), ("ch", "germanic polish celtic", 3), ("h", "slavic", 2),
          ("x", "latin romance", 2), ("kh", ANY, 1), ("ch", ANY, 1)],
    "ɣ": [("gh", ANY, 2), ("ğ", "turkic", 3), ("g", "romance", 1)],
    "χ": [("kh", ANY, 1), ("x", "latin", 2), ("ch", "germanic", 2), ("qh", ANY, .5)],
    "ʁ": [("gh", ANY, 1), ("r", "germanic nordic romance", 2), ("rh", ANY, .5)],
    "ħ": [("ḥ", ANY, 1), ("hh", ANY, 1)], "h": [("h", ANY, 1)],
    "ɬ": [("lh", ANY, 1), ("ll", "celtic", 3), ("hl", "nordic", 2)],
    "m": [("m", ANY, 1)], "n": [("n", ANY, 1)], "ɳ": [("ṇ", ANY, 1), ("rn", "nordic", 1)],
    "ɲ": [("ny", "plain hungarian", 2), ("ñ", "romance", 3), ("ń", "polish", 3),
          ("nj", "slavic nordic", 3), ("gn", "latin", 3), ("ny", ANY, 1)],
    "ŋ": [("ng", ANY, 2), ("ñ", ANY, .5), ("nk", ANY, .2)],
    "r": [("r", ANY, 2), ("rr", ANY, 1)], "ɾ": [("r", ANY, 2), ("rh", ANY, .3)],
    "ɹ": [("r", ANY, 2), ("rh", ANY, .3)],
    "l": [("l", ANY, 1)], "ɭ": [("ḷ", ANY, 1), ("rl", "nordic", 2)],
    "ʎ": [("ly", "plain hungarian", 2), ("ll", "romance", 2), ("lj", "slavic nordic", 2),
          ("gl", "latin", 2), ("lh", ANY, 1)],
    "j": [("y", "plain latin romance celtic", 2), ("j", "germanic slavic polish nordic turkic "
                                                       "hungarian", 3), ("y", ANY, 1)],
    "w": [("w", ANY, 2), ("u", "romance latin", 1), ("ŵ", ANY, .2)],
    "pʰ": [("ph", ANY, 2), ("p'", ANY, 1)], "tʰ": [("th", ANY, 2), ("t'", ANY, 1)],
    "kʰ": [("kh", ANY, 2), ("k'", ANY, 1)],
    # vowels (short)
    "a": [("a", ANY, 1)], "e": [("e", ANY, 1)], "i": [("i", ANY, 1)], "o": [("o", ANY, 1)],
    "u": [("u", ANY, 1)],
    "ə": [("ë", ANY, 1), ("e", ANY, 1.5), ("ă", "romance", 3), ("y", "celtic", 3)],
    "ɛ": [("è", "romance", 2), ("ę", "polish", 2), ("ä", "germanic hungarian", 2), ("ê", ANY, 1),
          ("e", ANY, 1)],
    "ɔ": [("ò", "romance", 2), ("å", "nordic", 2), ("ó", "polish", 2), ("ô", ANY, 1),
          ("o", ANY, 1)],
    "y": [("ü", "germanic turkic hungarian", 3), ("y", "nordic polish latin", 3), ("ü", ANY, 1),
          ("y", ANY, 1)],
    "ø": [("ö", "germanic turkic hungarian", 3), ("ø", "nordic", 3), ("eu", "romance", 3),
          ("oe", ANY, 1), ("ö", ANY, 1)],
    "œ": [("œ", ANY, 1), ("ö", ANY, 1)],
    "æ": [("æ", "nordic", 3), ("ä", "germanic", 3), ("ae", ANY, 1)],
    "ɨ": [("y", "slavic polish", 3), ("ı", "turkic", 3), ("î", "romance", 2), ("ŷ", ANY, 1)],
    "ɑ": [("â", ANY, 1), ("å", "nordic", 1), ("aa", ANY, .5)],
    "ɪ": [("ı", ANY, 1), ("ĭ", ANY, 1)], "ʊ": [("ŭ", ANY, 1), ("ou", ANY, .5)],
    "ɯ": [("ı", "turkic", 3), ("ŭ", ANY, 1)], "ɤ": [("ë", ANY, 1), ("ŏ", ANY, 1)],
    "ɒ": [("å", ANY, 1), ("ŏ", ANY, 1)],
}

LENGTH_MARKS = {"double": .3, "macron": .2, "acute": .2, "circumflex": .1, "h": .05, "none": .15}
NASAL_MARKS = {"tilde": .4, "n": .3, "ogonek": .3}
_COMBINING = {"macron": "̄", "acute": "́", "circumflex": "̂", "tilde": "̃",
              "ogonek": "̨"}
FRONT_VOWELS = {"e", "i", "ɛ", "y", "æ", "ø", "ɪ", "œ"}


def _marked(g: str) -> bool:
    return any(unicodedata.combining(ch) for ch in unicodedata.normalize("NFD", g)) or \
        not g.isascii()


def _mark(g: str, mark: str) -> str:
    if _marked(g):
        return g + g if len(g) == 1 else g + "h"  # never stack diacritics
    return unicodedata.normalize("NFC", g[0] + _COMBINING[mark] + g[1:])


def capitalize(s: str) -> str:
    for i, ch in enumerate(s):
        if ch.isalpha():
            return s[:i] + ch.upper() + s[i + 1:]
    return s


class Orthography:
    def __init__(self, r: random.Random, style: str, phonemes, *, soft_c: bool = False,
                 frequency=None, anchor=None):
        self.style = style
        self.length_mark = r.choices(list(LENGTH_MARKS), list(LENGTH_MARKS.values()))[0]
        self.nasal_mark = r.choices(list(NASAL_MARKS), list(NASAL_MARKS.values()))[0]
        self.soft_c = soft_c
        near = style == "anchor" and anchor is not None
        self.near = near
        if near:
            self.length_mark = anchor.length_mark
        self.map: dict[str, str] = {}
        freq = frequency or {}
        bases = {p.replace(LONG, "").replace(TILDE, "") for p in phonemes}
        # phonemes that can be written with their own letter claim it first (s before ʃ)
        order = sorted(bases, key=lambda p: (not any(g == p for g, _, _ in OPTIONS.get(p, [])),
                                             -freq.get(p, 0), -SEGMENTS[p].weight, p))
        used: set[str] = set()
        for p in order:
            opts = OPTIONS.get(p, [(p, ANY, 1)])
            own = None
            if near:
                # the anchor's own grapheme first; diacritics limited to the anchor's set
                own = anchor.grapheme_for(p)
                opts = ([(own, style, 5)] if own else []) + opts
                plain = [o for o in opts if all(ch.isascii() or ch in anchor.diacritics
                                                for ch in o[0])]
                opts = plain or opts
            styled = [(g, w * (3 if style in s.split() else 1)) for g, s, w in opts
                      if s == ANY or style in s.split()]
            # near-anchor spellings may share a grapheme where the anchor itself does
            shared = {own} if near and own and anchor.shares(own) else set()
            styled = [(g, w) for g, w in styled if g not in used or g in shared]
            if not styled:
                styled = [(g, w) for g, _, w in opts if g not in used]
            if styled and r.random() < 0.85:
                g = max(styled, key=lambda t: (t[1], t[0]))[0]
            elif styled:
                g = r.choices([g for g, _ in styled], [w for _, w in styled])[0]
            else:
                g = (opts[0][0] + opts[0][0]) if opts else p
            self.map[p] = unicodedata.normalize("NFC", g)
            used.add(self.map[p])

    def grapheme(self, p: str) -> str:
        base = p.replace(LONG, "").replace(TILDE, "")
        g = self.map.get(base, base)
        if TILDE in p:
            g = g + "n" if self.nasal_mark == "n" else _mark(g, self.nasal_mark)
        if LONG in p:
            lm = self.length_mark
            if lm == "double":
                if len(g) == 1:
                    g = g + g
                elif not self.near:  # near-anchor spellings leave digraph length unmarked
                    g = _mark(g, "macron")
            elif lm == "h":
                g = g + "h"
            elif lm != "none":
                g = _mark(g, lm)
        return g

    def spell_word(self, word) -> str:
        out = []
        for i, p in enumerate(word):
            g = self.grapheme(p)
            nxt = word[i + 1] if i + 1 < len(word) else None
            if p == "k" and g == "c" and nxt and nxt.replace(LONG, "") in FRONT_VOWELS \
                    and not self.soft_c:
                g = "qu" if self.style in ("romance", "latin") else "k"
            out.append(g)
        return "".join(out)

    def spell(self, words) -> str:
        return " ".join(capitalize(self.spell_word(w)) for w in words)
