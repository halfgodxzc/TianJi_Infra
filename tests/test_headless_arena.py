from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

from gymj.headless import (
    NeuralPlayer,
    OpenAICompatPlayer,
    RandomPlayer,
    TeacherPlayer,
    load_roster_from_json,
    parse_llm_decision,
    run_duplicate_match,
)


class _MockOpenAIHandler(BaseHTTPRequestHandler):
    """Simulates an OpenAI-compatible LLM endpoint with controlled quirks per model."""

    def log_message(self, format, *args):
        return  # silence test HTTP logs

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        model = body.get("model", "clean")
        messages = body.get("messages", [])

        if model == "clean":
            content = '{"choice": 0, "reason": "打孤张"}'
        elif model == "fenced":
            content = '思考一下：\n```json\n{"choice": 0, "reason": "保叫"}\n```'
        elif model == "retry_once":
            # First turn returns out-of-range choice; second turn (after error feedback) fixes it
            if len(messages) == 2:
                content = '{"choice": 999, "reason": "oops"}'
            else:
                content = '{"choice": 0, "reason": "fixed"}'
        elif model == "always_broken":
            content = "I refuse to output JSON!"
        else:
            content = '{"choice": 0}'

        resp = {
            "id": "mock-1",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 500, "completion_tokens": 18},
        }
        raw = json.dumps(resp, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class HeadlessArenaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _MockOpenAIHandler)
        cls.port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}/v1"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_parse_llm_decision_variants(self):
        self.assertEqual(parse_llm_decision('{"choice": 3, "reason": "ok"}'), (3, "ok"))
        self.assertEqual(
            parse_llm_decision('分析如下:\n```json\n{"choice": 2, "reason": "留两面"}\n```'),
            (2, "留两面"),
        )
        self.assertEqual(parse_llm_decision('选 {"choice": "5", "reason": "安全"} 吧'), (5, "安全"))
        self.assertEqual(parse_llm_decision("7"), (7, ""))
        self.assertEqual(parse_llm_decision("no choice here"), (None, ""))

    def test_mock_http_retry_fallback_and_duplicate_rotation(self):
        players = [
            OpenAICompatPlayer(name="LLM-Clean", base_url=self.base_url, model="clean"),
            OpenAICompatPlayer(name="LLM-Fenced", base_url=self.base_url, model="fenced"),
            OpenAICompatPlayer(name="LLM-RetryOnce", base_url=self.base_url, model="retry_once"),
            OpenAICompatPlayer(name="LLM-Broken", base_url=self.base_url, model="always_broken", max_retries=1),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "match"
            summary = run_duplicate_match(
                players,
                seeds=[20261214],
                rotate_seats=True,
                output_dir=out_dir,
                max_workers=2,
            )
            self.assertEqual(summary["total_rounds"], 4)
            self.assertEqual(sum(r["total_score"] for r in summary["leaderboard"]), 0)

            by_name = {r["name"]: r for r in summary["leaderboard"]}
            self.assertEqual(by_name["LLM-Clean"]["illegal_attempts"], 0)
            self.assertEqual(by_name["LLM-Fenced"]["illegal_attempts"], 0)
            self.assertGreater(by_name["LLM-RetryOnce"]["illegal_attempts"], 0)
            self.assertEqual(by_name["LLM-RetryOnce"]["fallbacks"], 0)
            self.assertGreater(by_name["LLM-Broken"]["fallbacks"], 0)
            self.assertGreater(by_name["LLM-Clean"]["prompt_tokens"], 0)

            self.assertTrue((out_dir / "leaderboard.md").exists())
            self.assertTrue((out_dir / "leaderboard.json").exists())
            replays = (out_dir / "replays.jsonl").read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(replays), 4)

    def test_cli_arena_subcommand_and_roster_loading(self):
        with tempfile.TemporaryDirectory() as tmp:
            roster_path = Path(tmp) / "roster.json"
            out_dir = Path(tmp) / "arena_out"
            roster = {
                "players": [
                    {"name": "MockLLM", "type": "openai_compat", "base_url": self.base_url, "model": "clean"},
                    {"name": "Teacher-1", "type": "teacher"},
                    {"name": "Teacher-2", "type": "teacher"},
                    {"name": "Random-Bot", "type": "random"},
                ]
            }
            roster_path.write_text(json.dumps(roster), encoding="utf-8")
            loaded = load_roster_from_json(roster_path)
            self.assertEqual(len(loaded), 4)

            env = dict(os.environ)
            env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "python")
            proc = subprocess.run(
                [
                    sys.executable, "-m", "gymj.headless", "arena",
                    "--roster", str(roster_path),
                    "--walls", "1",
                    "--output-dir", str(out_dir),
                    "--compact",
                ],
                capture_output=True, text=True, encoding="utf-8", env=env, check=True,
            )
            summary = json.loads(proc.stdout.strip())
            self.assertEqual(summary["total_rounds"], 4)
            self.assertEqual(sum(r["total_score"] for r in summary["leaderboard"]), 0)
            self.assertTrue((out_dir / "leaderboard.md").exists())

    def test_custom_arena_player_plugin_and_mock_llm(self):
        from gymj.headless.arena import ArenaPlayer, PlayerDecision

        class _FirstChoiceBot(ArenaPlayer):
            def __init__(self, name: str):
                self.name = name

            def decide(self, snapshot: dict, *, rules_prompt: str, session) -> PlayerDecision:
                return PlayerDecision(choice=0, reason="first_legal")

        players = [
            OpenAICompatPlayer(name="MockLLM", base_url=self.base_url, model="clean"),
            _FirstChoiceBot(name="CustomPluginBot"),
            TeacherPlayer(name="Teacher"),
            RandomPlayer(name="Random"),
        ]
        summary = run_duplicate_match(players, seeds=[20261214], rotate_seats=False)
        self.assertEqual(summary["total_rounds"], 1)
        self.assertEqual(sum(r["total_score"] for r in summary["leaderboard"]), 0)


if __name__ == "__main__":
    unittest.main()
