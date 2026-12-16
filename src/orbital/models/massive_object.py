from collections import deque

from orbital.constants import CONST_GRAVITY

from .state import State

# How many states are kept per body. The simulation itself only needs the
# latest one; the history serves analysis and rendering. Unbounded growth
# would be a memory leak at 60 s steps over months of simulated time -- a
# single orbit of the Earth is already ~525,000 states.
DEFAULT_HISTORY_LENGTH = 1000


class MassiveObject:
    """Class representing a massive object in space"""

    def __init__(
        self,
        state_new,
        mass,
        radius,
        color,
        name,
        is_heavy,
        list_maneuvers,
        history_length=DEFAULT_HISTORY_LENGTH,
        oblateness=None,
        mu=None,
    ):
        self.mass = mass
        # Standard gravitational parameter GM. It, not the mass, determines
        # the attraction; see the explanation in data/constants.py. If not
        # given, it is derived from the mass, which inherits the accuracy of G.
        self.mu = float(mu) if mu is not None else CONST_GRAVITY * mass
        self.listStates = deque(maxlen=history_length)
        self.addState(state_new)
        self.radius = radius
        self.color = color
        self.name = name
        self.is_heavy = is_heavy
        self.list_maneuvers = list_maneuvers
        # Oblateness; None means the body is treated as a sphere
        self.oblateness = oblateness

    def addState(self, state_new):
        """Appends a new state; the oldest one drops out"""
        self.listStates.append(state_new)

    def getLatestState(self):
        """Returns the most recent state"""
        return self.listStates[-1]

    def copy(self):
        """Independent copy that takes over only the current state.

        Needed so that, for instance, a benchmark can compare two runs from
        identical initial conditions without modifying the original.
        """
        state_latest = self.getLatestState()
        return MassiveObject(
            State(state_latest.vec_velocity.copy(), state_latest.vec_location.copy()),
            self.mass,
            self.radius,
            self.color,
            self.name,
            self.is_heavy,
            list(self.list_maneuvers),
            self.listStates.maxlen,
            self.oblateness,
            self.mu,
        )
