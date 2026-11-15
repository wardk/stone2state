# Present-day settlement snapshot plan

## Goal and interpretation

Create an inspectable present-day pattern of occupied centres, settlement sizes,
roles, and dispersed habitation from the completed overworld. The result should
look as though places have competed, persisted, and served surrounding districts,
without inventing a dated history. It is a new owned layer after population
geography and network development. It does not change either upstream layer.

An occupied settlement is a definite snapshot fact within the generated
scenario. A candidate centre is a possible site. Network development supplies
continuous measures of local service and exchange, but its current centre
`selected` flag must not be an intermediate settlement state or an eligibility
gate. Likewise, `developed_support_people` is a bounded opportunity measure,
not population. Every settlement must link to a canonical candidate ID, retain
an independent stable settlement ID, and state why it was occupied and assigned
its size and role.

The first release is species-neutral. Report population as **reference-person
estimates**, using the same reference-food basis as population geography. They
are useful for relative settlement scale and conserved allocation, but are not
folk-specific headcounts or a claim that the current food model is calibrated.
Keep this unit explicit in data, UI, and explanations. The existing fixed-mix
settlement evaluator remains an optional local diagnostic; it cannot validate
an entire centre's multi-cell hinterland by evaluating its central cell alone.

## Inputs and boundaries

- Read canonical candidate locations, reasons, potential connections, natural
  movement costs, source-cell support, and entitlement shares from population
  geography. Use source-cell support as an upper-bound opportunity, not as a
  count of existing residents.
- Read continuous centre strength, local service, clusters, and sustained
  activity from network development as ranked evidence. Read exchange paths
  and activity as evidence of plausible hierarchy, not completed shipments.
  Do not read or reproduce the centre `selected` flag.
- Read land and water constraints where needed for occupation checks. Preserve
  the 25 km parent grid's positional uncertainty: a settlement is anchored to
  a candidate with a refinement radius, not placed at a surveyed street point.
- Do not create new physical connections here. Local rural centres may use
  canonical candidate sites that did not win regional urban competition; missing
  candidates remain an upstream issue. Do not infer constructed roads,
  bridges, ferries, ports, or canals from link eligibility or use scores.
- Do not require a species mix, culture, political boundary, name, founding
  date, or historical event. Those are separate authored or generated layers.

## Scenario configuration

Start with a small validated `SettlementSnapshotConfig`:

| Input | Meaning |
| --- | --- |
| `snapshot_seed` | Independent deterministic variation for close site competitions and bounded persistence. |
| `population_fraction_of_support` | Desired world population as a fraction of conservative source-cell support; report any part that cannot be allocated. An explicit absolute target may be a later alternative, never a simultaneous second target. |
| `urban_share` | Desired fraction of target population in regional urban centres; allocation remains limited by source entitlements. The default 0.08 is an early nineteenth-century scenario assumption, not a historical calibration of this world. |
| `rural_centre_share` | Additional fraction in mapped local rural centres; the rest remains in source cells. |
| `centre_concentration` | Scales separate regional and local competition radii, controlling hierarchy without imposing a fixed city count. |
| `minimum_mapped_population` | Smallest reference-person estimate represented as an overworld settlement. Smaller occupation remains in the dispersed field for regional refinement. |
| `persistence_strength` | Bounded, spatially coherent advantage for viable inherited-looking sites, so a few settlements survive outside today's best-ranked opportunities. It does not generate historical claims. |

Keep travel budgets, minimum viability, role cutoffs, and numerical response
curves as documented rule parameters until comparisons demonstrate that users
need to control them. Record units and validate all bounds. Do not expose
`species_mix` or `technology` as required snapshot parameters: the reference
support already uses a defined provisional portfolio, while fixed-mix
nutrition belongs to a later population model.

## Generation sequence

1. **Prepare a conserved population budget.** For each source cell, derive a
   target from its conservative support and the scenario fraction. Preserve
   source IDs and the distinction between assigned and unassigned support.
   Unassigned support is outside major-centre catchments, not empty land; it can
   contribute to dispersed habitation. The sum of source targets is the world
   target before any feasibility shortfall.
2. **Rank and occupy sites.** Score every candidate using local support,
   continuous network measures, access, strategic reasons, neighbouring
   competition, and a bounded seeded persistence term. Decide occupancy once,
   through an explicit spacing and service rule; no earlier Boolean network
   selection is required. Record the components and decision reason for every
   candidate, including strong opportunities left empty and locally viable
   sites with weak regional exchange.
3. **Allocate population from source cells.** Move a source target to an
   occupied centre only along an existing entitlement to that centre, or a
   separately justified feasible reassignment on canonical connections. Start
   with the former. Keep an explicit dispersed remainder at the source and an
   unplaced remainder when neither settlement nor local habitation is viable.
   Cap every source's allocations by its target and every centre's population
   by the support it can actually draw. Never add `developed_support_people` to
   the food budget or count one entitlement at two centres.
