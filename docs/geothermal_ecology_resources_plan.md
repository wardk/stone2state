# Geothermal ecology and resource integration

## Scope and modelling rule

Connect the existing hydrothermal-complex catalogue to the species and materials
proposed in Part II of the Dracotheuthis dossier. Model broad habitat, a
geographically coherent possible range, sparse colony-site selection, and
natural material opportunities. Fluor-apatite consumption and microbial feeding
remain **authored biology**. The generator does not create phosphate, fluorine,
microbial productivity, spring chemistry, nest temperature, or oxygen layers to
explain those details. A selected site means the local conditions described in
the lore are assumed to occur there at a scale below the 25 km grid.

Keep four claims distinct: a site can be environmentally eligible, inside a
species' range, selected as a possible colony, and accessible for collecting a
material. None of these is a measured animal count, harvest, or shipment.

## 1. Eligible sites from existing layers

Start with named, terrestrial hydrothermal complexes, not every warm cell.
Use their existing heat, recharge, and circulation scores as a coarse viability
screen. Use surrounding vegetation productivity and cover as a broad check for
the plant material mentioned in the dossier. Bedrock carbonate and volcanic
lithology may help describe tower feedstock, but are not a fluor-apatite test.
Exclude open water and clearly barren surroundings; keep the screen permissive
enough that microhabitats unresolved by the grid can exist. Record the parent
complex and each screen result for inspection.

Do not turn the lore requirements into hidden random gates. Their absence from
the model is a stated assumption attached to the selected species sites.
Hydrothermal suitability alone does not establish a colony: it creates the
eligible pool from which a range and sites are selected.

## 2. Connected range and sparse colony selection

Choose a range before choosing colonies. The generator already identifies
four-connected land components across the east-west seam for its geographic
feature catalogue. Reuse that definition, or move the component calculation
into a shared early stage, so ecology and the map agree on land connectivity.
The catalogue is currently extracted after world generation, so ecology should
not depend on the later export step.

For the first pass, seed the Lithothermes range on **one land-connected
component** with eligible hydrothermal complexes. Prefer components classified
as continents when available, then weight the seed choice by eligible sites
with a fixed random seed; do not always choose the largest continent. Select
colonies at random from eligible complexes on
that component, with a minimum spacing and a cap or probability controlling
rarity. Use stable site IDs and a dedicated random stream so reruns are
reproducible and unrelated layer changes do not shuffle the range.

If one very large landmass still yields isolated specks, choose a seed
hydrothermal district and grow the occupied range through nearby eligible
districts along land paths, allowing unoccupied gaps. Set an explicit maximum
land-path distance between successive districts. This makes the range a
coherent geographic cluster without requiring every geothermal cell between
colonies to be occupied. Calibrate this step from maps and counts, rather than
claiming an Earth-derived colony density.

The first pass excludes land components separated by open sea. If the setting
later requires several continents, add an explicit dispersal rule: select a
connected group in a graph of landmasses linked by narrow straits, stepping
stones, or past land bridges. Define the crossing distance and historical
assumption in that rule. Flightless Lithothermes must not silently jump between
disconnected continents. Keep the sea-crossing option off by default.

Show eligible but unselected complexes separately from selected colony sites.
Do not interpret an unselected site as chemically unsuitable; it may simply
lie outside the species' range or lose the seeded site draw.

## 3. Related species and interactions

Glyptoryctes titanicus receives a broader but still land-connected range
around selected Lithothermes districts. Require surrounding vegetation
productivity for its plant diet, and draw sparse possible foraging districts
from that range. Do not place it at every colony or infer an individual count.
Overlap of selected colonies with existing `aeroraptor_presence` can show
possible aerial predation exposure. It is not a kill rate. Avoid feedback into
colony selection until a temporal population model exists.

The first slice represents towers as local, possible structures associated
with selected colonies. It does not alter 25 km terrain, river flow, soil,
movement cost, or settlement. Tower counts, construction, abandonment, and
collapse require a later local stock-and-flow model.

## 4. Natural resource opportunities

Add material opportunities only around selected colonies, with limited local
support and access checks:

| Field | Natural source | Claim |
| --- | --- | --- |
| `abandoned_tower_aggregate` | A conservative possibility of abandoned tower rubble | Collectable aggregate, not regenerated wet cement. |
| `shed_lithothermes_plates` | Shed exoskeleton material | Collectable plates, not slaughter or finished tiles. |
| `spent_cocoon_fibre` | Discarded or abandoned cocoons | Recoverable fibre, not active brood extraction. |

No source should appear at eligible but unselected sites. These are bounded
opportunity indices, not tonnes per year or guaranteed inventories. Cured
Caementum Vivum becoming fresh hydraulic binder is a separate material-process
decision; the dossier asserts that use, while the simulation should avoid
treating aggregate as binder without a process rule. Do not create a global
apatite resource layer merely to support the species. Additional hydrothermal
mineral resources need their own geological rationale. Glyptoryctes hides and
osteoderms need a mortality or harvesting model before becoming resource stock.

Publish the new opportunities without changing population food support or
settlement placement. Keep them out of the default network resource basket
initially. The network averages differences across selected resources, so
adding fields changes existing weights. Compare the current basket, an
expanded basket with zeroed new fields, and one with the new fields enabled
before deciding whether to include them. For a few rare colony sites, use
site-to-centre access rather than inflating a whole cell's abundance.

## 5. Pipeline and inspection

```text
tectonics / bedrock -> climate / hydrology -> hydrothermal complexes
    -> soil / vegetation -> land connectivity + eligible sites
    -> seeded range + selected colonies -> related species
    -> resource potential -> population geography -> network development
```

Extend stage contracts, config, model-atlas relations, export, and provenance.
Expose the eligible-site screen, selected land component or range, selected
colonies, related-species opportunity, and resources in both the main viewer
and Fieldbook. A site selection should show its hydrothermal parent, eligibility
reasons, range membership, random selection result, and lore assumption. Map
legends must distinguish eligibility from possible presence and resource
opportunity. The same export should feed both frontends.

Configuration should expose the habitat screen, range-seed weighting, range
growth distance if used, colony draw rate, minimum spacing, and maximum site
count. A disable switch should zero new ecology and material fields while
leaving geology, water, vegetation, and existing Dracotheuthis results intact.

## Implementation and acceptance

1. Reuse wrap-aware land components and build an inspectable eligibility list
   from named hydrothermal complexes and vegetation.
2. Draw a seeded land-connected range, then sparse colony sites within it.
   Keep the lore assumptions in the site explanation, not in fabricated maps.
3. Add Glyptoryctes range and Aeroraptor overlap, then the three conservative
   natural material opportunities.
4. Export the site catalogue and fields to both frontends, with visible reasons
   for eligible, outside-range, unselected, and selected states.
5. Compare several seeds and world sizes. Check selected sites per eligible
   complex, range coherence, spacing, empty-world behavior, cylindrical seam
   continuity, and repeatability. The selection should vary across seeds but
   remain stable for a fixed seed.
6. Verify zero-on-disable, unchanged upstream layers, provenance, and the
   three-way network comparison before changing the default exchange basket.

The first slice is complete when a selected colony can be traced to a specific
hydrothermal complex and a coherent land-connected range, while the maps make
clear that fluor-apatite and microbial feeding are lore assumptions rather
than measured model outputs.
