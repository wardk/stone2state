"""A coarse, static ecological scenario for the Dracotheuthis dossier.

Indices describe plausible occurrence, not animal counts or a dated history.
Mist and uplift are geographic proxies; no atmospheric flight model is implied.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from .generation_result import StageContract, timed_generation
from .geographic_features import CONTINENT_MIN_AREA_KM2, _components
from .surface_classes import SURFACE_LAND, SURFACE_OCEAN
from .topology import CylindricalTopology

if TYPE_CHECKING:
    from .world import ClimateLayer, ElevationLayer, HydrologyLayer, VegetationLayer
    from .volcanism import VolcanismLayer


@dataclass(frozen=True)
class EcologicalFeaturesConfig:
    enabled: bool = True
    region_threshold: float = 0.38
    minimum_region_cells: int = 3
    maximum_stranding_sites: int = 12
    stranding_spacing_km: float = 350.0
    geothermal_enabled: bool = True
    lithothermes_min_productivity_kg_m2_year: float = 0.15
    lithothermes_range_radius_km: float = 5000.0
    lithothermes_colony_probability: float = 0.55
    lithothermes_colony_spacing_km: float = 75.0
    lithothermes_minimum_colonies: int = 2
    lithothermes_maximum_colonies: int = 16

    def validate(self) -> None:
        if not isinstance(self.enabled, bool):
            raise ValueError("ecology enabled must be a boolean")
        if not isinstance(self.geothermal_enabled, bool):
            raise ValueError("geothermal ecology enabled must be a boolean")
        if not np.isfinite(self.region_threshold) or not 0 < self.region_threshold <= 1:
            raise ValueError("ecology region threshold must be in (0, 1]")
        for name in ("minimum_region_cells", "maximum_stranding_sites"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if not np.isfinite(self.stranding_spacing_km) or self.stranding_spacing_km <= 0:
            raise ValueError("stranding spacing must be positive and finite")
        for name in ("lithothermes_range_radius_km", "lithothermes_colony_spacing_km"):
            value = getattr(self, name)
            if not np.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be positive and finite")
        if not np.isfinite(self.lithothermes_min_productivity_kg_m2_year) or self.lithothermes_min_productivity_kg_m2_year < 0:
            raise ValueError("minimum Lithothermes productivity must be nonnegative and finite")
        if not np.isfinite(self.lithothermes_colony_probability) or not 0 <= self.lithothermes_colony_probability <= 1:
            raise ValueError("Lithothermes colony probability must be in [0, 1]")
        if isinstance(self.lithothermes_maximum_colonies, bool) or not isinstance(self.lithothermes_maximum_colonies, int) or self.lithothermes_maximum_colonies < 1:
            raise ValueError("maximum Lithothermes colonies must be a positive integer")
        if isinstance(self.lithothermes_minimum_colonies, bool) or not isinstance(self.lithothermes_minimum_colonies, int) or not 0 <= self.lithothermes_minimum_colonies <= self.lithothermes_maximum_colonies:
            raise ValueError("minimum Lithothermes colonies must be between zero and the maximum")


@dataclass(frozen=True)
class EcologicalFeature:
    id: str
    kind: str
    x_index: int
    y_index: int
    cell_indices: tuple[int, ...]
    area_km2: float
    strength: float
    explanation: str
    source_id: str | None = None


@dataclass(frozen=True)
class GeothermalCandidate:
    complex_id: str
    x_index: int
    y_index: int
    status: str
    habitat_score: float
    landmass_id: str | None
    explanation: str


@dataclass(frozen=True)
class EcologicalFeaturesLayer:
    giganticus_presence: np.ndarray
    aeroraptor_presence: np.ndarray
    stranding_likelihood: np.ndarray
    features: tuple[EcologicalFeature, ...]
    lithothermes_eligible: np.ndarray | None = None
    lithothermes_range: np.ndarray | None = None
    lithothermes_presence: np.ndarray | None = None
    glyptoryctes_presence: np.ndarray | None = None
    lithothermes_predation_exposure: np.ndarray | None = None
    geothermal_candidates: tuple[GeothermalCandidate, ...] = ()
    lithothermes_landmass_id: str | None = None
    package_version: str = "1.1.0"
    interpretation: str = "Static, provisional occurrence and natural opportunity; not animal counts or observed events."


CONTRACT = StageContract(
    "ecological_features", produces=("ecological_features",),
    reads=(
        "climate.annual_temperature_c", "climate.atmospheric_moisture",
        "climate.seasonal_precipitation_mm", "climate.continentality",
        "elevation.slope_m_per_km", "hydrology.surface_class_code",
        "hydrology.geomorphic_floodplain_fraction", "vegetation.tree_cover_fraction",
        "vegetation.potential_productivity_kg_m2_year", "volcanism.hydrothermal_complexes",
    ),
    source="backend.ecological_features.build_ecological_features",
)


def _ramp(values: np.ndarray, low: float, high: float) -> np.ndarray:
    return np.clip((values - low) / (high - low), 0, 1)


def _nearby(values: np.ndarray) -> np.ndarray:
    """One-cell neighbourhood, wrapping east-west and bounded north-south."""
    return np.maximum.reduce((values, np.roll(values, 1, axis=1), np.roll(values, -1, axis=1),
                              np.pad(values[:-1], ((1, 0), (0, 0))),
                              np.pad(values[1:], ((0, 1), (0, 0)))))


def _regions(values: np.ndarray, kind: str, explanation: str,
             config: EcologicalFeaturesConfig, topology: CylindricalTopology) -> list[EcologicalFeature]:
    mask = values >= config.region_threshold
    remaining = set(int(i) for i in np.flatnonzero(mask))
    result = []
    width = topology.grid_width
    for start in sorted(remaining):
        if start not in remaining:
            continue
        remaining.remove(start)
        queue = deque([start])
        cells = []
        while queue:
            index = queue.popleft()
            cells.append(index)
            y, x = divmod(index, width)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                neighbor = topology.neighbor_cell(x, y, dx, dy)
                if neighbor is None:
                    continue
                nx, ny = neighbor
                next_index = ny * width + nx
                if next_index in remaining:
                    remaining.remove(next_index)
                    queue.append(next_index)
        if len(cells) < config.minimum_region_cells:
            continue
        cells.sort()
        anchor = max(cells, key=lambda i: (float(values.flat[i]), -i))
        y, x = divmod(anchor, width)
        result.append(EcologicalFeature(
            f"ecology.{kind}.{start}", kind, x, y, tuple(cells),
            len(cells) * topology.cell_width_km * topology.cell_height_km,
            float(values.flat[anchor]), explanation,
        ))
    return result


def _geothermal_species(config, topology, hydrology, vegetation, volcanism, raptor, seed):
    """Seed a coherent land range, then draw sparse possible colony sites."""
    shape = hydrology.surface_class_code.shape
    empty = np.zeros(shape, dtype=float)
    if not config.enabled or not config.geothermal_enabled or volcanism is None:
        return (empty.copy(), empty.copy(), empty.copy(), empty.copy(), empty.copy(), (), (), None)
    land = hydrology.surface_class_code == SURFACE_LAND
    labels, groups = _components(land, topology)
    productivity = vegetation.potential_productivity_kg_m2_year
    candidates = []
    for site in volcanism.hydrothermal_complexes:
        y, x = site.y_index, site.x_index
        viable = bool(land[y, x] and productivity[y, x] >= config.lithothermes_min_productivity_kg_m2_year)
        score = float(np.clip(site.strength * (0.7 + 0.3 * min(productivity[y, x] / 1.0, 1.0)), 0, 1))
        component = int(labels[y, x]) if land[y, x] else -1
        candidates.append((site, viable, score, component))
    eligible = empty.copy()
    for site, viable, score, _ in candidates:
        if viable:
            eligible[site.y_index, site.x_index] = max(eligible[site.y_index, site.x_index], score)
    counts = np.bincount([component for _, viable, _, component in candidates if viable], minlength=len(groups)) if groups else np.array([])
    if not len(counts) or not counts.any():
        records = tuple(GeothermalCandidate(site.id, site.x_index, site.y_index, "ineligible", score,
                                            f"landmass:{min(groups[component])}" if component >= 0 else None,
                                            "No terrestrial hydrothermal site with sufficient surrounding vegetation.")
                        for site, _, score, component in candidates)
        return eligible, empty.copy(), empty.copy(), empty.copy(), empty.copy(), records, (), None
    rng = np.random.default_rng(seed)
    choices = np.flatnonzero(counts)
    cell_area = topology.cell_width_km * topology.cell_height_km
    continental_choices = np.array([index for index in choices
                                    if len(groups[int(index)]) * cell_area >= CONTINENT_MIN_AREA_KM2], dtype=int)
    if len(continental_choices):
        choices = continental_choices
    weights = np.sqrt(counts[choices].astype(float))
    chosen = int(rng.choice(choices, p=weights / weights.sum()))
    landmass_id = f"landmass:{min(groups[chosen])}"
    anchors = [(site, score) for site, viable, score, component in candidates if viable and component == chosen]
    anchor_weights = np.array([score for _, score in anchors], dtype=float)
    anchor_site = anchors[int(rng.choice(len(anchors), p=anchor_weights / anchor_weights.sum()))][0]
    # Shortest four-neighbour land path; both the range and the continent wrap east-west.
    from collections import deque
    start = anchor_site.y_index * topology.grid_width + anchor_site.x_index
    steps = np.full(shape, -1, dtype=np.int32)
    steps[anchor_site.y_index, anchor_site.x_index] = 0
    queue = deque([start])
    max_steps = int(config.lithothermes_range_radius_km / min(topology.cell_width_km, topology.cell_height_km))
    while queue:
        index = queue.popleft()
        y, x = divmod(index, topology.grid_width)
        if steps[y, x] >= max_steps:
            continue
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            neighbor = topology.neighbor_cell(x, y, dx, dy)
            if neighbor is None:
                continue
            nx, ny = neighbor
            if land[ny, nx] and steps[ny, nx] < 0:
                steps[ny, nx] = steps[y, x] + 1
                queue.append(ny * topology.grid_width + nx)
    range_field = (steps >= 0).astype(float)
    in_range = [(site, score) for site, viable, score, component in candidates
                if viable and component == chosen and steps[site.y_index, site.x_index] >= 0]
    # A scored random draw keeps results sparse without privileging catalogue order.
    draws = [(float(rng.random()), site, score) for site, score in in_range]
    draws.sort(key=lambda item: item[0])
    selected = []
    for draw, site, score in draws:
        if draw >= config.lithothermes_colony_probability and selected:
            continue
        position = topology.cell_center(site.x_index, site.y_index)
        if any(topology.distance(position, topology.cell_center(other.x_index, other.y_index))
               < config.lithothermes_colony_spacing_km for other, _ in selected):
            continue
        selected.append((site, score))
        if len(selected) >= config.lithothermes_maximum_colonies:
            break
    # Keep a viable multi-site range from disappearing by chance alone.
    for _, site, score in draws:
        if len(selected) >= config.lithothermes_minimum_colonies:
            break
        if any(other.id == site.id for other, _ in selected):
            continue
        position = topology.cell_center(site.x_index, site.y_index)
        if any(topology.distance(position, topology.cell_center(other.x_index, other.y_index))
               < config.lithothermes_colony_spacing_km for other, _ in selected):
            continue
        selected.append((site, score))
    selected_ids = {site.id for site, _ in selected}
    presence = empty.copy()
    features = []
    for site, score in selected:
        presence[site.y_index, site.x_index] = max(presence[site.y_index, site.x_index], score)
        index = site.y_index * topology.grid_width + site.x_index
        features.append(EcologicalFeature(
            f"ecology.lithothermes_colony.{site.id}", "lithothermes_colony", site.x_index,
            site.y_index, (index,), topology.cell_width_km * topology.cell_height_km, score,
            "Possible Lithothermes colony at a viable hydrothermal complex within the seeded land-connected range. Fluor-apatite and microbial feeding are lore assumptions, not mapped chemistry.", site.id,
        ))
    records = []
    for site, viable, score, component in candidates:
        status = ("ineligible" if not viable else "outside_range" if component != chosen or
                  steps[site.y_index, site.x_index] < 0 else "selected" if site.id in selected_ids else "unselected")
        reason = {"ineligible": "Insufficient terrestrial hydrothermal and vegetation setting.",
                  "outside_range": "Viable setting outside the seeded land-connected range.",
                  "selected": "Seeded possible colony; mineral and microbial details are lore assumptions.",
                  "unselected": "Viable site inside the range, not chosen by the sparse draw or spacing."}[status]
        records.append(GeothermalCandidate(site.id, site.x_index, site.y_index, status, score,
                                           f"landmass:{min(groups[component])}" if component >= 0 else None,
                                           reason))
    # The grazer/predator has a broader local opportunity, but cannot cross sea.
    glypto = empty.copy()
    for site, score in selected:
        sy, sx = site.y_index, site.x_index
        for dy in range(-3, 4):
            ny = sy + dy
            if not 0 <= ny < shape[0]:
                continue
            for dx in range(-3, 4):
                nx = (sx + dx) % shape[1]
                if labels[ny, nx] != chosen:
                    continue
                vegetation_factor = np.clip(productivity[ny, nx] / 0.7, 0, 1)
                distance_factor = max(0.0, 1.0 - (abs(dx) + abs(dy)) / 7.0)
                glypto[ny, nx] = max(glypto[ny, nx], score * vegetation_factor * distance_factor)
    exposure = presence * raptor
    return eligible, range_field, presence, glypto, exposure, tuple(records), tuple(features), landmass_id


@timed_generation("ecological_features_generation_seconds")
def build_ecological_features(
    config: EcologicalFeaturesConfig, topology: CylindricalTopology,
    climate: ClimateLayer, elevation: ElevationLayer,
    hydrology: HydrologyLayer, vegetation: VegetationLayer,
    volcanism: VolcanismLayer | None = None, seed: int = 0,
) -> EcologicalFeaturesLayer:
    # Read inputs consistently even when disabled, preserving the traced contract.
    surface = hydrology.surface_class_code
    temp = climate.annual_temperature_c
    moisture = climate.atmospheric_moisture
    dry_season_rain = np.min(climate.seasonal_precipitation_mm, axis=0)
    maritime = 1 - climate.continentality
    slope = elevation.slope_m_per_km
    floodplain = hydrology.geomorphic_floodplain_fraction
    tree = vegetation.tree_cover_fraction
    land = surface == SURFACE_LAND
    ocean = surface == SURFACE_OCEAN
    coast = land & _nearby(ocean)
    near_land = _nearby(land)
    wetland = _ramp(floodplain, 0, .3)
    relief = _ramp(slope, 2, 35)
    # No conversion to measured relative humidity, fog hours or flight energy.
    hydration = .55 * _ramp(moisture, .08, .65) + .45 * _ramp(dry_season_rain, 15, 160)
    moisture_setting = np.maximum.reduce((maritime, wetland, relief * tree))
    thermal_range = _ramp(temp, -5, 8) * (1 - _ramp(temp, 30, 40))
    giant = np.clip(hydration * (.35 + .65 * moisture_setting) * thermal_range, 0, 1)
    giant *= (land | (ocean & near_land))
    warm = _ramp(temp, 0, 18) * (1 - _ramp(temp, 35, 45))
    raptor = np.clip(warm * (.30 + .70 * relief) * (.55 + .45 * (1 - tree)), 0, 1) * land
    # Expected salvage opportunity, distinct from an actual carcass inventory.
    strandings = _nearby(giant) * (.55 * coast + .45 * relief) * land
    if not config.enabled:
        giant = np.zeros_like(giant)
        raptor = np.zeros_like(raptor)
        strandings = np.zeros_like(strandings)
    features = _regions(giant, "giganticus_region",
                        "Moist maritime air, wet lowlands or wooded slopes offer plausible hydration stops for the giants.",
                        config, topology)
    features += _regions(raptor, "aeroraptor_territory",
                         "Warm, rugged and relatively open ground offers a plausible hunting and nesting landscape.",
                         config, topology)
    sites: list[tuple[float, float]] = []
    for index in np.argsort(-strandings.ravel(), kind="stable"):
        if strandings.flat[index] < config.region_threshold:
            break
        y, x = divmod(int(index), topology.grid_width)
        position = topology.cell_center(x, y)
        if any(topology.distance(position, other) < config.stranding_spacing_km for other in sites):
            continue
        sites.append(position)
        features.append(EcologicalFeature(
            f"ecology.stranding_site.{index}", "stranding_site", x, y, (int(index),),
            topology.cell_width_km * topology.cell_height_km, float(strandings[y, x]),
            "A coast or steep slope near giant habitat offers potential for occasional strandings; no carcass is currently placed.",
        ))
        if len(sites) >= config.maximum_stranding_sites:
            break
    eligible, range_field, presence, glypto, exposure, candidates, colony_features, landmass_id = (
        _geothermal_species(config, topology, hydrology, vegetation, volcanism, raptor, seed)
    )
    features.extend(colony_features)
    return EcologicalFeaturesLayer(
        giant, raptor, np.clip(strandings, 0, 1), tuple(features), eligible,
        range_field, presence, glypto, exposure, candidates, landmass_id,
    )
