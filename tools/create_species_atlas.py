"""Create a shareable three-region species atlas from the current 1 km tiles.

Run: python -m tools.create_species_atlas
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.ndimage import distance_transform_edt

from backend.parent_export import parent_from_export
from backend.tile_soil import _interpolate_parent
from backend.tile_views import TileSource
from backend.vegetation import BIOME_NAMES
from tools.create_regional_maps import FIGURE_BG, draw_locator, raster, stitch


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "species_atlas_for_friend"
CATALOGUE = ROOT / "creative_input" / "batch 1 biogeografische database.txt"
PARENT = ROOT / "output" / "regional_parent.json"
REGIONS = (
    ("willow_river", "The Willow River", (147, 56), "vegetation", ("FL_009", "FA_003"),
     "A cool, well-watered river network threads woodland and open ground."),
    ("heather_moor", "The Heather Moor", (379, 322), "waterlogging", ("FL_039", "FL_040"),
     "Moist, relatively lean soils make a patchwork of heath and berry-bearing woodland plausible."),
    ("spruce_highlands", "The Spruce Highlands", (107, 310), "vegetation", ("FL_003", "FA_021"),
     "Boreal forest gives way to open high ground across steep local relief."),
)
SHORT = {
    "FL_009": "White willow", "FA_003": "Eurasian beaver",
    "FL_039": "Heather", "FL_040": "Bilberry",
    "FL_003": "Norway spruce", "FA_021": "Eurasian lynx",
}
HOOK = {
    "FL_009": "Flexible wicker and bank-stabilising roots",
    "FA_003": "A waterway engineer; waterproof pelt in the catalogue",
    "FL_039": "Heather honey and tough brushwood",
    "FL_040": "Berries and purple dye in the forest understory",
    "FL_003": "Straight softwood and resin from cold slopes",
    "FA_021": "A forest predator with a luxury pelt",
}
SYMBOLS = ("o", "D")
COLORS = ("#f6d36b", "#f78f71")


def catalogue():
    with CATALOGUE.open(encoding="utf-8-sig", newline="") as handle:
        return {row["Species_ID"]: row for row in csv.DictReader(handle, delimiter=";")}


def local_fields(source, centre, mosaic):
    x0, y0 = mosaic["origin_parent"]
    fields = {name: np.full((125, 125), np.nan) for name in ("nutrient", "ph", "tree", "temperature", "amplitude", "rain")}
    climate = source.parent.vegetation_refinement
    elevation = source.parent.elevation.elevation_m
    lapse = source.parent.config["climate"]["lapse_rate_c_per_km"]
    for row in range(5):
        for col in range(5):
            px, py = x0 + col, y0 + row
            record = source.record(px, py)
            if record["status"] != "generated":
                continue
            area = np.s_[row*25:(row+1)*25, col*25:(col+1)*25]
            soil, vegetation = record["soil"], record["vegetation"]
            fields["nutrient"][area] = soil.mineral_nutrient_supply
            fields["ph"][area] = soil.ph
            fields["tree"][area] = vegetation.tree_cover_fraction
            local_ground = record["tile"].surface_m
            parent_ground = _interpolate_parent(elevation, px, py, 25)
            fields["temperature"][area] = _interpolate_parent(climate.annual_temperature_c, px, py, 25) - lapse * (local_ground-parent_ground)/1000
            fields["amplitude"][area] = _interpolate_parent(climate.seasonal_temperature_amplitude_c, px, py, 25)
            fields["rain"][area] = _interpolate_parent(climate.annual_precipitation_mm, px, py, 25)
    fields["slope"] = np.hypot(*np.gradient(mosaic["ground"]))
    fields["stream_distance"] = distance_transform_edt(~mosaic["stream"])
    return fields


def candidate_mask(species_id, item, mosaic, fields):
    dry = mosaic["water"] == 0
    ground = mosaic["ground"]
    mask = dry.copy()
    for prefix, values in (("T_avg", fields["temperature"]), ("T_amp", fields["amplitude"]),
                           ("P_ann", fields["rain"]), ("Elev", ground),
                           ("Slope", fields["slope"]), ("Soil_Fert", fields["nutrient"])):
        mask &= (values >= float(item[prefix+"_Min"])) & (values <= float(item[prefix+"_Max"]))
    woodland = np.isin(mosaic["biome"], [BIOME_NAMES.index(v) for v in
                                        ("temperate_woodland", "temperate_forest", "boreal_forest")])
    wet = mosaic["waterlogging"]
    near_stream = fields["stream_distance"]
    if species_id == "FL_009":
        mask &= (wet >= .24) & (near_stream <= 3) & (fields["tree"] >= .12)
        quality = wet + fields["nutrient"] - near_stream/12
    elif species_id == "FA_003":
        mask &= (wet >= .22) & (near_stream <= 2) & woodland
        quality = wet + fields["tree"] - near_stream/12
    elif species_id == "FL_039":
        mask &= (fields["ph"] < 6.4) & (wet < .45) & (fields["tree"] < .65)
        quality = 7-fields["ph"] + .25*wet
    elif species_id == "FL_040":
        mask &= woodland & (fields["ph"] < 6.6) & (wet >= .12)
        quality = fields["tree"] + (7-fields["ph"])/5
    elif species_id == "FL_003":
        mask &= mosaic["biome"] == BIOME_NAMES.index("boreal_forest")
        quality = fields["tree"] + ground/4000
    elif species_id == "FA_021":
        mask &= woodland & (fields["tree"] >= .18)
        quality = fields["tree"] + fields["slope"]/150
    mask[:8] = False; mask[-8:] = False; mask[:, :8] = False; mask[:, -8:] = False
    return mask, np.where(mask, quality, -np.inf)


def choose_sites(mask, quality, occupied, count=2):
    sites = []
    for flat in np.argsort(quality.ravel())[::-1]:
        if not np.isfinite(quality.ravel()[flat]):
            break
        y, x = np.unravel_index(flat, quality.shape)
        if all(np.hypot(x-sx, y-sy) >= 21 for sx, sy in occupied+sites):
            sites.append((int(x), int(y)))
            if len(sites) == count:
                break
    return sites


def render(source, entries, spec):
    slug, title, centre, theme, species, description = spec
    mosaic = stitch(source, centre)
    fields = local_fields(source, centre, mosaic)
    rgb, _, _ = raster(mosaic, theme)
    fig = plt.figure(figsize=(13, 8.3), dpi=180, facecolor=FIGURE_BG)
    ax = fig.add_axes([.055, .11, .61, .79], facecolor=FIGURE_BG)
    ax.imshow(rgb, origin="upper", interpolation="nearest", extent=(0,125,125,0))
    ax.set(xlim=(0,125), ylim=(125,0), xticks=np.arange(0,126,25), yticks=np.arange(0,126,25))
    ax.set_aspect("equal")
    ax.tick_params(labelsize=9, colors="#40524b", length=0)
    ax.set_xlabel("kilometres east", color="#40524b")
    ax.set_ylabel("kilometres south", color="#40524b")
    for line in range(25,125,25):
        ax.axhline(line, lw=.4, color="white", alpha=.26)
        ax.axvline(line, lw=.4, color="white", alpha=.26)
    ax.text(117, 8, "N ↑", ha="right", fontsize=12, weight="bold", color="white",
            bbox={"facecolor":"#263d43", "edgecolor":"none", "alpha":.8, "pad":4})
    ax.plot([8,33],[117,117], color="white", lw=4)
    ax.text(8,112,"25 km",color="white",fontsize=9,weight="bold",
            bbox={"facecolor":"#263d43","edgecolor":"none","alpha":.75,"pad":2})
    fig.text(.70,.89,title,fontsize=21,weight="bold",color="#243b38")
    fig.text(.70,.84,"Three regions · one generated world",fontsize=10.5,color="#68786d")
    fig.text(.70,.775,description,fontsize=10.5,color="#34483f",wrap=True)
    locator = fig.add_axes([.71,.52,.25,.18],facecolor=FIGURE_BG)
    draw_locator(locator, source.parent, centre, mosaic["origin_parent"])
    fig.text(.71,.49,"Location in the 25 km overworld",fontsize=9,color="#596a60")
    occupied = []
    placed = []
    for index, species_id in enumerate(species):
        item = entries[species_id]
        mask, quality = candidate_mask(species_id, item, mosaic, fields)
        sites = choose_sites(mask, quality, occupied)
        if not sites:
            raise ValueError(f"No candidate sites for {species_id} in {slug}")
        occupied += sites
        display = SHORT[species_id]
        top = .42-index*.17
        fig.text(.71,top,f"{index+1}. {display}",fontsize=12,weight="bold",color="#263b38")
        fig.text(.71,top-.045,HOOK[species_id],fontsize=9.2,color="#52635a",wrap=True)
        for x,y in sites:
            ax.scatter(x+.5,y+.5,s=125,marker=SYMBOLS[index],c=COLORS[index],
                       edgecolors="#263638",linewidths=1.6,zorder=10)
            ax.text(x+3,y-2,str(index+1),fontsize=10,weight="bold",color="white",
                    bbox={"facecolor":"#263638","edgecolor":"none","alpha":.85,"pad":2},zorder=11)
        placed.append({"species_id":species_id,"name":item["Name_Common"],
                       "candidate_cells":int(mask.sum()),"sites_km_within_map":[[x,y] for x,y in sites],
                       "site_clues":[{"temperature_c":round(float(fields["temperature"][y,x]),1),
                                      "rain_mm_year":round(float(fields["rain"][y,x])),
                                      "elevation_m":round(float(mosaic["ground"][y,x])),
                                      "nutrient_index":round(float(fields["nutrient"][y,x]),2),
                                      "waterlogging_fraction":round(float(mosaic["waterlogging"][y,x]),2),
                                      "stream_distance_km":round(float(fields["stream_distance"][y,x]),1)}
                                     for x,y in sites],
                       "resource_tags":item["Resource_Tags"].split(",")})
    fig.text(.70,.115,"125 × 125 km · 1 km terrain, soil and vegetation",fontsize=10,weight="bold",color="#263b38")
    fig.text(.70,.084,f"Parent centre {centre[0]}, {centre[1]} · Seed {source.tiles.seed}",fontsize=8.5,color="#657168")
    fig.text(.70,.051,"Markers show candidate habitat, not observed presence.",fontsize=8,color="#657168")
    path = OUT / f"{slug}.png"
    fig.savefig(path,facecolor=FIGURE_BG)
    plt.close(fig)
    dry = mosaic["water"] == 0
    return {"file":path.name,"title":title,"centre_parent":list(centre),
            "origin_parent":list(mosaic["origin_parent"]),"extent_km":125,
            "dry_km2":int(dry.sum()),"stream_cells":int(mosaic["stream"].sum()),
            "elevation_range_m":[round(float(np.min(mosaic["ground"][dry]))),round(float(np.max(mosaic["ground"][dry])))],
            "species":placed}


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    parent = parent_from_export(json.loads(PARENT.read_text(encoding="utf-8")))
    source = TileSource(parent,cache_size=100)
    entries = catalogue()
    manifest = [render(source,entries,spec) for spec in REGIONS]
    (OUT/"manifest.json").write_text(json.dumps({"world_seed":source.tiles.seed,
        "generator_version":parent.config["generator_version"],"regions":manifest},indent=2,ensure_ascii=False),encoding="utf-8")
    cards = "".join(f'<article><img src="{r["file"]}" alt="{r["title"]}"><div><h2>{r["title"]}</h2><p>{", ".join(SHORT[s["species_id"]] for s in r["species"])}</p></div></article>' for r in manifest)
    html = f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Life in three regions · stone2state</title><style>body{{margin:0;background:#192b2d;color:#f4f0e6;font:16px/1.5 system-ui,sans-serif}}main{{max-width:1150px;margin:auto;padding:28px}}h1{{font:700 clamp(32px,5vw,58px)/1.08 Georgia,serif;margin:8px 0 10px}}.intro{{max-width:760px;color:#cbd7ce}}article{{background:#f4f0e6;color:#243b38;margin:28px 0;border-radius:12px;overflow:hidden}}img{{display:block;width:100%;height:auto}}article div{{padding:12px 24px}}h2{{margin:0;font:700 26px Georgia,serif}}article p{{margin:4px 0 10px}}footer{{color:#aebeb3;max-width:800px;padding:20px 0 50px}}</style><main><p>STONE2STATE · FIELD ATLAS</p><h1>Life in three regions</h1><p class="intro">Six species from the first biogeographic catalogue, situated in one generated world. Each plate joins 25 independently refined tiles into a 125 × 125 km landscape at 1 km resolution.</p>{cards}<footer>Marked places are illustrative habitat candidates based on climate, terrain, soil, water and vegetation. They are not confirmed occurrences, population counts, harvests, or built history. Mineral nutrient supply stands in for the catalogue's soil fertility; stream proximity stands in for an alluvial habitat. The catalogue's drainage scale, precipitation seasonality, guild dependencies, and biogeographic ranges are not fully modelled. Seed {source.tiles.seed}; generator {parent.config["generator_version"]}.</footer></main></html>'''
    (OUT/"index.html").write_text(html,encoding="utf-8")
    readme = "LIFE IN THREE REGIONS — STONE2STATE\n\nOpen index.html in a browser, or view the three PNG plates.\nAll files work offline. Each map covers 125 x 125 km at 1 km resolution.\nMarkers are illustrative candidate habitats, not confirmed species presence.\nMineral nutrient supply proxies soil fertility; stream proximity proxies alluvial habitat.\nThe catalogue's drainage scale, precipitation seasonality, guild dependencies,\nand biogeographic ranges are not fully implemented.\n\n" + "\n".join(f"{r['file']}: {r['title']} — {', '.join(SHORT[s['species_id']] for s in r['species'])}" for r in manifest) + f"\n\nWorld seed: {source.tiles.seed}; generator: {parent.config['generator_version']}.\n"
    (OUT/"README.txt").write_text(readme,encoding="utf-8")
    archive = OUT.parent/"species_atlas_for_friend.zip"
    with ZipFile(archive,"w",ZIP_DEFLATED) as bundle:
        for name in ("index.html","README.txt","manifest.json",*(r["file"] for r in manifest)):
            bundle.write(OUT/name,name)
    print(json.dumps({"archive":str(archive),"regions":manifest},indent=2,ensure_ascii=False))


if __name__ == "__main__":
    main()
