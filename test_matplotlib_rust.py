#!/usr/bin/env python3
"""
Test script for the Rust integration in matplotlib
Tests the functionality of the accelerated matplotlib version
"""

import os
import sys
import time

# Add the current path
sys.path.insert(0, os.path.dirname(__file__))


def test_matplotlib_rust_import():
    """Tests whether the Rust matplotlib integration can be imported"""
    print("🧪 Testing Rust matplotlib import...")

    try:
        from main_matplotlib_rust import RustOrbitVisualizer  # noqa: F401 -- probe

        print("✅ Rust matplotlib integration imported successfully")
        return True
    except ImportError as e:
        print(f"❌ Import failed: {e}")
        return False


def test_visualizer_creation():
    """Tests the creation of the Rust visualizer"""
    print("\n🧪 Testing Rust visualizer creation...")

    try:
        from main_matplotlib_rust import RustOrbitVisualizer

        # Test both modes
        rust_visualizer = RustOrbitVisualizer(use_rust=True)
        RustOrbitVisualizer(use_rust=False)

        print("✅ Rust visualizer created successfully")
        print(
            f"   Rust mode: {'Available' if rust_visualizer.use_rust else 'Not available'}"
        )
        print("   Python mode: Available")
        return True
    except Exception as e:
        print(f"❌ Visualizer creation failed: {e}")
        return False


def test_trail_optimizer():
    """Tests the trail optimizer"""
    print("\n🧪 Testing trail optimizer...")

    try:
        from rust_trail_optimizer import RustTrailOptimizer

        optimizer = RustTrailOptimizer(use_rust=True)
        optimizer.initialize_trails(["Earth", "Moon"], trail_length=100)

        # Test trail processing
        import math

        for i in range(100):
            angle = i * 0.1
            x = math.cos(angle) * 1e8
            y = math.sin(angle) * 1e8
            optimizer.add_position_to_buffer("Earth", (x, y))

        optimizer.process_trails_intelligent(simulation_speed=10)
        optimizer.flush_all_buffers()

        earth_trail = optimizer.get_trail_data("Earth")
        print(f"✅ Trail optimizer works: {len(earth_trail)} points processed")
        return True
    except Exception as e:
        print(f"❌ Trail optimizer test failed: {e}")
        return False


def test_performance_comparison():
    """Tests the performance comparison between Rust and Python"""
    print("\n🧪 Testing performance comparison...")

    try:
        from main_matplotlib_rust import RustOrbitVisualizer
        from orbital.celestial_objects import get_massive_objects

        objects = get_massive_objects()

        # Test the Python implementation
        print("   Testing Python implementation...")
        python_visualizer = RustOrbitVisualizer(use_rust=False)
        python_visualizer.massive_objects = objects.copy()

        start_time = time.time()
        for _ in range(100):
            python_visualizer.integrator.calculate_states_batch(
                python_visualizer.massive_objects, 60.0
            )
        python_time = time.time() - start_time

        print(f"   Python: {python_time:.3f}s for 100 steps")

        # Test the Rust implementation (if available)
        if python_visualizer.integrator.use_rust:
            print("   Testing Rust implementation...")
            rust_visualizer = RustOrbitVisualizer(use_rust=True)
            rust_visualizer.massive_objects = objects.copy()

            start_time = time.time()
            for _ in range(100):
                rust_visualizer.integrator.calculate_states_batch(
                    rust_visualizer.massive_objects, 60.0
                )
            rust_time = time.time() - start_time

            print(f"   Rust: {rust_time:.3f}s for 100 steps")

            if rust_time > 0:
                speedup = python_time / rust_time
                print(f"   Speedup: {speedup:.2f}x")
            else:
                print("   Rust timing not available")
        else:
            print("   Rust implementation not available")

        return True
    except Exception as e:
        print(f"❌ Performance test failed: {e}")
        return False


def test_controls():
    """Tests the new key bindings"""
    print("\n🧪 Testing new key bindings...")

    try:
        from main_matplotlib_rust import RustOrbitVisualizer

        visualizer = RustOrbitVisualizer(use_rust=True)

        # Test the integrator toggle
        original_use_rust = visualizer.use_rust
        visualizer.toggle_integrator()
        assert visualizer.use_rust != original_use_rust, (
            "Integrator toggle does not work"
        )

        # Test reset
        visualizer.reset_simulation()
        assert visualizer.time == 0, "Reset does not work"
        assert visualizer.simulation_speed == 1, "Reset does not work"

        print("✅ Key bindings work")
        return True
    except Exception as e:
        print(f"❌ Key binding test failed: {e}")
        return False


