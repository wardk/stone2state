# Complete 5 km elevation and hydrology refinement

> **Historical.** This describes the water-first 5 km preview that was removed
> in November 2026. The current design is in
> [regional_refinement.md](regional_refinement.md). Modules, endpoints, viewers,
> and commands named below no longer exist.

## Implementation status (2026-11-07)

The four-season parent water-accounting pass is implemented. The compact
regional export carries unrounded precipitation, runoff and discharge plus
rain, snow, melt, evapotranspiration, and storage states. On-demand 5 km tiles
now route every non-ocean child through the full parent drainage graph, allocate
seasonal volumes, accumulate discharge and drainage area, classify tributaries,
grade their water and beds, and report boundary, budget, and terrain conflicts.
The inspector displays these new 5 km fields, and 1 km children inherit the
parent drainage metadata and provisional status.

The release gate below is still open. The current tile builder has no global
precomputed 5 km graph or persisted flow fields; mixed marine parent runoff
and enclosed basin/lake storage remain provisional. Lake standing levels,
seasonal shorelines, wetlands, and full fine-scale catchment divides are not
solved. The 1 km layer still refines only the major channel network. These
cases are exported as `incomplete` where identified, and the 5 km result is not
yet a certified complete parent for the 1 km water balance.

## Original plan and baseline

