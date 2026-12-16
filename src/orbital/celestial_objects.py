"""Access to the celestial bodies of the simulation.

The data no longer lives in the code but as a scenario under
`src/orbital/scenarios/`. This module level remains in place so that the existing
entry points can keep calling `get_massive_objects()` unchanged.
"""

from .scenario import available_scenarios, load_named_scenario

DEFAULT_SCENARIO = "chandrayaan2"


def get_massive_objects(scenario_name=DEFAULT_SCENARIO):
    """Creates and returns a list of all celestial bodies"""
    return load_named_scenario(scenario_name).bodies


def get_scenario(scenario_name=DEFAULT_SCENARIO):
    """Returns the complete scenario including manoeuvres and milestones"""
    return load_named_scenario(scenario_name)


__all__ = [
    "get_massive_objects",
    "get_scenario",
    "available_scenarios",
    "DEFAULT_SCENARIO",
]
