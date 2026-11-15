# Fieldbook: the new Stone to State frontend

**Name:** Fieldbook. A fieldbook holds observations, maps, sketches, and stories about the same place. It fits a world that can be explored scientifically and imaginatively without treating those two kinds of knowledge as interchangeable.

## Implementation status

The first Explore and Living Sky journey is available at `/frontend/fieldbook/`.
It reads the new compact `output/fieldbook.json`, offers searchable layers and
places, draws major rivers and modelled population centres on the default
elevation atlas, keeps map selection across Explore, Field guide, and Model, and connects
the three illustrated profiles to generated ecological regions. The established
viewer remains the default and receives contextual links for the full inspector,
capacity estimate, and settlement ledger. The advanced tools, complete layer
catalogue, richer geographic selection, and cutover checks below remain to be
migrated before Fieldbook replaces the current viewer.

## Goal

Make the world map the common starting point for exploration, creative material, and model explanation. A visitor should be able to select a place, understand what the generator says about it, encounter authored material connected to it, and follow either thread deeper without losing their location.

The first release is a new interface for existing data and the Living Sky material. It does not add a general-purpose content editor or imply that lore, historical events, or creature populations are generated when they are not.

## What changes

The current `frontend/index.html` gives permanent space to a large layer catalogue and an exhaustive cell inspector. Its top navigation also promotes the model trace, carrying capacity, and settlement ledger to separate workspaces. Fieldbook replaces that arrangement with three destinations:

| Destination | Main question | Contents |
| --- | --- | --- |
| **Explore** | What is here? | One large map, layer and overlay pickers, selected-place panel, contextual actions. |
| **Field guide** | What lives and happens here? | Illustrated entries for creatures, places, and later cultures; relationships and links back to the map. |
| **Model** | Why does the generator say this? | Causal trace, assumptions, limitations, raw fields, and advanced analyses. |

Capacity and settlement estimates are analyses of a selected place, reached from that place or from Model. They should not require a separate top-level navigation choice. The long-form Dracotheuthis dossier can remain available as an editorial source, but Fieldbook uses the main map and selection state rather than building another independent map.

## Core interaction

1. Open Fieldbook to the world map with a readable default layer and named geography.
2. Search or browse map layers in a popover. Keep overlays and display settings in a separate, compact control. Show the active layer and legend on the map.
3. Select a cell, named feature, ecological region, or site. The place panel identifies exactly what was selected and offers a short overview. The map stays visible.
4. Switch the panel between **Overview**, **Stories**, and **Data**. Overview gives a few useful facts and opportunities. Stories lists connected authored entries and explains why they appear here. Data holds detailed values, methods, and links to the model trace.
5. Open a field-guide entry for its illustration, description, relationships, and linked places. “Show on map” returns to the same world map with the relevant region or feature selected.
6. Open Model with the current selection and layer already in context. Returning to Explore preserves map position, layer, overlays, and selection.

Use explicit selection controls. Hover may preview a feature but must not be required to reveal or dismiss the place panel, especially on touch screens.

## Screen structure

### Explore

- A small header contains the project name, world identity, and the three destinations. Move legacy links and infrequent actions into an overflow/help menu.
- The map gets the available width. A layer picker opens on demand with search, categories, and recently used layers. Overlays, sea-level display, and seam offset live in a separate menu; advanced display settings start collapsed.
- A contextual panel appears after selection. On wide screens it docks to the right and can be resized or closed. On narrow screens it becomes an explicit bottom sheet with collapsed, half, and expanded positions. The map remains operable when the sheet is collapsed.
- The panel starts with place name, feature kind, location, and a short landscape sentence. It then shows a small set of facts relevant to the selected feature, rather than every exported field. Relevant actions include “Trace this result,” “Estimate capacity,” “Examine settlement,” and “Open region” where those actions are valid.

### Field guide

