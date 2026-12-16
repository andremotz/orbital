"""Loads mission scenarios from JSON.

A scenario describes the celestial bodies with their initial states, the
planned manoeuvres and -- optionally -- historical milestones the run has to
measure up against.

All values are SI units: metres, metres per second, kilograms, seconds,
newtons. Positions and velocities are three-dimensional in the ecliptic at
J2000; two-component values are padded with z = 0.
The full format is described in docs/specs/scenario-format.md.

Bodies may refer to another body via `relative_to`; their values are then
understood as an offset to that body's state. The Moon's orbit, for example,
stays describable without folding in the Earth's position.
"""

import json
import os

import numpy as np

from orbital.constants import DIMENSIONS
from orbital.models.maneuver import Maneuver
from orbital.models.massive_object import DEFAULT_HISTORY_LENGTH, MassiveObject
from orbital.models.oblateness import Oblateness
from orbital.models.state import State
from orbital.models.trigger import PeriapsisTrigger, trigger_from_config

SCENARIO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "scenarios")


class ScenarioError(ValueError):
    """The scenario is incomplete or contradictory."""


class Milestone:
    """A checkable point in the course of the mission.

    Checks the distance from `body` to `relative_to` at time `time`
    (seconds since the start of the simulation) against `expected_distance`
    with the given `tolerance` -- both in metres.

    `status` separates two fundamentally different claims:
    "verified"     -- the scenario is expected to hit this point; deviation is
                      a failure.
    "aspirational" -- historically documented target the model does not
                      currently reach (say, because a perturbation or a
                      manoeuvre is missing). Reported, but not counted as a
                      test failure.
    """

    VALID_STATUS = ("verified", "aspirational")

    def __init__(
        self,
        name,
        time,
        body,
        relative_to,
        expected_distance,
        tolerance,
        status="verified",
        date=None,
        note=None,
        source=None,
    ):
        if status not in self.VALID_STATUS:
            raise ScenarioError(
                f"Milestone {name!r}: 'status' must be one of "
                f"{self.VALID_STATUS}, but is {status!r}"
            )
        self.name = name
        self.time = time
        self.body = body
        self.relative_to = relative_to
        self.expected_distance = expected_distance
        self.tolerance = tolerance
        self.status = status
        self.date = date
        self.note = note
        self.source = source

    def __repr__(self):
        return f"<Milestone {self.name!r} at t={self.time}s>"


class CacheSpec:
    """One Horizons cache file a scenario needs, and how to rebuild it.

    `kind` says what shape the file has:
    "initial_state" -- every body's state at the scenario epoch, the
                       spacecraft geocentric and the rest barycentric.
    "trajectory"    -- the spacecraft's flown trajectory on a fixed grid.
    "maneuvers"     -- the burns derived from that trajectory; written by
                       the burn detection, not by a plain retrieval.

    `fields` trims a trajectory record to the given keys. The fine-grained
    reference trajectories keep only `jd` and `location`, which is what keeps
    them at a few hundred kilobytes.
    """

    KINDS = ("initial_state", "trajectory", "maneuvers")
    RECORD_FIELDS = ("jd", "date", "location", "velocity")

    def __init__(self, name, kind, step=None, fields=None, threshold=None, note=None):
        self.name = name
        self.kind = kind
        self.step = step
        self.fields = tuple(fields) if fields else None
        self.threshold = threshold
        self.note = note

    def __repr__(self):
        return f"<CacheSpec {self.name!r} ({self.kind})>"


