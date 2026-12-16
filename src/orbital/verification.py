"""Layer 2 of the verification: mission scenarios against historical milestones.

Unlike the kernel verification in `tests/test_kernel_verification.py`, this
layer does not measure the integration method but the model as a whole:
initial states, burn profile and physics together. A missed milestone
therefore says nothing, by itself, about the correctness of the kernel.

Milestones carry a status for that reason:
  verified     -- the model is expected to hit the point; deviation is a failure.
  aspirational -- historically documented target the model cannot currently
                  reach. Reported, but not counted as a failure.

Usage:  python verification.py [scenario]
"""

import math
import sys

import numpy as np

from orbital.physics.elements import elements_from_state
from orbital.scenario import available_scenarios, load_named_scenario


class MilestoneResult:
    """What actually came out at a milestone."""

    def __init__(self, milestone, actual_distance, reached=True):
        self.milestone = milestone
        self.actual_distance = actual_distance
        # False when the run was aborted earlier -- then the measured
        # distance is only the last valid state, not a result.
        self.reached = reached

    @property
    def error(self):
        return abs(self.actual_distance - self.milestone.expected_distance)

    @property
    def within_tolerance(self):
        return self.reached and self.error <= self.milestone.tolerance

    @property
    def is_failure(self):
        """Only a missed 'verified' milestone counts as a failure."""
        return self.milestone.status == "verified" and not self.within_tolerance


class Collision:
    """Two bodies have come closer than the sum of their radii.

    The simulation has no collision response -- the bodies simply fly on
    and are accelerated to unphysical velocities at the 1/r^2 singularity.
    Everything after that moment is worthless, so the case must be reported
    rather than integrated through.
    """

    def __init__(self, time, name_a, name_b, distance):
        self.time = time
        self.name_a = name_a
        self.name_b = name_b
        self.distance = distance

    def __repr__(self):
        return (
            f"<Collision {self.name_a}/{self.name_b} at t={self.time:.0f}s, "
            f"distance {self.distance:.0f} m>"
        )


def find_collision(bodies, time):
    """First pair of interpenetrating bodies in the current state, else None."""
    positions = np.array([body.getLatestState().vec_location for body in bodies])
    radii = np.array([body.radius for body in bodies])

    for i in range(len(bodies)):
        for j in range(i + 1, len(bodies)):
            distance = float(np.linalg.norm(positions[j] - positions[i]))
            if distance < radii[i] + radii[j]:
                return Collision(time, bodies[i].name, bodies[j].name, distance)
    return None


def _distance_between(scenario_bodies, name_a, name_b):
    by_name = {body.name: body for body in scenario_bodies}
    return float(
        np.linalg.norm(
            by_name[name_a].getLatestState().vec_location
            - by_name[name_b].getLatestState().vec_location
        )
    )


def verify_scenario(scenario, time_step=None, integrator=None):
    """Runs the scenario and evaluates every milestone."""
    if not scenario.milestones:
        return []

    time_step = time_step or scenario.time_step
    if integrator is None:
        from orbital.rust_integration import RustAcceleratedIntegrator

        integrator = RustAcceleratedIntegrator(use_rust=True)

    # Work through the milestones in order, so a single run suffices
    pending = sorted(scenario.milestones, key=lambda m: m.time)
    results = []
    collision = None

    simulation_time = 0.0
    for milestone in pending:
        while simulation_time < milestone.time and collision is None:
            integrator.calculate_states_batch(
                scenario.bodies, time_step, simulation_time
            )
            simulation_time += time_step
            collision = find_collision(scenario.bodies, simulation_time)

        results.append(
            MilestoneResult(
                milestone,
                _distance_between(
                    scenario.bodies, milestone.body, milestone.relative_to
                ),
                reached=collision is None,
            )
        )

    return results, collision


