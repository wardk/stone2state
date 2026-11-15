from types import SimpleNamespace
import unittest

import numpy as np

from backend.tile_soil import _stream_distance


class StreamDistanceTests(unittest.TestCase):
    def test_diagonal_portal_influences_the_other_two_corner_tiles(self):
        size = 25
        link = SimpleNamespace(source_cell=(size - 1, size - 1), receiver_cell=(0, 0),
                               seasonal_volume_m3=(50_000_000.0,) * 4)
        parent = SimpleNamespace(config=SimpleNamespace(
            hydrology=SimpleNamespace(season_duration_days=(91, 91, 91, 92))))
        corners = {name: SimpleNamespace(links=(link,) if name == "sw" else ())
                   for name in ("nw", "ne", "sw", "se")}
        tile = SimpleNamespace(size=size, is_stream=np.zeros((size, size), dtype=bool),
                               interface=SimpleNamespace(corners=corners))

        distance = _stream_distance(parent, tile)

        self.assertAlmostEqual(distance[-1, 0], 1.0)
        self.assertAlmostEqual(distance[-1, 1], np.sqrt(2.0))
        self.assertGreater(distance[0, 0], 2.5)
        self.assertAlmostEqual(_stream_distance(parent, tile, 5.0)[-1, 0], 1.0)

    def test_small_diagonal_link_does_not_create_a_stream_halo(self):
        size = 25
        link = SimpleNamespace(source_cell=(size - 1, size - 1), receiver_cell=(0, 0),
                               seasonal_volume_m3=(1.0,) * 4)
        parent = SimpleNamespace(config=SimpleNamespace(
            hydrology=SimpleNamespace(season_duration_days=(91, 91, 91, 92))))
        corners = {name: SimpleNamespace(links=(link,) if name == "sw" else ())
                   for name in ("nw", "ne", "sw", "se")}
        tile = SimpleNamespace(size=size, is_stream=np.zeros((size, size), dtype=bool),
                               interface=SimpleNamespace(corners=corners))

        self.assertTrue(np.isinf(_stream_distance(parent, tile)).all())


if __name__ == "__main__":
    unittest.main()
