# From 25 km cells to 1 km detail

The world is simulated on 25 × 25 km cells. Below that, terrain, water, mineral
soil, and potential natural vegetation are
**generated on request, one 25 km cell at a time**, as a tile of 25 × 25
cells at 1 km. During overworld generation, a small exception counts dry cells
in shore masks so food production uses the same land area as local shores. No
full local tile is generated or stored for this count. The 5 km view is an
aggregate of the 1 km cells, not a simulation of its own.

This document describes the current design. How it was reached, with the
measurements behind each choice, is in the
[tile-local refinement plan](tile_local_refinement_plan.md). The earlier
water-first 5 km preview was removed; its documents are kept as history (see
the end of this page). What should carry over to refining other layers is in
[Lessons for refining other layers](refinement_lessons.md).

## Try it

Run `.\run_world.bat`, select a 25 km cell in the viewer, and choose
**1 km detail**, or open `/frontend/refinement.html` directly. The inspector
shows the 25 km world and a 15 × 15 window of 1 km cells, with one shared
selection. The local map switches between terrain, water, surface material,
mineral-soil, salinity, and natural-vegetation layers. The local map labels the visible categories or
sampled values in place, and draws elevation contours at intervals suited to
the local relief. The 5 km aggregate remains an API view.

The launcher is required: plain `python -m http.server` cannot serve the
refinement endpoints.

## What a tile guarantees

A tile is a pure function of the world seed, its address, and parent facts
no more than two parent cells away. From that follow the three properties
the earlier approach could not combine:

- **Lazy.** Only requested tiles are computed. A tile takes about 10 ms.
- **Deterministic.** Requests in any order return identical bytes.
- **Consistent.** Neighbouring tiles agree on their shared edge, and each
  tile agrees with the parent's drainage graph and seasonal flows.

Consistency is built in, not checked afterwards. For every tile:

- every cell has one receiver and reaches the place where water leaves the
  tile; there are no cycles;
- the drainage level falls along every link;
- river beds lie below their water, and dry cells beside water stand above
  it;
- the tile hands on exactly the parent's four seasonal outflow volumes.

## Parent contract

`backend/tile_parent_contract.py` derives three facts per parent cell from
the existing 25 km hydrology. It changes no generated world value.

| Fact | Meaning |
| --- | --- |
| Water level | Starts from the depression-filled elevation and is raised just enough to drop at least 0.02 m/km along every drainage link. One level per lake; sea level in ocean. |
| Relief envelope | A provisional measure of how far terrain rises above that level inside the tile. |
| Tile kind | Ocean, lake, coast, headwater, river, or terminal. |

`backend/parent_export.py` adapts `output/regional_parent.json` into the
object these modules read. Use that file, not `world.json`: the full export
holds rounded display values, against which seasonal budgets do not close.
The server reports which file it read.

## Shared records: corners, edges, links

`backend/tile_refinement.py` fixes everything two or more tiles share before
any interior exists. Both neighbours read the same record, so they agree
without a halo.

- **Corner:** one terrain height, touched by up to four parents.
- **Edge:** 25 one-kilometre segments between two corners. Its heights stay
  above the level at which each of its two parents hands on its water, so
  cells beside it can drain inside their own tile.
- **Link:** one parent drainage link. An orthogonal link crosses its edge at
  one hashed segment (a portal), at a level strictly between the two parents'
  water levels. A diagonal link passes through the corner. A link into an
  ocean or lake ends at that body's level.

Ocean and lake parents are entirely water. Every edge or corner that touches
one is open water at its level.
At a diagonal river mouth, the opposite land tile keeps its rounded open-water
corner and routes its river to a land-water cell edge inside that tile. At a
diagonal lake outlet, lake water reaches into the receiving tile and the river
starts at the inner shore. The parent link and seasonal volume are preserved.

## Tile interior

`backend/tile_interior.py` builds a land tile from its four edges, four
corners, inlets, and outlet:

1. **Target terrain.** The edge profiles are blended into a surface, with
   tile-seeded detail that vanishes at the border.
2. **Trunk.** Each inlet is routed to where water leaves the tile. Its water
   follows the terrain, slightly incised, and falls strictly from the inlet
   level. Nearby terrain is drawn down into a valley.
3. **Drainage tree.** A priority flood from the trunk, with the tile's edges
   closed, raises every hollow until it drains. Away from the actual portals,
   a gradually fading route cost favours interior drainage. The flood's
   downhill receiver tree is retained.
4. **Final terrain.** Beds are set below their water.
5. **Budget.** The parent's local seasonal runoff is split evenly over the
   625 cells and accumulated down the tree.

On inland tiles, a small route penalty near closed borders keeps minor runoff
from following a low edge profile for kilometres. It fades inward and is zero
on the trunk and at the real inlet and outlet cells. This changes the local
drainage tree without adding a uniform rim to the terrain. The shared links
and seasonal volumes are unchanged; some local ground is raised by the flood
to maintain downhill drainage.

The parent river leaves a tile in one of two ways:

