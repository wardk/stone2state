"""Known differences between the model atlas and the stage contracts.

Each entry is ``(kind, stage_id, field_ref)``.  ``tests.test_model_atlas`` fails
when a new gap appears and when a listed gap has been closed but not removed,
so new gaps cannot enter unnoticed. Recorded 2026-09-26 from the causal-model review.
"""

KNOWN_ATLAS_GAPS = frozenset({
    # On-demand evaluators with no atlas subsystem.  Their reads are still checked
    # by their stage contracts; only the causal description is missing.
    ("evaluator_not_in_atlas", "evaluator.cell_food_environment", None),
    ("evaluator_not_in_atlas", "evaluator.fishing", None),
    # The stage reads a field that has an atlas node, but no relation from that node
    # into the stage is declared.  Close by adding the relation to model_atlas.RELATIONS.
    ("undeclared_input", "vegetation", "elevation.elevation_m"),
    ("undeclared_input", "vegetation", "hydrology.geomorphic_floodplain_fraction"),
    ("undeclared_input", "vegetation", "hydrology.perenniality_index"),
    ("undeclared_input", "vegetation", "hydrology.secondary_channel_area_km2"),
    # Seasonal amplitude now has an atlas node because hydrology consumes it;
    # these older stage reads still lack their own causal relations.
    ("undeclared_input", "vegetation", "climate.seasonal_temperature_amplitude_c"),
    ("undeclared_input", "surface_and_soil", "climate.seasonal_temperature_amplitude_c"),
    ("undeclared_input", "resource_potential", "bedrock.tectonic_zone_index"),
    # Elevation now only sets connection relief, which has no atlas node.  The
    # land-mask relation that used to cover this read moved to hydrology.surface_class.
    ("undeclared_input", "population_geography", "elevation.elevation_m"),
    ("undeclared_input", "population_geography", "climate.annual_precipitation_mm"),
    ("undeclared_input", "population_geography", "food.land_capability_fractions"),
    ("undeclared_input", "population_geography", "hydrology.high_flow_ratio"),
    ("undeclared_input", "population_geography", "hydrology.seasonally_inundated_fraction"),
    ("undeclared_input", "population_geography", "hydrology.watershed_id"),
    ("undeclared_input", "population_geography", "soil.erosion_risk"),
    ("undeclared_input", "population_geography", "vegetation.growing_season_fraction"),
    ("undeclared_input", "population_geography", "vegetation.tree_cover_fraction"),
    # The stage reads a field that no atlas node describes.  Close by adding a node
    # (or a NODE_FIELD_REFS entry) and a relation.
    ("unmodelled_input", "surface_and_soil", "bedrock.base_cation_supply"),
    ("unmodelled_input", "surface_and_soil", "bedrock.carbonate_fraction"),
    ("unmodelled_input", "surface_and_soil", "bedrock.chemical_weatherability"),
    ("unmodelled_input", "surface_and_soil", "bedrock.clay_yield"),
    ("unmodelled_input", "surface_and_soil", "bedrock.hardness"),
    ("unmodelled_input", "surface_and_soil", "hydrology.downstream_y"),
    # Shore geometry reads the complete routed link and filled water level.
    # The atlas describes these through hydrology.routing rather than separate
    # coordinate and filled-surface nodes.
    ("unmodelled_input", "agriculture", "hydrology.downstream_y"),
    ("unmodelled_input", "agriculture", "hydrology.filled_elevation_m"),
    ("unmodelled_input", "resource_potential", "bedrock.carbonate_fraction"),
    ("unmodelled_input", "resource_potential", "bedrock.chemical_weatherability"),
    ("unmodelled_input", "resource_potential", "bedrock.clay_yield"),
    ("unmodelled_input", "resource_potential", "bedrock.hardness"),
    ("unmodelled_input", "resource_potential", "bedrock.provinces"),
    ("unmodelled_input", "resource_potential", "bedrock.silica_fraction"),
    ("unmodelled_input", "resource_potential", "hydrology.downstream_y"),
    ("unmodelled_input", "resource_potential", "hydrology.estuaries"),
    ("unmodelled_input", "resource_potential", "hydrology.inundation_duration_fraction"),
    ("unmodelled_input", "resource_potential", "hydrology.low_flow_ratio"),
    ("unmodelled_input", "resource_potential", "hydrology.secondary_river_reaches"),
    ("unmodelled_input", "resource_potential", "soil.clay_fraction"),
    ("unmodelled_input", "resource_potential", "vegetation.grass_cover_fraction"),
    ("unmodelled_input", "resource_potential", "vegetation.shrub_cover_fraction"),
    ("unmodelled_input", "population_geography", "hydrology.estuary_id"),
    ("unmodelled_input", "population_geography", "hydrology.low_flow_ratio"),
    ("unmodelled_input", "population_geography", "vegetation.shrub_cover_fraction"),
})
