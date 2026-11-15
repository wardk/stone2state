# Pragmatic 5 km water features

> **Historical.** This describes the water-first 5 km preview that was removed
> in November 2026. The current design is in
> [regional_refinement.md](regional_refinement.md). Modules, endpoints, viewers,
> and commands named below no longer exist.

## Goal

Make rivers, lakes, and wetlands geographically consistent and believable at
5 × 5 km. Preserve the established 25 km feature identities, major river
connections, connected ocean, and deterministic tile boundaries. Use the
overworld's lake level and seasonal flow as reference values; do not add a
lake-storage or seasonal-shoreline simulation.

The current 5 km layer already has terrain, a major-channel water plan,
all-cell drainage, tributaries, connected ocean, lake footprints, provisional
wetlands, channel widths, and seasonal discharge. This plan resolves the
conflicts exposed by the [fixed twelve-region review](5km_water_sample_review.md)
without replacing those systems.

## Working rules

1. **Keep water bodies distinct from flow paths.** A lake is one connected,
   flat feature with a stable ID and the existing reference level. Streams
   terminate at its edge. The lake has one mapped outlet where the overworld
   declares one; enclosed basins retain their provisional spill/outlet status.
   Do not draw drainage arrows through individual lake cells or grade those
   cells like a river. Track incoming and outgoing parent flow as bookkeeping
   against the lake ID, without implying seasonal lake storage.
2. **Keep wetlands as a land-cover overlay.** A wetland patch can surround a
   river or lake without itself being a flowing channel. Preserve the current
   broad wetland candidates, but do not use a guessed wetland surface as a
   fixed drainage level. Give a wetland a drainage receiver only as an
   abstract land-drainage relation; draw a stream there only if the channel
   rule independently selects one. Leave wet-area coverage provisional.
3. **Route minor drainage to an accepted destination.** Within each 25 km
   parent, direct land drainage toward the shared parent crossing, an accepted
   major channel, a lake edge, connected ocean, or an explicit enclosed-basin
   terminal. Prefer lower terrain and short paths. A modest local bed cut is
   acceptable; a route that needs a large climb or deep trench is not. Keep
   the parent outlet and major-river graph unchanged. If no plausible child
   route exists, report the precise parent and cells as unresolved and avoid
   drawing a false stream.
4. **Separate accounting from depicted geometry.** Preserve the existing
   parent seasonal runoff and shared crossing volumes. A lake may pass through
   its prescribed parent inflow and outflow for accounting without claiming
   that each wet 5 km cell conveys that flow. Preserve annual and seasonal
   volume checks at parent edges. Do not interpret these reference flows as a
   calculated lake water balance.

## Implementation sequence

1. **Contract and data:** represent lake entry, lake ID, and declared outlet
   explicitly in the 5 km drainage result. Distinguish flowing channel,
   standing water, wetland overlay, and unresolved land drainage. Keep the
   existing `water_kind` fields available to the viewers during the change.
2. **Lake routing:** contract each lake footprint to a logical node for minor
   drainage. Route external child cells to the lake edge; carry lake outflow
   only on its accepted outlet corridor. Keep lake cells at the same reference
   level and keep their shores connected across requests.
3. **Minor routing and grade:** replace distance-first minor routes that climb
   into an incompatible level with a terrain-aware choice constrained to the
   existing parent exit. Grade the chosen corridors downstream from accepted
   water levels. Limit bed cuts using one explicit threshold; report cases
   that exceed it rather than silently moving a lake or major channel.
4. **Wetland and display:** keep wetland patches near low, flat, poorly drained
   ground, independent of flow arrows. Draw river and tributary corridors
   using their stored widths instead of colouring the whole 5 km cell as
   water. Show unresolved routes and provisional wetland area plainly in the
   inspector.
5. **Finer-scale handoff:** pass lake IDs and footprints, inlet/outlet anchors,
   accepted channel corridors, wetland candidates, and uncertainty tags to
   1 km refinement. The eventual 200 m layer can add coves, banks, reed beds,
   and small dry patches inside those broad shapes.

## Acceptance checks

- Re-run the same twelve regions and their neighbouring requests, including
  the cylindrical seam. Accepted flowing edges must not climb; accepted lake
  cells must share one level and connect to the correct lake; major channels,
  parent outlets, and shared crossings must remain stable.
- Report unresolved minor routes and provisional lake/outlet cases separately
  from accepted geometry. The current 24 provisional-surface adjustments and
  42 lake-reference reports are a review queue, not a target to erase by
  relabelling. Investigate the largest discrepancies first.
- Preserve parent-edge seasonal flow totals and the current parent water
  accounting. Compare overlapping requests in both orders so identical 5 km
  cells return identical fields.
- Review the contact sheet for believable lake shores, river junctions,
  mouths, wetlands, and narrow channel display. Check at least one lake and
  one wet valley in the 1 km view after the handoff changes.

The release is a **credible geographic refinement**. It does not claim
measured lake volumes, seasonal lake levels, flood events, or exact wetland
coverage.

## Implementation status (2026-11-08)

The 5 km drainage result now distinguishes lake bodies, inlets, one outlet
anchor in each declared outlet parent where the accepted major route reaches
the lake edge, displayed channels, wetland overlay, and accounting-only minor
routes. Lake cells remain flat and no longer display individual drainage
arrows. Parent lake inflow, local runoff, outflow, and residual are exported
as reference pass-through bookkeeping; there is no storage claim.

Minor routes now prefer low terrain. A route needing more than 80 m of local
cut, or a mapped minor channel needing more than 80 m of bed cut or 5 m of
backwater above the terrain sample, remains in the parent-flow accounting but
is not drawn as an accepted stream. The 5 km viewer draws channels at narrow
widths and hatches wetland candidates separately from flow. The 1 km preview
inherits the lake, wetland, route, and width metadata and subdivides accepted
5 km tributary corridors.

In the fixed twelve-region sample, all parent major-water plans remain
feasible, no hard 5 km validation issue is reported, and the sampled lake
cells have one level per lake ID. The sample still has unresolved minor routes
and lake-reference interfaces, so its drainage status remains `incomplete`.
Those diagnostics can be regenerated as `output/5km_water_review_audit.json` and the
review below. This is the intended limit of the pragmatic refinement.
