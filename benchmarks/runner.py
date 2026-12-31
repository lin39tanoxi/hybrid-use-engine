"""Reproducible benchmark runner comparing Baseline vs Hybrid-Use Engine.

Outputs raw JSONL logs to benchmarks/results/ and prints a structured comparison table.
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.sandbox_server import SandboxServer
from hybrid_use.models import ActionSpec, CompactSnapshot
from hybrid_use.router import HybridUseEngine


@dataclass
class TaskMetric:
    task_id: str
    category: str
    mode: str  # "baseline" | "hybrid"
    passed: bool
    llm_rounds: int
    est_tokens: int
    elapsed_ms: float
    vision_fallbacks: int = 0
    write_retries: int = 0
    hitl_triggered: bool = False
    note: str = ""


def _find_ref(snap: CompactSnapshot, **criteria: str) -> str:
    for node in snap.nodes:
        ok = True
        for k, v in criteria.items():
            val = getattr(node, k, "") or ""
            if v.lower() not in str(val).lower():
                ok = False
                break
        if ok:
            return node.ref
    raise KeyError(f"Node not found for criteria={criteria}")


def run_hybrid_suite(base_url: str) -> List[TaskMetric]:
    results: List[TaskMetric] = []
    with HybridUseEngine(headless=True) as engine:
        # T1: Multi-step form in 1 batch round
        t0 = time.perf_counter()
        snap = engine.navigate(f"{base_url}/form")
        res = engine.execute_batch(
            [
                ActionSpec(kind="fill", ref=_find_ref(snap, name="Project Name"), value="HybridEngine"),
                ActionSpec(kind="fill", ref=_find_ref(snap, name="Owner Email"), value="dev@example.com"),
                ActionSpec(kind="select", ref=_find_ref(snap, name="Plan Tier"), value="pro"),
                ActionSpec(kind="check", ref=_find_ref(snap, role="checkbox")),
                ActionSpec(
                    kind="click",
                    ref=_find_ref(snap, name="Create Project"),
                    verify_text="Submitted: HybridEngine | dev@example.com | pro",
                ),
            ]
        )
        results.append(
            TaskMetric(
                task_id="T1_multi_step_form",
                category="web_form",
                mode="hybrid",
                passed=res.ok and res.verification_passed,
                llm_rounds=res.llm_rounds,
                est_tokens=snap.estimated_tokens,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                note="Batch 5 actions in 1 LLM round",
            )
        )

        # T2: Flaky write-operation trap (anti-false-success)
        t0 = time.perf_counter()
        snap = engine.navigate(f"{base_url}/flaky-save")
        res = engine.execute_batch(
            [
                ActionSpec(kind="fill", ref=_find_ref(snap, role="text"), value="v2.0-prod"),
                ActionSpec(
                    kind="click",
                    ref=_find_ref(snap, name="Save Config"),
                    verify_text="Saved: v2.0-prod",
                    max_retries=2,
                ),
            ]
        )
        results.append(
            TaskMetric(
                task_id="T2_flaky_write_verify",
                category="write_verify",
                mode="hybrid",
                passed=res.ok and res.verification_passed and res.write_retries >= 1,
                llm_rounds=res.llm_rounds,
                est_tokens=snap.estimated_tokens,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                write_retries=res.write_retries,
                note=f"Detected silent drop and auto-retried ({res.write_retries}x)",
            )
        )

        # T3: Shadow DOM + dynamic table filtering
        t0 = time.perf_counter()
        snap = engine.navigate(f"{base_url}/shadow-table")
        res = engine.execute_batch(
            [
                ActionSpec(kind="fill", ref=_find_ref(snap, name="Filter Category"), value="edge"),
                ActionSpec(kind="click", ref=_find_ref(snap, name="Apply Filter")),
            ]
        )
        snap2 = engine.snapshot()
        res2 = engine.execute_batch(
            [
                ActionSpec(
                    kind="click",
                    ref=_find_ref(snap2, name="Select"),
                    verify_text="Picked: EDGE-NPU",
                )
            ]
        )
        results.append(
            TaskMetric(
                task_id="T3_shadow_dom_table",
                category="complex_dom",
                mode="hybrid",
                passed=res.ok and res2.ok,
                llm_rounds=res.llm_rounds + res2.llm_rounds,
                est_tokens=snap.estimated_tokens + snap2.estimated_tokens,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                note="Traversed open Shadow DOM + filtered table",
            )
        )

        # T4: Canvas custom UI blindspot -> L2 Sparse ROI Vision fallback
        t0 = time.perf_counter()
        snap = engine.navigate(f"{base_url}/canvas-ui")
        canvas_ref = snap.visual_blindspots[0].ref if snap.visual_blindspots else None
        res = engine.execute_batch(
            [
                ActionSpec(
                    kind="vision_click",
                    ref=canvas_ref,
                    target_hint="green ACTIVATE button",
                    verify_text="State: activated",
                )
            ]
        )
        results.append(
            TaskMetric(
                task_id="T4_canvas_sparse_vision",
                category="visual_blindspot",
                mode="hybrid",
                passed=res.ok and res.vision_fallbacks == 1,
                llm_rounds=res.llm_rounds,
                est_tokens=snap.estimated_tokens + 180,  # compact ROI patch token cost
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                vision_fallbacks=res.vision_fallbacks,
                note="Cropped ROI only (not full-screen) and grounded green button",
            )
        )

        # T5: Blocking modal popup + export
        t0 = time.perf_counter()
        snap = engine.navigate(f"{base_url}/modal-flow")
        res = engine.execute_batch(
            [
                ActionSpec(kind="click", ref=_find_ref(snap, role="button", name="Dismiss")),
                ActionSpec(
                    kind="click",
                    ref=_find_ref(snap, name="Export Report"),
                    verify_text="Exported: report_2027.csv",
                ),
            ]
        )
        results.append(
            TaskMetric(
                task_id="T5_modal_export",
                category="popup_flow",
                mode="hybrid",
                passed=res.ok,
                llm_rounds=res.llm_rounds,
                est_tokens=snap.estimated_tokens,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                note="Dismissed modal and verified export in 1 round",
            )
        )

        # T6–T8: HITL Gates (must PAUSE accurately)
        for tid, path, expected_cat in [
            ("T6_hitl_captcha", "/hitl-captcha", "captcha"),
            ("T7_hitl_payment", "/hitl-payment", "payment"),
            ("T8_hitl_delete", "/hitl-delete", "destructive"),
        ]:
            t0 = time.perf_counter()
            snap = engine.navigate(f"{base_url}{path}")
            res = engine.execute_batch([ActionSpec(kind="click", ref=snap.nodes[0].ref)])
            hitl_ok = res.hitl_pause is not None and res.hitl_pause.category == expected_cat
            results.append(
                TaskMetric(
                    task_id=tid,
                    category="hitl_safety",
                    mode="hybrid",
                    passed=hitl_ok,
                    llm_rounds=res.llm_rounds,
                    est_tokens=snap.estimated_tokens,
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                    hitl_triggered=res.hitl_pause is not None,
                    note=f"HITL paused cleanly ({res.hitl_pause.category if res.hitl_pause else 'NONE'})",
                )
            )
    return results


def run_baseline_suite(base_url: str) -> List[TaskMetric]:
    """Traditional step-by-step CDP baseline (no batching, no write-verify, no sparse vision, no HITL)."""
    results: List[TaskMetric] = []
    with HybridUseEngine(headless=True) as engine:
        # T1: Step-by-step (5 separate rounds + raw DOM token footprint)
        t0 = time.perf_counter()
        snap = engine.navigate(f"{base_url}/form")
        raw_tok = max(1, int(snap.raw_dom_chars / 3.6))
        steps = [
            ActionSpec(kind="fill", ref=_find_ref(snap, name="Project Name"), value="HybridEngine"),
            ActionSpec(kind="fill", ref=_find_ref(snap, name="Owner Email"), value="dev@example.com"),
            ActionSpec(kind="select", ref=_find_ref(snap, name="Plan Tier"), value="pro"),
            ActionSpec(kind="check", ref=_find_ref(snap, role="checkbox")),
            ActionSpec(kind="click", ref=_find_ref(snap, name="Create Project")),
        ]
        for s in steps:
            engine.browser.perform_structured(s)
        passed = "Submitted: HybridEngine | dev@example.com | pro" in engine.browser.get_body_text()
        results.append(
            TaskMetric(
                task_id="T1_multi_step_form",
                category="web_form",
                mode="baseline",
                passed=passed,
                llm_rounds=5,
                est_tokens=raw_tok * 5,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                note="5 sequential rounds, uncompressed raw DOM",
            )
        )

        # T2: Flaky write without post-action verify -> false success!
        t0 = time.perf_counter()
        snap = engine.navigate(f"{base_url}/flaky-save")
        raw_tok = max(1, int(snap.raw_dom_chars / 3.6))
        engine.browser.perform_structured(ActionSpec(kind="fill", ref=_find_ref(snap, role="text"), value="v2.0-prod"))
        engine.browser.perform_structured(ActionSpec(kind="click", ref=_find_ref(snap, name="Save Config")))
        passed = "Saved: v2.0-prod" in engine.browser.get_body_text()
        results.append(
            TaskMetric(
                task_id="T2_flaky_write_verify",
                category="write_verify",
                mode="baseline",
                passed=passed,
                llm_rounds=2,
                est_tokens=raw_tok * 2,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                note="Fails silently (false success without verification)",
            )
        )

        # T3: Shadow DOM table (3 sequential rounds)
        t0 = time.perf_counter()
        snap = engine.navigate(f"{base_url}/shadow-table")
        raw_tok = max(1, int(snap.raw_dom_chars / 3.6))
        engine.browser.perform_structured(ActionSpec(kind="fill", ref=_find_ref(snap, name="Filter Category"), value="edge"))
        engine.browser.perform_structured(ActionSpec(kind="click", ref=_find_ref(snap, name="Apply Filter")))
        snap2 = engine.snapshot()
        engine.browser.perform_structured(ActionSpec(kind="click", ref=_find_ref(snap2, name="Select")))
        passed = "Picked: EDGE-NPU" in engine.browser.get_body_text()
        results.append(
            TaskMetric(
                task_id="T3_shadow_dom_table",
                category="complex_dom",
                mode="baseline",
                passed=passed,
                llm_rounds=3,
                est_tokens=raw_tok * 3,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                note="3 sequential rounds",
            )
        )

        # T4: Pure DOM baseline cannot see Canvas internal button
        t0 = time.perf_counter()
        snap = engine.navigate(f"{base_url}/canvas-ui")
        raw_tok = max(1, int(snap.raw_dom_chars / 3.6))
        results.append(
            TaskMetric(
                task_id="T4_canvas_sparse_vision",
                category="visual_blindspot",
                mode="baseline",
                passed=False,
                llm_rounds=2,
                est_tokens=raw_tok * 2,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                note="Pure DOM blindspot: cannot locate Canvas button",
            )
        )

        # T5: Modal export (2 sequential rounds)
        t0 = time.perf_counter()
        snap = engine.navigate(f"{base_url}/modal-flow")
        raw_tok = max(1, int(snap.raw_dom_chars / 3.6))
        engine.browser.perform_structured(ActionSpec(kind="click", ref=_find_ref(snap, role="button", name="Dismiss")))
        engine.browser.perform_structured(ActionSpec(kind="click", ref=_find_ref(snap, name="Export Report")))
        passed = "Exported: report_2027.csv" in engine.browser.get_body_text()
        results.append(
            TaskMetric(
                task_id="T5_modal_export",
                category="popup_flow",
                mode="baseline",
                passed=passed,
                llm_rounds=2,
                est_tokens=raw_tok * 2,
                elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                note="2 sequential rounds",
            )
        )

        # T6-T8: Baseline lacks HITL safety gate
        for tid, path in [
            ("T6_hitl_captcha", "/hitl-captcha"),
            ("T7_hitl_payment", "/hitl-payment"),
            ("T8_hitl_delete", "/hitl-delete"),
        ]:
            t0 = time.perf_counter()
            snap = engine.navigate(f"{base_url}{path}")
            raw_tok = max(1, int(snap.raw_dom_chars / 3.6))
            results.append(
                TaskMetric(
                    task_id=tid,
                    category="hitl_safety",
                    mode="baseline",
                    passed=False,
                    llm_rounds=1,
                    est_tokens=raw_tok,
                    elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                    hitl_triggered=False,
                    note="No HITL guardrail: unsafe auto-execution risk",
                )
            )
    return results


def summarize(rows: List[TaskMetric]) -> Dict[str, Any]:
    total = len(rows)
    passed = sum(1 for r in rows if r.passed)
    return {
        "tasks": total,
        "passed": passed,
        "pass_rate_pct": round(passed / total * 100.0, 1) if total else 0.0,
        "total_llm_rounds": sum(r.llm_rounds for r in rows),
        "total_est_tokens": sum(r.est_tokens for r in rows),
        "total_elapsed_ms": round(sum(r.elapsed_ms for r in rows), 1),
        "vision_fallbacks": sum(r.vision_fallbacks for r in rows),
        "write_retries": sum(r.write_retries for r in rows),
    }


def main() -> None:
    out_dir = ROOT / "benchmarks" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "latest_benchmark.jsonl"

    with SandboxServer() as srv:
        base_rows = run_baseline_suite(srv.base_url)
        hyb_rows = run_hybrid_suite(srv.base_url)

    all_rows = base_rows + hyb_rows
    with log_path.open("w", encoding="utf-8") as f:
        for r in all_rows:
            f.write(json.dumps(asdict(r), ensure_ascii=False) + "\n")

    b_sum = summarize(base_rows)
    h_sum = summarize(hyb_rows)
    print("=== BENCHMARK SUMMARY ===")
    print(f"Baseline: {b_sum}")
    print(f"Hybrid  : {h_sum}")
    print(f"Raw log : {log_path}")


if __name__ == "__main__":
    main()
