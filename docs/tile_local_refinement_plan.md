# Tile-local refinement: edges first, terrain from water

Status: 2026-11-11. All six phases are done (see their results below).
Tile-local refinement is the only refinement in the project; the earlier
water-first preview was removed in the cut-over. The current design is
summarised in [regional_refinement.md](regional_refinement.md); this
document records how it was reached. The faint tile-boundary pattern in flat
country was accepted for now.

## Goal

Resolve any 25 km parent cell to 1 km elevation and hydrology on demand, so
that the result is

- **lazy**: only requested tiles are computed, and nothing below 25 km is
  precomputed or must be stored;
- **deterministic**: a tile is a pure function of the world seed, its address,
  and parent facts no more than two parent cells away;
- **consistent**: neighbouring tiles agree on their shared edge, and every
  tile agrees with the parent's drainage graph, water levels, and seasonal
  flows, by construction instead of by validation.

The 5 km layer becomes an aggregated view of 1 km tiles, not a simulated
level of its own.

## Why the current approach stalls

1. The two scales are built in opposite orders. The 25 km world derives water
   from terrain (`backend/hydrology.py`: priority flood, eight-neighbour
   routing). The 5 km child fits terrain around water it did not produce
   (`backend/regional_water_plan.py`, `backend/regional_drainage.py`).
2. Correctness is checked after generation. Grade conflicts, cut budgets,
   accounting-only routes, and `incomplete` statuses are the visible result.
   All twelve regions of the [fixed sample](5km_water_sample_review.md) are
   still `incomplete`.
3. `build_regional_water_plan` solves water levels over the whole child
   network, so one tile is not a function of its own surroundings.

## Design

### Parent contract (25 km)

Each parent cell exposes, in addition to its existing fields:

| Fact | Meaning |
| --- | --- |
| Water level `W` | Level of the cell's drainage node. Strictly lower than every upstream neighbour's `W` outside lakes; equal within one lake; sea level in ocean. |
| Receiver | The existing downstream cell, lake, ocean, or enclosed-basin terminal. |
| Seasonal outflow | The four seasonal volumes leaving the cell, unrounded. |
| Relief envelope | How far terrain may rise above `W` inside the tile, and a landform class that parametrises the interior. |

`W` starts from the existing filled elevation. One pass from outlets upstream
enforces a minimum drop per link outside lakes and records how far each cell
was raised. Parent elevation stops being a centre anchor that children must
hit; it becomes an input to the relief envelope.

### Shared geometry: corners, then edges

- **Corner** `(cx, cy)`: one terrain height, a function of the corner id, the
  seed, and the four adjacent parents.
- **Edge**: 25 one-kilometre segments between two corners, a function of the
  edge id, the seed, its two corners, and its two parents. Each segment
  carries a terrain height. The profile stays above the **outlet level** of
  both parents, so cells beside it can always drain to their own tile's
  outlet and the edge is a divide except at its portal. An edge that touches
  an ocean or lake parent is open water at that body's level.
- **Portal**: where a parent drainage link crosses an edge. It names one pair
  of facing 1 km cells, at a hashed position away from the corners. Its water
  level lies strictly between the two parents' `W`. It carries the upstream
  parent's four seasonal outflows. The edge profile dips to the portal. A
  diagonal parent link passes through a corner instead and joins the two
  diagonally facing corner cells.
- **Mouth**: a link from land into an ocean or lake parent. It ends at the
  body's level; the land tile chooses where on its own shore.

Both neighbours read the same corner, edge, and portal records, so agreement
across an edge, including the east–west seam, needs no halo and no
comparison step.

### Tile interior (25 × 25 cells at 1 km)

1. **Target terrain.** Blend the four edge profiles into an interior surface
   and add tile-seeded detail that vanishes at the border.
2. **Trunk.** Route each inlet portal to the outlet portal over hashed cell
   costs, merging at confluences. The trunk water follows the target terrain,
   a little incised, and falls strictly from each inlet level to the outlet
   level. Terrain within a few kilometres is drawn down towards the trunk as
   a valley, except close to the border.
