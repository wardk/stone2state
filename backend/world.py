from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Any

import numpy as np

from .food import ProductionSystem, TrapezoidResponse
from .ecological_features import EcologicalFeaturesConfig, EcologicalFeaturesLayer
from .volcanism import VolcanismConfig, VolcanismLayer
from .food_catalog import PRODUCTION_SYSTEMS, REFERENCE_PORTFOLIOS, TECHNOLOGIES
from .resource_potential import ResourcePotentialConfig, ResourcePotentialLayer
from .sailing import SailingConfig, SailingLayer
from .ocean_currents import OceanCurrentsConfig
from .seasonal_winds import SeasonalWindsConfig
from .surface_classes import SURFACE_LAKE, SURFACE_LAND, SURFACE_OCEAN
from .topology import CylindricalTopology

if TYPE_CHECKING:
    from .carrying_capacity import CarryingCapacityResult
    from .fishing import WorldFishingAccess
    from .population_geography import PopulationGeographyLayer
    from .network_development import NetworkDevelopmentLayer
    from .settlement_snapshot import SettlementSnapshotLayer


@dataclass(frozen=True)
class TectonicsConfig:
    plate_count: int = 22
    target_continental_fraction: float = 0.4375
    plate_warp_strength: float = 0.18

    def validate(self) -> None:
        if not 2 <= self.plate_count <= 200:
            raise ValueError("plate_count must be between 2 and 200")
        if not 0 < self.target_continental_fraction < 1:
            raise ValueError("target_continental_fraction must be between 0 and 1")
        if not 0 <= self.plate_warp_strength <= 0.25:
            raise ValueError("plate_warp_strength must be between 0 and 0.25")


@dataclass(frozen=True)
class ElevationConfig:
    sea_level_m: float = 0
    continental_base_m: float = 300
    oceanic_base_m: float = -3500
    convergent_strength_m: float = 3500
    island_arc_strength_m: float = 6000
    island_arc_offset_km: float = 140
    island_arc_width_km: float = 80
    island_arc_spacing_km: float = 400
    divergent_strength_m: float = 900
    transform_strength_m: float = 350
    tectonic_falloff_km: float = 175
    regional_relief_strength_m: float = 500
    terrain_detail_strength_m: float = 320
    terrain_detail_scales_km: tuple[float, ...] = (900.0, 425.0, 200.0, 100.0)
    terrain_detail_weights: tuple[float, ...] = (1.0, 0.62, 0.38, 0.22)

    def validate(self) -> None:
        if self.tectonic_falloff_km <= 0:
            raise ValueError("tectonic_falloff_km must be positive")
        if self.regional_relief_strength_m < 0:
            raise ValueError("regional_relief_strength_m cannot be negative")
        if self.terrain_detail_strength_m < 0:
            raise ValueError("terrain_detail_strength_m cannot be negative")
        if not self.terrain_detail_scales_km:
            raise ValueError("terrain_detail_scales_km cannot be empty")
        if len(self.terrain_detail_scales_km) != len(self.terrain_detail_weights):
            raise ValueError("terrain detail scales and weights must have equal length")
        if any(scale <= 0 for scale in self.terrain_detail_scales_km):
            raise ValueError("terrain detail scales must be positive")
        if any(weight < 0 for weight in self.terrain_detail_weights):
            raise ValueError("terrain detail weights cannot be negative")
        if not any(weight > 0 for weight in self.terrain_detail_weights):
            raise ValueError("at least one terrain detail weight must be positive")
        if self.island_arc_strength_m < 0:
            raise ValueError("island_arc_strength_m cannot be negative")
        if self.island_arc_offset_km <= 0:
            raise ValueError("island_arc_offset_km must be positive")
        if self.island_arc_width_km <= 0:
            raise ValueError("island_arc_width_km must be positive")
        if self.island_arc_spacing_km <= 0:
            raise ValueError("island_arc_spacing_km must be positive")


@dataclass(frozen=True)
class ClimateConfig:
    equatorial_temperature_c: float = 28.0
    polar_temperature_c: float = -18.0
    axial_tilt_deg: float = 23.5
    lapse_rate_c_per_km: float = 6.0
    ocean_temperature_c: float = 14.0
    ocean_moderation_strength: float = 0.14
    ocean_seasonal_amplitude_c: float = 3.0
    coastal_seasonal_amplitude_c: float = 6.0
    continental_seasonal_amplitude_c: float = 20.0
    continentality_distance_km: float = 1200.0
    moisture_transport_iterations: int = 80
    moisture_loss_fraction: float = 0.035
    land_recycling_rain_fraction: float = 0.32
    orographic_rain_strength: float = 0.42
    precipitation_scale_mm: float = 4800.0
    minimum_precipitation_mm: float = 90.0
    ocean_currents: OceanCurrentsConfig = field(default_factory=OceanCurrentsConfig)
    seasonal_winds: SeasonalWindsConfig = field(default_factory=SeasonalWindsConfig)

    def validate(self) -> None:
        self.ocean_currents.validate()
        self.seasonal_winds.validate()
        if self.axial_tilt_deg < 0:
            raise ValueError("axial_tilt_deg cannot be negative")
        if self.lapse_rate_c_per_km < 0:
            raise ValueError("lapse_rate_c_per_km cannot be negative")
        if self.continentality_distance_km <= 0:
            raise ValueError("continentality_distance_km must be positive")
        if self.moisture_transport_iterations < 1:
            raise ValueError("moisture_transport_iterations must be positive")
        if not 0 < self.moisture_loss_fraction < 1:
            raise ValueError("moisture_loss_fraction must be between 0 and 1")
        if not 0 <= self.land_recycling_rain_fraction < 1:
            raise ValueError("land_recycling_rain_fraction must be between 0 and 1")
        if self.precipitation_scale_mm <= 0:
            raise ValueError("precipitation_scale_mm must be positive")


@dataclass(frozen=True)
class HydrologyConfig:
    runoff_coefficient: float = 0.35
    river_min_discharge_m3_s: float = 35.0
    river_min_drainage_area_km2: float = 20_000.0
    river_min_stream_order: int = 2
    lake_min_depth_m: float = 2.0
    # Physical channel-class boundary, intentionally independent of display extraction.
    major_channel_min_discharge_m3_s: float = 35.0
    major_channel_min_drainage_area_km2: float = 20_000.0
    major_channel_min_stream_order: int = 2
    # One hydraulic-geometry power law, parameterised per channel class.
    major_reference_discharge_m3_s: float = 100.0
    major_reference_width_m: float = 35.0
    major_width_discharge_exponent: float = 0.50
    major_minimum_width_m: float = 8.0
    major_maximum_width_m: float = 350.0
    season_duration_days: tuple[float, float, float, float] = (91.310625,) * 4
    perennial_reference_ratio: float = 0.35
    # Calibrated upward from the brief's mechanism-test candidates after the
    # default world classified 77% of land cells as secondary channels.
    secondary_min_drainage_area_km2: float = 7_500.0
    secondary_min_discharge_m3_s: float = 5.0
    secondary_min_perenniality: float = 0.30
    secondary_reference_discharge_m3_s: float = 25.0
    secondary_reference_width_m: float = 12.0
    secondary_width_discharge_exponent: float = 0.50
    secondary_minimum_width_m: float = 2.0
    secondary_maximum_width_m: float = 60.0
    floodplain_min_drainage_area_km2: float = 20_000.0
    floodplain_min_discharge_m3_s: float = 25.0
    floodplain_slope_response_scale_m_per_km: float = 6.0
    floodplain_reference_drainage_area_km2: float = 20_000.0
    floodplain_maximum_fraction: float = 0.35
    floodplain_overbank_ratio_start: float = 1.4
    floodplain_overbank_ratio_range: float = 1.0
    estuary_min_drainage_area_km2: float = 7_500.0
    estuary_min_discharge_m3_s: float = 10.0
    estuary_reference_discharge_m3_s: float = 100.0
    estuary_reference_area_km2: float = 20.0
    estuary_area_exponent: float = 0.65
    estuary_minimum_area_km2: float = 2.0
    estuary_maximum_area_km2: float = 150.0
    estuary_coastal_relief_scale_m: float = 250.0

    def validate(self) -> None:
        if not 0 < self.runoff_coefficient <= 1:
            raise ValueError("runoff_coefficient must be between 0 and 1")
        if self.river_min_discharge_m3_s <= 0:
            raise ValueError("river_min_discharge_m3_s must be positive")
        if self.river_min_drainage_area_km2 <= 0:
            raise ValueError("river_min_drainage_area_km2 must be positive")
        if self.river_min_stream_order < 1:
            raise ValueError("river_min_stream_order must be positive")
        if self.lake_min_depth_m < 0:
            raise ValueError("lake_min_depth_m cannot be negative")
        positive = {
            "perennial_reference_ratio": self.perennial_reference_ratio,
            "major_channel_min_discharge_m3_s": self.major_channel_min_discharge_m3_s,
            "major_channel_min_drainage_area_km2": self.major_channel_min_drainage_area_km2,
            "major_reference_discharge_m3_s": self.major_reference_discharge_m3_s,
            "major_reference_width_m": self.major_reference_width_m,
            "major_width_discharge_exponent": self.major_width_discharge_exponent,
            "major_minimum_width_m": self.major_minimum_width_m,
            "major_maximum_width_m": self.major_maximum_width_m,
            "secondary_min_drainage_area_km2": self.secondary_min_drainage_area_km2,
            "secondary_min_discharge_m3_s": self.secondary_min_discharge_m3_s,
            "secondary_reference_discharge_m3_s": self.secondary_reference_discharge_m3_s,
            "secondary_reference_width_m": self.secondary_reference_width_m,
            "secondary_width_discharge_exponent": self.secondary_width_discharge_exponent,
            "secondary_minimum_width_m": self.secondary_minimum_width_m,
            "secondary_maximum_width_m": self.secondary_maximum_width_m,
            "floodplain_min_drainage_area_km2": self.floodplain_min_drainage_area_km2,
            "floodplain_min_discharge_m3_s": self.floodplain_min_discharge_m3_s,
            "floodplain_slope_response_scale_m_per_km": self.floodplain_slope_response_scale_m_per_km,
            "floodplain_reference_drainage_area_km2": self.floodplain_reference_drainage_area_km2,
            "floodplain_overbank_ratio_range": self.floodplain_overbank_ratio_range,
            "estuary_min_drainage_area_km2": self.estuary_min_drainage_area_km2,
            "estuary_min_discharge_m3_s": self.estuary_min_discharge_m3_s,
            "estuary_reference_discharge_m3_s": self.estuary_reference_discharge_m3_s,
            "estuary_reference_area_km2": self.estuary_reference_area_km2,
            "estuary_area_exponent": self.estuary_area_exponent,
            "estuary_minimum_area_km2": self.estuary_minimum_area_km2,
            "estuary_maximum_area_km2": self.estuary_maximum_area_km2,
            "estuary_coastal_relief_scale_m": self.estuary_coastal_relief_scale_m,
        }
        if any(not np.isfinite(value) or value <= 0 for value in positive.values()):
            raise ValueError("hydrology physical scales must be positive and finite")
        if len(self.season_duration_days) != 4 or any(
            not np.isfinite(value) or value <= 0 for value in self.season_duration_days
        ):
            raise ValueError("season_duration_days must contain four positive finite values")
        for name, value in {
            "secondary_min_perenniality": self.secondary_min_perenniality,
            "floodplain_maximum_fraction": self.floodplain_maximum_fraction,
        }.items():
            if not np.isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"{name} must be in [0, 1]")
        if not np.isfinite(self.floodplain_overbank_ratio_start) or self.floodplain_overbank_ratio_start < 0:
            raise ValueError("floodplain_overbank_ratio_start must be finite and nonnegative")
        if self.major_minimum_width_m > self.major_maximum_width_m:
            raise ValueError("major minimum width cannot exceed maximum width")
        if self.secondary_minimum_width_m > self.secondary_maximum_width_m:
            raise ValueError("secondary minimum width cannot exceed maximum width")
        if self.estuary_minimum_area_km2 > self.estuary_maximum_area_km2:
            raise ValueError("estuary minimum area cannot exceed maximum area")
        if self.major_channel_min_stream_order < 1:
            raise ValueError("major_channel_min_stream_order must be positive")


