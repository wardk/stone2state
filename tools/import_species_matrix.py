"""Convert the B004-01 land and marine matrices into a contributor YAML draft."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from openpyxl import load_workbook

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.species_catalogue import CODE, LEGACY_FIELDS, METRICS, dump_yaml

MATRICES = ("01_Species_Matrix", "01_Marine_Species_Matrix")
MARINE_RANGES = {
    "sea_surface_temperature_c": ("SST", ("min", "opt", "max")),
    "water_temperature_seasonal_range_c": ("T_seas", ("min", "max")),
    "seawater_practical_salinity": ("Sal", ("min", "opt", "max")),
    "seabed_elevation_m": ("Depth", ("min", "max")),
}
LAND_RANGES = {key: (prefix, bounds) for key, (prefix, bounds, _, _) in METRICS.items() if prefix}


def species_entry(row, marine):
    def take(field):
        try:
            return row.pop(field)
        except KeyError as error:
            raise ValueError(f"Missing workbook field {field}.") from error

    entry = {"id": take("Species_ID"), "name": {"nl": take("Name_Common")}}
    if entry["id"].startswith("MN_") and not marine:
        entry["source_values"] = row
        return entry

    entry.update(role={"nl": take("Archetype_Role")}, lore={"nl": take("Lore_Notes")},
                 guild=take("Guild_ID"), competition_weight=take("Comp_Weight"))
    realms = take("Realm_ID").split("|")
    ranges = []
    for metric, (prefix, bounds) in (MARINE_RANGES if marine else LAND_RANGES).items():
        # Deep-water SST workarounds and seasonal water calibration are source evidence.
        if metric == "water_temperature_seasonal_range_c":
            continue
        if metric == "sea_surface_temperature_c" and row.get("SST_Min") == -15:
            continue
        ranges.append({"metric": metric, **{bound: take(f"{prefix}_{bound.title()}") for bound in bounds}})
    entry["habitat"] = {"realms": realms, "ranges": ranges}
    if marine:
        entry["aquaculture_tier"] = take("Aquaculture_Tier")
    else:
        entry["domestication_tier"] = take("Domestication_Tier")
        entry["legacy"] = {key: take(key) for key in LEGACY_FIELDS}
    entry["source_values"] = row
    return entry


def workbook_submission(path):
    result = {"format_version": 1, "submission": {"title": "B004-01 matrix review", "source": path.name},
              "species": [], "resources": []}
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in MATRICES:
            if sheet not in workbook:
                raise ValueError(f"Missing matrix tab {sheet}.")
            rows = workbook[sheet].values
            headers = next(rows)
            if headers[0] != "Species_ID" or len(set(headers)) != len(headers):
                raise ValueError(f"Invalid or duplicate column headings in {sheet}.")
            for number, cells in enumerate(rows, start=2):
                ident = cells[0]
                if ident is None:
                    continue
                if not isinstance(ident, str) or not CODE.fullmatch(ident):
                    raise ValueError(f"{sheet} row {number} has an invalid Species_ID.")
                record = species_entry(dict(zip(headers, cells)), sheet == MATRICES[1])
                record["source_record"] = f"B004-01 · {sheet} · {ident}"
                group = "resources" if ident.startswith("MN_") else "species"
                result[group].append(record)
    finally:
        workbook.close()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("draft", type=Path, help="YAML submission to open in the editor.")
    args = parser.parse_args()
    try:
        if args.draft.suffix.lower() not in {".yaml", ".yml"}:
            raise ValueError("Use a .yaml or .yml output file.")
        data = dump_yaml(workbook_submission(args.workbook))
        with args.draft.open("xb") as stream:
            stream.write(data)
    except FileExistsError:
        parser.exit(1, f"Draft already exists at {args.draft}.\n")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Wrote contributor draft to {args.draft}")


if __name__ == "__main__":
    main()
