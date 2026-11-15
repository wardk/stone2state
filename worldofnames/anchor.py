"""The anchor language: a real language the player knows (or half-knows), written as data.

The anchor is not generated. It provides the player's view of the world (translated or
sound-adapted exonyms), and the families nearest the player's home lean towards its sounds
and spelling. Swap languages by adding a JSON file to `anchors/` and passing its name.
"""
from __future__ import annotations

import json
import random
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .orthography import capitalize
from .phonetics.segments import LONG, SEGMENTS
from .tradition.elements import AFFIXES, CONCEPTS, SETTLE_HEADS
from .tradition.phonotactics import Profile, is_v
from .tradition.tradition import Morph, NWord, Tradition

ANCHOR_DIR = Path(__file__).parent / "anchors"
Word = tuple[str, ...]


@dataclass
class AnchorData:
    id: str
    name: str
    language: str
    inventory: dict[str, float]
    complexity: str
    compound_order: str
    stress: str
    length_mark: str
    onsets: list[Word]
    codas: list[Word]
    vowel_sequences: list[Word]
    orthography: dict[Word, str]
    diacritics: str
    calque_rate: float
    folk_etymology_rate: float
    lexicon: dict[str, tuple[str, Word] | None]

    @property
    def phonemes(self) -> set[str]:
        return set(self.inventory)

    def grapheme_for(self, p: str) -> str | None:
        return self.orthography.get((p,))

    def shares(self, grapheme: str) -> bool:
        """True if the anchor writes more than one single phoneme with this grapheme."""
        return sum(1 for k, g in self.orthography.items() if len(k) == 1 and g == grapheme) > 1


def _ipa(s: str, where: str) -> Word:
    seq = tuple(s.split())
    for sym in seq:
        if sym not in SEGMENTS:
            raise ValueError(f"unknown IPA symbol {sym!r} in {where}")
    return seq


def load_anchor(name_or_path: str | Path) -> AnchorData:
    p = Path(name_or_path)
    if not p.suffix:
        p = ANCHOR_DIR / f"{name_or_path}.json"
    raw = json.loads(p.read_text(encoding="utf-8"))
    inv = {}
    for sym, w in raw["inventory"].items():
        _ipa(sym, "inventory")
        inv[sym] = float(w)
    pt = raw["phonotactics"]
    lex: dict[str, tuple[str, Word] | None] = {}
    for key in list(CONCEPTS) + list(AFFIXES):
        if key not in raw["lexicon"]:
            raise ValueError(f"anchor lexicon lacks concept {key!r}")
        entry = raw["lexicon"][key]
        if entry is None:
            lex[key] = None
            continue
        spelling, ipa = entry
        phon = _ipa(ipa, f"lexicon[{key}]")
        missing = [x for x in phon if x not in inv]
        if missing:
            raise ValueError(f"lexicon[{key}] uses {missing} outside the anchor inventory")
        lex[key] = (spelling, phon)
    return AnchorData(
        id=raw["id"], name=raw["name"], language=raw.get("language", raw["name"]),
        inventory=inv, complexity=raw["complexity"],
        compound_order=raw.get("compound_order", "mod-head"), stress=raw["stress"],
        length_mark=raw.get("length_mark", "double"),
        onsets=[_ipa(x, "onsets") for x in pt["onsets"]],
        codas=[_ipa(x, "codas") for x in pt["codas"]],
        vowel_sequences=[_ipa(x, "vowel_sequences") for x in pt.get("vowel_sequences", [])],
        orthography={_ipa(k, "orthography"): v for k, v in raw["orthography"].items()},
        diacritics=raw.get("diacritics", ""),
        calque_rate=float(raw.get("calque_rate", 0.5)),
        folk_etymology_rate=float(raw.get("folk_etymology_rate", 0.6)),
        lexicon=lex,
    )


class AnchorOrthography:
    """Spelling for sound-adapted names: greedy longest match over phoneme sequences."""

    def __init__(self, data: AnchorData):
        self.table = data.orthography
        self.longest = max(len(k) for k in self.table)

    def spell_word(self, word) -> str:
        out, i = [], 0
        word = tuple(word)
        while i < len(word):
            for n in range(min(self.longest, len(word) - i), 0, -1):
                g = self.table.get(word[i:i + n])
                if g is not None:
                    out.append(g)
                    i += n
                    break
            else:
                p = word[i]
                base = self.table.get((p.replace(LONG, ""),), p)
                out.append(base * 2 if LONG in p and len(base) == 1 else base)
                i += 1
        return "".join(out)


class _Conventions:
    compound_order = "mod-head"
    separate_words = 0.0

    def __init__(self):
        self.heads = list(SETTLE_HEADS)


class AnchorTradition(Tradition):
    """A Tradition built from anchor data instead of a genealogy."""

    def __init__(self, data: AnchorData):  # deliberately not calling Tradition.__init__
        self.data = data
        self.id = data.id
        self.g = None
        self.family = None
        self.calque_rate = data.calque_rate
        self.folk_etymology_rate = data.folk_etymology_rate
        self.profile = Profile.measure(self._pool(), data.stress)
        self.freq = Counter({p: max(2, int(w * 100)) for p, w in data.inventory.items()})
        self.ortho = AnchorOrthography(data)
        self.conventions = _Conventions()
        self.borrowed = {}
        self.prosody = {"rhythm": "stress", "accent": "stress", "f0": 118.0, "tempo": 1.0}

    def __repr__(self) -> str:
        return f"<Anchor {self.id} ({self.data.language})>"

    def _pool(self) -> list[Word]:
        d = self.data
        vowels = sorted((p for p in d.inventory if is_v(p)), key=lambda p: -d.inventory[p])
        v = next(x for x in vowels if x != "ə")
        words: list[Word] = []
        for o in d.onsets:
            words += [o + (v,), o + (v, "n"), ("t", "ə", "l") + o + (v,)]
        for c in d.codas:
            words += [("t", v) + c, ("t", v) + c + ("t", "ə")]
        for x in vowels:
            words += [("t", x), ("t", x, "n"), (x, "n")]
        for seq in d.vowel_sequences:
            words += [("t",) + seq + ("n",), ("t",) + seq]
        words += [e[1] for e in d.lexicon.values() if e]
        return words

    # --- elements --------------------------------------------------------------------------
    def native(self, key) -> Morph:
        entry = self.data.lexicon.get(key)
        if entry is None:
            raise KeyError(f"{self.data.language} has no element for {key!r}")
        spelling, phon = entry
        return Morph(key, phon, phon, self.id, written=spelling)

    def element(self, key, r: random.Random | None = None) -> Morph:
        return self.native(key)

    def has(self, concept: str) -> bool:
        return self.data.lexicon.get(concept) is not None

    def join(self, a: NWord, b: NWord) -> NWord:
        return NWord(a.phon + b.phon, a.spell + b.spell, a.morphs + b.morphs)

    def spell(self, words) -> str:
        return " ".join(capitalize("".join(m.written or self.ortho.spell_word(m.spell)
                                           for m in w.morphs)) for w in words)
