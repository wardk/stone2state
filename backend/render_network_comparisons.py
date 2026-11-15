"""Export static comparison contact sheets with Pillow (optional dependency)."""
from pathlib import Path

import numpy as np


def _colours(values, kind):
    values = np.asarray(values)
    neutral = np.array([117, 130, 138])
    if kind == "difference":
        destination = np.where((values < 0)[..., None], [57, 156, 211], [243, 144, 58])
        return (neutral + (destination - neutral) * np.clip(np.abs(values) / .10, 0, 1)[..., None]).astype(np.uint8)
    maximum = .05 if kind == "std" else .25
    return (np.array([54, 83, 103]) + np.array([193, 105, -53]) * np.clip(values / maximum, 0, 1)[..., None]).astype(np.uint8)


def render_sheet(world, panels, destination, heading, subtitle):
    from PIL import Image, ImageDraw, ImageFont

    def font(size):
        try:
            return ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", size)
        except OSError:
            return ImageFont.load_default(size=size)

    width, height = 800, 500
    image = Image.new("RGB", (1700, 100 + 3 * (height + 75) + 100), "#101a23")
    draw = ImageDraw.Draw(image)
    draw.text((35, 20), heading, fill="#e6edf1", font=font(27))
    draw.text((35, 57), subtitle, fill="#b9cad3", font=font(17))
    owners = np.asarray(world["owners"]).reshape(world["grid_height"], world["grid_width"])
    surface = np.asarray(world["surface"]).reshape(owners.shape)
    fractions = np.asarray(world["assigned_fraction"]).reshape(owners.shape)
    for panel_index, (title, caption, values, kind, frequency) in enumerate(panels):
        x0, y0 = 35 + panel_index % 2 * 830, 100 + panel_index // 2 * (height + 75)
        draw.text((x0, y0), title, fill="#e6edf1", font=font(21))
        y0 += 34
        colours = np.zeros((*owners.shape, 3), dtype=np.uint8)
        colours[:] = [65, 75, 77]
        valid = (owners >= 0) & (surface == 2)
        if kind == "routes":
            colours[valid] = [65, 80, 86]
        else:
            colours[valid] = _colours(np.asarray(values)[owners[valid]], kind)
            alpha = (.38 + .45 * fractions[valid])[:, None]
            colours[valid] = (colours[valid] * alpha + np.array([24, 39, 51]) * (1 - alpha)).astype(np.uint8)
        colours[surface == 0] = [16, 47, 67]
        colours[surface == 1] = [36, 86, 107]
        map_image = Image.fromarray(colours).resize((width, height), Image.Resampling.NEAREST)
        map_draw = ImageDraw.Draw(map_image)
        if frequency is not None:
            for edge, link in enumerate(world["links"]):
                chance = frequency[edge]
                if chance <= 0:
                    continue
                colour = tuple(int(v) for v in _colours([chance * .25], "gain")[0])
                segment, last = [], None
                for x, y in link["path"]:
                    point = ((x + .5) / world["grid_width"] * width, (y + .5) / world["grid_height"] * height)
                    if last is not None and abs(point[0] - last[0]) > width / 2:
                        if len(segment) > 1:
                            map_draw.line(segment, fill=colour, width=1 + round(3 * chance))
                        segment = []
                    segment.append(point)
                    last = point
                if len(segment) > 1:
                    map_draw.line(segment, fill=colour, width=1 + round(3 * chance))
        max_support = max(world["support"], default=1)
        for i, centre in enumerate(world["candidates"]):
            x, y = centre["x"] / world["width_km"] * width, centre["y"] / world["height_km"] * height
            radius = 1.5 + 4 * np.sqrt(world["support"][i] / max(max_support, 1))
            colour = "#87999e" if kind == "routes" else tuple(int(v) for v in _colours([values[i]], kind)[0])
            map_draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=colour, outline="#101a23")
        image.paste(map_image, (x0, y0))
        draw.text((x0, y0 + height + 8), caption, fill="#b9cad3", font=font(15))
    footer = image.height - 90
    draw.text((35, footer), "Gain: 0–25 pp · variability: 0–5 pp · differences: blue −10 pp / grey 0 / orange +10 pp", fill="#e6edf1", font=font(17))
    draw.text((35, footer + 28), "All panels share scales. Ocean dark blue; unassigned land grey. Occupation is a scenario proxy, not urban population.", fill="#b9cad3", font=font(16))
    image.save(destination)


def render_world(world, output):
    output = Path(output)
    reference = world["scenarios"][0]
    fixed, free = world["ensembles"]["fixed"], world["ensembles"]["free"]
    seed = world["world_seed"]
    render_sheet(world, [
        ("Reference exchange gain", "Development seed 1; standard settings", reference["gain"], "gain", None),
        ("Mean gain · fixed local clusters", f"Average across {fixed['count']} exchange seeds", fixed["mean_gain"], "gain", None),
        ("Variability · fixed local clusters", "One seed standard deviation; exchange variation only", fixed["gain_std"], "std", None),
        ("Variability · varying local clusters", "One seed standard deviation; cluster formation + exchange", free["gain_std"], "std", None),
        ("Corridor persistence · fixed clusters", "Dark → gold: used substantially in 0 → 100% of trials", fixed["mean_gain"], "routes", fixed["corridor_persistence"]),
        ("Corridor persistence · varying clusters", "Same corridor threshold and scale as the left panel", free["mean_gain"], "routes", free["corridor_persistence"]),
    ], output / f"seed_stability_{seed}.png", f"Network stability · world {seed}",
       "Identical physical world, sites, corridors and support. Compare exchange variation with cluster formation variation.")
    by_id = {s["id"]: s for s in world["scenarios"]}
    ids = ["cost_0.75", "cost_1.25", "resources_0.5", "resources_2.0", "no_resources", "no_investment"]
    panels = [(by_id[key]["label"], "Variant minus reference exchange gain; local clusters held fixed",
               (np.asarray(by_id[key]["gain"]) - reference["gain"]).tolist(), "difference", None) for key in ids]
    render_sheet(world, panels, output / f"sensitivity_{seed}.png", f"Network sensitivity · world {seed}",
                 "Blue areas lose exchange gain; orange areas gain. Grey indicates little change. Each comparison varies one mechanism.")
