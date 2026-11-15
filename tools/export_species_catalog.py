"""Export the authored species workbook to a small, runtime-readable catalogue."""
from __future__ import annotations

import json
from pathlib import Path

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "creative_input/Worldbuilding Database_ Procedurele Fauna & Flora (v1.1).xlsx"
TARGET = ROOT / "backend/data/species_catalog.json"


def main() -> None:
    workbook = load_workbook(SOURCE, read_only=False, data_only=True)
    rows = list(workbook["01_Species_Matrix"].values)
    headers = rows[1]
    species = [dict(zip(headers, row)) for row in rows[2:] if isinstance(row[0], str) and row[0].strip()]
    ids = [item["Species_ID"] for item in species]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate Species_ID in workbook")
    for item in species:
        if any(item[key] is None for key in headers):
            raise ValueError(f"Incomplete record: {item['Species_ID']}")
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(json.dumps({"source": SOURCE.name, "species": species}, ensure_ascii=False,
                                 separators=(",", ":")), encoding="utf-8")
    print(f"Exported {len(species)} species to {TARGET}")


if __name__ == "__main__":
    main()
