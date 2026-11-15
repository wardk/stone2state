# Causal model review

*Assessment of the world generator's causal model and its implementation, 2026-09-26. Advisory only: no code was changed.*

Scope: `backend/` (generation stages and evaluators), `backend/model_atlas.py` (the declared causal model), and how the frontend and causal explorer use it. Method and reproduction notes are in the [appendix](#appendix-method).

---

## 1. Executive summary

1. **The atlas describes an idealised model, not the code.** It is hand-written and tied to the code only by symbol name. Nothing checks that a declared relation A → B is a real data dependency. Across the stages the atlas covers, it declares **36 of the 114** cross-layer inputs the code actually reads (about 32%). Resource potential is the worst: 4 of 44. The atlas also exports every node as `implemented` / `structurally_verified` unconditionally (`backend/model_atlas.py:984-985`). This is the main reason the model is hard to assess: the thing you look at to understand the causal structure is not derived from it.
2. **About a third of the executed code has no causal representation.** Fishing, carrying capacity, the resource ledger and settlement allocation have no atlas nodes, and neither do population movement, candidate centres, connections or catchments. Together these are the most game-relevant outputs. Fishing alone reads 17 hydrology and climate fields.
3. **Some quantities have several owners, or several models.**
   - Terrain slope is computed twice (`landscape_foundation.py:363`, `hydrology.py:387`), and the version everyone uses lives on *bedrock*.
   - Aquatic food is modelled three ways: `population_geography.py:268-269` uses flat constants of 55 kg/km² × 0.68, while `fishing.py` uses 650–12,000 kg/km² and a 0.78 edible fraction.
   - River width has two parameter sets, one in hydrology and one in `FishingConfig`.
   - Crop yields are stored at generation time, then recomputed by the carrying-capacity and ledger evaluators.
   - `World.get_resource_potential` re-implements stage-7 formulas by hand to produce its explanations (`world.py:1047-1066`).
4. **Pipeline order hides a missing link.** Resource potential (stage 7) runs before population geography (stage 8), but population geography never reads it. Instead it has its own inline food portfolio, storage loss, thermal and hazard model (`population_geography.py:248-296`), none of which is in config. *Resolved 2026-09-26 by rec 3: stage 8 now reads stage 7 (see §4.1).*
5. **The calibration surface is mostly invisible.** Roughly **790 non-trivial float literals** sit inline in stage code: resource_potential 170, surface_and_soil 147, landscape_foundation 114, population_geography 97, vegetation 95. `FishingConfig` is not part of `WorldConfig`. A world's recorded config therefore doesn't determine most of its behaviour, and nobody can tell which knobs matter.
6. **Much of the model produces outputs nothing downstream consumes.** Examples: soil drainage, carbon and class; most climate components; vegetation nutrient availability; nine population-support subfields; entitlements and flows. These are display-only, which is fine, but each one is presented as a causal quantity.
7. **Outcome diagnostics suggest some sub-models barely affect results.**
   - Grain monoculture wins about 80% of cells for every plant-eating species.
   - Catfolk wins pastoral meat in 100% of cells, because its plant-only scenarios are infeasible by construction.
   - Median labour is 25–55 h/person/year against a 2,000 h capacity, so the labour constraint probably never binds.
   - Otterfolk is defined (`food_catalog.py:280`) but doesn't appear in the checked-in outcome analysis.
8. **For a 1790s travel sandbox, effort is concentrated in the wrong places.** The physical and nutritional layers are deep. The layers a traveller actually experiences are still "potential only": roads, towns, markets, polities, and travel time along real routes.

All 167 tests pass (`py -m unittest discover -s tests`, 31 s). But the atlas tests check the atlas against itself and against wording, not against the code (§3.4).

---

## 2. The pipeline as implemented

Orchestrated by `backend/generation.py:21-115`. Timings are for the default 320×200 grid (25 km cells), seed 12345, measured this session.

| # | Stage (entry point) | Reads from upstream (actual) | Main outputs | Time |
|---|---|---|---|---|
| 1 | Landscape foundation (`landscape_foundation.generate_landscape_foundation`), covering tectonics, elevation and bedrock | — | plates, crust, elevation components, bedrock provinces and rock properties, **slope** | 0.7 s |
| 2 | Climate (`climate.generate_climate`) | elevation_m (raw array) | temperature components, winds, moisture, annual + seasonal precipitation | 0.6 s |
| 3 | Hydrology (`hydrology.generate_hydrology`) | elevation_m, annual + seasonal precipitation (raw arrays) | routing, lakes, discharge, perenniality, rivers, secondary reaches, floodplains, estuaries | 1.3 s |
| 4 | Surface & soil (`surface_and_soil.generate_surface_and_soil`) | 4 climate fields, 6 hydrology fields, 8 bedrock fields | erosion, sediment, parent material, 15 soil fields | 0.1 s |
| 5 | Vegetation (`vegetation.generate_vegetation`) | 4 climate, 4 hydrology, 6 soil | growing season, moisture, productivity, cover, biomass, flammability, biome | 0.01 s |
| 6 | Food production potential (`agriculture.generate_food_production_potential`) | climate temperature, 2 vegetation, 6 soil, slope, 2 hydrology | yield + 7 suitability factors per crop; land-capability partition | 0.05 s |
| 7 | Resource potential (`resource_potential.build_resource_potentials`) | about 44 fields from every earlier layer, **and runs the whole fishing model** (`resource_potential.py:322`) | 39 normalised opportunity fields, exceptional formations | 0.3 s |
| 8 | Population geography (`population_geography.generate_population_geography`) | about 25 fields; **not** stage 7's layer | support, movement costs, candidate centres, connections, catchments | **8.1 s** |

Population geography takes 73% of generation time.

**On-demand evaluators** (from `World` in `backend/world.py`):
- `estimate_carrying_capacity` (:1096) and `get_resource_ledger` (:1134) both rebuild a per-cell food environment and recompute yields.
- `get_resource_ledger` also rebuilds the whole-world fishing model on every call. That takes 0.14 s, against 0.001 s for the same call without fishing, because `fishing_flows_for_cell` is called without `access=` (`world.py:1164`, `fishing.py:526`).
- `evaluate_settlement` (:1176) sits on top of the ledger.

```mermaid
flowchart TD
  LF[1 Landscape foundation<br/>tectonics · elevation · bedrock · slope]
  CL[2 Climate]
  HY[3 Hydrology]
  SS[4 Surface & soil]
  VE[5 Vegetation]
  AG[6 Food production potential<br/>+ land capability]
  RP[7 Resource potential]
  FI([Fishing model<br/>no atlas nodes · not in WorldConfig])
  PG[8 Population geography]
  EV([On-demand: carrying capacity · ledger · settlement<br/>no atlas nodes])
  OUT[(export / viewer only)]

  LF --> CL & HY & SS
  CL --> HY & SS & VE & AG & RP & PG
  HY --> SS & VE & AG & RP & PG & FI
  LF -- slope, rock props --> AG & RP & PG
  SS --> VE & AG & RP & PG
  VE --> AG & RP & PG
  AG --> RP & PG & EV
  FI --> RP
  FI --> EV
  RP -. not consumed .-> OUT
  PG -. not consumed .-> OUT
```

The stage order is a clean DAG with no feedbacks, as the brief intended. The complexity comes from **fan-in**, not cycles. Stages 7 and 8 each reach back into every earlier layer, including slope stored on bedrock, instead of consuming a small interface from their immediate predecessor.

---

## 3. Atlas vs implementation

### 3.1 How the atlas is built

`backend/model_atlas.py` declares 8 subsystems, 123 nodes, 250 relations, 3 gates, 2 modifiers, 13 relation enrichments, 1 feedback loop and 1 omission. It has only three ties to the code:
- each node's module and symbol must exist (`validate_atlas`, `:870-888`);
- `inspect.getsourcelines` resolves line numbers;
- each `output_field` must be an exported column, but only when the world export calls it. The standalone `export_model_atlas` skips this check.

Several of its exported values are nominal:
- Every node is exported as `implemented` / `structurally_verified` (`:984-985`).
- A relation's "implementation reference" is simply its **target** node's function (`:998`), not the code where the source is actually read.
- About 15 soil nodes share one source function, `_soil_layer`.

### 3.2 Measured coverage

This session I derived a field-level dependency list from the code, by walking the AST for layer-attribute reads per module. I then compared it with the atlas's cross-subsystem relations, mapped through each node's `output_field`.

| Consuming stage | Real inputs | Declared | Both | Real but undeclared | Declared but not found |
|---|---:|---:|---:|---:|---:|
| surface_and_soil | 18 | 12 | 9 | 9 | 3 (see below) |
| vegetation | 14 | 9 | 8 | 6 | 1 |
| agriculture | 13 | 8 | 8 | 5 | 0 |
| resource_potential | 44 | 4 | 4 | **40** | 0 |
| population_geography | 25 | 8 | 7 | **18** | 1 (mapping artefact) |
| fishing (evaluator) | 17 | 0 | 0 | 17 | — |
| carrying capacity / ledger / settlement | via `cell_food_environment` | 0 | 0 | all | — |

Climate and hydrology receive raw arrays from `generation.py`, so their inputs are explicit in the call site and consistent with the atlas. The one exception is that seasonal precipitation is not declared as a hydrology input.

**Examples of real inputs the atlas doesn't declare:**
- **Agriculture:** soil depth, coarse fragments, erosion risk and the lake mask, which are all land-capability inputs. The land-capability partition itself has no node.
- **Vegetation:** seasonal precipitation, seasonal temperature amplitude, floodplain fraction, perenniality, secondary channel area.
- **Population support:** tree cover and biomass (fuel), seasonal precipitation (reliability), inundation and erosion risk (hazard), all three aquatic areas, and the land-capability fractions (`population_geography.py:248-296`). The atlas lists only freshwater, the five crops, temperature, slope and waterlogging.
- **Resource potential:** each of the 39 fields gets one parent chosen by *family* (`model_atlas.py:682-693`). `resource_potential.py` declares per-resource `contributing_inputs` (field at `:54`, values in `DEFAULT_RESOURCE_DEFINITIONS` from `:76`), but the atlas ignores them.

**Declared relations that are stale or misplaced:**
- `hydrology.accumulation → vegetation.moisture` (`model_atlas.py:624`) is stale. The code deliberately stopped using flow accumulation for vegetation, and says why (`vegetation.py:74-79`).
- `hydrology.floodplain_area_time → soil.seasonal_flood_exposure` (`:604`) is misplaced. Seasonal flood exposure is computed in *agriculture* (`agriculture.py:323-327`), not in soil. The same field is claimed by two nodes, `soil.seasonal_flood_exposure` (`:342`) and `agriculture.flood_overlap` (`:420`).
- Two nodes have no output field and can't be checked: `tectonics.motion` and `soil.weathering`.

### 3.3 Parallel explanation sources

The per-cell "why is this here?" explanations come from four places that can drift apart independently:
1. the generic atlas-driven listing of incoming relations (`frontend/app.js:1419-1422`);
2. six hand-written layer renderers with their own prose, formulas and thresholds (`frontend/app.js:1237-1416`);
3. `World.get_resource_potential` contributor lists, which re-implement stage-7 formulas with their own constants: slope `/90`, `log1p(600)`, biomass `/16` (`world.py:1047-1066`);
4. provenance tuples inside population geography (`population_geography.py:102`).

*Resolved 2026-09-27 by rec 6 (§9), except the population-geography labels, which are kept as labels.*

### 3.4 What the tests prove

`tests/test_model_atlas.py` and the atlas part of `tests/test_export.py` check:
- that ids are unique and endpoints resolve;
- a handful of hand-listed edges that must be present or absent (checked against the atlas itself);
- exact label wording;
- two behavioural checks on `agriculture.py`, which are not compared with the atlas's curve parameters.

One modifier claims `behaviorally_tested` on the strength of a wording test (`model_atlas.py:742`). **No test would fail if the code gained or lost a real dependency.**

### 3.5 Update (2026-09-26): the atlas is now checked against the code

Recommendation 1 has been implemented; §3.1–3.4 describe the state before it.

**How the check works**
- Each stage module declares a `CONTRACT`: the `"<layer>.<field>"` references it reads. There are also two evaluator contracts: `agriculture.CELL_FOOD_ENVIRONMENT_CONTRACT` and `fishing.FISHING_CONTRACT`. The machinery is in `backend/stage_contracts.py`.
- `tests/test_stage_contracts.py` generates two small worlds with a `ReadTracer`, which records every layer attribute a stage actually reads, and fails unless the traced reads equal the declared reads.
- `check_atlas_against_contracts` (`backend/model_atlas.py`) fails the export on two kinds of contradiction:
  - a node placed in a subsystem that does not produce its field;
  - a cross-subsystem relation into a stage that does not read its source.
- Reads the atlas doesn't describe yet are recorded in `backend/atlas_gaps.py`. The test fails on any new gap, and also on a closed gap that hasn't been removed from the list.
- The subsystem graph is derived from the contracts. It now includes hydrology → agriculture, which the hand-written list lacked.

**Status flags are now computed**
- Cross-subsystem relations are `implemented` / `contract_verified`.
- Relations within one stage are `declared` / `unverified`, because stage contracts can't see inside a stage.
- `behaviorally_tested` is kept only where the cited tests exist.

**Fixed while doing this**
- Removed the stale relation `hydrology.accumulation → vegetation.moisture`.
- Merged the misplaced `soil.seasonal_flood_exposure` into `agriculture.flood_overlap`.
- `hydrology.lakes` now refers to `lake_id`, the field the code actually reads.
- Added an `agriculture.land_capability` node with its 9 inputs.
- Dropped the modifier evidence that was only a wording test.

**Coverage now** (from the exported atlas `coverage.stages`, using traced reads):

| Stage | Reads (traced) | Covered by atlas | Undeclared (node exists) | Unmodelled (no node) |
|---|---:|---:|---:|---:|
| climate | 1 | 1 | 0 | 0 |
| hydrology | 3 | 2 | 0 | 1 |
| surface_and_soil | 19 | 11 | 0 | 8 |
| vegetation | 15 | 8 | 5 | 2 |
| agriculture | 13 | 13 | 0 | 0 |
| resource_potential | 52 | 5 | 28 | 19 |
| population_geography | 25 | 9 | 12 | 4 |
| evaluator: cell food environment | 14 | — | — | — |
| evaluator: fishing | 16 | — | — | — |

- **Generation stages:** 49 of 128 reads are described (38%).
- **Known gaps:** 81 in total.
- **Relations (257):** 122 are cross-subsystem and backed by a contract read, 134 are declared within a single stage, and 1 is an omission. By verification status: 118 `contract_verified`, 11 `behaviorally_tested`, 127 `unverified`, 1 `reviewed`.
- **Tracing vs the AST script:** tracing found reads the AST script used for §3.2 missed, such as soil reading flow accumulation, and resource potential reading the fishing model's hydrology inputs. The two sets of counts are therefore not directly comparable.

---

## 4. Structural problems

| Problem | Where | Why it matters |
|---|---|---|
| Slope is owned by bedrock | `landscape_foundation.py:363,421`; consumed by soil, agriculture, resource potential and population geography | A terrain property sits in the geology object, so dependency reading is misleading. There is a second slope on filled elevation in `hydrology.py:387`. |
| Evaluator runs inside generation | `resource_potential.py:303-322` builds the full fishing model | Settlement-side logic hides inside a "natural opportunity" layer. The result isn't stored, so export (`export.py:94`) and every ledger call rebuild it. |
| Stage 8 ignores stage 7 | `population_geography.py:725` imports one helper from resource_potential; `coastal_transport_opportunities` is computed in both stages | The order implies a dependency that doesn't exist. Two coastal-access computations can diverge. |
| Two food models for population | `population_geography.py:255-269` (inline portfolio 0.38/0.20/0.22/0.08/0.12, storage 0.72, aquatic 55 × 0.68) vs `food_catalog` + `carrying_capacity` + `fishing` | Candidate towns are placed by one food model, and settlements are sized by another. |
| Yields recomputed | `carrying_capacity.py:318`, `resource_ledger.py:219` call `calculate_yield` again; land capability is re-derived as a fallback | Two code paths must stay equivalent, and no test compares them. |
| Inconsistent land masks | `vegetation.py:48`, `resource_potential.py:233,344`, `surface_and_soil.py:81` use `elevation ≥ sea level` (lakes count as land); agriculture and population geography exclude lakes | Lake cells get vegetation and resource values but no food or population. |
| Unused or decorative config | `PopulationGeographyConfig.food_technology_id` is never read (`world.py:268`); `reference_portfolio_id` is a label only, because the real portfolio is hard-coded | The config gives a false sense of control. |
| Duplicate helpers | `_source_order` (hydrology, surface_and_soil), `_smooth_periodic` (climate, elevation) | Minor, but the brief asks for centralised shared logic. |

### 4.1 Update (2026-09-26): ownership sweep

A systematic pass for quantities with more than one owner, run before acting on recommendation 2. The table below replaces rec 2's original five examples.

**Method**
1. Searched for repeated computations: slope from elevation, land and water masks (`sea_level`, `lake_id`), major-channel thresholds, channel-width formulas, `calculate_yield` and `derive_land_capability_fractions` call sites, fishing builders, coastal masks.
2. Listed private helpers defined in more than one module.
3. Compared config classes for parameters with the same meaning.
4. Compared `World` getters and `frontend/app.js` layer renderers with the stage formulas they explain.
5. Read the population-geography support and movement code side by side with resource potential and the evaluators, looking for *semantic* duplicates (the same concept under different names and formulas).

Steps 1–4 are mechanical and should be complete for the patterns searched. Step 5 depends on judgment and is best-effort: rows marked *semantic* are where reasonable people could decide the two quantities really are different.

**Kinds**
- *Recomputed*: the same code or formula runs in several places. The results agree today but can drift apart.
- *Divergent*: different formulas or thresholds for the same concept. The results already disagree.
- *Unstored*: the owning stage computes the quantity but doesn't store it, so consumers re-derive it.
- *Misplaced*: the only owner is in the wrong layer.

| # | Quantity | Current owners | Kind | Proposed owner | When |
|---|---|---|---|---|---|
| O1 | Land / lake / ocean classification | Re-derived in about 20 places: `agriculture.py:258,316`, `population_geography.py:250,300,365`, `fishing.py:244,399`, `vegetation.py:64-66`, `surface_and_soil.py:81,145`, `resource_potential.py:233,376`, `export.py:167,180`, `world.py:863,1232`, the analysis scripts and `frontend/app.js:1370`. Vegetation, soil, agriculture, population geography and fishing handle lakes correctly. Resource potential counts lakes as land, so terrestrial fields are non-zero on lakes (`resource_potential.py:494`) and lake shores are not coastal (`:204`). Export's land-cell counts include lakes. | Recomputed + divergent | Hydrology stores one surface class (ocean / lake / land); everyone reads it | Now |
| O2 | Coast adjacency | `resource_potential.coastal_masks` (`:204`), where lakes count as land; population-geography movement (`population_geography.py:314`), where lake cells next to land get *sea* coastal movement cost | Divergent | Derived once from O1 | With O1 |
| O3 | Terrain slope | `landscape_foundation.py:364` (central difference on raw elevation, stored on *bedrock*); `hydrology.py:387` (maximum adjacent gradient on filled elevation, used only for floodplains, not stored) | Misplaced + two definitions | Elevation / terrain owns slope. Either rename hydrology's version as a distinct filled-surface gradient, or switch it to the stored slope | Now |
| O4 | Major-channel mask | Computed in `hydrology.py:774` but not stored; re-derived with the same thresholds in `fishing.py:244` and `frontend/app.js:1370` | Unstored | Hydrology stores it | Now |
| O5 | Channel width | Secondary channels: `hydrology.py:445` with `HydrologyConfig.secondary_*`, stored. Major rivers: `fishing.py:164` with `FishingConfig.river_*`, not stored. Same power law, two parameter sets, one per channel class. | Misplaced | Hydrology owns hydraulic geometry for both classes and stores major-river width; fishing reads it | Now |
| O6 | Aquatic food per cell | `population_geography.py:269` (aquatic area × 55 kg/km² × 0.68); `fishing.py` (per-water-body catch, 650–12,000 kg/km², 0.78 edible). Resource potential already reads fishing (`resource_potential.py:464`). | Divergent | Fishing | Done (rec 3) |
| O7 | Terrestrial food → people | `population_geography.py:255-266` (fixed five-crop portfolio, storage 0.72, `annual_food_equivalent_kg_per_person` = 300) vs `carrying_capacity` (species energy requirement, scenarios, per-system losses). `food_technology_id` is unused. | Divergent (*semantic*) | Food catalog + carrying capacity, or an explicitly simplified proxy of it | Done as folk-neutral catalog proxy (rec 3) |
| O8 | Allocation → yield → losses chain | Implemented twice: `carrying_capacity.py:256-330` and `resource_ledger.py:131-265`. Each has its own capability fallback, allocation, `calculate_yield` call, conversion loss and processing and storage survival. They already differ in one place: the ledger defaults a missing land-class weight to 1.0 (`resource_ledger.py:217`), where carrying capacity raises an error. | Recomputed + divergent | One allocation-and-yield function that both evaluators consume | Now, unless rec 7 collapses the evaluators first |
| O9 | Stored yields and land capability | Stage 6 stores them; `carrying_capacity.py:318` and `resource_ledger.py:219` recompute yields; both keep a fallback that re-derives land capability (`carrying_capacity.py:258`, `resource_ledger.py:136`); seasonal flood exposure is computed in both `agriculture.py:280` and `:357` | Recomputed | Evaluators read the stored environmental factor × technology multiplier | With O8 |
| O10 | Navigability | `resource_potential.py:246` (continuous: discharge, perenniality, seasonality, gradient, lakes, estuaries); `population_geography.py:312` (binary: discharge ≥ 12 and perenniality ≥ 0.42, or lake). Both are computed in the same stage-8 run, and stage 8 uses only the binary one. | Divergent | Hydrology or one transport field that both read | Done: stage 7 field (rec 3) |
| O11 | Freshwater access | `population_geography.py:180-247` (routed shortest-path access plus local runoff); `resource_potential.py:459` (local formula of discharge, perenniality and runoff) | Divergent | Population geography's routed model (the richer one); resource potential reads it | After rec 3 |
| O12 | Fuel availability | `population_geography.py:281` (tree cover, tanh(biomass / 12)); `resource_potential.py:445` fuelwood (woody cover, biomass / 16, productivity) | Divergent | Resource potential's fuelwood | Done (rec 3) |
| O13 | Terrain workability from slope | Land capability `agriculture.py:93,102` (30–300 m/km ramp, exp(−s/130)); `resource_potential.py:385` (1 − ramp 12–90); `population_geography.py:276` (1 / (1 + (s/85)^1.7)); `world.py:1051` (1 − s/90). Per-crop slope tolerance and travel costs are legitimately separate. | Divergent (*semantic*) | Decide whether one "workable terrain" field exists; if so, the terrain layer owns it | After rec 3 |
| O14 | Fishing model | Built in `resource_potential.py:335-354`, in `export.py:94`, and on every ledger call (`world.py:1164`) | Unstored | Built once and stored or cached (rec 5) | Rec 5 — done 2026-09-27: cached on `World`; stage 7 still builds its own during generation |
| O15 | Coastal transport fields | One shared function, `coastal_transport_opportunities`, called by both resource potential (`:377`) and population geography (`:751`). Same code, so the results can't diverge; this is only duplicate work. | Recomputed | Resolved by rec 3 | Done (rec 3) |
| O16 | Explanation formulas | `world.py:1047-1066` re-implements stage-7 contributors with different constants (for example "approachable terrain" 1 − s/90 vs the stage's 1 − ramp 12–90); `frontend/app.js` layer renderers restate hydrology formulas and thresholds in prose | Divergent | Stage metadata (rec 6) | Done 2026-09-27 (rec 6) |
| O17 | Shared helpers | `_source_order` (hydrology, surface_and_soil), `_smooth_periodic` (climate, elevation), `_fieldnames` and `_selected_ids` (both analysis scripts) | Recomputed (code, not quantities) | One shared utility module | Any time |

**Corrections to §1 and §4**
- *Land masks (§4):* vegetation does not count lakes as land. It builds a `terrestrial` mask excluding lakes (`vegetation.py:66`). Soil treats lakes as a third class deliberately. The real divergence is in resource potential, coastal adjacency and export counts (O1, O2).
- *Coastal access (§4):* stage 7 and stage 8 call one shared function, so the two computations can't diverge. The actual divergence nearby is navigability (O10).
- *River width (§1 item 3):* there aren't two models of one width. There is one power law applied to two channel classes, and the major-river version is owned by the fishing evaluator instead of hydrology (O5).

**Update (2026-09-26): "Now" items implemented** (O1–O5, O8, O9). All 176 tests pass.
- **O1.** Hydrology stores `surface_class_code` (ocean / lake / land; constants in `backend/surface_classes.py`). Every stage after hydrology, `World`, export and the analysis scripts read it. Only climate and hydrology still use the sea-level test, because they run before lakes exist. Resource definitions gained an `inland` domain (land plus lakes) for freshwater reliability, water power and navigability. `terrestrial` now means dry land only.
- **O2.** `coastal_masks` takes the surface class, and population-geography movement uses its coastal-water mask. Lakes are no longer sea coast.
- **O3.** `slope_m_per_km` moved from `BedrockLayer` to `ElevationLayer`. Surface & soil and agriculture now receive the elevation layer, and agriculture no longer takes bedrock. Hydrology's floodplain gradient is kept on purpose as a different quantity and renamed `_filled_surface_gradient_m_per_km`.
- **O4.** Hydrology stores `major_channel`, and fishing reads it. The river-graph fallback for legacy fixtures is gone. Not yet changed: the frontend's copy of the thresholds (`frontend/app.js:1370`). Its JS check builds synthetic cells, and the viewer needs a regenerated `output/world.json` first, so it moves to rec 6.
- **O5.** The width power law is `hydrology.channel_width_m`, shared by both channel classes. Major-river parameters moved from `FishingConfig.river_*` to `HydrologyConfig.major_*`. Hydrology stores `major_channel_width_m`, and fishing reads it.
- **O8.** `backend/production.py` is the single chain for land capability, allocation, yield, conversion, post-harvest losses and labour. Carrying capacity adds species digestion on top, and the ledger adds flow records. A third copy of the allocation logic in `analyze_outcomes.py` uses it too. Allocation validation is now strict for both evaluators, so the ledger's silent 1.0 default weight is gone.
- **O9, done differently.** Evaluators still call `calculate_yield`: it runs the same function stage 6 uses on the same stored inputs, so the two can't diverge, and `CellFoodEnvironment` is deliberately storage-independent so hand-built cells work. The land-capability fallback and seasonal flood exposure now each have one implementation.

**Measured effect on the default world** (seed 12345; outputs from before and after compared):
- Unchanged: slope, soil, vegetation, crop yields, fishing catch (all 6,044 stocks), population support, candidate centres, connections, and all 4,428 sampled carrying-capacity and ledger results.
- Changed:
  - Dry-land resource fields are now zero on lake cells (about 330 cells per field).
  - Exceptional formations are now scored over dry land only, so a few moved and the count went from 24 to 22. This accounts for the larger changes in salt, tin, glass silica and building stone.
  - 181 lake cells lost sea-coast sailing cost.
- Atlas: new nodes `hydrology.surface_class`, `hydrology.major_channel` and `hydrology.major_channel_width`. The five relations that described the old reads now start from them. Three gaps closed. One gap was added: `population_geography ← elevation.elevation_m`. It was previously covered by a land-mask relation that is no longer true, and the remaining read (connection relief) has no atlas node.

**What changes in the plan**
- O5 turned out to be independent, so it moves from "wait" to "now".
- O8 is new, and it is the largest mechanical duplicate: two full evaluator chains.
- O10–O13 are new, and they all sit in population geography. Together with O6 and O7, they show stage 8 re-models much of what earlier stages already provide, which strengthens rec 3.

**Update (2026-09-26): rec 3 decided — population geography consumes resource potential.** All 184 tests pass.
- **Decision.** Stage 8 reads stage 7; resource potential is no longer a terminal layer. Placement is still crude, and other resources (salt, metals, stone, harbours) may later shape it, so stage 7 stays whole and before stage 8.
- **Folk-neutral placement.** The folk are mostly human, so where major settlements go should not depend on which folk live there. O7 becomes a deliberate split rather than a divergence: stage 8 uses a species-neutral proxy, and species-aware models (`SPECIES`, carrying capacity, a future folk stage) sit downstream. A test asserts stage 8 does not reference either.
- **Resolved:**
  - **O6.** Aquatic food is the layer's new `aquatic_edible_food_kg_year` (conserved fishing entitlements × edible fraction) ÷ kg per person. This is about 1,000× the old value, which used 55 kg/km², but still about 0.15% of total support.
  - **O10.** Navigable water is `by_resource["navigability"] ≥ navigable_water_threshold` (0.25, about 98% cell agreement with the old binary rule), or lake.
  - **O12.** Fuel is `by_resource["fuelwood"]` (r ≈ 0.87 with the old formula).
  - **O15.** Harbour and estuary scores come from `by_resource`; the second `coastal_transport_opportunities` call is gone. Estuary scores are now zero off coastal cells, matching the field's domain.
  - **O7, as a proxy.** The portfolio shares, storage factor and 300 kg per person moved to `food_catalog.REFERENCE_PORTFOLIOS`, selected by `reference_portfolio_id`. `food_technology_id` now applies the technology's per-system yield multipliers, as carrying capacity does. The config field `annual_food_equivalent_kg_per_person` is removed.
- **New:** `resource_attraction_weights` multiplies candidate scores by 1 + Σ weight × potential (empty by default).
- **Still open:** O11 (move routed freshwater upstream so stage 7 can read it) and O13 (whether one workable-terrain field exists).
- **Measured effect** (default world size; before vs after):
  - Seed 7: 324 → 327 candidates, 293 unchanged.
  - Seed 12345: 267 → 271 candidates, 262 unchanged.
  - Conservative support rises about 14%, almost entirely from the improved-preindustrial yield multipliers that were previously configured but ignored.
  - River-port candidates fall about 6%, because the continuous navigability field is slightly stricter.
- **Atlas:** resource-potential nodes now map to `resource_potential.by_resource`. A new node, `resource_potential.aquatic_food_catch`, feeds population support, as does `fuelwood`. Four population-geography gaps closed.

---

## 5. Outputs with no downstream consumer

These are read only by export, the atlas or `World` getters:
- **climate:** the temperature component effects, continentality, atmospheric moisture, background and orographic precipitation, wind
- **hydrology:** filled elevation, seasonal discharge, secondary channel length and width, river nodes
- **soil:** silt fraction, base saturation, permeability, drainage class, carbon storage capacity, soil class
- **vegetation:** nutrient availability (agriculture uses soil nutrients instead), bare ground
- **bedrock:** geologic episodes
- **population:** nine support subfields, ford suitability, entitlements, potential flows, network diagnostics, and `known_omission_count`, which isn't even exported

Component fields such as the temperature effects are legitimately explanatory. The rest are candidates to be labelled *diagnostic* in the atlas, or dropped.

---

## 6. Calibration surface

Non-trivial float literals in stage code, excluding 0, 0.5, 1 and 2, counted by AST:

| Module | Inline floats | Module | Inline floats |
|---|---:|---|---:|
| resource_potential | 170 | climate | 34 |
| surface_and_soil | 147 | fishing | 32 |
| landscape_foundation | 114 | elevation | 27 |
| population_geography | 97 | agriculture | 20 |
| vegetation | 95 | settlement | 20 |
| hydrology | 14 | resource_ledger | 12 |

Not every literal is a knob, but most in the top five are weights, ramps or thresholds. Examples:
- vegetation PET `260 + 1250·heat + 18·amplitude`
- a ±6% productivity jitter (`vegetation.py:123`)
- population travel speeds and slope scales (`population_geography.py:306-321`)
- navigability thresholds of discharge ≥ 12 and perenniality ≥ 0.42

Hydrology is the model citizen here: its thresholds live in `HydrologyConfig` and carry exported units (`export.py:55-89`).

---

## 7. Behavioural red flags

These came from a historical `output/outcome_analysis/summary.md`, with code-level explanations where found. That generated file is ignored by Git and is absent from a fresh checkout. I did not re-run the outcome analysis.

- **Grain monoculture wins about 70–82% of cells for every plant-eating species.** Median leads are 15–24%. This is consistent with cultivable fields making up 50% of the average cell while wet ground and orchard ground make up only 4% and 1%. The land partition, rather than species or climate, is plausibly driving the "winner".
- **Catfolk: pastoral meat wins 100% with a 100% lead.** This is by construction: plant-only diets are infeasible, as the summary itself notes. It adds no information to diversity statistics.
- **Labour: median 25–55 h/person/year against a 2,000 h/person capacity.** Grain costs 160 h/ha/year (`food_catalog.py:98`). The field labour per person is arithmetically plausible, but it leaves out threshing, milling, carting, fuel and building, so the labour constraint in `settlement.py` probably never binds. *Unverified:* I did not scan for cells where it binds.
- **Otterfolk is missing from every outcome file.** It is defined in `food_catalog.py:280` and relies heavily on fish (digestibility 0.98). `carrying_capacity.py` has no fishing input at all, so otterfolk can't be evaluated there on its strengths. *Unverified:* the outputs may simply be stale.

---

## 8. Fit for a 1790s travel sandbox

The brief's own test (only add detail that affects player decisions, coherence, history, variation or atmosphere) applied per subsystem:

| Subsystem | What a traveller would feel | Assessment |
|---|---|---|
| Tectonics, elevation | Mountain ranges, passes, coasts | **Keep.** Foundational and cheap (0.3 s). |
| Climate | Seasons, rain, snowbound passes | **Keep.** Seasonal outputs matter more than the component breakdown. |
| Hydrology | Rivers to ford, ferry or navigate; floods | **Keep.** Core for 1790s travel. Well configured. |
| Surface & soil (15 fields) | Mostly indirect, through farming | **Freeze.** Several outputs have no consumer; 147 inline constants. |
| Vegetation | Forests, heath, fuel, biome atmosphere | **Keep, but simplify.** The cheap and useful parts are biome and cover. |
| Food production + land capability | Rich vs poor country, where towns grow | **Keep.** This is the main driver of human geography. |
| Resource potential (39 fields) | Mines, quarries, timber, fisheries → trades and towns | **Question.** Nothing consumes it. Either wire it into settlements and trade or park it. *Wired into population geography 2026-09-26 (rec 3).* |
| Population geography | Where towns and routes *could* be | **Keep and make central.** It is the bridge to gameplay, but it runs on its own shadow food model (§4). |
| Carrying capacity / ledger / settlement (5 folk species, 8 scenarios, 2 technologies) | Town sizes and diets | **Question the depth.** Nutrient-level, per-species optimisation is far finer than anything a traveller perceives. The outcomes are dominated by one scenario. |
| *Missing* | Roads and turnpikes, towns and villages, markets and prices, polities and borders, travel time along actual routes | Not implemented. Population geography deliberately stops at "potential connections". |

The brief's hierarchical and lazy-refinement principles (region → landscape → local, parent constraints, overrides) are not yet present. Everything is one 25 km grid generated eagerly. That is fine for now, but it means today's complexity sits entirely at the coarsest level.

---

## 9. Recommendations (prioritised)

1. **Make the atlas verifiable before extending the model.** *Done 2026-09-26 via stage contracts and read tracing; see §3.5.* Either generate the relation list from code, for example by having each stage declare `inputs=` / `outputs=` field tuples that are checked at runtime, or add a test that runs the dependency extraction used for this report and fails on undeclared or stale edges. Drop the hard-coded `implemented` / `structurally_verified` flags, or compute them. Until this is done, every other assessment has to be redone by hand.
2. **Give each quantity one owner.** The full list is the ownership table in §4.1 (O1–O17), which replaces the five examples originally given here. Suggested order:
   - **Now (independent):** one surface classification and coast mask (O1, O2), slope on terrain (O3), stored major-channel mask and major-river width in hydrology (O4, O5), one evaluator allocation-and-yield chain that reads stored yields (O8, O9). *Done 2026-09-26; see the update in §4.1. The frontend part of O4 moved to rec 6.*
   - **After rec 3:** population geography's parallel models of aquatic food, food per person, navigability, freshwater, fuel and workability (O6, O7, O10–O13). Settle them in one redesign, not one by one.
   - **Covered by other recommendations:** fishing built repeatedly (O14, rec 5), coastal transport recomputed (O15, rec 3), explanation formulas (O16, rec 6).
3. **Decide what stage 8 depends on.** Either population geography consumes the resource-potential and food-catalog outputs, or resource potential moves out of the generation path until something needs it. *Decided 2026-09-26: stage 8 consumes both, with a folk-neutral catalog proxy; see the rec 3 update in §4.1. O11 and O13 remain.*
4. **Lift the population-geography and resource-potential constants into config**, following the hydrology pattern, and put `FishingConfig` into `WorldConfig`. Then run a one-at-a-time sensitivity sweep to find the handful of knobs that actually move outcomes. The rest can be frozen as constants with a comment.
   *Done 2026-09-27.* `FishingConfig` is now `WorldConfig.fishing` (defined in `world.py` because of the `world → fishing → … → agriculture → world` import cycle; `fishing.py` re-exports it), and every caller passes the world's config. Population-geography constants moved into `PopulationGeographyConfig` (package 1.3.0). For resource potential, only the knobs behind fields that population geography reads (fuelwood, navigability, sheltered harbour, estuarine access) moved into `ResourcePotentialConfig` (package 1.1.0). The other 35 fields' weights stay inline, frozen with a comment, because nothing reads them. `backend/sensitivity_sweep.py` perturbs each numeric knob ×0.8 and ×1.25 on three seeds at 320×200 and scores the largest one-sided elasticity over twelve population-geography metrics (`output/sensitivity/summary.md`). The 55 lifted knobs that scored below 0.005 went back to module constants, each with a comment. Default output is bit-identical throughout.
   - **Strongest knobs:** `candidate_service_radius_km`, `port_role_threshold`, the harbour shelter and relief weights, `harbour_candidate_threshold`, the catchment budget and remote tail, the food-land fractions, fishing `edible_fraction` and coastal catch, foot speed, and high-flow reliability.
   - **Dead mechanisms the sweep exposed:** foot travel is cheaper than pack or wagon travel everywhere, so pack and wagon shape parameters never affect catchments or flows. `estuarine_access` is stored on candidates but drives nothing. Harbour-role, obstacle, transfer and canal thresholds only write labels.
   - **Kept in config despite scoring zero:** knobs that existed before rec 4 (`harbour_role_threshold`, `local_catchment_budget_hours`, the candidate and harbour minimum support, and the exceptional-formation settings).
   - **Evaluator-only fishing knobs** (processing, storage, labour) weren't swept, because no generated outcome reads them.
5. **Cache the world fishing model on `World`**, since it is rebuilt on every ledger call. This is a correctness-neutral speed-up for direct callers of `World.get_resource_ledger` / `evaluate_settlement` (tests, API and interactive use); the batch scripts (`analyze_settlements.py`, `export.py`) already passed a precomputed `access=`.
   *Done 2026-09-27.* `World.fishing_access()` builds the `WorldFishingAccess` on first use and keeps it in a private field (excluded from init, repr and comparison, so `dataclasses.replace` yields an uncached copy). `get_resource_ledger` and `world_to_dict` use it. On seed 12345 at the default grid, the first fishing ledger call still takes 0.14 s; later calls take 0.0004 s. The stage-7 build in `resource_potential.py` runs during generation, before a `World` exists, so it still builds its own (once per world). A test checks that the cached ledger equals one built from a fresh access on a fished cell.
6. **Give the explanation in one place:** derive frontend and `World` explanations from the atlas or stage metadata, not from parallel prose and re-implemented formulas.
   *Done 2026-09-27.* Stage code owns every number and decision it explains; `World`, the atlas and the viewer read published metadata or stored results. All 204 tests pass. Every generated array and cell column is bit-identical on seeds 7 and 12345; the export only gains fields and loses the free-text `contributing_inputs`.
   - **Rule parameters.** Fixed stage numbers the viewer quoted are now named constants the stage computes with: the precipitation ceiling, the ocean minimum moderation, the elevation limits, the parent-material slope, deposition and flow-concentration thresholds, and the days per year. Each stage publishes them as `RULE_PARAMETERS` next to its `CONTRACT` (`RuleParameter` in `generation_result.py`). `stage_contracts.all_rule_parameters()` resolves them by name, never by copy, and the export writes them to `world.rule_parameters`. The viewer reads them through `rule(id)`. Configurable numbers stay in the exported config.
   - **Decisions stored, not re-run.**
     - Hydrology stores `secondary_channel_exclusion_flags`, one bit per failed rule (`SECONDARY_CHANNEL_EXCLUSION_NAMES`); reaches are built from the same flags. The viewer's copy of the major-edge test is gone, which finishes the O4 frontend item.
     - Surface stores `flow_concentration_index`, the score the alluvium rule reads.
     - Potential connections store `corridor_land_fraction` and `corridor_navigable_fraction`. The viewer used to count cells above sea level instead of the finite-foot-cost share the rule actually tests, and it hard-coded 86% and 65%; both now come from the connection and the config.
   - **Resource potential as declared terms.** Each of the 39 formulas is data: a product of factors, each an offset plus weighted named signals (`ResourceSignal`, `Term`, `Factor`, `ResourceFormula`, `resource_formulas`). The stage evaluates the declarations with `evaluate_bases`, in the original operation order, so no tolerance was needed.
     - `World.get_resource_potential` evaluates the same formula at the cell. It returns each term's contribution, the factor values, the regional multiplier, the domain and the formation lift. Its hand-written contributors (slope `/90`, `log1p(600)`, biomass `/16`, a formation Gaussian without the land mask) are gone.
     - The viewer shows the rendered formula (`formula_text`), reads the workable-terrain and surface-water signals from exported columns, and takes formation reach from `formation_influence_cells`. Its `slope/90`, `discharge > 2` and `radius × 2.8` copies are gone.
   - **Atlas.** Resource relations are derived from each formula's signals and their field refs, replacing one parent per family, which was often false (for example, lithology → refractory clay). Resource node approximations are the rendered formulas. Enrichment curves (grain temperature trapezoid, runoff coefficient, freshwater discharge scale, parent-material rules) read the default config and stage constants, and their display samples are evaluated with the implementation's own functions.
   - **Atlas effect.**
     - Relations: 271 → 383.
     - Generation-stage reads described: 54 → 80 of 127 (43% → 63%).
     - Resource potential: 8 → 34 of 53.
     - Known gaps: 75 → 49 (26 closed, none new).
     - Still open for resource potential: the formation context read (`bedrock.tectonic_zone_index`) and 18 unmodelled inputs. Bedrock chemistry, soil clay, and shrub and grass cover have no atlas nodes, so refractory clay has no incoming relation at all.
   - **Tests.** `tests/test_explanations.py` checks:
     - every rule parameter names a constant its module uses;
     - the viewer only asks for published ids;
     - the viewer's explanation renderers contain no numeric literal outside a display allowlist;
     - stored resource fields recompose exactly from the declared formulas;
     - `World` breakdowns add up;
     - atlas resource inputs match the formulas;
     - the secondary-channel flags match the stored reaches;
     - connection shares satisfy their mode thresholds;
     - enrichment curves equal the implementation.

     The two `.cjs` copy checks were updated for flags and `rule()`, but they were not run: Node is not installed on the machine where this was done.
   - **Not changed:**
     - Population-geography `CandidateCentre.reasons` and `PotentialConnection.provenance` remain labels. They are not duplicated anywhere, no atlas nodes exist for them, and the reasons feed candidate-id hashes.
     - The viewer's display-only choices (colour ramps, 120 km bands, the 0.05 epsilon, worked unit examples) stay in the viewer.
7. **Re-examine the settlement and nutrition depth against gameplay.** Consider collapsing it to calories plus one or two diet constraints per folk until roads, towns and markets exist to consume richer output.

---

## Appendix: method

- **Dependency extraction.** A read-only script parsed `backend/*.py` with `ast`. In each function it recorded attribute reads `layer.field`, where the name denotes a layer object (`climate`, `hydrology`, `soil`, `bedrock`, …) and `field` is a dataclass field of that layer's class in `backend/world.py`. Reads of a stage's own layer were excluded. Atlas relations were mapped to fields via `output_field` and the export column mapping in `backend/export.py`.
  - The method undercounts inputs that arrive as raw arrays (climate and hydrology), and inputs read through dict-valued fields such as `food.by_category[...]`.
  - It counts presence, not strength, of a dependency.
- **Runs.** A world was generated to a scratch location (seed 12345, default grid); `output/` was not touched. The full test suite was run. `get_resource_ledger` was timed with and without fishing on one land cell.
- **Not read.** `output/world.json`, the generated `causal-explorer/model_atlas.js`, and the large outcome CSVs. The only output file read was `output/outcome_analysis/summary.md`.
- The line numbers cited are for the source as of this review.
