import numpy as np

from reflown.models.state import State

from .gravity import accelerations, oblateness_accelerations
from .mission import mission_accelerations


def step(list_massiveObject, time_step, time=0.0):
    """Integrates all bodies forward by one time step with RK4.

    Unlike a body-by-body integration, this function pulls the entire system
    through the four RK4 stages together. Only then do the intermediate
    stages see a consistent state -- if bodies were advanced one after
    another, the second body would already see the first in the new time
    step.

    `time` is the elapsed simulation time in seconds and decides which
    manoeuvres are active in this step.
    """
    positions = np.array(
        [obj.getLatestState().vec_location for obj in list_massiveObject], dtype=float
    )
    velocities = np.array(
        [obj.getLatestState().vec_velocity for obj in list_massiveObject], dtype=float
    )
    mus = np.array([obj.mu for obj in list_massiveObject], dtype=float)

    # Thrust is determined once for the entire step: manoeuvres are constant
    # over their duration, and a time step is short compared to the burn
    # duration. The triggers are checked at the same time.
    thrust = mission_accelerations(list_massiveObject, time)

    has_oblateness = any(
        getattr(obj, "oblateness", None) is not None for obj in list_massiveObject
    )

    def derivatives(pos, vel):
        """Returns (dx/dt, dv/dt) for the given system state."""
        acceleration = accelerations(pos, mus) + thrust
        if has_oblateness:
            # Position-dependent, so it must be recomputed in every stage
            acceleration = acceleration + oblateness_accelerations(
                pos, list_massiveObject
            )
        return vel, acceleration

    half_step = time_step / 2.0

    k1_location, k1_velocity = derivatives(positions, velocities)
    k2_location, k2_velocity = derivatives(
        positions + k1_location * half_step, velocities + k1_velocity * half_step
    )
    k3_location, k3_velocity = derivatives(
        positions + k2_location * half_step, velocities + k2_velocity * half_step
    )
    k4_location, k4_velocity = derivatives(
        positions + k3_location * time_step, velocities + k3_velocity * time_step
    )

    weight = time_step / 6.0
    positions_new = positions + weight * (
        k1_location + 2.0 * (k2_location + k3_location) + k4_location
    )
    velocities_new = velocities + weight * (
        k1_velocity + 2.0 * (k2_velocity + k3_velocity) + k4_velocity
    )

    for obj, vec_velocity, vec_location in zip(
        list_massiveObject, velocities_new, positions_new
    ):
        obj.addState(State(vec_velocity, vec_location))
