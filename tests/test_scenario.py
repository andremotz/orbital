"""Tests for the scenario loader and the mission verification (layer 2)."""

import json
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.constants import GM_EARTH
from data.horizons import load_cache
from data.scenario import (
    ScenarioError,
    available_scenarios,
    load_named_scenario,
    load_scenario,
)
from physics.mission import get_mission_acceleration
from tests.test_physics import make_object
from verification import (
    find_collision,
    format_report,
    track_against_truth,
    verify_scenario,
)

MINIMAL_BODY = {
    "name": "Star",
    "mass": 1.989e30,
    "radius": 6.96e8,
    "location": [0, 0],
    "velocity": [0, 0],
}


def write_scenario(payload):
    """Writes a scenario to a temporary file and returns the path."""
    handle = tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, encoding="utf-8"
    )
    json.dump(payload, handle)
    handle.close()
    return handle.name


class TestScenarioLoading(unittest.TestCase):
    """The bundled scenario must load completely and consistently."""

    def test_chandrayaan_scenario_is_available(self):
        self.assertIn("chandrayaan2", available_scenarios())

    def test_bodies_and_milestones_are_loaded(self):
        scenario = load_named_scenario("chandrayaan2")

        self.assertEqual(
            [body.name for body in scenario.bodies],
            ["Sun", "Earth", "Moon", "Chandrayaan-2"],
        )
        self.assertEqual(len(scenario.milestones), 1)
        self.assertTrue(scenario.limitations, "model limitations are missing")

    def test_relative_positions_are_added_to_the_parent(self):
        """The probe is given relative to Earth and must land offset from it.

        Horizons carries the orbit solution geocentrically; the scenario
        therefore holds the geocentric vector, which the loader adds to the
        Earth's position.
        """
        scenario = load_named_scenario("chandrayaan2")
        earth = scenario.body("Earth")
        probe = scenario.body("Chandrayaan-2")

        separation = np.linalg.norm(
            probe.getLatestState().vec_location - earth.getLatestState().vec_location
        )
        # At the epoch, on the way to the apogee of the first parking orbit
        self.assertGreater(separation, 6.371e6, "probe would sit inside the Earth")
        self.assertLess(separation, 6.0e7)

    def test_moon_distance_is_physically_plausible(self):
        """Real ephemeris, not a circular approximation: the distance must be in range."""
        scenario = load_named_scenario("chandrayaan2")

        separation = np.linalg.norm(
            scenario.body("Moon").getLatestState().vec_location
            - scenario.body("Earth").getLatestState().vec_location
        )

        # Perigee 363,300 km to apogee 405,500 km, with some margin
        self.assertGreater(separation, 3.55e8)
        self.assertLess(separation, 4.10e8)

    def test_bodies_carry_published_gravitational_parameters(self):
        """GM comes from the file and is not formed from the mass."""
        scenario = load_named_scenario("chandrayaan2")

        self.assertAlmostEqual(scenario.body("Earth").mu / GM_EARTH, 1.0, places=12)
        self.assertIsNotNone(scenario.body("Earth").oblateness)
        self.assertIsNone(scenario.body("Moon").oblateness)

    def test_burn_profile_is_loaded(self):
        """The manoeuvres are target-driven, not replayed as delta-v.

        A measured delta-v does something different on a diverged orbit than
        where it was measured. The five near-Earth raisings, the trans-lunar
        injection and the lunar orbit insertion therefore each fly to a
        target.
        """
        scenario = load_named_scenario("chandrayaan2")

        probe = scenario.body("Chandrayaan-2")
        self.assertEqual(len(probe.list_maneuvers), 6)
        self.assertEqual(scenario.body("Earth").list_maneuvers, [])

        for maneuver in probe.list_maneuvers:
            with self.subTest(maneuver=maneuver):
                self.assertIsNotNone(maneuver.target_apoapsis)
                self.assertIsNone(maneuver.delta_v)
                self.assertIsNone(maneuver.force)
                self.assertIsNotNone(maneuver.target_reference)

    def test_lunar_insertion_is_referenced_to_the_moon(self):
        """The capture must be computed and triggered relative to the Moon."""
        scenario = load_named_scenario("chandrayaan2")
        insertion = scenario.body("Chandrayaan-2").list_maneuvers[-1]

        self.assertEqual(insertion.target_reference, "Moon")
        self.assertEqual(insertion.relative_to, "Moon")
        self.assertEqual(insertion.trigger.reference, "Moon")

    def test_maneuvers_are_in_chronological_order(self):
        scenario = load_named_scenario("chandrayaan2")
        # Triggered manoeuvres have no fixed time; what counts is the
        # earliest possible ignition time.
        starts = [
            m.earliest_time for m in scenario.body("Chandrayaan-2").list_maneuvers
        ]

        self.assertEqual(starts, sorted(starts))


