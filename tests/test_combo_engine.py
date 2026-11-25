import unittest

from src.scoring.combo_engine import analyze_board, combos_for_card


class ComboEngineTests(unittest.TestCase):
    def setUp(self):
        self.index = {
            "by_card": {
                "A": ["ab", "abb", "abcd"],
                "B": ["ab", "abb", "abcd"],
                "C": ["abcd"],
            },
            "combos": {
                "ab": {"id": "ab", "cards": {"A": 1, "B": 1}, "steps": ["Loop."], "results": [{"name": "Win"}]},
                "abb": {"id": "abb", "cards": {"A": 1, "B": 2}, "steps": [], "results": []},
                "abcd": {"id": "abcd", "cards": {"A": 1, "B": 1, "C": 1, "D": 1}, "steps": [], "results": []},
            },
        }

    def test_card_lookup_returns_combo_id_and_details(self):
        result = combos_for_card("A", index=self.index)
        self.assertEqual(set(result), {"ab", "abb", "abcd"})
        self.assertEqual(result["ab"]["steps"], ["Loop."])

    def test_board_reports_complete_and_one_piece_away(self):
        result = analyze_board(["A", "B"], index=self.index)
        self.assertEqual([combo["id"] for combo in result["complete"]], ["ab"])
        self.assertEqual(result["near"][0]["missing"], {"B": 1})
        self.assertEqual(result["near"][1]["missing"], {"C": 1, "D": 1})

    def test_duplicate_piece_quantities_are_respected(self):
        result = analyze_board(["A", "B", "B"], index=self.index)
        self.assertIn("abb", {combo["id"] for combo in result["complete"]})

    def test_negative_missing_limit_is_rejected(self):
        with self.assertRaises(ValueError):
            analyze_board(["A"], index=self.index, max_missing=-1)


if __name__ == "__main__":
    unittest.main()
