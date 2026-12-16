"""Pins the Rust kernel and the Python integrator to each other.

The Rust kernel is only an accelerator if it computes the same physics as
Python. If it deviates, the speed comparison is worthless, because it
compares two different methods. These tests are skipped as long as the
kernel is not built.

Run with:  python -m unittest discover tests
"""

import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from data.constants import GM_EARTH
from models.maneuver import Maneuver
from models.massive_object import MassiveObject
from models.oblateness import Oblateness
from models.state import State
from physics.integrator import step
from rust_integration import RUST_AVAILABLE, RustAcceleratedIntegrator, gather_arrays
from tests.test_physics import AU, MASS_SUN, circular_orbit_pair, make_object

if RUST_AVAILABLE:
    import orbital_rust_kernel


def scenario():
    """Four bodies with distinctly different masses and distances.

    The Moon and the probe sit outside the ecliptic on purpose: if parity
    only ran with z = 0, a deviation in the third component would go
    undetected.
    """
    return [
        make_object("Sun", MASS_SUN, [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]),
        make_object("Earth", 5.9722e24, [0.0, AU, 0.0], [29780.0, 0.0, 0.0]),
        make_object(
            "Moon",
            7.349e22,
            [0.0, AU + 3.5523395142e8, 3.1985027687e7],
            [29780.0 + 1015.9, 0.0, 91.4],
        ),
        make_object(
            "Probe",
            100.0,
            [0.0, AU + 4.5475e7, 6.0e6],
            [29780.0 + 2220.0, 0.0, -310.0],
            is_heavy=False,
        ),
    ]


def oblate_earth_with_satellite(oblateness=True):
    """An oblate Earth with a satellite in a low, inclined orbit.

    The four-body scenario above treats every body as a sphere, so it cannot
    see an error in the J2 term -- a kernel whose J2 was 1 % off passed every
    other parity test. Here J2 is the largest perturbation there is: at
    630 km altitude it is about a thousandth of central gravity. The orbit is
    inclined against Earth's equator, so the term has components along and
    across the pole.

    The system sits away from the origin and moves on purpose. The comparison
    is relative to each body's own position and velocity; an Earth at rest at
    the origin would only move by some 1e-14 m under the satellite's pull, and
    comparing rounding noise of that size relative to itself says nothing.
    """
    radius = 7.0e6
    speed = float(np.sqrt(GM_EARTH / radius))
    inclination = np.radians(51.6)
    offset = np.array([1.0e8, 0.0, 0.0])
    drift = np.array([1000.0, 0.0, 0.0])

    earth = MassiveObject(
        State(drift.copy(), offset.copy()),
        5.9722e24,
        6.371e6,
        (0, 255, 255),
        "Earth",
        True,
        [],
        mu=GM_EARTH,
        oblateness=Oblateness.earth() if oblateness else None,
    )
    satellite = MassiveObject(
        State(
            drift
            + np.array([0.0, speed * np.cos(inclination), speed * np.sin(inclination)]),
            offset + np.array([radius, 0.0, 0.0]),
        ),
        1000.0,
        5.0,
        (255, 255, 255),
        "Satellite",
        False,
        [],
    )
    return [earth, satellite]


REQUIRE_RUST = os.environ.get("ORBITAL_REQUIRE_RUST") == "1"


class TestKernelIsRequired(unittest.TestCase):
    """Turns a missing kernel into a failure where it must be present.

    Locally the parity tests are skipped without a kernel, so the suite stays
    usable with nothing but numpy. In CI that skip would hide a kernel that
    failed to build or import. Setting ORBITAL_REQUIRE_RUST=1 makes it fail.
    """

    @unittest.skipUnless(REQUIRE_RUST, "ORBITAL_REQUIRE_RUST is not set")
    def test_kernel_is_importable(self):
        self.assertTrue(
            RUST_AVAILABLE,
            "ORBITAL_REQUIRE_RUST=1, but orbital_rust_kernel cannot be imported",
        )