3. **Drainage tree.** Run a priority flood over that terrain, seeded from the
   trunk, with the tile edges closed. Every dry cell then drains to its
   steepest lower neighbour; cycles cannot occur; filled hollows become pond
   or wetland candidates.
4. **Final terrain.** Channel beds sit below their water level. Every other
   cell is at least a minimum rise above its receiver.
5. **Budget.** Split the parent's local seasonal runoff over the cells with
   weights that sum to one, then accumulate down the tree. The outlet portal
   then carries exactly the parent's outflow.

The blending and valley-shaping constants are provisional; the invariants
in "Verification" are not.

### Tile kinds

| Kind | Rule that keeps it solvable from its edges |
| --- | --- |
| Inland river | As above. |
| Headwater | No inlet portals; the trunk starts at a hashed interior cell. |
| Lake and ocean | Entirely water at the body's level. Nothing to solve. |
| Shore (coast or lakeside) | Open-water edge towards the water parent; shoreline inside the land tile; a trunk that drains to the body ends at the shore. A lake's exit tile starts its trunk at the lake outlet on that edge. |
| Beside water | A tile that borders a body it does not drain to keeps that body behind the shared edge, which acts as a rim. A lake's outlet crosses the rim at its own segment. |
| Enclosed basin | Not built. A terminal sink cell would replace the outlet portal; no such parent exists in the seed-54321 world. |

### Views and serving

- `/api/tile` returns one 1 km tile. A small in-memory cache is optional and
  disposable.
- The 5 km view aggregates 5 × 5 blocks of 1 km cells. A 3 × 3 parent block
  is 5,625 cells.
- Tiles are keyed by parent fingerprint, tile address, and a refinement rule
  version.

## Phases

### 0. Parent audit and contract

- Add the `W` pass and the relief envelope to the compact parent export.
- Report on the seed-54321 world: links with zero drop outside lakes, total
  and maximum raising, diagonal links, pairs of diagonal links that cross at
  one corner, and cells where inflow plus local runoff does not equal outflow.
- Decide the diagonal rule (see "Open decisions").

**Gate:** `W` strictly drops along every non-lake link; every land cell has a
receiver or an explicit terminal; seasonal budgets close per cell.

#### Phase 0 results

Implemented in `backend/tile_parent_contract.py`, with
`tests/test_tile_parent_contract.py`. Reproduce the audit with
`python -m tools.audit_tile_parent`; it writes the ignored
`output/tile_parent_audit.json`.

One change from the plan: `W`, relief, and tile kind are **derived when the
parent is loaded**, not stored in `regional_parent.json`. They are a pure
function of fields already in that file, take about a second to compute, and
cannot go stale against it.

The gate passes on the existing seed-54321, 640 × 400 export (generator
0.18.0), which was not regenerated for this audit.

| Question | Result |
| --- | --- |
| Land cells and links | 88,916 land cells (7,068 of them lake), 81,984 links after contracting each lake to one node. |
| Receivers | Every land cell has one. No cycles, no terminal sinks. |
| Links with no drop | 223, of which 136 are lake exits: every lake's exit cell is filled to the lake level. No link runs uphill. |
| Raising at 0.02 m/km | 392 non-lake cells and all 136 lakes; at most 1.9 m. No link fails the minimum drop afterwards. |
| Raising at other gradients | Maximum 0.5 m at 0.005, 1.0 m at 0.01, 7.3 m at 0.05, 19.1 m at 0.1 m/km. |
| Diagonal links | 33,463, or 41% of all links. No corner carries two crossing links. |
| Diagonal links into ocean | 3,921; for 2,024 of them the cell has no orthogonal ocean neighbour, so the river can only reach the sea through the corner. |
| Diagonal links across a lake's corner | 3 links pass between two diagonally joined cells of one lake. |
| Inlets per cell | Up to 6; 1,958 cells have three or more. |
| Seasonal budget | Closes at every land cell and season; largest relative residual 6 × 10⁻¹⁶. |
| Tile kinds | 51,816 river, 24,332 headwater, 5,700 coast, 7,068 lake, 0 terminal. |
| Relief envelope | Median 23 m, 90th percentile 178 m; 10% of land sits at the 5 m floor. Provisional. |

