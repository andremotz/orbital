"""Tests that a mission is data, not code.

Three tools used to carry mission specifics: the verification tracked "the
first body with manoeuvres" against a cache whose name it derived from the
scenario key, the burn detection hard-coded launch date, probe mass and body
list, and the target search defaulted to manoeuvre index 4 with lunar bounds.
All of that now comes out of the scenario, so these tests work on data alone.
"""

import os
import unittest

from reflown.detect_maneuvers import MissionSystem
from reflown.horizons import HorizonsError
from reflown.scenario import (
    ScenarioError,
    available_scenarios,
    load_named_scenario,
    load_scenario,
)
from tests.test_scenario import write_scenario


def chandrayaan2_raw():
    """The shipped scenario as raw JSON, to be bent out of shape in tests."""
    import json

    path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "..",
        "src",
        "reflown",
        "scenarios",
        "chandrayaan2.json",
    )
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


class TestSpacecraftComesFromTheScenario(unittest.TestCase):
    def test_every_mission_names_its_spacecraft(self):
        for key in available_scenarios():
            with self.subTest(scenario=key):
                scenario = load_named_scenario(key)
                self.assertEqual(
                    scenario.spacecraft().name, scenario.reference.spacecraft
                )

    def test_a_second_burning_body_does_not_confuse_it(self):
        """'The first body with manoeuvres' was a guess; this breaks it."""
        raw = chandrayaan2_raw()
        raw["maneuvers"].insert(
            0,
            {
                "body": "Moon",
                "time_start": 0,
                "duration": 10,
                "delta_v": 0.001,
                "relative_to": "Earth",
            },
        )
        path = write_scenario(raw)
        try:
            scenario = load_scenario(path)
            self.assertEqual(scenario.spacecraft().name, "Chandrayaan-2")
        finally:
            os.unlink(path)

    def test_without_a_reference_the_old_guess_still_works(self):
        """Synthetic scenarios have no reference data and must keep loading."""
        raw = chandrayaan2_raw()
        del raw["reference"]
        path = write_scenario(raw)
        try:
            scenario = load_scenario(path)
            self.assertIsNone(scenario.reference)
            self.assertEqual(scenario.spacecraft().name, "Chandrayaan-2")
        finally:
            os.unlink(path)


class TestTrackingConfiguration(unittest.TestCase):
    """The reference cache is named, not guessed from the scenario key."""

    def test_cache_name_is_independent_of_the_scenario_key(self):
        raw = chandrayaan2_raw()
        raw["name"] = "Renamed"
        path = write_scenario(raw)
        try:
            reference = load_scenario(path).reference
            self.assertEqual(reference.cache("trajectory").name, "chandrayaan2_truth")
        finally:
            os.unlink(path)

    def test_tracking_defaults_to_the_earth_and_every_sixth_sample(self):
        reference = load_named_scenario("chandrayaan2").reference

        self.assertEqual(reference.tracking_center, "Earth")
        self.assertEqual(reference.tracking_stride, 6)

    def test_tracking_centre_must_be_a_body_of_the_scenario(self):
        self._expect_error({"tracking": {"center": "Mars"}})

    def test_stride_below_one_is_rejected(self):
        self._expect_error({"tracking": {"stride": 0}})

    def _expect_error(self, override):
        raw = chandrayaan2_raw()
        raw["reference"].update(override)
        path = write_scenario(raw)
        try:
            with self.assertRaises(ScenarioError):
                load_scenario(path)
        finally:
            os.unlink(path)


