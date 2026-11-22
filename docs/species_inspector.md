# Fauna & Flora module

Open `frontend/nature/` through the central module navigation in the world
atlas. The module owns its catalogue UI, range model, world map, and stitched
1 km habitat map. The world inspector no longer loads the species catalogue.

**Species range** shades each 25 km cell as suitable inside a modeled range,
suitable outside it, in a reached region without cell-level suitability, or
neither. **Habitat community** uses `/api/tile/mosaic` for the stitched map and
`/api/tile/local` for a selected 1 km cell. It combines local soil and
vegetation with parent climate. Only candidates whose modeled range reaches
the parent region are listed. Both views show hypotheses, not confirmed
presence, abundance, or occurrence probability.

The habitat map now renders one combined landscape: biome colour and tree
cover over shaded 1 km elevation, with ocean, lakes, and discharge-weighted
streams. The species picker uses a single scrolling pane.
Both 125 km maps draw connected streams as smoothed paths with four
discharge-weighted widths. Each continuous path receives one subtle casing
and one colour stroke, avoiding rounded marks at every 1 km segment.
The world locator supports 1×–32× zoom with buttons; click to choose the
centre parent cell, or drag the zoomed locator to pan. The outlined 5 × 5
parent-cell window is the stitched habitat view.

The module keeps the existing 16 potential natural vegetation biomes as its
parent categories. It derives a descriptive
subtype and possible habitat patches from the cell's floodplain, salinity,
waterlogging, elevation, slope, and water-access fields. These are coarse
descriptions, not additional area-conserving biome rasters. A 25 km cell can
contain several habitats; the inspector does not claim their exact locations.
The subtype describes the physical habitat; it does not establish species presence.

The module reads the generated `backend/data/species_catalog.json`. The
initial [approved YAML catalogue](../backend/data/species_catalog.yaml)
rebuilds the same 464 records in the same order, including their dispersal
classes.

The first screen uses annual mean temperature, annual
precipitation, full seasonal temperature range, rainfall seasonality, and
coarse aquatic access. It ranks survivors by climate response and broad
vegetation cover/productivity. The score is a relative sorting aid, **not** a
probability, abundance, or assertion that a species lives in the cell. A
record's elevation, slope, moisture, fertility, geology, and food/host needs
are shown as unresolved flags where relevant; local habitat pockets and prey
are not yet modeled. Aquatic candidates are screened for water access, but
marine versus freshwater specialization is not yet resolved.

The workbook's `Realm_ID` is retained in the source catalogue but ignored by
the range model. The exported terrain-sensitive geographic regions (or an
entire landmass for small islands) are the biogeographic units. Marine water
uses existing sea partitions where available, otherwise 1,000 km ocean
sectors; lakes remain separate. Adjacent regions on the same surface connect.
A one-cell strait links its two land shores at a greater dispersal cost.

Each species gets one deterministic origin, chosen among regions with sampled
habitat candidates. It then reaches adjacent suitable regions within its
`Dispersal_Class` budget: `LOCAL` one region edge, `REGIONAL` two, `WIDE`
four. A narrow sea crossing costs three. The exporter assigns provisional
guild defaults and a few explicit flying-species overrides. These assumptions
are in `tools/export_species_catalog.py` and can be revised per species.
The same world seed and species ID produce the same origin regardless of
catalogue order. The range is a coarse geographic hypothesis, not a claim of
colonization history. Region sampling may miss small suitable pockets.

The range map keeps climate suitability visible even when a species is outside
its generated range. The habitat community shows only in-range candidates and
flags unresolved local requirements.

The catalogue is currently an authored reference. It does not replace the
existing Dracotheuthis ecological features or the folk species used by the
carrying-capacity model.

## Catalogue editing

The regular project viewer server also serves the editor. With an existing
world export, start or restart the server from the repository root.

```powershell
python -m backend.regional_server 8000
```

Open [the editor on port 8000](http://localhost:8000/frontend/nature/editor/),
or use the port printed by your launcher. The editor API requires the project
server and access from the same computer. For an editor-only launch, use
`python -m backend.species_editor --open` on port 8018.

**Open submission** accepts contributor YAML from the Inbox or an archived submission.
It merges by stable ID and saves the result to
`output/species_catalog.draft.yaml`. Use the column sets in the matrix to
compare species and edit short fields. **Terrestrial** opens the land-matrix
records and their climate, terrain, and soil columns. **Marine** opens marine
records with water-specific fields. **Minerals** opens resource records.
Select a cell and press Enter or
double-click to edit. Arrow keys move between cells. Use Shift with the arrow
keys to select a block for copying, or paste a rectangular block from Excel
starting at the selected cell. Numeric fields accept decimal commas and points.

**Open record** opens the detail panel. The **Habitat** tab shows all ranges
in one table. Lore and review notes open in a text dialog. **Source evidence**
opens read-only and provides **Edit raw values** for corrections. Use **Save
draft** to keep edits and **Validate** to check them without saving. The dependency graph follows a
dependent to its targets and shows incoming links when you open a host.
Structured groups, thresholds, and product assignments remain authoring data
for future model integration. The existing viewer compatibility fields retain
legacy warnings and display values.

**Changed fields only** filters the current column set. Select a changed cell
to compare its approved and draft values and restore the approved value.
The record panel’s **Compare** tab also shows authored differences and the
proposed viewer JSON. **Build
preview** writes `output/species_catalog.preview.json` and opens Fauna & Flora
with the current `output/world.json` when you follow the preview link. Select
the reviewed records and publish them as one batch. If a new dependency
references another new record, select both together. Other draft edits remain
in the draft file. Commit or revert the approved YAML and generated JSON
together to version the release.

For direct edits to approved YAML, rebuild and verify the generated file.

```powershell
python tools/export_species_catalog.py
python tools/export_species_catalog.py --check
```

Catalogue format version 1 uses the [contributor record fields](species_contributor_format.md)
plus the viewer inclusion switch `runtime`, explicit `dispersal_class`, and a
`legacy` mapping for existing compatibility fields. Viewer-enabled species
need all supported land habitat ranges, a viewer guild, and localized name,
role, and lore. The viewer uses Dutch text when supplied, with English as the
fallback. The order of the approved `species` list controls generated order.
Marine and mineral authoring data stay in YAML until their models support them.

### Import a species matrix workbook

Convert both matrix sheets to a contributor draft, then open that
file in the editor. Run this command from the repository root on Windows.

```powershell
python tools/import_species_matrix.py 'path/to/species_matrix.xlsx' 'output/species_draft.yaml'
```

If Excel has the workbook open and the importer reports a sharing error, close
it before reading the file.
Workbook-only values such as the marine hydrodynamics index and the land
edibility ratings appear under source evidence. Review competition weights and
resource tags by field before publishing.
