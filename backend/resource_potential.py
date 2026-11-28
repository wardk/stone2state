"""Deterministic natural resource opportunities, never realized production.

The mineral associations in this module are deliberately provisional
worldbuilding heuristics.  They use the project's coarse geology and shared
natural layers; they are not reserve estimates or predictive economic geology.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Mapping

import numpy as np

from .randomness import derive_seed
from .surface_classes import SURFACE_LAND, SURFACE_OCEAN
from .generation_result import StageContract, timed_generation

if TYPE_CHECKING:
    from .ecological_features import EcologicalFeaturesLayer
    from .world import (
        BedrockLayer, ClimateLayer, ElevationLayer, FoodProductionPotentialLayer,
        HydrologyLayer, SoilLayer, SurfaceLayer, VegetationLayer,
        AgricultureConfig, FishingConfig, HydrologyConfig, LandscapeFoundationConfig,
        SurfaceAndSoilConfig, VegetationConfig,
    )
    from .topology import CylindricalTopology


@dataclass(frozen=True)
class ResourceNormalization:
    """Upstream reference scales used to normalize physical resource inputs."""

    maximum_soil_depth_m: float
    maximum_productivity_kg_m2_year: float
    floodplain_maximum_fraction: float
    maximum_geologic_age_myr: float
    reference_yields_kg_per_ha_year: Mapping[str, float]


RESOURCE_OMISSIONS = (
    "discovery, prospecting, reserve certainty, depletion, and ownership",
    "technology, labour, capital, infrastructure, markets, demand, and security",
    "groundwater, springs, detailed stratigraphy, basin history, and explicit hydrothermal systems",
    "survey-scale deposits, harbour inlets, mountain passes, seams, placers, and outcrops",
)


@dataclass(frozen=True)
class ResourceDefinition:
    id: str
    name: str
    family: str
    spatial_domain: str
    interpretation: str
    important_omissions: tuple[str, ...]
    value_kind: str = "composite natural opportunity"

    def validate(self) -> None:
        if not self.id or not self.name or not self.family:
            raise ValueError("resource definition identities cannot be empty")
        if self.spatial_domain not in {"terrestrial", "inland", "aquatic_access", "coastal", "all"}:
            raise ValueError(f"unknown resource spatial domain {self.spatial_domain!r}")


def _definition(
    id: str, name: str, family: str,
    interpretation: str, domain: str = "terrestrial", value_kind: str = "composite natural opportunity",
) -> ResourceDefinition:
    return ResourceDefinition(
        id, name, family, domain, interpretation,
        ("fine local geology or ecology", "economic, social, technological, and constructed access"),
        value_kind,
    )


DEFAULT_RESOURCE_DEFINITIONS = (
    _definition("iron", "Iron", "metals_and_fuels", "Widespread iron-bearing material with locally stronger districts."),
    _definition("coal", "Coal", "metals_and_fuels", "Broad coal-forming geological opportunity, not a proven seam."),
    _definition("copper", "Copper", "metals_and_fuels", "Copper mineralization opportunity in magmatic and active settings."),
    _definition("tin", "Tin", "metals_and_fuels", "Rare felsic-intrusive-associated tin opportunity."),
    _definition("lead_zinc", "Lead and zinc", "metals_and_fuels", "Combined lead/zinc opportunity in carbonate, sedimentary, and deformed settings."),
    _definition("precious_metals", "Precious metals", "metals_and_fuels", "Rare lode and placer-style precious-metal opportunity."),
    _definition("peat", "Peat", "metals_and_fuels", "Potential accumulated wetland organic material."),
    _definition("salt", "Salt", "industrial_minerals", "Combined inland, geological-proxy, and coastal salt opportunity."),
    _definition("lime_material", "Limestone / lime material", "industrial_minerals", "Carbonate-rich material suitable for lime or limestone uses."),
    _definition("building_stone", "Building stone", "industrial_minerals", "Broad structural or dressed-stone opportunity."),
    _definition("ordinary_clay", "Ordinary clay", "industrial_minerals", "Common workable clay material."),
    _definition("ceramic_clay", "Ceramic-quality clay", "industrial_minerals", "More selective clay opportunity for ceramic uses."),
    _definition("refractory_clay", "Refractory clay", "industrial_minerals", "Rare heat-resistant clay proxy."),
    _definition("construction_sand", "Construction sand", "industrial_minerals", "Unconsolidated sand suitable for construction aggregate."),
    _definition("glass_silica", "Glassmaking silica", "industrial_minerals", "High-silica sand or rock opportunity."),
    _definition("gypsum", "Gypsum", "industrial_minerals", "Provisional evaporite-associated gypsum opportunity."),
    _definition("construction_timber", "Construction timber", "biological_materials", "Naturally standing woody material suited to general construction."),
    _definition("large_straight_timber", "Large straight timber", "biological_materials", "More selective opportunity for large structural timbers."),
    _definition("fuelwood", "Fuelwood", "biological_materials", "Broad naturally available woody fuel feedstock."),
    _definition("charcoal_feedstock", "Charcoal feedstock", "biological_materials", "Feedstock opportunity only; charcoal production is not instantiated."),
    _definition("regrowth", "Woodland regrowth", "biological_materials", "Capacity of woody vegetation to recover under suitable conditions."),
    _definition("tannins", "Tannins", "biological_materials", "Broad bark- and shrub-derived tannin opportunity."),
    _definition("resin_pitch_tar", "Resin, pitch and tar", "biological_materials", "Resinous woodland feedstock opportunity."),
    _definition("fibre_crop", "Fibre-crop suitability", "biological_materials", "Environmental suitability for cultivated fibre plants; no land is allocated."),
    _definition("dye", "Broad dye potential", "biological_materials", "Broad plant-derived dye-material opportunity."),
    _definition("giant_pulp", "Giant pulp", "biological_materials", "Relative availability of naturally deposited algal pulp for collection; no fertilizer application or crop-yield gain is assumed."),
    _definition("shed_keratin", "Shed keratin", "biological_materials", "Relative collection opportunity for naturally shed giant shell plates; not manufactured goods."),
    _definition("carcass_salvage", "Carcass salvage", "biological_materials", "Relative opportunity for occasional giant strandings supplying oils, hide and shell material; not a carcass inventory."),
    _definition("abandoned_tower_aggregate", "Abandoned tower aggregate", "industrial_minerals", "Possible naturally abandoned Lithothermes tower rubble; not fresh hydraulic cement."),
    _definition("shed_lithothermes_plates", "Shed Lithothermes plates", "biological_materials", "Collection opportunity for naturally shed exoskeleton plates at possible colonies."),
    _definition("spent_cocoon_fibre", "Spent cocoon fibre", "biological_materials", "Sparse collection opportunity for discarded or abandoned cocoons, not active brood harvest."),
    _definition("freshwater_reliability", "Freshwater reliability", "water_and_aquatic", "Reliable surface-water access; groundwater and springs are omitted.", "inland"),
    _definition("water_power", "Water-power potential", "water_and_aquatic", "Plausible naturally usable water-power sites, not installed mills.", "inland"),
    _definition("navigability", "Navigability", "water_and_aquatic", "Continuous natural navigation opportunity, not a maintained waterway.", "inland"),
    _definition("fishery", "Fishery potential", "water_and_aquatic", "Access to existing conserved aquatic habitat production.", "aquatic_access", "sustainable opportunity"),
    _definition("shellfish_coastal", "Shellfish and coastal gathering", "water_and_aquatic", "Near-shore and estuarine gathering opportunity.", "coastal"),
    _definition("arable", "Arable suitability", "land_opportunity", "Summary of existing arable land capability and food potential."),
    _definition("pasture", "Pasture suitability", "land_opportunity", "Grazing opportunity tolerant of rougher and drier terrain."),
    _definition("meadow_hay", "Meadow and hay", "land_opportunity", "Productive, seasonally workable fodder ground."),
    _definition("orchard", "Orchard suitability", "land_opportunity", "Summary of existing orchard capability and fruit yield response."),
    _definition("perennial_crop", "Perennial / vineyard-like crops", "land_opportunity", "Broad perennial-crop suitability without crop allocation."),
    _definition("irrigation", "Irrigation potential", "land_opportunity", "Naturally available water and feasible terrain, not canals or rights."),
    _definition("sheltered_harbour", "Sheltered harbour", "transport_opportunity", "Regional harbour opportunity at coarse grid scale.", "coastal"),
    _definition("estuarine_access", "Estuarine access", "transport_opportunity", "Regional access afforded by a river mouth and estuary.", "coastal"),
    _definition("mountain_pass", "Mountain-pass potential", "transport_opportunity", "Coarse regional pass opportunity requiring later local refinement."),
)


@dataclass(frozen=True)
class ResourcePotentialConfig:
    package_id: str = "resource-potential.provisional"
    version: str = "1.2.0"
    calibration_status: str = "provisional"
    regional_scale_cells: int = 12
    regional_variation_strength: float = 0.28
    exceptional_formation_rate_per_province: float = 0.18
    exceptional_min_radius_cells: float = 1.5
    exceptional_max_radius_cells: float = 5.0
    definitions: tuple[ResourceDefinition, ...] = field(default_factory=lambda: DEFAULT_RESOURCE_DEFINITIONS)
    # Only knobs that move population-geography outcomes are configurable
    # (fuelwood, navigability, sheltered harbour); the rest are frozen module
    # constants or stay inline in generate_resource_potentials.
    # Shared physical scales.
    discharge_ramp_low_m3_s: float = 2.0
    discharge_ramp_high_m3_s: float = 600.0
    channel_gradient_ramp_low_m_per_km: float = 1.0
    channel_gradient_ramp_high_m_per_km: float = 35.0
    flow_seasonality_divisor: float = 4.0
    biomass_ramp_kg_m2: float = 16.0
    # Navigability = discharge * (base + perennial + steady flow) * (1 - gradient penalty),
    # plus lake and estuary bonuses frozen as module constants.
    navigability_base: float = 0.28
    navigability_perennial_weight: float = 0.47
    navigability_steady_flow_weight: float = 0.25
    navigability_gradient_penalty: float = 0.78
    harbour_shelter_weight: float = 0.28
    harbour_low_relief_weight: float = 0.24
    harbour_navigability_weight: float = 0.20
    harbour_relief_ramp_low_m: float = 100.0
    harbour_relief_ramp_high_m: float = 900.0
    # Woody cover = tree + shrub weight * shrub; also feeds regrowth and charcoal.
    woody_shrub_weight: float = 0.55
    fuelwood_base: float = 0.25
    fuelwood_biomass_weight: float = 0.38
    fuelwood_productivity_weight: float = 0.37

    def validate(self) -> None:
        if not self.package_id or not self.version:
            raise ValueError("resource-potential package identities cannot be empty")
        if self.calibration_status != "provisional":
            raise ValueError("resource-potential calibration_status must remain 'provisional'")
        if self.regional_scale_cells < 2:
            raise ValueError("resource regional scale must be at least two cells")
        if not 0 <= self.regional_variation_strength <= 1:
            raise ValueError("resource regional variation strength must be in [0, 1]")
        if not 0 <= self.exceptional_formation_rate_per_province <= 1:
            raise ValueError("exceptional formation rate must be in [0, 1]")
        if not 0 < self.exceptional_min_radius_cells <= self.exceptional_max_radius_cells:
            raise ValueError("exceptional formation radii must be positive and ordered")
        positive = {
            "discharge_ramp_low_m3_s": self.discharge_ramp_low_m3_s,
            "channel_gradient_ramp_high_m_per_km": self.channel_gradient_ramp_high_m_per_km,
            "flow_seasonality_divisor": self.flow_seasonality_divisor,
            "biomass_ramp_kg_m2": self.biomass_ramp_kg_m2,
            "harbour_relief_ramp_high_m": self.harbour_relief_ramp_high_m,
        }
        if any(not np.isfinite(value) or value <= 0 for value in positive.values()):
            raise ValueError("resource-potential physical scales must be positive and finite")
        for low, high, name in (
            (self.discharge_ramp_low_m3_s, self.discharge_ramp_high_m3_s, "discharge"),
            (self.channel_gradient_ramp_low_m_per_km, self.channel_gradient_ramp_high_m_per_km, "channel gradient"),
            (self.harbour_relief_ramp_low_m, self.harbour_relief_ramp_high_m, "harbour relief"),
        ):
            if not 0 <= low < high:
                raise ValueError(f"{name} ramp bounds must be nonnegative and ordered")
        weights = (
            self.navigability_base, self.navigability_perennial_weight, self.navigability_steady_flow_weight,
            self.navigability_gradient_penalty, self.harbour_shelter_weight, self.harbour_low_relief_weight,
            self.harbour_navigability_weight, self.woody_shrub_weight, self.fuelwood_base,
            self.fuelwood_biomass_weight, self.fuelwood_productivity_weight,
        )
        if any(not np.isfinite(value) or not 0 <= value <= 1 for value in weights):
            raise ValueError("resource-potential transport and fuel weights must be in [0, 1]")
        ids = [definition.id for definition in self.definitions]
        if len(ids) != len(set(ids)):
            raise ValueError("resource ids must be unique")
        for definition in self.definitions:
            definition.validate()


@dataclass(frozen=True)
class ExceptionalFormation:
    id: str
    resource_id: str
    parent_province_id: str
    tectonic_context: str | None
    center_x_index: int
    center_y_index: int
    radius_cells: float
    intensity: float
    explanation: str
    refinement_seed: int


@dataclass(frozen=True)
class ResourcePotentialLayer:
    package_id: str
    package_version: str
    calibration_status: str
    definitions: Mapping[str, ResourceDefinition]
    by_resource: Mapping[str, np.ndarray]
    exceptional_formations: tuple[ExceptionalFormation, ...]
    omitted_constraints: tuple[str, ...]
    # Physical quantity behind the fishery index: conserved edible catch
    # entitled to each land cell, so later stages need not re-model fishing.
    aquatic_edible_food_kg_year: np.ndarray
    fishing_entitlement_kg_year: Mapping[str, np.ndarray]


def _clip(values: np.ndarray) -> np.ndarray:
    return np.clip(np.nan_to_num(values, nan=0.0, posinf=1.0, neginf=0.0), 0.0, 1.0)


def _ramp(values: np.ndarray, low: float, high: float) -> np.ndarray:
    return _clip((values - low) / max(high - low, 1e-9))


def _smooth_periodic_noise(shape: tuple[int, int], scale: int, seed: int) -> np.ndarray:
    """Bilinearly interpolate a coarse grid; x wraps and y is bounded."""
    height, width = shape
    coarse_w = max(2, int(np.ceil(width / scale)))
    coarse_h = max(2, int(np.ceil(height / scale)) + 1)
    rng = np.random.default_rng(seed)
    coarse = rng.random((coarse_h, coarse_w))
    x = np.arange(width) * coarse_w / width
    x0 = np.floor(x).astype(int) % coarse_w
    x1 = (x0 + 1) % coarse_w
    tx = x - np.floor(x)
    y = np.linspace(0, coarse_h - 1, height)
    y0 = np.floor(y).astype(int)
    y1 = np.minimum(y0 + 1, coarse_h - 1)
    ty = y - y0
    top = coarse[y0[:, None], x0[None, :]] * (1 - tx)[None, :] + coarse[y0[:, None], x1[None, :]] * tx[None, :]
    bottom = coarse[y1[:, None], x0[None, :]] * (1 - tx)[None, :] + coarse[y1[:, None], x1[None, :]] * tx[None, :]
    return top * (1 - ty)[:, None] + bottom * ty[:, None]


def coastal_masks(surface_class_code: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return ocean, coastal-land, and coastal-water masks.

    This is shared with population geography so coastal access has one
    physical definition throughout the generator.  Lakes are neither land nor
    ocean here: a lake shore is not a sea coast.
    """
    ocean = surface_class_code == SURFACE_OCEAN
    land = surface_class_code == SURFACE_LAND
    adjacent_ocean = np.roll(ocean, 1, 1) | np.roll(ocean, -1, 1)
    adjacent_ocean |= np.pad(ocean[:-1], ((1, 0), (0, 0))) | np.pad(ocean[1:], ((0, 1), (0, 0)))
    coastal_land = land & adjacent_ocean
    land_neighbors = np.roll(land, 1, 1).astype(int) + np.roll(land, -1, 1).astype(int)
    land_neighbors += np.pad(land[:-1], ((1, 0), (0, 0))).astype(int) + np.pad(land[1:], ((0, 1), (0, 0))).astype(int)
    coastal_water = ocean & (land_neighbors > 0)
    return ocean, coastal_land, coastal_water