What this settles and raises:

- **Minimum drop:** 0.02 m/km is kept. It moves water levels by less than
  2 m anywhere.
- **Diagonals:** corner portals are the normal case, not an exception, and
  need no parent rerouting in this world. Phase 1 must treat them as first
  class.
- **Enclosed basins:** both spill, as lakes 94 and 115, so this world has no
  terminal tile. That tile kind can wait until a water balance exists.
- **New for phase 4:** river mouths that reach the sea only through a corner
  (2,024). The three links that cross a lake's diagonal connection turned
  out harmless; see the phase 1 results.
- **Lake 115** covers 1,585 parent cells; lake tiles that are entirely open
  water must be cheap.

### 1. Corners, edges, portals

- New module `backend/tile_refinement.py` with pure functions for the three
  records.
- Tests: both parents of an edge obtain identical records; the seam wraps;
  portal levels lie strictly between the parents' `W`; every parent link has
  exactly one portal.

**Gate:** all of the above on the full parent grid, as a scan of edges only.

#### Phase 1 results

Implemented in `backend/tile_refinement.py` (`TileParent`, with `corner`,
`edge`, `link`, and `tile_interface`), with `tests/test_tile_refinement.py`.
Reproduce the scan with `python -m tools.scan_tile_skeleton`; it writes the
ignored `output/tile_skeleton_scan.json`.

Two design changes were made while building it, both reflected in "Design"
above:

- **Edges are bounded by outlet levels, not by `W`.** Holding an edge above
  both parents' `W` would have put a ridge with a water gap across every
  tile boundary on a plain slope. Bounding it by the level at which each
  parent leaves its tile keeps the edge a divide without that sawtooth.
- **Lake tiles are entirely water, like ocean tiles.** Shores of both live
  in the neighbouring land tiles. This gives one rule for every water body
  and makes the 7,068 lake tiles free.

The gate passes on the seed-54321 parent. The scan builds every record that
touches land in about 27 seconds.

| Check | Result |
| --- | --- |
| Links | 81,984: 71,265 river, 10,583 mouths, 136 lake outlets. Every one is carried by exactly its own edge or corner record. |
| River portal levels | All strictly between the two parents' `W`. |
| Corners | 87,802 built; 33,463 carry a diagonal link; none carry two. |
| Edges | 157,651 divides (42,345 with a portal), 11,714 open water, 376 on the world's north or south boundary. |
| Edge heights | None below its bound; all finite. |
| Water conflicts | No corner or edge touches two different water bodies. No river link passes a corner that touches open water. |
| Lake joined only through a corner | 19 corners. |
| Steepest step between neighbouring edge segments | 206 m over 1 km. |

Notes for later phases:

- The three links flagged in phase 0 as crossing a lake's diagonal
  connection are lake outlets, so they sit at the lake level and conflict
  with nothing.
- The 19 corners where a lake is connected only diagonally are open water at
  the corner point; phase 4 must decide whether the two shore tiles beside
  them leave a strait.
- Edge detail and valley shape near portals use provisional constants; phase
  2 will show whether a 206 m step is a cliff worth keeping.

### 2. Inland river and headwater interiors

- Implement the five interior steps.
- Scan a fixed sample of about 2,000 inland tiles and record the invariants,
  time per tile, and how much terrain the flood filled.
- Render a contact sheet of adjacent tiles to judge grid artefacts.

**Gate:** zero invariant failures in the sample; a decision on whether
edge-aligned divides are acceptable or need the fallback below.

#### Phase 2 results

Implemented in `backend/tile_interior.py` (`generate_tile`, `validate_tile`,
`tile_quality`), with `tests/test_tile_interior.py`. Reproduce with
`python -m tools.scan_tile_interiors`; it writes the ignored
`output/tile_interior_scan.json` and the contact sheet below.

