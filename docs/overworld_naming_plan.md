# Overworld geography and naming plan

## Implementation status

The first working slice is in `backend/geographic_features.py`,
`backend/overworld_names.py`, the source-only `worldofnames/` package, and the
ordinary world export and viewer. It gives fixed-seed feature IDs at the
current grid resolution; groups major-river segments; identifies connected
landmasses, open oceans, sheltered marine basins, lakes, coarse highland ranges,
and contiguous physical land regions. Names are generated using a separate,
provisional present-day culture grid. Names appear in the map and selection
inspector. The culture grid is a worldbuilding scenario, not a simulated
society. The later milestones below remain the direction for improving feature
boundaries, cultural geography, history, and refinement.

## Goal

Give recognizable overworld features persistent identities and names that are
linguistically related across neighboring cultures. A name should belong to a
feature, survive map display changes, and support local forms, exonyms, and
historical forms. The physical world remains the source of feature geometry;
the naming system interprets that geography through cultures.

The extracted `worldofnames/` package is the starting engine. Its `WorldContext`
protocol expects a culture tree, adjacent regions, dated cultural layers, and
`EntityRef` objects. It already coins rivers, mountains, regions, settlements,
people, and personal names, and can adapt inherited names or produce exonyms.
It does not yet have templates for islands, seas, or lakes.

## Current state and boundaries

- Hydrology has lakes, watersheds, river nodes, and river **segments**. A segment
  runs between graph nodes; it is not necessarily the whole named river.
- Population geography has candidate centres. Network development rates some
  centres as developed, but neither stage creates a dated settlement or society.
  A centre can receive a provisional site label; a settlement name requires an
  explicit settlement entity later.
- Tectonic plates, tectonic zones, and bedrock provinces are scientific
  identities. They can inform geographic extraction but should not directly
  stand for continents, mountain ranges, or cultural regions.
- The world has no culture tree, cultural territories, or dated cultural
  succession. The first naming slice can use provisional cultural geography,
  clearly labelled as such. It must not invent a conquest history from the
  network opportunity scores.
- The canonical map is a cylindrical grid: east and west join; north and south
  do not. Geographic components, neighbors, and boundaries must use that
  topology.

## Proposed model

### 1. Geographic feature catalogue

Add a derived catalogue after the physical geography is available. Each record
has `id`, `kind`, `geometry` or member cells, representative location, extent,
adjacent feature IDs, parent feature IDs where useful, and provenance explaining
its extraction. Keep the feature ID separate from its displayed name and from
the array index used by an extraction algorithm. Export a compact feature list
and cell-to-feature lookup arrays only where interaction requires them.

The initial catalogue should include:

| Kind | Extraction rule | Important identity rule |
| --- | --- | --- |
| Lake | Reuse hydrology's lake footprint and ID. | One lake entity for all its cells. |
| River | Group directed segments into a main course and named tributaries using an explicit confluence rule, such as the upstream branch with the greatest flow or drainage area. | Every segment maps to one named river; a river can own many segments. Keep source segment IDs for inspection. |
| Island / landmass | Find connected land components with east–west wrapping. Classify size and isolation; allow a large component to be called a continent. | One physical component may have several cultural names. |
| Ocean / sea | Identify connected ocean first, then partition large connected water into geographic basins and coastal seas using a documented boundary rule. | Do not equate one globally connected ocean component with one sea. |
| Mountain range | Group connected high-relief ridge terrain with elevation, slope, and ridge continuity; permit subranges. | A tectonic zone is evidence, not automatically a range. |
| Geographic region | Delineate contiguous areas around natural barriers, coasts, drainage, and landmasses at a declared scale. | Geographic regions are distinct from cultural territories and geological provinces. |

The classification thresholds and tie-breakers belong to a versioned feature
extraction specification. At 25 km resolution, small islands, narrow straits,
and individual peaks may be unresolved; avoid claiming more detail than the
grid supports. Record a feature's parent ID for future regional refinement.
Cross-resolution identity needs an explicit matching rule rather than assuming
that a cell component number will persist.

### 2. Cultural geography

Create a separate set of **naming regions**: contiguous territories whose
inhabitants share a naming tradition at a given time. They may follow natural
barriers, but need not coincide with a landmass, watershed, or geographic
region. Store region adjacency and cultural layers separately from the
physical feature catalogue.

For the first slice, use a seeded culture tree and present-day territories.
Related territories should inherit related naming traditions; contact along
adjacent borders can produce borrowing. Start with one active `Layer` per
territory. Add earlier layers only when the project has an explicit historical
scenario or assumptions approved as worldbuilding data. A single present-day
layer still exercises the generator's related-language behavior without
claiming simulated migrations or conquests.