class TestScenarioValidation(unittest.TestCase):
    """Faulty scenarios must fail clearly, not load silently."""

    def load_and_expect_error(self, payload, expected_fragment):
        path = write_scenario(payload)
        try:
            with self.assertRaises(ScenarioError) as context:
                load_scenario(path)
            self.assertIn(expected_fragment, str(context.exception))
        finally:
            os.unlink(path)

    def test_missing_required_field(self):
        body = dict(MINIMAL_BODY)
        del body["mass"]
        self.load_and_expect_error({"name": "X", "bodies": [body]}, "mass")

    def test_malformed_vector(self):
        body = dict(MINIMAL_BODY, location=[0, 0, 0, 0])
        self.load_and_expect_error({"name": "X", "bodies": [body]}, "[x, y, z]")

    def test_two_component_vector_is_padded_to_three(self):
        """Two-component values remain legal and mean z = 0."""
        path = write_scenario(
            {
                "name": "X",
                "bodies": [
                    dict(MINIMAL_BODY, location=[1.0, 2.0], velocity=[3.0, 4.0])
                ],
            }
        )
        try:
            scenario = load_scenario(path)
        finally:
            os.unlink(path)

        state = scenario.body("Star").getLatestState()
        np.testing.assert_allclose(state.vec_location, [1.0, 2.0, 0.0])
        np.testing.assert_allclose(state.vec_velocity, [3.0, 4.0, 0.0])

    def test_unknown_relative_to(self):
        body = dict(MINIMAL_BODY, relative_to="Nowhere")
        self.load_and_expect_error({"name": "X", "bodies": [body]}, "unknown body")

    def test_cyclic_relative_to(self):
        payload = {
            "name": "X",
            "bodies": [
                dict(MINIMAL_BODY, name="A", relative_to="B"),
                dict(MINIMAL_BODY, name="B", relative_to="A"),
            ],
        }
        self.load_and_expect_error(payload, "Cyclic reference")

    def test_duplicate_body_names(self):
        payload = {"name": "X", "bodies": [dict(MINIMAL_BODY), dict(MINIMAL_BODY)]}
        self.load_and_expect_error(payload, "defined twice")

    def test_maneuver_on_unknown_body(self):
        payload = {
            "name": "X",
            "bodies": [dict(MINIMAL_BODY)],
            "maneuvers": [
                {"body": "Ghost", "time_start": 0, "duration": 10, "force": 1}
            ],
        }
        self.load_and_expect_error(payload, "unknown bodies")

    def test_maneuver_with_unknown_reference_frame(self):
        payload = {
            "name": "X",
            "bodies": [dict(MINIMAL_BODY)],
            "maneuvers": [
                {
                    "body": "Star",
                    "time_start": 0,
                    "duration": 10,
                    "force": 1,
                    "relative_to": "Ghost",
                }
            ],
        }
        self.load_and_expect_error(payload, "relative_to")

    def test_invalid_milestone_status(self):
        payload = {
            "name": "X",
            "bodies": [dict(MINIMAL_BODY)],
            "milestones": [
                {
                    "name": "M",
                    "time": 1,
                    "body": "Star",
                    "relative_to": "Star",
                    "expected_distance": 0,
                    "tolerance": 1,
                    "status": "vielleicht",
                }
            ],
        }
        self.load_and_expect_error(payload, "status")

    def test_empty_scenario_is_rejected(self):
        self.load_and_expect_error({"name": "X", "bodies": []}, "no bodies")