@dataclass(frozen=True)
class FishingConfig:
    """Conserved aquatic habitat production; defined here so WorldConfig can own it."""
    lake_catch_kg_per_km2_year: float = 900.0
    coastal_catch_kg_per_km2_year: float = 650.0
    river_catch_kg_per_km2_year: float = 12_000.0
    secondary_river_catch_kg_per_km2_year: float = 9_000.0
    floodplain_catch_kg_per_km2_year: float = 10_000.0
    estuary_catch_kg_per_km2_year: float = 2_250.0
    edible_fraction: float = 0.78
    # Evaluator-only: processing, storage, and labour act on settlement ledgers,
    # not on the generated world.
    processing_survival: float = 0.90
    storage_survival: float = 0.64
    labor_hours_per_kg_catch: float = 0.75
    river_labor_hours_per_kg_catch: float = 0.90
    secondary_river_labor_hours_per_kg_catch: float = 1.0
    floodplain_labor_hours_per_kg_catch: float = 0.85
    estuary_labor_hours_per_kg_catch: float = 0.70
    # Environmental responses: 1 - |T - optimum| / width, clipped to [floor, 1].
    temperature_optimum_c: float = 14.0
    temperature_response_width_c: float = 30.0
    temperature_response_floor: float = 0.2
    # Nutrient responses: base + driver / scale, clipped to [base, 1].
    lake_nutrient_base: float = 0.45
    lake_nutrient_runoff_scale_mm: float = 2000.0
    coastal_nutrient_base: float = 0.40
    coastal_nutrient_precipitation_scale_mm: float = 3000.0

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        positive = {
            "lake_catch_kg_per_km2_year": self.lake_catch_kg_per_km2_year,
            "coastal_catch_kg_per_km2_year": self.coastal_catch_kg_per_km2_year,
            "river_catch_kg_per_km2_year": self.river_catch_kg_per_km2_year,
            "secondary_river_catch_kg_per_km2_year": self.secondary_river_catch_kg_per_km2_year,
            "floodplain_catch_kg_per_km2_year": self.floodplain_catch_kg_per_km2_year,
            "estuary_catch_kg_per_km2_year": self.estuary_catch_kg_per_km2_year,
            "river_labor_hours_per_kg_catch": self.river_labor_hours_per_kg_catch,
            "secondary_river_labor_hours_per_kg_catch": self.secondary_river_labor_hours_per_kg_catch,
            "floodplain_labor_hours_per_kg_catch": self.floodplain_labor_hours_per_kg_catch,
            "estuary_labor_hours_per_kg_catch": self.estuary_labor_hours_per_kg_catch,
            "temperature_response_width_c": self.temperature_response_width_c,
            "lake_nutrient_runoff_scale_mm": self.lake_nutrient_runoff_scale_mm,
            "coastal_nutrient_precipitation_scale_mm": self.coastal_nutrient_precipitation_scale_mm,
        }
        for name, value in positive.items():
            if not np.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be positive and finite")
        for name, value in {
            "edible_fraction": self.edible_fraction,
            "processing_survival": self.processing_survival,
            "storage_survival": self.storage_survival,
            "temperature_response_floor": self.temperature_response_floor,
            "lake_nutrient_base": self.lake_nutrient_base,
            "coastal_nutrient_base": self.coastal_nutrient_base,
        }.items():
            if not np.isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"{name} must be in [0, 1]")
        if not np.isfinite(self.labor_hours_per_kg_catch) or self.labor_hours_per_kg_catch < 0:
            raise ValueError("labor_hours_per_kg_catch must be finite and nonnegative")
        if not np.isfinite(self.temperature_optimum_c):
            raise ValueError("temperature_optimum_c must be finite")


@dataclass(frozen=True)
class LandscapeFoundationConfig:
    tectonics: TectonicsConfig = field(default_factory=TectonicsConfig)
    elevation: ElevationConfig = field(default_factory=ElevationConfig)
    provinces_per_plate: int = 3
    boundary_zone_width_km: float = 240.0
    maximum_geologic_age_myr: float = 2800.0

    def validate(self) -> None:
        self.tectonics.validate()
        self.elevation.validate()
        if not 1 <= self.provinces_per_plate <= 12:
            raise ValueError("provinces_per_plate must be between 1 and 12")
        if self.boundary_zone_width_km <= 0:
            raise ValueError("boundary_zone_width_km must be positive")
        if self.maximum_geologic_age_myr < 300:
            raise ValueError("maximum_geologic_age_myr must be at least 300")


@dataclass(frozen=True)
class SurfaceAndSoilConfig:
    sediment_mobility: float = 0.55
    maximum_soil_depth_m: float = 5.0
    weathering_depth_scale_m: float = 2.2
    alluvial_depth_scale_m: float = 2.0

    def validate(self) -> None:
        if not 0 <= self.sediment_mobility <= 1:
            raise ValueError("sediment_mobility must be between 0 and 1")
        if self.maximum_soil_depth_m <= 0:
            raise ValueError("maximum_soil_depth_m must be positive")
        if self.weathering_depth_scale_m < 0:
            raise ValueError("weathering_depth_scale_m cannot be negative")
        if self.alluvial_depth_scale_m < 0:
            raise ValueError("alluvial_depth_scale_m cannot be negative")


@dataclass(frozen=True)
class VegetationConfig:
    maximum_productivity_kg_m2_year: float = 2.4
    tree_establishment_temperature_c: float = 6.0
    tree_establishment_moisture: float = 0.38
    minimum_growing_temperature_c: float = 5.0

    def validate(self) -> None:
        if self.maximum_productivity_kg_m2_year <= 0:
            raise ValueError("maximum_productivity_kg_m2_year must be positive")
        if not -10 <= self.tree_establishment_temperature_c <= 25:
            raise ValueError("tree_establishment_temperature_c must be between -10 and 25")
        if not 0 <= self.tree_establishment_moisture <= 1:
            raise ValueError("tree_establishment_moisture must be between 0 and 1")
        if not -10 <= self.minimum_growing_temperature_c <= 20:
            raise ValueError("minimum_growing_temperature_c must be between -10 and 20")


@dataclass(frozen=True)
class LandMovementMode:
    """Hours per km = (1 / speed) * (1 + (slope / scale) ** exponent + wet and cover penalties)."""
    speed_kmh: float
    slope_scale_m_per_km: float
    slope_exponent: float
    wet_penalty: float
    obstruction_penalty: float

    def validate(self) -> None:
        values = (self.speed_kmh, self.slope_scale_m_per_km, self.slope_exponent)
        if any(not np.isfinite(value) or value <= 0 for value in values):
            raise ValueError("land movement speed, slope scale, and exponent must be positive")
        if any(not np.isfinite(value) or value < 0 for value in (self.wet_penalty, self.obstruction_penalty)):
            raise ValueError("land movement penalties must be finite and nonnegative")


