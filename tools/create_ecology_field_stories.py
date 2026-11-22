"""Render two natural-history field plates from the current 1 km world.

Run: python -m tools.create_ecology_field_stories
"""
from __future__ import annotations

import json
import textwrap
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import to_rgb
from matplotlib.patches import Circle, PathPatch, Rectangle
from matplotlib.path import Path as MplPath
import numpy as np

from backend.parent_export import parent_from_export
from backend.tile_views import TileSource


ROOT = Path(__file__).resolve().parents[1]
PARENT = ROOT / "output" / "regional_parent.json"
OUT = ROOT / "output" / "ecology_field_stories"
WORLD_SEED = 280880
BACKGROUND = "#102120"
INK = "#edf0e3"
MUTED = "#adc2b6"
ACCENT = "#e6c888"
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
STREAM_WIDTHS = (.7, 1.05, 1.55, 2.35)
STREAM_COLORS = ("#68bfd0", "#73cadb", "#80dbe8", "#a4eef1")
SCENES = (
    {
        "slug": "willow_river", "number": "01", "place": "THE WILLOW RIVER",
        "title": "Where water\nmakes a forest", "centre": (147, 56),
        "subtitle": "A river network through cool woodland",
        "paragraphs": (
            "Here, a cool woodland is crossed by a lacework of streams. Rain gathers on the slopes, then slows among low, wet banks. The map resolves these channels at one kilometre, enough to show where water and forest repeatedly meet.",
            "White willow is a candidate along these damp margins, its roots suited to unstable ground. Nearby reaches also pass the broad screen for Eurasian beaver. Were it to establish itself, its engineering could alter the pace of the water, opening pools and new edges for other life.",
        ),
        "markers": (("A", "White willow candidate", (116, 78)),
                    ("B", "Eurasian beaver candidate", (58, 25))),
        "caveat": "A candidate habitat is neither a sighting nor a placed dam or tree.",
    },
    {
        "slug": "spruce_highlands", "number": "02", "place": "THE SPRUCE HIGHLANDS",
        "title": "At the edge of\nthe treeline", "centre": (107, 310),
        "subtitle": "Forest, cold steppe and tundra across rising ground",
        "paragraphs": (
            "At the foot of the highlands, boreal forest holds the darker folds of the landscape. Climb toward the ridges and it loosens: first cold steppe, then tundra, with streams cutting back through the slopes.",
            "Spruce has candidate pockets where shelter and moisture coincide. The lynx has possible habitat in the wooded reaches, although prey and movement are not resolved. The mountain draws no tidy treeline; it offers a sequence of smaller negotiations between exposure, water and cover.",
        ),
        "markers": (("A", "Norway spruce candidate", (88, 68)),
                    ("B", "Eurasian lynx candidate", (103, 50))),
        "caveat": "These are modeled niches, not recorded trees or animal tracks.",
    },
)


def landscape_rgb(view: dict) -> np.ndarray:
    n = view["width"]
    values = np.asarray([np.nan if value is None else value for value in view["values"]]).reshape(n, n)
    elevation = np.asarray([np.nan if value is None else value for value in view["elevation_m"]]).reshape(n, n)
    canopy = np.asarray([0 if value is None else value for value in view["tree_cover"]]).reshape(n, n)
    water = np.asarray(view["water"]).reshape(n, n)
    base = np.zeros((n, n, 3), dtype=float)
    for code, name in enumerate(view["names"]):
        base[values == code] = to_rgb(BIOME_COLORS[name])
    dry = (water == 0) & np.isfinite(elevation)
    low, high = np.percentile(elevation[dry], [10, 90])
    gain = np.clip(100 / max(1, high - low), .02, .4)
    filled = np.where(dry, elevation, np.nanmedian(elevation[dry]))
    dy, dx = np.gradient(filled)
    nx, ny = -dx * gain, -dy * gain
    illumination = np.clip((nx * -.55 + ny * -.55 + .7)
                           / np.sqrt(nx * nx + ny * ny + 1), .12, 1)
    shade = .67 + illumination * .61
    height = np.clip((filled - low) / max(1, high - low), 0, 1)
    tint = np.asarray(to_rgb("#ddd5bb"))
    base = (base * (1 - height[..., None] * .15)
            + tint * height[..., None] * .15)
    base *= shade[..., None] * (1 - canopy[..., None] * .12)
    base[water == 1] = to_rgb("#204f64")
    base[water == 2] = to_rgb("#356f84")
    base[water == 3] = to_rgb("#545451")
    return np.clip(base, 0, 1)


