"""Multi-LLM + Neural Mahjong Arena orchestrator with duplicate seat rotation.

Supports any OpenAI-compatible chat/completions endpoint (DeepSeek, OpenRouter, OpenAI,
Gemini OpenAI-compat, Qwen, GLM, local Ollama/vLLM) with zero third-party HTTP dependencies,
mixed seamlessly with GYMJ neural checkpoints (e.g., shapeconn-v1), Teacher, or Random seats.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import random
import re
import threading
import time
from typing import Any
from urllib import error as urlerror
from urllib import request as urlrequest

from .. import _gymj
from ..teacher import ShantenTeacher
from .engine import HeadlessSession, _load_neural_agent
from .rules import build_rules_prompt

_JSON_BLOCK_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)
_JSON_OBJ_RE = re.compile(r"\{[^{}]*\}", re.DOTALL)


@dataclass
class PlayerDecision:
    choice: int
    reason: str = ""
    latency_ms: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    retries: int = 0
    illegal_attempts: int = 0
    used_fallback: bool = False
    raw_output: str = ""


def parse_llm_decision(text: str) -> tuple[int | None, str]:
    """Extract (choice_int, reason) robustly from raw LLM text output."""
    if not text:
        return None, ""
    stripped = text.strip()

    # 1. Direct JSON object
    candidates = [stripped]
    # 2. Fenced ```json ... ``` block
    for m in _JSON_BLOCK_RE.finditer(stripped):
        candidates.append(m.group(1).strip())
    # 3. Any inline {...} object
    for m in _JSON_OBJ_RE.finditer(stripped):
        candidates.append(m.group(0).strip())

    for cand in candidates:
        try:
            obj = json.loads(cand)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and "choice" in obj:
            val = obj["choice"]
            if isinstance(val, int) and not isinstance(val, bool):
                reason = str(obj.get("reason", ""))[:160]
                return val, reason
            if isinstance(val, str) and val.strip().isdigit():
                reason = str(obj.get("reason", ""))[:160]
                return int(val.strip()), reason

    # 4. Bare integer fallback
    if stripped.isdigit():
        return int(stripped), ""
    return None, ""


def _safe_fallback_choice(snapshot: dict) -> int:
    """Pick PASS if available, otherwise choice 0."""
    for act in snapshot.get("legal_actions", []):
        if act.get("type") == "PASS":
            return int(act["choice"])
    return 0


class ArenaPlayer:
    name: str

    def decide(
        self,
        snapshot: dict,
        *,
        rules_prompt: str,
        session: HeadlessSession,
    ) -> PlayerDecision:
        raise NotImplementedError


class OpenAICompatPlayer(ArenaPlayer):
    """Player backed by any OpenAI-compatible /chat/completions HTTP API."""

    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        model: str,
        api_key: str | None = None,
        api_key_env: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 256,
        timeout: float = 60.0,
        max_retries: int = 2,
        extra_body: dict[str, Any] | None = None,
    ):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.api_key_env = api_key_env
        self.temperature = float(temperature)
        self.max_tokens = int(max_tokens)
        self.timeout = float(timeout)
        self.max_retries = int(max_retries)
        self.extra_body = dict(extra_body) if extra_body else {}

    def _resolve_api_key(self) -> str:
        if self.api_key:
            return self.api_key
        if self.api_key_env:
            val = os.environ.get(self.api_key_env, "")
            if val:
                return val
        return "EMPTY"

    def _call_api(self, messages: list[dict[str, str]]) -> tuple[str, int, int]:
        url = (
            self.base_url
            if self.base_url.endswith("/chat/completions")
            else f"{self.base_url}/chat/completions"
        )
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        body.update(self.extra_body)
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._resolve_api_key()}",
        }
        req = urlrequest.Request(url, data=data, headers=headers, method="POST")
        try:
            with urlrequest.urlopen(req, timeout=self.timeout) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
        except urlerror.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"HTTP {exc.code} from {self.name}: {detail}") from exc
        except urlerror.URLError as exc:
            raise RuntimeError(f"Network error from {self.name}: {exc.reason}") from exc

        choices = raw.get("choices") or []
        content = ""
        if choices:
            msg = choices[0].get("message") or {}
            content = str(msg.get("content") or "")
        usage = raw.get("usage") or {}
        ptok = int(usage.get("prompt_tokens") or 0)
        ctok = int(usage.get("completion_tokens") or 0)
        return content, ptok, ctok

    def decide(
        self,
        snapshot: dict,
        *,
        rules_prompt: str,
        session: HeadlessSession,
    ) -> PlayerDecision:
        valid_choices = [int(a["choice"]) for a in snapshot["legal_actions"]]
        user_content = json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))
        messages: list[dict[str, str]] = [
            {"role": "system", "content": rules_prompt},
            {"role": "user", "content": user_content},
        ]

        t0 = time.perf_counter()
        total_ptok = 0
        total_ctok = 0
        illegal = 0
        last_raw = ""

        for attempt in range(self.max_retries + 1):
            try:
                raw_text, ptok, ctok = self._call_api(messages)
                total_ptok += ptok
                total_ctok += ctok
                last_raw = raw_text
            except Exception as exc:
                illegal += 1
                last_raw = f"API_ERROR: {exc}"
                if attempt >= self.max_retries:
                    break
                continue

            choice, reason = parse_llm_decision(raw_text)
            if choice is not None and choice in valid_choices:
                return PlayerDecision(
                    choice=choice,
                    reason=reason,
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    prompt_tokens=total_ptok,
                    completion_tokens=total_ctok,
                    retries=attempt,
                    illegal_attempts=illegal,
                    used_fallback=False,
                    raw_output=raw_text[:240],
                )

            illegal += 1
            if attempt < self.max_retries:
                messages.append({"role": "assistant", "content": raw_text[:240]})
                messages.append({
                    "role": "user",
                    "content": (
                        f"无效输出。请仅返回单行 JSON，且 choice 必须是以下合法整数之一：{valid_choices}。"
                        '格式示例：{"choice": 0, "reason": "简短理由"}'
                    ),
                })

        fb = _safe_fallback_choice(snapshot)
        return PlayerDecision(
            choice=fb,
            reason="fallback_after_invalid_output",
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            prompt_tokens=total_ptok,
            completion_tokens=total_ctok,
            retries=self.max_retries,
            illegal_attempts=illegal,
            used_fallback=True,
            raw_output=last_raw[:240],
        )


class NeuralPlayer(ArenaPlayer):
    """Wraps a GYMJ V4 neural checkpoint (e.g. shapeconn-v1) as an Arena seat."""

    def __init__(self, *, name: str, v4_model: str, device: str = "cpu"):
        self.name = name
        self.v4_model = str(Path(v4_model).resolve())
        self.device = device
        self._agent = _load_neural_agent(self.v4_model, device=device)
        self._lock = threading.Lock()

    def decide(
        self,
        snapshot: dict,
        *,
        rules_prompt: str,
        session: HeadlessSession,
    ) -> PlayerDecision:
        t0 = time.perf_counter()
        with self._lock:
            aid = int(self._agent.select_from_arena(session.arena))
        choice_map = {int(a["action_id"]): int(a["choice"]) for a in snapshot["legal_actions"]}
        choice = choice_map[aid]
        return PlayerDecision(
            choice=choice,
            reason="neural_argmax",
            latency_ms=(time.perf_counter() - t0) * 1000.0,
        )


class TeacherPlayer(ArenaPlayer):
    """Deterministic ShantenTeacher seat."""

    def __init__(self, *, name: str = "Teacher"):
        self.name = name
        self._local = threading.local()

    def decide(
        self,
        snapshot: dict,
        *,
        rules_prompt: str,
        session: HeadlessSession,
    ) -> PlayerDecision:
        t0 = time.perf_counter()
        teacher = getattr(self._local, "teacher", None)
        if teacher is None:
            teacher = ShantenTeacher()
            self._local.teacher = teacher
        seat = int(snapshot["self"]["seat"])
        teacher._random.seed(f"{session.seed}:{len(session._action_history)}:{seat}")
        obs = _gymj.ObservationEncoder.encode(session.arena, seat)
        assert session._current_encoded is not None
        aid = int(teacher.select_action_id(obs, session._current_encoded.legal_mask))
        choice_map = {int(a["action_id"]): int(a["choice"]) for a in snapshot["legal_actions"]}
        return PlayerDecision(
            choice=choice_map[aid],
            reason="shanten_teacher",
            latency_ms=(time.perf_counter() - t0) * 1000.0,
        )


class RandomPlayer(ArenaPlayer):
    """Deterministic random baseline seat."""

    def __init__(self, *, name: str = "Random"):
        self.name = name

    def decide(
        self,
        snapshot: dict,
        *,
        rules_prompt: str,
        session: HeadlessSession,
    ) -> PlayerDecision:
        t0 = time.perf_counter()
        seat = int(snapshot["self"]["seat"])
        rng = random.Random(f"{session.seed}:{len(session._action_history)}:{seat}")
        choices = [int(a["choice"]) for a in snapshot["legal_actions"]]
        return PlayerDecision(
            choice=int(rng.choice(choices)),
            reason="random",
            latency_ms=(time.perf_counter() - t0) * 1000.0,
        )


def load_roster_from_json(path: Path | str) -> list[ArenaPlayer]:
    """Load 4 ArenaPlayer instances from a JSON roster file."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    entries = raw["players"] if isinstance(raw, dict) and "players" in raw else raw
    if not isinstance(entries, list) or len(entries) != 4:
        raise ValueError("roster JSON must define exactly 4 players")

    players: list[ArenaPlayer] = []
    seen_names: set[str] = set()
    for idx, item in enumerate(entries):
        ptype = str(item.get("type", "openai_compat")).lower()
        name = str(item.get("name") or f"Player-{idx}")
        if name in seen_names:
            name = f"{name}#{idx}"
        seen_names.add(name)

        if ptype == "openai_compat":
            players.append(OpenAICompatPlayer(
                name=name,
                base_url=str(item["base_url"]),
                model=str(item["model"]),
                api_key=item.get("api_key"),
                api_key_env=item.get("api_key_env"),
                temperature=float(item.get("temperature", 0.2)),
                max_tokens=int(item.get("max_tokens", 256)),
                timeout=float(item.get("timeout", 60.0)),
                max_retries=int(item.get("max_retries", 2)),
                extra_body=item.get("extra_body"),
            ))
        elif ptype == "neural":
            players.append(NeuralPlayer(
                name=name,
                v4_model=str(item["v4_model"]),
                device=str(item.get("device", "cpu")),
            ))
        elif ptype == "teacher":
            players.append(TeacherPlayer(name=name))
        elif ptype == "random":
            players.append(RandomPlayer(name=name))
        else:
            raise ValueError(f"unsupported player type: {ptype}")
    return players


