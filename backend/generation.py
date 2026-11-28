from __future__ import annotations

from contextlib import nullcontext
from dataclasses import replace
from time import perf_counter
from typing import TYPE_CHECKING

import numpy as np

from .agriculture import build_food_production_potential
from .ecological_features import build_ecological_features
from .volcanism import build_volcanism
from .climate import build_climate
from .surface_and_soil import build_surface_and_soil
from .hydrology import build_hydrology
from .landscape_foundation import generate_landscape_foundation
from .population_geography import build_population_geography
from .network_development import build_network_development
from .settlement_snapshot import build_settlement_snapshot
from .randomness import derive_seed
from .resource_potential import build_resource_potentials
from .sailing import build_sailing
from .topology import CylindricalTopology
from .vegetation import build_vegetation
from .world import World, WorldConfig

if TYPE_CHECKING:
    from .stage_contracts import ReadTracer


def generate_world(
    seed: int = 12345, config: WorldConfig | None = None, *, read_tracer: ReadTracer | None = None,
) -> World:
    """Generate a world.  With ``read_tracer``, record each stage's layer reads for contract checks."""
    started = perf_counter()
    if config is None:
        config = WorldConfig(seed=seed)
    elif seed != 12345 and seed != config.seed:
        config = replace(config, seed=seed)
    config.validate()
    # Downstream stages receive traced views of upstream layers; the World keeps the real layers.
    view = read_tracer.wrap if read_tracer else (lambda layer: layer)
    stage = read_tracer.stage if read_tracer else (lambda stage_id: nullcontext())
    topology = CylindricalTopology(config.width_km, config.height_km, config.grid_width, config.grid_height)
    sea_level_m = config.landscape_foundation.elevation.sea_level_m
    cell_area_km2 = topology.cell_width_km * topology.cell_height_km
    layer_seeds = {
        "tectonics": derive_seed(config.seed, "tectonics"),
        "elevation": derive_seed(config.seed, "elevation"),
        "climate": derive_seed(config.seed, "climate"),
        "hydrology": derive_seed(config.seed, "hydrology"),
        "geology": derive_seed(config.seed, "geology"),
        "volcanism": derive_seed(config.seed, "volcanism"),
        "geothermal_ecology": derive_seed(config.seed, "geothermal_ecology"),
        "vegetation": derive_seed(config.seed, "vegetation"),
        "resource_potential": derive_seed(config.seed, "resource_potential"),
        "network_development": config.network_development.development_seed,
        "settlement_snapshot": config.settlement_snapshot.snapshot_seed,
    }

    with stage("landscape_foundation"):
        foundation_build = generate_landscape_foundation(
            config.landscape_foundation, topology, layer_seeds["tectonics"], layer_seeds["elevation"],
            layer_seeds["geology"],
        )
    foundation = view(foundation_build.layer)
    elevation = foundation.elevation

    with stage("climate"):
        climate_build = build_climate(
            config.climate, topology, elevation.elevation_m,
            np.random.default_rng(layer_seeds["climate"]), sea_level_m=sea_level_m,
        )
    climate = view(climate_build.layer)

    with stage("hydrology"):
        hydrology_build = build_hydrology(
            config.hydrology, topology, elevation.elevation_m, climate.annual_precipitation_mm,
            climate.seasonal_precipitation_mm, sea_level_m=sea_level_m,
            annual_temperature_c=climate.annual_temperature_c,
            seasonal_temperature_amplitude_c=climate.seasonal_temperature_amplitude_c,
            latitude_deg=climate.latitude_deg,
        )
    hydrology = view(hydrology_build.layer)

    with stage("volcanism"):
        volcanism_build = build_volcanism(
            config.volcanism, topology, foundation.bedrock, elevation, hydrology,
            climate, layer_seeds["volcanism"],
        )

    with stage("surface_and_soil"):
        surface_and_soil_build = build_surface_and_soil(
            config.surface_and_soil, elevation, climate, hydrology, foundation.bedrock,
        )
    surface_and_soil = view(surface_and_soil_build.layer)
    soil = surface_and_soil.soil

    with stage("vegetation"):
        vegetation_build = build_vegetation(
            config.vegetation,
            elevation.elevation_m,
            climate,
            hydrology,
            soil,
            np.random.default_rng(layer_seeds["vegetation"]),
            cell_area_km2=cell_area_km2,
        )
    vegetation = view(vegetation_build.layer)

    with stage("ecological_features"):
        ecology_build = build_ecological_features(
            config.ecological_features, topology, climate, elevation, hydrology, vegetation,
            view(volcanism_build.layer), layer_seeds["geothermal_ecology"],
        )
    ecology = view(ecology_build.layer)

    with stage("agriculture"):
        food_production_potential_build = build_food_production_potential(
            config.agriculture, elevation, climate, hydrology, soil, vegetation,
            topology=topology, world_config=config,
        )
    food_production_potential = view(food_production_potential_build.layer)

    with stage("resource_potential"):
        resource_potential_build = build_resource_potentials(
            config.resource_potential, topology, elevation, climate, hydrology, foundation.bedrock,
            surface_and_soil.surface, soil, vegetation,
            food_production_potential, layer_seeds["resource_potential"],
            foundation_config=config.landscape_foundation, hydrology_config=config.hydrology,
            surface_config=config.surface_and_soil, vegetation_config=config.vegetation,
            agriculture_config=config.agriculture, fishing_config=config.fishing,
            ecology=ecology,
        )
    resource_potential = view(resource_potential_build.layer)

    with stage("sailing"):
        sailing_build = build_sailing(
            config.sailing, topology, hydrology, climate, resource_potential,
        )
    sailing = view(sailing_build.layer)

    with stage("population_geography"):
        population_geography_build = build_population_geography(
            config.population_geography, topology, elevation, climate, hydrology, soil,
            vegetation, food_production_potential, resource_potential, sailing, seed=config.seed,
            production_systems={system.id: system for system in config.agriculture.production_systems},
            fishing=config.fishing,
        )

    with stage("network_development"):
        network_development_build = build_network_development(
            config.network_development, topology, view(population_geography_build.layer), resource_potential,
        )

    with stage("settlement_snapshot"):
        settlement_snapshot_build = build_settlement_snapshot(
            config.settlement_snapshot, topology, view(population_geography_build.layer),
            view(network_development_build.layer),
        )

    timings = {}
    for result in (
        foundation_build, climate_build, hydrology_build, volcanism_build, surface_and_soil_build,
        vegetation_build, ecology_build, food_production_potential_build, resource_potential_build,
        sailing_build, population_geography_build, network_development_build, settlement_snapshot_build,
    ):
        timings.update(result.timings)
    timings["geology_and_soil_generation_seconds"] = (
        timings["bedrock_generation_seconds"] + timings["surface_and_soil_generation_seconds"]
    )
    timings["total_generation_seconds"] = perf_counter() - started
    return World(
        config, foundation_build.layer, climate_build.layer, hydrology_build.layer,
        surface_and_soil_build.layer, vegetation_build.layer, food_production_potential_build.layer,
        resource_potential_build.layer, sailing_build.layer, population_geography_build.layer,
        network_development_build.layer, settlement_snapshot_build.layer, layer_seeds,
        timings=timings,
        ecological_features=ecology_build.layer,
        volcanism=volcanism_build.layer,
    )
