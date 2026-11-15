"""Toponymic layers: names accumulate as cultures succeed one another in a region.

An entity is named by the culture present when it came into being (natural features by the
oldest culture). Each later culture either keeps the name, adapting it to its own sounds, or
replaces it. Rivers are the most conservative, settlements and regions less so, and
conquering elites rename more readily.
"""
from __future__ import annotations

from .. import seed as sd
from ..construct import Name, make
from .adaptation import adapt, calque
from .context import EntityRef, Layer

CONSERVATISM = {
    "river": 0.9, "lake": 0.8, "mountain": 0.75, "mountain_range": 0.75,
    "island": 0.75, "continent": 0.65, "ocean": 0.7, "sea": 0.7,
    "region": 0.5, "settlement": 0.6,
}


def naming_layers(world, ent: EntityRef) -> list[Layer]:
    ls = sorted(world.layers(ent.region), key=lambda l: (l.start, l.culture))
    if not ls:
        raise ValueError(f"region {ent.region} has no cultural layers")
    if ent.founded is None:
        return ls
    t = ent.founded
    alive = [l for l in ls if l.end is None or l.end > t]
    present = [l for l in alive if l.start <= t]
    first = present[-1] if present else alive[0]
    return [first] + [l for l in alive if l.start > first.start]


def resolve(engine, ent: EntityRef) -> Name:
    seq = naming_layers(engine.world, ent)
    r = sd.rng(engine.world_seed, "history", ent.id)
    first = seq[0]
    since = ent.founded if ent.founded is not None else first.start
    name = engine.coin(ent, first.culture, max(since, first.start))
    for layer in seq[1:]:
        if layer.culture == name.tradition:
            continue
        dst = engine.tradition(layer.culture)
        src = engine.tradition(name.tradition)
        keep = CONSERVATISM.get(ent.kind, 0.5) - (0.25 if layer.role == "conquest" else 0)
        if r.random() < keep:
            words = adapt(name.words, src, dst, r, ent.kind)
            name = make(dst, ent.kind, words, "adapted", f"from {src.id} {name.spelling}",
                        history=name.history, meta=name.meta, since=layer.start)
        else:
            new = engine.coin(ent, layer.culture, layer.start)
            new.history = name.history + [
                type(s)(s.tradition, s.spelling, s.ipa, "renamed",
                        f"replacing {src.id} {name.spelling}", s.since, s.words)
                for s in new.history]
            name = new
    return name


def stage_at(name: Name, t: int):
    """The stage of a name's history that was current at time t."""
    best = name.history[0]
    for s in name.history:
        if s.since is not None and s.since <= t:
            best = s
    return best


def exonym(engine, ent: EntityRef, culture: str) -> Name:
    local = engine.name_for(ent.id)
    if culture == local.tradition:
        return local
    dst = engine.tradition(culture)
    r = sd.rng(engine.world_seed, "exonym", ent.id, culture)
    # a culture that once held the place keeps its own historical name for it
    own = [s for s in local.history if s.tradition == culture]
    if own:
        s = own[-1]
        return make(dst, ent.kind, list(s.words), "inherited",
                    f"historical {culture} name, retained", history=local.history)
    src = engine.tradition(local.tradition)
    # personal names are respelled, not translated
    if local.transparent and ent.kind != "person" and r.random() < dst.calque_rate:
        words = calque(local.words, src, dst, r)
        if words:
            return make(dst, ent.kind, words, "calqued", f"translation of {local.spelling}",
                        history=local.history)
    words = adapt(local.words, src, dst, r, ent.kind)
    return make(dst, ent.kind, words, "exonym", f"adapted from {local.tradition} "
                f"{local.spelling}", history=local.history)
