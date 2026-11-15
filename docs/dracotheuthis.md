# The Living Sky: Dracotheuthis MVP

Run `run_world.bat`, then open `/frontend/dossier/`, or choose **The living sky**
in the world viewer. The page is a local, buildless HTML/CSS/JavaScript showcase.
It uses the three existing illustrations in `creative_input/` and links to the
original PDF. Creature profiles and illustration enlargement work without a
world export; the map needs the launcher/server and an updated export.

## Pipeline and ownership

`backend.ecological_features` runs after vegetation. It reads climate, terrain,
surface classes, floodplain extent and tree cover; it produces three bounded
indices plus connected habitat regions and sparse potential sites:

- `giganticus_presence`: hydration opportunity from atmospheric moisture and
  the driest of the four rainfall seasons, moderated by temperature and maritime,
  wetland or wooded-slope settings. Occurrence is limited to land and ocean cells
  immediately adjoining land. This is a static scenario, not a census or migration
  model; deep-ocean habitat and inland lake airspace are outside this first slice.
- `aeroraptor_presence`: warm, rugged and relatively open terrain. No prey
  inventory, pod behaviour, attack rate or human-risk calculation is implied.
- `stranding_likelihood`: nearby giant occurrence combined with coastal or
  steep land. Despite the field name, this is a comparative index, not a calibrated
  probability, a dated event or a carcass stock.

Mist, hydration and thermal uplift are proxies. The existing atmosphere model
does not resolve relative humidity, fog, cloud altitude or thermal energy.
Mistfalcons, beetles and algae are described as the giant's associated community;
they have no independent population model.

Resource potential consumes giant occurrence and potential strandings:

| Resource ID | Meaning |
| --- | --- |
| `giant_pulp` | Collectable naturally deposited pulp, moderated by workable terrain |
| `shed_keratin` | Collectable shed plates, moderated by workable terrain |
| `carcass_salvage` | Occasional stranding opportunity supplying oils, hide and shell |

All three fields are in the existing `biological_materials` family and restricted
to dry land. They have no extra regional noise or mineral-style exceptional
formations. They use the same formula/explanation system as other resources.
The resource package version is now **1.2.0** with 42 default fields.

Network development now includes all three materials alongside salt, iron,
construction timber, fuelwood and copper in its default resource profiles
(network package **2.1.0**). Profiles average source-cell potential over the same
support catchments; regional differences can influence exchange choices, link
activity and centre strength. Settlement decisions can respond to that strength.
Population geography retains its existing defaults: ecology does not alter soil,
vegetation, crop yields, food support, candidate sites or potential connections.
Fertilizer application, natural nutrient feedback,
harvesting, workshops, trade, guilds and falconry are future systems. Their dossier
descriptions are presented as setting lore, not generated history. Exchange remains
an opportunity index, not a shipment, a price, or a record of actual harvesting.

The exchange model uses the mean absolute difference across the selected resource
profiles. Extending the basket from five to eight fields therefore changes its
weighting as well as adding ecological variation. Controlled comparisons should
include both the former five-resource basket and an eight-resource control with
the three ecological fields zeroed, to distinguish these effects. All eight
fields currently receive equal weight; material-specific economics is deferred.

A controlled comparison on seed **54321**, grid **640 × 400**, changed selected
active links from **532 to 544** versus the former defaults (70 newly selected,
58 no longer selected), and changed development strength at 746 of 1,177 centres.
With the same eight-field basket and ecological fields zeroed, 484 links were
selected; restoring ecological availability raised that to 544. Assigned support,
unassigned support, candidate IDs, connection IDs and local cluster memberships
were conserved across the comparisons. These are simulated opportunity changes,
not additional built roads or historical trade. The full results are saved in
`output/ecological_network_comparison.json`; the normal world export was refreshed
with the ecology-inclusive defaults.

## Stable features and configuration

Habitat regions are four-connected components above `region_threshold` with at
least `minimum_region_cells` cells. East-west edges connect; poles do not.
IDs use the feature kind and first row-major cell. They remain stable for the
same configuration and geographic inputs, rather than across changed worlds.
The strongest cell anchors each region's map marker. Stranding markers use the
strongest eligible land cells with cylindrical distance spacing and a fixed cap.
Exact sites remain unresolved within their parent world cells.

The explicit `WorldConfig.ecological_features` configuration supports `enabled`,
`region_threshold`, `minimum_region_cells`, `maximum_stranding_sites`, and
`stranding_spacing_km`. These are Python configuration settings; no additional
TOML table or command-line flags are introduced. Disabling ecology zeros its
three resources and removes features while preserving upstream population support.
Network development and the settlement snapshot may respond to their absence.

## Exports and interface

Normal world exports include the ecological feature catalogue, three per-cell
ecological columns, resource definitions and resource columns. Stage contracts
and the model atlas describe the new dependencies.

`export_world` also writes `dracotheuthis.json` beside `world.json`. This compact
presentation export contains the actual world geometry, habitat/resource fields,
feature extents and anchors, and related existing geographic names where available.
It is derived from that same export, with no independent showcase generation.
The dossier fetches this file instead of the much larger inspection dataset.
Custom export directories receive their own compact file; the page's standard
data location is `output/dracotheuthis.json`.

The showcase provides keyboard-accessible creature tabs, illustration dialogs,
three map subjects, a resource selector and a place selector with next-place
navigation. Clicking the map selects features; unmarked locations receive a
separate explanation. Resource bars describe the marked anchor cell, not an
aggregate harvest or economic output. Missing data has a retry state; no sample
map is substituted.

## Verification

`tests.test_ecological_features` covers hydration constraints, predator terrain
preferences, wrapped regions, sparse site spacing, resource provenance,
deterministic features, compact export consistency and upstream independence.
The existing stage tracing, atlas, resource and export suites cover integration.
