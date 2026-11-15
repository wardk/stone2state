"""The phonetic foundation: a curated table of IPA segments.

Weights approximate the share of the world's languages that have the segment (PHOIBLE-style
magnitudes, rounded). They drive inventory selection so that common sounds are common and
exotic sounds stay rare.
"""
from __future__ import annotations

from dataclasses import dataclass

PLACES = [
    "bilabial", "labiodental", "dental", "alveolar", "postalveolar", "retroflex",
    "palatal", "velar", "uvular", "pharyngeal", "glottal", "labiovelar",
]
PLACE_POS = {
    "bilabial": 0, "labiodental": 1, "dental": 2, "alveolar": 3, "postalveolar": 4,
    "retroflex": 5, "palatal": 6, "velar": 7, "uvular": 8, "pharyngeal": 9, "glottal": 10,
    "labiovelar": 0.5,
}
MANNER_POS = {
    "stop": 0, "affricate": 1, "fricative": 2, "lateral_fricative": 2.5, "nasal": 3,
    "tap": 4, "trill": 4.2, "lateral": 4.5, "approximant": 5,
}
OBSTRUENT = {"stop", "affricate", "fricative", "lateral_fricative"}
LIQUID = {"tap", "trill", "lateral"}


@dataclass(frozen=True)
class Segment:
    ipa: str
    kind: str  # "C" or "V"
    weight: float
    # consonant features
    place: str = ""
    manner: str = ""
    voiced: bool = True
    aspirated: bool = False
    # vowel features
    height: int = 0  # 0 close .. 6 open
    back: int = 0  # 0 front, 1 central, 2 back
    rounded: bool = False
    long: bool = False
    nasal: bool = False

    @property
    def is_vowel(self) -> bool:
        return self.kind == "V"

    @property
    def is_obstruent(self) -> bool:
        return self.kind == "C" and self.manner in OBSTRUENT

    @property
    def is_sonorant(self) -> bool:
        return self.kind == "C" and not self.is_obstruent

    @property
    def is_liquid(self) -> bool:
        return self.manner in LIQUID

    @property
    def sonority(self) -> float:
        if self.kind == "V":
            return 7
        m = self.manner
        base = {"stop": 1, "affricate": 2, "fricative": 3, "lateral_fricative": 3,
                "nasal": 4, "tap": 5, "trill": 5, "lateral": 5, "approximant": 6}[m]
        if self.is_obstruent and self.voiced:
            base += 0.5
        return base

    def key(self) -> tuple:
        if self.kind == "V":
            return ("V", self.height, self.back, self.rounded, self.long, self.nasal)
        return ("C", self.place, self.manner, self.voiced, self.aspirated)


# (ipa, place, manner, voiced, weight)
_CONSONANTS = [
    ("p", "bilabial", "stop", False, .86), ("b", "bilabial", "stop", True, .63),
    ("t", "alveolar", "stop", False, .90), ("d", "alveolar", "stop", True, .62),
    ("ʈ", "retroflex", "stop", False, .07), ("ɖ", "retroflex", "stop", True, .07),
    ("c", "palatal", "stop", False, .10), ("ɟ", "palatal", "stop", True, .07),
    ("k", "velar", "stop", False, .90), ("g", "velar", "stop", True, .56),
    ("q", "uvular", "stop", False, .14), ("ʔ", "glottal", "stop", False, .48),
    ("ts", "alveolar", "affricate", False, .20), ("dz", "alveolar", "affricate", True, .07),
    ("tʃ", "postalveolar", "affricate", False, .40), ("dʒ", "postalveolar", "affricate", True, .27),
    ("ɸ", "bilabial", "fricative", False, .05), ("β", "bilabial", "fricative", True, .10),
    ("f", "labiodental", "fricative", False, .43), ("v", "labiodental", "fricative", True, .30),
    ("θ", "dental", "fricative", False, .04), ("ð", "dental", "fricative", True, .05),
    ("s", "alveolar", "fricative", False, .66), ("z", "alveolar", "fricative", True, .29),
    ("ʃ", "postalveolar", "fricative", False, .40), ("ʒ", "postalveolar", "fricative", True, .17),
    ("ʂ", "retroflex", "fricative", False, .05), ("ʐ", "retroflex", "fricative", True, .03),
    ("ç", "palatal", "fricative", False, .03), ("ʝ", "palatal", "fricative", True, .02),
    ("x", "velar", "fricative", False, .23), ("ɣ", "velar", "fricative", True, .14),
    ("χ", "uvular", "fricative", False, .10), ("ʁ", "uvular", "fricative", True, .05),
    ("ħ", "pharyngeal", "fricative", False, .05), ("h", "glottal", "fricative", False, .56),
    ("ɬ", "alveolar", "lateral_fricative", False, .10),
    ("m", "bilabial", "nasal", True, .96), ("n", "alveolar", "nasal", True, .78),
    ("ɳ", "retroflex", "nasal", True, .05), ("ɲ", "palatal", "nasal", True, .42),
    ("ŋ", "velar", "nasal", True, .63),
    ("r", "alveolar", "trill", True, .44), ("ɾ", "alveolar", "tap", True, .30),
    ("l", "alveolar", "lateral", True, .68), ("ɭ", "retroflex", "lateral", True, .03),
    ("ʎ", "palatal", "lateral", True, .08),
    ("ɹ", "alveolar", "approximant", True, .05),
    ("j", "palatal", "approximant", True, .90), ("w", "labiovelar", "approximant", True, .82),
]
_ASPIRATED = [("pʰ", "p", .14), ("tʰ", "t", .14), ("kʰ", "k", .15)]