def run_single_round(
    seat_players: list[ArenaPlayer],
    *,
    seed: int,
    dealer: int = 0,
    tile_format: str = "zh",
    assist: str = "basic",
) -> dict[str, Any]:
    """Play one complete 4-player round and return terminal result + step trace."""
    if len(seat_players) != 4:
        raise ValueError("seat_players must contain exactly 4 players")

    rules_prompt = build_rules_prompt(tile_format=tile_format, assist=assist)
    session = HeadlessSession(
        seed=seed,
        dealer=dealer,
        seat=0,
        opponent="external",
        tile_format=tile_format,
        assist=assist,
    )

    per_seat_stats = [
        {
            "decisions": 0,
            "illegal_attempts": 0,
            "fallbacks": 0,
            "latency_ms": 0.0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
        }
        for _ in range(4)
    ]
    trace: list[dict[str, Any]] = []

    snap = session.advance()
    while snap["event"] == "decision":
        seat = int(snap["self"]["seat"])
        player = seat_players[seat]
        dec = player.decide(snap, rules_prompt=rules_prompt, session=session)

        st = per_seat_stats[seat]
        st["decisions"] += 1
        st["illegal_attempts"] += dec.illegal_attempts
        st["fallbacks"] += 1 if dec.used_fallback else 0
        st["latency_ms"] += dec.latency_ms
        st["prompt_tokens"] += dec.prompt_tokens
        st["completion_tokens"] += dec.completion_tokens

        chosen_act = snap["legal_actions"][dec.choice]
        trace.append({
            "step": snap["step"],
            "seat": seat,
            "player": player.name,
            "wall_remaining": snap["round"]["wall_remaining"],
            "hand": snap["self"]["hand"],
            "choice": dec.choice,
            "action": chosen_act,
            "reason": dec.reason,
            "latency_ms": round(dec.latency_ms, 1),
            "retries": dec.retries,
            "fallback": dec.used_fallback,
        })
        snap = session.submit(dec.choice)

    return {
        "seed": seed,
        "dealer": dealer,
        "seat_names": [p.name for p in seat_players],
        "round_end": snap,
        "per_seat_stats": per_seat_stats,
        "trace": trace,
    }


