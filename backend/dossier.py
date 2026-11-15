"""Compact presentation export, derived from the same world as the inspector."""

from __future__ import annotations


DOSSIER_RESOURCES = ("giant_pulp", "shed_keratin", "carcass_salvage")
GEOTHERMAL_RESOURCES = ("abandoned_tower_aggregate", "shed_lithothermes_plates", "spent_cocoon_fibre")
FIELD_GUIDE_RESOURCES = DOSSIER_RESOURCES + GEOTHERMAL_RESOURCES


def dossier_from_export(data: dict) -> dict:
    columns = data["cell_columns"]
    geography = data["geographic_features"]
    names = data["overworld_names"]["names"]
    features = []
    for feature in data["ecological_features"]["features"]:
        index = feature["y_index"] * data["grid_width"] + feature["x_index"]
        place = None
        for kind in ("region", "sea", "landmass"):
            feature_index = columns[f"{kind}_feature_index"][index]
            ids = geography[f"{kind}_ids"]
            if 0 <= feature_index < len(ids):
                place = names.get(ids[feature_index], {}).get("familiar")
                if place:
                    break
        resources = {key: columns[f"resource_potential_{key}"][index] for key in FIELD_GUIDE_RESOURCES}
        features.append({**feature, "place_name": place, "resources": resources})
    return {
        "schema_version": "1.0.0",
        **{key: data[key] for key in ("seed", "generator_version", "width_km", "height_km",
                                      "grid_width", "grid_height", "sea_level_m")},
        "interpretation": data["ecological_features"]["interpretation"],
        "features": features,
        "resource_definitions": {key: data["resource_potential"]["definitions"][key] for key in FIELD_GUIDE_RESOURCES},
        "cell_columns": {key: columns[key] for key in (
            "elevation_m", "surface_class_code", "tree_cover_fraction",
            "ecology_giganticus_presence", "ecology_aeroraptor_presence", "ecology_stranding_likelihood",
            "ecology_lithothermes_presence", "ecology_glyptoryctes_presence",
            *(f"resource_potential_{key}" for key in FIELD_GUIDE_RESOURCES),
        )},
    }
