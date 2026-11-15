# Lessons for refining other layers

Written 2026-11-11, after terrain and water were refined from 25 km to 1 km
(see [From 25 km cells to 1 km detail](regional_refinement.md) and the
[plan](tile_local_refinement_plan.md) that records how). This note keeps
what should carry over when another layer is refined: soil, vegetation,
resources, settlements, roads.

The goal was a refinement that is **lazy** (only what is requested is
computed), **deterministic** (any request order gives the same result), and
**consistent** (neighbours agree with each other and with the parent). The
earlier approach could not combine the three. Most of what made the
difference is not about water.

## General lessons

### 1. Fix what is shared before anything else

Generate corners, then edges, then interiors. Each is a pure function of its
own address, the world seed, and the parent facts around it. A corner is
shared by four tiles and an edge by two, and both neighbours read the same
record.

This replaces three things the earlier approach needed: a halo of extra
cells around each request, a rule for which request wins in an overlap, and
a validator that compares overlapping results. Agreement becomes a property
of the addressing scheme.

For a new layer, ask first: what do two neighbouring tiles have to agree
on? That, and only that, goes on the edge. For water it was a terrain
profile and at most one crossing. For roads it would be crossings. For soil
it may be nothing at all.

### 2. Build the property in; do not check it afterwards

The earlier code solved, then validated, then reported a status. All twelve
review regions ended as `incomplete`. The new code chooses representations
in which the error cannot be expressed:

- a drainage tree grown outward from the outlet has no cycles;
- a priority flood leaves every cell with a lower neighbour;
- weights that sum to one conserve whatever they distribute.

Checks still exist, but as tests that must count zero, never as a status
the result is allowed to carry. If a check can fail in normal operation,
the design is not finished.

### 3. Say what each parent field is

A parent value can be an identity, a point sample, an area mean, an area
total, or a graph edge. Each needs a different rule:

| Kind | Example at 25 km | Rule for the child |
| --- | --- | --- |
| Identity | Lake id, bedrock province, candidate centre | Inherit unchanged. |
| Total | Seasonal runoff volume, population of a source cell | Distribute with weights that sum to one. |
| Mean or index | Soil fertility, resource potential | Vary around it; decide explicitly whether the child mean must equal it. |
| Graph edge | Drainage link, network connection | One crossing on the shared edge; the path inside is free. |
| Point sample | Elevation | Treat as a hint or a bound, not as a value the child must reproduce. |

The earlier approach treated parent elevation as an anchor that each child
had to hit at its centre. Dropping that, and using the parent only for
bounds and totals, removed most of the conflicts.

### 4. Make the parent refinable instead of making the child fight it

The 25 km hydrology routes water over a filled surface with flats. Every
child then had to invent a gradient where the parent had none. One pass at
25 km that makes water levels strictly drop along each link moved levels by
less than 2 m anywhere and made every crossing level well defined.

Before refining a layer, look for the property the child needs from the
parent and establish it there, once, where it is cheap.

### 5. Anything that needs a world-wide solve belongs in the parent

The earlier child solved water levels over the whole river network. A tile
was therefore not a function of its surroundings, and lazy generation was
lost. If a child computation needs information from arbitrarily far away,
either move it to the parent or restate it so that the parent's value at the
tile is all that is needed.

### 6. An intermediate scale is a view, not a simulation

The 5 km level used to be simulated, with its own solver and its own
errors, and the 1 km level then had to agree with it. It is now an
aggregate of 1 km cells. One generator, one set of invariants, and the two
scales cannot disagree.

### 7. Measure the parent before designing

A short audit of the parent graph answered the open design questions with
numbers: 41% of drainage links are diagonal, so corner crossings are the
normal case; none cross each other, so no rerouting is needed; every cell's
seasonal budget closes to floating-point precision, so the child can rely on
it. Each of these would otherwise have been an assumption.

### 8. Invariants say nothing about plausibility

The first interiors passed every invariant and showed dead-straight rivers,
flat-topped tiles, and cliffs along borders. Later, a plateau that ended at
the sea produced cliffs inside coastal tiles, again with every check green.

Two cheap instruments found these:

- a contact sheet of adjacent tiles **with no tile boundaries drawn**, so
  that any visible grid is an artefact;
