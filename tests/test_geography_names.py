import importlib.util
import unittest
from pathlib import Path


class GeographyNameTests(unittest.TestCase):
    def test_map_objectives_keep_the_french_character_name(self):
        root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location("build_geography_data", root / "tools/build_geography_data.py")
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        self.assertEqual(builder.objective_label({"link": "page#Drak"}), "Objectif - Forjann")
        self.assertEqual(builder.objective_label({"link": "page#Sidon"}), "Objectif - Sidon")


if __name__ == "__main__":
    unittest.main()
