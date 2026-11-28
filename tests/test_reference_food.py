import unittest

import numpy as np

from backend.catalogue_reference import run_production_runtime
from backend.export import compact_ocean_columns, world_to_dict
from backend.food_service import evaluate_tile_food, food_inputs_export
from backend.food_catalog import PRODUCTION_SYSTEMS, REFERENCE_PORTFOLIOS, TECHNOLOGIES
from backend.generation import generate_world
from backend.reference_food import (
    CONSTRAINTS, MEAT, WATER_TYPES, ReferenceFlow, flexible_support, reference_options, reference_support,
)
from backend.world import FishingConfig, WorldConfig


def source(food, stored, labour):
    return ReferenceFlow("food", food, "cultivable_fields", 1, 0, stored, stored, 0, 0, 0, stored, labour)


class ReferenceFoodTests(unittest.TestCase):
    def test_flexible_plan_reassigns_failed_crop_area_without_expanding_the_cap(self):
        portfolio = REFERENCE_PORTFOLIOS["portfolio.diversified-reference"]
        technology = TECHNOLOGIES["technology.baseline"]
        _, options = reference_options(portfolio, PRODUCTION_SYSTEMS)
        keys = [option["id"] for option in options]
        pools = {name: np.array([value, value]) for name, value in {
            "cultivable_fields": 0.7, "marginal_upland": 0.3, "wet_ground": 0, "orchard_ground": 0,
        }.items()}
        # The first tile has productive millet. The second has only a trace of
        # millet and browse, so neither option can meet the labour allowance.
        yields = {name: np.zeros(2) for name in PRODUCTION_SYSTEMS}
        yields.update(pearl_millet=np.array([4000.0, 1.0]))
        yields[MEAT] = np.array([0.0, 15.0])
        result = flexible_support(100, pools, yields, {kind: np.zeros(2) for kind in WATER_TYPES},
                                  portfolio, technology, PRODUCTION_SYSTEMS, FishingConfig())
        self.assertAlmostEqual(result.allocation[keys.index("pearl_millet"), 0], 100 * 0.7 * 0.58)
        self.assertEqual(result.allocation[keys.index("grain.cultivable_fields"), 0], 0)
        self.assertEqual(result.allocation[keys.index("pulses.cultivable_fields"), 0], 0)
        self.assertGreater(result.people[0], 0)
        self.assertEqual(result.people[1], 0)
        self.assertEqual(result.constraint_mask[1], 1 << CONSTRAINTS.index("labour"))
        self.assertEqual(result.allocation[:, 1].sum(), 0)
        self.assertEqual(result.available_labour_hours[1], 0)

    def test_nutrition_and_labour_constrain_available_food(self):
        foods = (
            source("food.grain", 1000, 100_000),
            source("food.pulse", 1000, 100_000),
        )
        unconstrained = reference_support(tuple(
            source(item.food_id, item.stored, 0) for item in foods
        ))
        self.assertGreater(unconstrained.people, 0)
        self.assertEqual(int(unconstrained.constraint_mask), 1 << CONSTRAINTS.index("fat"))
        expensive = reference_support(foods)
        self.assertEqual(expensive.people, 0)
        self.assertEqual(int(expensive.constraint_mask), 1 << CONSTRAINTS.index("labour"))
        mixed_cost = reference_support((
            source("food.grain", 1000, 1_000_000), source("food.pulse", 1000, 0),
        ))
        self.assertGreater(mixed_cost.people, 0)
        self.assertLess(mixed_cost.people, unconstrained.people)
        self.assertTrue(int(mixed_cost.constraint_mask) & 1 << CONSTRAINTS.index("labour"))
        empty = reference_support((source("food.grain", 0, 0),))
        self.assertEqual(int(empty.constraint_mask), 1 << CONSTRAINTS.index("no_food"))

    def test_food_trace_and_catchment_reconcile_with_the_export(self):
        world = generate_world(config=WorldConfig(
            width_km=800, height_km=500, grid_width=32, grid_height=20, seed=8721,
        ))
        export = world_to_dict(world)
        snapshot = export["reference_food_support"]["catalogue_records"]
        self.assertIn("FL_070", {record["Species_ID"] for record in snapshot})
        self.assertGreater(len({record["Species_ID"] for record in snapshot
                                if any("baseline" in product.get("production_mode_ids", ())
                                       for product in record.get("products", ())) }), 10)
        self.assertTrue(any(operation.get("livestock") for record in snapshot
                            for operation in record.get("harvest_operations", ())))
        columns = export["cell_columns"]
        food_inputs = compact_ocean_columns(food_inputs_export(export))
        surface = columns["surface_class_code"]
        food_inputs["non_ocean_offsets"] = {
            index: offset for offset, index in enumerate(i for i, code in enumerate(surface) if code != 0)
        }
        samples = (
            surface.index(0),
            int(np.argmax(columns["local_food_support_people"])),
            int(np.argmax(columns["local_food_support_fish_kg"])),
        )
        for index in samples:
            y, x = divmod(index, export["grid_width"])
            result = evaluate_tile_food(food_inputs, x, y, "reference", "conservative", 0.0, False, [])["reference"]
            with self.subTest(x=x, y=y):
                self.assertEqual(result["people"], columns["local_food_support_people"][index])
                self.assertEqual(result["stored"], columns["local_food_support_stored_kg"][index])
                self.assertAlmostEqual(result["people"], result["diet"]["population"], delta=0.005001)
                self.assertLessEqual(sum(flow["hectares"] for flow in result["flows"]), result["dryHa"] + 0.01)
                for pool, cap in result["caps"].items():
                    self.assertLessEqual(sum(flow["hectares"] for flow in result["flows"] if flow["pool"] == pool), cap + 1e-7)
                self.assertLessEqual(result["diet"]["activeLabor"], result["diet"]["laborCapacity"] + 0.002)
                self.assertAlmostEqual(sum(flow["stored"] for flow in result["flows"]), result["stored"], delta=0.005001)
        support = np.sum(world.population_geography.support.local_food.people)
        self.assertAlmostEqual(sum(item.available_quantity for item in world.population_geography.entitlements),
                               support, delta=1e-7 * support)
        snapshot = world.settlement_snapshot
        self.assertAlmostEqual(snapshot.settled_reference_people + snapshot.dispersed_reference_people,
                               support * world.config.settlement_snapshot.population_fraction_of_support,
                               delta=1e-7 * support)

        # A small, positive duck suitability produced ill-conditioned ration
        # constraints on this real tile. Replay it without a generated export.
        dryland_tile = {
            "surface_class_code": 2, "shore_dry_land_fraction": 1.0,
            "elevation_m": 290.3, "annual_temperature_c": 23.99,
            "seasonal_temperature_amplitude_c": 5.38, "annual_precipitation_mm": 691.7,
            "seasonal_precipitation_mm": [62.3, 172.9, 283.6, 172.9],
            "slope_m_per_km": 0.48, "river_segment_id": -1, "geomorphic_floodplain_fraction": 0,
            "estuary_id": -1, "clay_fraction": 0.36, "mineral_nutrient_supply": 0.6831,
            "waterlogging_fraction": 0.1112, "soil_salinity": 0.0031, "growing_season_fraction": 1,
            "vegetation_moisture_availability": 0.3412, "tree_cover_fraction": 0.0017,
            "land_capability_cultivable_fields_fraction": 0.7416,
            "land_capability_wet_ground_fraction": 0.0889, "land_capability_marginal_upland_fraction": 0.0729,
            "land_capability_orchard_ground_fraction": 0.0597,
            **{f"{name}_food_potential_yield_kg_per_ha_year": 0 for name in PRODUCTION_SYSTEMS},
        }
        replay = run_production_runtime({
            "cell": dryland_tile, "areaHa": 62500, "catalog": export["carrying_capacity_catalog"],
            "reference": export["reference_food_support"],
        }, 10)
        legacy = run_production_runtime({
            "cell": dryland_tile, "areaHa": 62500, "catalog": export["carrying_capacity_catalog"],
            "reference": {**export["reference_food_support"], "version": "reference-human-food-3"},
        }, 10)
        self.assertGreater(legacy["reference"]["people"], 190000)
        self.assertLess(legacy["reference"]["people"], 200000)
        self.assertGreater(replay["reference"]["people"], legacy["reference"]["people"])
        for result in (replay, legacy):
            ledger = result["ledger"]
            for pool, limit in result["reference"]["caps"].items():
                self.assertLessEqual(ledger["plantedByPool"][pool], limit + 1e-6)
