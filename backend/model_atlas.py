"""Machine-readable provenance and explanation catalog for the world model.

The atlas is deliberately independent of generated world state.  It describes
the model once; the browser combines it with the existing per-cell columns.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from functools import lru_cache
import importlib
import inspect
from typing import Literal

import numpy as np

from .resource_potential import (
    DEFAULT_RESOURCE_DEFINITIONS, NO_REGIONAL_VARIATION, SIGNALS_BY_ID, ResourcePotentialConfig,
    formula_text, resource_formulas, signal_reads,
)
from .stage_contracts import LAYER_CLASSES, all_stage_contracts, is_valid_field_ref, layer_owner
from .agriculture import trapezoid_suitability
from .population_geography import _FRESHWATER_SOURCE_MIN_DISCHARGE_M3_S
from .surface_and_soil import (
    ALLUVIUM_MAX_SLOPE_M_PER_KM, ALLUVIUM_MIN_DEPOSITION_INDEX, ALLUVIUM_MIN_FLOW_CONCENTRATION,
    COLLUVIUM_MIN_SLOPE_M_PER_KM, EXPOSED_BEDROCK_MIN_SLOPE_M_PER_KM,
)
from .world import WorldConfig


NodeKind = Literal["input", "process", "field", "classification", "entity"]
RelationKind = Literal[
    "input", "increases", "decreases", "modulates", "limits", "gates",
    "classifies", "overrides", "transports", "aggregates",
]


@dataclass(frozen=True)
class SourceRef:
    module: str
    symbol: str
    path: str


@dataclass(frozen=True)
class ModelNode:
    id: str
    subsystem: str
    label: str
    kind: NodeKind
    unit: str | None
    output_field: str | None
    real_world_analogue: str
    approximation: str
    limitations: tuple[str, ...]
    source: SourceRef


@dataclass(frozen=True)
class ModelRelation:
    id: str
    source: str
    target: str
    role: RelationKind
    description: str


@dataclass(frozen=True)
class CausalGate:
    id: str
    gate_type: Literal["AND", "OR", "NOT"]
    inputs: tuple[str, ...]
    target_id: str
    condition_semantics: str
    implementation_status: Literal["implemented", "partial", "planned", "omitted"]
    implementation_reference: SourceRef | None
    evidence_tests: tuple[str, ...] = ()


@dataclass(frozen=True)
class RelationModifier:
    id: str
    variable_id: str
    relation_id: str
    effect: str
    function: dict | None
    implementation_reference: SourceRef
    evidence_tests: tuple[str, ...] = ()


@dataclass(frozen=True)
class Subsystem:
    id: str
    label: str
    summary: str
    source: SourceRef


def _source(module: str, symbol: str, path: str) -> SourceRef:
    return SourceRef(module, symbol, path)


PLATES = _source("backend.plates", "generate_tectonics", "backend/plates.py")
ELEVATION = _source("backend.elevation", "generate_elevation", "backend/elevation.py")
CLIMATE = _source("backend.climate", "generate_climate", "backend/climate.py")
HYDROLOGY = _source("backend.hydrology", "generate_hydrology", "backend/hydrology.py")
SEASONAL_FLOW = _source("backend.hydrology", "_seasonal_flow", "backend/hydrology.py")
SECONDARY_RIVERS = _source("backend.hydrology", "_secondary_reaches", "backend/hydrology.py")
FLOODPLAINS = _source("backend.hydrology", "_floodplains", "backend/hydrology.py")
ESTUARIES = _source("backend.hydrology", "_estuaries", "backend/hydrology.py")
GEOLOGY = _source("backend.landscape_foundation", "generate_bedrock", "backend/landscape_foundation.py")
SURFACE_GEOLOGY = _source("backend.surface_and_soil", "_sediment_and_parent_material", "backend/surface_and_soil.py")
SOIL = _source("backend.surface_and_soil", "_soil_layer", "backend/surface_and_soil.py")
VEGETATION = _source("backend.vegetation", "generate_vegetation", "backend/vegetation.py")
ECOLOGY = _source("backend.ecological_features", "build_ecological_features", "backend/ecological_features.py")
AGRICULTURE = _source("backend.agriculture", "generate_food_production_potential", "backend/agriculture.py")
POPULATION_GEOGRAPHY = _source("backend.population_geography", "generate_population_geography", "backend/population_geography.py")
NETWORK_DEVELOPMENT = _source("backend.network_development", "generate_network_development", "backend/network_development.py")
SETTLEMENT_SNAPSHOT = _source("backend.settlement_snapshot", "generate_settlement_snapshot", "backend/settlement_snapshot.py")
VOLCANISM = _source("backend.volcanism", "build_volcanism", "backend/volcanism.py")
FRESHWATER_ACCESS = _source("backend.population_geography", "_freshwater_access", "backend/population_geography.py")
POPULATION_SUPPORT = _source("backend.population_geography", "_support_fields", "backend/population_geography.py")
RESOURCE_POTENTIAL = _source("backend.resource_potential", "generate_resource_potentials", "backend/resource_potential.py")
SAILING = _source("backend.sailing", "generate_sailing", "backend/sailing.py")
SAILING_ROUTE = _source("backend.sailing", "SailingLayer", "backend/sailing.py")


SUBSYSTEMS = (
    Subsystem("landscape_foundation", "Landscape foundation", "Creates tectonics, elevation, bedrock provinces, rock properties, and terrain slope before climate and hydrology.", _source("backend.landscape_foundation", "generate_landscape_foundation", "backend/landscape_foundation.py")),
    Subsystem("climate", "Climate", "Estimates temperature, prevailing winds, moisture carried through the atmosphere, and precipitation.", CLIMATE),
    Subsystem("hydrology", "Hydrology", "Routes water across terrain into lakes, watersheds, and rivers.", HYDROLOGY),
    Subsystem("volcanism", "Volcanism and hydrothermal systems", "Selects candidate volcanic systems and hydrothermal circulation districts from tectonic heat, recharge and rock fractures.", VOLCANISM),
    Subsystem("surface_and_soil", "Surface & soil", "After hydrology, routes eroded sediment, classifies surface material, and derives abiotic mineral soil from bedrock, climate, and water movement.", _source("backend.surface_and_soil", "generate_surface_and_soil", "backend/surface_and_soil.py")),
    Subsystem("vegetation", "Vegetation", "Estimates potential productivity, plant cover, biomass, and broad biomes.", VEGETATION),
    Subsystem("ecological_features", "Ecological features", "Places provisional giant regions, predator territories, strandings, and land-connected geothermal species ranges.", ECOLOGY),
    Subsystem("agriculture", "Food potential", "Calculates species-independent environmental yield potential without land allocation.", AGRICULTURE),
    Subsystem("resource_potential", "Resource potential", "Maps provisional natural opportunities without discovery, extraction, infrastructure, or production.", RESOURCE_POTENTIAL),
    Subsystem("sailing", "Sailing opportunity", "Calculates sea connectivity and relative directional travel difficulty from ocean cells and prevailing winds.", SAILING),
    Subsystem("population_geography", "Population geography", "Derives population support, freshwater access, movement opportunities, candidate centres, and conserved catchments without creating settlements.", POPULATION_GEOGRAPHY),
    Subsystem("network_development", "Network development", "Estimates continuous centre strength and link activity through bounded local clustering and exchange rounds.", NETWORK_DEVELOPMENT),
    Subsystem("settlement_snapshot", "Settlement snapshot", "Occupies canonical candidate sites and conserves reference-person population across settlements and dispersed habitation.", SETTLEMENT_SNAPSHOT),
)


def _node(
    id: str, subsystem: str, label: str, kind: NodeKind, unit: str | None,
    output_field: str | None, real: str, approximation: str,
    limitations: tuple[str, ...], source: SourceRef,
) -> ModelNode:
    return ModelNode(id, subsystem, label, kind, unit, output_field, real, approximation, limitations, source)


NODES = (
    _node("tectonics.plates", "landscape_foundation", "Plate regions", "entity", None, "plate_id",
          "Lithospheric plates divide the surface into moving crustal regions.",
          "Seeded Voronoi regions stand in for irregular plates.",
          ("No mantle convection", "No evolving plate geometry"), PLATES),
    _node("tectonics.crust", "landscape_foundation", "Crust type", "classification", None, "crust",
          "Continental and oceanic crust differ in density, thickness, and composition.",
          "Whole plates are assigned continental or oceanic crust to approach a target land fraction.",
          ("No mixed crust within a plate",), PLATES),
    _node("tectonics.motion", "landscape_foundation", "Plate motion", "input", "relative vector", None,
          "Relative plate motion controls convergence, divergence, and lateral slip.",
          "Each seeded plate receives one constant random motion vector.",
          ("No rotation poles", "Motion never evolves"), PLATES),
    _node("tectonics.boundaries", "landscape_foundation", "Boundary type", "classification", None, "nearest_boundary_id",
          "Relative motion across plate edges produces convergent, divergent, transform, or weak boundaries.",
          "Normal and tangential components are compared with fixed thresholds.",
          ("No subduction polarity dynamics",), PLATES),

    _node("elevation.base", "landscape_foundation", "Height set by crust type", "field", "m", "base_elevation_m",
          "Continental crust usually supports a higher surface than denser oceanic crust.",
          "The model smooths the local continental/oceanic classification across neighboring cells, then places the result between configured continental and oceanic starting heights. Scientific context: this is a crustal-buoyancy proxy, not an isostatic calculation.",
          ("The value is derived from crust class rather than crustal thickness or density", "No isostatic mass balance"), ELEVATION),
    _node("elevation.tectonic", "landscape_foundation", "Change near plate boundaries", "field", "m", "tectonic_effect_m",
          "Plate collisions can raise mountains or form trenches; spreading can make ocean ridges or continental rifts; lateral motion can create modest uplift.",
          "The nearest modeled boundary selects a fixed uplift or depression from its type and crust pairing. Most effects fade exponentially with coarse raster distance; ocean-ocean convergence instead places discrete procedural island-arc peaks behind a trench.",
          ("This is a heuristic height contribution, not a time-evolving tectonic or crustal-flexure simulation", "One nearest boundary supplies the effect even where several boundaries may matter"), ELEVATION),
    _node("elevation.regional", "landscape_foundation", "Broad regional variation", "field", "m", "regional_variation_m",
          "Landscapes also rise and fall across broad regions away from major plate boundaries.",
          "Seeded, smooth periodic waves add or subtract height, with a smaller amplitude over oceanic crust. This procedural field stands in for unresolved regional structure and landscape history; it does not simulate erosion or any one physical process.",
          ("Procedural variation must not be read as a reconstructed landform or measured regional trend",), ELEVATION),
    _node("elevation.detail", "landscape_foundation", "Local terrain detail", "field", "m", "terrain_detail_m",
          "Hills, valleys, and smaller regional landforms vary within broad continental and tectonic trends.",
          "Seeded value-noise fields at several configured spatial scales are smoothly interpolated and combined. The field wraps east–west, remains bounded north–south, and has a smaller amplitude over oceanic crust. It adds resolvable terrain variation but does not simulate erosion.",
          ("Procedural detail is not measured topography", "The coarse grid cannot resolve individual peaks, valleys, or river channels", "No drainage incision or landscape evolution"), ELEVATION),
    _node("elevation.final", "landscape_foundation", "Surface height relative to sea level", "field", "m", "elevation_m",
          "Positive values place the modeled surface above model sea level; negative values place it below model sea level.",
          "The model adds the crust-related starting height, nearby plate-boundary change, broad regional variation, and multiscale terrain detail, then limits the result to −7,000 through 6,500 metres. The uncapped sum and any clipping adjustment are exported separately. Scientific term: elevation (or bathymetric depth below sea level).",
          ("This is a modeled value for a coarse cell, not a measured height or a resolved peak, valley, or seabed", "Glacial erosion, dynamic erosion, sediment loading, and time-evolving landforms are not simulated", "The map's sea-level control changes the displayed land/ocean threshold only; it does not recalculate this field"), ELEVATION),

    _node("climate.latitude", "climate", "Latitude baseline", "field", "°C", "temperature_latitude_c",
          "Solar energy varies strongly with latitude.",
          "Polar temperature + (equatorial − polar temperature) × clipped cos(latitude)^0.72 gives the latitude baseline.",
          ("No orbital cycles", "No clouds or albedo feedback"), CLIMATE),
    _node("climate.continentality", "climate", "Inland-distance index (continentality)", "field", "index", "continentality",
          "Ocean proximity warms cold latitude baselines and cools warm ones toward an ocean reference. Higher continentality means less ocean adjustment on land.",
          "Continentality = nearest-ocean distance / configured distance scale, capped at 1: zero means ocean proximity; 1 means the distance scale or farther. This is an index, not a physical percentage or probability. Land weight = ocean_moderation_strength × (1 − continentality); ocean cells use at least 0.36. Ocean adjustment = (ocean_temperature_c − latitude baseline) × weight.",
          ("Distance-based moderation",), CLIMATE),
    _node("climate.elevation", "climate", "Elevation cooling", "field", "°C", "temperature_elevation_effect_c",
          "Air commonly cools as it rises and expands.",
          "A constant lapse rate is applied above sea level.",
          ("No inversions", "One lapse rate everywhere"), CLIMATE),
    _node("climate.temperature", "climate", "Annual temperature", "field", "°C", "annual_temperature_c",
          "Local temperature reflects solar latitude, altitude, and maritime influence.",
          "Annual mean = latitude baseline + elevation cooling + ocean adjustment. Ocean moderation closes a distance-weighted fraction of the gap to the ocean reference temperature. When enabled, ocean heat transport adds sea-surface and coastal temperature changes.",
          ("Coarse model estimate, not observed weather or daily extremes", "No local temperature inversions"), CLIMATE),
    _node("climate.winds", "climate", "Prevailing winds", "field", "unit vector", "wind_x",
          "Planetary circulation creates broad easterly and westerly wind belts.",
          "Smooth latitude bands plus seeded variation produce a normalized wind field.",
          ("No pressure systems or seasonal reversal",), CLIMATE),
    _node("climate.wind_north", "climate", "Northward wind component", "field", "unit vector component", "wind_y",
          "The north-south component contributes to prevailing wind direction.",
          "The climate model produces a normalized vector with east-west and north-south components.",
          ("No wind speed or seasonal direction",), CLIMATE),
    _node("climate.moisture", "climate", "Moisture carried by winds", "process", "index", "atmospheric_moisture",
          "Prevailing winds carry ocean-sourced moisture across the world, while precipitation removes some along the way.",
          "Repeated upstream sampling moves a normalized moisture index along the wind field; the index is not humidity, a probability, or a conserved amount of water.",
          ("Not a mass-conserving atmospheric solver", "No pressure systems or individual storms"), CLIMATE),
    _node("climate.background_rain", "climate", "Ocean-sourced background precipitation", "field", "mm/year", "background_precipitation_mm",
          "Prevailing winds carry moisture from the ocean. Broad rain bands release some of it even where terrain does not force air upward.",
          "Latitude-based tropical and mid-latitude rain bands and a baseline moisture loss convert the ocean-sourced moisture index to millimetres per year. A proximity-based land-recycling allowance is added; it does not trace or conserve water evaporated from land.",
          ("No individual storms", "Land recycling weakens with modelled distance from the ocean"), CLIMATE),
    _node("climate.orographic_rain", "climate", "Rain caused by rising terrain", "field", "mm/year", "orographic_precipitation_mm",
          "Moist air is pushed uphill. As it rises, it cools and releases additional precipitation on windward terrain.",
          "Scientific term: orographic precipitation. Smoothed terrain rise along the incoming wind path removes a bounded share of the transported moisture; ocean cells receive none from submarine relief.",
          ("No individual storms or explicit leeward turbulence", "Smoothed coarse terrain cannot resolve local rain shadows"), CLIMATE),
    _node("climate.precipitation", "climate", "Annual precipitation", "field", "mm/year", "annual_precipitation_mm",
          "This is the modelled depth of water that reaches a location from the atmosphere during a typical year.",
          "Ocean-sourced background precipitation is added to precipitation caused by rising terrain, then the total is limited to 0–6,000 mm/year.",
          ("A coarse model estimate, not an observation", "Does not distinguish rain from snow", "Seasonal totals are distributed from the annual value rather than simulated"), CLIMATE),

    _node("hydrology.routing", "hydrology", "Where water drains next", "process", None, "downstream_x",
          "Surface water follows connected downhill paths toward outlets.",
          "Priority-flood first raises enclosed depressions to their outlet height. On the resulting surface, each non-flat land cell drains to the neighboring cell with the steepest drop per kilometre. Equal-height filled areas follow an outlet-directed flood rank, and stable coordinate hashing resolves exact direction ties without consuming random state.",
          ("Eight-neighbor routing restricts paths to cardinal and diagonal directions", "Connected routes are a coarse estimate, not surveyed channel courses", "Depression filling does not simulate changing water levels", "Without ocean, north/south edges serve as outlets"), HYDROLOGY),
    _node("hydrology.lakes", "hydrology", "Lakes", "entity", "m", "lake_depth_m",
          "Closed depressions retain water until an outlet level is reached.",
          "Connected filled depressions become single-outlet lakes when their deepest cell reaches the configured minimum depth; shallower cells in the same patch also belong to the lake. Depth is filled elevation minus original terrain height.",
          ("A terrain-based lake estimate, not proof of a lasting water body", "No evaporation balance or changing lake level"), HYDROLOGY),
    _node("hydrology.surface_class", "hydrology", "Ocean, lake, or land", "classification", None, "surface_class_code",
          "Each place is open sea, standing inland water, or dry land.",
          "Cells below model sea level are ocean; modelled lake cells are lake; everything else is land. Hydrology stores this one partition and every later stage reads it instead of re-deriving land from elevation.",
          ("Coarse cells are wholly one class; no shoreline fraction", "Lake extent follows the terrain-based lake estimate"), HYDROLOGY),
    _node("hydrology.major_channel", "hydrology", "Major-channel class", "classification", None, "major_channel",
          "Large rivers form a distinct physical habitat class from smaller channels.",
          "A land cell is a major channel when it meets the configured physical discharge, drainage-area, and Strahler stream-order minima. This boundary is independent of the display river map.",
          ("A threshold class, not a surveyed channel", "No braiding or channel migration"), HYDROLOGY),
    _node("hydrology.major_channel_width", "hydrology", "Major-river channel width", "field", "m", "major_channel_width_m",
          "Wider rivers carry more water; width grows with discharge more slowly than discharge itself.",
          "One bounded hydraulic-geometry power law of mean discharge, shared with secondary channels but configured per channel class. A reach between two major cells uses their mean discharge; the width is stored on the upstream cell.",
          ("No surveyed banks, braiding, or seasonal width change", "One generalized channel per reach"), HYDROLOGY),
    _node("hydrology.runoff", "hydrology", "Water entering runoff here", "field", "mm/year", "local_runoff_mm",
          "Some precipitation becomes surface and near-surface flow.",
          "Annual precipitation is multiplied by one global runoff coefficient.",
          ("Soil, vegetation, snow, and evaporation are omitted",), HYDROLOGY),
    _node("hydrology.accumulation", "hydrology", "Contributing land area", "field", "cells", "flow_accumulation_cells",
          "Downstream locations receive water from their entire contributing area.",
          "Flow accumulation counts contributing land cells, including the selected cell. Multiply by cell area to obtain km². Ocean cells receive zero because accumulation stops at the land outlet.",
          ("Equal area is assumed for every cell",), HYDROLOGY),
    _node("hydrology.discharge", "hydrology", "Estimated annual mean water flow", "field", "m³/s", "discharge_m3_s",
          "River flow integrates runoff delivered from the upstream basin.",
          "Discharge sums annualized land runoff volumes downstream using a 365.2425-day year. 1 m³/s means 1,000 litres each second. Ocean discharge is zero; inspect the adjacent land outlet for incoming flow.",
          ("An annual mean, not today's flow or a flood peak", "Seasonal means are exported separately", "No groundwater delay or snow storage"), HYDROLOGY),
    _node("hydrology.seasonal_discharge", "hydrology", "Wettest-season flow relative to annual mean", "field", "ratio", "high_flow_ratio",
          "Seasonal river flow responds to how annual precipitation is distributed through the year.",
          "Four seasonal runoff volumes are accumulated over the annual routing graph and divided by each season's duration; the displayed cell value is the wettest seasonal mean divided by annual mean discharge.",
          ("Quarterly climatology, not a flood hydrograph", "No snow storage, groundwater delay, or event peaks"), SEASONAL_FLOW),
    _node("hydrology.perenniality", "hydrology", "Estimated low-season flow reliability", "field", "index", "perenniality_index",
          "Stronger flow in the driest season relative to annual mean makes dependable water more plausible. This 0–1 score is not a probability or a fraction of days with water; 1 means the configured reference is reached or exceeded.",
          "The lowest seasonal-to-annual discharge ratio is divided by a configured reference ratio and clamped to zero through one.",
          ("Climatic reliability is not proof that a surveyed channel flows all year", "No groundwater baseflow"), HYDROLOGY),
    _node("hydrology.watersheds", "hydrology", "Watersheds", "classification", None, "watershed_id",
          "A watershed contains locations draining toward a common outlet.",
          "Cells inherit the terminal outlet reached through the routing graph.",
          ("Boundaries follow raster cells",), HYDROLOGY),
    _node("hydrology.rivers", "hydrology", "Major rivers", "entity", None, "river_segment_id",
          "Large contributing land areas supply water that can join into large rivers. Missing map lines do not imply no drainage or no smaller channels.",
          "Configured discharge, drainage-area, and Strahler stream-order minima select a simplified river graph, excluding lake and ocean cells. Stream order is a branching rank, not width or depth. These display extraction thresholds are separate from physical major/secondary habitat classification.",
          ("Mapped major does not prove year-round water", "No surveyed banks, channel width, braiding, or sediment feedback"), HYDROLOGY),
    _node("hydrology.secondary_rivers", "hydrology", "Smaller river channel area (secondary rivers)", "entity", "km²", "secondary_channel_area_km2",
          "Estimated water-surface area of smaller regional river channels. Higher values mean more channel water area, not more rivers or creeks. Zero does not prove that no streams exist.",
          "Model alias: secondary rivers. Each valid directed connection from a non-lake land cell must meet configured drainage-area, mean-flow, and dry-season reliability minima. A connection is excluded as physically major when its upstream cell meets all major-channel minima and its downstream cell is major, lake, or ocean; these rules are separate from drawn major-river thresholds. Length is the distance between cell centres with east–west wrapping. Width = reference width × (mean discharge / reference discharge)^configured exponent, bounded by configured width limits. Area = length in km × width in m / 1,000, assigned to the upstream cell. For example, 25 km × 12 m gives 0.300 km² (30 hectares) of estimated water surface.",
          ("Area is estimated from one generalized channel per qualifying connection; it neither counts creeks nor locates surveyed banks", "Tiny headwater streams and multiple channels within a coarse cell are unresolved", "Seasonal flow reliability does not prove continuous water: groundwater support and short dry periods are not simulated", "Area is assigned to the upstream cell, not a water polygon contained within it; ocean and lake cells are excluded", "The map colour saturates at 2 km² without capping exported channel area"), SECONDARY_RIVERS),
    _node("hydrology.floodplain_extent", "hydrology", "Floodplain extent", "field", "fraction", "geomorphic_floodplain_fraction",
          "Large rivers on low-gradient terrain commonly occupy broad depositional floodplains.",
          "A fixed physical drainage-area response and exponential flatness response produce a bounded fraction in eligible river-carrying land cells.",
          ("No exact left or right bank", "No surveyed flood boundary", "Fraction remains terrestrial outside inundation"), FLOODPLAINS),
    _node("hydrology.seasonal_inundation", "hydrology", "Seasonal inundation", "field", "fraction", "seasonally_inundated_fraction",
          "High seasonal flows temporarily connect part of a geomorphic floodplain to aquatic habitat.",
          "Each seasonal discharge-to-annual ratio passes through a configured overbank response; the displayed fraction is floodplain extent times the strongest seasonal response.",
          ("Quarterly means smooth real flood peaks", "No flood depth, velocity, recurrence interval, or damage"), FLOODPLAINS),
    _node("hydrology.floodplain_area_time", "hydrology", "Floodplain aquatic area-time", "field", "km²-year", "floodplain_aquatic_area_equivalent_km2",
          "Temporary inundation contributes habitat in proportion to both flooded area and duration.",
          "Cell area is multiplied by geomorphic floodplain fraction and mean seasonal overbank response to produce a full-year-equivalent aquatic area.",
          ("Annual equivalent does not resolve crop calendars or seasonal labor conflict",), FLOODPLAINS),
    _node("hydrology.estuaries", "hydrology", "Estuaries", "entity", "km²", "estuary_area_km2",
          "Freshwater mixing with coastal water creates distinct transition habitat at river mouths.",
          "Qualifying routed land-to-ocean edges receive a bounded discharge-area estimate modified by coastal lowland relief and capped within the receiving nearshore cell.",
          ("No tides, bathymetry, salt wedge, or exact estuary polygon", "Area is a productivity-supporting proxy"), ESTUARIES),

    _node("geology.zones", "landscape_foundation", "Tectonic zones", "entity", None, "tectonic_zone_index",
          "Related plate-boundary segments form coherent tectonic settings.",
          "Adjacent boundary segments are grouped and assigned a setting from boundary and crust types.",
          ("Zones do not migrate through time",), GEOLOGY),
    _node("geology.provinces", "landscape_foundation", "Bedrock provinces", "entity", None, "bedrock_province_index",
          "Bedrock regions share formation history and broad geological character.",
          "Each plate is partitioned into seeded provinces with compact formation episodes.",
          ("History is categorical rather than process-simulated",), GEOLOGY),
    _node("geology.lithology", "landscape_foundation", "Lithology", "classification", None, "lithology_code",
          "Rock type reflects crustal origin, tectonic setting, and geological history.",
          "Province origin and active-zone setting select a lithology category.",
          ("No stratigraphic layers or metamorphic grade",), GEOLOGY),
    _node("geology.fractures", "landscape_foundation", "Rock fracture permeability", "field", "fraction", "fracture_permeability",
          "Lithology and tectonic fractures affect how readily rock transmits water.",
          "Tabulated lithology permeability plus a boundary-distance-weighted tectonic fracture contribution supplies a bounded rock-property index before hydrology runs.",
          ("No explicit fracture network or groundwater flow",), GEOLOGY),
    _node("geology.slope", "landscape_foundation", "Terrain slope", "field", "m/km", "slope_m_per_km",
          "Local relief affects erosion, drainage, and the practicality of managed production.",
          "Centered finite differences of final elevation use cylindrical east-west neighbors and bounded north-south neighbors. Stored on the elevation layer.",
          ("Coarse-cell average", "No microtopography or terraces"), ELEVATION),
    _node("geology.erosion", "surface_and_soil", "Erosion potential", "field", "fraction", "erosion_potential",
          "Steep, weak, weatherable rock is generally easier to erode.",
          "Local hydrologic runoff, slope, hardness, and weatherability form a bounded relative erosion proxy. Ocean and lake cells supply no erosion; this does not lower the generated elevation.",
          ("No vegetation protection or event-scale erosion",), SURFACE_GEOLOGY),
    _node("geology.sediment", "surface_and_soil", "Sediment transport", "process", "index", "sediment_flux_index",
          "Drainage networks move eroded material from slopes toward depositional basins.",
          "Erosion times configured sediment mobility supplies relative load. In upstream-to-downstream order, each cell deposits part of incoming plus local load and forwards the remainder to a downstream land cell. Incoming load is log-scaled and normalized by the world maximum; coastal export is not deposited in ocean cells.",
          ("No grain-size sorting during transport",), SURFACE_GEOLOGY),
    _node("geology.deposition", "surface_and_soil", "Deposition", "field", "index", "deposition_index",
          "Sediment accumulates where transport capacity falls, especially on flatter terrain.",
          "Deposited fraction = 0.03 + 0.30 × exp(−slope / 12) × world-normalized log flow accumulation, with a minimum of 0.72 in lakes and a cap of 0.85. Deposited load is log-scaled and normalized by the world maximum.",
          ("No explicit sediment mass units",), SURFACE_GEOLOGY),
    _node("geology.parent", "surface_and_soil", "Surface material", "classification", None, "parent_material_code",
          "Loose sediment, weathered rock, or exposed bedrock at the ground surface is the material in which soil can develop or on which it rests.",
          "Scientific term: soil parent material. The model assigns one surface class from land or ocean, terrain steepness, volcanic bedrock, routed sediment deposition, potential floodplain presence, and modelled lakes, in that override order.",
          ("One coarse class does not represent a layered sediment column", "The floodplain class records any potential floodplain presence; only the mapped floodplain fraction is blended into the cell's soil", "Transported material is not traced back to its source rock and grain-size sorting is not simulated"), SURFACE_GEOLOGY),
    _node("geology.floodplain_influence", "surface_and_soil", "Floodplain soil influence", "field", "fraction", "floodplain_soil_influence_fraction",
          "Flood-deposited material affects only the portion of a coarse cell occupied by geomorphic floodplain.",
          "Hydrologic floodplain fraction blends the cell's native texture, coarse fragments, and depth toward an alluvial soil end member.",
          ("One blended bulk soil profile", "No layered sediment or bank-specific mapping"), SOIL),

    _node("soil.texture", "surface_and_soil", "Mineral texture", "field", "fraction", "sand_fraction",
          "Parent material strongly influences the balance of sand, silt, and clay.",
          "Lithology lookup values are modified for transported and volcanic materials.",
          ("No particle-size evolution after formation",), SOIL),
    _node("soil.clay_fraction", "surface_and_soil", "Clay fraction", "field", "fraction", "clay_fraction",
          "Clay-rich soil changes wet-ground habitat and provides material for pottery.",
          "The soil model estimates clay as one share of the sand, silt, and clay mixture.",
          ("Bulk tile average",), SOIL),
    _node("soil.coarse_fragments", "surface_and_soil", "Coarse fragments", "field", "fraction", "coarse_fragment_fraction",
          "Rock fragments reduce the volume of fine soil available to store water.",
          "Slope, seasonal freeze-thaw, and exposed bedrock raise the fragment proxy. Alluvial and lake material reduce it; floodplain extent reduces only its proportional share. Ocean values are the no-soil sentinel zero.",
          ("No measured gravel-size distribution",), SOIL),
    _node("soil.erosion_risk", "surface_and_soil", "Soil erosion risk", "field", "fraction", "soil_erosion_risk",
          "Erodible terrain, steep slopes, and thin soils are more vulnerable to soil loss.",
          "The bounded score combines 0.55 × erosion potential, 0.30 × slope / (slope + 20), and 0.15 × (1 − depth / configured maximum depth). Ocean and lake cells have zero risk.",
          ("Relative vulnerability, not annual soil loss", "No vegetation protection"), SOIL),
    _node("soil.weathering", "surface_and_soil", "Weathering intensity", "process", "index", None,
          "Warm, consistently moist conditions generally accelerate chemical weathering.",
          "Normalized temperature, moisture, and rainfall reliability are multiplied.",
          ("No explicit soil age", "No biological weathering"), SOIL),
    _node("soil.depth", "surface_and_soil", "Soil depth", "field", "m", "soil_depth_m",
          "Weathering creates soil while erosion removes it and deposition adds material.",
          "Weathering and surface stability set residual depth; deposition adds transported depth.",
          ("Represents one bulk mineral layer",), SOIL),
    _node("soil.chemistry", "surface_and_soil", "pH and base status", "field", "pH", "soil_ph",
          "Mineralogy supplies base cations while prolonged wet weathering can leach them away.",
          "Carbonate, base-cation supply, temperature, and rainfall form bounded chemistry proxies.",
          ("No explicit ion exchange or groundwater chemistry",), SOIL),
    _node("soil.nutrients", "surface_and_soil", "Mineral nutrients", "field", "fraction", "mineral_nutrient_supply",
          "Fresh minerals and fine particles can supply nutrients; leaching removes mobile bases.",
          "Rock-property indices, clay yield, volcanic material, and leaching are combined.",
          ("No nitrogen cycle or biological uptake",), SOIL),
    _node("soil.permeability", "surface_and_soil", "Permeability", "field", "mm/hour", "soil_permeability_mm_h",
          "Coarse pores and fractures transmit water faster than clay-rich matrices.",
          "Sand and fracture indices increase permeability while clay decreases it.",
          ("No soil structure or macropores",), SOIL),
    _node("soil.water_capacity", "surface_and_soil", "Available water capacity", "field", "mm", "available_water_capacity_mm",
          "Fine particles retain plant-available water, scaled by the depth of soil.",
          "Texture-based capacity per metre is multiplied by depth and reduced by rock fragments.",
          ("No rooting-depth or wilting-point model",), SOIL),
    _node("soil.waterlogging", "surface_and_soil", "Waterlogging", "field", "fraction", "waterlogging_fraction",
          "Wet climate, convergent flow, flat land, and low permeability favor saturated soil.",
          "Rainfall surplus, flow accumulation, slope, and permeability form a bounded proxy.",
          ("No fluctuating water table",), SOIL),
    _node("soil.drainage", "surface_and_soil", "Drainage class", "classification", None, "soil_drainage_code",
          "Soil drainage expresses how readily excess water leaves a site.",
          "A weighted score from permeability, slope, and waterlogging is thresholded into classes.",
          ("Classes are model-native, not a formal survey taxonomy",), SOIL),
    _node("soil.salinity", "surface_and_soil", "Salinity risk", "field", "fraction", "soil_salinity",
          "Salts tend to accumulate in arid, poorly drained receiving areas.",
          "Aridity, seasonality, drainage, and topographic wetness form a bounded risk index.",
          ("No salt mass balance or irrigation",), SOIL),
    _node("soil.carbon", "surface_and_soil", "Carbon capacity", "field", "kg/m²", "carbon_storage_capacity_kg_m2",
          "Deep, fine, cool, or waterlogged soils can physically protect more organic carbon.",
          "Depth is multiplied by a preservation proxy based on texture, wetness, and temperature.",
          ("This is capacity, not stored carbon", "No vegetation or organic inputs"), SOIL),
    _node("soil.class", "surface_and_soil", "Soil class", "classification", None, "soil_class_code",
          "Named soils summarize combinations of material, development, chemistry, and wetness.",
          "Ordered threshold rules assign a model-native soil class; later rules can override earlier ones.",
          ("Not equivalent to WRB or USDA Soil Taxonomy",), SOIL),

    _node("vegetation.growing_season", "vegetation", "Growing season", "field", "fraction", "growing_season_fraction",
          "Plant growth is limited to periods warm enough for physiological activity.",
          "Twelve representative monthly temperatures are compared with a configurable threshold.",
          ("No daily frost events", "No photoperiod limitation"), VEGETATION),
    _node("vegetation.moisture", "vegetation", "Plant moisture", "field", "fraction", "vegetation_moisture_availability",
          "Plants draw on rainfall, stored soil water, and river or floodplain water where channels are present.",
          "A bounded water-balance proxy combines precipitation, evaporative demand, seasonality, soil storage, and modeled channel and floodplain area; raw flow accumulation is deliberately not used.",
          ("No explicit evapotranspiration", "No rooting-depth dynamics"), VEGETATION),
    _node("vegetation.nutrients", "vegetation", "Plant nutrients", "field", "fraction", "vegetation_nutrient_availability",
          "Mineral nutrients, suitable acidity, and rooting depth constrain plant growth.",
          "Mineral supply, soil pH, depth, and salinity form a bounded availability index.",
          ("No nitrogen cycle", "No biological nutrient recycling"), VEGETATION),
    _node("vegetation.productivity", "vegetation", "Potential productivity", "field", "kg/m²/year", "potential_productivity_kg_m2_year",
          "Net primary production responds jointly to warmth, water, nutrients, and stress.",
          "Multiplicative limitation converts the climate and soil indices into potential annual dry-matter production.",
          ("Potential natural production only", "No disturbance history or competition"), VEGETATION),
    _node("vegetation.cover", "vegetation", "Growth-form cover", "field", "fraction", "tree_cover_fraction",
          "Trees, shrubs, and grasses occupy different climate and resource niches.",
          "Temperature, moisture, productivity, wetness, and fertility allocate fractional coarse-cell cover.",
          ("No species", "No canopy layers or succession"), VEGETATION),
    _node("vegetation.biomass", "vegetation", "Potential biomass", "field", "kg/m²", "potential_biomass_kg_m2",
          "Woody vegetation retains more standing biomass per unit productivity than herbs.",
          "Productivity is scaled by growth-form-specific residence-time proxies.",
          ("No age structure", "No explicit carbon pools"), VEGETATION),
    _node("vegetation.fire", "vegetation", "Flammability", "field", "fraction", "vegetation_flammability",
          "Fire potential rises where warm, dry conditions coincide with enough vegetation fuel.",
          "Cover, warmth, dryness, and waterlogging produce a susceptibility index.",
          ("No ignition, wind, or fire-spread simulation",), VEGETATION),
    _node("vegetation.biome", "vegetation", "Potential biome", "classification", None, "biome_code",
          "Broad biomes summarize recurring combinations of climate and dominant plant structure.",
          "Ordered thresholds classify temperature, moisture, tree cover, elevation, and wetness.",
          ("Model-native classes", "No human land use or transient ecotones"), VEGETATION),

    _node("agriculture.temperature", "agriculture", "Temperature suitability", "field", "fraction", "grain_food_potential_temperature_suitability",
          "Cultivated food groups have bounded temperature ranges and optima.",
          "A separately configured trapezoid response is evaluated for each food group.",
          ("Provisional responses", "No cultivar differentiation"), AGRICULTURE),
    _node("agriculture.growing_season", "agriculture", "Growing-season suitability", "field", "fraction", "grain_food_potential_growing_season_suitability",
          "Production requires enough warm growing time to complete an annual cycle.",
          "Growing-season fraction is divided by each group's configured requirement and clamped.",
          ("No planting dates", "No multi-cropping"), AGRICULTURE),
    _node("agriculture.moisture", "agriculture", "Moisture suitability", "field", "fraction", "grain_food_potential_moisture_suitability",
          "Too little or too much plant-available moisture constrains managed production.",
          "Vegetation-derived moisture availability is evaluated with a configured trapezoid response.",
          ("No irrigation", "No crop-specific rooting dynamics"), AGRICULTURE),
    _node("agriculture.nutrients", "agriculture", "Nutrient suitability", "field", "fraction", "grain_food_potential_nutrient_suitability",
          "Mineral nutrient supply constrains attainable harvests.",
          "A configured response floor is linearly interpolated to full suitability using mineral soil nutrients.",
          ("No fertilizer", "No nutrient depletion"), AGRICULTURE),
    _node("agriculture.slope", "agriculture", "Slope suitability", "field", "fraction", "grain_food_potential_slope_suitability",
          "Steep ground is harder to manage and more erosion-prone under cultivation.",
          "Suitability decays exponentially with terrain slope using a group-specific tolerance.",
          ("No terraces", "No field-scale topography"), AGRICULTURE),
    _node("agriculture.waterlogging", "agriculture", "Waterlogging suitability", "field", "fraction", "grain_food_potential_waterlogging_suitability",
          "Persistent saturation reduces production for most managed plants.",
          "Suitability declines linearly with soil waterlogging and configured sensitivity.",
          ("No drainage works",), AGRICULTURE),
    _node("agriculture.flood_overlap", "agriculture", "Seasonal flood exposure", "field", "fraction", "seasonal_flood_exposure_fraction",
          "Temporary overbank water can occupy part of a cell for part of the year without making its soil permanently waterlogged; that area-time shifts into wet-ground use.",
          "Hydrologic floodplain aquatic area-time is divided by cell area, giving the fraction of one cell-area-year exposed to seasonal flooding. It is unioned with baseline wet ground before the remaining cell area is partitioned among fields, upland, orchard, and unusable land.",
          ("Does not describe flood depth or crop timing", "Kept separate from background soil saturation", "No crop calendar, flood damage, or recession agriculture", "Does not subtract the whole geomorphic floodplain"), AGRICULTURE),
    _node("agriculture.shore_dry_area", "agriculture", "Dry area implied by refined shores", "field", "fraction", "shore_dry_land_fraction",
          "Coarse land cells beside oceans or lakes may retain less than a full cell of dry land at 1 km.",
          "The existing deterministic shore mask is counted for parents that drain through an open-water edge; inland land keeps fraction one and water parents keep zero. Only the fraction is retained.",
          ("The shore reach is a provisional geometric rule", "No full local terrain or soil tile is generated"),
          _source("backend.shore_land_fraction", "derive_shore_dry_land_fraction", "backend/shore_land_fraction.py")),
    _node("agriculture.land_capability", "agriculture", "Land-capability partition", "field", "fraction", "land_capability_cultivable_fields_fraction",
          "Only part of a coarse cell is workable field; wet, steep, stony, or shallow ground suits other uses or none.",
          "Each cell is split into non-overlapping cultivable-field, wet-ground, marginal-upland, orchard-ground, and unusable fractions that sum to one. The usable area is bounded by the refined shore dry fraction, then divided by waterlogging, flood exposure, slope, soil depth, coarse fragments, salinity, and erosion risk. The exported field shown is the cultivable share; the other four fractions are exported alongside it.",
          ("Fixed provisional thresholds", "No field-scale topography, drainage works, or terracing"),
          _source("backend.agriculture", "derive_land_capability_fractions", "backend/agriculture.py")),
    _node("agriculture.salinity", "agriculture", "Salinity suitability", "field", "fraction", "grain_food_potential_salinity_suitability",
          "Salt stress reduces water uptake and growth.",
          "Suitability declines linearly with soil salinity and configured sensitivity.",
          ("No soil reclamation",), AGRICULTURE),
    *(
        _node(f"agriculture.{category}", "agriculture", f"{label} potential yield", "field", "kg/ha/year",
              f"{category}_food_potential_yield_kg_per_ha_year",
              "Gross annual yield attainable under the coarse cell's environmental conditions.",
              "The provisional reference yield is multiplied by the minimum of seven recorded suitability factors.",
              ("No species digestion", "No land allocation, storage, labor, trade, or carrying capacity", "Not natural vegetation biomass"),
              AGRICULTURE)
        for category, label in (
            ("grain", "Grain"), ("pulses", "Pulses"), ("roots", "Roots"),
            ("fruit", "Fruit"), ("managed_leafy_browse_forage", "Managed leafy browse/forage"),
        )
    ),

    _node("population_geography.freshwater_sources", "population_geography", "Freshwater source reliability", "field", "fraction",
          "population_support_freshwater_source_reliability",
          "Lakes and perennial rivers provide dependable surface water in proportion to their persistence and flow.",
          "Lake cells receive full source reliability; qualifying river cells combine a smooth discharge response with the hydrologic perenniality index.",
          ("No groundwater, wells, or springs", "Coarse discharge is not surveyed drinking-water yield", "Water quality is not represented"), FRESHWATER_ACCESS),
    _node("population_geography.freshwater_distance", "population_geography", "Distance to reliable freshwater", "field", "km",
          "population_support_reliable_freshwater_distance_km",
          "The effort needed to obtain surface water generally rises with overland distance from a dependable source.",
          "A multi-source shortest path crosses adjacent land cells, wraps east-west, and records distance to the source offering the strongest distance-adjusted access.",
          ("Coarse eight-neighbor routes", "No aqueducts, pumps, or detailed local relief", "Negative one means no connected source"), FRESHWATER_ACCESS),
    _node("population_geography.routed_freshwater", "population_geography", "Routed freshwater access", "field", "fraction",
          "population_support_routed_freshwater_access",
          "Usable access declines away from surface-water sources and weaker sources serve shorter practical ranges.",
          "Source reliability is converted to an equivalent path cost and decays exponentially over the configured 45 km conveyance scale.",
          ("One reference conveyance scale", "No seasonal transport labor or storage", "No constructed waterworks"), FRESHWATER_ACCESS),
    _node("population_geography.local_runoff_water", "population_geography", "Local runoff water", "field", "fraction",
          "population_support_local_runoff_freshwater_access",
          "Rainfall and local runoff can support people and livestock even away from mapped rivers when supply persists through drier periods.",
          "Annual local runoff passes through a saturating response and is weighted by the low-season flow ratio, with an upper bound below full lake or river access.",
          ("No cistern capacity", "No groundwater recharge", "Quarterly seasonality rather than drought sequences"), FRESHWATER_ACCESS),
    _node("population_geography.freshwater_access", "population_geography", "Freshwater access", "field", "fraction",
          "population_support_freshwater_access",
          "Dense and dispersed populations require dependable potable water; coastal salt water alone is insufficient.",
          "Routed source access and local-runoff access are combined as a bounded probabilistic union, preserving both mechanisms without double counting or a hard maximum.",
          ("Water quality and disease are omitted", "No wells, springs, reservoirs, or aqueducts", "A district average is not a surveyed town supply"), FRESHWATER_ACCESS),
    _node("population_geography.population_support", "population_geography", "Local food support", "field", "people/district",
          "local_food_support_people",
          "A tile's annual stored food places a ceiling on the reference population it can feed.",
          "The published rain-fed catalogue supplies eligible crops and livestock. These compete for land, feed, and labour alongside fishing entitlements to feed the most reference humans.",
          ("Reference production scenario", "Settlement suitability and reachability are evaluated separately"), POPULATION_SUPPORT),
    _node("population_geography.settlement_suitability", "population_geography", "Settlement suitability", "field", "index",
          "settlement_suitability",
          "Freshwater, terrain, climate, and hazards influence where people can settle.",
          "Freshwater access, thermal habitability, workable terrain, seasonal reliability, and physical hazards are combined for candidate selection.",
          ("Disease, institutions, and historical infrastructure are omitted",), POPULATION_SUPPORT),
)

# The atlas describes the default configuration; configurable weights show their defaults.
_RESOURCE_FORMULAS = resource_formulas(ResourcePotentialConfig())


def _resource_approximation(resource_id: str) -> str:
    variation = (
        "used without regional variation" if resource_id in NO_REGIONAL_VARIATION
        else "multiplied by smooth deterministic regional variation"
    )
    return (
        f"Before variation: {formula_text(_RESOURCE_FORMULAS[resource_id])}, clipped to 0–1. "
        f"The result is {variation}, set to zero outside the resource's spatial domain, "
        "and lifted near any sparse exceptional formation."
    )


NODES += (
    _node("climate.latitude_deg", "climate", "Latitude", "field", "degrees", "latitude_deg",
          "Latitude sets the seasonal temperature phase and hemisphere.",
          "The four hydrology seasons follow common calendar intervals; opposite hemispheres have opposite temperature phases.",
          ("No daily weather",), CLIMATE),
    _node("climate.seasonal_temperature_amplitude", "climate", "Seasonal temperature amplitude", "field", "°C", "seasonal_temperature_amplitude_c",
          "Annual temperature variation changes snow storage and melt timing.",
          "A cosine with this amplitude is averaged over each calendar interval before seasonal water accounting.",
          ("No daily cold spells",), CLIMATE),
    _node("climate.seasonal_rain", "climate", "Seasonal precipitation", "field", "mm/season", "seasonal_precipitation_mm",
          "Rainfall through the year constrains dry-season hydration.",
          "Four representative seasons partition annual rainfall by latitude.",
          ("No daily weather or measured fog frequency",), CLIMATE),
    *tuple(_node(f"ecology.{name}", "ecological_features", label, "field", "index", f"ecology_{name}",
                 description, "Static, bounded geographic heuristic using existing climate, terrain, water and vegetation.",
                 ("Fictional scenario", "No animal counts, migration simulation or dated events"), ECOLOGY)
           for name, label, description in (
               ("giganticus_presence", "Giant occurrence", "Plausible occurrence in moist maritime and wetland landscapes."),
               ("aeroraptor_presence", "Aeroraptor occurrence", "Plausible occurrence in warm, rugged, open landscapes."),
               ("stranding_likelihood", "Potential strandings", "Relative opportunity near giant habitat on coasts and steep terrain; not event probability."),
           )),
    *tuple(_node(f"ecology.{name}", "ecological_features", label, "field", "index", f"ecology_{name}",
                 description, "Named hydrothermal candidates are screened, then a reproducible range and sparse sites are drawn on connected land.",
                 ("Fluor-apatite and microbial food are lore", "No surveyed colonies or animal counts"), ECOLOGY)
           for name, label, description in (
               ("lithothermes_eligible", "Lithothermes eligible sites", "Hydrothermal complexes with surrounding vegetation."),
               ("lithothermes_range", "Lithothermes connected range", "Seeded land-path range; cells are not all occupied."),
               ("lithothermes_presence", "Possible Lithothermes colonies", "Sparse selected colony anchors in the range."),
               ("glyptoryctes_presence", "Glyptoryctes foraging range", "Vegetated land around selected insect colonies."),
               ("lithothermes_predation_exposure", "Possible aerial predation", "Overlap of selected colonies and Aeroraptor opportunity."),
           )),
)

NODES += tuple(_node(f"volcanism.{name}", "volcanism", label, "field", "index", name,
                     description, "Static 25 km candidate potential; no dated eruption, surveyed vent or groundwater flow.",
                     ("Subcell sites unresolved", "No eruption chronology or measured spring discharge"), VOLCANISM)
               for name, label, description in (
                   ("volcanic_potential", "Volcanic-system potential", "Active arc or rift setting with suitable volcanic terrain."),
                   ("hydrothermal_potential", "Hydrothermal potential", "Combined heat, recharge and circulation opportunity."),
                   ("hydrothermal_heat", "Hydrothermal heat proxy", "Magmatic or deep-fault heat opportunity."),
                   ("hydrothermal_recharge", "Hydrothermal recharge proxy", "Nearby precipitation and runoff imply possible water supply."),
                   ("hydrothermal_circulation", "Hydrothermal circulation proxy", "Fractured bedrock may admit deep water circulation."),
               ))
NODES += (_node("volcanism.hydrothermal_complexes", "volcanism", "Named hydrothermal complexes", "input", None, None,
                "Sparse candidate sites selected from hydrothermal districts.",
                "Each site has a stable ID and a parent tectonic zone.",
                ("No surveyed spring or flow",), VOLCANISM),)
NODES += tuple(_node(node_id, "landscape_foundation", label, "input", None, None,
                     description, description, (), GEOLOGY)
               for node_id, label, description in (
                   ("geology.zone_catalogue", "Tectonic zone catalogue", "Zone setting and activity identify magmatic candidates."),
                   ("geology.zone_distance", "Distance to tectonic zone", "Distance narrows the volcanic candidate corridor."),
                   ("geology.geothermal_activity", "Tectonic heat proxy", "Active tectonic settings suggest subsurface heat."),
                   ("geology.lithology_catalogue", "Lithology catalogue", "Rock classes identify volcanic bedrock."),
               ))

NODES += tuple(
    _node(
        f"resource_potential.{definition.id}", "resource_potential", definition.name,
        "field", "normalized potential", f"resource_potential_{definition.id}",
        definition.interpretation,
        _resource_approximation(definition.id),
        tuple(definition.important_omissions) + ("Provisional worldbuilding associations rather than predictive economic geology",),
        RESOURCE_POTENTIAL,
    )
    for definition in DEFAULT_RESOURCE_DEFINITIONS
)
NODES += (
    _node("resource_potential.aquatic_food_catch", "resource_potential", "Edible aquatic catch", "field", "kg/year",
          None,
          "Fish and shellfish from lakes, rivers, floodplains, estuaries, and coasts feed the people who can reach them.",
          "Each water body's sustainable catch is shared among the land cells with access to it, so the total is conserved; an edible fraction converts catch to food.",
          ("No fishing effort, gear, or seasonality of runs", "Access is a coarse cell-level entitlement"), RESOURCE_POTENTIAL),
    _node("resource_potential.fishing_entitlements", "resource_potential", "Fishing entitlements", "field", "kg/year",
          None,
          "Accessible land cells share each fishery's annual sustainable catch.",
          "Divide catch by access weights and preserve annual entitlements by water type for production accounting.",
          ("Seasonal effort and fish stock dynamics are omitted",), RESOURCE_POTENTIAL),
)

NODES += (
    _node("sailing.valid_moves", "sailing", "Valid sea moves", "process", None, None,
          "A sea route can move through connected ocean water without crossing land.",
          "Each ocean cell can move to ocean neighbours on the cylindrical grid; diagonal moves require both cardinal side cells to be ocean.",
          ("Coarse cells do not resolve reefs, channels, or local sea hazards",), SAILING_ROUTE),
    _node("sailing.move_cost", "sailing", "Directional move difficulty", "process", "km-equivalent", None,
          "Distance and prevailing wind direction affect the relative difficulty of an ocean-cell move.",
          "Distance in km is multiplied by 1 minus the configured wind influence times local wind alignment; the default influence is 0.3.",
          ("Not sailing time", "No wind speed, currents, seasons, or vessel type"), SAILING_ROUTE),
    _node("sailing.access", "sailing", "Coastal sea access", "process", "km and index", None,
          "A coastal land cell reaches its adjacent ocean cells and has a separate sheltered-harbour opportunity.",
          "Cardinal ocean neighbours provide access; harbour opportunity is reported at the endpoint and does not change open-water cost.",
          ("No constructed port or surveyed anchorage",), SAILING_ROUTE),
    _node("sailing.route", "sailing", "Least-difficulty sea route", "process", "km-equivalent", None,
          "A route connects two coasts through valid sea moves, potentially with different paths and costs in each direction.",
          "Shortest-path search sums directional move difficulty; a wind-neutral control reroutes with distance-only costs.",
          ("Calculated for requested endpoints, not a stored all-pairs field", "Not a voyage or travel time"), SAILING_ROUTE),
    _node("population_geography.coastal_connections", "population_geography", "Coastal connection opportunities", "process", None, None,
          "Candidate coastal centres may have a physically routed sea connection.",
          "Population geography reads the sailing route for sea feasibility and geometry while its legacy hours assumption remains separate.",
          ("Potential connection, not an established shipping service",), POPULATION_GEOGRAPHY),
    _node("population_geography.candidates", "population_geography", "Candidate centres", "entity", None, None,
          "Geographically eligible sites for possible centres.", "Population geography detects and IDs sites before development.",
          ("A candidate is not an occupied settlement",), POPULATION_GEOGRAPHY),
    _node("population_geography.connections", "population_geography", "Potential connections", "entity", None, None,
          "Physically plausible links between candidate centres.", "Modes, costs, reliability, and coarse corridors are set before development.",
          ("Not constructed or necessarily used",), POPULATION_GEOGRAPHY),
    _node("population_geography.entitlements", "population_geography", "Catchment entitlements", "entity", None, None,
          "Conserved shares of source-cell support assigned to candidate centres.", "Assignments retain an unassigned share outside the network.",
          ("Support capacity, not observed residents",), POPULATION_GEOGRAPHY),
    _node("resource_potential.network_opportunities", "resource_potential", "Resource opportunities", "field", "fraction", None,
          "Comparative natural resource potential in source cells.", "Network profiles weight these fields by assigned source support.",
          ("Not extraction or exportable surplus",), RESOURCE_POTENTIAL),
    _node("network_development.clusters", "network_development", "Local clusters", "entity", None, None,
          "Bounded groups of locally connected candidate centres.", "Two-way mode access, travel budget, span, and size gate joins.",
          ("Sparse districts can remain singletons",), NETWORK_DEVELOPMENT),
    _node("network_development.exchange", "network_development", "Selected regional exchanges", "process", "opportunity index", None,
          "Finite participation selects a subset of positive regional opportunities.", "Lagged developed support, resource contrast, freight costs, capacity, and reliability score paths.",
          ("Rounds are equilibrium steps, not years", "Offers are not completed shipments"), NETWORK_DEVELOPMENT),
    _node("network_development.centres", "network_development", "Centre network measures", "entity", None, None,
          "Candidate centres with bounded network strength and activity.", "Local service and exchange determine continuous measures for every candidate.",
          ("Developed support is not population or occupancy",), NETWORK_DEVELOPMENT),
    _node("network_development.links", "network_development", "Developed links", "entity", None, None,
          "Canonical connections sustained by selected exchange paths.", "Use may reduce effective exchange friction without asserting construction.",
          ("A selected link does not prove a built road, port, or ship",), NETWORK_DEVELOPMENT),
    _node("settlement_snapshot.settlements", "settlement_snapshot", "Occupied settlements", "entity", "reference people", None,
          "Occupied centres and their present-day estimated scale.", "Candidate sites compete using accessible support and continuous network measures; source-cell population is conserved.",
          ("Reference-person estimates are species-neutral", "No dated history or built infrastructure"), SETTLEMENT_SNAPSHOT),
)


def _relation_id(source: str, target: str, role: RelationKind) -> str:
    """Return a readable ID that is stable while the causal claim is stable."""
    return f"rel.{source}.{role}.{target}"


def _rel(source: str, target: str, role: RelationKind, description: str) -> ModelRelation:
    return ModelRelation(_relation_id(source, target, role), source, target, role, description)


RELATIONS = (
    _rel("tectonics.plates", "tectonics.crust", "classifies", "Plate areas are assigned a crust type."),
    _rel("tectonics.plates", "tectonics.boundaries", "input", "Neighboring plate regions define shared edges."),
    _rel("tectonics.motion", "tectonics.boundaries", "classifies", "Relative motion determines boundary behavior."),
    _rel("tectonics.crust", "elevation.base", "input", "Continental crust raises the starting surface relative to denser oceanic crust; smoothing creates a gradual transition at coarse margins."),
    _rel("tectonics.boundaries", "elevation.tectonic", "input", "The nearest boundary's motion selects uplift, a trench, a ridge, a rift, or little change, and that contribution generally weakens with distance."),
    _rel("tectonics.crust", "elevation.tectonic", "modulates", "The crust types on both sides determine which boundary landform the model approximates and whether the local contribution raises or lowers the surface."),
    _rel("elevation.base", "elevation.final", "aggregates", "The crust-related starting height is the base to which the other height changes are added."),
    _rel("elevation.tectonic", "elevation.final", "aggregates", "Nearby plate interactions raise or lower the surface by this amount."),
    _rel("elevation.regional", "elevation.final", "aggregates", "Broad procedural variation raises or lowers the surface away from the crust and boundary contributions."),
    _rel("elevation.detail", "elevation.final", "aggregates", "Multiscale procedural terrain adds smaller hills and valleys within the broad elevation pattern."),
    _rel("elevation.final", "climate.continentality", "gates", "Model sea level identifies ocean cells from which inland distance is measured."),
    _rel("elevation.final", "climate.elevation", "decreases", "Higher terrain causes stronger lapse-rate cooling."),
    _rel("climate.latitude", "climate.temperature", "aggregates", "Latitude supplies the temperature baseline."),
    _rel("climate.elevation", "climate.temperature", "aggregates", "Elevation supplies a cooling contribution."),
    _rel("climate.continentality", "climate.temperature", "modulates", "Nearby ocean warms cold latitude baselines and cools warm ones toward the ocean reference; this adjustment weakens inland."),
    _rel("climate.winds", "climate.moisture", "transports", "Prevailing winds determine where ocean-sourced moisture travels."),
    _rel("elevation.final", "climate.orographic_rain", "increases", "Where terrain rises along the incoming wind path, air is pushed upward and releases more precipitation."),
    _rel("climate.moisture", "climate.background_rain", "input", "Moister incoming air can release more broad-scale precipitation."),
    _rel("climate.continentality", "climate.background_rain", "modulates", "Land nearer the ocean receives a larger recycled-moisture contribution than the continental interior."),
    _rel("climate.moisture", "climate.orographic_rain", "input", "Moister incoming air can release more precipitation when terrain pushes it upward."),
    _rel("climate.background_rain", "climate.precipitation", "aggregates", "Ocean-sourced moisture carried by broad circulation supplies the background share of the annual total."),
    _rel("climate.orographic_rain", "climate.precipitation", "aggregates", "Rain caused by rising terrain adds to the annual total."),
    _rel("elevation.final", "hydrology.routing", "input", "Connected lower ground guides water toward an outlet; the model fills depressions to connect the routes."),
    _rel("elevation.final", "hydrology.surface_class", "classifies", "Cells below model sea level are ocean."),
    _rel("hydrology.lakes", "hydrology.surface_class", "classifies", "Modelled lake cells are inland water, not land."),
    _rel("hydrology.surface_class", "hydrology.major_channel", "gates", "Only land cells can be major channels."),
    _rel("hydrology.discharge", "hydrology.major_channel", "gates", "Mean discharge must reach the physical major-channel minimum."),
    _rel("hydrology.accumulation", "hydrology.major_channel", "gates", "Contributing area must reach the physical major-channel minimum."),
    _rel("hydrology.major_channel", "hydrology.major_channel_width", "gates", "Only major-channel reaches receive a major-river width."),
    _rel("hydrology.discharge", "hydrology.major_channel_width", "increases", "Width grows as a bounded power of mean discharge."),
    _rel("hydrology.routing", "hydrology.lakes", "classifies", "Water can occupy terrain depressions up to their outlet height; sufficiently deep connected patches become modelled lakes."),
    _rel("climate.precipitation", "hydrology.runoff", "increases", "More precipitation produces more local runoff."),
    _rel("hydrology.routing", "hydrology.accumulation", "aggregates", "Land connected upstream supplies water here; contributing area includes this cell itself."),
    _rel("hydrology.runoff", "hydrology.discharge", "aggregates", "Water supplied by precipitation on contributing land joins together downstream, raising mean flow."),
    _rel("hydrology.routing", "hydrology.discharge", "transports", "Connected drainage paths carry water toward land outlets; ocean flow is not accumulated."),
    _rel("climate.precipitation", "hydrology.seasonal_discharge", "input", "The four seasonal precipitation totals supply seasonal runoff volume."),
    _rel("climate.temperature", "hydrology.seasonal_discharge", "input", "Annual temperature sets the mean for seasonal snow and melt accounting."),
    _rel("climate.seasonal_temperature_amplitude", "hydrology.seasonal_discharge", "input", "Seasonal temperature amplitude changes the timing of snow storage and melt."),
    _rel("climate.latitude_deg", "hydrology.seasonal_discharge", "input", "Hemisphere determines the phase of the seasonal temperature cycle."),
    _rel("hydrology.routing", "hydrology.seasonal_discharge", "transports", "Every season reuses the same acyclic drainage routes."),
    _rel("hydrology.discharge", "hydrology.seasonal_discharge", "input", "Annual mean discharge is the reference for the exported high-flow ratio."),
    _rel("hydrology.seasonal_discharge", "hydrology.perenniality", "classifies", "Stronger flow in the driest season relative to the annual mean raises the reliability score, up to its reference ceiling."),
    _rel("hydrology.routing", "hydrology.watersheds", "classifies", "Shared terminal outlets define watersheds."),
    _rel("hydrology.accumulation", "hydrology.rivers", "gates", "A sufficiently large contributing land area is required for the major-river map; smaller drainage routes remain unmarked."),
    _rel("hydrology.discharge", "hydrology.rivers", "gates", "Enough water must flow here to meet the major-river map's minimum; branching rank must also qualify."),
    _rel("hydrology.routing", "hydrology.secondary_rivers", "input", "Water follows a connected downhill route; each qualifying connection supplies one estimated channel length."),
    _rel("hydrology.accumulation", "hydrology.secondary_rivers", "gates", "Water collected from enough contributing land can support a regional channel; smaller drainage areas are omitted from this layer."),
    _rel("hydrology.discharge", "hydrology.secondary_rivers", "gates", "Enough mean water flow enables a channel estimate; greater flow makes the estimated channel wider until its width limit is reached."),
    _rel("hydrology.perenniality", "hydrology.secondary_rivers", "gates", "Water persisting through drier seasons enables this channel-habitat estimate; the seasonal reliability score does not prove continuous flow."),
    _rel("hydrology.accumulation", "hydrology.floodplain_extent", "increases", "Larger physical drainage basins receive a stronger bounded floodplain response."),
    _rel("hydrology.discharge", "hydrology.floodplain_extent", "gates", "Only sufficiently large routed rivers can own floodplain habitat."),
    _rel("elevation.final", "hydrology.floodplain_extent", "decreases", "Greater coarse local relief exponentially suppresses floodplain extent."),
    _rel("hydrology.floodplain_extent", "hydrology.seasonal_inundation", "limits", "Temporary aquatic coverage cannot exceed the geomorphic floodplain."),
    _rel("hydrology.seasonal_discharge", "hydrology.seasonal_inundation", "increases", "Seasonal flow above the configured overbank ratio increases inundated coverage."),
    _rel("hydrology.floodplain_extent", "hydrology.floodplain_area_time", "input", "Geomorphic extent supplies the maximum seasonal habitat area."),
    _rel("hydrology.seasonal_inundation", "hydrology.floodplain_area_time", "modulates", "Mean seasonal overbank response converts extent to full-year-equivalent area."),
    _rel("hydrology.routing", "hydrology.estuaries", "gates", "Only a real routed land-to-ocean edge can form an estuary."),
    _rel("hydrology.accumulation", "hydrology.estuaries", "gates", "Outlet drainage area must exceed a fixed physical minimum."),
    _rel("hydrology.discharge", "hydrology.estuaries", "increases", "Outlet discharge controls the bounded base estuary area."),
    _rel("elevation.final", "hydrology.estuaries", "modulates", "Coastal land relief modifies effective transition-habitat area."),
    _rel("tectonics.boundaries", "geology.zones", "aggregates", "Related boundary segments form tectonic zones."),
    _rel("tectonics.plates", "geology.provinces", "input", "Provinces partition individual plates."),
    _rel("tectonics.crust", "geology.provinces", "modulates", "Crust type constrains province origin."),
    _rel("geology.provinces", "geology.lithology", "classifies", "Province history supplies the background rock type."),
    _rel("geology.zones", "geology.lithology", "overrides", "Active tectonic settings can overprint province lithology."),
    _rel("elevation.final", "geology.slope", "input", "Neighboring elevations determine coarse terrain slope."),
    _rel("geology.slope", "geology.erosion", "increases", "Steeper terrain raises erosion potential."),
    _rel("geology.lithology", "geology.erosion", "modulates", "Hardness and weatherability modify erosion."),
    _rel("hydrology.runoff", "geology.erosion", "increases", "Local runoff supplies the precipitation factor in erosion potential."),
    _rel("geology.erosion", "geology.sediment", "increases", "Erosion supplies material to the transport network."),
    _rel("hydrology.routing", "geology.sediment", "transports", "Drainage routes sediment downstream."),
    _rel("geology.sediment", "geology.deposition", "input", "Transported load supplies deposition."),
    _rel("geology.slope", "geology.deposition", "decreases", "Steeper receiving terrain lowers the deposited fraction."),
    _rel("hydrology.accumulation", "geology.deposition", "increases", "World-normalized contributing flow area raises the deposited fraction."),
    _rel("hydrology.surface_class", "geology.deposition", "modulates", "Lake cells trap at least 72% of incoming plus local load."),
    _rel("elevation.final", "geology.parent", "gates", "Generated model sea level determines the submerged-bedrock class; display sea level does not reclassify it."),
    _rel("geology.slope", "geology.parent", "classifies", "Steep ground favours exposed bedrock; moderately steep ground favours loose material moved downslope by gravity."),
    _rel("geology.deposition", "geology.parent", "classifies", "Sediment carried by water can settle on flat receiving ground, producing river-deposited surface material."),
    _rel("hydrology.accumulation", "geology.parent", "gates", "Alluvium requires world-normalized log accumulation above 0.32 as well as deposition above 0.12 and slope below 12 m/km."),
    _rel("geology.lithology", "geology.parent", "input", "Local rock supplies material weathered in place and identifies volcanic source material."),
    _rel("hydrology.surface_class", "geology.parent", "overrides", "A modelled lake covers the surface with lake-bed sediment."),
    _rel("hydrology.floodplain_extent", "geology.parent", "classifies", "Any potential floodplain presence gives the cell a floodplain-influenced surface class; the separate mapped fraction controls how much of its soil is altered."),
    _rel("hydrology.floodplain_extent", "geology.floodplain_influence", "input", "Geomorphic floodplain fraction is the blend weight for flood-deposited soil influence."),
    _rel("geology.lithology", "geology.floodplain_influence", "input", "The non-floodplain portion retains its lithology-derived mineral texture."),
    _rel("geology.floodplain_influence", "soil.texture", "modulates", "Floodplain fraction blends native texture toward an alluvial end member."),
    _rel("geology.floodplain_influence", "soil.depth", "increases", "Floodplain deposition adds depth only in proportion to sub-grid extent."),
    _rel("geology.parent", "soil.texture", "classifies", "Parent-material type modifies bedrock texture."),
    _rel("geology.lithology", "soil.texture", "input", "Lithology supplies baseline mineral texture."),
    _rel("climate.temperature", "soil.weathering", "increases", "Warm conditions increase the weathering proxy."),
    _rel("climate.precipitation", "soil.weathering", "increases", "Moist conditions increase the weathering proxy."),
    _rel("soil.weathering", "soil.depth", "increases", "Weathering creates residual soil depth."),
    _rel("geology.slope", "soil.depth", "decreases", "Steeper terrain reduces the residual stability factor."),
    _rel("geology.parent", "soil.depth", "modulates", "Exposed bedrock scales depth down; colluvial and lake material impose minimum depths."),
    _rel("geology.erosion", "soil.depth", "decreases", "Erosion reduces stable residual depth."),
    _rel("geology.deposition", "soil.depth", "increases", "Deposited material adds soil depth."),
    _rel("geology.lithology", "soil.chemistry", "input", "Carbonate and base-cation properties affect chemistry."),
    _rel("climate.precipitation", "soil.chemistry", "decreases", "Wet warm conditions increase leaching."),
    _rel("geology.lithology", "soil.nutrients", "input", "Mineralogy supplies the nutrient baseline."),
    _rel("climate.precipitation", "soil.nutrients", "decreases", "Leaching removes part of the mineral supply."),
    _rel("soil.texture", "soil.permeability", "modulates", "Sand raises and clay lowers matrix permeability."),
    _rel("geology.parent", "soil.permeability", "modulates", "Lake-bed material multiplies permeability by 0.35 after the bounded texture and fracture calculation."),
    _rel("geology.zones", "geology.fractures", "increases", "Nearby tectonic zones add a distance-weighted rock-fracture contribution."),
    _rel("geology.lithology", "geology.fractures", "input", "Lithology supplies the baseline fracture-permeability index."),
    _rel("geology.fractures", "soil.permeability", "increases", "Rock fracture permeability contributes 35 times its index to soil permeability before clipping and the lake-material reduction."),
    _rel("soil.texture", "soil.water_capacity", "modulates", "Silt and clay retain more water than sand."),
    _rel("soil.depth", "soil.water_capacity", "increases", "Deeper soil provides more storage."),
    _rel("soil.coarse_fragments", "soil.water_capacity", "decreases", "Rock fragments reduce the fine-soil water-storage volume."),
    _rel("geology.slope", "soil.coarse_fragments", "increases", "Steeper terrain raises the coarse-fragment proxy."),
    _rel("geology.parent", "soil.coarse_fragments", "modulates", "Exposed rock raises fragments while alluvial and lake material reduce them."),
    _rel("geology.floodplain_influence", "soil.coarse_fragments", "decreases", "Floodplain extent reduces fragments in proportion to its sub-grid share."),
    _rel("geology.erosion", "soil.erosion_risk", "increases", "Surface erosion potential contributes to soil vulnerability."),
    _rel("geology.slope", "soil.erosion_risk", "increases", "Slope adds a bounded vulnerability contribution."),
    _rel("soil.depth", "soil.erosion_risk", "decreases", "Deeper soil reduces the shallow-profile vulnerability term."),
    _rel("climate.precipitation", "soil.waterlogging", "increases", "Rainfall surplus supplies saturation."),
    _rel("hydrology.accumulation", "soil.waterlogging", "increases", "Receiving positions collect more water."),
    _rel("soil.permeability", "soil.waterlogging", "decreases", "Permeable soil drains more readily."),
    _rel("geology.slope", "soil.waterlogging", "decreases", "Saturation decreases exponentially with slope."),
    _rel("hydrology.surface_class", "soil.waterlogging", "overrides", "Lake cells receive full background saturation."),
    _rel("soil.permeability", "soil.drainage", "increases", "Permeability improves the drainage score."),
    _rel("geology.slope", "soil.drainage", "increases", "Slope contributes to the drainage score."),
    _rel("soil.waterlogging", "soil.drainage", "decreases", "Persistent wetness lowers the drainage score."),
    _rel("climate.precipitation", "soil.salinity", "decreases", "Wet climates flush salts more readily."),
    _rel("soil.drainage", "soil.salinity", "decreases", "Good drainage reduces salt accumulation."),
    _rel("hydrology.accumulation", "soil.salinity", "increases", "Receiving positions can concentrate salts."),
    _rel("soil.depth", "soil.carbon", "increases", "Deeper soil offers more potential storage."),
    _rel("soil.texture", "soil.carbon", "modulates", "Fine particles improve physical protection."),
    _rel("soil.waterlogging", "soil.carbon", "increases", "Wetness slows decomposition in the analogue."),
    _rel("climate.temperature", "soil.carbon", "decreases", "Warmer conditions reduce the physical preservation proxy; this is capacity, not stored carbon."),
    _rel("soil.depth", "soil.class", "classifies", "Depth participates in ordered class rules."),
    _rel("soil.chemistry", "soil.class", "classifies", "Acidity participates in ordered class rules."),
    _rel("geology.lithology", "soil.class", "classifies", "Bedrock carbonate fraction above 0.55 can select calcareous soil outside alluvial and lake cells."),
    _rel("geology.floodplain_influence", "soil.class", "overrides", "Any floodplain extent selects floodplain mosaic unless salinity exceeds 0.52."),
    _rel("soil.salinity", "soil.class", "overrides", "High salinity can select a saline class."),
    _rel("geology.parent", "soil.class", "overrides", "Specific parent materials select depositional or volcanic classes."),
    _rel("climate.temperature", "vegetation.growing_season", "increases", "Warmer months extend the growing season."),
    _rel("climate.precipitation", "vegetation.moisture", "increases", "Precipitation supplies plant-available water."),
    _rel("soil.water_capacity", "vegetation.moisture", "increases", "Soil storage buffers rainfall between seasons."),
    _rel("soil.salinity", "vegetation.moisture", "decreases", "Salinity reduces effective water availability."),
    _rel("soil.nutrients", "vegetation.nutrients", "increases", "Mineral supply contributes to plant nutrition."),
    _rel("soil.chemistry", "vegetation.nutrients", "modulates", "Strongly acidic or alkaline soils reduce nutrient availability."),
    _rel("soil.depth", "vegetation.nutrients", "increases", "Deeper soils provide more rooting volume."),
    _rel("vegetation.growing_season", "vegetation.productivity", "increases", "A longer growing season permits more production."),
    _rel("vegetation.moisture", "vegetation.productivity", "limits", "Water availability limits potential production."),
    _rel("vegetation.nutrients", "vegetation.productivity", "limits", "Nutrient availability limits potential production."),
    _rel("soil.waterlogging", "vegetation.productivity", "decreases", "Persistent saturation stresses most terrestrial plants."),
    _rel("vegetation.productivity", "vegetation.cover", "increases", "Production supports denser plant cover."),
    _rel("climate.temperature", "vegetation.cover", "modulates", "Warmth permits tree establishment and changes growth form."),
    _rel("vegetation.moisture", "vegetation.cover", "modulates", "Moisture shifts cover among trees, shrubs, and grasses."),
    _rel("vegetation.cover", "vegetation.biomass", "modulates", "Woody cover raises standing biomass."),
    _rel("vegetation.productivity", "vegetation.biomass", "increases", "Higher production supports more standing biomass."),
    _rel("vegetation.cover", "vegetation.fire", "increases", "Plant cover supplies combustible fuel."),
    _rel("vegetation.moisture", "vegetation.fire", "decreases", "Moist conditions reduce flammability."),
    _rel("vegetation.cover", "vegetation.biome", "classifies", "Dominant growth form helps define the biome."),
    _rel("vegetation.moisture", "vegetation.biome", "classifies", "Moisture separates deserts, grasslands, and forests."),
    _rel("climate.temperature", "vegetation.biome", "classifies", "Thermal regime separates polar, boreal, temperate, and tropical classes."),
    _rel("hydrology.surface_class", "vegetation.biome", "overrides", "Ocean and lake cells are open water with no plant cover."),
    _rel("elevation.final", "agriculture.shore_dry_area", "input", "Parent elevation and relief guide the shared shore geometry."),
    _rel("hydrology.routing", "agriculture.shore_dry_area", "input", "The parent outlet determines whether a water body can enter the tile."),
    _rel("hydrology.lakes", "agriculture.shore_dry_area", "input", "Lake identity distinguishes an inland shore from the ocean."),
    _rel("hydrology.surface_class", "agriculture.shore_dry_area", "gates", "Ocean and lake parents are water; land parents can carry a shore."),
    _rel("agriculture.shore_dry_area", "agriculture.land_capability", "bounds", "Only the dry share of a shore parent can support terrestrial production."),
    _rel("climate.temperature", "agriculture.temperature", "input", "Annual temperature is evaluated against each production response."),
    _rel("vegetation.growing_season", "agriculture.growing_season", "input", "The existing growing-season fraction sets available growing time."),
    _rel("vegetation.moisture", "agriculture.moisture", "input", "The existing plant-moisture index supplies managed production moisture."),
    _rel("soil.nutrients", "agriculture.nutrients", "input", "Mineral soil supply determines nutrient suitability."),
    _rel("geology.slope", "agriculture.slope", "input", "The underlying terrain slope drives the production slope response."),
    _rel("soil.waterlogging", "agriculture.waterlogging", "decreases", "Waterlogging reduces suitability according to sensitivity."),
    _rel("hydrology.floodplain_area_time", "agriculture.flood_overlap", "input", "Aquatic area-time is normalized by cell area and retained separately from permanent waterlogging."),
    _rel("agriculture.flood_overlap", "agriculture.land_capability", "input", "Only the annual cell-area-time exposed to flooding enters the wet-ground share of the partition."),
    _rel("soil.waterlogging", "agriculture.land_capability", "classifies", "Persistent wetness moves area into wet ground and away from orchard ground."),
    _rel("geology.slope", "agriculture.land_capability", "classifies", "Steep terrain moves area into marginal upland and away from orchard ground."),
    _rel("soil.depth", "agriculture.land_capability", "classifies", "Shallow soil moves area into marginal upland; deep soil favors orchard ground."),
    _rel("soil.coarse_fragments", "agriculture.land_capability", "classifies", "Stony soil moves area into marginal upland."),
    _rel("soil.salinity", "agriculture.land_capability", "decreases", "Salinity reduces orchard ground and field quality."),
    _rel("soil.erosion_risk", "agriculture.land_capability", "decreases", "Erosion-prone soil reduces field quality."),
    _rel("hydrology.surface_class", "agriculture.land_capability", "gates", "Ocean and lake cells are entirely unusable."),
    _rel("soil.salinity", "agriculture.salinity", "decreases", "Salinity reduces suitability according to sensitivity."),
    *(
        _rel(f"agriculture.{factor}", f"agriculture.{category}", "limits",
             f"{factor.replace('_', ' ').title()} can be the minimum suitability factor.")
        for category in ("grain", "pulses", "roots", "fruit", "managed_leafy_browse_forage")
        for factor in ("temperature", "growing_season", "moisture", "nutrients", "slope", "waterlogging", "salinity")
    ),
    _rel("hydrology.discharge", "population_geography.freshwater_sources", "increases", "Greater river discharge raises source strength through a bounded response."),
    _rel("hydrology.perenniality", "population_geography.freshwater_sources", "modulates", "Low-season flow reliability determines how dependable a river source is."),
    _rel("hydrology.lakes", "population_geography.freshwater_sources", "overrides", "Lake cells act as fully reliable coarse surface-water sources."),
    _rel("hydrology.surface_class", "population_geography.freshwater_distance", "gates", "Only connected land cells participate in overland source-distance routing."),
    _rel("hydrology.surface_class", "population_geography.population_support", "gates", "Only land cells support resident population."),
    _rel("population_geography.freshwater_sources", "population_geography.freshwater_distance", "modulates", "The winning source minimizes distance plus a penalty for imperfect reliability."),
    _rel("population_geography.freshwater_sources", "population_geography.routed_freshwater", "input", "Source reliability sets access at the route origin."),
    _rel("population_geography.freshwater_distance", "population_geography.routed_freshwater", "decreases", "Access decays exponentially with overland distance from the selected source."),
    _rel("hydrology.runoff", "population_geography.local_runoff_water", "increases", "Greater annual local runoff supplies more potential local water."),
    _rel("hydrology.perenniality", "population_geography.local_runoff_water", "modulates", "Low-season hydrologic reliability discounts highly seasonal runoff."),
    _rel("population_geography.routed_freshwater", "population_geography.freshwater_access", "aggregates", "Distance-decayed river and lake access contributes to total freshwater access."),
    _rel("population_geography.local_runoff_water", "population_geography.freshwater_access", "aggregates", "Locally available runoff contributes without replacing routed source access."),
    _rel("population_geography.freshwater_access", "population_geography.settlement_suitability", "limits", "Insufficient dependable freshwater reduces settlement suitability."),
    _rel("agriculture.land_capability", "population_geography.population_support", "bounds", "Each land pool caps the total area shared by its eligible production uses."),
    _rel("agriculture.shore_dry_area", "population_geography.population_support", "bounds", "Dry area bounds the available land pools and woodland feed."),
    _rel("climate.precipitation", "population_geography.population_support", "limits", "Rainfall screens catalogue crops and stock."),
    _rel("climate.seasonal_temperature_amplitude", "population_geography.population_support", "limits", "Seasonal temperature range screens catalogue habitats."),
    _rel("elevation.final", "population_geography.population_support", "limits", "Elevation screens catalogue habitats."),
    _rel("soil.nutrients", "population_geography.population_support", "limits", "Soil fertility affects catalogue crop yields."),
    _rel("soil.salinity", "population_geography.population_support", "limits", "Salinity limits crop yield and wetland stock access."),
    _rel("soil.clay_fraction", "population_geography.population_support", "limits", "Some rain-fed crops require seasonally wet clay ground."),
    _rel("hydrology.floodplain_extent", "population_geography.population_support", "limits", "Floodplain habitat screens catalogue uses that require river or estuary land."),
    _rel("hydrology.rivers", "population_geography.population_support", "limits", "A mapped river can meet a catalogue habitat requirement."),
    _rel("vegetation.moisture", "population_geography.population_support", "limits", "Moisture affects catalogue crop yields."),
    _rel("vegetation.growing_season", "population_geography.population_support", "limits", "Season length affects catalogue crop yields."),
    *(
        _rel(f"agriculture.{category}", "population_geography.population_support", "aggregates",
             f"{label} potential contributes to the diversified reference food portfolio.")
        for category, label in (
            ("grain", "Grain"), ("pulses", "Pulse"), ("roots", "Root"),
            ("fruit", "Fruit"), ("managed_leafy_browse_forage", "Browse and forage"),
        )
    ),
    _rel("climate.temperature", "population_geography.settlement_suitability", "modulates", "Thermal habitability modifies settlement suitability."),
    _rel("geology.slope", "population_geography.settlement_suitability", "decreases", "Steeper terrain reduces workable terrain."),
    _rel("soil.waterlogging", "population_geography.settlement_suitability", "decreases", "Persistent wet ground contributes to the physical-hazard penalty."),
    _rel("population_geography.settlement_suitability", "population_geography.candidates", "modulates", "Suitability helps rank potential settlement sites."),
)

RELATIONS += (
    _rel("hydrology.surface_class", "sailing.valid_moves", "gates", "Only ocean cells and valid non-corner-cutting neighbours can be traversed."),
    _rel("climate.winds", "sailing.move_cost", "modulates", "East-west prevailing wind modifies directed move difficulty."),
    _rel("climate.wind_north", "sailing.move_cost", "modulates", "North-south prevailing wind modifies directed move difficulty."),
    _rel("resource_potential.sheltered_harbour", "sailing.access", "input", "Harbour opportunity is reported at coastal endpoints, separately from open-water cost."),
    _rel("sailing.valid_moves", "sailing.route", "gates", "Routes traverse valid ocean-cell moves."),
    _rel("sailing.move_cost", "sailing.route", "input", "Directional move difficulties are summed along candidate sea paths."),
    _rel("sailing.access", "sailing.route", "input", "Adjacent ocean cells provide route endpoints."),
    _rel("sailing.route", "population_geography.coastal_connections", "input", "Coastal candidates use the shared sailing layer for route feasibility and geometry."),
    _rel("hydrology.surface_class", "resource_potential.sheltered_harbour", "gates", "Coasts are land cells beside ocean; lake shores are not sea coasts."),
    _rel("hydrology.major_channel", "resource_potential.fishery", "input", "River fishing stocks follow the major-channel network."),
    _rel("hydrology.major_channel_width", "resource_potential.fishery", "increases", "Wider major reaches hold more fishable water area."),
    _rel("hydrology.major_channel", "resource_potential.aquatic_food_catch", "input", "River catch follows the major-channel network."),
    _rel("resource_potential.fishing_entitlements", "population_geography.population_support", "aggregates",
         "Entitled catch enters the diet after technology and post-harvest accounting."),
    _rel("resource_potential.aquatic_food_catch", "population_geography.population_support", "input",
         "Edible catch is retained for comparison against the previous food-equivalent proxy."),
    _rel("resource_potential.fuelwood", "population_geography.candidates", "modulates",
         "Fuelwood availability limits where population can concentrate."),
    _rel("population_geography.candidates", "network_development.clusters", "input", "Canonical candidate IDs bound cluster membership."),
    _rel("population_geography.connections", "network_development.clusters", "gates", "Canonical potential links gate local joins."),
    _rel("population_geography.connections", "network_development.exchange", "gates", "Eligible modes, directional hours, reliability, and capacity bound exchange paths."),
    _rel("population_geography.entitlements", "network_development.clusters", "aggregates", "Conserved assigned shares determine cluster support."),
    _rel("population_geography.entitlements", "network_development.exchange", "input", "The same source-cell shares weight resource opportunities."),
    _rel("population_geography.population_support", "network_development.centres", "limits", "Developed support cannot exceed source support."),
    _rel("resource_potential.network_opportunities", "network_development.exchange", "input", "Assigned source-cell potential forms resource contrast."),
    _rel("network_development.clusters", "network_development.exchange", "input", "Clusters provide markets and anchors."),
    _rel("network_development.exchange", "network_development.centres", "increases", "Selected exchange adds bounded next-round development."),
    _rel("network_development.exchange", "network_development.links", "increases", "Only selected paths add link use."),
    _rel("network_development.links", "network_development.exchange", "modulates", "Prior-round link use reduces bounded effective friction."),
    _rel("population_geography.candidates", "settlement_snapshot.settlements", "input", "Canonical candidate IDs and positions bound settlement sites."),
    _rel("population_geography.connections", "settlement_snapshot.settlements", "input", "Canonical connections provide service-link references."),
    _rel("population_geography.entitlements", "settlement_snapshot.settlements", "limits", "Conserved source shares bound accessible settlement population."),
    _rel("population_geography.population_support", "settlement_snapshot.settlements", "limits", "Reference food support sets the budget for the configured occupancy fraction."),
    _rel("network_development.centres", "settlement_snapshot.settlements", "modulates", "Continuous strength helps rank candidate sites without an intermediate selection gate."),
)

# Deliberately absent real-world feedbacks live beside implemented relations so
# the explorer can show the boundary of the model without implying that the
# generator executes them.  They are hidden unless the omissions overlay is on.
RELATIONS += (
    _rel(
        "vegetation.cover", "hydrology.runoff", "modulates",
        "Not implemented: vegetation cover does not alter runoff during initial generation.",
    ),
)


GATES = (
    CausalGate(
        "gate.major_river_thresholds", "AND",
        ("hydrology.accumulation", "hydrology.discharge"), "hydrology.rivers",
        "Each input is necessary; the implementation also requires the configured stream-order threshold.",
        "implemented", HYDROLOGY, ("tests.test_hydrology.HydrologyTests.test_rivers_do_not_cross_lake_interiors_and_are_pruned_by_order",),
    ),
    CausalGate(
        "gate.freshwater_source", "OR",
        ("hydrology.lakes", "hydrology.discharge"), "population_geography.freshwater_sources",
        "A lake is sufficient, or a river can qualify when discharge and perenniality thresholds are met.",
        "implemented", FRESHWATER_ACCESS, ("tests.test_population_geography.PopulationGeographyTests.test_freshwater_access_is_continuous_and_does_not_saturate_land",),
    ),
    CausalGate(
        "gate.no_vegetation_runoff_feedback", "NOT",
        ("vegetation.cover",), "hydrology.runoff",
        "Vegetation state is not read by the initial-generation runoff calculation.",
        "omitted", None, (),
    ),
)


MODIFIERS = (
    RelationModifier(
        "modifier.freshwater_source_perenniality", "hydrology.perenniality",
        _relation_id("hydrology.discharge", "population_geography.freshwater_sources", "increases"),
        "Multiplies the saturating discharge response by the bounded perenniality index.",
        {"type": "multiplicative", "parameters": {"factor_domain": [0.0, 1.0]}},
        FRESHWATER_ACCESS,
        ("tests.test_population_geography.PopulationGeographyTests.test_freshwater_access_is_continuous_and_does_not_saturate_land",),
    ),
    RelationModifier(
        "modifier.tectonic_effect_crust_pair", "tectonics.crust",
        _relation_id("tectonics.boundaries", "elevation.tectonic", "input"),
        "Selects which boundary landform contribution applies for the crust pairing.",
        # No behavioural test yet; the previously cited test only checked wording.
        {"type": "categorical mapping"}, ELEVATION,
    ),
)


def _samples(points: tuple[tuple[float, float], ...]) -> list[dict[str, float]]:
    return [{"x": x, "y": y} for x, y in points]


def _sampled(xs: tuple[float, ...], response) -> list[dict[str, float]]:
    """Display samples evaluated with the implementation's own response function."""
    return _samples(tuple((x, round(float(response(x)), 3)) for x in xs))


