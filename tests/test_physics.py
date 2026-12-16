"""Validation tests for the physics core.

These tests check conserved quantities that must hold for any correct N-body
method: the dimension of the acceleration, momentum, angular momentum, energy
and the closing of a circular orbit. They are deliberately phrased
independently of the calling mechanics -- all coupling to the integrator sits
in `advance()`. If the integrator API changes, only this adapter is adjusted.

Run with:  python -m unittest discover tests
"""

import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.constants import CONST_GRAVITY, DIMENSIONS, GM_EARTH, GM_SUN
from models.maneuver import Maneuver
from models.massive_object import MassiveObject
from models.oblateness import Oblateness
from models.state import State
from physics.gravity import (
    accelerations,
    get_acceleration,
    oblateness_accelerations,
)
from physics.integrator import step
from physics.mission import get_mission_acceleration

MASS_SUN = 1.989e30
AU = 1.5e11


def as_vector(values):
    """Pads two-component vectors to three components, like the scenario loader."""
    components = [float(value) for value in values]
    components += [0.0] * (DIMENSIONS - len(components))
    return np.array(components)


def make_object(name, mass, location, velocity, is_heavy=True):
    """Creates a body with a single initial state."""
    state = State(as_vector(velocity), as_vector(location))
    return MassiveObject(state, mass, 1.0, (255, 255, 255), name, is_heavy, [])


def advance(objects, time_step, steps):
    """Adapter onto the integrator -- the only API-dependent spot in this module."""
    time = 0.0
    for _ in range(steps):
        step(objects, time_step, time)
        time += time_step


def total_momentum(objects):
    """Total momentum Sigma m*v -- a conserved quantity absent external forces."""
    return sum(
        (obj.mass * obj.getLatestState().vec_velocity for obj in objects),
        np.zeros(DIMENSIONS),
    )


def total_angular_momentum(objects):
    """Angular momentum Sigma m*(r x v) about the origin.

    In 3D this is a vector: its magnitude measures the orbital angular
    momentum, its direction is perpendicular to the orbital plane. Both must
    be conserved, since a drifting direction would mean the orbital plane is
    rotating.
    """
    total = np.zeros(DIMENSIONS)
    for obj in objects:
        state = obj.getLatestState()
        total += obj.mass * np.cross(state.vec_location, state.vec_velocity)
    return total


def total_energy(objects):
    """Total energy: kinetic plus potential over all pairs."""
    kinetic = sum(
        0.5
        * obj.mass
        * float(
            np.dot(obj.getLatestState().vec_velocity, obj.getLatestState().vec_velocity)
        )
        for obj in objects
    )
    potential = 0.0
    for i, obj_a in enumerate(objects):
        for obj_b in objects[i + 1 :]:
            distance = np.linalg.norm(
                obj_a.getLatestState().vec_location
                - obj_b.getLatestState().vec_location
            )
            potential -= CONST_GRAVITY * obj_a.mass * obj_b.mass / distance
    return kinetic + potential


def circular_orbit_pair(radius=AU, satellite_mass=1000.0):
    """Sun plus a light satellite on an exact circular orbit at `radius`."""
    speed = math.sqrt(CONST_GRAVITY * MASS_SUN / radius)
    sun = make_object("Sun", MASS_SUN, [0.0, 0.0], [0.0, 0.0])
    satellite = make_object("Satellite", satellite_mass, [radius, 0.0], [0.0, speed])
    return [sun, satellite], speed


class TestAcceleration(unittest.TestCase):
    """get_acceleration must return an acceleration in m/s^2."""

    def test_acceleration_has_si_magnitude(self):
        objects, _ = circular_orbit_pair()
        satellite = objects[1]

        acceleration = get_acceleration(satellite, satellite.getLatestState(), objects)

        expected = CONST_GRAVITY * MASS_SUN / AU**2  # ~5.9e-3 m/s^2
        self.assertAlmostEqual(
            float(np.linalg.norm(acceleration)) / expected,
            1.0,
            places=3,
            msg="Acceleration deviates from the analytic value by more than 0.1%%",
        )

    def test_vectorised_matches_single_body(self):
        """`accelerations` and `get_acceleration` must agree."""
        objects, _ = circular_orbit_pair()
        positions = np.array([obj.getLatestState().vec_location for obj in objects])
        mus = np.array([obj.mu for obj in objects])

        batch = accelerations(positions, mus)

        for index, obj in enumerate(objects):
            single = get_acceleration(obj, obj.getLatestState(), objects)
            np.testing.assert_allclose(batch[index], single, rtol=1e-12)


