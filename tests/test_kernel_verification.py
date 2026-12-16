"""Layer 1 of the verification: the kernel against analytically known solutions.

Here only the integrator is checked, against problems whose exact solution is
known. Any deviation is therefore unambiguously attributable to the method --
unlike with a mission scenario, where initial values, the manoeuvre profile
and missing physics come in as additional error sources.

What is checked:
  * the Kepler two-body problem against the exact solution of Kepler's equation
  * the convergence order of the method (RK4 must be fourth order)
  * the figure-eight choreography, a known periodic three-body solution

Run with:  python -m unittest discover tests
"""

import math
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.constants import CONST_GRAVITY
from tests.test_physics import advance, make_object

MASS_SUN = 1.989e30
AU = 1.5e11


def solve_kepler_equation(mean_anomaly, eccentricity, tolerance=1e-14):
    """Solves E - e*sin(E) = M for the eccentric anomaly E.

    Newton's method; Kepler's equation is transcendental and has no
    closed-form solution.
    """
    eccentric_anomaly = mean_anomaly
    for _ in range(100):
        residual = (
            eccentric_anomaly
            - eccentricity * math.sin(eccentric_anomaly)
            - mean_anomaly
        )
        derivative = 1.0 - eccentricity * math.cos(eccentric_anomaly)
        delta = residual / derivative
        eccentric_anomaly -= delta
        if abs(delta) < tolerance:
            return eccentric_anomaly
    raise AssertionError("Kepler's equation did not converge")


def kepler_position(semi_major_axis, eccentricity, mu, elapsed):
    """Exact position on a Kepler orbit, starting at perihelion at t=0.

    The orbit lies in the x-y plane, so the third component is zero -- which
    at the same time checks that the integration does not invent motion out
    of the plane.
    """
    mean_motion = math.sqrt(mu / semi_major_axis**3)
    eccentric_anomaly = solve_kepler_equation(mean_motion * elapsed, eccentricity)
    return np.array(
        [
            semi_major_axis * (math.cos(eccentric_anomaly) - eccentricity),
            semi_major_axis
            * math.sqrt(1.0 - eccentricity**2)
            * math.sin(eccentric_anomaly),
            0.0,
        ]
    )


def kepler_pair(semi_major_axis=AU, eccentricity=0.5, satellite_mass=1000.0):
    """Two-body system that starts at the perihelion of the desired orbit.

    The relative motion of two bodies follows a Kepler orbit with
    mu = G*(M+m) exactly -- which is why the comparison is strict, not
    approximate.
    """
    mu = CONST_GRAVITY * (MASS_SUN + satellite_mass)
    perihelion = semi_major_axis * (1.0 - eccentricity)
    speed = math.sqrt(
        mu * (1.0 + eccentricity) / (semi_major_axis * (1.0 - eccentricity))
    )

    central = make_object("Central", MASS_SUN, [0.0, 0.0], [0.0, 0.0])
    satellite = make_object(
        "Satellite", satellite_mass, [perihelion, 0.0], [0.0, speed]
    )
    return [central, satellite], mu


def relative_position(objects):
    """Position of the satellite relative to the central body."""
    return (
        objects[1].getLatestState().vec_location
        - objects[0].getLatestState().vec_location
    )


