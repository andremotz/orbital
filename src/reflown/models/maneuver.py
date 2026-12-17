import math

import numpy as np

from reflown.constants import DIMENSIONS


class Maneuver:
    """Class representing a manoeuvre of an object.

    `time_start` and `time_duration` are seconds of simulation time. The
    strength can be given in three ways, but only one per manoeuvre:

    `force`           -- thrust in newtons. The acceleration follows from
                         F = m*a, so it depends on the mass.
    `delta_v`         -- change in velocity in m/s over the burn duration.
                         This is how orbital manoeuvres are usually described
                         and also how they are recovered from real orbits.
    `target_apoapsis` -- radius of the opposite apsis the orbit is to have
                         after the manoeuvre. The required delta-v is only
                         determined at ignition from the actual state.

    The third form is the only one that corrects itself. A recorded delta-v
    does something different on an orbit that has already drifted than on the
    one where it was measured: if the orbit is too low, the result stays too
    low as well, and the error grows with every further manoeuvre. A target,
    by contrast, is flown to no matter where you start.

    `direction` is a direction vector that need not be normalised; if omitted
    the engine burns prograde. That is the usual case and mostly better than
    a fixed direction: over half an hour at perigee the velocity turns
    considerably, and a rigidly held thrust gives away the cosine component.
    `relative_to` names the body in whose reference frame "prograde" is
    meant -- for an Earth orbit, that is "Earth". If omitted, the absolute
    frame applies, which is almost never what you want for orbital
    manoeuvres.
    """

    def __init__(
        self,
        time_start=None,
        time_duration=None,
        force=None,
        direction=None,
        relative_to=None,
        delta_v=None,
        trigger=None,
        target_apoapsis=None,
        target_reference=None,
        search=None,
    ):
        given = [value is not None for value in (force, delta_v, target_apoapsis)]
        if sum(given) != 1:
            raise ValueError(
                "Exactly one of 'force', 'delta_v' and 'target_apoapsis' must be given"
            )
        if time_duration is None or time_duration <= 0:
            raise ValueError("'time_duration' must be positive")
        if target_apoapsis is not None and target_apoapsis <= 0:
            raise ValueError("'target_apoapsis' must be a positive radius")
        if (time_start is None) == (trigger is None):
            raise ValueError("Exactly one of 'time_start' and 'trigger' must be given")

        self.time_start = time_start
        self.time_duration = time_duration
        # Bounds and objective for a target search over this burn, when the
        # scenario defines one. Only the search reads it; the run does not.
        self.search = search
        self.force = force
        self.delta_v = delta_v
        self.target_apoapsis = target_apoapsis
        # Body the target refers to; if omitted, the same one in whose frame
        # the thrust direction is meant
        self.target_reference = target_reference or relative_to
        self.direction = _as_vector(direction)
        self.relative_to = relative_to

        # Without a trigger the manoeuvre ignites at the fixed time; with a
        # trigger the ignition time is only determined during the run and
        # recorded here.
        self.trigger = trigger
        self.activated_at = None if trigger is not None else time_start

        # For a target manoeuvre only known at ignition time, then recorded
        self.resolved_delta_v = None

    @property
    def earliest_time(self):
        """Earliest time at which the manoeuvre can ignite.

        For a fixed time this is the ignition time itself, for a trigger the
        hold-off period before it. Allows manoeuvres to be ordered and
        scheduled without knowing the run yet.
        """
        if self.time_start is not None:
            return self.time_start
        return getattr(self.trigger, "after", 0.0)

    def is_active(self, time):
        """Is the engine running at this time?"""
        if self.activated_at is None:
            return False
        return self.activated_at <= time < self.activated_at + self.time_duration

    def reset(self):
        """Resets the ignition time and the resolved delta-v.

        Needed when the same manoeuvres are used in a second run -- otherwise
        they would count as already ignited and keep the delta-v of the
        previous run. That is exactly what a target search needs, which
        computes the same scenario hundreds of times.
        """
        if self.trigger is not None:
            self.activated_at = None
        self.resolved_delta_v = None
        if hasattr(self.trigger, "reset"):
            self.trigger.reset()

    def resolve(self, vec_location, vec_velocity, mu, at_periapsis=False):
        """Determines the delta-v for a target manoeuvre and records it.

        Location and velocity must be given relative to the reference body,
        `mu` is its gravitational parameter. Resolution works via the
        vis-viva equation: from the radius and the desired opposite apsis
        follows the semi-major axis of the target orbit and from that the
        required velocity.

        `at_periapsis` computes not with the radius passed in but with the
        periapsis of the current orbit. That is necessary for a manoeuvre
        that burns around periapsis: ignition happens half a burn duration
        before it, i.e. further out, and there vis-viva demands more delta-v
        for the same target. The thrust, however, acts mostly at periapsis,
        where it accomplishes more -- without this correction the manoeuvre
        systematically overshoots, by four to eighteen percent for
        Chandrayaan-2.

        The result is signed. A braking manoeuvre -- such as insertion into a
        lunar orbit -- yields a negative value and thereby reverses the
        thrust direction by itself.
        """
        if self.target_apoapsis is None:
            return self.resolved_delta_v

        distance = float(np.linalg.norm(vec_location))
        speed = float(np.linalg.norm(vec_velocity))
        if distance <= 0.0:
            raise ValueError("Location relative to the reference body must not be zero")

        if at_periapsis:
            # Compute back to the periapsis of the current orbit. Via the
            # orbital elements, because those also cover open orbits -- the
            # capture at a moon is exactly this case.
            from reflown.physics.elements import elements_from_state

            current = elements_from_state(vec_location, vec_velocity, mu)
            distance = current.periapsis
            speed = math.sqrt(mu * (2.0 / distance - 1.0 / current.semi_major_axis))

        semi_major_axis = (distance + self.target_apoapsis) / 2.0
        required_squared = mu * (2.0 / distance - 1.0 / semi_major_axis)
        if required_squared <= 0.0:
            raise ValueError(
                f"Target apoapsis {self.target_apoapsis:.3e} m is not reachable "
                f"from r = {distance:.3e} m"
            )

        self.resolved_delta_v = math.sqrt(required_squared) - speed
        return self.resolved_delta_v

    def acceleration_magnitude(self, mass):
        """Acceleration in m/s^2 during the burn duration, signed.

        A negative value means braking; the direction thereby reverses by
        itself when summed up.
        """
        if self.target_apoapsis is not None:
            if self.resolved_delta_v is None:
                # Not ignited yet -- without a state there is no delta-v
                return 0.0
            return self.resolved_delta_v / self.time_duration

        if self.delta_v is not None:
            # Spread evenly over the burn duration
            return self.delta_v / self.time_duration

        return self.force / mass

    def __repr__(self):
        if self.target_apoapsis is not None:
            strength = f"-> ra={self.target_apoapsis / 1e3:.0f}km"
        elif self.delta_v is not None:
            strength = f"dv={self.delta_v:.1f}m/s"
        else:
            strength = f"F={self.force:.0f}N"
        when = (
            f"t={self.time_start:.0f}s"
            if self.time_start is not None
            else f"@{self.trigger.describe()}"
        )
        return f"<Maneuver {when} +{self.time_duration:.0f}s {strength}>"


def _as_vector(direction):
    """Brings a direction specification to the full number of components.

    Two-component specifications mean a direction in the ecliptic and are
    padded with z = 0 -- otherwise the addition to the acceleration would
    break.
    """
    if direction is None:
        return None

    components = [float(value) for value in direction]
    if len(components) > DIMENSIONS:
        raise ValueError(
            f"Thrust direction has {len(components)} components, at most "
            f"{DIMENSIONS} are allowed"
        )

    components += [0.0] * (DIMENSIONS - len(components))
    return np.array(components)
