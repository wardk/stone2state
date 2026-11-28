# Population support and food production implementation plan

Generate the **Local food support** map from a versioned reference production scenario and a single reference human diet. Use the same calculation in the Production ledger. Pass the result to population geography, where freshwater, hazards, and access inform settlement siting and catchment allocation.

The current map converts a generic harvest, including forage, into reference people using a mass proxy. The Production ledger estimates stored food by product and checks nutrition and labour. The map and ledger also apply different fish losses. Fix those differences at the production and diet stages before switching the population map or settlement inputs. [World support](../backend/population_geography.py) · [Production ledger](../frontend/production_ledger.js) · [Ledger population](../frontend/production_population.js)

## Model outputs and ownership

| Output | Meaning | Owner |
|---|---|---|
| Tile resource inputs | Dry hectares by land-capability pool, crop suitability inputs, annual catch entitlements, and seasonal water observations | Existing land, agriculture, hydrology, and fishing layers |
| Annual production | Land reserved and planted, harvest by product and mass basis, usable feed and food, losses, and labour | Production and resource ledger |
| Local food support | People whose annual dietary needs and food labour fit the selected tile production scenario | Diet evaluator |
| Settlement suitability | Food-independent evidence for habitation and access, including freshwater, hazards, terrain, and fuel where applicable | Population geography |
| Catchment food support | Shares of source-tile support reachable by each centre, with unassigned support recorded | Population geography and network |
| Resident population | Reference people allocated to centres and dispersed habitation by the settlement snapshot | Settlement snapshot |

Use annual quantities and retain units through the pipeline. Distinguish hectares, gross harvest kilograms, stored edible kilograms, dry feed kilograms, and person equivalents. Attach the scenario, technology, diet, input provenance, and model version to support results. A trace for a selected tile should show the land debits, output and losses by product, fish and feed contributions, and the binding production and diet constraints.

## 1. Capture the current baseline and define the reference scenario

- Generate a baseline with the configured seed and grid. Record elapsed generation time and export size, world support totals and distributions, candidate and catchment totals, and resident totals. Save tile traces for a fertile inland plain, a dry river valley, a wet delta, a steep pastoral upland, and a coastal fishing site. Record their coordinates and the inputs that make them representative.
- Define one versioned preindustrial scenario with technology, admissible production modes, seed and stock access assumptions, pool allocations, and rules for generic products. Start with explicit allocations. Use generic foods where the named catalogue lacks coverage. A named product takes the place of the generic product on the hectares it occupies.
- Include plausible options for dietary fat under the same land, feed, and fish constraints as other foods. Check oilseed, dairy, meat, and fish where the tile and scenario allow them. Distinguish an unavailable source from an incomplete catalogue or missing input. Report either condition with the support result when it affects the diet.
- Publish one versioned reference human diet in the shared catalogue. Use the ledger's existing assumptions of 2,250 kcal, 55 g protein, 45 g fat, and 25 g fibre per person per day, with 2,000 food-labour hours per person per year. Use these assumptions across all first-release scenarios.

**Exit check.** Each sample has a reproducible current trace and a documented reference scenario. The reference scenario states where generic production is used and why. [Food catalogue](../backend/food_catalog.py) · [Production mode registry](../backend/data/production_modes.yaml) · [Current reference diet](../frontend/production_population.js)

## 2. Build one annual production account

- Extend the existing allocation, yield, and post-harvest chain in `backend/production.py` and the flow records in `backend/resource_ledger.py`. Use the same dry-land fraction and land pools in the backend and the viewer. Record planted hectares once per source pool and calculate rain-fed production on the hectares left after any managed reservations. Average rotations across their full cycle and retain the physical area occupied.
- Move the reference production rules and the named crop, water-control, and livestock rules used by the browser ledger into the common evaluator. Reuse catalogue data, suitability functions, and the existing fishing entitlements. Preserve product-specific recovery and labour, distinguish measured and provisional inputs, and document changes to existing scenario results.
- Treat seasonal water observations as inputs to crop suitability and managed-area caps. Record irrigation's source, season, and limiting assumption in the trace. Label irrigated area as a per-tile estimate while basin withdrawal allocation is outside the model.
- Use one catch-to-food path for lake, coastal, major river, secondary river, floodplain, and estuary fisheries. Apply the selected technology's fishing efficiency and the edible, processing, and storage fractions once. Keep the habitat entitlement visible alongside usable food.
- Track forage, mast, grain supplements, and recoverable residues before deriving livestock food. Debit shared feed and its associated labour once. Route forage to the feed account and use stored edible food for the reference human diet.

