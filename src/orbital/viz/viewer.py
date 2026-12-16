"""Interactive matplotlib viewer for orbital scenarios.

Merges the former root scripts ``main_matplotlib.py`` (pure Python) and
``main_matplotlib_rust.py`` (Rust-accelerated) into one module. The physics
always runs through :class:`orbital.rust_integration.RustAcceleratedIntegrator`;
the ``backend`` parameter selects the Rust kernel, the Python reference
implementation, or (``"auto"``) the Rust kernel when it is importable.

matplotlib is imported lazily so that importing this module works without the
``viz`` extra installed. Nothing happens at import time; a window only opens
when :func:`show` (or :func:`main`) is called.

Keys: SPACE pause, +/- zoom, z zoom reset, o cycle focus, up/down speed,
r reset, t toggle Rust/Python backend.
"""

import argparse
import logging
import sys
import time as wall_clock
from collections import deque

import numpy as np

from orbital.scenario import ScenarioError, load_named_scenario
from orbital.viz.utils import out_of_plane_distance, project_to_ecliptic

logger = logging.getLogger(__name__)

DEFAULT_SCENARIO = "chandrayaan2"

#: Pre-zoomed: equivalent to 25 "+" presses on the former default view.
DEFAULT_ZOOM = 1e-6 * 1.5**25

#: Half view range in metres at zoom factor 1.
BASE_VIEW_RANGE = 2e8

#: Thresholds for the axis unit, largest first: (metres per unit, label).
_DISTANCE_UNITS = (
    (1.496e11, "AU"),
    (1e9, "M km"),
    (1e6, "1000 km"),
    (1e3, "km"),
)

_MISSING_KERNEL = "the Rust kernel is not built: run ./build_rust_kernel.sh"


def _distance_unit(distance_in_meters):
    """Returns (label, metres per unit) appropriate for the magnitude."""
    for scale, unit in _DISTANCE_UNITS:
        if distance_in_meters >= scale:
            return unit, scale
    return "m", 1.0


def _kernel_available():
    """True when the compiled Rust kernel can be imported."""
    try:
        from orbital import _kernel  # noqa: F401
    except ImportError:
        return False
    return True


def _resolve_use_rust(backend):
    """Maps a backend name to a use_rust flag, enforcing availability.

    ``"rust"`` exits with code 3 when the kernel is missing; ``"auto"``
    falls back to Python and says so once on stderr.
    """
    if backend == "python":
        return False
    if backend == "rust":
        if not _kernel_available():
            print(f"orbital run: {_MISSING_KERNEL}", file=sys.stderr)
            raise SystemExit(3)
        return True
    if backend == "auto":
        available = _kernel_available()
        if not available:
            logger.warning("Rust kernel not available, using the Python backend")
        return available
    raise ValueError(f"unknown backend {backend!r}, expected auto, python or rust")


