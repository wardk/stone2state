"""Conserved fishing resources derived from physical aquatic habitat."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from typing import TYPE_CHECKING, Mapping

import numpy as np

from .generation_result import StageContract
from .food import FrozenDict, TechnologyPackage
from .resource_ledger import AQUATIC_DOMAIN, ResourceFlow, TimePeriod
from .surface_classes import SURFACE_LAKE, SURFACE_LAND, SURFACE_OCEAN
# Re-exported: FishingConfig lives on WorldConfig and is defined beside it.
from .world import FishingConfig

if TYPE_CHECKING:
    from .topology import CylindricalTopology
    from .world import ClimateLayer, HydrologyConfig, HydrologyLayer


@dataclass(frozen=True)
class FishingEnvironment:
    """Physical inputs shared by generation and settlement fishing queries."""
    topology: CylindricalTopology
    elevation_m: np.ndarray
    climate: ClimateLayer
    hydrology: HydrologyLayer
    hydrology_config: HydrologyConfig | None


def _fishing_environment(world: object) -> FishingEnvironment:
    if isinstance(world, FishingEnvironment):
        return world
    # Keep supporting World and compact legacy fixtures used by callers.
    return FishingEnvironment(
        world.topology, world.elevation_m, world.climate, world.hydrology,
        getattr(world.config, "hydrology", None),
    )


@dataclass(frozen=True)
class AquaticResource:
    id: str
    water_body_type: str
    area_km2: float
    sustainable_catch_kg: float
    environmental_response: Mapping[str, float]
    physical_metrics: Mapping[str, float] = field(default_factory=FrozenDict)

    def __post_init__(self) -> None:
        if self.water_body_type not in {"lake", "coastal", "river", "secondary_river", "floodplain", "estuary"}:
            raise ValueError("unknown aquatic habitat type")
        if any(
            not isfinite(value) or value < 0
            for value in (self.area_km2, self.sustainable_catch_kg)
        ):
            raise ValueError("aquatic quantities must be finite and nonnegative")
        if any(
            not isfinite(value) or not 0 <= value <= 1
            for value in self.environmental_response.values()
        ):
            raise ValueError("environmental responses must be finite and in [0, 1]")
        if any(
            not isfinite(value) or value < 0 for value in self.physical_metrics.values()
        ):
            raise ValueError("physical metrics must be finite and nonnegative")
        object.__setattr__(self, "environmental_response", FrozenDict(self.environmental_response))
        object.__setattr__(self, "physical_metrics", FrozenDict(self.physical_metrics))


@dataclass(frozen=True)
class WorldFishingAccess:
    resources: Mapping[str, AquaticResource]
    assignments_by_cell: Mapping[str, Mapping[str, float]]

    def __post_init__(self) -> None:
        object.__setattr__(self, "resources", FrozenDict(self.resources))
        object.__setattr__(
            self,
            "assignments_by_cell",
            FrozenDict({key: FrozenDict(value) for key, value in self.assignments_by_cell.items()}),
        )


def provisional_sustainable_catch_kg(
    area_km2: float,
    water_body_type: str,
    temperature_response: float,
    nutrient_response: float,
    config: FishingConfig = FishingConfig(),
) -> float:
    """Return extensive catch from physical area and bounded intensive drivers."""
    if water_body_type not in {"lake", "coastal"}:
        raise ValueError("water_body_type must be lake or coastal")
    if not isfinite(area_km2) or area_km2 < 0:
        raise ValueError("area_km2 must be finite and nonnegative")
    if not 0 <= temperature_response <= 1 or not 0 <= nutrient_response <= 1:
        raise ValueError("fishing response factors must be in [0, 1]")
    reference = (
        config.lake_catch_kg_per_km2_year
        if water_body_type == "lake"
        else config.coastal_catch_kg_per_km2_year
    )
    return area_km2 * reference * temperature_response * nutrient_response


def river_reach_area_km2(reach_length_km: float, effective_width_m: float) -> float:
    """Return effective channel surface area for one physical reach."""
    if any(not isfinite(value) or value < 0 for value in (reach_length_km, effective_width_m)):
        raise ValueError("river reach length and width must be finite and nonnegative")
    return reach_length_km * effective_width_m / 1000.0


def provisional_river_sustainable_catch_kg(
    effective_area_km2: float,
    temperature_response: float,
    config: FishingConfig = FishingConfig(),
) -> float:
    """Return sustainable annual catch for an effective river-channel area."""
    if not isfinite(effective_area_km2) or effective_area_km2 < 0:
        raise ValueError("effective_area_km2 must be finite and nonnegative")
    if not isfinite(temperature_response) or not 0 <= temperature_response <= 1:
        raise ValueError("temperature_response must be in [0, 1]")
    return effective_area_km2 * config.river_catch_kg_per_km2_year * temperature_response


# Frozen after rec-4 sweep 2026-09-27 (elasticity < 0.005 on every outcome); see output/sensitivity/summary.md.
_FLOODPLAIN_FLOW_RELIABILITY_BASE = 0.6
_ESTUARY_NUTRIENT_BASE = 0.5
# Access weight of the river-mouth cell relative to each land neighbour of the estuary.
_ESTUARY_MOUTH_ACCESS_WEIGHT = 2.0


def _temperature_response(temperature_c: float, config: FishingConfig) -> float:
    return float(np.clip(
        1.0 - abs(temperature_c - config.temperature_optimum_c) / config.temperature_response_width_c,
        config.temperature_response_floor, 1.0,
    ))


def assign_conserved_catch(
    resources: Mapping[str, AquaticResource],
    access_weights: Mapping[str, Mapping[str, float]],
) -> Mapping[str, Mapping[str, float]]:
    """Divide every source catch by physical access weight without duplication."""
    assigned: dict[str, dict[str, float]] = {}
    for resource_id in sorted(resources):
        weights = dict(access_weights.get(resource_id, {}))
        if any(not isfinite(value) or value < 0 for value in weights.values()):
            raise ValueError("access weights must be finite and nonnegative")
        total_weight = sum(weights.values())
        if total_weight <= 0:
            continue
        catch = resources[resource_id].sustainable_catch_kg
        for access_id, weight in sorted(weights.items()):
            if weight:
                assigned.setdefault(access_id, {})[resource_id] = catch * weight / total_weight
    return FrozenDict({key: FrozenDict(value) for key, value in assigned.items()})


def world_river_resources(
    world: object,
    config: FishingConfig = FishingConfig(),
) -> tuple[Mapping[str, AquaticResource], Mapping[str, Mapping[str, float]]]:
    """Create one resource per unique directed edge in the represented river graph."""
    world = _fishing_environment(world)
    hydrology = world.hydrology
    represented = hydrology.major_channel
    height, width = represented.shape
    resources: dict[str, AquaticResource] = {}
    access: dict[str, Mapping[str, float]] = {}

    for y_value, x_value in np.argwhere(represented):
        x, y = int(x_value), int(y_value)
        downstream_x = int(hydrology.downstream_x[y, x])
        downstream_y = int(hydrology.downstream_y[y, x])
        if not (0 <= downstream_x < width and 0 <= downstream_y < height):
            continue
        downstream_is_water = hydrology.surface_class_code[downstream_y, downstream_x] != SURFACE_LAND
        if not represented[downstream_y, downstream_x] and not downstream_is_water:
            continue

        upstream_center = world.topology.cell_center(x, y)
        downstream_center = world.topology.cell_center(downstream_x, downstream_y)
        reach_length_km = world.topology.distance(upstream_center, downstream_center)
        if reach_length_km <= 0:
            continue

        upstream_discharge = float(hydrology.discharge_m3_s[y, x])
        if represented[downstream_y, downstream_x]:
            mean_discharge = (
                upstream_discharge
                + float(hydrology.discharge_m3_s[downstream_y, downstream_x])
            ) / 2.0
        else:
            mean_discharge = upstream_discharge
        effective_width = float(hydrology.major_channel_width_m[y, x])
        effective_area = river_reach_area_km2(reach_length_km, effective_width)
        mean_temperature = (
            float(world.climate.annual_temperature_c[y, x])
            + float(world.climate.annual_temperature_c[downstream_y, downstream_x])
        ) / 2.0
        temperature_response = _temperature_response(mean_temperature, config)
        sustainable_catch = provisional_river_sustainable_catch_kg(
            effective_area, temperature_response, config
        )
        resource_id = f"river:{x}:{y}:{downstream_x}:{downstream_y}"
        resources[resource_id] = AquaticResource(
            resource_id,
            "river",
            effective_area,
            sustainable_catch,
            {"temperature": temperature_response},
            {
                "reach_length_km": reach_length_km,
                "mean_discharge_m3_s": mean_discharge,
                "effective_width_m": effective_width,
                "effective_area_km2": effective_area,
            },
        )

        endpoint_weights: dict[str, float] = {f"cell:{x}:{y}": 0.5}
        downstream_is_terrestrial = hydrology.surface_class_code[downstream_y, downstream_x] == SURFACE_LAND
        if downstream_is_terrestrial:
            downstream_id = f"cell:{downstream_x}:{downstream_y}"
            endpoint_weights[downstream_id] = endpoint_weights.get(downstream_id, 0.0) + 0.5
        access[resource_id] = FrozenDict(endpoint_weights)

    return FrozenDict(resources), FrozenDict(access)


def world_extended_habitat_resources(
    world: object,
    config: FishingConfig = FishingConfig(),
) -> tuple[Mapping[str, AquaticResource], Mapping[str, Mapping[str, float]]]:
    """Create secondary-channel, floodplain, and estuary stocks exactly once."""
    world = _fishing_environment(world)
    resources: dict[str, AquaticResource] = {}
    access: dict[str, Mapping[str, float]] = {}
    hydrology = world.hydrology

    for reach in hydrology.secondary_river_reaches:
        mean_temperature = (
            float(world.climate.annual_temperature_c[reach.upstream_y, reach.upstream_x])
            + float(world.climate.annual_temperature_c[reach.downstream_y, reach.downstream_x])
        ) / 2.0
        temperature = _temperature_response(mean_temperature, config)
        catch = reach.effective_channel_area_km2 * config.secondary_river_catch_kg_per_km2_year * temperature
        resources[reach.id] = AquaticResource(
            reach.id, "secondary_river", reach.effective_channel_area_km2, catch,
            {"temperature": temperature, "perenniality": reach.perenniality_index},
            {"reach_length_km": reach.length_km, "mean_discharge_m3_s": reach.mean_discharge_m3_s,
             "effective_width_m": reach.effective_width_m,
             "effective_area_km2": reach.effective_channel_area_km2},
        )
        weights: dict[str, float] = {f"cell:{reach.upstream_x}:{reach.upstream_y}": 0.5}
        downstream_land = hydrology.surface_class_code[reach.downstream_y, reach.downstream_x] == SURFACE_LAND
        if downstream_land:
            weights[f"cell:{reach.downstream_x}:{reach.downstream_y}"] = 0.5
        access[reach.id] = FrozenDict(weights)

    for y_value, x_value in np.argwhere(hydrology.floodplain_aquatic_area_equivalent_km2 > 0):
        x, y = int(x_value), int(y_value)
        area_time = float(hydrology.floodplain_aquatic_area_equivalent_km2[y, x])
        temperature = _temperature_response(float(world.climate.annual_temperature_c[y, x]), config)
        perenniality = float(hydrology.perenniality_index[y, x])
        base = _FLOODPLAIN_FLOW_RELIABILITY_BASE
        flow_reliability = base + (1 - base) * perenniality
        catch = area_time * config.floodplain_catch_kg_per_km2_year * temperature * flow_reliability
        resource_id = f"floodplain:{x}:{y}"
        resources[resource_id] = AquaticResource(
            resource_id, "floodplain", area_time, catch,
            {"temperature": temperature, "flow_reliability": flow_reliability},
            {"aquatic_area_equivalent_km2": area_time,
             "geomorphic_fraction": float(hydrology.geomorphic_floodplain_fraction[y, x]),
             "inundation_duration_fraction": float(hydrology.inundation_duration_fraction[y, x])},
        )
        access[resource_id] = FrozenDict({f"cell:{x}:{y}": 1.0})

    water = hydrology.surface_class_code == SURFACE_OCEAN
    for estuary in hydrology.estuaries:
        temperature = _temperature_response(float(world.climate.annual_temperature_c[estuary.ocean_y, estuary.ocean_x]), config)
        base = _ESTUARY_NUTRIENT_BASE
        nutrient = float(np.clip(base + (1 - base) * estuary.sediment_delivery_index, 0.0, 1.0))
        catch = estuary.allocated_area_km2 * config.estuary_catch_kg_per_km2_year * temperature * nutrient
        resources[estuary.id] = AquaticResource(
            estuary.id, "estuary", estuary.allocated_area_km2, catch,
            {"temperature": temperature, "nutrient_delivery": nutrient,
             "freshwater_influence": estuary.freshwater_influence},
            {"effective_area_km2": estuary.effective_area_km2,
             "allocated_area_km2": estuary.allocated_area_km2,
             "mean_discharge_m3_s": estuary.mean_discharge_m3_s},
        )
        weights: dict[str, float] = {
            f"cell:{estuary.mouth_x}:{estuary.mouth_y}": _ESTUARY_MOUTH_ACCESS_WEIGHT
        }
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            neighbor = world.topology.neighbor_cell(estuary.ocean_x, estuary.ocean_y, dx, dy)
            if neighbor is None:
                continue
            nx, ny = neighbor
            if not water[ny, nx]:
                weights[f"cell:{nx}:{ny}"] = weights.get(f"cell:{nx}:{ny}", 0.0) + 1.0
        access[estuary.id] = FrozenDict(weights)
    return FrozenDict(resources), FrozenDict(access)


def world_aquatic_resources(world: object, config: FishingConfig = FishingConfig()):
    """Create conserved lake, coastal, and directed river-reach stocks."""
    world = _fishing_environment(world)
    ocean = world.hydrology.surface_class_code == SURFACE_OCEAN
    water = world.hydrology.surface_class_code != SURFACE_LAND
    height, width = water.shape
    cell_area = world.topology.cell_width_km * world.topology.cell_height_km
    resources: dict[str, AquaticResource] = {}
    access: dict[str, dict[str, float]] = {}

    for y in range(height):
        for x in range(width):
            if not water[y, x]:
                continue
            water_type = "coastal" if ocean[y, x] else "lake"
            neighbors: dict[str, float] = {}
            for dx, dy, edge_km in (
                (-1, 0, world.topology.cell_height_km),
                (1, 0, world.topology.cell_height_km),
                (0, -1, world.topology.cell_width_km),
                (0, 1, world.topology.cell_width_km),
            ):
                neighbor = world.topology.neighbor_cell(x, y, dx, dy)
                if neighbor is None:
                    continue
                nx, ny = neighbor
                if not water[ny, nx]:
                    neighbors[f"cell:{nx}:{ny}"] = neighbors.get(f"cell:{nx}:{ny}", 0.0) + edge_km
            # Only near-shore water is currently accessible.
            if not neighbors:
                continue
            temperature = float(world.climate.annual_temperature_c[y, x])
            temperature_response = _temperature_response(temperature, config)
            if water_type == "lake":
                runoff = float(world.hydrology.local_runoff_mm[y, x])
                base = config.lake_nutrient_base
                nutrient_response = float(np.clip(
                    base + runoff / config.lake_nutrient_runoff_scale_mm, base, 1.0
                ))
                resource_id = f"lake:{int(world.hydrology.lake_id[y, x])}:{x}:{y}"
            else:
                precipitation = float(world.climate.annual_precipitation_mm[y, x])
                base = config.coastal_nutrient_base
                nutrient_response = float(np.clip(
                    base + precipitation / config.coastal_nutrient_precipitation_scale_mm, base, 1.0
                ))
                resource_id = f"coastal:{x}:{y}"
            available_area = cell_area
            if water_type == "coastal":
                available_area -= sum(
                    estuary.allocated_area_km2 for estuary in world.hydrology.estuaries
                    if estuary.ocean_x == x and estuary.ocean_y == y
                )
                available_area = max(0.0, available_area)
            catch = provisional_sustainable_catch_kg(
                available_area,
                water_type,
                temperature_response,
                nutrient_response,
                config,
            )
            resources[resource_id] = AquaticResource(
                resource_id,
                water_type,
                available_area,
                catch,
                {"temperature": temperature_response, "nutrient_supply": nutrient_response},
            )
            access[resource_id] = neighbors
    river_resources, river_access = world_river_resources(world, config)
    resources.update(river_resources)
    access.update(river_access)
    extended_resources, extended_access = world_extended_habitat_resources(world, config)
    resources.update(extended_resources)
    access.update(extended_access)
    return FrozenDict(resources), FrozenDict({key: FrozenDict(value) for key, value in access.items()})


FISHING_CONTRACT = StageContract(
    "evaluator.fishing",
    produces=(),
    reads=(
        "climate.annual_precipitation_mm", "climate.annual_temperature_c",
        "elevation.elevation_m",
        "hydrology.discharge_m3_s", "hydrology.downstream_x", "hydrology.downstream_y",
        "hydrology.estuaries", "hydrology.floodplain_aquatic_area_equivalent_km2",
        "hydrology.geomorphic_floodplain_fraction", "hydrology.major_channel", "hydrology.major_channel_width_m",
        "hydrology.inundation_duration_fraction", "hydrology.lake_id", "hydrology.local_runoff_mm",
        "hydrology.perenniality_index", "hydrology.secondary_river_reaches", "hydrology.surface_class_code",
    ),
    source="backend.fishing.build_world_fishing_access",
)


def build_world_fishing_access(
    world: object, config: FishingConfig = FishingConfig()
) -> WorldFishingAccess:
    """Precompute conserved fishing entitlements for repeated settlement queries."""
    resources, access = world_aquatic_resources(world, config)
    return WorldFishingAccess(resources, assign_conserved_catch(resources, access))


def fishing_entitlement_arrays(
    world: object,
    access: WorldFishingAccess | None = None,
    config: FishingConfig = FishingConfig(),
) -> Mapping[str, np.ndarray]:
    """Return annual catch entitlements by water type for static exports."""
    access = access or build_world_fishing_access(world, config)
    shape = world.elevation_m.shape
    result = {
        kind: np.zeros(shape, dtype=float)
        for kind in ("lake", "coastal", "river", "secondary_river", "floodplain", "estuary")
    }
    for cell_id, assignments in access.assignments_by_cell.items():
        _, x_text, y_text = cell_id.split(":")
        x, y = int(x_text), int(y_text)
        for resource_id, amount in assignments.items():
            result[access.resources[resource_id].water_body_type][y, x] += amount
    return FrozenDict(result)


def fishing_access_count_arrays(
    world: object,
    access: WorldFishingAccess | None = None,
    config: FishingConfig = FishingConfig(),
) -> Mapping[str, np.ndarray]:
    """Return counts of independently conserved sources contributing to each cell."""
    access = access or build_world_fishing_access(world, config)
    shape = world.elevation_m.shape
    result = {
        kind: np.zeros(shape, dtype=np.int32)
        for kind in ("lake", "coastal", "river", "secondary_river", "floodplain", "estuary")
    }
    for cell_id, assignments in access.assignments_by_cell.items():
        _, x_text, y_text = cell_id.split(":")
        x, y = int(x_text), int(y_text)
        for resource_id in assignments:
            result[access.resources[resource_id].water_body_type][y, x] += 1
    return FrozenDict(result)


def fishing_production(entitlement, kind, technology, config):
    """Apply catch efficiency, post-harvest survival, and labour to one entitlement."""
    system_id = f"{kind}_fishing"
    efficiency = technology.aquatic_yield_multiplier_by_system.get(system_id, 1.0)
    labor_multiplier = technology.aquatic_labor_multiplier_by_system.get(system_id, 1.0)
    labor_rate = getattr(config, f"{kind}_labor_hours_per_kg_catch", config.labor_hours_per_kg_catch)
    processing = min(1.0, config.processing_survival * technology.processing_survival_multiplier)
    storage = min(1.0, config.storage_survival * technology.storage_survival_multiplier)
    gross = entitlement * efficiency
    edible_before = gross * config.edible_fraction
    processed = edible_before * processing
    return gross, edible_before, processed, processed * storage, gross * labor_rate * labor_multiplier


def fishing_flows_for_cell(
    world: object,
    x_index: int,
    y_index: int,
    technology: TechnologyPackage,
    *,
    period: TimePeriod = TimePeriod(),
    config: FishingConfig = FishingConfig(),
    access: WorldFishingAccess | None = None,
) -> tuple[tuple[ResourceFlow, ...], Mapping[str, float]]:
    world_access = access or build_world_fishing_access(world, config)
    resources = world_access.resources
    assignments = world_access.assignments_by_cell
    cell_id = f"cell:{x_index}:{y_index}"
    cell_assignments = assignments.get(cell_id, {})
    flows: list[ResourceFlow] = []
    unused: dict[str, float] = {}
    for resource_id, assigned_catch in sorted(cell_assignments.items()):
        resource = resources[resource_id]
        system_id = f"{resource.water_body_type}_fishing"
        yield_multiplier = technology.aquatic_yield_multiplier_by_system.get(system_id, 1.0)
        labor_multiplier = technology.aquatic_labor_multiplier_by_system.get(system_id, 1.0)
        period_entitlement = assigned_catch * period.duration_days / 365.0
        gross, edible_before_processing, after_processing, edible, labor = fishing_production(
            period_entitlement, resource.water_body_type, technology, config,
        )
        processing_survival = min(
            1.0, config.processing_survival * technology.processing_survival_multiplier
        )
        storage_survival = min(
            1.0, config.storage_survival * technology.storage_survival_multiplier
        )
        flows.append(ResourceFlow(
            period.id,
            resource_id,
            system_id,
            AQUATIC_DOMAIN,
            None,
            "food.fish",
            assigned_catch / resource.sustainable_catch_kg if resource.sustainable_catch_kg else 0.0,
            resource.area_km2,
            0.0,
            None,
            gross,
            gross,
            0.0,
            gross - edible_before_processing,
            edible_before_processing - after_processing,
            after_processing - edible,
            edible,
            labor,
            {
                "catch_multiplier": yield_multiplier,
                "processing_survival": processing_survival,
                "storage_survival": storage_survival,
                "labor_multiplier": labor_multiplier,
            },
            resource.environmental_response,
            tuple(
                name for name, value in resource.environmental_response.items()
                if value == min(resource.environmental_response.values())
            ),
        ))
        unused[resource_id] = max(0.0, period_entitlement - gross)
    return tuple(flows), FrozenDict(unused)
