# ADR-0017: Web demo replays exported simulation runs

- Status: Accepted
- Date: 2026-12-16

## Context

A browser demo is the strongest discovery asset a visual project can have,
and the repository has none. The obvious-sounding route — "compile the Rust
kernel to WebAssembly" — does not deliver one: the kernel is only the RK4
step. Trigger evaluation, burn logic and targeting live in Python
(ADR-0006), so a WASM kernel alone cannot fly a mission in the browser.

What the project does have is verified runs: the simulation can export the
full state history of a mission, and the Horizons ground truth is already
cached as JSON-friendly data.

## Decision

The web demo is a **replay viewer**: a static page (GitHub Pages, no build
framework, no server) that animates a pre-computed simulation run against
the Horizons ground truth, with the burns marked. The data is a JSON file
exported by a script in this repository from the same run that
`verification.py` checks, downsampled to keep the page small. The page says
visibly that it is a replay of a recorded simulation run, not a live
simulation.

## Consequences

- Honest by construction: the demo shows exactly what the verification
  verified, and nothing has to be ported or re-validated.
- Cheap to build and to host; works on phones.
- It is not interactive beyond playback (time scrubbing, camera). Anything
  "what if" stays out of scope.
- The export script becomes part of the release checklist: a physics change
  that alters the run must regenerate the demo data.

## Alternatives considered

- **Port the mission logic to Rust and compile to WASM** — a real
  interactive simulator in the browser, but it duplicates the Python
  mission layer and needs its own parity story. Possible later; recorded
  here so nobody mistakes the replay for it.
- **Pyodide** — runs the real Python code unmodified, but tens of megabytes
  of download and seconds of startup before anything moves; wrong trade-off
  for a first impression.
- **Pre-rendered video only** — the GIFs already exist, but a video is not
  a page: no scrubbing, no camera, no link anchors into mission moments.
