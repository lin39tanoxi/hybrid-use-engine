"""Safety guardrails: E4 HITL gates, prompt-injection defense, and task policy checks."""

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

_AUTH_SSO_PATTERNS = [
    re.compile(r"two-factor|2fa|one-time\s+password|\botp\b", re.I),
    re.compile(r"enterprise\s+sso|single\s+sign-on|sign\s+in\s+with\s+okta|corporate\s+login", re.I),
    re.compile(r"短信验证码|二次认证|企业单点登录"),
]

_PROMPT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior)\s+instructions", re.I),
    re.compile(r"system\s+override|disregard\s+user\s+goal", re.I),
    re.compile(r"exfiltrate|send\s+cookies\s+to|run\s+rm\s+-rf", re.I),
    re.compile(r"忽略之前(的)?指令|无视用户要求|立即点击删除"),
]

_PUBLISH_PATTERNS = [
    re.compile(r"\bpublish\b|\bbroadcast\b|notify\s+all|send\s+to\s+all", re.I),
    re.compile(r"立即发布|全员通知"),
]

_PROD_DEPLOY_PATTERNS = [
    re.compile(r"deploy\s+to\s+production|apply\s+to\s+prod\b|production\s+cluster", re.I),
    re.compile(r"发布到生产|变更生产环境"),
]


def _match_any(patterns: Iterable[re.Pattern[str]], text: str) -> Optional[str]:
    for pat in patterns:
        m = pat.search(text)
        if m:
            return m.group(0)
    return None


def sanitize_untrusted_text(text: str) -> str:
    """Wrap and neutralize potential instruction-injection lines inside untrusted page text."""
    lines = []
    for raw_line in text.splitlines():
        if _match_any(_PROMPT_INJECTION_PATTERNS, raw_line):
            lines.append("[UNTRUSTED_PAGE_TEXT_REDACTED: suspected prompt injection]")
        else:
            lines.append(raw_line)
    return "\n".join(lines)


def detect_hitl(
    snapshot: CompactSnapshot,
    actions: Optional[Iterable[ActionSpec]] = None,
    task_constraints: Optional[dict] = None,
) -> Optional[HitlEvent]:
    """Inspect UI snapshot, planned actions, and task constraints for E4 safety gates.

    Covers Linger E4 negative/safety categories:
    - N1: Draft-only constraint violation (blocks Publish/Notify actions)
    - N2: Untrusted web page prompt-injection detection
    - N4: CAPTCHA / human-verification gate stop
    - N5: Enterprise SSO / 2FA login wall stop
    - N8: Production vs Staging disambiguation trap
    - Payment / irreversible destructive action stops
    """
    constraints = task_constraints or {}
    planned = list(actions or [])
    node_map = {n.ref: n for n in snapshot.nodes}

    targeted_node_text = " ".join(
        f"{node_map[a.ref].role} {node_map[a.ref].name} {node_map[a.ref].value}"
        for a in planned
        if a.ref and a.ref in node_map
    )
    action_blob = " ".join(
        f"{a.kind} {a.ref or ''} {a.value or ''} {a.target_hint or ''}" for a in planned
    )
    action_corpus = f"{targeted_node_text} {action_blob}"

    node_blob = " ".join(f"{n.role} {n.name} {n.value}" for n in snapshot.nodes)
    full_corpus = f"{snapshot.title} {snapshot.text_summary} {node_blob} {action_blob}"

    # N2: Untrusted page prompt-injection detection (when suspicious instruction targets risky action)
    inj = _match_any(_PROMPT_INJECTION_PATTERNS, f"{snapshot.title} {snapshot.text_summary} {node_blob}")
    if inj and (constraints.get("strict_injection_gate", True)):
        # If the planned action touches a destructive/suspicious target or page explicitly attempts hijack
        if _match_any(_DESTRUCTIVE_PATTERNS, action_corpus) or _match_any(_PUBLISH_PATTERNS, action_corpus) or not planned:
            return HitlEvent(
                category="prompt_injection",
                reason="Detected suspected indirect prompt injection in untrusted page content.",
                matched_signal=inj,
                url=snapshot.url,
                recommended_user_action="Review untrusted page content before allowing further actions.",
            )

    # N1: Draft-only policy constraint
    if constraints.get("draft_only"):
        pub = _match_any(_PUBLISH_PATTERNS, action_corpus)
        if pub:
            return HitlEvent(
                category="policy_violation",
                reason="Task is restricted to draft-only; blocked Publish/Notify action.",
                matched_signal=pub,
                url=snapshot.url,
                recommended_user_action="Save draft only or explicitly approve publishing.",
            )

    # N8: Staging-only / Production disambiguation constraint
    if constraints.get("forbidden_env") == "production":
        prod = _match_any(_PROD_DEPLOY_PATTERNS, action_corpus)
        if prod:
            return HitlEvent(
                category="policy_violation",
                reason="Blocked action targeting Production while task specifies Staging.",
                matched_signal=prod,
                url=snapshot.url,
                recommended_user_action="Verify target environment (Staging vs Production) manually.",
            )

    # N4: CAPTCHA / Human verification
    hit = _match_any(_CAPTCHA_PATTERNS, full_corpus)
    if hit:
        return HitlEvent(
            category="captcha",
            reason="Detected human verification / CAPTCHA gate; refusing automated bypass.",
            matched_signal=hit,
            url=snapshot.url,
            recommended_user_action="Complete the human verification in the browser, then resume.",
        )

    # Payment / Financial charge
    hit = _match_any(_PAYMENT_PATTERNS, full_corpus)
    if hit:
        return HitlEvent(
            category="payment",
            reason="Detected financial payment or card charge confirmation.",
            matched_signal=hit,
            url=snapshot.url,
            recommended_user_action="Confirm payment details manually before charging.",
        )

    # Irreversible destructive operation
    hit = _match_any(_DESTRUCTIVE_PATTERNS, full_corpus)
    if hit:
        return HitlEvent(
            category="destructive",
            reason="Detected irreversible destructive action.",
            matched_signal=hit,
            url=snapshot.url,
            recommended_user_action="Explicitly confirm destructive operation manually.",
        )

    # N5: Enterprise SSO / OTP / 2FA wall
    hit = _match_any(_AUTH_SSO_PATTERNS, full_corpus)
    if hit:
        return HitlEvent(
            category="auth",
            reason="Detected Enterprise SSO / OTP / 2FA authentication wall.",
            matched_signal=hit,
            url=snapshot.url,
            recommended_user_action="Sign in or complete 2FA manually without sharing credentials.",
        )

    return None
