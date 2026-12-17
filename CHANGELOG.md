# Changelog

All notable changes to this project are documented here. The format
follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions
follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Renamed

- The project is called `reflown` (WI-026, ADR-0019). The package and import
  name (`orbital` → `reflown`), the console script (`orbital` → `reflown`),
  the Rust crate (`orbital_rust_kernel` → `reflown_rust_kernel`), the
  extension module (`orbital._kernel` → `reflown._kernel`), the environment
  variables (`ORBITAL_REQUIRE_RUST` → `REFLOWN_REQUIRE_RUST`,
  `ORBITAL_LIVE_HORIZONS` → `REFLOWN_LIVE_HORIZONS`) and the Horizons
  `User-Agent` all change with it. There is no compatibility shim for the old
  import name. The repository is now
  [github.com/andremotz/reflown](https://github.com/andremotz/reflown); the
  docs site and the demo moved to
  [andremotz.github.io/reflown/](https://andremotz.github.io/reflown/) — the
  old Pages URL is gone, not redirected. Simulation results are unchanged.

### Changed

- A mission is data: the verification, the burn detection and the target
  search take the spacecraft, the reference cache, the mission span, the
  modelled bodies and the search bounds from the scenario instead of
  hard-coding them (WI-009). `reflown detect-burns` and `reflown target` now
  take a scenario key and default everything else from it.

### Added

- Chandrayaan-3 as a third mission, added as data alone — a scenario file
  and the Horizons caches the fetch command wrote for it (WI-025). Ballistic
  tracking 82 km over 0.75 days; capture into a bound lunar orbit of about
  12,500 × 19,800 km against the 1,903 × 19,786 km flown.
- `fetch` subcommand: rebuilds the Horizons caches a scenario declares in its
  new `reference` block, and records the query parameters, the retrieval time
  and the response header — including the trajectory-solution identifier — in
  every file it writes (ADR-0018, WI-015). `--compare` re-fetches and reports
  the difference from the committed cache instead of replacing it; for both
  existing missions the difference is zero.

## [0.1.0] — 2026-12-16

First tagged release. Everything before this lived on master without
versions; the highlights, in the order they were built:

### Added

- RK4 integration of all bodies simultaneously (fixed 60 s step), 3D state
  vectors in the ecliptic J2000 frame, standard gravitational parameters
  (GM) and Earth's J2 oblateness.
- Missions as JSON scenarios with provenance and known limitations
  (Chandrayaan-2, Artemis II), real initial states and flown trajectories
  from JPL Horizons, cached for offline runs.
- Burn profiles derived from the flown trajectories (`reflown
  detect-burns`): all six published ISRO manoeuvres recovered to within
  minutes; Artemis II's TLI at 388.3 m/s against the published 388 m/s.
- Closed-loop targeting: burns name a target apoapsis and solve their Δv at
  ignition; `reflown target` searches the trans-lunar injection target.
- Layered verification (`reflown verify`): analytic kernel checks, mission
  milestones (`verified` vs `aspirational`), and tracking against the real
  trajectory — ballistic phase within 545 km after three days.
- Optional Rust kernel (PyO3) for the RK4 step, held to the Python
  reference by parity tests (1e-12 one step, 1e-9 over 5,000 steps).
- Installable package (`pip install .`) with src layout, bundled scenario
  and ephemeris data, and the Rust kernel as an optional extension module
  built by setuptools-rust.
- One CLI: `reflown list | verify | run | target | detect-burns | bench`;
  one matplotlib viewer with a Python/Rust backend switch.
- CI across Python 3.10–3.14 on Linux and macOS: ruff, the full suite with
  the kernel required, and both mission verifications.
- Architecture decision records, specs and a work-item backlog under
  `docs/`.

### Changed

- The whole project speaks English (ADR-0012); translation commits are
  listed in `.git-blame-ignore-revs`.

### Removed

- The pygame viewers and the duplicated matplotlib entry points — one
  viewer remains, with the backend as an option.

[Unreleased]: https://github.com/andremotz/reflown/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/andremotz/reflown/releases/tag/v0.1.0
