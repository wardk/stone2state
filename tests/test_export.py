from backend.world import LandscapeFoundationConfig
import unittest
import json
from copy import deepcopy
from dataclasses import replace

from backend.export import compact_ocean_columns, world_to_dict
from backend.fieldbook import fieldbook_from_export
from backend.generation import generate_world
from backend.ocean_currents import OceanCurrentsConfig
from backend.seasonal_winds import SeasonalWindsConfig
from backend.world import ClimateConfig, TectonicsConfig, WorldConfig


class ExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config = WorldConfig(
            grid_width=16,
            grid_height=10,
            seed=2468,
            landscape_foundation=LandscapeFoundationConfig(tectonics=TectonicsConfig(plate_count=4)),
            climate=ClimateConfig(moisture_transport_iterations=4),
        )
        cls.world = generate_world(config=config)
        cls.data = world_to_dict(cls.world)

    def test_cells_are_exported_as_equal_length_columns(self):
        self.assertNotIn("cells", self.data)
        columns = self.data["cell_columns"]
        expected_count = self.world.config.grid_width * self.world.config.grid_height
        self.assertTrue(columns)
        self.assertTrue(all(len(values) == expected_count for values in columns.values()))
        self.assertIn("terrain_detail_m", columns)
        self.assertIn("unclipped_elevation_m", columns)
        self.assertIn("elevation_clip_adjustment_m", columns)
        self.assertEqual(self.data["shore_land_fraction"]["shore_tile_count"],
                         self.world.food_production_potential.shore_tile_count)
        self.assertEqual(columns["shore_dry_land_fraction"],
                         [round(float(value), 4) for value in
                          self.world.food_production_potential.dry_land_fraction.ravel()])

    def test_enabled_climate_diagnostics_use_row_major_cells_and_quarter_order(self):
        config = replace(
            self.world.config,
            climate=replace(
                self.world.config.climate,
                ocean_currents=OceanCurrentsConfig(enabled=True),
                seasonal_winds=SeasonalWindsConfig(enabled=True),
            ),
        )
        world = generate_world(config=config)
        columns = world_to_dict(world)["cell_columns"]
        index = config.grid_width + 2
        self.assertNotIn("ocean_current_speed_ms", self.data["cell_columns"])
        self.assertNotIn("seasonal_wind_x", self.data["cell_columns"])
        self.assertEqual(len(columns["ocean_basin_id"]), config.grid_width * config.grid_height)
        self.assertEqual(
            columns["seasonal_wind_x"][index],
            [round(float(value), 4) for value in world.climate.seasonal_wind_x[:, 1, 2]],
        )
        self.assertEqual(
            columns["ocean_current_temperature_effect_c"][index],
            round(float(world.climate.ocean_current_temperature_effect_c[1, 2]), 4),
        )

    def test_compact_ocean_columns_preserve_every_cell_value(self):
        original = self.data["cell_columns"]
        packed = compact_ocean_columns(deepcopy(self.data))
        surface = original["surface_class_code"]
        non_ocean = [i for i, code in enumerate(surface) if code != 0]
        self.assertTrue(packed["sparse_cell_columns"])
        self.assertEqual(packed["cell_columns"]["elevation_m"], original["elevation_m"])
        for name, column in packed["sparse_cell_columns"].items():
            restored = [column["ocean_value"]] * len(surface)
            for index, value in zip(non_ocean, column["values"]):
                restored[index] = value
            self.assertEqual(restored, original[name], name)
        self.assertLess(len(json.dumps(packed, separators=(",", ":"))),
                        len(json.dumps(self.data, separators=(",", ":"))))

    def test_fieldbook_export_preserves_map_evidence_and_feature_identity(self):
        compact = fieldbook_from_export(self.data)
        self.assertEqual(compact["seed"], self.data["seed"])
        self.assertEqual(compact["cell_columns"]["elevation_m"],
                         self.data["cell_columns"]["elevation_m"])
        self.assertEqual(compact["geographic_features"]["region_ids"],
                         self.data["geographic_features"]["region_ids"])
        self.assertEqual(compact["ecological_features"]["features"],
                         self.data["ecological_features"]["features"])
        self.assertLess(len(compact["cell_columns"]), len(self.data["cell_columns"]))
        self.assertEqual({node["id"] for node in compact["model_atlas"]["nodes"]},
                         {node["id"] for node in self.data["model_atlas"]["nodes"]})
        self.assertEqual([segment["cells"] for segment in compact["river_segments"]],
                         [segment["cells"] for segment in self.data["river_segments"]])
        self.assertEqual([site["id"] for site in compact["settlements"]],
                         [site["id"] for site in self.data["settlement_snapshot"]["settlements"]])
        self.assertTrue(all(compact["overworld_names"]["names"][site["id"]]["familiar"]
                            for site in compact["settlements"]))

    def test_columns_use_row_major_cell_order(self):
        columns = self.data["cell_columns"]
        x, y = 7, 3
        index = y * self.world.config.grid_width + x
        self.assertEqual(columns["x_index"][index], x)
        self.assertEqual(columns["y_index"][index], y)
        self.assertEqual(
            columns["plate_id"][index], int(self.world.plate_ids[y, x])
        )
        self.assertEqual(
            columns["elevation_m"][index], round(float(self.world.elevation_m[y, x]), 1)
        )
        self.assertEqual(
            columns["seasonal_precipitation_mm"][index],
            [
                round(float(self.world.climate.seasonal_precipitation_mm[s, y, x]), 1)
                for s in range(4)
            ],
        )

    def test_geology_objects_and_legends_are_exported(self):
        self.assertEqual(
            len(self.data["tectonic_zones"]),
            len(self.world.bedrock.tectonic_zones),
        )
        self.assertEqual(
            len(self.data["bedrock_provinces"]),
            len(self.world.bedrock.provinces),
        )
        self.assertEqual(self.data["lithology_names"], list(self.world.bedrock.lithology_names))
        self.assertEqual(self.data["soil_class_names"], list(self.world.soil.soil_class_names))
        self.assertEqual(self.data["biome_names"], list(self.world.vegetation.biome_names))
        self.assertIn("soil_depth_m", self.data["cell_columns"])
        self.assertIn("carbon_storage_capacity_kg_m2", self.data["cell_columns"])
        self.assertIn("potential_productivity_kg_m2_year", self.data["cell_columns"])
        self.assertIn("biome_code", self.data["cell_columns"])

    def test_every_exported_config_field_has_a_unit(self):
        config = self.data["config"]
        units = self.data["config_units"]
        self.assertIn("fishing", config)
        for section in ("hydrology", "fishing", "resource_potential", "sailing", "population_geography",
                        "network_development", "settlement_snapshot"):
            with self.subTest(section=section):
                self.assertEqual(set(units[section]), set(config[section]))
        mode_units = units["population_geography"]["movement_foot"]
        self.assertEqual(set(mode_units), set(config["population_geography"]["movement_foot"]))

    def test_settlement_snapshot_export_keeps_occupation_distinct_from_network(self):
        snapshot = self.data["settlement_snapshot"]
        self.assertEqual(snapshot["population_unit"], "reference-person estimate")
        self.assertEqual(len(snapshot["candidate_decisions"]),
                         len(self.data["population_geography"]["candidates"]))
        self.assertTrue(all("selected" not in item for item in self.data["network_development"]["centres"]))
        self.assertEqual({item["candidate_id"] for item in snapshot["settlements"]},
                         {item["candidate_id"] for item in snapshot["candidate_decisions"] if item["occupied"]})
        self.assertIn("settlement_dispersed_reference_people", self.data["cell_columns"])
        self.assertAlmostEqual(snapshot["urban_reference_people"] + snapshot["rural_centre_reference_people"],
                               snapshot["settled_reference_people"], places=4)
        self.assertAlmostEqual(sum(item["rural_reference_people"] for item in snapshot["rural_place_estimates"]),
                               snapshot["dispersed_reference_people"], places=4)
        self.assertTrue(all(item["tier"] in {"regional urban centre", "local rural centre"}
                            for item in snapshot["settlements"]))
        self.assertIn("settlement_estimated_villages", self.data["cell_columns"])
        self.assertIn("settlement_estimated_hamlets", self.data["cell_columns"])

    def test_model_atlas_covers_every_simulation_layer(self):
        config = self.data["config"]
        self.assertIn("tectonics", config["landscape_foundation"])
        self.assertIn("elevation", config["landscape_foundation"])
        self.assertIn("sediment_mobility", config["surface_and_soil"])
        self.assertIn("maximum_soil_depth_m", config["surface_and_soil"])
        self.assertTrue({"tectonics", "elevation", "geology", "soil"}.isdisjoint(config))
        atlas = self.data["model_atlas"]
        self.assertEqual(
            {item["id"] for item in atlas["subsystems"]},
            {"landscape_foundation", "climate", "hydrology", "volcanism", "surface_and_soil", "vegetation", "ecological_features", "agriculture", "resource_potential", "sailing", "population_geography", "network_development", "settlement_snapshot"},
        )
        node_ids = {node["id"] for node in atlas["nodes"]}
        self.assertEqual(len(node_ids), len(atlas["nodes"]))
        self.assertTrue(all(
            relation["source"] in node_ids and relation["target"] in node_ids
            for relation in atlas["relations"]
        ))

    def test_model_atlas_explains_precipitation_in_reader_first_language(self):
        atlas = self.data["model_atlas"]
        nodes = {node["id"]: node for node in atlas["nodes"]}
        annual = nodes["climate.precipitation"]
        background = nodes["climate.background_rain"]
        terrain = nodes["climate.orographic_rain"]
        moisture = nodes["climate.moisture"]

        self.assertEqual(background["label"], "Ocean-sourced background precipitation")
        self.assertIn("does not trace or conserve", background["approximation"])
        self.assertEqual(terrain["label"], "Rain caused by rising terrain")
        self.assertIn("Scientific term: orographic precipitation", terrain["approximation"])
        self.assertIn("typical year", annual["real_world_analogue"])
        self.assertIn("not an observation", " ".join(annual["limitations"]))
        self.assertIn("not humidity", moisture["approximation"])
        self.assertEqual(annual["output_field"], "annual_precipitation_mm")

    def test_model_atlas_explains_elevation_in_reader_first_language(self):
        atlas = self.data["model_atlas"]
        nodes = {node["id"]: node for node in atlas["nodes"]}
        final = nodes["elevation.final"]

        self.assertEqual(final["label"], "Surface height relative to sea level")
        self.assertIn("Positive values", final["real_world_analogue"])
        self.assertIn("Scientific term: elevation", final["approximation"])
        self.assertIn("−7,000 through 6,500 metres", final["approximation"])
        self.assertIn("not a measured height", " ".join(final["limitations"]))
        self.assertIn("displayed land/ocean threshold", " ".join(final["limitations"]))
        self.assertEqual(final["output_field"], "elevation_m")

        self.assertEqual(nodes["elevation.base"]["label"], "Height set by crust type")
        self.assertIn("not an isostatic calculation", nodes["elevation.base"]["approximation"])
        self.assertEqual(nodes["elevation.tectonic"]["label"], "Change near plate boundaries")
        self.assertIn("heuristic", " ".join(nodes["elevation.tectonic"]["limitations"]))
        self.assertEqual(nodes["elevation.regional"]["label"], "Broad regional variation")
        self.assertIn("does not simulate erosion", nodes["elevation.regional"]["approximation"])
        self.assertEqual(nodes["elevation.detail"]["label"], "Local terrain detail")
        self.assertEqual(nodes["elevation.detail"]["output_field"], "terrain_detail_m")
        self.assertIn("several configured spatial scales", nodes["elevation.detail"]["approximation"])

    def test_model_atlas_explains_surface_material_in_reader_first_language(self):
        atlas = self.data["model_atlas"]
        nodes = {node["id"]: node for node in atlas["nodes"]}
        material = nodes["geology.parent"]

        self.assertEqual(material["label"], "Surface material")
        self.assertIn("Scientific term: soil parent material", material["approximation"])
        self.assertIn("ground surface", material["real_world_analogue"])
        self.assertIn("floodplain fraction", " ".join(material["limitations"]))
        self.assertIn("layered sediment column", " ".join(material["limitations"]))
        self.assertEqual(material["output_field"], "parent_material_code")

        relations = {
            (relation["source"], relation["target"]): relation["description"]
            for relation in atlas["relations"]
        }
        self.assertIn(("geology.slope", "geology.parent"), relations)
        self.assertIn("moved downslope", relations[("geology.slope", "geology.parent")])
        self.assertIn("separate mapped fraction", relations[("hydrology.floodplain_extent", "geology.parent")])

    def test_model_atlas_fields_and_source_references_resolve(self):
        columns = self.data["cell_columns"]
        for node in self.data["model_atlas"]["nodes"]:
            if node["output_field"] is not None:
                self.assertIn(node["output_field"], columns)
            source = node["source"]
            self.assertTrue(source["path"].startswith("backend/"))
            self.assertGreater(source["start_line"], 0)
            self.assertGreaterEqual(source["end_line"], source["start_line"])

    def test_model_atlas_explains_extended_hydrology(self):
        atlas = self.data["model_atlas"]
        nodes = {node["id"]: node for node in atlas["nodes"]}
        self.assertIn("steepest drop per kilometre", nodes["hydrology.routing"]["approximation"])
        self.assertIn("Eight-neighbor routing", " ".join(nodes["hydrology.routing"]["limitations"]))
        expected = {
            "hydrology.seasonal_discharge": "high_flow_ratio",
            "hydrology.perenniality": "perenniality_index",
            "hydrology.secondary_rivers": "secondary_channel_area_km2",
            "hydrology.floodplain_extent": "geomorphic_floodplain_fraction",
            "hydrology.seasonal_inundation": "seasonally_inundated_fraction",
            "hydrology.floodplain_area_time": "floodplain_aquatic_area_equivalent_km2",
            "hydrology.estuaries": "estuary_area_km2",
            "geology.floodplain_influence": "floodplain_soil_influence_fraction",
            "agriculture.flood_overlap": "seasonal_flood_exposure_fraction",
        }
        # Flood exposure is computed in the land-capability partition, not in soil.
        self.assertNotIn("soil.seasonal_flood_exposure", nodes)
        for node_id, field in expected.items():
            self.assertIn(node_id, nodes)
            self.assertEqual(nodes[node_id]["output_field"], field)
            self.assertTrue(nodes[node_id]["approximation"])
            self.assertTrue(nodes[node_id]["limitations"])
        relation_pairs = {
            (relation["source"], relation["target"])
            for relation in atlas["relations"]
        }
        self.assertIn(
            ("hydrology.seasonal_discharge", "hydrology.seasonal_inundation"),
            relation_pairs,
        )
        self.assertIn(
            ("hydrology.floodplain_extent", "geology.parent"), relation_pairs
        )
    def test_carrying_capacity_catalog_is_exported_with_complete_references(self):
        catalog = self.data["carrying_capacity_catalog"]
        self.assertEqual(catalog["calibration_status"], "provisional")
        self.assertEqual(
            set(catalog["species"]),
            {
                "species.harefolk",
                "species.pigfolk",
                "species.goatfolk",
                "species.catfolk",
                "species.otterfolk",
            },
        )
        self.assertEqual(set(catalog["production_systems"]), set(self.data["food_production_categories"]))
        for system in catalog["production_systems"].values():
            self.assertIn(system["output_food_id"], catalog["foods"])

    def test_population_geography_contract_is_exported(self):
        layer = self.data["population_geography"]
        self.assertEqual(layer["package_id"], self.world.config.population_geography.package_id)
        self.assertIn("candidates", layer)
        self.assertIn("connections", layer)
        self.assertIn("resource_entitlements", layer)
        columns = self.data["cell_columns"]
        self.assertIn("population_support_conservative_people", columns)
        self.assertIn("movement_wagon_unimproved_hours_per_km", columns)
        self.assertIn("unassigned_support_fraction", columns)

    def test_model_atlas_explains_freshwater_population_support(self):
        atlas = self.data["model_atlas"]
        nodes = {node["id"]: node for node in atlas["nodes"]}
        expected = {
            "population_geography.freshwater_sources": "population_support_freshwater_source_reliability",
            "population_geography.freshwater_distance": "population_support_reliable_freshwater_distance_km",
            "population_geography.routed_freshwater": "population_support_routed_freshwater_access",
            "population_geography.local_runoff_water": "population_support_local_runoff_freshwater_access",
            "population_geography.freshwater_access": "population_support_freshwater_access",
            "population_geography.population_support": "local_food_support_people",
            "population_geography.settlement_suitability": "settlement_suitability",
        }
        for node_id, output_field in expected.items():
            self.assertIn(node_id, nodes)
            self.assertEqual(nodes[node_id]["output_field"], output_field)
        relation_pairs = {(relation["source"], relation["target"]) for relation in atlas["relations"]}
        self.assertIn(("population_geography.freshwater_distance", "population_geography.routed_freshwater"), relation_pairs)
        self.assertIn(("population_geography.freshwater_access", "population_geography.settlement_suitability"), relation_pairs)
        self.assertNotIn(("population_geography.freshwater_access", "population_geography.population_support"), relation_pairs)


if __name__ == "__main__":
    unittest.main()
