# Local clusters and wider exchange: experimental MVP

This experiment is separate from `generate_world`, `World`, the production atlas,
and the existing viewer. It tests whether geography-conditioned local networks
and exchange reinforcement produce useful spatial differences before committing
to a permanent settlement model.

Run from the project root:

```powershell
py -m backend.network_mvp
```

Open `output/network_mvp/index.html` directly. No server or browser dependencies
are required. The file has a local companion `data.js`; keep them together.
The default 160 × 100 grid makes experimentation quicker. To use the generator's
normal resolution:

```powershell
py -m backend.network_mvp --grid-width 320 --grid-height 200
```

Use `--seed 7`, `--development-seed 2`, `--spacing-km 50`, or `--rounds 8` to
explore alternatives. Keep geography fixed when changing the development seed.
For the no-exchange control:

```powershell
py -m backend.network_mvp --exchange-strength 0 --output output/network_mvp_control
```

## Mechanism and causal ownership

1. Reuse natural support, movement and resource potential. Redetect candidates
   with 75 km spacing rather than the production 125 km. At coarse resolution,
   the cell size still limits the alternatives available.
2. Allocate conservative source support along finite land-cell routes. Crossing
   opportunities add a penalty. Distance reduces the assigned share and retains
   dispersed support; unreachable cells remain entirely unassigned. Allocation
   does not depend on exchange and cannot count a source more than once.
3. Propose sparse connections, reroute pack and inland-water paths through
   feasible cells, and reuse routed sea corridors. Keep each mode's path and
   capacity together. Freight cost proxies include reliability and water
   transfers; improved wagons are never assumed to exist initially.
4. Join locally accessible centres into bounded clusters. Accessible support
   ranks joins. Membership count and geographic span prevent a continent-wide
   chain from becoming one local cluster. Small seeded differences influence
   competition for membership. These are heuristic limits worth varying.
5. Compute resource profiles from support-weighted hinterland opportunities.
   Exchange opportunity grows with participating population proxy and profile
   differences and decays with routed freight cost. Similar clusters retain a
   smaller market-integration benefit. Bottleneck capacity limits each path.
   A fixed participation burden excludes marginal exchanges; exponential cost
   decay alone would otherwise make every reachable exchange slightly positive.
6. Select up to three partners per cluster with a finite participation budget.
   Attribute gains to both endpoint clusters and modest service opportunities
   to intermediate junctions/transfers. Route geometry alone earns no benefit.
7. Relax occupation toward a bounded target and accumulate bounded investment
   on used links. Each next round reads previous-round occupation/investment.
   Larger markets and lower costs can reinforce exchange. Physical support and
   resource opportunities remain unchanged.

The comparison starts at local occupation fractions of 25–45%, with exchange
allowing at most another 35 percentage points. These are deliberately visible
scenario assumptions, not historical estimates. Associated occupation includes
rural hinterlands; it is not urban population. Investment improves generalized
freight costs, without generating roads, ports, ferries or bridges as objects.

The experiment's causal chain is therefore:

```text
natural opportunities → routed hinterlands → local clusters → baseline occupation
cluster profiles + prior occupation + prior link investment → exchange opportunities
selected exchange → next occupation + next investment
```

Production integration would require registering population geography as a read
layer, a new stage contract and traced reads, and atlas nodes for this chain.
Until then these relationships are documented experimental assumptions, not
claims in the production atlas.

## What to inspect

- Are several-centre clusters present alongside peripheral singletons?
- Does exchange distinguish networks with similar local support?
- Do useful sea/river corridors compete with costly overland corridors?
- Do isolated productive districts remain viable with less concentration?
- Are reinforced routes supported by exchange, rather than a blanket bonus?
- Does development seed variation alter plausible marginal outcomes while
  preserving the broad geographic structure?

`experiment.json` contains all states, selected cluster exchanges, resource
contrasts, paths, investment, allocations, configuration, and metrics.
`summary.md` reports the occupation proxy and conserved support totals.

With a normal Python installation, `py -m backend.network_mvp` is equivalent.
Run Python checks with `py -m unittest tests.test_network_mvp -v`, and viewer
logic checks with `node tests/frontend_network_mvp.cjs output/network_mvp`.
The JavaScript harness verifies interactions and finite drawing coordinates;
it does not verify browser layout.

## First feasibility runs

The supplied comparisons use five development rounds and the default experiment
settings. Open `output/network_mvp_full/index.html` for the normal-resolution
world; `output/network_mvp/index.html` and `output/network_mvp_seed7/index.html`
are quicker, coarse-grid comparisons.

| World seed / grid | Candidates | Clusters with several centres | Selected exchanges, final round | Centres without exchange gain | Aggregate occupation proxy gain |
|---|---:|---:|---:|---:|---:|
| 12345 / 160 × 100 | 471 | 65 | 179 | 11 | 36.6% |
| 7 / 160 × 100 | 586 | 91 | 229 | 17 | 39.6% |
| 12345 / 320 × 200 | 454 | 70 | 141 | 140 | 12.4% |

The normal-resolution run gives a median occupation increase of 3.75 percentage
points and a maximum of 21.25 points. These are model responses, not predictions.
The mechanism can distinguish reinforced networks from peripheral places, but
the coarse grids give much broader gains. Changing grid resolution changes
upstream physical generation too, so these are not controlled convergence
measurements. Judge spatial usefulness at normal resolution before calibration.

The automated checks cover no-exchange behavior, cost and complementarity,
investment feedback, intermediary service benefits, finite participation
budgets, deterministic identity, support conservation, mode-specific route
feasibility, cylindrical wrapping, blocked diagonals, and duplicate transport
modes. Local file browsing was blocked by the browser tool's URL policy; visual
browser layout has not been verified.

## Deliberate limits

This is an exchange-opportunity model, not an economy: no extraction, exportable
surplus, commodity balance, prices, institutions, security, or migration.
Clusters stay fixed; wider integration reinforces corridors rather than merging
clusters into new organizational tiers. Water costs are symmetric. Routes use
coarse physical cells and sparse proposals, so missing links can still affect
results. The experiment tests the first two scales of the suggested mechanism.