@dataclass(frozen=True)
class PopulationGeographyConfig:
    """Versioned assumptions for geography of support and movement, not history."""
    package_id: str = "population-geography.late-preindustrial"
    version: str = "1.5.0"
    # Catalogue IDs for the reference human production scenario.
    food_technology_id: str = "technology.improved_preindustrial"
    reference_portfolio_id: str = "portfolio.diversified-reference"
    conservative_food_land_fraction: float = 0.55
    attainable_food_land_fraction: float = 0.75
    freshwater_access_decay_km: float = 45.0
    candidate_service_radius_km: float = 125.0
    candidate_min_support_people: float = 1.0
    local_catchment_budget_hours: float = 36.0
    bulk_catchment_budget_hours: float = 180.0
    maximum_land_link_km: float = 650.0
    maximum_water_link_km: float = 1400.0
    harbour_candidate_threshold: float = 0.58
    harbour_role_threshold: float = 0.42
    port_role_threshold: float = 0.55
    harbour_candidate_min_support_people: float = 250.0
    general_neighbor_count: int = 4
    mode_neighbor_count: int = 4
    # Minimum resource-potential navigability for inland water movement; lakes always qualify.
    navigable_water_threshold: float = 0.25
    # Resource id -> weight.  Candidate-centre scores are multiplied by
    # 1 + sum(weight * potential), so a resource can pull centres towards it.
    resource_attraction_weights: dict[str, float] = field(default_factory=dict)

    # Freshwater: dependable surface-water sources, decaying with routed distance.
    freshwater_discharge_response_m3_s: float = 30.0
    freshwater_runoff_scale_mm: float = 300.0
    freshwater_runoff_reliability_floor: float = 0.25
    freshwater_local_runoff_cap: float = 0.82

    # Support: constraints applied to food support.
    support_thermal_optimum_c: float = 13.0
    support_thermal_width_c: float = 19.0
    support_growing_season_reference: float = 0.35
    support_workable_slope_scale_m_per_km: float = 85.0
    support_workable_slope_exponent: float = 1.7
    support_seasonal_cv_weight: float = 0.32
    support_hazard_waterlogging_weight: float = 0.25
    support_hazard_erosion_weight: float = 0.20
    support_freshwater_saturation: float = 0.65
    support_workable_floor: float = 0.35
    support_hazard_penalty: float = 0.65
    support_attainable_constraint_floor: float = 0.25
    support_attainable_constraint_gain: float = 0.9
    support_dense_fuel_saturation: float = 0.75
    support_dense_factor: float = 0.18

    # Movement: mode-specific natural costs, no constructed infrastructure.
    movement_foot: LandMovementMode = LandMovementMode(4.5, 180.0, 1.25, 0.6, 0.25)
    # Only the speeds of pack and improved-wagon travel move outcomes; their shape
    # and all unimproved-wagon terms are frozen in population_geography.py.
    movement_pack_speed_kmh: float = 4.0
    movement_wagon_improved_potential_speed_kmh: float = 4.2
    movement_shrub_obstruction_weight: float = 0.4
    movement_inland_water_speed_kmh: float = 7.0
    movement_inland_water_slope_scale_m_per_km: float = 30.0
    movement_barrier_reference_discharge_m3_s: float = 1000.0
    movement_ferry_high_flow_weight: float = 0.5
    movement_reliability_high_flow_weight: float = 0.4
    movement_reliability_wet_weight: float = 0.25

    # Candidate centres.
    candidate_concentrated_weight: float = 0.35
    candidate_min_density_people_km2: float = 1.5
    candidate_strategic_min_discharge_m3_s: float = 80.0
    candidate_strategic_min_ferry: float = 0.18
    candidate_productive_district_people: float = 1000.0

    # Potential connections.
    connection_min_land_fraction: float = 0.86
    connection_min_navigable_fraction: float = 0.65
    # Connection speeds disagree with the movement-field speeds (7 and 8 km/h); kept as found.
    connection_river_speed_kmh: float = 6.0
    connection_coastal_speed_kmh: float = 7.5
    connection_capacity_coastal: float = 1.0
    connection_capacity_river_or_lake: float = 0.8
    connection_capacity_wagon: float = 0.28
    connection_flow_cost_scale_hours: float = 24.0

    # Catchment entitlements.
    catchment_remote_tail: float = 1.25

    def validate(self) -> None:
        if not self.package_id or not self.version or not self.reference_portfolio_id:
            raise ValueError("population-geography package identities cannot be empty")
        if self.reference_portfolio_id not in REFERENCE_PORTFOLIOS:
            raise ValueError(f"unknown reference portfolio {self.reference_portfolio_id!r}")
        if self.food_technology_id not in TECHNOLOGIES:
            raise ValueError(f"unknown food technology {self.food_technology_id!r}")
        if not 0 < self.conservative_food_land_fraction <= self.attainable_food_land_fraction <= 1:
            raise ValueError("population-geography food land fractions must be ordered in (0, 1]")
        positive = (
            self.freshwater_access_decay_km,
            self.candidate_service_radius_km,
            self.candidate_min_support_people,
            self.local_catchment_budget_hours,
            self.bulk_catchment_budget_hours,
            self.maximum_land_link_km,
            self.maximum_water_link_km,
            self.harbour_candidate_min_support_people,
        )
        if any(not np.isfinite(value) or value <= 0 for value in positive):
            raise ValueError("population-geography physical scales must be positive and finite")
        for value in (
            self.harbour_candidate_threshold,
            self.harbour_role_threshold,
            self.port_role_threshold,
        ):
            if not 0 <= value <= 1:
                raise ValueError("population-geography harbour thresholds must be in [0, 1]")
        if self.harbour_role_threshold > self.port_role_threshold:
            raise ValueError("harbour role threshold cannot exceed port role threshold")
        if not 0 <= self.navigable_water_threshold <= 1:
            raise ValueError("navigable water threshold must be in [0, 1]")
        if any(not np.isfinite(weight) or weight < 0 for weight in self.resource_attraction_weights.values()):
            raise ValueError("resource attraction weights must be finite and non-negative")
        if (
            not isinstance(self.general_neighbor_count, int)
            or not isinstance(self.mode_neighbor_count, int)
            or self.general_neighbor_count < 1
            or self.mode_neighbor_count < 1
        ):
            raise ValueError("population-geography neighbor counts must be positive")
        self.movement_foot.validate()
        scales = {
            "freshwater_discharge_response_m3_s": self.freshwater_discharge_response_m3_s,
            "freshwater_runoff_scale_mm": self.freshwater_runoff_scale_mm,
            "support_thermal_width_c": self.support_thermal_width_c,
            "support_growing_season_reference": self.support_growing_season_reference,
            "support_workable_slope_scale_m_per_km": self.support_workable_slope_scale_m_per_km,
            "support_workable_slope_exponent": self.support_workable_slope_exponent,
            "support_freshwater_saturation": self.support_freshwater_saturation,
            "support_dense_fuel_saturation": self.support_dense_fuel_saturation,
            "movement_pack_speed_kmh": self.movement_pack_speed_kmh,
            "movement_wagon_improved_potential_speed_kmh": self.movement_wagon_improved_potential_speed_kmh,
            "movement_inland_water_speed_kmh": self.movement_inland_water_speed_kmh,
            "movement_inland_water_slope_scale_m_per_km": self.movement_inland_water_slope_scale_m_per_km,
            "movement_barrier_reference_discharge_m3_s": self.movement_barrier_reference_discharge_m3_s,
            "connection_river_speed_kmh": self.connection_river_speed_kmh,
            "connection_coastal_speed_kmh": self.connection_coastal_speed_kmh,
            "connection_flow_cost_scale_hours": self.connection_flow_cost_scale_hours,
            "catchment_remote_tail": self.catchment_remote_tail,
        }
        for name, value in scales.items():
            if not np.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be positive and finite")
        nonnegative = {
            "support_seasonal_cv_weight": self.support_seasonal_cv_weight,
            "support_dense_factor": self.support_dense_factor,
            "support_attainable_constraint_gain": self.support_attainable_constraint_gain,
            "movement_shrub_obstruction_weight": self.movement_shrub_obstruction_weight,
            "movement_reliability_high_flow_weight": self.movement_reliability_high_flow_weight,
            "movement_reliability_wet_weight": self.movement_reliability_wet_weight,
            "candidate_concentrated_weight": self.candidate_concentrated_weight,
            "candidate_min_density_people_km2": self.candidate_min_density_people_km2,
            "candidate_strategic_min_discharge_m3_s": self.candidate_strategic_min_discharge_m3_s,
            "candidate_productive_district_people": self.candidate_productive_district_people,
        }
        for name, value in nonnegative.items():
            if not np.isfinite(value) or value < 0:
                raise ValueError(f"{name} must be finite and nonnegative")
        fractions = {
            "freshwater_runoff_reliability_floor": self.freshwater_runoff_reliability_floor,
            "freshwater_local_runoff_cap": self.freshwater_local_runoff_cap,
            "support_hazard_waterlogging_weight": self.support_hazard_waterlogging_weight,
            "support_hazard_erosion_weight": self.support_hazard_erosion_weight,
            "support_workable_floor": self.support_workable_floor,
            "support_hazard_penalty": self.support_hazard_penalty,
            "support_attainable_constraint_floor": self.support_attainable_constraint_floor,
            "movement_ferry_high_flow_weight": self.movement_ferry_high_flow_weight,
            "candidate_strategic_min_ferry": self.candidate_strategic_min_ferry,
            "connection_min_land_fraction": self.connection_min_land_fraction,
            "connection_min_navigable_fraction": self.connection_min_navigable_fraction,
            "connection_capacity_coastal": self.connection_capacity_coastal,
            "connection_capacity_river_or_lake": self.connection_capacity_river_or_lake,
            "connection_capacity_wagon": self.connection_capacity_wagon,
        }
        for name, value in fractions.items():
            if not np.isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"{name} must be in [0, 1]")
        if not np.isfinite(self.support_thermal_optimum_c):
            raise ValueError("support_thermal_optimum_c must be finite")



