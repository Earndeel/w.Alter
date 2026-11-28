"""28/11 (Monsieur): the docs say « for a page, pass url=… (+ objective) »; an objective without fields is a read
guided by the objective, not an error asking for expected_fields."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from walter_browse import facade  # noqa: E402


class ObjectiveRead(unittest.TestCase):
    def test_url_and_objective_is_a_guided_read(self):
        r = facade._validate_request({"url": "https://example.org/a", "objective": "résumer la page"})
        self.assertTrue(r["content_only"])
        self.assertEqual(r["objective"], "résumer la page")
        self.assertIsNone(r["expected_fields"])

    def test_a_url_alone_still_asks_what_to_do(self):
        with self.assertRaises(ValueError):
            facade._validate_request({"url": "https://example.org/a"})

    def test_fields_still_mean_extraction(self):
        r = facade._validate_request({"url": "https://example.org/a", "objective": "prix",
                                      "expected_fields": {"price": "number"}, "min_records": 3})
        self.assertFalse(r["content_only"])


if __name__ == "__main__":
    unittest.main()
