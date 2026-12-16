# ADR-0018: Scenarios declare their reference data and caches carry provenance

- Status: Accepted
- Date: 2026-12-16

## Context

ADR-0007 made JPL Horizons the ground truth and committed the retrievals as
JSON. Two things were left open, and both bit.

The code that produced the caches was gone: the files were in the repository
and that was that. They could neither be reproduced nor compared against a
newer Horizons solution, and a cache file recorded only its centre and its
step size — not the query, not when it was fetched, not which trajectory
solution the numbers came from. ADR-0007 already named this as a gap.

At the same time the knowledge of what a mission's reference data *is* lived
in the tools: the spacecraft was "the first body with manoeuvres", the cache
name was `<scenario key>_truth`, the mission span was a pair of module-level
constants in the burn detection. A third mission therefore meant code
changes, not data.

## Decision

- A scenario carries a `reference` block: the spacecraft and its Horizons id,
  the query span, the centre, and the list of cache files the mission needs
  with their kind and grid (`docs/specs/scenario-format.md` §6). `scenario.py`
  validates it.
- `fetch.py` rebuilds those files from that block, driven by
  `<prog> fetch <scenario>`. It is the only module besides the burn detection
  that goes on the network.
- Every file it writes carries a `provenance` object: the query parameters,
  the UTC retrieval time, and the parsed response header — including
  `target_body_source`, the identifier of the trajectory solution Horizons
  answered from.
- Requests go out with a generic `User-Agent` (`orbital-horizons-fetch`) and
  a timeout; a failed retrieval is reported, not dumped as a traceback.
- The caches committed before this ADR are left as they are. Rewriting them
  would have changed the ground truth of every published number for the sake
  of a header.

## Consequences

- A mission's reference data becomes data. Adding a mission needs a scenario
  file and a fetch run.
- A re-fetch can be compared against the committed cache
  (`fetch --compare`): for both existing missions it reproduces every record
  of every trajectory cache, and the initial states, to the last digit.
- Caches now differ in shape: the two existing missions have no provenance,
  anything fetched from here on does. Nothing fails on either, because the
  readers ignore the block.
- Staleness is detectable but not detected: comparing a cache's recorded
  solution against the current one is still a manual step.
- The provenance block adds a few kilobytes per file, and roughly one line
  per query — negligible against the records themselves.