class Reference:
    """Where a mission's ground truth comes from.

    Without this block the tools would have to guess: which body is the
    spacecraft, which Horizons object it is, over what span the reference
    exists, and which cache files belong to the mission. Every one of those
    was hard-coded per mission before.
    """

    DEFAULT_TRACKING_CENTER = "Earth"
    DEFAULT_TRACKING_STRIDE = 6

    def __init__(
        self,
        spacecraft,
        horizons_id,
        start,
        stop,
        caches,
        center=None,
        source=None,
        tracking_center=None,
        tracking_stride=None,
        body_ids=None,
    ):
        self.spacecraft = spacecraft
        self.horizons_id = horizons_id
        self.start = start
        self.stop = stop
        self.caches = list(caches)
        # Horizons centre for the spacecraft. Geocentric by default: that is
        # the frame its orbit solution was determined in (ADR-0007).
        self.center = center or "500@399"
        self.source = source
        # The body the reference trajectory is given relative to, and how
        # many of its samples the tracking report prints -- every sixth, for
        # a readable table out of a 12-hourly grid.
        self.tracking_center = tracking_center or self.DEFAULT_TRACKING_CENTER
        self.tracking_stride = int(tracking_stride or self.DEFAULT_TRACKING_STRIDE)
        # Horizons ids for this mission's celestial bodies, where they differ
        # from the common table in horizons.py.
        self.body_ids = dict(body_ids or {})

    def cache(self, kind):
        """The first cache of this kind, or None."""
        for spec in self.caches:
            if spec.kind == kind:
                return spec
        return None

    def __repr__(self):
        return f"<Reference {self.spacecraft!r} ({self.horizons_id})>"


class Scenario:
    """A complete mission scenario."""

    def __init__(
        self,
        name,
        bodies,
        milestones,
        description=None,
        epoch=None,
        time_step=60.0,
        source=None,
        limitations=(),
        reference=None,
    ):
        self.name = name
        self.bodies = bodies
        self.milestones = milestones
        self.description = description
        self.epoch = epoch
        self.time_step = time_step
        self.source = source
        # Known limitations of the model -- they belong to the scenario, so
        # that a missed milestone can be put into context.
        self.limitations = list(limitations)
        # Ground-truth provenance; None when the mission has no reference
        # data (a synthetic test scenario, say).
        self.reference = reference

    def body(self, name):
        """Returns the body with this name."""
        for body in self.bodies:
            if body.name == name:
                return body
        raise ScenarioError(f"No body named {name!r} in scenario {self.name!r}")

    def spacecraft(self):
        """The body the mission is about.

        Named by the `reference` block. Without one, the tools used to pick
        "the first body with manoeuvres", which is a guess that holds only as
        long as exactly one body burns.
        """
        if self.reference is not None:
            return self.body(self.reference.spacecraft)
        for body in self.bodies:
            if body.list_maneuvers:
                return body
        raise ScenarioError(
            f"Scenario {self.name!r} names no spacecraft: it has no "
            f"'reference' block and no body with manoeuvres"
        )

    def searched_maneuvers(self):
        """(index, manoeuvre) of the spacecraft's burns that carry a target search."""
        return [
            (index, maneuver)
            for index, maneuver in enumerate(self.spacecraft().list_maneuvers)
            if maneuver.search is not None
        ]

    def __repr__(self):
        return f"<Scenario {self.name!r}: {len(self.bodies)} bodies>"


def _require(mapping, key, context):
    if key not in mapping:
        raise ScenarioError(f"{context}: required field {key!r} is missing")
    return mapping[key]


def _vector(raw, context):
    """Validates and converts a position or velocity vector.

    Internally the simulation works with three components. Two-component
    values remain legal and are padded with z = 0 -- an orbit in the
    ecliptic can still be written down concisely that way.
    """
    if not isinstance(raw, (list, tuple)) or len(raw) not in (2, DIMENSIONS):
        raise ScenarioError(
            f"{context}: expected a vector [x, y] or [x, y, z], got {raw!r}"
        )
    try:
        components = [float(value) for value in raw]
    except (TypeError, ValueError) as error:
        raise ScenarioError(f"{context}: vector {raw!r} is not numeric") from error

    components += [0.0] * (DIMENSIONS - len(components))
    return np.array(components)


def _build_oblateness(raw, context):
    """Reads a body's oblateness, when given."""
    if raw is None:
        return None

    for key in ("j2", "equatorial_radius", "pole"):
        _require(raw, key, f"{context}.oblateness")

    return Oblateness(
        float(raw["j2"]),
        float(raw["equatorial_radius"]),
        _vector(raw["pole"], f"{context}.oblateness.pole"),
    )


