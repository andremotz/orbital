# Work items

Backlog as of 2026-12-17. WI-001 (CI), WI-002 (`pyproject.toml`), WI-003
(statements that were no longer true), WI-004 (ruff), WI-013 (translate to
English), WI-005 (package layout), WI-006 (single CLI), WI-023 (docs
site), WI-024 (web demo), WI-015 (fetch command and cache provenance),
WI-009 (mission-agnostic tools) and WI-025 (a third mission) are done. Items are ordered by
priority within each group. Sizes: **S** ≤ half a day, **M** 1–2 days,
**L** more.

A work item is done when its acceptance criteria hold and the test suite is
green. Done items are removed from this file; the commit message carries the
ID.

## Decision: the project is renamed to `reflown`

André decided on 2026-12-16 that `andremotz/orbital` becomes
`andremotz/reflown` — one name everywhere, from the GitHub repository to
`pip install reflown`, `import reflown` and `reflown verify chandrayaan2`.
It must land before v0.1.0 is tagged: there is no release, tag or PyPI
package yet, so nobody depends on the name, and after a launch the same
change would break links, installs and citations. WI-026 carries the work.

Licence, PyPI publication, the `reflown.space` domain and a Zenodo DOI are
separate decisions and are **not** part of that work item.

Source for WI-026 to WI-032: the engineering handovers
`~/Development/orbital-marketing/uebergabe/2026-12-16-rename-to-reflown.md`
(file-by-file rename checklist) and `2026-12-17-reflown-dev.md` (this
intake). Report back to that project per item: dev ID, priority, blocker,
source, test criterion, and later the actual state.

