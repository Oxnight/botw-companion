import struct
import unittest
from pathlib import Path


class MapTileTests(unittest.TestCase):
    def test_every_map_tile_is_a_complete_webp_file(self):
        tiles = sorted((Path(__file__).resolve().parents[1] / "botw_companion/web/map-tiles").rglob("*.webp"))
        self.assertGreater(len(tiles), 600)
        broken = []
        for tile in tiles:
            data = tile.read_bytes()
            if (data[:4] != b"RIFF" or data[8:12] != b"WEBP"
                    or struct.unpack("<I", data[4:8])[0] + 8 != len(data)):
                broken.append(tile.name)
        self.assertEqual(broken, [])


if __name__ == "__main__":
    unittest.main()