def _build_search(raw, context):
    """Bounds and objective of a target search over one manoeuvre.

    The search used to carry a manoeuvre index, lunar bounds and a horizon
    as code defaults -- all of which are properties of a mission, not of the
    search itself.
    """
    if raw is None:
        return None

    where = f"{context}.search"
    for key in ("lower", "upper", "until", "approach_to"):
        _require(raw, key, where)

    try:
        bounds = (float(raw["lower"]), float(raw["upper"]))
        until = float(raw["until"])
        hill_radius = (
            float(raw["hill_radius"]) if raw.get("hill_radius") is not None else None
        )
    except (TypeError, ValueError) as error:
        raise ScenarioError(f"{where}: bounds must be numeric") from error

    if bounds[0] >= bounds[1]:
        raise ScenarioError(
            f"{where}: 'lower' ({bounds[0]}) must be below 'upper' ({bounds[1]})"
        )
    if until <= 0:
        raise ScenarioError(f"{where}: 'until' must be positive")

    return {
        "lower": bounds[0],
        "upper": bounds[1],
        "until": until,
        "approach_to": raw["approach_to"],
        "hill_radius": hill_radius,
    }


def _resolve_order(raw_bodies):
    """Orders the bodies so that reference bodies precede their dependants.

    Reports missing references and cycles instead of silently ignoring them.
    """
    by_name = {}
    for index, raw in enumerate(raw_bodies):
        name = _require(raw, "name", f"Body #{index}")
        if name in by_name:
            raise ScenarioError(f"Body {name!r} is defined twice")
        by_name[name] = raw

    ordered = []
    resolved = set()
    visiting = set()

    def visit(name, trail):
        if name in resolved:
            return
        if name in visiting:
            cycle = " -> ".join(trail + [name])
            raise ScenarioError(f"Cyclic reference via 'relative_to': {cycle}")
        if name not in by_name:
            raise ScenarioError(f"'relative_to' refers to unknown body {name!r}")

        visiting.add(name)
        parent = by_name[name].get("relative_to")
        if parent is not None:
            visit(parent, trail + [name])
        visiting.discard(name)

        resolved.add(name)
        ordered.append(by_name[name])

    for raw in raw_bodies:
        visit(raw["name"], [])

    return ordered


