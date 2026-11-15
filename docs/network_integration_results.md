# Regional network integration: first production comparison

This is the original pre-snapshot comparison. Its developed-centre counts use
the retired centre `selected` threshold. Current production output uses
continuous network measures and a separate occupied-settlement snapshot; the
comparison command now reports those settlement outcomes instead.

The production stage reads population geography's candidates, potential connections,
and conserved entitlements. It does not redetect sites or reroute physical links.
The figures below are opportunity-model outcomes, not historical population or trade.

Run `python -m backend.compare_network_integration` to repeat the controlled
comparison. Its JSON output is `output/network_integration_comparison.json`.
The other two historical runs used `--seed 7 --output output/network_integration_seed7.json`
and `--seed 42 --output output/network_integration_seed42.json`. All use
320 × 200 geography and five development rounds. Run
`python -m backend.render_network_integration --seed 7` to render one map;
repeat with seeds 12345 and 42 for the others. The maps draw selected links
as schematic straight segments between canonical centres. All files under
`output/` are generated and ignored by Git; the historical results discussed
below are recorded in this document, while a fresh checkout has no saved maps.

| World seed | Candidates | Multi-centre clusters | Developed centres | Developed links | Final-round exchanges | Exchange gain over local baseline |
|---|---:|---:|---:|---:|---:|---:|
| 12345 | 271 | 37 | 218 | 115 | 122 | 15.2% |
| 7 | 327 | 39 | 255 | 122 | 133 | 16.2% |
| 42 | 285 | 37 | 220 | 136 | 157 | 21.6% |

All three worlds have both multi-centre clusters and single-centre clusters.
The selected sets leave 53, 72, and 65 candidates undeveloped, respectively.
The three rendered maps show reinforced regional chains with selected centres
outside those chains, especially on sparsely connected coasts and islands.
Some long sea links appear as straight map segments because the display is
schematic; their exchange calculations still use canonical connection records.
Exchange gain is bounded by already assigned support; unassigned support stays
outside the network. The 12345 world assigns 434.9 million of 473.5 million
supported people-equivalents and reports 158.7 million developed support.

## Matched geography and sensitivity

Each row below changes only the named rule from world seed 12345's canonical
production run. No-exchange, development-seed, resource-contrast, and selection
tests reuse the exact same candidates, links, entitlements, and physical fields.
The upstream tests regenerate population geography from the same physical world,
changing only one population-geography setting at a time.

| Scenario | Candidates | Connections | Assigned support, millions | Developed centres | Developed links | Exchange gain |
|---|---:|---:|---:|---:|---:|---:|
| Canonical defaults | 271 | 724 | 434.9 | 218 | 115 | 15.2% |
| Exchange disabled | 271 | 724 | 434.9 | 114 | 0 | 0% |
| Development seed 2 | 271 | 724 | 434.9 | 220 | 115 | 15.1% |
| Resource contrast ×0.5 | 271 | 724 | 434.9 | 219 | 124 | 13.1% |
| Local-strength threshold +0.05 | 271 | 724 | 434.9 | 218 | 115 | 15.2% |
| Sustained-activity threshold 0.05 | 271 | 724 | 434.9 | 169 | 53 | 15.2% |
| Candidate spacing 100 km | 333 | 926 | 437.2 | 277 | 143 | 14.3% |
| Bulk catchment budget 140 h | 271 | 724 | 423.9 | 218 | 116 | 15.3% |
| General neighbours 5 | 271 | 820 | 434.9 | 220 | 116 | 15.2% |
| Routed catchment costs | 271 | 724 | 436.5 | 222 | 120 | 15.1% |
| Routed pack connections | 271 | 724 | 434.9 | 218 | 115 | 15.2% |
| Routed river connections | 271 | 715 | 434.9 | 201 | 87 | 11.8% |

The no-exchange control removes all exchange gain and developed links. The
development seed changes marginal outcomes without changing physical geography.
The production local baseline varies with each centre's own assigned support
and its accessible neighbours; the stage does not apply the MVP's uniform
25% starting fraction.
Halving resource contrast reduces gain. A higher local-strength selection
threshold leaves the selected count unchanged, because own-support service
and sustained activity still qualify those sites; selection should therefore
be inspected alongside its explicit reasons. Raising the sustained-activity
threshold from 0.01 to 0.05 retains 169 centres and 53 links while leaving
development strength unchanged. Selection labels are therefore sensitive to
this threshold even where the underlying strength map is not.
Extra upstream neighbour proposals add potential connections but barely alter
the regional result in this world. The 100 km spacing setting adds 62 candidate
centres and modest assigned support, while changing the identity of sites and
links. The diagnostic routed catchment changes assigned support by 0.4% and
selects four more centres. Routed pack costs barely change the selected set.
Rerouting the river-eligible mode on existing pairs removes nine infeasible
links and reduces developed links from 115 to 87. This identifies river-link
feasibility as an upstream rule worth investigating, but one seed and a diagnostic
route search do not establish replacement production criteria. No upstream
setting was changed by these comparisons. The routing variants retain canonical
candidate IDs and never introduce a new pair; their entitlement totals still
conserve source support.

## Relation to the MVP

The historical `output/network_mvp_full/summary.md` used the same physical world
seed and grid for its initial example, but it redetects centres at 75 km,
reassigns hinterlands, and proposes or reroutes links. It reports 454 candidates,
2,899 links, and 219.7 million assigned support. Production geography has 271
candidates, 724 connections, and 434.9 million assigned support. These are
different input geographies and accounting rules, so their exchange gains are
not directly comparable. The contrast makes clear why MVP thresholds cannot be
copied into the production stage. The production stage applies its own rules to
canonical geography; upstream changes remain separately measured.

For a coarse spatial ranking check, 8 of the production top 20 centres by
developed support lie within 100 km of an MVP top 20 centre by final occupation
proxy. The median production top-20 centre is colocated with some MVP candidate,
so the divergence is chiefly ranking and entitlement, not wholly different
site availability. The top-20 statistic is descriptive because the MVP used
different catchments and links.

## Units and interpretation

Each eligible connection mode starts with population geography's hours. Freight
cost multiplies that mode's hours by a fixed rule factor and its direction
multiplier, then divides by a bounded reliability divisor. A mode transfer adds
four generalized freight hours. The selected path retains the mode and directed
cost of every leg. Coastal hours derive from population geography's neutral
coastal-route distance and assumed speed. Sailing's wind-aware km-equivalent
difficulty is never treated as hours. Mode-specific capacity is limited by both
the connection's aggregate capacity index and a mode ceiling discounted by
reliability. Used links may acquire a bounded reduction in effective freight
friction in later rounds; this does not claim constructed infrastructure.

The map draws developed centres and links as selections from the canonical
potential set. A selected exchange path is shown as connected candidate-to-
candidate line segments, a schematic view rather than a surveyed route. Its
intermediate service gains go only to graph junctions or mode transfers.

Overseas exchange remains outside this production layer. Directional voyages,
source-site opportunities, and round-trip feasibility need their separate gate.
