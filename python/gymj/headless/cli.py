"""Command-line interface for headless GYMJ Mahjong (JSONL stdio + stateless state-file)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import sys

from .arena import load_roster_from_json, run_duplicate_match
from .engine import HeadlessSession
from .rules import build_rules_prompt


def _emit(obj: dict, *, compact: bool) -> None:
    if compact:
        text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    else:
        text = json.dumps(obj, ensure_ascii=False)
    print(text, flush=True)


def _add_game_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--seed", type=int, default=None, help="Wall RNG seed (random if omitted)")
    p.add_argument("--dealer", type=int, default=0, choices=(0, 1, 2, 3))
    p.add_argument("--seat", type=int, default=0, choices=(0, 1, 2, 3), help="Controlled LLM seat")
    p.add_argument(
        "--opponent",
        default="teacher",
        choices=("teacher", "random", "neural", "external"),
        help="Opponent policy for other 3 seats (use 'external' for 4-LLM matches)",
    )
    p.add_argument("--v4-model", default=None, help="Path to V4 actor.pt (required for --opponent neural)")
    p.add_argument("--device", default="cpu", help="Device for neural opponent (cpu/cuda)")
    p.add_argument("--tile-format", default="zh", choices=("zh", "ascii"))
    p.add_argument("--assist", default="none", choices=("none", "basic"))
    p.add_argument("--compact", action="store_true", help="Emit compact JSON without spaces")


def _cmd_rules(args: argparse.Namespace) -> int:
    print(build_rules_prompt(tile_format=args.tile_format, assist=args.assist))
    return 0


def _cmd_play(args: argparse.Namespace) -> int:
    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(1, 2**31 - 1)
    session = HeadlessSession(
        seed=seed,
        dealer=args.dealer,
        seat=args.seat,
        opponent=args.opponent,
        v4_model=args.v4_model,
        device=args.device,
        tile_format=args.tile_format,
        assist=args.assist,
    )
    if args.emit_rules:
        _emit(
            {
                "event": "round_start",
                "seed": seed,
                "dealer": args.dealer,
                "seat": args.seat,
                "opponent": args.opponent,
                "tile_format": args.tile_format,
                "assist": args.assist,
                "rules_prompt": build_rules_prompt(tile_format=args.tile_format, assist=args.assist),
            },
            compact=args.compact,
        )

    snap = session.advance()
    _emit(snap, compact=args.compact)

    while not session.finished:
        line = sys.stdin.readline()
        if not line:
            _emit({"event": "aborted", "reason": "eof_on_stdin"}, compact=args.compact)
            return 2
        stripped = line.strip()
        if not stripped:
            continue
        resp = session.submit(stripped)
        _emit(resp, compact=args.compact)
    return 0


def _cmd_new(args: argparse.Namespace) -> int:
    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(1, 2**31 - 1)
    session = HeadlessSession(
        seed=seed,
        dealer=args.dealer,
        seat=args.seat,
        opponent=args.opponent,
        v4_model=args.v4_model,
        device=args.device,
        tile_format=args.tile_format,
        assist=args.assist,
    )
    snap = session.advance()
    session.save_state(args.state_file)
    _emit(snap, compact=args.compact)
    return 0


def _cmd_act(args: argparse.Namespace) -> int:
    state_path = Path(args.state_file)
    if not state_path.exists():
        _emit({"event": "error", "message": f"state file not found: {state_path}"}, compact=args.compact)
        return 1
    session = HeadlessSession.load_state(state_path)
    if args.choice is not None:
        payload: int | dict = int(args.choice)
    elif args.action_id is not None:
        payload = {"action_id": int(args.action_id)}
    else:
        _emit({"event": "error", "message": "provide --choice or --action-id"}, compact=args.compact)
        return 1
    resp = session.submit(payload)
    session.save_state(state_path)
    _emit(resp, compact=args.compact)
    return 0 if resp.get("event") != "error" else 1


def _cmd_arena(args: argparse.Namespace) -> int:
    players = load_roster_from_json(args.roster)
    seed_start = args.seed_start if args.seed_start is not None else random.SystemRandom().randrange(1, 2**31 - 1)
    seeds = [seed_start + i for i in range(args.walls)]
    summary = run_duplicate_match(
        players,
        seeds=seeds,
        rotate_seats=not args.no_rotate,
        tile_format=args.tile_format,
        assist=args.assist,
        output_dir=args.output_dir,
        max_workers=args.workers,
    )
    _emit(summary, compact=args.compact)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m gymj.headless",
        description="Headless LLM-friendly CLI for GYMJ Guiyang Mahjong.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_rules = sub.add_parser("rules", help="Print the engine-accurate System Prompt rulebook.")
    p_rules.add_argument("--tile-format", default="zh", choices=("zh", "ascii"))
    p_rules.add_argument("--assist", default="none", choices=("none", "basic"))
    p_rules.set_defaults(func=_cmd_rules)

    p_play = sub.add_parser("play", help="Interactive JSONL streaming mode over stdin/stdout.")
    _add_game_args(p_play)
    p_play.add_argument("--emit-rules", action="store_true", help="Emit round_start event with rules_prompt first")
    p_play.set_defaults(func=_cmd_play)

    p_new = sub.add_parser("new", help="Start a stateless round and save compact state file.")
    p_new.add_argument("--state-file", required=True, help="Path to JSON state file")
    _add_game_args(p_new)
    p_new.set_defaults(func=_cmd_new)

    p_act = sub.add_parser("act", help="Submit one action to a stateless state file and emit next snapshot.")
    p_act.add_argument("--state-file", required=True, help="Path to JSON state file")
    p_act.add_argument("--choice", type=int, default=None, help="Menu choice index (0..K-1)")
    p_act.add_argument("--action-id", type=int, default=None, help="Raw action_id (0..86)")
    p_act.add_argument("--compact", action="store_true")
    p_act.set_defaults(func=_cmd_act)

    p_arena = sub.add_parser("arena", help="Run a multi-LLM (+ neural/teacher) duplicate tournament.")
    p_arena.add_argument("--roster", required=True, help="Path to 4-player JSON roster config")
    p_arena.add_argument("--walls", type=int, default=4, help="Number of unique walls (x4 rounds with rotation)")
    p_arena.add_argument("--seed-start", type=int, default=2026121401, help="Starting wall seed")
    p_arena.add_argument("--no-rotate", action="store_true", help="Disable 4-way seat rotation per wall")
    p_arena.add_argument("--tile-format", default="zh", choices=("zh", "ascii"))
    p_arena.add_argument("--assist", default="basic", choices=("none", "basic"))
    p_arena.add_argument("--output-dir", default=None, help="Directory to write leaderboard.md/json + replays.jsonl")
    p_arena.add_argument("--workers", type=int, default=1, help="Concurrent tables (use 2-4 for remote LLM APIs)")
    p_arena.add_argument("--compact", action="store_true")
    p_arena.set_defaults(func=_cmd_arena)

    return parser


def main(argv: list[str] | None = None) -> int:
    # Ensure UTF-8 stdout on Windows consoles so Chinese tile names never garble
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))
