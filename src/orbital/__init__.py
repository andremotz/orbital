"""orbital -- an N-body simulator that flies real missions against JPL
Horizons ephemerides.

Quickstart:

    from orbital.scenario import load_named_scenario
    from orbital.verification import verify_scenario

    scenario = load_named_scenario("chandrayaan2")
    results, collision = verify_scenario(scenario)

The scenario files and the Horizons caches ship with the package, so this
works from any directory.
"""

__version__ = "0.1.0"
