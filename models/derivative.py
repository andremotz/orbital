class Derivative:
    """Class representing a derivative of a State"""

    def __init__(self, vec_acceleration, vec_velocity):
        self.vec_acceleration = vec_acceleration
        self.vec_velocity = vec_velocity
