"""Self-contained, strictly partial-observation JSON snapshot builders for GYMJ."""
from __future__ import annotations

from typing import Sequence

from .. import _gymj
from ..chongfeng import ChongfengTracker, FIXED_CHICKEN_TILE_IDS

PLAYER_COUNT = 4
_SUITS_ZH = ("万", "筒", "条")
_SUITS_ASCII = ("m", "p", "s")
_REL_SEAT_NAMES = ("自己", "下家", "对家", "上家")


def format_tile(tile_id: int, tile_format: str = "zh") -> str:
    if not 0 <= tile_id < 27:
        return ""
    rank = tile_id % 9 + 1
    suit = tile_id // 9
    if tile_format == "ascii":
        return f"{rank}{_SUITS_ASCII[suit]}"
    return f"{rank}{_SUITS_ZH[suit]}"


def _rel_seat(observer: int, target: int) -> str:
    if not 0 <= target < PLAYER_COUNT:
        return ""
    return _REL_SEAT_NAMES[(target - observer) % PLAYER_COUNT]


def _expand_hand(hand_counts: Sequence[int], tile_format: str) -> list[str]:
    tiles: list[str] = []
    for tid, cnt in enumerate(hand_counts):
        c = int(cnt)
        if c > 0:
            name = format_tile(tid, tile_format)
            tiles.extend([name] * c)
    return tiles


