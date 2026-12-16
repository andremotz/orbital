"""Rebuilds a mission's Horizons caches from the scenario's `reference` block.

The cached ephemerides are the ground truth the whole verification rests on
(ADR-0007), but until now the code that produced them was gone: the files were
committed and that was that. A cache could neither be reproduced nor checked
against a newer Horizons solution.

This module closes that gap. For every cache a scenario declares it issues the
query the scenario prescribes and writes the result in the shape the readers
expect, plus a `provenance` block: the exact query parameters, the retrieval
time, and the header of the response -- including the identifier of the
trajectory solution the numbers came from.

Only this module and the burn detection go on the network. Everything else
reads the committed cache.
"""

import os

from orbital.horizons import (
    BODY_IDS,
    GEOCENTER,
    SOLAR_SYSTEM_BARYCENTER,
    HorizonsError,
    cache_path,
    fetch_ephemeris,
    load_cache,
    retrieved_at,
    save_cache,
)

# A single interval between START_TIME and STOP_TIME: Horizons reads a bare
# number as the number of intervals, so this returns exactly the two end
# points. Used for the initial state, where only the first one is wanted.
SINGLE_INTERVAL = "1"

CENTER_NAMES = {
    GEOCENTER: "geocentric",
    SOLAR_SYSTEM_BARYCENTER: "barycentric",
}


def _horizons_id(scenario, body_name):
    """The Horizons identifier of a scenario body."""
    reference = scenario.reference
    if reference is not None and body_name == reference.spacecraft:
        return reference.horizons_id
    if body_name in BODY_IDS:
        return BODY_IDS[body_name]
    raise HorizonsError(
        f"No Horizons identifier known for body {body_name!r}. Add it to "
        f"BODY_IDS, or name it as the scenario's reference spacecraft."
    )


def _center_for(scenario, body_name):
    """Spacecraft geocentric, celestial bodies barycentric -- see ADR-0007."""
    if body_name == scenario.reference.spacecraft:
        return scenario.reference.center
    return SOLAR_SYSTEM_BARYCENTER


def _query_record(body_name, parameters, metadata):
    return {"body": body_name, "parameters": parameters, "response": metadata}


def _provenance(queries):
    return {"fetched_at": retrieved_at(), "queries": queries}


def _trim(record, fields):
    if not fields:
        return record
    return {key: record[key] for key in fields if key in record}


def fetch_trajectory(scenario, spec, timeout=60):
    """The spacecraft's flown trajectory on the grid the scenario asks for."""
    reference = scenario.reference
    body = reference.spacecraft
    records, metadata, parameters = fetch_ephemeris(
        _horizons_id(scenario, body),
        reference.start,
        reference.stop,
        spec.step,
        center=_center_for(scenario, body),
        timeout=timeout,
    )

    return {
        "center": CENTER_NAMES.get(reference.center, reference.center),
        "step": spec.step,
        "source": f"JPL Horizons {reference.horizons_id}",
        "provenance": _provenance([_query_record(body, parameters, metadata)]),
        "records": [_trim(record, spec.fields) for record in records],
    }


def fetch_initial_state(scenario, spec, timeout=60):
    """Every body's state at the scenario epoch.

    One query per body, all on the same instant. The spacecraft comes
    geocentrically and the celestial bodies barycentrically, exactly as the
    scenario files store them.
    """
    reference = scenario.reference
    states = {}
    queries = []
    epoch_jd = None

    for body in scenario.bodies:
        records, metadata, parameters = fetch_ephemeris(
            _horizons_id(scenario, body.name),
            reference.start,
            reference.stop,
            SINGLE_INTERVAL,
            center=_center_for(scenario, body.name),
            timeout=timeout,
        )
        record = records[0]
        if epoch_jd is None:
            epoch_jd = record["jd"]
        elif record["jd"] != epoch_jd:
            raise HorizonsError(
                f"{body.name} came back for JD {record['jd']}, not {epoch_jd}"
            )
        states[body.name] = {
            "location": record["location"],
            "velocity": record["velocity"],
        }
        queries.append(_query_record(body.name, parameters, metadata))

    others = ", ".join(
        body.name for body in scenario.bodies if body.name != reference.spacecraft
    )
    return {
        "epoch": scenario.epoch,
        "jd": epoch_jd,
        "frame": (
            f"Ecliptic J2000; {others} relative to the solar-system "
            f"barycentre, {reference.spacecraft} geocentric"
        ),
        "source": reference.source
        or f"JPL Horizons {reference.horizons_id} ({reference.spacecraft})",
        "provenance": _provenance(queries),
        "states": states,
    }


