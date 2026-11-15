"""Name construction: names for people, places, features and peoples."""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from .tradition.elements import (CREATURES, GEO, GIVEN_STOCK, OLD_ROOTS, QUALITIES, THEMES,
                                 gloss)
from .tradition.phonotactics import is_v
from .tradition.tradition import Morph, NWord, Tradition

# syllable budgets: names players can remember are short
PLACE_BUDGET = 3       # per word of a place name
GIVEN_BUDGET = 2       # a traditional given name
DITHEMATIC_BUDGET = 3  # a two-element given name
PEOPLE_BUDGET = 3      # an ethnonym


@dataclass(frozen=True)
class Stage:
    tradition: str
    spelling: str
    ipa: str
    process: str   # coined / adapted / renamed / calqued / exonym / inherited
    note: str = ""
    since: int | None = None
    words: tuple = ()


@dataclass
class Name:
    kind: str
    tradition: str
    words: list[NWord]
    spelling: str
    ipa: str
    history: list[Stage] = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    @property
    def gloss(self) -> str:
        return " ".join("+".join(gloss(m.concept) for m in w.morphs) for w in self.words)

    @property
    def transparent(self) -> bool:
        """True if every element carries a translatable meaning (calques are possible)."""
        for w in self.words:
            for m in w.morphs:
                c = m.concept
                if c is None or c.startswith(("given:", "old:", "ethn:")):
                    return False
        return True

    @property
    def phonemes(self) -> list[tuple[str, ...]]:
        return [w.phon for w in self.words]

    def __str__(self) -> str:
        return f"{self.spelling} {self.ipa}"


def make(tr: Tradition, kind: str, words, process: str = "coined", note: str = "",
         history=None, meta=None, since: int | None = None) -> Name:
    words = list(words)
    sp, ip = tr.spell(words), tr.ipa(words)
    hist = list(history or []) + [Stage(tr.id, sp, ip, process, note, since, tuple(words))]
    return Name(kind, tr.id, words, sp, ip, hist, dict(meta or {}))


