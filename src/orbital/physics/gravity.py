import numpy as np

from orbital.constants import DIMENSIONS


def accelerations(positions, mus):
    """Gravitational acceleration of all bodies in m/s^2.

    `positions` is an (n, d) array, `mus` an (n,) array of standard
    gravitational parameters GM; an (n, d) array comes back. All bodies are
    evaluated in one go, so that the RK4 intermediate stages see a consistent
    system state -- a body-by-body evaluation would freeze the remaining
    bodies.

    Deliberately, GM enters and not mass times gravitational constant; the
    rationale is given with the constants.

    The formulation is independent of the number of dimensions; the
    simulation keeps states with three components, see DIMENSIONS.
    """
    # delta[i, j] is the vector from body i to body j
    delta = positions[np.newaxis, :, :] - positions[:, np.newaxis, :]
    distance = np.linalg.norm(delta, axis=2)

    # Excludes self-attraction without dividing by zero
    np.fill_diagonal(distance, np.inf)

    factor = mus[np.newaxis, :] / distance**3
    return np.einsum("ij,ijk->ik", factor, delta)


def oblateness_accelerations(positions, bodies):
    """Additional acceleration due to the oblateness of oblate bodies.

    A rotating planet is not a sphere but bulges at the equator. The second
    zonal coefficient J2 captures the main part of this deviation. In low
    Earth orbit it is by far the strongest perturbation: around 0.013 m/s^2
    at 330 km altitude, about four hundred times more than the Moon's
    attraction there. Whoever leaves it out cannot reproduce a real orbit to
    within metres per second.

    The bulge lies about the body's rotation axis, not about the normal of
    the ecliptic -- for the Earth the two stand 23.44 degrees apart. That is
    why every oblate body carries its pole direction with it.
    """
    extra = np.zeros_like(positions)

    for index, body in enumerate(bodies):
        oblateness = getattr(body, "oblateness", None)
        if oblateness is None:
            continue

        pole = oblateness.pole
        offsets = positions - positions[index]
        distances = np.linalg.norm(offsets, axis=1)

        # The body itself and anything at the centre stay excluded
        affected = distances > 0.0
        if not affected.any():
            continue

        scale = -1.5 * oblateness.j2 * body.mu * oblateness.equatorial_radius**2

        offsets_affected = offsets[affected]
        distances_affected = distances[affected][:, np.newaxis]

        # Decomposition into components along and across the polar axis
        along_pole = offsets_affected @ pole
        perpendicular = offsets_affected - np.outer(along_pole, pole)
        ratio_squared = (along_pole[:, np.newaxis] / distances_affected) ** 2

        contribution = (1.0 - 5.0 * ratio_squared) * perpendicular + (
            3.0 - 5.0 * ratio_squared
        ) * np.outer(along_pole, pole)
        extra[affected] += scale / distances_affected**5 * contribution

    return extra


def get_acceleration(massiveObject_current, massiveObject_state, list_massiveObject):
    """Gravitational acceleration of a single body in m/s^2.

    The remaining bodies are taken with their respective latest state. For
    the integration, `accelerations` is preferable; this function serves
    single queries, for instance for display in the cockpit.
    """
    vec_location = massiveObject_state.vec_location
    vec_acceleration = np.zeros(DIMENSIONS)

    for massiveObject_other in list_massiveObject:
        if massiveObject_other is massiveObject_current:
            continue

        vec_distance = massiveObject_other.getLatestState().vec_location - vec_location
        magnitude = np.linalg.norm(vec_distance)
        if magnitude == 0.0:
            continue

        vec_acceleration += massiveObject_other.mu * vec_distance / magnitude**3

    return vec_acceleration
