"""Provisional cultural geography and the World of Names adapter."""

from __future__ import annotations

from collections import defaultdict

import numpy as np

from worldofnames import CultureSpec, EntityRef, Layer, NamingEngine

from .geographic_features import FeatureCatalogue
from .surface_classes import SURFACE_LAND


NAMING_VERSION = "2.0.0"
REGION_COLUMNS = 6
REGION_ROWS = 4


class OverworldNamingContext:
    """A present-day cultural scenario, not a simulated settlement history."""

    def __init__(self, world, catalogue: FeatureCatalogue):
        self.world = world
        self.catalogue = catalogue
        land_y, land_x = np.where(world.hydrology.surface_class_code == SURFACE_LAND)
        self._land_x, self._land_y = land_x, land_y
        self._regions = sorted({self._grid_region(int(x), int(y))
                                for x, y in zip(land_x, land_y)})
        self._region_set = set(self._regions)
        self._entities: dict[str, EntityRef] = {}
        self._by_region: dict[str, list[str]] = defaultdict(list)
        for feature in (catalogue.features if self._regions else []):
            region = self.region_at(feature.x_index, feature.y_index)
            entity = EntityRef(feature.id, feature.kind, region)
            self._entities[feature.id] = entity
            self._by_region[region].append(feature.id)
        if self._regions and world.settlement_snapshot is not None:
            for site in world.settlement_snapshot.settlements:
                x = min(world.config.grid_width - 1, int(site.x_km / world.topology.cell_width_km))
                y = min(world.config.grid_height - 1, int(site.y_km / world.topology.cell_height_km))
                region = self.region_at(x, y)
                entity = EntityRef(site.id, "settlement", region)
                self._entities[site.id] = entity
                self._by_region[region].append(site.id)

    def _grid_region(self, x: int, y: int) -> str:
        c = self.world.config
        rx = min(REGION_COLUMNS - 1, x * REGION_COLUMNS // c.grid_width)
        ry = min(REGION_ROWS - 1, y * REGION_ROWS // c.grid_height)
        return f"culture_area:{rx}:{ry}"

    def region_at(self, x: int, y: int) -> str:
        if self.world.hydrology.surface_class_code[y, x] == SURFACE_LAND:
            return self._grid_region(x, y)
        if not len(self._land_x):
            raise ValueError("naming needs at least one inhabited land cell")
        width = self.world.config.grid_width
        dx = np.abs(self._land_x - x)
        dx = np.minimum(dx, width - dx) * self.world.topology.cell_width_km
        dy = (self._land_y - y) * self.world.topology.cell_height_km
        nearest = int(np.argmin(dx * dx + dy * dy))
        return self._grid_region(int(self._land_x[nearest]), int(self._land_y[nearest]))

    def cultures(self):
        used_families = {int(region.split(":")[1]) // 2 for region in self._regions}
        out = [CultureSpec(f"family:{i}") for i in sorted(used_families)]
        for region in self._regions:
            _, xs, ys = region.split(":")
            x, y = int(xs), int(ys)
            out.append(CultureSpec(f"culture:{x}:{y}", f"family:{x // 2}"))
        return out

    def regions(self):
        return self._regions

    def neighbors(self, region: str):
        _, xs, ys = region.split(":")
        x, y = int(xs), int(ys)
        result = [f"culture_area:{(x - 1) % REGION_COLUMNS}:{y}",
                  f"culture_area:{(x + 1) % REGION_COLUMNS}:{y}"]
        if y > 0:
            result.append(f"culture_area:{x}:{y - 1}")
        if y + 1 < REGION_ROWS:
            result.append(f"culture_area:{x}:{y + 1}")
        return [neighbor for neighbor in result if neighbor in self._region_set]

    def layers(self, region: str):
        _, x, y = region.split(":")
        return [Layer(f"culture:{x}:{y}", 0)]

    def entity(self, entity_id: str):
        return self._entities[entity_id]

    def entities(self, region: str):
        return sorted(self._by_region[region])


def generate_overworld_names(world, catalogue: FeatureCatalogue) -> dict:
    context = OverworldNamingContext(world, catalogue)
    if not context.regions():
        return {"version": NAMING_VERSION, "status": "no land naming regions",
                "anchor": "frisian", "regions": [], "cultures": [], "names": {}}
    engine = NamingEngine(world.config.seed, context, home_region=context.regions()[0])
    names = {}
    for entity_id in sorted(context._entities):
        entity = context.entity(entity_id)
        local = engine.name_for(entity_id)
        familiar = engine.familiar(entity_id)
        names[entity_id] = {
            "kind": entity.kind,
            "region_id": entity.region,
            "endonym": local.spelling,
            "familiar": familiar.spelling,
            "ipa": local.ipa,
            "gloss": local.gloss,
            "culture_id": local.tradition,
            "history": [
                {"tradition": stage.tradition, "spelling": stage.spelling,
                 "process": stage.process, "since": stage.since}
                for stage in local.history
            ],
        }
    return {
        "version": NAMING_VERSION,
        "status": "provisional present-day cultural geography",
        "anchor": "frisian",
        "regions": context.regions(),
        "cultures": [{"id": c.id, "parent": c.parent} for c in context.cultures()],
        "names": names,
    }