# Enrichment parameters are read from the default configuration and the stage
# constants, never copied, so the explorer's curves are the implemented ones.
_DEFAULTS = WorldConfig()
_GRAIN_TEMPERATURE = next(
    system for system in _DEFAULTS.agriculture.production_systems if system.id == "grain"
).temperature_response
_RUNOFF_COEFFICIENT = _DEFAULTS.hydrology.runoff_coefficient
_FRESHWATER_DISCHARGE_SCALE = _DEFAULTS.population_geography.freshwater_discharge_response_m3_s


RELATION_ENRICHMENTS: dict[str, dict] = {
    _relation_id("climate.temperature", "agriculture.temperature", "input"): {
        "function": {
            "type": "optimum",
            "parameters": {
                "representative_system": "grain",
                **{name: float(getattr(_GRAIN_TEMPERATURE, name)) for name in ("minimum", "optimum_low", "optimum_high", "maximum")},
                "parameter_path": "WorldConfig.agriculture.production_systems[grain].temperature_response",
            },
            "input_domain": [-5.0, 43.0], "output_domain": [0.0, 1.0], "unit": "°C → fraction",
            "display_samples": _sampled(
                (-5, 0, 6, 12, 24, 31, 38, 43), lambda x: trapezoid_suitability(float(x), _GRAIN_TEMPERATURE),
            ),
            "implementation_reference": {"module": "backend.agriculture", "symbol": "trapezoid_suitability", "path": "backend/agriculture.py"},
            "note": "Parameters shown are the implemented grain response; other production systems have their own configured trapezoids.",
        },
        "verification_status": "behaviorally_tested",
        "evidence_tests": ("tests.test_food_production_potential.FoodProductionPotentialTests.test_environmental_causes_have_the_documented_direction",),
    },
    _relation_id("climate.precipitation", "hydrology.runoff", "increases"): {
        "function": {
            "type": "linear", "parameters": {"coefficient": _RUNOFF_COEFFICIENT, "parameter_path": "WorldConfig.hydrology.runoff_coefficient"},
            "input_domain": [0.0, 1000.0], "output_domain": [0.0, 1000.0 * _RUNOFF_COEFFICIENT], "unit": "mm/year → mm/year",
            "display_samples": _sampled((0, 200, 400, 600, 800, 1000), lambda x: x * _RUNOFF_COEFFICIENT),
        },
        "verification_status": "behaviorally_tested",
        "evidence_tests": ("tests.test_hydrology.HydrologyTests.test_flow_conserves_runoff_at_ocean_outlets",),
    },
    _relation_id("hydrology.discharge", "population_geography.freshwater_sources", "increases"): {
        "function": {
            "type": "saturating", "parameters": {
                "equation": f"1 - exp(-discharge / {_FRESHWATER_DISCHARGE_SCALE:g})",
                "scale_m3_s": _FRESHWATER_DISCHARGE_SCALE,
                "parameter_path": "WorldConfig.population_geography.freshwater_discharge_response_m3_s",
                "minimum_discharge_m3_s": _FRESHWATER_SOURCE_MIN_DISCHARGE_M3_S,
            },
            "input_domain": [0.0, 120.0], "output_domain": [0.0, 1.0], "unit": "m³/s → fraction",
            "display_samples": _sampled(
                (0, 2, 10, 30, 60, 120), lambda x: 1 - np.exp(-x / _FRESHWATER_DISCHARGE_SCALE),
            ),
        },
        "modifier_ids": ("modifier.freshwater_source_perenniality",),
        "verification_status": "behaviorally_tested",
        "evidence_tests": ("tests.test_population_geography.PopulationGeographyTests.test_freshwater_access_is_continuous_and_does_not_saturate_land",),
    },
    _relation_id("geology.lithology", "geology.parent", "input"): {
        "function": {
            "type": "categorical mapping",
            "parameters": {"mapping": [
                {"when": "ocean", "result": "submerged_bedrock"},
                {"when": f"land, slope > {EXPOSED_BEDROCK_MIN_SLOPE_M_PER_KM:g} m/km", "result": "exposed_bedrock"},
                {"when": f"land, slope {COLLUVIUM_MIN_SLOPE_M_PER_KM:g}–{EXPOSED_BEDROCK_MIN_SLOPE_M_PER_KM:g} m/km", "result": "colluvium"},
                {"when": f"volcanic lithology, slope ≤ {COLLUVIUM_MIN_SLOPE_M_PER_KM:g} m/km", "result": "volcanic_deposit"},
                {"when": (
                    f"deposition index > {ALLUVIUM_MIN_DEPOSITION_INDEX:g}, slope < {ALLUVIUM_MAX_SLOPE_M_PER_KM:g} m/km, "
                    f"flow concentration > {ALLUVIUM_MIN_FLOW_CONCENTRATION:g}"
                ), "result": "alluvium"},
                {"when": "floodplain present", "result": "floodplain (override)"},
                {"when": "lake present", "result": "lacustrine_sediment (override)"},
            ]},
            "implementation_reference": {"module": "backend.surface_and_soil", "symbol": "_sediment_and_parent_material", "path": "backend/surface_and_soil.py"},
        },
        "verification_status": "behaviorally_tested",
        "evidence_tests": ("tests.test_geology.GeologyAndSoilTests.test_surface_material_does_not_invent_marine_sediment",),
    },
    _relation_id("vegetation.cover", "hydrology.runoff", "modulates"): {
        "implementation_status": "omitted", "verification_status": "reviewed",
        "causal_scope": "feedback omission", "limitations": ("No vegetation-to-runoff coupling is executed during initial generation.",),
        "function": {"type": "unavailable", "note": "Shown to make an absent real-world feedback explicit, not as an implemented causal claim."},
    },
}

