"""Export the settlement reference diets for the static food sandbox."""
from __future__ import annotations

import argparse
import json

from backend.species_catalogue import ROOT, atomic_write, load_yaml

DIRECTORY = ROOT / "backend/data/settlement_ideal_types"
OUTPUT = DIRECTORY / "profiles.json"


def profile_bytes():
    profiles = []
    ids = set()
    for path in sorted(DIRECTORY.glob("*.yaml")):
        profile = load_yaml(path.read_text(encoding="utf-8"))
        if profile["format_version"] != 1 or profile["id"] != path.stem or profile["id"] in ids:
            raise ValueError(f"Invalid profile identifier or version in {path.name}")
        if profile["reference_population"] <= 0 or profile["diet_profile"] != "reference_human":
            raise ValueError(f"Invalid reference population or diet in {path.name}")
        foods = set()
        for row in profile["food_sources"]:
            portion = row["stored_edible_g_per_person_per_day"]
            if (row["food"] in foods or row["source"] not in ("local", "catchment", "trade")
                    or not 0 <= portion["low"] <= portion["central"] <= portion["high"]):
                raise ValueError(f"Invalid food row in {path.name}: {row['food']}")
            foods.add(row["food"])
        ids.add(profile["id"])
        profiles.append(profile)
    if not profiles:
        raise ValueError("No settlement profiles found.")
    return json.dumps(profiles, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = profile_bytes()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_bytes() != data:
            parser.exit(1, "Regenerate the sandbox profiles with python -m tools.export_settlement_ideal_types\n")
    else:
        atomic_write(OUTPUT, data)
    print("Settlement sandbox profiles match the YAML.")


if __name__ == "__main__":
    main()
