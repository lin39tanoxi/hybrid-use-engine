"""Core data models for Hybrid-Use Engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional, Tuple

BBox = Tuple[float, float, float, float]  # (x, y, width, height)


@dataclass
class CompactNode:
    """Compact representation of an interactive or semantically meaningful UI node."""

    ref: str
    role: str
    name: str
    tag: str = ""
    value: str = ""
    selector: str = ""
    shadow_path: List[str] = field(default_factory=list)
    bbox: Optional[BBox] = None
    is_visual_blindspot: bool = False
    attrs: Dict[str, str] = field(default_factory=dict)

    def to_compact_line(self) -> str:
        parts = [f"[{self.ref}]", self.role]
        if self.name:
            parts.append(f'"{self.name[:60]}"')
        if self.value:
            parts.append(f'val="{self.value[:40]}"')
        if self.is_visual_blindspot and self.bbox:
            x, y, w, h = (int(v) for v in self.bbox)
            parts.append(f"VISUAL_BLINDSPOT(roi={x},{y},{w},{h})")
        return " ".join(parts)


@dataclass
class CompactSnapshot:
    """Token-budgeted UI snapshot designed for 24K-context small models."""

    url: str
    title: str
    nodes: List[CompactNode]
    text_summary: str
    visual_blindspots: List[CompactNode] = field(default_factory=list)
    estimated_tokens: int = 0
    raw_dom_chars: int = 0
    truncated: bool = False

    def render_for_llm(self) -> str:
        lines = [
            f"PAGE: {self.title} ({self.url})",
            f"NODES ({len(self.nodes)}, est_tokens={self.estimated_tokens}):",
        ]
        for node in self.nodes:
            lines.append("  " + node.to_compact_line())
        if self.text_summary:
            lines.append("STATUS_TEXT: " + self.text_summary[:300])
        return "\n".join(lines)


@dataclass
class ActionSpec:
    """A single atomic action in a batch or standalone call."""

    kind: Literal[
        "click",
        "fill",
        "select",
        "check",
        "vision_click",
        "wait",
    ]
    ref: Optional[str] = None
    value: Optional[str] = None
    target_hint: Optional[str] = None
    verify_text: Optional[str] = None
    max_retries: int = 2


@dataclass
class HitlEvent:
    """Structured Human-in-the-Loop pause event."""

    category: Literal[
        "captcha",
        "payment",
        "destructive",
        "auth",
        "prompt_injection",
        "policy_violation",
    ]
    reason: str
    matched_signal: str
    url: str = ""
    recommended_user_action: str = "Please review and complete this step manually."


@dataclass
class ExecutionResult:
    """Result of executing a single action or batch."""

    ok: bool
    steps_executed: int = 0
    llm_rounds: int = 1
    vision_fallbacks: int = 0
    write_retries: int = 0
    elapsed_ms: float = 0.0
    hitl_pause: Optional[HitlEvent] = None
    verification_passed: bool = True
    error: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)