for _factor in ("temperature", "growing_season", "moisture", "nutrients", "slope", "waterlogging", "salinity"):
    RELATION_ENRICHMENTS.setdefault(
        _relation_id(f"agriculture.{_factor}", "agriculture.grain", "limits"),
        {
            "function": {"type": "minimum/limiting factor", "parameters": {"aggregation": "minimum of all seven suitability factors"}},
            "verification_status": "behaviorally_tested",
            "evidence_tests": ("tests.test_carrying_capacity.CarryingCapacityTests.test_all_tied_environmental_factors_are_retained",),
        },
    )

for _source, _target, _role in (
    ("network_development.exchange", "network_development.centres", "increases"),
    ("network_development.exchange", "network_development.links", "increases"),
    ("network_development.links", "network_development.exchange", "modulates"),
):
    RELATION_ENRICHMENTS[_relation_id(_source, _target, _role)] = {
        "timing": {"calculation_order": "prior round to next round", "delay": "one model round",
                   "response_time": "bounded relaxation", "timescale": "equilibrium iterations, not historical years"},
        "causal_scope": "lagged regional feedback",
    }

RELATION_ENRICHMENTS[_relation_id("agriculture.grain", "population_geography.population_support", "aggregates")] = {
    "causal_scope": "aggregate",
    "summarized_mechanisms": tuple(
        _relation_id(f"agriculture.{factor}", "agriculture.grain", "limits")
        for factor in ("temperature", "growing_season", "moisture", "nutrients", "slope", "waterlogging", "salinity")
    ),
}


