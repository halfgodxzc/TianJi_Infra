from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from gymj.headless import HeadlessSession, build_rules_prompt, format_tile


class HeadlessTests(unittest.TestCase):
    def test_rules_prompt_variants(self):
        zh_none = build_rules_prompt(tile_format="zh", assist="none")
        self.assertIn("冲锋鸡", zh_none)
        self.assertIn("责任鸡", zh_none)
        self.assertIn("1条", zh_none)
        self.assertIn("无豆平胡", zh_none)
        self.assertNotIn("assist=basic", zh_none)

        ascii_basic = build_rules_prompt(tile_format="ascii", assist="basic")
        self.assertIn("1s", ascii_basic)
        self.assertIn("8p", ascii_basic)
        self.assertIn("shanten_after", ascii_basic)

    def test_format_tile(self):
        self.assertEqual(format_tile(0, "zh"), "1万")
        self.assertEqual(format_tile(16, "zh"), "8筒")
        self.assertEqual(format_tile(18, "zh"), "1条")
        self.assertEqual(format_tile(16, "ascii"), "8p")
        self.assertEqual(format_tile(18, "ascii"), "1s")

    def test_strict_partial_observability_and_full_round(self):
        sess = HeadlessSession(seed=20261214, dealer=0, seat=0, opponent="teacher", assist="basic")
        snap = sess.advance()
        self.assertEqual(snap["event"], "decision")
        for pl in snap["players"]:
            self.assertNotIn("hand", pl)
            self.assertNotIn("hand_counts", pl)
        self.assertIn(len(snap["self"]["hand"]), (13, 14))
        self.assertIn("visible_remaining", snap)
        self.assertGreaterEqual(len(snap["legal_actions"]), 2)

        steps = 0
        while snap["event"] == "decision":
            steps += 1
            snap = sess.submit({"choice": 0})
            self.assertLess(steps, 200)

        self.assertEqual(snap["event"], "round_end")
        self.assertEqual(sum(snap["score_deltas"]), 0)
        self.assertEqual(snap["self_score_delta"], snap["score_deltas"][0])
        self.assertEqual(snap["metrics"]["illegal_attempts"], 0)
        for p_info in snap["players"]:
            self.assertEqual(sum(p_info["breakdown"].values()), p_info["score_delta"])

    def test_illegal_inputs_do_not_advance_and_count_retries(self):
        sess = HeadlessSession(seed=1001, dealer=0, seat=0, opponent="teacher")
        snap = sess.advance()
        self.assertEqual(snap["event"], "decision")
        step_before = snap["step"]

        err1 = sess.submit("not-json")
        self.assertEqual(err1["event"], "error")
        self.assertEqual(err1["illegal_attempts"], 1)

        err2 = sess.submit({"choice": 999})
        self.assertEqual(err2["event"], "error")
        self.assertEqual(err2["illegal_attempts"], 2)

        err3 = sess.submit({"action_id": -1})
        self.assertEqual(err3["event"], "error")
        self.assertEqual(err3["illegal_attempts"], 3)

        self.assertEqual(sess.current_snapshot()["step"], step_before)

        nxt = sess.submit({"choice": 0})
        while nxt["event"] == "decision":
            nxt = sess.submit(0)
        self.assertEqual(nxt["event"], "round_end")
        self.assertEqual(nxt["metrics"]["illegal_attempts"], 3)

    def test_stateless_state_file_replay_matches_streaming(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "game_state.json"

            s_stream = HeadlessSession(seed=4242, dealer=1, seat=2, opponent="teacher", tile_format="ascii")
            snap_stream = s_stream.advance()

            s_file = HeadlessSession(seed=4242, dealer=1, seat=2, opponent="teacher", tile_format="ascii")
            snap_file = s_file.advance()
            s_file.save_state(state_file)
            self.assertLess(state_file.stat().st_size, 4096)

            self.assertEqual(snap_stream["self"], snap_file["self"])
            self.assertEqual(snap_stream["legal_actions"], snap_file["legal_actions"])

            while snap_stream["event"] == "decision":
                choice = len(snap_stream["legal_actions"]) - 1
                snap_stream = s_stream.submit(choice)

                reloaded = HeadlessSession.load_state(state_file)
                snap_file = reloaded.submit(choice)
                reloaded.save_state(state_file)
                self.assertEqual(snap_stream["event"], snap_file["event"])

            self.assertEqual(snap_stream["score_deltas"], snap_file["score_deltas"])
            self.assertEqual(snap_stream["round"], snap_file["round"])

    def test_external_four_seat_mode(self):
        sess = HeadlessSession(seed=777, dealer=0, seat=0, opponent="external")
        snap = sess.advance()
        seen_seats = set()
        while snap["event"] == "decision":
            seen_seats.add(snap["self"]["seat"])
            snap = sess.submit(0)
        self.assertEqual(snap["event"], "round_end")
        self.assertGreaterEqual(len(seen_seats), 2)

    def test_cli_stdio_jsonl_and_stateless_commands(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "python")

        r_rules = subprocess.run(
            [sys.executable, "-m", "gymj.headless", "rules", "--assist", "basic"],
            capture_output=True, text=True, encoding="utf-8", env=env, check=True,
        )
        self.assertIn("贵阳捉鸡麻将", r_rules.stdout)

        proc = subprocess.Popen(
            [
                sys.executable, "-m", "gymj.headless", "play",
                "--seed", "12345", "--opponent", "teacher", "--emit-rules", "--compact",
            ],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", env=env,
        )
        assert proc.stdin is not None and proc.stdout is not None
        first = json.loads(proc.stdout.readline())
        self.assertEqual(first["event"], "round_start")
        self.assertIn("rules_prompt", first)

        ev = json.loads(proc.stdout.readline())
        while ev["event"] == "decision":
            proc.stdin.write('{"choice": 0}\n')
            proc.stdin.flush()
            ev = json.loads(proc.stdout.readline())
        self.assertEqual(ev["event"], "round_end")
        self.assertEqual(sum(ev["score_deltas"]), 0)
        proc.wait(timeout=10)
        self.assertEqual(proc.returncode, 0)

        with tempfile.TemporaryDirectory() as tmp:
            sf = Path(tmp) / "cli_state.json"
            r_new = subprocess.run(
                [sys.executable, "-m", "gymj.headless", "new", "--state-file", str(sf), "--seed", "12345", "--compact"],
                capture_output=True, text=True, encoding="utf-8", env=env, check=True,
            )
            snap0 = json.loads(r_new.stdout.strip())
            self.assertEqual(snap0["event"], "decision")

            r_act = subprocess.run(
                [sys.executable, "-m", "gymj.headless", "act", "--state-file", str(sf), "--choice", "0", "--compact"],
                capture_output=True, text=True, encoding="utf-8", env=env, check=True,
            )
            snap1 = json.loads(r_act.stdout.strip())
            self.assertIn(snap1["event"], ("decision", "round_end"))

    def test_custom_pluggable_neural_agent(self):
        from gymj import _gymj

        class _FirstLegalAgent:
            def select_from_arena(self, arena):
                dec = arena.current_decision()
                encoded = _gymj.ActionEncoder.encode_legal_actions(dec.legal_actions)
                return int(encoded.legal_action_ids[0])

        sess = HeadlessSession(
            seed=20261214,
            dealer=0,
            seat=0,
            opponent="neural",
            neural_agent=_FirstLegalAgent(),
        )
        snap = sess.advance()
        while snap["event"] == "decision":
            snap = sess.submit(0)
        self.assertEqual(snap["event"], "round_end")
        self.assertEqual(sum(snap["score_deltas"]), 0)


if __name__ == "__main__":
    unittest.main()