A physical feature can cross several naming regions. Give it a deterministic
primary region for initial coining (for example a river's lower course or a
range's largest occupied region), and retain all intersected regions so their
local names can be requested. This is an adapter rule, not a claim that every
community historically used the primary region's name.

### 3. Naming adapter and result

Implement `WorldContext` against the feature catalogue and naming regions:

- `cultures()` returns the culture genealogy.
- `regions()` and `neighbors(region)` expose naming territories and their
  wrap-aware adjacency.
- `layers(region)` returns the territory's cultural layers.
- `entity(id)` returns an `EntityRef` with kind, primary region, optional
  founding date, and feature attributes.
- `entities(region)` lists features associated with the region, ordered by ID.

Use a namespace such as `river:<feature-id>` or `island:<feature-id>`. Natural
features have no founding date. If an actual settlement stage is added, use its
own stable settlement ID and founding time; do not convert a candidate-centre
ID into a historical town by changing only its label.

Store a name record keyed by feature ID and viewpoint or culture. It should
contain the endonym, display form, pronunciation, gloss when available,
alternative or historical forms, the generating culture and stage, and the
naming-engine and feature-catalogue versions. The map's default display form
is a view choice; it must not overwrite the endonym. Use the engine's seeded,
order-independent API so asking for names in a different order gives the same
result.

Extend the generator with templates and lexical elements for `lake`, `island`,
`sea`, and, if needed, `continent` and `mountain_range`. Define their
inheritance/renaming tendencies explicitly. Prefer reusing a parent or nearby
feature's root where a name is transparently derived, instead of coining each
geographic name independently. Keep the API independent of the overworld's
NumPy arrays through the adapter.

## Generation and export order

1. Generate the existing physical, resource, sailing, population-geography,
   and network-development results as today.
2. Extract geographic features from the completed physical layers. This stage
   reads terrain, hydrology, and topology, but not the name catalogue.
3. Build naming regions and a seeded culture genealogy from explicit
   worldbuilding inputs. Development centres may inform later inhabited
   territories, but opportunity alone must not establish a culture or history.
4. Adapt the completed world through `WorldContext` and generate names.
5. Export `features`, naming-region metadata, and `names` alongside the current
   arrays. The viewer resolves a selected cell or river segment to a feature
   ID, then to a chosen name form.

Keep the naming stage downstream of physical generation. Changing an anchor
language or spelling preference should change displayed names without
regenerating elevation, rivers, or network opportunities. A changed feature
boundary can legitimately change which physical entity owns a name; report
that through extraction and naming version fields.

## Delivery sequence

### Milestone A — Feature identity

Implement lakes, whole rivers, land components, and basic mountain ranges as
typed features with lookup maps. Render their outlines or paths in a diagnostic
view. Inspect seam-spanning land and water, confluences, and nearby ranges.

**Gate:** Every included cell or segment resolves to the expected feature;
features are connected under the stated topology; IDs and memberships are
repeatable for a fixed seed, grid, and extraction version.

### Milestone B — Cultural input and adapter

Add naming territories, their adjacency, the culture tree, and one current
layer per territory. Implement `WorldContext` and validate that each feature
has a valid primary naming region and all referenced cultures exist.

**Gate:** The adapter satisfies the naming generator's protocol and gives the
same entity and neighbor results regardless of query order. Features crossing
territories can be named from each territory's viewpoint.

### Milestone C — Name generation

Integrate only the source package and required data from the zip; exclude its
demo output, cached audio, and test cache. Add missing geographic templates.
Produce a deterministic catalogue for selected large features, rivers, lakes,
and regions first; expand to smaller features when map density is understood.

**Gate:** Fixed inputs give identical names in any request order; related
cultures yield regular linguistic correspondences; duplicate display names in
the same territory are detected and resolved; names remain attached to feature
IDs when map layers change.

### Milestone D — Viewer and explanations

Add an optional label overlay with scale-aware density and collision handling.
The inspector shows the physical feature, local name, familiar or player
language form, other attested forms, and how the name was constructed or
adapted. Keep provisional site labels visually distinct from settlement names.

**Gate:** The same feature has one selectable identity across its footprint;
labels do not imply a finer resolution than the model; toggling label language
does not change geometry or saved feature identity.

### Milestone E — Richer geography and history

Partition seas and geographic regions more carefully, add subranges and
tributary naming, and introduce dated settlement and cultural succession only
when those worldbuilding layers are defined. Review generated names with map
examples from several seeds, especially at cultural borders and the world
seam.

**Gate:** Cross-border features expose appropriate exonyms or borrowed forms;
historical forms have traceable layers; no history is presented as a physical
simulation result when it came from scenario input.

## Decisions to make during implementation

1. **Cultural geography source:** use a procedural present-day culture map for
   the first release, or supply a hand-authored scenario. Both fit the adapter;
   the choice affects how much of the world's cultural story is generated.
2. **Default map language:** show local endonyms, a player's familiar forms,
   or a configurable mixture. Preserve all forms in the catalogue regardless.
3. **Feature scale:** set minimum area, length, and relief thresholds for what
   earns a separate name at 25 km resolution. Keep unnamed minor features
   inspectable by ID rather than forcing a label onto every cell.
4. **Persistence across regeneration:** fixed seed and version guarantee
   repeatability. Carrying player-edited names into a materially changed
   geography requires an explicit feature-matching or migration process.
