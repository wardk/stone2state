# stone2state — Cylindrical World Simulation (working title)

An experimental Python world generator with browser-based maps and model
inspection tools. It builds physical geography, ecology, resources, and
settlement opportunities for an east–west wrapping world.

## Start locally

From the project root on Windows, with Python 3 and Node.js installed:

```powershell
py -m pip install -r requirements.txt
.\run_world.bat
```

Open `http://localhost:8000/frontend/` after generation finishes. The world
export is generated locally and is not included in Git. See
[Generate and view](#generate-and-view) for configuration, manual commands,
and the other viewers.

## Project state and next scale

The default simulation runs on 25 × 25 km cells. The physical world, resource
opportunity, sailing opportunity, population geography, and regional network
development stages are integrated at that scale. The separate network and
overseas MVP commands are comparison experiments. Map wheel zoom magnifies
the coarse result; it does not generate finer geography.

Below 25 km, **terrain, water, initial mineral soil, and potential natural
vegetation are generated on request at 1 km**, one 25 km cell at a time. Run `.\run_world.bat`, select a
25 km map cell, and choose **1 km detail**. The
[refinement inspector](frontend/refinement.html) keeps the 25 km world beside
a browsable 1 km map with terrain, water, soil, salinity, and vegetation layer options. The 5 km
aggregate remains available from the API. The [125 km regional inspector](frontend/regional.html)
joins 25 parent tiles into a 1 km map with the same layer choices. Click its map
to open a cell in the local inspector. Both inspectors draw streams with four
discharge-based line weights; these are map symbols, not measured channel widths.

The standalone [Fauna & Flora module](frontend/nature/index.html) explores a
species' modeled range across 25 km cells and a habitat's candidate community
on the stitched 1 km map. These are ecological hypotheses, not confirmed
presence or abundance. See [the module notes](docs/species_inspector.md).
Open the species catalogue editor at `/frontend/nature/editor/` on the same
local project server to review submissions and publish catalogue changes.
See the [catalogue workflow](docs/species_inspector.md#catalogue-editing).
The [production modes guide](docs/production_modes.md) connects catalogue crops to the shared rules used by the map and Production ledger.

Each 25 km cell becomes one tile of 25 × 25 cells. A tile is built from the
edges it shares with its neighbours, so adjacent tiles agree, requests in
any order return the same result, and nothing below 25 km is stored. Every
tile drains completely, and hands on exactly its parent's seasonal outflow.
Coasts, lake shores, and river mouths are resolved inside the land tiles
that border the water. See [From 25 km cells to 1 km detail](docs/regional_refinement.md)
for the design, endpoints, checks, and known limits, and the
[tile-local refinement plan](docs/tile_local_refinement_plan.md) for how it
was reached.

During overworld generation, the same shore rule counts dry 1 km cells only
in land tiles touching an ocean or lake edge or corner, regardless of drainage direction.
That fraction sets the parent cell's available food-production
area before resources, population, and settlements are estimated. Full local
terrain and water refinement remains on request.

The launcher serves `/api/tile`, `/api/tile/region`, and `/api/tile/local`;
plain `python -m http.server` cannot serve refinement requests. A world
export writes the compact `output/regional_parent.json` beside `world.json`,
so a refinement request does not rerun world generation or parse the full
export. The 25 km hydrology accounts for four seasons of rain, snow, melt,
evapotranspiration, and delayed groundwater release; the tiles conserve
those four seasonal volumes. Lake levels are spill levels, not a water
balance. Vegetation is a local potential derived from parent climate and 1 km
soil and water; resources and settlements are not refined below 25 km.
The export also includes a sparse parent river contract with directed
reach connections, discharge, lake levels, and outlets; refinement no longer
reads it.

The overworld also exports a first geographic feature catalogue and
provisional related-language names for landmasses, sheltered seas, lakes,
mountain ranges, whole rivers, and connected physical land regions. The viewer can label and
inspect these features. See [the overworld naming plan](docs/overworld_naming_plan.md)
for the current slice and the cultural-history work still needed.

A deterministic prototype that generates tectonic plates, crust, broad elevation, coarse climate, world-scale hydrology, bedrock provinces, surface parent material, and abiotic mineral soils for an east–west wrapping world. Climate includes latitude and elevation temperature effects, ocean moderation, prevailing winds, moisture transport, and orographic rainfall. Hydrology resolves depressions into single-outlet lakes, routes runoff into watersheds, and extracts stream-order-pruned major rivers as a graph. Geology groups plate boundaries into stable tectonic zones, records compact formation episodes, routes eroded sediment over the drainage graph, and derives physical soil properties without modelling ecology. The Python backend exports a static JSON model; the Canvas viewer has no dependency on generation code.

The world also has a lean sailing opportunity layer after resource potential.
It routes through ocean cells with cylindrical wrapping and estimates directional
relative difficulty from prevailing wind. Routes are computed for requested
coastal pairs; the ordinary world export contains no all-pairs routes or
directional cost grid. Run `py -m backend.sailing_diagnostics` to generate an
interactive outward, return, and wind-neutral route comparison at
`output/sailing_diagnostics/index.html`. See [the sailing layer notes](docs/sailing_layer.md)
for units, queries, and integration details.

The world also derives a versioned, species-neutral late-preindustrial population-geography layer. It preserves separate support components, mode-specific natural movement costs, stable candidate centres with explicit geographic reasons, a sparse potential-connection graph, and conserved source-cell entitlements with visible unassigned support. These are opportunities and feasibility estimates only: no settlement, road, bridge, ferry, port, or canal is silently constructed. The viewer provides population support, freshwater, wagon-cost, local and bulk catchment, and unassigned-support layers plus optional candidate-centre and connection overlays.

The regional network-development stage follows population geography. It conserves assigned support, forms bounded local clusters, selects finite exchanges over canonical connections, and exports continuous centre strength and link activity with paths and scoring causes. Its rounds seek a stable opportunity pattern, not a dated history; developed support is a bounded share of assigned support, not an observed population. `WorldConfig.network_development` controls the stage; `python -m backend.compare_network_integration` runs controlled sensitivity comparisons at the normal 320 × 200 resolution. See [the regional integration report](docs/network_integration_results.md), which records an earlier centre-selection comparison.

The settlement snapshot now distinguishes regional urban centres from local rural centres. It allocates configurable shares of the conserved source-cell population to each tier and leaves the remainder rural. Village and hamlet counts are provisional estimates per source cell, not placed sites; regional refinement will resolve their locations. The viewer distinguishes candidate sites, occupied centres, and high-activity network links. These centres have no generated dated history, folk composition, or built infrastructure. `[population]` and `[settlements]` in `world.toml` control the scenario; see [the settlement snapshot plan](docs/settlement_snapshot_plan.md).

Between the natural opportunity layers and population geography, the generator now builds a versioned provisional resource-potential layer. Its 45 normalized fields cover metals and fuels, industrial minerals, biological materials, surface water and fisheries, land opportunities, and natural transport opportunities. They describe what the physical environment could offer—not discovered reserves, extraction, production, ownership, infrastructure, prices, or demand. Mineral associations are explicit worldbuilding heuristics based on the current coarse geological model. Smooth resource-specific regional variation represents unresolved heterogeneity, while sparse exceptional formations retain stable province identity and refinement seeds for future regional or local maps. Population geography consumes this layer: it takes aquatic food from the layer's conserved edible fishing catch, fuel from `fuelwood`, inland navigability from `navigability` (above `navigable_water_threshold`, plus lakes), and harbour and estuary scores from their fields. `PopulationGeographyConfig.resource_attraction_weights` can additionally let any resource pull candidate centres towards it; it is empty by default.

The knobs that move population-geography outcomes live on `WorldConfig`: `population_geography`, the transport and fuel part of `resource_potential`, and `fishing`. Knobs that a sensitivity sweep showed to have no effect are frozen as commented module constants. To re-rank the knobs (this takes about 40 minutes with 12 workers and writes `output/sensitivity/summary.md`):

```powershell
py -m backend.sensitivity_sweep --workers 12
```

## Generate and view

### Volcanic and hydrothermal candidates

The generator now identifies candidate volcanic systems along active arcs and
rifts, then identifies possible hydrothermal complexes where heat, recharge,
and fractured rock coincide. These are static, coarse natural features rather
than eruptions or surveyed springs. In the main viewer, choose **Volcanic
systems** or **Hydrothermal hotspots** and select a cell for component values
and site explanations. Fieldbook offers the same two map layers, geological
site markers, and place search. See the [volcanism and hydrothermal plan](docs/volcanism_hydrothermal_plan.md)
for assumptions, calibration, and limitations.

### Geothermal ecology and materials

Named hydrothermal complexes with enough surrounding vegetation form the
Lithothermes candidate pool. A fixed seed chooses one connected landmass,
preferring a continent when one has viable sites, then draws a sparse subset
of possible colony sites. The Glyptoryctes foraging layer
follows those sites and nearby plant productivity. Fluor-apatite and microbial
feeding remain lore assumptions, not simulated chemical fields. The resource
catalogue includes opportunities for abandoned tower aggregate, shed plates,
and spent cocoon fibre; these are not inventories or harvests. The main viewer
and Fieldbook both show eligibility, range, selected sites, and material layers.
See the [ecology and resources plan](docs/geothermal_ecology_resources_plan.md).

### Illustrated Dracotheuthis dossier

After generation, open `/frontend/dossier/` or choose **The living sky** in the
viewer. The illustrated field guide combines the three natural-history plates
with generated giant habitat, Aeroraptor territories, collection opportunities,
and potential stranding sites. The new ecological-features stage feeds pulp,
shed keratin, and carcass salvage into resource potential; default population
support calculations remain unchanged; the three materials now contribute to
network exchange profiles and can influence link activity and centre strength.
The showcase reads the compact
`output/dracotheuthis.json` written alongside the normal export. See the
[Dracotheuthis MVP notes](docs/dracotheuthis.md) for scope and configuration.

### Fieldbook preview

Open `/frontend/fieldbook/` after generating the world. Fieldbook is the new
place-first interface: an elevation atlas with major rivers and modelled
population centres, searchable evidence layers and places, Living Sky profiles,
and a contextual model explanation. The generator writes
`output/fieldbook.json` alongside the full world export. Capacity, settlement,
and the full inspector currently open in the established viewer at the same
selected cell. The [Fieldbook plan](docs/fieldbook_frontend_plan.md) describes
the remaining migration and cutover checks.

Run commands from the project root with Python 3 and the dependencies installed:

```powershell
py -m pip install -r requirements.txt
```

If using an activated virtual environment or a system without the Windows
Python launcher, replace `py` with `python` in the commands below.

On Windows, run the included launcher from Explorer or a terminal:

```powershell
.\run_world.bat
```

It regenerates `output/world.json` and serves the project at
`http://localhost:8000/frontend/`. Press Ctrl+C in its terminal to stop the
server. Generated files under `output/` are ignored by Git; a fresh checkout
must run the generator before opening the data-driven viewers. Generator
options can be passed through, for example:

```powershell
.\run_world.bat --seed 42 --plates 30
```

The main `world.json` export stores columns with a repeated ocean value in
`sparse_cell_columns`. Their `values` follow non-ocean cells in row-major order;
`ocean_value` fills ocean cells. The viewer restores ordinary arrays on load.
`regional_parent.json` and the smaller presentation exports remain dense.

Edit `world.toml` to set the seed, world dimensions, grid dimensions,
plate count, population shares, and settlement settings. The commented
`[population]` section distinguishes overall population from urban and mapped
rural-centre shares; `[settlements]` controls site decisions. For one terminal
session, use environment variables such as `WORLD_SEED` or `WORLD_URBAN_SHARE`;
explicit generator options on the command line take precedence.
The viewer port remains `WORLD_VIEWER_PORT` in `run_world.bat`, since it belongs
to the local web server rather than world generation. Direct generator runs can
also use the file with `py -m backend.export --config world.toml`.

Enable ocean heat transport or seasonal wind diagnostics in
`[climate.ocean_currents]` and `[climate.seasonal_winds]` in `world.toml`. Both
default to off. To try both for one run, use
`.\run_world.bat --ocean-currents --seasonal-winds`. Under **Climate**, choose
**Ocean currents** for surface flow arrows and speed, or **Ocean heat
transport** for sea and coastal warming and cooling. **Seasonal winds** and
**Coastal upwelling** have a quarter selector in the map legend. Ocean heat
transport affects annual temperatures. Seasonal winds and upwelling are
diagnostics alongside the prevailing wind model.

The launcher reads `world.toml`: seed 54321, a 16000 × 10000 km world,
a 640 × 400 grid, and 80 plates. Without `--config`, `backend.export` uses
the `WorldConfig` fallback: seed 12345, an 8000 × 5000 km world, a 320 × 200
grid, and 22 plates. The viewer port defaults to 8000.

The equivalent manual commands are:

```powershell
py -m backend.export --config world.toml
py -m backend.regional_server 8000
```

### Abstract causal model explorer

Export the world-independent causal atlas without generating a world:

```powershell
py -m backend.export_model_atlas
py -m backend.regional_server 8000
```

Open `http://localhost:8000/causal-explorer/`. The standalone explorer loads
only `output/model_atlas.json`; it does not read `output/world.json` or require a
seed. Expand systems, select nodes and arrows, inspect response curves and
evidence, filter causal semantics, trace neighborhoods or directed paths, and
enable the omissions overlay to see explicitly unimplemented feedbacks.

You can also open `causal-explorer/index.html` directly from Explorer. The
export command generates `causal-explorer/model_atlas.js` from the same canonical
Python declarations so local `file://` use does not depend on browser fetch
permissions.

Open `http://localhost:8000/frontend/`. The explainability workbench keeps the
map, active evidence scale, and selected-cell explanation together. Drag to pan,
zoom around the pointer, and click a cell to inspect its summary, registered
causes, percentile, limitations, provenance, and raw exported values. Individual
model cells become discrete and gain grid boundaries automatically at inspection
zoom. Layer search and category filters keep the catalogue manageable.

When **Hydrology** is the active layer and **Major rivers** is enabled, river
centerlines become selectable. Hover identifies the nearest modeled reach;
clicking highlights its full segment, marks the selected reach and downstream
direction, and replaces the cell summary with segment metrics, causal inputs,
limitations, and raw river/reach fields. Outside that mode, rivers remain visual
context and clicks continue to select cells.

Use **Trace model** in the header to open the simulation's influence and
provenance graph without losing the selected map location. The active layer opens
its relevant subsystem when a matching atlas node exists. Selecting a node
explains the real-world analogue, implemented approximation, limitations,
incoming relationships, and source symbol.

Select **Local food support** on the map, then open a cell's **Production
ledger**. The ledger starts with the same reference human scenario and shows
land, catch, stored food, losses, nutrient ceilings, and labour. Switch to a
named production scenario to explore crop and livestock options for the tile.
Settlement details on the map show reachable support and resident population.

The Map reference and Rain-fed baseline use the same catalogue solver. The
map uses the configured map technology and assumes eligible rain-fed seed and
stock are available. Named managed practices remain ledger trials. World
generation uses Node.js to run the solver in a batch. The export includes the
production catalogue used in that run so the server and browser can reconstruct
a reference tile after catalogue edits. Regenerate the world to apply edits to
the map. The regional server uses the companion `food_inputs.json`.

Common generator options:

```powershell
py -m backend.export --seed 42 --width-km 8000 --height-km 5000 --grid-width 320 --grid-height 200 --plates 22
```

## Test

For a quick check of the export, stage declarations, coordinate mapping, and
network comparison helpers after a routine edit:

```powershell
python -m unittest tests.test_export tests.test_network_comparisons tests.test_stage_contracts.StageContractDeclarationTests tests.test_topology.CylindricalTopologyTests.test_world_coordinates_and_cell_bounds_share_one_topology -q
```

This currently runs 21 tests in a few seconds. Before treating a change to
the generated world as complete, run the full suite, which includes slower
generated-world integration tests:

```powershell
python -m unittest discover -s tests -v
```

With Node.js installed, check the frontend against a freshly generated world:

```powershell
py -m backend.export
node tests/frontend_surface_soil.cjs
node tests/check_hydrology_copy.cjs
node tests/check_secondary_river_copy.cjs
```

Generated worlds, analysis reports, the causal explorer's generated
`model_atlas.js`, and its `dist/` bundle are ignored by Git. Regenerate the
atlas with `py -m backend.export_model_atlas` before opening the standalone
explorer, including when using `file://`.

Each generation stage declares a `CONTRACT` listing the layer fields it reads
(`backend/stage_contracts.py`). `tests/test_stage_contracts.py` traces the
reads made during a real generation run and fails when a contract is out of
date. `tests/test_model_atlas.py` then checks the causal atlas against the
contracts: a stale or misplaced atlas claim fails the export, and reads the
atlas does not describe yet are listed in `backend/atlas_gaps.py`, a list that
may only shrink. When you change what a stage reads, update its contract and
then the atlas or gap list.

The tests explicitly cover wrapped distance, bounded north/south neighbors,
plate ownership and boundary influence across the seam, deterministic layer
generation, drainage invariants, stable geological identities, causal layer
independence, sediment provenance, soil physical ranges, and the absence of
unsupported marine sediment.

## Layer architecture

Generation stores a `LandscapeFoundationLayer` containing tectonics, elevation,
and bedrock, then a `SurfaceAndSoilLayer` containing surface processes and soil.
Climate, hydrology, vegetation, and resource potential retain their own results.
Their settings live in `LandscapeFoundationConfig`, `ClimateConfig`, `HydrologyConfig`, `SurfaceAndSoilConfig`, and `VegetationConfig` values inside
`WorldConfig`. `config.landscape_foundation` contains nested tectonics and elevation
settings plus bedrock settings; `config.surface_and_soil` contains sediment mobility
and soil settings. `generate_world` owns the full `WorldConfig` and passes each
generator only its settings and required upstream data. Shared inputs such as sea
level, topology, cell area, and seeds are explicit arguments. Resource potential
also receives a `ResourceNormalization` value containing upstream reference
scales and precomputed conserved fishing entitlements. Individual generators do
not receive `WorldConfig`; the public world-generation API and exported nested
configuration remain unchanged.

Each layer receives a stable seed derived from the world seed and
its layer identity, so adding random draws to one layer does not reshuffle another.
`backend.landscape_foundation` composes tectonics, elevation, and bedrock before
climate or hydrology runs. After hydrology, `backend.surface_and_soil` adds
erosion, sediment transport, deposition, parent material, and mineral soil.
The persistent results are `World.landscape_foundation` and
`World.surface_and_soil`; convenient `World.tectonics`, `World.elevation`,
`World.bedrock`, `World.surface`, and `World.soil` access their components.
The viewer groups bedrock and slope under **Landscape foundation**, with later
sediment and mineral-soil diagnostics under **Surface & soil**. Both causal
inspectors group tectonics, elevation, and bedrock under **Landscape foundation**,
and surface processes and soil under **Surface & soil**, preserving existing
node identifiers. Surface-process explanations refer to the post-hydrology
calculations; these do not change the generated elevation or feed back into
runoff. Soil statistics exclude ocean no-soil sentinels. Diagnostic maps expose
erosion, incoming sediment, deposition, coarse fragments, pH, permeability,
water storage, persistent waterlogging, salinity, seasonal flood exposure,
erosion risk, and physical carbon-storage capacity.
Ocean–ocean convergence is asymmetric: the subducting side forms a trench while
separated volcanic peaks form an island chain offset onto the overriding plate.
Arc height, offset, width, and island spacing are controlled by `ElevationConfig`.
Along each oceanic arc, activity varies smoothly over several peak spacings.
Individual peak heights and sizes vary within those stretches, leaving submerged
seamounts and long ocean gaps between island clusters. The arc offset also varies
slowly, keeping the islands connected to the tectonic margin without a uniform
parallel necklace. This elevation change is included in generator version `0.15.1`.

Plate ownership uses gently warped Voronoi domains. One continuous, seed-dependent
coordinate field is shared by plate assignment, geological province placement,
boundary directions, and island-chain placement. The warp wraps east–west and
fixes the north/south edges; it does not add cell-scale noise. Whole plates still
have one crust type, and the existing geological and elevation rules remain in
place. Curved boundaries can change interaction type along a plate pair as their
local orientation changes relative to plate movement.

Set `plate_warp_strength` in `[world]` in `world.toml`, or pass
`--plate-warp-strength`, to control curvature (default `0.18`, range `0`–`0.25`).
Zero gives unwarped nearest-seed ownership. Version `0.15.0` changes generated
geography, so existing exports must be regenerated to display it. The coastline
renderer and regional refinement rules are unchanged. Compare diagnostic maps
with `python -m backend.compare_plate_warp`; output goes to `output/plate_warp/`.

The exported JSON records the generator version, full nested configuration, and
derived layer seeds. It also includes a versioned `model_atlas` catalog whose
nodes and typed relations drive the browser diagram and explanations. Source
locations are resolved from Python symbols during export instead of storing
line numbers that can silently drift. Per-cell fields are stored as equal-length arrays under
`cell_columns`; index `y * grid_width + x` addresses a cell in every array without
repeating field names for every grid position. Existing conveniences such as `world.plates`,
`world.elevation_m`, and `world.get_elevation(...)` remain available.

Climate can be queried through `world.get_temperature(...)`,
`world.get_precipitation(...)`, `world.get_prevailing_wind(...)`, and
`world.get_climate_summary(...)`. The browser provides temperature and
precipitation layers plus an optional prevailing-wind overlay.
Ocean precipitation remains part of the moisture model, but submarine relief
does not create orographic rainfall. Ocean cells use marine climate labels and
a separate precipitation palette rather than land aridity classifications.

Hydrology can be queried through `world.get_watershed(...)`,
`world.get_downstream(...)`, `world.get_river(...)`, and
`world.get_hydrology_summary(...)`. Raster fields retain filled elevation, lake
depth, routing, flow accumulation, annual and quarterly discharge, flow-regime
indices, and watershed ownership. Major rivers expose stable nodes and directed
segments. Mutually exclusive secondary reaches, hydrology-owned floodplains and
seasonal aquatic area-time, and routed land-to-ocean estuaries are physical
sub-grid proxies, not surveyed channel banks, flood polygons, or salinity
contours. The browser adds diagnostic layers for all three habitats.

Geology can be queried through `world.get_bedrock(...)` and
`world.get_geology_summary(...)`; mineral soil is available through
`world.get_soil(...)`. Stable tectonic-zone and bedrock-province objects carry
the causal identity and compact history, while raster fields carry lithology,
physical rock properties, erosion, sediment flux, deposition, and parent
material. Ocean cells retain submerged bedrock: the generator does not invent
marine sediment without a depositional history.

Soil derives depth, mineral texture, pH, base saturation, nutrient supply,
permeability, available water capacity, drainage, waterlogging, salinity,
erosion risk, and physical carbon-storage capacity from bedrock, climate,
terrain, and coarse hydrology. Carbon-storage capacity is not stored carbon;
vegetation, organic horizons, ecology feedback, and soil-adjusted runoff remain
outside this layer. The browser exposes bedrock, parent-material, soil-class,
soil-depth, mineral-fertility, and drainage views with cell-level explanations.
Geomorphic floodplain fraction blends only the affected sub-grid share toward
alluvial texture, reduced coarse fragments, and depositional depth; it no longer
applies an alluvial end member to the whole cell. Seasonal flood exposure is
retained separately from persistent soil waterlogging and enters agriculture as
cell-area-year overlap in the wet-ground land-capability partition. This allows
terrestrial production and temporary inundation to coexist annually without
subtracting the entire geomorphic floodplain.

Vegetation derives potential growing season, plant-available moisture and
nutrients, productivity, growth-form cover, standing biomass, flammability, and
broad potential biomes from climate, hydrology, elevation, and mineral soil.
It represents natural vegetation before human land use and does not feed back
into soil, runoff, erosion, or climate during initial generation. Query it with
`world.get_vegetation(...)` or `world.get_biome(...)`; the browser exposes
potential-biome and productivity views with cell-level explanations.

Resource potential is generated after food-production opportunity and before population geography, which reads it. Query one field with `world.get_resource_potential(x_km, y_km, resource_id)` to receive the canonical value, metadata, strongest broad contributors and limitations, a natural-accessibility summary, nearby exceptional formation influences, provisional status, and omissions. The JSON export stores one `resource_potential_<id>` column per canonical field plus definition metadata and exceptional-formation records. Fisheries reuse the conserved aquatic entitlement mechanism; arable and orchard summaries reuse the existing land-capability and food-yield results. The viewer omits those two food-derived summaries from its grouped resource selector; meadow/hay and perennial/vineyard opportunities remain available there. The arable and orchard fields remain available through the API and export. The viewer also provides one normalized legend and a compact inspector section.

Food-production potential is generated deterministically after vegetation for
grain, pulses, roots, fruit, and managed leafy browse/forage. Each cell is also
partitioned into non-overlapping cultivable-field, wet-ground, marginal-upland,
orchard-ground, and unusable fractions from slope, soil depth, coarse fragments,
waterlogging, salinity, and erosion risk. The fractions cover the whole cell and
sum to one; ocean is entirely unusable. Each gross yield
in `kg/ha/year` is its provisional configured reference yield multiplied by
the minimum of temperature, growing-season, vegetation-moisture, mineral-soil
nutrient, slope, waterlogging, and salinity suitability. Every response and
the limiting factor are retained and exported. This layer is independent of
species and does not interpret natural vegetation biomass as crop yield. Query
one cell with `world.get_food_production_potential(...)`; its response includes
the capability fractions alongside the per-compatible-hectare potentials.

The carrying-capacity engine also has a provisional canonical fixture catalog
covering nine food categories, five plant-production systems, one explicit
browse-to-meat conversion pathway, harefolk, pigfolk, goatfolk, catfolk,
otterfolk, nine
land-allocation scenarios, and two
preindustrial technology packages. The pure evaluator reports structured food
mass losses, compatible and allocated land area, species-usable nutrients,
binding nutrient capacities, and labor. Grain and pulses use cultivable fields,
roots can also use wet ground, fruit uses orchard ground, and browse uses
marginal upland. Standalone grain, pulse, root, fruit, and browse strategies make
those environmental niches directly comparable; the mixed fixtures remain
available for compositional nutrition checks.
Browse-fed pastoral meat converts leafy biomass into terrestrial meat at a
provisional 7% output-mass fraction before carcass, processing, and storage
losses. The conversion input and loss remain explicit in every production
breakdown, making Catfolk viable without presenting livestock as an efficient
source of population calories.
These fixtures exercise model behavior and are not yet calibrated setting facts;
query a generated cell directly with:

```python
result = world.estimate_carrying_capacity(
    x_km=4200,
    y_km=3100,
    species_id="species.harefolk",
    scenario_id="scenario.mixed_fields",
    technology_id="technology.baseline",
)
```

To inspect whether species and scenario outcomes remain meaningfully diverse
across the generated world, export one wide CSV row per arable cell:

```powershell
py -m backend.analyze_outcomes --output output/arable_outcomes.csv
```

The default run evaluates all five species, nine scenarios, and two technology
packages. Alongside every population, density, limiting-nutrient, and warning
outcome, the CSV includes the best scenario per species and best
species/scenario combination per technology, including tie counts and the
fractional lead over the runner-up. A cell is considered arable when it is land
and at least one implemented production system has both positive potential yield
and compatible area.
Repeat `--species`, `--scenario`, or `--technology` to export a subset; grid and
seed arguments mirror the world generator.

Summarize the resulting wide CSV with pandas:

```powershell
py -m backend.explore_outcomes output/arable_outcomes.csv
```

This writes compact outcome distributions, scenario winner frequencies,
species/scenario winner frequencies, pairwise response-crossing comparisons,
biome-specific results, yield-limiting-factor frequencies, and a short Markdown
summary to `output/outcome_analysis/`. Winner statistics exclude cells where the
best capacity is zero, preventing infeasible ties from masquerading as diversity.
`winner_diversity.csv` reports concentration (HHI), normalized entropy, effective
winner count, top-choice share, and median lead over the runner-up.

The land-capability increment adds five diagnostic reports:

- `land_capability_summary.csv` checks class extent, coverage, and dominance.
- `production_system_land_summary.csv` separates compatible area, productive
  area, per-compatible-hectare yield, and area-adjusted yield.
- `scenario_tradeoffs.csv` keeps geographic coverage, nutritional viability,
  allocated land, population density, and labor per person as separate outcomes.
- `winner_environment_profiles.csv` reports standardized environmental and
  land-class differences for each winner's cells.
- `winner_geography.csv` compares neighboring-cell agreement with the agreement
  expected from global winner frequencies, exposing spatially coherent niches.

Pairwise `response_crosses` values, environmental winner profiles, and positive
spatial-coherence lift are the primary evidence for real specialization. Winner
shares remain diagnostic signals rather than balancing targets.

The result includes fractional and whole-person capacity, density, limiting
nutrients, per-system production and loss breakdowns, labor diagnostics, omitted
constraints, and structured warnings.

## Settlement resource ledger

Production scenarios now support explicit allocations within each mutually
exclusive land class through `land_class_allocation_fraction`. Fields, wet
ground, upland, and orchard ground have independent 100% budgets, and unused
area remains visible. The legacy flat allocation field is accepted only as a
compatibility contract for external callers.

`world.get_resource_ledger(...)` produces an immutable, species-independent
annual ledger. Every flow identifies its source cell or aquatic stock, resource
domain, land class, production system, explicit period, physical area, gross
input and output, conversion/processing/storage losses, labor, technology
modifiers, environmental responses, and limiting factors. Lake and near-shore
ocean stocks are calculated from physical water area and divided among adjacent
land cells by shared shoreline length, so a stock is never duplicated for each
neighbor.

Evaluate a caller-selected composition without changing the production
portfolio:

```python
ledger = world.get_resource_ledger(
    x_km=4200,
    y_km=3100,
    scenario_id="scenario.mixed_fields_browse_and_meat",
    technology_id="technology.baseline",
)
result = world.evaluate_settlement(
    x_km=4200,
    y_km=3100,
    population_mix={
        "species.harefolk": 0.64,
        "species.goatfolk": 0.16,
        "species.catfolk": 0.20,
    },
    scenario_id="scenario.mixed_fields_browse_and_meat",
    technology_id="technology.baseline",
)
```

The deterministic allocator maximizes settlement size while preserving those
shares, subject to a provisional 2,000-hour annual labor capacity per supported
person. A deterministic secondary objective then minimizes active production
labor and unnecessary food allocation without changing the population maximum.
Unallocated output is treated as production potential that can be left idle;
the result retains both active and full-portfolio labor. It reports per-folk
food allocation and usable nutrients, binding
nutrient/food/resource constraints, unused food, land, and aquatic production,
named losses, labor, warnings, and omitted constraints. Use
`backend.settlement.composition_frontier` to compare any explicit sequence of
pure and mixed compositions against the exact same ledger.

Major and secondary directed reaches, seasonal floodplain area-time, and
estuaries add conserved fish alongside lake and near-shore coastal fishing.
Each stock derives catch from an extensive physical habitat quantity and is
divided among eligible access cells rather than copied. Estuary allocation is
subtracted from the receiving coastal cell before general coastal production.
All thresholds use fixed physical units; quarterly flow is a climatological
proxy and does not represent event floods, groundwater, snowmelt, tides,
bathymetry, exact channel geometry, or dynamic fish populations.
The shipped secondary, floodplain, and estuary eligibility thresholds are
calibrated above the brief's mechanism-test candidates because those candidates
classified 77%, 36%, and 3.5% of default-world land cells respectively.

The browser exposes the same calculation under **Settlement ledger**. Select
a terrestrial map cell, open the panel, set the production scenario and
technology, and enter folk percentages totaling 100%. The panel shows supported
population by folk, binding constraints, food allocation and leftovers,
terrestrial and aquatic flows, named losses, unused land, and labor.

Export the expanded composition-frontier evaluation:

```powershell
py -m backend.analyze_settlements
```

The default output is `output/settlement_outcomes.csv`. It evaluates the mixed
fields/browse/pastoral-meat portfolio under baseline and improved-preindustrial
technology. Ten default mixes independently vary Goatfolk and Catfolk shares,
including pure Harefolk and Catfolk endpoints. Each row includes active labor,
potential full-portfolio labor, available labor, and labor-capacity utilization.
Use `--positive-only` for viable rows only, disable
fishing with `--no-fishing`, or supply custom mixes in
`LABEL=species:share,...` form:

```powershell
py -m backend.analyze_settlements `
  --mix hare_cat=species.harefolk:0.8,species.catfolk:0.2 `
  --mix three_folk=species.harefolk:0.5,species.goatfolk:0.3,species.catfolk:0.2 `
  --scenario scenario.mixed_fields_browse_and_meat `
  --technology technology.baseline `
  --output output/settlement_outcomes.csv
```
