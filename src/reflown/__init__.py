"""reflown -- an N-body simulator that flies real missions against JPL
Horizons ephemerides.

Quickstart:

    import reflown

    scenario = reflown.load_scenario("chandrayaan2")
    results, collision = reflown.verify(scenario)
    for result in results:
        print(result.milestone.name, "ok" if result.within_tolerance else "missed")

The scenario files and the Horizons ground-truth caches ship with the
package, so this works from any directory. A scenario object carries run
state (manoeuvres latch their ignition); load a fresh one per run.
"""

__version__ = "0.1.0"

__all__ = ["available_scenarios", "load_scenario", "verify", "__version__"]


def load_scenario(scenario, history_length=None):
    """Loads a bundled scenario by key ("chandrayaan2") or any scenario
    JSON by path."""
    import os

    from reflown import scenario as _scenario

    name = str(scenario)
    if os.path.sep in name or name.endswith(".json"):
        return _scenario.load_scenario(name, history_length)
    return _scenario.load_named_scenario(name, history_length)


def verify(scenario, time_step=None):
    """Runs the scenario and evaluates its milestones.

    Returns ``(results, collision)``: one result per milestone, and the
    first body interpenetration or None.
    """
    from reflown.verification import verify_scenario

    return verify_scenario(scenario, time_step)


def available_scenarios():
    """Names of the bundled scenarios."""
    from reflown import scenario as _scenario

    return _scenario.available_scenarios()
