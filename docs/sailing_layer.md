# Sailing opportunity layer

`World.sailing` is a derived physical cell layer built after resource potential
and before population geography. It uses hydrology's ocean classification,
climate's annual prevailing-wind unit vectors, and sheltered-harbour
opportunity. Candidate centres and development do not affect its costs.

For a valid ocean-cell move, the layer uses:

```text
geometric length (km) × (1 − wind_influence × wind alignment)
```

The default `WorldConfig.sailing.wind_influence` is 0.3, so a move costs
0.7–1.3 times its length. Alignment is the prevailing wind's direction along
the move, averaged at the two ocean cells. The result is **relative
km-equivalent difficulty**, not sailing time. Wind-neutral control routes use
the same coastline and movement rules with every multiplier set to 1.

Call `world.sailing.route((coast_x, coast_y), (coast_x, coast_y),
wind_aware=True, include_path=True)` for one direction, or `routes_from` for
many destinations. A result separates open-water distance and difficulty from
each endpoint's land-to-water access distance and harbour opportunity. Status
is `found`, `invalid_endpoint`, `disconnected`, or `limit_exceeded`. Outward
and return journeys need separate calls. Optional `moves` explain each step's
distance, wind alignment, multiplier, and difficulty.

Access distances enter route choice as neutral geometric costs, while the
reported open-water difficulty excludes them. Harbour opportunity remains
descriptive and does not change route choice.

Ordinary generation retains no all-pairs routes or eight-direction cost grid.
Many-destination searches may create a small, on-demand move-cost cache to
avoid recalculating the same ocean moves. The world JSON export contains the
configuration and rule description, but no route cache.

## Inspect routes

Open `frontend/index.html` with a generated `output/world.json`. In the World
map, press **Sail route**, then click two coastal land cells. The inspector
shows the outward and return routes, each with wind-aware and wind-neutral
variants; the selected path is drawn on the map. **Inspect sailing causes**
opens the sailing route node in the built-in causal atlas with the selected
route's distance and relative difficulty. The browser computes these routes
on demand from the exported ocean and wind cell fields; it does not store an
all-pairs route table.

Run `py -m backend.sailing_diagnostics` from the project root and open
`output/sailing_diagnostics/index.html`. Use `--seed`, `--grid-width`,
`--grid-height`, and `--output` to choose a world and destination directory.
The page compares representative outward, return, and wind-neutral paths;
`routes.json` contains their complete route and move summaries. The main
world viewer also reports adjacent ocean access and harbour opportunity for
a selected coastal cell. The causal atlas includes a sailing subsystem and
shows the declared inputs and routing rule.

Population geography uses the sailing layer's neutral path for short coastal
connection feasibility and geometry. Its existing hours estimate remains a
separate assumed speed calculation. The overseas MVP uses both neutral and
wind-aware sailing difficulty under the same opportunity score, holding
candidate and regional-network generation fixed. Its score scale is an
experimental assumption, not a vessel speed. The earlier 39-deal result was
from the distance-only MVP and is historical context, not a control run under
the new rule.

The annual wind field has direction but no physical speed or seasonal states.
Currents, storms, vessel capability, ports, political access, and actual
voyages are outside this layer. Even a finite return score cannot establish
that a seasonal return voyage was possible.

## First comparisons

The diagnostic viewer exported three representative coastal-pair maps for
each of seeds 12345, 7, and 42. The overseas experiment then held each
world's regional result fixed while comparing neutral and wind-aware sea
difficulty under the same score:

| Seed / grid | Neutral opportunities | Wind-aware opportunities | Changed selected deal identities |
|---|---:|---:|---:|
| 12345 / 320 × 200 | 43 | 44 | 33 |
| 12345 / 80 × 50 | 56 | 55 | 33 |
| 7 / 80 × 50 | 46 | 47 | 37 |
| 42 / 80 × 50 | 40 | 42 | 18 |

The counts are experimental opportunity selections, not voyages or trade.
Grid resolution also changes upstream geography, so rows at different
resolutions are separate generated worlds rather than a convergence test.