FoodProductionSystemConfig = ProductionSystem


def _provisional_food_production_systems() -> tuple[ProductionSystem, ...]:
    """Return the canonical provisional systems without sharing mutable state."""
    return tuple(PRODUCTION_SYSTEMS.values())


@dataclass(frozen=True)
class AgricultureConfig:
    """Provisional, explicit environmental yield-response configuration."""
    production_systems: tuple[ProductionSystem, ...] = field(
        default_factory=_provisional_food_production_systems
    )
    calibration_status: str = "provisional"

    def validate(self) -> None:
        if self.calibration_status != "provisional":
            raise ValueError("agriculture calibration_status must remain 'provisional'")
        expected = {
            "grain", "pulses", "roots", "fruit",
            "managed_leafy_browse_forage", "browse_raised_meat",
        }
        ids = [system.id for system in self.production_systems]
        if len(ids) != len(set(ids)):
            raise ValueError("food production system ids must be unique")
        if set(ids) != expected:
            raise ValueError(f"agriculture production systems must be exactly {sorted(expected)}")
        for system in self.production_systems:
            system.validate()


@dataclass(frozen=True)
class NetworkDevelopmentConfig:
    """Regional selection rules; rounds are convergence steps, not dated years."""
    development_seed: int = 1
    rounds: int = 5
    local_link_budget_hours: float = 35.0
    max_cluster_span_km: float = 450.0
    max_cluster_members: int = 8
    max_partners: int = 3
    participation_fraction: float = 0.25
    exchange_strength: float = 1.0
    exchange_cost_scale_hours: float = 100.0
    resource_complementarity: float = 3.0
    participation_burden: float = 0.02
    friction_reduction: float = 0.45
    variation_fraction: float = 0.15
    sustained_activity_fraction: float = 0.01
    profile_resources: tuple[str, ...] = (
        "salt", "iron", "construction_timber", "fuelwood", "copper",
        "giant_pulp", "shed_keratin", "carcass_salvage",
    )

    def validate(self) -> None:
        import math
        if isinstance(self.development_seed, bool) or not isinstance(self.development_seed, int):
            raise ValueError("development_seed must be an integer")
        for name in ("rounds", "max_cluster_members", "max_partners"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        for name in ("local_link_budget_hours", "max_cluster_span_km", "exchange_cost_scale_hours"):
            value = getattr(self, name)
            if not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be positive and finite")
        for name in ("participation_fraction", "exchange_strength", "resource_complementarity",
                     "participation_burden", "friction_reduction", "variation_fraction",
                     "sustained_activity_fraction"):
            value = getattr(self, name)
            if not math.isfinite(value):
                raise ValueError(f"{name} must be finite")
            if name in ("exchange_strength", "resource_complementarity"):
                if value < 0:
                    raise ValueError(f"{name} must be nonnegative")
            elif not 0 <= value <= 1:
                raise ValueError(f"{name} must be in [0, 1]")
        if not self.profile_resources or len(set(self.profile_resources)) != len(self.profile_resources):
            raise ValueError("profile_resources must contain unique resource ids")


@dataclass(frozen=True)
class SettlementSnapshotConfig:
    snapshot_seed: int = 1
    population_fraction_of_support: float = 0.2
    urban_share: float = 0.08
    rural_centre_share: float = 0.01
    centre_concentration: float = 0.5
    minimum_mapped_population: float = 500.0
    persistence_strength: float = 0.25

    def validate(self) -> None:
        if isinstance(self.snapshot_seed, bool) or not isinstance(self.snapshot_seed, int):
            raise ValueError("snapshot_seed must be an integer")
        for name in ("population_fraction_of_support", "urban_share", "rural_centre_share", "centre_concentration"):
            value = getattr(self, name)
            if not np.isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"{name} must be in [0, 1]")
        if self.urban_share + self.rural_centre_share > 1:
            raise ValueError("urban_share and rural_centre_share must sum to at most 1")
        for name in ("minimum_mapped_population", "persistence_strength"):
            value = getattr(self, name)
            if not np.isfinite(value) or value < 0:
                raise ValueError(f"{name} must be nonnegative and finite")
        if self.minimum_mapped_population <= 0:
            raise ValueError("minimum_mapped_population must be positive")
        if self.persistence_strength > 1:
            raise ValueError("persistence_strength must be at most 1")


@dataclass(frozen=True)
class WorldConfig:
    width_km: float = 8000
    height_km: float = 5000
    grid_width: int = 320
    grid_height: int = 200
    seed: int = 12345
    generator_version: str = "0.21.0"
    landscape_foundation: LandscapeFoundationConfig = field(default_factory=LandscapeFoundationConfig)
    climate: ClimateConfig = field(default_factory=ClimateConfig)
    hydrology: HydrologyConfig = field(default_factory=HydrologyConfig)
    surface_and_soil: SurfaceAndSoilConfig = field(default_factory=SurfaceAndSoilConfig)
    vegetation: VegetationConfig = field(default_factory=VegetationConfig)
    agriculture: AgricultureConfig = field(default_factory=AgricultureConfig)
    ecological_features: EcologicalFeaturesConfig = field(default_factory=EcologicalFeaturesConfig)
    volcanism: VolcanismConfig = field(default_factory=VolcanismConfig)
    fishing: FishingConfig = field(default_factory=FishingConfig)
    resource_potential: ResourcePotentialConfig = field(default_factory=ResourcePotentialConfig)
    sailing: SailingConfig = field(default_factory=SailingConfig)
    population_geography: PopulationGeographyConfig = field(default_factory=PopulationGeographyConfig)
    network_development: NetworkDevelopmentConfig = field(default_factory=NetworkDevelopmentConfig)
    settlement_snapshot: SettlementSnapshotConfig = field(default_factory=SettlementSnapshotConfig)

    def validate(self) -> None:
        if self.width_km <= 0 or self.height_km <= 0:
            raise ValueError("World dimensions must be positive")
        if self.grid_width < 4 or self.grid_height < 4:
            raise ValueError("Grid dimensions must be at least 4")
        if not self.generator_version:
            raise ValueError("generator_version cannot be empty")
        self.landscape_foundation.validate()
        self.climate.validate()
        self.hydrology.validate()
        self.surface_and_soil.validate()
        self.vegetation.validate()
        self.agriculture.validate()
        self.ecological_features.validate()
        self.volcanism.validate()
        self.fishing.validate()
        self.resource_potential.validate()
        self.sailing.validate()
        self.population_geography.validate()
        self.network_development.validate()
        self.settlement_snapshot.validate()


@dataclass(frozen=True)
class Plate:
    id: int
    seed_x_km: float
    seed_y_km: float
    motion_x: float
    motion_y: float
    crust: str


@dataclass(frozen=True)
class Boundary:
    id: int
    plate_a: int
    plate_b: int
    x_km: float
    y_km: float
    tangent_x: float
    tangent_y: float
    normal_x: float
    normal_y: float
    type: str


@dataclass(frozen=True)
class TectonicsLayer:
    plates: list[Plate]
    boundaries: list[Boundary]
    plate_ids: np.ndarray
    crust: np.ndarray


@dataclass(frozen=True)
class ElevationLayer:
    base_elevation_m: np.ndarray
    tectonic_effect_m: np.ndarray
    regional_variation_m: np.ndarray
    terrain_detail_m: np.ndarray
    unclipped_elevation_m: np.ndarray
    elevation_clip_adjustment_m: np.ndarray
    elevation_m: np.ndarray
    nearest_boundary_id: np.ndarray
    slope_m_per_km: np.ndarray


@dataclass(frozen=True)
class ClimateLayer:
    latitude_deg: np.ndarray
    temperature_latitude_c: np.ndarray
    temperature_elevation_effect_c: np.ndarray
    temperature_ocean_effect_c: np.ndarray
    annual_temperature_c: np.ndarray
    seasonal_temperature_amplitude_c: np.ndarray
    continentality: np.ndarray
    wind_x: np.ndarray
    wind_y: np.ndarray
    atmospheric_moisture: np.ndarray
    background_precipitation_mm: np.ndarray
    orographic_precipitation_mm: np.ndarray
    annual_precipitation_mm: np.ndarray
    seasonal_precipitation_mm: np.ndarray
    ocean_current_u_ms: np.ndarray | None = None
    ocean_current_v_ms: np.ndarray | None = None
    ocean_current_speed_ms: np.ndarray | None = None
    ocean_sst_anomaly_c: np.ndarray | None = None
    ocean_current_temperature_effect_c: np.ndarray | None = None
    ocean_gyre_streamfunction: np.ndarray | None = None
    ocean_basin_id: np.ndarray | None = None
    seasonal_wind_x: np.ndarray | None = None
    seasonal_wind_y: np.ndarray | None = None
    seasonal_upwelling_index: np.ndarray | None = None
    annual_upwelling_index: np.ndarray | None = None


@dataclass(frozen=True)
class RiverNode:
    id: int
    x_index: int
    y_index: int
    kind: str
    discharge_m3_s: float
    lake_id: int | None = None


@dataclass(frozen=True)
class Lake:
    id: int
    outlet_x: int
    outlet_y: int
    downstream_x: int
    downstream_y: int
    surface_elevation_m: float
    max_depth_m: float
    area_km2: float