def _local_relief(elevation: np.ndarray) -> np.ndarray:
    neighbors = [np.roll(elevation, 1, 1), np.roll(elevation, -1, 1)]
    neighbors += [np.pad(elevation[:-1], ((1, 0), (0, 0)), mode="edge"), np.pad(elevation[1:], ((0, 1), (0, 0)), mode="edge")]
    return np.maximum.reduce([np.abs(elevation - value) for value in neighbors])


# Frozen after rec-4 sweep 2026-09-27 (elasticity < 0.005 on every outcome); see output/sensitivity/summary.md.
# The estuarine-access field reaches no outcome, and the lake and estuary terms
# of navigability and harbour shelter did not register on any metric.
_ESTUARY_RAMP_AREA_KM2 = 50
_NAVIGABILITY_LAKE_BONUS = .20
_NAVIGABILITY_ESTUARY_BONUS = .24
_HARBOUR_ESTUARY_WEIGHT = .28
_ESTUARINE_BASE = .40
_ESTUARINE_DISCHARGE_WEIGHT = .35
_ESTUARINE_LOW_RELIEF_WEIGHT = .25
_ESTUARINE_RELIEF_RAMP_M = (100, 800)


def _discharge_response(hydrology: HydrologyLayer, config: ResourcePotentialConfig) -> np.ndarray:
    return _ramp(
        np.log1p(hydrology.discharge_m3_s),
        np.log1p(config.discharge_ramp_low_m3_s), np.log1p(config.discharge_ramp_high_m3_s),
    )


