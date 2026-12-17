"""Searches for manoeuvre targets with which a mission hits its destination.

Adopting a target apogee from the flown trajectory is not enough to reach the
Moon. For one thing, a manoeuvre burns over a finite duration and therefore
falls short of the computation for an instantaneous impulse; for another, the
orbital altitude is only half the task. The probe has to arrive *when the
Moon is there* -- apogee and phasing are two different things, and a model
that does not compute to the metre misses the second.

That is why the target is searched for rather than adopted: the apogee of the
trans-lunar injection is varied until the closest approach to the Moon is as
small as possible. This is the same thing mission planning does, just with
fewer parameters.

Which manoeuvre is searched, between which bounds, how far to propagate and
which body to approach all come from the scenario: the burn carries a
`search` block (docs/specs/scenario-format.md §4). Nothing here knows about a
particular mission.

Usage:
    <prog> target chandrayaan2            # search and show the result
    <prog> target chandrayaan2 --apply    # write it into the scenario
"""

import argparse
import json
import os
import sys

import numpy as np

from reflown.rust_integration import RustAcceleratedIntegrator
from reflown.scenario import SCENARIO_DIR, ScenarioError, load_named_scenario

# Beyond this distance a run counts as a miss. The value lies far above any
# lunar sphere of influence, so that the search still sees a gradient even
# from a bad starting point.
MISS_PENALTY = 1.0e9


def closest_approach(
    scenario_name, target_apoapsis, maneuver_index, until, time_step=60.0, chaser=None
):
    """Closest approach to `chaser` when the manoeuvre is given this target.

    The scenario is loaded fresh for every call -- manoeuvres remember their
    ignition time and the resolved delta-v, so a second run on the same
    objects would run with the values of the first.
    """
    scenario = load_named_scenario(scenario_name)
    integrator = RustAcceleratedIntegrator(use_rust=True)

    probe = scenario.spacecraft()
    target = scenario.body(
        chaser or _search_of(scenario, maneuver_index)["approach_to"]
    )
    probe.list_maneuvers[maneuver_index].target_apoapsis = float(target_apoapsis)

    # Disable the manoeuvres after the one being solved: they are designed
    # for an orbit that does not yet exist in this intermediate state, and
    # they would distort the search.
    for maneuver in probe.list_maneuvers[maneuver_index + 1 :]:
        maneuver.time_duration = 1e-9
        maneuver.delta_v = 0.0
        maneuver.force = None
        maneuver.target_apoapsis = None

    smallest = MISS_PENALTY
    moment = 0.0
    elapsed = 0.0
    while elapsed < until:
        integrator.calculate_states_batch(scenario.bodies, time_step, elapsed)
        elapsed += time_step

        separation = float(
            np.linalg.norm(
                probe.getLatestState().vec_location
                - target.getLatestState().vec_location
            )
        )
        if separation < smallest:
            smallest, moment = separation, elapsed

        if separation < target.radius:
            # Impact: it cannot get any closer, and continuing would be unphysical
            break

    return smallest, moment


def solve(
    scenario_name,
    maneuver_index,
    bounds,
    until,
    samples=13,
    tolerance=1.0e6,
    chaser=None,
):
    """Searches for the target apogee with the closest lunar approach.

    First a coarse grid, then a refinement around the best point. The grid is
    not convenience: the objective has several local minima, because every
    flyby past a different Moon position is one. A method that only runs
    downhill would get stuck in the first one it finds.
    """
    from scipy.optimize import minimize_scalar

    lower, upper = bounds
    grid = np.linspace(lower, upper, samples)

    print(
        f"  Grid over {samples} values from {lower / 1e3:,.0f} to "
        f"{upper / 1e3:,.0f} km:"
    )
    scores = []
    for value in grid:
        distance, moment = closest_approach(
            scenario_name, value, maneuver_index, until, chaser=chaser
        )
        scores.append(distance)
        print(
            f"    ra = {value / 1e3:>9,.0f} km  ->  {distance / 1e3:>10,.0f} km "
            f"at day {moment / 86400:5.2f}",
            flush=True,
        )

    best = int(np.argmin(scores))
    left = grid[max(0, best - 1)]
    right = grid[min(len(grid) - 1, best + 1)]
    print(
        f"  best grid cell: {grid[best] / 1e3:,.0f} km, refining in "
        f"[{left / 1e3:,.0f}, {right / 1e3:,.0f}] km"
    )

    result = minimize_scalar(
        lambda value: closest_approach(
            scenario_name, value, maneuver_index, until, chaser=chaser
        )[0],
        bracket=None,
        bounds=(left, right),
        method="bounded",
        options={"xatol": tolerance},
    )

    distance, moment = closest_approach(
        scenario_name, result.x, maneuver_index, until, chaser=chaser
    )
    return float(result.x), distance, moment


