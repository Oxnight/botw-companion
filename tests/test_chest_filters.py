import unittest

from botw_companion.analyzer import _treasure_filter


class ChestFilterTests(unittest.TestCase):
    def test_keywords_match_whole_words_only(self):
        for content, expected in (
            ("Flèche archéonique", "coffre_fleche"),
            ("Flèche archéonique x3", "coffre_fleche"),
            ("Arc de la dévotion", "coffre_arc"),
            ("Arc royal", "coffre_arc"),
            ("Flèche de feu x10", "coffre_fleche"),
        ):
            with self.subTest(content=content):
                self.assertEqual(_treasure_filter({"contenu": content})[0], expected)


if __name__ == "__main__":
    unittest.main()
