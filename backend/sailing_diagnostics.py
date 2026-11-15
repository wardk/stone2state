"""Export representative, inspectable outward/return sailing routes."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path

from .generation import generate_world
from .world import WorldConfig


def representative_routes(world, count: int = 3) -> dict:
    coasts = sorted({(c.x_index, c.y_index) for c in world.population_geography.candidates
                     if c.coastal_access})
    if len(coasts) < 2:
        return {"pairs": [], "reason": "fewer than two coastal candidates"}
    anchors = [coasts[min(len(coasts) - 1, round(i * (len(coasts) - 1) / max(count - 1, 1)))]
               for i in range(count)]
    chosen = []
    used = set()
    for anchor in anchors:
        destinations = [coast for coast in coasts if coast != anchor]
        neutral = world.sailing.routes_from(anchor, destinations, wind_aware=False)
        feasible = [route for route in neutral.values() if route.status == "found"
                    and route.open_water_distance_km >= 250]
        if not feasible:
            continue
        target_distance = [600, 1600, 3000][min(len(chosen), 2)]
        route = min(feasible, key=lambda r: (abs(r.open_water_distance_km - target_distance), r.destination))
        key = tuple(sorted((anchor, route.destination)))
        if key in used:
            continue
        used.add(key)
        a, b = anchor, route.destination
        variants = {
            "outward": world.sailing.route(a, b, include_path=True, include_moves=True),
            "return": world.sailing.route(b, a, include_path=True, include_moves=True),
            "outward_neutral": world.sailing.route(a, b, wind_aware=False, include_path=True),
            "return_neutral": world.sailing.route(b, a, wind_aware=False, include_path=True),
        }
        chosen.append({"origin": a, "destination": b,
                       "routes": {name: asdict(value) for name, value in variants.items()}})
    return {"pairs": chosen, "reason": None}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=12345)
    parser.add_argument("--grid-width", type=int, default=160)
    parser.add_argument("--grid-height", type=int, default=100)
    parser.add_argument("--output", type=Path, default=Path("output/sailing_diagnostics"))
    args = parser.parse_args()
    world = generate_world(config=WorldConfig(seed=args.seed, grid_width=args.grid_width,
                                             grid_height=args.grid_height))
    diagnostics = representative_routes(world)
    result = {
        "world_seed": world.config.seed,
        "grid_width": world.config.grid_width,
        "grid_height": world.config.grid_height,
        "width_km": world.config.width_km,
        "height_km": world.config.height_km,
        "wind_influence": world.config.sailing.wind_influence,
        "surface": world.hydrology.surface_class_code.ravel().tolist(),
        **diagnostics,
    }
    args.output.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(result, separators=(",", ":"), allow_nan=False)
    (args.output / "routes.json").write_text(encoded, encoding="utf-8")
    (args.output / "data.js").write_text("window.SAILING_DIAGNOSTICS=" + encoded + ";", encoding="utf-8")
    source = Path(__file__).resolve().parents[1] / "experiments" / "sailing_diagnostics.html"
    (args.output / "index.html").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"Saved {len(result['pairs'])} route comparisons to {args.output.resolve()}")


if __name__ == "__main__":
    main()
