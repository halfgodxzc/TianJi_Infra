---
name: tianji-mahjong
description: Play four-player Guiyang Catch-Chicken Mahjong (贵阳捉鸡麻将) or run Multi-LLM duplicate tournaments using the TianJi_Infra C++17 engine and Headless JSON protocol (`tianji-mahjong`).
---

# TianJi Mahjong Skill

Use this skill whenever the user wants an AI agent to play four-player Guiyang Catch-Chicken Mahjong (贵阳捉鸡麻将), test Mahjong decision-making, or run a Multi-LLM 4-way duplicate tournament.

## 1. Zero-Compile Quick Setup

Prefer the prebuilt PyPI package `tianji-mahjong` (zero runtime dependencies, no compiler required):

```bash
# Run directly without installing (if `uv` is available)
uvx tianji-mahjong rules --tile-format zh --assist basic

# Or install once via pip
pip install -U tianji-mahjong
tianji-mahjong rules --tile-format zh --assist basic
```

## 2. Core Rules (Engine-Accurate Summary)

Always fetch the full rules prompt via `tianji-mahjong rules --tile-format zh --assist basic` before your first game. Key rules:
- **108 numeric tiles**: 1–9 Wan (万), 1–9 Tong (筒), 1–9 Tiao (条). No honors, no flowers, no Chi (不可吃). Four-player zero-sum settlement.
- **Chickens (~68% of score flow)**: Fixed chickens are `1条` (幺鸡) and `8筒` (乌骨鸡). On a win, the next wall tile flips a `flipped_chicken` (rank +1, 9 wraps to 1); if it lands on `1条` or `8筒`, that chicken becomes Gold (2×). The first `1条` / `8筒` discarded (and first-discard follow-ups) become Chongfeng chickens (5 pts, or 10 pts if gold); if claimed by Pon/Kan, the discarder pays a Responsibility Chicken.
- **Tenpai gate (有叫/烧鸡)**: You must be Tenpai (or Win) at round end to collect chickens; otherwise your chickens are burned and non-ready players pay ready players on exhaustive draw (查叫).
- **Ron restriction (无豆平胡禁点炮)**: A 1-fan `PingHu` without a Kong (豆) can ONLY win by Tsumo, not Ron. You need a Kong (豆) or a big hand (`>=2 fan`: 大对子, 七对, 清一色, 单张/四副露剩一张 3 番, 清单吊 6 番, 龙七对, 地龙, 报听, etc.) to win by Ron.

## 3. Playing a Round Yourself (Stateless CLI)

Use the `<1 KB` stateless state-file mode so each step is a single deterministic command:

```bash
# Start a new round (Seat 0 vs 3 ShantenTeacher opponents)
tianji-mahjong new --state-file round.json --seed 20261224 --assist basic --compact

# Inspect `legal_actions` in stdout JSON, pick a valid `choice` index, and submit
tianji-mahjong act --state-file round.json --choice 0 --compact
```

Repeat `act` until `"event":"round_end"`. Respect `tags` and `hint` on legal actions (`CHONGFENG_CANDIDATE`, `CAPTURE_RESPONSIBILITY_CHICKEN`, `WIN_HAND`, `DECLARE_READY_LOCK`).

## 4. Running a Multi-LLM 4-Way Duplicate Tournament

Create a 4-player JSON roster (`type` supports `openai_compat`, `teacher`, `random`) and pass API keys via environment variables only (never write secrets into files):

```bash
export DEEPSEEK_API_KEY="sk-..."
tianji-mahjong arena \
  --roster roster.json \
  --walls 4 \
  --seed-start 2026121511 \
  --assist basic \
  --workers 4 \
  --output-dir results/arena
```

This runs `4 walls × 4 seat rotations = 16 rounds` and writes `leaderboard.md`, `leaderboard.json`, and `replays.jsonl`.
