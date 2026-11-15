"""A small mock world implementing `WorldContext`, standing in for the real simulator.

Geography: a 6×4 grid of regions. History, oldest first:
  * an old family (Ur-) covers the west and centre; one branch survives in the mountains
  * family North migrates into the northern rows, family South into the southern rows
  * an isolate family East holds the eastern edge
  * a northern branch later conquers part of the south (an elite overlay)
"""
from __future__ import annotations

from . import seed as sd
from .family import CultureSpec
from .history.context import EntityRef, Layer

W, H = 6, 4

CULTURES = [
    CultureSpec("ur"), CultureSpec("ur.west", "ur", extinct=True),
    CultureSpec("ur.hill", "ur"),
    CultureSpec("north"), CultureSpec("north.a", "north"), CultureSpec("north.b", "north"),
    CultureSpec("north.a1", "north.a"), CultureSpec("north.a2", "north.a"),
    CultureSpec("north.b1", "north.b"), CultureSpec("north.b2", "north.b"),
    CultureSpec("south"), CultureSpec("south.a", "south"), CultureSpec("south.b", "south"),
    CultureSpec("south.a1", "south.a"), CultureSpec("south.a2", "south.a"),
    CultureSpec("south.b1", "south.b"),
    CultureSpec("east"), CultureSpec("east.1", "east"),
]


class MockWorld:
    def __init__(self, seed: int = 0):
        self.seed = seed
        self._regions = [f"r{x}{y}" for y in range(H) for x in range(W)]
        self._layers: dict[str, list[Layer]] = {}
        self._entities: dict[str, EntityRef] = {}
        self._by_region: dict[str, list[str]] = {r: [] for r in self._regions}
        for reg in self._regions:
            self._layers[reg] = self._make_layers(reg)
        for reg in self._regions:
            self._make_entities(reg)

    @staticmethod
    def pos(region: str) -> tuple[int, int]:
        return int(region[1]), int(region[2])

    # --- history ---------------------------------------------------------------------------
    def _make_layers(self, reg: str) -> list[Layer]:
        x, y = self.pos(reg)
        r = sd.rng(self.seed, "layers", reg)
        out: list[Layer] = []
        if x == W - 1:
            return [Layer("east.1", 0)]
        mountains = x in (2, 3) and y in (1, 2)
        if mountains:
            # the old population survives in the highlands
            return [Layer("ur.hill", 0)]
        out.append(Layer("ur.west", 0, 1000 + r.randint(-100, 100)))
        if y <= 1:
            cul = ("north.a1" if x <= 1 else "north.a2") if y == 0 else \
                ("north.b1" if x <= 2 else "north.b2")
            out.append(Layer(cul, out[-1].end))
        else:
            cul = ("south.a1" if x <= 1 else "south.a2") if y == 3 else "south.b1"
            out.append(Layer(cul, out[-1].end))
            if x in (0, 1) and y == 2:
                out[-1] = Layer(cul, out[-1].start, 1700)
                out.append(Layer("north.b1", 1700, None, "conquest"))
        return out

    # --- entities --------------------------------------------------------------------------
    def _add(self, ent: EntityRef):
        self._entities[ent.id] = ent
        self._by_region[ent.region].append(ent.id)

    def _make_entities(self, reg: str):
        r = sd.rng(self.seed, "entities", reg)
        self._add(EntityRef(f"region:{reg}", "region", reg, founded=None))
        self._add(EntityRef(f"river:{reg}", "river", reg, founded=None))
        if r.random() < 0.5 or reg in ("r21", "r31", "r22", "r32"):
            self._add(EntityRef(f"mountain:{reg}", "mountain", reg, founded=None))
        layers = self._layers[reg]
        for i in range(r.randint(2, 3)):
            lay = r.choice(layers)
            end = lay.end if lay.end is not None else 2000
            t = r.randint(lay.start, max(lay.start, end - 1))
            self._add(EntityRef(f"settlement:{reg}:{i}", "settlement", reg, founded=t))
        # a small family: father, son, daughter
        home = f"settlement:{reg}:0"
        clan = f"clan:{reg}"
        self._add(EntityRef(f"person:{reg}:father", "person", reg, founded=1960,
                            attrs={"sex": "m", "clan": clan, "home": home}))
        self._add(EntityRef(f"person:{reg}:son", "person", reg, founded=1990,
                            attrs={"sex": "m", "father": f"person:{reg}:father", "clan": clan,
                                   "home": home}))
        self._add(EntityRef(f"person:{reg}:daughter", "person", reg, founded=1993,
                            attrs={"sex": "f", "father": f"person:{reg}:father", "clan": clan,
                                   "home": home}))

    # --- WorldContext ------------------------------------------------------------------------
    def cultures(self):
        return CULTURES

    def regions(self):
        return list(self._regions)

    def neighbors(self, region: str):
        x, y = self.pos(region)
        out = []
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if 0 <= nx < W and 0 <= ny < H:
                out.append(f"r{nx}{ny}")
        return out

    def layers(self, region: str):
        return self._layers[region]

    def entity(self, entity_id: str) -> EntityRef:
        return self._entities[entity_id]

    def entities(self, region: str):
        return list(self._by_region[region])

    def current(self, region: str) -> str:
        return self._layers[region][-1].culture
