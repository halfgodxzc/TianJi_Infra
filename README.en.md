# TianJi Infra — C++17 Guiyang Mahjong Engine, Headless JSON Protocol & Multi-LLM Arena

[![CI](https://github.com/halfgodxzc/TianJi_Infra/actions/workflows/ci.yml/badge.svg)](https://github.com/halfgodxzc/TianJi_Infra/actions/workflows/ci.yml)
[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-blue.svg)](LICENSE)
[![C++17](https://img.shields.io/badge/C%2B%2B-17-00599C.svg)](#quickstart)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](#quickstart)

[中文](README.md) | [Engine Rulebook](docs/guiyang_rules.en.md) | [Changelog](CHANGELOG.md) | [Contributing](CONTRIBUTING.md)

**TianJi Infra** is a pure, lightweight open-source infrastructure for **AI agents, LLM reasoning benchmarks, and imperfect-information game research**. It provides:

1. **High-Performance C++17 Guiyang Mahjong Engine (`libgy` + `pybind11`)**: Exact 4-player zero-sum Guiyang Catch-Chicken Mahjong (fixed chickens, flipped/gold chicken, chongfeng & responsibility chicken, bean/kong scoring, no-bean ping-hu self-draw restriction, ready-declaration, exhaustive-draw cha-jiao, and 5-category zero-sum ledger), backed by **23 C++ unit test suites**.
2. **LLM-Native Headless JSON Protocol (`gymj.headless`)**: Self-contained ~2.3 KB strictly partial-observation JSON snapshot per decision, auto-generated ~700-token exact System Prompt rulebook (`python -m gymj.headless rules`), Just-in-Time risk/action tags (`CHONGFENG_CANDIDATE`, `CAPTURE_RESPONSIBILITY_CHICKEN`, `WIN_HAND`, `DECLARE_READY_LOCK`), and `<1 KB` stateless deterministic replay.
3. **Zero-Dependency Multi-LLM Duplicate Arena (`gymj.headless arena`)**: Pure Python standard-library OpenAI-compatible HTTP client (works with DeepSeek, OpenAI, OpenRouter, Gemini, Qwen, Ollama, vLLM), **4-way duplicate seat rotation per wall seed** to cancel dealing luck, concurrent tables (`--workers`), automatic illegal-action retry & safe fallback, token/latency accounting, and Markdown/JSON leaderboards + JSONL replays.

> This repository open-sources the pure engine and evaluation infrastructure (**zero PyTorch dependency, no training pipelines or proprietary weights**). Custom bots or neural policies can be plugged in via the `ArenaPlayer` interface.

---

## Benchmark Highlights: Multi-LLM Same-Wall Duplicate Evaluation

Using identical wall seeds (`2026121511..2026121514` × 4 seat rotations, `assist=basic`) in 2v2 duplicate matches against an 800K-parameter specialized neural baseline:

| LLM Opponent (Zero-Shot via TianJi Headless Protocol) | First 8 Rounds Net (Same Walls) | 8r Avg/sr | 16 Rounds Net | 16r Avg/sr | Tenpai Rate (16r / 8r) | Win Rate (16r / 8r) | Avg Latency/Step | Retries / Fallbacks |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`DeepSeek-V4.1-Flash` (`reasoning_effort=low`)** | **`-2`** | **`-0.13`** | — | — | `68.8%` (8r) | `25.0%` (8r) | `16.4 s` | `18 / 0` (191 steps) |
| **`Gemini-3.5-Flash-Lite`** | **`-248`** | `-15.50` | **`-501`** | `-15.66` | `6.3%` / `6.3%` | `0.0%` / `0.0%` | — | `0 / 0` (449 steps) |
| **`DeepSeek-V4.1-Flash` (`thinking=disabled`)** | **`-343`** | `-21.44` | **`-703`** | `-21.97` | `25.0%` / `31.3%` | `3.1%` / `6.3%` | `0.52 s` | `0 / 0` (401 steps) |

In a 4-round 2v2 LLM-vs-LLM showcase (`assist=basic`):
- **Antigravity vs `DeepSeek-V4.1-Flash` (`reasoning_effort=low`)**: **`+41 : -41`** (`3W–1L`, `87.5%` vs `62.5%` tenpai rate).

**Key Takeaways:**
- **Zero protocol breakdowns**: Across **1,041 cumulative LLM decisions**, models achieved **0 fallbacks** using only the ~700-token rulebook and ~2.3 KB self-contained JSON snapshots.
- **Sharp isolation of Chain-of-Thought value**: On the exact same 8 walls, `DeepSeek-V4.1-Flash` played virtually even (`-2 : +2`) with thinking enabled, but dropped to `-343` (and `-703` over 16 rounds) with thinking disabled despite `0` JSON formatting errors — showing that Mahjong cleanly separates combinatorial CoT reasoning from single-pass intuition.

---

## Quickstart

### 1. Build C++17 Engine & Python Extension
```bash
pip install -r requirements.txt
PYBIND11_DIR=$(python -m pybind11 --cmakedir)
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DGYMJ_BUILD_PYTHON=ON -Dpybind11_DIR="$PYBIND11_DIR"
cmake --build build -j
ctest --test-dir build --output-on-failure

# Run Python Headless & Arena tests
PYTHONPATH=python python -m unittest discover -s tests -p "test_headless*.py" -v
```

### 2. Run Headless CLI or Multi-LLM Duplicate Arena
```bash
# Print engine-accurate System Prompt rulebook
PYTHONPATH=python python -m gymj.headless rules --tile-format zh --assist basic

# Stateless single-step agent mode (<1 KB state file)
PYTHONPATH=python python -m gymj.headless new --state-file round.json --seed 20261215 --assist basic
PYTHONPATH=python python -m gymj.headless act --state-file round.json --choice 0

# Multi-LLM 4-way duplicate tournament (4 walls x 4 seat rotations = 16 rounds)
export DEEPSEEK_API_KEY="sk-..."
PYTHONPATH=python python -m gymj.headless arena \
  --roster examples/llm_arena_roster.example.json \
  --walls 4 --seed-start 2026121511 --assist basic --workers 4 \
  --output-dir results/demo_arena
```

---

## License

Licensed under the **[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE)** (`SPDX-License-Identifier: LicenseRef-MITNC-1.0`, source-available): permissive MIT-style rights for everyone except Anthropic, PBC and its affiliates, crawlers, pipelines, and models.
