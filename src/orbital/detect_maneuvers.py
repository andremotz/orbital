"""Derives a mission's burn profile from its actually flown trajectory.

Between two manoeuvres a spacecraft moves purely ballistically -- it follows
gravity alone. So if you propagate from one real state with our own kernel
and compare against the next real state, the deviation stays small as long
as no engine was firing. Where it jumps up, a manoeuvre took place, and the
difference of the velocities is its delta-v.

This is more robust than adopting burn times from press releases: the
manoeuvres are recovered from the very trajectory the model is later
verified against.

Usage:  <prog> detect-burns <scenario> [--step 30m] [--threshold 5]

The mission comes from the scenario: which body is the spacecraft, which
Horizons object it is, over what span the reference exists, which bodies are
modelled and how heavy the spacecraft is. Nothing here is specific to one
mission.
"""

import argparse
import sys

import numpy as np

from orbital.horizons import (
    BODY_IDS,
    SOLAR_SYSTEM_BARYCENTER,
    HorizonsError,
    fetch_ephemeris,
    retrieved_at,
    save_cache,
)
from orbital.models.massive_object import MassiveObject
from orbital.models.state import State
from orbital.physics.integrator import step as integrate
from orbital.scenario import load_named_scenario


class MissionSystem:
    """Which bodies a detection run propagates, and how to fetch them.

    Built from a scenario, so the gravitational parameters, radii, oblateness
    and the spacecraft's mass are the same ones the mission is later flown
    with -- a detection against a different model than the verification would
    attribute model error to the engine.
    """

    def __init__(
        self, probe, probe_id, probe_mass, probe_radius, bodies, center, center_body
    ):
        self.probe = probe
        self.probe_id = probe_id
        self.probe_mass = probe_mass
        self.probe_radius = probe_radius
        # Each entry: (name, horizons_id, mu, mass, radius, oblateness)
        self.bodies = list(bodies)
        self.center = center
        # The body the spacecraft's states are given relative to; its state
        # is what lifts them into the frame the bodies are integrated in.
        self.center_body = center_body

    @classmethod
    def from_scenario(cls, scenario):
        reference = scenario.reference
        if reference is None:
            raise HorizonsError(
                f"Scenario {scenario.name!r} has no 'reference' block, so "
                f"there is nothing to detect burns from."
            )

        probe = scenario.spacecraft()
        bodies = []
        for body in scenario.bodies:
            if body is probe or not body.is_heavy:
                continue
            horizons_id = reference.body_ids.get(body.name, BODY_IDS.get(body.name))
            if horizons_id is None:
                raise HorizonsError(
                    f"No Horizons identifier for body {body.name!r}. Give one "
                    f"in the scenario's reference.body_ids."
                )
            bodies.append(
                (
                    body.name,
                    horizons_id,
                    body.mu,
                    body.mass,
                    body.radius,
                    body.oblateness,
                )
            )

        return cls(
            probe=probe.name,
            probe_id=reference.horizons_id,
            probe_mass=probe.mass,
            probe_radius=probe.radius,
            bodies=bodies,
            center=reference.center,
            center_body=reference.tracking_center,
        )


def fetch_system(system, start_time, stop_time, step_size, timeout=60):
    """Fetches the states of all bodies on the same grid.

    The celestial bodies are given relative to the solar system barycentre,
    the spacecraft geocentrically. The reason lies in the ephemerides:
    Horizons computes geocentric spacecraft coordinates with the Earth
    ephemeris from the mission kernel, but the chain to the barycentre via
    DE441. For Chandrayaan-2 the two paths differ by a constant 116 km --
    enough to render a perigee passage useless. The geocentric figure is the
    reliable one, because the orbit solution was determined in that frame.

    Returns the series per body and, alongside them, the queries that
    produced them, so the resulting cache can record its provenance like
    every other one (ADR-0018).
    """
    requests = [
        (name, horizons_id, SOLAR_SYSTEM_BARYCENTER)
        for name, horizons_id, *_ in system.bodies
    ]
    requests.append((system.probe, system.probe_id, system.center))

    series = {}
    queries = []
    for name, horizons_id, center in requests:
        print(f"  fetching {name} (centre {center}) ...", flush=True)
        records, metadata, parameters = fetch_ephemeris(
            horizons_id,
            start_time,
            stop_time,
            step_size,
            center=center,
            timeout=timeout,
        )
        series[name] = records
        queries.append({"body": name, "parameters": parameters, "response": metadata})

    lengths = {name: len(records) for name, records in series.items()}
    if len(set(lengths.values())) != 1:
        raise SystemExit(f"Unequal record counts per body: {lengths}")

    return series, queries