The design and implementation sequence below record the baseline before the
four-season parent accounting and all-cell 5 km drainage passes. Statements
below that describe those capabilities as missing are historical. Use the
implementation status above and the later
[pragmatic water features update](5km_pragmatic_water_features_plan.md#implementation-status-2026-11-08)
for the current state. The remaining release gates are lake and enclosed-basin
storage, mixed marine parent runoff, shorelines, unresolved minor routes, and
the independent 1 km water balance.

Turn the current 25 km → 5 km physical preview into a complete **5 km water
and terrain parent** for the 1 km layer. The 25 km world supplies broad relief,
climate and runoff totals, connected ocean identity, drainage outlets, named
lakes, and the directed major-river contract. The 5 km layer must add a
drainage route for every land cell, a tributary and catchment network, conserved
annual and seasonal flows, connected water-body footprints, and terrain whose
valleys and divides agree with that network.

`backend/regional_water_plan.py` already plans shared 5 km major-river paths,
water levels, connected ocean, and provisional named-lake footprints.
`backend/regional_refinement.py` shapes point-sampled terrain around that
plan. The active solver uses direct centre-to-centre paths for major links. It
does **not** route all local drainage, distribute parent runoff, conserve a 5 km
water budget, establish complete watershed divides, or determine standing
levels in enclosed basins. `backend/local_refinement.py` currently inherits
the resulting 5 km geometry; it should consume the completed contract
described below once that contract exists.

This plan covers elevation and hydrology. It does not add soils, resources,
settlements, or a new 5 km atmospheric climate simulation. The parent's
annual and four seasonal **precipitation volumes** are the climate inputs to
conserve. Its current four seasonal **discharges** are provisional because
they route precipitation through a uniform runoff fraction with no storage
or lag. Recalculate the seasonal water budget before using those discharges
as hard 5 km flow constraints.

## Seasonal hydrology prerequisite (historical specification)

The current 25 km model has four climatological precipitation seasons and
four mean seasonal discharges. Seasonal precipitation is a latitude-based
division of the annual total. Hydrology applies the same runoff coefficient
in every season and immediately routes that season's water over one static
drainage graph. The resulting low-flow/perenniality and floodplain metrics
are useful relative indicators, but they do not resolve snow accumulation,
snowmelt, evapotranspiration, soil or groundwater storage, delayed release,
lake-level changes, or flood events. The compact regional parent export does
not yet carry the seasonal arrays.

Keep four seasons for the first complete 5 km release. Define their indices
as four **global calendar intervals** with recorded start and duration;
"winter" is hemisphere-dependent and cannot be one global index. Derive
seasonal mean temperature from the existing annual mean and temperature
amplitude over each interval, rather than treating one day as a seasonal
mean. Add a small, explicit seasonal water-accounting model at the parent
scale before distributing water to 5 km children:

1. Partition each season's precipitation into rain and snow using that
   seasonal temperature. Carry snow storage forward and melt it
   when temperature permits. Store the partition and melt volume.
2. Track a soil/groundwater store with a bounded capacity and a delayed
   release term. Account for seasonal evapotranspiration as a loss. Choose
   parameters and calibrate against the existing annual runoff target; report
   a parent-contract revision if the target and the new balance cannot agree.
3. For each cell and season, require **precipitation + incoming stored water
   = runoff + evapotranspiration + outgoing stored water** in volume units.
   Solve a repeatable climatological year with end-of-year storage matching
   start-of-year storage, or report the storage drift.
4. Route the resulting four runoff volumes through the established parent
   drainage graph. Preserve annual volume: the annual mean discharge must
   equal the duration-weighted mean of seasonal discharges. Do not add four
   values in m³/s as though they were volumes.
5. Treat these as **seasonal means**, not a daily hydrograph. A positive
   seasonal mean does not prove continuous flow, and seasonal floodplain
   extent remains provisional without event-scale peaks.

The 5 km layer then redistributes each parent's rain, snowmelt, runoff,
evapotranspiration, and storage change among its children without inventing
water. It may adjust the timing with local relief and temperature, provided
the four-season parent boundary ledger and annual totals reconcile. Lake and
closed-basin balances use these same seasonal volumes.

## Decisions to freeze before implementation

1. **Meaning of a parent height.** Treat a 25 km elevation as a broad terrain
   target and point sample, not an exact height that every child must retain.
   Record the original sample, final centre height, and deviation. Preserve
   broad relief and ridge/valley character rather than exact centre equality.
2. **Meaning of parent discharge.** Define the full 25 km drainage graph's
   discharge as flow leaving a parent cell through its outgoing boundary.
   The existing major-reach discharge is a constraint on the corresponding
   reach, not a substitute for the runoff contributed by every parent cell.
   Audit any disagreement between the two parent descriptions first.
3. **Closed-basin water levels.** Keep spill elevation, actual modeled standing
   level, and uncertainty/status separate. A spill level is an overflow
   threshold. If the parent lacks enough precipitation/evaporation information
   to choose a standing level, mark the basin unresolved and do not claim a
   completed lake footprint or a sea outlet. A parent lake's current spill
   level is a reference/overflow constraint unless a separate policy marks
   its standing level as fixed; seasonal storage may change the water surface.
4. **Water geometry at 5 km.** A channel passing through a 5 km cell is a
   corridor with an axis and width. `water_kind` at the cell centre and a
   wet-area fraction are distinct: a narrow river does not wet 25 km².

## Output contract

Address every child by global 5 km `(x, y)` coordinates. The east–west axis
wraps; north and south do not. Version the contract with the parent
fingerprint and all rules that affect it. Store these groups separately:

| Group | Required information |
| --- | --- |
| Terrain | Interpolated parent target, final ground/bed height, parent-height deviation, local relief, slope/aspect, and a landform class such as ridge, divide, hillslope, valley floor, floodplain, lake bed, or coastal slope. |
| Drainage | One valid downstream receiver or explicit lake/ocean/closed-basin terminal per land cell; catchment and watershed IDs; ordered tributary edges and junctions. |
| Water | Water-body ID and class, water-surface level where wet, channel bed and width where routed, shoreline/wet-area fraction, and provisional status where unresolved. |
| Budget | Four seasonal rain, snowmelt, evapotranspiration, runoff and storage-change volumes; annual totals; incoming and outgoing edge flows and seasonal mean discharge; lake inflow, evaporation, storage change, level, and outflow when modeled. |
| Provenance | Parent cell and source fields, major-reach IDs, rule and seed versions, and diagnostic reasons for terrain movement or provisional classifications. |

Maintain a **shared boundary ledger** keyed by the two neighboring 25 km cells
and their common edge. For each crossing, record its 5 km position, direction,
water-body/reach identity, reference/seasonal water level where known, and
annual/seasonal flow volumes. Major-river
crossings from the current plan are fixed inputs to this ledger. Add crossings
for the full parent drainage graph, including cells without mapped major
rivers. Both sides of an edge must read one record. If a 5 km route needs a
different 25 km outlet than the parent declares, emit a proposed parent
revision with its flux and watershed consequences; do not silently redirect
it across a parent divide.

The 1 km layer should receive this versioned 5 km contract, including **all**
drainage edges, not merely the major channel path. It should be able to test
its own boundary flows and shorelines against the 5 km parent.

## Original implementation sequence

The steps below are the original work plan, not a current task checklist.
The parent seasonal accounting and 5 km all-cell routing steps have since
been implemented; the opening status records their remaining limits.

### 1. Baseline, parent inputs, and semantics

- Capture a reproducible current-world baseline: major-reach feasibility,
  parent runoff and discharge totals, lake and enclosed-basin statuses,
  representative coast and valley images, request time, and cache size.
- Implement the four-season parent water accounting above. Extend the compact
  regional parent export with seasonal precipitation and temperature inputs,
  rain/snow partition, snow and soil/groundwater storage changes,
  evapotranspiration, local runoff volumes, season durations, and the full
  25 km routing graph. Keep units and rounding explicit. Do not derive the
  child budget from rounded display discharge when unrounded runoff is
  available.
- Define parent edge fluxes from the full drainage graph. Check that incoming
  flux plus local runoff equals outgoing flux for each parent land cell and
  season, with lake storage/evaporation stated separately. Check cyclic annual
  storage and duration-weighted annual discharge. Reconcile major-reach
  discharge with these edge fluxes or report an incompatible parent contract.

**Gate:** every parent land cell has an explicit annual and four-season budget
and outlet status; snow/soil/lake storage balances close; major-reach and
full-graph fluxes agree or have actionable conflicts.

### 2. Shared 5 km boundary and water skeleton

- Keep the accepted major-river graph and its network-wide water-level solver.
  Replace direct centre-to-centre links where a shared crossing, confluence,
  lake inlet, or coastline requires a better route. Route choice may use soft
  terrain costs; an invented hill must not invalidate a hard parent reach.
- Give each non-ocean parent drainage edge a shared 5 km boundary crossing.
  Place tributary junctions and lake inlets/outlets so they join the major
  graph without cycles or water-level inversions.
- Record fixed sea level, explicitly fixed lake levels, other lake spill and
  standing-level ranges, permissible downhill drops, and unresolved level
  intervals. Solve the complete routed skeleton before
  final terrain. A river may enter connected sea once and cannot re-emerge.
- Decide whether an enclosed basin holds a lake, wetland, seasonal water, or
  dry floor using an explicit water-balance scenario. Keep unsupported cases
  provisional, with their spill threshold and missing input reported.

**Gate:** crossings match across neighbors and the cylindrical seam; every
accepted route reaches a valid terminal; no accepted edge flows uphill or
leaves connected sea.

### 3. 5 km landform and elevation skeleton

- Build a broad terrain target from the 25 km relief and available tectonic
  context. Identify parent-constrained high ground, drainage divides, valley
  corridors, saddles, coastal slopes, and lake-basin floors. Do this in world
  coordinates with a halo so request borders cannot change the answer.
- Use the water skeleton as hard geometry: solved water levels, connected
  crossings, channel beds below water, and dry banks above adjacent ordinary
  water. Use parent height, local relief, slope continuity, ridge position,
  and plausible valley width as soft costs. Allow a centre height to move
  when a hard water constraint requires it, and record the movement.
- Distinguish surface height from channel bed, lake bed, and water level.
  Estimate channel width and wet-area fraction separately from cell-centre
  class. Avoid one-cell walls or alternating highs/lows introduced by noise.

**Gate:** no terrain barrier cuts an accepted route; wet beds lie below their
water surfaces; dry banks satisfy clearance or carry an explicit floodplain/
wetland exception; slopes and relief remain spatially coherent across tiles.

### 4. Complete drainage, runoff, and catchments

- Allocate each 25 km parent's four seasonal rain, snowmelt, runoff,
  evapotranspiration and storage change to its 25 children. Orographic or
  landform adjustments may redistribute these volumes and their timing, but
  the four-season boundary ledger and annual totals must reconcile with the
  revised parent budget. Ocean cells receive no land runoff. Keep lake
  precipitation, evaporation and storage in the lake budget.
- Route every 5 km land cell to a neighboring 5 km cell, a contracted lake
  node, a declared closed basin, or connected ocean. Use the terrain skeleton
  to guide minor drainage while preserving fixed major routes and shared
  parent crossings. Reconcile any necessary divide revision explicitly.
- Topologically accumulate each season's volume and mean discharge, then
  derive annual catchments,
  watershed divides, stream order, and tributary classes. Use physical flow
  and contributing area to select smaller mapped channels; maintain the
  drainage graph even where a stream is too small to draw.
- Iterate terrain and minor routing only within a declared deterministic
  procedure. Stop when divides, routes, and water grades agree; report a
  witness if they cannot be reconciled.

**Gate:** 100% of non-ocean 5 km land has a valid route or an explicit
closed-basin status; the graph is acyclic outside contracted flat water bodies;
annual and seasonal edge volumes balance at every 25 km boundary, including
storage and evaporation where applicable.

### 5. Lakes, wetlands, coast, and final water geometry

- Build connected lake footprints at modeled seasonal standing levels from the 5 km
  basin topography. Record area–volume curves, inlets, outlet and overflow
  thresholds. Distinguish fixed-level parent lakes from enclosed basins with
  provisional or water-balanced levels. Keep the spill-level overflow
  threshold distinct from the four seasonal standing levels.
- Flood marine terrain only from the known connected ocean and through valid
  5 km coastal passages. Resolve mixed land/sea parent cells and river mouths;
  never classify an enclosed low floor as ocean from height alone.
- Derive wetlands and floodplains from water level, local relief, and drainage
  or storage, with named provisional cases where seasonal extent is not yet
  determined. Compute cell wet fractions and vector/corridor geometry for
  narrow rivers and shoreline cells.
- Rerun terrain, flow, body-connectivity, and volume checks after shorelines
  settle. A lake or coast change that alters a parent outlet must go through a
  parent-contract revision rather than a local hidden adjustment.

**Gate:** each marine cell connects to the known ocean; lake cells connect to
their body and have consistent levels; no unexplained terminal or double
counted water volume remains.

### 6. Persistence, API, viewer, and 1 km handoff

- Precompute the shared graph, seasonal boundary ledger, and global accumulation once
  per fingerprint/rule version. The full 5 km world has 3,200 × 2,000 cells
  for the current 640 × 400 parent; do not rebuild a dense global graph on
  every three-parent request. Persist compact typed fields or watershed tiles
  and load only requested cells plus their required halo.
- Have `/api/region` expose the completed 5 km contract and its local audit.
  Keep old preview fields or an explicit schema adapter until the viewers
  migrate. Invalidate cached 5 km and 1 km results when parent runoff,
  routing, climate seasonality, storage parameters, lake status, elevation, or
  a refinement rule changes.
- Update the three-scale inspector to show drainage arrows, tributary class,
  catchment and divide IDs, water-budget residual, channel width/wet fraction,
  terrain movement, and unresolved water bodies. Only then switch the 1 km
  refinement to the new all-drainage 5 km contract.

**Gate:** repeated, overlapping, reordered, and seam-crossing requests return
identical 5 km fields. The 1 km layer reads the same accepted 5 km parent
contract regardless of which viewer requested it first.

## Verification and release criteria

Use compact fixtures for a simple valley, confluence, saddle/divide, coastal
mouth, estuary, named lake with outlet, enclosed below-sea basin, wetland,
east–west seam, and an impossible fixed-level conflict. Check both geometry
and annual/four-season budgets. Include a fixture where parent runoff flows
through a cell with no mapped major river, and one where 5 km terrain would
otherwise place a ridge across a required crossing.
Add seasonal fixtures for snow stored in a cold season and released on melt,
groundwater sustaining flow after a dry season, zero input and empty storage
yielding zero flow, and a closed basin whose level rises without being
misclassified as an ocean or forced over its spill threshold.

For the configured world, report at minimum: routed land-cell coverage,
unmatched parent crossings, cycles, uphill accepted edges, marine re-emergence,
disconnected lake/ocean components, annual and seasonal parent-edge flux
residuals, lake-balance statuses, wet-bed/bank errors, terrain deviation and
slope distributions, request-overlap mismatches, build time, cache size, and
request latency. Numerical flux equality should use a documented absolute
and relative tolerance tied to the units and serialization precision; do not
round inputs before conservation checks.

Release the 5 km result as a complete parent for 1 km only when every hard
graph, connectivity, boundary, and budget check passes. Where a standing lake
level or wetland extent lacks enough information, export it as provisional
and require the 1 km layer to preserve that status instead of treating the
water body as settled.