def fetch_maneuvers(scenario, spec, timeout=60):
    """Derives the burn profile -- a computation, not a plain retrieval.

    Takes markedly longer than the other caches: it propagates the model
    across every sampling interval of the mission.
    """
    from orbital.detect_maneuvers import run_detection

    reference = scenario.reference
    payload = run_detection(
        _horizons_id(scenario, reference.spacecraft),
        reference.start,
        reference.stop,
        spec.step,
        threshold=spec.threshold if spec.threshold is not None else 5.0,
        probe_mass=scenario.body(reference.spacecraft).mass,
        timeout=timeout,
    )
    payload["probe"] = reference.spacecraft
    payload["horizons_id"] = reference.horizons_id
    payload["provenance"] = {
        "fetched_at": retrieved_at(),
        "derived_from": (
            "burn detection against the flown trajectory, see ADR-0008; the "
            "queries are the ones listed above as start/stop/step"
        ),
    }
    return payload


BUILDERS = {
    "initial_state": fetch_initial_state,
    "trajectory": fetch_trajectory,
    "maneuvers": fetch_maneuvers,
}


def compare_positions(existing, rebuilt):
    """Largest positional difference between two trajectory caches, in metres.

    Horizons re-releases orbit solutions, so a re-fetch need not reproduce a
    committed cache exactly. This says by how much it differs.
    """
    import numpy as np

    by_jd = {record["jd"]: record["location"] for record in existing.get("records", [])}
    worst = 0.0
    shared = 0
    for record in rebuilt.get("records", []):
        other = by_jd.get(record["jd"])
        if other is None:
            continue
        shared += 1
        worst = max(
            worst, float(np.linalg.norm(np.array(record["location"]) - np.array(other)))
        )
    return worst, shared, len(by_jd)


def fetch_scenario(
    scenario,
    only=None,
    kinds=None,
    output_dir=None,
    refresh=False,
    compare=False,
    timeout=60,
    report=print,
):
    """Rebuilds the caches a scenario declares. Returns the paths written."""
    reference = scenario.reference
    if reference is None:
        raise HorizonsError(
            f"Scenario {scenario.name!r} has no 'reference' block, so there is "
            f"nothing to fetch. See docs/specs/scenario-format.md."
        )

    written = []
    for spec in reference.caches:
        if only and spec.name not in only:
            continue
        if kinds and spec.kind not in kinds:
            report(f"  {spec.name}: skipped ({spec.kind})")
            continue

        path = cache_path(spec.name, output_dir)
        if os.path.exists(path) and not (refresh or compare):
            report(f"  {spec.name}: exists, left alone (use --refresh to replace)")
            continue

        report(f"  {spec.name}: fetching {spec.kind} ...")
        payload = BUILDERS[spec.kind](scenario, spec, timeout=timeout)

        if compare:
            _report_comparison(spec, payload, output_dir, report)
            continue

        written.append(save_cache(spec.name, payload, output_dir))
        report(f"  {spec.name}: {written[-1]}")

    return written


def _report_comparison(spec, payload, output_dir, report):
    try:
        existing = load_cache(spec.name, output_dir)
    except HorizonsError:
        report(f"  {spec.name}: nothing to compare against")
        return

    if spec.kind != "trajectory":
        report(f"  {spec.name}: comparison only implemented for trajectories")
        return

    worst, shared, total = compare_positions(existing, payload)
    rebuilt = len(payload.get("records", []))
    report(
        f"  {spec.name}: {rebuilt} records against {total} committed, {shared} "
        f"epochs shared, largest position difference {worst:,.1f} m "
        f"({worst / 1e3:,.3f} km)"
    )
    if rebuilt != total:
        # A query span that no longer matches: the positions can still agree
        # to the metre while the grid has grown or shrunk at the end.
        report(
            f"  {spec.name}: the record count differs -- check 'start', 'stop' "
            f"and 'step' in the scenario's reference block"
        )