- Entries use generous typography and the existing illustrations. Each entry has a concise overview, relationships, source or provenance, and related places.
- A place or region may have multiple entries. An entry may span multiple places. Neither relationship should be inferred solely from proximity to a marker.
- The current Dracotheuthis material is the first complete example: giant, aeroraptor, and mistfalcon profiles; habitat regions; possible stranding sites; and the three related resource opportunities.
- Keep a direct path from every map-linked entry to its source dossier. Later entries should use the same content structure rather than custom page-specific JavaScript.

### Model

- Preserve the existing causal atlas and detailed analysis capabilities, but present the active result first: value, direct causes, rule, and limitations. The full dependency graph and raw export follow as deeper views.
- Capacity and settlement analyses share the current selected cell and assumptions. Their results remain clearly labelled as estimates or ceilings.
- Keep model language and field-guide prose visibly distinct. A habitat suitability score should not appear as an animal count; a resource opportunity should not appear as an operating industry.

## Content and data rules

The generated world remains the source for geography, names, map layers, ecological suitability, resource potential, and model explanations. Authored entries live in a small, explicit content catalogue with stable entry IDs, title, kind, summary, illustration and alt text, relationships, source reference, and links to world entities or suitability rules. A connection to a generated feature records its world seed or export identity and feature ID. If a regenerated world no longer contains that feature, show the link as unresolved for review rather than silently attaching the story elsewhere.

Every claim shown in the interface should have an understandable status:

- **Modelled:** calculated from the current world export.
- **Authored:** established in creative source material.
- **Possible:** an interpretation or scenario consistent with the model, but not simulated as an event or population.

The first version can read the existing `output/world.json` and a small authored-content file. Do not copy model values into the content catalogue. Reuse the existing `dracotheuthis.json` export only where a compact standalone presentation needs it; the main map should not maintain a second ecological renderer or separate selection state. If the full world export becomes a measurable loading problem, split a versioned map payload from detailed inspection data as a later performance task.

## Implementation approach

Build at `frontend/fieldbook/` while the current viewer remains the default. Reuse proven map geometry, hit testing, sailing calculations, and export contracts, but move them into modules with clear interfaces. Keep selection and view state in one place: world identity, selected entity, map transform, active layer, overlays, and open panel. A field-guide entry and a model analysis should both navigate through that state.

Prefer browser-native HTML, CSS, and JavaScript initially; the existing project is served locally without a frontend build. Use shared design tokens and components for buttons, panels, labels, legends, and empty/error states. Do not copy the current `app.js` wholesale into a new shell: extract capabilities as they are needed by a complete user flow.

## Delivery sequence and acceptance checks

### 1. Explore foundation

Build the shell, map, layer picker, overlay menu, selection model, and responsive place panel. A visitor can pan, zoom, change layers, select a cell or named feature, and return to the same selection after opening another destination. Keyboard users can reach the controls and select a listed place without relying on canvas hit testing.

### 2. First creative journey

Connect the three Living Sky profiles, their images and source, ecological regions, and related resource opportunities. From a selected habitat region, a visitor can open the relevant entry, read why the region is suitable, and return to that exact region. The UI distinguishes modelled suitability from authored behaviour and possible cultural consequences.

### 3. Model and analyses

Bring over causal trace, detailed data, capacity, settlement ledger, sailing route, and regional view through contextual actions. Verify that changing an analysis assumption does not alter the underlying map or authored content. Preserve existing interpretation and limitation notes.

### 4. Cutover

Compare the new frontend with the old viewer using a feature checklist, not visual similarity. Check desktop, tablet, touch, and keyboard flows; loading and missing-data states; and a regenerated world where feature IDs differ. Measure initial loading and map interaction before deciding whether the export needs splitting. Once all required journeys work, make Fieldbook the default `/frontend/` entry and keep the old viewer at an explicit legacy path for a short transition.

## Out of scope for the first release

In-browser creative editing, publishing, generated prose, simulated creature counts or movement, culture and history generation, and a general content-management system. The design should leave room for authoring later, but the first release proves that existing creative material and generated evidence can be explored together coherently.
