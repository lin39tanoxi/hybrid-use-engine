"""Three-tier Hybrid Execution Router: L1 Structured -> L2 Sparse Vision -> L3 Verify & HITL."""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from .browser_backend import BrowserBackend, VisionLocator
from .desktop_backend import WindowsDesktopBackend
from .models import ActionSpec, CompactSnapshot, ExecutionResult
from .safety import detect_hitl


class HybridUseEngine:
    """Core hybrid Computer/Browser Use engine with telemetry and safety guardrails."""

    def __init__(
        self,
        headless: bool = True,
        channel: str = "msedge",
        token_budget: int = 2400,
        vision_locator: Optional[VisionLocator] = None,
    ) -> None:
        self.browser = BrowserBackend(
            headless=headless,
            channel=channel,
            token_budget=token_budget,
            vision_locator=vision_locator,
        )
        self.desktop = WindowsDesktopBackend()
        self.metrics: Dict[str, Any] = {
            "total_batches": 0,
            "total_steps": 0,
            "total_llm_rounds": 0,
            "total_vision_fallbacks": 0,
            "total_write_retries": 0,
            "total_hitl_pauses": 0,
            "total_snapshot_tokens": 0,
        }

    def start(self) -> None:
        self.browser.start()

    def stop(self) -> None:
        self.browser.stop()

    def __enter__(self) -> "HybridUseEngine":
        self.start()
        return self

    def __exit__(self, *args) -> None:
        self.stop()

    def navigate(self, url: str) -> CompactSnapshot:
        snap = self.browser.navigate(url)
        self.metrics["total_snapshot_tokens"] += snap.estimated_tokens
        return snap

    def snapshot(self) -> CompactSnapshot:
        snap = self.browser.snapshot()
        self.metrics["total_snapshot_tokens"] += snap.estimated_tokens
        return snap

    def execute_batch(self, actions: List[ActionSpec]) -> ExecutionResult:
        """Execute a batch of actions in a single LLM round with L2 fallback & L3 guardrails."""
        t0 = time.perf_counter()
        self.metrics["total_batches"] += 1
        self.metrics["total_llm_rounds"] += 1

        snap = self.browser.snapshot()
        self.metrics["total_snapshot_tokens"] += snap.estimated_tokens

        # L3 Pre-execution HITL Gate
        hitl = detect_hitl(snap, actions)
        if hitl is not None:
            self.metrics["total_hitl_pauses"] += 1
            return ExecutionResult(
                ok=False,
                steps_executed=0,
                llm_rounds=1,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                hitl_pause=hitl,
                verification_passed=False,
                details={"gate": "pre_action_hitl"},
            )

        steps_done = 0
        vision_fallbacks = 0
        write_retries = 0
        extra: Dict[str, Any] = {}

        for action in actions:
            if action.kind == "vision_click":
                info = self.browser.perform_sparse_vision_click(
                    ref=action.ref,
                    target_hint=action.target_hint or "",
                )
                vision_fallbacks += 1
                self.metrics["total_vision_fallbacks"] += 1
                extra["last_vision"] = info
            else:
                try:
                    self.browser.perform_structured(action)
                except Exception as exc:
                    # L2 automatic sparse vision fallback when structured action fails and blindspot exists
                    if snap.visual_blindspots:
                        info = self.browser.perform_sparse_vision_click(
                            ref=snap.visual_blindspots[0].ref,
                            target_hint=action.target_hint or action.ref or "",
                        )
                        vision_fallbacks += 1
                        self.metrics["total_vision_fallbacks"] += 1
                        extra["fallback_reason"] = str(exc)
                        extra["last_vision"] = info
                    else:
                        return ExecutionResult(
                            ok=False,
                            steps_executed=steps_done,
                            llm_rounds=1,
                            vision_fallbacks=vision_fallbacks,
                            write_retries=write_retries,
                            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                            verification_passed=False,
                            error=str(exc),
                        )

            steps_done += 1
            self.metrics["total_steps"] += 1

            # L3 Post-Action Write Verification (anti-false-success)
            if action.verify_text:
                verified = False
                for attempt in range(action.max_retries + 1):
                    body = self.browser.get_body_text()
                    if action.verify_text in body:
                        verified = True
                        break
                    if attempt < action.max_retries:
                        write_retries += 1
                        self.metrics["total_write_retries"] += 1
                        if action.kind == "vision_click":
                            self.browser.perform_sparse_vision_click(
                                ref=action.ref,
                                target_hint=action.target_hint or "",
                            )
                        else:
                            self.browser.perform_structured(action)
                if not verified:
                    return ExecutionResult(
                        ok=False,
                        steps_executed=steps_done,
                        llm_rounds=1,
                        vision_fallbacks=vision_fallbacks,
                        write_retries=write_retries,
                        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                        verification_passed=False,
                        error=f"Post-action verification failed: expected '{action.verify_text}'",
                    )

        return ExecutionResult(
            ok=True,
            steps_executed=steps_done,
            llm_rounds=1,
            vision_fallbacks=vision_fallbacks,
            write_retries=write_retries,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            verification_passed=True,
            details=extra,
        )