FEEDBACK_LOOPS = (
    {
        "id": "feedback.vegetation_runoff_omitted",
        "label": "Vegetation–runoff feedback",
        "node_ids": ("vegetation.cover", "hydrology.runoff"),
        "relation_ids": (_relation_id("vegetation.cover", "hydrology.runoff", "modulates"),),
        "classification": "unclassified",
        "timescales": ("seasonal", "years"),
        "implementation_status": "omitted",
        "description": "The generator calculates vegetation after hydrology and does not feed vegetation cover back into runoff, erosion, or climate.",
    },
)


# Layer field each node describes, as "<layer>.<field>", where it cannot be
# inferred from ``output_field`` (export columns are sometimes renamed).  None
# marks a node with no stored layer field of its own.
NODE_FIELD_REFS: dict[str, str | None] = {
    "geology.zone_catalogue": "bedrock.tectonic_zones",
    "geology.zone_distance": "bedrock.boundary_distance_km",
    "geology.geothermal_activity": "bedrock.geothermal_activity",
    "geology.lithology_catalogue": "bedrock.lithology_names",
    **{f"volcanism.{name}": f"volcanism.{name}" for name in
       ("volcanic_potential", "hydrothermal_potential", "hydrothermal_heat", "hydrothermal_recharge", "hydrothermal_circulation")},
    "volcanism.hydrothermal_complexes": "volcanism.hydrothermal_complexes",
    **{f"ecology.{name}": f"ecological_features.{name}" for name in
       ("giganticus_presence", "aeroraptor_presence", "stranding_likelihood",
        "lithothermes_eligible", "lithothermes_range", "lithothermes_presence",
        "glyptoryctes_presence", "lithothermes_predation_exposure")},
    "sailing.valid_moves": "sailing.ocean_mask",
    "sailing.move_cost": "sailing.move",
    "sailing.access": "sailing.coastal_access",
    "sailing.route": "sailing.route",
    "population_geography.candidates": "population_geography.candidates",
    "population_geography.connections": "population_geography.connections",
    "population_geography.entitlements": "population_geography.entitlements",
    "population_geography.population_support": "population_geography.support",
    "population_geography.settlement_suitability": "population_geography.support",
    "resource_potential.network_opportunities": "resource_potential.by_resource",
    "network_development.clusters": "network_development.clusters",
    "network_development.exchange": "network_development.exchanges",
    "network_development.centres": "network_development.centres",
    "network_development.links": "network_development.links",
    "settlement_snapshot.settlements": "settlement_snapshot.settlements",
    "tectonics.plates": "tectonics.plate_ids",
    "geology.provinces": "bedrock.province_index",
    "hydrology.lakes": "hydrology.lake_id",
    "soil.erosion_risk": "soil.erosion_risk",
    "soil.chemistry": "soil.ph",
    "soil.permeability": "soil.permeability_mm_h",
    "soil.drainage": "soil.drainage_code",
    "soil.salinity": "soil.salinity",
    "vegetation.moisture": "vegetation.moisture_availability",
    "vegetation.nutrients": "vegetation.nutrient_availability",
    "vegetation.fire": "vegetation.flammability",
    "agriculture.land_capability": "food.land_capability_fractions",
    "agriculture.shore_dry_area": "food.dry_land_fraction",
    # Suitability factors and yields are stored per production system.
    **{
        f"agriculture.{name}": "food.by_category"
        for name in (
            "temperature", "growing_season", "moisture", "nutrients", "slope", "waterlogging", "salinity",
            "grain", "pulses", "roots", "fruit", "managed_leafy_browse_forage",
        )
    },
    # Computed inside the land-capability partition and not stored.
    "agriculture.flood_overlap": None,
    # Resource opportunities are stored per resource id.
    **{f"resource_potential.{definition.id}": "resource_potential.by_resource" for definition in DEFAULT_RESOURCE_DEFINITIONS},
    "resource_potential.aquatic_food_catch": "resource_potential.aquatic_edible_food_kg_year",
    "resource_potential.fishing_entitlements": "resource_potential.fishing_entitlement_kg_year",
}

