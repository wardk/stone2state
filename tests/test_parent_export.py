from __future__ import annotations

import copy
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from backend.export import export_world
from backend.generation import generate_world
from backend.landscape_foundation import LITHOLOGY
from backend.parent_export import parent_fingerprint, parent_from_export
from backend.regional_server import RegionalHandler
from backend.tile_views import GENERATED, PENDING, WATER, TileSource
from backend.tile_soil import _interpolate_parent, _noise
from backend.surface_and_soil import PARENT
from backend.world import ClimateConfig, LandscapeFoundationConfig, TectonicsConfig, WorldConfig


class ParentExportTests(unittest.TestCase):
    """A small generated world, exported once and read back as a parent."""

    @classmethod
    def setUpClass(cls):
        config = WorldConfig(
            width_km=400, height_km=250, grid_width=16, grid_height=10,
            landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=4)),
            climate=ClimateConfig(moisture_transport_iterations=4))
        cls.directory = TemporaryDirectory()
        cls.path = Path(cls.directory.name) / "world.json"
        export_world(generate_world(config=config), cls.path)
        cls.parent_path = cls.path.parent / "regional_parent.json"
        cls.parent = json.loads(cls.parent_path.read_text(encoding="utf-8"))
        cls.full = json.loads(cls.path.read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def test_compact_parent_matches_the_full_export(self):
        for column in ("elevation_m", "surface_class_code", "enclosed_basin_id",
                       "filled_elevation_m", "lithology_code"):
            self.assertEqual(self.parent["cell_columns"][column],
                             self.full["cell_columns"][column], column)
        for column in ("soil_depth_m", "annual_precipitation_mm",
                       "annual_temperature_c", "seasonal_precipitation_mm", "salinity",
                       "mineral_nutrient_supply", "waterlogging_fraction"):
            self.assertIn(column, self.parent["cell_columns"])
        for key in ("lakes", "river_contract", "enclosed_basins", "config"):
            self.assertEqual(self.parent[key], self.full[key], key)
        self.assertEqual(self.parent["river_contract"]["version"], "parent-river-contract-4")
        self.assertEqual(self.parent["shore_land_fraction"], self.full["shore_land_fraction"])
        shore = self.full["sparse_cell_columns"]["shore_dry_land_fraction"]
        non_ocean = [index for index, code in enumerate(
            self.full["cell_columns"]["surface_class_code"]) if code != 0]
        self.assertEqual([round(self.parent["cell_columns"]["shore_dry_land_fraction"][index], 4)
                          for index in non_ocean], shore["values"])

    def test_landscape_mosaic_aligns_vegetation_terrain_and_streams(self):
        source = TileSource(parent_from_export(self.parent))
        centre = (source.tiles.width // 2, source.tiles.height // 2)
        landscape = source.mosaic_view(*centre, "landscape")
        biome = source.mosaic_view(*centre, "biome")
        terrain = source.mosaic_view(*centre, "terrain")
        tree_cover = source.mosaic_view(*centre, "tree_cover")
        self.assertEqual(landscape["values"], biome["values"])
        self.assertEqual(landscape["water"], terrain["water"])
        self.assertEqual(landscape["streams"], terrain["streams"])
        self.assertEqual(landscape["downstream"], terrain["downstream"])
        self.assertTrue(all(
            (actual is None and expected is None)
            or (actual is not None and expected is not None
                and abs(actual - expected) <= 0.001)
            for actual, expected in zip(landscape["tree_cover"], tree_cover["values"])))
        self.assertTrue(all(
            (actual is None and expected is None)
            or (actual is not None and expected is not None
                and abs(actual - expected) <= 0.051)
            for actual, expected in zip(landscape["elevation_m"], terrain["values"])))

    def test_stale_river_contract_is_rebuilt_on_load(self):
        stale = dict(self.parent)
        stale["river_contract"] = {"version": "parent-river-contract-2"}
        self.assertEqual(parent_from_export(stale).river_contract["version"],
                         "parent-river-contract-4")

    def test_fingerprint_follows_the_parent_facts(self):
        first = parent_fingerprint(parent_from_export(self.parent))
        self.assertEqual(first, parent_fingerprint(parent_from_export(self.parent)))
        changed = json.loads(json.dumps(self.parent))
        changed["cell_columns"]["elevation_m"][0] += 1.0
        self.assertNotEqual(first, parent_fingerprint(parent_from_export(changed)))
        changed = json.loads(json.dumps(self.parent))
        changed["cell_columns"]["soil_depth_m"][0] += 0.1
        self.assertNotEqual(first, parent_fingerprint(parent_from_export(changed)))
        changed = json.loads(json.dumps(self.parent))
        changed["cell_columns"]["annual_temperature_c"][0] += 0.1
        self.assertNotEqual(first, parent_fingerprint(parent_from_export(changed)))
        changed = json.loads(json.dumps(self.parent))
        changed["cell_columns"]["salinity"][0] += 0.1
        self.assertNotEqual(first, parent_fingerprint(parent_from_export(changed)))
        changed = json.loads(json.dumps(self.parent))
        changed["cell_columns"]["mineral_nutrient_supply"][0] += 0.1
        self.assertNotEqual(first, parent_fingerprint(parent_from_export(changed)))
        changed = json.loads(json.dumps(self.parent))
        changed["cell_columns"]["waterlogging_fraction"][0] += 0.1
        self.assertNotEqual(first, parent_fingerprint(parent_from_export(changed)))
        changed = json.loads(json.dumps(self.parent))
        changed["cell_columns"]["shore_dry_land_fraction"][0] += 0.001
        self.assertNotEqual(first, parent_fingerprint(parent_from_export(changed)))

    def test_local_soil_uses_terrain_water_and_parent_inputs(self):
        import numpy as np

        source = TileSource(parent_from_export(self.parent))
        land = next((x, y) for y in range(source.tiles.height)
                    for x in range(source.tiles.width)
                    if source.record(x, y)["status"] == GENERATED)
        record = source.record(*land)
        soil = record["soil"]
        tile = record["tile"]
        self.assertEqual(soil.depth_m.shape, (25, 25))
        self.assertTrue((soil.depth_m[~tile.is_water] >= 0).all())
        self.assertTrue((soil.depth_m[tile.is_water] == 0).all())
        self.assertTrue((soil.soil_class_code[tile.is_water] == 0).all())
        dry = ~tile.is_water
        np.testing.assert_allclose(soil.sand_fraction[dry] + soil.silt_fraction[dry]
                                   + soil.clay_fraction[dry], 1.0, rtol=0, atol=1e-15)
        payload = source.tile_payload(*land)
        self.assertEqual(len(payload["soil"]["depth_m"]), 625)
        self.assertEqual(len(payload["soil"]["salinity"]), 625)
        self.assertEqual(payload, TileSource(parent_from_export(self.parent)).tile_payload(*land))

    def test_local_salinity_preserves_parent_mean_and_shared_edge(self):
        import numpy as np
        data = copy.deepcopy(self.parent)
        width = data["grid_width"]
        source = TileSource(parent_from_export(data))
        pair = next((x, y) for y in range(source.tiles.height)
                    for x in range(source.tiles.width - 1)
                    if source.record(x, y)["status"] == GENERATED
                    and source.record(x + 1, y)["status"] == GENERATED
                    and np.max(source.record(x, y)["vegetation"].potential_productivity_kg_m2_year) > 0.05)
        x, y = pair
        data["cell_columns"]["salinity"] = [0.0] * (width * data["grid_height"])
        data["cell_columns"]["salinity"][y * width + x] = 0.30
        data["cell_columns"]["salinity"][y * width + x + 1] = 0.45
        source = TileSource(parent_from_export(data))
        left, right = source.record(x, y), source.record(x + 1, y)
        for record, target in ((left, 0.30), (right, 0.45)):
            tile, salt = record["tile"], record["soil"].salinity
            self.assertAlmostEqual(float(np.mean(salt[~tile.is_water])), target, places=10)
            self.assertTrue(np.all(salt[tile.is_water] == 0))
            self.assertTrue(np.all((salt >= 0) & (salt <= 1)))
            self.assertGreater(float(np.ptp(salt[~tile.is_water])), 0)
        shared_dry = ~left["tile"].is_water[:, -1] & ~right["tile"].is_water[:, 0]
        np.testing.assert_allclose(left["soil"].salinity[:, -1][shared_dry],
                                   right["soil"].salinity[:, 0][shared_dry])
        fresh = copy.deepcopy(data)
        fresh["cell_columns"]["salinity"] = [0.0] * len(fresh["cell_columns"]["salinity"])
        fresh_vegetation = TileSource(parent_from_export(fresh)).record(x, y)["vegetation"]
        self.assertFalse(np.array_equal(
            left["vegetation"].potential_productivity_kg_m2_year,
            fresh_vegetation.potential_productivity_kg_m2_year))
        self.assertIn("salinity", source.tile_payload(x, y)["soil"])
        cell = next(cell for row in source.local_view(x * 5 + 2, y * 5 + 2)["children"]
                    for cell in row if cell.get("soil"))
        self.assertIn("salinity", cell["soil"])

    def test_local_salinity_blends_neighbouring_parent_values_into_tile(self):
        import numpy as np
        from types import SimpleNamespace
        from backend.tile_soil import _local_salinity

        values = np.full((3, 3), 0.2)
        values[1, 1] = 0.5
        parent = SimpleNamespace(soil_refinement=SimpleNamespace(salinity=values))
        ground = np.ones((25, 25))
        salinity = _local_salinity(
            parent, 1, 1, np.ones_like(ground, dtype=bool), ground,
            ground, ground * 100, ground * 20, ground * 0, ground * 10,
        )

        self.assertAlmostEqual(float(np.mean(salinity)), 0.5, places=10)
        self.assertGreater(float(salinity[12, 0]), 0.2)
        self.assertLess(float(salinity[12, 0]), 0.5)
        self.assertLess(float(salinity[12, 1] - salinity[12, 0]), 0.1)
        self.assertGreater(float(salinity[12, 5] - salinity[12, 0]), 0.1)

    def test_local_salinity_does_not_dip_between_similar_salty_rows(self):
        import numpy as np
        from types import SimpleNamespace
        from backend.tile_soil import _local_salinity

        values = np.full((4, 3), 0.2)
        values[1:3, 1] = 0.45
        parent = SimpleNamespace(soil_refinement=SimpleNamespace(salinity=values))
        ground = np.ones((25, 25))

        def refine(y):
            return _local_salinity(
                parent, 1, y, np.ones_like(ground, dtype=bool), ground,
                ground, ground * 100, ground * 20, ground * 0, ground * 10,
            )

        north, south = refine(1), refine(2)
        self.assertAlmostEqual(float(np.mean(north)), 0.45, places=10)
        self.assertAlmostEqual(float(np.mean(south)), 0.45, places=10)
        np.testing.assert_allclose(north[-1], south[0])
        self.assertLess(float(north[-5, 12] - north[-1, 12]), 0.05)
        self.assertLess(float(south[4, 12] - south[0, 12]), 0.05)

    def test_local_salinity_rises_towards_saltier_parent(self):
        import numpy as np
        from types import SimpleNamespace
        from backend.tile_soil import _local_salinity

        values = np.tile([0.2, 0.2, 0.45, 0.45], (3, 1))
        parent = SimpleNamespace(soil_refinement=SimpleNamespace(salinity=values))
        ground = np.ones((25, 25))

        def refine(x):
            return _local_salinity(
                parent, x, 1, np.ones_like(ground, dtype=bool), ground,
                ground, ground * 100, ground * 20, ground * 0, ground * 10,
            )

        low, high = refine(1), refine(2)
        self.assertAlmostEqual(float(np.mean(low)), 0.2, places=10)
        self.assertAlmostEqual(float(np.mean(high)), 0.45, places=10)
        np.testing.assert_allclose(low[:, -1], high[:, 0])
        transect = np.r_[low[12], high[12]]
        self.assertTrue(np.all(np.diff(transect[8:42]) >= -1e-10))

    def test_local_flow_concentration_refines_salinity_without_changing_mean(self):
        import numpy as np
        from types import SimpleNamespace
        from backend.tile_soil import _local_salinity

        values = np.full((3, 3), 0.35)
        parent = SimpleNamespace(soil_refinement=SimpleNamespace(salinity=values))
        ground = np.ones((25, 25))
        flow = np.zeros_like(ground)
        flow[12, 12] = 1.0

        def refine(concentration):
            return _local_salinity(
                parent, 1, 1, np.ones_like(ground, dtype=bool), ground,
                ground, ground * 100, ground * 20, ground * 0, ground * 10,
                concentration,
            )

        even, focused = refine(np.zeros_like(flow)), refine(flow)
        self.assertAlmostEqual(float(np.mean(focused)), 0.35, places=10)
        self.assertGreater(float(focused[12, 12]), float(even[12, 12]))
        np.testing.assert_allclose(focused[:, 0], even[:, 0])

    def test_older_parent_without_salinity_keeps_local_soil_available(self):
        import numpy as np
        data = copy.deepcopy(self.parent)
        del data["cell_columns"]["salinity"]
        source = TileSource(parent_from_export(data))
        address = next((x, y) for y in range(source.tiles.height)
                       for x in range(source.tiles.width)
                       if source.record(x, y)["status"] == GENERATED)
        record = source.record(*address)
        self.assertIsNotNone(record.get("soil"))
        self.assertTrue(np.all(record["soil"].salinity == 0))

    def test_local_nutrients_follow_parent_baseline_and_reach_vegetation(self):
        import numpy as np
        data = copy.deepcopy(self.parent)
        source = TileSource(parent_from_export(data))
        address = next((x, y) for y in range(source.tiles.height)
                       for x in range(source.tiles.width)
                       if source.record(x, y)["status"] == GENERATED
                       and np.max(source.record(x, y)["vegetation"].potential_productivity_kg_m2_year) > 0.05)
        x, y = address
        index = y * data["grid_width"] + x
        data["cell_columns"]["mineral_nutrient_supply"][index] = 0.90
        high = TileSource(parent_from_export(data)).record(x, y)
        dry = ~high["tile"].is_water
        nutrients = high["soil"].mineral_nutrient_supply
        self.assertGreater(float(np.mean(nutrients[dry])), 0.80)
        self.assertLessEqual(float(np.mean(nutrients[dry])), 0.90 + 1e-12)
        self.assertTrue(np.all(nutrients[~dry] == 0))
        self.assertTrue(np.all((nutrients >= 0) & (nutrients <= 1)))
        data["cell_columns"]["mineral_nutrient_supply"][index] = 0.30
        low = TileSource(parent_from_export(data)).record(x, y)
        self.assertAlmostEqual(float(np.mean(low["soil"].mineral_nutrient_supply[dry])),
                               0.30, places=10)
        self.assertGreater(float(np.mean(high["soil"].mineral_nutrient_supply[dry])),
                           float(np.mean(low["soil"].mineral_nutrient_supply[dry])))
        self.assertFalse(np.array_equal(
            high["vegetation"].potential_productivity_kg_m2_year,
            low["vegetation"].potential_productivity_kg_m2_year))
        data["cell_columns"]["mineral_nutrient_supply"][index] = 1.0
        saturated_parent = TileSource(parent_from_export(data)).record(x, y)["soil"]
        self.assertGreater(float(np.ptp(saturated_parent.mineral_nutrient_supply[dry])), 0)

    def test_older_parent_without_nutrient_anchor_keeps_local_soil(self):
        import numpy as np
        data = copy.deepcopy(self.parent)
        del data["cell_columns"]["mineral_nutrient_supply"]
        source = TileSource(parent_from_export(data))
        address = next((x, y) for y in range(source.tiles.height)
                       for x in range(source.tiles.width)
                       if source.record(x, y)["status"] == GENERATED)
        self.assertTrue(np.isfinite(source.record(*address)["soil"].mineral_nutrient_supply).all())

    def test_local_volcanic_deposit_adds_nutrients(self):
        import numpy as np
        data = copy.deepcopy(self.parent)
        del data["cell_columns"]["mineral_nutrient_supply"]
        source = TileSource(parent_from_export(data))
        address = next((x, y) for y in range(source.tiles.height)
                       for x in range(source.tiles.width)
                       if source.record(x, y)["status"] == GENERATED
                       and np.any(~source.record(x, y)["tile"].is_water))
        x, y = address
        index = y * data["grid_width"] + x
        data["cell_columns"]["base_cation_supply"][index] = 0.3
        data["cell_columns"]["clay_yield"][index] = 0.3
        data["cell_columns"]["lithology_code"][index] = LITHOLOGY["mafic_intrusive"]
        intrusive = TileSource(parent_from_export(data)).record(x, y)["soil"]
        data["cell_columns"]["lithology_code"][index] = LITHOLOGY["mafic_volcanic"]
        volcanic = TileSource(parent_from_export(data)).record(x, y)["soil"]
        deposit = volcanic.parent_material_code == PARENT["volcanic_deposit"]
        self.assertTrue(np.any(deposit))
        self.assertGreater(float(np.mean(volcanic.mineral_nutrient_supply[deposit])),
                           float(np.mean(intrusive.mineral_nutrient_supply[deposit])))

    def test_local_waterlogging_uses_parent_and_seasonal_rain(self):
        import numpy as np
        data = copy.deepcopy(self.parent)
        source = TileSource(parent_from_export(data))
        address = next((x, y) for y in range(source.tiles.height)
                       for x in range(source.tiles.width)
                       if source.record(x, y)["status"] == GENERATED
                       and data["cell_columns"]["annual_precipitation_mm"][y * data["grid_width"] + x] > 700
                       and np.max(source.record(x, y)["vegetation"].potential_productivity_kg_m2_year) > 0.05)
        x, y = address
        index = y * data["grid_width"] + x
        data["cell_columns"]["waterlogging_fraction"][index] = 0.40
        wet = TileSource(parent_from_export(data)).record(x, y)
        dry = ~wet["tile"].is_water
        values = wet["soil"].waterlogging_fraction
        self.assertAlmostEqual(float(np.mean(values[dry])), 0.40, delta=0.02)
        self.assertGreater(float(np.ptp(values[dry])), 0)
        self.assertTrue(np.all(values[~dry] == 0))
        data["cell_columns"]["waterlogging_fraction"][index] = 0.15
        drained = TileSource(parent_from_export(data)).record(x, y)
        self.assertLess(float(np.mean(drained["soil"].waterlogging_fraction[dry])),
                        float(np.mean(values[dry])))
        self.assertFalse(np.array_equal(
            wet["vegetation"].potential_productivity_kg_m2_year,
            drained["vegetation"].potential_productivity_kg_m2_year))
        data["cell_columns"]["waterlogging_fraction"][index] = 0.40
        annual = data["cell_columns"]["annual_precipitation_mm"][index]
        data["cell_columns"]["seasonal_precipitation_mm"][index] = [annual / 4] * 4
        even = TileSource(parent_from_export(data)).record(x, y)["soil"].waterlogging_fraction
        data["cell_columns"]["seasonal_precipitation_mm"][index] = [annual * .7, annual * .1,
                                                                      annual * .1, annual * .1]
        uneven = TileSource(parent_from_export(data)).record(x, y)["soil"].waterlogging_fraction
        self.assertFalse(np.array_equal(even, uneven))

    def test_older_parent_without_waterlogging_anchor_keeps_local_soil(self):
        import numpy as np
        data = copy.deepcopy(self.parent)
        del data["cell_columns"]["waterlogging_fraction"]
        source = TileSource(parent_from_export(data))
        address = next((x, y) for y in range(source.tiles.height)
                       for x in range(source.tiles.width)
                       if source.record(x, y)["status"] == GENERATED)
        self.assertTrue(np.isfinite(source.record(*address)["soil"].waterlogging_fraction).all())

    def test_soil_variation_wraps_with_the_world(self):
        import numpy as np
        east = np.asarray([0.5, 7.5, 99.5])
        south = np.asarray([12.5, 12.5, 12.5])
        self.assertTrue(np.allclose(_noise(54321, 100, east, south),
                                    _noise(54321, 100, east + 100, south), atol=1e-14))

    def test_local_vegetation_is_deterministic_and_masks_water(self):
        import numpy as np
        parent = parent_from_export(self.parent)
        source = TileSource(parent)
        address = next((x, y) for y in range(source.tiles.height)
                       for x in range(source.tiles.width)
                       if source.record(x, y)["status"] == GENERATED)
        record = source.record(*address)
        vegetation = record["vegetation"]
        self.assertEqual(vegetation.biome_code.shape, (25, 25))
        self.assertTrue(np.isfinite(vegetation.potential_productivity_kg_m2_year).all())
        self.assertTrue((vegetation.potential_productivity_kg_m2_year[record["tile"].is_water] == 0).all())
        self.assertTrue((vegetation.biome_code[record["tile"].is_water] == 0).all())
        self.assertEqual(source.tile_payload(*address),
                         TileSource(parent_from_export(self.parent)).tile_payload(*address))
        local = source.local_view(address[0] * 5 + 2, address[1] * 5 + 2)
        self.assertTrue(any(cell.get("vegetation") for row in local["children"] for cell in row))
        changed = copy.deepcopy(self.parent)
        # Warm this cold fixture enough to cross the growing threshold.
        changed["cell_columns"]["annual_temperature_c"][address[1] * source.tiles.width + address[0]] += 10
        modified = TileSource(parent_from_export(changed)).record(*address)["vegetation"]
        self.assertFalse(np.array_equal(vegetation.potential_productivity_kg_m2_year,
                                        modified.potential_productivity_kg_m2_year))

    def test_parent_guidance_interpolates_across_tile_boundary(self):
        import numpy as np
        values = np.asarray([[0.0, 10.0, 20.0], [0.0, 10.0, 20.0]])
        left = _interpolate_parent(values, 0, 0, 25)
        right = _interpolate_parent(values, 1, 0, 25)
        self.assertAlmostEqual(right[12, 0] - left[12, -1], 0.4)

    def test_distant_soil_parent_does_not_change_a_tile(self):
        original = parent_from_export(self.parent)
        source = TileSource(original)
        x, y = next((x, y) for y in range(source.tiles.height)
                    for x in range(source.tiles.width)
                    if source.record(x, y)["status"] == GENERATED)
        changed = copy.deepcopy(self.parent)
        far_x = (x + 6) % source.tiles.width
        far_y = 9 if y < 5 else 0
        changed["cell_columns"]["soil_depth_m"][far_y * source.tiles.width + far_x] += 1
        second = TileSource(parent_from_export(changed))
        import numpy as np
        self.assertTrue(np.array_equal(source.record(x, y)["soil"].depth_m,
                                       second.record(x, y)["soil"].depth_m))

    def test_every_parent_of_a_generated_world_resolves(self):
        source = TileSource(parent_from_export(self.parent))
        statuses = {GENERATED: 0, WATER: 0, PENDING: 0}
        for y in range(source.tiles.height):
            for x in range(source.tiles.width):
                record = source.record(x, y)
                statuses[record["status"]] += 1
                self.assertEqual(record["failures"], 0, (x, y, record.get("checks")))
        self.assertGreater(statuses[GENERATED], 0)
        self.assertEqual(statuses[PENDING], 0)

    def handler(self):
        class FixtureHandler(RegionalHandler):
            world_path = self.path
            regional_parent_path = self.parent_path
            parent = None
            parent_mtime = None
            tile_source = None
            overview = None

            def send_response(self, code):
                self.status = code

            def send_header(self, *args):
                pass

            def end_headers(self):
                pass

        def request(path, status=200):
            handler = object.__new__(FixtureHandler)
            handler.path = path
            handler.wfile = BytesIO()
            handler.do_GET()
            self.assertEqual(handler.status, status, path)
            return handler.wfile.getvalue()

        return request

    def test_server_serves_tiles_and_windows(self):
        request = self.handler()
        region = json.loads(request("/api/tile/region?x=2&y=2"))
        self.assertEqual((region["kind"], region["child_width"]), ("tile_region_view", 15))
        self.assertEqual(region["parent_values"], "unrounded")
        self.assertEqual(region["validation"]["invariant_failures"], 0)
        self.assertEqual(len(region["parent_fingerprint"]), 64)
        source = TileSource(parent_from_export(self.parent))
        land_x, land_y = next((x, y) for y in range(source.tiles.height)
                              for x in range(source.tiles.width)
                              if source.record(x, y)["status"] == GENERATED)
        local = json.loads(request(f"/api/tile/local?x={land_x*5+2}&y={land_y*5+2}"))
        self.assertEqual((local["kind"], local["child_height"]), ("tile_local_view", 15))
        land_cells = [cell for row in local["children"] for cell in row if cell.get("soil")]
        self.assertTrue(land_cells)
        self.assertIn("depth_m", land_cells[0]["soil"])
        self.assertIn("biome", land_cells[0]["vegetation"])
        tile = json.loads(request("/api/tile?x=2&y=2"))
        self.assertEqual((tile["kind"], tile["parent"]), ("tile", [2, 2]))
        overview = json.loads(request("/api/refinement/overview"))
        self.assertEqual((overview["grid_width"], overview["grid_height"]), (16, 10))
        mosaic = json.loads(request("/api/tile/mosaic?x=8&y=5&layer=salinity"))
        self.assertEqual((mosaic["kind"], mosaic["width"], mosaic["origin_parent"]),
                         ("mosaic", 125, [6, 3]))
        self.assertEqual(len(mosaic["values"]), 125 * 125)
        self.assertEqual(len(mosaic["water"]), 125 * 125)
        self.assertEqual(len(mosaic["discharge"]), 125 * 125)
        self.assertEqual(len(mosaic["downstream"]), 125 * 125)
        self.assertEqual(len(mosaic["inlet_water"]), 125 * 125)
        self.assertTrue(any(flow > 0 for flow in mosaic["discharge"]))
        self.assertTrue(all(target == -1 or 0 <= target < 125 * 125
                            for target in mosaic["downstream"]))
        self.assertTrue(all(
            max(abs(index % 125 - target % 125),
                abs(index // 125 - target // 125)) == 1
            for index, target in enumerate(mosaic["downstream"]) if target >= 0))
        self.assertTrue(any(value is not None for value in mosaic["values"]))
        for layer in ("landscape", "terrain", "water", "material", "soil_class", "soil_depth",
                      "texture", "nutrients", "waterlogging", "biome",
                      "productivity", "tree_cover"):
            self.assertEqual(json.loads(request(
                f"/api/tile/mosaic?x=8&y=5&layer={layer}"))["layer"], layer)
        self.assertIn("error", json.loads(request(
            "/api/tile/mosaic?x=8&y=5&layer=unknown", status=400)))
        self.assertEqual(request("/api/tile/region?x=2&y=2"),
                         request("/api/tile/region?x=2&y=2"))
        self.assertIn("error", json.loads(request("/api/tile?x=99&y=2", status=400)))
        self.assertIn("error", json.loads(request("/api/tile/local?x=0&y=999", status=400)))

    def test_server_says_when_it_reads_the_rounded_export(self):
        request = self.handler()
        original = os.stat(self.parent_path)
        older = os.stat(self.path).st_mtime_ns - 5_000_000_000
        try:
            os.utime(self.parent_path, ns=(older, older))
            region = json.loads(request("/api/tile/region?x=2&y=2"))
        finally:
            os.utime(self.parent_path, ns=(original.st_atime_ns, original.st_mtime_ns))
        self.assertEqual(region["parent_values"], "rounded_display")
        self.assertTrue(region["parent_source"].endswith("world.json"))


if __name__ == "__main__":
    unittest.main()
