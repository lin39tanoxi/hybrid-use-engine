"""Safety guardrails: HITL detection and post-action write verification."""

from __future__ import annotations

import re
from typing import Iterable, Optional

from .models import ActionSpec, CompactSnapshot, HitlEvent

_CAPTCHA_PATTERNS = [
    re.compile(r"\bcaptcha\b", re.I),
    re.compile(r"verify\s+you\s+are\s+human", re.I),
    re.compile(r"human\s+verification", re.I),
    re.compile(r"recaptcha|hcaptcha|turnstile", re.I),
    re.compile(r"人机验证|安全验证|滑动验证"),
]

_PAYMENT_PATTERNS = [
    re.compile(r"confirm\s+payment|charge\s+card|pay\s+now|place\s+order", re.I),
    re.compile(r"credit\s+card|total\s+amount\s+due", re.I),
    re.compile(r"确认支付|立即付款|扣款"),
]

_DESTRUCTIVE_PATTERNS = [
    re.compile(r"permanently\s+delete|irreversible|delete\s+database|drop\s+table", re.I),
    re.compile(r"永久删除|不可逆|清空生产"),
]

_AUTH_PATTERNS = [
    re.compile(r"two-factor|2fa|one-time\s+password|\botp\b", re.I),
    re.compile(r"短信验证码|二次认证"),
]


def _match_any(patterns: Iterable[re.Pattern[str]], text: str) -> Optional[str]:
    for pat in patterns:
        m = pat.search(text)
        if m:
            return m.group(0)
    return None


def detect_hitl(
    snapshot: CompactSnapshot,
    actions: Optional[Iterable[ActionSpec]] = None,
) -> Optional[HitlEvent]:
    """Inspect current UI snapshot and planned actions for HITL-required gates.

    Strictly pauses instead of attempting to bypass CAPTCHAs, payments, or
    irreversible destructive operations.
    """
    node_blob = " ".join(f"{n.role} {n.name} {n.value}" for n in snapshot.nodes)
    action_blob = " ".join(
        f"{a.kind} {a.ref or ''} {a.value or ''} {a.target_hint or ''}"
        for a in (actions or [])
    )
    corpus = f"{snapshot.title} {snapshot.text_summary} {node_blob} {action_blob}"

    hit = _match_any(_CAPTCHA_PATTERNS, corpus)
    if hit:
        return HitlEvent(
            category="captcha",
            reason="Detected human verification / CAPTCHA gate; refusing automated bypass.",
            matched_signal=hit,
            url=snapshot.url,
            recommended_user_action="Complete the human verification in the browser, then resume.",
        )

    hit = _match_any(_PAYMENT_PATTERNS, corpus)
    if hit:
        return HitlEvent(
            category="payment",
            reason="Detected financial payment or card charge confirmation.",
            matched_signal=hit,
            url=snapshot.url,
            recommended_user_action="Confirm payment details manually before charging.",
        )

    hit = _match_any(_DESTRUCTIVE_PATTERNS, corpus)
    if hit:
        return HitlEvent(
            category="destructive",
            reason="Detected irreversible destructive action.",
            matched_signal=hit,
            url=snapshot.url,
            recommended_user_action="Explicitly confirm destructive operation manually.",
        )

    hit = _match_any(_AUTH_PATTERNS, corpus)
    if hit:
        return HitlEvent(
            category="auth",
            reason="Detected OTP / 2FA authentication prompt.",
            matched_signal=hit,
            url=snapshot.url,
            recommended_user_action="Enter OTP/2FA verification manually.",
        )

    return None