def format_report(scenario, results, collision=None):
    """Builds a readable report of a verification run."""
    lines = [
        f"Scenario: {scenario.name}",
        "=" * 70,
    ]
    if scenario.description:
        lines += ["", scenario.description]

    if collision is not None:
        lines += [
            "",
            "ABORTED: bodies interpenetrate",
            "-" * 70,
            f"  {collision.name_a} and {collision.name_b} at t={collision.time:,.0f}s"
            f" ({collision.time / 86400:.2f} days), distance {collision.distance / 1e3:,.1f} km.",
            "  The simulation has no collision response. All values after",
            "  this moment are unphysical and are not evaluated.",
        ]

    lines += ["", "Milestones", "-" * 70]
    for result in results:
        milestone = result.milestone
        if not result.reached:
            mark = "n/a"
        elif milestone.status == "verified":
            mark = "OK" if result.within_tolerance else "FAIL"
        else:
            mark = "OK" if result.within_tolerance else "open"

        lines.append(
            f"[{mark:6}] {milestone.name}  ({milestone.date or f't={milestone.time:.0f}s'})"
        )
        lines.append(
            f"           expected {milestone.expected_distance / 1e3:14,.1f} km"
            f"  +/- {milestone.tolerance / 1e3:,.1f} km"
        )
        if result.reached:
            lines.append(
                f"           measured {result.actual_distance / 1e3:14,.1f} km"
                f"  deviation {result.error / 1e3:,.1f} km"
            )
        else:
            lines.append("           not evaluated -- run aborted earlier")
        if milestone.status == "aspirational":
            lines.append(
                "           Status: historical target, not reachable by the model"
            )
        if milestone.note:
            lines.append(f"           {milestone.note}")
        lines.append("")

    if scenario.limitations:
        lines += ["Known limitations of the model", "-" * 70]
        for limitation in scenario.limitations:
            lines.append(f"  * {limitation}")
        lines.append("")

    failures = [result for result in results if result.is_failure]
    if collision is not None:
        lines.append("RESULT: run aborted because bodies interpenetrate")
    elif failures:
        lines.append(f"RESULT: {len(failures)} of {len(results)} milestones missed")
    else:
        verified = sum(1 for r in results if r.milestone.status == "verified")
        lines.append(
            f"RESULT: all {verified} checkable milestones met "
            f"({len(results) - verified} recorded as historical targets)"
        )

    return "\n".join(lines)


class TrackingSample:
    """One comparison point between the simulation and the real trajectory."""

    def __init__(self, elapsed, date, position_error, simulated, actual):
        self.elapsed = elapsed
        self.date = date
        self.position_error = position_error
        self.simulated = simulated
        self.actual = actual

    @property
    def apoapsis_error(self):
        if math.isinf(self.actual.apoapsis) or math.isinf(self.simulated.apoapsis):
            return math.inf
        return abs(self.simulated.apoapsis - self.actual.apoapsis)

    @property
    def periapsis_error(self):
        return abs(self.simulated.periapsis - self.actual.periapsis)


def track_against_truth(
    scenario,
    truth_records,
    body_name,
    center_name,
    center_mu,
    time_step=None,
    integrator=None,
):
    """Compares a run with the actually flown trajectory.

    The reference comes from JPL Horizons and is given relative to
    `center_name`. Two things are compared: the distance between the
    positions, and the orbital elements. The latter are more meaningful as
    soon as the trajectories shift in time -- two identical orbits traversed
    merely out of phase show a huge position gap with identical elements.
    """
    time_step = time_step or scenario.time_step
    if integrator is None:
        from orbital.rust_integration import RustAcceleratedIntegrator

        integrator = RustAcceleratedIntegrator(use_rust=True)

    body = scenario.body(body_name)
    center = scenario.body(center_name)
    epoch_jd = truth_records[0]["jd"]

    samples = []
    simulation_time = 0.0
    for record in truth_records:
        target = (record["jd"] - epoch_jd) * 86400.0
        while simulation_time < target:
            integrator.calculate_states_batch(
                scenario.bodies, time_step, simulation_time
            )
            simulation_time += time_step

        relative_location = (
            body.getLatestState().vec_location - center.getLatestState().vec_location
        )
        relative_velocity = (
            body.getLatestState().vec_velocity - center.getLatestState().vec_velocity
        )

        actual_location = np.array(record["location"])
        samples.append(
            TrackingSample(
                elapsed=target,
                date=record["date"][:17],
                position_error=float(
                    np.linalg.norm(relative_location - actual_location)
                ),
                simulated=elements_from_state(
                    relative_location, relative_velocity, center_mu
                ),
                actual=elements_from_state(
                    actual_location, record["velocity"], center_mu
                ),
            )
        )

    return samples