def build_system(system, series, index, use_oblateness=True):
    """Builds the bodies from the real states at sample point `index`."""
    bodies = []
    for name, _, mu, mass, radius, oblateness in system.bodies:
        record = series[name][index]
        bodies.append(
            MassiveObject(
                State(np.array(record["velocity"]), np.array(record["location"])),
                mass,
                radius,
                (255, 255, 255),
                name,
                True,
                [],
                oblateness=oblateness if use_oblateness else None,
                mu=mu,
            )
        )

    # Lift the probe state from its own centre onto the frame of the bodies
    center = series[system.center_body][index]
    record = series[system.probe][index]
    bodies.append(
        MassiveObject(
            State(
                np.array(record["velocity"]) + np.array(center["velocity"]),
                np.array(record["location"]) + np.array(center["location"]),
            ),
            system.probe_mass,
            system.probe_radius,
            (255, 128, 0),
            system.probe,
            False,
            [],
        )
    )
    return bodies


def probe_state_in_system(system, series, index):
    """Real probe state in the simulation's frame of reference."""
    center = series[system.center_body][index]
    record = series[system.probe][index]
    return (
        np.array(record["location"]) + np.array(center["location"]),
        np.array(record["velocity"]) + np.array(center["velocity"]),
    )


def propagate(bodies, duration, time_step=60.0):
    """Propagates the system ballistically by `duration` seconds."""
    elapsed = 0.0
    while elapsed < duration:
        current_step = min(time_step, duration - elapsed)
        integrate(bodies, current_step, elapsed)
        elapsed += current_step
    return bodies[-1].getLatestState()


def residual_delta_v(system, series, index, time_step=60.0):
    """Unexplained velocity change over an interval, in m/s."""
    start_record = series[system.probe][index]
    end_record = series[system.probe][index + 1]

    duration = (end_record["jd"] - start_record["jd"]) * 86400.0
    predicted = propagate(build_system(system, series, index), duration, time_step)

    _, actual_velocity = probe_state_in_system(system, series, index + 1)
    return (
        float(np.linalg.norm(actual_velocity - predicted.vec_velocity)),
        actual_velocity - predicted.vec_velocity,
        duration,
    )


def detect(system, series, threshold, time_step=60.0):
    """Finds all intervals whose residual deviation exceeds the threshold."""
    residuals = []
    probe = system.probe
    count = len(series[probe]) - 1

    for index in range(count):
        magnitude, vector, duration = residual_delta_v(system, series, index, time_step)
        residuals.append(
            {
                "index": index,
                "start": series[probe][index]["date"],
                "end": series[probe][index + 1]["date"],
                "jd_start": series[probe][index]["jd"],
                "duration": duration,
                "delta_v": magnitude,
                "delta_v_vector": vector.tolist(),
            }
        )
        if (index + 1) % 200 == 0:
            print(f"  {index + 1}/{count} intervals checked", flush=True)

    return residuals