| Way | When | What happens |
| --- | --- | --- |
| Portal | The tile drains to a land neighbour. | One outlet cell on an edge or at a corner. |
| Shore | The tile drains to an ocean or lake it borders or touches at a corner. | The shoreline lies inside it; rivers end where they meet the water. Neighbouring shore tiles derive the depth of a bay from their shared edge, so their shorelines meet. |

Shore water also reaches into land tiles that drain elsewhere. Shared corner
endpoints round the shore into diagonally touching land tiles. Those water
cells use the adjoining body's level but do not become a new outlet for the
parent river unless the parent link enters or leaves that body. A lake outlet
joins the land trunk at a recorded edge of its water mask, instead of clearing
a dry channel across the lake. The local and regional map APIs expose that
contact so the flow line starts at the shoreline.

## Shore area in the overworld

The overworld food layer calls the edge and shore-mask rules for land tiles
touching an ocean or lake across an edge or corner, regardless of their drainage outlet. It
counts their dry 1 km cells and stores that count divided by 625 as
`shore_dry_land_fraction`. Ocean and lake parents have zero dry fraction;
inland land parents have one. This fraction multiplies the parent
cell's cultivable, wet-ground, upland, and orchard areas. The food systems'
yield per hectare is unchanged. Resources, population support, and settlement
placement then use the revised parent food potential.

The count does not run local elevation, drainage, soil, or vegetation. A
requested local tile uses the same shore mask, so its dry-cell count agrees
with the parent fraction. The fraction and rule version are exported in
`world.json`; `regional_parent.json` keeps the exact fraction for local
requests. The 25 km physical layers and their edge contracts are unchanged.

On the 640 × 400 seed-280880 world, 11,648 water-adjacent land parents use this
count. Relative to the prior drainage-gated shoreline rule, 3,984 parent dry
fractions change and total dry area falls by 68,168 km² (0.135% of the former
dry area). The shore-mask count takes about 4.3 seconds when run on the saved
parent export; the full food stage takes about 6 seconds in a 62.7-second
generation run.
Compared with assigning
all coarse land cells a full land area, productive area falls by 2.43% and a
conservative terrestrial food-support proxy falls by 2.72% worldwide. These
are global totals; individual shore parents can change much more. Run
`python -m tools.report_shore_food_effect` to reproduce the comparison under
the current configuration. The proxy holds yields and food-use assumptions
fixed, so it does not recreate the former settlement network.

## Endpoints

Served by `python -m backend.regional_server`; views are built in
`backend/tile_views.py`.

| Endpoint | Returns |
| --- | --- |
| `/api/refinement/overview` | The small 25 km raster the inspector draws. |
| `/api/tile?x=&y=` (25 km cell) | One tile as compact arrays: ground, water, receivers, discharge, inlets and outlet, and its invariant checks. |
| `/api/tile/region?x=&y=` (25 km cell) | The 3 × 3 parent block as 15 × 15 cells of 5 km. |
| `/api/tile/local?x=&y=` (5 km cell) | A 15 × 15 window of 1 km cells, including each stream cell's downstream 1 km coordinate. |

A 5 km cell takes the mean ground of its dry 1 km cells and the largest
flow among them, and points to the 5 km cell that flow enters next. It is
shown as open water when at least half of its 25 cells are.

The inspector's water layer connects stream cells along those receiver links
and places arrowheads in the downstream direction. A selected stream cell also
shows the coordinate it flows to. Links can cross a tile portal or end in open
shore water.

Every response carries the rule versions, a fingerprint of the parent
facts, and the parent file it was built from.

## First mineral-soil tile layer

`backend/tile_soil.py` now derives mineral soil for generated land tiles from
their 1 km terrain and streams, plus 25 km bedrock, rainfall, and soil-depth
guidance. The compact `regional_parent.json` carries those added parent
fields. `/api/tile` includes a `soil` object with parent material, soil class,
depth, texture, coarse fragments, pH, mineral nutrients, permeability, water
capacity, waterlogging, and salinity. Open-water cells within a shore tile have no
terrestrial soil. Older parent files without these fields still serve terrain
and water but omit soil.

Broad rainfall, slope, and depth guidance is interpolated across parent
centres. Bedrock type remains a parent-cell identity. The 1 km volcanic
deposit boundary interpolates volcanic bedrock coverage between parent
centres, with small variation from world coordinates that wraps east to west.
Calcareous soil uses the same contact refinement, based on the carbonate-rich
parent cells. Stream deposits and local salinity still determine soil class
where their rules take precedence.
Local slope and stream deposition still determine where volcanic material
is visible at the surface. The 25 km model continues to own
long-distance sediment supply. These soil rules are provisional. The inspector
shows their 1 km result; the 5 km aggregate has no soil fields yet.

Local salinity uses the overworld's salinity index as the mean across dry cells
of the parent. A continuous field interpolates between parent-cell centres;
its control values are adjusted so tile averages recover the parent values.
Within a tile, aridity, slow drainage, low ground, 1 km flow concentration, and
nearby freshwater flow add smaller local differences. A bounded interior
adjustment preserves each parent mean while matching values at shared tile
edges. It is an index fitted
to the parent, not a conserved physical salt mass. Older parent files without
the salinity column still serve local soil with zero salinity; re-export to see
the refined field.

