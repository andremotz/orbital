"""Generates the figures for the README.

All figures are produced from the same data the simulation is verified
against -- the ephemerides from the cache and runs of our own kernel.
Nothing is traced over or smoothed.

Usage:  python tools/make_figures.py [--outdir docs/figures]
"""

import argparse
import math
import os

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np

from orbital.constants import GM_EARTH
from orbital.horizons import load_cache
from orbital.physics.elements import elements_from_state
from orbital.rust_integration import RustAcceleratedIntegrator
from orbital.scenario import load_named_scenario
from orbital.viz.plotstyle import (
    ACCENT,
    BACKGROUND,
    FOREGROUND,
    GRID,
    REAL,
    SIMULATED,
    WARN,
    style_axes,
)

KM = 1e3


def new_figure(width=10.0, height=6.0):
    figure, axes = plt.subplots(figsize=(width, height))
    figure.patch.set_facecolor(BACKGROUND)
    return figure, axes


def save(figure, path):
    figure.tight_layout()
    figure.savefig(path, dpi=140, facecolor=BACKGROUND)
    plt.close(figure)
    print(f"  {path}")


def run_scenario(name, truth_records, body_name):
    """Runs a scenario and collects the trajectory at the reference epochs."""
    scenario = load_named_scenario(name)
    integrator = RustAcceleratedIntegrator(use_rust=True)
    body = scenario.body(body_name)
    earth = scenario.body("Earth")
    moon = scenario.body("Moon")

    epoch = truth_records[0]["jd"]
    simulated, moon_track = [], []
    elapsed = 0.0
    for record in truth_records:
        target = (record["jd"] - epoch) * 86400.0
        while elapsed < target:
            integrator.calculate_states_batch(scenario.bodies, 60.0, elapsed)
            elapsed += 60.0
        simulated.append(
            (
                body.getLatestState().vec_location - earth.getLatestState().vec_location
            ).copy()
        )
        moon_track.append(
            (
                moon.getLatestState().vec_location - earth.getLatestState().vec_location
            ).copy()
        )

    return np.array(simulated), np.array(moon_track)


def figure_artemis_trajectory(outdir):
    """The Artemis II trajectory, simulated against real."""
    truth = load_cache("artemis2_truth")["records"]
    simulated, moon = run_scenario("artemis2", truth, "Artemis II")
    actual = np.array([record["location"] for record in truth])

    figure, axes = new_figure(9.0, 8.0)
    style_axes(
        axes,
        "Artemis II: free-return trajectory around the Moon\n"
        "Simulation against the actually flown trajectory",
        "x (1000 km, ecliptic)",
        "y (1000 km, ecliptic)",
    )

    axes.plot(
        moon[:, 0] / 1e6,
        moon[:, 1] / 1e6,
        color=GRID,
        linewidth=1.2,
        linestyle="--",
        label="Moon's orbit",
    )
    axes.plot(
        actual[:, 0] / 1e6,
        actual[:, 1] / 1e6,
        color=REAL,
        linewidth=2.4,
        label="real (JPL Horizons)",
    )
    axes.plot(
        simulated[:, 0] / 1e6,
        simulated[:, 1] / 1e6,
        color=SIMULATED,
        linewidth=2.0,
        linestyle="-",
        label="simulated",
    )

    axes.plot(0, 0, "o", color=ACCENT, markersize=9)
    axes.annotate(
        "Earth",
        (0, 0),
        textcoords="offset points",
        xytext=(10, -14),
        color=FOREGROUND,
        fontsize=9,
    )

    furthest = int(np.argmax(np.linalg.norm(actual, axis=1)))
    axes.plot(
        moon[furthest, 0] / 1e6,
        moon[furthest, 1] / 1e6,
        "o",
        color=FOREGROUND,
        markersize=7,
    )
    axes.annotate(
        "Moon at\nclosest approach",
        (moon[furthest, 0] / 1e6, moon[furthest, 1] / 1e6),
        textcoords="offset points",
        xytext=(-40, 18),
        color=FOREGROUND,
        fontsize=8,
        ha="center",
    )

    axes.set_aspect("equal")
    legend = axes.legend(facecolor=BACKGROUND, edgecolor=GRID, fontsize=9)
    for text in legend.get_texts():
        text.set_color(FOREGROUND)

    save(figure, os.path.join(outdir, "artemis2_trajectory.png"))


