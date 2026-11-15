"""Find 5 x 5 parent-cell blocks for a small, illustrative species atlas."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from scipy.ndimage import uniform_filter

from backend.parent_export import parent_from_export


def score_blocks(parent):
    c = parent.vegetation_refinement
    s = parent.soil_refinement
    h = parent.hydrology
    elev = parent.elevation.elevation_m
    land = h.surface_class_code == 2
    temp, rain = c.annual_temperature_c, c.annual_precipitation_mm
    slope = s.slope_m_per_km
    nutrient = s.mineral_nutrient_supply
    wet = s.waterlogging_fraction
    carbonate = s.carbonate_fraction
    discharge = h.discharge_m3_s
    # Each score is a count of plausible parent environments in a 125 km square.
    river = land & (temp >= 2) & (temp <= 18) & (rain >= 400) & (rain <= 1700) & (elev >= 0) & (elev <= 400) & (slope < 20) & (discharge > 1)
    bog = land & (temp >= -8) & (temp <= 13) & (rain >= 550) & (rain <= 2500) & (nutrient < .42) & (wet > .15) & (slope < 25)
    alpine = land & (temp >= -10) & (temp <= 12) & (rain >= 500) & (rain <= 2500) & (elev >= 1200) & (elev <= 3400) & (slope >= 15) & (carbonate > .35)
    montane = land & (temp >= -6) & (temp <= 10) & (rain >= 500) & (rain <= 2100) & (elev >= 600) & (elev <= 2600) & (slope >= 12) & (nutrient >= .15)
    return {k: uniform_filter(v.astype(float), size=5, mode='nearest') * 25 for k, v in {'river': river, 'bog': bog, 'alpine': alpine, 'montane': montane}.items()}


def main():
    parent = parent_from_export(json.loads(Path('output/regional_parent.json').read_text(encoding='utf-8')))
    scores = score_blocks(parent)
    for name, values in scores.items():
        candidates = np.argsort(values.ravel())[::-1]
        selected = []
        for flat in candidates:
            y, x = np.unravel_index(flat, values.shape)
            if x < 3 or y < 3 or x >= values.shape[1] - 3 or y >= values.shape[0] - 3:
                continue
            if any(abs(x - px) < 12 and abs(y - py) < 12 for px, py, _ in selected):
                continue
            selected.append((int(x), int(y), round(float(values[y, x]), 1)))
            if len(selected) == 12:
                break
        print(name, selected)


if __name__ == '__main__':
    main()
