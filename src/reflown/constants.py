# Physical constants
CONST_GRAVITY = 6.6743 * 10**-11

# Standard gravitational parameters GM in m^3/s^2, from JPL DE440.
#
# In celestial mechanics one computes with GM rather than with mass and
# gravitational constant separately: GM can be determined from reflown
# observations to more than ten digits, while G has only been measured to
# about five digits. Masses are derived as GM/G and inherit this uncertainty.
# Computing G*M the other way round brings the error back in: with
# M = 1.989e30 the product is off the true GM of the Sun by 3e-4, which
# already misses the Earth's orbit by almost 0.04 m/s within six hours.
GM_SUN = 1.32712440041279419e20
GM_EARTH = 3.98600435507e14
GM_MOON = 4.90280001963e12

# States are kept with three components. The simulation used to compute in
# the plane; that ruled out real orbits, because the Moon's orbit, for
# instance, is inclined around 5.1 degrees to the ecliptic and a lunar
# transfer therefore necessarily has out-of-plane components.
DIMENSIONS = 3

# Window sizes
WIDTH, HEIGHT = 900, 900
WIDTHD2, HEIGHTD2 = WIDTH / 2.0, HEIGHT / 2.0
