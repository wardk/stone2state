from __future__ import annotations

from types import SimpleNamespace
import unittest

import numpy as np

from backend.tile_parent_contract import (
    TILE_COAST, TILE_HEADWATER, TILE_LAKE, TILE_OCEAN, TILE_RIVER, TILE_TERMINAL,
    audit_tile_parent, build_tile_parent_contract,
)
from backend.topology import CylindricalTopology
from backend.world import WorldConfig

SIZE = 4
CELL_KM = 25.0
GRADIENT = 0.02
STEP = CELL_KM * GRADIENT
DIAGONAL_STEP = float(np.hypot(CELL_KM, CELL_KM)) * GRADIENT


def fixture(edges, heights=None, filled=None, lake_cells=None, seasonal=None):
    """A 4 x 4 parent at 100 m; listed cells drain along ``edges``."""
    config = WorldConfig(width_km=100, height_km=100, grid_width=SIZE, grid_height=SIZE)
    elevation = np.full((SIZE, SIZE), 100.0)
    for (x, y), value in (heights or {}).items():
        elevation[y, x] = value
    filled_elevation = elevation.copy()
    for (x, y), value in (filled or {}).items():
        filled_elevation[y, x] = value
    downstream_x = np.full((SIZE, SIZE), -1, dtype=int)
    downstream_y = np.full((SIZE, SIZE), -1, dtype=int)
    for source, destination in edges:
        downstream_x[source[1], source[0]] = destination[0]
        downstream_y[source[1], source[0]] = destination[1]
    lake_id = np.full((SIZE, SIZE), -1, dtype=int)
    for (x, y), value in (lake_cells or {}).items():
        lake_id[y, x] = value
    hydrology = SimpleNamespace(
        downstream_x=downstream_x, downstream_y=downstream_y, lake_id=lake_id,
        filled_elevation_m=filled_elevation, **(seasonal or {}))
    return SimpleNamespace(
        config=config, topology=CylindricalTopology(100, 100, SIZE, SIZE),
        elevation=SimpleNamespace(elevation_m=elevation), hydrology=hydrology)


class TileParentWaterLevelTests(unittest.TestCase):
    def test_flat_chain_is_raised_to_a_strict_drop(self):
        parent = fixture([((0, 1), (1, 1)), ((1, 1), (2, 1)), ((2, 1), (3, 1))])
        contract = build_tile_parent_contract(parent, GRADIENT)
        levels = contract.water_level_m[1]
        np.testing.assert_allclose(levels, [100 + 3 * STEP, 100 + 2 * STEP, 100 + STEP, 100])
        np.testing.assert_allclose(contract.raised_m[1], [3 * STEP, 2 * STEP, STEP, 0])
        self.assertEqual(contract.unreached_cells, 0)

    def test_steep_chain_keeps_the_filled_surface(self):
        parent = fixture([((0, 1), (1, 1)), ((1, 1), (2, 1))],
                         heights={(0, 1): 300.0, (1, 1): 200.0})
        contract = build_tile_parent_contract(parent, GRADIENT)
        np.testing.assert_allclose(contract.water_level_m[1, :3], [300, 200, 100])
        self.assertEqual(float(contract.raised_m.max()), 0.0)

    def test_diagonal_and_seam_links_use_their_own_length(self):
        parent = fixture([((0, 0), (1, 1)), ((0, 2), (3, 2))])
        contract = build_tile_parent_contract(parent, GRADIENT)
        self.assertAlmostEqual(contract.water_level_m[0, 0], 100 + DIAGONAL_STEP)
        self.assertAlmostEqual(contract.water_level_m[2, 0], 100 + STEP)

    def test_land_draining_to_ocean_stands_above_sea_level(self):
        parent = fixture([((1, 1), (2, 1))], heights={(1, 1): 0.0, (2, 1): -50.0})
        contract = build_tile_parent_contract(parent, GRADIENT)
        self.assertEqual(contract.water_level_m[1, 2], 0.0)
        self.assertAlmostEqual(contract.water_level_m[1, 1], STEP)

    def test_lake_is_one_level_above_its_exit(self):
        # Inflow (0,1) -> lake {(1,1),(2,1)} -> exit (3,1); everything filled to 100 m.
        parent = fixture(
            [((0, 1), (1, 1)), ((1, 1), (2, 1)), ((2, 1), (3, 1))],
            heights={(1, 1): 80.0, (2, 1): 90.0}, filled={(1, 1): 100.0, (2, 1): 100.0},
            lake_cells={(1, 1): 0, (2, 1): 0})
        contract = build_tile_parent_contract(parent, GRADIENT)
        self.assertAlmostEqual(contract.water_level_m[1, 1], 100 + STEP)
        self.assertAlmostEqual(contract.water_level_m[1, 2], 100 + STEP)
        self.assertAlmostEqual(contract.water_level_m[1, 0], 100 + 2 * STEP)
        self.assertEqual(contract.lakes_without_single_exit, ())
        self.assertEqual(contract.tile_kind[1, 1], TILE_LAKE)

    def test_cycle_is_reported_as_unreached(self):
        parent = fixture([((0, 0), (1, 0)), ((1, 0), (0, 0))])
        self.assertEqual(build_tile_parent_contract(parent).unreached_cells, 2)

    def test_gradient_must_be_positive(self):
        with self.assertRaises(ValueError):
            build_tile_parent_contract(fixture([]), 0.0)


