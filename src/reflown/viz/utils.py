import math

import numpy as np


def calc_days_from_time(time):
    """Converts time in seconds to days"""
    time_in_days = time / 86400
    time_in_days = round(time_in_days, 1)
    return time_in_days


def project_to_ecliptic(vec_location):
    """Projects a state vector onto the display plane.

    The simulation computes in three dimensions, the display is flat. All
    views look perpendicularly onto the ecliptic, so the z component is
    dropped. `out_of_plane_distance` makes the discarded part visible.
    """
    return vec_location[0], vec_location[1]


def out_of_plane_distance(massiveObject, reference=None):
    """Distance out of the ecliptic, in metres.

    Without `reference` the distance to the ecliptic itself applies,
    otherwise the distance to the plane through the reference body.
    """
    z = massiveObject.getLatestState().vec_location[2]
    if reference is not None:
        z -= reference.getLatestState().vec_location[2]
    return float(z)


def get_polar_coordinates(massiveObject1, massiveObject2):
    """Spherical coordinates of object 2 as seen from object 1.

    Returns distance, azimuth in the ecliptic and elevation above it. The
    elevation is the quantity a two-dimensional computation could not
    represent at all.
    """
    vec_distance = (
        massiveObject2.getLatestState().vec_location
        - massiveObject1.getLatestState().vec_location
    )
    magnitude = float(np.linalg.norm(vec_distance))
    if magnitude == 0.0:
        return 0.0, 0.0, 0.0

    azimuth = math.atan2(vec_distance[1], vec_distance[0])
    elevation = math.asin(vec_distance[2] / magnitude)
    return magnitude, azimuth, elevation
