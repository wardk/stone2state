"""Phonotactics.

Two halves:

* `ProtoPhonotactics` is *designed*: the syllable shapes, clusters and stress rule of a family's
  ancestral stage, used to coin proto-forms.
* `Profile` is *observed*: a tradition's phonotactics are measured from a pool of its own words
  (proto-forms run through its sound changes). Phonotactics therefore emerge from history, as in
  real languages: a tradition that lost final vowels acquires final clusters.

Combinations are classed common / unusual / impossible.
"""
from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field

from ..phonetics.segments import SEGMENTS

COMMON, UNUSUAL, IMPOSSIBLE = "common", "unusual", "impossible"
_SCORE = {COMMON: 1.0, UNUSUAL: 0.15, IMPOSSIBLE: 0.0}


def is_v(p: str) -> bool:
    return SEGMENTS[p].kind == "V"


def runs(word) -> list[tuple[str, tuple[str, ...]]]:
    """Split a word into alternating ("C", cluster) / ("V", vowels) runs."""
    out: list[tuple[str, list[str]]] = []
    for p in word:
        k = "V" if is_v(p) else "C"
        if out and out[-1][0] == k:
            out[-1][1].append(p)
        else:
            out.append((k, [p]))
    return [(k, tuple(v)) for k, v in out]


