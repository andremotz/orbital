"""Tests for target-based manoeuvres.

What is checked is the closed-form calculation, not the optimiser -- the
target search itself takes minutes and writes files. Its result is instead
checked as a value in the scenario.
"""

import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.constants import GM_EARTH, GM_MOON
from data.scenario import ScenarioError, load_named_scenario, load_scenario
from models.maneuver import Maneuver
from physics.elements import elements_from_state, time_to_periapsis
from tests.test_scenario import MINIMAL_BODY, write_scenario


def circular_state(radius, mu=GM_EARTH):
    speed = math.sqrt(mu / radius)
    return np.array([radius, 0.0, 0.0]), np.array([0.0, speed, 0.0])


class TestVisVivaResolution(unittest.TestCase):
    """The required delta-v follows from the actual state, not from a measurement."""

    def test_matches_the_hohmann_transfer(self):
        """From a circular orbit the value is known analytically."""
        radius, target = 7.0e6, 4.2e7
        location, velocity = circular_state(radius)

        maneuver = Maneuver(
            time_start=0.0,
            time_duration=100.0,
            target_apoapsis=target,
            relative_to="Earth",
        )
        resolved = maneuver.resolve(location, velocity, GM_EARTH)

        semi_major_axis = (radius + target) / 2.0
        expected = math.sqrt(
            GM_EARTH * (2.0 / radius - 1.0 / semi_major_axis)
        ) - math.sqrt(GM_EARTH / radius)
        self.assertAlmostEqual(resolved / expected, 1.0, places=12)

    def test_reaches_the_requested_apoapsis(self):
        """After the resolved delta-v the orbit must have the target."""
        radius, target = 7.0e6, 4.2e7
        location, velocity = circular_state(radius)

        maneuver = Maneuver(
            time_start=0.0,
            time_duration=100.0,
            target_apoapsis=target,
            relative_to="Earth",
        )
        resolved = maneuver.resolve(location, velocity, GM_EARTH)

        direction = velocity / np.linalg.norm(velocity)
        elements = elements_from_state(
            location, velocity + direction * resolved, GM_EARTH
        )
        self.assertAlmostEqual(elements.apoapsis / target, 1.0, places=9)

    def test_a_lower_orbit_needs_more(self):
        """This is the point of it all: the control compensates for deviations.

        A replayed delta-v would do the same thing on both orbits and leave
        the too-low one too low.
        """
        target = 4.2e7
        deltas = []
        for radius in (6.6e6, 7.0e6):
            location, velocity = circular_state(radius)
            maneuver = Maneuver(
                time_start=0.0,
                time_duration=100.0,
                target_apoapsis=target,
                relative_to="Earth",
            )
            deltas.append(maneuver.resolve(location, velocity, GM_EARTH))

        self.assertGreater(deltas[0], deltas[1])

    def test_braking_resolves_to_a_negative_value(self):
        """A capture brakes; the sign reverses the thrust direction."""
        radius = 7.0e6
        location, velocity = circular_state(radius)

        maneuver = Maneuver(
            time_start=0.0,
            time_duration=100.0,
            target_apoapsis=radius * 0.9,
            relative_to="Earth",
        )
        resolved = maneuver.resolve(location, velocity, GM_EARTH)

        self.assertLess(resolved, 0.0)
        self.assertLess(maneuver.acceleration_magnitude(1000.0), 0.0)

    def test_target_below_the_current_radius_brakes(self):
        """Not an error but a braking manoeuvre -- the orbit is lowered."""
        radius = 7.0e6
        location, velocity = circular_state(radius)

        maneuver = Maneuver(
            time_start=0.0,
            time_duration=100.0,
            target_apoapsis=radius * 0.5,
            relative_to="Earth",
        )
        self.assertLess(maneuver.resolve(location, velocity, GM_EARTH), 0.0)

    def test_negative_target_is_rejected_when_built(self):
        """A negative radius is not an orbit but an input error."""
        with self.assertRaises(ValueError):
            Maneuver(
                time_start=0.0,
                time_duration=100.0,
                target_apoapsis=-1.0,
                relative_to="Earth",
            )

    def test_unresolved_target_produces_no_thrust(self):
        """Before ignition the delta-v is unknown -- then nothing burns."""
        maneuver = Maneuver(
            time_start=0.0,
            time_duration=100.0,
            target_apoapsis=4.2e7,
            relative_to="Earth",
        )

        self.assertEqual(maneuver.acceleration_magnitude(1000.0), 0.0)

    def test_reset_clears_the_resolved_value(self):
        """Otherwise a target search would run its second pass on stale values."""
        location, velocity = circular_state(7.0e6)
        maneuver = Maneuver(
            time_duration=100.0,
            target_apoapsis=4.2e7,
            relative_to="Earth",
            trigger=__import__("models.trigger", fromlist=["x"]).TimeTrigger(0.0),
        )
        maneuver.resolve(location, velocity, GM_EARTH)
        self.assertIsNotNone(maneuver.resolved_delta_v)

        maneuver.reset()
        self.assertIsNone(maneuver.resolved_delta_v)