def _flow_seasonality(hydrology: HydrologyLayer, config: ResourcePotentialConfig) -> np.ndarray:
    return _clip((hydrology.high_flow_ratio - hydrology.low_flow_ratio) / config.flow_seasonality_divisor)


def _channel_gradient(elevation: ElevationLayer, config: ResourcePotentialConfig) -> np.ndarray:
    return _ramp(
        elevation.slope_m_per_km,
        config.channel_gradient_ramp_low_m_per_km, config.channel_gradient_ramp_high_m_per_km,
    )


def coastal_transport_opportunities(
    config: ResourcePotentialConfig,
    elevation: ElevationLayer,
    hydrology: HydrologyLayer,
    bedrock: BedrockLayer,
) -> dict[str, np.ndarray]:
    """Derive physical coastal transport fields independently of resource variation."""
    c = config
    ocean, coastal_land, coastal_water = coastal_masks(hydrology.surface_class_code)
    relief = _local_relief(elevation.elevation_m)
    discharge = _discharge_response(hydrology, c)
    perennial = hydrology.perenniality_index
    seasonality = _flow_seasonality(hydrology, c)
    gradient = _channel_gradient(elevation, c)
    estuary = _ramp(hydrology.estuary_area_km2, 0, _ESTUARY_RAMP_AREA_KM2)
    lake_access = (hydrology.lake_id >= 0).astype(float)
    navigability = _clip(
        discharge * (
            c.navigability_base + c.navigability_perennial_weight * perennial
            + c.navigability_steady_flow_weight * (1 - seasonality)
        )
        * (1 - c.navigability_gradient_penalty * gradient)
        + _NAVIGABILITY_LAKE_BONUS * lake_access + _NAVIGABILITY_ESTUARY_BONUS * estuary
    )
    ocean_neighbors = (
        np.roll(ocean, 1, 1).astype(int)
        + np.roll(ocean, -1, 1).astype(int)
        + np.pad(ocean[:-1], ((1, 0), (0, 0))).astype(int)
        + np.pad(ocean[1:], ((0, 1), (0, 0))).astype(int)
    )
    shoreline_shelter = coastal_land * _clip(1.0 - (ocean_neighbors - 1) / 3.0)
    sheltered_harbour = coastal_land * _clip(
        c.harbour_shelter_weight * shoreline_shelter
        + c.harbour_low_relief_weight * (1 - _ramp(relief, c.harbour_relief_ramp_low_m, c.harbour_relief_ramp_high_m))
        + _HARBOUR_ESTUARY_WEIGHT * estuary
        + c.harbour_navigability_weight * navigability
    )
    estuarine_access = _clip(
        estuary * (
            _ESTUARINE_BASE + _ESTUARINE_DISCHARGE_WEIGHT * discharge
            + _ESTUARINE_LOW_RELIEF_WEIGHT * (1 - _ramp(relief, *_ESTUARINE_RELIEF_RAMP_M))
        )
    )
    return {
        "ocean": ocean,
        "coastal_land": coastal_land,
        "coastal_water": coastal_water,
        "navigability": navigability,
        "sheltered_harbour": sheltered_harbour,
        "estuarine_access": estuarine_access,
    }


# ---------------------------------------------------------------------------
# Declared formulas.  Each resource's pre-variation opportunity is a product of
# factors, and each factor is an offset plus weighted named signals.  The stage
# evaluates these declarations, World explains a cell with the same evaluator,
# and the model atlas derives each resource's inputs from the signals' reads,
# so the three cannot describe different formulas.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ResourceSignal:
    """A named intermediate field that resource formulas weight.

    ``reads`` are the ``"<layer>.<field>"`` references the signal is computed
    from; ``from_fishing`` marks signals built from conserved fishing
    entitlements, which read the fishing evaluator's inputs.  ``atlas_sources``
    names the atlas nodes to credit where one field backs several nodes.
    """
    id: str
    label: str
    reads: tuple[str, ...] = ()
    atlas_sources: tuple[str, ...] = ()
    from_fishing: bool = False


@dataclass(frozen=True)
class Term:
    weight: float
    signal: str
    inverted: bool = False  # contributes weight × (1 − signal)


@dataclass(frozen=True)
class Factor:
    offset: float = 0.0
    terms: tuple[Term, ...] = ()
    clip: bool = False


@dataclass(frozen=True)
class ResourceFormula:
    """Pre-variation opportunity = Π factors, each factor = offset + Σ weight × signal."""
    factors: tuple[Factor, ...]


def _sum(offset: float, *terms: Term, clip: bool = False) -> Factor:
    return Factor(offset, terms, clip)


def _gate(signal: str) -> Factor:
    return Factor(0.0, (Term(1.0, signal),))


_SLOPE = ("elevation.slope_m_per_km",)
_LITHOLOGY = ("bedrock.lithology_code", "bedrock.lithology_names")
_PROVINCE = ("bedrock.province_index", "bedrock.provinces")
_LAND_CAPABILITY = ("food.land_capability_fractions",)
_FLOW = ("hydrology.discharge_m3_s",)
_SEASONALITY = ("hydrology.high_flow_ratio", "hydrology.low_flow_ratio")
_NAVIGABILITY_READS = (
    *_FLOW, "hydrology.perenniality_index", *_SEASONALITY, *_SLOPE,
    "hydrology.estuary_area_km2", "hydrology.lake_id",
)
S = ResourceSignal

