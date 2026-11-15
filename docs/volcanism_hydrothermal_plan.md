# Volcanic centres and hydrothermal hotspots

## Purpose and scope

Add a stable catalogue of volcanic systems and a separate catalogue of hydrothermal
complexes to the 25 km overworld. These are natural features and opportunities, not
dated eruptions, spring-by-spring maps, discovered reserves, or constructed facilities.
The first release should make their location and causes inspectable. Regional
refinement can later resolve individual cones, vents, pools, deposits, and hazards.

The generator already creates volcanic island-arc relief, volcanic bedrock, tectonic
zones, a geothermal-activity index, and fracture-permeability values. It does not
identify volcanoes as persistent features. Its water model supplies precipitation,
runoff, rivers, and lakes, but no groundwater circulation. This plan uses those
inputs while keeping the inferred water pathways explicitly provisional.

## Reference scale and definitions

The Smithsonian Global Volcanism Program (GVP) currently lists 1,214 volcanoes
with Holocene eruptions, but warns that a volcano may mean an edifice, a vent group,
or a shared magma system. Its inventory should be compared with **volcanic
systems**, not every cone or vent. The USGS estimates about 1,350 potentially
active volcanoes worldwide, excluding the continuous mid-ocean-ridge belts.
Sources: [GVP active-volcano FAQ](https://volcano.si.edu/faq/index.cfm?lang=en&question=activevolcanoes),
[USGS active-volcano FAQ](https://www.usgs.gov/faqs/how-many-active-volcanoes-are-there-earth).

The default world is 8,000 x 5,000 km, or 40 million km2, about 7.8% of Earth's
roughly 510 million km2 surface. Simple area scaling of the GVP inventory suggests
about 95 Holocene-scale systems. This is only a **diagnostic anchor**: the sampled
world's land fraction, arc length, plate types, and oceanic ridges may differ greatly
from Earth's. An initial acceptance envelope of **60-130 recent or potentially
active volcanic systems** in the default world is reasonable, with a preferred
middle band around **80-110** when tectonic opportunities permit. Do not add
systems to unsuitable locations merely to hit the band. If a seed falls outside it,
inspect its eligible arc/rift length and system density before changing parameters.
Scale the diagnostic envelope by surface area for other world sizes, then review
the tectonic setting; do not multiply the spacing or local thresholds by area.

This plan uses these terms:

| Term | Meaning |
| --- | --- |
| Volcanic system | One persistent magma centre or connected vent field, possibly with several cones. |
| Recent-capable | Evidence of geologically recent magmatism; capable is not erupting now. |
| Legacy volcanic terrain | Older volcanic landforms or rock without an inferred recent magma supply. |
| Hydrothermal complex | One local circulation system containing zero to many springs, fumaroles, pools, or mineral deposits. |
| Candidate district | A 25 km cell or small cluster with suitable inputs; exact site remains unresolved. |

## 1. Volcanic-system generation

### Sources and eligibility

Derive candidate systems from persistent tectonic zones, preserving the existing
side-of-boundary roles:

| Setting | Initial rule | Surface expression |
| --- | --- | --- |
| Continental or island arc | Main source. Require zone activity >= **0.35**; rank the overriding side and existing volcanic relief/bedrock above other cells. | Discrete cones or complexes along an arc, including shallow or emergent island systems. |
| Continental rift | Secondary source. Require activity >= **0.45** and a coherent rift segment. | Sparse volcanic fields or calderas, with more nonvolcanic gaps than arcs. |
| Oceanic spreading ridge | Keep as a continuous volcanic belt, **not** a row of counted volcanoes. Select discrete systems only where unusual relief produces an emergent or shallow isolated complex. | Ridge background plus occasional named island/field. |
| Continental collision, transform, passive margin | No routine magmatic systems from setting alone. Existing older volcanic lithology remains legacy terrain. | Possible geothermal springs through deep circulation, but no implied volcano. |

If intraplate plume chains are desired, add them as an explicit, rare geological
source rather than treating random volcanic bedrock as a plume. Provisional default:
**0-2 active plume tracks per 40 million km2**, with older downstream systems on
the same track. Validate this visually; it is a worldbuilding parameter, not an
Earth-derived frequency. The first release may omit plume tracks if the mantle
source and age progression cannot be made coherent.

### Placement, separation, and state

Use a zone-local candidate process, not independent coin flips in every cell.
Candidate weight should increase with zone activity, proximity to the proper arc
axis, existing volcanic relief, and compatible volcanic bedrock. Sample candidates
with a seed derived solely for volcanic centres; sort deterministically; then
apply cylindrical-distance separation. A starting **60 km minimum separation**
prevents adjacent cells being mistaken for separate magma systems. A softer
**90-160 km characteristic spacing** along arcs gives clusters and gaps rather
than an evenly spaced necklace. These distances are tuning assumptions, not
universal measured volcano spacing. Nearby vents connected to one magma source
belong to one system.

Store a relative magmatic-potential score and a state such as `recent_capable`,
`dormant_or_uncertain`, or `legacy`. Avoid calling a system `erupting` unless a
separate dated event model exists. Preserve older volcanic provinces without
placing a new named volcano at every volcanic-rock cell. Island-arc catalogue
anchors should match the peaks already generated by elevation. If no suitable
peak exists, a candidate may be a volcanic field or submarine system rather
than an invented summit.

Each system needs a stable ID, tectonic-zone/province reference, parent cell,
provisional subcell anchor, setting, state, potential, form, and a short causal
explanation. IDs should remain stable for identical seed, configuration, and
upstream geography. A changed tectonic world does not promise identical IDs.

### Terrain consistency

For the first release, catalogue systems against the existing elevation and
bedrock; do not paint cones onto an already drained world. If explicit cone or
caldera geometry is added later, place it **inside terrain generation before
climate and hydrology** so slope, shoreline, rivers, soil, and travel respond to
the same landform. Likewise, ash and lava deposits should alter surface material
only through their proper upstream stages. A static catalogue does not by itself
imply an eruption history or ash hazard map.

## 2. Hydrothermal-complex generation

USGS descriptions of geothermal systems require heat, fluid, and sufficient
permeability; fault-controlled hot springs can occur without magma. Sources:
[USGS geothermal hydrology](https://pubs.usgs.gov/of/1977/0060/report.pdf),
[USGS structural controls of hot springs](https://www.usgs.gov/publications/structural-controls-hot-spring-systems-southwestern-montana).

Generate hydrothermal candidates **after hydrology** from three separate
conditions, retaining their component scores for explanation:

1. **Heat:** proximity to a recent-capable volcanic system or the existing
   geothermal-activity field. Allow a lower-heat deep-fault pathway in suitable
   tectonic zones; do not require a volcano.
2. **Recharge:** perennial precipitation/runoff in the local and adjacent
   catchment. A surface river is helpful evidence but neither a necessary nor
   sufficient condition for subsurface water. The current model has no aquifer
   or groundwater flow, so label this a recharge proxy.
3. **Circulation and outlet:** fractured/permeable bedrock, a fault corridor,
   and a plausible topographic outlet. Very low permeability should normally
   block a surface complex even if heat and rain are high.

Initial candidate gates, on normalized 0-1 input scores:

| Condition | Initial gate | Reason |
| --- | ---: | --- |
| Magmatic heat | >= **0.45** | Retains a warm halo near capable systems. |
| Deep-fault heat alternative | >= **0.25** plus strong fault evidence | Allows nonvolcanic thermal springs. |
| Recharge | >= **0.30** | Removes very dry candidates without making a river mandatory. |
| Circulation/permeability | >= **0.45** | Avoids assigning a spring to sealed rock. |
| Composite suitability | >= **0.55** | Selects candidate districts after component gates. |

The thresholds are **starting hypotheses**, not physical temperatures, flow
rates, or probabilities. The existing geothermal index measures tectonic
influence, not reservoir temperature. Prefer a bottleneck or geometric-mean
combination over a simple sum, so abundant rain cannot compensate for absent
heat or permeability. Place one complex per inferred circulation system; keep
several vents or pools within it as regional-refinement details. Start with a
**25-40 km hard separation** between independent complexes except where the
same volcanic or fault district has evidence for distinct outlets. Do not impose
a global Earth-count quota for complexes: no consistent worldwide inventory
exists at the chosen feature scale, and one complex can contain thousands of
individual thermal features. Instead, inspect complexes per volcanic system,
per 1,000 km of suitable fault, and across dry versus wet provinces. A useful
initial map-level diagnostic is **30-120 named terrestrial complexes** for the
default world, explicitly a visibility/tuning range rather than an Earth fact.

Classify the inferred outlet by heat source and setting: volcanic hot-spring
field, fumarole/steam field, fault-circulation spring, or submerged system.
Water chemistry and minerals are separate conditional attributes. Carbonate,
silica, sulfur, and fluor-apatite deposition must depend on plausible source
rock, water chemistry, and flow; neither basalt nor a geothermal score alone
guarantees all of them. In the first release, mark such deposits as uncertain
potential. This prevents every hydrothermal complex from becoming Lithothermes
habitat or a cement mine.

## Pipeline and outputs

1. Reconcile volcanic system placement with tectonics, existing arc peaks,
   elevation, and bedrock. Publish system catalogue and a coarse magmatic
   potential field.
2. After hydrology, derive heat, recharge, circulation, and candidate outlet
   fields; select the hydrothermal-complex catalogue.
3. Export feature definitions, fields, anchors, parent references, and concise
   explanations to the world inspector and model atlas. Show systems and
   complexes as distinct map overlays. Keep hidden subcell precision out of the
   25 km map.
4. Only then let ecology and resource potential consume the complexes. For
   Lithothermes, require a compatible thermal-water niche and mineral/food
   supply, not merely volcanic proximity. Resource fields remain natural
   opportunity, not harvest, production, or trade.
5. Defer eruptive events, historical dates, damage, observatories, groundwater
   simulation, exact spring discharge, and full hydrothermal chemistry.

## Calibration and acceptance

Run a fixed seed set at the default dimensions and at least one smaller and one
larger world. Record land fraction, eligible arc/rift length, centre counts by
setting and land/sea status, nearest-neighbour distances, hydrothermal counts by
heat source, and the fraction of centres with zero or several associated
complexes. Report medians and tails, not just a single attractive map.

Acceptance checks:

- Recent-capable volcanic systems are concentrated on arcs and rifts; stable
  continental interiors are mostly empty except for an explicit rare plume
  track. Deep ridge volcanism does not inflate the discrete-system count.
- The default-world volcanic count is assessed against the **60-130** diagnostic
  envelope and its eligible tectonic length. Any outlier has an explained cause;
  counts are not silently clamped.
- Hydrothermal complexes require all three ingredients and include some
  credible fault-hosted sites away from volcanoes. Dry, sealed, and cold
  candidates usually fail.
- Existing island-arc peaks and named volcanic anchors agree. Features wrap
  correctly east-west and do not leak across the poles.
- The same seed and config reproduce IDs and sites. Turning off these features
  removes their downstream opportunities without changing upstream tectonics,
  elevation, climate, or hydrology.
- Explanations distinguish a candidate district from an observed spring,
  eruption, mineral reserve, or usable building material.

The first calibration pass should change **one** of eligibility, candidate rate,
or separation at a time. The published defaults should include the resulting
count distributions and example maps, so the chosen density remains reviewable.

## Implemented first slice (generator 0.16.0)

The current implementation publishes volcanic and hydrothermal potential fields,
their heat/recharge/circulation components, and two stable site catalogues. Both
the main inspector and Fieldbook expose selectable evidence layers; Fieldbook
also lists sites in place search. The active world configured in `world.toml` is
16,000 x 10,000 km at 25 km resolution. An initial export on seed 54321 yielded
301 volcanic systems and 124 hydrothermal complexes after cross-zone spacing;
21 of the complexes use the deep-fault pathway. Across
8,000 x 5,000 km trial worlds, seeds 12345, 54321, and 777 yielded 101, 73,
and 134 systems before cross-zone spacing. The last was a modest outlier in an
arc-rich world. These are calibration observations, not fixed targets.

The first slice does not alter elevation or drainage and does not add plumes,
eruption chronology, groundwater routing, spring discharge, hydrothermal
chemistry, or Lithothermes habitat. It therefore treats a complex as a candidate
district, not a confirmed spring or mineral deposit.