class TestPeriapsisReferencedResolution(unittest.TestCase):
    """A manoeuvre about periapsis must be computed there, not at the ignition point."""

    def eccentric_state(self, periapsis=6.6e6, apoapsis=5.2e7, fraction=0.02):
        """State shortly before the periapsis of an ellipse."""
        semi_major_axis = (periapsis + apoapsis) / 2.0
        eccentricity = (apoapsis - periapsis) / (apoapsis + periapsis)
        # Slightly before periapsis: small negative true anomaly angle
        angle = -fraction * math.pi
        radius = (
            semi_major_axis
            * (1 - eccentricity**2)
            / (1 + eccentricity * math.cos(angle))
        )
        location = np.array([radius * math.cos(angle), radius * math.sin(angle), 0.0])
        speed = math.sqrt(GM_EARTH * (2.0 / radius - 1.0 / semi_major_axis))
        # Direction roughly tangential; the magnitude is what matters here
        tangent = np.cross([0.0, 0.0, 1.0], location)
        velocity = tangent / np.linalg.norm(tangent) * speed
        return location, velocity

    def test_periapsis_reference_needs_less_than_the_ignition_point(self):
        """Further out vis-viva demands more -- hence the excess."""
        location, velocity = self.eccentric_state()
        target = 1.5e8

        at_ignition = Maneuver(
            time_start=0.0,
            time_duration=100.0,
            target_apoapsis=target,
            relative_to="Earth",
        )
        at_periapsis = Maneuver(
            time_start=0.0,
            time_duration=100.0,
            target_apoapsis=target,
            relative_to="Earth",
        )

        loose = at_ignition.resolve(location, velocity, GM_EARTH)
        tight = at_periapsis.resolve(location, velocity, GM_EARTH, at_periapsis=True)

        self.assertLess(tight, loose)

    def test_works_on_an_open_orbit(self):
        """A capture is computed on a hyperbola -- the orbit is still open."""
        radius = 1.0e7
        escape = math.sqrt(2.0 * GM_MOON / radius)
        location = np.array([radius, 0.0, 0.0])
        velocity = np.array([0.0, escape * 1.1, 0.0])

        maneuver = Maneuver(
            time_start=0.0,
            time_duration=100.0,
            target_apoapsis=1.8e7,
            relative_to="Moon",
        )
        resolved = maneuver.resolve(location, velocity, GM_MOON, at_periapsis=True)

        self.assertLess(resolved, 0.0, "A capture must brake")


class TestHyperbolicPeriapsisPrediction(unittest.TestCase):
    """Without it a capture could not be triggered at all."""

    def approach(self, radius=1.0e8, factor=1.3):
        escape = math.sqrt(2.0 * GM_MOON / radius)
        location = np.array([radius, 0.0, 0.0])
        # Pointed inwards, with some transverse component
        velocity = np.array([-escape * factor * 0.9, escape * factor * 0.2, 0.0])
        return location, velocity

    def test_approaching_hyperbola_has_a_next_pass(self):
        location, velocity = self.approach()
        elements = elements_from_state(location, velocity, GM_MOON)
        self.assertGreater(elements.eccentricity, 1.0)

        remaining = time_to_periapsis(location, velocity, GM_MOON)

        self.assertIsNotNone(remaining, "Without the prediction there is no capture")
        self.assertGreater(remaining, 0.0)

    def test_departing_hyperbola_has_none(self):
        location, velocity = self.approach()
        self.assertIsNone(time_to_periapsis(location, -velocity, GM_MOON))

    def test_prediction_is_consistent_with_the_elements(self):
        """The prediction must match the periapsis distance of the same orbit."""
        location, velocity = self.approach()
        elements = elements_from_state(location, velocity, GM_MOON)
        remaining = time_to_periapsis(location, velocity, GM_MOON)

        # Rough cross-check via the mean radial speed
        travelled = float(np.linalg.norm(location)) - elements.periapsis
        radial_speed = abs(float(np.dot(location, velocity)) / np.linalg.norm(location))
        self.assertLess(remaining, travelled / radial_speed * 3.0)


class TestScenarioTargets(unittest.TestCase):
    """The targets in the scenario and their validation."""

    def test_chandrayaan_targets_are_ordered_outwards(self):
        scenario = load_named_scenario("chandrayaan2")
        earth_burns = [
            m
            for m in scenario.body("Chandrayaan-2").list_maneuvers
            if m.target_reference == "Earth"
        ]

        targets = [m.target_apoapsis for m in earth_burns]
        self.assertEqual(
            targets, sorted(targets), "An orbit-raising burn must not aim inwards"
        )

    def test_target_without_reference_is_rejected(self):
        path = write_scenario(
            {
                "name": "X",
                "bodies": [dict(MINIMAL_BODY)],
                "maneuvers": [
                    {
                        "body": "Star",
                        "time_start": 0,
                        "duration": 10,
                        "target_apoapsis": 1.0e8,
                    }
                ],
            }
        )
        try:
            with self.assertRaises(ScenarioError) as context:
                load_scenario(path)
            self.assertIn("target_reference", str(context.exception))
        finally:
            os.unlink(path)

    def test_two_strengths_are_rejected(self):
        path = write_scenario(
            {
                "name": "X",
                "bodies": [dict(MINIMAL_BODY)],
                "maneuvers": [
                    {
                        "body": "Star",
                        "time_start": 0,
                        "duration": 10,
                        "delta_v": 5,
                        "target_apoapsis": 1.0e8,
                        "relative_to": "Star",
                    }
                ],
            }
        )
        try:
            with self.assertRaises(ScenarioError):
                load_scenario(path)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
