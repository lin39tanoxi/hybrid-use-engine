"""Minimal-privilege headless browser backend: Shadow DOM + same-origin iframe + multi-tab + DOM settling + sparse ROI vision."""

from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from playwright.sync_api import Browser, BrowserContext, Page, Playwright, sync_playwright

from .cdp_policy import assert_allowed_navigation_url
from .models import ActionSpec, CompactNode, CompactSnapshot
from .snapshot import build_compact_snapshot
from .vlm_grounding import default_roi_vision_locator

# Extracts visible interactive nodes across document, open Shadow DOM, and same-origin iframes.
_EXTRACT_JS = r"""
() => {
  const results = [];
  const INTERACTIVE_TAGS = new Set(['a', 'button', 'input', 'select', 'textarea', 'canvas']);
  window.__huSeq = window.__huSeq || 0;

  function isVisible(el) {
    if (typeof el.checkVisibility === 'function' && !el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) {
      return false;
    }
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const style = window.getComputedStyle(cur);
      if (!style || style.display === 'none' || style.visibility === 'hidden' || Number(style.opacity) === 0) {
        return false;
      }
      if (cur.getAttribute && cur.getAttribute('aria-hidden') === 'true') return false;
      cur = cur.parentElement;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 1 && rect.height > 1;
  }

  function assignSelector(el) {
    window.__huSeq += 1;
    const huId = 'hu-' + window.__huSeq;
    el.setAttribute('data-hu-id', huId);
    return `[data-hu-id="${huId}"]`;
  }

  function getLabel(el, root) {
    const aria = el.getAttribute('aria-label');
    if (aria) return aria.trim();
    if (el.id && root && root.querySelector) {
      const lbl = root.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (lbl && lbl.innerText) return lbl.innerText.trim();
    }
    const placeholder = el.getAttribute('placeholder');
    if (placeholder) return placeholder.trim();
    const text = (el.innerText || el.textContent || '').trim();
    if (text) return text.slice(0, 80);
    return el.getAttribute('name') || el.id || '';
  }

  function walk(root, shadowPath, frameSelector, offsetX, offsetY) {
    const all = root.querySelectorAll('*');
    for (const el of all) {
      const tag = el.tagName.toLowerCase();
      if (tag === 'iframe' && isVisible(el)) {
        try {
          const fdoc = el.contentDocument;
          if (fdoc) {
            const fSel = assignSelector(el);
            const fRect = el.getBoundingClientRect();
            walk(fdoc, [], fSel, offsetX + fRect.x, offsetY + fRect.y);
          }
        } catch (e) {}
        continue;
      }
      const role = el.getAttribute('role') || (tag === 'input' ? (el.type || 'textbox') : tag);
      const isInteractive = INTERACTIVE_TAGS.has(tag) || role === 'button' || role === 'dialog';
      if (isInteractive && isVisible(el)) {
        const rect = el.getBoundingClientRect();
        results.push({
          tag,
          role,
          name: getLabel(el, root),
          value: ('value' in el && el.value !== undefined) ? String(el.value) : '',
          selector: assignSelector(el),
          shadow_path: shadowPath,
          frame_selector: frameSelector,
          bbox: [rect.x + offsetX, rect.y + offsetY, rect.width, rect.height],
          is_visual_blindspot: tag === 'canvas',
        });
      }
      if (el.shadowRoot) {
        walk(el.shadowRoot, [...shadowPath, assignSelector(el)], frameSelector, offsetX, offsetY);
      }
    }
  }

  walk(document, [], '', 0, 0);
  let bodyText = (document.body && document.body.innerText) ? document.body.innerText.trim() : '';
  document.querySelectorAll('iframe').forEach(fr => {
    try {
      const ft = fr.contentDocument && fr.contentDocument.body && fr.contentDocument.body.innerText;
      if (ft) bodyText += '\n' + ft.trim();
    } catch (e) {}
  });
  return {
    url: location.href,
    title: document.title || '',
    raw_dom_chars: document.documentElement ? document.documentElement.outerHTML.length : 0,
    text_summary: bodyText,
    nodes: results,
  };
}
"""