def build_decision_snapshot(
    arena,
    observer: int,
    encoded_decision,
    tracker: ChongfengTracker,
    *,
    step: int,
    seed: int,
    dealer: int,
    recent_events: list[dict],
    tile_format: str = "zh",
    assist: str = "none",
    last_chongfeng_discard: tuple[int, int] | None = None,
) -> dict:
    """Build a strictly partial-observation, self-contained JSON snapshot for one decision."""
    obs = _gymj.ObservationEncoder.encode(arena, observer)
    hand_counts = [int(c) for c in obs.hand_counts]
    hand_tiles = _expand_hand(hand_counts, tile_format)

    # Optional assist features from C++ DecisionFeatureEncoder
    feat = None
    if assist == "basic":
        feat = _gymj.DecisionFeatureEncoder.encode(arena, observer)

    # Partition chronological public discard river by relative seat (0=自己, 1=下家, 2=对家, 3=上家)
    discards_by_rel: list[list[str]] = [[] for _ in range(PLAYER_COUNT)]
    for i in range(int(obs.discard_count)):
        ev = obs.discards[i]
        rel_p = int(ev.relative_actor)
        tid = int(ev.tile)
        if 0 <= rel_p < PLAYER_COUNT and 0 <= tid < 27:
            label = format_tile(tid, tile_format)
            if bool(ev.was_called):
                label = f"{label}*"
            discards_by_rel[rel_p].append(label)

    # Build public per-player view in relative order (自己, 下家, 对家, 上家)
    players_view = []
    ready_kinds = list(obs.ready_kinds)
    for rel in range(PLAYER_COUNT):
        abs_p = (observer + rel) % PLAYER_COUNT
        pl = arena.player(abs_p)
        melds = [
            {
                "type": m.type.name,
                "tile": format_tile(int(m.tile.id), tile_format),
                "from": _rel_seat(observer, int(m.source)) if int(m.source) != abs_p else "自己",
            }
            for m in pl.melds
        ]
        hand_count = int(sum(int(x) for x in pl.hand))
        rk_val = ready_kinds[rel] if rel < len(ready_kinds) else 0
        rk = rk_val.name if hasattr(rk_val, "name") else _gymj.ReadyKind(int(rk_val)).name
        players_view.append({
            "seat": abs_p,
            "seat_rel": _REL_SEAT_NAMES[rel],
            "is_dealer": abs_p == dealer,
            "hand_count": hand_count,
            "ready": rk,
            "melds": melds,
            "discards": discards_by_rel[rel],
        })

    # Current discard on the table (during response phase)
    cur_disc_id = int(obs.current_discard)
    cur_disc_rel = int(obs.current_discard_actor)
    current_discard = None
    if 0 <= cur_disc_id < 27 and 0 <= cur_disc_rel < PLAYER_COUNT:
        abs_actor = (observer + cur_disc_rel) % PLAYER_COUNT
        current_discard = {
            "tile": format_tile(cur_disc_id, tile_format),
            "from_seat": abs_actor,
            "from_rel": _REL_SEAT_NAMES[cur_disc_rel],
        }

    # Build legal actions menu with Just-in-Time Guiyang rule tags/hints
    legal_ids = [int(aid) for aid in encoded_decision.legal_action_ids]
    legal_actions = []
    for choice, aid in enumerate(legal_ids):
        act = encoded_decision.action_at(aid)
        atype = act.type.name
        tid = int(act.tile.id)
        tname = format_tile(tid, tile_format) if 0 <= tid < 27 else None
        entry: dict = {
            "choice": choice,
            "action_id": aid,
            "type": atype,
        }
        if tname is not None:
            entry["tile"] = tname
        if atype in ("PON", "DAIMINKAN", "RON") and 0 <= int(act.target) < PLAYER_COUNT:
            entry["from"] = _rel_seat(observer, int(act.target))

        tags: list[str] = []
        hints: list[str] = []
        if atype == "DISCARD" and 0 <= tid < 27:
            if tracker.can_chongfeng(observer, tid):
                tags.append("CHONGFENG_CANDIDATE")
                hints.append(f"打出{tname}将成为冲锋鸡（翻倍）；但若被别家碰/杠走会触发责任鸡倒赔")
            elif tid in FIXED_CHICKEN_TILE_IDS:
                tags.append("FIXED_CHICKEN")
        elif atype in ("PON", "DAIMINKAN") and 0 <= tid < 27:
            if last_chongfeng_discard is not None and last_chongfeng_discard[1] == tid:
                tags.append("CAPTURE_RESPONSIBILITY_CHICKEN")
                hints.append(f"碰/杠走对方打出的冲锋鸡{tname}，对方将赔付责任鸡")
        elif atype in ("TSUMO", "RON"):
            tags.append("WIN_HAND")
            hints.append("立刻胡牌并结算本局")
        elif atype == "DECLARE_READY":
            tags.append("DECLARE_READY_LOCK")
            hints.append("报听：锁定手牌不能换张，胡牌加番")

        if tags:
            entry["tags"] = tags
        if hints:
            entry["hint"] = "；".join(hints)

        if feat is not None and aid < len(feat.actions):
            af = feat.actions[aid]
            if hasattr(af, "after_hand") and af.after_hand is not None:
                best_sh = min(int(r.shanten) for r in af.after_hand.routes)
                best_eff = max(int(r.effective_draws.copies) for r in af.after_hand.routes)
                entry["shanten_after"] = best_sh
                entry["effective_draws"] = best_eff

        legal_actions.append(entry)

    # Self status (including waits if tenpai)
    self_info: dict = {
        "seat": observer,
        "hand": hand_tiles,
        "hand_count": len(hand_tiles),
        "shanten": int(obs.shanten),
        "is_tenpai": int(obs.shanten) == 0,
    }
    wait_mask = int(getattr(obs, "waits", 0))
    if wait_mask:
        waits = [format_tile(tid, tile_format) for tid in range(27) if (wait_mask >> tid) & 1]
        if waits:
            self_info["waits"] = waits

    snapshot: dict = {
        "event": "decision",
        "step": step,
        "round": {
            "seed": seed,
            "dealer": dealer,
            "dealer_rel": _rel_seat(observer, dealer),
            "phase": obs.phase.name,
            "wall_remaining": int(arena.wall_remaining),
            "seen_fixed_chickens": [
                format_tile(t, tile_format) for t in sorted(tracker.seen_fixed_chickens)
            ],
        },
        "self": self_info,
        "current_discard": current_discard,
        "players": players_view,
        "recent_events": recent_events,
        "legal_actions": legal_actions,
    }

    if assist == "basic":
        vis = [int(v) for v in obs.visible_counts]
        snapshot["visible_remaining"] = {
            format_tile(tid, tile_format): max(0, 4 - vis[tid])
            for tid in range(27)
            if vis[tid] > 0
        }

    return snapshot