class TestBurnReferenceFrame(unittest.TestCase):
    """A manoeuvre's reference frame decides the thrust direction."""

    def make_orbit(self):
        """Probe in Earth orbit, with the Earth itself moving fast around the Sun."""
        earth = make_object("Earth", 5.9722e24, [0.0, 1.5e11], [29780.0, 0.0])
        # The probe moves, relative to the Earth, against the Earth's orbital
        # direction
        probe = make_object(
            "Probe",
            1000.0,
            [0.0, 1.5e11 + 7.0e6],
            [29780.0 - 7500.0, 0.0],
            is_heavy=False,
        )
        return [earth, probe]

    def test_prograde_without_frame_follows_absolute_velocity(self):
        bodies = self.make_orbit()
        from models.maneuver import Maneuver

        bodies[1].list_maneuvers.append(Maneuver(0, 100, 1000.0))
        acceleration = get_mission_acceleration(bodies[1], 50.0, bodies)

        # In absolute terms the probe moves along +x (the Earth's orbit
        # dominates)
        self.assertGreater(acceleration[0], 0.0)

    def test_prograde_with_frame_follows_orbital_velocity(self):
        """With the Earth as frame, the thrust must point the other way."""
        bodies = self.make_orbit()
        from models.maneuver import Maneuver

        bodies[1].list_maneuvers.append(Maneuver(0, 100, 1000.0, relative_to="Earth"))
        acceleration = get_mission_acceleration(bodies[1], 50.0, bodies)

        # Relative to the Earth the probe moves along -x
        self.assertLess(acceleration[0], 0.0)

    def test_unknown_reference_frame_is_reported(self):
        bodies = self.make_orbit()
        from models.maneuver import Maneuver

        bodies[1].list_maneuvers.append(Maneuver(0, 100, 1000.0, relative_to="Mars"))

        with self.assertRaises(ValueError):
            get_mission_acceleration(bodies[1], 50.0, bodies)


class TestCollisionDetection(unittest.TestCase):
    """Interpenetrating bodies must be detected."""

    def test_detects_overlapping_bodies(self):
        bodies = [
            make_object("Big", 1e24, [0.0, 0.0], [0.0, 0.0]),
            make_object("Small", 1e3, [0.0, 0.0], [0.0, 0.0]),
        ]
        bodies[0].radius = 6.371e6
        bodies[1].radius = 10.0

        collision = find_collision(bodies, time=42.0)

        self.assertIsNotNone(collision)
        self.assertEqual({collision.name_a, collision.name_b}, {"Big", "Small"})
        self.assertEqual(collision.time, 42.0)

    def test_ignores_well_separated_bodies(self):
        bodies = [
            make_object("Big", 1e24, [0.0, 0.0], [0.0, 0.0]),
            make_object("Small", 1e3, [1.0e9, 0.0], [0.0, 0.0]),
        ]
        bodies[0].radius = 6.371e6
        bodies[1].radius = 10.0

        self.assertIsNone(find_collision(bodies, time=0.0))


