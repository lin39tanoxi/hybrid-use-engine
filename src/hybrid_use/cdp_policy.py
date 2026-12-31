"""Minimal-privilege CDP & navigation URL policy (aligned with Linger cdp-policy)."""

from __future__ import annotations

from urllib.parse import urlparse

BLOCKED_CDP_METHODS = frozenset(
    {
        "Network.getCookies",
        "Network.getAllCookies",
        "Network.setCookie",
        "Network.setCookies",
        "Network.deleteCookies",
        "Network.clearBrowserCookies",
        "Network.clearBrowserCache",
        "Browser.close",
        "Browser.crash",
        "Browser.crashGpuProcess",
        "Browser.executeBrowserCommand",
        "Browser.getBrowserCommandLine",
        "Browser.getWindowBounds",
        "Browser.getWindowForTarget",
        "Browser.grantPermissions",
        "Browser.resetPermissions",
        "Browser.setPermission",
        "Browser.setDownloadBehavior",
        "Browser.cancelDownload",
        "Browser.setWindowBounds",
        "Browser.setDockTile",
        "Browser.addPrivacySandboxEnrollmentOverride",
        "Page.setDownloadBehavior",
    }
)

BLOCKED_CDP_DOMAINS = (
    "Extensions.",
    "Storage.",
    "SystemInfo.",
    "Tracing.",
)

ALLOWED_TARGET_METHODS = frozenset(
    {
        "Target.getTargetInfo",
        "Target.setAutoAttach",
        "Target.detachFromTarget",
    }
)

ALLOWED_NAVIGATION_SCHEMES = frozenset({"http", "https"})


class PolicyViolationError(PermissionError):
    """Raised when a URL navigation or CDP method violates minimal-privilege policy."""


def assert_allowed_navigation_url(raw_url: str) -> None:
    """Allow only http:, https:, or about:blank; block file:, chrome:, edge:, javascript:, etc."""
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise PolicyViolationError("Navigation URL must be a non-empty string")
    trimmed = raw_url.strip()
    if trimmed == "about:blank":
        return
    parsed = urlparse(trimmed)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ALLOWED_NAVIGATION_SCHEMES:
        raise PolicyViolationError(
            f"Blocked privileged or unsupported navigation scheme '{scheme}:' in URL: {trimmed}"
        )
    if not parsed.netloc:
        raise PolicyViolationError(f"Navigation URL missing host: {trimmed}")


def assert_allowed_cdp_method(method: str) -> None:
    """Fail-closed CDP method guard blocking browser-wide cookies, storage, extensions, etc."""
    if not isinstance(method, str) or not method.strip():
        raise PolicyViolationError("CDP method name must be non-empty")
    m = method.strip()
    if m in BLOCKED_CDP_METHODS:
        raise PolicyViolationError(f"Blocked browser-wide CDP method: {m}")
    for prefix in BLOCKED_CDP_DOMAINS:
        if m.startswith(prefix):
            raise PolicyViolationError(f"Blocked privileged CDP domain '{prefix}': {m}")
    if m.startswith("Target.") and m not in ALLOWED_TARGET_METHODS:
        raise PolicyViolationError(f"Blocked non-allowlisted Target CDP method: {m}")