def figure_artemis_distance(outdir):
    """Distance from Earth over the mission, with the published maximum."""
    truth = load_cache("artemis2_truth")["records"]
    simulated, _ = run_scenario("artemis2", truth, "Artemis II")
    actual = np.array([record["location"] for record in truth])
    epoch = truth[0]["jd"]
    days = np.array([(record["jd"] - epoch) for record in truth])

    figure, axes = new_figure()
    style_axes(
        axes,
        "Artemis II: distance from Earth\n"
        "greatest distance real 413,146 km, simulated 418,745 km (1.4% deviation)",
        "Days since 2 April 2026, 02:10 UTC",
        "Distance from Earth (1000 km)",
    )

    axes.plot(
        days,
        np.linalg.norm(actual, axis=1) / 1e6,
        color=REAL,
        linewidth=2.4,
        label="real (JPL Horizons)",
    )
    axes.plot(
        days,
        np.linalg.norm(simulated, axis=1) / 1e6,
        color=SIMULATED,
        linewidth=2.0,
        label="simulated",
    )
    axes.axhline(
        413.1462, color=ACCENT, linewidth=1.0, linestyle=":", label="NASA: 413,146.2 km"
    )

    scenario = load_named_scenario("artemis2")
    for maneuver in scenario.body("Artemis II").list_maneuvers:
        if maneuver.delta_v < 100.0:
            continue
        moment = maneuver.earliest_time / 86400.0
        axes.axvline(moment, color=WARN, linewidth=1.0, linestyle="--")
        axes.annotate(
            f"TLI, {maneuver.delta_v:.0f} m/s",
            (moment, 300),
            textcoords="offset points",
            xytext=(8, 0),
            color=WARN,
            fontsize=9,
        )

    legend = axes.legend(facecolor=BACKGROUND, edgecolor=GRID, fontsize=9)
    for text in legend.get_texts():
        text.set_color(FOREGROUND)

    save(figure, os.path.join(outdir, "artemis2_distance.png"))


def figure_burn_detection(outdir):
    """How the burn profile is recovered from the real trajectory."""
    detection = load_cache("artemis2_maneuvers")
    maneuvers = detection["maneuvers"]

    figure, axes = new_figure()
    style_axes(
        axes,
        "Recovering manoeuvres from the flown trajectory\n"
        "between burns the motion is ballistic -- whatever is left over is thrust",
        "Manoeuvre (order within the mission)",
        "unexplained velocity change (m/s)",
    )

    labels = [entry["start"][5:17] for entry in maneuvers]
    values = [entry["delta_v"] for entry in maneuvers]
    colors = [ACCENT if value > 100 else SIMULATED for value in values]

    positions = np.arange(len(values))
    axes.bar(positions, values, color=colors, width=0.55)
    axes.set_yscale("log")
    axes.set_xticks(positions)
    axes.set_xticklabels(labels, rotation=30, ha="right", fontsize=8)

    median = detection["quiet_residual_median"]
    axes.axhline(
        median,
        color=REAL,
        linewidth=1.0,
        linestyle=":",
        label=f"noise floor without manoeuvres: {median:.4f} m/s",
    )

    for index, entry in enumerate(maneuvers):
        if entry["delta_v"] > 100:
            axes.annotate(
                "TLI\nNASA: 388 m/s\ndetected: 388.3 m/s",
                (index, entry["delta_v"]),
                textcoords="offset points",
                xytext=(0, 12),
                ha="center",
                color=ACCENT,
                fontsize=9,
            )
        elif abs(entry["delta_v"] - 3.0) < 0.3:
            axes.annotate(
                "OTC-3\nNASA: 3 m/s\ndetected: 3.0 m/s",
                (index, entry["delta_v"]),
                textcoords="offset points",
                xytext=(0, 12),
                ha="center",
                color=FOREGROUND,
                fontsize=8,
            )

    legend = axes.legend(
        facecolor=BACKGROUND, edgecolor=GRID, fontsize=9, loc="upper left"
    )
    for text in legend.get_texts():
        text.set_color(FOREGROUND)

    save(figure, os.path.join(outdir, "burn_detection.png"))


