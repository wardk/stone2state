import unittest

from backend.generation import generate_world
from backend.sensitivity_sweep import (
    EVALUATOR_ONLY,
    METRICS,
    get_path,
    outcome_metrics,
    parameter_variants,
    rerun_outcomes,
    run_sweep,
    set_path,
    swept_parameters,
)
from backend.world import WorldConfig


class SensitivitySweepTests(unittest.TestCase):
    def test_enumeration_covers_nested_modes_and_skips_identities(self):
        paths = {path for path, _ in swept_parameters(WorldConfig())}
        self.assertIn("population_geography.movement_foot.speed_kmh", paths)
        self.assertIn("resource_potential.navigability_base", paths)
        self.assertIn("fishing.coastal_catch_kg_per_km2_year", paths)
        self.assertNotIn("population_geography.version", paths)
        self.assertTrue(EVALUATOR_ONLY.isdisjoint(paths))

    def test_set_path_round_trips_without_touching_the_original(self):
        config = WorldConfig()
        path = "population_geography.movement_foot.slope_exponent"
        changed = set_path(config, path, 2.5)
        self.assertEqual(get_path(changed, path), 2.5)
        self.assertEqual(get_path(config, path), 1.25)
        self.assertEqual(changed.population_geography.movement_foot.speed_kmh, 4.5)
        self.assertEqual(changed.fishing, config.fishing)

    def test_variants_respect_validation(self):
        config = WorldConfig()
        variants = parameter_variants(config, "population_geography.freshwater_local_runoff_cap")
        self.assertAlmostEqual(variants["down"], 0.82 * 0.8)
        self.assertEqual(variants["up"], 1.0)
        self.assertEqual(parameter_variants(config, "population_geography.general_neighbor_count"), {"down": 3, "up": 5})

    def test_default_rerun_reproduces_generated_outcomes(self):
        world = generate_world(config=WorldConfig(seed=31, grid_width=32, grid_height=20))
        radius = world.config.population_geography.candidate_service_radius_km
        baseline = outcome_metrics(world, world.population_geography, world.population_geography.candidates, radius)
        rerun = outcome_metrics(world, rerun_outcomes(world, world.config), world.population_geography.candidates, radius)
        self.assertEqual(baseline, rerun)
        self.assertEqual(set(baseline), set(METRICS))
        forced = set_path(world.config, "fishing.coastal_catch_kg_per_km2_year", 650.0)
        self.assertEqual(outcome_metrics(world, rerun_outcomes(world, forced)), outcome_metrics(world, world.population_geography))

    def test_small_sweep_ranks_filtered_parameters(self):
        ranking = run_sweep(
            (31,), 32, 20, workers=1, only=("population_geography.support_thermal",), progress=False,
        )
        self.assertEqual(
            {row["path"] for row in ranking},
            {"population_geography.support_thermal_optimum_c", "population_geography.support_thermal_width_c"},
        )
        self.assertTrue(all(row["score"] >= 0 for row in ranking))
        self.assertTrue(any(row["score"] > 0 for row in ranking))


if __name__ == "__main__":
    unittest.main()
