# Sailing opportunity layer: implementation brief

## Purpose and position

Build a reusable physical layer for sea travel between coastal cells. It should answer whether two coastal locations connect through the ocean, where a route goes, and how difficult travel is in each direction. It must not decide whether a port exists, a ship sails, goods move, or a settlement develops.

Generate the layer after climate, hydrology, and resource potential, before population geography proposes connections. Its upstream inputs are the hydrology ocean classification, climate prevailing-wind vectors, and resource potential's sheltered-harbour opportunity. Candidate centres, population, development, and exchange must not affect physical sailing conditions.

## Representation and size

`SailingLayer` is a **derived cell layer**, not a new category of world object. The ocean cells form a computational movement graph: each cell may connect to its eight neighbours, and each directed move has a distance and a calculated difficulty. A route is a result computed over this layer. Only later, if a connection is actually selected or established, might it become a persistent vector-network feature.

Keep the layer lean. It may hold read-only references or compact derived views of its upstream fields and configuration, but it should not duplicate eight floating-point costs for every cell, materialize every coastal pair, or export a world-sized sailing-cost grid by default. Calculate valid moves and their costs when routing visits them. Add bounded caching only if measured route workloads justify it. A route's optional cell path can be rendered as a polyline without making all possible routes stored vector features.

The layer must have an owned data type in `World`, stable semantics, and a validated `SailingConfig` in `WorldConfig`. Building it should record its exact upstream reads under a `StageContract`. Its routing operation should consume the completed sailing layer rather than reach back into climate, hydrology, or resource potential.

## Movement and cost rule

- Traverse ocean cells only. East–west wraps; north–south does not. A diagonal move is valid only when both intervening cardinal neighbours are ocean, so a route cannot cut a land corner.
- For each valid move, compute geometric length in km from cell dimensions. Use the prevailing-wind vectors at the two ocean cells to obtain a representative wind direction for the move. If their average has negligible magnitude, treat alignment as zero.
- Let alignment be the dot product of unit travel direction and representative unit wind direction, bounded to `[-1, 1]`. First-version move difficulty is `length_km × (1 − wind_influence × alignment)`, with `wind_influence = 0.3` by default and validated in `[0, 1)`. Thus the default cost remains between 0.7 and 1.3 times geometric distance. This is a soft modifier, including for upwind travel.
- Sum move lengths and move difficulties separately. Choose the least-difficulty valid route for a wind-aware query. For the wind-neutral control, set every multiplier to 1 and reroute using the same endpoints and movement rules. Record the geometric length of each selected path; a wind-aware least-cost path may be longer than the neutral shortest path.
- Use deterministic tie-breaking for equal-cost moves, access cells, and paths. No result may depend on query order.

Difficulty has **km-equivalent relative units**, not hours, sailing speed, or a probability of completing a voyage. The climate fields describe annual prevailing direction but provide no wind speed or seasonal states. There is no ocean-current field or vessel model. Do not infer those missing quantities from direction alone.

## Coastal access and route results

Accept coastal land cells as endpoints. Resolve each endpoint to its adjacent ocean access cells using the same cardinal-coast definition as the existing population geography. Search all valid access choices and choose the best complete path by adding neutral geometric coastal-access distance to open-water difficulty. Keep land-centre-to-water access distance, endpoint harbour opportunity, open-water geometric distance, and open-water difficulty as separate result fields. Harbour opportunity describes access; it must not alter route cost.

Expose a route operation that returns a compact summary and an optional cell path. Request outward and return routes independently: they can have different costs and paths. For each direction also return its wind-neutral control. The result should identify the selected access cells, cost rule and configuration, units, and the reason when no route exists. Disconnected ocean cells must yield an explicit no-route result, never a straight-line fallback. If a caller imposes a distance or work limit, distinguish `limit_exceeded` from physical disconnection.

Do not store all route results in `World` or serialize them in the ordinary world export. Export only selected route summaries and paths needed for an experiment or diagnostic view, with provenance and limitations.

## Causal and map inspection

Add a sailing subsystem to the world-independent causal atlas. Show that the ocean mask gates valid moves, geometric length contributes to move difficulty, wind direction modifies it, and the valid moves and costs determine the least-cost route. Show sheltered-harbour opportunity as coastal access information, separate from open-water difficulty. Derive and check cross-subsystem relationships against the sailing stage's declared and traced reads. A declared read verifies an input dependency; behavioural tests must verify the routing and cost claims. Represent calculated route outcomes as such rather than pretending they are stored cell fields.

In the world map inspector, a selected coastal cell should reveal its adjacent ocean access and harbour opportunity. A two-coast diagnostic should display outward, return, and wind-neutral routes with their paths, geometric distances, relative difficulties, and the move-level distance, alignment, and multiplier behind the selected route. Where neutral and wind-aware paths differ, compare both complete paths rather than attributing the difference solely to the wind on one path.

## Integration with existing connections and experiments

The current population-geography coastal corridor and overseas MVP each have their own ocean routing. Use the sailing layer as their common source of route feasibility and geometry. Preserve the existing short-link *hours* measure until a separate vessel or speed assumption explicitly converts relative difficulty into time; do not silently relabel the new score as hours. Harbour scores, inland access, capacity, and exchange demand remain downstream decisions.

For the overseas MVP, first hold the generated world, coastal candidates, regional development, and offer rules fixed. Compare the old distance-only result for context, then compare wind-neutral and wind-aware routing **under the same new scoring rule** to isolate the effect of wind. Any replacement for the existing `exp(-sea_km / 1800)` discount must state how km-equivalent difficulty enters the score and expose its scale as an experimental assumption. Report counts and changes in selected opportunities; do not assume that the prior 39 opportunities survive.

## Acceptance checks

1. Routes obey ocean connectivity, cylindrical wrapping, north–south bounds, and the no-corner-cutting rule. Disconnected seas and explicit search limits have distinct results.
2. Wind-neutral results are symmetric under endpoint reversal. Wind-aware costs may differ by direction. Both directions and both neutral controls are inspectable.
3. Changing only the wind vectors supplied to sailing changes directional costs without changing the ocean mask, coastal access, harbour opportunity, or resource potential. Use a controlled fixture rather than regenerating climate, which would also alter rainfall.
4. A fixed world and config produce the same route summaries and paths regardless of query order. Config validation, exact traced reads, atlas checks, and routing behaviour tests pass.
5. On several generated worlds, diagnostic maps compare neutral and wind-aware paths plus outward and return costs for representative coastal pairs. The overseas experiment reports opportunity counts under a controlled neutral versus wind-aware comparison.
6. Memory and export checks confirm that ordinary world generation does not materialize all coastal-pair routes or an eight-cost-per-cell field.

Seasonal sailing windows, currents, weather hazards, vessel capability, intermediate stops, constructed ports, political access, and trade selection are later layers or explicit extensions. In particular, an annual-mean out-and-back score is not evidence that a seasonal return voyage was possible or impossible.
