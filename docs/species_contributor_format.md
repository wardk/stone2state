# Species and resource submissions

Use this YAML format to submit new species, mineral resources, or corrections to existing records. You can submit one record at a time. Start with the [worked example](species_contributor_example.yaml) or copy the short template below. Use English for shared review and include the original Dutch wording where available.

```yaml
format_version: 1
submission:
  title: "Short description of this submission"
  source: "Workbook ID, source title, or link"
species:
  - id: "YOUR_SPECIES_ID"
    name:
      en: "English common name"
```

Save as a `.yaml` file and place it in the existing contributor Inbox. For a correction, use the existing ID and include only the fields you want reviewed. A supplied list gives the proposed full list for that record. An omitted field leaves the question open on a new record and leaves the existing value alone on a correction. Use an empty list to propose clearing a list. Include a short `review_note` when a proposal needs explanation. List mineral records under `resources`, using their existing IDs where applicable.

## Species

| Field | What to enter |
| --- | --- |
| `id` | A stable record ID. Keep the existing ID when revising a record. If two existing IDs may refer to the same organism, explain the evidence in `review_note`. |
| `source_record` | The source location for this entry, such as the workbook tab and species ID. Use this when the batch source alone does not identify the entry. |
| `name`, `role`, `lore` | Localized text with `en` and optionally `nl`. Give the label under `name`, a short description under `role`, and longer context under `lore`. |
| `scientific_name`, `name_concept` | Add a scientific name where known. The optional naming concept is a reusable meaning like `herring`, `seaweed`, or `apple` for the language module. |
| `guild` | The ecological role, using a known code such as `CANOPY` or `GRAZER_SCHOALING`. Explain any new guild in `review_note`. |
| `habitat` | Conditions the species needs. Give numeric tolerances, realm codes, or physical settings where they matter. |
| `dependencies` | Food, host, or partner requirements. Identify each target as a species or guild and say how alternatives work. |
| `products` | What can be harvested or used, who can use it, and how. See the product rules below. |
| `competition_weight`, `domestication_tier`, `aquaculture_tier` | Optional proposed model inputs. Supply a positive weight or a tier from 0 to 3 where the source supports it. Note any reason for changing an existing value. |
| `source_values`, `review_note` | Use `source_values` to preserve workbook fields whose meaning or calibration is unresolved. Use `review_note` to explain assumptions or ask a concrete question. |

### Habitat requirements

Use `habitat.ranges` for a numeric condition. Each entry gives a `metric` and the applicable `min`, `opt`, and `max`. Include only the bounds you mean. If all three are present, the optimum belongs between the bounds. Use the metric name to state the unit and reference point.

| Example metric | Unit or reference |
| --- | --- |
| `mean_air_temperature_c`, `sea_surface_temperature_c` | Annual mean in °C. |
| `air_temperature_seasonal_range_c`, `water_temperature_seasonal_range_c` | Warmest minus coldest season, in °C. For water, specify `water_layer` or explain the reference in `review_note`. |
| `annual_precipitation_mm`, `seawater_practical_salinity` | Millimetres per year and practical salinity, respectively. |
| `elevation_m`, `seabed_elevation_m`, `slope_degrees` | Elevations relative to sea level and slope in degrees. Seabed elevations are negative below sea level. |

Use `habitat.realms` for acceptable authored realm codes. The sim assigns realms to the generated world. Use `habitat.settings_any_of` when any one of several physical settings can qualify. State which water layer a marine species actually occupies under `habitat.water_layer` when known. Use `surface`, `water_column`, or `seabed`. Provide `habitat.occupied_depth_m` with positive depths below the surface if a known interval matters. Seabed elevation describes the cell, while occupied depth describes the organism.

Keep an uncalibrated index such as marine `Hydro`, a broad deep-water surface-temperature workaround, or an ambiguous compound tag under `source_values` with its original column name. Describe a genuinely new requirement in `review_note` so its metric and units can be agreed.

### Dependencies

Each dependency group has a `relationship` such as `host`, `food`, or `symbiosis` and a `targets` list. Use `match: any` if one target suffices or `match: all` if each is needed. Each target has a `kind` of `species` or `guild` and an `id`. Give each independent requirement its own group. The editor can show these groups under a species and display each target link in a graph.

If you know a local availability threshold, add `minimum_availability` to the group or individual target it applies to. Give its `value`, `unit`, and `basis`. For example, specify whether a host coverage threshold applies to the cell or to a suitable patch. A workbook score such as `Req_Min_Score: 0.15` can stay in `source_values` until its meaning is agreed.

### Products, feed, and resources

