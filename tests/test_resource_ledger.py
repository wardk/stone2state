import json
import csv
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from backend.fishing import (
    AquaticResource,
    FishingConfig,
    assign_conserved_catch,
    build_world_fishing_access,
    fishing_flows_for_cell,
    provisional_sustainable_catch_kg,
    provisional_river_sustainable_catch_kg,
    river_reach_area_km2,
    world_river_resources,
)
from backend.food import CellFoodEnvironment, ProductionScenario
from backend.food_catalog import FOODS, PRODUCTION_SYSTEMS, SPECIES, TECHNOLOGIES
from backend.resource_ledger import TimePeriod, aggregate_ledgers, build_resource_ledger
from backend.settlement import composition_frontier, evaluate_settlement
from backend.generation import generate_world
from backend.hydrology import channel_width_m, major_channel_widths_m
from backend.surface_classes import SURFACE_LAKE, SURFACE_LAND, SURFACE_OCEAN
from backend.world import HydrologyConfig, WorldConfig
from backend.analyze_settlements import NamedMix, export_settlement_csv, parse_mix
from backend.export import world_to_dict


def _river_fixture_hydrology(elevation_m, **fields):
    """Compact hydrology whose drawn river graph is the major-channel network."""
    surface = np.where(fields["lake_id"] >= 0, SURFACE_LAKE, SURFACE_LAND)
    surface = np.where(elevation_m < 0.0, SURFACE_OCEAN, surface)
    major = fields["river_segment_id"] >= 0
    return SimpleNamespace(
        **fields,
        major_channel=major,
        major_channel_width_m=major_channel_widths_m(
            HydrologyConfig(), major, fields["discharge_m3_s"], fields["downstream_x"], fields["downstream_y"],
        ),
        surface_class_code=surface.astype(np.int8),
    )


def _major_width_m(mean_discharge_m3_s):
    c = HydrologyConfig()
    return float(channel_width_m(
        mean_discharge_m3_s, c.major_reference_discharge_m3_s, c.major_reference_width_m,
        c.major_width_discharge_exponent, c.major_minimum_width_m, c.major_maximum_width_m,
    ))
from backend.topology import CylindricalTopology


def environment():
    return CellFoodEnvironment(
        2, 3, 1.0, 0.9, 20.0, 1.0, 0.6, 1.0, 0.0, 0.0, 0.0,
        land_capability_fractions={
            "cultivable_fields": 0.4,
            "wet_ground": 0.1,
            "marginal_upland": 0.3,
            "orchard_ground": 0.1,
            "unusable": 0.1,
        },
    )


def portfolio():
    return ProductionScenario(
        "scenario.ledger",
        "Ledger portfolio",
        {},
        {
            "cultivable_fields": {"grain": 0.7, "pulses": 0.3},
            "wet_ground": {"roots": 1.0},
            "marginal_upland": {
                "managed_leafy_browse_forage": 0.6,
                "browse_raised_meat": 0.4,
            },
            "orchard_ground": {"fruit": 1.0},
        },
    )


