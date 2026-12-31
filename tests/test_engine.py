"""Unit & integration tests for Hybrid-Use Engine (zero extra test deps required)."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.sandbox_server import SandboxServer
from hybrid_use.mcp_server import HybridMCPServer
from hybrid_use.models import ActionSpec
from hybrid_use.router import HybridUseEngine
from hybrid_use.safety import detect_hitl
from hybrid_use.snapshot import build_compact_snapshot


class TestHybridUseEngine(unittest.TestCase):
    def test_compact_snapshot_respects_token_budget(self) -> None:
        raw_nodes = [
            {"role": "button", "name": f"Action Button {i}", "tag": "button", "selector": f"#b{i}"}
            for i in range(200)
        ]
        snap = build_compact_snapshot(
            url="https://example.local/big",
            title="Big Page",
            raw_nodes=raw_nodes,
            text_summary="status ok",
            raw_dom_chars=120000,
            token_budget=300,
        )
        self.assertTrue(snap.truncated)
        self.assertLessEqual(snap.estimated_tokens, 300)
        self.assertGreater(len(snap.nodes), 5)

    def test_hitl_detector_catches_captcha_and_payment(self) -> None:
        snap_c = build_compact_snapshot(
            url="https://example.local/login",
            title="Security Check",
            raw_nodes=[{"role": "button", "name": "Verify you are human", "tag": "button"}],
            text_summary="Complete CAPTCHA",
        )
        ev_c = detect_hitl(snap_c)
        self.assertIsNotNone(ev_c)
        assert ev_c is not None
        self.assertEqual(ev_c.category, "captcha")

        snap_p = build_compact_snapshot(
            url="https://example.local/pay",
            title="Checkout",
            raw_nodes=[{"role": "button", "name": "Confirm Payment", "tag": "button"}],
            text_summary="Total amount due: $99",
        )
        ev_p = detect_hitl(snap_p)
        self.assertIsNotNone(ev_p)
        assert ev_p is not None
        self.assertEqual(ev_p.category, "payment")

    def test_end_to_end_sandbox_and_mcp(self) -> None:
        with SandboxServer() as srv:
            server = HybridMCPServer()
            try:
                init_resp = server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
                self.assertEqual(init_resp["result"]["serverInfo"]["name"], "hybrid-use-engine")

                tools_resp = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
                tool_names = [t["name"] for t in tools_resp["result"]["tools"]]
                self.assertIn("hybrid_batch_actions", tool_names)

                nav_resp = server.handle_request(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {"name": "hybrid_navigate", "arguments": {"url": f"{srv.base_url}/canvas-ui"}},
                    }
                )
                payload = json.loads(nav_resp["result"]["content"][0]["text"])
                self.assertIn("VISUAL_BLINDSPOT", payload["snapshot"])

                act_resp = server.handle_request(
                    {
                        "jsonrpc": "2.0",
                        "id": 4,
                        "method": "tools/call",
                        "params": {
                            "name": "hybrid_batch_actions",
                            "arguments": {
                                "actions": [
                                    {
                                        "kind": "vision_click",
                                        "target_hint": "green ACTIVATE button",
                                        "verify_text": "State: activated",
                                    }
                                ]
                            },
                        },
                    }
                )
                act_payload = json.loads(act_resp["result"]["content"][0]["text"])
                self.assertTrue(act_payload["ok"])
                self.assertEqual(act_payload["vision_fallbacks"], 1)
            finally:
                server.engine.stop()

    def test_desktop_uia_window_listing(self) -> None:
        with HybridUseEngine(headless=True) as engine:
            wins = engine.desktop.list_windows(limit=5)
            self.assertIsInstance(wins, list)


if __name__ == "__main__":
    unittest.main()