VisionLocator = Callable[[bytes, str, Tuple[float, float, float, float]], Optional[Tuple[float, float]]]


class BrowserBackend:
    """Headless minimal-privilege browser backend (Windows Edge / Chromium via Playwright)."""

    def __init__(
        self,
        headless: bool = True,
        channel: str = "msedge",
        token_budget: int = 2400,
        vision_locator: Optional[VisionLocator] = None,
    ) -> None:
        self.headless = headless
        self.channel = channel
        self.token_budget = token_budget
        self.vision_locator = vision_locator or default_roi_vision_locator
        self._pw: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._page: Optional[Page] = None
        self._last_snapshot: Optional[CompactSnapshot] = None

    def start(self) -> None:
        if self._pw is not None:
            return
        self._pw = sync_playwright().start()
        try:
            self._browser = self._pw.chromium.launch(headless=self.headless, channel=self.channel)
        except Exception:
            self._browser = self._pw.chromium.launch(headless=self.headless)
        self._context = self._browser.new_context(viewport={"width": 1280, "height": 800})
        self._page = self._context.new_page()

    def stop(self) -> None:
        if self._context is not None:
            self._context.close()
            self._context = None
        if self._browser is not None:
            self._browser.close()
            self._browser = None
        if self._pw is not None:
            self._pw.stop()
            self._pw = None
        self._page = None

    @property
    def page(self) -> Page:
        if self._page is None:
            self.start()
        assert self._page is not None
        return self._page

    @property
    def tab_count(self) -> int:
        if self._context is None:
            return 0
        return len(self._context.pages)

    def switch_to_tab(self, index: int) -> CompactSnapshot:
        if self._context is None or not self._context.pages:
            raise RuntimeError("No open tabs")
        pages = self._context.pages
        self._page = pages[index]
        self._page.wait_for_load_state("domcontentloaded", timeout=10000)
        return self.snapshot()

    def navigate(self, url: str, settle_ms: int = 0) -> CompactSnapshot:
        # Enforce minimal-privilege navigation protocol allowlist (Linger cdp-policy parity)
        assert_allowed_navigation_url(url)
        self.page.goto(url, wait_until="domcontentloaded", timeout=15000)
        if settle_ms > 0:
            self.wait_for_dom_settled(max_wait_ms=settle_ms)
        return self.snapshot()

    def wait_for_dom_settled(self, quiet_ms: int = 120, max_wait_ms: int = 1200) -> float:
        """Wait until loading states clear and interactive DOM stabilizes (mitigates wait_timing)."""
        t0 = time.perf_counter()
        prev_sig = None
        stable_since = t0
        while (time.perf_counter() - t0) * 1000.0 < max_wait_ms:
            sig = self.page.evaluate(
                """() => {
                  const count = document.querySelectorAll('button,input,a,select,canvas,iframe').length;
                  const txt = (document.body && document.body.innerText || '').trim();
                  const loading = /\\bloading\\b|加载中/i.test(txt) || !!document.querySelector('[aria-busy="true"]');
                  return [count, txt.length, loading];
                }"""
            )
            now = time.perf_counter()
            is_loading = bool(sig[2])
            if not is_loading and sig == prev_sig:
                if (now - stable_since) * 1000.0 >= quiet_ms:
                    return (now - t0) * 1000.0
            else:
                prev_sig = sig
                stable_since = now
            self.page.wait_for_timeout(40)
        return (time.perf_counter() - t0) * 1000.0

    def snapshot(self) -> CompactSnapshot:
        raw = self.page.evaluate(_EXTRACT_JS)
        snap = build_compact_snapshot(
            url=raw["url"],
            title=raw["title"],
            raw_nodes=raw["nodes"],
            text_summary=raw["text_summary"],
            raw_dom_chars=raw["raw_dom_chars"],
            token_budget=self.token_budget,
        )
        self._last_snapshot = snap
        return snap

    def get_body_text(self) -> str:
        return str(
            self.page.evaluate(
                """() => {
                  let t = (document.body && document.body.innerText) || '';
                  document.querySelectorAll('iframe').forEach(fr => {
                    try {
                      const ft = fr.contentDocument && fr.contentDocument.body && fr.contentDocument.body.innerText;
                      if (ft) t += '\\n' + ft;
                    } catch (e) {}
                  });
                  return t;
                }"""
            )
        )

    def _resolve_node(self, ref: str) -> CompactNode:
        if self._last_snapshot is None:
            self.snapshot()
        assert self._last_snapshot is not None
        for node in self._last_snapshot.nodes:
            if node.ref == ref:
                return node
        raise KeyError(f"Unknown node ref: {ref}")

    def _eval_node_action(self, node: CompactNode, action: ActionSpec) -> None:
        frame_selector = node.attrs.get("frame_selector", "")
        if frame_selector:
            floc = self.page.frame_locator(frame_selector).locator(node.selector).first
            if action.kind == "click":
                floc.click(timeout=5000)
            elif action.kind == "fill":
                floc.fill(action.value or "", timeout=5000)
            elif action.kind == "select":
                floc.select_option(action.value or "", timeout=5000)
            elif action.kind == "check":
                floc.check(timeout=5000)
            return

        if not node.shadow_path:
            loc = self.page.locator(node.selector).first
            if action.kind == "click":
                loc.click(timeout=5000)
            elif action.kind == "fill":
                loc.fill(action.value or "", timeout=5000)
            elif action.kind == "select":
                loc.select_option(action.value or "", timeout=5000)
            elif action.kind == "check":
                loc.check(timeout=5000)
            return

        # Shadow DOM traversal action
        self.page.evaluate(
            """([shadowPath, selector, kind, value]) => {
              let root = document;
              for (const hostSel of shadowPath) {
                const host = root.querySelector(hostSel);
                if (!host || !host.shadowRoot) throw new Error('Shadow host missing: ' + hostSel);
                root = host.shadowRoot;
              }
              const el = root.querySelector(selector);
              if (!el) throw new Error('Shadow target missing: ' + selector);
              if (kind === 'fill') {
                el.value = value || '';
                el.dispatchEvent(new Event('input', { bubbles: true }));
                el.dispatchEvent(new Event('change', { bubbles: true }));
              } else if (kind === 'click') {
                el.click();
              } else if (kind === 'check') {
                el.checked = true;
                el.dispatchEvent(new Event('change', { bubbles: true }));
              }
            }""",
            [node.shadow_path, node.selector, action.kind, action.value],
        )

    def perform_structured(self, action: ActionSpec) -> None:
        if action.kind == "wait":
            self.page.wait_for_timeout(int(action.value or "200"))
            return
        if not action.ref:
            raise ValueError("Structured action requires ref")
        node = self._resolve_node(action.ref)
        self._eval_node_action(node, action)

    def perform_sparse_vision_click(self, ref: Optional[str], target_hint: str) -> Dict[str, Any]:
        """Crop only the ROI bounding box (never full-screen) and ground target coordinates."""
        if self._last_snapshot is None:
            self.snapshot()
        assert self._last_snapshot is not None

        node: Optional[CompactNode] = None
        if ref:
            node = self._resolve_node(ref)
        elif self._last_snapshot.visual_blindspots:
            node = self._last_snapshot.visual_blindspots[0]

        if node is None or node.bbox is None:
            raise RuntimeError("No visual blindspot ROI available for sparse vision fallback")

        x, y, w, h = node.bbox
        clip = {"x": max(0.0, x), "y": max(0.0, y), "width": max(1.0, w), "height": max(1.0, h)}
        roi_png = self.page.screenshot(clip=clip)
        coords = self.vision_locator(roi_png, target_hint, (x, y, w, h))
        if coords is None:
            raise RuntimeError("Sparse vision locator failed to ground target")

        cx, cy = coords
        self.page.mouse.click(cx, cy)
        return {
            "roi_bbox": [x, y, w, h],
            "roi_bytes": len(roi_png),
            "clicked": [round(cx, 1), round(cy, 1)],
        }