def summarise(residuals, threshold, coherence=0.5):
    """Merges contiguous intervals above the threshold into manoeuvres.

    Not every spike is a manoeuvre. A single faulty data point in the
    ephemeris produces two consecutive deviations that cancel each other
    out: first the vehicle appears to accelerate, in the next interval to
    brake again. The trajectory continues smoothly all the while. A real
    manoeuvre, by contrast, changes the velocity permanently, so its
    contributions point in the same direction.

    `coherence` is the required ratio between the magnitude of the vector
    sum and the sum of the magnitudes. For a pair of outliers it is close
    to zero, for a directed burn close to one.
    """
    maneuvers = []
    current = None

    def close(entry):
        if entry is None:
            return
        vector_magnitude = float(np.linalg.norm(entry["delta_v_vector"]))
        entry["coherence"] = (
            vector_magnitude / entry["delta_v"] if entry["delta_v"] > 0 else 0.0
        )
        entry["delta_v"] = vector_magnitude
        maneuvers.append(entry)

    for entry in residuals:
        if entry["delta_v"] < threshold:
            close(current)
            current = None
            continue

        if current is None:
            current = dict(entry)
            current["intervals"] = 1
        else:
            # A manoeuvre can span several sample points
            current["end"] = entry["end"]
            current["duration"] += entry["duration"]
            current["delta_v"] += entry["delta_v"]
            current["delta_v_vector"] = (
                np.array(current["delta_v_vector"]) + np.array(entry["delta_v_vector"])
            ).tolist()
            current["intervals"] += 1

    close(current)

    kept = [m for m in maneuvers if m["coherence"] >= coherence]
    discarded = [m for m in maneuvers if m["coherence"] < coherence]
    for entry in discarded:
        print(
            f"  discarded: {entry['start'][:17]} -- contributions cancel out "
            f"(coherence {entry['coherence']:.2f}), probably a faulty "
            f"data point"
        )

    return kept


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", help="Scenario key, e.g. chandrayaan2")
    parser.add_argument(
        "--step", help="Sampling step of the ephemeris (default: from the scenario)"
    )
    parser.add_argument(
        "--threshold",
        type=float,
        help="Delta-v threshold in m/s above which a burn counts "
        "(default: from the scenario)",
    )
    parser.add_argument(
        "--time-step",
        type=float,
        default=60.0,
        help="Integration step size in seconds",
    )
    parser.add_argument("--start", help="default: from the scenario")
    parser.add_argument("--stop", help="default: from the scenario")
    parser.add_argument("--cache", help="default: the scenario's manoeuvre cache")
    args = parser.parse_args(argv)

    scenario = load_named_scenario(args.scenario)
    reference = scenario.reference
    if reference is None:
        print(
            f"Scenario {args.scenario!r} has no 'reference' block "
            f"(docs/specs/scenario-format.md).",
            file=sys.stderr,
        )
        return 2

    spec = reference.cache("maneuvers")
    step = args.step or (spec.step if spec else None)
    threshold = args.threshold
    if threshold is None:
        threshold = spec.threshold if spec and spec.threshold is not None else 5.0
    cache = args.cache or (spec.name if spec else f"{args.scenario}_maneuvers")
    if step is None:
        print(
            f"Scenario {args.scenario!r} declares no manoeuvre cache; give "
            f"--step explicitly.",
            file=sys.stderr,
        )
        return 2

    payload = run_detection(
        scenario,
        start=args.start or reference.start,
        stop=args.stop or reference.stop,
        step=step,
        threshold=threshold,
        time_step=args.time_step,
    )

    save_cache(cache, payload)
    print(f"\nResult stored in cache: {cache}")
    return 0


def run_detection(
    scenario, start, stop, step, threshold=5.0, time_step=60.0, timeout=60
):
    """Fetches the ephemerides and derives the burn profile from them.

    Returns the payload of a manoeuvre cache. Separated from `main` so the
    fetch command can rebuild that cache without going through argparse.
    """
    system = MissionSystem.from_scenario(scenario)

    print(f"Fetching ephemerides {start} .. {stop} on grid {step}")
    series, queries = fetch_system(system, start, stop, step, timeout=timeout)
    print(f"  {len(series[system.probe])} sample points per body\n")

    print("Comparing ballistic computation with the real trajectory ...")
    residuals = detect(system, series, threshold, time_step)

    quiet = [entry["delta_v"] for entry in residuals if entry["delta_v"] < threshold]
    print(
        f"\nResidual deviation without manoeuvres: median {np.median(quiet):.4f} m/s, "
        f"maximum {max(quiet):.4f} m/s"
    )

    maneuvers = summarise(residuals, threshold)
    print(f"\n{len(maneuvers)} manoeuvres above {threshold} m/s detected:\n")
    print(f"{'Start':<26} {'Duration':>9} {'Delta-v':>12}")
    print("-" * 50)
    for maneuver in maneuvers:
        print(
            f"{maneuver['start']:<26} {maneuver['duration']:>8.0f}s "
            f"{maneuver['delta_v']:>10.1f} m/s"
        )

    return {
        "probe": system.probe,
        "horizons_id": system.probe_id,
        "start": start,
        "stop": stop,
        "step": step,
        "threshold": threshold,
        "provenance": {
            "fetched_at": retrieved_at(),
            "derived_from": (
                "burn detection against the flown trajectory, see ADR-0008: "
                "the residual velocity change the model cannot explain over "
                "each sampling interval"
            ),
            "queries": queries,
        },
        "quiet_residual_median": float(np.median(quiet)),
        "quiet_residual_max": float(max(quiet)),
        "maneuvers": maneuvers,
    }


if __name__ == "__main__":
    sys.exit(main())