class OrbitViewer:
    """Animated top-down view of a scenario with keyboard controls.

    Constructing the viewer builds the figure but does not open a window;
    call :meth:`show` for that, or drive :meth:`update` manually (headless
    tests do the latter).
    """

    def __init__(self, scenario_name=DEFAULT_SCENARIO, backend="auto"):
        # Load the scenario first: a typo in the name should fail before any
        # backend is chosen or announced.
        self.scenario_name = scenario_name
        self.scenario = load_named_scenario(scenario_name)
        self.massive_objects = self.scenario.bodies

        self.use_rust = _resolve_use_rust(backend)

        # Imported here, not at module level: the integrator module probes the
        # kernel (and warns on stderr) as soon as it is imported.
        from orbital.rust_integration import RustAcceleratedIntegrator

        self.integrator = RustAcceleratedIntegrator(use_rust=self.use_rust)

        # Simulation parameters
        self.time = 0.0
        self.physics_timestep = self.scenario.time_step
        self.simulation_speed = 1  # physics steps per frame
        self.zoom = DEFAULT_ZOOM
        self.center_x = 0.0
        self.center_y = 0.0
        self.trail_length = 1000
        self.paused = False
        self.focus_index = 0

        # Orbital trails plus buffers for intelligent thinning
        self.trails = {}
        self.trail_buffers = {}
        for obj in self.massive_objects:
            self.trails[obj.name] = deque(maxlen=self.trail_length)
            self.trail_buffers[obj.name] = []

        self.physics_time = 0.0  # wall-clock seconds of the last frame's physics
        self.animation = None

        self._setup_plot()

    # ------------------------------------------------------------------ setup

    def _setup_plot(self):
        """Builds the figure, the artists, and the key bindings."""
        import matplotlib.pyplot as plt

        plt.style.use("dark_background")
        self.fig, self.ax = plt.subplots(figsize=(14, 10))
        self.fig.patch.set_facecolor("black")
        self.ax.set_facecolor("black")

        self.planet_plots = {}
        self.trail_plots = {}
        for obj in self.massive_objects:
            color = np.array(obj.color) / 255.0
            size = max(5, min(25, obj.radius / 500000))

            (self.planet_plots[obj.name],) = self.ax.plot(
                [],
                [],
                "o",
                color=color,
                markersize=size,
                label=obj.name,
                markeredgewidth=1,
                markeredgecolor="white" if obj.name != "Sun" else color,
            )
            (self.trail_plots[obj.name],) = self.ax.plot(
                [],
                [],
                "-",
                color=color,
                alpha=0.7,
                linewidth=2 if obj.name in ["Earth", "Moon"] else 1,
            )

        self.ax.set_aspect("equal")
        self.ax.legend(loc="upper right", fancybox=True, shadow=True)
        self.ax.grid(True, alpha=0.2)

        self.info_text = self.ax.text(
            0.02,
            0.98,
            self._info_text(),
            transform=self.ax.transAxes,
            verticalalignment="top",
            fontsize=8,
            bbox=dict(boxstyle="round,pad=0.4", facecolor="black", alpha=0.9),
            color="white",
        )

        self._update_axes()
        self.fig.canvas.mpl_connect("key_press_event", self.on_key_press)

    def _info_text(self):
        backend = "Rust" if self.use_rust else "Python"
        return (
            "Controls:\n"
            "SPACE: Pause/Play\n"
            "+/-: Zoom  z: Zoom Reset\n"
            "o: Focus  Arrows: Speed\n"
            "r: Reset Simulation\n"
            "t: Toggle Rust/Python\n"
            "\n"
            f"RK4 {self.physics_timestep:.0f}s Integration ({backend})\n"
            "Adaptive trail thinning"
        )

    # --------------------------------------------------------------- controls

    def on_key_press(self, event):
        """Keyboard event handler."""
        if event.key == " ":
            self.toggle_pause()
        elif event.key in ("+", "="):
            self.zoom_in()
        elif event.key == "-":
            self.zoom_out()
        elif event.key == "z":
            self.reset_zoom()
        elif event.key == "o":
            self.cycle_focus()
        elif event.key == "up":
            # Cap the acceleration at one simulated day per frame
            max_speed = max(1, int(86400 / self.physics_timestep))
            self.simulation_speed = min(max_speed, self.simulation_speed * 2)
            effective_time = self.simulation_speed * self.physics_timestep
            logger.info(
                "Simulation accelerated: %d steps/frame (%.0fs = %.1fh)",
                self.simulation_speed,
                effective_time,
                effective_time / 3600,
            )
        elif event.key == "down":
            self.simulation_speed = max(1, self.simulation_speed // 2)
            effective_time = self.simulation_speed * self.physics_timestep
            logger.info(
                "Simulation slowed: %d steps/frame (%.0fs = %.1fmin)",
                self.simulation_speed,
                effective_time,
                effective_time / 60,
            )
        elif event.key == "r":
            self.reset_simulation()
        elif event.key == "t":
            self.toggle_backend()

    def zoom_in(self):
        self.zoom *= 1.5

    def zoom_out(self):
        self.zoom /= 1.5

    def reset_zoom(self):
        self.zoom = DEFAULT_ZOOM
        logger.info("Zoom reset")

    def toggle_pause(self):
        self.paused = not self.paused
        logger.info("Simulation %s", "paused" if self.paused else "resumed")

    def cycle_focus(self):
        """Cycles the camera between the bodies."""
        self.focus_index = (self.focus_index + 1) % len(self.massive_objects)
        logger.info("Focus switched to: %s", self.get_focus_object().name)

    def toggle_backend(self):
        """Switches between the Rust kernel and the Python integrator."""
        if not self.use_rust and not _kernel_available():
            logger.warning("Rust kernel not available, staying on Python")
            return
        self.use_rust = not self.use_rust
        self.integrator.use_rust = self.use_rust
        logger.info("Backend switched to: %s", "Rust" if self.use_rust else "Python")
        self.info_text.set_text(self._info_text())

    def reset_simulation(self):
        """Puts the scenario back to its initial state."""
        self.time = 0.0
        self.simulation_speed = 1
        self.zoom = DEFAULT_ZOOM
        self.scenario = load_named_scenario(self.scenario_name)
        self.massive_objects = self.scenario.bodies
        for trail in self.trails.values():
            trail.clear()
        for buffer in self.trail_buffers.values():
            buffer.clear()
        logger.info("Simulation reset")

    def get_focus_object(self):
        return self.massive_objects[self.focus_index]

    # ----------------------------------------------------------------- trails

    def update_trail_intelligent(self, obj_name, position):
        """Trail update with thinning that adapts to the simulation speed."""
        self.trail_buffers[obj_name].append(position)

        if self.simulation_speed <= 10:
            sample_rate = 1  # low speed: keep every point
        elif self.simulation_speed <= 50:
            sample_rate = max(2, self.simulation_speed // 5)
        else:
            sample_rate = max(5, self.simulation_speed // 10)

        if len(self.trail_buffers[obj_name]) < sample_rate:
            return

        # Keep the first and the last point of each chunk. The old viewers
        # additionally checked intermediate points for curvature, but the
        # threshold (>= 1e12 against a normalized |sin| <= 1) could never
        # fire, so that branch is not carried over.
        buffer = self.trail_buffers[obj_name]
        if len(buffer) >= 3:
            self.trails[obj_name].append(buffer[0])
            self.trails[obj_name].append(buffer[-1])
        else:
            self.trails[obj_name].extend(buffer)

        buffer.clear()

    def flush_trail_buffers(self):
        """Moves all remaining buffered points into the trails."""
        for obj_name, buffer in self.trail_buffers.items():
            if buffer:
                self.trails[obj_name].extend(buffer)
                buffer.clear()

    # -------------------------------------------------------------- animation

    def update(self, frame):
        """Advances the simulation (unless paused) and redraws the frame."""
        if not self.paused:
            physics_start = wall_clock.perf_counter()
            for _ in range(self.simulation_speed):
                self.integrator.calculate_states_batch(
                    self.massive_objects, self.physics_timestep, self.time
                )
                self.time += self.physics_timestep

                # Record every step, so fast passes stay in the trail
                for obj in self.massive_objects:
                    position = project_to_ecliptic(obj.getLatestState().vec_location)
                    self.update_trail_intelligent(obj.name, position)
            self.physics_time = wall_clock.perf_counter() - physics_start
            self.flush_trail_buffers()

        # Camera follows the focus object
        focus_obj = self.get_focus_object()
        self.center_x, self.center_y = project_to_ecliptic(
            focus_obj.getLatestState().vec_location
        )

        for obj in self.massive_objects:
            # Position relative to the focus; the view looks perpendicularly
            # onto the ecliptic, so z drops out.
            projected_x, projected_y = project_to_ecliptic(
                obj.getLatestState().vec_location
            )
            rel_x = (projected_x - self.center_x) * self.zoom
            rel_y = (projected_y - self.center_y) * self.zoom
            self.planet_plots[obj.name].set_data([rel_x], [rel_y])

            if len(self.trails[obj.name]) > 1:
                trail_x = [
                    (pos[0] - self.center_x) * self.zoom
                    for pos in self.trails[obj.name]
                ]
                trail_y = [
                    (pos[1] - self.center_y) * self.zoom
                    for pos in self.trails[obj.name]
                ]
                self.trail_plots[obj.name].set_data(trail_x, trail_y)

        self._update_axes()
        self.ax.set_title(self._title(), color="white", fontsize=11, pad=10)

        return list(self.planet_plots.values()) + list(self.trail_plots.values())

    def _update_axes(self):
        """Adjusts limits, labels, and ticks to the current zoom level."""
        view_range = BASE_VIEW_RANGE / self.zoom  # higher zoom = closer in
        self.ax.set_xlim(-view_range, view_range)
        self.ax.set_ylim(-view_range, view_range)

        unit, tick_scale = _distance_unit(view_range)
        self.ax.set_xlabel(f"Distance ({unit})", color="white")
        self.ax.set_ylabel(f"Distance ({unit})", color="white")

        scaled_view_range = view_range / tick_scale
        if scaled_view_range > 100:
            tick_step = 50
        elif scaled_view_range > 50:
            tick_step = 20
        elif scaled_view_range > 20:
            tick_step = 10
        elif scaled_view_range > 10:
            tick_step = 5
        elif scaled_view_range > 2:
            tick_step = 1
        else:
            tick_step = 0.5

        max_ticks = int(scaled_view_range / tick_step) + 1
        tick_positions_scaled = [-i * tick_step for i in range(max_ticks, 0, -1)] + [
            i * tick_step for i in range(max_ticks + 1)
        ]
        visible_ticks = [
            (pos * tick_scale, pos)
            for pos in tick_positions_scaled
            if -view_range <= pos * tick_scale <= view_range
        ]
        if visible_ticks:
            tick_pos_meters, tick_labels = zip(*visible_ticks)
            formatted_labels = [
                f"{label:.1f}" if label != int(label) else f"{int(label)}"
                for label in tick_labels
            ]
            self.ax.set_xticks(tick_pos_meters)
            self.ax.set_xticklabels(formatted_labels)
            self.ax.set_yticks(tick_pos_meters)
            self.ax.set_yticklabels(formatted_labels)

    def _title(self):
        """One-line status: time, focus, inclination, speed, backend."""
        days = self.time / (24 * 3600)
        status = "PAUSE" if self.paused else "PLAY"
        backend = "Rust" if self.use_rust else "Python"

        # Simulated time per frame, labelled in the largest fitting unit
        effective_time = self.simulation_speed * self.physics_timestep
        if effective_time >= 86400:
            speed_info = f"{effective_time / 86400:.0f}d"
        elif effective_time >= 3600:
            speed_info = f"{effective_time / 3600:.0f}h"
        elif self.simulation_speed > 1:
            speed_info = f"{self.simulation_speed}x"
        else:
            speed_info = ""

        # Out-of-plane offset of the focused body. The view projects onto the
        # ecliptic, so without this the inclination would be invisible.
        focus_z = out_of_plane_distance(self.get_focus_object())
        z_info = f"z {focus_z / 1e9:+.3f}M km" if abs(focus_z) >= 1e6 else "z ~0"

        parts = [f"Day {days:.1f}", self.get_focus_object().name, z_info]
        if speed_info:
            parts.append(speed_info)
        parts.append(backend)
        if not self.paused and self.physics_time > 0:
            parts.append(f"{self.simulation_speed / self.physics_time:.0f} phys/s")
        parts.append(status)
        return " | ".join(parts)

    def show(self):
        """Starts the animation and opens the window (blocks until closed)."""
        import matplotlib.animation as animation
        import matplotlib.pyplot as plt

        logger.info(
            "Starting orbital viewer: scenario %r, %s backend",
            self.scenario_name,
            "Rust" if self.use_rust else "Python",
        )

        plt.subplots_adjust(top=0.92, bottom=0.08, left=0.08, right=0.95)
        self.animation = animation.FuncAnimation(
            self.fig, self.update, interval=50, blit=False, cache_frame_data=False
        )
        plt.show()


def show(scenario_name=DEFAULT_SCENARIO, backend="auto"):
    """Opens the interactive viewer for a bundled scenario.

    ``backend`` is ``"auto"`` (Rust kernel when importable, Python
    otherwise), ``"python"``, or ``"rust"`` (exits with code 3 when the
    kernel is not built).
    """
    OrbitViewer(scenario_name, backend=backend).show()


def main(argv=None):
    """Command-line entry point: ``orbital run <scenario> [--backend ...]``."""
    parser = argparse.ArgumentParser(
        prog="orbital run",
        description="Run a scenario in the interactive matplotlib viewer.",
    )
    parser.add_argument(
        "scenario",
        nargs="?",
        default=DEFAULT_SCENARIO,
        help=f"name of a bundled scenario (default: {DEFAULT_SCENARIO})",
    )
    parser.add_argument(
        "--backend",
        choices=("auto", "python", "rust"),
        default="auto",
        help="physics backend (default: auto -- Rust kernel when available)",
    )
    args = parser.parse_args(argv)

    try:
        import matplotlib  # noqa: F401
    except ImportError:
        print("matplotlib is required: pip install 'orbital[viz]'", file=sys.stderr)
        raise SystemExit(3) from None

    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)

    try:
        show(args.scenario, backend=args.backend)
    except ScenarioError as error:
        parser.error(str(error))  # exits with code 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
