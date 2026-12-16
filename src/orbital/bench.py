"""Python-versus-Rust timing on a freshly loaded scenario.

Methodology as recorded in RUST_INTEGRATION.md: every run loads the
scenario afresh, because manoeuvres latch their ignition state -- reusing
bodies between runs makes the second run skip burns and measures something
else. Reported is the best of `repeats` runs per backend.
"""

import time


def _time_run(scenario_name, steps, use_rust, time_step=None):
    from orbital.rust_integration import RustAcceleratedIntegrator
    from orbital.scenario import load_named_scenario

    scenario = load_named_scenario(scenario_name)
    dt = time_step or scenario.time_step
    integrator = RustAcceleratedIntegrator(use_rust=use_rust)

    started = time.perf_counter()
    simulation_time = 0.0
    for _ in range(steps):
        integrator.calculate_states_batch(scenario.bodies, dt, simulation_time)
        simulation_time += dt
    return time.perf_counter() - started


def run_benchmark(scenario_name="chandrayaan2", steps=20000, repeats=3):
    """Times both backends and prints a small table. Returns an exit code."""
    from orbital.rust_integration import RUST_AVAILABLE

    print(
        f"Scenario {scenario_name!r}, {steps} steps, best of {repeats} runs, "
        f"freshly loaded scenario per run"
    )

    python_best = min(
        _time_run(scenario_name, steps, use_rust=False) for _ in range(repeats)
    )
    print(f"  Python {python_best:8.3f} s")

    if not RUST_AVAILABLE:
        print("  Rust kernel not built -- showing the Python time only.")
        return 0

    rust_best = min(
        _time_run(scenario_name, steps, use_rust=True) for _ in range(repeats)
    )
    print(f"  Rust   {rust_best:8.3f} s")
    print(f"  Speedup {python_best / rust_best:.1f}x")
    return 0