# (ipa, height, back, rounded, weight)
_VOWELS = [
    ("i", 0, 0, False, .92), ("y", 0, 0, True, .07), ("ɨ", 0, 1, False, .15),
    ("u", 0, 2, True, .88), ("ɯ", 0, 2, False, .05),
    ("ɪ", 1, 0, False, .10), ("ʊ", 1, 2, True, .10),
    ("e", 2, 0, False, .60), ("ø", 2, 0, True, .05), ("o", 2, 2, True, .60),
    ("ɤ", 2, 2, False, .03), ("ə", 3, 1, False, .22),
    ("ɛ", 4, 0, False, .37), ("œ", 4, 0, True, .03), ("ɔ", 4, 2, True, .35),
    ("ʌ", 4, 2, False, .05), ("æ", 5, 0, False, .10),
    ("a", 6, 1, False, .88), ("ɑ", 6, 2, False, .10), ("ɒ", 6, 2, True, .03),
]
_NASALIZABLE = {"a", "e", "i", "o", "u", "ɛ", "ɔ"}
TILDE = "̃"
LONG = "ː"


def _build() -> dict[str, Segment]:
    table: dict[str, Segment] = {}
    for ipa, place, manner, voiced, w in _CONSONANTS:
        table[ipa] = Segment(ipa, "C", w, place=place, manner=manner, voiced=voiced)
    for ipa, base, w in _ASPIRATED:
        b = table[base]
        table[ipa] = Segment(ipa, "C", w, place=b.place, manner=b.manner, voiced=False,
                             aspirated=True)
    for ipa, h, bk, r, w in _VOWELS:
        table[ipa] = Segment(ipa, "V", w, height=h, back=bk, rounded=r)
        table[ipa + LONG] = Segment(ipa + LONG, "V", w * 0.25, height=h, back=bk, rounded=r,
                                    long=True)
        if ipa in _NASALIZABLE:
            table[ipa + TILDE] = Segment(ipa + TILDE, "V", w * 0.1, height=h, back=bk,
                                         rounded=r, nasal=True)
    return table


SEGMENTS: dict[str, Segment] = _build()
_BY_KEY: dict[tuple, str] = {s.key(): s.ipa for s in SEGMENTS.values()}


def seg(ipa: str) -> Segment:
    return SEGMENTS[ipa]


def is_vowel(ipa: str) -> bool:
    return SEGMENTS[ipa].kind == "V"


def variant(ipa: str, **changes) -> str | None:
    """The segment differing from `ipa` only in the given features, if the table has one."""
    s = SEGMENTS[ipa]
    fields = {f: getattr(s, f) for f in
              ("place", "manner", "voiced", "aspirated", "height", "back", "rounded", "long",
               "nasal")}
    fields.update(changes)
    probe = Segment(ipa="", kind=s.kind, weight=0, **fields)
    return _BY_KEY.get(probe.key())


def consonants() -> list[Segment]:
    return [s for s in SEGMENTS.values() if s.kind == "C"]


def vowels() -> list[Segment]:
    return [s for s in SEGMENTS.values() if s.kind == "V"]
