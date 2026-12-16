"""Animates the course of a mission -- as a preview or as a file.

The simulation is computed once, sampling the trajectory finely along the
way; only then is anything drawn. Preview and export share the same drawing
path, so what comes out is exactly what the preview shows.

The master is an MP4: at full quality, H.264 compresses many times better
than GIF, which only knows 256 colours. The GIF for the README is derived
from it, with a palette tailored to the content -- that way ffmpeg produces
smaller and cleaner results than a direct GIF export from matplotlib.

Usage:
    python tools/make_animations.py --preview artemis2     # watch, write nothing
    python tools/make_animations.py                        # both missions, MP4 + GIF
    python tools/make_animations.py --no-gif chandrayaan2  # only the MP4 master
"""

import argparse
import os
import shutil
import subprocess
import sys

import numpy as np

from orbital.horizons import HorizonsError, load_cache
from orbital.rust_integration import RustAcceleratedIntegrator
from orbital.scenario import load_named_scenario

# Running time and frame rate. 25 frames per second look smooth without the
# 500 individual frames bloating the GIF unnecessarily.
DURATION_SECONDS = 20.0
FRAMES_PER_SECOND = 25
FRAME_COUNT = int(DURATION_SECONDS * FRAMES_PER_SECOND)

# The trajectory is sampled much more finely than frames are drawn. Otherwise
# the orbital trail would turn into a polygon: Chandrayaan's early orbit takes
# about 13.8 hours, and with 500 frames over 46 days it would get only six
# points.
SAMPLES_PER_FRAME = 12

# Field of view: margin around the extent flown through so far, and how
# sluggishly the zoom follows. Small values look calmer but take longer until
# a newly gained orbital altitude fits fully into the frame.
VIEW_MARGIN = 1.10
ZOOM_SMOOTHING = 0.05

# The overlaid texts are in English because the animations are embedded in
# the README, which is in English.
MISSIONS = {
    "chandrayaan2": {
        "body": "Chandrayaan-2",
        "truth": "chandrayaan2_truth_fine",
        "title": "Chandrayaan-2",
        "subtitle": "Orbit raising and lunar transfer, 22 July to 6 September 2019",
        "duration": 4_011_300.0,
    },
    "artemis2": {
        "body": "Artemis II",
        "truth": "artemis2_truth_fine",
        "title": "Artemis II",
        "subtitle": "Crewed lunar flyby on a free-return trajectory, 2 to 11 April 2026",
        "duration": 769_380.0,
    },
}


def simulate(mission_key):
    """Computes the mission and samples probe and Moon finely.

    Returns Earth-relative trajectories plus the instants at which manoeuvres
    were active -- the latter so the burns can be marked in the picture.
    """
    mission = MISSIONS[mission_key]
    scenario = load_named_scenario(mission_key)
    integrator = RustAcceleratedIntegrator(use_rust=True)

    body = scenario.body(mission["body"])
    earth = scenario.body("Earth")
    moon = scenario.body("Moon")

    sample_count = FRAME_COUNT * SAMPLES_PER_FRAME
    sample_step = mission["duration"] / sample_count

    probe_track = np.zeros((sample_count, 2))
    moon_track = np.zeros((sample_count, 2))
    burning = np.zeros(sample_count, dtype=bool)
    times = np.zeros(sample_count)

    elapsed = 0.0
    for index in range(sample_count):
        target = index * sample_step
        while elapsed < target:
            integrator.calculate_states_batch(
                scenario.bodies, scenario.time_step, elapsed
            )
            elapsed += scenario.time_step

        origin = earth.getLatestState().vec_location
        probe_track[index] = (body.getLatestState().vec_location - origin)[:2]
        moon_track[index] = (moon.getLatestState().vec_location - origin)[:2]
        burning[index] = any(m.is_active(elapsed) for m in body.list_maneuvers)
        times[index] = elapsed

        if index % 1000 == 0:
            print(f"    {index}/{sample_count} sample points", flush=True)

    return {
        "probe": probe_track,
        "moon": moon_track,
        "burning": burning,
        "times": times,
        "scenario": scenario,
    }


def reference_track(mission_key, duration):
    """The actually flown trajectory, brought onto the same time grid."""
    try:
        cache = load_cache(MISSIONS[mission_key]["truth"])
    except HorizonsError:
        return None, None

    records = cache["records"]
    epoch = records[0]["jd"]
    seconds = np.array([(r["jd"] - epoch) * 86400.0 for r in records])
    positions = np.array([r["location"][:2] for r in records])

    # Keep only the section the simulation covers as well
    inside = seconds <= duration
    return seconds[inside], positions[inside]