RESOURCE_SIGNALS = (
    S("giant_presence", "plausible giant occurrence", ("ecological_features.giganticus_presence",)),
    S("giant_strandings", "potential giant strandings", ("ecological_features.stranding_likelihood",)),
    S("lithothermes_colony", "possible selected Lithothermes colony", ("ecological_features.lithothermes_presence",)),
    S("steep_ground", "steep ground", _SLOPE),
    S("workable_terrain", "workable terrain", _SLOPE),
    S("surface_exposure", "surface exposure", ("surface.erosion_potential", "soil.soil_depth_m")),
    S("tectonic_proximity", "nearby plate boundary", ("bedrock.boundary_distance_km",)),
    S("volcanic_bedrock", "volcanic bedrock", _LITHOLOGY),
    S("intrusive_bedrock", "intrusive bedrock", _LITHOLOGY),
    S("felsic_intrusive_bedrock", "felsic intrusive bedrock", _LITHOLOGY),
    S("clastic_bedrock", "clastic sedimentary bedrock", _LITHOLOGY),
    S("carbonate_bedrock", "carbonate bedrock", _LITHOLOGY),
    S("metamorphic_bedrock", "metamorphic bedrock", _LITHOLOGY),
    S("sedimentary_bedrock", "sedimentary bedrock", _LITHOLOGY),
    S("province_age", "province age", _PROVINCE),
    S("province_age_offset", "province age away from the coal optimum", _PROVINCE),
    S("sedimentary_province", "sedimentary or basin province", _PROVINCE),
    S("geothermal_activity", "geothermal activity", ("bedrock.geothermal_activity",)),
    S("fracture_permeability", "bedrock fracturing", ("bedrock.fracture_permeability",)),
    S("carbonate_fraction", "bedrock carbonate", ("bedrock.carbonate_fraction",)),
    S("bedrock_hardness", "bedrock hardness", ("bedrock.hardness",)),
    S("chemical_weatherability", "chemical weatherability", ("bedrock.chemical_weatherability",)),
    S("bedrock_clay_yield", "bedrock clay yield", ("bedrock.clay_yield",)),
    S("silica_fraction", "bedrock silica", ("bedrock.silica_fraction",)),
    S("aridity", "aridity", ("climate.annual_precipitation_mm",)),
    S("cool_climate", "cool temperate climate", ("climate.annual_temperature_c",)),
    S("warm_season", "warm but not hot climate", ("climate.annual_temperature_c",)),
    S("standing_biomass", "standing biomass", ("vegetation.potential_biomass_kg_m2",)),
    S("plant_productivity", "plant productivity", ("vegetation.potential_productivity_kg_m2_year",)),
    S("tree_cover", "tree cover", ("vegetation.tree_cover_fraction",)),
    S("mature_tree_cover", "closed tree cover (cover^1.5)", ("vegetation.tree_cover_fraction",)),
    S("shrub_cover", "shrub cover", ("vegetation.shrub_cover_fraction",)),
    S("grass_cover", "grass cover", ("vegetation.grass_cover_fraction",)),
    S("woody_cover", "woody cover", ("vegetation.tree_cover_fraction", "vegetation.shrub_cover_fraction")),
    S("growth_form_diversity", "growth-form diversity", (
        "vegetation.tree_cover_fraction", "vegetation.shrub_cover_fraction", "vegetation.grass_cover_fraction",
    )),
    S("flammability", "flammability", ("vegetation.flammability",)),
    S("growing_season", "growing season", ("vegetation.growing_season_fraction",)),
    S("moisture_availability", "plant moisture availability", ("vegetation.moisture_availability",)),
    S("waterlogging", "waterlogging", ("soil.waterlogging_fraction",)),
    S("soil_salinity", "soil salinity", ("soil.salinity",)),
    S("soil_clay", "soil clay", ("soil.clay_fraction",)),
    S("soil_sand", "soil sand", ("soil.sand_fraction",)),
    S("deposition", "sediment deposition", ("surface.deposition_index",)),
    S("sediment_flux", "sediment flux", ("surface.sediment_flux_index",)),
    S("placer_setting", "erosion feeding deposition (placer setting)", (
        "surface.deposition_index", "surface.erosion_potential",
    )),
    S("coastal_evaporation", "dry workable sea coast", (
        "hydrology.surface_class_code", "climate.annual_precipitation_mm", *_SLOPE,
    )),
    S("dry_depression", "dry waterlogged flats", (
        "climate.annual_precipitation_mm", "soil.waterlogging_fraction", *_SLOPE,
    )),
    S("river_discharge", "river discharge", _FLOW),
    S("perenniality", "dry-season flow reliability", ("hydrology.perenniality_index",)),
    S("flow_seasonality", "flow seasonality", _SEASONALITY),
    S("channel_gradient", "channel gradient", _SLOPE),
    S("local_runoff", "local runoff", ("hydrology.local_runoff_mm",)),
    S("surface_water_access", "surface water nearby", (*_FLOW, "hydrology.lake_id", "hydrology.estuary_area_km2")),
    S("navigability", "navigable water", _NAVIGABILITY_READS),
    S("sheltered_harbour", "sheltered coast", (
        *_NAVIGABILITY_READS, "hydrology.surface_class_code", "elevation.elevation_m",
    )),
    S("estuarine_access", "estuary access", ("hydrology.estuary_area_km2", *_FLOW, "elevation.elevation_m")),
    S("aquatic_catch_index", "conserved aquatic catch (world-relative)", from_fishing=True),
    S("coastal_catch_index", "conserved coastal and estuary catch (world-relative)", from_fishing=True),
    S("cultivable_fields", "cultivable-field share", _LAND_CAPABILITY),
    S("orchard_ground", "orchard-ground share", _LAND_CAPABILITY),
    S("marginal_upland", "marginal-upland share", _LAND_CAPABILITY),
    S("wet_ground", "wet-ground share", _LAND_CAPABILITY),
    S("grain_yield", "grain yield (of reference)", ("food.by_category",), ("agriculture.grain",)),
    S("fruit_yield", "fruit yield (of reference)", ("food.by_category",), ("agriculture.fruit",)),
    S("best_staple_yield", "best staple yield (of reference)", ("food.by_category",), (
        "agriculture.grain", "agriculture.pulses", "agriculture.roots",
    )),
    S("pass_saddle", "saddle between higher neighbours", ("elevation.elevation_m",)),
    S("mountain_setting", "mountain elevation", ("elevation.elevation_m",)),
    # Earlier resources are signals too, credited to their own atlas node.
    S("resource.regrowth", "woodland regrowth", (), ("resource_potential.regrowth",)),
)
del S
SIGNALS_BY_ID = {signal.id: signal for signal in RESOURCE_SIGNALS}


