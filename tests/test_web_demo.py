"""The committed web-demo data must stay in sync with the scenarios.

The demo (docs/demo/) replays exported runs (ADR-0017). Rather than
re-running the missions here, this checks the committed JSON against the
scenario definitions: same burn count, the documented duration, and
consistent array lengths. A physics change that alters the runs must
regenerate the data with `python tools/make_web_demo.py`.
"""

import json
import os
import unittest

from orbital.scenario import load_named_scenario
from tools.make_web_demo import MISSIONS, SAMPLE_SECONDS

DATA_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "demo", "data"
)


class TestWebDemoData(unittest.TestCase):
    def payload(self, key):
        with open(os.path.join(DATA_DIR, f"{key}.json"), encoding="utf-8") as handle:
            return json.load(handle)

    def test_every_mission_is_exported(self):
        for key in MISSIONS:
            with self.subTest(mission=key):
                self.assertTrue(
                    os.path.exists(os.path.join(DATA_DIR, f"{key}.json")),
                    f"missing export for {key}; run python tools/make_web_demo.py",
                )

    def test_burn_count_matches_the_scenario(self):
        for key in MISSIONS:
            with self.subTest(mission=key):
                data = self.payload(key)
                scenario = load_named_scenario(key)
                spacecraft = next(
                    body for body in scenario.bodies if body.list_maneuvers
                )
                self.assertEqual(len(data["burns"]), len(spacecraft.list_maneuvers))

    def test_duration_and_sampling_are_consistent(self):
        for key, config in MISSIONS.items():
            with self.subTest(mission=key):
                data = self.payload(key)
                times = data["times_days"]
                self.assertAlmostEqual(times[-1], config["duration_days"], places=2)
                expected = int(config["duration_days"] * 86400 / SAMPLE_SECONDS) + 1
                self.assertEqual(len(times), expected)
                self.assertEqual(len(data["moon_track"]), len(times))
                self.assertEqual(len(data["spacecraft"]["track"]), len(times))
                self.assertEqual(
                    len(data["truth"]["track"]), len(data["truth"]["times_days"])
                )

    def test_the_replay_label_is_present(self):
        for key in MISSIONS:
            with self.subTest(mission=key):
                self.assertIn("replay", self.payload(key)["label"].lower())

    def test_data_stays_small(self):
        total = sum(
            os.path.getsize(os.path.join(DATA_DIR, f"{key}.json")) for key in MISSIONS
        )
        self.assertLess(total, 2_000_000, "WI-024 promises < 2 MB of demo data")


if __name__ == "__main__":
    unittest.main()