def stream_paths(view: dict):
    n = view["width"]
    count = n * n
    streams = view["streams"]
    water = view["water"]
    downstream = view["downstream"]
    incoming = np.zeros(count, dtype=np.uint8)

    def next_cell(index: int) -> int:
        target = downstream[index]
        if not 0 <= target < count:
            return -1
        x, y, tx, ty = index % n, index // n, target % n, target // n
        return target if max(abs(tx - x), abs(ty - y)) == 1 else -1

    for index in range(count):
        if streams[index] and water[index] == 0:
            target = next_cell(index)
            if target >= 0 and streams[target] and water[target] == 0:
                incoming[target] += 1
    for start in range(count):
        if not streams[start] or water[start] != 0 or incoming[start] == 1:
            continue
        points = [start]
        current, flow = start, 0.0
        for _ in range(count):
            flow = max(flow, view["discharge"][current])
            target = next_cell(current)
            if target < 0:
                break
            points.append(target)
            if not streams[target] or water[target] != 0 or incoming[target] != 1:
                break
            current = target
        if len(points) > 1:
            yield points, flow


def draw_streams(ax, view: dict) -> None:
    n = view["width"]
    for points, flow in stream_paths(view):
        coordinates = [(index % n + .5, index // n + .5) for index in points]
        vertices = [coordinates[0]]
        codes = [MplPath.MOVETO]
        for index in range(1, len(coordinates) - 1):
            current, following = coordinates[index:index + 2]
            vertices.extend((current, ((current[0] + following[0]) / 2,
                                       (current[1] + following[1]) / 2)))
            codes.extend((MplPath.CURVE3, MplPath.CURVE3))
        vertices.append(coordinates[-1])
        codes.append(MplPath.LINETO)
        path = MplPath(vertices, codes)
        grade = 3 if flow >= 500 else 2 if flow >= 50 else 1 if flow >= 5 else 0
        width = STREAM_WIDTHS[grade]
        for stroke_width, stroke_color, alpha in (
            (width + .55, "#183e48", .85), (width, STREAM_COLORS[grade], .97)
        ):
            ax.add_patch(PathPatch(path, fill=False, lw=stroke_width,
                                   edgecolor=stroke_color, alpha=alpha,
                                   capstyle="round", joinstyle="round", zorder=3))


def draw_locator(fig, source: TileSource, centre: tuple[int, int]) -> None:
    ax = fig.add_axes([.63, .587, .28, .147], facecolor=BACKGROUND)
    surface = source.parent.hydrology.surface_class_code
    rgb = np.zeros((*surface.shape, 3), dtype=float)
    rgb[surface == 0] = to_rgb("#30596a")
    rgb[surface == 1] = to_rgb("#54838d")
    rgb[surface == 2] = to_rgb("#9c9d80")
    ax.imshow(rgb, origin="upper", interpolation="nearest")
    ax.scatter(*centre, s=60, facecolors=ACCENT, edgecolors=BACKGROUND,
               linewidths=1.5, zorder=5)
    ax.add_patch(Rectangle((centre[0] - 2.5, centre[1] - 2.5), 5, 5,
                           fill=False, edgecolor=ACCENT, linewidth=2, zorder=4))
    ax.set_xlim(0, surface.shape[1]); ax.set_ylim(surface.shape[0], 0)
    ax.axis("off")


def draw_marker(ax, letter: str, location: tuple[int, int]) -> None:
    x, y = location
    ax.add_patch(Circle((x + .5, y + .5), 1.65, facecolor=ACCENT,
                        edgecolor=BACKGROUND, lw=1.5, zorder=8))
    ax.text(x + .5, y + .5, letter, ha="center", va="center", fontsize=8,
            weight="bold", color=BACKGROUND, zorder=9)


def add_paragraph(fig, y: float, words: str) -> float:
    wrapped = textwrap.fill(words, width=48, break_long_words=False)
    fig.text(.625, y, wrapped, va="top", ha="left", color=INK,
             fontsize=11.5, linespacing=1.5, fontfamily="DejaVu Serif")
    return y - (wrapped.count("\n") + 1) * .024 - .022


def render(source: TileSource, scene: dict) -> dict:
    centre = scene["centre"]
    view = source.mosaic_view(*centre, "landscape")
    if view["pending"]:
        raise ValueError(f"Unresolved tiles in {scene['place']}: {view['pending']}")
    fig = plt.figure(figsize=(16, 10), dpi=170, facecolor=BACKGROUND)
    ax = fig.add_axes([.045, .075, .53125, .85])
    ax.imshow(landscape_rgb(view), origin="upper", interpolation="nearest",
              extent=(0, 125, 125, 0), zorder=1)
    draw_streams(ax, view)
    ax.set(xlim=(0, 125), ylim=(125, 0), aspect="equal")
    ax.axis("off")
    ax.add_patch(Rectangle((0, 0), 125, 125, fill=False,
                           edgecolor="#a9c2ae", linewidth=.8, zorder=5))
    ax.text(4, 6, f"FIELD SITE {scene['number']}  /  {scene['place']}  /  125 × 125 KM",
            fontsize=9, color=INK, weight="bold", va="top", zorder=7,
            bbox={"facecolor": BACKGROUND, "alpha": .78, "edgecolor": "none", "pad": 5})
    ax.text(120, 6, "N ↑", ha="right", va="top", fontsize=12, color=INK,
            weight="bold", zorder=7,
            bbox={"facecolor": BACKGROUND, "alpha": .78, "edgecolor": "none", "pad": 5})
    ax.plot([6, 31], [117, 117], color=INK, lw=2.5, zorder=6)
    ax.plot([6, 6], [116, 118], color=INK, lw=1.5, zorder=6)
    ax.plot([31, 31], [116, 118], color=INK, lw=1.5, zorder=6)
    ax.text(6, 113, "25 km", color=INK, fontsize=9, weight="bold", zorder=7,
            bbox={"facecolor": BACKGROUND, "alpha": .75, "edgecolor": "none", "pad": 2})
    for letter, _, point in scene["markers"]:
        draw_marker(ax, letter, point)

    fig.text(.625, .944, f"STONE TO STATE   /   FIELD NOTES {scene['number']}",
             fontsize=10, weight="bold", color=ACCENT)
    fig.text(.625, .895, scene["title"], fontsize=30, color=INK,
             fontfamily="DejaVu Serif", va="top", linespacing=1.07)
    fig.text(.625, .772, scene["subtitle"], fontsize=11, color=MUTED)
    parent = source.parent
    x, y = centre
    temperature = parent.vegetation_refinement.annual_temperature_c[y, x]
    rain = parent.vegetation_refinement.annual_precipitation_mm[y, x]
    elevations = np.asarray([np.nan if value is None else value for value in view["elevation_m"]])
    low, high = np.nanmin(elevations), np.nanmax(elevations)
    fig.text(.625, .75, f"{low:,.0f}–{high:,.0f} m elevation   ·   {temperature:.1f} °C   ·   {rain:,.0f} mm/year",
             fontsize=9.5, color=ACCENT)
    draw_locator(fig, source, centre)
    fig.text(.625, .566, f"WORLD CELL {x} E / {y} S   ·   SEED {source.tiles.seed}",
             fontsize=9, color=MUTED)
    fig.text(.625, .525, "A LANDSCAPE IN MOTION", fontsize=10,
             weight="bold", color=ACCENT)
    cursor = .495
    for paragraph in scene["paragraphs"]:
        cursor = add_paragraph(fig, cursor, paragraph)
    marker_y = min(cursor - .015, .20)
    for letter, label, _ in scene["markers"]:
        fig.text(.625, marker_y, f"{letter}   {label}", fontsize=10.3,
                 color=INK, weight="bold")
        marker_y -= .033
    fig.text(.625, .077, scene["caveat"], fontsize=8.8, color=MUTED)
    fig.text(.625, .05, "1 km terrain, water and potential natural vegetation · flow-weighted stream symbols",
             fontsize=8.2, color=MUTED)

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{scene['slug']}.png"
    fig.savefig(path, dpi=170, facecolor=BACKGROUND)
    plt.close(fig)
    return {"file": path.name, "title": scene["title"].replace("\n", " "),
            "centre_parent": list(centre), "extent_km": 125,
            "elevation_range_m": [round(float(low)), round(float(high))],
            "stream_cells": int(sum(view["streams"])),
            "markers": [{"label": label, "cell_within_map": list(point)}
                        for _, label, point in scene["markers"]]}


def main() -> None:
    parent = parent_from_export(json.loads(PARENT.read_text(encoding="utf-8")))
    source = TileSource(parent, cache_size=100)
    if source.tiles.seed != WORLD_SEED:
        raise ValueError("These authored candidate markers belong to world seed 280880")
    entries = [render(source, scene) for scene in SCENES]
    (OUT / "manifest.json").write_text(json.dumps({"world_seed": WORLD_SEED,
        "interpretation": "Marked cells are habitat candidates, not observed organisms.",
        "plates": entries}, indent=2), encoding="utf-8")
    cards = "".join(f'<figure><img src="{entry["file"]}" alt="{entry["title"]}">'
                    f'<figcaption>{entry["title"]}</figcaption></figure>' for entry in entries)
    html = ("<!doctype html><html lang=\"en\"><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<title>Field notes · Stone to State</title><style>"
            "body{margin:0;background:#102120;color:#edf0e3;font:16px/1.5 system-ui,sans-serif}"
            "main{max-width:1400px;margin:auto;padding:28px}h1{font:48px Georgia,serif}"
            "figure{margin:24px 0 44px}img{display:block;width:100%;height:auto}"
            "figcaption{padding-top:8px;color:#adc2b6}p{max-width:750px;color:#adc2b6}"
            "</style><main><p>STONE TO STATE · NATURAL HISTORY</p><h1>Two field notes</h1>"
            "<p>Two landscapes from the generated world. Markers show candidate habitat, "
            "not confirmed presence.</p>" + cards + "</main></html>")
    (OUT / "index.html").write_text(html, encoding="utf-8")
    print(json.dumps({"output": str(OUT), "plates": entries}, indent=2))


if __name__ == "__main__":
    main()
