"""Triggers that determine when a manoeuvre ignites.

Igniting a manoeuvre at a fixed absolute time is the simplest but worst
choice. An orbit raise acts almost exclusively at periapsis, where the
velocity is highest: the same delta-v adds a multiple of the energy there
compared to anywhere else on the orbit. If the orbit drifts even slightly, a
manoeuvre by the clock no longer hits periapsis, and the raise fails to
happen -- exactly this is what the open-loop re-flight of the Chandrayaan-2
mission failed on.

Real missions ignite at orbital events and correct continuously. These
triggers model the first part of that.
"""


class Trigger:
    """Common interface of all triggers."""

    def should_activate(self, context):
        """True if the manoeuvre should begin in this step."""
        raise NotImplementedError

    def describe(self):
        raise NotImplementedError


class TimeTrigger(Trigger):
    """Ignites at a fixed time since the start of the simulation."""

    def __init__(self, time_start):
        self.time_start = float(time_start)

    def should_activate(self, context):
        return context.time >= self.time_start

    def describe(self):
        return f"t = {self.time_start:.0f}s"


class PeriapsisTrigger(Trigger):
    """Ignites such that burnout lies around periapsis.

    `after` gives the release, `skip` skips that many further passes after
    it. Ignition happens half a burn duration before the pass, so that the
    thrust lies symmetrically around periapsis -- this is how a real burn is
    flown.

    Why `skip` is needed and a mere time threshold does not suffice: the
    orbital period of the simulation deviates from the real one, and the
    error accumulates over the orbits. For Chandrayaan-2 it was 2072 s per
    orbit; after four orbits the simulated periapsis lay almost three hours
    before the real one. A release computed for the planned time then falls
    between two passes -- the right one lies before it and is excluded, and
    ignition happens a full orbit later. Counting instead hits the intended
    pass even when it has shifted in time.
    """

    def __init__(self, reference, after=0.0, skip=0):
        self.reference = reference
        self.after = float(after)
        self.skip = int(skip)
        self._seen = 0
        self._previous_remaining = None

    def reset(self):
        """Discards the counted passes for a fresh run."""
        self._seen = 0
        self._previous_remaining = None

    def should_activate(self, context):
        remaining = context.time_to_periapsis(self.reference)
        if remaining is None:
            return False

        # A pass has been crossed when the remaining time jumps: shortly
        # before, it approaches zero; immediately after, a whole orbit is
        # pending again.
        if (
            self._previous_remaining is not None
            and remaining > self._previous_remaining
        ):
            self._seen += 1
        self._previous_remaining = remaining

        if context.time < self.after:
            # Nothing counts before the release; counting starts only here
            self._seen = 0
            return False

        if self._seen < self.skip:
            return False

        return remaining <= context.duration / 2.0

    def describe(self):
        if self.skip:
            return (
                f"periapsis no. {self.skip + 1} about {self.reference} "
                f"after t = {self.after:.0f}s"
            )
        return f"periapsis about {self.reference} after t = {self.after:.0f}s"


def trigger_from_config(raw, context):
    """Builds a trigger from the scenario specification."""
    kind = raw.get("type")
    if kind == "time":
        if "time_start" not in raw:
            raise ValueError(f"{context}: 'time' requires 'time_start'")
        return TimeTrigger(raw["time_start"])

    if kind == "periapsis":
        if "reference" not in raw:
            raise ValueError(f"{context}: 'periapsis' requires 'reference'")
        return PeriapsisTrigger(
            raw["reference"], raw.get("after", 0.0), raw.get("skip", 0)
        )

    raise ValueError(
        f"{context}: unknown trigger {kind!r}, allowed are 'time' and 'periapsis'"
    )