def _build_bodies(raw_bodies, raw_maneuvers, history_length):
    """Creates the MassiveObject instances including their manoeuvres."""
    maneuvers_by_body = {}
    for index, raw in enumerate(raw_maneuvers):
        context = f"Manoeuvre #{index}"
        body_name = _require(raw, "body", context)
        direction = raw.get("direction")

        strength = [
            key for key in ("force", "delta_v", "target_apoapsis") if key in raw
        ]
        if len(strength) != 1:
            raise ScenarioError(
                f"{context}: give exactly one of 'force', 'delta_v' and "
                f"'target_apoapsis', found: "
                f"{', '.join(strength) or 'none'}"
            )
        if ("time_start" in raw) == ("trigger" in raw):
            raise ScenarioError(
                f"{context}: give exactly one of 'time_start' and 'trigger'"
            )

        try:
            trigger = (
                trigger_from_config(raw["trigger"], context)
                if "trigger" in raw
                else None
            )
        except ValueError as error:
            raise ScenarioError(str(error)) from error

        maneuvers_by_body.setdefault(body_name, []).append(
            Maneuver(
                time_start=(float(raw["time_start"]) if "time_start" in raw else None),
                time_duration=float(_require(raw, "duration", context)),
                force=float(raw["force"]) if "force" in raw else None,
                delta_v=float(raw["delta_v"]) if "delta_v" in raw else None,
                target_apoapsis=(
                    float(raw["target_apoapsis"]) if "target_apoapsis" in raw else None
                ),
                target_reference=raw.get("target_reference"),
                direction=_vector(direction, context)
                if direction is not None
                else None,
                relative_to=raw.get("relative_to"),
                trigger=trigger,
                search=_build_search(raw.get("search"), context),
            )
        )

    built = {}
    for raw in _resolve_order(raw_bodies):
        name = raw["name"]
        context = f"Body {name!r}"

        vec_location = _vector(
            _require(raw, "location", context), f"{context}.location"
        )
        vec_velocity = _vector(
            _require(raw, "velocity", context), f"{context}.velocity"
        )

        parent_name = raw.get("relative_to")
        if parent_name is not None:
            parent_state = built[parent_name].getLatestState()
            vec_location = vec_location + parent_state.vec_location
            vec_velocity = vec_velocity + parent_state.vec_velocity

        color = raw.get("color", [255, 255, 255])
        if not isinstance(color, (list, tuple)) or len(color) != 3:
            raise ScenarioError(f"{context}: 'color' expects [r, g, b], got {color!r}")

        built[name] = MassiveObject(
            State(vec_velocity, vec_location),
            float(_require(raw, "mass", context)),
            float(_require(raw, "radius", context)),
            tuple(int(channel) for channel in color),
            name,
            bool(raw.get("is_heavy", True)),
            maneuvers_by_body.pop(name, []),
            history_length,
            oblateness=_build_oblateness(raw.get("oblateness"), context),
            # GM is known more precisely than mass times G; when absent it is
            # formed from the mass.
            mu=float(raw["mu"]) if "mu" in raw else None,
        )

    if maneuvers_by_body:
        unknown = ", ".join(sorted(maneuvers_by_body))
        raise ScenarioError(f"Manoeuvres refer to unknown bodies: {unknown}")

    for body in built.values():
        for maneuver in body.list_maneuvers:
            if maneuver.relative_to is not None and maneuver.relative_to not in built:
                raise ScenarioError(
                    f"Manoeuvre of {body.name!r}: 'relative_to' refers to "
                    f"unknown body {maneuver.relative_to!r}"
                )
            trigger = maneuver.trigger
            if isinstance(trigger, PeriapsisTrigger) and trigger.reference not in built:
                raise ScenarioError(
                    f"Manoeuvre of {body.name!r}: trigger refers to "
                    f"unknown body {trigger.reference!r}"
                )
            if maneuver.search is not None:
                approach_to = maneuver.search["approach_to"]
                if approach_to not in built:
                    raise ScenarioError(
                        f"Manoeuvre of {body.name!r}: 'search.approach_to' "
                        f"refers to unknown body {approach_to!r}"
                    )
            if maneuver.target_apoapsis is not None:
                if maneuver.target_reference is None:
                    raise ScenarioError(
                        f"Manoeuvre of {body.name!r}: 'target_apoapsis' needs "
                        f"a reference body via 'target_reference' or "
                        f"'relative_to'"
                    )
                if maneuver.target_reference not in built:
                    raise ScenarioError(
                        f"Manoeuvre of {body.name!r}: 'target_reference' "
                        f"refers to unknown body "
                        f"{maneuver.target_reference!r}"
                    )

    # Keep the order of the JSON file, not the resolution order
    return [built[raw["name"]] for raw in raw_bodies]


def _build_milestones(raw_milestones, known_names):
    milestones = []
    for index, raw in enumerate(raw_milestones):
        context = f"Milestone #{index}"
        for key in ("body", "relative_to"):
            name = _require(raw, key, context)
            if name not in known_names:
                raise ScenarioError(
                    f"{context}: {key!r} refers to unknown body {name!r}"
                )

        milestones.append(
            Milestone(
                name=_require(raw, "name", context),
                time=float(_require(raw, "time", context)),
                body=raw["body"],
                relative_to=raw["relative_to"],
                expected_distance=float(_require(raw, "expected_distance", context)),
                tolerance=float(_require(raw, "tolerance", context)),
                status=raw.get("status", "verified"),
                date=raw.get("date"),
                note=raw.get("note"),
                source=raw.get("source"),
            )
        )
    return milestones