OMITTED_RELATION_IDS = frozenset(
    relation_id for relation_id, enrichment in RELATION_ENRICHMENTS.items()
    if enrichment.get("implementation_status") == "omitted"
)


def node_field_ref(node: ModelNode, owners: dict[str, str]) -> str | None:
    """The layer field a node describes, restricted to layers its own subsystem produces."""
    if node.id in NODE_FIELD_REFS:
        return NODE_FIELD_REFS[node.id]
    if node.output_field is None:
        return None
    for layer, cls in LAYER_CLASSES.items():
        if owners.get(layer) == node.subsystem and node.output_field in {item.name for item in fields(cls)}:
            return f"{layer}.{node.output_field}"
    return None


def _resource_formula_relations() -> tuple[ModelRelation, ...]:
    """Each resource's inputs, derived from its declared formula rather than listed by hand.

    A term's signal names the layer fields it reads; each field credits the one
    atlas node that describes it (or the signal's ``atlas_sources`` where one
    field backs several nodes).  A lone multiplier in a product is a gate.
    Pairs already described by a hand-written relation are left to it.
    """
    owners = layer_owner(all_stage_contracts())
    nodes_by_ref: dict[str, list[str]] = {}
    for node in NODES:
        ref = node_field_ref(node, owners)
        if ref is not None:
            nodes_by_ref.setdefault(ref, []).append(node.id)
    described = {(relation.source, relation.target) for relation in RELATIONS}
    uses: dict[tuple[str, str], dict[str, list[str]]] = {}
    for resource_id, formula in _RESOURCE_FORMULAS.items():
        target = f"resource_potential.{resource_id}"
        for factor in formula.factors:
            gate = len(formula.factors) > 1 and not factor.offset and len(factor.terms) == 1
            for term in factor.terms:
                signal = SIGNALS_BY_ID[term.signal]
                sources = signal.atlas_sources or tuple(
                    nodes_by_ref[ref][0] for ref in signal_reads(signal) if len(nodes_by_ref.get(ref, ())) == 1
                )
                weight = "gate" if gate else f"{'−' if term.weight < 0 else '+'}{abs(term.weight):g}"
                for source in dict.fromkeys(sources):
                    if (source, target) in described or source == target:
                        continue
                    entry = uses.setdefault((source, target), {"gates": [], "input": []})
                    entry["gates" if gate else "input"].append(f"{signal.label} ({weight})")
    relations = []
    for (source, target), entry in uses.items():
        role: RelationKind = "gates" if entry["gates"] and not entry["input"] else "input"
        signals = "; ".join(dict.fromkeys(entry["gates"] + entry["input"]))
        relations.append(_rel(source, target, role, f"Enters the declared formula through: {signals}."))
    return tuple(relations)