@dataclass(frozen=True)
class RiverSegment:
    id: int
    upstream_node_id: int
    downstream_node_id: int
    watershed_id: int
    length_km: float
    mean_discharge_m3_s: float
    max_discharge_m3_s: float
    cells: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class SecondaryRiverReach:
    id: str
    upstream_x: int
    upstream_y: int
    downstream_x: int
    downstream_y: int
    watershed_id: int
    length_km: float
    mean_discharge_m3_s: float
    high_flow_discharge_m3_s: float
    effective_width_m: float
    effective_channel_area_km2: float
    perenniality_index: float


@dataclass(frozen=True)
class Estuary:
    id: str
    mouth_x: int
    mouth_y: int
    ocean_x: int
    ocean_y: int
    watershed_id: int
    mean_discharge_m3_s: float
    high_flow_discharge_m3_s: float
    effective_area_km2: float
    allocated_area_km2: float
    freshwater_influence: float
    sediment_delivery_index: float
    coastal_lowland_response: float


@dataclass(frozen=True)
class HydrologyLayer:
    filled_elevation_m: np.ndarray
    lake_depth_m: np.ndarray
    lake_id: np.ndarray
    enclosed_basin_id: np.ndarray
    enclosed_basins: list[dict]
    downstream_x: np.ndarray
    downstream_y: np.ndarray
    flow_accumulation_cells: np.ndarray
    stream_order: np.ndarray
    local_runoff_mm: np.ndarray
    discharge_m3_s: np.ndarray
    seasonal_discharge_m3_s: np.ndarray
    seasonal_local_runoff_mm: np.ndarray
    seasonal_temperature_c: np.ndarray
    seasonal_rain_mm: np.ndarray
    seasonal_snow_mm: np.ndarray
    seasonal_snowmelt_mm: np.ndarray
    seasonal_evapotranspiration_mm: np.ndarray
    seasonal_snow_storage_end_mm: np.ndarray
    seasonal_groundwater_storage_end_mm: np.ndarray
    seasonal_proxy_melt_mm: np.ndarray
    seasonal_budget_maximum_error_mm: float
    high_flow_ratio: np.ndarray
    low_flow_ratio: np.ndarray
    perenniality_index: np.ndarray
    watershed_id: np.ndarray
    river_segment_id: np.ndarray
    secondary_river_reach_id: np.ndarray
    secondary_channel_length_km: np.ndarray
    secondary_channel_width_m: np.ndarray
    secondary_channel_area_km2: np.ndarray
    # Bit ``1 << i`` set when the cell fails rule ``secondary_channel_exclusion_names[i]``.
    secondary_channel_exclusion_flags: np.ndarray
    secondary_channel_exclusion_names: tuple[str, ...]
    geomorphic_floodplain_fraction: np.ndarray
    seasonally_inundated_fraction: np.ndarray
    inundation_duration_fraction: np.ndarray
    floodplain_aquatic_area_equivalent_km2: np.ndarray
    estuary_id: np.ndarray
    estuary_area_km2: np.ndarray
    surface_class_code: np.ndarray
    surface_class_names: tuple[str, ...]
    major_channel: np.ndarray
    major_channel_width_m: np.ndarray
    lakes: list[Lake]
    river_nodes: list[RiverNode]
    river_segments: list[RiverSegment]
    secondary_river_reaches: list[SecondaryRiverReach]
    estuaries: list[Estuary]


@dataclass(frozen=True)
class TectonicZone:
    id: str
    plate_a_id: int
    plate_b_id: int
    boundary_type: str
    setting: str
    activity: float
    deformation_width_km: float
    side_a_role: str
    side_b_role: str
    boundary_ids: tuple[int, ...]


@dataclass(frozen=True)
class GeologicEpisode:
    id: str
    scope_id: str
    kind: str
    start_myr_ago: float
    end_myr_ago: float
    intensity: float


@dataclass(frozen=True)
class BedrockProvince:
    id: str
    plate_id: int
    seed_x_km: float
    seed_y_km: float
    origin: str
    age_myr: float
    primary_lithology: str
    secondary_lithology: str | None
    episode_ids: tuple[str, ...]


@dataclass(frozen=True)
class BedrockLayer:
    tectonic_zones: list[TectonicZone]
    episodes: list[GeologicEpisode]
    provinces: list[BedrockProvince]
    province_index: np.ndarray
    tectonic_zone_index: np.ndarray
    boundary_distance_km: np.ndarray
    lithology_code: np.ndarray
    lithology_names: tuple[str, ...]
    hardness: np.ndarray
    chemical_weatherability: np.ndarray
    fracture_permeability: np.ndarray
    base_cation_supply: np.ndarray
    carbonate_fraction: np.ndarray
    clay_yield: np.ndarray
    silica_fraction: np.ndarray
    geothermal_activity: np.ndarray


@dataclass(frozen=True)
class LandscapeFoundationLayer:
    tectonics: TectonicsLayer
    elevation: ElevationLayer
    bedrock: BedrockLayer


@dataclass(frozen=True)
class SurfaceLayer:
    erosion_potential: np.ndarray
    sediment_flux_index: np.ndarray
    deposition_index: np.ndarray
    # log1p(flow accumulation), normalized by the world maximum; the alluvium rule reads it.
    flow_concentration_index: np.ndarray
    parent_material_code: np.ndarray
    parent_material_names: tuple[str, ...]


@dataclass(frozen=True)
class SoilLayer:
    soil_depth_m: np.ndarray
    sand_fraction: np.ndarray
    silt_fraction: np.ndarray
    clay_fraction: np.ndarray
    coarse_fragment_fraction: np.ndarray
    ph: np.ndarray
    base_saturation: np.ndarray
    mineral_nutrient_supply: np.ndarray
    permeability_mm_h: np.ndarray
    available_water_capacity_mm: np.ndarray
    drainage_code: np.ndarray
    drainage_names: tuple[str, ...]
    waterlogging_fraction: np.ndarray
    salinity: np.ndarray
    erosion_risk: np.ndarray
    carbon_storage_capacity_kg_m2: np.ndarray
    soil_class_code: np.ndarray
    soil_class_names: tuple[str, ...]


@dataclass(frozen=True)
class SurfaceAndSoilLayer:
    surface: SurfaceLayer
    soil: SoilLayer


@dataclass(frozen=True)
class VegetationLayer:
    growing_season_fraction: np.ndarray
    moisture_availability: np.ndarray
    nutrient_availability: np.ndarray
    potential_productivity_kg_m2_year: np.ndarray
    tree_cover_fraction: np.ndarray
    shrub_cover_fraction: np.ndarray
    grass_cover_fraction: np.ndarray
    bare_ground_fraction: np.ndarray
    potential_biomass_kg_m2: np.ndarray
    flammability: np.ndarray
    biome_code: np.ndarray
    biome_names: tuple[str, ...]


@dataclass(frozen=True)
class FoodProductionPotential:
    realized_yield_kg_per_ha_year: np.ndarray
    temperature_suitability: np.ndarray
    growing_season_suitability: np.ndarray
    moisture_suitability: np.ndarray
    nutrient_suitability: np.ndarray
    slope_suitability: np.ndarray
    waterlogging_suitability: np.ndarray
    salinity_suitability: np.ndarray
    limiting_factor_code: np.ndarray


@dataclass(frozen=True)
class FoodProductionPotentialLayer:
    """Environmental annual yields only; no allocation, losses, or consumption."""
    by_category: dict[str, FoodProductionPotential]
    limiting_factor_names: tuple[str, ...]
    land_capability_fractions: dict[str, np.ndarray] = field(default_factory=dict)
    dry_land_fraction: np.ndarray | None = None
    shore_tile_count: int = 0
    shore_fraction_rule_version: str | None = None

    @property
    def realized_yield_kg_per_ha_year(self) -> dict[str, np.ndarray]:
        return {key: value.realized_yield_kg_per_ha_year for key, value in self.by_category.items()}


