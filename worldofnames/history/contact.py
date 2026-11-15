"""Cultural contact: neighbouring traditions borrow a few name elements from each other."""
from __future__ import annotations

from .. import seed as sd
from ..tradition.elements import SETTLE_HEADS, THEMES
from ..tradition.tradition import Morph, NWord
from .adaptation import adapt_word

BORROWABLE = THEMES + SETTLE_HEADS + ["diminutive"]


def neighbours(world, cid: str) -> list[str]:
    """Cultures that shared a border with `cid` while both were present."""
    out: set[str] = set()
    for reg in world.regions():
        mine = [l for l in world.layers(reg) if l.culture == cid]
        if not mine:
            continue
        for nb in list(world.neighbors(reg)) + [reg]:
            for l in world.layers(nb):
                if l.culture == cid:
                    continue
                for m in mine:
                    if _overlap(m, l):
                        out.add(l.culture)
    return sorted(out)


def _overlap(a, b) -> bool:
    a_end = a.end if a.end is not None else 10 ** 9
    b_end = b.end if b.end is not None else 10 ** 9
    return a.start < b_end and b.start < a_end


def apply_contact(engine, tr) -> None:
    """Fill `tr.borrowed` with adapted elements from neighbouring (pre-contact) traditions."""
    ws = engine.world_seed
    for nb in neighbours(engine.world, tr.id):
        r = sd.rng(ws, "contact", tr.id, nb)
        rel = engine.genealogy.related(tr.id, nb)
        p = 0.6 if rel == 0 else 0.35
        if r.random() > p:
            continue
        src = engine.base_tradition(nb)
        for concept in r.sample(BORROWABLE, r.randint(1, 3)):
            if concept in tr.borrowed:
                continue
            m = src.native(concept)
            w = adapt_word(NWord.of(m), src, tr, r, "contact")
            tr.borrowed[concept] = Morph(concept, w.phon, w.spell, nb)
            if concept in SETTLE_HEADS and concept not in tr.conventions.heads:
                tr.conventions.heads.append(concept)
