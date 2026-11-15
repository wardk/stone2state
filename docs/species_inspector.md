# Species and biome hierarchy MVP

The main world viewer's selected-cell panel keeps the existing 16 potential
natural vegetation biomes as its parent categories. It derives a descriptive
subtype and possible habitat patches from the cell's floodplain, salinity,
waterlogging, elevation, slope, and water-access fields. These are coarse
descriptions, not additional area-conserving biome rasters. A 25 km cell can
contain several habitats; the inspector does not claim their exact locations.
Up to three candidates associated with the subtype are shown as illustrations
from the species catalogue. They do not establish the subtype or confirm presence.

The species inspector reads the 464 authored records from
`backend/data/species_catalog.json`. Regenerate that static file after editing
the workbook with `python tools/export_species_catalog.py`. No spreadsheet
library is needed to run the viewer.

The first screen uses realm (when chosen), annual mean temperature, annual
precipitation, full seasonal temperature range, rainfall seasonality, and
coarse aquatic access. It ranks survivors by climate response and broad
vegetation cover/productivity. The score is a relative sorting aid, **not** a
probability, abundance, or assertion that a species lives in the cell. A
record's elevation, slope, moisture, fertility, geology, and food/host needs
are shown as unresolved flags where relevant; local habitat pockets and prey
are not yet modeled. Aquatic candidates are screened for water access, but
marine versus freshwater specialization is not yet resolved.

No `Realm_ID` is assigned by the world generator. The default **Unassigned ·
all realms** deliberately includes all workbook realms. Choosing a realm is
an explicit scenario filter, not a claim about that landmass's history.

The catalogue is currently an authored reference. It does not replace the
existing Dracotheuthis ecological features or the folk species used by the
carrying-capacity model.
