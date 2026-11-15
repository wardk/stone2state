"""Audit the 25 km parent for tile-local refinement (plan phase 0).

Run ``python -m tools.audit_tile_parent`` after a world export. It reads the
compact ``output/regional_parent.json`` and writes
``output/tile_parent_audit.json``.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from backend.parent_export import parent_from_export
from backend.tile_parent_contract import audit_tile_parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, default=Path("output/regional_parent.json"))
    parser.add_argument("--output", type=Path, default=Path("output/tile_parent_audit.json"))
    args = parser.parse_args()
    data = json.loads(args.parent.read_text(encoding="utf-8"))
    audit = audit_tile_parent(parent_from_export(data))
    audit["parent"] = {"seed": data["seed"], "generator_version": data["generator_version"]}
    args.output.write_text(json.dumps(audit, indent=2), encoding="utf-8")
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
