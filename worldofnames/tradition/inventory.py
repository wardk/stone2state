"""Proto-inventory selection for a tradition family.

Inventories are built series by series (stops by place, voicing, aspiration, fricatives, ...)
so that implicational tendencies hold by construction: a voiced stop comes with its voiceless
counterpart, /ʒ/ comes with /ʃ/, long vowels pair with short ones, rare series are rare.
Each family also receives a random "tilt" on segment frequencies, giving it a distinct feel.

Familiarity `f` (0 = far from the player, 1 = at home) pulls every choice towards the anchor
language: series the anchor has become likely, series it lacks become rare.
"""
from __future__ import annotations

import random

from ..phonetics.segments import LONG, SEGMENTS, TILDE

VOWEL_SYSTEMS = {
    ("a", "i", "u"): .08,
    ("a", "e", "i", "o", "u"): .40,
    ("a", "e", "i", "o", "u", "ə"): .12,
    ("a", "e", "i", "o", "u", "ɨ"): .06,
    ("a", "e", "ɛ", "i", "o", "ɔ", "u"): .16,
    ("a", "e", "i", "o", "u", "y", "ø"): .08,
    ("a", "e", "ɛ", "i", "o", "ɔ", "u", "ə"): .06,
    ("a", "æ", "e", "i", "o", "u", "ɑ"): .04,
}


def proto_inventory(r: random.Random, f: float = 0.0, anchor=None
                    ) -> tuple[list[str], list[str], dict[str, float]]:
    """Return (consonants, vowels, frequency weights) for a new family."""
    A = anchor.phonemes if anchor is not None else set()
    f = f if anchor is not None else 0.0

    def lean(p: float, *segs: str) -> float:
        """Probability p, pulled towards 'likely' if the anchor has any of segs, else 'rare'."""
        if f <= 0:
            return p
        has = any(s in A for s in segs)
        return (1 - f) * p + f * (0.9 if has else 0.03)

    c: list[str] = []

    def add(*ps: str):
        for p in ps:
            if p not in c:
                c.append(p)

    voicing = r.random() < lean(0.62, "b", "d", "g")
    aspiration = r.random() < lean(0.12, "pʰ", "tʰ", "kʰ")
    uvular = r.random() < lean(0.15, "q", "χ", "ʁ")
    retroflex = r.random() < lean(0.07, "ʈ", "ɖ", "ʂ")
    palatal_stops = r.random() < lean(0.07, "c", "ɟ")

    add("t", "k")
    if r.random() < lean(0.94, "p") or not voicing:
        add("p")
    if voicing:
        add("b", "d")
        if r.random() < lean(0.85, "g"):
            add("g")
    if aspiration:
        add("pʰ", "tʰ", "kʰ")
    if uvular:
        add("q")
    if retroflex:
        add("ʈ")
        if voicing:
            add("ɖ")
        if r.random() < 0.6:
            add("ɳ")
        if r.random() < 0.5:
            add("ʂ")
    if palatal_stops:
        add("c")
        if voicing:
            add("ɟ")
    if r.random() < lean(0.3, "ʔ"):
        add("ʔ")

    if r.random() < lean(0.45, "tʃ"):
        add("tʃ")
        if voicing and r.random() < lean(0.7, "dʒ"):
            add("dʒ")
    if r.random() < lean(0.2, "ts"):
        add("ts")
        if voicing and r.random() < lean(0.4, "dz"):
            add("dz")

    if r.random() < lean(0.93, "s"):
        add("s")
        if voicing and r.random() < lean(0.45, "z"):
            add("z")
    if r.random() < lean(0.45, "ʃ"):
        add("ʃ")
        if voicing and r.random() < lean(0.35, "ʒ"):
            add("ʒ")
    if r.random() < lean(0.55, "f"):
        add("f")
        if voicing and r.random() < lean(0.6, "v"):
            add("v")
    elif r.random() < lean(0.12, "v"):
        add("v")
    if r.random() < lean(0.3, "x"):
        add("x")
        if voicing and r.random() < lean(0.3, "ɣ"):
            add("ɣ")
    if uvular and r.random() < 0.6:
        add("χ")
    if r.random() < lean(0.08, "θ"):
        add("θ")
        if voicing and r.random() < lean(0.6, "ð"):
            add("ð")
    if r.random() < lean(0.65, "h"):
        add("h")
    for p, prob in (("ɬ", .06), ("β", .05), ("ç", .03), ("ħ", .04), ("ɸ", .03)):
        if r.random() < lean(prob, p):
            add(p)

    add("m", "n")
    if r.random() < lean(0.45, "ŋ"):
        add("ŋ")
    if r.random() < lean(0.35, "ɲ"):
        add("ɲ")
    if r.random() < lean(0.88, "l"):
        add("l")
    if r.random() < lean(0.06, "ʎ"):
        add("ʎ")
    rhotics = ["r", "ɾ", "ʁ", "ɹ", ""]
    rw = [45, 30, 6, 4, 15]
    if f > 0:
        anchor_rhotic = [x for x in rhotics[:-1] if x in A]
        rw = [w * (1 + 4 * f) if (x in A or (x == "" and not anchor_rhotic)) else w
              for x, w in zip(rhotics, rw)]
    rhotic = r.choices(rhotics, rw)[0]
    if rhotic:
        add(rhotic)
    if r.random() < lean(0.9, "j"):
        add("j")
    if r.random() < lean(0.8, "w"):
        add("w")

    systems = list(VOWEL_SYSTEMS)
    sw = [VOWEL_SYSTEMS[s] * (1 + 4 * f * len(set(s) & A) / len(s)) for s in systems]
    system = r.choices(systems, sw)[0]
    v = list(system)
    anchor_long = any(p.endswith(LONG) for p in A)
    anchor_nasal = any(TILDE in p for p in A)
    p_long = 0.28 if f <= 0 else (1 - f) * 0.28 + f * (0.9 if anchor_long else 0.03)
    p_nasal = 0.04 if f <= 0 else (1 - f) * 0.04 + f * (0.9 if anchor_nasal else 0.0)
    if r.random() < p_long:
        v += [x + LONG for x in system if x + LONG in SEGMENTS]
    if r.random() < p_nasal:
        v += [x + TILDE for x in system if x + TILDE in SEGMENTS]

    weights = {p: SEGMENTS[p].weight * r.uniform(0.4, 2.2) * (1 + 2 * f if p in A else 1)
               for p in c + v}
    return c, v, weights
