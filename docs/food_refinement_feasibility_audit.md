# Food refinement feasibility audit

This is the pre-shore-correction baseline, committed as `c248fef`. The
overworld generator now reduces parent food area by the dry fraction of its
refined shore mask, and local soil now refines salinity, mineral nutrients,
and waterlogging.
Re-running the audit on the current generator therefore
produces different parent food targets; the results below document why the
shore correction was introduced.

Run on 2026-11-13 with the current `world.toml` (seed 280880, 640 × 400
overworld cells). The executable audit is `python -m tools.audit_food_refinement
--config world.toml --sample 1000`; its detailed output is
`output/food_refinement_audit.json`. The script regenerates the overworld in
memory and never replaces `world.json` or `regional_parent.json`. The saved
exports at the time of this run predated the current food columns, so they
could not provide authoritative food targets.

## Question

Can the existing 25 km food potential be placed in the current 1 km terrain,
soil, and vegetation without changing the overworld's food or population
results?

For each sampled land parent, the script obtains the exact parent land-class
fractions and production-mode yields from the regenerated overworld. A mode's
parent target is its yield in kg/ha/year multiplied by its compatible parent
land area. Modes are alternative uses of land; their targets are never added
as simultaneous production.

It then generates the parent's 625 local cells and computes:

1. **Land-area pressure.** Productive parent hectares minus physically dry
   local hectares. A positive number means the parent's *land-class areas*
   cannot be copied exactly. It does not by itself mean the parent food output
   cannot be placed: a smaller area might have higher yield.
2. **Raw local difference.** The current local soil and vegetation rules,
   passed through the overworld food equations without reconciliation. This
   indicates the scale of adjustment but is not a feasibility proof.
3. **Optimistic yield ceiling.** For each mode, allocate its full parent
   compatible area to the *highest yielding* dry 1 km cells, ignoring all
   competition with other modes and land classes. If this still falls short,
   the parent target cannot be reached under the current local yields. A pass
   does not prove that a joint allocation is feasible.

The sample deliberately includes high-output, steep, saline, floodplain, and
shore parents. It is **not a world-wide prevalence estimate**. After the
stress picks, 405 parents were selected at random from the remaining land.

## Results

| Diagnostic | Sampled parents |
| --- | ---: |
| Generated and audited | 1,000 |
| Parent productive area exceeds local dry area | 241 |
| That land-area pressure exceeds 20% of parent productive area | 160 |
| At least one mode misses its optimistic ceiling | 405 |
| At least one mode exceeds the accepted 5% difference | 342 |
| At least one mode misses by more than 20% | 124 |
| All 625 cells dry, yet a mode misses by more than 5% | 214 |
| Parent flood area-time could not fit the local floodplain proxy | 0 |

Among the 405 background picks, 34 had land-area pressure, 45 had a
mode ceiling shortfall above 5%, and 11 had one above 20%. The stress-selected and background results
must be kept separate when interpreting frequencies.

The largest land-area pressures are at parents `(387, 206)` and `(386, 207)`:
only 5,700 and 7,200 of 62,500 hectares remain dry, while the overworld
classifies about 61,700 hectares as productive in each. Exact preservation of
the parent land-class areas is impossible there. Preserving food output on the
small dry remnant would require a very large increase in output per hectare.

Material mode-ceiling failures occur in 222 sampled parents for roots, 201
for grain, 144 each for forage and browse-fed meat, 95 for pulses, and 16 for
fruit. These counts overlap. The 214 fully dry failures show a second issue:
the current local climate, soil, vegetation, and slope detail can imply lower
yields than the parent's result even when shore retreat removes no land.

## What the large shortfalls have in common

The 124 sampled parents with a mode shortfall over 20% divide into two clear
groups:

- **61 lose dry land to a refined shore.** Every one of these also has less
  dry land than the parent's productive-class area. Their median dry share is
  59%. The extreme examples above retain under 12% of the parent area as dry
  land. This points to a parent land-area estimate that is too generous for
  some coastal or lakeshore cells, not mainly to a crop-response parameter.
- **63 are fully dry, and every one misses the roots target.** Among them, 29
  have mean local slope below 10 m/km. They are generally rainy, flat, and
  wet: median parent rainfall is 1,792 mm/year, while local waterlogging
  averages 0.59 against the parent's 0.44. Their local soil rule can make too
  much of the tile unsuitable for roots even though its best patches still
  have reasonable yield. The other 34 are rugged; 32 sit on mafic volcanic
  bedrock. Their median parent nutrient index is 0.94 versus 0.69 locally,
  and the median local slope is much steeper than the parent's. The local
  soil rule omits the overworld's volcanic nutrient addition, so this is a
  plausible source of the discrepancy, alongside local relief and moisture.

These are diagnostic associations from a stress-weighted sample, not proof
that the overworld parameters are wrong. The next controlled comparisons
should change one rule at a time: make local volcanic nutrients and wetness
better reflect their parent guidance, rerun the same audit, then examine the
remaining shoreline cases. For those cases, an overworld-wide coastal land
fraction or food-area adjustment could revise food and downstream population
together. Such a revision should be assessed against every coast, including
ones that passed this sample, before adopting it.

## Interpretation and limits

The audit **does find allocation pressure** under the current rules. A 5%
local difference is acceptable for food potential; it is not a physical
invariant like downhill drainage. The most consequential cases are the 124
sampled parents with a mode shortfall over 20%, especially those with severe
shore-area loss. The land-area pressure is a contradiction only if the parent
productive class *areas* are treated as exact. The optimistic yield failures are conditional on
the current 1 km environmental estimates; some may disappear if the local
soil or vegetation rules are revised, or if the overworld's parameters are
revised and the entire world is regenerated.

Local salinity and erosion risk do not yet exist as 1 km fields. The audit
holds their parent indices constant within each tile. It places the parent's
seasonal flood area-time into local floodplain-material cells when available.
These are explicit diagnostic assumptions, not a finished refinement of
those inputs. The 5% line is the accepted food-potential tolerance; 20% is
used here to highlight cases worth resolving before local placement.

No joint land-class allocation is attempted here. A later allocator can keep
the overworld's population and food-support entitlements authoritative while
allowing local food potential to aggregate within 5% of its parent. It should
report larger differences, especially extreme shore cases, and keep land area,
yield potential, and allocated population as separate quantities. If exact
parent land-class areas are required, the shore cases need a separate parent
contract decision first.
