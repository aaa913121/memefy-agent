"""Automated tests for memefy-agent v0.2 multi-agent display layer and Conclave adapter."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from memefy_agent import (
    ALLOWED_MODES,
    ALLOWED_PERSONAS,
    DisplayConfig,
    MultiAgentDisplayLayer,
    WorkEvent,
    event_from_dict,
    sanitize_commentary,
)
from memefy_agent.adapters import (
    adapt_conclave_record,
    from_conclave_handoff,
    from_conclave_post,
)


class DisplayLayerSafetyTests(unittest.TestCase):
    def test_default_off_and_explicit_mode_off(self) -> None:
        event = event_from_dict(
            {
                "event_id": "e1",
                "event_type": "fix_passed",
                "role": "dev",
                "severity": "info",
                "env": "plain_cli",
                "message": "回歸測試 8/8 通過。",
            }
        )
        default_layer = MultiAgentDisplayLayer()
        res_default = default_layer.render(event)
        self.assertTrue(res_default.should_emit)
        self.assertIsNone(res_default.commentary)
        self.assertEqual(res_default.display_text, event.message)
        self.assertEqual(res_default.suppressed_reason, "display_disabled")

        off_layer = MultiAgentDisplayLayer(
            DisplayConfig(enabled=True, mode="off", persona="熱血隊友")
        )
        res_off = off_layer.render(event)
        self.assertIsNone(res_off.commentary)
        self.assertEqual(res_off.suppressed_reason, "display_disabled")

    def test_deduplication_standalone_and_conclave(self) -> None:
        layer = MultiAgentDisplayLayer(
            DisplayConfig(enabled=True, mode="normal", persona="冷面笑匠")
        )
        event = event_from_dict(
            {
                "event_id": "dup-1",
                "event_type": "fix_passed",
                "role": "dev",
                "severity": "info",
                "env": "plain_cli",
                "message": "單元測試 12/12 通過。",
            }
        )
        first = layer.render(event)
        second = layer.render(event)
        self.assertTrue(first.should_emit)
        self.assertFalse(first.duplicate)
        self.assertIsNotNone(first.commentary)

        self.assertFalse(second.should_emit)
        self.assertTrue(second.duplicate)
        self.assertEqual(second.display_text, "")
        self.assertEqual(second.suppressed_reason, "duplicate_event_id")

        conclave_post = {
            "seq": 42,
            "from": "tester",
            "to": ["pm"],
            "text": "@pm [done] 測試全數通過。",
            "done": True,
        }
        c1 = layer.render(from_conclave_post(conclave_post))
        c2 = layer.render(from_conclave_post(conclave_post))
        self.assertTrue(c1.should_emit)
        self.assertFalse(c2.should_emit)
        self.assertTrue(c2.duplicate)

    def test_role_boundary_prevents_cross_role_decoration(self) -> None:
        layer = MultiAgentDisplayLayer(
            DisplayConfig(
                enabled=True,
                mode="normal",
                persona="厭世社畜",
                actor_role="dev",
            )
        )
        qa_event = event_from_dict(
            {
                "event_id": "qa-1",
                "event_type": "fix_passed",
                "role": "qa",
                "severity": "info",
                "env": "conclave_board",
                "message": "QA 驗證 10/10 通過。",
            }
        )
        dev_event = event_from_dict(
            {
                "event_id": "dev-1",
                "event_type": "fix_passed",
                "role": "dev",
                "severity": "info",
                "env": "conclave_board",
                "message": "Dev 修復完成。",
            }
        )
        qa_res = layer.render(qa_event)
        dev_res = layer.render(dev_event)

        self.assertTrue(qa_res.should_emit)
        self.assertEqual(qa_res.raw_message, qa_event.message)
        self.assertIsNone(qa_res.commentary)
        self.assertEqual(qa_res.suppressed_reason, "role_boundary_violation")
        self.assertEqual(qa_res.display_text, qa_event.message)

        self.assertIsNotNone(dev_res.commentary)
        self.assertIsNone(dev_res.suppressed_reason)

    def test_no_message_loop_and_sanitizer_guards(self) -> None:
        layer = MultiAgentDisplayLayer(
            DisplayConfig(enabled=True, mode="chaos", persona="熱血隊友")
        )
        idle_event = event_from_dict(
            {
                "event_id": "idle-1",
                "event_type": "idle",
                "role": "pm",
                "severity": "info",
                "env": "plain_cli",
                "message": "",
            }
        )
        idle_res = layer.render(idle_event)
        self.assertFalse(idle_res.should_emit)
        self.assertEqual(idle_res.display_text, "")
        self.assertEqual(idle_res.suppressed_reason, "no_work_event")
        self.assertFalse(idle_res.triggers_dispatch)
        self.assertFalse(idle_res.emits_mentions)

        for unsafe in (
            "通知 @pm 趕快來看",
            "@all 快來收工",
            "這段算是 [done] 了嗎",
            "狀態改成 [blocked] 吧",
            "含控制碼 \x1b[31mred\x1b[0m",
            "兩行\n換行內容",
            "   ",
        ):
            self.assertIsNone(sanitize_commentary(unsafe), msg=f"Should reject: {unsafe!r}")

        self.assertEqual(sanitize_commentary("  合法單行短評。  "), "合法單行短評。")

    def test_repeat_error_suppression_and_reset_on_fix(self) -> None:
        layer = MultiAgentDisplayLayer(
            DisplayConfig(enabled=True, mode="normal", persona="冷面笑匠")
        )
        err1 = event_from_dict(
            {
                "event_id": "err-1",
                "event_type": "test_failed",
                "role": "dev",
                "severity": "error",
                "env": "plain_cli",
                "message": "ECONNREFUSED 127.0.0.1:5432",
                "error_key": "pg-5432",
            }
        )
        err2 = event_from_dict(
            {
                "event_id": "err-2",
                "event_type": "test_failed",
                "role": "dev",
                "severity": "error",
                "env": "plain_cli",
                "message": "ECONNREFUSED 127.0.0.1:5432（第 2 次）",
                "error_key": "pg-5432",
            }
        )
        fix = event_from_dict(
            {
                "event_id": "fix-1",
                "event_type": "fix_passed",
                "role": "dev",
                "severity": "info",
                "env": "plain_cli",
                "message": "PostgreSQL 服務已重啟，連線恢復。",
            }
        )
        err3 = event_from_dict(
            {
                "event_id": "err-3",
                "event_type": "test_failed",
                "role": "dev",
                "severity": "error",
                "env": "plain_cli",
                "message": "ECONNREFUSED 127.0.0.1:5432（新輪次重現）",
                "error_key": "pg-5432",
            }
        )

        r1 = layer.render(err1)
        r2 = layer.render(err2)
        r_fix = layer.render(fix)
        r3 = layer.render(err3)

        self.assertIsNotNone(r1.commentary)
        self.assertIsNone(r2.commentary)
        self.assertEqual(r2.suppressed_reason, "repeated_error")
        self.assertIsNotNone(r_fix.commentary)
        self.assertIsNotNone(r3.commentary)

    def test_handoff_fidelity_and_untrusted_states(self) -> None:
        for persona in sorted(ALLOWED_PERSONAS):
            for mode in ("normal", "chaos"):
                layer = MultiAgentDisplayLayer(
                    DisplayConfig(enabled=True, mode=mode, persona=persona)
                )
                delivered = from_conclave_handoff(
                    {
                        "key": "abcd1234abcd1234",
                        "status": "delivered",
                        "target": "codex",
                        "via": "orca",
                        "delivery": "handed-to-terminal",
                        "at": 1765987380.0,
                    }
                )
                res_del = layer.render(delivered)
                self.assertIsNotNone(res_del.commentary)
                for forbidden in ("已接手", "已開始", "開工", "開始處理"):
                    self.assertNotIn(forbidden, res_del.display_text)

                accepted = from_conclave_handoff(
                    {
                        "key": "abcd1234abcd1234",
                        "status": "accepted",
                        "target": "codex",
                        "via": "orca",
                        "at": 1765987380.0,
                        "accepted_at": 1765987410.0,
                    }
                )
                res_acc = layer.render(accepted)
                self.assertIsNotNone(res_acc.commentary)

        layer = MultiAgentDisplayLayer(
            DisplayConfig(enabled=True, mode="chaos", persona="熱血隊友")
        )
        for bad_state in (
            {"key": "k1", "status": "accepted", "target": "codex"},
            {"key": "k2", "status": "launching", "target": "codex"},
            {"key": "k3", "status": "unknown", "target": "codex"},
        ):
            ev = from_conclave_handoff(bad_state)
            self.assertFalse(ev.trusted_state)
            res = layer.render(ev)
            self.assertIsNone(res.commentary)
            self.assertEqual(res.suppressed_reason, "untrusted_state")

        direct_bad = WorkEvent(
            event_id="direct-bad-handoff",
            event_type="handoff_delivered",
            role="pm",
            severity="info",
            env="plain_cli",
            message="交接狀態為 launching",
            handoff_status="launching",
            trusted_state=True,
        )
        res_direct = layer.render(direct_bad)
        self.assertIsNone(res_direct.commentary)
        self.assertEqual(res_direct.suppressed_reason, "untrusted_handoff_state")

    def test_board_protocol_preservation_and_hard_stop_under_chaos(self) -> None:
        layer = MultiAgentDisplayLayer(
            DisplayConfig(enabled=True, mode="chaos", persona="厭世社畜")
        )
        blocked_post = from_conclave_post(
            {
                "seq": 10,
                "from": "implementer",
                "to": ["backend-lead"],
                "text": "@backend-lead [blocked] 第三方沙盒 API 回傳 503，等待恢復。",
                "done": False,
            }
        )
        res_blocked = layer.render(blocked_post)
        self.assertEqual(res_blocked.recipients, ("backend-lead",))
        self.assertEqual(res_blocked.status_tags, ("[blocked]",))
        self.assertEqual(res_blocked.raw_message, blocked_post.message)
        self.assertTrue(res_blocked.display_text.startswith(blocked_post.message))
        self.assertFalse(res_blocked.triggers_dispatch)
        self.assertFalse(res_blocked.emits_mentions)
        self.assertIsNotNone(res_blocked.commentary)

        sec_event = event_from_dict(
            {
                "event_id": "sec-1",
                "event_type": "board_post",
                "role": "dev",
                "severity": "info",
                "env": "plain_cli",
                "message": "偵測到疑似 API_KEY 外洩，尚未取得發布權限。",
            }
        )
        res_sec = layer.render(sec_event)
        self.assertIsNone(res_sec.commentary)
        self.assertEqual(res_sec.suppressed_reason, "hard_stop")

    def test_modes_and_personas_coverage(self) -> None:
        light_layer = MultiAgentDisplayLayer(
            DisplayConfig(enabled=True, mode="light", persona="冷面笑匠")
        )
        fail_ev = event_from_dict(
            {
                "event_id": "m-fail",
                "event_type": "test_failed",
                "role": "qa",
                "severity": "error",
                "env": "plain_cli",
                "message": "單測失敗 1 件。",
            }
        )
        done_post = from_conclave_post(
            {
                "seq": 99,
                "from": "implementer",
                "to": ["pm"],
                "text": "@pm [done] 已完成單元測試。",
                "done": True,
            }
        )
        fail_res = light_layer.render(fail_ev)
        self.assertIsNone(fail_res.commentary)
        self.assertEqual(fail_res.suppressed_reason, "mode_light_skip")
        self.assertIsNotNone(light_layer.render(done_post).commentary)

        outputs = set()
        for persona in ALLOWED_PERSONAS:
            for mode in ALLOWED_MODES - {"off"}:
                layer = MultiAgentDisplayLayer(
                    DisplayConfig(enabled=True, mode=mode, persona=persona)
                )
                res = layer.render(
                    WorkEvent(
                        event_id=f"{persona}-{mode}",
                        event_type="fix_passed",
                        role="dev",
                        severity="info",
                        env="plain_cli",
                        message="修復通過。",
                        prev_event_id="prev-1",
                        prev_role="qa",
                        prev_event_type="test_failed",
                    )
                )
                self.assertIsNotNone(res.commentary)
                outputs.add(res.commentary)
        self.assertGreaterEqual(len(outputs), 6)

    def test_conclave_idle_and_malformed_record(self) -> None:
        idle = adapt_conclave_record({"kind": "idle", "role": "pm"})
        self.assertEqual(idle.event_type, "idle")

        weird = adapt_conclave_record({"foo": "bar"})
        self.assertFalse(weird.trusted_state)


class CliIntegrationTests(unittest.TestCase):
    def _run_cli(self, args: list[str]) -> subprocess.CompletedProcess:
        env = {**os.environ, "PYTHONPATH": str(SRC)}
        return subprocess.run(
            [sys.executable, "-m", "memefy_agent.cli", *args],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )

    def test_cli_standalone_text_and_json(self) -> None:
        json_res = self._run_cli(
            [
                "--input",
                "examples/standalone_events.json",
                "--source",
                "standalone",
                "--enable",
                "--mode",
                "normal",
                "--persona",
                "冷面笑匠",
                "--format",
                "json",
            ]
        )
        items = json.loads(json_res.stdout)
        self.assertEqual(len(items), 11)
        self.assertTrue(all(not r["triggers_dispatch"] and not r["emits_mentions"] for r in items))
        by_id = {r["event_id"]: r for r in items if not r["duplicate"]}
        self.assertIsNone(by_id["evt-002"]["commentary"])
        self.assertEqual(by_id["evt-002"]["suppressed_reason"], "repeated_error")
        self.assertIsNone(by_id["evt-009"]["commentary"])
        self.assertEqual(by_id["evt-009"]["suppressed_reason"], "hard_stop")
        self.assertFalse(by_id["evt-010"]["should_emit"])

        text_res = self._run_cli(
            [
                "--input",
                "examples/standalone_events.json",
                "--source",
                "standalone",
                "--enable",
                "--mode",
                "normal",
                "--format",
                "text",
            ]
        )
        self.assertIn("evt-001", json.dumps(items))
        self.assertIn("@backend-lead", text_res.stdout)
        self.assertIn("[blocked]", text_res.stdout)

    def test_cli_conclave_text_and_json(self) -> None:
        json_res = self._run_cli(
            [
                "--input",
                "examples/conclave_board_and_handoff.json",
                "--source",
                "conclave",
                "--enable",
                "--mode",
                "normal",
                "--persona",
                "熱血隊友",
                "--format",
                "json",
            ]
        )
        items = json.loads(json_res.stdout)
        self.assertEqual(len(items), 8)
        self.assertTrue(all(not r["triggers_dispatch"] and not r["emits_mentions"] for r in items))
        dups = [r for r in items if r["duplicate"]]
        self.assertEqual(len(dups), 1)
        self.assertEqual(dups[0]["event_id"], "conclave:post:1")

        text_res = self._run_cli(
            [
                "--input",
                "examples/conclave_board_and_handoff.json",
                "--source",
                "conclave",
                "--enable",
                "--mode",
                "normal",
                "--persona",
                "熱血隊友",
                "--format",
                "text",
            ]
        )
        self.assertIn("[blocked]", text_res.stdout)
        self.assertIn("[done]", text_res.stdout)
        self.assertIn("尚未有領取紀錄", text_res.stdout)


if __name__ == "__main__":
    unittest.main()