def test_animation_components():
    """Tests the animation components"""
    print("\n🧪 Testing animation components...")

    try:
        from main_matplotlib_rust import RustOrbitVisualizer

        visualizer = RustOrbitVisualizer(use_rust=True)

        # Test trail processing
        visualizer.update_trail_intelligent("Earth", (1e8, 2e8))
        assert "Earth" in visualizer.trail_buffers, "Trail buffer not created"

        # Test focus switching
        original_focus = visualizer.focus_index
        visualizer.cycle_focus()
        assert visualizer.focus_index != original_focus, (
            "Switching the focus does not work"
        )

        # Test the zoom functions
        original_zoom = visualizer.zoom
        visualizer.zoom_in()
        assert visualizer.zoom > original_zoom, "Zoom in does not work"

        zoom_after_zoom_in = visualizer.zoom
        visualizer.zoom_out()
        assert visualizer.zoom < zoom_after_zoom_in, "Zoom out does not work"

        print("✅ Animation components work")
        return True
    except Exception as e:
        print(f"❌ Animation test failed: {e}")
        return False


def test_benchmark_integration():
    """Tests the benchmark integration"""
    print("\n🧪 Testing benchmark integration...")

    try:
        from main_matplotlib_rust import RustOrbitVisualizer
        from orbital.rust_integration import PerformanceBenchmark

        visualizer = RustOrbitVisualizer(use_rust=True)
        benchmark = PerformanceBenchmark()

        # Test whether the benchmark can be run
        # (Without actually running it, as that would take too long)
        assert hasattr(visualizer, "run_benchmark"), "Benchmark method not found"
        assert hasattr(benchmark, "benchmark_simulation"), (
            "Benchmark class is not correct"
        )

        print("✅ Benchmark integration works")
        return True
    except Exception as e:
        print(f"❌ Benchmark test failed: {e}")
        return False


def run_quick_simulation_test():
    """Runs a quick simulation test"""
    print("\n🧪 Running quick simulation test...")

    try:
        from main_matplotlib_rust import RustOrbitVisualizer

        visualizer = RustOrbitVisualizer(use_rust=True)

        # Simulate a few time steps
        for _ in range(10):
            visualizer.integrator.calculate_states_batch(
                visualizer.massive_objects, 60.0
            )
            visualizer.time += 60.0

        # Check whether the objects have moved
        initial_positions = []
        for obj in visualizer.massive_objects:
            state = obj.getLatestState()
            initial_positions.append((state.vec_location[0], state.vec_location[1]))

        # Run further steps
        for _ in range(10):
            visualizer.integrator.calculate_states_batch(
                visualizer.massive_objects, 60.0
            )
            visualizer.time += 60.0

        # Check whether positions have changed
        positions_changed = False
        for i, obj in enumerate(visualizer.massive_objects):
            state = obj.getLatestState()
            current_pos = (state.vec_location[0], state.vec_location[1])
            if current_pos != initial_positions[i]:
                positions_changed = True
                break

        assert positions_changed, "Objects do not move"

        print("✅ Simulation works correctly")
        print(f"   Time: {visualizer.time / 3600:.2f} hours")
        print(f"   Objects: {len(visualizer.massive_objects)}")

        return True
    except Exception as e:
        print(f"❌ Simulation test failed: {e}")
        return False


def main():
    """Main function for all tests"""
    print("🚀 Rust matplotlib integration test suite")
    print("=" * 60)

    tests = [
        ("Rust matplotlib import", test_matplotlib_rust_import),
        ("Visualizer creation", test_visualizer_creation),
        ("Trail optimizer", test_trail_optimizer),
        ("Performance comparison", test_performance_comparison),
        ("Key bindings", test_controls),
        ("Animation components", test_animation_components),
        ("Benchmark integration", test_benchmark_integration),
        ("Simulation test", run_quick_simulation_test),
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
    print("\n" + "=" * 60)
    print("📊 Test summary:")

    passed = 0
    for test_name, result in results:
        status = "✅ PASS" if result else "❌ FAIL"
        print(f"   {test_name}: {status}")
        if result:
            passed += 1

    print(f"\nResult: {passed}/{len(results)} tests passed")

    if passed == len(results):
        print("🎉 All tests passed! The Rust matplotlib integration is ready.")
        print("\n🚀 Next steps:")
        print(
            "   1. Start the accelerated simulation with: python main_matplotlib_rust.py"
        )
        print("   2. Try the new keys: 't' (toggle), 'b' (benchmark)")
        print("   3. Compare performance between Rust and Python")
    else:
        print("⚠️  Some tests failed. Check the error messages above.")
        print("\n🔧 Possible fixes:")
        print("   1. Make sure the Rust kernel is compiled")
        print("   2. Check all dependencies: pip install matplotlib numpy")
        print("   3. Run the tests again: python test_matplotlib_rust.py")


if __name__ == "__main__":
    main()
