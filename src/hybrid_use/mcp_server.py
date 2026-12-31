"""Zero-dependency standard MCP Server (JSON-RPC 2.0 over stdio) for Hybrid-Use Engine.

Can be mounted directly by Linger, Antigravity, Claude Code, Codex, or any MCP client.
"""

from __future__ import annotations

import dataclasses
import json
import sys
from typing import Any, Dict, List

from .models import ActionSpec
from .router import HybridUseEngine

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "hybrid_navigate",
        "description": "Navigate headless focus-isolated browser to a URL and return a 24K-safe compact snapshot.",
        "inputSchema": {
            "type": "object",
            "properties": {"url": {"type": "string"}},
            "required": ["url"],
        },
    },
    {
        "name": "hybrid_snapshot",
        "description": "Capture a compact, token-budgeted DOM/Shadow-DOM snapshot with visual blindspot ROI annotations.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "hybrid_batch_actions",
        "description": "Execute a batch of structured or sparse-vision actions in one turn with HITL gating and post-action verification.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "actions": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "kind": {"type": "string"},
                            "ref": {"type": "string"},
                            "value": {"type": "string"},
                            "target_hint": {"type": "string"},
                            "verify_text": {"type": "string"},
                            "max_retries": {"type": "integer"},
                        },
                        "required": ["kind"],
                    },
                }
            },
            "required": ["actions"],
        },
    },
    {
        "name": "hybrid_desktop_windows",
        "description": "List top-level Windows desktop windows via focus-isolated UIA.",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer"}},
        },
    },
    {
        "name": "hybrid_get_metrics",
        "description": "Return cumulative telemetry (rounds, tokens, vision fallbacks, retries, HITL pauses).",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


class HybridMCPServer:
    def __init__(self) -> None:
        self.engine = HybridUseEngine()

    def handle_request(self, req: Dict[str, Any]) -> Dict[str, Any]:
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "hybrid-use-engine", "version": "0.1.0"},
                },
            }
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
        if method == "tools/call":
            name = params.get("name")
            args = params.get("arguments") or {}
            try:
                payload = self._dispatch_tool(name, args)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]
                    },
                }
            except Exception as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "isError": True,
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                    },
                }
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    def _dispatch_tool(self, name: str, args: Dict[str, Any]) -> Any:
        if name == "hybrid_navigate":
            snap = self.engine.navigate(args["url"])
            return {"snapshot": snap.render_for_llm(), "estimated_tokens": snap.estimated_tokens}
        if name == "hybrid_snapshot":
            snap = self.engine.snapshot()
            return {"snapshot": snap.render_for_llm(), "estimated_tokens": snap.estimated_tokens}
        if name == "hybrid_batch_actions":
            specs = [ActionSpec(**a) for a in args.get("actions", [])]
            res = self.engine.execute_batch(specs)
            return dataclasses.asdict(res)
        if name == "hybrid_desktop_windows":
            return {"windows": self.engine.desktop.list_windows(limit=int(args.get("limit", 20)))}
        if name == "hybrid_get_metrics":
            return self.engine.metrics
        raise ValueError(f"Unknown tool: {name}")

    def run_stdio(self) -> None:
        try:
            for raw_line in sys.stdin:
                line = raw_line.strip()
                if not line:
                    continue
                req = json.loads(line)
                if "id" not in req:
                    continue
                resp = self.handle_request(req)
                sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                sys.stdout.flush()
        finally:
            self.engine.stop()


def main() -> None:
    HybridMCPServer().run_stdio()


if __name__ == "__main__":
    main()