4. **Form a hierarchy.** Regional urban candidates compete over a broad radius;
   other viable candidates can become local rural centres under a shorter radius.
   Derive each occupied centre's size and service role
   from allocated residents, service catchment, regional centrality, and
   plausible exchange access. Apply competition so nearby peers do
   not all become equivalent cities. Assign descriptive roles (for example
   local market, regional hub, river exchange, coastal hub) only where the
   underlying evidence supports them. Size classes are presentation labels
   derived from population and role, not independent population generators.
5. **Publish the snapshot.** Export occupied settlements, all candidate
   occupation decisions, a dispersed-population field, provisional village and
   hamlet counts by source cell, source allocation records, shortfall totals,
   and summary metrics. The counts do not place or name the smaller places.
   Expose candidate sites and
   occupied settlements as the two site overlays. The inspector shows support,
   continuous network evidence, allocated population, service role, and reasons.

Infrastructure realization is a follow-on stage. Its inputs can include
occupied endpoints and their traffic, but a developed link alone is not a
built route. The first settlement release can show links as network evidence
without relabelling them roads or ports.

## Retire the centre selection label

Keep network development's clustering, exchange calculation, centre strengths,
and activity measures. They are useful independent of settlement occupancy.
When the settlement layer becomes the default world output, remove the centre
`selected` threshold and its selection reasons and config thresholds from the
production contract. Replace developed-centre counts, map dots, inspector
headings, and export fields with occupied-settlement results; show network
strength as an explanatory metric rather than another kind of place. Update
comparison reports and tests to compare continuous network results and final
occupation. During any schema transition, label legacy `selected` explicitly
as a network diagnostic and never map it to occupancy. Link-use diagnostics
remain network evidence; realized infrastructure is still a separate decision.

## Plausibly evolved without simulated history

Use three visible mechanisms: hierarchy from unequal catchments and access;
competition that concentrates service at a few hubs; and bounded persistence
that sometimes retains a viable site whose present-day score is not best.
Persistence must never override physical feasibility or create population from
nowhere. Use independent deterministic seeds keyed by stable candidate IDs so
iteration order cannot change outcomes. Describe the persistence term as a
scenario assumption, never as evidence of a particular migration, conquest,
or founding event.

## Data and integration contract

Provide an owned typed result with a versioned schema. A settlement record
should include its stable ID, candidate ID, location and refinement radius,
occupied population in reference-person units, size class, roles, service
links, and explanatory score components. Source allocation records must expose
settlement, dispersed, and unplaced quantities. Candidate decisions must also
record rejection reasons so attractive empty sites are explainable.

Add the config to `WorldConfig`, a timed stage after network development, an
explicit `StageContract` with exact upstream field reads, rule-parameter and
causal-atlas entries, export metadata, and a viewer inspector. Keep the result
independent of naming and regional child generation. A regional child may
later resolve the exact site and add villages while conserving the parent's
population and preserving settlement IDs; the current 25 km grid cannot locate
every village credibly.

## Acceptance gates

1. **Accounting:** for every source cell, settlement allocations plus dispersed
   and unplaced population equal its target within tolerance. Summed world
   totals reconcile. No settlement exceeds its accessible source allocation.
2. **Identity and determinism:** every settlement refers to one canonical
   candidate, IDs are unique and repeatable, and changing the snapshot seed
   never changes geography or network development. Reordering input records
   does not change the snapshot.
3. **Feasibility:** occupied sites pass land, local support, and access rules;
   sites with weak network activity state their local reason. Neither a
   potential link nor a high-activity network link is exported as built
   infrastructure.
4. **Interpretation:** reports and UI distinguish candidate sites from occupied
   settlements, and show network measures as evidence rather than an additional
   settlement state. Reference-person estimates, dispersed habitation, and
   unplaced demand remain explicit. No implied species demographics or dated
   history appear.
5. **Map review and sensitivity:** inspect several world and snapshot seeds,
   including islands, sparse interiors, coasts, major rivers, and the world
   seam. Compare settlement counts, size distribution, spacing, urban share,
   shortfall, and sensitivity to each exposed parameter. Reject settings that
   produce uniform town grids, ubiquitous cities, or unsupported empty regions.
6. **Project checks:** stage contracts, causal atlas, export/viewer checks, and
   runtime at the normal 320 × 200 world resolution pass before default
   integration.

## Later work

Add actual infrastructure as explicit constructed assets with investment and
maintenance causes. Add regional refinement that resolves coarse anchors and
places villages and hamlets without changing parent totals. The overworld's
rural counts are provisional guides, not fixed child settlements. Add
folk-specific population only after defining
regional distribution, nutrition, trade, and shared-food accounting; a single
global species mix is insufficient. Cultural names and historical forms then
attach to settlement IDs without altering their physical or accounting facts.
