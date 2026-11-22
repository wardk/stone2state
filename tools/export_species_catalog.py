"""Validate the approved YAML and regenerate the Fauna & Flora JSON."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.species_catalogue import APPROVED, RUNTIME, atomic_write, load_yaml, require_valid, runtime_bytes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalogue", type=Path, default=APPROVED)
    parser.add_argument("--output", type=Path, default=RUNTIME)
    parser.add_argument("--check", action="store_true", help="Check that the existing JSON is current.")
    args = parser.parse_args()
    try:
        if args.catalogue.resolve() == args.output.resolve():
            raise ValueError("The input and output paths must differ.")
        catalogue = load_yaml(args.catalogue.read_text(encoding="utf-8-sig"))
        require_valid(catalogue)
        data = runtime_bytes(catalogue)
        if args.check:
            if not args.output.exists() or args.output.read_bytes() != data:
                raise ValueError("Generated JSON is out of date. Run the exporter to rebuild it.")
            print("Runtime JSON matches the approved YAML.")
        else:
            atomic_write(args.output, data)
            print(f"Exported {sum(bool(item.get('runtime')) for item in catalogue['species'])} species to {args.output}")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
