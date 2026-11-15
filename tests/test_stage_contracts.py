import unittest

import numpy as np

from backend.agriculture import cell_food_environment
from backend.fishing import FishingConfig, build_world_fishing_access
from backend.generation import generate_world
from backend.stage_contracts import (
    ReadTracer,
    all_stage_contracts,
    traced_world,
    validate_contracts,
)
from backend.world import WorldConfig


def trace_world_reads(seed: int, grid_width: int = 80, grid_height: int = 50) -> ReadTracer:
    """Generate a world and run the on-demand evaluators while recording layer reads."""
    tracer = ReadTracer()
    world = generate_world(
        config=WorldConfig(seed=seed, grid_width=grid_width, grid_height=grid_height),
        read_tracer=tracer,
    )
    traced = traced_world(world, tracer)
    land = np.argwhere(
        (world.elevation_m >= world.config.landscape_foundation.elevation.sea_level_m)
        & (world.hydrology.lake_id < 0)
    )
    cell_width = world.config.width_km / grid_width
    cell_height = world.config.height_km / grid_height
    with tracer.stage("evaluator.cell_food_environment"):
        for y, x in land[:: max(1, len(land) // 25)]:
            cell_food_environment(traced, (x + 0.5) * cell_width, (y + 0.5) * cell_height)
    with tracer.stage("evaluator.fishing"):
        build_world_fishing_access(traced, FishingConfig())
    return tracer


class StageContractDeclarationTests(unittest.TestCase):
    def test_contracts_name_real_fields_and_one_owner_per_layer(self):
        validate_contracts(all_stage_contracts())


class StageContractTraceTests(unittest.TestCase):
    """Declared reads must equal the reads the code actually makes."""

    @classmethod
    def setUpClass(cls):
        cls.contracts = all_stage_contracts()
        cls.traces = {seed: trace_world_reads(seed) for seed in (7, 12345)}

    def test_no_layer_reads_happen_outside_a_stage(self):
        for seed, tracer in self.traces.items():
            self.assertNotIn("<outside any stage>", tracer.reads, f"seed {seed}")

    def test_traced_reads_equal_declared_reads(self):
        for seed, tracer in self.traces.items():
            for stage_id, contract in self.contracts.items():
                with self.subTest(seed=seed, stage=stage_id):
                    traced = tracer.reads.get(stage_id, set())
                    declared = set(contract.reads)
                    self.assertEqual(
                        traced, declared,
                        f"{stage_id} contract ({contract.source}) is out of date:\n"
                        f"  read but not declared: {sorted(traced - declared)}\n"
                        f"  declared but not read: {sorted(declared - traced)}",
                    )


if __name__ == "__main__":
    unittest.main()
