# 🚀 Rust integration for the orbital simulation

This integration moves the performance-critical Runge-Kutta computation into
a Rust kernel to speed the simulation up considerably.

## 🎯 Why Rust?

- **Performance**: the RK4 step itself is 5.7x faster, about 15x with
  Earth's oblateness (measurements below). A full mission run currently
  gains only 1.8x, because the manoeuvre logic stays in Python.
- **Memory safety**: no memory leaks or buffer overflows
- **Seamless integration**: PyO3 makes Python bindings straightforward

The kernel runs single-threaded; with four bodies, parallelisation does not
pay off (see below).

## 📁 Project structure

```
reflown/
├── rust_kernel/                     # Rust kernel for the RK4 computation
│   ├── Cargo.toml                  # Rust project configuration
│   └── src/lib.rs                  # main implementation
├── src/reflown/rust_integration.py # Python interface to the Rust kernel
├── src/reflown/viz/viewer.py       # matplotlib viewer (reflown run)
├── src/reflown/bench.py            # Python-vs-Rust timing (reflown bench)
├── tests/test_rust_parity.py       # holds both implementations together
├── build_rust_kernel.sh            # build script (wraps pip)
└── RUST_INTEGRATION.md             # this file
```

## 🛠️ Installation

### 1. Install Rust

```bash
# Install Rust
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
source ~/.cargo/env

# Check
cargo --version
```

### 2. Build the Rust kernel

```bash
./build_rust_kernel.sh
```

The kernel is an optional extension module, `reflown._kernel`, built by
pip through setuptools-rust (see `pyproject.toml`): `pip install -e .`
builds it whenever a Rust toolchain is on the PATH, and installs the
pure-Python package when not. The script is a thin wrapper around that
install which additionally verifies the import; it builds against the same
interpreter that runs the simulation (preferring `.venv/bin/python`).

One pitfall that stays taken care of:

- **Linker**: on macOS a Python extension must not link against libpython.
  `rust_kernel/.cargo/config.toml` sets `-undefined dynamic_lookup` for
  that; without it the linker aborts with "symbol(s) not found".

### 3. Python dependencies

None beyond the existing ones. PyO3 and the numpy bindings are Rust crates
and are fetched by cargo; on the Python side the `numpy` from
`requirements.txt` suffices.

PyO3 has to support the Python version in use -- the crates in `Cargo.toml`
are pinned to 0.30; the CI builds against Python 3.10 and 3.14.

## 🚀 Usage

### The viewer

```bash
reflown run chandrayaan2 --backend auto   # rust when built, else python
```

**Keys:**
- `t`: switch between Rust and Python
- `SPACE`: pause/play
- `+/-`: zoom in/out, `z`: reset zoom
- `o`: switch focus
- `↑/↓`: change speed
- `r`: reset the simulation

### Benchmark

```bash
reflown bench chandrayaan2 --steps 20000
```

Each run loads the scenario afresh (see "Measured values" below for why).

### Integration into your own code

```python
from reflown.rust_integration import RustAcceleratedIntegrator

integrator = RustAcceleratedIntegrator(use_rust=True)
integrator.calculate_states_batch(massive_objects, time_step, simulation_time)
```

## 📊 Performance comparison

### Measured values

Measured on 2026-11-22 on Apple Silicon with Python 3.14, the four bodies of
the Chandrayaan-2 scenario, 20,000 steps of 60 s, best of three runs. Each
run loads the scenario afresh:

| Scenario | Python | Rust | Speedup |
|----------|--------|------|---------|
| no manoeuvres, all bodies spherical | 0.53s | 0.090s | **5.8x** |
| no manoeuvres, with Earth's J2 oblateness | 1.44s | 0.093s | **15.4x** |
| with the scenario's six manoeuvres and J2 | 3.25s | 1.79s | **1.8x** |

`PerformanceBenchmark` is not suitable for the last row. It does work on
copies (`MassiveObject.copy()`), but the copies share the manoeuvre
objects: what the first run ignites counts as already ignited in the
second. That initially produced a flattering measurement of 2.2x (WI-007).

The last row is the case that actually runs in `verification.py` and
`targeting.py`. There the cost is no longer the integration but the
manoeuvre logic: before every step, Python checks every pending periapsis
trigger -- orbital elements and time to periapsis. That amounts to about
85 µs per step, almost twenty times the Rust step itself (4.5 µs); a
profile puts about 93 % of the runtime in this check. A mission run only
gets faster once this check becomes cheaper or runs less often (WI-012 in
docs/work-items.md).