**Exit check.** Each sample's hectares, catch, stored edible output, feed, and losses reconcile. A shoreline case uses the same dry area in every consumer. A shared fishery and a livestock scenario exercise conservation across multiple claimants. [Production chain](../backend/production.py) · [Resource ledger](../backend/resource_ledger.py) · [Fishing](../backend/fishing.py) · [Browser production rules](../frontend/production_ledger.js)

## 3. Use one evaluator for nutrition and labour

- Reuse the nutrient and labour solver in `backend/settlement.py` for local food support. Pass it the shared production account and the reference human diet. Return supported people, foods allocated and unused, binding constraints, and labour used. Preserve the existing convention that unused production potential can stay idle and labour is charged to the food used. Test that feed and crop labour carry through correctly when meat or dairy is included.
- Make the Production ledger the place to inspect local food support and compare production scenarios. Move the Capacity panel's useful nutrient diagnostics into the ledger and remove folk selectors and population-mix controls from the unified UI. Use settlement views for catchment support, suitability, and resident population.
- Make the backend calculation authoritative. Export compact reference results for static map display. Use the same evaluator through the existing server for on-demand traces and custom scenarios. Preserve supported static scenarios through precomputed results or a runtime using the shared evaluator. Verify that each entry point reports which scenario and diet it used.

**Exit check.** Opening a tile's ledger from the map starts on the reference scenario and shows the same local food support and binding constraints within export rounding. Its stored food and labour figures reconcile with the reference calculation. Cover a calorie-rich but fat-limited diet, a labour-limited diet, and zero food supply. [Backend diet solver](../backend/settlement.py) · [Current browser solver](../frontend/settlement_solver.js) · [Server](../backend/regional_server.py)

## 4. Compare maps before switching settlement inputs

- Generate the new local food-support field alongside the current proxy for comparison. Keep freshwater access, hazard, terrain, and fuel as named settlement inputs. Document each environmental effect at the point where it applies. For example, slope can change field area and access costs. Give any additional slope penalty on the selected hectares an explicit production rationale.
- Compare the sample tiles and the full configured world. Trace major differences through hectares, yield, losses, fish, feed, the binding nutrient or labour constraint, and reachable support. Check for geographic patterns caused by catalogue gaps or coarse assumptions. Benchmark runtime and export size against the baseline. Use compact arrays for the reference map and defer full traces to selected tiles. Profile the generation path before deciding how to batch or cache solves.
- Once the comparison is reviewed, feed reference local food support into population geography. Use suitability and transport evidence in candidate selection and catchment allocation. Reconcile each source's assigned shares plus its unassigned remainder to its available support. A catchment's aggregated person equivalents express reachable support under the reference diet. A centre-specific diet would require evaluating the actual flows across its catchment.
- Apply the configured occupancy fraction, currently 20%, in the settlement snapshot. Reconcile centre residents plus dispersed residents against the reference population budget. Review changes in candidate locations, urban and rural centre populations, and dispersed habitation before making the regenerated snapshot the default.
- Version the changed exports and update the map labels, inspector, stage contracts, and causal atlas together. Give older exports either compatible rendering with their original meaning or a clear regeneration path. Remove the old mass proxy from active consumers after parity checks pass and keep the comparison results with the migration record.

**Exit check.** Identical inputs reproduce the same results. The inspector explains local food support, catchment support, and residents in their own terms. Catchment claims and settlement totals conserve source support and the configured population budget. [Population geography](../backend/population_geography.py) · [Settlement snapshot](../backend/settlement_snapshot.py) · [Export](../backend/export.py) · [Stage contracts](../backend/stage_contracts.py) · [Causal atlas](../backend/model_atlas.py)

## Follow-on work

