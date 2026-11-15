"""Naming conventions per entity kind.

Family defaults are perturbed per tradition, so related traditions name things in similar but
not identical ways.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

BASE = {
    "river": {"old": 3, "old_suffix": 4, "quality_water": 2, "creature_water": 1},
    "mountain": {"quality_mountain": 4, "creature_mountain": 2, "old": 2, "quality_peak": 2},
    "settlement": {"quality_head": 3, "geo_head": 3, "river_head": 3, "founder_head": 3,
                   "people_place": 1, "mountain_head": 1},
    "region": {"people_land": 1.2, "quality_land": 1.5, "river_land": 4, "geo_land": 1.5},
}


@dataclass
class Conventions:
    templates: dict[str, dict[str, float]]
    person_style: str
    patronymic: str        # "suffix" | "prefix"
    gender: bool
    compound_order: str    # "mod-head" | "head-mod"
    separate_words: float  # probability a modifier+head name is written as two words
    dithematic_share: float
    heads: list[str]       # settlement head elements this tradition favours

    @classmethod
    def generate(cls, r: random.Random, family) -> "Conventions":
        templates = {k: {t: w * r.uniform(0.3, 1.8) for t, w in d.items()}
                     for k, d in BASE.items()}
        style = family.person_style
        if r.random() < 0.2:
            style = r.choice(["dithematic", "patronymic", "clan", "mono"])
        order = family.compound_order
        if r.random() < 0.1:
            order = "head-mod" if order == "mod-head" else "mod-head"
        heads_all = ["settlement", "fort", "town", "house", "farm", "enclosure", "ford"]
        heads = r.sample(heads_all, r.randint(2, 4))
        return cls(
            templates=templates, person_style=style,
            patronymic=family.patronymic if r.random() > 0.15 else
            ("prefix" if family.patronymic == "suffix" else "suffix"),
            gender=family.gender if r.random() > 0.1 else not family.gender,
            compound_order=order,
            separate_words=(0.15 if order == "mod-head" else 0.8) * r.uniform(0.5, 1.5),
            dithematic_share=r.uniform(0.5, 0.9) if style == "dithematic" else r.uniform(0, .25),
            heads=heads,
        )