@dataclass
class World:
    config: WorldConfig
    landscape_foundation: LandscapeFoundationLayer
    climate: ClimateLayer
    hydrology: HydrologyLayer
    surface_and_soil: SurfaceAndSoilLayer
    vegetation: VegetationLayer
    food_production_potential: FoodProductionPotentialLayer
    resource_potential: ResourcePotentialLayer
    sailing: SailingLayer
    population_geography: "PopulationGeographyLayer"
    network_development: "NetworkDevelopmentLayer"
    settlement_snapshot: "SettlementSnapshotLayer"
    layer_seeds: dict[str, int]
    timings: dict[str, float] = field(default_factory=dict)
    ecological_features: EcologicalFeaturesLayer | None = None
    volcanism: VolcanismLayer | None = None
    _fishing_access: WorldFishingAccess | None = field(
        default=None, init=False, repr=False, compare=False
    )
    _resource_signals: dict[str, np.ndarray] | None = field(
        default=None, init=False, repr=False, compare=False
    )

    @property
    def topology(self) -> CylindricalTopology:
        c = self.config
        return CylindricalTopology(c.width_km, c.height_km, c.grid_width, c.grid_height)

    @property
    def tectonics(self) -> TectonicsLayer:
        return self.landscape_foundation.tectonics

    @property
    def elevation(self) -> ElevationLayer:
        return self.landscape_foundation.elevation

    @property
    def bedrock(self) -> BedrockLayer:
        return self.landscape_foundation.bedrock

    @property
    def surface(self) -> SurfaceLayer:
        return self.surface_and_soil.surface

    @property
    def soil(self) -> SoilLayer:
        return self.surface_and_soil.soil

    # These conveniences preserve the original query surface while each layer
    # owns its state explicitly.
    @property
    def plates(self) -> list[Plate]:
        return self.tectonics.plates

    @property
    def boundaries(self) -> list[Boundary]:
        return self.tectonics.boundaries

    @property
    def plate_ids(self) -> np.ndarray:
        return self.tectonics.plate_ids

    @property
    def crust(self) -> np.ndarray:
        return self.tectonics.crust

    @property
    def base_elevation_m(self) -> np.ndarray:
        return self.elevation.base_elevation_m

    @property
    def tectonic_effect_m(self) -> np.ndarray:
        return self.elevation.tectonic_effect_m

    @property
    def regional_variation_m(self) -> np.ndarray:
        return self.elevation.regional_variation_m

    @property
    def terrain_detail_m(self) -> np.ndarray:
        return self.elevation.terrain_detail_m

    @property
    def unclipped_elevation_m(self) -> np.ndarray:
        return self.elevation.unclipped_elevation_m

    @property
    def elevation_clip_adjustment_m(self) -> np.ndarray:
        return self.elevation.elevation_clip_adjustment_m

    @property
    def elevation_m(self) -> np.ndarray:
        return self.elevation.elevation_m

    @property
    def nearest_boundary_id(self) -> np.ndarray:
        return self.elevation.nearest_boundary_id

    @property
    def annual_temperature_c(self) -> np.ndarray:
        return self.climate.annual_temperature_c

    @property
    def annual_precipitation_mm(self) -> np.ndarray:
        return self.climate.annual_precipitation_mm

    @property
    def discharge_m3_s(self) -> np.ndarray:
        return self.hydrology.discharge_m3_s

    @property
    def watershed_id(self) -> np.ndarray:
        return self.hydrology.watershed_id

    @property
    def lithology_code(self) -> np.ndarray:
        return self.bedrock.lithology_code

    @property
    def soil_depth_m(self) -> np.ndarray:
        return self.soil.soil_depth_m

    @property
    def biome_code(self) -> np.ndarray:
        return self.vegetation.biome_code

    def _cell_at(self, x_km: float, y_km: float) -> tuple[int, int]:
        return self.topology.cell_at(x_km, y_km)

    def get_elevation(self, x_km: float, y_km: float) -> float:
        x, y = self._cell_at(x_km, y_km)
        return float(self.elevation.elevation_m[y, x])

    def get_plate(self, x_km: float, y_km: float) -> Plate:
        x, y = self._cell_at(x_km, y_km)
        return self.tectonics.plates[int(self.tectonics.plate_ids[y, x])]

    def get_crust_type(self, x_km: float, y_km: float) -> str:
        x, y = self._cell_at(x_km, y_km)
        return str(self.tectonics.crust[y, x])

    def get_nearby_boundary(self, x_km: float, y_km: float) -> Boundary | None:
        x, y = self._cell_at(x_km, y_km)
        boundary_id = int(self.elevation.nearest_boundary_id[y, x])
        return self.tectonics.boundaries[boundary_id] if boundary_id >= 0 else None

    def get_temperature(self, x_km: float, y_km: float, day_of_year: float = 182.5) -> float:
        x, y = self._cell_at(x_km, y_km)
        mean = float(self.climate.annual_temperature_c[y, x])
        amplitude = float(self.climate.seasonal_temperature_amplitude_c[y, x])
        latitude = float(self.climate.latitude_deg[y, x])
        peak_day = 200.0 if latitude >= 0 else 17.5
        return mean + amplitude * float(np.cos(2 * np.pi * (day_of_year - peak_day) / 365.0))

    def get_precipitation(self, x_km: float, y_km: float, season: int | str | None = None) -> float:
        x, y = self._cell_at(x_km, y_km)
        if season is None:
            return float(self.climate.annual_precipitation_mm[y, x])
        names = {"winter": 0, "spring": 1, "summer": 2, "autumn": 3}
        index = names[season.lower()] if isinstance(season, str) else int(season)
        if not 0 <= index < 4:
            raise ValueError("season must be 0..3 or winter/spring/summer/autumn")
        return float(self.climate.seasonal_precipitation_mm[index, y, x])

    def get_prevailing_wind(self, x_km: float, y_km: float) -> tuple[float, float]:
        x, y = self._cell_at(x_km, y_km)
        return float(self.climate.wind_x[y, x]), float(self.climate.wind_y[y, x])

    def get_climate_summary(self, x_km: float, y_km: float) -> dict[str, float | str]:
        x, y = self._cell_at(x_km, y_km)
        temperature = float(self.climate.annual_temperature_c[y, x])
        precipitation = float(self.climate.annual_precipitation_mm[y, x])
        ocean = self.hydrology.surface_class_code[y, x] == SURFACE_OCEAN
        if ocean:
            if temperature < -2:
                description = "polar marine"
            elif temperature < 16:
                description = "cool marine"
            else:
                description = "warm marine"
            return {
                "description": description,
                "annual_temperature_c": temperature,
                "annual_precipitation_mm": precipitation,
            }
        if temperature < -5:
            thermal = "polar"
        elif temperature < 6:
            thermal = "cold"
        elif temperature < 18:
            thermal = "temperate"
        else:
            thermal = "warm"
        if precipitation < 250:
            moisture = "arid"
        elif precipitation < 600:
            moisture = "dry"
        elif precipitation < 1400:
            moisture = "humid"
        else:
            moisture = "wet"
        return {
            "description": f"{thermal} {moisture}",
            "annual_temperature_c": temperature,
            "annual_precipitation_mm": precipitation,
        }

    def get_watershed(self, x_km: float, y_km: float) -> int | None:
        x, y = self._cell_at(x_km, y_km)
        watershed = int(self.hydrology.watershed_id[y, x])
        return watershed if watershed >= 0 else None

    def get_downstream(self, x_km: float, y_km: float) -> tuple[float, float] | None:
        x, y = self._cell_at(x_km, y_km)
        downstream_x = int(self.hydrology.downstream_x[y, x])
        downstream_y = int(self.hydrology.downstream_y[y, x])
        if downstream_x < 0 or downstream_y < 0:
            return None
        return self.topology.cell_center(downstream_x, downstream_y)

    def get_river(self, x_km: float, y_km: float) -> RiverSegment | None:
        x, y = self._cell_at(x_km, y_km)
        segment_id = int(self.hydrology.river_segment_id[y, x])
        if segment_id < 0:
            return None
        return self.hydrology.river_segments[segment_id]

    def get_hydrology_summary(self, x_km: float, y_km: float) -> dict[str, float | int | bool | None]:
        x, y = self._cell_at(x_km, y_km)
        lake_id = int(self.hydrology.lake_id[y, x])
        river = self.get_river(x_km, y_km)
        return {
            "watershed_id": self.get_watershed(x_km, y_km),
            "discharge_m3_s": float(self.hydrology.discharge_m3_s[y, x]),
            "upstream_cells": int(self.hydrology.flow_accumulation_cells[y, x]),
            "stream_order": int(self.hydrology.stream_order[y, x]),
            "is_lake": lake_id >= 0,
            "lake_id": lake_id if lake_id >= 0 else None,
            "lake_depth_m": float(self.hydrology.lake_depth_m[y, x]),
            "river_segment_id": river.id if river is not None else None,
            "high_flow_ratio": float(self.hydrology.high_flow_ratio[y, x]),
            "low_flow_ratio": float(self.hydrology.low_flow_ratio[y, x]),
            "perenniality_index": float(self.hydrology.perenniality_index[y, x]),
            "secondary_river_reach_id": (
                int(self.hydrology.secondary_river_reach_id[y, x])
                if self.hydrology.secondary_river_reach_id[y, x] >= 0 else None
            ),
            "secondary_channel_area_km2": float(self.hydrology.secondary_channel_area_km2[y, x]),
            "geomorphic_floodplain_fraction": float(self.hydrology.geomorphic_floodplain_fraction[y, x]),
            "inundation_duration_fraction": float(self.hydrology.inundation_duration_fraction[y, x]),
            "floodplain_aquatic_area_equivalent_km2": float(
                self.hydrology.floodplain_aquatic_area_equivalent_km2[y, x]
            ),
            "estuary_id": (
                int(self.hydrology.estuary_id[y, x])
                if self.hydrology.estuary_id[y, x] >= 0 else None
            ),
            "estuary_area_km2": float(self.hydrology.estuary_area_km2[y, x]),
        }

    def get_bedrock(self, x_km: float, y_km: float) -> BedrockProvince:
        x, y = self._cell_at(x_km, y_km)
        return self.bedrock.provinces[int(self.bedrock.province_index[y, x])]

    def get_geology_summary(self, x_km: float, y_km: float) -> dict[str, Any]:
        x, y = self._cell_at(x_km, y_km)
        bedrock, surface = self.bedrock, self.surface
        zone_index = int(bedrock.tectonic_zone_index[y, x])
        return {
            "province_id": self.get_bedrock(x_km, y_km).id,
            "lithology": bedrock.lithology_names[int(bedrock.lithology_code[y, x])],
            "parent_material": surface.parent_material_names[int(surface.parent_material_code[y, x])],
            "tectonic_zone_id": bedrock.tectonic_zones[zone_index].id if zone_index >= 0 else None,
            "boundary_distance_km": float(bedrock.boundary_distance_km[y, x]),
            "hardness": float(bedrock.hardness[y, x]),
            "chemical_weatherability": float(bedrock.chemical_weatherability[y, x]),
            "fracture_permeability": float(bedrock.fracture_permeability[y, x]),
            "erosion_potential": float(surface.erosion_potential[y, x]),
            "deposition_index": float(surface.deposition_index[y, x]),
        }

    def get_soil(self, x_km: float, y_km: float) -> dict[str, Any]:
        x, y = self._cell_at(x_km, y_km)
        soil = self.soil
        return {
            "class": soil.soil_class_names[int(soil.soil_class_code[y, x])],
            "depth_m": float(soil.soil_depth_m[y, x]),
            "sand_fraction": float(soil.sand_fraction[y, x]),
            "silt_fraction": float(soil.silt_fraction[y, x]),
            "clay_fraction": float(soil.clay_fraction[y, x]),
            "ph": float(soil.ph[y, x]),
            "mineral_nutrient_supply": float(soil.mineral_nutrient_supply[y, x]),
            "drainage": soil.drainage_names[int(soil.drainage_code[y, x])],
            "available_water_capacity_mm": float(soil.available_water_capacity_mm[y, x]),
            "waterlogging_fraction": float(soil.waterlogging_fraction[y, x]),
            "salinity": float(soil.salinity[y, x]),
            "carbon_storage_capacity_kg_m2": float(soil.carbon_storage_capacity_kg_m2[y, x]),
        }

    def get_vegetation(self, x_km: float, y_km: float) -> dict[str, Any]:
        x, y = self._cell_at(x_km, y_km)
        vegetation = self.vegetation
        return {
            "biome": vegetation.biome_names[int(vegetation.biome_code[y, x])],
            "growing_season_fraction": float(vegetation.growing_season_fraction[y, x]),
            "moisture_availability": float(vegetation.moisture_availability[y, x]),
            "nutrient_availability": float(vegetation.nutrient_availability[y, x]),
            "potential_productivity_kg_m2_year": float(vegetation.potential_productivity_kg_m2_year[y, x]),
            "tree_cover_fraction": float(vegetation.tree_cover_fraction[y, x]),
            "shrub_cover_fraction": float(vegetation.shrub_cover_fraction[y, x]),
            "grass_cover_fraction": float(vegetation.grass_cover_fraction[y, x]),
            "bare_ground_fraction": float(vegetation.bare_ground_fraction[y, x]),
            "potential_biomass_kg_m2": float(vegetation.potential_biomass_kg_m2[y, x]),
            "flammability": float(vegetation.flammability[y, x]),
        }

    def get_food_production_potential(self, x_km: float, y_km: float) -> dict[str, Any]:
        """Return explainable gross environmental yield potentials for one cell."""
        x, y = self._cell_at(x_km, y_km)
        result: dict[str, Any] = {}
        references = {
            system.id: system.reference_yield_kg_per_ha_year
            for system in self.config.agriculture.production_systems
        }
        for category, potential in self.food_production_potential.by_category.items():
            code = int(potential.limiting_factor_code[y, x])
            result[category] = {
                "reference_yield_kg_per_ha_year": references[category],
                "realized_yield_kg_per_ha_year": float(potential.realized_yield_kg_per_ha_year[y, x]),
                "suitability": {
                    "temperature": float(potential.temperature_suitability[y, x]),
                    "growing_season": float(potential.growing_season_suitability[y, x]),
                    "moisture": float(potential.moisture_suitability[y, x]),
                    "nutrient": float(potential.nutrient_suitability[y, x]),
                    "slope": float(potential.slope_suitability[y, x]),
                    "waterlogging": float(potential.waterlogging_suitability[y, x]),
                    "salinity": float(potential.salinity_suitability[y, x]),
                },
                "limiting_factor": self.food_production_potential.limiting_factor_names[code],
            }
        result["land_capability_fractions"] = {
            name: float(values[y, x])
            for name, values in self.food_production_potential.land_capability_fractions.items()
        }
        if self.food_production_potential.dry_land_fraction is not None:
            result["dry_land_fraction"] = float(
                self.food_production_potential.dry_land_fraction[y, x])
        return result

    def resource_signals(self) -> dict[str, np.ndarray]:
        """Stage-7 signals plus each resource's pre-variation value as ``resource.<id>``.

        Built once with the stage's own input assembly and evaluator, so
        explanations read the same numbers the stage combined.
        """
        if self._resource_signals is None:
            from .resource_potential import evaluate_bases, resource_formulas, resource_signals, stage_inputs

            c = self.config
            normalization, entitlements = stage_inputs(
                self, foundation_config=c.landscape_foundation, hydrology_config=c.hydrology,
                surface_config=c.surface_and_soil, vegetation_config=c.vegetation,
                agriculture_config=c.agriculture, fishing_config=c.fishing, fishing_access=self.fishing_access(),
            )
            signals = resource_signals(
                c.resource_potential, self.elevation, self.climate, self.hydrology, self.bedrock,
                self.surface, self.soil, self.vegetation, self.food_production_potential,
                normalization=normalization, fishing_entitlements=entitlements,
                ecology=self.ecological_features,
            )
            bases = evaluate_bases(resource_formulas(c.resource_potential), signals)
            signals.update({f"resource.{key}": value for key, value in bases.items()})
            self._resource_signals = signals
        return self._resource_signals

    def get_resource_potential(self, x_km: float, y_km: float, resource_id: str) -> dict[str, Any]:
        """Explain one natural opportunity term by term, without implying production.

        The breakdown is the stage's declared formula evaluated at this cell:
        factors multiply to the pre-variation value, then regional variation,
        the spatial domain, and any exceptional formation lift give ``potential``.
        """
        from .resource_potential import (
            FORMATION_INFLUENCE_CUTOFF, NO_REGIONAL_VARIATION, SIGNALS_BY_ID, domain_mask,
            evaluate_factor, formation_influence, regional_multiplier, resource_formulas,
        )

        x, y = self._cell_at(x_km, y_km)
        try:
            definition = self.resource_potential.definitions[resource_id]
            value = float(self.resource_potential.by_resource[resource_id][y, x])
        except KeyError as error:
            raise ValueError(f"unknown resource_id {resource_id!r}") from error

        rc = self.config.resource_potential
        signals = self.resource_signals()
        formula = resource_formulas(rc)[resource_id]
        factors = []
        for factor in formula.factors:
            terms = []
            for term in factor.terms:
                signal_value = float(signals[term.signal][y, x])
                terms.append({
                    "signal": term.signal,
                    "label": SIGNALS_BY_ID[term.signal].label,
                    "weight": term.weight,
                    "inverted": term.inverted,
                    "signal_value": signal_value,
                    "contribution": term.weight * ((1 - signal_value) if term.inverted else signal_value),
                })
            cell_signals = {term.signal: signals[term.signal][y, x] for term in factor.terms}
            factors.append({
                "offset": factor.offset,
                "terms": terms,
                "clipped": factor.clip,
                "value": float(evaluate_factor(factor, cell_signals)),
            })
        base = float(signals[f"resource.{resource_id}"][y, x])
        multiplier = 1.0 if resource_id in NO_REGIONAL_VARIATION else float(regional_multiplier(
            self.elevation_m.shape, resource_id, rc, self.layer_seeds["resource_potential"],
        )[y, x])
        mask = domain_mask(definition, self.hydrology.surface_class_code)
        in_domain = mask is None or bool(mask[y, x])
        before_formations = float(np.clip(base * multiplier, 0.0, 1.0)) if in_domain else 0.0

        all_terms = [term for factor in factors for term in factor["terms"]]
        positive = sorted(
            (term for term in all_terms if term["contribution"] > 0),
            key=lambda term: (-term["contribution"], term["label"]),
        )[:3]
        if len(factors) > 1:
            # A product is held back most by its weakest factor.
            limiting = sorted(
                ({"name": " + ".join(term["label"] for term in factor["terms"]), "strength": 1 - factor["value"]}
                 for factor in factors if factor["value"] < 1),
                key=lambda item: (-item["strength"], item["name"]),
            )[:2]
        else:
            # A sum is held back most by the weighted inputs it is missing.
            limiting = sorted(
                ({"name": term["label"], "strength": abs(term["weight"]) - abs(term["contribution"])}
                 for term in all_terms if abs(term["weight"]) > abs(term["contribution"])),
                key=lambda item: (-item["strength"], item["name"]),
            )[:2]

        land = self.hydrology.surface_class_code == SURFACE_LAND
        formations = []
        for formation in self.resource_potential.exceptional_formations:
            if formation.resource_id != resource_id:
                continue
            influence = float(formation_influence(formation, land)[y, x])
            if influence >= FORMATION_INFLUENCE_CUTOFF:
                formations.append({"id": formation.id, "influence": influence, "explanation": formation.explanation})
        geology = self.get_geology_summary(x_km, y_km)
        return {
            "resource_id": resource_id,
            "display_name": definition.name,
            "family": definition.family,
            "interpretation": definition.interpretation,
            "potential": value,
            "formula": factors,
            "pre_variation_potential": base,
            "regional_variation_multiplier": multiplier,
            "in_spatial_domain": in_domain,
            "exceptional_formation_lift": value - before_formations,
            "strongest_positive_contributors": [
                {"name": term["label"], "strength": term["contribution"]} for term in positive
            ],
            "strongest_limiting_contributors": limiting,
            "natural_accessibility": {
                "workable terrain": float(signals["workable_terrain"][y, x]),
                "dry ground": 1 - float(signals["waterlogging"][y, x]),
                "surface water nearby": float(signals["surface_water_access"][y, x]),
            },
            "exceptional_formations": formations,
            "province_id": geology["province_id"],
            "lithology": geology["lithology"],
            "calibration_status": self.resource_potential.calibration_status,
            "known_omissions": list(self.resource_potential.omitted_constraints),
        }

    def estimate_carrying_capacity(
        self,
        x_km: float,
        y_km: float,
        species_id: str,
        scenario_id: str,
        technology_id: str,
    ) -> "CarryingCapacityResult":
        """Evaluate a canonical food scenario for one generated world cell."""
        from .agriculture import cell_food_environment
        from .carrying_capacity import estimate_carrying_capacity
        from .food_catalog import FOODS, SCENARIOS, SPECIES, TECHNOLOGIES

        try:
            species = SPECIES[species_id]
        except KeyError as error:
            raise ValueError(f"unknown species_id {species_id!r}") from error
        try:
            scenario = SCENARIOS[scenario_id]
        except KeyError as error:
            raise ValueError(f"unknown scenario_id {scenario_id!r}") from error
        try:
            technology = TECHNOLOGIES[technology_id]
        except KeyError as error:
            raise ValueError(f"unknown technology_id {technology_id!r}") from error

        production_systems = {
            system.id: system for system in self.config.agriculture.production_systems
        }
        return estimate_carrying_capacity(
            environment=cell_food_environment(self, x_km, y_km),
            species=species,
            scenario=scenario,
            technology=technology,
            foods=FOODS,
            production_systems=production_systems,
        )

    def fishing_access(self) -> "WorldFishingAccess":
        """Return the whole-world fishing entitlements, built once per world."""
        if self._fishing_access is None:
            from .fishing import build_world_fishing_access

            self._fishing_access = build_world_fishing_access(self, self.config.fishing)
        return self._fishing_access

    def get_resource_ledger(
        self,
        x_km: float,
        y_km: float,
        scenario_id: str,
        technology_id: str,
        *,
        include_fishing: bool = True,
    ) -> "ResourceLedger":
        """Build the species-independent annual ledger for one settlement cell."""
        from .agriculture import cell_food_environment
        from .fishing import fishing_flows_for_cell
        from .food_catalog import SCENARIOS, TECHNOLOGIES
        from .resource_ledger import build_resource_ledger

        try:
            scenario = SCENARIOS[scenario_id]
        except KeyError as error:
            raise ValueError(f"unknown scenario_id {scenario_id!r}") from error
        try:
            technology = TECHNOLOGIES[technology_id]
        except KeyError as error:
            raise ValueError(f"unknown technology_id {technology_id!r}") from error
        environment = cell_food_environment(self, x_km, y_km)
        production_systems = {
            system.id: system for system in self.config.agriculture.production_systems
        }
        flows = ()
        unused_aquatic = {}
        if include_fishing and environment.usable_land_fraction > 0:
            flows, unused_aquatic = fishing_flows_for_cell(
                self, environment.x_index, environment.y_index, technology,
                config=self.config.fishing, access=self.fishing_access(),
            )
        return build_resource_ledger(
            environment,
            scenario,
            technology,
            production_systems,
            additional_flows=flows,
            unused_aquatic_production_kg=unused_aquatic,
        )

    def evaluate_settlement(
        self,
        x_km: float,
        y_km: float,
        population_mix: dict[str, float],
        scenario_id: str,
        technology_id: str,
        *,
        include_fishing: bool = True,
    ) -> "SettlementResult":
        """Evaluate a fixed caller-supplied folk composition against a ledger."""
        from .food_catalog import FOODS, SPECIES
        from .settlement import evaluate_settlement

        ledger = self.get_resource_ledger(
            x_km,
            y_km,
            scenario_id,
            technology_id,
            include_fishing=include_fishing,
        )
        return evaluate_settlement(ledger, population_mix, SPECIES, FOODS)

    def get_biome(self, x_km: float, y_km: float) -> str:
        x, y = self._cell_at(x_km, y_km)
        return self.vegetation.biome_names[int(self.vegetation.biome_code[y, x])]

    def get_population_geography(self, x_km: float, y_km: float) -> dict[str, Any]:
        """Return inspectable potential support, movement, and catchment data."""
        x, y = self._cell_at(x_km, y_km)
        layer = self.population_geography
        support = layer.support
        movement = layer.movement
        local_index = int(layer.local_catchment_centre_index[y, x])
        bulk_index = int(layer.bulk_catchment_centre_index[y, x])
        return {
            "package_id": layer.package_id,
            "package_version": layer.package_version,
            "reference_portfolio_id": layer.reference_portfolio_id,
            "support": {
                name: float(getattr(support, name)[y, x])
                for name in support.__dataclass_fields__
                if name != "local_food"
            },
            "local_food": {
                name: getattr(support.local_food, name)[y, x].item()
                for name in ("people", "nutrient_ceiling_people", "constraint_mask", "stored_kg",
                             "available_labour_hours", "fish_kg")
            },
            "movement": {
                name: (float(value[y, x]) if np.isfinite(value[y, x]) else None)
                for name in movement.__dataclass_fields__
                for value in (getattr(movement, name),)
            },
            "local_catchment_centre_id": layer.candidates[local_index].id if local_index >= 0 else None,
            "bulk_catchment_centre_id": layer.candidates[bulk_index].id if bulk_index >= 0 else None,
            "primary_entitlement_fraction": float(layer.primary_entitlement_fraction[y, x]),
            "unassigned_support_fraction": float(layer.unassigned_support_fraction[y, x]),
            "interpretation": "geographical opportunity and technological feasibility; no settlement or infrastructure is instantiated",
        }

    def summary(self) -> dict[str, Any]:
        # Summary land includes lakes: everything that is not ocean.
        land = self.hydrology.surface_class_code != SURFACE_OCEAN
        cell_area_km2 = self.topology.cell_width_km * self.topology.cell_height_km
        lake = self.hydrology.surface_class_code == SURFACE_LAKE
        return {
            "land_fraction": float(np.mean(land)),
            "elevation_min_m": float(np.min(self.elevation.elevation_m)),
            "elevation_max_m": float(np.max(self.elevation.elevation_m)),
            "boundary_counts": {
                kind: sum(b.type == kind for b in self.tectonics.boundaries)
                for kind in ("convergent", "divergent", "transform", "weak")
            },
            "temperature_min_c": float(np.min(self.climate.annual_temperature_c)),
            "temperature_max_c": float(np.max(self.climate.annual_temperature_c)),
            "precipitation_min_mm": float(np.min(self.climate.annual_precipitation_mm)),
            "precipitation_max_mm": float(np.max(self.climate.annual_precipitation_mm)),
            "watershed_count": int(np.max(self.hydrology.watershed_id)) + 1,
            "lake_count": len(self.hydrology.lakes),
            "lake_area_km2": float(np.count_nonzero(lake) * cell_area_km2),
            "river_segment_count": len(self.hydrology.river_segments),
            "river_length_km": float(sum(s.length_km for s in self.hydrology.river_segments)),
            "secondary_river_reach_count": len(self.hydrology.secondary_river_reaches),
            "secondary_river_length_km": float(sum(
                reach.length_km for reach in self.hydrology.secondary_river_reaches
            )),
            "secondary_channel_area_km2": float(np.sum(self.hydrology.secondary_channel_area_km2)),
            "floodplain_aquatic_area_equivalent_km2": float(np.sum(
                self.hydrology.floodplain_aquatic_area_equivalent_km2
            )),
            "estuary_count": len(self.hydrology.estuaries),
            "estuary_area_km2": float(sum(
                estuary.allocated_area_km2 for estuary in self.hydrology.estuaries
            )),
            "maximum_discharge_m3_s": float(np.max(self.hydrology.discharge_m3_s)),
            "tectonic_zone_count": len(self.bedrock.tectonic_zones),
            "bedrock_province_count": len(self.bedrock.provinces),
            "mean_land_soil_depth_m": float(np.mean(self.soil.soil_depth_m[land])),
            "mean_land_productivity_kg_m2_year": float(np.mean(self.vegetation.potential_productivity_kg_m2_year[land])),
            "biome_count": int(np.unique(self.vegetation.biome_code[land]).size),
            "mean_land_grain_potential_yield_kg_per_ha_year": float(np.mean(
                self.food_production_potential.by_category["grain"].realized_yield_kg_per_ha_year[land]
            )),
            "resource_exceptional_formation_count": len(self.resource_potential.exceptional_formations),
            "candidate_population_centre_count": len(self.population_geography.candidates),
            "potential_connection_count": len(self.population_geography.connections),
            "occupied_settlement_count": len(self.settlement_snapshot.settlements),
            "settled_population_reference_people": self.settlement_snapshot.settled_reference_people,
            "urban_population_reference_people": self.settlement_snapshot.urban_reference_people,
            "rural_centre_population_reference_people": self.settlement_snapshot.rural_centre_reference_people,
            "dispersed_population_reference_people": self.settlement_snapshot.dispersed_reference_people,
            "estimated_rural_village_count": sum(item.estimated_villages for item in self.settlement_snapshot.rural_place_estimates),
            "estimated_rural_hamlet_count": sum(item.estimated_hamlets for item in self.settlement_snapshot.rural_place_estimates),
            "developed_link_count": sum(item.selected for item in self.network_development.links),
            "developed_support_people": self.network_development.developed_support_people,
            "dispersed_assigned_support_people": self.network_development.dispersed_support_people,
            "conservative_supported_population": float(np.sum(
                self.population_geography.support.conservative_support_people
            )),
            "unassigned_supported_population": float(np.sum(
                self.population_geography.support.conservative_support_people
                * self.population_geography.unassigned_support_fraction
            )),
        }

    def metadata(self) -> dict[str, Any]:
        c = self.config
        return {
            "seed": c.seed,
            "generator_version": c.generator_version,
            "layer_seeds": self.layer_seeds.copy(),
            "topology": "cylindrical",
            "width_km": c.width_km,
            "height_km": c.height_km,
            "grid_width": c.grid_width,
            "grid_height": c.grid_height,
            "cell_width_km": self.topology.cell_width_km,
            "cell_height_km": self.topology.cell_height_km,
            "sea_level_m": c.landscape_foundation.elevation.sea_level_m,
            "config": asdict(c),
        }
