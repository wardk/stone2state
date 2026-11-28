# Production modes

The [mode registry](../backend/data/production_modes.yaml) defines land pools, area caps, water inputs, and any extra annual labor. The [species catalogue](../backend/data/species_catalog.yaml) links harvested products to modes and supplies crop-specific habitat and maturity assumptions. The map and production ledger read the published registry. The ledger and its Markdown export show the inputs, limiting factors, and planted hectares for the selected tile.

## How the scenarios are used

- The Map reference uses the same rain-fed catalogue choices and constraints as the flexible baseline, with the configured map technology and all eligible seed and stock available. The world export records the catalogue used for this calculation.

- In the Rain-fed baseline and Map reference, eligible crops can use the available hectares in each land pool. Eligible crops, livestock, and fishing jointly maximize the reference human population within the food-labour allowance. Seed and stock controls screen eligible uses in the trial. Products with no explicit mode link default to the rain-fed scenario. Managed trials keep their practice-specific area rules and use the flexible rain-fed solver on the land left over. Managed crops supply food and feed and their labour counts toward the same budget. The fixed crop comparison remains available as a benchmark.
- The Map reference and Rain-fed baseline offer generic crops on compatible land pools where named options for that production group all have zero modeled yield and the generic yield is positive. A compatible pool is defined by the generic production system. Generic crops share the same land and labour budgets as named crops.
- Generic grazing livestock can use stored forage from marginal upland where the broad browse potential is positive and no named sheep or dairy system passes its habitat checks. Each kg of stored forage can yield 0.07 kg of gross meat and requires 0.06 additional labour hours for husbandry. The solver also charges the labour to grow the forage and applies the normal meat losses. This option supplies meat.
- Pulse rotation uses up to 30% of existing cultivable fields as an initial scenario. The same field grows a suitable dry pulse for one year and a suitable grain or tuber for one year. Pulse products link to `pulse_rotation`; companion crops come from baseline products eligible for cultivable fields. Selection within each phase uses stored calories per hectare. Both phases need suitable crops and available seeds before any land is reserved. The ledger counts physical land once and averages harvest and labor over the two years. It compares stored calories, protein, and dry pulses with continuous planting of the same companion crop. Fertility and yield benefits from rotation are unestimated.
- Irrigated rice terraces and sluice-managed fields default to conservative estimates of water-controlled area. The map offers both cases, and the ledger offers both cases and a manual hectare override. The estimates use contiguous warm quarters with positive modeled flow. Crop habitat and allocation rules still determine how much of that area can be planted.
- Rice terraces use the minimum modeled flow across the chosen growing window and the registry's diversion share and per-hectare demand. The conservative estimate requires a mapped channel in a directly upstream cell with a qualifying elevation difference. The upper estimate allows a mapped channel within the same cell or directly upstream where gravity delivery is uncertain. Both cases are capped by benchable upland.
- Sluice-managed fields use a share of the low-salinity, gently sloping wet ground within the modeled floodplain. The conservative estimate reduces that share by both the fraction of floodplain seasonally inundated and the mean overbank response. The upper estimate uses a larger share without the flood penalty.
- Andean highland farming shares maize, potato, and quinoa across existing fields, terraced benches, and drained raised beds. Each treatment has its own area cap. For example, tile `(174, 168)` can grow highland maize and potato on existing fields even though its slope is below the threshold for terraced benches. The initial field cap comes from the reference portfolio’s combined grain and pulse allocation. The raised-bed share and drainage assumptions are provisional. Historical references include [Andean farming systems](https://www.fao.org/giahs/giahs-around-the-world/peru-andean-agriculture/20th-anniversary-celebrations-of-the-globally-important-agricultural-heritage-systems-%28giahs%29-programme/en) and [raised fields on the Bogotá plateau](https://www.cambridge.org/core/journals/latin-american-antiquity/article/abs/control-sobre-tierras-sistemas-de-camellones-canales-y-mano-de-obra-durante-el-periodo-prehispanico-en-la-sabana-de-bogota-colombia/721538C39AB5173287E9047A095DA4E2).
- The Andean ledger can also rotate pulses on up to 30% of its screened existing-field area. It uses the linked Andean grain and tuber crops as possible companions. Terraced benches and raised beds retain their own allocation. If a rotation cannot be planted, those existing fields remain available for the regular Andean scenario. The pulse rotation overlay shows standalone potential and assumes seed access.
- Flood-recession cropping screens the drop from peak flow, then checks each crop’s maturity and temperature requirements. Marsh elder and goosefoot can share the grain allocation. Their pairing and sluice-grown cattail are drawn from the B004-01 contributor lore. Cattail is counted in fresh rhizome equivalents using provisional root-crop defaults.

Marsh elder's existing whole-seed harvest uses an oil-rich seed profile based on modern farm-grown samples. Goosefoot keeps the shared grain profile. Rain-fed oil palm uses mature orchard land and the existing fruit-system reference yield as a fresh-bunch proxy. The ledger counts oil from the fruit pulp using the catalogue's net extraction and storage fractions, alongside the other foods in the diet calculation.

Construction labor and extra maintenance for benches, raised beds, and water-control works remain unestimated. In the population calculation, planted hectares are reserved from each source pool before rain-fed production is recalculated on the remaining land.

The ledger multiplies the food system’s baseline crop labor per hectare by the harvest operation’s effort tier. The provisional multipliers for tiers 1–4 are 0.75, 1, 1.5, and 2. Unrated operations use tier 2. Mode maintenance is added after that adjustment. Outputs from the same harvest incur one labor charge. For example, the sluice-managed cattail harvest includes rhizomes for starch and records fibre as a coproduct without estimating its volume. The effort tier leaves yield and losses unchanged.

Water-control parameters are provisional screening assumptions. Quarterly averages can miss short dry spells and flood peaks. Cell elevations give a coarse indication of head. Actual intake, canal and drainage routes, sluice sites, and flood depths require finer terrain. Cells are screened independently. The estimates do not reserve water across a basin and should not be summed as a basin-wide irrigation budget.

Oilseed fields use up to 5% of existing cultivable fields for seed flax where its habitat and seed access allow. Those hectares come out of the rain-fed crop budget. The managed entry uses the wild flax habitat as a proxy and supplies its own dry seed yield, pressing effort, oil recovery, and storage assumptions. Recovered oil goes to the human diet, and usable press cake comes from the same seed harvest.

## Livestock alongside crops

Authored quantities of sound einkorn and barley milling residues and usable linseed press cake enter one shared feed budget in dry kilograms. The ledger caps recovery by pre-storage mass outside the human food stream. Pigs can substitute this feed for up to half of their grain supplement and still require mast. Ducks can substitute it for up to 15% of their ration and still require suitable wet ground. When both species are eligible, the diet calculation tries both claim orders. Collection labor is charged on the amount used, and storage losses supply no feed.

The production ledger adds livestock to the diet comparison after crops have reserved their land. Woodland pigs use accessible oak mast and a supplementary share of stored grain. Sheep use stored managed forage. The sheep operation declares its own minimum slope, so managed flocks can also graze gentler ground than the catalogue's wild mouflon. Ducks use stored grain and require unplanted, low-salinity wet ground. Mallard-derived and Muscovy ducks are alternatives drawing on the same feed and wet ground. The ledger takes the eligible option with the greater meat output. Other habitat settings come from the relevant catalogue species. Seed and stock access is configurable per tile.

Grain fed to pigs and ducks comes out of human food, with its share of crop labor moved to the meat flow. Sheep meat carries the labor of the forage consumed. Feed conversion and stock labor rates are provisional in the catalogue and the resulting meat uses the shared terrestrial-meat category and its edible fraction, processing, and storage losses. Lard is recorded as a shared output of pig slaughter; its quantity is unestimated. The generic comparison uses existing browse-fed meat on the reference forage allocation. The ledger’s crop totals still measure crop output before feed is diverted.

For each crop scenario, the lore diet calculation tests the eligible livestock systems in combination, including no livestock. It chooses the combination that feeds the most people within the nutrition and annual labor limits. Equal support favors keeping more grain for people, then using fewer livestock systems. The ledger and Markdown export show the alternatives and the selected combination.

Upland dairying runs alongside any selected crop mode. It uses stored managed forage from the remaining marginal upland and competes with meat sheep for that forage. The dairy calculation converts the stored forage to dry matter, divides it by the annual ration per ewe, and applies the catalogue's milk yield after suckling, cheese recovery, storage survival, and labor rate. The annual ration includes winter maintenance as a coarse allowance. The ledger shows ewe equivalents, milk, stored cheese, and its fat and protein even when the diet solver chooses mutton. The first mode models a single sheep cheese output. Dairy flock culls and separate seasonal pasture movements have no yield estimate.

Regenerate the runtime catalogue and the reference below with `python -m tools.export_species_catalog`. Use `--check` to check for drift. Edit the registry or species catalogue to change the generated reference.

## Current registry and crop links

<!-- BEGIN GENERATED PRODUCTION MODES -->

<a id="baseline"></a>

### Rain-fed baseline

Mode `baseline` uses rule `reference_portfolio`.

Eligible crops share the available hectares within each land pool.

Linked products

- Blue camas (`FL_246`) · Camas bulbs
- Cassava (`FL_117`) · Cassava roots
- Cowpea (`FL_079`) · Cowpeas
- Date palm (`FL_072`) · Dates
- Mango (`FL_075`) · Mangoes
- Murnong (`FL_169`) · Murnong roots
- Oil palm (`FL_077`) · Palm oil
- Pearl millet (`FL_070`) · Pearl millet grain
- Quinoa (`FL_120`) · Quinoa seed
- Sievers apple (`FL_030`) · Apples
- Sweet potato (`FL_126`) · Sweet potato roots
- Taro (`FL_213`) · Taro corms
- Tartary buckwheat (`FL_226`) · Buckwheat seed
- White clover (`FL_041`) · White clover forage
- White yam (`FL_076`) · White yam tubers
- Wild African rice (`FL_068`) · African rice grain
- Wild Andean potato (`FL_116`) · Andean potato tubers
- Wild Asian rice (`FL_067`) · Asian rice grain
- Wild barley (`FL_021`) · Barley grain
- Wild common bean (`FL_123`) · Common beans
- Wild einkorn (`FL_019`) · Einkorn grain
- Wild lentil (`FL_024`) · Lentils
- Wild oats (`FL_023`) · Oat grain
- Wild pea (`FL_025`) · Peas
- Wild rye (`FL_022`) · Rye grain

<a id="pulse_rotation"></a>

### Pulse rotation

Mode `pulse_rotation` uses rule `pulse_rotation`.

| Land treatment | Source pool | Setting | Value |
|---|---|---|---|
| Pulse rotation | `cultivable_fields` | `area_fraction` | 0.3 |
| Pulse rotation | `cultivable_fields` | `annual_extra_labor_hours_per_ha` | 0 |

Linked products

- Cowpea (`FL_079`) · Cowpeas
- Wild common bean (`FL_123`) · Common beans
- Wild lentil (`FL_024`) · Lentils
- Wild pea (`FL_025`) · Peas

<a id="irrigated_rice_terrace"></a>

### Irrigated rice terraces

Mode `irrigated_rice_terrace` uses rule `irrigated_bench`.

| Land treatment | Source pool | Setting | Value |
|---|---|---|---|
| Irrigated rice terraces | `marginal_upland` | `min_slope_deg` | 0.5 |
| Irrigated rice terraces | `marginal_upland` | `max_slope_deg` | 30 |
| Irrigated rice terraces | `marginal_upland` | `min_soil_depth_m` | 0.5 |
| Irrigated rice terraces | `marginal_upland` | `area_fraction` | 0.2 |
| Irrigated rice terraces | `marginal_upland` | `prepared_slope_deg` | 1 |
| Irrigated rice terraces | `marginal_upland` | `moisture` | 0.95 |
| Irrigated rice terraces | `marginal_upland` | `water_minimum_temperature_c` | 18 |
| Irrigated rice terraces | `marginal_upland` | `water_growing_quarters` | 2 |
| Irrigated rice terraces | `marginal_upland` | `minimum_gravity_head_m` | 10 |
| Irrigated rice terraces | `marginal_upland` | `irrigation_demand_l_s_per_ha` | 1.5 |
| Irrigated rice terraces | `marginal_upland` | `conservative_diversion_fraction` | 0.02 |
| Irrigated rice terraces | `marginal_upland` | `upper_diversion_fraction` | 0.08 |
| Irrigated rice terraces | `marginal_upland` | `annual_extra_labor_hours_per_ha` | Unestimated |
| Irrigated rice terraces | `marginal_upland` | `water_area_input` | Assumed irrigable hectares |

Linked products

- Cultivated Asian rice (`FL_249`) · Rice grain

<a id="andean_bench"></a>

### Andean highland farming

Mode `andean_bench` uses rule `highland_land_treatments`.

| Land treatment | Source pool | Setting | Value |
|---|---|---|---|
| Existing rain-fed fields | `cultivable_fields` | `area_fraction` | 0.58 |
| Existing rain-fed fields | `cultivable_fields` | `annual_extra_labor_hours_per_ha` | 0 |
| Terraced benches | `marginal_upland` | `min_slope_deg` | 0.5 |
| Terraced benches | `marginal_upland` | `max_slope_deg` | 30 |
| Terraced benches | `marginal_upland` | `min_soil_depth_m` | 0.5 |
| Terraced benches | `marginal_upland` | `area_fraction` | 0.2 |
| Terraced benches | `marginal_upland` | `prepared_slope_deg` | 1 |
| Terraced benches | `marginal_upland` | `annual_extra_labor_hours_per_ha` | Unestimated |
| Drained raised beds | `wet_ground` | `max_slope_deg` | 2 |
| Drained raised beds | `wet_ground` | `min_soil_depth_m` | 0.4 |
| Drained raised beds | `wet_ground` | `min_waterlogging` | 0.1 |
| Drained raised beds | `wet_ground` | `max_salinity` | 0.25 |
| Drained raised beds | `wet_ground` | `area_fraction` | 0.15 |
| Drained raised beds | `wet_ground` | `prepared_slope_deg` | 1 |
| Drained raised beds | `wet_ground` | `moisture_cap` | 0.7 |
| Drained raised beds | `wet_ground` | `annual_extra_labor_hours_per_ha` | Unestimated |

Optional [pulse rotation](#pulse_rotation) on `fields`.

Linked products

- Cultivated Andean potato (`FL_251`) · Potato tubers
- Highland maize (`FL_250`) · Maize grain
- Quinoa (`FL_120`) · Quinoa seed

<a id="flood_recession"></a>

### Flood-recession cropping

Mode `flood_recession` uses rule `seasonal_flood_recession`.

| Land treatment | Source pool | Setting | Value |
|---|---|---|---|
| Flood-recession cropping | `wet_ground` | `max_quarters_after_peak` | 2 |
| Flood-recession cropping | `wet_ground` | `max_discharge_fraction_of_peak` | 0.75 |
| Flood-recession cropping | `wet_ground` | `default_minimum_temperature_c` | 15 |
| Flood-recession cropping | `wet_ground` | `days_per_quarter` | 91 |
| Flood-recession cropping | `wet_ground` | `moisture` | 0.55 |
| Flood-recession cropping | `wet_ground` | `annual_extra_labor_hours_per_ha` | Unestimated |

Linked products

- Cowpea (`FL_079`) · Cowpeas
- Cultivated sorghum (`FL_252`) · Sorghum grain
- Goosefoot (`FL_245`) · Goosefoot seed
- Marsh elder (`FL_244`) · Marsh elder seed

<a id="sluice_managed_fields"></a>

### Sluice-managed fields

Mode `sluice_managed_fields` uses rule `controlled_wetland`.

| Land treatment | Source pool | Setting | Value |
|---|---|---|---|
| Sluice-managed fields | `wet_ground` | `max_slope_deg` | 2 |
| Sluice-managed fields | `wet_ground` | `max_salinity` | 0.25 |
| Sluice-managed fields | `wet_ground` | `moisture` | 0.95 |
| Sluice-managed fields | `wet_ground` | `water_minimum_temperature_c` | 10 |
| Sluice-managed fields | `wet_ground` | `water_growing_quarters` | 2 |
| Sluice-managed fields | `wet_ground` | `conservative_control_fraction` | 0.1 |
| Sluice-managed fields | `wet_ground` | `upper_control_fraction` | 0.3 |
| Sluice-managed fields | `wet_ground` | `annual_extra_labor_hours_per_ha` | Unestimated |
| Sluice-managed fields | `wet_ground` | `water_area_input` | Assumed sluice-controlled hectares |

Linked products

- Great cattail (`FL_243`) · Cattail rhizomes for starch

<a id="upland_dairying"></a>

### Upland dairying

Mode `upland_dairying` uses rule `grazing_dairy`.

| Land treatment | Source pool | Setting | Value |
|---|---|---|---|
| Upland dairying | `marginal_upland` | `forage_dry_matter_fraction` | 0.25 |

Linked products

- Asiatic mouflon (`FA_016`) · Upland sheep cheese

<a id="oilseed_fields"></a>

### Oilseed fields

Mode `oilseed_fields` uses rule `existing_fields`.

| Land treatment | Source pool | Setting | Value |
|---|---|---|---|
| Oilseed fields | `cultivable_fields` | `area_fraction` | 0.05 |
| Oilseed fields | `cultivable_fields` | `annual_extra_labor_hours_per_ha` | Unestimated |

Linked products

- Wilde vlas (Linum bienne) (`FL_026`) · Cultivated linseed oil

### Linked livestock products

- **Grazing sheep** · Asiatic mouflon (`FA_016`) · Mutton
- **Wetland ducks** · Mallard (`FA_006`) · Duck meat
- **Wetland ducks** · Muscovy duck (`FA_055`) · Muscovy duck meat
- **Woodland pigs** · Wild boar (`FA_015`) · Pork

<!-- END GENERATED PRODUCTION MODES -->
