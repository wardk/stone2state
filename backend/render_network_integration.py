"""Render canonical regional-network maps at normal generator resolution."""
from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw

from .generation import generate_world
from .surface_classes import SURFACE_OCEAN
from .world import WorldConfig


def render(seed: int, output: Path):
    world = generate_world(config=WorldConfig(seed=seed))
    width, height = world.config.grid_width, world.config.grid_height
    land = world.hydrology.surface_class_code != SURFACE_OCEAN
    raster = Image.new("RGB", (width, height), (13, 39, 49))
    pixels = raster.load()
    for y in range(height):
        for x in range(width):
            if land[y, x]:
                pixels[x, y] = (82, 83, 66)
    image = raster.resize((width * 4, height * 4), Image.Resampling.NEAREST)
    draw = ImageDraw.Draw(image)
    candidates = {item.id: item for item in world.population_geography.candidates}
    connections = {item.id: item for item in world.population_geography.connections}
    for link in world.network_development.links:
        if not link.selected:
            continue
        edge = connections[link.connection_id]
        a, b = candidates[edge.origin_id], candidates[edge.destination_id]
        x1, y1 = (a.x_index + .5) * 4, (a.y_index + .5) * 4
        x2, y2 = (b.x_index + .5) * 4, (b.y_index + .5) * 4
        dx = x2 - x1
        if dx > image.width / 2:
            x2 -= image.width
        elif dx < -image.width / 2:
            x2 += image.width
        for shift in (-image.width, 0, image.width):
            draw.line((x1 + shift, y1, x2 + shift, y2), fill=(232, 150, 71), width=2)
    occupied = {item.candidate_id for item in world.settlement_snapshot.settlements}
    for item in world.network_development.centres:
        if item.candidate_id not in occupied:
            continue
        centre = candidates[item.candidate_id]
        x, y = (centre.x_index + .5) * 4, (centre.y_index + .5) * 4
        radius = 2 if item.development_strength < .4 else 3
        color = (230, 178, 105) if item.development_strength >= .4 else (170, 145, 110)
        draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=color, outline=(28, 31, 29))
    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output)
    return world.summary()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=12345)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = args.output or Path(f"output/network_integration_maps/seed_{args.seed}.png")
    summary = render(args.seed, output)
    print(f"{output}: {summary['occupied_settlement_count']} occupied settlements, {summary['developed_link_count']} high-activity links")


if __name__ == "__main__":
    main()
