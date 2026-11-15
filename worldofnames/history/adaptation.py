"""Loan adaptation, exonyms, calques and folk etymology.

A foreign name is fitted to the receiving tradition: each sound maps to the nearest native
sound, then impossible clusters, finals and hiatus are repaired. Sometimes the tail of the
result resembles a native element and is reanalysed as that element (folk etymology).
"""
from __future__ import annotations

import random

from ..phonetics.features import nearest, word_distance
from ..construct import PLACE_BUDGET
from ..tradition.elements import AFFIXES, GEO, SETTLE_HEADS
from ..tradition.phonotactics import IMPOSSIBLE, is_v, runs
from ..tradition.tradition import Morph, NWord, Tradition

Word = tuple[str, ...]


def map_sounds(word: Word, dst: Tradition) -> Word:
    inv = {p for p, n in dst.freq.items() if n >= 2} or dst.profile.inventory
    return tuple(nearest(p, inv) for p in word)


def _locate(word: Word):
    """Yield (kind, start, end) for each run."""
    i = 0
    for k, seq in runs(word):
        yield k, i, i + len(seq)
        i += len(seq)


def repair(word: Word, dst: Tradition, r: random.Random, max_syl: int | None = None) -> Word:
    """Fix impossible sequences. Once the word reaches `max_syl` vowels, repairs delete
    sounds rather than insert vowels, so adapted names don't keep growing."""
    pr = dst.profile
    ep = pr.epenthetic_vowel()
    vowel_final = pr.final[()] >= max(pr.final.values()) * 0.5 if pr.final else True
    w = tuple(word)
    for _ in range(12):
        bad = [(j, what) for j, what in pr.judgements(w) if j == IMPOSSIBLE]
        if not bad:
            return w
        what = bad[0][1]
        spans = list(_locate(w))
        long = max_syl is not None and sum(is_v(p) for p in w) >= max_syl
        if what[0] == "no-vowel":
            w = w + (ep,)
        elif what[0] == "initial":
            n = len(what[1])
            if n >= 2 and long:
                w = w[1:]
            elif n >= 2:
                w = ((ep,) + w) if w[0] == "s" and r.random() < 0.5 else (w[:1] + (ep,) + w[1:])
            else:
                w = (ep,) + w
        elif what[0] == "final":
            if not long and (vowel_final or len(what[1]) == 1 and r.random() < 0.5):
                w = w + (ep,)
            else:
                w = w[:-1]
        elif what[0] == "medial":
            cl = what[1]
            for k, a, b in spans:
                if k == "C" and w[a:b] == cl and a > 0 and b < len(w):
                    if not long and (len(cl) >= 3 or r.random() < 0.5):
                        w = w[:a + 1] + (ep,) + w[a + 1:]
                    else:
                        w = w[:a] + w[a + 1:]
                    break
        elif what[0] == "vv":
            a, b = what[1]
            for i in range(len(w) - 1):
                if w[i] == a and w[i + 1] == b:
                    gl = next((g for g in ("j", "w", "h") if g in pr.inventory), None)
                    w = (w[:i + 1] + (gl,) + w[i + 1:]) if gl and not long and \
                        r.random() < 0.6 else (w[:i] + w[i + 1:])
                    break
        elif what[0] == "phoneme":
            w = tuple(nearest(p, pr.inventory) for p in w)
    return w


def folk_etymology(word: Word, dst: Tradition, r: random.Random, kind: str):
    """If the end of the word sounds like a native element, reshape it into that element."""
    keys = SETTLE_HEADS if kind == "settlement" else (["water", "river", "stream", "hydronym"]
                                                      if kind == "river" else GEO)
    best = None
    for key in keys:
        m = dst.native(key)
        n = len(m.phon)
        if n < 2 or n >= len(word):
            continue
        d = word_distance(word[-n:], m.phon)
        if d <= 1.6 and d > 0 and (best is None or d < best[0]):
            best = (d, m)
    if best and r.random() < dst.folk_etymology_rate:
        m = best[1]
        stem = word[:-len(m.phon)]
        if any(is_v(p) for p in stem):
            return stem, m
    return None


def adapt_word(w: NWord, src: Tradition, dst: Tradition, r: random.Random,
               kind: str) -> NWord:
    max_syl = max(PLACE_BUDGET, sum(is_v(p) for p in w.phon))
    phon = repair(map_sounds(w.phon, dst), dst, r, max_syl)
    fe = folk_etymology(phon, dst, r, kind)
    if fe:
        stem, m = fe
        stem_m = Morph(None, stem, stem, src.id)
        return NWord(stem + m.phon, stem + m.spell, (stem_m, m))
    return NWord(phon, phon, (Morph(None, phon, phon, src.id),))


def adapt(words, src: Tradition, dst: Tradition, r: random.Random, kind: str) -> list[NWord]:
    return [adapt_word(w, src, dst, r, kind) for w in words]


def calque(words, src: Tradition, dst: Tradition, r: random.Random):
    """Translate a transparent name element by element. Returns None if not possible.

    A fixed (real-language) receiver gets one compound in its own word order: a head-first
    "Fort White" becomes modifier-first "White-fort", with suffixes kept at the end.
    """
    from ..anchor import AnchorTradition  # local import: anchor depends on this package

    if isinstance(dst, AnchorTradition):
        concepts = [m.concept for w in words for m in w.morphs]
        lexical = [c for c in concepts if c not in AFFIXES]
        affixes = [c for c in concepts if c in AFFIXES]
        if src.conventions.compound_order == "head-mod":
            lexical.reverse()
        parts = [dst.element(c, r) for c in lexical + affixes if dst.has(c)]
        return [dst.compound(parts)] if parts else None
    out = []
    for w in words:
        parts = [dst.element(m.concept, r) for m in w.morphs if dst.has(m.concept)]
        if not parts:
            return None
        out.append(dst.compound(parts))
    return out