class TestSearchBounds(unittest.TestCase):
    """Which burn is searched, and between which bounds, is mission data."""

    def test_chandrayaan_marks_exactly_one_burn(self):
        scenario = load_named_scenario("chandrayaan2")
        searched = scenario.searched_maneuvers()

        self.assertEqual(len(searched), 1)
        index, maneuver = searched[0]
        self.assertEqual(index, 4, "the trans-lunar injection")
        self.assertEqual(maneuver.search["approach_to"], "Moon")
        self.assertEqual(maneuver.search["lower"], 3.8e8)
        self.assertEqual(maneuver.search["upper"], 6.0e8)
        self.assertEqual(maneuver.search["until"], 2.9e6)

    def test_bounds_the_wrong_way_round_are_rejected(self):
        self._expect_error({"lower": 6.0e8, "upper": 3.8e8})

    def test_unknown_approach_body_is_rejected(self):
        self._expect_error({"approach_to": "Europa"})

    def test_missing_bound_is_rejected(self):
        raw = chandrayaan2_raw()
        del raw["maneuvers"][4]["search"]["upper"]
        self._load_expecting_error(raw)

    def _expect_error(self, override):
        raw = chandrayaan2_raw()
        raw["maneuvers"][4]["search"].update(override)
        self._load_expecting_error(raw)

    def _load_expecting_error(self, raw):
        path = write_scenario(raw)
        try:
            with self.assertRaises(ScenarioError):
                load_scenario(path)
        finally:
            os.unlink(path)


class TestDetectionSystem(unittest.TestCase):
    """The burn detection propagates the scenario's own bodies."""

    def test_system_is_built_from_the_scenario(self):
        scenario = load_named_scenario("chandrayaan2")
        system = MissionSystem.from_scenario(scenario)

        self.assertEqual(system.probe, "Chandrayaan-2")
        self.assertEqual(system.probe_id, "-152")
        self.assertEqual(system.probe_mass, scenario.body("Chandrayaan-2").mass)
        self.assertEqual(
            [entry[0] for entry in system.bodies], ["Sun", "Earth", "Moon"]
        )
        self.assertEqual(system.center_body, "Earth")

    def test_gravitational_parameters_are_the_scenario_ones(self):
        """Detecting against a different model than the run would attribute
        model error to the engine."""
        scenario = load_named_scenario("chandrayaan2")
        system = MissionSystem.from_scenario(scenario)

        for name, _, mu, _, radius, _ in system.bodies:
            with self.subTest(body=name):
                self.assertEqual(mu, scenario.body(name).mu)
                self.assertEqual(radius, scenario.body(name).radius)

    def test_earth_keeps_its_oblateness(self):
        system = MissionSystem.from_scenario(load_named_scenario("chandrayaan2"))
        oblate = {entry[0]: entry[5] for entry in system.bodies}

        self.assertIsNotNone(oblate["Earth"])
        self.assertIsNone(oblate["Moon"])

    def test_a_body_without_a_horizons_id_is_reported(self):
        raw = chandrayaan2_raw()
        raw["bodies"][0]["name"] = "Nemesis"
        for entry in raw["maneuvers"]:
            entry.setdefault("relative_to", "Earth")
        path = write_scenario(raw)
        try:
            with self.assertRaises(HorizonsError):
                MissionSystem.from_scenario(load_scenario(path))
        finally:
            os.unlink(path)

    def test_the_fetch_command_uses_the_same_ids(self):
        """Both paths must resolve a body the same way, or they disagree."""
        from reflown.fetch import _horizons_id

        raw = chandrayaan2_raw()
        raw["bodies"][0]["name"] = "Nemesis"
        raw["reference"]["body_ids"] = {"Nemesis": "10"}
        path = write_scenario(raw)
        try:
            scenario = load_scenario(path)
            self.assertEqual(_horizons_id(scenario, "Nemesis"), "10")
            self.assertEqual(_horizons_id(scenario, "Chandrayaan-2"), "-152")
        finally:
            os.unlink(path)

    def test_an_id_can_be_given_in_the_scenario(self):
        raw = chandrayaan2_raw()
        raw["bodies"][0]["name"] = "Nemesis"
        raw["reference"]["body_ids"] = {"Nemesis": "10"}
        path = write_scenario(raw)
        try:
            system = MissionSystem.from_scenario(load_scenario(path))
            self.assertEqual(
                [entry[1] for entry in system.bodies], ["10", "399", "301"]
            )
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