Local mineral nutrients interpolate the overworld index across parent-cell
centres, with matching values on shared dry tile edges. The 1 km pattern uses
bedrock base cations and clay yield, temperature-dependent leaching, a
volcanic-deposit contribution, and local deposition. These local differences
taper over the last 5 km approaching each tile edge. The interior is adjusted
toward the parent mean, with some deviation possible when values reach zero or
one. The overworld food target remains authoritative.
Older parent files without the nutrient anchor use the local equation alone.

Stream deposits gradually change soil depth, texture, and nutrient supply with
distance from the channel and local slope. Stronger channels can influence a
wider corridor. Surface material and soil class retain categorical labels.
Soil texture blends sand, silt, and clay fractions from neighboring bedrock
types, with world-coordinate variation shaping the contacts before stream
deposition and local slope modify the blend.

Local waterlogging now uses the parent's seasonal rainfall pattern, the 1 km
drainage tree, nearby stream corridors, slope, and soil permeability. The
overworld waterlogging index is interpolated across parent-cell centres, with
local differences from drainage tapering toward shared dry tile edges. This
keeps parent-tile boundaries from imposing abrupt changes in waterlogging
stress on vegetation. Local convergence still places wetter patches. The
dry-cell mean can differ from the parent index near zero or one. Older parent
files without the waterlogging anchor use the local equation alone.

## First natural-vegetation tile layer

`backend/tile_vegetation.py` applies the existing potential-vegetation rules
to each generated 1 km tile. Parent annual temperature, seasonal temperature
range, and precipitation are interpolated across parent centres. Local relief
adjusts annual temperature using the parent climate lapse rate. The dry-cell
mean is fitted to the parent temperature while adjoining tiles share a
temperature at their boundary. The 1 km mineral soil and narrow stream
corridors supply local moisture and nutrients. World-addressed smooth variation
keeps request order irrelevant.
Open-water cells have the `open_water` biome and zero land cover and productivity.

`/api/tile` includes arrays for biome, potential plant growth, cover, moisture,
biomass, and flammability. The inspector shows biome, plant growth, and tree
cover and lists selected-cell cover fractions. The 5 km aggregate has no
vegetation fields yet. This is potential natural vegetation: it does not place
species, model fire or human clearing, or change the 25 km vegetation layer.
The local vegetation equations now use the local soil salinity field.
Older parent exports without vegetation inputs omit the layer.

## Checking it

| Command | What it checks |
| --- | --- |
| `python -m tools.audit_tile_parent` | The parent graph: receivers, drops, diagonal links, seasonal budgets. |
| `python -m tools.scan_tile_skeleton` | Every shared corner, edge, and link that touches land. |
| `python -m tools.scan_tile_interiors` | Up to 2,000 tiles per group against every invariant, and two contact sheets. |
| `python -m tools.compare_tile_regions --coverage` | The twelve fixed review regions and the world's tiles by group. |

All four read `output/regional_parent.json` and write ignored files under
`output/`. On the seed-54321, 640 × 400 world, 7,197 sampled tiles and all
twelve review regions have no invariant failures. The tests add a small
freshly generated world in which every parent resolves.

## Known limits

- **Tile boundaries are divides.** Only portals carry water across, so minor
  streams never cross a 25 km boundary. In flat country a faint lattice of
  ridges a few metres high follows the boundaries.
- **Coasts and lake shores can only retreat into land tiles**, because ocean
  and lake parents are entirely water. Lakes therefore come out somewhat
  larger than the parent's lake area.
- **Two water bodies at one corner** meet within a single 1 km cell. That
  corner cell is assigned to one body; each shared edge is still wet away
  from the corner.
- **Lake levels are spill levels**, not the result of a water balance.
- **Closed basins without a spill** have no tile kind yet. None exist in the
  current world.
- **Shaping constants are provisional**: the relief envelope, valley and
  shore shapes, and channel depth.
- **Soil and vegetation refinement are initial 1 km tile outputs.** The
  inspector displays them, but the 5 km aggregate has neither layer. Resources
  and settlements stay at 25 km.

## Earlier approach

Until November 2026 a water-first 5 km preview solved river levels over the
whole world and fitted 5 km terrain around them, with a 1 km layer on top.
It could not combine lazy generation with consistency, and every review
region stayed `incomplete`. Its modules, viewers, and tests were removed in
the cut-over. These documents describe it and are kept as history:

- [Complete 5 km elevation and hydrology refinement](5km_water_elevation_refinement_plan.md)
- [Pragmatic 5 km water features](5km_pragmatic_water_features_plan.md)
- [Focused 5 km water review](5km_water_sample_review.md)
- [Water-first regional plan](regional_water_first_plan.md)

The sparse parent river contract (`backend/river_contract.py`) is still
built and exported with the world, but refinement no longer reads it.
