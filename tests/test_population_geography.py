from backend.world import LandscapeFoundationConfig
import inspect
import unittest
from dataclasses import replace

import numpy as np

from backend import population_geography
from backend.food_catalog import REFERENCE_PORTFOLIOS, TECHNOLOGIES
from backend.generation import generate_world
from backend.resource_potential import coastal_masks
from backend.world import ClimateConfig, TectonicsConfig, WorldConfig


class PopulationGeographyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = WorldConfig(
            width_km=800, height_km=500, grid_width=32, grid_height=20, seed=8721,
            landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=7)),
            climate=ClimateConfig(moisture_transport_iterations=8),
        )
        cls.world = generate_world(config=cls.config)

    def test_terrestrial_food_comes_from_the_catalog_reference_portfolio(self):
        config = self.config.population_geography
        portfolio = REFERENCE_PORTFOLIOS[config.reference_portfolio_id]
        technology = TECHNOLOGIES[config.food_technology_id]
        food = self.world.food_production_potential
        cell_ha = self.world.topology.cell_width_km * self.world.topology.cell_height_km * 100.0
        food_kg = sum(
            food.by_category[system_id].realized_yield_kg_per_ha_year
            * technology.yield_multiplier_by_system[system_id]
            * food.land_capability_fractions[portfolio.system_land_capability[system_id]]
            * share * cell_ha
            for system_id, share in portfolio.system_shares.items()
        )
        expected = (
            food_kg * portfolio.stored_edible_fraction * config.conservative_food_land_fraction
            / portfolio.annual_food_equivalent_kg_per_person
        )
        np.testing.assert_allclose(
            self.world.population_geography.support.terrestrial_food_people_conservative, expected,
        )

    def test_food_technology_changes_support(self):
        baseline = generate_world(config=replace(
            self.config,
            population_geography=replace(self.config.population_geography, food_technology_id="technology.baseline"),
        ))
        improved = self.world.population_geography.support
        land = improved.terrestrial_food_people_conservative > 0
        self.assertTrue(np.all(
            improved.terrestrial_food_people_conservative[land]
            > baseline.population_geography.support.terrestrial_food_people_conservative[land]
        ))
        np.testing.assert_array_equal(improved.aquatic_food_people, baseline.population_geography.support.aquatic_food_people)

    def test_unknown_catalog_ids_are_rejected(self):
        for field_name in ("reference_portfolio_id", "food_technology_id"):
            with self.subTest(field_name), self.assertRaisesRegex(ValueError, "unknown"):
                replace(self.config.population_geography, **{field_name: "missing"}).validate()

    def test_placement_is_folk_neutral(self):
        # Folk belong downstream of placement; the stage must not consult species profiles.
        self.assertNotIn("SPECIES", inspect.getsource(population_geography))
        self.assertNotIn("carrying_capacity", inspect.getsource(population_geography))

    def test_support_components_are_bounded_and_separate(self):
        p = self.world.population_geography.support
        for name in ("freshwater_access", "thermal_habitability", "useful_land_fraction",
                     "workable_terrain", "seasonal_reliability", "physical_hazard",
                     "fuel_availability", "complementary_resource_access"):
            values = getattr(p, name)
            self.assertTrue(np.all(np.isfinite(values)), name)
            self.assertTrue(np.all((values >= 0) & (values <= 1)), name)
        self.assertTrue(np.all(p.conservative_support_people <= p.attainable_support_people + 1e-8))
        ocean = self.world.elevation_m < self.config.landscape_foundation.elevation.sea_level_m
        self.assertTrue(np.all(p.conservative_support_people[ocean] == 0))
        lakes = self.world.hydrology.lake_id >= 0
        self.assertTrue(np.all(p.conservative_support_people[lakes] == 0))
        self.assertTrue(np.all(np.isinf(
            self.world.population_geography.movement.foot_hours_per_km[lakes]
        )))

    def test_freshwater_access_is_continuous_and_does_not_saturate_land(self):
        p = self.world.population_geography.support
        land = self.world.elevation_m >= self.config.landscape_foundation.elevation.sea_level_m
        values = p.freshwater_access[land]
        self.assertGreater(len(np.unique(np.round(values, 4))), 20)
        self.assertLess(float(np.mean(values)), 0.98)
        self.assertTrue(np.all(p.reliable_freshwater_distance_km[land] >= -1))
        self.assertTrue(np.all((p.freshwater_source_reliability >= 0) &
                               (p.freshwater_source_reliability <= 1)))

    def test_entitlements_conserve_every_source(self):
        for item in self.world.population_geography.entitlements:
            total = item.unassigned_fraction + sum(share.fraction for share in item.assignments)
            self.assertAlmostEqual(total, 1.0, places=9)
            self.assertTrue(0 <= item.unassigned_fraction <= 1)
            self.assertLessEqual(len(item.assignments), 2)

    def test_candidate_and_connection_identity_is_deterministic(self):
        again = generate_world(config=self.config).population_geography
        original = self.world.population_geography
        self.assertEqual([c.id for c in original.candidates], [c.id for c in again.candidates])
        self.assertEqual([e.id for e in original.connections], [e.id for e in again.connections])
        np.testing.assert_allclose(original.support.conservative_support_people,
                                   again.support.conservative_support_people)

    def test_every_candidate_has_minimum_supported_population(self):
        minimum = self.config.population_geography.candidate_min_support_people
        self.assertTrue(all(
            candidate.conservative_local_support_people >= minimum
            for candidate in self.world.population_geography.candidates
        ))

    def test_graph_is_sparse_and_does_not_instantiate_infrastructure(self):
        p = self.world.population_geography
        cfg = self.config.population_geography
        maximum_proposals = cfg.general_neighbor_count + 2 * cfg.mode_neighbor_count
        self.assertLessEqual(len(p.connections), maximum_proposals * len(p.candidates))
        for edge in p.connections:
            self.assertNotIn("road", edge.eligible_modes)
            self.assertNotIn("bridge", edge.eligible_modes)
            self.assertTrue(edge.provenance)
            self.assertTrue(edge.omitted_constraints)
        self.assertEqual(len(p.potential_flows), len(p.connections))
        self.assertEqual(len(p.network_diagnostics), len(p.candidates))

    def test_wrapped_distance_is_used_for_connections(self):
        topology = self.world.topology
        by_id = {candidate.id: candidate for candidate in self.world.population_geography.candidates}
        for edge in self.world.population_geography.connections:
            a, b = by_id[edge.origin_id], by_id[edge.destination_id]
            expected = topology.distance((a.x_km, a.y_km), (b.x_km, b.y_km))
            self.assertAlmostEqual(edge.distance_km, expected)

    def test_coastal_candidates_are_land_cells_adjacent_to_ocean(self):
        world = self.world
        _, coastal_land, _ = coastal_masks(world.hydrology.surface_class_code)
        for candidate in world.population_geography.candidates:
            self.assertEqual(
                candidate.coastal_access,
                bool(coastal_land[candidate.y_index, candidate.x_index]),
            )
            self.assertGreaterEqual(candidate.sheltered_harbour_score, 0)
            self.assertLessEqual(candidate.sheltered_harbour_score, 1)

    def test_coastal_access_and_sailing_do_not_require_a_river(self):
        population = self.world.population_geography
        by_id = {candidate.id: candidate for candidate in population.candidates}
        riverless_coasts = [
            candidate for candidate in population.candidates
            if candidate.coastal_access
            and not candidate.navigable_river_access
            and candidate.estuarine_access_score == 0
        ]
        self.assertTrue(riverless_coasts)
        coastal_edges = [
            edge for edge in population.connections
            if "coastal_sailing" in edge.eligible_modes
        ]
        self.assertTrue(coastal_edges)
        self.assertTrue(any(
            by_id[edge.origin_id] in riverless_coasts
            or by_id[edge.destination_id] in riverless_coasts
            for edge in coastal_edges
        ))
        ocean = self.world.elevation_m < self.config.landscape_foundation.elevation.sea_level_m
        for edge in coastal_edges:
            self.assertTrue(by_id[edge.origin_id].coastal_access)
            self.assertTrue(by_id[edge.destination_id].coastal_access)
            self.assertIsNotNone(edge.coastal_route_distance_km)
            self.assertLessEqual(
                edge.coastal_route_distance_km,
                self.config.population_geography.maximum_water_link_km,
            )
            self.assertTrue(all(ocean[y, x] for x, y in edge.corridor_cells[1:-1]))

    def test_candidates_never_occupy_lakes_and_lake_access_is_shore_based(self):
        world = self.world
        for candidate in world.population_geography.candidates:
            self.assertLess(world.hydrology.lake_id[candidate.y_index, candidate.x_index], 0)
            if candidate.navigable_lake_access:
                adjacent_lakes = set()
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    neighbor = world.topology.neighbor_cell(
                        candidate.x_index, candidate.y_index, dx, dy,
                    )
                    if neighbor is not None:
                        lake_id = int(world.hydrology.lake_id[neighbor[1], neighbor[0]])
                        if lake_id >= 0:
                            adjacent_lakes.add(lake_id)
                self.assertIn(candidate.lake_access_id, adjacent_lakes)
                self.assertIn("lake-shore access", candidate.reasons)


if __name__ == "__main__":
    unittest.main()