class ResourceLedgerTests(unittest.TestCase):
    def test_per_land_class_allocations_are_independent_and_unused_is_visible(self):
        ledger = build_resource_ledger(
            environment(), portfolio(), TECHNOLOGIES["technology.baseline"], PRODUCTION_SYSTEMS
        )
        allocated = {}
        for flow in ledger.flows:
            allocated[flow.land_class_id] = allocated.get(flow.land_class_id, 0.0) + flow.allocated_area_km2
        self.assertAlmostEqual(allocated["cultivable_fields"], 0.4)
        self.assertAlmostEqual(allocated["wet_ground"], 0.1)
        self.assertAlmostEqual(allocated["marginal_upland"], 0.3)
        self.assertAlmostEqual(allocated["orchard_ground"], 0.1)
        self.assertAlmostEqual(ledger.unused_terrestrial_area_km2["cultivable_fields"], 0.0)
        self.assertAlmostEqual(ledger.unused_terrestrial_area_km2["unusable"], 0.1)

    def test_overallocation_is_rejected_per_class(self):
        with self.assertRaises(ValueError):
            ProductionScenario(
                "scenario.bad", "Bad", {},
                {"cultivable_fields": {"grain": 0.7, "pulses": 0.4}},
            )

    def test_mass_losses_are_named_conserved_and_species_independent(self):
        ledger = build_resource_ledger(
            environment(), portfolio(), TECHNOLOGIES["technology.baseline"], PRODUCTION_SYSTEMS
        )
        meat = next(flow for flow in ledger.flows if flow.production_system_id == "browse_raised_meat")
        self.assertAlmostEqual(meat.gross_output_kg + meat.conversion_loss_kg, meat.gross_input_kg)
        self.assertAlmostEqual(
            meat.edible_output_kg + meat.inedible_loss_kg + meat.processing_loss_kg + meat.storage_loss_kg,
            meat.gross_output_kg,
        )
        hare = evaluate_settlement(ledger, {"species.harefolk": 1.0}, SPECIES, FOODS)
        mixed = evaluate_settlement(
            ledger,
            {"species.harefolk": 0.5, "species.goatfolk": 0.3, "species.catfolk": 0.2},
            SPECIES,
            FOODS,
        )
        self.assertEqual(ledger, build_resource_ledger(
            environment(), portfolio(), TECHNOLOGIES["technology.baseline"], PRODUCTION_SYSTEMS
        ))
        self.assertGreater(hare.supported_population_people, 0)
        self.assertGreater(mixed.supported_population_people, 0)
        self.assertIn("food.terrestrial_meat", mixed.food_allocation_kg_by_species["species.catfolk"])
        json.dumps(asdict(mixed))

    def test_settlement_minimizes_surplus_food_and_constrains_active_labor(self):
        ledger = build_resource_ledger(
            environment(), portfolio(), TECHNOLOGIES["technology.baseline"], PRODUCTION_SYSTEMS
        )
        result = evaluate_settlement(
            ledger, {"species.harefolk": 1.0}, SPECIES, FOODS
        )
        self.assertLessEqual(result.labor_hours_per_supported_person, 2000.0 + 1e-6)
        self.assertLessEqual(result.total_labor_hours, result.labor_capacity_hours + 1e-6)
        self.assertLessEqual(result.total_labor_hours, ledger.labor_hours + 1e-6)
        self.assertEqual(result.potential_production_labor_hours, ledger.labor_hours)

    def test_annual_period_is_explicit_and_frontier_keeps_requested_mixes(self):
        ledger = build_resource_ledger(
            environment(), portfolio(), TECHNOLOGIES["technology.baseline"], PRODUCTION_SYSTEMS
        )
        results = composition_frontier(
            ledger,
            ({"species.harefolk": 1.0}, {"species.harefolk": 0.8, "species.catfolk": 0.2}),
            SPECIES,
            FOODS,
        )
        self.assertEqual(ledger.period, TimePeriod("period.annual", 365.0))
        self.assertEqual(results[1].population_mix["species.catfolk"], 0.2)
        self.assertAlmostEqual(sum(results[1].supported_population_by_species.values()), results[1].supported_population_people)

    def test_neutral_finer_periods_aggregate_to_annual_totals(self):
        annual = build_resource_ledger(
            environment(), portfolio(), TECHNOLOGIES["technology.baseline"], PRODUCTION_SYSTEMS
        )
        halves = tuple(
            build_resource_ledger(
                environment(),
                portfolio(),
                TECHNOLOGIES["technology.baseline"],
                PRODUCTION_SYSTEMS,
                period=TimePeriod(f"period.half_{index}", 182.5),
            )
            for index in (1, 2)
        )
        aggregated = aggregate_ledgers(halves)
        self.assertEqual(dict(aggregated.food_supply_kg), dict(annual.food_supply_kg))
        self.assertAlmostEqual(aggregated.labor_hours, annual.labor_hours)
        self.assertEqual(dict(aggregated.losses_kg), dict(annual.losses_kg))