def _search_of(scenario, maneuver_index):
    """The search block of a manoeuvre, or a clear complaint that there is none."""
    maneuvers = scenario.spacecraft().list_maneuvers
    if not 0 <= maneuver_index < len(maneuvers):
        raise ScenarioError(
            f"Scenario {scenario.name!r} has {len(maneuvers)} manoeuvres, so "
            f"index {maneuver_index} does not exist"
        )

    search = maneuvers[maneuver_index].search
    if search is None:
        searched = [index for index, _ in scenario.searched_maneuvers()]
        raise ScenarioError(
            f"Manoeuvre {maneuver_index} of {scenario.name!r} carries no "
            f"'search' block. Searched manoeuvres: "
            f"{searched or 'none -- add bounds to the scenario'}"
        )
    return search


def _default_maneuver(scenario):
    """The one manoeuvre the scenario marks as searchable."""
    searched = scenario.searched_maneuvers()
    if len(searched) != 1:
        raise ScenarioError(
            f"Scenario {scenario.name!r} marks {len(searched)} manoeuvres with "
            f"a 'search' block; name one with --maneuver"
        )
    return searched[0][0]


def apply_to_scenario(scenario_name, maneuver_index, target_apoapsis, note):
    """Writes the target found into the scenario file."""
    path = os.path.join(SCENARIO_DIR, f"{scenario_name}.json")
    with open(path, encoding="utf-8") as handle:
        raw = json.load(handle)

    maneuver = raw["maneuvers"][maneuver_index]
    maneuver["target_apoapsis"] = round(float(target_apoapsis), 1)
    maneuver["target_source"] = note

    with open(path, "w", encoding="utf-8") as handle:
        json.dump(raw, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    print(f"  Target written to {path}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario")
    parser.add_argument(
        "--maneuver",
        type=int,
        help="Index of the manoeuvre to solve (default: the one the scenario marks)",
    )
    parser.add_argument("--lower", type=float, help="default: from the scenario")
    parser.add_argument("--upper", type=float, help="default: from the scenario")
    parser.add_argument(
        "--until",
        type=float,
        help="How far to propagate, in seconds (default: from the scenario)",
    )
    parser.add_argument(
        "--apply", action="store_true", help="Write the result into the scenario"
    )
    args = parser.parse_args(argv)

    scenario = load_named_scenario(args.scenario)
    index = args.maneuver if args.maneuver is not None else _default_maneuver(scenario)
    search = _search_of(scenario, index)
    lower = args.lower if args.lower is not None else search["lower"]
    upper = args.upper if args.upper is not None else search["upper"]
    until = args.until if args.until is not None else search["until"]
    chaser = search["approach_to"]

    print(f"Target search for {args.scenario}, manoeuvre {index}:")
    target, distance, moment = solve(
        args.scenario, index, (lower, upper), until, chaser=chaser
    )

    print()
    print(f"  Target apogee     {target / 1e3:,.0f} km")
    print(
        f"  Approach to {chaser}  {distance / 1e3:,.0f} km at day {moment / 86400:.2f}"
    )
    if search["hill_radius"] is not None:
        print(f"  {chaser} Hill radius  {search['hill_radius'] / 1e3:,.0f} km")

    if args.apply:
        apply_to_scenario(
            args.scenario,
            index,
            target,
            f"From a target search for the closest approach to the {chaser}, "
            f"not measured from the flown trajectory -- see targeting.py",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
