# Spec: `reflown` command line

- Status: Current — implemented 2026-12-16, with the deviations in §5
- Related: ADR-0013, ADR-0012

## 1. Goal

Replace the root-level scripts with one command. Every subcommand takes a
scenario key and works from any directory.

## 2. Commands

| Command | Replaces | Does |
|---|---|---|
| `reflown list` | – | Lists available scenarios with name, epoch, number of bodies/burns/milestones |
| `reflown run <scenario> [--view matplotlib\|pygame\|none] [--until T]` | `main.py`, `main_matplotlib.py`, `main_rust_accelerated.py`, `main_matplotlib_rust.py` | Runs a scenario, optionally with a live view |
| `reflown verify [<scenario>...] [--json]` | `verification.py` | Milestone and tracking report |
| `reflown target <scenario> [--maneuver N] [--lower m --upper m] [--until s] [--apply]` | `targeting.py` | Searches a manoeuvre target; defaults from the scenario's `search` block |
| `reflown detect-burns <scenario> [--step 30m] [--threshold 5]` | `detect_maneuvers.py` | Derives burns from the reference ephemeris; span, grid and bodies from the scenario |
| `reflown fetch <scenario> [--only CACHE] [--kind KIND] [--output-dir DIR] [--refresh] [--compare]` | (missing before) | Rebuilds the Horizons caches the scenario declares |
| `reflown figures [--only name]` | `make_figures.py` | Regenerates README figures |
| `reflown animate [<scenario>] [--preview]` | `make_animations.py` | Regenerates animations |
| `reflown bench [<scenario>] [--steps N]` | `test_rust_integration.py`, benchmark mode of the viewers | Python vs Rust timing |

Global options: `--backend auto|python|rust` (default `auto`), `-v/--verbose`,
`-q/--quiet`, `--version`.

## 3. Behaviour

- Output is English.
- Results go to stdout, diagnostics to stderr via `logging`. Library code does
  not print.
- Exit codes: 0 success; 1 verification failed or search did not converge;
  2 usage error or unknown scenario; 3 required optional dependency or kernel
  missing.
- `--backend rust` fails with exit code 3 if the kernel is not built; `auto`
  falls back and says so once on stderr.
- `verify --json` emits one object per scenario with milestones, results,
  collision and tracking samples, for CI and for regenerating README numbers.
- Commands that need an optional dependency (`matplotlib`, `pygame`, `scipy`,
  `ffmpeg`) name the missing piece and the install command instead of a
  traceback.
- Commands that write files (`target --apply`, `fetch`, `figures`, `animate`)
  print each path written.
- Only `fetch` and `detect-burns` without a cache access the network.

## 4. Out of scope

Interactive cockpit controls (zoom, focus, time warp) belong to the viewer,
not the CLI; see WI-019.

## 5. Deviations in the implemented version

- `reflown figures` and `reflown animate` are not subcommands. They write
  into the repository's `docs/` tree, which only makes sense inside the
  checkout, so they live in `tools/` (`python tools/make_figures.py`,
  `python tools/make_animations.py`).
- `reflown fetch` writes only caches that do not exist yet; `--refresh`
  replaces existing ones, `--compare` fetches and reports the difference
  from the committed cache without writing, and `--output-dir` writes
  elsewhere so a rebuild can be inspected before it replaces anything.
- `verify --json` does not exist yet; it is part of WI-010.
- `--backend` is implemented on `run`; `verify`, `target` and
  `detect-burns` use the automatic choice. `bench` always times both.
- `target` and `detect-burns` pass their arguments through to the
  underlying argparse interfaces (`reflown target chandrayaan2 --apply`).
- The pygame viewers were dropped rather than kept as an extra: they
  duplicated the matplotlib path with less capability, and WI-006 left the
  decision open. `git log` keeps them recoverable.
- Diagnostics do not go through `logging` yet; that is WI-008.