Earlier measurements at the same place (7.0x / 12.2x, 7.4x in the README)
are in the same order of magnitude as the first two rows; they come from a
different state of the code and can no longer be reproduced exactly.

The oblateness widens the gap: Python evaluates it in a loop per oblate
body with NumPy intermediate arrays, while Rust handles it in the same loop
as the gravity, without intermediate storage.

The Python path is vectorised through NumPy, which is why the margin is
smaller than a comparison against loop code would suggest. With
substantially more bodies the picture shifts in Rust's favour, because the
work grows quadratically with the number of bodies.

> Earlier versions of this document claimed 5–50x. Those numbers were not
> measured, and the benchmark of the time compared two *different* methods
> on *different* data — the Python and Rust kernels did not compute the
> same thing, and both runs shared the same objects.

### Running the benchmark

```bash
reflown bench chandrayaan2
```

## 🔧 Technical details

### Rust implementation

- **Algorithm**: identical RK4 to Python -- all bodies are pulled through
  the four stages together, accelerations are true SI values, and the
  manoeuvre thrust enters as an additional acceleration.
- **Safeguard**: `tests/test_rust_parity.py` holds both implementations to
  each other -- one step to 1e-12, 5000 steps to 1e-9. Without this test a
  speed comparison is worthless, because it would compare two different
  methods.
- **Optimisations**:
  - Only the upper triangle of the pair matrix; Newton's third law halves
    the square-root evaluations
  - The GIL is released for the number crunching (`Python::detach`)
  - Shape checking of the input arrays instead of unchecked `as_slice()`
    access

Rayon was removed: the earlier parallelisation ran across the bodies, which
is wrong for simultaneous integration and, with four bodies, means nothing
but overhead anyway.

### Python bindings

- **PyO3**: seamless integration between Rust and Python
- **NumPy**: efficient array operations
- **Fallback**: if the kernel cannot be imported, Python computes. If the
  kernel throws an exception during a step, Python computes that step --
  silently, with a warning on stdout. A kernel bug thus only shows up as a
  slower run (WI-008).

### Memory management

- **Rust**: automatic memory management without garbage collection
- **Interop**: no zero-copy transfer. Python gathers seven arrays from the
  body objects per step, the kernel copies each into a `Vec` and rebuilds
  the result via `Vec<Vec<f64>>`. With four bodies that is cheap next to
  the manoeuvre logic, but not free.

## 🐛 Troubleshooting

### The Rust kernel does not compile

```bash
# Check the Rust installation
cargo --version

# Update Rust
rustup update

# Clean build
cd rust_kernel
cargo clean
cargo build --release
```

### Python cannot load the Rust kernel

```bash
# Rebuild and verify in one step
./build_rust_kernel.sh

# Test the import
python -c "from reflown import _kernel; print('OK')"
```

### Performance is not better

1. **Check that Rust is in use**: press `t` in the viewer, or watch the backend field in its title
2. **Rebuild the kernel**: `./build_rust_kernel.sh`
3. **Check the benchmark results**: `reflown bench`

## 🔮 Possible extensions

### Further optimisations

1. **SIMD instructions**: explicit use of AVX/SSE
2. **GPU acceleration**: CUDA/OpenCL integration
3. **Adaptive time steps**: variable step sizes based on accuracy
4. **Hierarchical algorithms**: Barnes-Hut or the fast multipole method

### Additional features

1. **Many-body problem**: efficient N-body simulations
2. **Collision detection**: physical interactions
3. **Lagrange points**: special orbit computations
4. **Relativistic effects**: Einsteinian corrections

## 📚 Learning resources

### Learning Rust

- [Rust Book](https://doc.rust-lang.org/book/)
- [Rust by Example](https://doc.rust-lang.org/rust-by-example/)
- [PyO3 Documentation](https://pyo3.rs/)

### Numerical integration

- [Runge-Kutta Methods](https://en.wikipedia.org/wiki/Runge%E2%80%93Kutta_methods)
- [N-Body Problem](https://en.wikipedia.org/wiki/N-body_problem)
- [Orbital Mechanics](https://en.wikipedia.org/wiki/Orbital_mechanics)

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch
3. Implement your improvements
4. Run the tests
5. Open a pull request

## 📄 Licence

Same licence as the main project.

---

**Have fun learning Rust and speeding up your orbital simulation! 🚀**