class TestGravitationalParameter(unittest.TestCase):
    """GM is the authoritative quantity, not mass times the gravitational constant."""

    def test_mu_defaults_to_mass_times_g(self):
        body = make_object("X", 1.0e24, [0.0, 0.0], [0.0, 0.0])
        self.assertAlmostEqual(body.mu, CONST_GRAVITY * 1.0e24, places=6)

    def test_explicit_mu_overrides_mass(self):
        """A given GM must determine the attraction, not the mass."""
        state = State(np.zeros(DIMENSIONS), np.zeros(DIMENSIONS))
        body = MassiveObject(state, 1.0, 1.0, (0, 0, 0), "X", True, [], mu=GM_EARTH)

        self.assertEqual(body.mu, GM_EARTH)

        probe = make_object("P", 1.0, [7.0e6, 0.0], [0.0, 0.0], is_heavy=False)
        acceleration = get_acceleration(probe, probe.getLatestState(), [body, probe])

        self.assertAlmostEqual(
            float(np.linalg.norm(acceleration)) / (GM_EARTH / 7.0e6**2), 1.0, places=9
        )

    def test_published_gm_differs_from_mass_times_g(self):
        """The discrepancy is the reason for the switch -- it is real."""
        mass_based = CONST_GRAVITY * 1.989e30
        relative = abs(mass_based - GM_SUN) / GM_SUN

        self.assertGreater(
            relative, 1e-4, "If the two agree, the rationale falls apart"
        )


class TestOblateness(unittest.TestCase):
    """Earth's oblateness, the strongest perturbation in near-Earth orbit."""

    def earth_and_probe(self, offset):
        state = State(np.zeros(DIMENSIONS), np.zeros(DIMENSIONS))
        earth = MassiveObject(
            state,
            5.9722e24,
            6.371e6,
            (0, 0, 0),
            "Earth",
            True,
            [],
            mu=GM_EARTH,
            oblateness=Oblateness.earth(),
        )
        probe = make_object("Probe", 1000.0, offset, [0.0, 0.0, 0.0], is_heavy=False)
        return [earth, probe]

    def test_magnitude_matches_closed_form(self):
        """In Earth's equatorial plane the magnitude must follow 1.5*J2*mu*Re^2/r^4."""
        radius = 7.0e6
        # Perpendicular to the polar axis, so the component along the pole vanishes
        pole = Oblateness.earth().pole
        equatorial = np.cross(pole, [0.0, 0.0, 1.0])
        equatorial = equatorial / np.linalg.norm(equatorial)

        bodies = self.earth_and_probe(equatorial * radius)
        positions = np.array([b.getLatestState().vec_location for b in bodies])

        extra = oblateness_accelerations(positions, bodies)

        expected = (
            1.5
            * Oblateness.earth().j2
            * GM_EARTH
            * Oblateness.earth().equatorial_radius ** 2
            / radius**4
        )
        self.assertAlmostEqual(
            float(np.linalg.norm(extra[1])) / expected, 1.0, places=6
        )

    def test_falls_off_as_inverse_fourth_power(self):
        pole = Oblateness.earth().pole
        equatorial = np.cross(pole, [0.0, 0.0, 1.0])
        equatorial = equatorial / np.linalg.norm(equatorial)

        magnitudes = []
        for radius in (7.0e6, 1.4e7):
            bodies = self.earth_and_probe(equatorial * radius)
            positions = np.array([b.getLatestState().vec_location for b in bodies])
            magnitudes.append(
                float(np.linalg.norm(oblateness_accelerations(positions, bodies)[1]))
            )

        # Radius doubled -> contribution drops to one sixteenth
        self.assertAlmostEqual(magnitudes[0] / magnitudes[1], 16.0, places=4)

    def test_acts_around_the_rotation_axis_not_the_ecliptic(self):
        """On the polar axis the contribution must point along the pole.

        If the bulge wrongly sat around the ecliptic's z-axis, the contribution
        would point in a direction tilted by 23.44 degrees.
        """
        pole = Oblateness.earth().pole
        bodies = self.earth_and_probe(pole * 7.0e6)
        positions = np.array([b.getLatestState().vec_location for b in bodies])

        extra = oblateness_accelerations(positions, bodies)[1]
        direction = extra / np.linalg.norm(extra)

        # Antiparallel to the pole: above the poles the bulge pulls inwards
        self.assertAlmostEqual(abs(float(np.dot(direction, pole))), 1.0, places=9)

    def test_spherical_bodies_contribute_nothing(self):
        objects, _ = circular_orbit_pair()
        positions = np.array([o.getLatestState().vec_location for o in objects])

        np.testing.assert_array_equal(
            oblateness_accelerations(positions, objects), np.zeros_like(positions)
        )


