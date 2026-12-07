"""Regression checks for the course snapshot, custom inputs and screening rules."""

from io import StringIO
import unittest

import pandas as pd

from market import DEFAULT_SYMBOLS, csv_template, load_snapshot, read_snapshot_csv, screen


class MarketTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.course = load_snapshot()

    def test_course_cells_and_missing_data(self):
        result = screen(self.course, DEFAULT_SYMBOLS).table
        self.assertEqual(result.index.tolist(), list(DEFAULT_SYMBOLS))
        self.assertEqual(result["status"].value_counts().to_dict(), {"Screened": 20, "No data in snapshot": 10})
        self.assertEqual(result.at["AAPL", "debtToEquity"], 145.0)
        self.assertAlmostEqual(result.at["AAPL", "salesYield"], 25.974 / 214.1)
        self.assertTrue(pd.isna(result.at["AXP", "freeCashflow"]))
        self.assertTrue(pd.isna(result.at["JPM", "currentPrice"]))
        self.assertEqual(result.at["JPM", "signal"], "Unrated")

    def test_order_independent_centroid_signals(self):
        forward = screen(self.course, DEFAULT_SYMBOLS).table
        reverse = screen(self.course, reversed(DEFAULT_SYMBOLS)).table
        pd.testing.assert_frame_equal(forward.sort_index(), reverse.sort_index())
        ranked = forward.dropna(subset=["cluster"]).groupby("cluster")
        centroid_scores = ranked[["valueScore", "qualityScore"]].mean().mean(axis=1)
        self.assertEqual(centroid_scores.idxmax(), 1)
        self.assertEqual(centroid_scores.idxmin(), 4)
        self.assertTrue((ranked.get_group(1)["signal"] == "Long").all())
        self.assertTrue((ranked.get_group(4)["signal"] == "Short").all())

    def test_tied_extremes(self):
        # Equally spaced single-firm centroids with opposing value and quality.
        csv = csv_template() + "".join(
            f"{name},2025-01-01,fixture,10,{10 * i},{-i / 10},{-i / 10}\n"
            for i, name in enumerate(("AAA", "BBB", "CCC", "DDD"))
        )
        snapshot = read_snapshot_csv(StringIO(csv))
        result = screen(snapshot, snapshot.index)
        self.assertEqual(result.table["cluster"].nunique(), 4)
        self.assertTrue((result.table["signal"] == "Neutral").all())
        self.assertFalse(result.longs or result.shorts)

    def test_custom_universe_and_insufficient_peers(self):
        csv = csv_template() + "xyz,2025-01-01,fixture,5,2,0.08,0.21\n"
        snapshot = read_snapshot_csv(StringIO(csv))
        result = screen(snapshot, [" xyz ", "XYZ", "AAPL"])
        self.assertEqual(result.table.index.tolist(), ["XYZ", "AAPL"])
        self.assertEqual(snapshot.attrs, {"as_of": "2025-01-01", "source": "fixture"})
        self.assertAlmostEqual(result.table.at["XYZ", "salesYield"], 0.4)
        self.assertEqual(result.table.at["XYZ", "status"], "Insufficient distinct peers")
        self.assertEqual(result.table.at["AAPL", "status"], "No data in snapshot")
        self.assertFalse(result.longs or result.shorts)

    def test_reject_invalid_snapshots(self):
        row = "XYZ,2025-01-01,fixture,5,2,0.08,0.21\n"
        for rows in (row + row.lower(), row.replace("01-01", "02-30"),
                     row + row.replace("XYZ", "ABC").replace("01-01", "02-01"),
                     row.replace(",5,", ",invalid,")):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                read_snapshot_csv(StringIO(csv_template() + rows))


if __name__ == "__main__":
    unittest.main()