@dataclass
class ProtoPhonotactics:
    consonants: list[str]
    vowels: list[str]
    weights: dict[str, float]
    onset_p: dict[str, float]  # none / single / cluster
    coda_p: dict[str, float]
    onset_clusters: list[tuple[str, ...]]
    coda_singles: list[str]
    coda_clusters: list[tuple[str, ...]]
    final_coda: bool
    hiatus: bool
    syllables: dict[int, float]
    stress: str
    complexity: str

    @classmethod
    def generate(cls, r: random.Random, consonants, vowels, weights, f: float = 0.0,
                 anchor=None) -> "ProtoPhonotactics":
        levels = ["simple", "moderate", "complex"]
        cw = [35, 45, 20]
        if anchor is not None:
            cw = [w * (1 + 4 * f) if lv == anchor.complexity else w for lv, w in zip(levels, cw)]
        complexity = r.choices(levels, cw)[0]
        onset_p = {"simple": {"none": .1, "single": .9, "cluster": 0},
                   "moderate": {"none": .1, "single": .78, "cluster": .12},
                   "complex": {"none": .08, "single": .66, "cluster": .26}}[complexity]
        coda_p = {"simple": {"none": .85, "single": .15, "cluster": 0},
                  "moderate": {"none": .55, "single": .45, "cluster": 0},
                  "complex": {"none": .4, "single": .45, "cluster": .15}}[complexity]
        cs = set(consonants)
        seg = SEGMENTS
        liquids = [p for p in consonants if seg[p].manner in ("lateral", "trill", "tap")]
        glides = [p for p in consonants if seg[p].manner == "approximant"]
        stops = [p for p in consonants if seg[p].manner == "stop" and p != "ʔ"]
        fric = [p for p in consonants if seg[p].manner == "fricative" and p != "h"]
        nasals = [p for p in consonants if seg[p].manner == "nasal"]

        cands: list[tuple[str, ...]] = []
        ban_tl = r.random() < 0.7
        for c1 in stops + [f for f in fric if f in ("f", "v", "x", "θ", "ʃ", "s")]:
            for c2 in liquids:
                if ban_tl and seg[c2].manner == "lateral" and seg[c1].place in ("alveolar", "dental"):
                    continue
                cands.append((c1, c2))
        if r.random() < 0.4:
            for c1 in stops:
                for c2 in glides:
                    cands.append((c1, c2))
        if complexity == "complex" and "s" in cs:
            for c2 in stops:
                if not seg[c2].voiced:
                    cands.append(("s", c2))
            if r.random() < 0.3:
                cands += [("s", n) for n in nasals if n in ("m", "n")]
        def keep_p(cluster, anchor_set) -> float:
            """Base 0.7; familiar families keep the anchor's clusters and drop others."""
            if anchor is None or f <= 0:
                return 0.7
            return (1 - f) * 0.7 + f * (0.95 if cluster in anchor_set else 0.05)
        a_onsets = set(anchor.onsets) if anchor is not None else set()
        a_codas = set(anchor.codas) if anchor is not None else set()
        onset_clusters = [c for c in cands if r.random() < keep_p(c, a_onsets)] or cands[:3]

        sonorants = nasals + liquids
        if complexity == "simple":
            coda_singles = ["n"] if r.random() < 0.6 else nasals
        else:
            coda_singles = list(sonorants)
            if "s" in cs:
                coda_singles.append("s")
            if r.random() < 0.55:
                coda_singles += [p for p in stops if not seg[p].aspirated]
            if r.random() < 0.3:
                coda_singles += [p for p in fric if p != "s"]
        coda_clusters: list[tuple[str, ...]] = []
        if complexity == "complex":
            for c1 in sonorants:
                for c2 in stops + (["s"] if "s" in cs else []):
                    if not seg[c2].voiced and r.random() < keep_p((c1, c2), a_codas) * 5 / 7:
                        coda_clusters.append((c1, c2))
            if "s" in cs and "t" in cs:
                coda_clusters.append(("s", "t"))
            if not coda_clusters:
                coda_p = {"none": .4, "single": .6, "cluster": 0}

        rules = ["initial", "penult", "final", "weight"]
        syllables = {"simple": {1: .2, 2: .6, 3: .2}, "moderate": {1: .3, 2: .55, 3: .15},
                     "complex": {1: .55, 2: .4, 3: .05}}[complexity]
        return cls(
            consonants=list(consonants), vowels=list(vowels), weights=dict(weights),
            onset_p=onset_p, coda_p=coda_p, onset_clusters=onset_clusters,
            coda_singles=sorted(set(coda_singles), key=consonants.index),
            coda_clusters=coda_clusters,
            final_coda=r.random() < 0.8, hiatus=r.random() < 0.3,
            syllables=syllables,
            stress=r.choices(rules, [w * (1 + 4 * f) if anchor is not None and
                                      rule == anchor.stress else w
                                      for rule, w in zip(rules, [35, 35, 12, 18])])[0],
            complexity=complexity,
        )

    def _pick(self, r: random.Random, items):
        return r.choices(items, [self.weights.get(p, 0.1) if isinstance(p, str)
                                 else sum(self.weights.get(q, .1) for q in p) / len(p)
                                 for p in items])[0]

    def word(self, r: random.Random, nsyl: int | None = None) -> tuple[str, ...]:
        if nsyl is None:
            nsyl = r.choices(list(self.syllables), list(self.syllables.values()))[0]
        out: list[str] = []
        single_onsets = [p for p in self.consonants]
        for i in range(nsyl):
            kinds = dict(self.onset_p)
            if not self.onset_clusters:
                kinds["cluster"] = 0
            if i > 0 and is_v(out[-1]) and not self.hiatus:
                kinds["none"] = 0
            if nsyl == 1 or (i > 0 and is_v(out[-1])):
                kinds["none"] *= 0.15  # vowel-only roots and hiatus are rare
            if i > 0 and out and not is_v(out[-1]):
                kinds["cluster"] = 0  # avoid long medial clusters
            kind = r.choices(list(kinds), list(kinds.values()))[0]
            onset: tuple[str, ...] = ()
            if kind == "single":
                onset = (self._pick(r, single_onsets),)
            elif kind == "cluster":
                onset = self._pick(r, self.onset_clusters)
            if out and onset and out[-1] == onset[0]:
                onset = ()
                if is_v(out[-1]):
                    onset = (self._pick(r, [c for c in single_onsets if c != out[-1]]),)
            vowel = self._pick(r, self.vowels)
            if onset and onset[-1] in ("j", "w"):
                bad = {"j": ("i", "iː", "ɪ"), "w": ("u", "uː", "ʊ", "o")}[onset[-1]]
                tries = 0
                while vowel in bad and tries < 6:
                    vowel = self._pick(r, self.vowels)
                    tries += 1
                if vowel in bad:
                    onset = onset[:-1] or (self._pick(r, [c for c in single_onsets
                                                          if c not in ("j", "w")]),)
            out.extend(onset)
            out.append(vowel)
            last = i == nsyl - 1
            ck = dict(self.coda_p)
            if last and not self.final_coda:
                ck = {"none": 1}
            if not self.coda_clusters:
                ck["cluster"] = 0
            if not self.coda_singles:
                ck["single"] = 0
            kind = r.choices(list(ck), list(ck.values()))[0]
            if kind == "single":
                out.append(self._pick(r, self.coda_singles))
            elif kind == "cluster":
                out.extend(self._pick(r, self.coda_clusters))
        return tuple(out)