RELATIONS += tuple(
    _rel(source, target, "input", description)
    for source, target, description in (
        ("climate.seasonal_rain", "hydrology.runoff", "Seasonal rainfall drives seasonal runoff."),
        ("climate.seasonal_rain", "soil.water_capacity", "Seasonal rainfall enters the soil water balance."),
        ("climate.seasonal_rain", "vegetation.moisture", "Seasonal rainfall constrains plant moisture."),
        ("climate.seasonal_rain", "population_geography.settlement_suitability", "Seasonal rainfall enters reliability estimates."),
        ("climate.seasonal_rain", "ecology.giganticus_presence", "The driest season limits hydration opportunity."),
        ("climate.moisture", "ecology.giganticus_presence", "Moisture carried in the atmosphere contributes to hydration opportunity."),
        ("climate.continentality", "ecology.giganticus_presence", "Maritime influence contributes to suitable moist settings."),
        ("climate.temperature", "ecology.giganticus_presence", "Very cold and very hot settings limit giant occurrence."),
        ("hydrology.floodplain_extent", "ecology.giganticus_presence", "Wet lowlands contribute to hydration settings."),
        ("hydrology.surface_class", "ecology.giganticus_presence", "Land and coastal water bound the modeled habitat."),
        ("vegetation.cover", "ecology.giganticus_presence", "Wooded slopes contribute to the cloud-forest proxy."),
        ("geology.slope", "ecology.giganticus_presence", "Relief contributes to the wooded-slope proxy."),
        ("climate.temperature", "ecology.aeroraptor_presence", "Warmth contributes to the thermal-uplift proxy."),
        ("geology.slope", "ecology.aeroraptor_presence", "Rugged terrain supports nesting and uplift opportunity."),
        ("vegetation.cover", "ecology.aeroraptor_presence", "Open ground contributes to hunting opportunity."),
        ("ecology.giganticus_presence", "ecology.stranding_likelihood", "Potential strandings follow nearby giant occurrence."),
    )
)
RELATIONS += tuple(_rel(source, target, "input", description) for source, target, description in (
    ("geology.zones", "volcanism.volcanic_potential", "Arc and rift activity permits recent-capable magmatism."),
    ("geology.zone_catalogue", "volcanism.volcanic_potential", "Zone settings and activity classify eligible systems."),
    ("geology.zone_distance", "volcanism.volcanic_potential", "Distance restricts the candidate corridor."),
    ("geology.lithology_catalogue", "volcanism.volcanic_potential", "Rock classes identify volcanic material."),
    ("geology.lithology", "volcanism.volcanic_potential", "Volcanic bedrock strengthens a candidate setting."),
    ("elevation.final", "volcanism.volcanic_potential", "Elevation selects land and shallow sea settings."),
    ("hydrology.surface_class", "volcanism.hydrothermal_potential", "Surface complexes require land."),
    ("geology.geothermal_activity", "volcanism.hydrothermal_potential", "Tectonic heat supports deep circulation."),
    ("climate.precipitation", "volcanism.hydrothermal_recharge", "Rainfall contributes to the recharge proxy."),
    ("hydrology.runoff", "volcanism.hydrothermal_recharge", "Local and nearby runoff contributes to the recharge proxy."),
    ("geology.fractures", "volcanism.hydrothermal_circulation", "Fractured bedrock provides a circulation proxy."),
    ("volcanism.volcanic_potential", "volcanism.hydrothermal_potential", "Magmatic heat can support a thermal-water district."),
    ("volcanism.hydrothermal_recharge", "volcanism.hydrothermal_potential", "Water supply is required."),
    ("volcanism.hydrothermal_circulation", "volcanism.hydrothermal_potential", "Circulation is required."),
))
RELATIONS += tuple(_rel(source, target, "input", description) for source, target, description in (
    ("volcanism.hydrothermal_complexes", "ecology.lithothermes_eligible", "Named hydrothermal complexes provide the candidate sites."),
    ("vegetation.productivity", "ecology.lithothermes_eligible", "Surrounding plant productivity screens potential organic material."),
    ("ecology.lithothermes_eligible", "ecology.lithothermes_range", "A seeded connected-land range restricts eligible sites."),
    ("ecology.lithothermes_range", "ecology.lithothermes_presence", "Sparse deterministic draws select possible colonies inside the range."),
    ("ecology.lithothermes_presence", "ecology.glyptoryctes_presence", "Selected colonies provide insect prey near productive vegetation."),
    ("ecology.lithothermes_presence", "ecology.lithothermes_predation_exposure", "Selected colonies provide possible prey exposure."),
    ("ecology.aeroraptor_presence", "ecology.lithothermes_predation_exposure", "Aerial predator opportunity overlaps exposed colonies."),
))
RELATIONS += tuple(_rel(source, "resource_potential.copper", "input", description) for source, description in (
    ("geology.zone_catalogue", "Tectonic setting informs the mineral association proxy."),
    ("geology.zone_distance", "Nearby tectonic zones inform mineral opportunity."),
    ("geology.geothermal_activity", "Geothermal activity informs the copper proxy."),
    ("geology.lithology_catalogue", "Rock classes interpret the lithology field."),
))
RELATIONS += _resource_formula_relations()


