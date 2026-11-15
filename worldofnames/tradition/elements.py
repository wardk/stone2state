"""Reusable name elements: a compact concept list.

Each concept gets one proto-root per family; every tradition's form is that root's reflex.
The stock is deliberately small, so the same elements recur across a region.
"""
from __future__ import annotations

# concept -> (category, preferred proto syllable count or None for family default)
CONCEPTS: dict[str, tuple[str, int | None]] = {
    # landscape
    "river": ("geo", None), "water": ("geo", 1), "stream": ("geo", None),
    "lake": ("geo", None), "marsh": ("geo", None), "spring": ("geo", None),
    "hill": ("geo", 1), "mountain": ("geo", None), "peak": ("geo", 1), "stone": ("geo", 1),
    "valley": ("geo", None), "forest": ("geo", None), "field": ("geo", None), "ford": ("geo", 1),
    "island": ("geo", None),
    # settlement heads
    "settlement": ("settle", 1), "fort": ("settle", 1), "town": ("settle", None),
    "house": ("settle", 1), "farm": ("settle", None), "enclosure": ("settle", None),
    # qualities
    "white": ("quality", None), "dark": ("quality", None), "red": ("quality", None),
    "high": ("quality", None), "old": ("quality", None), "new": ("quality", None),
    "great": ("quality", None), "cold": ("quality", 1), "bright": ("quality", None),
    "green": ("quality", None),
    # creatures & trees
    "wolf": ("creature", None), "bear": ("creature", None), "eagle": ("creature", None),
    "horse": ("creature", None), "oak": ("creature", 1), "raven": ("creature", None),
    # personal-name themes
    "ruler": ("theme", None), "battle": ("theme", None), "glory": ("theme", None),
    "strong": ("theme", None), "friend": ("theme", None), "protect": ("theme", None),
    "spear": ("theme", 1), "peace": ("theme", None), "wise": ("theme", None),
    "gift": ("theme", 1), "god": ("theme", 1), "people": ("theme", None),
}

# affixes: concept -> (position, proto shape) ; shape "V" = vowel-only, "VC", "CV", "CVC"
AFFIXES: dict[str, tuple[str, str]] = {
    "hydronym": ("suffix", "VCV"),   # old river-name suffix
    "place": ("suffix", "VC"),       # generic locative
    "land": ("suffix", "CVC"),
    "collective": ("suffix", "VC"),  # peoples
    "diminutive": ("suffix", "CV"),
    "masc": ("suffix", "V"),
    "fem": ("suffix", "V"),
    "son_of": ("suffix", "CVC"),
    "daughter_of": ("suffix", "CVC"),
    "descendant": ("suffix", "CV"),
}

THEMES = [c for c, (cat, _) in CONCEPTS.items() if cat in ("theme", "creature")] + \
    ["bright", "high", "old", "great", "white"]
GEO = [c for c, (cat, _) in CONCEPTS.items() if cat == "geo"]
QUALITIES = [c for c, (cat, _) in CONCEPTS.items() if cat == "quality"]
CREATURES = [c for c, (cat, _) in CONCEPTS.items() if cat == "creature"]
SETTLE_HEADS = ["settlement", "fort", "town", "house", "farm", "enclosure", "ford"]

GIVEN_STOCK = 36   # meaningless traditional given-name roots per family
OLD_ROOTS = 24     # meaningless archaic roots (hydronyms, oronyms)

GLOSS = {
    "son_of": "son of", "daughter_of": "daughter of", "hydronym": "(river suffix)",
    "place": "(place suffix)", "land": "land", "collective": "(people suffix)",
    "diminutive": "(diminutive)", "masc": "(masc.)", "fem": "(fem.)",
    "descendant": "descendant",
}


def gloss(concept: str | None) -> str:
    if concept is None:
        return "?"
    if concept.startswith("given:"):
        return "(name)"
    if concept.startswith("old:"):
        return "(ancient, meaning lost)"
    if concept.startswith("ethn:"):
        return "(ethnonym)"
    return GLOSS.get(concept, concept)