class TileParentKindAndReliefTests(unittest.TestCase):
    def test_kinds(self):
        parent = fixture(
            [((0, 1), (1, 1)), ((1, 1), (2, 1)), ((2, 1), (3, 1)), ((2, 2), (3, 2))],
            heights={(3, 1): -10.0, (3, 2): -10.0})
        kind = build_tile_parent_contract(parent).tile_kind
        self.assertEqual(kind[1, 3], TILE_OCEAN)
        self.assertEqual(kind[1, 0], TILE_COAST)  # the seam makes (3, 1) its neighbour
        self.assertEqual(kind[1, 1], TILE_RIVER)
        self.assertEqual(kind[1, 2], TILE_COAST)
        self.assertEqual(kind[3, 1], TILE_TERMINAL)
        parent = fixture([((0, 1), (1, 1)), ((1, 1), (2, 1))])
        kind = build_tile_parent_contract(parent).tile_kind
        self.assertEqual(kind[1, 0], TILE_HEADWATER)
        self.assertEqual(kind[1, 1], TILE_RIVER)

    def test_relief_reaches_towards_the_highest_neighbour(self):
        parent = fixture([((1, 1), (2, 1))], heights={(1, 0): 500.0, (2, 1): 90.0})
        contract = build_tile_parent_contract(parent)
        self.assertAlmostEqual(contract.relief_m[1, 1], 200.0)
        self.assertAlmostEqual(contract.relief_m[3, 3], 5.0)
        # A summit's own water level is its elevation, so only the floor remains.
        self.assertAlmostEqual(contract.relief_m[0, 1], 5.0)


class TileParentAuditTests(unittest.TestCase):
    def test_crossing_diagonals_are_counted(self):
        parent = fixture([((0, 0), (1, 1)), ((1, 0), (0, 1))])
        diagonals = audit_tile_parent(parent)["diagonals"]
        self.assertEqual(diagonals["diagonal_links"], 2)
        self.assertEqual(diagonals["corners_with_crossing_links"], 1)
        parent = fixture([((0, 0), (1, 1)), ((2, 0), (3, 1))])
        self.assertEqual(audit_tile_parent(parent)["diagonals"]["corners_with_crossing_links"], 0)

    def test_drop_and_minimum_drop_counts(self):
        parent = fixture([((0, 1), (1, 1)), ((1, 1), (2, 1))], heights={(0, 1): 100.2})
        audit = audit_tile_parent(parent)
        self.assertEqual(audit["parent_drop"]["links_with_no_drop"], 1)
        self.assertEqual(audit["parent_drop"]["links_below_default_minimum_drop"], 2)
        self.assertEqual(audit["water_level"]["links_failing_minimum_drop_after_pass"], 0)

    def test_seasonal_budget_closes_or_reports_the_residual(self):
        area_factor = CELL_KM * CELL_KM * 1000.0
        days = np.asarray(WorldConfig().hydrology.season_duration_days, dtype=float)
        seconds = days * 24 * 60 * 60
        runoff = np.full((4, SIZE, SIZE), 10.0)
        volume = np.full((4, SIZE, SIZE), 10.0 * area_factor)
        volume[:, 1, 1] *= 2
        volume[:, 1, 2] *= 3
        edges = [((0, 1), (1, 1)), ((1, 1), (2, 1))]

        def parent_with(volumes):
            return fixture(edges, seasonal={
                "seasonal_local_runoff_mm": runoff,
                "seasonal_discharge_m3_s": volumes / seconds[:, None, None]})

        closed = audit_tile_parent(parent_with(volume))["seasonal_budget"]
        self.assertEqual(closed["cell_seasons_over_1e-6_relative"], 0)
        broken = volume.copy()
        broken[2, 1, 2] *= 1.5
        open_budget = audit_tile_parent(parent_with(broken))["seasonal_budget"]
        self.assertEqual(open_budget["cell_seasons_over_1e-6_relative"], 1)
        self.assertEqual(audit_tile_parent(fixture(edges))["seasonal_budget"]["status"],
                         "missing_parent_seasonal_budget")


if __name__ == "__main__":
    unittest.main()
