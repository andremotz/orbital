"""Derives a mission's burn profile from its actually flown trajectory.

Between two manoeuvres a spacecraft moves purely ballistically -- it follows
gravity alone. So if you propagate from one real state with our own kernel
and compare against the next real state, the deviation stays small as long
as no engine was firing. Where it jumps up, a manoeuvre took place, and the
difference of the velocities is its delta-v.

This is more robust than adopting burn times from press releases: the
manoeuvres are recovered from the very trajectory the model is later
verified against.

Usage:  python detect_maneuvers.py [--step 30m] [--threshold 5]
"""

import argparse
import sys

import numpy as np

from orbital.constants import CONST_GRAVITY, GM_EARTH, GM_MOON, GM_SUN
from orbital.horizons import (
    GEOCENTER,
    SOLAR_SYSTEM_BARYCENTER,
    fetch_vectors,
    save_cache,
)
from orbital.models.massive_object import MassiveObject
from orbital.models.oblateness import Oblateness
from orbital.models.state import State
from orbital.physics.integrator import step as integrate

# Gravitational parameters and radii of the accompanying bodies. GM instead
# of mass -- in this computation the difference is decisive, see constants.
SYSTEM_BODIES = [
    ("Sun", GM_SUN, 6.96342e8),
    ("Earth", GM_EARTH, 6.371e6),
    ("Moon", GM_MOON, 1.737e6),
]

# Only the Earth is treated as oblate: in the near-Earth part of the mission
# its oblateness is the strongest perturbation of all.
OBLATE_BODIES = {"Earth": Oblateness.earth}
DEFAULT_PROBE_MASS = 3850.0
PROBE_RADIUS = 10.0

LAUNCH = "2019-07-22 09:35"
MISSION_END = "2019-09-07 00:00"


def fetch_system(probe, start_time, stop_time, step_size, timeout=60):
    """Fetches the states of all bodies on the same grid.

    The celestial bodies are given relative to the solar system barycentre,
    the spacecraft geocentrically. The reason lies in the ephemerides:
    Horizons computes geocentric spacecraft coordinates with the Earth
    ephemeris from the mission kernel, but the chain to the barycentre via
    DE441. For Chandrayaan-2 the two paths differ by a constant 116 km --
    enough to render a perigee passage useless. The geocentric figure is the
    reliable one, because the orbit solution was determined in that frame.
    """
    series = {}
    for name, _, _ in SYSTEM_BODIES:
        print(f"  fetching {name} ...", flush=True)
        series[name] = fetch_vectors(
            name,
            start_time,
            stop_time,
            step_size,
            center=SOLAR_SYSTEM_BARYCENTER,
            timeout=timeout,
        )

    print(f"  fetching {probe} (geocentric) ...", flush=True)
    series[probe] = fetch_vectors(
        probe, start_time, stop_time, step_size, center=GEOCENTER, timeout=timeout
    )

    lengths = {name: len(records) for name, records in series.items()}
    if len(set(lengths.values())) != 1:
        raise SystemExit(f"Unequal record counts per body: {lengths}")

    return series


def build_system(
    series, probe, index, use_oblateness=True, probe_mass=DEFAULT_PROBE_MASS
):
    """Builds the bodies from the real states at sample point `index`."""
    bodies = []
    for name, mu, radius in SYSTEM_BODIES:
        record = series[name][index]
        factory = OBLATE_BODIES.get(name) if use_oblateness else None
        bodies.append(
            MassiveObject(
                State(np.array(record["velocity"]), np.array(record["location"])),
                mu / CONST_GRAVITY,
                radius,
                (255, 255, 255),
                name,
                True,
                [],
                oblateness=factory() if factory else None,
                mu=mu,
            )
        )

    # Lift the geocentric probe state onto the same frame as the bodies
    earth = series["Earth"][index]
    record = series[probe][index]
    bodies.append(
        MassiveObject(
            State(
                np.array(record["velocity"]) + np.array(earth["velocity"]),
                np.array(record["location"]) + np.array(earth["location"]),
            ),
            probe_mass,
            PROBE_RADIUS,
            (255, 128, 0),
            probe,
            False,
            [],
        )
    )
    return bodies


