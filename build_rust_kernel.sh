#!/bin/bash
set -euo pipefail

# Builds the optional Rust kernel as orbital._kernel by (re)installing the
# package in editable mode. pip drives cargo through setuptools-rust (see
# pyproject.toml), building against the interpreter that runs the install --
# so the kernel always matches the Python that will import it.
echo "🔧 Compiling the Rust kernel (orbital._kernel)..."

cd "$(dirname "$0")"

if ! command -v cargo &> /dev/null; then
    echo "❌ Rust is not installed!"
    echo "   Install Rust with: curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh"
    exit 1
fi

if [ -n "${PYO3_PYTHON:-}" ]; then
    PYTHON="$PYO3_PYTHON"
elif [ -x ".venv/bin/python" ]; then
    PYTHON="$(pwd)/.venv/bin/python"
else
    PYTHON="$(command -v python3)"
fi

echo "🐍 Building for: $PYTHON ($("$PYTHON" --version 2>&1))"

"$PYTHON" -m pip install --quiet --no-deps --force-reinstall -e .

if "$PYTHON" -c "from orbital import _kernel" 2>/dev/null; then
    echo "✅ Rust kernel compiled and importable as orbital._kernel"
else
    echo "❌ The built kernel cannot be imported!"
    "$PYTHON" -c "from orbital import _kernel"
    exit 1
fi

echo ""
echo "🎯 Next steps:"
echo "   1. Parity test:  $PYTHON -m unittest discover tests"
echo "   2. Benchmark:    $PYTHON main_rust_accelerated.py benchmark"