def resource_formulas(config: ResourcePotentialConfig) -> dict[str, ResourceFormula]:
    """Every resource's formula, in evaluation order (a formula may read an earlier resource)."""
    rc = config
    T, F = Term, ResourceFormula
    return {
        "giant_pulp": F((_gate("giant_presence"), _sum(.65, T(.35, "workable_terrain")))),
        "shed_keratin": F((_gate("giant_presence"), _sum(.45, T(.55, "workable_terrain")))),
        "carcass_salvage": F((_gate("giant_strandings"),)),
        "abandoned_tower_aggregate": F((_gate("lithothermes_colony"), _sum(.18, T(.22, "workable_terrain")))),
        "shed_lithothermes_plates": F((_gate("lithothermes_colony"), _sum(.15, T(.30, "workable_terrain")))),
        "spent_cocoon_fibre": F((_gate("lithothermes_colony"), _sum(.06, T(.12, "workable_terrain")))),
        "iron": F((_sum(.16, T(.22, "metamorphic_bedrock"), T(.18, "volcanic_bedrock"), T(.12, "intrusive_bedrock"),
                        T(.16, "province_age"), T(.12, "surface_exposure")),)),
        "coal": F((_gate("clastic_bedrock"),
                   _sum(.25, T(.34, "sedimentary_province"), T(.20, "province_age_offset", True)))),
        "copper": F((_sum(0.0, T(.43, "volcanic_bedrock"), T(.25, "intrusive_bedrock"), T(.25, "tectonic_proximity"),
                          T(.28, "geothermal_activity")),)),
        "tin": F((_gate("felsic_intrusive_bedrock"),
                  _sum(.40, T(.22, "surface_exposure"), T(.14, "tectonic_proximity")))),
        "lead_zinc": F((_sum(0.0, T(.30, "carbonate_bedrock"), T(.22, "sedimentary_bedrock"),
                             T(.24, "fracture_permeability"), T(.18, "tectonic_proximity")),)),
        "precious_metals": F((_sum(0.0, T(.20, "volcanic_bedrock"), T(.20, "intrusive_bedrock"),
                                   T(.23, "tectonic_proximity"), T(.14, "geothermal_activity"),
                                   T(.27, "placer_setting")),)),
        "peat": F((_gate("waterlogging"), _sum(.28, T(.24, "steep_ground", True), T(.22, "cool_climate"),
                                               T(.26, "standing_biomass")))),
        "salt": F((_sum(0.0, T(.34, "soil_salinity"), T(.20, "sedimentary_bedrock"), T(.14, "carbonate_fraction"),
                        T(.22, "dry_depression"), T(.38, "coastal_evaporation")),)),
        "lime_material": F((_gate("carbonate_fraction"),
                            _sum(.55, T(.25, "surface_exposure"), T(.20, "workable_terrain")))),
        "building_stone": F((_sum(.18, T(.30, "bedrock_hardness"), T(.18, "chemical_weatherability", True),
                                  T(.16, "fracture_permeability", True), T(.18, "surface_exposure")),)),
        "ordinary_clay": F((_sum(0.0, T(.42, "soil_clay"), T(.30, "bedrock_clay_yield"), T(.28, "deposition")),)),
        "ceramic_clay": F((_sum(0.0, T(.42, "soil_clay"), T(.34, "bedrock_clay_yield"), T(.24, "deposition")),
                           _sum(1.0, T(-.35, "waterlogging")))),
        "refractory_clay": F((_sum(0.0, T(.48, "bedrock_clay_yield"), T(.30, "silica_fraction"), T(.22, "soil_clay")),
                              _sum(1.0, T(-.65, "carbonate_fraction")))),
        "construction_sand": F((_sum(0.0, T(.38, "soil_sand"), T(.22, "sediment_flux"), T(.25, "deposition"),
                                     T(.15, "river_discharge")),)),
        "glass_silica": F((_sum(0.0, T(.58, "silica_fraction"), T(.30, "soil_sand"), T(.12, "surface_exposure")),
                           _sum(1.0, T(-.55, "soil_clay")))),
        "gypsum": F((_gate("sedimentary_bedrock"), _sum(.30, T(.28, "aridity"), T(.20, "soil_salinity")))),
        "construction_timber": F((_gate("tree_cover"),
                                  _sum(.30, T(.34, "standing_biomass"), T(.24, "plant_productivity"),
                                       T(.12, "workable_terrain")))),
        "large_straight_timber": F((_gate("mature_tree_cover"),
                                    _sum(.22, T(.43, "standing_biomass"), T(.25, "plant_productivity"),
                                         T(.10, "flammability", True)))),
        "fuelwood": F((_gate("woody_cover"),
                       _sum(rc.fuelwood_base, T(rc.fuelwood_biomass_weight, "standing_biomass"),
                            T(rc.fuelwood_productivity_weight, "plant_productivity")))),
        "regrowth": F((_sum(0.0, T(.36, "plant_productivity"), T(.24, "growing_season"),
                            T(.22, "moisture_availability"), T(.18, "woody_cover"), clip=True),)),
        "charcoal_feedstock": F((_gate("woody_cover"),
                                 _sum(0.0, T(.30, "standing_biomass"), T(.40, "resource.regrowth"),
                                      T(.30, "workable_terrain")))),
        "tannins": F((_sum(0.0, T(.65, "tree_cover"), T(.35, "shrub_cover")),
                      _sum(.45, T(.35, "plant_productivity"), T(.20, "cool_climate")))),
        "resin_pitch_tar": F((_gate("tree_cover"), _sum(.28, T(.34, "standing_biomass"), T(.18, "cool_climate"),
                                                        T(.20, "waterlogging", True)))),
        "fibre_crop": F((_gate("cultivable_fields"),
                         _sum(0.0, T(.25, "grain_yield"), T(.25, "growing_season"), T(.25, "moisture_availability"),
                              T(.25, "workable_terrain"), clip=True))),
        "dye": F((_gate("plant_productivity"), _sum(.36, T(.34, "growth_form_diversity"), T(.16, "shrub_cover"),
                                                    T(.14, "growing_season")))),
        "freshwater_reliability": F((_sum(0.0, T(.52, "river_discharge"), T(.30, "perenniality"),
                                          T(.18, "local_runoff"), clip=True),)),
        "water_power": F((_gate("river_discharge"), _gate("channel_gradient"),
                          _sum(.35, T(.45, "perenniality"), T(.20, "flow_seasonality", True)),
                          _sum(.35, T(.65, "workable_terrain")))),
        "navigability": F((_gate("navigability"),)),
        "fishery": F((_gate("aquatic_catch_index"),)),
        "shellfish_coastal": F((_gate("coastal_catch_index"),)),
        "arable": F((_gate("cultivable_fields"), _gate("best_staple_yield"))),
        "pasture": F((_sum(0.0, T(.52, "grass_cover"), T(.22, "shrub_cover"), T(.26, "plant_productivity")),
                      _sum(0.0, T(1.0, "cultivable_fields"), T(1.0, "wet_ground"), T(1.0, "marginal_upland")))),
        "meadow_hay": F((_gate("grass_cover"), _gate("plant_productivity"),
                         _sum(.35, T(.35, "moisture_availability"), T(.30, "workable_terrain")),
                         _sum(0.0, T(1.0, "cultivable_fields"), T(1.0, "wet_ground")))),
        "orchard": F((_gate("orchard_ground"), _gate("fruit_yield"))),
        "perennial_crop": F((_gate("orchard_ground"),
                             _sum(0.0, T(.36, "warm_season"), T(.28, "growing_season"), T(.20, "waterlogging", True),
                                  T(.16, "steep_ground", True), clip=True))),
        "irrigation": F((_gate("cultivable_fields"), _gate("surface_water_access"), _gate("workable_terrain"),
                         _sum(.35, T(.65, "aridity")), _sum(1.0, T(-.45, "waterlogging")))),
        "sheltered_harbour": F((_gate("sheltered_harbour"),)),
        "estuarine_access": F((_gate("estuarine_access"),)),
        "mountain_pass": F((_gate("pass_saddle"), _gate("mountain_setting"), _sum(.35, T(.65, "workable_terrain")))),
    }


def evaluate_factor(factor: Factor, signals: Mapping[str, np.ndarray]) -> np.ndarray:
    value = factor.offset
    for term in factor.terms:
        signal = signals[term.signal]
        value = value + term.weight * ((1 - signal) if term.inverted else signal)
    return _clip(value) if factor.clip else value