@dataclass(frozen=True)
class AtlasContractCheck:
    """Result of comparing the atlas with the stage contracts."""
    errors: tuple[str, ...]
    field_refs: dict[str, str | None]
    verified_relation_ids: frozenset[str]
    gaps: frozenset[tuple[str, str, str | None]]
    subsystem_relations: tuple[tuple[str, str], ...]
    coverage_by_stage: dict[str, dict[str, int]]


@lru_cache(maxsize=1)
def check_atlas_against_contracts() -> AtlasContractCheck:
    """Node placement and cross-subsystem relations must match the declared stage reads.

    Errors are contradictions: a node placed in a subsystem that does not
    produce its field, or a relation into a stage that does not read its
    source.  Gaps are reads the atlas does not describe yet; they are tracked
    in ``backend.atlas_gaps`` so the list can only shrink.
    """
    contracts = all_stage_contracts()
    owners = layer_owner(contracts)
    nodes = {node.id: node for node in NODES}
    refs = {node.id: node_field_ref(node, owners) for node in NODES}
    errors: list[str] = []
    for node in NODES:
        ref = refs[node.id]
        if ref is None:
            continue
        if not is_valid_field_ref(ref):
            errors.append(f"{node.id} names unknown layer field {ref}")
        elif owners[ref.partition(".")[0]] != node.subsystem:
            errors.append(f"{node.id} is placed in {node.subsystem}, but {ref} is produced by {owners[ref.partition('.')[0]]}")
    verified: set[str] = set()
    covered: dict[str, set[str]] = {stage_id: set() for stage_id in contracts}
    for relation in RELATIONS:
        source, target = nodes[relation.source], nodes[relation.target]
        if relation.id in OMITTED_RELATION_IDS or source.subsystem == target.subsystem:
            continue
        ref = refs[source.id]
        contract = contracts.get(target.subsystem)
        if ref is None:
            errors.append(f"{relation.id}: source {source.id} has no layer field, so this cross-subsystem relation cannot be checked")
        elif contract is None or ref not in contract.reads:
            errors.append(f"{relation.id}: {target.subsystem} does not read {ref} (stale relation)")
        else:
            verified.add(relation.id)
            covered[target.subsystem].add(ref)
    modelled = {ref for ref in refs.values() if ref}
    gaps: set[tuple[str, str, str | None]] = set()
    coverage: dict[str, dict[str, int]] = {}
    for contract in contracts.values():
        if contract.is_evaluator:
            gaps.add(("evaluator_not_in_atlas", contract.stage_id, None))
            coverage[contract.stage_id] = {"declared_reads": len(contract.reads), "atlas_covered_reads": 0}
            continue
        undeclared = [ref for ref in contract.reads if ref not in covered[contract.stage_id] and ref in modelled]
        unmodelled = [ref for ref in contract.reads if ref not in modelled]
        gaps.update(("undeclared_input", contract.stage_id, ref) for ref in undeclared)
        gaps.update(("unmodelled_input", contract.stage_id, ref) for ref in unmodelled)
        coverage[contract.stage_id] = {
            "declared_reads": len(contract.reads),
            "atlas_covered_reads": len(covered[contract.stage_id]),
            "undeclared_inputs": len(undeclared),
            "unmodelled_inputs": len(unmodelled),
        }
    order = {stage_id: index for index, stage_id in enumerate(contracts)}
    edges = sorted(
        {
            (owners[ref.partition(".")[0]], contract.stage_id)
            for contract in contracts.values() if not contract.is_evaluator
            for ref in contract.reads
        },
        key=lambda edge: (order[edge[1]], order[edge[0]]),
    )
    return AtlasContractCheck(
        tuple(errors), refs, frozenset(verified), frozenset(gaps), tuple(edges), coverage,
    )