class TestMissionVerification(unittest.TestCase):
    """The evaluation of milestones (layer 2)."""

    def test_lunar_capture_is_a_verified_milestone(self):
        """The capture is no longer a mere target; it is being met.

        Since the manoeuvres fly to their target orbits instead of replaying
        a measured delta-v, the probe reaches the Moon and is bound. This is
        the project's first milestone with status 'verified' -- it may fail
        the run when it is missed.
        """
        scenario = load_named_scenario("chandrayaan2")
        results, collision = verify_scenario(scenario)

        self.assertIsNone(collision, "run unexpectedly ends in a collision")
        self.assertEqual(len(results), 1)

        capture = results[0]
        self.assertEqual(capture.milestone.status, "verified")
        self.assertTrue(
            capture.within_tolerance,
            f"capture missed: {capture.actual_distance / 1e3:.0f} km",
        )
        self.assertFalse(capture.is_failure)

    def test_ballistic_phase_tracks_the_real_trajectory(self):
        """Before the first manoeuvre the trajectory must follow the real one closely.

        This is the actual statement about model quality: the initial values
        come from Horizons, no thrust acts yet, so the deviation measures the
        physics alone. After the first burn the trajectories diverge, because
        the manoeuvres are fired at fixed absolute times without targeting --
        this test deliberately does not check that.
        """
        scenario = load_named_scenario("chandrayaan2")
        truth = load_cache("chandrayaan2_truth")["records"]
        first_burn = min(
            m.earliest_time for m in scenario.body("Chandrayaan-2").list_maneuvers
        )

        epoch = truth[0]["jd"]
        ballistic = [
            record for record in truth if (record["jd"] - epoch) * 86400.0 < first_burn
        ]
        self.assertGreater(len(ballistic), 2, "too few points before the first burn")

        samples = track_against_truth(
            scenario, ballistic, "Chandrayaan-2", "Earth", GM_EARTH
        )

        self.assertAlmostEqual(
            samples[0].position_error,
            0.0,
            delta=1.0,
            msg="initial state already deviates",
        )
        self.assertLess(
            max(s.position_error for s in samples),
            1.0e6,
            "ballistic phase drifts by more than 1000 km",
        )

    def test_report_mentions_limitations(self):
        scenario = load_named_scenario("chandrayaan2")
        results, collision = verify_scenario(scenario)

        report = format_report(scenario, results, collision)

        self.assertIn("Known limitations", report)
        self.assertIn("Lunar capture", report)
        # The shift in what the verification means, caused by the targeting,
        # must appear in the report and not only in a comment
        self.assertIn("targeting", report)

    def test_moon_orbit_is_inclined(self):
        """The Moon's orbit sticks out of the ecliptic.

        Exactly this inclination was the reason to lift the model from 2D to
        3D. The value varies around the mean 5.145 degrees because the
        ephemeris represents the actual orbit, not a circular approximation.
        """
        scenario = load_named_scenario("chandrayaan2")

        offset = (
            scenario.body("Moon").getLatestState().vec_location
            - scenario.body("Earth").getLatestState().vec_location
        )
        inclination = abs(np.degrees(np.arcsin(offset[2] / np.linalg.norm(offset))))

        self.assertGreater(inclination, 4.0)
        self.assertLess(inclination, 6.0)


class TestArtemisScenario(unittest.TestCase):
    """The Artemis II scenario built from real Horizons data."""

    def test_scenario_is_available(self):
        self.assertIn("artemis2", available_scenarios())

    def test_tli_matches_the_published_delta_v(self):
        """NASA states 388 m/s; the detection may barely deviate from that."""
        scenario = load_named_scenario("artemis2")
        burns = [
            m for m in scenario.body("Artemis II").list_maneuvers if m.delta_v > 100.0
        ]

        self.assertEqual(len(burns), 1, "exactly one large burn expected: the TLI")
        self.assertAlmostEqual(burns[0].delta_v, 388.0, delta=2.0)

    def test_tli_fires_at_perigee_with_the_published_duration(self):
        """Only both together produce the right orbit height."""
        scenario = load_named_scenario("artemis2")
        tli = [
            m for m in scenario.body("Artemis II").list_maneuvers if m.delta_v > 100.0
        ][0]

        self.assertIsNotNone(tli.trigger)
        self.assertEqual(tli.trigger.reference, "Earth")
        self.assertAlmostEqual(tli.time_duration, 355.0, places=6)

    def test_reaches_the_published_maximum_distance(self):
        """The farthest point from Earth humans have ever been."""
        scenario = load_named_scenario("artemis2")
        results, collision = verify_scenario(scenario)
        self.assertIsNone(collision, "run unexpectedly ends in a collision")

        distance = [
            r for r in results if r.milestone.name == "Maximum distance from Earth"
        ]
        self.assertEqual(len(distance), 1)

        # NASA: 413,146.2 km. Without targeting, a few per cent are expected.
        relative = distance[0].error / distance[0].milestone.expected_distance
        self.assertLess(
            relative, 0.03, f"maximum distance from Earth is {relative:.1%} off"
        )

    def test_verification_cli_succeeds(self):
        """`python verification.py artemis2` must run through to exit code 0.

        It used to crash in the tracking section -- on the hard-wired
        spacecraft name, and on triggered manoeuvres, whose time_start is
        None -- so the documented command always ended in exit code 1.
        """
        import contextlib
        import io

        import verification

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            exit_code = verification.main(["verification.py", "artemis2"])

        self.assertEqual(exit_code, 0)
        # The tracking header, which only the tracking section prints
        self.assertIn(
            "Comparison with the actually flown trajectory", output.getvalue()
        )


if __name__ == "__main__":
    unittest.main()