Give each product an `id` unique within the source record, an English `name`, the harvested `part`, and its `form` where relevant. Under `uses`, list the applicable `kind` values `human_food`, `animal_feed`, `material`, or `service`. For feed, identify the `consumer` as a named animal or production system. Use `preparation` for steps such as cooking and `access` for conditions such as seasonal foraging. Add an existing `food_id` or `resource_id` if you know the match. A product can have several uses, and an organism can have several products.

If supplying a yield, storage loss, energy density, or labor estimate, add a `measurements` entry to the product with the `metric`, `value`, `unit`, and `basis`. The basis identifies the form, production method, or period needed to interpret the value. Examples include kcal per edible kilogram of fresh meat and labor hours per kilogram of gross catch. Name the source in the basis or in `source_record`. Leave a value out when you only have a relative rating.

Use `production_system_ids` to link a food product to existing methods such as `pulses` or `fruit`. Each method must produce the product’s selected `food_id`. Put proposed crop-specific values in `measurements` and identify the management scenario and whether the value is a proxy. The production system supplies shared defaults.

Crop products with distinctive food composition can declare `nutrition` in the editor. Supply energy (kcal) and protein, fat, and fibre (kg) per edible kilogram, plus a `basis`. The ledger and diet solver use that profile for the product while the food category still determines the production system. Optional `post_harvest` settings give the net fraction of gross harvest recovered as food, the fraction retained in storage, and their basis. Net recovery replaces the system's edible fraction and processing survival. This lets the palm oil product use orchard yields on a fresh-bunch basis and count the recovered oil once.

Use `land_capability_ids` on a linked product to declare its eligible land pools. The ledger recognizes `cultivable_fields`, `wet_ground`, `orchard_ground`, and `marginal_upland`. An omitted list uses the reference portfolio’s pool for the linked system. Approved runtime records carry their products into the ledger. The ledger uses shared production-system yields and losses for crops. The woodland acorn flow reads its provisional `reference_mast_yield` in `kg/ha/year` from the oak product.

In the editor’s **Products** view, add a **Harvest operation** for each distinct collection pass. Give it an `id`, `name`, and the applicable `production_mode_ids`. An omitted list means rain-fed baseline. An optional `effort_tier` from 1 to 4 requires a `basis`. Keep raw workbook ratings in `source_values`. Link outputs collected together using the same `harvest_operation_id`. The ledger allocates one modeled output to the operation. Additional products can document shared outputs, such as cattail fibre, with no extra harvest labor or estimated quantity. Use a new operation for a separate pass, such as collecting pollen. Existing products without harvest operations can still declare their own `production_mode_ids`.

Managed scenarios draw from their source pools and use `land_capability_ids` only for baseline allocations. Flood-recession products need a `minimum_maturity_days` measurement in `days` and can override the mode’s default seasonal mean with `minimum_post_flood_temperature` in `degC`. A shared `intercrop_group` splits hectares among compatible crops and leaves them with separate harvest operations. Set `production_only: true` with `runtime: true` on cultivated records intended for the ledger without a modeled wild range.

For livestock, choose a **Livestock system** on the harvest operation and fill in its feed and labor parameters. Link one human-food product with `food_id: food.terrestrial_meat` for slaughter or `food_id: food.dairy` for upland dairying. Upland dairying links the operation to `upland_dairying` and requires product nutrition and recovery. Its reference inputs are annual dry forage per ewe, eligible milk per ewe after suckling, and labor per ewe. The other livestock systems work alongside the selected crop mode and need no mode link. A coproduct such as lard can share a slaughter operation with its quantity left unestimated.

The [production modes guide](production_modes.md) documents the shared thresholds and lists linked crops. `andean_bench` is the stable ID for Andean highland farming, which allocates its shared crop portfolio across existing fields, benches, and drained raised beds.

For a mineral record, use `resources` with `id`, `name`, and `products`. Link each distinct output to the matching existing `resource_id` where possible. Ordinary clay and glassmaking silica, for example, can both come from the same authored deposit record and have separate sim resource definitions.

A crop can override its production system's gross reference yield with a `reference_harvest_yield` measurement in `kg/ha/year`. A human-food crop can declare a feed coproduct under `feed_recovery` with its name, usable dry kilograms per kilogram of gross harvest, labor per dry kilogram used, and a basis. Pigs and ducks can set `max_recovered_feed_fraction` to substitute some of their grain ration from the shared pool.

## What happens during review

The project checks IDs, units, and whether each requirement or product can use existing sim data. It also checks for overlaps, such as herring contributing to an existing catch estimate. Food, oil, and bait can compete for the same landed fish. The sim allocates that catch before counting outputs.

The project owner opens the submission in the [local catalogue editor](species_inspector.md#catalogue-editing). The editor merges supplied mappings by field, replaces supplied lists, and preserves omitted values. New records begin as authoring data.