**The invariant half of the gate passes.** Of the 76,148 river and headwater
parents, 2,000 inland tiles were sampled in a fixed hashed order:

| Check | Result |
| --- | --- |
| Cells without a receiver, or not reaching the outlet | 0 |
| Drainage level not falling along a receiver link | 0 |
| Trunk beds not below their water; dry cells not banked above it | 0 |
| Inlets entering above their portal level; outlet level mismatch | 0 |
| Outlet seasonal volumes differing from the parent's outflow | 0 |
| Time per tile | about 17 ms |

How far the flood had to move the target terrain:

| Measure | Median | 90th percentile | 99th percentile |
| --- | ---: | ---: | ---: |
| Share of a tile's cells raised by more than 1 m | 3% | 12% | 37% |
| Mean raise over a tile | 0.1 m | 1.1 m | 7.3 m |
| Largest raise in a tile | 3.7 m | 31 m | 84 m |

**The visual half is not settled.** The sheet shows six 4 × 4 parent blocks
(100 km on a side) from flat to mountainous. No tile boundaries are drawn.

![Six blocks of inland tiles](tile_interior_contact_sheet.png)

- In hilly and mountainous country (lower row) the tiles join without an
  obvious grid, and rivers meander across boundaries.
- In flat country (upper row) a faint lattice remains: straight ridges or
  troughs a few metres high along tile boundaries. The shading exaggerates
  them, but they are real.
- Measured over 40 blocks, the height step between neighbouring cells across
  a tile boundary is 1.6 m at the median against 1.1 m inside tiles, 13 m
  against 10 m at the 90th percentile, and 66 m against 29 m at the 99th.
- Minor streams often run in straight lines, because the terrain between
  trunks is smooth.

What the prototype changed in the design, all reflected above:

- The first version produced dead-straight rivers, flat-topped tiles, and
  cliffs along borders. Three changes removed most of that: trunk water now
  follows the terrain instead of falling evenly; the valley is a drawdown
  that fades with distance instead of a fixed slope; and the edge blend
  follows each edge even where edges disagree at a corner.
- Edges and corners carry almost no clearance above their bound. A 1 m
  clearance drew a levee along every boundary.
- A tile depends on parent facts up to two parent cells away, not one: the
  relief envelope of a neighbour reads that neighbour's own neighbours.

Known weak points for later tuning: the relief envelope formula, the size of
the worst fills (a few tiles are raised by tens of metres on average), and
straight minor streams.

### 3. Serving and views

- `/api/tile`, the 5 km aggregation, and a switch in the three-scale
  inspector between the current and the new source.
- Re-run the twelve fixed regions on the new source for comparison.

**Gate:** overlapping and reordered requests return identical bytes.

#### Phase 3 results

Implemented in `backend/tile_views.py` (`TileSource`) and
`backend/regional_server.py`, with `tests/test_tile_views.py`.

| Endpoint | Returns |
| --- | --- |
| `/api/tile?x=&y=` (25 km cell) | One tile as compact arrays: ground, trunk water, receivers, discharge, its inlets and outlet, and its invariant checks. |
| `/api/tile/region?x=&y=` (25 km cell) | The 3 × 3 parent block as 15 × 15 cells of 5 km, each aggregated from 5 × 5 one-kilometre cells. |
| `/api/tile/local?x=&y=` (5 km cell) | A 15 × 15 window of 1 km cells around that 5 km cell. |

The two window endpoints use the cell layout the inspector already draws.
Open `/frontend/refinement.html` and set **Source** to **Tile-local (new)**,
or add `source=tile` to the address. The established preview stays the
default and is unchanged.

The 5 km view is derived, never simulated. A 5 km cell takes the mean
ground of its dry 1 km cells, the largest flow among them, and points to
the 5 km cell that flow enters next, across tile boundaries where needed.

The gate passes: tests request every tile forwards from one source and
backwards from a second source with a two-tile cache and compare the encoded
bytes; overlapping 5 km and 1 km windows agree cell for cell, including
across the seam.