class TestConservation(unittest.TestCase):
    """Conserved quantities over a longer integration."""

    TIME_STEP = 3600.0
    STEPS = 2000

    def test_momentum_is_conserved(self):
        objects, _ = circular_orbit_pair()
        before = total_momentum(objects)
        scale = objects[1].mass * math.sqrt(CONST_GRAVITY * MASS_SUN / AU)

        advance(objects, self.TIME_STEP, self.STEPS)

        drift = float(np.linalg.norm(total_momentum(objects) - before)) / scale
        self.assertLess(drift, 1e-6, "Total momentum drifts")

    def test_angular_momentum_is_conserved(self):
        objects, _ = circular_orbit_pair()
        before = total_angular_momentum(objects)

        advance(objects, self.TIME_STEP, self.STEPS)

        drift = float(np.linalg.norm(total_angular_momentum(objects) - before))
        drift /= float(np.linalg.norm(before))
        self.assertLess(drift, 1e-8, "Angular momentum drifts")

    def test_energy_is_conserved(self):
        objects, _ = circular_orbit_pair()
        before = total_energy(objects)

        advance(objects, self.TIME_STEP, self.STEPS)

        drift = abs(total_energy(objects) - before) / abs(before)
        self.assertLess(drift, 1e-6, "Total energy drifts")


class TestOrbitGeometry(unittest.TestCase):
    """Geometric properties of a known orbit."""

    def test_circular_orbit_keeps_radius(self):
        """On a circular orbit the orbital radius must stay constant."""
        objects, _ = circular_orbit_pair()
        satellite = objects[1]

        advance(objects, 3600.0, 500)

        radius = float(np.linalg.norm(satellite.getLatestState().vec_location))
        self.assertAlmostEqual(
            radius / AU,
            1.0,
            places=3,
            msg="Orbital radius deviates by more than 0.1%%",
        )

    def test_circular_orbit_closes_after_one_period(self):
        """After one full revolution the satellite must arrive back at the start."""
        objects, speed = circular_orbit_pair()
        satellite = objects[1]
        start = satellite.getLatestState().vec_location.copy()

        # Derive the step size from the period so the steps cover the
        # revolution exactly -- otherwise the test measures rounding, not
        # integration.
        period = 2.0 * math.pi * AU / speed
        steps = 8800
        advance(objects, period / steps, steps)

        offset = float(np.linalg.norm(satellite.getLatestState().vec_location - start))
        self.assertLess(
            offset / AU,
            1e-6,
            "Orbit does not close -- deviation > 1e-6 of the radius",
        )


