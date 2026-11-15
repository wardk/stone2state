"""Same-seed unwarped/warped diagnostics without running downstream stages."""
from __future__ import annotations

import argparse
from dataclasses import replace
import json
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import Image, ImageDraw

from .elevation import generate_elevation
from .plates import generate_tectonics
from .randomness import derive_seed
from .topology import CylindricalTopology
from .world import ElevationConfig, TectonicsConfig


def components(ids: np.ndarray) -> dict[int, list[int]]:
    """Four-connected raster components, including wrapped neighbors."""
    h, w = ids.shape
    seen = np.zeros(ids.shape, dtype=bool)
    result: dict[int, list[int]] = {}
    for y, x in np.ndindex(ids.shape):
        if seen[y, x]:
            continue
        owner, count = int(ids[y, x]), 0
        queue = [(y, x)]
        seen[y, x] = True
        while queue:
            cy, cx = queue.pop()
            count += 1
            for ny, nx in ((cy, (cx - 1) % w), (cy, (cx + 1) % w),
                           (cy - 1, cx), (cy + 1, cx)):
                if 0 <= ny < h and not seen[ny, nx] and ids[ny, nx] == owner:
                    seen[ny, nx] = True
                    queue.append((ny, nx))
        result.setdefault(owner, []).append(count)
    return result


def compare(seed: int, topology: CylindricalTopology, config: TectonicsConfig, output: Path):
    w, h = topology.grid_width, topology.grid_height
    canvas = Image.new("RGB", (2 * w, 4 * (h + 25) + 25), "#152020")
    draw = ImageDraw.Draw(canvas)
    draw.text((8, 7), f"Seed {seed}: unwarped (left), warped {config.plate_warp_strength} (right)", fill="white")
    palette = np.random.default_rng(0).integers(65, 225, size=(config.plate_count, 3), dtype=np.uint8)
    report = {}
    for column, strength in enumerate((0, config.plate_warp_strength)):
        started = perf_counter()
        settings = replace(config, plate_warp_strength=strength)
        tectonics = generate_tectonics(settings, topology, np.random.default_rng(derive_seed(seed, "tectonics")))
        elevation = generate_elevation(ElevationConfig(), topology, tectonics.plate_ids,
            tectonics.crust, tectonics.plates, tectonics.boundaries,
            np.random.default_rng(derive_seed(seed, "elevation")), tectonics_config=settings)
        elapsed = perf_counter() - started
        land = elevation.elevation_m >= 0
        t = np.clip(elevation.elevation_m / 4500, 0, 1)[..., None]
        terrain = np.where(land[..., None],
            (1 - t) * np.array([111, 147, 86]) + t * np.array([244, 234, 212]),
            np.array([22, 66, 98]))
        images = [("Plate ownership", palette[tectonics.plate_ids]),
                  ("Crust", np.where((tectonics.crust == "continental")[..., None],
                                     [181, 139, 76], [44, 105, 123])),
                  ("Elevation", terrain),
                  ("Land / water", np.where(land[..., None], [124, 139, 94], [29, 82, 104]))]
        for row, (label, pixels) in enumerate(images):
            top = 25 + row * (h + 25)
            draw.text((column * w + 8, top + 6), label, fill="white")
            canvas.paste(Image.fromarray(pixels.astype(np.uint8)), (column * w, top + 25))
        sizes = components(tectonics.plate_ids)
        report["unwarped" if column == 0 else "warped"] = {
            "tectonics_and_elevation_seconds": elapsed,
            "continental_fraction": float(np.mean(tectonics.crust == "continental")),
            "land_fraction": float(np.mean(land)),
            "represented_plates": len(sizes),
            "extra_raster_components": sum(len(v) - 1 for v in sizes.values()),
            "detached_component_cells": sum(sum(v) - max(v) for v in sizes.values()),
        }
    canvas.save(output / f"seed_{seed}.png")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", nargs="+", type=int, default=[54321, 42, 7])
    parser.add_argument("--output", type=Path, default=Path("output/plate_warp"))
    parser.add_argument("--large", action="store_true", help="Use the checked-in 16000 by 10000 km, 80-plate layout")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    topology = CylindricalTopology(16000, 10000, 640, 400) if args.large else CylindricalTopology(8000, 5000, 320, 200)
    config = TectonicsConfig(plate_count=80 if args.large else 22)
    reports = {str(seed): compare(seed, topology, config, args.output) for seed in args.seeds}
    (args.output / "comparison.json").write_text(json.dumps(reports, indent=2), encoding="utf-8")
    print(json.dumps(reports, indent=2))


if __name__ == "__main__":
    main()