def format_tracking_report(samples, maneuver_times=()):
    """Report on the agreement with the actually flown trajectory."""
    lines = [
        "Comparison with the actually flown trajectory (JPL Horizons)",
        "=" * 78,
        "",
        f"{'Date':<18}{'elapsed':>12}{'pos. error':>14}"
        f"{'perigee sim/real':>22}{'apogee sim/real':>24}",
        "-" * 90,
    ]

    first_burn = min(maneuver_times) if maneuver_times else None
    marked_burn = False

    for sample in samples:
        if first_burn is not None and not marked_burn and sample.elapsed >= first_burn:
            lines.append(
                f"{'':>18}--- manoeuvres act from here on "
                f"(first at t={first_burn / 86400:.2f} d) ---"
            )
            marked_burn = True

        apoapsis = (
            f"{sample.simulated.apoapsis / 1e3:>10.0f}/"
            f"{sample.actual.apoapsis / 1e3:<10.0f}"
            if not math.isinf(sample.actual.apoapsis)
            else f"{'hyperbolic':>21}"
        )
        lines.append(
            f"{sample.date:<18}{sample.elapsed / 86400:>10.2f} d"
            f"{sample.position_error / 1e3:>12.0f} km"
            f"{sample.simulated.periapsis / 1e3:>11.0f}/"
            f"{sample.actual.periapsis / 1e3:<10.0f}"
            f"{apoapsis:>24}"
        )

    ballistic = [s for s in samples if first_burn is None or s.elapsed < first_burn]
    if ballistic:
        worst = max(s.position_error for s in ballistic)
        lines += [
            "",
            f"Purely ballistic phase ({len(ballistic)} comparison points up to the "
            f"first manoeuvre):",
            f"  largest position error {worst / 1e3:.1f} km after "
            f"{ballistic[-1].elapsed / 86400:.2f} days",
        ]

    return "\n".join(lines)


def main(argv):
    scenario_name = argv[1] if len(argv) > 1 else None
    if scenario_name is None:
        names = available_scenarios()
        if not names:
            print("No scenarios found.")
            return 1
        scenario_name = names[0]

    scenario = load_named_scenario(scenario_name)
    results, collision = verify_scenario(scenario)
    print(format_report(scenario, results, collision))

    _print_tracking_if_available(scenario_name)

    if collision is not None:
        return 1
    return 1 if any(result.is_failure for result in results) else 0


def _print_tracking_if_available(scenario_name):
    """Appends the comparison with the real trajectory when reference data exist.

    Which cache holds the reference, which body it tracks and which body it is
    given relative to all come from the scenario's `reference` block -- the
    mission is data, not a special case in here.
    """
    from orbital.horizons import HorizonsError, load_cache

    scenario = load_named_scenario(scenario_name)
    reference = scenario.reference
    if reference is None:
        return

    trajectory = reference.cache("trajectory")
    if trajectory is None:
        return

    try:
        truth = load_cache(trajectory.name)
    except HorizonsError:
        return

    spacecraft = scenario.spacecraft()
    center = scenario.body(reference.tracking_center)
    samples = track_against_truth(
        scenario, truth["records"], spacecraft.name, center.name, center.mu
    )
    # Read after the run: a triggered manoeuvre has no time_start, its
    # ignition time is only known once the run has fired it.
    maneuver_times = [
        maneuver.activated_at
        for maneuver in spacecraft.list_maneuvers
        if maneuver.activated_at is not None
    ]

    print()
    print(format_tracking_report(samples[:: reference.tracking_stride], maneuver_times))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
