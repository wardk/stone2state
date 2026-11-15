# Focused 5 km water review

> **Historical.** This describes the water-first 5 km preview that was removed
> in November 2026. The current design is in
> [regional_refinement.md](regional_refinement.md). Modules, endpoints, viewers,
> and commands named below no longer exist.

## Scope and reproducibility

This review used a seed-54321, 640 × 400 parent export in
`output/regional_parent.json`. A fresh checkout must first run
`python -m backend.export --config world.toml` to create that ignored input.
The review samples twelve 3 × 3 parent regions (each
15 × 15 cells at 5 km); it does not scan or precompute the full 5 km world.
The selection is derived from parent lake records, enclosed basins, incoming
drainage links, river mouths, relief, flow and the cylindrical seam. Reproduce
it with:

```powershell
python -m tools.review_5km_water
python -m tools.audit_5km_water_sample
```

The commands write `output/5km_water_review_selection.json`,
`output/5km_water_review_audit.json`, and
`output/5km_water_review_contact_sheet.png`. These generated results are ignored
by Git; the reviewed contact sheet is preserved below in `docs/`. The sheet
uses full-cell colours
like the current region viewer; blue tributary cells are *not* claims that a
25 km² cell is completely wet. Dots mark planned major channels, and thin
contours show final terrain.

![Twelve sampled 5 km water regions](5km_water_review_contact_sheet.png)

## Fixed sample

Coordinates are 25 km parent addresses. Open each as
`/frontend/region.html?x=X&y=Y` through the regional server.

| Case | Parent (x, y) | Initial hard reports | After constraint separation: provisional grade / lake-reference reports |
| --- | ---: | ---: | ---: |
| Small lake 56 outlet | 515, 122 | 4 | 2 / 1 |
| Largest lake 115 outlet | 286, 346 | 7 | 2 / 12 |
| Enclosed basin 0 outlet | 434, 271 | 2 | 0 / 11 |
| Enclosed basin 1 outlet | 343, 333 | 3 | 0 / 14 |
| Inland junction 1 | 383, 128 | 2 | 1 / 0 |
| Inland junction 2 | 388, 125 | 4 | 2 / 0 |
| River mouth 1 | 423, 295 | 6 | 3 / 2 |
| River mouth 2 | 24, 140 | 0 | 0 / 0 |
| Low-relief wet valley 1 | 599, 316 | 10 | 5 / 0 |
| Low-relief wet valley 2 | 85, 210 | 10 | 5 / 0 |
| Steep river valley | 348, 277 | 2 | 1 / 0 |
| East–west seam | 0, 96 | 6 | 3 / 2 |

## Findings

1. **The major-water plan succeeds, but its all-cell drainage extension had
   grade conflicts in the initial review.** `water_first` was `feasible` in all
   twelve regions. `all_cell_drainage` was `infeasible` in eleven, with 56 reported issues:
   24 fixed-water-grade conflicts and 32 uphill child edges. Some reports
   refer to the same underlying edge. The small-lake sample, for example,
   requires grades of 895.78 m and 944.85 m at two cells whose fixed grades
   are about 860.86 m and 860.66 m. These are concrete contradictions to
   resolve before treating child drainage grades as accepted geometry.
2. **One initial sample was incomplete without a hard grade error.** River mouth 2 has
   eight `unresolved_lowland` cells and seven provisional wetland cells. This
   is an explicit uncertainty, not a failed crossing.
3. **Wetland extent remains unspecified.** The sample includes 168 wetland
   cells, all with unknown `wet_area_fraction`. The selected low-relief
   valleys show coherent bands of wetland around channels, but the map paints
   each whole cell green. It does not yet communicate how much of each cell
   is marsh.
4. **River display exaggerates width.** The viewer colours each river or
   tributary cell as a full 5 km square even though the data stores a much
   narrower `channel_width_m` and `wet_area_fraction`. The sample shows long
   blue bars and stair steps, especially at junctions and mouths. This is
   primarily a rendering issue; the current centre-to-centre path choice also
   contributes to straight geometry.
5. **Lake and enclosed-basin footprints are connected in these views, but
   their levels and extents retain the existing provisional status.** The
   sample does not establish their correct seasonal or water-balanced size.
   No new lake solver is needed to address the display and grade findings.

## Follow-up: provisional grade separation

`regional-all-drainage-3` now distinguishes sea level and accepted major
channel levels from provisional wetland surfaces and lake reference levels.
When a wetland's guessed level is below its assigned drainage grade, the cell
becomes `unresolved_lowland` and keeps its original level as diagnostic data;
it is not displayed as a newly deep wetland. Lake cells remain flat at the
current reference level, but contradictions involving that provisional level
are reported separately rather than certified as hard failures.

The same twelve regions had **zero hard grade issues** and all twelve
remained **incomplete**. At that stage they contained 24 provisional
wetland/inland-surface adjustments and 42 lake-reference reports (some of
those were two reports of the same edge). This was a classification and
constraint fix, not a solution to all local routes or lake levels. The
"initial hard reports" column above preserves the starting comparison.

## Pragmatic feature refinement

The subsequent [implementation](5km_pragmatic_water_features_plan.md) treats
lake cells as one flat body for display, keeps their parent flow as a separate
ledger, chooses minor drainage routes with a terrain cost, and hides minor
streams that require excessive cuts or backwater. The map now draws narrow
channel lines and hatches wetland candidates rather than painting every
river or wetland cell as full-area water. Accepted tributary corridors and
feature metadata are passed to the 1 km preview.

The latest twelve-region run has **zero hard validation issues**, **25
provisional wetland-surface adjustments**, **13 lake-reference interface
reports**, and **172 accounting-only minor-route cells** (62 terrain-cut
routes and 110 channel-geometry cases). The latter are intentionally not
shown as accepted streams. All twelve requests remain `incomplete` because
lake levels, some minor routes, and wetland coverage are still provisional.
Lake cells in each sampled region share one reference level; three visible
declared outlet regions each have one outlet anchor. The largest sampled
parent lake-flow residual is about 0.000015 m³, a floating-point rounding
amount. The current machine-readable audit and contact sheet show this state.

The neighbor-overlap validator was also run for the small lake, one wet valley,
and the seam. Each east and south comparison had 150 shared cells and no
mismatches. This checks deterministic overlap for those three requests, not
every possible boundary.

## Suggested next narrow slice

The remaining optional refinement is to inspect the 13 lake interfaces and
the largest unresolved minor corridors individually if they matter for a
specific journey or 1 km scene. A coarse wetland coverage estimate could
also improve display. Re-run the same fixed sample after any such change;
lake storage and seasonal shorelines remain outside this slice.
