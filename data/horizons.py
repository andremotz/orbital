"""Access to the ephemerides from JPL Horizons.

Horizons provides state vectors of real bodies and spacecraft -- for
Chandrayaan-2 even an orbit fitted to DSN tracking data, i.e. the one
actually flown and not a recomputed one. Initial states can thus be
substantiated rather than estimated, and the real trajectory serves as a
reference against which the model can be measured.

All retrieved values are converted to SI: metres and metres per second.
The reference plane is the ecliptic at J2000, which corresponds to the
x-y plane of the simulation.

Retrievals are cached on disk. Tests and normal operation run from the
cache and need no network; only `fetch_vectors` actually goes online.

Not every cache can currently be regenerated from within the repository:
`detect_maneuvers.py` writes the manoeuvre cache, but for the initial states
and the reference trajectories (`*_initial_state`, `*_truth`, `*_truth_fine`)
there is no script any more. A fetch command for them is WI-015 in
docs/work-items.md.
"""

import json
import os
import re
import urllib.parse
import urllib.request

import numpy as np

API_URL = "https://ssd.jpl.nasa.gov/api/horizons.api"
CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "horizons_cache")

KM = 1000.0

# Horizons identifiers of the bodies of this simulation. Negative values
# denote spacecraft.
BODY_IDS = {
    "Sun": "10",
    "Earth": "399",
    "Moon": "301",
    "Chandrayaan-2": "-152",
    "Chandrayaan-2 Lander": "-153",
    "Artemis II": "-1024",
    "Artemis I": "-1023",
}

# Barycentre of the solar system. Clearly better suited as a reference point
# than the centre of the Sun: the Sun itself moves around the barycentre, and
# the simulation integrates it as a body too.
SOLAR_SYSTEM_BARYCENTER = "500@0"
GEOCENTER = "500@399"

_RECORD_PATTERN = re.compile(
    r"(?P<jd>[\d.]+) = A\.D\. (?P<date>\S+ \S+).*?\n"
    r"\s*X\s*=\s*(?P<x>\S+)\s*Y\s*=\s*(?P<y>\S+)\s*Z\s*=\s*(?P<z>\S+)\s*\n"
    r"\s*VX\s*=\s*(?P<vx>\S+)\s*VY\s*=\s*(?P<vy>\S+)\s*VZ\s*=\s*(?P<vz>\S+)"
)


class HorizonsError(RuntimeError):
    """The retrieval or the response from Horizons was unusable."""


def _resolve_body(body):
    """Translates a name into the Horizons identifier."""
    return BODY_IDS.get(body, body)


def build_query(body, start_time, stop_time, step_size, center):
    """Builds the query URL. Kept separate so that it remains testable."""
    parameters = {
        "format": "text",
        "COMMAND": f"'{_resolve_body(body)}'",
        "OBJ_DATA": "'NO'",
        "MAKE_EPHEM": "'YES'",
        "EPHEM_TYPE": "'VECTORS'",
        "CENTER": f"'{center}'",
        "START_TIME": f"'{start_time}'",
        "STOP_TIME": f"'{stop_time}'",
        "STEP_SIZE": f"'{step_size}'",
        "VEC_TABLE": "'2'",
        "OUT_UNITS": "'KM-S'",
        "REF_PLANE": "'ECLIPTIC'",
    }
    return f"{API_URL}?{urllib.parse.urlencode(parameters)}"


def parse_vectors(payload):
    """Reads the VECTORS output and converts it to SI.

    The result is a list of records with Julian date, date as text, and
    location and velocity as lists in metres and m/s.
    """
    if "$$SOE" not in payload or "$$EOE" not in payload:
        message = payload.strip().splitlines()
        hint = message[-1] if message else "empty response"
        raise HorizonsError(f"No ephemeris in the response: {hint}")

    body = payload.split("$$SOE", 1)[1].split("$$EOE", 1)[0]

    records = []
    for match in _RECORD_PATTERN.finditer(body):
        records.append(
            {
                "jd": float(match.group("jd")),
                "date": match.group("date"),
                "location": [float(match.group(axis)) * KM for axis in ("x", "y", "z")],
                "velocity": [
                    float(match.group(axis)) * KM for axis in ("vx", "vy", "vz")
                ],
            }
        )

    if not records:
        raise HorizonsError("Ephemeris contained no readable records")

    return records


def fetch_vectors(
    body, start_time, stop_time, step_size, center=SOLAR_SYSTEM_BARYCENTER, timeout=60
):
    """Fetches state vectors directly from Horizons. Needs a network connection."""
    url = build_query(body, start_time, stop_time, step_size, center)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            payload = response.read().decode("utf-8")
    except OSError as error:
        raise HorizonsError(f"Horizons not reachable: {error}") from error

    return parse_vectors(payload)


def cache_path(name):
    return os.path.join(CACHE_DIR, f"{name}.json")


def save_cache(name, payload):
    """Stores a retrieval in the cache."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(cache_path(name), "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")


def load_cache(name):
    """Loads a cached retrieval."""
    path = cache_path(name)
    if not os.path.exists(path):
        raise HorizonsError(
            f"No cache named {name!r} in {CACHE_DIR}. A fetch command is "
            f"still missing (WI-015 in docs/work-items.md); manoeuvre caches "
            f"are produced by detect_maneuvers.py."
        )
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def available_caches():
    if not os.path.isdir(CACHE_DIR):
        return []
    return sorted(
        os.path.splitext(entry)[0]
        for entry in os.listdir(CACHE_DIR)
        if entry.endswith(".json")
    )


def state_arrays(record):
    """Returns location and velocity of a record as arrays."""
    return (
        np.array(record["location"], dtype=float),
        np.array(record["velocity"], dtype=float),
    )
