# Water-first regional refinement plan

> **Historical.** This describes the water-first 5 km preview that was removed
> in November 2026. The current design is in
> [regional_refinement.md](regional_refinement.md). Modules, endpoints, viewers,
> and commands named below no longer exist.

## Implementation status

The major-river physical preview described here is active through
`backend/regional_water_plan.py` and `generate_region`. Shared parent crossings,
a child graph, network-wide water levels, connected-ocean classification,
named-lake footprints, terrain around channels, cache invalidation, and viewer
fields are implemented. Parent hydrology now seeds its ocean only from
below-sea-level cells connected to a polar marine boundary. The regenerated
640 × 400, seed-54321 physical world has 3,878 planned parent reaches and no
missing, uphill, fixed-level, marine re-emergence, or disconnected parent-ocean
edges. Its named lakes have no disconnected parent components. Enclosed low
basins have IDs, spill elevations, and outlets in the parent export. They use
the existing spill-level lake treatment with an explicit provisional status;
a water balance could revise their final water level and extent.

The remaining work is finer path choice than direct centre-to-centre routing,
quantitative lake and wetland shoreline calibration, local tributaries and
runoff, and a 5 km water budget. The status of each water graph and regional
terrain request is reported explicitly rather than treating these future
steps as complete.

## Goal and scope

Generate deterministic 5 km elevation, coast, lake, wetland, and major-river
geometry from the established 25 km world. The parent river graph, basin
outlets, discharge at parent links, named-lake levels, and sea level remain
authoritative. A parent elevation is a coarse point sample and terrain guide,
not a mandatory height for a riverbed or every part of its parent cell.

The first release covers the physical preview and the parent's major rivers.
It does not claim to solve local tributaries, runoff, flood frequency, sediment,
or a 5 km water budget. These omissions must remain visible in the result.

**Acceptance condition:** every parent major-river link has a connected child
path or an explicit, actionable infeasibility report. Every accepted child
edge has a feasible non-rising water surface; lake and connected-ocean reaches
may be flat. Adjacent regional requests produce identical overlapping cells,
crossings, and water-body identities, including across the cylindrical seam.

## Model decisions

### Keep separate concepts separate

Store at least these distinct values at each relevant child location:

- `terrain_elevation_m`: actual ground or bed height after refinement.
- `water_surface_elevation_m`: water level when wet; absent when dry.
- `water_kind`: dry land, river, named lake, unnamed inland water, wetland,
  estuary, or connected ocean. A provisional or unresolved kind is explicit.
- `marine_connected`: whether water has a valid path to the ocean at the
  model's sea level.

Height below sea level alone never assigns `water_kind = ocean`. Likewise,
water above terrain does not by itself define a lake. Water needs a connected
footprint and a shoreline or a clearly provisional narrow corridor.

### Preserve hard parent facts, relax local geometry

Hard constraints are the directed parent major-river links and outlets,
discharge carried by those links, basin identity at declared anchors, fixed
named-lake levels, sea level, and world topology. Parent elevations supply
soft terrain targets and diagnostic residuals. Their exact centre samples can
be retained where compatible with the water plan, but a conflicting centre
must not force an uphill river. Record each changed anchor and its reason.

The parent depression-filled elevation is a water-level clue and upper bound
where its semantics support that bound. It is not raw ground, and its excess
over ground may indicate shallow inundation. Do not silently turn every filled
parent cell into a 25 km lake.

## Stage 1: freeze and audit the parent contract

1. Extend `backend/river_contract.py` so its nodes and reaches expose stable
   IDs, downstream order, permitted water-level intervals, named-lake levels,
   ocean outlets, and the origin of each bound (raw terrain, filled surface,
   lake, or sea). Keep the existing parent graph validation.
2. Check cycles, invalid or missing downstream links, discharge conflicts,
   incompatible fixed levels, and empty water-level intervals before child
   routing. Report `feasible`, `incomplete`, or `infeasible` with affected IDs.
3. Distinguish a hard physical inconsistency from a provisional bed bound
   derived from a 3 x 3 parent neighbourhood. A provisional bound must not
   prevent an otherwise valid child solution without an explicit policy choice.
4. Save a baseline audit against the current seed-54321 export, including the
   existing 33 missing links and above-terrain channel cells. This is a
   comparison artifact, not a correctness target.

**Gate:** parent contract validation is deterministic and identifies which
constraints are hard, provisional, or missing. No child result is marked
complete when the parent contract is infeasible or incomplete.

## Stage 2: plan a shared child water graph

Compute this plan once for a parent fingerprint and refinement-rule version,
before serving individual regional requests. Its sparse representation stores
only major channels, crossings, water levels, and relevant shore boundaries;
it does not require a full-world 5 km raster.

1. For every directed parent link, choose a child entry and exit crossing on
   the shared parent boundary. Key a crossing by its parent edge and river
   link, with an unambiguous world-coordinate position. The two adjacent
   requests must read the same record.
2. At confluences, choose a shared child junction. Search connected paths
   through each parent and any explicitly permitted side-parent corridor.
   Choose paths for the network jointly or revise earlier choices when a later
   link makes them impossible. A greedy committed path is not a final proof.
3. Use deterministic route costs for length, excessive bends, terrain-target
   deviation, and crossings of unrelated basins. Terrain samples guide route
   choice but do not act as a hard cut budget. Keep hard exclusions for graph
   cycles, unapproved basin transit, and invalid parent connections.
4. Solve water levels on the complete chosen child graph. Propagate minimum
   required levels upstream and maximum permitted levels downstream; respect
   fixed lake and sea levels. Each flowing edge has a declared minimum drop.
   Flat edges are permitted inside a single lake or connected ocean. Report
   empty intervals with a witness path and responsible bounds.
