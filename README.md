# reflown

[![CI](https://github.com/andremotz/reflown/actions/workflows/ci.yml/badge.svg)](https://github.com/andremotz/reflown/actions/workflows/ci.yml)

**An N-body simulator that flies real lunar missions — Chandrayaan-2,
Chandrayaan-3 and Artemis II — against JPL Horizons ground truth, and
reports honestly how close it gets.**

![Chandrayaan-2 — simulation (orange) against the actually flown trajectory (blue)](docs/animations/chandrayaan2.gif)

The spiral is ISRO's Chandrayaan-2 climbing to the Moon: five perigee burns
walking the apogee outwards, the trans-lunar injection, and capture into
lunar orbit. Orange is this simulation; blue is what the spacecraft actually
flew, from JPL Horizons.

- Starting from the real initial state, the purely ballistic phase tracks
  reality to **545 km after three days** — on an orbit swinging between
  6,550 and 51,500 km altitude, and before any engine fires, so the only
  thing being measured is the physics.
- The burn profile is **derived from the flown trajectory**, not transcribed
  from press releases — and recovers **all six published ISRO manoeuvres to
  within minutes**. The same method finds Artemis II's trans-lunar injection
  at **388.3 m/s where NASA published 388 m/s**.
- Every number above is checked on every CI run. Milestones the model cannot
  reach yet are labelled `aspirational` in the scenario files, not hidden.

**[▶ Replay demo in the browser](https://andremotz.github.io/reflown/demo/)** ·
**[Documentation](https://andremotz.github.io/reflown/)**

## Quickstart

```bash
pip install "reflown[viz] @ git+https://github.com/andremotz/reflown"
```

```python
import reflown

scenario = reflown.load_scenario("chandrayaan2")
results, collision = reflown.verify(scenario)
for result in results:
    print(result.milestone.name, "ok" if result.within_tolerance else "missed")
```

Or on the command line:

```bash
reflown verify chandrayaan2   # milestone and tracking report against JPL Horizons
reflown run artemis2          # watch it fly (matplotlib)
reflown list                  # what ships with the package
```

Only numpy is required; `viz` adds matplotlib for the viewer and figures,
`targeting` adds scipy for the target search. When a Rust toolchain is on
the PATH, the install also builds the optional Rust kernel — without one
you get the identical pure-Python path (see
[RUST_INTEGRATION.md](RUST_INTEGRATION.md)).

## What is inside

- RK4 integration of all bodies simultaneously, fixed 60 s step, 3D state
  vectors in the ecliptic J2000 frame — the Moon's orbit carries its real
  5.145° tilt.
- Standard gravitational parameters (GM) instead of G × mass, and Earth's
  J2 oblateness.
- Missions as JSON scenarios with sources and known limitations recorded
  next to the values (`src/reflown/scenarios/`).
- Real initial states and flown trajectories from JPL Horizons, cached in
  the repository so everything runs offline.
- An optional Rust kernel (PyO3) for the RK4 step, held to the Python
  reference by parity tests — 1e-12 relative for one step, 1e-9 over 5,000
  steps, not bit-identical since the summation order differs. The step
  itself is 5.8x faster (about 15x with J2); a full mission run gains only
  1.8x, because the manoeuvre logic stays in Python.
- Verification in layers: analytic kernel checks, mission milestones, and
  tracking against the real trajectory.

The design decisions behind all of this are written down in
[docs/adr/](docs/adr/README.md); the backlog with acceptance criteria is
[docs/work-items.md](docs/work-items.md).

## How well does it actually work?

`reflown verify chandrayaan2` compares a run against the real Chandrayaan-2
trajectory from JPL Horizons. Starting from real initial states, the purely
ballistic phase tracks reality to **545 km after three days**. That number
is the model's own accuracy, uncontaminated by guidance: no engine has
fired yet.

After the burns start, the run no longer tracks the recorded trajectory
point for point — it flies its own mission to the same target orbits, and
arrives. Telling those two questions apart is exactly what the layered
verification is for.

| | before targeting | after |
|---|---|---|
| closest approach to the Moon | 189,063 km | **16,266 km** |
| Moon's Hill radius | 61,524 km | — |
| captured into lunar orbit | no | **yes**, 16,445 × 17,878 km |

The capture milestone is marked `verified` — it is checked on every run and
fails the build if missed. One honest caveat, recorded in the scenario's
limitations: the real mission then descended to 114 × 18,072 km; the
descent burns are not modelled.

## Artemis II

![Artemis II free-return trajectory](docs/figures/artemis2_trajectory.png)

The scenario is built from the trajectory Orion *actually* flew (JPL
Horizons `-1024`). Starting from a real state just after ICPS separation,
the simulation reaches a **maximum distance from Earth of 418,745 km
against the 413,146.2 km NASA published — 1.4 % off**, on a free-return
trajectory nobody targeted for it.

![Distance from Earth over the mission](docs/figures/artemis2_distance.png)

Two things had to be right for that. The trans-lunar injection fires **at
perigee** rather than by the clock, and it uses the published 355 s burn
duration. Either one alone leaves the apogee 140,000 km short.

## Chandrayaan-3

The third mission needed no code: a scenario file and the Horizons caches
`reflown fetch` wrote for it. ISRO flew the same shape of profile as
Chandrayaan-2 — orbit raisings at perigee, trans-lunar injection on 31 July
2023, lunar orbit insertion on 5 August — and the burn detection reads that
profile off the lander ephemeris (`-158`), down to a 4.7 m/s burn near apogee
on 16 July that lifts the real perigee by 50 km, from 6,553 to 6,603 km.

- Ballistic tracking: **82 km after 0.75 days**. The window is short because
  the first modelled orbit raising comes 20.5 hours into the scenario, 21
  hours after launch — there is no longer stretch before an engine fires.
- The simulation captures into a bound lunar orbit of about
  **12,500 × 19,800 km** against the **1,903 × 19,786 km** flown. The capture
  milestone is `verified` with a tolerance that spans the model's own
  apsidal range: what it checks is the capture, not the orbit size.
- The trans-lunar injection fires about 26 hours later than flown, at the
  next perigee the model reaches, so its target apogee was searched out to
  453,424 km against the 372,474 km actually reached. The higher apogee
  gives the transfer more speed and makes up for the late start: the probe
  reaches the Moon within about five hours of the flown insertion, and the
  capture then costs it 560 m/s instead of the 258 m/s measured, because it
  brakes 12,500 km out rather than 1,900 km out.

## Where the burn profile comes from

Nothing here is transcribed from a press release. Between manoeuvres a
spacecraft coasts, so propagating from one ephemeris sample to the next with
this project's own kernel and booking the leftover velocity change as Δv
recovers the burns:

![Burn detection](docs/figures/burn_detection.png)

Against a noise floor of 0.0001 m/s, Artemis II's TLI comes out at
**388.3 m/s where NASA published 388 m/s**, and the OTC-3 correction at
**3.0 m/s against a published 3 m/s**. Seven further spikes were discarded
as bad ephemeris samples — their contributions cancel instead of changing
the orbit, which is what tells an artefact from a burn.

## Why a measured Δv is not enough

![Targeting against replay](docs/figures/trigger_effect.png)

Replaying the Δv that was measured on the flown trajectory, at the planned
times, leaves the apogee stalled at about 94,000 km (red). Letting each burn
name a target apoapsis and solve for its own Δv at ignition tracks the real
climb all the way through the trans-lunar injection (green against blue).

Two effects compound in the red curve. A burn adds energy in proportion to
the speed the craft already has, so a Δv that misses perigee is worth much
less; and a burn that falls short shortens the period, which walks the next
perigee pass out of its window.

`reflown target chandrayaan2` searches for the trans-lunar injection target
that brings the probe closest to the Moon. It has to be searched rather
than copied: a burn of finite duration falls short of the impulsive
calculation, so the target that works (479,873 km) sits above the apogee
the mission actually reached (416,513 km).

## The integrator

![Measured convergence order](docs/figures/convergence.png)

Halving the step size divides the error by sixteen, against the exact
solution of Kepler's equation. That is fourth order, as RK4 requires.

## Running it

Python 3.10 or newer. In a virtual environment, from a checkout:

```bash
pip install -e ".[dev]"                  # numpy, matplotlib, scipy, ruff
```

```bash
python -m unittest discover tests        # full test suite
ruff check . && ruff format --check .    # lint and formatting, as CI runs them
reflown list                             # the bundled scenarios
reflown verify chandrayaan2              # mission verification report (no argument: all)
reflown run chandrayaan2                 # matplotlib viewer (--backend auto|python|rust)
reflown target chandrayaan2              # search the TLI target (needs scipy; --apply writes it)
reflown detect-burns chandrayaan2        # derive a mission's burns from Horizons (online)
reflown fetch chandrayaan2 --compare     # re-fetch the Horizons caches and report the difference (online)
reflown bench                            # Python-vs-Rust timing
./build_rust_kernel.sh                   # optional: (re)build the Rust kernel and verify the import
python tools/make_figures.py             # regenerate docs/figures/
python tools/make_animations.py          # regenerate docs/animations/ (needs ffmpeg)
```

Animations additionally need `ffmpeg` on the PATH.

## Animations

Twenty seconds each, simulation (orange) against the trajectory actually
flown (blue, JPL Horizons).

### Artemis II — crewed lunar flyby

![Artemis II](docs/animations/artemis2.gif)

Out past the Moon on a free return and back, with the simulated maximum
distance landing 1.4 % from the published figure.

Regenerate, or watch before committing to a file:

```bash
python tools/make_animations.py --preview artemis2
python tools/make_animations.py
```

Preview and export share one drawing path, so what the window shows is what
gets written. The master is an MP4; the GIF is derived from it with a
palette computed from the content. Both land in `docs/animations/`.

## What this is not

NASA and the other agencies have their own, far more precise tools — GMAT,
Orekit, Monte. This project does not compete with them; it exists to show
how far honest physics, public ephemerides and a fixed-step RK4 can get,
with every claim checked in CI. Known gaps are listed per scenario in the
`limitations` of the JSON files and in
[docs/work-items.md](docs/work-items.md).

## About

Started in 2019, when ISRO's Chandrayaan-2 trans-lunar injection manoeuvres
made it impossible not to try this at home. GPLv3 — see
[LICENSE](LICENSE) and [CITATION.cff](CITATION.cff); JPL Horizons and the
DE440/DE441 ephemerides are the data sources.

Early recordings, from before any of this was verified against real
ephemerides:
[Earth around Sun](https://www.youtube.com/watch?v=Tnh3-dnT3iw) ·
[Rocket around Earth](https://www.youtube.com/watch?v=6ElpsQva-jI)
