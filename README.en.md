# TianJi Infra — Guiyang Mahjong C++17 Engine & Headless Evaluation Environment

[![CI](https://github.com/halfgodxzc/TianJi_Infra/actions/workflows/ci.yml/badge.svg)](https://github.com/halfgodxzc/TianJi_Infra/actions/workflows/ci.yml)
[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-blue.svg)](LICENSE)
[![C++17](https://img.shields.io/badge/C%2B%2B-17-00599C.svg)](#quickstart)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](#quickstart)

[中文](README.md) | [Engine Rulebook](docs/guiyang_rules.en.md) | [Changelog](CHANGELOG.md) | [Contributing](CONTRIBUTING.md)

**TianJi Infra** is a C++17 rules engine and headless evaluation environment for four-player Guiyang Catch-Chicken Mahjong (贵阳捉鸡麻将), built for reinforcement learning research, agent integration, and LLM evaluation. It consists of three components:

1. **C++17 Rules Engine (`libgy` + `pybind11`)**: Implements four-player zero-sum Guiyang Mahjong rules (fixed chickens, flipped/gold chicken, chongfeng & responsibility chicken, kong/bean scoring, no-bean ping-hu self-draw restriction, ready declaration, exhaustive-draw cha-jiao, and a five-category ledger), covered by 23 C++ unit test suites.
2. **Headless JSON Protocol (`gymj.headless`)**: Emits a self-contained ~2.3 KB partial-observation JSON snapshot at each decision step, paired with an auto-generated ~700-token rule summary and action risk tags (`CHONGFENG_CANDIDATE`, `CAPTURE_RESPONSIBILITY_CHICKEN`, `WIN_HAND`, `DECLARE_READY_LOCK`). Supports `<1 KB` stateless step-by-step replay as well as `stdin/stdout` JSONL streaming.
3. **Duplicate Match Runner (`gymj.headless arena`)**: Uses only the Python standard library to query OpenAI-compatible endpoints (DeepSeek, OpenAI, OpenRouter, Gemini, Qwen, Ollama, vLLM), with four-way seat rotation per wall seed, concurrent tables, illegal-output retry and safe fallback, latency/token accounting, and JSONL replay export.

> Note: This repository contains only the rules engine, headless protocol, and evaluation runner. It does not require PyTorch and does not include training pipelines or model weights. Custom bots or neural policies can be plugged in via `ArenaPlayer`.

---

## Why Guiyang Catch-Chicken Mahjong?

Most open-source Mahjong AI environments (such as `mjx` and `Mortal/Libriichi`) target 136-tile Japanese Riichi Mahjong, where millions of high-dan human logs are available for supervised pretraining and single-hand payoffs concentrate around winning or dealing in.

Four-player Guiyang Catch-Chicken Mahjong (108 numeric tiles) emphasizes a different set of problems:

- **No public expert human logs**: Without large human replay corpora for supervised bootstrapping, algorithms have to rely on tabula-rasa self-play or simple rule baselines, making low-frequency actions (such as kongs or hand-pattern transitions) harder to discover.
- **High settlement noise and hard credit assignment**: Roughly 69% of total score flow comes from "chicken" points rather than winning the hand itself. A tile randomly flipped at the end of a hand scores simultaneously across all four players' hands, melds, and discard rivers, gated by whether each player reached tenpai ("burned chicken" if not). A real 1–2 point tactical edge on an early turn is easily masked by ~20+ points of single-round settlement standard deviation.
- **Tight coupling between offense, defense, and tenpai**: With all honor tiles removed, no furiten rule, and no ron allowed on a bean-less ping-hu, blindly breaking one's hand to fold forfeits tenpai and incurs burned-chicken and cha-jiao penalties. Players must continuously trade off tile efficiency, chicken exposure, and deal-in risk.
- **Deterministic prefix replay for variance-reduction studies**: Built around deterministic seeds and compact action-prefix restoration, the engine supports four-way duplicate seat rotation for evaluation as well as rewinding to intermediate states for branched counterfactual rollouts (replay).

---

## Sample Duplicate Match Records

To verify the headless protocol, we ran a small set of 2v2 duplicate matches on identical wall seeds (`2026121511..2026121514` × 4 seat rotations, `assist=basic`), comparing un-finetuned LLMs against an internal 800K-parameter neural baseline:

| Opponent Config (via Headless Protocol) | First 8 Rounds Net (Same Walls) | 8r Avg/sr | 16 Rounds Net | 16r Avg/sr | Tenpai Rate (16r / 8r) | Win Rate (16r / 8r) | Avg Latency/Step | Retries / Fallbacks |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `DeepSeek-V4.1-Flash` (`reasoning_effort=low`) | `-2` | `-0.13` | — | — | `68.8%` (8r) | `25.0%` (8r) | `16.4 s` | `18 / 0` (191 steps) |
| `Gemini-3.5-Flash-Lite` | `-248` | `-15.50` | `-501` | `-15.66` | `6.3%` / `6.3%` | `0.0%` / `0.0%` | — | `0 / 0` (449 steps) |
| `DeepSeek-V4.1-Flash` (`thinking=disabled`) | `-343` | `-21.44` | `-703` | `-21.97` | `25.0%` / `31.3%` | `3.1%` / `6.3%` | `0.52 s` | `0 / 0` (401 steps) |

In a separate 4-round 2v2 agent match (Antigravity vs `DeepSeek-V4.1-Flash`, `reasoning_effort=low`, `assist=basic`), the net score was `+41 : -41` (`87.5%` vs `62.5%` tenpai rate).

These sample sizes are small and are not intended as a definitive strength ranking, but two observations are consistent:
1. **Protocol reliability**: Using only the generated rule prompt and per-step JSON snapshot, all 1,041 cumulative model decisions completed with `0` fallbacks.
2. **Sensitivity to explicit reasoning**: On the same first 8 rounds, `DeepSeek-V4.1-Flash` stayed close to the baseline (`-2`) with thinking enabled, whereas disabling thinking kept outputs syntactically valid (`0` errors in 401 steps) while tenpai rate dropped from `68.8%` to `31.3%` (`25.0%` over 16 rounds).

---

## Quickstart

### Option 1: Install Prebuilt Wheel (No C++ Compiler Required)
```bash
pip install tianji-mahjong
# Or run directly with uv
uvx tianji-mahjong rules --tile-format zh --assist basic
```

Install as an Agent Skill:
```bash
npx skills add halfgodxzc/TianJi_Infra
```

### Option 2: Build from Source & Run Full Tests
```bash
pip install -r requirements.txt
PYBIND11_DIR=$(python -m pybind11 --cmakedir)
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DGYMJ_BUILD_PYTHON=ON -Dpybind11_DIR="$PYBIND11_DIR"
cmake --build build -j
ctest --test-dir build --output-on-failure
```

### 2. CLI & Duplicate Arena
```bash
# Print System Prompt rulebook
PYTHONPATH=python python -m gymj.headless rules --tile-format zh --assist basic

# Stateless single-step mode (<1 KB state file)
PYTHONPATH=python python -m gymj.headless new --state-file round.json --seed 20261215 --assist basic
PYTHONPATH=python python -m gymj.headless act --state-file round.json --choice 0

# 4-way duplicate tournament (4 walls x 4 seat rotations = 16 rounds)
export DEEPSEEK_API_KEY="sk-..."
PYTHONPATH=python python -m gymj.headless arena \
  --roster examples/llm_arena_roster.example.json \
  --walls 4 --seed-start 2026121511 --assist basic --workers 4 \
  --output-dir results/demo_arena
```

---

## License

Licensed under the [MIT + NO CLAUDE License (MITNC-1.0)](LICENSE) (`SPDX-License-Identifier: LicenseRef-MITNC-1.0`): permissive MIT-style terms for any person or organization except Anthropic, PBC and its affiliates, crawlers, pipelines, and models.
