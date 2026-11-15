from __future__ import annotations

from types import SimpleNamespace
import unittest

import numpy as np

from backend.river_contract import build_parent_river_contract
from backend.topology import CylindricalTopology
from backend.world import WorldConfig


def fixture(edges, heights=None, discharges=None, lakes=None, lake_cells=None,
            filled_heights=None):
    config = WorldConfig(width_km=100, height_km=100, grid_width=4, grid_height=4)
    elevation = np.full((4, 4), 120.0)
    for (x, y), value in (heights or {}).items():
        elevation[y, x] = value
    filled = elevation.copy()
    for (x, y), value in (filled_heights or {}).items():
        filled[y, x] = value
    downstream_x = np.full((4, 4), -1, dtype=int)
    downstream_y = np.full((4, 4), -1, dtype=int)
    discharge = np.full((4, 4), 1.0)
    lake_id = np.full((4, 4), -1, dtype=int)
    for source, destination in edges:
        downstream_x[source[1], source[0]] = destination[0]
        downstream_y[source[1], source[0]] = destination[1]
    for (x, y), value in (discharges or {}).items():
        discharge[y, x] = value
    for (x, y), value in (lake_cells or {}).items():
        lake_id[y, x] = value
    return SimpleNamespace(
        config=config, topology=CylindricalTopology(100, 100, 4, 4),
        elevation=SimpleNamespace(elevation_m=elevation),
        hydrology=SimpleNamespace(
            river_nodes=[{"x_index": x, "y_index": y} for (x, y), _ in edges],
            river_segments=[], downstream_x=downstream_x, downstream_y=downstream_y,
            discharge_m3_s=discharge, lake_id=lake_id, lakes=lakes or [],
            filled_elevation_m=filled,
        ),
    )


class ParentRiverContractTests(unittest.TestCase):
    def test_confluence_connections_and_child_selected_crossings(self):
        world = fixture(
            [((1, 1), (2, 1)), ((2, 0), (2, 1)), ((2, 1), (3, 1))],
            heights={(1, 1): 120, (2, 0): 115, (2, 1): 100, (3, 1): 90},
            discharges={(1, 1): 10, (2, 0): 10, (2, 1): 25},
        )
        contract = build_parent_river_contract(world)
        self.assertEqual(contract["validation"]["hydraulic_status"], "feasible")
        reaches = {reach["id"]: reach for reach in contract["reaches"]}
        upstream = reaches["reach:cell:1:1>cell:2:1"]
        downstream = reaches["reach:cell:2:1>cell:3:1"]
        self.assertEqual(upstream["parent_connection"]["dx_parent"], 1)
        self.assertEqual(upstream["parent_connection"]["dy_parent"], 0)
        self.assertEqual(upstream["crossing_policy"], "deterministic_child_route")
        self.assertEqual(upstream["downstream_reach_ids"], [downstream["id"]])
        self.assertEqual(len(downstream["upstream_reach_ids"]), 2)
        self.assertLessEqual(upstream["source_allowable_bed_m"][0],
                             upstream["source_allowable_bed_m"][1])
        world.hydrology.discharge_m3_s[1, 2] = 15.0
        invalid = build_parent_river_contract(world)
        self.assertEqual(invalid["validation"]["hydraulic_status"], "infeasible")
        self.assertEqual(invalid["validation"]["discharge_conflicts"][0]["node_id"], "cell:2:1")

    def test_lake_level_and_outlet_bound_upstream_bed(self):
        lake = {"id": 3, "outlet_x": 2, "outlet_y": 1, "downstream_x": 3,
                "downstream_y": 1, "surface_elevation_m": 100.0,
                "max_depth_m": 10.0, "area_km2": 625.0}
        world = fixture([((1, 1), (2, 1))],
                        heights={(1, 1): 110, (2, 1): 90, (3, 1): 95},
                        discharges={(1, 1): 10, (2, 1): 15, (3, 1): 16},
                        lakes=[lake], lake_cells={(2, 1): 3})
        contract = build_parent_river_contract(world)
        self.assertEqual(contract["validation"]["hydraulic_status"], "feasible")
        self.assertEqual(contract["lakes"][0]["surface_elevation_m"], 100.0)
        self.assertEqual(contract["lakes"][0]["outlet_discharge_m3_s"], 15.0)
        self.assertEqual(len(contract["lakes"][0]["inlet_reach_ids"]), 1)
        self.assertEqual(len(contract["lakes"][0]["outlet_reach_ids"]), 1)
        lake_node = next(node for node in contract["nodes"] if node["id"] == "lake:3")
        self.assertEqual(lake_node["allowable_bed_min_m"], 90.0)
        self.assertEqual(lake_node["allowable_water_min_m"], 100.0)
        world.elevation.elevation_m[1, 1] = 99.0
        world.hydrology.filled_elevation_m[1, 1] = 99.0
        invalid = build_parent_river_contract(world)
        self.assertEqual(invalid["validation"]["hydraulic_status"], "infeasible")
        self.assertTrue(any(entry["node_id"] == "cell:1:1"
                            for entry in invalid["validation"]["water_level_conflicts"]))
        world.hydrology.filled_elevation_m[1, 1] = 101.0
        resolved = build_parent_river_contract(world)
        self.assertEqual(resolved["validation"]["hydraulic_status"], "feasible")
        inlet = next(node for node in resolved["nodes"] if node["id"] == "cell:1:1")
        self.assertEqual(inlet["shallow_fill_depth_m"], 2.0)
        self.assertEqual(inlet["water_max_m"], 101.0)

    def test_cycle_and_wrapped_connection_are_reported(self):
        cycle = fixture([((1, 1), (2, 1)), ((2, 1), (1, 1))])
        contract = build_parent_river_contract(cycle)
        self.assertEqual(contract["validation"]["hydraulic_status"], "infeasible")
        self.assertEqual(contract["validation"]["cycle_node_ids"], ["cell:1:1", "cell:2:1"])
        seam = fixture([((3, 1), (0, 1))], heights={(0, 1): 110})
        wrapped = build_parent_river_contract(seam)
        self.assertEqual(wrapped["validation"]["hydraulic_status"], "feasible")
        self.assertEqual(wrapped["reaches"][0]["parent_connection"]["dx_parent"], 1)
        self.assertTrue(wrapped["reaches"][0]["parent_connection"]["wrapped_seam"])
        self.assertEqual(wrapped, build_parent_river_contract(seam))

    def test_missing_lake_metadata_is_incomplete(self):
        world = fixture([((1, 1), (2, 1))], lake_cells={(2, 1): 9})
        contract = build_parent_river_contract(world)
        self.assertEqual(contract["validation"]["hydraulic_status"], "incomplete")
        self.assertEqual(contract["validation"]["missing_lake_metadata_ids"], [9])


if __name__ == "__main__":
    unittest.main()