def view_limits(probe, moon, times, reference_seconds, reference_positions):
    """Field of view per frame: grows with the trajectory, but never zooms back.

    The zoom follows the greatest distance flown through so far. Without
    tracking, Chandrayaan's early Earth orbits would be invisible -- there is
    a factor of 63 between the initial orbit and the lunar distance. Without
    smoothing, on the other hand, the picture would jerk at every new maximum.
    """
    extent = np.maximum.accumulate(np.max(np.abs(probe), axis=1))

    if reference_positions is not None:
        # The real trajectory has to fit into the frame too, or it would run
        # out of it. It has its own, coarser time grid and is interpolated
        # onto the simulation's grid for this.
        reference_extent = np.maximum.accumulate(
            np.max(np.abs(reference_positions), axis=1)
        )
        extent = np.maximum(
            extent, np.interp(times, reference_seconds, reference_extent)
        )

    # Minimum extent so the first frames do not zoom onto a single point.
    # Deliberately kept small: tied to the lunar distance, Chandrayaan-2's
    # initial orbit would be nothing but a speck in the middle of the frame.
    extent = np.maximum(extent, 1.5e7)

    target = extent * VIEW_MARGIN
    smoothed = np.empty_like(target)
    smoothed[0] = target[0]
    for index in range(1, len(target)):
        follow = smoothed[index - 1] + ZOOM_SMOOTHING * (
            target[index] - smoothed[index - 1]
        )
        # Never zoom back out: a shrinking picture looks like a bug
        smoothed[index] = max(smoothed[index - 1], follow)

    return smoothed


def build_animation(mission_key, data, reference_seconds, reference_positions):
    """Builds figure and draw function. Preview and export use both."""
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation

    from orbital.viz.plotstyle import (
        ACCENT,
        BACKGROUND,
        FOREGROUND,
        GRID,
        REAL,
        SIMULATED,
        WARN,
        style_axes,
        style_legend,
    )

    mission = MISSIONS[mission_key]
    probe, moon = data["probe"], data["moon"]
    limits = view_limits(
        probe, moon, data["times"], reference_seconds, reference_positions
    )

    figure, axes = plt.subplots(figsize=(8.0, 8.0))
    figure.patch.set_facecolor(BACKGROUND)
    style_axes(
        axes,
        f"{mission['title']}\n{mission['subtitle']}",
        "x (1000 km, ecliptic)",
        "y (1000 km, ecliptic)",
    )
    axes.set_aspect("equal")

    scale = 1e6  # metres -> 1000 km

    (moon_path,) = axes.plot(
        [], [], color=GRID, linewidth=1.0, linestyle="--", label="Moon's orbit"
    )
    (real_path,) = axes.plot(
        [], [], color=REAL, linewidth=2.0, label="actually flown (JPL Horizons)"
    )
    (sim_path,) = axes.plot([], [], color=SIMULATED, linewidth=1.8, label="simulated")
    (probe_dot,) = axes.plot([], [], "o", color=SIMULATED, markersize=6)
    (moon_dot,) = axes.plot([], [], "o", color=FOREGROUND, markersize=7)
    (burn_dot,) = axes.plot([], [], "o", color=WARN, markersize=13, alpha=0.75)

    axes.plot(0, 0, "o", color=ACCENT, markersize=8)
    axes.annotate(
        "Earth",
        (0, 0),
        textcoords="offset points",
        xytext=(9, -14),
        color=FOREGROUND,
        fontsize=9,
    )

    clock = axes.text(
        0.02,
        0.97,
        "",
        transform=axes.transAxes,
        va="top",
        color=FOREGROUND,
        fontsize=11,
        family="monospace",
    )
    event = axes.text(0.02, 0.05, "", transform=axes.transAxes, color=WARN, fontsize=11)
    style_legend(axes, loc="upper right")

    def draw(frame):
        upto = min((frame + 1) * SAMPLES_PER_FRAME, len(probe))
        head = upto - 1
        moment = data["times"][head]

        sim_path.set_data(probe[:upto, 0] / scale, probe[:upto, 1] / scale)
        moon_path.set_data(moon[:upto, 0] / scale, moon[:upto, 1] / scale)
        probe_dot.set_data([probe[head, 0] / scale], [probe[head, 1] / scale])
        moon_dot.set_data([moon[head, 0] / scale], [moon[head, 1] / scale])

        if reference_positions is not None:
            visible = reference_seconds <= moment
            real_path.set_data(
                reference_positions[visible, 0] / scale,
                reference_positions[visible, 1] / scale,
            )

        if data["burning"][head]:
            burn_dot.set_data([probe[head, 0] / scale], [probe[head, 1] / scale])
            event.set_text("engine burning")
        else:
            burn_dot.set_data([], [])
            event.set_text("")

        limit = limits[head] / scale
        axes.set_xlim(-limit, limit)
        axes.set_ylim(-limit, limit)

        distance = float(np.hypot(probe[head, 0], probe[head, 1]))
        clock.set_text(
            f"day {moment / 86400:5.2f}\n{distance / 1e3:8,.0f} km from Earth"
        )
        return [
            sim_path,
            moon_path,
            real_path,
            probe_dot,
            moon_dot,
            burn_dot,
            clock,
            event,
        ]

    animation = FuncAnimation(
        figure,
        draw,
        frames=FRAME_COUNT,
        interval=1000.0 / FRAMES_PER_SECOND,
        blit=False,
    )
    return figure, animation