class TestThreeDimensionalMotion(unittest.TestCase):
    """Motion outside the ecliptic.

    Without these tests it would go unnoticed if the third component were
    zero everywhere -- the remaining tests would keep passing even though the
    model was in truth computing in two dimensions.
    """

    def inclined_orbit(self, inclination_degrees=30.0, radius=AU):
        """Circular orbit whose plane is tilted by `inclination_degrees`."""
        angle = math.radians(inclination_degrees)
        speed = math.sqrt(CONST_GRAVITY * MASS_SUN / radius)

        sun = make_object("Sun", MASS_SUN, [0.0, 0.0, 0.0], [0.0, 0.0, 0.0])
        # Position vector along x, velocity in the tilted plane
        satellite = make_object(
            "Satellite",
            1000.0,
            [radius, 0.0, 0.0],
            [0.0, speed * math.cos(angle), speed * math.sin(angle)],
        )
        return [sun, satellite], angle

    def test_inclined_orbit_leaves_the_ecliptic(self):
        objects, _ = self.inclined_orbit()
        satellite = objects[1]

        advance(objects, 3600.0, 2000)

        out_of_plane = abs(float(satellite.getLatestState().vec_location[2]))
        self.assertGreater(
            out_of_plane,
            0.1 * AU,
            "Orbit stays in the ecliptic -- z is not being integrated",
        )

    def test_inclination_is_preserved(self):
        """Without a perturbation the orbital plane must not rotate."""
        objects, angle = self.inclined_orbit()

        before = total_angular_momentum(objects)
        advance(objects, 3600.0, 2000)
        after = total_angular_momentum(objects)

        # Angle between the angular momentum vectors -- it measures the
        # rotation of the plane
        cosine = float(
            np.dot(before, after) / (np.linalg.norm(before) * np.linalg.norm(after))
        )
        self.assertAlmostEqual(cosine, 1.0, places=12, msg="Orbital plane tilts")

        # And the inclination matches the prescribed one
        normal = before / np.linalg.norm(before)
        measured = math.acos(abs(float(normal[2])))
        self.assertAlmostEqual(measured, angle, places=9)

    def test_planar_orbit_stays_planar(self):
        """The converse: an in-plane orbit must not develop any z."""
        objects, _ = circular_orbit_pair()

        advance(objects, 3600.0, 2000)

        for obj in objects:
            with self.subTest(body=obj.name):
                self.assertEqual(obj.getLatestState().vec_location[2], 0.0)
                self.assertEqual(obj.getLatestState().vec_velocity[2], 0.0)

    def test_energy_is_conserved_on_an_inclined_orbit(self):
        objects, _ = self.inclined_orbit()
        before = total_energy(objects)

        advance(objects, 3600.0, 2000)

        drift = abs(total_energy(objects) - before) / abs(before)
        self.assertLess(drift, 1e-6, "Total energy drifts outside the plane")


class TestManeuvers(unittest.TestCase):
    """Manoeuvres must act at the right simulation time and direction."""

    def make_probe(self, maneuver):
        probe = make_object("Probe", 100.0, [AU, 0.0], [0.0, 1000.0], is_heavy=False)
        probe.list_maneuvers.append(maneuver)
        return probe

    def test_maneuver_fires_inside_its_window(self):
        probe = self.make_probe(
            Maneuver(time_start=600, time_duration=1000, force=500.0)
        )

        acceleration = get_mission_acceleration(probe, time=900.0)

        # Prograde, i.e. along +y, with a = F/m = 500/100
        np.testing.assert_allclose(acceleration, [0.0, 5.0, 0.0], atol=1e-12)

    def test_maneuver_is_silent_outside_its_window(self):
        probe = self.make_probe(
            Maneuver(time_start=600, time_duration=1000, force=500.0)
        )

        for time in (0.0, 599.0, 1600.0, 5000.0):
            with self.subTest(time=time):
                np.testing.assert_allclose(
                    get_mission_acceleration(probe, time),
                    np.zeros(DIMENSIONS),
                    atol=1e-12,
                )

    def test_maneuver_respects_explicit_direction(self):
        probe = self.make_probe(
            Maneuver(time_start=0, time_duration=100, force=500.0, direction=[3.0, 4.0])
        )

        acceleration = get_mission_acceleration(probe, time=50.0)

        # The direction is normalised: (3,4,0)/5 * 5.0
        np.testing.assert_allclose(acceleration, [3.0, 4.0, 0.0], atol=1e-12)

    def test_maneuver_raises_orbit(self):
        """A prograde burn must raise the orbital radius measurably."""
        objects, _ = circular_orbit_pair(satellite_mass=100.0)
        satellite = objects[1]
        satellite.list_maneuvers.append(
            Maneuver(time_start=0, time_duration=3600 * 24, force=500.0)
        )

        advance(objects, 3600.0, 500)

        radius = float(np.linalg.norm(satellite.getLatestState().vec_location))
        self.assertGreater(radius, AU * 1.001, "Burn does not raise the orbit")


if __name__ == "__main__":
    unittest.main()
