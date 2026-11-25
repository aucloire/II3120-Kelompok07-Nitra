"""Feature-timing, horizon-alignment and leakage tests for direct forecasts."""

import unittest

import numpy as np

from ai.forecasting.horizon_features import (
    AUXILIARY_LAG_HOURS,
    FEATURE_SCHEMA,
    LOOKBACK_SECONDS,
    build_horizon_windows,
    purged_horizon_split,
    target_heldout_indices,
)


class HorizonFeatureTests(unittest.TestCase):
    def setUp(self):
        self.hours = 800
        self.do = {i * 3600: float(4 + 0.02 * i + (i % 24) / 100)
                   for i in range(self.hours)}
        self.ph = {i * 3600: 7.0 + (i % 12) / 100 for i in range(self.hours)}
        self.data = {"DO": self.do, "PH": self.ph}

    def test_five_horizons_have_exact_target_time_and_seasonal_reference(self):
        for horizon in (1, 3, 6, 12, 24):
            with self.subTest(horizon=horizon):
                windows = build_horizon_windows(
                    self.data, "DO", step_seconds=3600, horizon_hours=horizon,
                )
                self.assertGreater(len(windows.labels), 500)
                origin = int(windows.origins[0])
                self.assertEqual(int(windows.target_times[0]), origin + horizon * 3600)
                self.assertEqual(windows.labels[0], self.do[origin + horizon * 3600])
                self.assertEqual(windows.persistence[0], self.do[origin])
                self.assertEqual(windows.seasonal_naive[0],
                                 self.do[origin + (horizon - 24) * 3600])
                if horizon == 24:
                    self.assertTrue(np.array_equal(windows.persistence, windows.seasonal_naive))

    def test_feature_names_match_features_and_exclude_future(self):
        window = build_horizon_windows(self.data, "DO", step_seconds=3600,
                                       horizon_hours=3, auxiliaries=("PH",))
        self.assertEqual(FEATURE_SCHEMA, "nitra-direct-horizon-v1")
        self.assertEqual(window.features.shape[1], len(window.feature_names))
        self.assertEqual(window.features.shape[1], 11 + len(AUXILIARY_LAG_HOURS))
        origin = int(window.origins[0])
        assert origin >= LOOKBACK_SECONDS
        self.assertEqual(window.features[0, 0], self.do[origin])
        self.assertEqual(window.features[0, -4], self.ph[origin])
        self.assertEqual(window.features[0, -1], self.ph[origin - 24 * 3600])
        baseline = window.features[0].copy()
        altered = {**self.data, "DO": dict(self.do)}
        altered["DO"][origin + 3 * 3600] = -999.0
        alternative = build_horizon_windows(altered, "DO", step_seconds=3600,
                                            horizon_hours=3, auxiliaries=("PH",))
        ix = int(np.searchsorted(alternative.origins, origin))
        np.testing.assert_array_equal(alternative.features[ix], baseline)
        self.assertNotEqual(alternative.labels[ix], window.labels[0])

    def test_exact_gaps_remove_windows_without_interpolation(self):
        data = {"DO": dict(self.do), "PH": dict(self.ph)}
        deleted = 60 * 3600
        del data["PH"][deleted]
        window = build_horizon_windows(data, "DO", step_seconds=3600,
                                       horizon_hours=6, auxiliaries=("PH",))
        self.assertNotIn(deleted, window.origins)
        self.assertNotIn(deleted + 24 * 3600, window.origins)
        self.assertTrue(np.all(np.isfinite(window.features)))

    def test_five_minute_exact_horizon_and_recent_window(self):
        do = {i * 300: float(4 + i / 10000) for i in range(1700)}
        window = build_horizon_windows({"DO": do}, "DO", step_seconds=300,
                                       horizon_hours=12)
        origin = int(window.origins[0])
        self.assertEqual(origin, 24 * 3600)
        self.assertEqual(int(window.target_times[0]) - origin, 12 * 3600)
        self.assertEqual(window.features[0, 6],
                         np.mean([do[origin - i * 300] for i in range(13)]))

    def test_source_split_purges_full_feature_and_label_intervals(self):
        for hours in (1, 24):
            with self.subTest(hours=hours):
                windows = build_horizon_windows(self.data, "DO", step_seconds=3600,
                                                horizon_hours=hours)
                split = purged_horizon_split(windows)
                self.assertGreaterEqual(min(map(len, split.values())), 20)
                for earlier, later in (("train", "validation"), ("validation", "test")):
                    last_target = windows.target_times[split[earlier][-1]]
                    first_feature = windows.origins[split[later][0]] - LOOKBACK_SECONDS
                    self.assertLess(last_target, first_feature)

    def test_other_pond_is_scored_only_on_final_fifth(self):
        windows = build_horizon_windows(self.data, "DO", step_seconds=3600,
                                        horizon_hours=1)
        indices = target_heldout_indices(windows)
        self.assertEqual(indices[0], int(len(windows.labels) * 0.8))
        self.assertEqual(indices[-1], len(windows.labels) - 1)

    def test_reject_invalid_horizon_auxiliary_and_step(self):
        for hours in (0, 2, 25, True, 1.5):
            with self.subTest(hours=hours), self.assertRaises(ValueError):
                build_horizon_windows(self.data, "DO", step_seconds=3600,
                                      horizon_hours=hours)
        for aux in (("DO",), ("PH", "PH"), ("SALINITY",)):
            with self.subTest(aux=aux), self.assertRaises(ValueError):
                build_horizon_windows(self.data, "DO", step_seconds=3600,
                                      horizon_hours=1, auxiliaries=aux)
        with self.assertRaises(ValueError):
            build_horizon_windows(self.data, "DO", step_seconds=1800,
                                  horizon_hours=1)


if __name__ == "__main__":
    unittest.main()
