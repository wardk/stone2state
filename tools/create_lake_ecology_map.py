"""Place catalogue flora and fauna on the expanded 1 km lake-outlet map.

Run from the repository root with a current regional parent export:
python -m tools.create_lake_ecology_map --parent output/regional_parent.json \
    --catalogue "creative_input/batch 1 biogeografische database.txt"
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.cm import ScalarMappable
from matplotlib.colors import Normalize
from scipy.ndimage import distance_transform_edt
import numpy as np

from backend.parent_export import parent_from_export
from backend.surface_and_soil import PARENT_MATERIAL_NAMES
from backend.tile_soil import _interpolate_parent
from backend.tile_views import TileSource
from backend.vegetation import BIOME_NAMES
from tools.create_regional_maps import FIGURE_BG, draw_locator, raster, stitch


CENTRE = (373, 331)
PARENTS_ACROSS = 9
SPECIES = (
    ("FL_010", "Black alder", "flora", "Wet streamside woodland", 42),
    ("FL_035", "Common reed", "flora", "Alluvial lake and river margin", 85),
    ("FL_040", "Bilberry", "flora", "Acidic woodland understory", 165),
    ("FA_003", "Eurasian beaver", "fauna", "Wooded freshwater channel", 117),
    ("FA_006", "Mallard", "fauna", "Lake water near shore", 63),
    ("FA_014", "Red deer", "fauna", "Drier woodland", 193),
)
FLORA = "#f2d684"
FAUNA = "#e99c83"


def read_catalogue(path: Path) -> dict[str, dict]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {row["Species_ID"]: row for row in csv.DictReader(handle, delimiter=";")}


def local_fields(source: TileSource, mosaic: dict) -> dict:
    km = mosaic["km"]
    size = source.tiles.tile_size
    x0, y0 = mosaic["origin_parent"]
    fields = {name: np.full((km, km), np.nan) for name in
              ("temperature", "rain", "nutrient", "ph", "tree")}
    material = np.full((km, km), -1, dtype=np.int16)
    climate = source.parent.vegetation_refinement
    lapse = source.parent.config["climate"]["lapse_rate_c_per_km"]
    for row in range(PARENTS_ACROSS):
        for col in range(PARENTS_ACROSS):
            px, py = x0 + col, y0 + row
            area = np.s_[row*size:(row+1)*size, col*size:(col+1)*size]
            temperature = _interpolate_parent(climate.annual_temperature_c, px, py, size)
            fields["rain"][area] = _interpolate_parent(climate.annual_precipitation_mm, px, py, size)
            record = source.record(px, py)
            if record["tile"] is not None:
                parent_ground = _interpolate_parent(source.parent.elevation.elevation_m, px, py, size)
                temperature = temperature - lapse * (record["tile"].surface_m-parent_ground)/1000
                soil, vegetation = record["soil"], record["vegetation"]
                fields["nutrient"][area] = soil.mineral_nutrient_supply
                fields["ph"][area] = soil.ph
                fields["tree"][area] = vegetation.tree_cover_fraction
                material[area] = soil.parent_material_code
            fields["temperature"][area] = temperature
    fields["material"] = material
    gy, gx = np.gradient(mosaic["ground"])
    fields["slope"] = np.hypot(gx, gy)
    fields["stream_distance"] = distance_transform_edt(~mosaic["stream"])
    fields["lake_distance"] = distance_transform_edt(mosaic["water"] != 2)
    fields["land_distance"] = distance_transform_edt(mosaic["water"] != 0)
    return fields


def candidates(species_id: str, entry: dict, mosaic: dict, fields: dict):
    water, wet = mosaic["water"], mosaic["waterlogging"]
    ground = mosaic["ground"]
    lake = species_id == "FA_006"
    mask = (water == 2) if lake else (water == 0)
    for prefix, values in (("T_avg", fields["temperature"]),
                           ("P_ann", fields["rain"]), ("Elev", ground)):
        mask &= values >= float(entry[f"{prefix}_Min"])
        mask &= values <= float(entry[f"{prefix}_Max"])
    if not lake:
        mask &= fields["nutrient"] >= float(entry["Soil_Fert_Min"])
        mask &= fields["nutrient"] <= float(entry["Soil_Fert_Max"])
        mask &= fields["slope"] >= float(entry["Slope_Min"])
        mask &= fields["slope"] <= float(entry["Slope_Max"])
    woodland = np.isin(mosaic["biome"],
                       [BIOME_NAMES.index("temperate_woodland"),
                        BIOME_NAMES.index("temperate_forest")])
    alluvial = np.isin(fields["material"],
                      [PARENT_MATERIAL_NAMES.index("alluvium"),
                       PARENT_MATERIAL_NAMES.index("floodplain")])
    near_freshwater = np.minimum(fields["stream_distance"], fields["lake_distance"])
    if species_id == "FL_010":
        mask &= (wet >= .5) & (fields["tree"] >= .2) & (near_freshwater <= 3)
        quality = wet + fields["tree"]*.4 - near_freshwater/15
    elif species_id == "FL_035":
        mask &= (wet >= .65) & alluvial & (near_freshwater <= 3)
        mask &= ~mosaic["stream"]
        quality = wet + .2*alluvial - fields["slope"]/20
    elif species_id == "FL_040":
        mask &= woodland & (fields["ph"] <= 5.8) & (fields["tree"] >= .4)
        mask &= (wet >= .12) & (wet <= .4)
        quality = fields["tree"] + (6-fields["ph"])/5
    elif species_id == "FA_003":
        mask &= woodland & (fields["tree"] >= .25) & (near_freshwater <= 2)
        mask &= wet >= .3
        quality = wet + fields["tree"] - near_freshwater/10
    elif species_id == "FA_006":
        mask &= (fields["land_distance"] >= 1) & (fields["land_distance"] <= 5)
        quality = 1 - abs(fields["land_distance"] - 2)/8
    elif species_id == "FA_014":
        mask &= woodland & (fields["tree"] >= .4) & (wet < .35)
        mask &= near_freshwater >= 3
        quality = fields["tree"] + (.35-wet)
    else:
        raise KeyError(species_id)
    mask[:8] = False
    mask[-8:] = False
    mask[:, :8] = False
    mask[:, -8:] = False
    return mask, quality


def place_species(catalogue: dict, mosaic: dict, fields: dict) -> list[dict]:
    placed = []
    rows, columns = np.indices(mosaic["water"].shape)
    for index, (species_id, label, kind, habitat, target_y) in enumerate(SPECIES, 1):
        entry = catalogue[species_id]
        mask, quality = candidates(species_id, entry, mosaic, fields)
        candidate_count = int(mask.sum())
        if candidate_count == 0:
            raise ValueError(f"No local habitat candidate for {species_id}")
        rank = quality - np.abs(rows-target_y)/65
        for previous in placed:
            distance = np.hypot(columns-previous["x_km"], rows-previous["y_km"])
            mask &= distance >= 17
        if not mask.any():
            raise ValueError(f"No spaced habitat candidate for {species_id}")
        flat = int(np.argmax(np.where(mask, rank, -np.inf)))
        y, x = np.unravel_index(flat, mask.shape)
        placed.append({
            "number": index, "species_id": species_id, "catalogue_name": entry["Name_Common"],
            "map_label": label, "group": kind, "habitat": habitat,
            "x_km": int(x), "y_km": int(y), "candidate_cells": candidate_count,
            "temperature_c": round(float(fields["temperature"][y, x]), 1),
            "annual_rain_mm": round(float(fields["rain"][y, x])),
            "elevation_m": round(float(mosaic["ground"][y, x]), 1),
            "water_kind": "lake" if mosaic["water"][y, x] == 2 else "dry_land",
            "waterlogging": (round(float(mosaic["waterlogging"][y, x]), 2)
                             if mosaic["water"][y, x] == 0 else None),
            "soil_nutrients": (round(float(fields["nutrient"][y, x]), 2)
                               if mosaic["water"][y, x] == 0 else None),
        })
    return placed


def render(parent, mosaic: dict, placed: list[dict], path: Path) -> None:
    rgb, (cmap, normalizer), _ = raster(mosaic, "terrain")
    km = mosaic["km"]
    fig = plt.figure(figsize=(14, 9), dpi=200, facecolor=FIGURE_BG)
    ax = fig.add_axes([.045, .08, .605, .84], facecolor=FIGURE_BG)
    ax.imshow(rgb, origin="upper", interpolation="nearest", extent=(0, km, km, 0))
    ax.set_xlim(0, km)
    ax.set_ylim(km, 0)
    ax.set_aspect("equal")
    for line in range(25, km, 25):
        ax.axvline(line, color="white", alpha=.23, lw=.5)
        ax.axhline(line, color="white", alpha=.23, lw=.5)
    ax.set_xticks(np.arange(0, km+1, 50))
    ax.set_yticks(np.arange(0, km+1, 50))
    ax.tick_params(colors="#40524b", labelsize=9, length=0, pad=5)
    ax.set_xlabel("kilometres east within map", color="#40524b", fontsize=10, labelpad=6)
    ax.set_ylabel("kilometres south within map", color="#40524b", fontsize=10, labelpad=6)
    for spine in ax.spines.values():
        spine.set_color("#69776d")
    ax.text(km-6, 8, "N ↑", ha="right", fontsize=13, weight="bold", color="#fff8df",
            bbox={"facecolor": "#243e43", "alpha": .85, "pad": 5, "edgecolor": "none"})
    ax.plot([7, 57], [km-8, km-8], color="#203238", lw=7, solid_capstyle="butt")
    ax.plot([7, 57], [km-8, km-8], color="#fff5da", lw=4, solid_capstyle="butt")
    ax.text(7, km-11, "50 km", fontsize=10, weight="bold", color="#fff5da",
            bbox={"facecolor": "#243e43", "alpha": .85, "pad": 3, "edgecolor": "none"})
    for item in placed:
        color = FLORA if item["group"] == "flora" else FAUNA
        x, y = item["x_km"]+.5, item["y_km"]+.5
        ax.scatter(x, y, s=330, c=color, edgecolors="#193b37", linewidths=1.4, zorder=5)
        ax.text(x, y+.2, str(item["number"]), ha="center", va="center",
                fontsize=8.5, weight="bold", color="#173734", zorder=6)

    fig.text(.69, .885, "Life at the lake outlet", fontsize=18, weight="bold", color="#263b38")
    fig.text(.69, .839, "Six possible habitats from the creative catalogue", fontsize=10.5, color="#67776d")
    fig.text(.69, .792, "Placed using local water, climate, soil and vegetation.\nMarkers suggest 1 km habitat, not confirmed populations.",
             fontsize=9.2, color="#35473e", va="top")
    locator = fig.add_axes([.72, .668, .228, .085], facecolor=FIGURE_BG)
    draw_locator(locator, parent, CENTRE, mosaic["origin_parent"], PARENTS_ACROSS)
    fig.text(.72, .649, "Location in the 25 km overworld", fontsize=8, color="#607167")
    fig.text(.70, .619, "Catalogue species", fontsize=11, weight="bold", color="#304638")
    fig.text(.70, .600, "●  flora", fontsize=8, color="#a68537")
    fig.text(.81, .600, "●  fauna", fontsize=8, color="#bc6c55")
    for row, item in enumerate(placed):
        y = .565 - row*.062
        color = FLORA if item["group"] == "flora" else FAUNA
        fig.text(.704, y, str(item["number"]), fontsize=10, weight="bold", ha="center",
                 color="#193b37", bbox={"boxstyle": "circle,pad=.28", "facecolor": color,
                                         "edgecolor": "#193b37", "linewidth": .7})
        fig.text(.735, y+.004, item["map_label"], fontsize=10.3, weight="bold", color="#263b38")
        fig.text(.735, y-.020, item["habitat"], fontsize=8.3, color="#657168")
    bar_ax = fig.add_axes([.72, .145, .23, .019])
    bar = fig.colorbar(ScalarMappable(cmap=cmap, norm=normalizer), cax=bar_ax,
                       orientation="horizontal")
    bar.ax.tick_params(labelsize=8, length=2, colors="#34453e")
    bar.set_label("Dry ground elevation · m", fontsize=8.5, color="#34453e", labelpad=5)
    fig.text(.70, .082, "Dark blue ocean · blue lake · cyan streams", fontsize=8.2, color="#506258")
    fig.text(.70, .056, "225 × 225 km · 1 km cells · seed 280880", fontsize=8.2, color="#506258")
    fig.savefig(path, dpi=200, facecolor=FIGURE_BG)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, default=Path("output/regional_parent.json"))
    parser.add_argument("--catalogue", type=Path,
                        default=Path("creative_input/batch 1 biogeografische database.txt"))
    parser.add_argument("--output", type=Path, default=Path("output/shoreline_review"))
    args = parser.parse_args()
    parent = parent_from_export(json.loads(args.parent.read_text(encoding="utf-8")))
    source = TileSource(parent, cache_size=128)
    mosaic = stitch(source, CENTRE, PARENTS_ACROSS)
    catalogue = read_catalogue(args.catalogue)
    fields = local_fields(source, mosaic)
    placed = place_species(catalogue, mosaic, fields)
    args.output.mkdir(parents=True, exist_ok=True)
    image = args.output / "lake_outlet_flora_fauna.png"
    render(parent, mosaic, placed, image)
    manifest = {"image": image.name, "source_catalogue": str(args.catalogue),
                "world_seed": source.tiles.seed,
                "interpretation": "illustrative potential habitat, not confirmed species presence",
                "placements": placed}
    (args.output / "lake_outlet_flora_fauna.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