| ID | Title | Size | Depends on |
|---|---|---|---|
| **P0 — before launch** | | | |
| [WI-026](#wi-026-rename-the-project-to-reflown) | Rename the project to `reflown` | M | – |
| [WI-027](#wi-027-pre-release-validation) | Pre-release validation | M | WI-026 |
| [WI-028](#wi-028-extend-the-browser-replay) | Extend the browser replay | L | WI-026 |
| [WI-029](#wi-029-measure-the-way-into-the-demo) | Measure the way into the demo | M | WI-028 |
| **P1 — before the joint recording** | | | |
| [WI-030](#wi-030-reproducible-mission-export) | Reproducible mission export | L | WI-007 |
| [WI-031](#wi-031-reproduce-the-artemis-ii-return-leg-deviation) | Reproduce the Artemis II return-leg deviation | M | – |
| [WI-032](#wi-032-triage-mission-candidates-for-the-series) | Triage mission candidates for the series | M | – |
| **Next — structure** | | | |
| [WI-007](#wi-007-simulation-run-object) | `Simulation` run object | L | – |
| [WI-008](#wi-008-no-silent-backend-fallback-no-prints-in-library-code) | No silent backend fallback, no prints in library code | S | – |
| [WI-010](#wi-010-pin-the-readmes-numbers-with-tests) | Pin the README's numbers with tests | M | – |
| [WI-011](#wi-011-honour-burn-durations-exactly) | Honour burn durations exactly | M | – |
| [WI-012](#wi-012-make-mission-runs-fast) | Make mission runs fast | M | WI-007 |
| [WI-014](#wi-014-scenario-schema-and-format-version) | Scenario schema and format version | S | – |
| **Later — physics and features** | | | |
| [WI-016](#wi-016-targeting-for-artemis-ii) | Targeting for Artemis II | M | WI-007 |
| [WI-017](#wi-017-event--and-orbit-based-milestones) | Event- and orbit-based milestones | M | WI-007 |
| [WI-018](#wi-018-multi-parameter-targeting-and-low-lunar-orbit) | Multi-parameter targeting and low lunar orbit | L | WI-016, WI-017 |
| [WI-019](#wi-019-cockpit-and-3d-view) | Cockpit and 3D view | L | – |
| [WI-020](#wi-020-error-budget-and-further-perturbations) | Error budget and further perturbations | L | WI-010 |
| [WI-021](#wi-021-collision-response) | Collision response | S | WI-007 |
| [WI-022](#wi-022-repository-hygiene) | Repository hygiene | S | – |

---

## P0 — before launch

### WI-026: Rename the project to `reflown`

**Why / what.** The decision above. Walk the file-by-file checklist in
`2026-12-16-rename-to-reflown.md` against current `master` before starting —
it was written against an older HEAD and the tree has since gained
`orbital fetch`, `src/orbital/fetch.py`, the Chandrayaan-3 scenario and its
caches. Scope: GitHub repository, the local `origin` remote, the Python
package and CLI, the Rust binding (`orbital._kernel`, `orbital_rust_kernel`,
`Cargo.lock`), CI workflows, documentation, Pages, the demo page, and the
citation metadata.

Do **not** assume GitHub redirects Pages. It redirects the repository URL
(web and git), but `andremotz.github.io/orbital/` will return 404 and the
site moves to `andremotz.github.io/reflown/`. Every link to the docs and the
demo has to move in the same change. No compatibility shim for the old
import name — there are no users yet. Existing ADRs are historical records:
fix commands and paths that would otherwise be wrong, leave their reasoning
alone, and add a short new ADR recording the rename.

**Blocker.** None technically. The GitHub rename itself is André's action
(web UI or `gh repo rename reflown`).

**Acceptance.** `git grep -i orbital` returns only legitimate uses (orbital
mechanics, "orbital elements", historical ADR text, the CHANGELOG entry
about the rename). In a fresh venv,
`pip install "reflown[viz] @ git+https://github.com/andremotz/reflown"`
works with and without a Rust toolchain, and `reflown list` and
`reflown verify chandrayaan2` run. Full suite, Rust parity tests and
`mkdocs build --strict` green in CI. Docs site and demo live under
`andremotz.github.io/reflown/`. Afterwards report the new public URLs, the
commit and the real installation paths back to the marketing project — it
treats `reflown` as "not yet true" and will not use the name in any post
until then.

### WI-027: Pre-release validation

**Why / what.** Before v0.1.0 is tagged, verify the things a first-time user
hits, rather than assuming them: a fresh installation with and without a
Rust toolchain, an English CLI end to end, Python/Rust parity, every bundled
scenario loading, and a strict docs build. Check that the version in
`pyproject.toml`, `CITATION.cff` and `CHANGELOG.md` agree with the tag.

Download counts may only be reported for assets that actually exist — a
GitHub release asset or the project's own PyPI package. Until one of those
exists, the honest answer to "how many downloads" is that it is not
measurable.

**Blocker.** WI-026 (validate the renamed artefacts, not the old ones).

**Acceptance.** A documented checklist run whose output is recorded, all
three missions verifying with exit 0 from a fresh install, and the version
numbers consistent across the three files.

### WI-028: Extend the browser replay

**Why / what.** Extend the existing `docs/demo/index.html` — it already has
play/scrub and two missions — rather than building a second viewer. Keep the
page labelled as a replay of a recorded run.

Wanted: a mobile entry view that gets to the interesting manoeuvre in one
tap; stable deep links such as `demo/?mission=artemis2&event=tli`, with
invalid ids caught and unknown campaign parameters tolerated rather than
fatal; Chandrayaan-3 added, with a comparison against Chandrayaan-2; the
full lunar arc and the return leg; and a reference/model toggle. Readable at
360 px wide, a comprehensible error when data fails to load, and tests that
exercise the new Pages sub-path.

An installation-free in-browser *simulation* with an adjustable parameter is
a separate, later evaluation — not this item, and never to be conflated with
the replay.

**Blocker.** WI-026 for the new Pages sub-path; otherwise the link tests
have to be rewritten twice.

**Acceptance.** Deep links resolve to the named mission and event, an
invalid id degrades gracefully instead of breaking the page, the page is
usable at 360 px, Chandrayaan-3 and the comparison render, and the demo
tests pass against the new path.

### WI-029: Measure the way into the demo

**Why / what.** Make the path profile → demo → first real playback start →
manoeuvre seen → repository measurable, so claims about reach are based on
something. Aggregate **only** if a data-minimising measurement is actually
set up; without a backend the honest status is "not available", stated as
such rather than estimated.

Proposed definitions, to keep the numbers meaningful: `replay_start` fires
only after a user action **and** the first rendered progress, once per
loaded replay — not on autoplay and not on reload. A user's own simulation
run would be a separate `simulation_complete` event and must never be
equated with a replay start. Do not switch on any tracker for marketing
purposes alone.

**Blocker.** Needs a decision from André on whether any measurement backend
is wanted at all. Until then this item stays specified but unimplemented.

**Acceptance.** Either a documented, data-minimising measurement whose event
definitions match the above, or an explicit written "not measurable" with
the reason.

## P1 — before the joint recording

### WI-030: Reproducible mission export

**Why / what.** Video and demo both need the same exported run, and it has
to be reproducible months later. Agree one versioned export format, built on
the existing tools and on WI-007 rather than beside them.

The manifest must carry: commit, backend, time system, t0, frame, units,
body ids, source/cache, what was actually flown versus planned, reference
and simulation sampled at the **same** epochs, body trajectories, events,
Δv, target versus actual values, and the known limits. No extrapolation
past the end of the data.

**Blocker.** WI-007 (`Simulation` run object) — without it the export would
re-create the per-evaluation scenario reloading it is meant to remove.

**Acceptance.** Artemis II and both Chandrayaan scenarios export without
hard-coded indices, and Δv and position error are reported separately, not
rolled into one figure.

### WI-031: Reproduce the Artemis II return-leg deviation

**Why / what.** The marketing project recorded a return-leg deviation in
`~/Development/orbital-marketing/wiki/work/WI-007-rueckflug.md`. Reproduce
it independently before any of it is said on camera. Investigate step size,
epoch alignment, the lunar reference, and missing forces or manoeuvres.

Report back verified statements **with** their limitations. Both Chandrayaan
missions form one editorial episode but stay separate simulation runs;
supply the comparison quantity and the numbers that hold up.

**Blocker.** None.

**Acceptance.** The deviation is reproduced or refuted with a stated cause,
and every number handed back names its own uncertainty and what it does not
show.

### WI-032: Triage mission candidates for the series

**Why / what.** Decide which missions are feasible before the single
recording, not eight new frameworks. Candidates named for S01: Apollo 11,
HGS-1/AsiaSat 3 (or another rescue), Voyager 1/2 Grand Tour,
Cassini–Huygens, Mercury orbit versus a Jupiter flyby, and Artemis III
strictly as a dated plan. Keep Artemis I, Apollo 8/13, CAPSTONE, Parker,
BepiColombo and Rosetta on the list.

Per candidate, settle four things first: data access, model gaps, a feasible
time window, and visual evidence. A historical or planned trajectory without
a complete reference must never be listed as validated. Where data is
missing, name the blocker instead of carrying the candidate forward. The
catalogue is `~/Development/orbital-marketing/wiki/missionen.md`.

**Source triage delivered 2026-12-17** (marketing, for reference — not yet
independently checked here): `uebergabe/missionen/WI-018.md`,
`recherche/missionen/WI-018.md` and `wiki/serie/auswahl.md`, all under
`~/Development/orbital-marketing/`. What they settle:

- **NEAR** is the first well-documented rescue case — the one to look at first.
- **HGS-1** and **ISEE-3/ICE** stay separate candidates, not folded into the
  same rescue episode.
- **Mercury versus Jupiter** is a comparison of two orbit insertions,
  MESSENGER against Juno — not a flyby.
- **No cost ranking** is implied by that ordering.
- **Artemis III** remains a dated plan only, never listed as validated.

**Blocker.** Horizons coverage is unknown per candidate until queried — the
lookup API is the first step, as it was for Chandrayaan-3.

**Acceptance.** A written verdict per candidate with the four points
answered, and marketing has the episode suitability before the recording.

## Next — structure

### WI-007: `Simulation` run object

**Why / what.** ADR-0014 and [specs/simulation-run-api.md](specs/simulation-run-api.md),
migration steps 1–4.

A concrete bug this removes: `MassiveObject.copy()` shares `Maneuver` objects
between copies, so the Python and the Rust run of the benchmark share ignition
state.

**Acceptance.** `targeting.py` no longer reloads the JSON per evaluation.
A test runs the same scenario object twice and gets identical results. A test
shows two simulations of one scenario do not influence each other. `reset()`
and `copy()` are gone.

### WI-008: No silent backend fallback, no prints in library code

**Why.** `RustAcceleratedIntegrator.calculate_states_batch` catches every
exception from the kernel, prints a warning and continues in Python — for the
rest of that step only, on every step. A kernel bug becomes a slow run with
plausible output. `rust_integration.py` also prints at import time and on
every integrator construction (visible as noise in the test output).

**What.** Fall back only at construction time, only on `ImportError`. Let
kernel errors propagate. Replace `print` with `logging`. Expose which backend
is active.

**Acceptance.** Test: a kernel call that raises makes the step raise. Test
output is free of backend banners.

### WI-010: Pin the README's numbers with tests

**Why.** The headline results — 545 km after three days ballistic, Artemis II
apogee 1.4 % off, TLI detected at 388.3 m/s, closest approach 16,266 km — are
asserted only loosely, if at all: < 1,000 km, < 3 %, ± 2 m/s, and the closest
approach only through a ± 6,000 km milestone. A change can make them markedly
worse without failing anything, and nothing updates them when a change makes
them better.

**What.** Regression tests with explicit bounds for each number. Emit the
numbers as JSON from the verification run and generate the README table from
it (or at least have a test compare the two). Promote Artemis II's
maximum-distance milestone to `verified` with a tolerance that reflects the
1.4 %; today the scenario has no `verified` milestone at all.

**Acceptance.** Worsening the model (e.g. disabling J2) fails a named test.

### WI-011: Honour burn durations exactly

**Why.** Thrust is sampled at the start of a step and held for the step, so
burns last a whole number of steps: the published 355 s TLI runs for 360 s
(+1.4 % Δv for a `delta_v` burn). Trigger times are quantised the same way.

**What.** Either split the step at burn boundaries (two sub-steps), or scale
the thrust in the first and last step by the covered fraction. Make the
choice in both kernels' callers, since thrust is assembled in Python.

**Acceptance.** Test: a `delta_v` burn of 355 s at a 60 s step delivers its Δv
to within 0.1 % in free space. Parity tests still pass.

### WI-012: Make mission runs fast

**Why.** The Rust step is 5.8× faster than Python, about 15× with J2, but a
Chandrayaan-2 run with its six manoeuvres gains only 1.8× (3.25 s → 1.79 s for
20,000 steps, freshly loaded scenario per run). Before every step Python
checks every pending periapsis trigger — osculating elements and time to
periapsis — at roughly 85 µs per step against 4.5 µs for the Rust step; a
profile puts ~93 % of the run there. The array gathering and copying at the
boundary come second.

**What.**

1. Make the trigger check cheap: skip a trigger before its `after` time
   (today the elements are computed from t = 0 to count passes), and compute
   elements once per step and reference body, not once per trigger.
2. Then the boundary: borrow the NumPy arrays (`PyReadonlyArray`) instead of
   copying, write into caller-provided arrays, and add `rk4_steps(…, n)` for
   coasts between trigger windows, per
   [specs/simulation-run-api.md](specs/simulation-run-api.md) §6.
3. A benchmark command that loads the scenario afresh for every run, with
   results recorded in `RUST_INTEGRATION.md`. (`PerformanceBenchmark` runs on
   copies that share manoeuvre objects, so the second run finds them already
   fired.)

**Acceptance.** A Chandrayaan-2 mission run gains at least 4× over pure
Python. Parity tolerances unchanged. A full targeting search is measurably
faster.

### WI-014: Scenario schema and format version

**Why.** Unknown keys are silently ignored, so `"durration"` on an optional
key or `"targetApoapsis"` goes unnoticed. There is no version to migrate from.
A massive body without `mu` silently falls back to G × mass (ADR-0003).

**What.** `format_version` at top level. A JSON Schema generated from, or
checked against, [specs/scenario-format.md](specs/scenario-format.md).
Documentation-only keys move under a `meta` object per element so everything
outside `meta` can be validated strictly. Warn when a body with other bodies
orbiting it has no `mu`. Parse `epoch` into a real time value.

**Acceptance.** A scenario with an unknown key outside `meta` is rejected with
the key's path. Both shipped scenarios validate.

---

## Later — physics and features

### WI-016: Targeting for Artemis II

**Why.** Artemis II still replays measured Δv (ADR-0010) and ends 1.4 % off
in maximum distance; non-TLI burns are smeared over ten-minute detection
windows.

**What.** Give the TLI a target and search it. A free return is not an
apoapsis problem — target perilune distance (8,282 km) or entry-interface
radius instead, which needs WI-017's events.

**Acceptance.** Closest-approach and maximum-distance milestones are
`verified`.

### WI-017: Event- and orbit-based milestones

**Why.** A milestone is "distance d at time t". With event-triggered burns the
time itself is uncertain, which forces tolerances like ± 6,000 km on a
17,000 km capture orbit — it cannot distinguish a good capture from a poor
one.

**What.** Milestone kinds on top of the event stream: closest approach to a
body (distance, within a time window), bound orbit around a body with
periapsis/apoapsis ranges, maximum distance, time of event. Keep the existing
kind for compatibility.

**Acceptance.** Chandrayaan-2 capture is asserted as "bound around the Moon,
apsides within x". The three Artemis II milestones are expressed as events.

### WI-018: Multi-parameter targeting and low lunar orbit

**Why.** The captured orbit is 16,445 × 17,878 km against 114 × 18,072 km
flown. One parameter (TLI apoapsis) cannot control both arrival distance and
phasing, and the lunar-orbit lowering burns are not modelled.

**What.** Target periapsis as well as apoapsis; add triggers for apoapsis and
sphere-of-influence entry; a differential-correction (shooting) solver over
several manoeuvre parameters with a B-plane or perilune target; model the
four lunar-bound burns. Replace the "searched TLI apoapsis" stand-in with a
physical target. Parallelise the grid stage.

**Acceptance.** Perilune after LOI within 500 km of flown; final orbit within
10 % of 114 × 18,072 km → later 100 km circular.

### WI-019: Cockpit and 3D view

**Why.** README "in progress" since the first commits: zoom and focus control,
distances, polar coordinates; and every view still projects onto the ecliptic
although the simulation is 3D.

**What.** One viewer: focus on any body, body-centred and rotating
(Earth–Moon) frames, time-warp control, a panel with osculating elements,
distances and next-burn countdown, a 3D or switchable-plane view, markers for
events. Overlay of the reference trajectory.

**Acceptance.** Following Chandrayaan-2 from launch to capture is possible
without editing code.

### WI-020: Error budget and further perturbations

**Why.** "A few m/s per perigee pass are still unaccounted for". Before adding
physics, find out what the 545 km / 3 days is made of.

**What.**

1. Step-size study (60 s / 10 s / 1 s) on the ballistic phase — separates
   truncation from modelling error and decides ADR-0015.
2. Estimate each missing term's magnitude along the real trajectory: J3/J4
   and tesseral terms, drag at the ~170 km perigee, solar radiation pressure,
   Jupiter and Venus, lunar J2, relativistic correction.
3. Implement in order of size, each in both kernels with parity tests.
4. Check Earth's pole: a fixed J2000 pole ignores precession/nutation since
   2000 — quantify.

**Acceptance.** A table in the docs: term, magnitude, effect on the 3-day
error. The ballistic error drops, and the bound in WI-010 is tightened.

### WI-021: Collision response

**Why.** Impacts are detected and stop the run in `verification.py`, but the
viewers keep integrating through the singularity.

**What.** Handle a collision in the run object: stop, or mark the smaller body
as landed/destroyed and remove it from the integration. Emit an event.
Detect between steps as well (a fast body can tunnel through a small one in
60 s).

**Acceptance.** A probe aimed at the Moon ends with a `collision` event in
every front end, with no non-finite states.

### WI-022: Repository hygiene

- **Binary assets.** `docs/animations/` is 13 MB and every regeneration adds
  another copy to history. Commit only the GIFs shown in the README, or move
  media to Git LFS / release assets.
- **`.gitignore`** is the generic Python template (Django, Flask, Scrapy,
  Celery …). Trim it; add `rust_kernel/target/`, `.venv/`, `.ruff_cache/`.
- **LICENSE** is the full GPL text; state the SPDX id in
  `pyproject.toml`/`Cargo.toml` once the licence decision (GPL vs MIT) is
  made. The README states GPLv3 since 2026-12.
- **CONTRIBUTING.md**: setup, how to run the layers of verification, how to
  add a scenario, commit conventions, the ADR/spec/work-item workflow.
- ~~CHANGELOG.md~~ (done 2026-12-16; the `v0.1.0` tag follows the merge).
- ~~CITATION / data attribution~~ (CITATION.cff, done 2026-12-16).
- ~~README: result and animation first~~ (done 2026-12-16).
- ~~Dependabot~~ for pip, cargo and GitHub Actions (done 2026-12-16).
- **Type hints** on the public API and a `mypy`/`pyright` job, once WI-007 has
  settled the shapes.
- **Move to `pytest`**: parametrised tests, markers for slow tests (the suite
  takes ~40 s, most of it full mission runs) and for tests needing the kernel.
