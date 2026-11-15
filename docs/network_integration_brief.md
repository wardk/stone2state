# Network development: production integration brief

## Objective and boundary

Turn candidate centres and potential connections into a developed network with stronger cores, weaker peripheries, and a record of why particular centres and links developed. Use bounded competitive growth to create path dependence without simulating a dated history. The [regional MVP](network_mvp.md) demonstrates a possible mechanism; its geography preparation and numerical responses are experimental assumptions, not production definitions.

Population geography is the **single source** of candidate centres, potential connections, catchment entitlements, and natural support. The development stage may read resource-potential fields to compare resource opportunities. It must not redetect candidates, reassign catchments, invent extra physical connections, or change the physical sailing layer. If a necessary site or route is missing, improve population geography and measure that change separately.

## First production slice: regional network

1. **Prepare derived inputs from canonical records.** Aggregate each centre's assigned conservative support from `ResourceEntitlement` shares, retaining unassigned support outside the network. Form resource-opportunity profiles from the same source-cell shares and `resource_potential.by_resource`; label them potential, not extracted supply. Keep stable candidate and connection IDs throughout. The five MVP resources are a starting comparison set, not an implicit permanent resource catalog.
2. **Build local clusters.** Join candidates only across feasible short potential connections, subject to a local travel budget, maximum cluster span, and size limit. Rank joins using assigned support and mode-specific access, with a bounded, independently seeded variation for close competitions. A sparse district can remain a viable single-centre cluster. Several transport modes between the same pair cannot multiply its market or support.
3. **Select wider exchanges in rounds.** Use prior-round developed support and link state to score feasible cluster-to-cluster paths. Include market size, resource contrast, route cost, reliability and bottleneck capacity, plus a fixed participation burden. Cap partners and each cluster's participation so every positive score does not become an active exchange. Attribute gains to endpoints and to actual junctions or mode transfers, not every cell under a route. Update bounded development and link-use state from selected exchanges, then repeat for a small configured number of rounds. These rounds are an equilibrium-finding device, not historical years.
4. **Publish definite outcomes.** Preserve candidates and potential connections as upstream evidence. Output developed-centre and developed-link selections, cluster membership, development strength, used mode, exchange paths, and reasons. Define selection with explicit configured local-service and sustained-activity criteria; test the thresholds before treating the selected set as definitive. Keep dispersed and unassigned support visible. A developed-support fraction cannot exceed assigned support and is not a claim of actual historical population.

The production stage should use the modes and units of `PotentialConnection`. Its hour costs, directional multipliers, capacity and reliability need one documented conversion to network freight cost. Sailing's km-equivalent difficulty must not be relabelled as hours. Initially, short coastal links can retain population geography's neutral route and separate assumed hour cost; a later directional freight rule must specify what the outward and return legs mean. Investment or reinforcement may reduce a bounded *effective exchange friction*, but cannot assert that a road, port, ship or canal was constructed unless such infrastructure becomes an explicit output and cause.

## Geography decisions to resolve by comparison

Start with production defaults rather than importing the MVP's 75 km candidate spacing, 40-hour routed exclusive hinterlands, six/five neighbour counts, added water pairs, or rerouted pack and river links. Run the same development rules on those canonical records and compare the resulting clusters and rankings with the MVP maps. Then vary candidate spacing, catchment routing, and connection routing **one upstream rule at a time**. Adopt an upstream change only if it fixes an observed missing opportunity without breaking support accounting or the existing geography checks. Do not compensate for sparse inputs by making development select imaginary sites or links.

## Later overseas extension

Add resource-seeking overseas offers only after the regional production result is stable. Retain the MVP's useful asymmetry: a strong buyer may seek a resource-rich weak supplier when regional access does not meet the need. Search source opportunities beyond already strong centres if dark resource districts are meant to develop. Treat supplier potential as an opportunity, not an exportable quantity.

Use `World.sailing` for sea geometry and directional relative difficulty. Evaluate the supplier-to-buyer cargo leg and the buyer-to-supplier outward leg separately, with candidate intermediate stops only when they have a defined role. Annual wind direction supplies neither voyage time nor seasonal round-trip feasibility; do not call selected offers completed trade or actual voyages. Compare no-overseas, wind-neutral, and wind-aware results on the same geography. Feed selected overseas opportunities into a later network round only if the controlled comparison shows a useful effect. The current overseas MVP's one-pass occupation uplift and deal caps are scenarios to reconsider, not values to copy automatically.

## Project contract and acceptance

Implement the regional result as an owned typed layer after population geography, with a validated config in `WorldConfig`, deterministic independent development seed, `GenerationResult` timing, and stable export schema. Register population geography as a readable layer, declare and trace exact field reads in a new `StageContract`, and add corresponding causal-atlas nodes and relations. Keep configurable thresholds in config and fixed explanatory numbers in the project's rule-parameter mechanism. The viewer should distinguish potential from developed centres and links and expose the selected path and scoring causes.

Before making the stage a default world output, verify:

- Every selected centre/link refers to a canonical candidate/connection; resource and support attribution neither duplicates nor creates source support.
- Disabling exchange removes exchange gain; changing only the development seed changes marginal selections without changing physical geography.
- Mode and direction choices produce finite, consistent costs; no link gains use merely because a drawn route crosses a cell.
- Regional maps across several seeds show both reinforced clusters and viable peripheries, without a universal development boost. Compare against the MVP using matched geography and report sensitivity to candidate spacing, catchment routing, scoring and selection thresholds.
- Stage contracts, atlas checks, export/viewer checks, and runtime at the normal 320 × 200 resolution pass.

The first release is complete when the regional stage has inspectable developed-centre and developed-link outputs under the production geography contract. Overseas exchange remains a separately gated extension until its directional route, source-site and round-trip limitations are addressed.
