# Overseas resource opportunity test

Run `py -m backend.overseas_mvp` from the project root. Open
`output/overseas_mvp/index.html` directly. The experiment is separate from
`generate_world` and does not change the regional MVP or its outputs.

The procedure generates the same regional candidate network and five-round
regional result as `network_mvp`, then tests one overseas opportunity pass:

1. Treat a resource as a *relative shortage* when a developed cluster's own
   opportunity, plus the best discounted opportunity among its selected trade
   partners within two hops, falls below the 60th-percentile cluster profile.
2. Consider existing coastal candidate clusters above the 75th percentile for
   that resource. A supplier has no minimum market size; a strong buyer can
   therefore seek a weak supplier.
3. Find a receiving gateway on an active regional path (or in the buyer's
   cluster) and an ocean-only, land-avoiding route of 1,400–4,000 km. Cost and
   harbour potential discount the opportunity score.
4. Select up to two resources per buyer and three buyers per supplier, using
   deterministic strongest-offer ordering. Apply bounded development-opportunity
   increments to buyer and supplier clusters, and a smaller increment to a
   separate receiving gateway cluster.

The no-overseas control is the exact regional result; another diagnostic counts
deals when regional partner supply is ignored. A reduction with regional supply
enabled confirms the mechanism looks for *unmet* complementarity rather than
merely pairing high and low resource values. No commodity quantities or prices
exist, so the score and occupation increments are scenario assumptions, not
claims about real production, trade, settlements or infrastructure.

Only the regional MVP's five profile fields (salt, iron, construction timber,
fuelwood and copper) are tested. Existing coastal candidates can be sources;
inland deposits, unselected coasts, and other resources are not yet considered.
The sailing opportunity layer now supplies physically routed sea paths and a
relative directional difficulty based on annual prevailing wind. The score
discounts that km-equivalent difficulty, including neutral geometric coastal
access, with a configurable experimental scale. Wind-neutral offers use the
same scoring rule and candidate set, so their selected-deal count is the
controlled comparison. The layer still has no wind speed, seasonal wind,
currents, storms, ship capability, or security model.

## Historical distance-only full-resolution run

World seed 12345 yielded 39 selected overseas opportunities of 1,407–3,931 km.
This result predates the sailing layer and is context, not the wind-neutral
control for the new scoring rule. New runs report both wind-neutral and
wind-aware selected opportunities in `summary.md`.

At the same 320 × 200 seed-12345 grid, the sailing-layer run selected 43
wind-neutral and 44 wind-aware opportunities; 33 selected buyer–supplier–resource
identities differed. The historical 39 and new 43 use different route/access
definitions, so their difference does not measure wind's effect. See
`docs/sailing_layer.md` for additional generated worlds and route diagnostics.
Twenty-six have a supplying cluster whose occupied-support proxy is less than
half the buyer's. The unmet-resource check reduced selected deals from 49 to
39 compared with treating only the buyer's own profile as accessible supply.
The chosen resources are copper (12), iron (11), construction timber (8),
salt (5) and fuelwood (3).

The illustrative overseas occupation increment is 7.1% of the regional
occupation proxy, under the bounded response chosen for this test. That
percentage is a sensitivity output, not an estimate of actual economic
growth. The case establishes that the mechanism can create directional,
resource-specific long-distance links to weak suppliers.

Only four selected deals have suppliers whose clusters gained less than two
percentage points from regional exchange. Thus this first pass does not
explain most of the darkest regions on the earlier map. Reaching genuinely
latent resource districts will require proposing source sites from resource
potential itself, including places with no existing candidate centre. The
present source pool is intentionally limited to coastal candidates.

The interactive comparison is in output/overseas_mvp/index.html; a static
four-panel view is saved as output/overseas_mvp/comparison.png when Pillow
is available. All resources and routes can be inspected per selected deal.
