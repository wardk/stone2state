"""Small 25 km raster and water metadata for the three-scale inspector."""
from __future__ import annotations

import numpy as np

from .surface_classes import SURFACE_OCEAN


def build_refinement_overview(world) -> dict:
    topology = world.topology
    elevation = np.asarray(world.elevation.elevation_m)
    hydrology = getattr(world, "hydrology", None)
    surface = getattr(hydrology, "surface_class_code", None)
    if surface is None:
        config = world.config
        sea = (config["landscape_foundation"]["elevation"]["sea_level_m"]
               if isinstance(config, dict) else config.landscape_foundation.elevation.sea_level_m)
        surface = np.where(elevation < sea, SURFACE_OCEAN, 0)
    else:
        surface = np.asarray(surface)
    config = world.config
    sea = (config["landscape_foundation"]["elevation"]["sea_level_m"]
           if isinstance(config, dict) else config.landscape_foundation.elevation.sea_level_m)
    return {
        "kind": "refinement_overview", "grid_width": topology.grid_width,
        "grid_height": topology.grid_height, "parent_cell_km": topology.cell_width_km,
        "world_width_km": topology.width_km, "world_height_km": topology.height_km,
        "sea_level_m": float(sea),
        "elevation_m": elevation.ravel().tolist(),
        "surface_class_code": surface.ravel().astype(int).tolist(),
        "lake_id": (np.asarray(hydrology.lake_id).ravel().astype(int).tolist()
                    if hydrology is not None else None),
        "river_nodes": [{"x": int(node["x_index"] if isinstance(node, dict) else node.x_index),
                         "y": int(node["y_index"] if isinstance(node, dict) else node.y_index)}
                        for node in getattr(hydrology, "river_nodes", [])],
    }
