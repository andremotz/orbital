#!/bin/bash
set -euo pipefail

# Build script for the Rust kernel
echo "🔧 Compiling Rust kernel for the orbital simulation..."

cd "$(dirname "$0")"

if ! command -v cargo &> /dev/null; then
    echo "❌ Rust is not installed!"
    echo "   Install Rust with: curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh"
    exit 1
fi

# Build against the same interpreter that runs the simulation. Otherwise
# PyO3 compiles against a different Python version than the one that later
# loads the module, and the import fails.
if [ -n "${PYO3_PYTHON:-}" ]; then
    PYTHON="$PYO3_PYTHON"
elif [ -x ".venv/bin/python" ]; then
    PYTHON="$(pwd)/.venv/bin/python"
else
    PYTHON="$(command -v python3)"
fi

echo "🐍 Building against: $PYTHON ($("$PYTHON" --version 2>&1))"

cd rust_kernel
PYO3_PYTHON="$PYTHON" cargo build --release

# Python only imports extensions as .so -- also on macOS, where cargo
# produces a .dylib. The file must also be named exactly like the module.
BUILT=""
for candidate in target/release/liborbital_rust_kernel.so \
                 target/release/liborbital_rust_kernel.dylib; do
    if [ -f "$candidate" ]; then
        BUILT="$candidate"
        break
    fi
done

if [ -z "$BUILT" ]; then
    echo "❌ Build artifact not found!"
    exit 1
fi

cp "$BUILT" ../orbital_rust_kernel.so
echo "📁 Library copied to orbital_rust_kernel.so"

cd ..
if "$PYTHON" -c "import orbital_rust_kernel" 2>/dev/null; then
    echo "✅ Rust kernel successfully compiled and importable!"
else
    echo "❌ Build artifact cannot be imported!"
    "$PYTHON" -c "import orbital_rust_kernel"
    exit 1
fi

echo ""
echo "🎯 Next steps:"
echo "   1. Parity test:  $PYTHON -m unittest discover tests"
echo "   2. Benchmark:    $PYTHON main_rust_accelerated.py benchmark"
