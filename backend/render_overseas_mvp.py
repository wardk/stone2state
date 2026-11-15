"""Optional static contact sheet for the overseas experiment."""
from __future__ import annotations

from pathlib import Path

import numpy as np


def render_overseas(result, path):
    from PIL import Image, ImageDraw, ImageFont

    def font(size):
        try:
            return ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", size)
        except OSError:
            return ImageFont.load_default(size=size)

    width, height = 760, 475
    image = Image.new("RGB", (width * 2 + 72, height * 2 + 340), "#101a23")
    draw = ImageDraw.Draw(image)
    draw.text((27, 16), f"Overseas resource opportunity · world {result['world_seed']}", fill="#e7edf2", font=font(26))
    draw.text((27, 57), "Same physical support and regional network; overseas routes serve resources missing from selected regional partners.",
              fill="#b9ccd4", font=font(16))
    owners = np.asarray(result["owners"]).reshape(result["grid_height"], result["grid_width"])
    surface = np.asarray(result["surface"]).reshape(owners.shape)
    assigned = np.asarray(result["assigned_fraction"]).reshape(owners.shape)
    regional = np.asarray(result["regional_occupation"])
    overseas = np.asarray(result["overseas_occupation"])
    uplift = overseas - regional
    panels = [
        ("Regional occupation", "0–80% occupation proxy", regional, .8, False),
        ("With overseas opportunities", "Same occupation scale", overseas, .8, False),
        ("Added overseas opportunity", "0–12 percentage points", uplift, .12, False),
        ("Potential sea routes", "Cyan sea route · magenta supplier · white buyer", uplift, .12, True),
    ]
    for panel_index, (title, caption, values, scale, show_routes) in enumerate(panels):
        x0 = 24 + (panel_index % 2) * (width + 24)
        y0 = 96 + (panel_index // 2) * (height + 70)
        draw.text((x0, y0), title, fill="#e7edf2", font=font(20))
        y0 += 28
        rgb = np.empty((*owners.shape, 3), dtype=np.uint8)
        rgb[:] = [65, 75, 78]
        valid = (surface == 2) & (owners >= 0)
        t = np.clip(values[owners[valid]] / scale, 0, 1)[:, None]
        colour = np.array([54, 83, 103]) + t * np.array([193, 105, -53])
        alpha = (.38 + .45 * assigned[valid])[:, None]
        rgb[valid] = (colour * alpha + np.array([24, 39, 51]) * (1 - alpha)).astype(np.uint8)
        rgb[surface == 0] = [16, 47, 67]
        rgb[surface == 1] = [36, 86, 107]
        panel = Image.fromarray(rgb).resize((width, height), Image.Resampling.NEAREST)
        brush = ImageDraw.Draw(panel)
        if show_routes:
            for deal in result["deals"]:
                segment, last = [], None
                for x, y in deal["path"]:
                    point = ((x + .5) / result["grid_width"] * width,
                             (y + .5) / result["grid_height"] * height)
                    if last is not None and abs(point[0] - last[0]) > width / 2:
                        if len(segment) > 1:
                            brush.line(segment, fill="#70deeb", width=2)
                        segment = []
                    segment.append(point)
                    last = point
                if len(segment) > 1:
                    brush.line(segment, fill="#70deeb", width=2)
                for key, colour in (("buyer_gateway", "#ffffff"), ("supplier_gateway", "#ef8fba")):
                    centre = result["candidates"][deal[key]]
                    x = centre["x"] / result["width_km"] * width
                    y = centre["y"] / result["height_km"] * height
                    brush.ellipse((x-4, y-4, x+4, y+4), fill=colour, outline="#10212a")
        else:
            for i, centre in enumerate(result["candidates"]):
                x = centre["x"] / result["width_km"] * width
                y = centre["y"] / result["height_km"] * height
                t = min(1, max(0, values[i] / scale))
                colour = tuple(int(c) for c in np.array([54, 83, 103]) + t * np.array([193, 105, -53]))
                brush.ellipse((x-2.5, y-2.5, x+2.5, y+2.5), fill=colour, outline="#10212a")
        image.paste(panel, (x0, y0))
        draw.text((x0, y0 + height + 7), caption, fill="#b9ccd4", font=font(15))
    footer = image.height - 70
    draw.text((25, footer),
              f"{result['metrics']['selected_overseas_deals']} selected opportunities · "
              f"{result['metrics']['supplier_weaker_than_half_buyer']} weaker suppliers · "
              f"{result['metrics']['additional_occupation_percent']:.1f}% additional occupation proxy",
              fill="#e7edf2", font=font(18))
    draw.text((25, footer + 29), "Opportunity only: no actual extraction, trade, shipping service or constructed port is simulated.",
              fill="#b9ccd4", font=font(15))
    image.save(Path(path))
