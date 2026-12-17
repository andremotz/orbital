import numpy as np

from reflown.constants import DIMENSIONS

from .elements import time_to_periapsis


class TriggerContext:
    """What a trigger needs to know about the current state."""

    def __init__(self, body, time, duration, all_bodies):
        self.body = body
        self.time = time
        self.duration = duration
        self.all_bodies = all_bodies

    def time_to_periapsis(self, reference_name):
        """Seconds until the next periapsis about `reference_name`."""
        reference = _find_body(self.all_bodies, reference_name)
        if reference is None:
            return None

        state = self.body.getLatestState()
        reference_state = reference.getLatestState()
        return time_to_periapsis(
            state.vec_location - reference_state.vec_location,
            state.vec_velocity - reference_state.vec_velocity,
            reference.mu,
        )


def update_schedule(all_bodies, time):
    """Checks, for every manoeuvre not yet ignited, whether it starts now.

    Must run before a step's force computation, so that a manoeuvre triggered
    in this step takes effect as well. `mission_accelerations` takes care of
    that; whoever assembles the thrust themselves must call it themselves.
    """
    for body in all_bodies:
        for maneuver in body.list_maneuvers:
            if maneuver.activated_at is not None:
                continue

            if maneuver.trigger is not None:
                context = TriggerContext(body, time, maneuver.time_duration, all_bodies)
                if not maneuver.trigger.should_activate(context):
                    continue

            maneuver.activated_at = time
            _resolve_target(maneuver, body, all_bodies)


def _resolve_target(maneuver, body, all_bodies):
    """Fixes the delta-v of a target manoeuvre once and for all at ignition.

    Deliberately only once and not in every step: if the delta-v were
    redetermined continuously, the burn would chase its own target, which it
    is in the process of shifting -- it would never stop readjusting itself.
    """
    if maneuver.target_apoapsis is None:
        return

    reference = _find_body(all_bodies, maneuver.target_reference)
    if reference is None:
        raise ValueError(
            f"Target manoeuvre requires a reference body; "
            f"'target_reference' is {maneuver.target_reference!r}"
        )

    # If the manoeuvre burns around periapsis, the computation must be done
    # there -- not at the ignition point, which lies half a burn duration
    # further out.
    trigger = maneuver.trigger
    at_periapsis = (
        getattr(trigger, "reference", None) == maneuver.target_reference
        and trigger is not None
        and hasattr(trigger, "reference")
    )

    state = body.getLatestState()
    reference_state = reference.getLatestState()
    maneuver.resolve(
        state.vec_location - reference_state.vec_location,
        state.vec_velocity - reference_state.vec_velocity,
        reference.mu,
        at_periapsis=at_periapsis,
    )


def mission_accelerations(all_bodies, time):
    """Thrust of all bodies as an (n, d) array, after updating the triggers."""
    update_schedule(all_bodies, time)
    return np.array(
        [get_mission_acceleration(body, time, all_bodies) for body in all_bodies],
        dtype=float,
    )


def get_mission_acceleration(massive_object, time, all_bodies=None):
    """Acceleration due to active manoeuvres in m/s^2.

    `time` is the elapsed simulation time in seconds -- not the step size. A
    manoeuvre is active as long as `time` lies within
    [ignition time, ignition time + time_duration).

    `all_bodies` is needed when a manoeuvre relates its direction to another
    body; without the list, only the absolute reference frame remains.
    """
    vec_acceleration = np.zeros(DIMENSIONS)
    state = massive_object.getLatestState()

    for maneuver in massive_object.list_maneuvers:
        if not maneuver.is_active(time):
            continue

        vec_direction = _burn_direction(maneuver, state, all_bodies)
        if vec_direction is None:
            continue

        vec_acceleration += vec_direction * maneuver.acceleration_magnitude(
            massive_object.mass
        )

    return vec_acceleration


def _burn_direction(maneuver, state, all_bodies):
    """Unit vector of the thrust, or None if it is undetermined.

    Without an explicit direction the engine burns prograde, i.e. along the
    velocity. The reference frame is decisive here: in an Earth orbit the
    absolute velocity is dominated by the Earth's orbital velocity around the
    Sun (around 29.8 km/s versus a few km/s in orbit). "Prograde" in the
    absolute frame therefore regularly points in a completely different
    direction than prograde in the orbit -- an orbit-raising manoeuvre would
    thus turn into braking. `maneuver.relative_to` names the reference body.
    """
    vec_direction = maneuver.direction

    if vec_direction is None:
        vec_direction = state.vec_velocity

        reference = _find_body(all_bodies, maneuver.relative_to)
        if reference is not None:
            vec_direction = vec_direction - reference.getLatestState().vec_velocity

    vec_direction = np.asarray(vec_direction, dtype=float)
    magnitude = np.linalg.norm(vec_direction)
    if magnitude == 0.0:
        return None

    return vec_direction / magnitude


def _find_body(all_bodies, name):
    if not name or not all_bodies:
        return None

    for body in all_bodies:
        if body.name == name:
            return body

    raise ValueError(f"Manoeuvre refers to unknown body {name!r}")
