"""Headless LLM-friendly CLI, JSON snapshot protocol, and Multi-LLM Arena for GYMJ."""
from __future__ import annotations

from .arena import (
    ArenaPlayer,
    NeuralPlayer,
    OpenAICompatPlayer,
    PlayerDecision,
    RandomPlayer,
    TeacherPlayer,
    load_roster_from_json,
    parse_llm_decision,
    run_duplicate_match,
    run_single_round,
)
from .engine import HeadlessSession
from .rules import build_rules_prompt
from .snapshot import format_tile

__all__ = [
    "ArenaPlayer",
    "HeadlessSession",
    "NeuralPlayer",
    "OpenAICompatPlayer",
    "PlayerDecision",
    "RandomPlayer",
    "TeacherPlayer",
    "build_rules_prompt",
    "format_tile",
    "load_roster_from_json",
    "parse_llm_decision",
    "run_duplicate_match",
    "run_single_round",
]