class FishingTests(unittest.TestCase):
    def test_catch_scales_with_physical_area_not_cell_count(self):
        coarse = provisional_sustainable_catch_kg(4.0, "lake", 0.8, 0.7)
        refined = sum(
            provisional_sustainable_catch_kg(1.0, "lake", 0.8, 0.7)
            for _ in range(4)
        )
        self.assertAlmostEqual(coarse, refined)

    def test_catch_is_shared_without_counting_the_stock_twice(self):
        resource = AquaticResource("lake:1", "lake", 2.0, 1000.0, {"temperature": 1.0})
        assigned = assign_conserved_catch(
            {resource.id: resource},
            {resource.id: {"cell:0:0": 2.0, "cell:1:0": 1.0, "cell:2:0": 1.0}},
        )
        amounts = [values[resource.id] for values in assigned.values()]
        self.assertAlmostEqual(sum(amounts), 1000.0)
        self.assertAlmostEqual(assigned["cell:0:0"][resource.id], 500.0)

    def test_river_reach_helpers_match_hand_calculation_and_scale_with_length(self):
        config = FishingConfig()
        width = _major_width_m(100.0)
        area = river_reach_area_km2(10.0, width)
        catch = provisional_river_sustainable_catch_kg(area, 1.0, config)
        self.assertAlmostEqual(width, 35.0)
        self.assertAlmostEqual(area, 0.35)
        self.assertAlmostEqual(catch, 4200.0)
        self.assertAlmostEqual(
            provisional_river_sustainable_catch_kg(
                river_reach_area_km2(20.0, width), 1.0, config
            ),
            catch * 2.0,
        )
        self.assertEqual(_major_width_m(0.0), 8.0)
        self.assertEqual(_major_width_m(1e12), 350.0)

    @staticmethod
    def _single_reach_world():
        hydrology = _river_fixture_hydrology(
            np.array([[10.0, 10.0]]),
            river_segment_id=np.array([[0, 0]], dtype=np.int32),
            downstream_x=np.array([[1, -1]], dtype=np.int32),
            downstream_y=np.array([[0, -1]], dtype=np.int32),
            discharge_m3_s=np.array([[80.0, 120.0]]),
            lake_id=np.array([[-1, -1]], dtype=np.int32),
        )
        return SimpleNamespace(
            elevation_m=np.array([[10.0, 10.0]]),
            hydrology=hydrology,
            climate=SimpleNamespace(annual_temperature_c=np.array([[14.0, 14.0]])),
            topology=CylindricalTopology(20.0, 10.0, 2, 1),
            config=SimpleNamespace(landscape_foundation=SimpleNamespace(elevation=SimpleNamespace(sea_level_m=0.0))),
        )

    def test_single_directed_reach_is_conserved_and_builds_a_river_flow(self):
        world = self._single_reach_world()
        resources, weights = world_river_resources(world)
        self.assertEqual(tuple(resources), ("river:0:0:1:0",))
        resource = resources["river:0:0:1:0"]
        self.assertEqual(resource.water_body_type, "river")
        self.assertAlmostEqual(resource.physical_metrics["reach_length_km"], 10.0)
        self.assertAlmostEqual(resource.physical_metrics["mean_discharge_m3_s"], 100.0)
        assigned = assign_conserved_catch(resources, weights)
        self.assertAlmostEqual(sum(v[resource.id] for v in assigned.values()), 4200.0)
        access = SimpleNamespace(resources=resources, assignments_by_cell=assigned)
        flows, unused = fishing_flows_for_cell(
            world, 0, 0, TECHNOLOGIES["technology.baseline"], access=access
        )
        flow = flows[0]
        self.assertEqual(flow.production_system_id, "river_fishing")
        self.assertAlmostEqual(flow.gross_output_kg, 2100.0 * 0.65)
        self.assertAlmostEqual(flow.labor_hours, flow.gross_output_kg * 0.90)
        self.assertAlmostEqual(unused[resource.id], 2100.0 * 0.35)
        self.assertAlmostEqual(
            flow.edible_output_kg
            + flow.inedible_loss_kg
            + flow.processing_loss_kg
            + flow.storage_loss_kg,
            flow.gross_output_kg,
        )

    def test_seam_reach_uses_wrapped_distance(self):
        world = SimpleNamespace(
            elevation_m=np.full((1, 4), 10.0),
            hydrology=_river_fixture_hydrology(
                np.full((1, 4), 10.0),
                river_segment_id=np.array([[0, -1, -1, 0]], dtype=np.int32),
                downstream_x=np.array([[-1, -1, -1, 0]], dtype=np.int32),
                downstream_y=np.array([[-1, -1, -1, 0]], dtype=np.int32),
                discharge_m3_s=np.full((1, 4), 100.0),
                lake_id=np.full((1, 4), -1, dtype=np.int32),
            ),
            climate=SimpleNamespace(annual_temperature_c=np.full((1, 4), 14.0)),
            topology=CylindricalTopology(40.0, 10.0, 4, 1),
            config=SimpleNamespace(landscape_foundation=SimpleNamespace(elevation=SimpleNamespace(sea_level_m=0.0))),
        )
        resources, _ = world_river_resources(world)
        self.assertAlmostEqual(
            resources["river:3:0:0:0"].physical_metrics["reach_length_km"], 10.0
        )

    def test_terminal_water_endpoint_gets_no_settlement_share(self):
        world = SimpleNamespace(
            elevation_m=np.array([[10.0, -10.0]]),
            hydrology=_river_fixture_hydrology(
                np.array([[10.0, -10.0]]),
                river_segment_id=np.array([[0, -1]], dtype=np.int32),
                downstream_x=np.array([[1, -1]], dtype=np.int32),
                downstream_y=np.array([[0, -1]], dtype=np.int32),
                discharge_m3_s=np.array([[100.0, 0.0]]),
                lake_id=np.array([[-1, -1]], dtype=np.int32),
            ),
            climate=SimpleNamespace(annual_temperature_c=np.full((1, 2), 14.0)),
            topology=CylindricalTopology(20.0, 10.0, 2, 1),
            config=SimpleNamespace(landscape_foundation=SimpleNamespace(elevation=SimpleNamespace(sea_level_m=0.0))),
        )
        resources, weights = world_river_resources(world)
        assigned = assign_conserved_catch(resources, weights)
        resource = resources["river:0:0:1:0"]
        self.assertEqual(set(assigned), {"cell:0:0"})
        self.assertAlmostEqual(assigned["cell:0:0"][resource.id], resource.sustainable_catch_kg)

    def test_confluence_edges_are_unique_and_individually_conserved(self):
        world = SimpleNamespace(
            elevation_m=np.full((2, 2), 10.0),
            hydrology=_river_fixture_hydrology(
                np.full((2, 2), 10.0),
                river_segment_id=np.zeros((2, 2), dtype=np.int32),
                downstream_x=np.array([[0, 0], [1, -1]], dtype=np.int32),
                downstream_y=np.array([[1, 1], [1, -1]], dtype=np.int32),
                discharge_m3_s=np.array([[50.0, 50.0], [100.0, 120.0]]),
                lake_id=np.full((2, 2), -1, dtype=np.int32),
            ),
            climate=SimpleNamespace(annual_temperature_c=np.full((2, 2), 14.0)),
            topology=CylindricalTopology(20.0, 20.0, 2, 2),
            config=SimpleNamespace(landscape_foundation=SimpleNamespace(elevation=SimpleNamespace(sea_level_m=0.0))),
        )
        resources, weights = world_river_resources(world)
        self.assertEqual(
            set(resources),
            {"river:0:0:0:1", "river:1:0:0:1", "river:0:1:1:1"},
        )
        assigned = assign_conserved_catch(resources, weights)
        for resource_id, resource in resources.items():
            self.assertAlmostEqual(
                sum(cell.get(resource_id, 0.0) for cell in assigned.values()),
                resource.sustainable_catch_kg,
            )

    def test_world_coastal_query_adds_fish_to_a_land_settlement(self):
        world = generate_world(config=WorldConfig(
            width_km=2400, height_km=1600, grid_width=24, grid_height=16, seed=17
        ))
        access = build_world_fishing_access(world)
        _, x_text, y_text = next(iter(access.assignments_by_cell)).split(":")
        x_km, y_km = world.topology.cell_center(int(x_text), int(y_text))
        ledger = world.get_resource_ledger(
            x_km, y_km, "scenario.mixed_fields_and_browse", "technology.baseline"
        )
        self.assertGreater(ledger.food_supply_kg["food.fish"], 0.0)
        result = world.evaluate_settlement(
            x_km,
            y_km,
            {"species.catfolk": 1.0},
            "scenario.mixed_fields_and_browse",
            "technology.baseline",
        )
        self.assertGreater(result.supported_population_people, 0.0)


class SettlementExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate_world(config=WorldConfig(
            width_km=1200, height_km=800, grid_width=12, grid_height=8, seed=17
        ))

    def test_static_world_export_contains_fishing_entitlements(self):
        data = world_to_dict(self.world)
        columns = data["cell_columns"]
        self.assertIn("lake_fishing_entitlement_kg_per_year", columns)
        self.assertIn("coastal_fishing_entitlement_kg_per_year", columns)
        self.assertIn("river_fishing_entitlement_kg_per_year", columns)
        self.assertIn("river_fishing_reach_count", columns)
        self.assertIn("fishing", data["carrying_capacity_catalog"])
        self.assertEqual(len(columns["coastal_fishing_entitlement_kg_per_year"]), 96)
        self.assertEqual(len(columns["river_fishing_entitlement_kg_per_year"]), 96)

    def test_tidy_csv_exports_requested_fixed_mix(self):
        mix = parse_mix("half_and_half=species.harefolk:0.5,species.catfolk:0.5")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settlements.csv"
            count = export_settlement_csv(
                self.world,
                path,
                mixes=(mix,),
                scenario_ids=("scenario.mixed_fields_and_browse",),
                technology_ids=("technology.baseline",),
                include_zero_capacity=True,
                progress_every=0,
            )
            with path.open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
        expected_land = int((
            (self.world.elevation_m >= self.world.config.landscape_foundation.elevation.sea_level_m)
            & (self.world.hydrology.lake_id < 0)
        ).sum())
        self.assertEqual(count, expected_land)
        self.assertEqual(len(rows), expected_land)
        self.assertTrue(all(row["mix_id"] == "half_and_half" for row in rows))
        self.assertIn("unused_food_kg__fish", rows[0])
        self.assertIn("food_allocation_kg_by_species", rows[0])
        self.assertIn("labor_capacity_utilization", rows[0])


if __name__ == "__main__":
    unittest.main()
