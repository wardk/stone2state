# Controlled network comparisons

Run `py -m backend.compare_network_mvp` from the project root.

The defaults generate three worlds (12345, 7 and 42) at 320 × 200 cells and
ten development seeds per world. Physical generation and routed geography run
only once for each world. All comparisons reuse those exact sites, corridors,
source support and hinterlands.

Open `output/network_comparisons/index.html` directly. Keep `data.js` beside it.
The page provides world and test-group selectors, reference/variant maps,
fixed-scale thumbnails, regional tiles, difference maps, and selectable centres.
It needs no server or internet connection.

For a shorter run:

```powershell
py -m backend.compare_network_mvp --seeds 12345 --trials 3
```

For a quick pipeline check (not an assessment of the world):

```powershell
py -m backend.compare_network_mvp --seeds 7 --trials 2 --grid-width 32 --grid-height 20 --output output/network_comparisons_smoke
```

## Comparisons

- **Exchange seeds, fixed clusters:** ten seeds affect exchange attractiveness,
  while the reference cluster membership and local occupation baseline stay
  exactly fixed. This isolates exchange uncertainty.
- **Development seeds, varying clusters:** ten seeds affect both cluster join
  ordering and exchange attractiveness. Each gain map subtracts that run's own
  local baseline. Absolute occupation maps expose baseline changes too.
- **Parameters, fixed clusters:** resource complementarity ×0.5 and ×2;
  generalized exchange freight costs ×0.75 and ×1.25; investment strength ×0.75
  and ×1.25. Changing freight cost does not also change local clustering cost.
- **Controls, fixed clusters:** no exchange; identical resource profiles (the
  market-integration benefit remains); no investment cost feedback (exchange and
  participating-population feedback remain).

Within-world comparison is controlled; between-world comparisons test whether
similar behavior appears in different geography, without assuming matching
regions or identical candidate sites.

## Maps and measures

Gain maps share a scale of 0–25 percentage points. Difference maps show variant
minus reference gain on a shared −10 to +10 point scale. Seed variability is
one standard deviation on a 0–5 point scale, not a confidence interval. Maps
do not rescale automatically to make small effects look large.

Regional values use fixed 500 × 500 km geographic tiles, weighting occupation
or gain by the assigned source-cell support. Unassigned cells receive no
fabricated development value. Region correlation and mean absolute change
are weighted by that same support, so cluster membership changes do not break
the comparison. A constant map has undefined correlation, shown as a dash.

Corridor persistence is the fraction of seed trials in which final-round
opportunity exchange exceeds a fixed per-edge threshold: 1% of the geometric
mean of endpoint support, with a floor of 0.2% of median centre support. It
counts substantial repeated use rather than arbitrarily small positive traffic.
Corridor overlap is intersection/union of those substantial edge sets.

The JSON exports also report concentration: the fraction of total population
proxy gain accruing to the top 10% of centres. These measures describe the
experiment; they do not establish historical accuracy or calibrate omitted
production, prices, institutions and security.

## Initial results at normal resolution

These figures use ten seeds and five development rounds, with default settings.
Correlations are with the reference regional gain map; seed 1 is the reference.

| World | Exchange-only regional correlation, other seeds | Clustering + exchange correlation, other seeds | Reference occupation proxy gain | No resource differences | No investment feedback |
|---|---:|---:|---:|---:|---:|
| 12345 | 0.994–0.997 | 0.892–0.979 | 12.40% | 5.42% | 11.65% |
| 7 | 0.987–0.993 | 0.821–0.960 | 15.58% | 5.06% | 14.25% |
| 42 | 0.992–0.996 | 0.917–0.962 | 15.33% | 6.73% | 14.49% |

The broad regional pattern is stable under bounded exchange variation. Cluster
formation contributes more local uncertainty. Resource differences materially
affect gain; the investment cost feedback has a smaller effect over five rounds.
These are sensitivity observations within the MVP, not evidence for historical
realism. All three no-exchange controls stay at their local baseline to floating
point precision.

## Files and verification

- `index.html` + `data.js`: interactive comparisons across all generated worlds.
- `world_<seed>.json`: scenario configurations, final values, fixed regions,
  route indices, thresholds, and ensemble summaries.
- `summary.md`: numerical comparisons and interpretation limits.
- `seed_stability_<seed>.png`: reference, mean, variability and corridor maps.
- `sensitivity_<seed>.png`: six maps of changes from the reference.

PNG export uses Pillow if available; the interactive maps only need the existing
NumPy dependency. Codex's bundled Python includes Pillow. Static PNGs are
visually inspectable without browser access.

Checks:

```powershell
py -m unittest tests.test_network_mvp tests.test_network_comparisons -v
node tests/frontend_network_comparisons.cjs output/network_comparisons
```

The JavaScript check exercises world selection, comparison groups, map modes,
ensemble displays and centre selection using a local DOM/canvas harness. It
verifies finite drawing coordinates and interactions, not browser layout.
