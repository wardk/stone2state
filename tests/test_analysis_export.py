from backend.world import LandscapeFoundationConfig
import csv
import tempfile
import unittest
from pathlib import Path

import numpy as np

from backend.analyze_outcomes import _arable_mask, export_outcomes_csv
from backend.explore_outcomes import explore_outcomes
from backend.generation import generate_world
from backend.world import ClimateConfig, TectonicsConfig, WorldConfig


class OutcomeAnalysisExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = generate_world(config=WorldConfig(
            width_km=1200,
            height_km=800,
            grid_width=24,
            grid_height=16,
            seed=1122,
            landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=5)),
            climate=ClimateConfig(moisture_transport_iterations=5),
        ))

    def test_export_has_one_row_per_arable_cell_and_matches_query(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "outcomes.csv"
            count = export_outcomes_csv(
                self.world,
                path,
                species_ids=("species.harefolk",),
                scenario_ids=("scenario.mixed_fields",),
                technology_ids=("technology.baseline",),
                progress_every=0,
            )
            self.assertEqual(count, int(np.count_nonzero(_arable_mask(self.world))))
            with path.open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual(len(rows), count)
            row = rows[0]
            x, y = int(row["x_index"]), int(row["y_index"])
            x_km, y_km = self.world.topology.cell_center(x, y)
            expected = self.world.estimate_carrying_capacity(
                x_km,
                y_km,
                "species.harefolk",
                "scenario.mixed_fields",
                "technology.baseline",
            )
            key = "baseline__harefolk__mixed_fields"
            self.assertAlmostEqual(
                float(row[f"density_people_per_land_km2__{key}"]),
                expected.food_supported_density_people_per_land_km2,
            )
            self.assertEqual(
                row[f"limiting_nutrients__{key}"], ";".join(expected.limiting_nutrients)
            )

    def test_export_contains_all_outcomes_and_winner_diagnostics(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "outcomes.csv"
            export_outcomes_csv(self.world, path, progress_every=0)
            with path.open(newline="", encoding="utf-8") as handle:
                header = next(csv.reader(handle))
            density_columns = [name for name in header if name.startswith("density_people")]
            self.assertEqual(len(density_columns), 5 * 9 * 2)
            self.assertIn("best_scenario__baseline__harefolk", header)
            self.assertIn("best_species_scenario__improved_preindustrial", header)
            self.assertIn("potential_yield_kg_per_ha_year__grain", header)
            self.assertIn("compatible_area_fraction__grain", header)
            self.assertIn("productive_area_fraction__managed_leafy_browse_forage", header)
            self.assertIn("allocated_area_fraction__root_cultivation", header)
            self.assertIn(
                "labor_hours_per_supported_person__baseline__harefolk__grain_monoculture",
                header,
            )

    def test_repeated_exports_are_identical(self):
        with tempfile.TemporaryDirectory() as directory:
            first = Path(directory) / "first.csv"
            second = Path(directory) / "second.csv"
            options = {
                "species_ids": ("species.goatfolk",),
                "scenario_ids": ("scenario.managed_browse",),
                "technology_ids": ("technology.baseline",),
                "progress_every": 0,
            }
            export_outcomes_csv(self.world, first, **options)
            export_outcomes_csv(self.world, second, **options)
            self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_pandas_exploration_writes_compact_summary_tables(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "outcomes.csv"
            output_dir = Path(directory) / "analysis"
            export_outcomes_csv(self.world, source, progress_every=0)
            outputs = explore_outcomes(source, output_dir)
            self.assertEqual(set(outputs), {
                "outcome_summary", "scenario_winners", "combination_winners",
                "pairwise", "biomes", "yield_limits", "summary",
                "diversity", "land_capabilities", "system_land", "tradeoffs",
                "winner_environments", "winner_geography",
            })
            self.assertTrue(all(path.is_file() for path in outputs.values()))
            with outputs["outcome_summary"].open(newline="", encoding="utf-8") as handle:
                outcomes = list(csv.DictReader(handle))
            self.assertEqual(len(outcomes), 5 * 9 * 2)
            summary = outputs["summary"].read_text(encoding="utf-8")
            self.assertIn("Best scenario by species", summary)
            self.assertIn("Best species/scenario combination", summary)
            self.assertIn("Land capability", summary)
            self.assertIn("Geographic coherence", summary)
            with outputs["land_capabilities"].open(newline="", encoding="utf-8") as handle:
                capabilities = list(csv.DictReader(handle))
            self.assertEqual(len(capabilities), 5)
            with outputs["system_land"].open(newline="", encoding="utf-8") as handle:
                systems = list(csv.DictReader(handle))
            self.assertEqual(len(systems), 6)
            with outputs["tradeoffs"].open(newline="", encoding="utf-8") as handle:
                tradeoffs = list(csv.DictReader(handle))
            self.assertEqual(len(tradeoffs), 5 * 9 * 2)
            with outputs["scenario_winners"].open(newline="", encoding="utf-8") as handle:
                winners = list(csv.DictReader(handle))
            catfolk_winners = {
                row["winner"] for row in winners if row["species"] == "catfolk"
            }
            self.assertEqual(
                catfolk_winners,
                {"pastoral_meat", "mixed_fields_browse_and_meat"},
            )
            with outputs["pairwise"].open(newline="", encoding="utf-8") as handle:
                pairwise = list(csv.DictReader(handle))
            self.assertIn("response_crosses", pairwise[0])


if __name__ == "__main__":
    unittest.main()