def evaluate_formula(formula: ResourceFormula, signals: Mapping[str, np.ndarray]) -> np.ndarray:
    """Pre-variation opportunity, clipped to [0, 1]."""
    value = evaluate_factor(formula.factors[0], signals)
    for factor in formula.factors[1:]:
        value = value * evaluate_factor(factor, signals)
    return _clip(value)


def evaluate_bases(
    formulas: Mapping[str, ResourceFormula], signals: Mapping[str, np.ndarray],
) -> dict[str, np.ndarray]:
    """Every resource's pre-variation value; each becomes signal ``resource.<id>`` for later formulas."""
    available = dict(signals)
    bases: dict[str, np.ndarray] = {}
    for resource_id, formula in formulas.items():
        bases[resource_id] = evaluate_formula(formula, available)
        available[f"resource.{resource_id}"] = bases[resource_id]
    return bases


def formula_text(formula: ResourceFormula) -> str:
    """Readable form, e.g. ``clastic sedimentary bedrock × (0.25 + 0.34·sedimentary or basin province)``."""
    def term_text(term: Term) -> str:
        label = SIGNALS_BY_ID[term.signal].label
        name = f"(1 − {label})" if term.inverted else label
        return name if abs(term.weight) == 1 else f"{abs(term.weight):g}·{name}"

    def factor_text(factor: Factor, alone: bool) -> str:
        parts = [f"{factor.offset:g}"] if factor.offset or not factor.terms else []
        for term in factor.terms:
            sign = "−" if term.weight < 0 else "+"
            parts.append(f"{sign} {term_text(term)}" if parts else ("−" if term.weight < 0 else "") + term_text(term))
        body = " ".join(parts)
        if factor.clip:
            return f"clip({body})"
        return f"({body})" if len(parts) > 1 and not alone else body

    return " × ".join(factor_text(factor, len(formula.factors) == 1) for factor in formula.factors)


def signal_reads(signal: ResourceSignal) -> tuple[str, ...]:
    """Layer fields behind a signal; fishing-derived signals read the fishing evaluator's inputs."""
    if signal.from_fishing:
        from .fishing import FISHING_CONTRACT

        return FISHING_CONTRACT.reads
    return signal.reads


def resource_signals(
    config: ResourcePotentialConfig,
    elevation: ElevationLayer,
    climate: ClimateLayer,
    hydrology: HydrologyLayer,
    bedrock: BedrockLayer,
    surface: SurfaceLayer,
    soil: SoilLayer,
    vegetation: VegetationLayer,
    food_production: FoodProductionPotentialLayer,
    *,
    normalization: ResourceNormalization,
    fishing_entitlements: Mapping[str, np.ndarray],
    ecology: EcologicalFeaturesLayer | None = None,
) -> dict[str, np.ndarray]:
    """The named fields ``RESOURCE_SIGNALS`` describes, computed from the parent layers."""
    rc = config
    coastal_transport = coastal_transport_opportunities(rc, elevation, hydrology, bedrock)
    shape = hydrology.surface_class_code.shape
    workable = 1.0 - _ramp(elevation.slope_m_per_km, 12, 90)
    lith = np.asarray(bedrock.lithology_names, dtype=object)[bedrock.lithology_code]
    clastic = (lith == "clastic_sedimentary").astype(float)
    carbonate_rock = (lith == "carbonate_sedimentary").astype(float)
    precip = climate.annual_precipitation_mm
    temp = climate.annual_temperature_c
    aridity = _clip(1.0 - precip / 1100.0)
    tree = vegetation.tree_cover_fraction
    shrub = vegetation.shrub_cover_fraction
    grass = vegetation.grass_cover_fraction
    waterlog = soil.waterlogging_fraction
    discharge = _discharge_response(hydrology, rc)
    estuary = _ramp(hydrology.estuary_area_km2, 0, _ESTUARY_RAMP_AREA_KM2)
    lake_access = (hydrology.lake_id >= 0).astype(float)

    province_age = np.zeros(shape)
    province_origin_sedimentary = np.zeros(shape)
    for index, province in enumerate(bedrock.provinces):
        mask = bedrock.province_index == index
        province_age[mask] = np.clip(province.age_myr / max(normalization.maximum_geologic_age_myr, 1), 0, 1)
        province_origin_sedimentary[mask] = float("sedimentary" in province.origin or "basin" in province.origin)

    capability = food_production.land_capability_fractions
    yield_norm = {
        key: _clip(value.realized_yield_kg_per_ha_year / max(normalization.reference_yields_kg_per_ha_year[key], 1))
        for key, value in food_production.by_category.items()
    }
    total_fish = sum(fishing_entitlements.values())
    coastal_fish = fishing_entitlements["coastal"] + fishing_entitlements["estuary"]
    elevation_m = elevation.elevation_m
    east_west_low = np.minimum(np.roll(elevation_m, 1, 1), np.roll(elevation_m, -1, 1))
    north = np.pad(elevation_m[:-1], ((1, 0), (0, 0)), mode="edge")
    south = np.pad(elevation_m[1:], ((0, 1), (0, 0)), mode="edge")
    north_south_low = np.minimum(north, south)
    return {
        "giant_presence": ecology.giganticus_presence if ecology is not None else np.zeros(shape),
        "giant_strandings": ecology.stranding_likelihood if ecology is not None else np.zeros(shape),
        "lithothermes_colony": ecology.lithothermes_presence if ecology is not None and ecology.lithothermes_presence is not None else np.zeros(shape),
        "steep_ground": _ramp(elevation.slope_m_per_km, 0, 80),
        "workable_terrain": workable,
        "surface_exposure": _clip(0.35 + 0.45 * surface.erosion_potential + 0.20 * (
            1.0 - soil.soil_depth_m / max(normalization.maximum_soil_depth_m, 1e-9))),
        "tectonic_proximity": _clip(np.exp(-bedrock.boundary_distance_km / 260.0)),
        "volcanic_bedrock": np.isin(lith, ("felsic_volcanic", "mafic_volcanic")).astype(float),
        "intrusive_bedrock": np.isin(lith, ("felsic_intrusive", "mafic_intrusive")).astype(float),
        "felsic_intrusive_bedrock": (lith == "felsic_intrusive").astype(float),
        "clastic_bedrock": clastic,
        "carbonate_bedrock": carbonate_rock,
        "metamorphic_bedrock": np.isin(lith, ("low_grade_metamorphic", "high_grade_metamorphic")).astype(float),
        "sedimentary_bedrock": np.maximum(clastic, carbonate_rock),
        "province_age": province_age,
        "province_age_offset": np.abs(province_age - .35),
        "sedimentary_province": province_origin_sedimentary,
        "geothermal_activity": bedrock.geothermal_activity,
        "fracture_permeability": bedrock.fracture_permeability,
        "carbonate_fraction": bedrock.carbonate_fraction,
        "bedrock_hardness": bedrock.hardness,
        "chemical_weatherability": bedrock.chemical_weatherability,
        "bedrock_clay_yield": bedrock.clay_yield,
        "silica_fraction": bedrock.silica_fraction,
        "aridity": aridity,
        "cool_climate": _clip(1.0 - np.abs(temp - 8.0) / 24.0),
        "warm_season": _ramp(temp, 6, 22) * (1 - _ramp(temp, 27, 40)),
        "standing_biomass": _ramp(vegetation.potential_biomass_kg_m2, 0, rc.biomass_ramp_kg_m2),
        "plant_productivity": _clip(
            vegetation.potential_productivity_kg_m2_year / max(normalization.maximum_productivity_kg_m2_year, 1e-9)),
        "tree_cover": tree,
        "mature_tree_cover": tree ** 1.5,
        "shrub_cover": shrub,
        "grass_cover": grass,
        "woody_cover": _clip(tree + rc.woody_shrub_weight * shrub),
        "growth_form_diversity": _clip(1 - np.maximum.reduce((tree, shrub, grass)) + .35),
        "flammability": vegetation.flammability,
        "growing_season": vegetation.growing_season_fraction,
        "moisture_availability": vegetation.moisture_availability,
        "waterlogging": waterlog,
        "soil_salinity": soil.salinity,
        "soil_clay": soil.clay_fraction,
        "soil_sand": soil.sand_fraction,
        "deposition": surface.deposition_index,
        "sediment_flux": surface.sediment_flux_index,
        "placer_setting": surface.deposition_index * surface.erosion_potential,
        "coastal_evaporation": coastal_transport["coastal_land"] * aridity * workable * _clip(1 - precip / 700),
        "dry_depression": aridity * waterlog * workable,
        "river_discharge": discharge,
        "perenniality": hydrology.perenniality_index,
        "flow_seasonality": _flow_seasonality(hydrology, rc),
        "channel_gradient": _channel_gradient(elevation, rc),
        "local_runoff": _ramp(hydrology.local_runoff_mm, 40, 900),
        "surface_water_access": _clip(np.maximum(discharge, np.maximum(lake_access, estuary))),
        "navigability": coastal_transport["navigability"],
        "sheltered_harbour": coastal_transport["sheltered_harbour"],
        "estuarine_access": coastal_transport["estuarine_access"],
        "aquatic_catch_index": _ramp(np.log1p(total_fish), 0, np.log1p(max(
            float(np.percentile(total_fish[total_fish > 0], 90)) if np.any(total_fish > 0) else 1, 1))),
        "coastal_catch_index": _ramp(np.log1p(coastal_fish), 0, np.log1p(max(
            float(np.percentile(coastal_fish[coastal_fish > 0], 85)) if np.any(coastal_fish > 0) else 1, 1))),
        "cultivable_fields": capability["cultivable_fields"],
        "orchard_ground": capability["orchard_ground"],
        "marginal_upland": capability["marginal_upland"],
        "wet_ground": capability["wet_ground"],
        "grain_yield": yield_norm["grain"],
        "fruit_yield": yield_norm["fruit"],
        "best_staple_yield": np.maximum.reduce((yield_norm["grain"], yield_norm["pulses"], yield_norm["roots"])),
        "pass_saddle": _ramp(np.maximum(east_west_low, north_south_low) - elevation_m, 20, 700),
        "mountain_setting": _ramp(elevation_m, 500, 2200),
    }