class Builder:
    """Builds native names in one tradition. All randomness comes from the passed RNG."""

    def __init__(self, tr: Tradition, r: random.Random):
        self.tr = tr
        self.r = r
        self.conv = tr.conventions

    def el(self, key) -> Morph:
        return self.tr.element(key, self.r)

    def syl(self, w: NWord) -> int:
        return len(self.tr.syllables(w.phon)[0])

    def longest(self, words) -> int:
        return max(self.syl(w) for w in words)

    def within(self, build, budget: int = PLACE_BUDGET, tries: int = 4) -> list[NWord]:
        """Build a name, retrying (seeded) until no word exceeds `budget` syllables.

        If no attempt fits, the attempt with the shortest longest word wins.
        """
        best = None
        for _ in range(tries):
            words = build()
            n = self.longest(words)
            if n <= budget:
                return words
            if best is None or n < best[0]:
                best = (n, words)
        return best[1]

    def pick(self, d: dict[str, float]) -> str:
        return self.r.choices(list(d), list(d.values()))[0]

    def head_mod(self, mod, head) -> list[NWord]:
        """Combine a modifier and a head according to the tradition's word order."""
        mod = mod if isinstance(mod, NWord) else NWord.of(mod)
        head = head if isinstance(head, NWord) else NWord.of(head)
        separate = self.r.random() < self.conv.separate_words
        if self.conv.compound_order == "mod-head":
            return [mod, head] if separate else [self.tr.join(mod, head)]
        return [head, mod] if separate else [self.tr.join(head, mod)]

    # --- geography -----------------------------------------------------------------------------
    def river(self) -> list[NWord]:
        t = self.pick(self.conv.templates["river"])
        old = self.el(f"old:{self.r.randrange(OLD_ROOTS)}")
        if t == "old":
            return [NWord.of(old)]
        if t == "old_suffix":
            w = self.tr.compound([old, self.el("hydronym")])
            return [w] if self.syl(w) <= PLACE_BUDGET else [NWord.of(old)]
        water = self.el(self.r.choice(["water", "river", "stream"]))
        mod = self.el(self.r.choice(QUALITIES if t == "quality_water" else CREATURES))
        return self.head_mod(mod, water)

    def mountain(self) -> list[NWord]:
        t = self.pick(self.conv.templates["mountain"])
        if t == "old":
            return [NWord.of(self.el(f"old:{self.r.randrange(OLD_ROOTS)}"))]
        head = self.el("peak" if t == "quality_peak" else self.r.choice(["mountain", "hill",
                                                                           "mountain"]))
        mod = self.el(self.r.choice(CREATURES if t == "creature_mountain" else QUALITIES))
        return self.head_mod(mod, head)

    def geographic(self, kind: str) -> list[NWord]:
        """Names for coarse natural features absent from the original demo."""
        if kind == "mountain_range":
            return self.mountain()
        if kind == "continent":
            return self.head_mod(self.el(self.r.choice(QUALITIES)), self.el("land"))
        head = {
            "island": "island", "lake": "lake", "ocean": "water", "sea": "water",
        }[kind]
        return self.head_mod(self.el(self.r.choice(QUALITIES + CREATURES)), self.el(head))

    def settlement(self, river: NWord | None = None, founder: NWord | None = None,
                   people: NWord | None = None, mountain: NWord | None = None) -> list[NWord]:
        temps = dict(self.conv.templates["settlement"])
        if river is None:
            temps.pop("river_head", None)
        if founder is None:
            temps.pop("founder_head", None)
        if people is None:
            temps.pop("people_place", None)
        if mountain is None:
            temps.pop("mountain_head", None)
        t = self.pick(temps)
        head = self.el(self.r.choice(self.conv.heads))
        if t == "people_place":
            return [self.tr.compound([people, self.el("place")])]
        mod = {"quality_head": lambda: self.el(self.r.choice(QUALITIES)),
               "geo_head": lambda: self.el(self.r.choice(GEO)),
               "river_head": lambda: river, "founder_head": lambda: founder,
               "mountain_head": lambda: mountain}[t]()
        return self.head_mod(mod, head)

    def region(self, people: NWord, river: NWord | None = None) -> list[NWord]:
        temps = dict(self.conv.templates["region"])
        if river is None:
            temps.pop("river_land", None)
        t = self.pick(temps)
        land = self.el("land")
        if t == "people_land":
            return [self.tr.compound([_root_of(people), land])]
        if t == "river_land":
            return [self.tr.compound([river, land])]
        if t == "geo_land":
            return self.head_mod(self.el(self.r.choice(["forest", "field", "valley", "marsh",
                                                         "lake", "hill"])), land)
        return self.head_mod(self.el(self.r.choice(QUALITIES)), land)

    def people(self) -> list[NWord]:
        root = self.tr.native(f"ethn:{self.tr.id}")
        w = self.tr.compound([root, self.el("collective")])
        return [w] if self.syl(w) <= PEOPLE_BUDGET else [NWord.of(root)]

    # --- persons -------------------------------------------------------------------------------
    def given(self, sex: str) -> NWord:
        conv = self.conv
        dithematic = self.r.random() < conv.dithematic_share
        budget = DITHEMATIC_BUDGET if dithematic else GIVEN_BUDGET
        w = None
        for _ in range(4):
            if dithematic:
                a, b = self.r.sample(THEMES, 2)
                cand = self.tr.compound([self.el(a), self.el(b)])
            else:
                cand = NWord.of(self.el(f"given:{self.r.randrange(GIVEN_STOCK)}"))
            if w is None or self.syl(cand) < self.syl(w):
                w = cand
            if self.syl(w) <= budget:
                break
        if conv.gender and sex in ("m", "f"):
            suf = self.el("masc" if sex == "m" else "fem")
            base = w
            if is_v(w.phon[-1]) and is_v(suf.phon[0]) and \
                    sum(is_v(p) for p in w.phon) > 1:
                # the gender ending replaces a stem-final vowel (cf. Latin -us / -a)
                spell = w.spell[:-1] if is_v(w.spell[-1]) else w.spell
                base = NWord(w.phon[:-1], spell, w.morphs)
            gendered = self.tr.join(base, NWord.of(suf))
            if self.syl(gendered) <= budget:  # a long name drops the ending
                w = gendered
        return w

    def person(self, sex: str, father_given: NWord | None = None,
               clan: NWord | None = None) -> tuple[list[NWord], NWord]:
        given = self.given(sex)
        style = self.conv.person_style
        if style == "patronymic" and father_given is not None:
            rel = self.el("daughter_of" if sex == "f" else "son_of")
            if self.conv.patronymic == "suffix":
                return [given, self.tr.join(father_given, NWord.of(rel))], given
            return [given, NWord.of(rel), father_given], given
        if style == "clan" and clan is not None:
            return [given, clan], given
        return [given], given

    def clan(self, settlement: NWord | None) -> NWord:
        base = settlement if (settlement is not None and self.r.random() < 0.4) else \
            NWord.of(self.el(f"given:{self.r.randrange(GIVEN_STOCK)}"))
        return self.tr.join(base, NWord.of(self.el("descendant")))


def _root_of(w: NWord) -> NWord:
    """The ethnonym root without its collective suffix, if separable."""
    if len(w.morphs) >= 2 and w.morphs[-1].concept == "collective":
        m = w.morphs[0]
        return NWord.of(m)
    return w