The Map reference uses the flexible Rain-fed baseline solver with the configured map technology. It jointly allocates eligible crops, stock, and fishing under the same land, feed, and labour constraints. Each crop draws from its land pool's available area. The old fixed crop shares still define the generic comparison. The reference assumes eligible seed and stock are available. Positive generic crop yields fill gaps within compatible land pools, and generic grazing can use stored upland forage where no named grazing stock fits. The export keeps the published catalogue and dairy rules used for that run. Managed water and other infrastructure-dependent options remain ledger trials.

Basin-wide irrigation allocation and rerunning the food economy on 1 km terrain are independent extensions. Compare any future 1 km allocation against the parent tile's area and output before using it to change world-scale support. [Food refinement audit](food_refinement_feasibility_audit.md)

## Migration comparison for seed 280880

The first human-reference map used a fixed generic crop portfolio, browse-fed meat, and all accessible fisheries with improved preindustrial technology. It replaced the old 55% harvest factor and habitability multiplier with diet and labour constraints. Habitability ranked settlement candidates. The configured resident budget was 20% of the active support estimate. The figures below record that migration before the switch to flexible allocation.

| Measure | Previous model | Human reference |
|---|---:|---:|
| Total food support, reference people | 2,192,255,993 | 4,345,635,143 |
| Median land-tile support | 11,858 | 25,857 |
| 90th percentile land-tile support | 74,310 | 145,937 |
| Support outside catchments | 177,143,774 | 360,188,679 |
| Candidate centres | 1,113 | 1,049 |
| Occupied centres | 988 | 992 |
| Residents in regional urban centres | 35,073,946 | 69,527,809 |
| Residents in local rural centres | 4,362,338 | 8,680,861 |
| Dispersed residents | 399,014,914 | 790,918,359 |

The wet delta sample shows that support can also fall when the diet replaces the mass proxy. Fat limits all five sampled tiles. Each sampled trace reconciles its planted hectares and stored edible food with the local support result.

| Sample tile | Dry and planted ha | Stored food kg/year | Of which fish kg/year | Old support | Local food support | Support assigned to catchments |
|---|---:|---:|---:|---:|---:|---:|
| Fertile inland plain (584, 140) | 62,500 / 29,602 | 69,420,362 | 0 | 87,215 | 211,874 | 91.9% |
| Dry river valley (166, 128) | 61,300 / 22,857 | 18,065,783 | 129,826 | 26,921 | 59,408 | 100.0% |
| Wet delta (373, 331) | 34,200 / 12,084 | 23,999,473 | 359,820 | 41,205 | 37,978 | 96.4% |
| Steep pastoral upland (114, 128) | 59,600 / 11,791 | 9,834,859 | 33,580 | 21,662 | 36,823 | 69.8% |
| Coastal fishing site (460, 99) | 21,000 / 4,305 | 3,558,834 | 234,204 | 7,774 | 13,314 | 61.4% |

The configured 640 × 400 baseline took 53.7 seconds to generate and 25.5 seconds to export. Updated runs took 61–73 seconds to generate and 27–32 seconds to export while tests were also running, so these timings are indicative. The map export was 331.1 MB before and is 322.8 MB now. The regional server uses a separate 71.3 MB food-input export for selected-tile requests.

## Flexible reference comparison for seed 65713

With the same land caps and technology, the flexible reference raises total local support from 4.03 billion to 4.79 billion. It finds a feasible diet on 2,176 tiles where the fixed portfolio returned zero. No tile lost support beyond the previous export's rounding precision.

At (275, 187), the model tests pearl millet and browse on the fields as well as browse on marginal upland. The available combination still exceeds the annual food-labour allowance, so the selected plan uses zero hectares and zero labour. At (277, 79), support rises from 153,240 to 174,791 people. The selected field mix shifts area from generic grain to pulses within the same field cap.

## Full land-pool comparison for seed 65713

Removing the portfolio shares from the catalogue-based land limits raises estimated local food support from 4.05 to 7.20 billion. No tile lost support beyond rounding precision. At (283, 75), the map reference uses 35,425 ha of cultivable fields, up from 20,546.5 ha, and estimated support rises from 101,608 to 175,102 people. The other three land pools remain unused on that tile.
