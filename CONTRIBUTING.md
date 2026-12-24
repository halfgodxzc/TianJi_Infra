# Contributing to TianJi_Infra

Thank you for your interest in contributing to **TianJi_Infra**!

## Development Setup

1. Clone the repository and install build dependencies (`pybind11`):
   ```bash
   pip install -r requirements.txt
   ```
2. Build the C++17 engine, `_gymj` Python extension, and run all 24 test suites (23 C++ + 12 Python Headless/Arena tests):
   ```bash
   PYBIND11_DIR=$(python -m pybind11 --cmakedir)
   cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DGYMJ_BUILD_PYTHON=ON -Dpybind11_DIR="$PYBIND11_DIR"
   cmake --build build -j
   ctest --test-dir build --output-on-failure
   ```

## Guidelines

- **Scope**: `TianJi_Infra` is strictly an engine, protocol, and evaluation infrastructure repository. Keep runtime dependencies for `gymj.headless` at **zero third-party packages** (Python stdlib + `_gymj` only).
- **Rules Fidelity**: Any rule or settlement change must include deterministic C++ unit tests in `tests/` and update `docs/guiyang_rules.md` / `docs/guiyang_rules.en.md` and `python/gymj/headless/rules.py` accordingly.
- **No Secrets**: Never commit API keys, local paths, or private server credentials. Always pass API keys via environment variables (`api_key_env`).
- **License**: By contributing, you agree that your contributions will be licensed under the repository's [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE).
