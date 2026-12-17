"""Orbital elements from a state vector.

Comparing two orbits by the mere distance between positions is misleading:
even a tiny deviation in energy changes the orbital period, and after a few
orbits two otherwise identical orbits run in antiphase. The position distance
then jumps between zero and twice the orbit diameter without the orbit itself
being wrong.

Semi-major axis, eccentricity and inclination, by contrast, describe the
orbit independently of where on it the body currently is.
"""

import math

import numpy as np


class OrbitalElements:
    """The classical orbital elements of a Kepler orbit."""

    def __init__(
        self, semi_major_axis, eccentricity, inclination, periapsis, apoapsis, period
    ):
        self.semi_major_axis = semi_major_axis
        self.eccentricity = eccentricity
        self.inclination = inclination
        self.periapsis = periapsis
        self.apoapsis = apoapsis
        self.period = period

    def __repr__(self):
        return (
            f"<a={self.semi_major_axis / 1e3:.0f}km e={self.eccentricity:.4f} "
            f"i={math.degrees(self.inclination):.2f}deg>"
        )


def elements_from_state(vec_location, vec_velocity, mu):
    """Orbital elements from location and velocity relative to the central body.

    `mu` is the gravitational parameter GM of the central body. For a
    hyperbolic orbit the semi-major axis is negative and apoapsis as well as
    orbital period are undefined; both are then returned as infinity.
    """
    vec_location = np.asarray(vec_location, dtype=float)
    vec_velocity = np.asarray(vec_velocity, dtype=float)

    distance = float(np.linalg.norm(vec_location))
    speed = float(np.linalg.norm(vec_velocity))
    if distance == 0.0:
        raise ValueError("Location must not be the zero vector")

    # Specific angular momentum: perpendicular to the orbital plane
    angular_momentum = np.cross(vec_location, vec_velocity)
    angular_momentum_magnitude = float(np.linalg.norm(angular_momentum))

    # Vis-viva solved for the semi-major axis
    specific_energy = speed**2 / 2.0 - mu / distance
    if specific_energy == 0.0:
        semi_major_axis = math.inf
    else:
        semi_major_axis = -mu / (2.0 * specific_energy)

    # The Laplace-Runge-Lenz vector points to periapsis, its magnitude is e
    eccentricity_vector = (
        np.cross(vec_velocity, angular_momentum) / mu - vec_location / distance
    )
    eccentricity = float(np.linalg.norm(eccentricity_vector))

    if angular_momentum_magnitude == 0.0:
        inclination = 0.0
    else:
        inclination = math.acos(
            max(-1.0, min(1.0, angular_momentum[2] / angular_momentum_magnitude))
        )

    if eccentricity < 1.0 and semi_major_axis > 0.0:
        periapsis = semi_major_axis * (1.0 - eccentricity)
        apoapsis = semi_major_axis * (1.0 + eccentricity)
        period = 2.0 * math.pi * math.sqrt(semi_major_axis**3 / mu)
    else:
        periapsis = abs(semi_major_axis) * (eccentricity - 1.0)
        apoapsis = math.inf
        period = math.inf

    return OrbitalElements(
        semi_major_axis, eccentricity, inclination, periapsis, apoapsis, period
    )


def time_to_periapsis(vec_location, vec_velocity, mu):
    """Seconds until the next periapsis pass.

    An orbit-raising manoeuvre acts almost only at periapsis, because the
    velocity is highest there and a given delta-v adds the most energy. To be
    able to ignite there, one has to know when that will be -- and in
    advance, not only at the pass itself.

    The route goes via the Kepler equation: from the state follows the
    eccentric anomaly, from that the mean anomaly and with it the time
    elapsed since the last periapsis.

    Open orbits are covered too, and that is no side matter: a probe flying
    towards a moon is hyperbolic relative to it: it has not been captured
    yet. The braking burn that captures it must lie exactly at the
    pericentre of this hyperbola. Without a prediction for it, a capture
    could not be triggered at all. For an open orbit whose pericentre
    already lies behind it, None is returned -- there is no next pass there
    any more.
    """
    vec_location = np.asarray(vec_location, dtype=float)
    vec_velocity = np.asarray(vec_velocity, dtype=float)

    elements = elements_from_state(vec_location, vec_velocity, mu)

    if elements.eccentricity >= 1.0:
        return _time_to_periapsis_open(vec_location, vec_velocity, mu, elements)

    distance = float(np.linalg.norm(vec_location))
    semi_major_axis = elements.semi_major_axis
    eccentricity = elements.eccentricity

    if eccentricity == 0.0:
        # Circular orbit: every point is periapsis, there is no distinguished one
        return 0.0

    cosine = (1.0 - distance / semi_major_axis) / eccentricity
    sine = float(np.dot(vec_location, vec_velocity)) / (
        eccentricity * math.sqrt(mu * semi_major_axis)
    )
    eccentric_anomaly = math.atan2(sine, max(-1.0, min(1.0, cosine)))

    mean_anomaly = eccentric_anomaly - eccentricity * math.sin(eccentric_anomaly)
    mean_anomaly %= 2.0 * math.pi

    mean_motion = math.sqrt(mu / semi_major_axis**3)
    return (2.0 * math.pi - mean_anomaly) / mean_motion


def _time_to_periapsis_open(vec_location, vec_velocity, mu, elements):
    """Time until pericentre on a hyperbolic orbit.

    The same computation as in the closed case, only with hyperbolic
    functions: in place of the eccentric anomaly comes the hyperbolic
    anomaly H, in place of the Kepler equation its counterpart
    M = e*sinh(H) - H.

    A hyperbola is flown through only once. If the pericentre already lies
    behind the vehicle -- recognisable by an outward-pointing radial
    velocity -- None is returned.
    """
    distance = float(np.linalg.norm(vec_location))
    radial_speed = float(np.dot(vec_location, vec_velocity)) / distance
    if radial_speed >= 0.0:
        # Already receding; the pericentre has been passed
        return None

    eccentricity = elements.eccentricity
    semi_major_axis = abs(elements.semi_major_axis)
    if eccentricity <= 1.0 or semi_major_axis == 0.0:
        return None

    cosh_anomaly = (distance / semi_major_axis + 1.0) / eccentricity
    if cosh_anomaly < 1.0:
        # Numerically just at the pericentre
        return 0.0

    hyperbolic_anomaly = math.acosh(cosh_anomaly)
    mean_anomaly = eccentricity * math.sinh(hyperbolic_anomaly) - hyperbolic_anomaly

    mean_motion = math.sqrt(mu / semi_major_axis**3)
    return mean_anomaly / mean_motion