- one statistic: the height step between neighbouring cells across tile
  boundaries, compared with the same step inside tiles.

Plan both from the start, and look at flat, hilly, and mountainous examples
separately. Flat country exaggerates every small rule.

### 9. Test locality explicitly

The test "change a parent cell far away; the tile is byte-identical" caught
a wrong claim. The tile was said to depend on parent facts one cell away;
it depended on two, because the relief envelope of a neighbour reads that
neighbour's own neighbours. Every derived parent fact widens the radius by
its own reach, and layers stack: a layer built on 1 km terrain inherits the
terrain's radius.

### 10. Compute from unrounded input, and report the source

The server fell back to `world.json`, which holds rounded display values,
and no seasonal budget closed any more. Nothing failed loudly. Conservation
checks need the unrounded values, the response should say which file it
was built from, and a viewer should warn when it is the wrong one.

### 11. Derive shapes from the shared records, not from a weak summary

Several artefacts came from a parameter that summarised the parent badly.
The relief envelope is small on a plateau, so a valley slope derived from
it forced whole edges down to sea level. The fix was to derive the slope
from the heights the shared records already carry. When a shape depends on
a single summary number, expect it to be wrong somewhere.

### 12. Hash from what must be shared

Randomness comes from hashing the seed with a record's address and a tag
per purpose, so one decision never reshuffles another. When two tiles must
make the same choice, hash from the thing they share: the depth of a bay
where it crosses a tile boundary comes from the edge between the two tiles,
not from either tile.

## The price

Exact conservation per tile makes tile boundaries visible. For water it
shows in three places: boundaries are divides, so no minor stream crosses a
25 km line; flat country carries a faint lattice of low ridges; and a lake
has a straight shore where the neighbouring tile does not drain into it.

Every layer will meet the same choice between exact totals per tile and a
natural transition. The fallback considered for water was small paired
crossings whose amount is added to one tile and subtracted from the other.
That keeps tiles local and makes the difference from the parent explicit
rather than hidden. Decide this per layer, on purpose, and record it.

A related choice: large bodies were given whole tiles (an ocean or lake
parent is entirely water), which made them free to serve but means a coast
can only retreat into land tiles. Simple ownership rules are cheap and
blocky.

## Applying this to other layers

These suggestions follow from the README's description of each layer. The
code of these layers was not read for this purpose, so treat them as a
starting point.

| Layer | Nature of the parent data | Suggested approach |
| --- | --- | --- |
| Soil | Mostly derived from bedrock, climate, terrain, and coarse hydrology | Derive per 1 km cell from the tile's terrain and water plus parent bedrock and climate. This is local by itself and may need nothing on the edges. |
| Vegetation | Derived from climate, hydrology, elevation, and soil | As for soil, one layer further down the chain. |
| Resource potential | Normalised indices, with sparse exceptional formations that already carry refinement seeds | Vary indices around the parent value; place formations from their seeds. Keep indices apart from physical quantities. |
| Food and fishing | Conserved quantities, such as the edible catch divided among access cells | Distribute with weights that sum to one, as runoff is. Shore and river cells now exist at 1 km to carry them. |
| Settlements | Population per source cell is a total; candidate centres are identities; village counts are provisional | Distribute population with weights, place villages inside the tile, and let each centre keep its id. |
| Roads and network links | Graph edges between centres | The same portals as rivers: one crossing per link at a hashed place on the shared edge, the path inside the tile free to follow terrain. |
| Climate | Not local: wind, moisture transport, rain shadow | Leave it at 25 km. Locally apply only an elevation correction, conserving the parent's precipitation volume per tile. |

Three points apply across the table:

- **Correcting towards a parent mean.** Rescaling each tile so that its mean
  equals the parent's puts a jump on every boundary. Put the correction on
  shared corners and edges and interpolate it, as terrain does.
- **Order of layers.** Each layer should be a pure function of the tile
  below it and of parent facts. Then the whole stack stays lazy, and the
  radius of dependence is the sum of the layers' own reaches.
- **Start with the audit and the contact sheet.** For each layer, first
  count what the parent actually contains, and decide what picture would
  reveal a grid.