def write_gif(source, target, width=640):
    """Derives a GIF with its own palette from the MP4 master.

    A GIF only knows 256 colours. Choosing them from the content rather than
    from a fixed table saves considerable space and avoids banding in the
    gradients -- hence the detour via palettegen and paletteuse.
    """
    palette = target + ".palette.png"
    chain = f"fps={FRAMES_PER_SECOND},scale={width}:-1:flags=lanczos"

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            source,
            "-vf",
            f"{chain},palettegen=stats_mode=diff",
            palette,
        ],
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            source,
            "-i",
            palette,
            "-lavfi",
            f"{chain}[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=3",
            target,
        ],
        check=True,
    )
    os.remove(palette)


def render(mission_key, outdir, make_gif=True):
    """Computes, renders the MP4 master and derives the GIF from it."""
    from matplotlib.animation import FFMpegWriter

    print(f"  {mission_key}: Simulation ...", flush=True)
    data = simulate(mission_key)
    seconds, positions = reference_track(mission_key, MISSIONS[mission_key]["duration"])

    figure, animation = build_animation(mission_key, data, seconds, positions)

    video = os.path.join(outdir, f"{mission_key}.mp4")
    print(f"  {mission_key}: {FRAME_COUNT} frames -> {video}", flush=True)
    animation.save(
        video,
        writer=FFMpegWriter(
            fps=FRAMES_PER_SECOND,
            bitrate=4000,
            extra_args=["-pix_fmt", "yuv420p"],
        ),
    )

    import matplotlib.pyplot as plt

    plt.close(figure)

    if make_gif:
        gif = os.path.join(outdir, f"{mission_key}.gif")
        write_gif(video, gif)
        print(
            f"  {mission_key}: -> {gif} ({os.path.getsize(gif) / 1e6:.1f} MB)",
            flush=True,
        )


def preview(mission_key):
    """Plays the animation once without writing anything."""
    import matplotlib.pyplot as plt

    print(f"  {mission_key}: Simulation ...", flush=True)
    data = simulate(mission_key)
    seconds, positions = reference_track(mission_key, MISSIONS[mission_key]["duration"])

    figure, animation = build_animation(mission_key, data, seconds, positions)
    print(f"  {DURATION_SECONDS:.0f} seconds running time, close the window to quit")
    plt.show()
    return animation


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    # No `choices`: with nargs="*", argparse checks the default value against
    # it too, so "all missions" cannot be expressed as the default.
    parser.add_argument(
        "missions",
        nargs="*",
        default=[],
        help=f"Which missions ({', '.join(MISSIONS)}); all if omitted",
    )
    parser.add_argument(
        "--preview", action="store_true", help="Watch live instead of exporting"
    )
    parser.add_argument(
        "--no-gif", action="store_true", help="Write only the MP4 master"
    )
    parser.add_argument("--outdir", default=os.path.join("docs", "animations"))
    args = parser.parse_args(argv)

    missions = args.missions or list(MISSIONS)
    unknown = [name for name in missions if name not in MISSIONS]
    if unknown:
        parser.error(
            f"Unknown mission: {', '.join(unknown)}. "
            f"Known missions: {', '.join(MISSIONS)}"
        )

    if args.preview:
        # The preview needs a window; forcing Agg would silently turn it into
        # a computation without a picture.
        import matplotlib

        if matplotlib.get_backend().lower() == "agg":
            print("No interactive backend available -- preview not possible.")
            return 1
        for mission_key in missions:
            preview(mission_key)
        return 0

    import matplotlib

    matplotlib.use("Agg")

    if shutil.which("ffmpeg") is None:
        print("ffmpeg not found. It is needed for MP4 and GIF.")
        return 1

    os.makedirs(args.outdir, exist_ok=True)
    print("Generating animations:")
    for mission_key in missions:
        render(mission_key, args.outdir, make_gif=not args.no_gif)
    return 0


if __name__ == "__main__":
    sys.exit(main())