def _build_reference(raw, known_names, scenario_name):
    """Reads and validates the `reference` block."""
    if raw is None:
        return None

    context = f"Scenario {scenario_name!r}: 'reference'"
    for key in ("spacecraft", "horizons_id", "start", "stop", "caches"):
        _require(raw, key, context)

    spacecraft = raw["spacecraft"]
    if spacecraft not in known_names:
        raise ScenarioError(
            f"{context}.spacecraft refers to unknown body {spacecraft!r}"
        )

    raw_caches = raw["caches"]
    if not isinstance(raw_caches, list) or not raw_caches:
        raise ScenarioError(f"{context}.caches must be a non-empty list")

    caches = []
    seen = set()
    for index, entry in enumerate(raw_caches):
        where = f"{context}.caches[{index}]"
        name = _require(entry, "name", where)
        kind = _require(entry, "kind", where)
        if kind not in CacheSpec.KINDS:
            raise ScenarioError(
                f"{where}: 'kind' must be one of {CacheSpec.KINDS}, is {kind!r}"
            )
        if name in seen:
            raise ScenarioError(f"{where}: cache {name!r} is listed twice")
        seen.add(name)

        if kind != "initial_state" and "step" not in entry:
            raise ScenarioError(f"{where}: a {kind!r} cache needs a 'step'")

        fields = entry.get("fields")
        if fields is not None:
            unknown = [key for key in fields if key not in CacheSpec.RECORD_FIELDS]
            if unknown:
                raise ScenarioError(
                    f"{where}: unknown record fields {unknown}; allowed are "
                    f"{list(CacheSpec.RECORD_FIELDS)}"
                )

        caches.append(
            CacheSpec(
                name=name,
                kind=kind,
                step=entry.get("step"),
                fields=fields,
                threshold=(float(entry["threshold"]) if "threshold" in entry else None),
                note=entry.get("note"),
            )
        )

    tracking = raw.get("tracking", {})
    tracking_center = tracking.get("center", Reference.DEFAULT_TRACKING_CENTER)
    if tracking_center not in known_names:
        raise ScenarioError(
            f"{context}.tracking.center refers to unknown body {tracking_center!r}"
        )
    stride = int(tracking.get("stride", Reference.DEFAULT_TRACKING_STRIDE))
    if stride < 1:
        raise ScenarioError(f"{context}.tracking.stride must be at least 1")

    return Reference(
        spacecraft=spacecraft,
        horizons_id=str(raw["horizons_id"]),
        start=raw["start"],
        stop=raw["stop"],
        caches=caches,
        center=raw.get("center"),
        source=raw.get("source"),
        tracking_center=tracking_center,
        tracking_stride=stride,
        body_ids={key: str(value) for key, value in raw.get("body_ids", {}).items()},
    )


def load_scenario(path, history_length=None):
    """Loads a scenario from a JSON file."""
    with open(path, encoding="utf-8") as handle:
        try:
            raw = json.load(handle)
        except json.JSONDecodeError as error:
            raise ScenarioError(f"{path} is not valid JSON: {error}") from error

    name = _require(raw, "name", os.path.basename(path))
    raw_bodies = _require(raw, "bodies", name)
    if not raw_bodies:
        raise ScenarioError(f"Scenario {name!r} contains no bodies")

    if history_length is None:
        history_length = DEFAULT_HISTORY_LENGTH

    bodies = _build_bodies(raw_bodies, raw.get("maneuvers", []), history_length)
    known_names = {body.name for body in bodies}
    milestones = _build_milestones(raw.get("milestones", []), known_names)
    reference = _build_reference(raw.get("reference"), known_names, name)

    return Scenario(
        name=name,
        bodies=bodies,
        milestones=milestones,
        description=raw.get("description"),
        epoch=raw.get("epoch"),
        time_step=float(raw.get("time_step", 60.0)),
        source=raw.get("source"),
        limitations=raw.get("limitations", []),
        reference=reference,
    )


def load_named_scenario(scenario_name, history_length=None):
    """Loads a scenario from the bundled scenario directory."""
    path = os.path.join(SCENARIO_DIR, f"{scenario_name}.json")
    if not os.path.exists(path):
        raise ScenarioError(
            f"Unknown scenario {scenario_name!r}. Available: "
            f"{', '.join(available_scenarios()) or 'none'}"
        )
    return load_scenario(path, history_length)


def available_scenarios():
    """Names of all bundled scenarios."""
    if not os.path.isdir(SCENARIO_DIR):
        return []
    return sorted(
        os.path.splitext(entry)[0]
        for entry in os.listdir(SCENARIO_DIR)
        if entry.endswith(".json")
    )
