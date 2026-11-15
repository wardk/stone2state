# Connected shoreline review

Prepared 2026-11-14 from the current seed-280880 world. This continues the
[single-tile shoreline sample](food_shore_review.md). Each local panel joins
a 5 × 5 block of 25 km parents into one 125 × 125 km map at 1 km resolution;
**no tile boundaries are drawn**. Its partner panel shows the same block's
25 km ocean, lake, and land classification. The red cross marks the centre
of the reviewed parent tile.

![Eight connected shoreline regions beside their 25 km classification](connected_shore_review.png)

Dark blue is ocean, light blue is lake, and green is dry land. The figure is
reproducible with `python -m tools.review_connected_shores --config world.toml`.
The exact centre values and 5 × 5 area shares are in
[connected_shore_review.json](connected_shore_review.json). No shoreline,
land-use, food, or population rule was changed.

| Centre | Setting | Centre dry | Dry in 5 × 5 block | Parent land in block |
| --- | --- | ---: | ---: | ---: |
| `(387, 206)` | Small ocean island group | 9% | 2.5% | 12% |
| `(478, 303)` | Lake inlet | 51% | 71% | 76% |
| `(255, 306)` | Ocean coast | 56% | 45% | 52% |
| `(95, 276)` | Lake coast | 57% | 69% | 76% |
| `(374, 169)` | Ocean shore near parent area | 95% | 60% | 64% |
| `(474, 310)` | Lake shore near parent area | 96% | 68% | 72% |
| `(161, 283)` | Ocean-adjacent land without retreat | 100% | 62% | 68% |
| `(324, 78)` | Lake-adjacent land without retreat | 100% | 83% | 88% |

The first case is different from an ordinary coastal strip: the coarse map
already contains only three land parents in mostly ocean water, and the
shore rule leaves small islands. Its per-parent 9% dry share is extreme, but
the whole 5 × 5 block makes the island context clear. The connected ocean and
lake coasts show broad, coherent shore shapes in these examples, with
regional dry-area losses of roughly 4–8 percentage points. The panels do not
show an obvious discontinuity at a parent edge, although this visual review
is not a proof of edge agreement or geographic realism.

This comparison does not establish that the chosen shore reach is correct.
The mask remains a geometric rule with no land-area target. Before using its
dry fractions to revise food, evaluate island size and regional land area
across more connected blocks, especially groups with several small land
parents and lakes with narrow inlets. The existing hydrology invariants can
pass while those shapes are still a poor basis for productivity.
