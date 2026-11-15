"""Small, read-only export for the Fieldbook map and place browser."""

from __future__ import annotations


MAP_COLUMNS = (
    "elevation_m", "surface_class_code", "annual_temperature_c",
    "annual_precipitation_mm", "discharge_m3_s", "biome_code",
    "population_support_conservative_people", "population_support_freshwater_access",
    "geomorphic_floodplain_fraction", "soil_class_code", "plate_id",
    "region_feature_index", "mountain_feature_index", "landmass_feature_index",
    "sea_feature_index", "ocean_feature_index",
    "ecology_giganticus_presence", "ecology_aeroraptor_presence",
    "ecology_lithothermes_eligible", "ecology_lithothermes_range",
    "ecology_lithothermes_presence", "ecology_glyptoryctes_presence",
    "ecology_lithothermes_predation_exposure",
    "ecology_stranding_likelihood", "resource_potential_giant_pulp",
    "volcanic_potential", "hydrothermal_potential", "hydrothermal_heat", "hydrothermal_recharge",
    "hydrothermal_circulation",
    "resource_potential_shed_keratin", "resource_potential_carcass_salvage",
    "resource_potential_abandoned_tower_aggregate", "resource_potential_shed_lithothermes_plates",
    "resource_potential_spent_cocoon_fibre",
)


def fieldbook_from_export(data: dict) -> dict:
    """Keep map evidence and identities, never duplicate modelled values as lore."""
    columns = data["cell_columns"]
    atlas = data["model_atlas"]
    return {
        "schema_version": "1.0.0",
        **{key: data[key] for key in (
            "seed", "generator_version", "width_km", "height_km",
            "grid_width", "grid_height", "cell_width_km", "cell_height_km",
            "sea_level_m", "summary",
        )},
        "cell_columns": {key: columns[key] for key in MAP_COLUMNS if key in columns},
        "biome_names": data["biome_names"],
        "soil_class_names": data["soil_class_names"],
        "geographic_features": data["geographic_features"],
        "overworld_names": {"names": data["overworld_names"]["names"]},
        "ecological_features": data.get("ecological_features", {"features": []}),
        "volcanism": data.get("volcanism", {"volcanic_systems": [], "hydrothermal_complexes": []}),
        "river_segments": [{key: segment[key] for key in (
            "id", "cells", "mean_discharge_m3_s", "max_discharge_m3_s",
        )} for segment in data["river_segments"]],
        "settlements": [{key: settlement[key] for key in (
            "id", "candidate_id", "x_km", "y_km",
            "population_reference_people", "tier", "size_class",
        )} for settlement in data["settlement_snapshot"]["settlements"]],
        "resource_definitions": {key: data["resource_potential"]["definitions"][key]
                                 for key in ("giant_pulp", "shed_keratin", "carcass_salvage",
                                             "abandoned_tower_aggregate", "shed_lithothermes_plates", "spent_cocoon_fibre")
                                 if key in data["resource_potential"]["definitions"]},
        "model_atlas": {
            "nodes": [{key: node.get(key) for key in (
                "id", "subsystem", "label", "output_field", "approximation",
                "real_world_analogue", "limitations", "source",
            )} for node in atlas["nodes"]],
            "relations": atlas["relations"],
        },
    }
