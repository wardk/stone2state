import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from backend.export import parse_world_args


class WorldSettingsTests(TestCase):
    def test_toml_environment_and_cli_precedence(self):
        with TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as directory:
            config = Path(directory) / "world.toml"
            config.write_text("[world]\nseed = 7\nplates = 19\nplate_warp_strength = 0.12\n"
                              "[population]\nfraction_of_support = 0.18\nurban_share = 0.06\nrural_centre_share = 0.02\n"
                              "[settlements]\nsnapshot_seed = 12\nminimum_mapped_population = 750\n", encoding="utf-8")
            with patch.dict(os.environ, {"WORLD_SEED": "8", "WORLD_URBAN_SHARE": "0.07"}):
                args = parse_world_args(["--config", str(config), "--seed", "9", "--urban-share", "0.08"])
                self.assertEqual(args.seed, 9)
                self.assertEqual(args.plates, 19)
                self.assertEqual(args.plate_warp_strength, 0.12)
                self.assertEqual(args.grid_width, 320)
                self.assertEqual(args.urban_share, 0.08)
                self.assertEqual(args.fraction_of_support, 0.18)
                self.assertEqual(args.rural_centre_share, 0.02)
                self.assertEqual(args.snapshot_seed, 12)
                self.assertEqual(args.minimum_mapped_population, 750)

                env_args = parse_world_args(["--config", str(config)])
                self.assertEqual(env_args.seed, 8)
                self.assertEqual(env_args.urban_share, 0.07)

            with patch.dict(os.environ, {"WORLD_SEED": "invalid"}):
                cli_args = parse_world_args(["--config", str(config), "--seed", "9"])
                self.assertEqual(cli_args.seed, 9)