@unittest.skipUnless(RUST_AVAILABLE, "Rust kernel not built")
class TestRustParity(unittest.TestCase):
    """Rust and Python must produce identical results up to rounding."""

    def assert_same_trajectory(
        self, objects_python, objects_rust, steps, time_step, rtol
    ):
        integrator = RustAcceleratedIntegrator(use_rust=True)
        self.assertTrue(integrator.use_rust, "Rust path was not used")

        simulation_time = 0.0
        for _ in range(steps):
            step(objects_python, time_step, simulation_time)
            integrator.calculate_states_batch(objects_rust, time_step, simulation_time)
            simulation_time += time_step

        for expected, actual in zip(objects_python, objects_rust):
            with self.subTest(body=expected.name):
                self.assert_vectors_agree(
                    actual.getLatestState().vec_location,
                    expected.getLatestState().vec_location,
                    rtol,
                    f"{expected.name}: position",
                )
                self.assert_vectors_agree(
                    actual.getLatestState().vec_velocity,
                    expected.getLatestState().vec_velocity,
                    rtol,
                    f"{expected.name}: velocity",
                )

    def assert_vectors_agree(self, actual, expected, rtol, label):
        """Compares the magnitude of the deviation, not component by component.

        A component-wise relative tolerance punishes small components
        disproportionately: the z component of a nearly planar orbit is
        orders of magnitude smaller than x and y, so rounding noise already
        shows up there as a large relative deviation even though the absolute
        error is in the millimetre range.
        """
        deviation = float(np.linalg.norm(np.asarray(actual) - np.asarray(expected)))
        scale = float(np.linalg.norm(expected))
        self.assertLessEqual(
            deviation / scale,
            rtol,
            f"{label}: deviation {deviation:.3e} at magnitude {scale:.3e}",
        )

    def test_single_step_matches(self):
        """A single step must agree exactly up to floating-point rounding."""
        self.assert_same_trajectory(
            scenario(), scenario(), steps=1, time_step=60.0, rtol=1e-12
        )

    def test_scenario_actually_leaves_the_ecliptic(self):
        """Guard: otherwise the parity tests would not check the third axis."""
        for body in scenario()[2:]:
            with self.subTest(body=body.name):
                self.assertNotEqual(body.getLatestState().vec_location[2], 0.0)
                self.assertNotEqual(body.getLatestState().vec_velocity[2], 0.0)

    def test_out_of_plane_motion_matches(self):
        """The z component must evolve identically in both kernels."""
        objects_python, objects_rust = scenario(), scenario()
        self.assert_same_trajectory(
            objects_python, objects_rust, steps=2000, time_step=60.0, rtol=1e-9
        )

        # And it must not sit still at zero, or the test is worthless
        drift = abs(float(objects_rust[3].getLatestState().vec_location[2] - 6.0e6))
        self.assertGreater(drift, 1.0e5, "z component does not move")

    def test_long_run_matches(self):
        """Even over many steps nothing may diverge."""
        self.assert_same_trajectory(
            scenario(), scenario(), steps=5000, time_step=60.0, rtol=1e-9
        )

    def test_oblateness_matches(self):
        """The J2 term must be computed identically in both kernels."""
        self.assert_same_trajectory(
            oblate_earth_with_satellite(),
            oblate_earth_with_satellite(),
            steps=1000,
            time_step=30.0,
            rtol=1e-9,
        )

    def test_oblateness_actually_changes_the_result(self):
        """Guard: if J2 had no effect, the test above would prove nothing."""
        with_j2 = oblate_earth_with_satellite(oblateness=True)
        without_j2 = oblate_earth_with_satellite(oblateness=False)

        integrator = RustAcceleratedIntegrator(use_rust=True)
        for index in range(1000):
            simulation_time = index * 30.0
            integrator.calculate_states_batch(with_j2, 30.0, simulation_time)
            integrator.calculate_states_batch(without_j2, 30.0, simulation_time)

        separation = np.linalg.norm(
            with_j2[1].getLatestState().vec_location
            - without_j2[1].getLatestState().vec_location
        )
        self.assertGreater(separation, 1e4, "J2 had no effect in the Rust kernel")

    def test_thrust_is_applied_identically(self):
        """Manoeuvre thrust must act in the Rust kernel exactly as in Python."""
        objects_python = scenario()
        objects_rust = scenario()
        for objects in (objects_python, objects_rust):
            objects[3].list_maneuvers.append(
                Maneuver(time_start=0, time_duration=60_000, force=500.0)
            )

        self.assert_same_trajectory(
            objects_python, objects_rust, steps=500, time_step=60.0, rtol=1e-9
        )

    def test_thrust_actually_changes_the_result(self):
        """Guard: without effective thrust the test above would be worthless."""
        objects_with = scenario()
        objects_with[3].list_maneuvers.append(
            Maneuver(time_start=0, time_duration=60_000, force=500.0)
        )
        objects_without = scenario()

        integrator = RustAcceleratedIntegrator(use_rust=True)
        for index in range(500):
            simulation_time = index * 60.0
            integrator.calculate_states_batch(objects_with, 60.0, simulation_time)
            integrator.calculate_states_batch(objects_without, 60.0, simulation_time)

        separation = np.linalg.norm(
            objects_with[3].getLatestState().vec_location
            - objects_without[3].getLatestState().vec_location
        )
        self.assertGreater(separation, 1e6, "Thrust had no effect in the Rust kernel")


@unittest.skipUnless(RUST_AVAILABLE, "Rust kernel not built")
class TestRustKernelContract(unittest.TestCase):
    """The kernel must reject faulty input instead of guessing."""

    def test_rejects_mismatched_shapes(self):
        objects, _ = circular_orbit_pair()
        mus, positions, velocities, thrust, j2, radii, poles = gather_arrays(
            objects, 0.0
        )

        with self.assertRaises(ValueError):
            orbital_rust_kernel.rk4_step_python(
                mus, positions[:1], velocities, thrust, j2, radii, poles, 60.0
            )

    def test_rejects_mismatched_oblateness_length(self):
        objects, _ = circular_orbit_pair()
        mus, positions, velocities, thrust, j2, radii, poles = gather_arrays(
            objects, 0.0
        )

        with self.assertRaises(ValueError):
            orbital_rust_kernel.rk4_step_python(
                mus, positions, velocities, thrust, j2[:1], radii, poles, 60.0
            )

    def test_accepts_non_contiguous_input(self):
        """An array slice must not trigger a silent memory error."""
        objects = scenario()
        mus, positions, velocities, thrust, j2, radii, poles = gather_arrays(
            objects, 0.0
        )

        # Every second row -- the underlying memory is no longer contiguous.
        # numpy reports this as a TypeError ("not contiguous or is misaligned").
        with self.assertRaises(TypeError):
            orbital_rust_kernel.rk4_step_python(
                mus[::2],
                positions[::2],
                velocities[::2],
                thrust[::2],
                j2[::2],
                radii[::2],
                poles[::2],
                60.0,
            )


if __name__ == "__main__":
    unittest.main()
