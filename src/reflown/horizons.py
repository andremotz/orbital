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

The caches are rebuilt by `fetch.py`, driven by the `reference` block of a
scenario (`<prog> fetch <scenario>`). Every file it writes carries a
`provenance` block with the query parameters, the retrieval time and the
header of the response, so a cache can be reproduced and checked against a
later Horizons solution.
"""

import datetime
import json
import os
import re
import urllib.parse
import urllib.request

import numpy as np

API_URL = "https://ssd.jpl.nasa.gov/api/horizons.api"
CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "horizons_cache")

# Sent with every request. Deliberately generic: the request identifies the
# program, not the person running it.
USER_AGENT = "reflown-horizons-fetch"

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

# Header fields of a VECTORS response, as "key: value" lines before $$SOE.
# They identify the solution the numbers came from -- the one thing a bare
# list of state vectors cannot tell you.
_HEADER_FIELDS = {
    "API VERSION": "api_version",
    "Target body name": "target_body",
    "Center body name": "center_body",
    "Start time": "start_time",
    "Stop  time": "stop_time",
    "Step-size": "step_size",
    "Output units": "output_units",
    "Reference frame": "reference_frame",
    "EOP file": "eop_file",
}

# "Target body name: Chandrayaan-3 (LANDER spacecraft) (-158)
#  {source: chandrayaan-3_lander_mer}" -- the braced part names the
# trajectory solution (a spacecraft kernel, or a planetary ephemeris
# such as DE441).
_SOURCE_PATTERN = re.compile(r"\{source:\s*(?P<source>[^}]+)\}")


class HorizonsError(RuntimeError):
    """The retrieval or the response from Horizons was unusable."""


def _resolve_body(body):
    """Translates a name into the Horizons identifier."""
    return BODY_IDS.get(body, body)


def query_parameters(body, start_time, stop_time, step_size, center):
    """The Horizons query as a plain mapping, without the API's quoting.

    This is what gets recorded as provenance: enough to repeat the retrieval
    byte for byte.
    """
    return {
        "COMMAND": _resolve_body(body),
        "CENTER": center,
        "START_TIME": start_time,
        "STOP_TIME": stop_time,
        "STEP_SIZE": step_size,
        "EPHEM_TYPE": "VECTORS",
        "VEC_TABLE": "2",
        "OUT_UNITS": "KM-S",
        "REF_PLANE": "ECLIPTIC",
        "OBJ_DATA": "NO",
        "MAKE_EPHEM": "YES",
    }


def build_query(body, start_time, stop_time, step_size, center):
    """Builds the query URL. Kept separate so that it remains testable."""
    parameters = {
        key: f"'{value}'"
        for key, value in query_parameters(
            body, start_time, stop_time, step_size, center
        ).items()
    }
    parameters["format"] = "text"
    return f"{API_URL}?{urllib.parse.urlencode(parameters)}"


def parse_metadata(payload):
    """Reads the header of a response: which solution produced these numbers.

    Unknown or missing fields are simply absent from the result -- the header
    is documentation, and a Horizons change to it must not break a retrieval.
    """
    header = payload.split("$$SOE", 1)[0]
    metadata = {}

    for line in header.splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        field = _HEADER_FIELDS.get(key.strip())
        if field is None or field in metadata:
            continue
        value = value.strip()
        match = _SOURCE_PATTERN.search(value)
        if match is not None:
            value = _SOURCE_PATTERN.sub("", value).strip()
            metadata[f"{field}_source"] = match.group("source").strip()
        metadata[field] = value

    return metadata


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


def download(url, timeout=60):
    """Fetches a URL as text. Needs a network connection."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read().decode("utf-8")
    except OSError as error:
        raise HorizonsError(f"Horizons not reachable: {error}") from error


def fetch_ephemeris(
    body, start_time, stop_time, step_size, center=SOLAR_SYSTEM_BARYCENTER, timeout=60
):
    """Fetches state vectors together with their provenance.

    Returns the records, the parsed response header and the query parameters
    that produced them.
    """
    parameters = query_parameters(body, start_time, stop_time, step_size, center)
    payload = download(
        build_query(body, start_time, stop_time, step_size, center), timeout=timeout
    )
    return parse_vectors(payload), parse_metadata(payload), parameters


def fetch_vectors(
    body, start_time, stop_time, step_size, center=SOLAR_SYSTEM_BARYCENTER, timeout=60
):
    """Fetches state vectors directly from Horizons. Needs a network connection."""
    records, _, _ = fetch_ephemeris(
        body, start_time, stop_time, step_size, center, timeout
    )
    return records


def retrieved_at():
    """Timestamp for a retrieval, in UTC and to the second."""
    return (
        datetime.datetime.now(datetime.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def cache_path(name, directory=None):
    return os.path.join(directory or CACHE_DIR, f"{name}.json")


def save_cache(name, payload, directory=None):
    """Stores a retrieval in the cache. Returns the path written."""
    path = cache_path(name, directory)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")
    return path


def load_cache(name, directory=None):
    """Loads a cached retrieval."""
    path = cache_path(name, directory)
    if not os.path.exists(path):
        raise HorizonsError(
            f"No cache named {name!r} in {os.path.dirname(path)}. Rebuild the "
            f"caches of a scenario with the `fetch` command."
        )
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def available_caches(directory=None):
    directory = directory or CACHE_DIR
    if not os.path.isdir(directory):
        return []
    return sorted(
        os.path.splitext(entry)[0]
        for entry in os.listdir(directory)
        if entry.endswith(".json")
    )


def state_arrays(record):
    """Returns location and velocity of a record as arrays."""
    return (
        np.array(record["location"], dtype=float),
        np.array(record["velocity"], dtype=float),
    )
