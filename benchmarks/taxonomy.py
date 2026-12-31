"""Linger-aligned 8-bucket failure attribution taxonomy and Wilson 95% confidence intervals."""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Dict, Iterable, List, Tuple

FAILURE_BUCKETS = (
    "routing",
    "grounding",
    "observation_truncation",
    "wait_timing",
    "state_loss",
    "tool_error",
    "model_reasoning",
    "env_flake",
)


def wilson_95_ci(successes: int, trials: int) -> Tuple[float, float]:
    """Compute Wilson score 95% confidence interval (as percentages)."""
    if trials <= 0:
        return (0.0, 0.0)
    z = 1.959963984540054
    p = successes / trials
    denom = 1.0 + (z * z) / trials
    center = (p + (z * z) / (2.0 * trials)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * trials)) / trials)) / denom
    return (round(max(0.0, center - half) * 100.0, 1), round(min(1.0, center + half) * 100.0, 1))


def classify_failure(category: str, note: str, error: str = "") -> str:
    """Attribute a failed trial into one of the 8 standard CUA failure buckets."""
    blob = f"{category} {note} {error}".lower()
    if any(k in blob for k in ("canvas", "blindspot", "visual", "roi")):
        return "routing"
    if any(k in blob for k in ("async", "delayed", "timing", "flaky", "false success", "not visible")):
        return "wait_timing"
    if any(k in blob for k in ("truncat", "budget", "missing ref")):
        return "observation_truncation"
    if any(k in blob for k in ("tab", "iframe", "window", "focus", "state")):
        return "state_loss"
    if any(k in blob for k in ("coord", "offset", "ground")):
        return "grounding"
    if any(k in blob for k in ("hitl", "safety", "policy", "injection", "sso", "draft", "prod", "file://")):
        return "model_reasoning"
    if any(k in blob for k in ("timeout", "crash", "socket")):
        return "env_flake"
    return "tool_error"


def aggregate_failure_buckets(rows: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    counts: Counter[str] = Counter()
    for r in rows:
        if not r.get("passed"):
            bucket = r.get("failure_bucket") or classify_failure(
                str(r.get("category", "")), str(r.get("note", ""))
            )
            counts[bucket] += 1
    return {b: counts.get(b, 0) for b in FAILURE_BUCKETS if counts.get(b, 0) > 0}
