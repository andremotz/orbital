#!/usr/bin/env python3
"""
Test script for the Rust integration
Tests the functionality without a full simulation
"""

import os
import sys
import time

import numpy as np

# Add the current path
sys.path.insert(0, os.path.dirname(__file__))


def test_rust_import():
    """Tests whether the Rust kernel can be imported"""
    print("🧪 Testing Rust kernel import...")

    try:
        from orbital.rust_integration import (  # noqa: F401 -- availability probe
            PerformanceBenchmark,
            RustAcceleratedIntegrator,
        )

        print("✅ Rust integration imported successfully")
        return True
    except ImportError as e:
        print(f"❌ Import failed: {e}")
        print("   Make sure the Rust kernel is compiled:")
        print("   ./build_rust_kernel.sh")
        return False


def test_integrator_creation():
    """Tests the creation of the integrator"""
    print("\n🧪 Testing integrator creation...")

    try:
        from orbital.rust_integration import RustAcceleratedIntegrator

        # Test both modes
        rust_integrator = RustAcceleratedIntegrator(use_rust=True)
        RustAcceleratedIntegrator(use_rust=False)

        print("✅ Integrators created successfully")
        print(
            f"   Rust integrator: {'Available' if rust_integrator.use_rust else 'Not available'}"
        )
        print("   Python integrator: Available")
        return True
    except Exception as e:
        print(f"❌ Integrator creation failed: {e}")
        return False


def test_benchmark_creation():
    """Tests the creation of the benchmark"""
    print("\n🧪 Testing benchmark creation...")

    try:
        from orbital.rust_integration import PerformanceBenchmark

        PerformanceBenchmark()
        print("✅ Benchmark created successfully")
        return True
    except Exception as e:
        print(f"❌ Benchmark creation failed: {e}")
        return False


def test_simulation_data():
    """Tests whether the simulation data can be loaded"""
    print("\n🧪 Testing simulation data...")

    try:
        from orbital.celestial_objects import get_massive_objects

        objects = get_massive_objects()
        print(f"✅ {len(objects)} celestial bodies loaded:")

        for i, obj in enumerate(objects):
            state = obj.getLatestState()
            print(
                f"   {i + 1}. {obj.name}: mass={obj.mass:.2e}kg, position=({state.vec_location[0]:.2e}, {state.vec_location[1]:.2e})"
            )

        return True
    except Exception as e:
        print(f"❌ Loading simulation data failed: {e}")
        return False


def test_rust_kernel_direct():
    """Tests the Rust kernel directly (if available)"""
    print("\n🧪 Testing Rust kernel directly...")

    try:
        from orbital import _kernel as orbital_rust_kernel

        # Create test data
        # The kernel expects GM, not the mass -- see data/constants.py
        mus = np.array([1.32712440041279419e20, 3.98600435507e14], dtype=np.float64)
        # States have three components: [x, y, z]
        positions = np.array([[0.0, 0.0, 0.0], [1.496e11, 0.0, 0.0]], dtype=np.float64)
        velocities = np.array([[0.0, 0.0, 0.0], [0.0, 29780.0, 0.0]], dtype=np.float64)
        # Manoeuvre thrust in m/s^2, zero for both bodies here
        thrust = np.zeros((2, 3), dtype=np.float64)
        # Both bodies treated as spheres: j2 = 0 switches oblateness off
        j2 = np.zeros(2, dtype=np.float64)
        equatorial_radii = np.zeros(2, dtype=np.float64)
        poles = np.zeros((2, 3), dtype=np.float64)
        time_step = 60.0

        # Run the RK4 calculation
        new_positions, new_velocities = orbital_rust_kernel.rk4_step_python(
            mus, positions, velocities, thrust, j2, equatorial_radii, poles, time_step
        )

        print("✅ Rust kernel works!")
        print(f"   New positions: {new_positions}")
        print(f"   New velocities: {new_velocities}")
        return True
    except ImportError:
        print("⚠️  Rust kernel not available (not compiled)")
        return False
    except Exception as e:
        print(f"❌ Rust kernel test failed: {e}")
        return False


def run_performance_test():
    """Runs a simple performance test"""
    print("\n🧪 Running performance test...")

    try:
        from orbital.celestial_objects import get_massive_objects
        from orbital.rust_integration import RustAcceleratedIntegrator

        objects = get_massive_objects()
        integrator = RustAcceleratedIntegrator(use_rust=True)

        # Test 100 steps
        start_time = time.time()
        for _ in range(100):
            integrator.calculate_states_batch(objects, 60.0)
        end_time = time.time()

        duration = end_time - start_time
        steps_per_second = 100 / duration

        print("✅ Performance test completed")
        print(f"   100 steps in {duration:.3f}s")
        print(f"   {steps_per_second:.1f} steps/second")

        return True
    except Exception as e:
        print(f"❌ Performance test failed: {e}")
        return False


def main():
    """Main function for all tests"""
    print("🚀 Rust integration test suite")
    print("=" * 50)

    tests = [
        ("Rust import", test_rust_import),
        ("Integrator creation", test_integrator_creation),
        ("Benchmark creation", test_benchmark_creation),
        ("Simulation data", test_simulation_data),
        ("Rust kernel direct", test_rust_kernel_direct),
        ("Performance test", run_performance_test),
    ]

    results = []

    for test_name, test_func in tests:
        try:
            result = test_func()
            results.append((test_name, result))
        except Exception as e:
            print(f"❌ {test_name} failed with exception: {e}")
            results.append((test_name, False))

    # Summary
    print("\n" + "=" * 50)
    print("📊 Test summary:")

    passed = 0
    for test_name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"   {test_name}: {status}")
        if result:
            passed += 1

    print(f"\nResult: {passed}/{len(results)} tests passed")

    if passed == len(results):
        print("🎉 All tests passed! The Rust integration is ready.")
    else:
        print("⚠️  Some tests failed. Check the error messages above.")
        print("\n🔧 Next steps:")
        print(
            "   1. Install Rust: curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh"
        )
        print("   2. Compile the kernel: ./build_rust_kernel.sh")
        print("   3. Run the tests again: python test_rust_integration.py")


if __name__ == "__main__":
    main()
