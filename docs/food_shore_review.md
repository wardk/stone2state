# Shoreline food-area review sample

Prepared 2026-11-14 from the seed-280880, 640 × 400 overworld and the
1,000-tile [food feasibility audit](food_refinement_feasibility_audit.md).
This is a sample for inspecting the shoreline mismatch **before** changing
any land-use or food parameter. The overworld and tile rules are unchanged.

Run `python -m tools.review_food_shores --config world.toml --per-group 6`
after the food audit to reproduce the selection. The complete coordinates,
group labels, dry shares, parent productive shares, and yield gaps are in
[the sample data](food_shore_review_sample.json).

![Twenty-four refined shore and water-adjacent tiles](food_shore_review.png)

Blue is open water and green is dry land. Each square shows one 25 × 25 km
parent as 625 one-kilometre cells. The panel labels give the share that is dry,
the fraction of the parent's productive area that cannot fit in that dry
area, and the largest optimistic production-mode yield shortfall. The last
figure is a diagnostic upper-bound test, not an allocated food result.

| Group | Candidates in audit | Chosen | Purpose |
| --- | ---: | ---: | --- |
| Severe output gap with over 20% land-area pressure | 56 | 6 | See where lost land also makes a mode target hard to place. |
| Moderate land-area pressure, 5–20% | 64 | 6 | Compare less extreme shore retreat. |
| Shore retreat with at most 5% land-area pressure | 31 | 6 | See shores that approximately match the parent area. |
| Water-adjacent, no retreat into the parent tile | 95 | 6 | Compare parents touching a water body across a tile edge. |

Selection first includes an ocean and lake case where available, then favors
geographic separation across the cylindrical world. It is deliberately
illustrative rather than a random estimate of prevalence. The 24 panels
include both ocean and lake cases in every group except the near-parent-area
group, where the spread selector chose five lakes and one ocean.

The range is broad. At `(387, 206)`, the parent is roughly 99% productive in
the overworld but only 9% of its 1 km cells remain dry; the shore surrounds a
small island. At `(478, 303)`, a lake shore leaves 51% dry against about 96%
parent productive area. Other shoreline parents retain 89–96% dry area and
meet or nearly meet the parent productive share. Some moderate area-pressure
cases have no optimistic yield shortfall, and one near-area case still has a
yield shortfall. Thus shoreline area and local yield need separate review.

Before testing a land-use estimate change, the next comparison should check
whether the overworld can identify these shore types from its own elevation,
water-body adjacency, and shore geometry. A single blanket coastal reduction
would also affect the many shoreline and water-adjacent controls shown here.
