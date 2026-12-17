import math

import numpy as np

# Obliquity of the ecliptic at J2000: the angle between the Earth's axis and
# the normal of the Earth's orbital plane.
OBLIQUITY_J2000 = math.radians(23.4392911)

# Earth's axis in ecliptic coordinates. The simulation works in the ecliptic,
# but the oblateness lies about the rotation axis -- without this rotation
# the equatorial bulge would sit in the wrong plane.
EARTH_POLE_ECLIPTIC = np.array(
    [
        0.0,
        -math.sin(OBLIQUITY_J2000),
        math.cos(OBLIQUITY_J2000),
    ]
)

# Second zonal coefficient and equatorial radius of the Earth (WGS 84 / EGM96)
EARTH_J2 = 1.08262668e-3
EARTH_EQUATORIAL_RADIUS = 6.378137e6


class Oblateness:
    """Oblateness of a body, described by the coefficient J2.

    `pole` is the rotation axis as a unit vector in the reference frame of
    the simulation, i.e. in the ecliptic.
    """

    def __init__(self, j2, equatorial_radius, pole):
        self.j2 = float(j2)
        self.equatorial_radius = float(equatorial_radius)

        pole = np.asarray(pole, dtype=float)
        magnitude = np.linalg.norm(pole)
        if magnitude == 0.0:
            raise ValueError("Pole direction must not be the zero vector")
        self.pole = pole / magnitude

    @classmethod
    def earth(cls):
        return cls(EARTH_J2, EARTH_EQUATORIAL_RADIUS, EARTH_POLE_ECLIPTIC)

    def __repr__(self):
        return f"<Oblateness J2={self.j2:.6e} Re={self.equatorial_radius:.0f}m>"