5. If a route or grade cannot be found, leave that parent link unresolved and
   fail the completeness gate. A diagnostic path must never be exported as an
   accepted channel.

**Gate:** all parent links have matched child crossings and connected paths;
the child graph is acyclic outside explicitly flat water bodies; every edge
passes its water-level check. Link discharge at boundaries matches the parent
contract. A later stage must add runoff and tributary budgets before claiming
5 km discharge conservation.

## Stage 3: resolve coasts and river mouths

The current `sample < sea_level` coast checks in `backend/regional_rivers.py`
are replaced by a connectivity decision. A coastal parent cell can contain
both land and sea. The parent land/ocean classification constrains broad
geography, while child shoreline placement is derived from the water plan.

1. Identify known marine boundary components from the parent's ocean cells
   and world boundaries. Use a deterministic child edge representation that
   works across the east-west seam. The north and south boundaries do not wrap.
2. Give each parent river that drains to sea a mouth target on the connected
   marine boundary. The last river edge terminates there. A path through low
   but inland terrain remains river or inland water, not ocean.
3. Determine marine connectivity using the planned river mouths, sea level,
   and eligible low terrain. Flooding may enter estuaries and coastal lowlands,
   but must not pass through a dry barrier merely because cells beyond it are
   below sea level. If terrain has not yet been built, represent the possible
   connection as a constrained boundary that Stage 4 must realize.
4. A river may flow into connected marine water and stop. It may not leave
   that component and resume as an inland river. A river mouth reaching a
   named lake follows the lake's outlet graph before reaching the sea.
5. If coastal topology is ambiguous at the available parent resolution,
   report the alternatives and the parent fact needed to resolve them. Do not
   use a hidden fallback based solely on an interpolated child height.

**Gate:** every marine cell is connected to a known ocean component; every
coastal major river has exactly one declared mouth or a declared inland
terminal water body; no accepted river path re-emerges after its mouth.

## Stage 4: build beds, banks, terrain, and wet footprints

1. Assign channel beds below their solved water surfaces by a documented
   minimum depth. Use parent relief and lithology only to guide plausible
   incision and valley width, not to invalidate a solved water graph.
2. Generate dry terrain outward from rivers, lakes, and coast boundaries.
   Enforce local bank clearance above the adjacent ordinary water level, with
   explicit exceptions for mapped wetlands, floodplains, and submerged beds.
   Blend toward interpolated parent relief and deterministic detail away from
   water constraints. Bound the slope and curvature enough to avoid abrupt
   5 km walls or seams.
3. For a named lake, use its fixed surface and generate a connected wet
   footprint consistent with the parent lake cells and its inlets and outlet.
   For unnamed filled depressions, classify connected inundation as inland
   water or wetland according to depth and footprint rules. Keep unresolved
   cases provisional rather than assigning a false precise class.
4. Generate the connected-ocean footprint and shoreline from the marine
   boundaries. Check the shoreline against the parent coastal pattern, but
   allow mixed land and sea within a parent cell.
5. Record `parent_elevation_target_m`, `terrain_elevation_m`, and their
   difference. Report changed parent-centre samples and any regional mean or
   relief drift so the cost of preserving rivers is visible.

**Gate:** no dry bank is below its adjacent ordinary water surface; wet cells
have a consistent water body and surface; all riverbeds remain below water;
terrain and wet footprints match across request overlaps and the seam.

## Stage 5: API, export, and viewer migration

1. Introduce a versioned `RegionalWaterPlan` keyed by parent fingerprint,
   world seed, and rule version. Store sparse child graph nodes, crossings,
   mouth and water-body IDs, solved levels, and validation status. Cache it
   independently of region requests.
2. Have `generate_region` sample the shared plan, then generate or retrieve
   terrain for the requested block. Any terrain calculation near a request
   edge must use world-coordinate inputs and sufficient halo, never request
   order or local array bounds.
3. Keep sampled baseline terrain and final terrain as separately named fields
   during migration. Replace `conditioned_elevation_m` only after the viewer
   and export clearly distinguish ground, bed, and water surface. Mark old
   field meanings and bump the refinement rule and export schema versions.
4. Show unresolved links, water-level conflicts, provisional coast or wetland
   cells, and parent-height deviations in the regional inspector. Never draw
   a missing major link as though it were connected.
5. Invalidate cached plans when any parent elevation, filled surface, river
   graph, lake record, sea level, or refinement rule changes.

## Verification and rollout

Build compact fixtures for a straight coast, diagonal mouth, submerged inland
depression, estuary, named lake with outlet, confluence, seam crossing, and an
incompatible fixed lake/sea level. Assert graph connectivity, water grades,
marine connectivity, exact shared crossings, and explicit failure reports.
Compare overlapping requests in both generation orders and at the seam.

Run the full seed-54321 parent export through the new planner. Its release gate
is zero missing parent major-river links, zero uphill accepted edges, zero
unexplained fixed-level conflicts, and identical overlapping outputs. Review
maps of coastal mouths and the largest terrain deviations, then benchmark
plan construction, cache size, and request latency. Retain the current router
as a baseline until these gates pass; do not silently substitute its
diagnostic routes when the new planner fails.

Implement in this order: parent contract metadata; sparse crossing and path
planner; network-wide water-level solver; connected coast and mouth solver;
terrain and wet-footprint generator; API/viewer migration. Each stage should
land with its own fixture tests and validation report, so a later terrain or
shoreline change cannot disguise a graph failure.
