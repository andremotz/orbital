"""Exports verified simulation runs as JSON for the web demo (ADR-0017).

The demo page (docs/demo/) is a replay viewer: it animates the state
history this script records, next to the Horizons ground truth, and does
not simulate anything itself. Regenerate after any physics change:

    python tools/make_web_demo.py           # both missions
    python tools/make_web_demo.py artemis2  # one mission

Everything is written geocentric (Earth at the origin), in km, in the
ecliptic J2000 frame -- the same frame the committed figures use.
"""

import argparse
import datetime
import json
import os
import sys

from orbital.horizons import load_cache
from orbital.rust_integration import RustAcceleratedIntegrator
from orbital.scenario import SCENARIO_DIR, load_named_scenario

# Simulated span per mission: through the last milestone, with margin to
# show what happens after (a few lunar orbits, the start of re-entry).
MISSIONS = {
    "chandrayaan2": {"duration_days": 32.0},
    "artemis2": {"duration_days": 9.0},
}

SAMPLE_SECONDS = 1800.0  # one stored sample per half hour


def _spacecraft(scenario):
    for body in scenario.bodies:
        if body.list_maneuvers:
            return body
    raise ValueError(f"Scenario {scenario.name!r} has no body with manoeuvres")


def _km(vector):
    return [round(component / 1000.0, 1) for component in vector]


def export_mission(key, outdir):
    scenario = load_named_scenario(key)
    spacecraft = _spacecraft(scenario)
    earth = scenario.body("Earth")
    moon = scenario.body("Moon")

    time_step = scenario.time_step
    stride = max(1, int(round(SAMPLE_SECONDS / time_step)))
    total_steps = int(round(MISSIONS[key]["duration_days"] * 86400.0 / time_step))

    integrator = RustAcceleratedIntegrator(use_rust=True)

    def relative(body):
        return body.getLatestState().vec_location - earth.getLatestState().vec_location

    craft_track = [_km(relative(spacecraft))]
    moon_track = [_km(relative(moon))]
    times_days = [0.0]

    simulation_time = 0.0
    for step in range(1, total_steps + 1):
        integrator.calculate_states_batch(scenario.bodies, time_step, simulation_time)
        simulation_time += time_step
        if step % stride == 0:
            craft_track.append(_km(relative(spacecraft)))
            moon_track.append(_km(relative(moon)))
            times_days.append(round(simulation_time / 86400.0, 5))

    # Burn names come from the scenario file's notes; the objects carry the
    # ignition time and the delta-v that was solved at ignition.
    with open(os.path.join(SCENARIO_DIR, f"{key}.json"), encoding="utf-8") as handle:
        raw_maneuvers = json.load(handle).get("maneuvers", [])
    burns = []
    for index, maneuver in enumerate(spacecraft.list_maneuvers):
        ignition = (
            maneuver.activated_at
            if maneuver.activated_at is not None
            else maneuver.time_start
        )
        if ignition is None or ignition > simulation_time:
            continue
        note = ""
        if index < len(raw_maneuvers):
            note = (raw_maneuvers[index].get("note") or "").split(".")[0]
        delta_v = (
            maneuver.resolved_delta_v
            if maneuver.resolved_delta_v is not None
            else maneuver.delta_v
        )
        burns.append(
            {
                "t_days": round(ignition / 86400.0, 5),
                "name": note or f"burn {index + 1}",
                "delta_v": round(delta_v, 1) if delta_v is not None else None,
            }
        )

    truth = load_cache(f"{key}_truth")
    epoch_jd = truth["records"][0]["jd"]
    truth_days = []
    truth_track = []
    for record in truth["records"]:
        t_days = (record["jd"] - epoch_jd) * 86400.0 / 86400.0
        if t_days > MISSIONS[key]["duration_days"]:
            break
        truth_days.append(round(t_days, 5))
        truth_track.append(_km(record["location"]))

    payload = {
        "scenario": scenario.name,
        "key": key,
        "label": "Replay of a recorded simulation run, not a live simulation",
        "generated": datetime.date.today().isoformat(),
        "epoch": scenario.epoch,
        "frame": "Earth-centred, ecliptic J2000, km",
        "sample_seconds": SAMPLE_SECONDS * stride / stride,
        "times_days": times_days,
        "moon_track": moon_track,
        "spacecraft": {"name": spacecraft.name, "track": craft_track},
        "truth": {
            "source": truth.get("source", "JPL Horizons"),
            "times_days": truth_days,
            "track": truth_track,
        },
        "burns": burns,
        "earth_radius_km": round(earth.radius / 1000.0, 1),
        "moon_radius_km": round(moon.radius / 1000.0, 1),
    }

    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, f"{key}.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, separators=(",", ":"))
    size_kb = os.path.getsize(path) / 1024.0
    print(f"{path}  ({size_kb:.0f} kB, {len(times_days)} samples, {len(burns)} burns)")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mission", nargs="*", default=list(MISSIONS))
    parser.add_argument(
        "--outdir",
        default=os.path.join("docs", "demo", "data"),
        help="default: docs/demo/data",
    )
    args = parser.parse_args(argv)
    for key in args.mission:
        if key not in MISSIONS:
            parser.error(f"unknown mission {key!r}; known: {', '.join(MISSIONS)}")
        export_mission(key, args.outdir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