def build_round_end_snapshot(
    arena,
    observer: int,
    *,
    seed: int,
    dealer: int,
    total_steps: int,
    illegal_attempts: int,
    tile_format: str = "zh",
) -> dict:
    """Build the terminal round_end JSON snapshot with full 5-category settlement."""
    result = arena.result
    rs = arena.round_settlement
    deltas = [int(v) for v in rs.ledger.score_deltas]

    cat_names = ("hu", "chicken", "responsibility_chicken", "bean", "cha_jiao")
    per_player_cats = [{c: 0 for c in cat_names} for _ in range(PLAYER_COUNT)]
    for t in rs.ledger.transfers:
        cname = t.category.name
        pts = int(t.points)
        key = (
            "hu" if cname == "HU" else
            "chicken" if cname == "CHICKEN" else
            "responsibility_chicken" if cname == "RESPONSIBILITY_CHICKEN" else
            "bean" if "BEAN" in cname else
            "cha_jiao" if cname == "CHA_JIAO" else None
        )
        if key is not None:
            per_player_cats[int(t.from_player)][key] -= pts
            per_player_cats[int(t.to_player)][key] += pts

    hu_details = [
        {
            "seat": int(hu.player_id),
            "seat_rel": _rel_seat(observer, int(hu.player_id)),
            "pattern": hu.features.pattern.name,
            "fan": int(hu.score.total_fan),
            "points": int(hu.score.hu_points),
            "items": [{"type": it.type.name, "fan": int(it.fan)} for it in hu.score.items],
        }
        for hu in rs.hu_settlements
    ]

    cha_jiao_details = [
        {
            "seat": int(cj.player_id),
            "seat_rel": _rel_seat(observer, int(cj.player_id)),
            "best_wait": format_tile(int(cj.best_wait.id), tile_format),
            "pattern": cj.features.pattern.name,
            "fan": int(cj.score.total_fan),
            "points": int(cj.score.hu_points),
        }
        for cj in rs.cha_jiao_settlements
    ]

    ch = rs.chicken
    ind_tile = (
        format_tile(int(ch.indicator.id), tile_format)
        if ch is not None and ch.indicator is not None
        else None
    )
    flip_tile = (
        format_tile(int(ch.flipped_chicken.id), tile_format)
        if ch is not None and ch.flipped_chicken is not None
        else None
    )

    players_summary = []
    for p in range(PLAYER_COUNT):
        pl = arena.player(p)
        pch = None if ch is None else ch.players[p]
        players_summary.append({
            "seat": p,
            "seat_rel": _rel_seat(observer, p),
            "score_delta": deltas[p],
            "breakdown": per_player_cats[p],
            "is_jiao": bool(pch.is_jiao) if pch is not None else False,
            "hand": _expand_hand([int(x) for x in pl.hand], tile_format),
        })

    fp = int(result.fangpao_player)
    hu_tid = int(result.hu_tile.id)
    return {
        "event": "round_end",
        "round": {
            "seed": seed,
            "dealer": dealer,
            "wall_remaining": int(arena.wall_remaining),
            "reason": result.reason.name,
            "hu_tile": format_tile(hu_tid, tile_format) if 0 <= hu_tid < 27 else None,
            "fangpao_seat": fp if 0 <= fp < PLAYER_COUNT else None,
            "fangpao_rel": _rel_seat(observer, fp) if 0 <= fp < PLAYER_COUNT else None,
            "chicken_indicator": ind_tile,
            "flipped_chicken": flip_tile,
        },
        "self_seat": observer,
        "self_score_delta": deltas[observer],
        "score_deltas": deltas,
        "hu_details": hu_details,
        "cha_jiao_details": cha_jiao_details,
        "players": players_summary,
        "metrics": {
            "decision_steps": total_steps,
            "illegal_attempts": illegal_attempts,
        },
    }