def domain_mask(definition: ResourceDefinition, surface_class_code: np.ndarray) -> np.ndarray | None:
    """Cells where a resource can be non-zero, or None for a resource defined everywhere."""
    if definition.spatial_domain == "terrestrial":
        return surface_class_code == SURFACE_LAND
    if definition.spatial_domain == "inland":
        return surface_class_code != SURFACE_OCEAN
    if definition.spatial_domain == "coastal":
        _, coastal_land, coastal_water = coastal_masks(surface_class_code)
        return coastal_land | coastal_water
    return None


# Resources whose physical field is used as-is, without smooth regional variation.
NO_REGIONAL_VARIATION = frozenset({
    "giant_pulp", "shed_keratin", "carcass_salvage",
    "abandoned_tower_aggregate", "shed_lithothermes_plates", "spent_cocoon_fibre",
    "freshwater_reliability", "water_power", "navigability", "fishery", "shellfish_coastal", "arable", "orchard",
    "sheltered_harbour", "estuarine_access",
})


def regional_multiplier(
    shape: tuple[int, int], resource_id: str, config: ResourcePotentialConfig, seed: int,
) -> np.ndarray:
    """Smooth multiplier standing in for unresolved heterogeneity: 1 ± the variation strength."""
    noise = _smooth_periodic_noise(shape, config.regional_scale_cells, derive_seed(seed, f"resource:{resource_id}"))
    return 1.0 + config.regional_variation_strength * (2.0 * noise - 1.0)


def _variation(base: np.ndarray, resource_id: str, config: ResourcePotentialConfig, seed: int) -> np.ndarray:
    return _clip(base * regional_multiplier(base.shape, resource_id, config, seed))


def formation_influence(formation: ExceptionalFormation, land: np.ndarray) -> np.ndarray:
    """Gaussian lift a formation gives its resource, on dry land only."""
    h, w = land.shape
    yy, xx = np.indices((h, w))
    cx, cy = formation.center_x_index, formation.center_y_index
    dx = np.minimum(np.abs(xx - cx), w - np.abs(xx - cx))
    distance = np.sqrt(dx * dx + (yy - cy) ** 2)
    return np.exp(-.5 * (distance / formation.radius_cells) ** 2) * formation.intensity * land


# Explanations list a formation at a cell only where its influence reaches this.
FORMATION_INFLUENCE_CUTOFF = .02


# Includes the fishing-model inputs: this stage builds conserved fishing entitlements.
CONTRACT = StageContract(
    "resource_potential",
    produces=("resource_potential",),
    reads=(
        "ecological_features.giganticus_presence", "ecological_features.stranding_likelihood",
        "ecological_features.lithothermes_presence",
        "bedrock.boundary_distance_km", "bedrock.carbonate_fraction", "bedrock.chemical_weatherability",
        "bedrock.clay_yield", "bedrock.fracture_permeability", "bedrock.geothermal_activity",
        "bedrock.hardness", "bedrock.lithology_code", "bedrock.lithology_names", "bedrock.province_index",
        "bedrock.provinces", "bedrock.silica_fraction", "elevation.slope_m_per_km",
        "bedrock.tectonic_zone_index", "bedrock.tectonic_zones",
        "climate.annual_precipitation_mm", "climate.annual_temperature_c",
        "elevation.elevation_m",
        "food.by_category", "food.land_capability_fractions",
        "hydrology.discharge_m3_s", "hydrology.downstream_x", "hydrology.downstream_y",
        "hydrology.estuaries", "hydrology.estuary_area_km2",
        "hydrology.floodplain_aquatic_area_equivalent_km2",
        "hydrology.geomorphic_floodplain_fraction", "hydrology.high_flow_ratio",
        "hydrology.inundation_duration_fraction", "hydrology.lake_id", "hydrology.local_runoff_mm",
        "hydrology.low_flow_ratio", "hydrology.perenniality_index", "hydrology.secondary_river_reaches",
        "hydrology.major_channel", "hydrology.major_channel_width_m", "hydrology.surface_class_code",
        "soil.clay_fraction", "soil.salinity", "soil.sand_fraction", "soil.soil_depth_m",
        "soil.waterlogging_fraction",
        "surface.deposition_index", "surface.erosion_potential", "surface.sediment_flux_index",
        "vegetation.flammability", "vegetation.grass_cover_fraction", "vegetation.growing_season_fraction",
        "vegetation.moisture_availability", "vegetation.potential_biomass_kg_m2",
        "vegetation.potential_productivity_kg_m2_year", "vegetation.shrub_cover_fraction",
        "vegetation.tree_cover_fraction",
    ),
    source="backend.resource_potential.build_resource_potentials",
)