class TestKeplerProblem(unittest.TestCase):
    """Comparison against the exact solution of the two-body problem."""

    SEMI_MAJOR_AXIS = AU
    ECCENTRICITY = 0.5

    def period(self, mu):
        return 2.0 * math.pi * math.sqrt(self.SEMI_MAJOR_AXIS**3 / mu)

    def test_matches_analytic_solution_after_one_orbit(self):
        objects, mu = kepler_pair(self.SEMI_MAJOR_AXIS, self.ECCENTRICITY)
        period = self.period(mu)
        steps = 20000

        advance(objects, period / steps, steps)

        expected = kepler_position(self.SEMI_MAJOR_AXIS, self.ECCENTRICITY, mu, period)
        error = float(np.linalg.norm(relative_position(objects) - expected))
        self.assertLess(
            error / self.SEMI_MAJOR_AXIS,
            1e-9,
            "Orbit deviates from the Kepler solution after one revolution",
        )

    def test_matches_analytic_solution_along_the_way(self):
        """The orbit must be right between the apsides too, not only at the end."""
        objects, mu = kepler_pair(self.SEMI_MAJOR_AXIS, self.ECCENTRICITY)
        period = self.period(mu)
        steps_per_orbit = 20000
        time_step = period / steps_per_orbit

        for fraction in (0.125, 0.25, 0.5, 0.75):
            objects, mu = kepler_pair(self.SEMI_MAJOR_AXIS, self.ECCENTRICITY)
            elapsed_steps = int(steps_per_orbit * fraction)
            advance(objects, time_step, elapsed_steps)

            expected = kepler_position(
                self.SEMI_MAJOR_AXIS, self.ECCENTRICITY, mu, elapsed_steps * time_step
            )
            error = float(np.linalg.norm(relative_position(objects) - expected))
            with self.subTest(fraction=fraction):
                self.assertLess(error / self.SEMI_MAJOR_AXIS, 1e-9)

    def test_high_eccentricity_still_tracks(self):
        """At e=0.9 the perihelion is traversed quickly -- the hard case."""
        eccentricity = 0.9
        objects, mu = kepler_pair(self.SEMI_MAJOR_AXIS, eccentricity)
        period = 2.0 * math.pi * math.sqrt(self.SEMI_MAJOR_AXIS**3 / mu)
        steps = 200000

        advance(objects, period / steps, steps)

        expected = kepler_position(self.SEMI_MAJOR_AXIS, eccentricity, mu, period)
        error = float(np.linalg.norm(relative_position(objects) - expected))
        self.assertLess(error / self.SEMI_MAJOR_AXIS, 1e-8)


class TestConvergenceOrder(unittest.TestCase):
    """RK4 must be fourth order: half the dt means 1/16 of the error."""

    def test_error_scales_with_fourth_power_of_step_size(self):
        semi_major_axis, eccentricity = AU, 0.3
        _, mu = kepler_pair(semi_major_axis, eccentricity)
        period = 2.0 * math.pi * math.sqrt(semi_major_axis**3 / mu)
        elapsed = period / 4.0

        errors = []
        for steps in (500, 1000, 2000):
            objects, mu = kepler_pair(semi_major_axis, eccentricity)
            advance(objects, elapsed / steps, steps)
            expected = kepler_position(semi_major_axis, eccentricity, mu, elapsed)
            errors.append(float(np.linalg.norm(relative_position(objects) - expected)))

        for coarse, fine in zip(errors, errors[1:]):
            order = math.log2(coarse / fine)
            with self.subTest(coarse=coarse, fine=fine):
                self.assertGreater(order, 3.7, f"Order only {order:.2f}, expected ~4")
                self.assertLess(order, 4.3, f"Order {order:.2f}, implausibly high")


class TestFigureEightChoreography(unittest.TestCase):
    """Three equally heavy bodies on a shared figure eight.

    This periodic solution of the three-body problem (Chenciner and
    Montgomery, 2000) is a sharp test: even small errors in the force law or
    in the joint propagation of all bodies make the figure fall apart.

    The initial values hold for G = 1 and masses of 1. With mass 1/G this
    becomes G*m = 1, so the same dynamics arise without rescaling time.
    """

    PERIOD = 6.32591398

    def make_system(self):
        mass = 1.0 / CONST_GRAVITY
        location = np.array([0.97000436, -0.24308753])
        velocity = np.array([-0.93240737, -0.86473146])

        return [
            make_object("A", mass, location, -velocity / 2.0),
            make_object("B", mass, -location, -velocity / 2.0),
            make_object("C", mass, [0.0, 0.0], velocity),
        ]

    def test_returns_to_start_after_one_period(self):
        objects = self.make_system()
        start = [obj.getLatestState().vec_location.copy() for obj in objects]
        steps = 200000

        advance(objects, self.PERIOD / steps, steps)

        for obj, expected in zip(objects, start):
            offset = float(np.linalg.norm(obj.getLatestState().vec_location - expected))
            with self.subTest(body=obj.name):
                self.assertLess(offset, 1e-6, "Figure eight does not close")

    def test_bodies_stay_bound(self):
        """Over several periods the figure must not fly apart."""
        objects = self.make_system()
        steps = 200000

        advance(objects, 4.0 * self.PERIOD / steps, steps)

        for obj in objects:
            distance = float(np.linalg.norm(obj.getLatestState().vec_location))
            with self.subTest(body=obj.name):
                self.assertLess(distance, 2.0, "Body has left the choreography")


if __name__ == "__main__":
    unittest.main()
