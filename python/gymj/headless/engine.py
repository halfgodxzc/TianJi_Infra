"""Headless single-round game controller with deterministic replay and state persistence."""
from __future__ import annotations

import json
from pathlib import Path
import random
from typing import Any

from .. import _gymj
from ..chongfeng import ChongfengTracker
from ..teacher import ShantenTeacher
from .snapshot import (
    PLAYER_COUNT,
    build_decision_snapshot,
    build_round_end_snapshot,
    format_tile,
)

_REL_SEAT_NAMES = ("自己", "下家", "对家", "上家")


def _load_neural_agent(v4_model_path: str, device: str = "cpu"):
    try:
        from ..v4_agent import V4Agent, load_v4_actor_checkpoint
    except ImportError as exc:
        raise ImportError(
            "Built-in neural checkpoint loading requires an external model backend "
            "(not included in the pure TianJi_Infra release). "
            "Pass a custom `neural_agent` implementing `select_from_arena(arena) -> int`, "
            "or subclass `gymj.headless.ArenaPlayer`."
        ) from exc

    actor, _ = load_v4_actor_checkpoint(v4_model_path, device=device)
    actor.eval()
    return V4Agent(actor, device=device)


class HeadlessSession:
    """Drives one deterministic Guiyang Mahjong round for an external LLM/CLI player."""

    def __init__(
        self,
        *,
        seed: int = 1001,
        dealer: int = 0,
        seat: int = 0,
        opponent: str = "teacher",
        v4_model: str | None = None,
        device: str = "cpu",
        tile_format: str = "zh",
        assist: str = "none",
        neural_agent=None,
    ):
        if opponent not in ("teacher", "random", "neural", "external"):
            raise ValueError("opponent must be one of: teacher, random, neural, external")
        if opponent == "neural" and neural_agent is None and not v4_model:
            raise ValueError("opponent='neural' requires --v4-model")
        if not 0 <= dealer < PLAYER_COUNT:
            raise ValueError("dealer must be in 0..3")
        if not 0 <= seat < PLAYER_COUNT:
            raise ValueError("seat must be in 0..3")
        if tile_format not in ("zh", "ascii"):
            raise ValueError("tile_format must be 'zh' or 'ascii'")
        if assist not in ("none", "basic"):
            raise ValueError("assist must be 'none' or 'basic'")

        self.seed = int(seed)
        self.dealer = int(dealer)
        self.seat = int(seat)
        self.opponent = opponent
        self.v4_model = str(Path(v4_model).resolve()) if v4_model else None
        self.device = device
        self.tile_format = tile_format
        self.assist = assist

        self._teacher = ShantenTeacher() if opponent == "teacher" else None
        self._rng = random.Random(self.seed ^ 0x9E3779B9)
        self._neural_agent = neural_agent
        if opponent == "neural" and self._neural_agent is None:
            assert self.v4_model is not None
            self._neural_agent = _load_neural_agent(self.v4_model, device=device)

        self.arena = _gymj.Arena(seed=self.seed, dealer=self.dealer)
        self.arena.start_round()
        self.tracker = ChongfengTracker()
        self._last_chongfeng_discard: tuple[int, int] | None = None
        self._recent_events: list[dict] = []
        self._action_history: list[int] = []
        self._decision_steps = 0
        self._illegal_attempts = 0
        self._current_encoded = None
        self._current_player: int | None = None

    @property
    def finished(self) -> bool:
        return bool(self.arena.finished)

    def _is_external_seat(self, player: int) -> bool:
        if self.opponent == "external":
            return True
        return player == self.seat

    def _apply_action(self, player: int, encoded, action_id: int, *, record_recent: bool = True) -> None:
        act = encoded.action_at(action_id)
        atype = act.type.name
        tid = int(act.tile.id)
        is_cf = False
        if atype == "DISCARD" and 0 <= tid < 27:
            is_cf = self.tracker.observe_discard(player, tid)
            self._last_chongfeng_discard = (player, tid) if is_cf else None
        elif atype in ("PON", "DAIMINKAN", "ANKAN", "KAKAN", "TSUMO", "RON"):
            self._last_chongfeng_discard = None

        if record_recent and atype != "PASS":
            ev: dict[str, Any] = {
                "seat": player,
                "seat_rel": _REL_SEAT_NAMES[(player - self.seat) % PLAYER_COUNT],
                "type": atype,
            }
            if 0 <= tid < 27:
                ev["tile"] = format_tile(tid, self.tile_format)
            if is_cf:
                ev["chongfeng"] = True
            self._recent_events.append(ev)

        self._action_history.append(int(action_id))
        self.arena.submit_action(act)

    def _select_opponent_action(self, player: int, encoded) -> int:
        legal_ids = [int(x) for x in encoded.legal_action_ids]
        if len(legal_ids) == 1:
            return legal_ids[0]
        step_seed = f"{self.seed}:{len(self._action_history)}:{player}"
        if self.opponent == "teacher":
            assert self._teacher is not None
            self._teacher._random.seed(step_seed)
            obs = _gymj.ObservationEncoder.encode(self.arena, player)
            return int(self._teacher.select_action_id(obs, encoded.legal_mask))
        if self.opponent == "random":
            self._rng.seed(step_seed)
            return int(self._rng.choice(legal_ids))
        if self.opponent == "neural":
            assert self._neural_agent is not None
            return int(self._neural_agent.select_from_arena(self.arena))
        raise RuntimeError(f"Unsupported opponent mode: {self.opponent}")

    def advance(self) -> dict:
        """Advance engine through forced/opponent actions until next external decision or round_end."""
        while not self.arena.finished:
            dec = self.arena.current_decision()
            player = int(dec.player)
            encoded = _gymj.ActionEncoder.encode_legal_actions(dec.legal_actions)
            legal_ids = [int(x) for x in encoded.legal_action_ids]

            if len(legal_ids) == 1:
                self._apply_action(player, encoded, legal_ids[0], record_recent=True)
                continue

            if not self._is_external_seat(player):
                aid = self._select_opponent_action(player, encoded)
                self._apply_action(player, encoded, aid, record_recent=True)
                continue

            self._current_encoded = encoded
            self._current_player = player
            self._decision_steps += 1
            snap = build_decision_snapshot(
                self.arena,
                player,
                encoded,
                self.tracker,
                step=self._decision_steps,
                seed=self.seed,
                dealer=self.dealer,
                recent_events=list(self._recent_events),
                tile_format=self.tile_format,
                assist=self.assist,
                last_chongfeng_discard=self._last_chongfeng_discard,
            )
            self._recent_events.clear()
            return snap

        self._current_encoded = None
        self._current_player = None
        return build_round_end_snapshot(
            self.arena,
            self.seat,
            seed=self.seed,
            dealer=self.dealer,
            total_steps=self._decision_steps,
            illegal_attempts=self._illegal_attempts,
            tile_format=self.tile_format,
        )

    def current_snapshot(self) -> dict:
        """Return snapshot for the currently paused decision (or round_end if finished)."""
        if self.arena.finished:
            return build_round_end_snapshot(
                self.arena,
                self.seat,
                seed=self.seed,
                dealer=self.dealer,
                total_steps=self._decision_steps,
                illegal_attempts=self._illegal_attempts,
                tile_format=self.tile_format,
            )
        if self._current_encoded is None or self._current_player is None:
            return self.advance()
        return build_decision_snapshot(
            self.arena,
            self._current_player,
            self._current_encoded,
            self.tracker,
            step=self._decision_steps,
            seed=self.seed,
            dealer=self.dealer,
            recent_events=[],
            tile_format=self.tile_format,
            assist=self.assist,
            last_chongfeng_discard=self._last_chongfeng_discard,
        )

    def submit(self, payload: int | str | dict) -> dict:
        """Submit an external player's choice (or action_id) and advance to next snapshot.

        On invalid input, does NOT advance the game; increments illegal_attempts and
        returns an error JSON payload with valid_choices so the LLM can retry cleanly.
        """
        if self.arena.finished:
            return {
                "event": "error",
                "message": "round is already finished",
                "finished": True,
            }
        if self._current_encoded is None or self._current_player is None:
            self.advance()
            if self.arena.finished:
                return self.current_snapshot()

        assert self._current_encoded is not None
        assert self._current_player is not None
        legal_ids = [int(x) for x in self._current_encoded.legal_action_ids]
        valid_choices = list(range(len(legal_ids)))

        def _err(msg: str) -> dict:
            self._illegal_attempts += 1
            return {
                "event": "error",
                "message": msg,
                "valid_choices": valid_choices,
                "valid_action_ids": legal_ids,
                "illegal_attempts": self._illegal_attempts,
            }

        action_id: int | None = None
        if isinstance(payload, int) and not isinstance(payload, bool):
            if 0 <= payload < len(legal_ids):
                action_id = legal_ids[payload]
            else:
                return _err(f"choice {payload} out of range 0..{len(legal_ids)-1}")
        elif isinstance(payload, str):
            text = payload.strip()
            if text.isdigit():
                idx = int(text)
                if 0 <= idx < len(legal_ids):
                    action_id = legal_ids[idx]
                else:
                    return _err(f"choice {idx} out of range 0..{len(legal_ids)-1}")
            else:
                try:
                    parsed = json.loads(text)
                except json.JSONDecodeError as exc:
                    return _err(f"invalid JSON input: {exc.msg}")
                if not isinstance(parsed, dict):
                    return _err("JSON input must be an object with 'choice' or 'action_id'")
                return self.submit(parsed)
        elif isinstance(payload, dict):
            if "choice" in payload:
                c = payload["choice"]
                if isinstance(c, bool) or not isinstance(c, int):
                    return _err("'choice' must be an integer")
                if not 0 <= c < len(legal_ids):
                    return _err(f"choice {c} out of range 0..{len(legal_ids)-1}")
                action_id = legal_ids[c]
            elif "action_id" in payload:
                aid = payload["action_id"]
                if isinstance(aid, bool) or not isinstance(aid, int):
                    return _err("'action_id' must be an integer")
                if aid not in legal_ids:
                    return _err(f"action_id {aid} is not legal in current state")
                action_id = aid
            else:
                return _err("input object must contain 'choice' or 'action_id'")
        else:
            return _err("unsupported input type; expected int, JSON string, or dict")

        self._apply_action(self._current_player, self._current_encoded, action_id, record_recent=False)
        self._current_encoded = None
        self._current_player = None
        return self.advance()

    def save_state(self, path: Path | str) -> None:
        """Persist compact replayable state (< 1 KB) for stateless CLI invocations."""
        data = {
            "version": 1,
            "seed": self.seed,
            "dealer": self.dealer,
            "seat": self.seat,
            "opponent": self.opponent,
            "v4_model": self.v4_model,
            "device": self.device,
            "tile_format": self.tile_format,
            "assist": self.assist,
            "action_history": self._action_history,
            "decision_steps": self._decision_steps,
            "illegal_attempts": self._illegal_attempts,
        }
        dest = Path(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")

    @classmethod
    def load_state(cls, path: Path | str, *, neural_agent=None) -> "HeadlessSession":
        """Reconstruct exact session state by deterministically replaying action_history."""
        data = json.loads(Path(path).read_text(encoding="utf8"))
        session = cls(
            seed=data["seed"],
            dealer=data["dealer"],
            seat=data["seat"],
            opponent=data["opponent"],
            v4_model=data.get("v4_model"),
            device=data.get("device", "cpu"),
            tile_format=data.get("tile_format", "zh"),
            assist=data.get("assist", "none"),
            neural_agent=neural_agent,
        )
        for aid in data["action_history"]:
            if session.arena.finished:
                raise RuntimeError("saved action_history continues past terminal state")
            dec = session.arena.current_decision()
            p = int(dec.player)
            enc = _gymj.ActionEncoder.encode_legal_actions(dec.legal_actions)
            if not enc.is_legal(aid):
                raise RuntimeError(f"saved action_id {aid} is illegal during replay")
            session._apply_action(p, enc, int(aid), record_recent=False)

        session._illegal_attempts = int(data.get("illegal_attempts", 0))
        if not session.arena.finished:
            dec = session.arena.current_decision()
            session._current_player = int(dec.player)
            session._current_encoded = _gymj.ActionEncoder.encode_legal_actions(dec.legal_actions)
        session._decision_steps = int(data.get("decision_steps", 0))
        return session