@dataclass
class _PlayerTotals:
    name: str
    rounds: int = 0
    total_score: int = 0
    hu_count: int = 0
    fangpao_count: int = 0
    jiao_count: int = 0
    decisions: int = 0
    illegal_attempts: int = 0
    fallbacks: int = 0
    latency_ms: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    breakdown: dict[str, int] = field(
        default_factory=lambda: {
            "hu": 0,
            "chicken": 0,
            "responsibility_chicken": 0,
            "bean": 0,
            "cha_jiao": 0,
        }
    )


def run_duplicate_match(
    players: list[ArenaPlayer],
    *,
    seeds: list[int],
    rotate_seats: bool = True,
    tile_format: str = "zh",
    assist: str = "basic",
    output_dir: Path | str | None = None,
    max_workers: int = 1,
) -> dict[str, Any]:
    """Run a multi-round (optionally 4-way seat-rotated duplicate) tournament."""
    if len(players) != 4:
        raise ValueError("players must contain exactly 4 players")

    schedule: list[tuple[int, int, list[ArenaPlayer]]] = []
    for wall_seed in seeds:
        rotations = range(4) if rotate_seats else (0,)
        for rot in rotations:
            rotated = players[rot:] + players[:rot]
            schedule.append((int(wall_seed), int(rot), rotated))

    t0 = time.perf_counter()
    results: list[dict[str, Any]] = []
    if max_workers <= 1 or len(schedule) == 1:
        for wall_seed, dealer, seat_players in schedule:
            results.append(run_single_round(
                seat_players,
                seed=wall_seed,
                dealer=dealer,
                tile_format=tile_format,
                assist=assist,
            ))
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futs = [
                pool.submit(
                    run_single_round,
                    seat_players,
                    seed=wall_seed,
                    dealer=dealer,
                    tile_format=tile_format,
                    assist=assist,
                )
                for wall_seed, dealer, seat_players in schedule
            ]
            for fut in as_completed(futs):
                results.append(fut.result())

    totals = {p.name: _PlayerTotals(name=p.name) for p in players}
    for res in results:
        re_snap = res["round_end"]
        hu_seats = {int(h["seat"]) for h in re_snap["hu_details"]}
        fp_seat = re_snap["round"].get("fangpao_seat")
        for seat, pname in enumerate(res["seat_names"]):
            t = totals[pname]
            p_info = re_snap["players"][seat]
            st = res["per_seat_stats"][seat]
            t.rounds += 1
            t.total_score += int(p_info["score_delta"])
            if seat in hu_seats:
                t.hu_count += 1
            if fp_seat == seat:
                t.fangpao_count += 1
            if p_info["is_jiao"]:
                t.jiao_count += 1
            for k, v in p_info["breakdown"].items():
                t.breakdown[k] += int(v)
            t.decisions += st["decisions"]
            t.illegal_attempts += st["illegal_attempts"]
            t.fallbacks += st["fallbacks"]
            t.latency_ms += st["latency_ms"]
            t.prompt_tokens += st["prompt_tokens"]
            t.completion_tokens += st["completion_tokens"]

    leaderboard = []
    for t in sorted(totals.values(), key=lambda x: x.total_score, reverse=True):
        r = max(t.rounds, 1)
        d = max(t.decisions, 1)
        leaderboard.append({
            "name": t.name,
            "rounds": t.rounds,
            "total_score": t.total_score,
            "avg_score": round(t.total_score / r, 3),
            "hu_count": t.hu_count,
            "hu_rate": round(t.hu_count / r, 4),
            "fangpao_count": t.fangpao_count,
            "fangpao_rate": round(t.fangpao_count / r, 4),
            "jiao_rate": round(t.jiao_count / r, 4),
            "breakdown": t.breakdown,
            "decisions": t.decisions,
            "illegal_attempts": t.illegal_attempts,
            "fallbacks": t.fallbacks,
            "avg_latency_ms": round(t.latency_ms / d, 1),
            "prompt_tokens": t.prompt_tokens,
            "completion_tokens": t.completion_tokens,
        })

    summary = {
        "total_rounds": len(results),
        "unique_walls": len(seeds),
        "rotate_seats": rotate_seats,
        "tile_format": tile_format,
        "assist": assist,
        "elapsed_seconds": round(time.perf_counter() - t0, 2),
        "leaderboard": leaderboard,
    }

    if output_dir is not None:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "leaderboard.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        with (out / "replays.jsonl").open("w", encoding="utf-8") as fh:
            for res in results:
                fh.write(json.dumps(res, ensure_ascii=False) + "\n")

        md_lines = [
            "# GYMJ Multi-LLM Arena Leaderboard",
            "",
            f"- Rounds: `{summary['total_rounds']}` (Unique walls: `{summary['unique_walls']}`, Seat rotation: `{rotate_seats}`, Elapsed: `{summary['elapsed_seconds']}s`)",
            "",
            "| Rank | Player | Total | Avg/Round | Hu% | FP% | Jiao% | Illegal | Avg Latency | Tokens (in/out) |",
            "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for rank, row in enumerate(leaderboard, 1):
            md_lines.append(
                f"| {rank} | {row['name']} | {row['total_score']:+d} | {row['avg_score']:+.3f} | "
                f"{row['hu_rate']*100:.1f}% | {row['fangpao_rate']*100:.1f}% | {row['jiao_rate']*100:.1f}% | "
                f"{row['illegal_attempts']} | {row['avg_latency_ms']:.0f}ms | "
                f"{row['prompt_tokens']}/{row['completion_tokens']} |"
            )
        (out / "leaderboard.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    return summary