Tile status on the seed-54321 world:

| Parents | Count | Status today |
| --- | ---: | --- |
| Ocean and lake | 174,152 | Served as entirely water. |
| Inland land | 70,068 | Generated; 86% of land parents. |
| Shore land | 11,780 | Reported as pending and drawn grey until phase 4. |

The twelve fixed review regions were chosen for lakes, basins, and river
mouths, so each still contains at least one pending shore tile. The tiles
that do generate in them (41 across the twelve) have no invariant failures.
Reproduce with `python -m tools.compare_tile_regions --coverage`.

Found while checking in the browser:

- **The server can silently read rounded values.** It falls back to
  `world.json` whenever `regional_parent.json` is older, and `world.json`
  holds rounded display values, against which no seasonal budget closes. On
  a copied checkout the two files can carry timestamps in the wrong order.
  Tile responses now state which file they were built from, and the
  inspector warns when it is the rounded one. A fresh export writes the
  files in the right order.
- A three-parent region takes well under a second on the new source. The
  established preview took several seconds for the same request, because it
  first solves water levels for the whole world.

### 4. Lakes, coasts, enclosed basins

- One tile kind at a time, each with a compact fixture and a sample scan.

**Gate:** every lake cell connects to its body at one level; every sea cell
connects to an open-water edge; no tile kind falls back to "unresolved".

#### Phase 4 results

`backend/tile_interior.py` now generates every land tile; the shore cases
are covered in `tests/test_tile_interior.py` by a coast, an island, a corner
mouth, a lakeside tile, a lake's exit tile, and a tile beside water it does
not drain to.

How water leaves a land tile:

- **Portal:** through one outlet cell, as in phase 2. A river that reaches a
  water body only through a corner ends at that corner cell, at the body's
  level.
- **Shore:** into an ocean or lake the tile borders and drains to. The body
  reaches 1 to 10 km into the tile from the shared edge. Inlets are routed to
  the nearest open water, land within 5 km slopes down to the shoreline, and
  the open water receives exactly the parent's outflow.

Where a shoreline meets a land neighbour, its reach is hashed from the edge
the two tiles share, so both draw the bay to the same depth. Where two shore
sides of one tile meet, the reach is long, which rounds off the staircase of
25 km cells.

The gate passes. Sampled in a fixed hashed order, with every invariant
checked, including that open water sits at its body's level and joins the
edge it came from:

| Group | Parents in the world | Sampled | Failures |
| --- | ---: | ---: | ---: |
| Inland | 70,068 | 2,000 | 0 |
| Shore (drains into a body it borders) | 8,044 | 2,000 | 0 |
| Corner mouth | 2,539 | 2,000 | 0 |
| Beside water (does not drain to it) | 1,197 | 1,197 | 0 |

A shore tile is 19% open water at the median and 43% at the 90th
percentile. All twelve fixed review regions are now complete with no
failures. No land parent is left unresolved; the phase 3 status table above
predates this. A tile takes about 9 ms.

![Coasts and lake shores](tile_shore_contact_sheet.png)

Upper row: ocean coasts, flat to mountainous. Lower row: lake shores.

What changed in earlier phases as a result:

- **Shared edges no longer dip towards a water or portal corner.** That cap
  used the relief envelope, which is small on a plateau that ends at the
  sea, and forced whole edges down to sea level. The edge now simply runs
  between its corners, and the valley around an edge portal is wide enough
  to climb to them. The skeleton rule version is `tile-skeleton-2`; the
  phase 1 scan still passes.
- **The largest single steps grew.** Across the 40 inland blocks the 99th
  percentile step between neighbouring cells is now 79 m across tile edges
  and 39 m inside tiles, against 66 m and 29 m before.

Known limits:

- **Straight shores beside water a tile does not drain to.** For the 1,197
  such tiles the shoreline is the tile edge itself, with a low rim. The lower
  left panel shows a lake where this applies to every neighbour. Letting
  the water in would make some land drain to a body the parent says it does
  not drain to; it is the same trade as open decision 2.
