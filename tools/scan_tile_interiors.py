"""Scan tile interiors and render contact sheets (plan phases 2 and 4).

Run ``python -m tools.scan_tile_interiors`` after a world export. It reads
``output/regional_parent.json`` and writes ``output/tile_interior_scan.json``,
``output/tile_interior_contact_sheet.png`` (inland blocks) and
``output/tile_shore_contact_sheet.png`` (blocks with coast or lake shore).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image, ImageDraw

from backend.parent_export import parent_from_export
from backend.tile_interior import generate_tile, tile_group, tile_quality, validate_tile
from backend.tile_parent_contract import TILE_HEADWATER, TILE_LAKE, TILE_OCEAN, TILE_RIVER
from backend.tile_refinement import TileParent, _hash

BLOCK = 4
SCALE = 6
QUANTILES = (("p10", 0.1), ("median", 0.5), ("p90", 0.9), ("p99", 0.99), ("max", 1.0))
OCEAN_RGB, LAKE_RGB = (38, 84, 118), (58, 124, 158)


def _summary(values) -> dict:
    values = np.asarray(values, dtype=float)
    return {name: round(float(np.quantile(values, quantile)), 4) for name, quantile in QUANTILES}


def sample_tiles(tiles: TileParent, count: int):
    """Yield ``(group, tile)`` in a fixed hashed order, up to ``count`` per group."""
    kinds = tiles.contract.tile_kind
    land = [(int(x), int(y)) for y, x in np.argwhere((kinds != TILE_OCEAN) & (kinds != TILE_LAKE))]
    land.sort(key=lambda cell: _hash(tiles.seed, 99, cell[0], cell[1]))
    found: dict[str, int] = {}
    for x, y in land:
        group = tile_group(tiles, tiles.tile_interface(x, y))
        if found.get(group, 0) >= count:
            if len(found) == 4 and min(found.values()) >= count:
                return
            continue
        found[group] = found.get(group, 0) + 1
        yield group, generate_tile(tiles, x, y)


def _windows(mask: np.ndarray, window: int) -> np.ndarray:
    total = np.pad(mask.astype(np.int64).cumsum(axis=0).cumsum(axis=1), ((1, 0), (1, 0)))
    return (total[window:, window:] - total[:-window, window:]
            - total[window:, :-window] + total[:-window, :-window])


def inland_blocks(tiles: TileParent):
    """North-west corners of 4 x 4 parent blocks with a dry one-cell ring."""
    kinds = tiles.contract.tile_kind
    counts = _windows((kinds == TILE_RIVER) | (kinds == TILE_HEADWATER), BLOCK + 2)
    relief = tiles.contract.relief_m
    return sorted((float(relief[y + 1:y + 1 + BLOCK, x + 1:x + 1 + BLOCK].mean()),
                   int(x) + 1, int(y) + 1)
                  for y, x in np.argwhere(counts == (BLOCK + 2) ** 2))


def shore_blocks(tiles: TileParent):
    """Blocks that are between a quarter and a half water, split by body."""
    kinds = tiles.contract.tile_kind
    ocean, lake = _windows(kinds == TILE_OCEAN, BLOCK), _windows(kinds == TILE_LAKE, BLOCK)
    relief = tiles.contract.relief_m
    result = {"ocean": [], "lake": []}
    for name, own, other in (("ocean", ocean, lake), ("lake", lake, ocean)):
        for y, x in np.argwhere((own >= 4) & (own <= 8) & (other == 0)):
            result[name].append((float(relief[y:y + BLOCK, x:x + BLOCK].mean()), int(x), int(y)))
        result[name].sort()
    return result


def assemble(tiles: TileParent, x: int, y: int):
    """Generate a block of parents and join their arrays."""
    size = tiles.tile_size
    shape = (BLOCK * size, BLOCK * size)
    surface, trunk = np.zeros(shape), np.zeros(shape, dtype=bool)
    stream, water = np.zeros(shape, dtype=bool), np.zeros(shape, dtype=np.int8)
    for dy in range(BLOCK):
        for dx in range(BLOCK):
            rows = slice(dy * size, (dy + 1) * size)
            columns = slice(dx * size, (dx + 1) * size)
            body = tiles.water_body(((x + dx) % tiles.width, y + dy))
            if body is not None:
                surface[rows, columns] = body[1]
                water[rows, columns] = 1 if body[0] == "ocean" else 2
                continue
            tile = generate_tile(tiles, x + dx, y + dy)
            wet = tile.is_trunk | tile.is_water
            surface[rows, columns] = np.where(wet, tile.water_level_m, tile.surface_m)
            trunk[rows, columns], stream[rows, columns] = tile.is_trunk, tile.is_stream
            if tile.is_water.any():
                water[rows, columns] = tile.is_water * (1 if tile.body_name == "ocean" else 2)
    return surface, trunk, stream, water


def edge_jumps(surface: np.ndarray, water: np.ndarray, size: int):
    """Height differences between dry neighbours across tile edges and inside tiles."""
    dry = water == 0
    crossing, inside = [], []
    for axis in (0, 1):
        step = np.abs(np.diff(surface, axis=axis))
        both = (dry[1:, :] & dry[:-1, :]) if axis == 0 else (dry[:, 1:] & dry[:, :-1])
        on_edge = (np.arange(step.shape[axis]) + 1) % size == 0
        on_edge = on_edge[:, None] if axis == 0 else on_edge[None, :]
        crossing.append(step[both & on_edge])
        inside.append(step[both & ~on_edge])
    return np.concatenate(crossing), np.concatenate(inside)


def render(surface, trunk, stream, water) -> Image.Image:
    dry = water == 0
    low, high = float(surface[dry].min()), float(surface[dry].max())
    shade_y, shade_x = np.gradient(np.where(dry, surface, low))
    vertical = max((high - low) / 12.0, 3.0)
    light = np.clip(0.75 + 0.9 * (-shade_x - shade_y) / vertical, 0.35, 1.25)
    fraction = np.clip((surface - low) / max(high - low, 1e-9), 0.0, 1.0)
    stops = np.array([[104, 142, 96], [176, 190, 128], [214, 200, 150], [170, 140, 110],
                      [236, 232, 226]], dtype=float)
    position = fraction * (len(stops) - 1)
    lower = np.minimum(position.astype(int), len(stops) - 2)
    blend = (position - lower)[..., None]
    colour = (stops[lower] * (1 - blend) + stops[lower + 1] * blend) * light[..., None]
    colour[stream] = (96, 160, 214)
    colour[stream & trunk] = (24, 84, 170)
    colour[water == 1] = OCEAN_RGB
    colour[water == 2] = LAKE_RGB
    image = Image.fromarray(np.clip(colour, 0, 255).astype(np.uint8))
    return image.resize((image.width * SCALE, image.height * SCALE), Image.NEAREST)


def contact_sheet(panels, path: Path) -> None:
    if not panels:
        return
    width, height = panels[0][1].size
    rows = (len(panels) + 2) // 3
    sheet = Image.new("RGB", (3 * (width + 12) + 12, rows * (height + 30) + 12), "white")
    draw = ImageDraw.Draw(sheet)
    for index, (label, panel) in enumerate(panels):
        left = 12 + (index % 3) * (width + 12)
        top = 12 + (index // 3) * (height + 30)
        draw.text((left, top), label, fill="black")
        sheet.paste(panel, (left, top + 18))
    sheet.save(path)


def spread(items, count: int):
    """``count`` items evenly spaced through a sorted list."""
    if len(items) <= count:
        return list(items)
    return [items[round(index * (len(items) - 1) / (count - 1))] for index in range(count)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, default=Path("output/regional_parent.json"))
    parser.add_argument("--count", type=int, default=2000, help="tiles per group")
    parser.add_argument("--blocks", type=int, default=40)
    parser.add_argument("--output", type=Path, default=Path("output/tile_interior_scan.json"))
    parser.add_argument("--sheet", type=Path, default=Path("output/tile_interior_contact_sheet.png"))
    parser.add_argument("--shore-sheet", type=Path,
                        default=Path("output/tile_shore_contact_sheet.png"))
    args = parser.parse_args()
    data = json.loads(args.parent.read_text(encoding="utf-8"))
    tiles = TileParent.from_parent(parent_from_export(data))

    started = perf_counter()
    groups: dict[str, dict] = {}
    for group, tile in sample_tiles(tiles, args.count):
        entry = groups.setdefault(group, {"tiles": 0, "failures": {}, "quality": {}})
        entry["tiles"] += 1
        for name, value in validate_tile(tiles, tile).items():
            entry["failures"][name] = entry["failures"].get(name, 0) + value
        for name, value in tile_quality(tile).items():
            entry["quality"].setdefault(name, []).append(value)
    elapsed = perf_counter() - started
    total = sum(entry["tiles"] for entry in groups.values())

    def measure(blocks, shown: int, title):
        crossing, inside, panels = [], [], []
        display = {id(block) for block in spread(blocks, shown)}
        for block in blocks:
            relief, x, y = block
            surface, trunk, stream, water = assemble(tiles, x, y)
            across, within = edge_jumps(surface, water, tiles.tile_size)
            crossing.append(across)
            inside.append(within)
            if id(block) in display:
                panels.append((f"{title} parent ({x}, {y}) to ({x + BLOCK - 1}, {y + BLOCK - 1}), "
                               f"mean relief {relief:.0f} m", render(surface, trunk, stream, water)))
        return np.concatenate(crossing), np.concatenate(inside), panels

    inland = inland_blocks(tiles)
    crossing, inside, panels = measure(spread(inland, args.blocks), 6, "inland")
    contact_sheet(panels, args.sheet)
    shores = shore_blocks(tiles)
    shore_panels = []
    for name in ("ocean", "lake"):
        _, _, found = measure(spread(shores[name], 3), 3, name)
        shore_panels.extend(found)
    contact_sheet(shore_panels, args.shore_sheet)

    report = {
        "parent": {"seed": data["seed"], "generator_version": data["generator_version"]},
        "tiles_sampled": total,
        "milliseconds_per_tile": round(1000 * elapsed / max(total, 1), 2),
        "groups": {
            group: {"tiles": entry["tiles"],
                    "invariant_failures": sum(entry["failures"].values()),
                    "failures_by_check": entry["failures"],
                    "quality": {name: _summary(values)
                                for name, values in entry["quality"].items()}}
            for group, entry in sorted(groups.items())},
        "inland_blocks": {
            "available": len(inland), "measured": min(len(inland), args.blocks),
            "step_across_tile_edges_m": _summary(crossing),
            "step_inside_tiles_m": _summary(inside),
        },
        "shore_blocks_available": {name: len(found) for name, found in shores.items()},
    }
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for group, entry in report["groups"].items():
        print(f"{group:<13} tiles {entry['tiles']:>5}  invariant failures "
              f"{entry['invariant_failures']}  open water median "
              f"{entry['quality']['open_water_share']['median']:.2f}  "
              f"mean fill p90 {entry['quality']['mean_fill_m']['p90']:.2f} m")
    print("ms per tile", report["milliseconds_per_tile"],
          "| inland steps across/inside p90",
          report["inland_blocks"]["step_across_tile_edges_m"]["p90"],
          report["inland_blocks"]["step_inside_tiles_m"]["p90"])


if __name__ == "__main__":
    main()