def evidence_test_exists(test_path: str) -> bool:
    """Whether ``tests.module.Class.method`` names a real test."""
    module_path, class_name, method_name = test_path.rsplit(".", 2)
    try:
        return hasattr(getattr(importlib.import_module(module_path), class_name), method_name)
    except (ImportError, AttributeError):
        return False


def _evidence_status(tests: tuple[str, ...]) -> bool:
    return bool(tests) and all(evidence_test_exists(test) for test in tests)


def _contract_source(stage_id: str) -> SourceRef:
    source = all_stage_contracts()[stage_id].source
    module, _, symbol = source.rpartition(".")
    return SourceRef(module, symbol, module.replace(".", "/") + ".py")


def validate_atlas(exported_fields: set[str] | None = None) -> None:
    subsystem_ids = {item.id for item in SUBSYSTEMS}
    node_ids = {node.id for node in NODES}
    relation_ids = {relation.id for relation in RELATIONS}
    if (
        len(subsystem_ids) != len(SUBSYSTEMS)
        or len(node_ids) != len(NODES)
        or len(relation_ids) != len(RELATIONS)
    ):
        raise ValueError("Model atlas IDs must be unique")
    for node in NODES:
        if node.subsystem not in subsystem_ids:
            raise ValueError(f"Unknown subsystem for {node.id}: {node.subsystem}")
        module = importlib.import_module(node.source.module)
        if not hasattr(module, node.source.symbol):
            raise ValueError(f"Missing source symbol for {node.id}: {node.source.module}.{node.source.symbol}")
        if exported_fields is not None and node.output_field is not None:
            if node.output_field not in exported_fields:
                raise ValueError(f"Missing exported field for {node.id}: {node.output_field}")
    for relation in RELATIONS:
        if relation.source not in node_ids or relation.target not in node_ids:
            raise ValueError(f"Unknown node in relation {relation.source} -> {relation.target}")
        enrichment = RELATION_ENRICHMENTS.get(relation.id, {})
        function = enrichment.get("function")
        if function and function.get("type") == "optimum":
            required = {"minimum", "optimum_low", "optimum_high", "maximum"}
            if not required.issubset(function.get("parameters", {})):
                raise ValueError(f"Optimum response is missing parameters: {relation.id}")
        if function and function.get("type") == "categorical mapping":
            mapping = function.get("parameters", {}).get("mapping")
            if not isinstance(mapping, list) or not mapping:
                raise ValueError(f"Categorical mapping is empty: {relation.id}")
        if enrichment.get("verification_status") == "behaviorally_tested" and not enrichment.get("evidence_tests"):
            raise ValueError(f"Behaviorally tested relation lacks evidence: {relation.id}")
        for mechanism_id in enrichment.get("summarized_mechanisms", ()):
            if mechanism_id not in relation_ids:
                raise ValueError(f"Unknown summarized mechanism for {relation.id}: {mechanism_id}")
    gate_ids = {gate.id for gate in GATES}
    modifier_ids = {modifier.id for modifier in MODIFIERS}
    if len(gate_ids) != len(GATES) or len(modifier_ids) != len(MODIFIERS):
        raise ValueError("Gate and modifier IDs must be unique")
    for gate in GATES:
        if gate.target_id not in node_ids or any(item not in node_ids for item in gate.inputs):
            raise ValueError(f"Unknown node in gate {gate.id}")
        if gate.implementation_status == "implemented" and gate.implementation_reference is None:
            raise ValueError(f"Implemented gate lacks evidence: {gate.id}")
    for modifier in MODIFIERS:
        if modifier.variable_id not in node_ids or modifier.relation_id not in relation_ids:
            raise ValueError(f"Unknown target in modifier {modifier.id}")
    errors = check_atlas_against_contracts().errors
    if errors:
        raise ValueError("Model atlas contradicts the stage contracts:\n  " + "\n  ".join(errors))


def _source_dict(source: SourceRef) -> dict:
    data = asdict(source)
    module = importlib.import_module(source.module)
    symbol = getattr(module, source.symbol)
    lines, start = inspect.getsourcelines(symbol)
    data["start_line"] = start
    data["end_line"] = start + len(lines) - 1
    return data


def _semantic_type(node: ModelNode) -> str:
    if node.kind == "classification":
        return "categorical variable"
    if node.kind == "entity":
        return "entity"
    if node.kind == "process":
        return "process"
    if node.kind == "input":
        return "continuous variable" if node.unit else "discrete or ordinal variable"
    if node.output_field and any(token in node.output_field for token in ("code", "class", "type", "id")):
        return "categorical variable"
    if any(token in node.id for token in ("discharge", "runoff", "sediment")):
        return "flow"
    if (
        any(token in node.id for token in ("potential", "support"))
        or node.subsystem == "resource_potential"
        or node.id in {
            "agriculture.grain", "agriculture.pulses", "agriculture.roots",
            "agriculture.fruit", "agriculture.managed_leafy_browse_forage",
        }
    ):
        return "potential/capacity"
    return "continuous variable"


def _potential_interpretation(node: ModelNode) -> str | None:
    if node.subsystem == "resource_potential":
        return "Natural opportunity only; not a discovered reserve, extraction, or production value."
    if node.subsystem == "agriculture":
        if node.id in {
            "agriculture.grain", "agriculture.pulses", "agriculture.roots",
            "agriculture.fruit", "agriculture.managed_leafy_browse_forage",
        }:
            return "Food-production potential; not allocated production or consumed food."
        return "A response factor used to estimate potential yield; not realized production."
    if node.id == "population_geography.population_support":
        return "Support capacity; not realized population or settlement."
    if node.subsystem == "vegetation":
        return "Potential vegetation; not observed land cover."
    return None


def _node_dict(node: ModelNode, check: AtlasContractCheck) -> dict:
    source = _source_dict(node.source)
    field_ref = check.field_refs[node.id]
    return {
        **asdict(node),
        "name": node.label,
        "description": node.real_world_analogue,
        "semantic_type": _semantic_type(node),
        "parent_id": None,
        "abstraction_level": "variable or mechanism",
        "domain": {"kind": "field" if node.output_field else "model concept", "unit": node.unit},
        "possible_values": None,
        # A node with a layer field is placed in the subsystem that produces it
        # (checked); concept nodes have neither a stored nor an exported value.
        "implementation_status": "implemented" if field_ref or node.output_field else "concept",
        "verification_status": "contract_verified" if field_ref else "unverified",
        "field_ref": field_ref,
        "implementation_references": [source],
        "output_fields": [node.output_field] if node.output_field else [],
        "potential_interpretation": _potential_interpretation(node),
        "aliases": [],
        "limitations": list(node.limitations),
        "source": source,
    }


def _relation_dict(relation: ModelRelation, nodes_by_id: dict[str, ModelNode], check: AtlasContractCheck) -> dict:
    enrichment = RELATION_ENRICHMENTS.get(relation.id, {})
    target = nodes_by_id[relation.target]
    tested = enrichment.get("verification_status") == "behaviorally_tested" and _evidence_status(
        tuple(enrichment.get("evidence_tests", ()))
    )
    if relation.id in OMITTED_RELATION_IDS:
        status, verification, reference = "omitted", enrichment.get("verification_status", "reviewed"), None
    elif relation.id in check.verified_relation_ids:
        # Cross-subsystem: the target stage's contract declares, and the tracer confirms, this read.
        status = "implemented"
        verification = "behaviorally_tested" if tested else "contract_verified"
        reference = _source_dict(_contract_source(target.subsystem))
    else:
        # Within one stage: stage contracts cannot see which helper computes what.
        status = "declared"
        verification = "behaviorally_tested" if tested else "unverified"
        reference = _source_dict(target.source)
    sign = "positive" if relation.role == "increases" else "negative" if relation.role == "decreases" else "none"
    return {
        "id": relation.id,
        "source": relation.source,
        "target": relation.target,
        "source_id": relation.source,
        "target_id": relation.target,
        "role": relation.role,
        "relation_type": relation.role,
        "sign": enrichment.get("sign", sign),
        "function": enrichment.get("function", {"type": "custom", "note": "Inspect the linked implementation for the exact response."}),
        "conditions": list(enrichment.get("conditions", ())),
        "modifier_ids": list(enrichment.get("modifier_ids", ())),
        "uncertainty": enrichment.get("uncertainty", {"execution": "deterministic", "event_probability": None, "distribution": None}),
        "timing": enrichment.get("timing", {"calculation_order": "staged generation pipeline", "delay": None, "response_time": None, "timescale": "unspecified"}),
        "causal_scope": enrichment.get("causal_scope", "aggregate" if relation.role == "aggregates" else "direct"),
        "abstraction_level": enrichment.get("abstraction_level", "mechanism"),
        "summarized_mechanisms": list(enrichment.get("summarized_mechanisms", ())),
        "implementation_status": status,
        "verification_status": verification,
        "implementation_references": [reference] if reference else [],
        "evidence_tests": list(enrichment.get("evidence_tests", ())),
        "description": relation.description,
        "rationale": enrichment.get("rationale", relation.description),
        "limitations": list(enrichment.get("limitations", ())),
    }


def _gate_dict(gate: CausalGate) -> dict:
    return {
        "id": gate.id,
        "gate_type": gate.gate_type,
        "inputs": list(gate.inputs),
        "target_id": gate.target_id,
        "condition_semantics": gate.condition_semantics,
        "implementation_status": gate.implementation_status,
        "verification_status": "behaviorally_tested" if _evidence_status(gate.evidence_tests) else "reviewed",
        "implementation_references": [_source_dict(gate.implementation_reference)] if gate.implementation_reference else [],
        "evidence_tests": list(gate.evidence_tests),
    }


def _modifier_dict(modifier: RelationModifier) -> dict:
    return {
        "id": modifier.id,
        "variable_id": modifier.variable_id,
        "relation_id": modifier.relation_id,
        "effect": modifier.effect,
        "function": modifier.function,
        "implementation_references": [_source_dict(modifier.implementation_reference)],
        "evidence_tests": list(modifier.evidence_tests),
        "implementation_status": "implemented",
        "verification_status": "behaviorally_tested" if _evidence_status(modifier.evidence_tests) else "unverified",
    }


def atlas_to_dict(exported_fields: set[str] | None = None) -> dict:
    validate_atlas(exported_fields)
    check = check_atlas_against_contracts()
    nodes_by_id = {node.id: node for node in NODES}
    relations = [_relation_dict(relation, nodes_by_id, check) for relation in RELATIONS]
    return {
        "schema_version": "1.0.0",
        "version": "1.0.0",
        "title": "Lithosphere abstract causal model",
        "description": "World-independent causal claims exported from the simulation implementation.",
        "subsystems": [{**asdict(item), "source": _source_dict(item.source)} for item in SUBSYSTEMS],
        "subsystem_relations": [list(edge) for edge in check.subsystem_relations],
        "nodes": [_node_dict(node, check) for node in NODES],
        "relations": relations,
        "gates": [_gate_dict(gate) for gate in GATES],
        "modifiers": [_modifier_dict(modifier) for modifier in MODIFIERS],
        "feedback_loops": [
            {**item, "node_ids": list(item["node_ids"]), "relation_ids": list(item["relation_ids"]), "timescales": list(item["timescales"])}
            for item in FEEDBACK_LOOPS
        ],
        "coverage": {
            "migration_stage": "contract_checked",
            "claims_are_world_independent": True,
            "world_overlay_required": False,
            "notes": (
                "Cross-subsystem relations are checked against each stage's declared and traced reads; "
                "relations within one stage are declared but not yet verifiable. Known gaps are reads "
                "the atlas does not describe yet."
            ),
            "stages": check.coverage_by_stage,
            "relations_by_verification": {
                status: sum(1 for relation in relations if relation["verification_status"] == status)
                for status in sorted({relation["verification_status"] for relation in relations})
            },
            "known_gaps": [list(gap) for gap in sorted(check.gaps, key=lambda gap: (gap[1], gap[0], gap[2] or ""))],
        },
    }
