"""Token-budgeted Compact Snapshot compiler and Incremental UI Diff tracker for 24K models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from .models import CompactNode, CompactSnapshot
from .safety import sanitize_untrusted_text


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
    """Fold raw DOM/A11y/iframe nodes into a compact, numbered snapshot within token budget.

    Designed for 24K-context small models (e.g. llama-server -c 24576 -np 1):
    - Drops hidden/noise elements
    - Assigns compact short refs ([e1], [e2], ...)
    - Flags visual blindspots (<canvas>) with exact ROI bounding boxes
    - Wraps untrusted page summary text safely
    """
    nodes: List[CompactNode] = []
    blindspots: List[CompactNode] = []
    seen_keys = set()
    clean_summary = " ".join(text_summary.split())[:300]
    used_tokens = estimate_tokens(f"PAGE: {title} ({url})\nSTATUS_TEXT: {clean_summary}\n")
    truncated = False

    idx = 1
    for item in raw_nodes:
        role = str(item.get("role") or item.get("tag") or "node").lower()
        name = " ".join(str(item.get("name") or "").split())
        tag = str(item.get("tag") or "").lower()
        value = str(item.get("value") or "")
        selector = str(item.get("selector") or "")
        shadow_path = list(item.get("shadow_path") or [])
        frame_selector = str(item.get("frame_selector") or "")
        bbox_raw = item.get("bbox")
        bbox = tuple(float(v) for v in bbox_raw) if bbox_raw and len(bbox_raw) == 4 else None
        is_blindspot = bool(item.get("is_visual_blindspot") or tag == "canvas")

        dedup_key = (role, name, selector, tuple(shadow_path), frame_selector)
        if dedup_key in seen_keys and not is_blindspot:
            continue
        seen_keys.add(dedup_key)

        attrs = dict(item.get("attrs") or {})
        if frame_selector:
            attrs["frame_selector"] = frame_selector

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
            attrs=attrs,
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
        text_summary=clean_summary,
        visual_blindspots=blindspots,
        estimated_tokens=used_tokens,
        raw_dom_chars=raw_dom_chars,
        truncated=truncated,
    )


@dataclass
class SnapshotDiff:
    """KV-prefix-friendly incremental UI diff appended to conversation tail."""

    url_changed: bool
    rendered_text: str
    estimated_tokens: int
    added_count: int
    changed_count: int
    removed_count: int
    is_full_snapshot: bool


class IncrementalDiffTracker:
    """Tracks prior snapshots to emit compact tail diffs instead of rewriting full pages.

    Appending compact diffs keeps the conversation prefix immutable, preserving
    local LLM KV prefix cache hit rates (`cache_n / prompt_n`) under 24K budgets.
    """

    def __init__(self) -> None:
        self._prev: Optional[CompactSnapshot] = None

    def reset(self) -> None:
        self._prev = None

    @staticmethod
    def _node_key(n: CompactNode) -> Tuple[str, str, str, Tuple[str, ...]]:
        return (n.role, n.name, n.attrs.get("frame_selector", ""), tuple(n.shadow_path))

    def compute(self, current: CompactSnapshot) -> SnapshotDiff:
        if self._prev is None or self._prev.url != current.url:
            self._prev = current
            safe_body = sanitize_untrusted_text(current.render_for_llm())
            wrapped = f"<untrusted_page_data>\n{safe_body}\n</untrusted_page_data>"
            return SnapshotDiff(
                url_changed=True,
                rendered_text=wrapped,
                estimated_tokens=estimate_tokens(wrapped),
                added_count=len(current.nodes),
                changed_count=0,
                removed_count=0,
                is_full_snapshot=True,
            )

        prev_map = {self._node_key(n): n for n in self._prev.nodes}
        curr_map = {self._node_key(n): n for n in current.nodes}

        added: List[CompactNode] = []
        changed: List[CompactNode] = []
        removed_keys = [k for k in prev_map if k not in curr_map]

        for k, node in curr_map.items():
            if k not in prev_map:
                added.append(node)
            elif prev_map[k].value != node.value or prev_map[k].ref != node.ref:
                changed.append(node)

        lines = [f"UI_DIFF ({current.url}):"]
        for n in added:
            lines.append("  + " + n.to_compact_line())
        for n in changed:
            lines.append("  ~ " + n.to_compact_line())
        if removed_keys:
            lines.append(f"  - ({len(removed_keys)} nodes removed/hidden)")
        if current.text_summary != self._prev.text_summary:
            lines.append("  STATUS_DIFF: " + sanitize_untrusted_text(current.text_summary[:200]))
        if len(lines) == 1:
            lines.append("  (no visible UI change)")

        rendered = "<untrusted_page_data>\n" + "\n".join(lines) + "\n</untrusted_page_data>"
        self._prev = current
        return SnapshotDiff(
            url_changed=False,
            rendered_text=rendered,
            estimated_tokens=estimate_tokens(rendered),
            added_count=len(added),
            changed_count=len(changed),
            removed_count=len(removed_keys),
            is_full_snapshot=False,
        )