@dataclass
class Profile:
    """Observed phonotactics of a tradition, measured from a pool of its words."""
    inventory: set[str] = field(default_factory=set)
    initial: Counter = field(default_factory=Counter)
    final: Counter = field(default_factory=Counter)
    medial: Counter = field(default_factory=Counter)
    vv: Counter = field(default_factory=Counter)
    stress: str = "initial"
    vowel_freq: Counter = field(default_factory=Counter)

    @classmethod
    def measure(cls, words, stress: str) -> "Profile":
        pr = cls(stress=stress)
        for w in words:
            pr.inventory.update(w)
            rs = runs(w)
            if rs and rs[0][0] == "C":
                pr.initial[rs[0][1]] += 1
            else:
                pr.initial[()] += 1
            if rs and rs[-1][0] == "C":
                pr.final[rs[-1][1]] += 1
            else:
                pr.final[()] += 1
            for i, (k, seq) in enumerate(rs):
                if k == "C" and 0 < i < len(rs) - 1:
                    pr.medial[seq] += 1
                if k == "V":
                    pr.vowel_freq.update(seq)
                    for a, b in zip(seq, seq[1:]):
                        pr.vv[(a, b)] += 1
        return pr

    @property
    def consonants(self) -> list[str]:
        return sorted(p for p in self.inventory if not is_v(p))

    @property
    def vowels(self) -> list[str]:
        return sorted(p for p in self.inventory if is_v(p))

    def epenthetic_vowel(self) -> str:
        short = [(n, v) for v, n in self.vowel_freq.items()
                 if not SEGMENTS[v].long and not SEGMENTS[v].nasal]
        if not short:
            return "a"
        # prefer a central / mid vowel if it is reasonably common, else the commonest
        short.sort(key=lambda t: (-t[0], t[1]))
        for n, v in short:
            if v in ("ə", "ɨ") and n >= short[0][0] * 0.2:
                return v
        return short[0][1]

    # --- classification -------------------------------------------------------------------
    def _cls_count(self, n: int) -> str:
        return COMMON if n >= 2 else UNUSUAL

    def classify_initial(self, cl: tuple[str, ...]) -> str:
        if cl in self.initial:
            return self._cls_count(self.initial[cl])
        if len(cl) <= 1:
            return UNUSUAL
        return IMPOSSIBLE

    def classify_final(self, cl: tuple[str, ...]) -> str:
        if cl in self.final:
            return self._cls_count(self.final[cl])
        if len(cl) == 0:
            return UNUSUAL
        if len(cl) == 1 and any(m and m[0] == cl[0] for m in self.medial):
            return UNUSUAL
        return IMPOSSIBLE

    def classify_medial(self, cl: tuple[str, ...]) -> str:
        if cl in self.medial:
            return self._cls_count(self.medial[cl])
        for i in range(len(cl) + 1):
            coda, onset = cl[:i], cl[i:]
            coda_ok = (not coda) or coda in self.final or any(m[:len(coda)] == coda
                                                              for m in self.medial
                                                              if len(m) > len(coda))
            onset_ok = (not onset) or onset in self.initial
            if coda_ok and onset_ok and len(cl) <= 3:
                return UNUSUAL
        return IMPOSSIBLE

    def classify_vv(self, a: str, b: str) -> str:
        if (a, b) in self.vv:
            return self._cls_count(self.vv[(a, b)])
        if self.vv and a != b and sum(self.vv.values()) >= 5:
            return UNUSUAL  # a language with hiatus tolerates unseen vowel pairs
        return IMPOSSIBLE

    def judgements(self, word) -> list[tuple[str, object]]:
        out: list[tuple[str, object]] = []
        for p in word:
            if p not in self.inventory:
                out.append((IMPOSSIBLE, ("phoneme", p)))
        rs = runs(word)
        if not any(k == "V" for k, _ in rs):
            return out + [(IMPOSSIBLE, ("no-vowel",))]
        first = rs[0][1] if rs[0][0] == "C" else ()
        out.append((self.classify_initial(first), ("initial", first)))
        last = rs[-1][1] if rs[-1][0] == "C" else ()
        out.append((self.classify_final(last), ("final", last)))
        for i, (k, seq) in enumerate(rs):
            if k == "C" and 0 < i < len(rs) - 1:
                out.append((self.classify_medial(seq), ("medial", seq)))
            if k == "V":
                for a, b in zip(seq, seq[1:]):
                    out.append((self.classify_vv(a, b), ("vv", (a, b))))
        return out

    def classify(self, word) -> str:
        js = [j for j, _ in self.judgements(word)]
        if IMPOSSIBLE in js:
            return IMPOSSIBLE
        if UNUSUAL in js:
            return UNUSUAL
        return COMMON

    def validate(self, word) -> bool:
        return self.classify(word) != IMPOSSIBLE

    def score(self, word) -> float:
        s = 1.0
        for j, _ in self.judgements(word):
            s *= _SCORE[j]
        return s

    # --- syllables & stress -------------------------------------------------------------------
    def syllabify(self, word) -> list[tuple[str, ...]]:
        word = tuple(word)
        nuclei = [i for i, p in enumerate(word) if is_v(p)]
        if not nuclei:
            return [word]
        bounds = [0]
        for a, b in zip(nuclei, nuclei[1:]):
            cl = word[a + 1:b]
            split = len(cl)  # index in cl where the onset begins
            for k in range(len(cl)):
                if cl[k:] in self.initial and self.initial[cl[k:]] > 0:
                    split = k
                    break
            else:
                split = max(len(cl) - 1, 0)
            bounds.append(a + 1 + split)
        bounds.append(len(word))
        return [word[bounds[i]:bounds[i + 1]] for i in range(len(bounds) - 1)]

    def stress_index(self, sylls) -> int:
        n = len(sylls)
        rule = self.stress
        if n <= 1 or rule == "initial":
            return 0
        if rule == "final":
            return n - 1
        if rule == "penult":
            return n - 2
        # weight-sensitive (Latin-like)
        if n == 2:
            return 0
        pen = sylls[-2]
        heavy = (not is_v(pen[-1])) or any(SEGMENTS[p].long for p in pen if is_v(p))
        return n - 2 if heavy else n - 3