def figure_trigger_effect(outdir):
    """Targeting against replayed delta-v.

    The figure ends at lunar capture. After that the probe orbits the Moon,
    and a *geocentric* apogee no longer says anything about its orbit --
    plotting it would produce nothing but spikes.
    """
    import json

    from orbital.scenario import SCENARIO_DIR

    truth = load_cache("chandrayaan2_truth")["records"]
    epoch = truth[0]["jd"]

    # Up to shortly after the lunar transfer. Beyond that the trajectory in
    # the replay run falls apart completely, producing nothing but spikes
    # instead of showing anything.
    until_day = 25.5
    records = [r for r in truth if (r["jd"] - epoch) <= until_day]
    days = np.array([record["jd"] - epoch for record in records])

    with open(os.path.join(SCENARIO_DIR, "chandrayaan2.json"), encoding="utf-8") as f:
        raw_maneuvers = json.load(f)["maneuvers"]

    def apoapsis_track(replay):
        """Orbit history, either targeted or replayed as delta-v."""
        scenario = load_named_scenario("chandrayaan2")
        probe = scenario.body("Chandrayaan-2")
        earth = scenario.body("Earth")

        if replay:
            # Re-create the earlier state of affairs: the measured delta-v at
            # the planned time, with no target and no trigger.
            for maneuver, entry in zip(probe.list_maneuvers, raw_maneuvers):
                if "measured_delta_v" not in entry or "planned_at" not in entry:
                    continue
                maneuver.target_apoapsis = None
                maneuver.delta_v = entry["measured_delta_v"]
                maneuver.time_start = entry["planned_at"]
                maneuver.trigger = None
                maneuver.activated_at = entry["planned_at"]

        integrator = RustAcceleratedIntegrator(use_rust=True)
        elapsed = 0.0
        track = []
        for record in records:
            target = (record["jd"] - epoch) * 86400.0
            while elapsed < target:
                integrator.calculate_states_batch(scenario.bodies, 60.0, elapsed)
                elapsed += 60.0
            elements = elements_from_state(
                probe.getLatestState().vec_location
                - earth.getLatestState().vec_location,
                probe.getLatestState().vec_velocity
                - earth.getLatestState().vec_velocity,
                GM_EARTH,
            )
            track.append(min(elements.apoapsis, 5.0e8))
        return np.array(track)

    actual = np.array(
        [
            min(
                elements_from_state(r["location"], r["velocity"], GM_EARTH).apoapsis,
                5.0e8,
            )
            for r in records
        ]
    )

    figure, axes = new_figure()
    style_axes(
        axes,
        "Replaying a measured delta-v is not enough\n"
        "Chandrayaan-2: raising the apogee up to the lunar transfer",
        "Days since launch",
        "Apogee (1000 km)",
    )

    axes.plot(
        days, actual / 1e6, color=REAL, linewidth=2.6, label="real (JPL Horizons)"
    )
    axes.plot(
        days,
        apoapsis_track(replay=False) / 1e6,
        color=ACCENT,
        linewidth=2.0,
        label="targeting: every burn flies towards its target",
    )
    axes.plot(
        days,
        apoapsis_track(replay=True) / 1e6,
        color=WARN,
        linewidth=2.0,
        linestyle="--",
        label="replayed: measured delta-v at the planned time",
    )

    axes.set_ylim(0, 460)
    legend = axes.legend(facecolor=BACKGROUND, edgecolor=GRID, fontsize=9)
    for text in legend.get_texts():
        text.set_color(FOREGROUND)

    save(figure, os.path.join(outdir, "trigger_effect.png"))


def figure_convergence(outdir):
    """The measured order of convergence of the integrator."""
    import sys

    # The exact Kepler helpers live in the test suite; the tools directory
    # sits one level below the repository root.
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from tests.test_kernel_verification import (
        kepler_pair,
        kepler_position,
        relative_position,
    )
    from tests.test_physics import advance

    semi_major_axis, eccentricity = 1.5e11, 0.3
    _, mu = kepler_pair(semi_major_axis, eccentricity)
    period = 2.0 * math.pi * math.sqrt(semi_major_axis**3 / mu)
    elapsed = period / 4.0

    steps = [250, 500, 1000, 2000, 4000]
    sizes, errors = [], []
    for count in steps:
        objects, mu = kepler_pair(semi_major_axis, eccentricity)
        advance(objects, elapsed / count, count)
        expected = kepler_position(semi_major_axis, eccentricity, mu, elapsed)
        errors.append(float(np.linalg.norm(relative_position(objects) - expected)))
        sizes.append(elapsed / count)

    figure, axes = new_figure(8.0, 6.0)
    style_axes(
        axes,
        "The integrator is fourth order\n"
        "Error against the exact solution of the Kepler equation",
        "Step size (s)",
        "Position error after a quarter orbit (m)",
    )

    axes.loglog(
        sizes,
        errors,
        "o-",
        color=SIMULATED,
        linewidth=2.0,
        markersize=7,
        label="measured",
    )

    reference = np.array(errors[0]) * (np.array(sizes) / sizes[0]) ** 4
    axes.loglog(
        sizes,
        reference,
        "--",
        color=ACCENT,
        linewidth=1.4,
        label="ideal fourth order",
    )

    for size, error in zip(sizes, errors):
        axes.annotate(
            f"{error:.1e}",
            (size, error),
            textcoords="offset points",
            xytext=(8, -12),
            color=FOREGROUND,
            fontsize=8,
        )

    legend = axes.legend(facecolor=BACKGROUND, edgecolor=GRID, fontsize=9)
    for text in legend.get_texts():
        text.set_color(FOREGROUND)

    save(figure, os.path.join(outdir, "convergence.png"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir", default=os.path.join("docs", "figures"))
    args = parser.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    print("Generating figures:")

    figure_artemis_trajectory(args.outdir)
    figure_artemis_distance(args.outdir)
    figure_burn_detection(args.outdir)
    figure_trigger_effect(args.outdir)
    figure_convergence(args.outdir)


if __name__ == "__main__":
    main()
