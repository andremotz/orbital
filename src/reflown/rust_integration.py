"""
Rust integration for the orbital simulation

Binds the Rust kernel for the RK4 integration. The kernel computes the same
physics as `physics/integrator.py` -- including manoeuvre thrust, which is
passed in as an additional acceleration. `tests/test_rust_parity.py` pins
both implementations to each other.
"""

import time

import numpy as np

from reflown.constants import DIMENSIONS
from reflown.models.state import State
from reflown.physics.integrator import step as python_step
from reflown.physics.mission import mission_accelerations

try:
    from reflown import _kernel as reflown_rust_kernel

    RUST_AVAILABLE = True
except ImportError as e:
    print(f"⚠️  Rust kernel not available: {e}")
    print("   Run './build_rust_kernel.sh'")
    RUST_AVAILABLE = False
    reflown_rust_kernel = None


def gather_arrays(massive_objects: list, time: float):
    """Gathers everything the kernel needs for one step.

    GM is passed per body, not the mass -- see the reasoning at the
    constants. The oblateness travels along as three parallel arrays; a j2
    of zero means the body is treated as a sphere.
    """
    mus = np.array([obj.mu for obj in massive_objects], dtype=np.float64)
    positions = np.array(
        [obj.getLatestState().vec_location for obj in massive_objects], dtype=np.float64
    )
    velocities = np.array(
        [obj.getLatestState().vec_velocity for obj in massive_objects], dtype=np.float64
    )
    # Also checks the triggers, so the Rust path has the same ignition logic
    thrust = mission_accelerations(massive_objects, time).astype(np.float64)

    count = len(massive_objects)
    j2 = np.zeros(count, dtype=np.float64)
    equatorial_radii = np.zeros(count, dtype=np.float64)
    poles = np.zeros((count, DIMENSIONS), dtype=np.float64)
    for index, obj in enumerate(massive_objects):
        oblateness = getattr(obj, "oblateness", None)
        if oblateness is None:
            continue
        j2[index] = oblateness.j2
        equatorial_radii[index] = oblateness.equatorial_radius
        poles[index] = oblateness.pole

    return mus, positions, velocities, thrust, j2, equatorial_radii, poles


class RustAcceleratedIntegrator:
    """
    Accelerated integrator with Rust backend
    """

    def __init__(self, use_rust: bool = True):
        self.use_rust = use_rust and RUST_AVAILABLE
        if self.use_rust:
            print("🚀 Using Rust-accelerated RK4 integration")
        else:
            print("🐍 Using Python RK4 integration")

    def calculate_states_batch(
        self, massive_objects: list, time_step: float, time: float = 0.0
    ) -> None:
        """
        Computes new states for all objects in one batch
        """
        if not self.use_rust or not massive_objects:
            self._calculate_states_python(massive_objects, time_step, time)
            return

        try:
            arrays = gather_arrays(massive_objects, time)
            mus, positions, velocities, thrust, j2, radii, poles = arrays

            new_positions, new_velocities = reflown_rust_kernel.rk4_step_python(
                mus, positions, velocities, thrust, j2, radii, poles, time_step
            )

            for obj, vec_location, vec_velocity in zip(
                massive_objects, new_positions, new_velocities
            ):
                obj.addState(State(vec_velocity, vec_location))

        except Exception as e:
            print(f"⚠️  Error in the Rust kernel, using Python fallback: {e}")
            self._calculate_states_python(massive_objects, time_step, time)

    def _calculate_states_python(
        self, massive_objects: list, time_step: float, time: float = 0.0
    ) -> None:
        """
        Python fallback implementation
        """
        python_step(massive_objects, time_step, time)


class PerformanceBenchmark:
    """
    Benchmark tool for comparing Python vs Rust performance
    """

    def __init__(self):
        self.rust_integrator = RustAcceleratedIntegrator(use_rust=True)
        self.python_integrator = RustAcceleratedIntegrator(use_rust=False)

    def benchmark_simulation(
        self, massive_objects: list, time_steps: int = 1000, time_step: float = 60.0
    ) -> dict:
        """
        Runs a performance benchmark
        """
        print(
            f"🔬 Benchmark: {time_steps} time steps with {len(massive_objects)} objects"
        )
        print("=" * 60)

        results = {}

        print("🐍 Python implementation...")
        python_time = self._time_run(
            self.python_integrator, massive_objects, time_steps, time_step
        )
        results["python"] = {
            "time": python_time,
            "steps_per_second": time_steps / python_time,
            "objects": len(massive_objects),
        }
        print(f"   Time: {python_time:.3f}s")
        print(f"   Steps/second: {time_steps / python_time:.1f}")

        if not RUST_AVAILABLE:
            print("\n⚠️  Rust kernel not available for benchmark")
            return results

        print("\n🚀 Rust implementation...")
        rust_time = self._time_run(
            self.rust_integrator, massive_objects, time_steps, time_step
        )
        results["rust"] = {
            "time": rust_time,
            "steps_per_second": time_steps / rust_time,
            "objects": len(massive_objects),
        }
        print(f"   Time: {rust_time:.3f}s")
        print(f"   Steps/second: {time_steps / rust_time:.1f}")

        speedup = python_time / rust_time
        print(f"\n⚡ Speedup: {speedup:.2f}x")
        print(f"   Time saved: {((python_time - rust_time) / python_time * 100):.1f}%")
        results["speedup"] = speedup

        return results

    def _time_run(
        self, integrator, massive_objects: list, time_steps: int, time_step: float
    ) -> float:
        """Times a run on a copy, so both start from the same state."""
        objects = self._copy_objects(massive_objects)

        simulation_time = 0.0
        start_time = time.perf_counter()
        for _ in range(time_steps):
            integrator.calculate_states_batch(objects, time_step, simulation_time)
            simulation_time += time_step
        return time.perf_counter() - start_time

    def _copy_objects(self, original_objects: list) -> list:
        """
        Creates an independent copy of the objects for benchmarking
        """
        return [obj.copy() for obj in original_objects]
