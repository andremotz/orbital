"""The README quickstart must work exactly as written, repeatedly.

A scenario object carries run state (manoeuvres latch their ignition), so
the supported pattern is one fresh `load_scenario` per run. This test pins
that two fresh runs agree -- the shared-manoeuvre latch bug (WI-007) bites
exactly here if someone reuses a scenario object instead.
"""

import os
import unittest

import orbital


class TestQuickstart(unittest.TestCase):
    def run_quickstart(self):
        scenario = orbital.load_scenario("artemis2")
        results, collision = orbital.verify(scenario)
        return [
            (r.milestone.name, r.within_tolerance, r.actual_distance) for r in results
        ], collision

    def test_quickstart_runs_and_is_repeatable(self):
        first, collision_a = self.run_quickstart()
        second, collision_b = self.run_quickstart()

        self.assertIsNone(collision_a)
        self.assertIsNone(collision_b)
        self.assertTrue(first)
        self.assertEqual(first, second, "two fresh runs must agree exactly")

    def test_load_scenario_accepts_a_path(self):
        from orbital.scenario import SCENARIO_DIR

        path = os.path.join(SCENARIO_DIR, "artemis2.json")
        scenario = orbital.load_scenario(path)
        self.assertEqual(scenario.name, "Artemis II")

    def test_available_scenarios(self):
        self.assertIn("chandrayaan2", orbital.available_scenarios())


if __name__ == "__main__":
    unittest.main()
