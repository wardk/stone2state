"""Select reproducible overworld locations for a focused 5 km water review.

Reads the existing compact parent export; it does not generate a new world.
Run from the repository root with ``python -m tools.review_5km_water``.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import numpy as np


SOURCE = Path("output/regional_parent.json")
DESTINATION = Path("output/5km_water_review_selection.json")


def main() -> None:
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    width, height = data["grid_width"], data["grid_height"]
    columns = data["cell_columns"]

    def grid(name: str) -> np.ndarray:
        return np.asarray(columns[name]).reshape(height, width)

    elevation = grid("elevation_m")
    discharge = grid("discharge_m3_s")
    surface = grid("surface_class_code")
    lake_id = grid("lake_id")
    downstream_x, downstream_y = grid("downstream_x"), grid("downstream_y")
    # The current surface codes mark ocean as 1; use the parent ocean class
    # rather than an elevation threshold so enclosed below-sea basins remain land.
    from backend.surface_classes import SURFACE_OCEAN

    land = surface != SURFACE_OCEAN
    incoming = np.zeros((height, width), dtype=np.int16)
    for y, x in np.argwhere(land):
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        if 0 <= dx < width and 0 <= dy < height:
            incoming[dy, dx] += 1

    picked: list[dict] = []

    def add(label: str, x: int, y: int, reason: str) -> None:
        x, y = int(x) % width, int(y)
        if not 1 <= y < height - 1:
            return
        picked.append({"label": label, "parent_x": x, "parent_y": y,
                       "reason": reason, "viewer_url": f"/frontend/refinement.html?x={x}&y={y}"})

    lakes = sorted(data["lakes"], key=lambda item: item["area_km2"])
    for label, lake in (("small_lake", lakes[min(3, len(lakes) - 1)]),
                        ("large_lake", lakes[-1])):
        add(label, lake["outlet_x"], lake["outlet_y"],
            f"lake {lake['id']}; parent area {lake['area_km2']:.0f} km²; outlet")

    for basin in data["enclosed_basins"][:2]:
        x, y = basin["outlet_parent"]
        add(f"enclosed_basin_{basin['id']}", x, y,
            f"basin {basin['id']}; spill-level status provisional")

    nearby_ocean = np.zeros((height, width), dtype=bool)
    nearby_lake = np.zeros((height, width), dtype=bool)
    for shift_y in (-1, 0, 1):
        for shift_x in (-1, 0, 1):
            nearby_ocean |= np.roll(~land, (shift_y, shift_x), axis=(0, 1))
            nearby_lake |= np.roll(lake_id >= 0, (shift_y, shift_x), axis=(0, 1))
    eligible = land & (incoming >= 2) & ~nearby_ocean & ~nearby_lake
    junctions = sorted(((float(discharge[y, x]), int(x), int(y))
                        for y, x in np.argwhere(eligible)), reverse=True)
    for _, x, y in junctions:
        if all(abs(y - item["parent_y"]) > 4 or
               min((x - item["parent_x"]) % width,
                   (item["parent_x"] - x) % width) > 4 for item in picked):
            number = 1 + sum(item["label"].startswith("junction") for item in picked)
            add(f"junction_{number}", x, y,
                f"{incoming[y, x]} incoming parent routes; {discharge[y, x]:.1f} m³/s")
        if sum(item["label"].startswith("junction") for item in picked) == 2:
            break

    mouths = []
    for y, x in np.argwhere(land):
        dx, dy = int(downstream_x[y, x]), int(downstream_y[y, x])
        if 0 <= dx < width and 0 <= dy < height and not land[dy, dx]:
            mouths.append((float(discharge[y, x]), int(x), int(y)))
    for _, x, y in sorted(mouths, reverse=True):
        if all(abs(y - item["parent_y"]) > 4 or
               min((x - item["parent_x"]) % width,
                   (item["parent_x"] - x) % width) > 4 for item in picked):
            number = 1 + sum(item["label"].startswith("river_mouth") for item in picked)
            add(f"river_mouth_{number}", x, y,
                f"parent river enters connected ocean; {discharge[y, x]:.1f} m³/s")
        if sum(item["label"].startswith("river_mouth") for item in picked) == 2:
            break

    # Broad, low-relief and high-flow parent valleys are useful places to
    # inspect the 5 km wetland rule, even though the parent has no wetland mask.
    local_relief = np.maximum.reduce([
        np.abs(elevation - np.roll(elevation, shift, axis=axis))
        for axis, shift in ((0, 1), (0, -1), (1, 1), (1, -1))
    ])
    interior = np.zeros((height, width), dtype=bool)
    interior[2:-2] = True
    candidates = land & interior & ~nearby_ocean & ~nearby_lake & (discharge > 5)
    wet_scores = np.where(candidates, discharge / (1 + local_relief), -1)
    for rank in range(2):
        y, x = np.unravel_index(np.argmax(wet_scores), wet_scores.shape)
        add(f"wetland_candidate_{rank + 1}", x, y,
            f"low-relief flowing valley; parent relief {local_relief[y, x]:.1f} m")
        for yy in range(max(0, y - 8), min(height, y + 9)):
            for xx in range(x - 8, x + 9):
                wet_scores[yy, xx % width] = -1

    major_river = np.zeros((height, width), dtype=bool)
    for segment in data["river_segments"]:
        for sx, sy in segment["cells"]:
            major_river[sy, sx] = True
    steep_scores = np.where(candidates & major_river, local_relief * np.log1p(discharge), -1)
    y, x = np.unravel_index(np.argmax(steep_scores), steep_scores.shape)
    add("steep_river_valley", x, y,
        f"high parent relief {local_relief[y, x]:.1f} m; {discharge[y, x]:.1f} m³/s")

    seam = [(float(discharge[y, x]), x, y)
            for y in range(1, height - 1) for x in (0, width - 1)
            if land[y, x] and lake_id[y, x] < 0]
    _, x, y = max(seam)
    add("east_west_seam", x, y, "high-flow land at the cylindrical seam")

    result = {"source": str(SOURCE), "seed": data["seed"],
              "grid": [width, height], "selection": picked,
              "counts": dict(Counter(item["label"].split("_")[0] for item in picked))}
    DESTINATION.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