@timed_generation("resource_potential_generation_seconds")
def build_resource_potentials(
    config: ResourcePotentialConfig,
    topology: CylindricalTopology,
    elevation: ElevationLayer,
    climate: ClimateLayer,
    hydrology: HydrologyLayer,
    bedrock: BedrockLayer,
    surface: SurfaceLayer,
    soil: SoilLayer,
    vegetation: VegetationLayer,
    food_production: FoodProductionPotentialLayer,
    seed: int,
    *,
    foundation_config: LandscapeFoundationConfig,
    hydrology_config: HydrologyConfig,
    surface_config: SurfaceAndSoilConfig,
    vegetation_config: VegetationConfig,
    agriculture_config: AgricultureConfig,
    fishing_config: FishingConfig,
    ecology: EcologicalFeaturesLayer | None = None,
) -> ResourcePotentialLayer:
    """Assemble reference scales and conserved fishing inputs for this stage."""
    from .fishing import FishingEnvironment

    environment = FishingEnvironment(
        topology, elevation.elevation_m, climate, hydrology, hydrology_config,
    )
    normalization, entitlements = stage_inputs(
        environment, foundation_config=foundation_config, hydrology_config=hydrology_config,
        surface_config=surface_config, vegetation_config=vegetation_config,
        agriculture_config=agriculture_config, fishing_config=fishing_config,
    )
    return generate_resource_potentials(
        config, elevation, climate, hydrology, bedrock, surface, soil, vegetation,
        food_production, seed, normalization=normalization,
        fishing_entitlements=entitlements, fishing_edible_fraction=fishing_config.edible_fraction,
        ecology=ecology,
    )


def stage_inputs(
    fishing_world: object,
    *,
    foundation_config: LandscapeFoundationConfig,
    hydrology_config: HydrologyConfig,
    surface_config: SurfaceAndSoilConfig,
    vegetation_config: VegetationConfig,
    agriculture_config: AgricultureConfig,
    fishing_config: FishingConfig,
    fishing_access=None,
) -> tuple[ResourceNormalization, Mapping[str, np.ndarray]]:
    """Reference scales and conserved fishing entitlements, for the stage and for World explanations."""
    from .fishing import fishing_entitlement_arrays

    normalization = ResourceNormalization(
        maximum_soil_depth_m=surface_config.maximum_soil_depth_m,
        maximum_productivity_kg_m2_year=vegetation_config.maximum_productivity_kg_m2_year,
        floodplain_maximum_fraction=hydrology_config.floodplain_maximum_fraction,
        maximum_geologic_age_myr=foundation_config.maximum_geologic_age_myr,
        reference_yields_kg_per_ha_year={
            system.id: system.reference_yield_kg_per_ha_year
            for system in agriculture_config.production_systems
        },
    )
    entitlements = fishing_entitlement_arrays(fishing_world, fishing_access, config=fishing_config)
    return normalization, entitlements


def generate_resource_potentials(
    config: ResourcePotentialConfig,
    elevation: ElevationLayer,
    climate: ClimateLayer,
    hydrology: HydrologyLayer,
    bedrock: BedrockLayer,
    surface: SurfaceLayer,
    soil: SoilLayer,
    vegetation: VegetationLayer,
    food_production: FoodProductionPotentialLayer,
    seed: int,
    *,
    normalization: ResourceNormalization,
    fishing_entitlements: Mapping[str, np.ndarray],
    fishing_edible_fraction: float,
    ecology: EcologicalFeaturesLayer | None = None,
) -> ResourcePotentialLayer:
    """Generate continuous coarse natural-opportunity fields from parent layers."""
    rc = config
    land = hydrology.surface_class_code == SURFACE_LAND
    signals = resource_signals(
        rc, elevation, climate, hydrology, bedrock, surface, soil, vegetation, food_production,
        normalization=normalization, fishing_entitlements=fishing_entitlements,
        ecology=ecology,
    )
    # Frozen (rec 4, 2026-09): the per-resource weights in resource_formulas stay
    # inline because nothing downstream reads those fields, so no outcome can
    # respond to them.  Only fuelwood and the coastal-transport fields, which
    # population geography consumes, take their weights from ResourcePotentialConfig.
    bases = evaluate_bases(resource_formulas(rc), signals)

    fields: dict[str, np.ndarray] = {}
    for definition in rc.definitions:
        values = bases[definition.id]
        if definition.id not in NO_REGIONAL_VARIATION:
            values = _variation(values, definition.id, rc, seed)
        mask = domain_mask(definition, hydrology.surface_class_code)
        if mask is not None:
            values = np.where(mask, values, 0.0)
        fields[definition.id] = _clip(values)

    formations = _exceptional_formations(rc, bedrock, land, fields, seed)
    total_fish = sum(fishing_entitlements.values())
    return ResourcePotentialLayer(
        rc.package_id, rc.version, rc.calibration_status,
        {definition.id: definition for definition in rc.definitions}, fields,
        tuple(formations), RESOURCE_OMISSIONS, total_fish * fishing_edible_fraction,
        fishing_entitlements,
    )


_EXCEPTIONAL = ("iron", "coal", "copper", "tin", "precious_metals", "salt", "ceramic_clay", "glass_silica", "building_stone")


def _exceptional_formations(rc, bedrock, land, fields, seed):
    formations: list[ExceptionalFormation] = []
    for resource_id in _EXCEPTIONAL:
        rng = np.random.default_rng(derive_seed(seed, f"formations:{resource_id}"))
        candidates = []
        for province_index, province in enumerate(bedrock.provinces):
            mask = (bedrock.province_index == province_index) & land
            if not np.any(mask):
                continue
            score = float(np.percentile(fields[resource_id][mask], 85))
            if score > .12 and rng.random() < rc.exceptional_formation_rate_per_province * (.5 + score):
                candidates.append((province_index, province, score, mask))
        # Guarantee representative worlds contain a sparse formation where the
        # physical field supports one, without turning every province exceptional.
        if not candidates:
            ranked = []
            for province_index, province in enumerate(bedrock.provinces):
                mask = (bedrock.province_index == province_index) & land
                if np.any(mask):
                    ranked.append((float(np.max(fields[resource_id][mask])), province_index, province, mask))
            if ranked and max(ranked)[0] > .18:
                score, province_index, province, mask = max(ranked, key=lambda item: item[0])
                candidates.append((province_index, province, score, mask))
        for number, (province_index, province, score, mask) in enumerate(candidates[:3]):
            weighted = np.where(mask, fields[resource_id], -1)
            cy, cx = np.unravel_index(int(np.argmax(weighted)), weighted.shape)
            radius = float(rng.uniform(rc.exceptional_min_radius_cells, rc.exceptional_max_radius_cells))
            intensity = float(np.clip(.55 + .35 * score + .10 * rng.random(), .55, .95))
            zone_index = int(bedrock.tectonic_zone_index[cy, cx])
            context = bedrock.tectonic_zones[zone_index].setting if zone_index >= 0 else None
            formation_id = f"formation.{resource_id}.{province.id}.{number}"
            formation = ExceptionalFormation(
                formation_id, resource_id, province.id, context, int(cx), int(cy), radius,
                intensity, f"Exceptional {resource_id.replace('_', ' ')} opportunity supported by the parent province and regional associations.",
                derive_seed(seed, "resource-refinement", formation_id),
            )
            influence = formation_influence(formation, land)
            fields[resource_id][:] = _clip(fields[resource_id] + influence * (1 - fields[resource_id]))
            formations.append(formation)
    return formations


def resource_diagnostics(layer: ResourcePotentialLayer, surface_class_code: np.ndarray) -> dict[str, dict[str, float]]:
    """Compact distribution diagnostics for calibration and regression review."""
    domain_masks = {
        "terrestrial": surface_class_code == SURFACE_LAND,
        "inland": surface_class_code != SURFACE_OCEAN,
    }
    result = {}
    for resource_id, values in layer.by_resource.items():
        mask = domain_masks.get(layer.definitions[resource_id].spatial_domain)
        sample = values[mask] if mask is not None else values.ravel()
        result[resource_id] = {
            "low_fraction": float(np.mean((sample > 0) & (sample < .33))),
            "moderate_fraction": float(np.mean((sample >= .33) & (sample < .66))),
            "high_fraction": float(np.mean(sample >= .66)),
            "mean": float(np.mean(sample)),
            "p90": float(np.percentile(sample, 90)),
            "formation_count": float(sum(item.resource_id == resource_id for item in layer.exceptional_formations)),
        }
    return result