- **Coasts can only retreat into land tiles.** Ocean and lake parents are
  entirely water, so land never extends past a 25 km cell boundary.
- **A lake joined only through a corner** (19 corners) is joined by two
  diagonally touching water cells, not by a strait.
- **Lake area** at 1 km is the lake parents plus the shore water in their
  neighbours, so it is larger than the parent's lake area.

### 5. Cut-over

- Point the viewers at the new source and retire `regional_water_plan.py`,
  `regional_drainage.py`, `regional_rivers.py`, `local_refinement.py`, and
  the terrain half of `regional_refinement.py`, with their tests.
- Rewrite `docs/regional_refinement.md` around the new contract and mark the
  older 5 km plans historical.

#### Phase 5 results

- **Server.** `backend/regional_server.py` serves only the overview and the
  three tile endpoints. `/api/region` and `/api/local` are gone. Tile
  responses now also carry a fingerprint of the parent facts.
- **Viewers.** The three-scale inspector reads the tile endpoints only; its
  source switch is removed. The main viewer has one entry, **5 km and 1 km
  detail**. The standalone `region.html` and `local.html` pages were removed.
- **Removed modules.** `regional_water_plan.py`, `regional_drainage.py`,
  `regional_rivers.py`, `local_refinement.py`, and `regional_refinement.py`,
  about 2,750 lines, with their four test modules and
  `tools/audit_5km_water_sample.py`.
- **Kept.** `parent_from_export` and `parent_fingerprint` moved to
  `backend/parent_export.py`. `backend/river_contract.py` stays because the
  world export still writes it. `tools/review_5km_water.py` stays because it
  selects the twelve review regions.
- **Tests.** `tests/test_parent_export.py` replaces the export and server
  tests that lived in the removed modules. It also generates a small world,
  exports it, and checks that every parent resolves with no invariant
  failure. The suite has 352 tests.
- **Documents.** `regional_refinement.md` was rewritten around the new
  contract, the four documents of the earlier approach carry a historical
  note, and the README's project-state section was rewritten.

Not done in the cut-over: the world export still writes the parent river
contract and the fields only the earlier preview read. Removing them would
change the export format.

## Verification

Invariants that must hold for every generated tile, checked in tests and
never downgraded to a status:

- every non-water cell has exactly one receiver inside the tile or is the
  outlet; the tree is acyclic;
- water level never rises along a receiver link;
- beds lie below water; dry cells lie above their receiver;
- outlet seasonal volumes equal inlet volumes plus the parent's local runoff,
  within a stated floating-point tolerance;
- the tile depends on no parent fact more than two parent cells away, shown
  by regenerating it after changing an unrelated distant parent cell.

## Open decisions

1. **Diagonal parent links.** They cross at a corner. Recommended: a corner
   portal joining the two diagonally facing 1 km cells. Phase 0 found that
   41% of links are diagonal and none cross, which supports this. The
   alternative, four-neighbour routing at 25 km, is simpler but changes the
   generated world.
2. **Edge-aligned divides.** Only portals carry water across tile edges.
   Phase 2 shows a faint grid in flat country and none in relief. To be
   decided from the contact sheet. If it is not acceptable, the fallback is paired
   minor portals: hashed small crossings whose flow is added to one tile and
   subtracted from the other, which keeps tiles local but makes the tile
   budget differ from the parent's by a recorded amount.
3. **Minimum drop.** Settled by phase 0 at 0.02 m/km.

## Not covered

- Closed basins without a spill (a land parent with no receiver): none exist
  in the seed-54321 world, so that tile kind is not built. The views report
  such a parent as not generated.
- Closed-basin and lake water balance: lake levels remain spill levels.
- Soil, vegetation, resources, and settlement placement below 25 km.
- Finer climate than the parent's four seasonal volumes.
- Sub-grid proxies at 25 km (secondary reaches, floodplain fractions) stay
  until the 1 km result can replace them.
