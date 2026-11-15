"""Render shareable maps by stitching requested 1 km refinement tiles.

Run: python -m tools.create_regional_maps
For the wider lake-outlet view, add --expanded-lake-outlet.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.cm import ScalarMappable
from matplotlib.patches import Rectangle
import numpy as np

from backend.parent_export import parent_from_export
from backend.tile_views import GENERATED, WATER, TileSource
from backend.vegetation import BIOME_NAMES


REGIONS = (
    ("river_mouth", "The great river mouth", (166, 128), "terrain",
     "A large river and its tributaries cross low coastal country to reach the sea."),
    ("volcanic_range", "The volcanic coast", (503, 128), "vegetation",
     "Potential natural vegetation changes across local relief and mineral soils."),
    ("salt_country", "The salt country", (395, 149), "salinity",
     "Dry ground concentrates the parent salinity index into distinct local patches."),
    ("rain_wet_coast", "The rain-wet coast", (382, 211), "waterlogging",
     "Seasonal rain, streams, slope, and drainage position create wet and dry patches."),
)
BIOME_COLORS = {
    "open_water": "#245c77", "polar_desert": "#c7c9c1", "tundra": "#a5ae9d",
    "alpine_tundra": "#b4b5a6", "cold_desert": "#b5b3a0",
    "temperate_desert": "#c6ae81", "hot_desert": "#d9b97d",
    "cold_steppe": "#a2ab81", "temperate_grassland": "#a6b978",
    "tropical_savanna": "#bdad66", "boreal_forest": "#547f65",
    "temperate_woodland": "#6f9d67", "temperate_forest": "#3f8257",
    "tropical_dry_forest": "#56834b", "tropical_rainforest": "#267346",
    "wetland": "#5f9a8a",
}
SALT_CMAP = LinearSegmentedColormap.from_list(
    "salt", ["#3d715a", "#879c65", "#c6ae79", "#e4d9aa", "#f5f0d9"])
TERRAIN_CMAP = LinearSegmentedColormap.from_list(
    "land_elevation", ["#173e30", "#326b43", "#70a05b", "#a7b675",
                       "#cfbc85", "#e9d9b2", "#f6f1e2"])
WET_CMAP = LinearSegmentedColormap.from_list(
    "wet", ["#c9b77b", "#89a779", "#4a9a9b", "#286f9e", "#174a78"])
OCEAN = np.array([35, 91, 118], dtype=np.uint8)
LAKE = np.array([55, 124, 153], dtype=np.uint8)
STREAM = np.array([68, 177, 219], dtype=np.uint8)
FIGURE_BG = "#f4f0e6"


def stitch(source: TileSource, centre: tuple[int, int], parents_across: int = 5) -> dict:
    size = source.tiles.tile_size
    width = parents_across * size
    x0, y0 = centre[0] - parents_across // 2, centre[1] - parents_across // 2
    arrays = {
        "ground": np.full((width, width), np.nan),
        "water": np.zeros((width, width), dtype=np.uint8),
        "stream": np.zeros((width, width), dtype=bool),
        "discharge": np.zeros((width, width)),
        "biome": np.zeros((width, width), dtype=np.int16),
        "salinity": np.full((width, width), np.nan),
        "waterlogging": np.full((width, width), np.nan),
    }
    for row in range(parents_across):
        for col in range(parents_across):
            record = source.record(x0 + col, y0 + row)
            area = np.s_[row * size:(row + 1) * size, col * size:(col + 1) * size]
            if record["status"] == WATER:
                arrays["water"][area] = 1 if record["kind"] == "ocean" else 2
                arrays["ground"][area] = record["level_m"]
                continue
            if record["status"] != GENERATED or record["failures"]:
                raise ValueError(f"Unresolved tile {record['parent']}: {record['status']}")
            tile, soil, vegetation = record["tile"], record["soil"], record["vegetation"]
            arrays["ground"][area] = tile.surface_m
            arrays["water"][area] = tile.water_kind_code
            arrays["stream"][area] = tile.is_stream & ~tile.is_water
            arrays["discharge"][area] = tile.discharge_m3_s
            arrays["biome"][area] = vegetation.biome_code
            arrays["salinity"][area] = soil.salinity
            arrays["waterlogging"][area] = soil.waterlogging_fraction
    arrays["origin_parent"] = (x0, y0)
    arrays["km"] = width
    return arrays


def raster(mosaic: dict, theme: str) -> tuple[np.ndarray, object, tuple[float, float] | None]:
    water = mosaic["water"]
    dry = water == 0
    ground = mosaic["ground"]
    if theme == "terrain":
        low, high = np.percentile(ground[dry], [2, 98])
        if high <= low:
            high = low + 1
        normalizer = Normalize(low, high)
        colors = TERRAIN_CMAP(normalizer(ground))[..., :3]
        metric = (float(low), float(high))
        cmap = TERRAIN_CMAP
    elif theme == "vegetation":
        colors = np.zeros((*water.shape, 3), dtype=float)
        for code, name in enumerate(BIOME_NAMES):
            colors[mosaic["biome"] == code] = np.array(
                matplotlib.colors.to_rgb(BIOME_COLORS[name]))
        normalizer = cmap = metric = None
    else:
        cmap = SALT_CMAP if theme == "salinity" else WET_CMAP
        normalizer = Normalize(0, 0.6 if theme == "salinity" else 1)
        colors = cmap(normalizer(np.nan_to_num(mosaic[theme])))[..., :3]
        metric = (0.0, normalizer.vmax)
    gy, gx = np.gradient(ground)
    relief = np.hypot(gx, gy)
    shade = np.clip(1.0 - 0.25 * np.tanh((gx + gy) / 35.0)
                    - 0.10 * np.tanh(relief / 60.0), 0.68, 1.12)
    colors[dry] = np.clip(colors[dry] * shade[dry, None], 0, 1)
    rgb = np.asarray(np.round(colors * 255), dtype=np.uint8)
    rgb[water == 1] = OCEAN
    rgb[water == 2] = LAKE
    rgb[mosaic["stream"] & dry] = STREAM
    return rgb, (cmap, normalizer), metric


def draw_locator(ax, parent, centre: tuple[int, int], origin: tuple[int, int],
                 parents_across: int) -> None:
    surface = parent.hydrology.surface_class_code
    backdrop = np.zeros((*surface.shape, 3), dtype=np.uint8)
    backdrop[surface == 0] = [48, 90, 105]
    backdrop[surface == 1] = [79, 126, 138]
    backdrop[surface == 2] = [170, 165, 132]
    ax.imshow(backdrop, interpolation="nearest", origin="upper")
    ax.add_patch(Rectangle((origin[0] - .5, origin[1] - .5), parents_across, parents_across,
                           fill=False, edgecolor="#ffdc80", linewidth=2.5))
    ax.scatter(*centre, s=45, color="#fff2ad", edgecolors="#403b2d", linewidths=.8)
    ax.set_xlim(0, surface.shape[1])
    ax.set_ylim(surface.shape[0], 0)
    ax.axis("off")


def draw_legend(fig, ax, mosaic: dict, theme: str, cmap_norm) -> None:
    if theme == "vegetation":
        codes, counts = np.unique(mosaic["biome"][mosaic["water"] == 0], return_counts=True)
        ranked = sorted(zip(codes, counts), key=lambda item: item[1], reverse=True)[:6]
        for row, (code, count) in enumerate(ranked):
            name = BIOME_NAMES[int(code)].replace("_", " ").title()
            ax.add_patch(Rectangle((.03, .84 - row * .11), .075, .075,
                                   transform=ax.transAxes, facecolor=BIOME_COLORS[BIOME_NAMES[int(code)]],
                                   edgecolor="#777", linewidth=.5))
            ax.text(.13, .875 - row * .11, name, transform=ax.transAxes,
                    fontsize=10, va="center", color="#26352f")
        ax.text(.03, .08, "Colours show potential natural vegetation.",
                transform=ax.transAxes, fontsize=9, color="#556159")
    else:
        cmap, normalizer = cmap_norm
        bar_ax = fig.add_axes([.722, .34, .235, .024])
        bar = fig.colorbar(ScalarMappable(norm=normalizer, cmap=cmap),
                           cax=bar_ax, orientation="horizontal")
        bar.ax.tick_params(labelsize=9, length=2, colors="#34453e")
        label = {"terrain": "Dry ground elevation · m",
                 "salinity": "Soil salinity · index",
                 "waterlogging": "Waterlogging · fraction"}[theme]
        bar.set_label(label, fontsize=10, color="#34453e", labelpad=6)
    ax.axis("off")


def render_map(parent, source: TileSource, spec, output: Path,
               parents_across: int = 5) -> dict:
    slug, title, centre, theme, description = spec
    mosaic = stitch(source, centre, parents_across)
    rgb, cmap_norm, metric = raster(mosaic, theme)
    km = mosaic["km"]
    fig = plt.figure(figsize=(12, 8), dpi=200, facecolor=FIGURE_BG)
    ax = fig.add_axes([.045, .085, .61, .83], facecolor=FIGURE_BG)
    ax.imshow(rgb, interpolation="nearest", origin="upper", extent=(0, km, km, 0))
    ax.set_xlim(0, km)
    ax.set_ylim(km, 0)
    ax.set_aspect("equal")
    for line in range(25, km, 25):
        ax.axvline(line, color="white", lw=.5, alpha=.26)
        ax.axhline(line, color="white", lw=.5, alpha=.26)
    ticks = np.arange(0, km + 1, 50 if km >= 200 else 25)
    ax.set_xticks(ticks)
    ax.set_yticks(ticks)
    ax.tick_params(colors="#40524b", labelsize=9, length=0, pad=6)
    ax.set_xlabel("kilometres east within map", fontsize=10, color="#40524b", labelpad=8)
    ax.set_ylabel("kilometres south within map", fontsize=10, color="#40524b", labelpad=8)
    for spine in ax.spines.values():
        spine.set_color("#69776d")
        spine.set_linewidth(.8)
    ax.text(km - 6, 7, "N ↑", ha="right", fontsize=13, weight="bold",
            color="#fdf9e8", bbox={"facecolor": "#243e43", "alpha": .8, "pad": 5, "edgecolor": "none"})
    scale_km = 50 if km >= 200 else 25
    ax.plot([7, 7 + scale_km], [km - 8, km - 8], color="#1d3133", linewidth=7, solid_capstyle="butt")
    ax.plot([7, 7 + scale_km], [km - 8, km - 8], color="#fff5da", linewidth=4, solid_capstyle="butt")
    ax.text(7, km - 11, f"{scale_km} km", fontsize=10, weight="bold", color="#fff5da",
            bbox={"facecolor": "#243e43", "alpha": .8, "pad": 3, "edgecolor": "none"})

    fig.text(.70, .88, title, fontsize=20, weight="bold", color="#263b38")
    fig.text(.70, .83, "A 1 km view of a fictional world", fontsize=11, color="#68786d")
    fig.text(.70, .76, description, fontsize=10.5, color="#35473e",
             wrap=True, va="top")
    locator = fig.add_axes([.72, .50, .235, .19], facecolor=FIGURE_BG)
    draw_locator(locator, parent, centre, mosaic["origin_parent"], parents_across)
    fig.text(.72, .475, "Location in the 25 km overworld", fontsize=9, color="#596a60")
    legend = fig.add_axes([.72, .29, .24, .16], facecolor=FIGURE_BG)
    draw_legend(fig, legend, mosaic, theme, cmap_norm)
    fig.text(.72, .245, "■  Ocean", fontsize=10, color="#245c77")
    fig.text(.72, .216, "■  Lake", fontsize=10, color="#377c99")
    fig.text(.72, .187, "━  Streams", fontsize=10, color="#44a9cf")
    fig.text(.70, .14, f"{km} × {km} km  ·  1 km cells", fontsize=11, weight="bold", color="#263b38")
    fig.text(.70, .109, f"Parent cells {mosaic['origin_parent'][0]}–{mosaic['origin_parent'][0]+parents_across-1} E,"
             f" {mosaic['origin_parent'][1]}–{mosaic['origin_parent'][1]+parents_across-1} S",
             fontsize=9, color="#596a60")
    fig.text(.70, .076, "Potential natural conditions · no human land use shown",
             fontsize=8.5, color="#657168")
    fig.text(.70, .050, f"Seed {source.tiles.seed} · generator {parent.config['generator_version']}",
             fontsize=8.5, color="#657168")
    path = output / f"{slug}.png"
    fig.savefig(path, dpi=200, facecolor=FIGURE_BG)
    plt.close(fig)
    dry = mosaic["water"] == 0
    return {"file": path.name, "title": title, "centre_parent": centre,
            "extent_km": km,
            "theme": theme, "dry_km2": int(np.count_nonzero(dry)),
            "water_km2": int(np.count_nonzero(~dry)),
            "elevation_range_m": [round(float(np.min(mosaic["ground"][dry]))),
                                  round(float(np.max(mosaic["ground"][dry])))],
            "stream_cells": int(np.count_nonzero(mosaic["stream"]))}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, default=Path("output/regional_parent.json"))
    parser.add_argument("--output", type=Path, default=Path("output/regional_maps_for_friend"))
    parser.add_argument("--expanded-lake-outlet", action="store_true",
                        help="Render a 9 x 9 parent view of the lake outlet only")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    parent = parent_from_export(json.loads(args.parent.read_text(encoding="utf-8")))
    source = TileSource(parent, cache_size=128)
    if args.expanded_lake_outlet:
        result = render_map(
            parent, source,
            ("lake_outlet_expanded", "The lake outlet", (373, 331), "terrain",
             "A large lake drains westward to the sea through a narrow coastal lowland."),
            args.output, parents_across=9)
        print(json.dumps(result, indent=2))
        return
    manifest = [render_map(parent, source, spec, args.output) for spec in REGIONS]
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    with Image.new("RGB", (1600, 1068), FIGURE_BG) as sheet:
        for index, item in enumerate(manifest):
            with Image.open(args.output / item["file"]) as full_map:
                thumbnail = full_map.convert("RGB").resize((800, 534), Image.Resampling.LANCZOS)
                sheet.paste(thumbnail, ((index % 2) * 800, (index // 2) * 534))
        sheet.save(args.output / "overview.png", optimize=True)
    readme = (
        "REGIONAL MAPS FROM STONE2STATE\n\n"
        "Four fictional landscapes made by joining 25 lazily generated parent tiles per map.\n"
        "Each map cell represents 1 x 1 km; every map covers 125 x 125 km.\n"
        "Dark blue is ocean, lighter blue is lake, pale blue threads are streams,\n"
        "and faint lines mark\n"
        "the 25 km parent tile boundaries. Vegetation and soil show natural potential,\n"
        "not farms, current land use, or settled populations. Some parent-tile seams\n"
        "remain visible in the refined fields.\n\n"
        + "\n".join(f"- {item['file']}: {item['title']}" for item in manifest)
        + f"\n\nWorld seed: {source.tiles.seed}; generator: {parent.config['generator_version']}.\n"
    )
    (args.output / "README.txt").write_text(readme, encoding="utf-8")
    archive = args.output.parent / "regional_maps_for_friend.zip"
    with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
        for item in manifest:
            bundle.write(args.output / item["file"], item["file"])
        bundle.write(args.output / "overview.png", "overview.png")
        bundle.write(args.output / "README.txt", "README.txt")
    print(json.dumps({"maps": manifest, "archive": str(archive)}, indent=2))


if __name__ == "__main__":
    main()
