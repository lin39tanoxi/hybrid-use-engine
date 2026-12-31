"""Zero-dependency standard MCP Server (JSON-RPC 2.0 over stdio) for Hybrid-Use Engine."""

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
        "description": "Navigate headless focus-isolated browser (http/https only) and return a 24K-safe compact snapshot.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string"},
                "settle_ms": {"type": "integer"},
            },
            "required": ["url"],
        },
    },
    {
        "name": "hybrid_snapshot",
        "description": "Capture a compact, token-budgeted DOM/Shadow-DOM/iframe snapshot with visual blindspot ROI annotations.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "hybrid_snapshot_diff",
        "description": "Capture a KV-prefix-friendly incremental UI diff since the last observation.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "hybrid_batch_actions",
        "description": "Execute a batch of structured or sparse-vision actions in one turn with E4 safety gating and post-action verification.",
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
                },
                "task_constraints": {"type": "object"},
                "settle_after_ms": {"type": "integer"},
            },
            "required": ["actions"],
        },
    },
    {
        "name": "hybrid_desktop_windows",
        "description": "List top-level Windows desktop windows via focus-isolated UIA.",
        "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer"}}},
    },
    {
        "name": "hybrid_desktop_set_value",
        "description": "Set text on a Windows UIA control via ValuePattern without stealing window focus.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title_substring": {"type": "string"},
                "automation_id": {"type": "string"},
                "value": {"type": "string"},
            },
            "required": ["title_substring", "automation_id", "value"],
        },
    },
    {
        "name": "hybrid_desktop_invoke",
        "description": "Invoke a Windows UIA button via InvokePattern without stealing window focus.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title_substring": {"type": "string"},
                "automation_id": {"type": "string"},
            },
            "required": ["title_substring", "automation_id"],
        },
    },
    {
        "name": "hybrid_desktop_read",
        "description": "Read text/value of a Windows UIA control for desktop post-action verification.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title_substring": {"type": "string"},
                "automation_id": {"type": "string"},
            },
            "required": ["title_substring", "automation_id"],
        },
    },
    {
        "name": "hybrid_get_metrics",
        "description": "Return cumulative telemetry (rounds, snapshot/diff tokens, vision fallbacks, retries, HITL pauses).",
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
                    "serverInfo": {"name": "hybrid-use-engine", "version": "0.2.0"},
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
            snap = self.engine.navigate(args["url"], settle_ms=int(args.get("settle_ms", 0)))
            return {"snapshot": snap.render_for_llm(), "estimated_tokens": snap.estimated_tokens}
        if name == "hybrid_snapshot":
            snap = self.engine.snapshot()
            return {"snapshot": snap.render_for_llm(), "estimated_tokens": snap.estimated_tokens}
        if name == "hybrid_snapshot_diff":
            diff = self.engine.snapshot_diff()
            return dataclasses.asdict(diff)
        if name == "hybrid_batch_actions":
            specs = [ActionSpec(**a) for a in args.get("actions", [])]
            res = self.engine.execute_batch(
                specs,
                task_constraints=args.get("task_constraints"),
                settle_after_ms=int(args.get("settle_after_ms", 0)),
            )
            return dataclasses.asdict(res)
        if name == "hybrid_desktop_windows":
            return {"windows": self.engine.desktop.list_windows(limit=int(args.get("limit", 20)))}
        if name == "hybrid_desktop_set_value":
            return self.engine.desktop.set_value(
                args["title_substring"], args["automation_id"], args["value"]
            )
        if name == "hybrid_desktop_invoke":
            return self.engine.desktop.invoke_button(
                args["title_substring"], args["automation_id"]
            )
        if name == "hybrid_desktop_read":
            return {
                "text": self.engine.desktop.read_control_text(
                    args["title_substring"], args["automation_id"]
                )
            }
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
