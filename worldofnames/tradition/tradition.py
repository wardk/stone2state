"""A naming tradition: observed phonotactics, element lexicon, conventions and orthography."""
from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field

from .. import seed as sd
from ..orthography import STYLES, Orthography
from ..phonetics.segments import SEGMENTS
from .conventions import Conventions
from .elements import AFFIXES, CONCEPTS
from .phonotactics import Profile, is_v

Word = tuple[str, ...]


@dataclass(frozen=True)
class Morph:
    concept: str | None   # None = opaque (e.g. an adapted foreign name)
    phon: Word
    spell: Word
    origin: str           # tradition the element comes from
    written: str | None = None  # fixed spelling (real-language words keep theirs)


@dataclass(frozen=True)
class NWord:
    phon: Word
    spell: Word
    morphs: tuple[Morph, ...]

    @classmethod
    def of(cls, m: Morph) -> "NWord":
        return cls(m.phon, m.spell, (m,))


class Tradition:
    calque_rate = 0.35        # how often transparent foreign names are translated
    folk_etymology_rate = 0.6

    def __init__(self, genealogy, cid: str):
        self.g = genealogy
        self.id = cid
        self.family = genealogy.family(cid)
        ws = genealogy.world_seed
        stress = genealogy.stress(cid)
        lex = [genealogy.reflex(cid, k)[0] for k in list(CONCEPTS) + list(AFFIXES)]
        self.profile = Profile.measure(genealogy.pool(cid) + lex, stress)
        self.freq = Counter(p for w in genealogy.pool(cid) for p in w)
        r = sd.rng(ws, "conventions", cid)
        self.conventions = Conventions.generate(r, self.family)
        r = sd.rng(ws, "orthography", cid)
        style = self.family.ortho_style
        switch = r.random() >= 0.75
        if switch and style != "anchor":  # near-anchor families keep the anchor's style
            style = r.choice(STYLES)
        root = genealogy.root_of(cid)
        spelling_pool = [genealogy.evolve_spelling(cid, w) for w in genealogy.proto_pool(root)]
        freq = Counter(p for w in spelling_pool for p in w)
        phonemes = self.profile.inventory | set(freq)
        soft_c = any(c.kind == "palatalization" and not c.written
                     for c in genealogy.own_changes(cid))
        self.ortho = Orthography(r, style, phonemes, soft_c=soft_c, frequency=freq,
                                 anchor=genealogy.anchor)
        self.borrowed: dict[str, Morph] = {}
        r = sd.rng(ws, "prosody", cid)
        fam = sd.rng(ws, "prosody", root)
        self.prosody = {
            "rhythm": "stress" if self.family.proto.complexity != "simple"
            and fam.random() < 0.7 else "syllable",
            "accent": "pitch" if fam.random() < 0.15 else "stress",
            "f0": fam.uniform(105, 140) * r.uniform(0.95, 1.05),
            "tempo": fam.uniform(0.9, 1.1) * r.uniform(0.95, 1.05),
        }

    def __repr__(self) -> str:
        return f"<Tradition {self.id}>"

    # --- elements --------------------------------------------------------------------------
    def native(self, key) -> Morph:
        phon, spell = self.g.reflex(self.id, key)
        return Morph(key if isinstance(key, str) else None, phon, spell, self.id)

    def element(self, key, r: random.Random | None = None) -> Morph:
        if key in self.borrowed and (r is None or r.random() < 0.55):
            return self.borrowed[key]
        return self.native(key)

    def has(self, concept: str) -> bool:
        """Whether this tradition has an element for the concept (always, for generated ones)."""
        return True

    # --- composition ---------------------------------------------------------------------------
    def join(self, a: NWord, b: NWord) -> NWord:
        """Compound two words, repairing the junction if the plain join is impossible."""
        morphs = a.morphs + b.morphs
        plain = (a.phon + b.phon, a.spell + b.spell)
        plain_score = self.profile.score(plain[0])
        if plain_score >= 1.0:
            return NWord(plain[0], plain[1], morphs)
        cands = []
        ep = self.profile.epenthetic_vowel()
        if not is_v(a.phon[-1]):
            cands.append((a.phon[:-1] + b.phon, _drop_last_c(a.spell) + b.spell))
        if not is_v(b.phon[0]) and len(b.phon) > 1 and any(is_v(p) for p in b.phon[1:]):
            cands.append((a.phon + b.phon[1:], a.spell + _drop_first_c(b.spell)))
        if not is_v(a.phon[-1]) and not is_v(b.phon[0]):
            spell_ep = () if is_v(a.spell[-1]) else (ep,)
            cands.append((a.phon + (ep,) + b.phon, a.spell + spell_ep + b.spell))
        if is_v(a.phon[-1]) and is_v(b.phon[0]):
            if len([p for p in a.phon if is_v(p)]) > 1:
                cands.append((a.phon[:-1] + b.phon,
                              (a.spell[:-1] if is_v(a.spell[-1]) else a.spell) + b.spell))
            for gl in ("j", "w", "h", "n"):
                if gl in self.profile.inventory:
                    cands.append((a.phon + (gl,) + b.phon, a.spell + (gl,) + b.spell))
                    break
        # keep the plain join unless a repair is clearly better (an unusual junction is fine,
        # an unusual junction that a simple repair avoids is usually repaired)
        best, best_score = plain, plain_score * 3
        for phon, spell in cands:
            s = self.profile.score(phon)
            if s > best_score:
                best, best_score = (phon, spell), s
        return NWord(best[0], best[1], morphs)

    def compound(self, parts) -> NWord:
        words = [p if isinstance(p, NWord) else NWord.of(p) for p in parts]
        out = words[0]
        for w in words[1:]:
            out = self.join(out, w)
        return out

    # --- rendering -------------------------------------------------------------------------------
    def syllables(self, phon: Word) -> tuple[list[Word], int]:
        sy = self.profile.syllabify(phon)
        return sy, self.profile.stress_index(sy)

    def ipa_word(self, phon: Word) -> str:
        sy, st = self.syllables(phon)
        parts = []
        for i, s in enumerate(sy):
            txt = "".join(s)
            parts.append(("ˈ" + txt) if (i == st and len(sy) > 1) else txt)
        out = ""
        for i, p in enumerate(parts):
            if i and not p.startswith("ˈ"):
                out += "."
            out += p
        return out

    def ipa(self, words) -> str:
        return "/" + " ".join(self.ipa_word(w.phon) for w in words) + "/"

    def spell(self, words) -> str:
        return self.ortho.spell([w.spell for w in words])

    def epenthetic(self) -> str:
        return self.profile.epenthetic_vowel()


def _drop_last_c(spell: Word) -> Word:
    if spell and not is_v(spell[-1]):
        return spell[:-1]
    if len(spell) > 2 and is_v(spell[-1]) and not is_v(spell[-2]):
        return spell[:-2]  # consonant + silent vowel
    return spell


def _drop_first_c(spell: Word) -> Word:
    if spell and not is_v(spell[0]) and len(spell) > 1:
        return spell[1:]
    return spell


def segment_kind(p: str) -> str:
    return SEGMENTS[p].kind
