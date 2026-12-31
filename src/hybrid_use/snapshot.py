"""Token-budgeted Compact Snapshot compiler for 24K-context small models."""

from __future__ import annotations

from typing import Any, Dict, List

from .models import CompactNode, CompactSnapshot


def estimate_tokens(text: str) -> int:
    """Fast deterministic token estimator (~3.6 chars/token for mixed ASCII/CJK)."""
    if not text:
        return 0
    return max(1, int(len(text) / 3.6))


def build_compact_snapshot(
    url: str,
    title: str,
    raw_nodes: List[Dict[str, Any]],
    text_summary: str,
    raw_dom_chars: int = 0,
    token_budget: int = 2400,
) -> CompactSnapshot:
    """Fold raw DOM/A11y nodes into a compact, numbered snapshot within token budget.

    Designed so a 24K-context small model can hold multi-turn history + tool
    schemas + compact UI state comfortably without truncation.
    """
    nodes: List[CompactNode] = []
    blindspots: List[CompactNode] = []
    seen_keys = set()
    used_tokens = estimate_tokens(f"PAGE: {title} ({url})\nSTATUS_TEXT: {text_summary[:300]}\n")
    truncated = False

    idx = 1
    for item in raw_nodes:
        role = str(item.get("role") or item.get("tag") or "node").lower()
        name = " ".join(str(item.get("name") or "").split())
        tag = str(item.get("tag") or "").lower()
        value = str(item.get("value") or "")
        selector = str(item.get("selector") or "")
        shadow_path = list(item.get("shadow_path") or [])
        bbox_raw = item.get("bbox")
        bbox = tuple(float(v) for v in bbox_raw) if bbox_raw and len(bbox_raw) == 4 else None
        is_blindspot = bool(item.get("is_visual_blindspot") or tag == "canvas")

        dedup_key = (role, name, selector, tuple(shadow_path))
        if dedup_key in seen_keys and not is_blindspot:
            continue
        seen_keys.add(dedup_key)

        node = CompactNode(
            ref=f"e{idx}",
            role=role,
            name=name,
            tag=tag,
            value=value,
            selector=selector,
            shadow_path=shadow_path,
            bbox=bbox,
            is_visual_blindspot=is_blindspot,
            attrs=dict(item.get("attrs") or {}),
        )
        line_tokens = estimate_tokens(node.to_compact_line()) + 2
        if used_tokens + line_tokens > token_budget:
            truncated = True
            break

        used_tokens += line_tokens
        nodes.append(node)
        if is_blindspot:
            blindspots.append(node)
        idx += 1

    return CompactSnapshot(
        url=url,
        title=title,
        nodes=nodes,
        text_summary=" ".join(text_summary.split())[:300],
        visual_blindspots=blindspots,
        estimated_tokens=used_tokens,
        raw_dom_chars=raw_dom_chars,
        truncated=truncated,
    )