def probe_state_in_system(series, probe, index):
    """Real probe state in the simulation's frame of reference."""
    earth = series["Earth"][index]
    record = series[probe][index]
    return (
        np.array(record["location"]) + np.array(earth["location"]),
        np.array(record["velocity"]) + np.array(earth["velocity"]),
    )


def propagate(bodies, duration, time_step=60.0):
    """Propagates the system ballistically by `duration` seconds."""
    elapsed = 0.0
    while elapsed < duration:
        current_step = min(time_step, duration - elapsed)
        integrate(bodies, current_step, elapsed)
        elapsed += current_step
    return bodies[-1].getLatestState()


def residual_delta_v(
    series, probe, index, time_step=60.0, probe_mass=DEFAULT_PROBE_MASS
):
    """Unexplained velocity change over an interval, in m/s."""
    start_record = series[probe][index]
    end_record = series[probe][index + 1]

    duration = (end_record["jd"] - start_record["jd"]) * 86400.0
    predicted = propagate(
        build_system(series, probe, index, probe_mass=probe_mass), duration, time_step
    )

    _, actual_velocity = probe_state_in_system(series, probe, index + 1)
    return (
        float(np.linalg.norm(actual_velocity - predicted.vec_velocity)),
        actual_velocity - predicted.vec_velocity,
        duration,
    )


def detect(series, probe, threshold, time_step=60.0, probe_mass=DEFAULT_PROBE_MASS):
    """Finds all intervals whose residual deviation exceeds the threshold."""
    residuals = []
    count = len(series[probe]) - 1

    for index in range(count):
        magnitude, vector, duration = residual_delta_v(
            series, probe, index, time_step, probe_mass=probe_mass
        )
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
    parser.add_argument("--probe", default="Chandrayaan-2")
    parser.add_argument("--start", default=LAUNCH)
    parser.add_argument("--stop", default=MISSION_END)
    parser.add_argument("--step", default="30m", help="Sampling step of the ephemeris")
    parser.add_argument(
        "--threshold",
        type=float,
        default=5.0,
        help="Delta-v threshold in m/s above which a burn counts",
    )
    parser.add_argument(
        "--time-step",
        type=float,
        default=60.0,
        help="Integration step size in seconds",
    )
    parser.add_argument(
        "--mass",
        type=float,
        default=DEFAULT_PROBE_MASS,
        help="Mass of the spacecraft in kg",
    )
    parser.add_argument("--cache", default="chandrayaan2_maneuvers")
    args = parser.parse_args(argv)

    payload = run_detection(
        args.probe,
        args.start,
        args.stop,
        args.step,
        threshold=args.threshold,
        time_step=args.time_step,
        probe_mass=args.mass,
    )

    save_cache(args.cache, payload)
    print(f"\nResult stored in cache: {args.cache}")
    return 0


def run_detection(
    probe,
    start,
    stop,
    step,
    threshold=5.0,
    time_step=60.0,
    probe_mass=DEFAULT_PROBE_MASS,
    timeout=60,
):
    """Fetches the ephemerides and derives the burn profile from them.

    Returns the payload of a manoeuvre cache. Separated from `main` so the
    fetch command can rebuild that cache without going through argparse.
    """
    print(f"Fetching ephemerides {start} .. {stop} on grid {step}")
    series = fetch_system(probe, start, stop, step, timeout=timeout)
    print(f"  {len(series[probe])} sample points per body\n")

    print("Comparing ballistic computation with the real trajectory ...")
    residuals = detect(series, probe, threshold, time_step, probe_mass=probe_mass)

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
        "probe": probe,
        "start": start,
        "stop": stop,
        "step": step,
        "threshold": threshold,
        "quiet_residual_median": float(np.median(quiet)),
        "quiet_residual_max": float(max(quiet)),
        "maneuvers": maneuvers,
    }


if __name__ == "__main__":
    sys.exit(main())
