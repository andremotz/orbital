# reflown

**An N-body simulator that flies real lunar missions — Chandrayaan-2,
Chandrayaan-3 and Artemis II — against JPL Horizons ground truth, and
reports honestly how close it gets.**

![Chandrayaan-2 — simulation (orange) against the actually flown trajectory (blue)](animations/chandrayaan2.gif)

- The purely ballistic phase tracks the real Chandrayaan-2 trajectory to
  **545 km after three days**, measured before any engine fires.
- The burn profile is **derived from the flown trajectory** and recovers
  all six published ISRO manoeuvres to within minutes; Artemis II's
  trans-lunar injection comes out at **388.3 m/s against the published
  388 m/s**.
- Chandrayaan-3 was added as **data alone** — a scenario file and the
  Horizons caches the `fetch` command wrote for it: 82 km of ballistic
  tracking over 0.75 days, and capture into a bound lunar orbit of about
  12,500 × 19,800 km against the 1,903 × 19,786 km flown.
- Every number is checked in CI; what the model cannot do is labelled
  `aspirational`, not hidden.

**[▶ Watch the replay demo](https://andremotz.github.io/reflown/demo/)** —
Chandrayaan-2 and Artemis II against the Horizons ground truth, in the
browser. It replays a recorded simulation run; nothing is simulated
client-side.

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

```bash
reflown verify chandrayaan2   # milestone and tracking report against JPL Horizons
reflown run artemis2          # watch it fly (matplotlib)
```

The [README](https://github.com/andremotz/reflown#readme) walks through the
results; this site holds the project's written design:

## How this project is documented

- **[Architecture decision records](adr/README.md)** — every significant
  decision, with context, consequences and the alternatives that lost.
- **[Specs](specs/README.md)** — the contracts the code is held to:
  scenario format, kernel parity, verification, the CLI.
- **[Work items](work-items.md)** — the backlog, each item with acceptance
  criteria. Done items are removed; the commit message carries the ID.

A change is expected to keep all three in sync with the code — stale
documentation is treated as a bug here.
