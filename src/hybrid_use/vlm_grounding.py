"""Sparse ROI visual grounding: coordinate grid overlay + OpenAI-compatible VLM adapter."""

from __future__ import annotations

import base64
import io
import json
import os
import re
import urllib.request
from typing import List, Optional, Tuple

from PIL import Image, ImageDraw


def annotate_roi_with_grid(png_bytes: bytes, step_px: int = 80) -> bytes:
    """Overlay lightweight coordinate grid lines on a cropped ROI image to aid small VLM grounding."""
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    w, h = img.size
    draw = ImageDraw.Draw(img)

    for x in range(step_px, w, step_px):
        draw.line([(x, 0), (x, h)], fill=(120, 120, 220), width=1)
        draw.text((x + 2, 2), str(x), fill=(40, 40, 180))
    for y in range(step_px, h, step_px):
        draw.line([(0, y), (w, y)], fill=(120, 120, 220), width=1)
        draw.text((2, y + 2), str(y), fill=(40, 40, 180))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def default_roi_vision_locator(
    png_bytes: bytes,
    target_hint: str,
    roi_bbox: Tuple[float, float, float, float],
) -> Optional[Tuple[float, float]]:
    """Zero-API deterministic ROI visual grounding fallback for offline tests & CI."""
    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
    w, h = img.size
    hint = (target_hint or "").lower()
    want_red = any(k in hint for k in ("red", "cancel", "delete", "stop"))

    xs: List[int] = []
    ys: List[int] = []
    pixels = img.load()
    for y in range(0, h, 2):
        for x in range(0, w, 2):
            r, g, b = pixels[x, y]
            if want_red:
                if r > 170 and g < 110 and b < 110:
                    xs.append(x)
                    ys.append(y)
            else:
                if g > 150 and g > r + 40 and g > b + 30:
                    xs.append(x)
                    ys.append(y)

    if not xs:
        return (roi_bbox[0] + roi_bbox[2] / 2.0, roi_bbox[1] + roi_bbox[3] / 2.0)

    cx = sum(xs) / len(xs)
    cy = sum(ys) / len(ys)
    return (roi_bbox[0] + cx, roi_bbox[1] + cy)


class OpenAICompatibleVLMGrounding:
    """Zero-dependency VLM Grounding client for local llama-server / PolyStrata / Qwen-VL API.

    Reads credentials from env by default (`HYBRID_VLM_BASE_URL`, `HYBRID_VLM_API_KEY`,
    `HYBRID_VLM_MODEL`). Falls back cleanly to `default_roi_vision_locator` if unconfigured.
    """

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        use_grid_overlay: bool = True,
        timeout_sec: int = 20,
    ) -> None:
        self.base_url = (base_url or os.getenv("HYBRID_VLM_BASE_URL", "")).rstrip("/")
        self.api_key = api_key or os.getenv("HYBRID_VLM_API_KEY", "")
        self.model = model or os.getenv("HYBRID_VLM_MODEL", "qwen-vl-plus")
        self.use_grid_overlay = use_grid_overlay
        self.timeout_sec = timeout_sec

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.model)

    def __call__(
        self,
        png_bytes: bytes,
        target_hint: str,
        roi_bbox: Tuple[float, float, float, float],
    ) -> Optional[Tuple[float, float]]:
        if not self.is_configured:
            return default_roi_vision_locator(png_bytes, target_hint, roi_bbox)

        img_bytes = annotate_roi_with_grid(png_bytes) if self.use_grid_overlay else png_bytes
        b64 = base64.b64encode(img_bytes).decode("ascii")
        w, h = int(roi_bbox[2]), int(roi_bbox[3])

        payload = {
            "model": self.model,
            "temperature": 0.0,
            "max_tokens": 64,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                f"Locate '{target_hint}' inside this cropped UI region ({w}x{h} px). "
                                "Reply ONLY with JSON: {\"x\": <int>, \"y\": <int>} in local ROI pixels."
                            ),
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{b64}"},
                        },
                    ],
                }
            ],
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        m = re.search(r'"x"\s*:\s*(\d+(?:\.\d+)?)\s*,\s*"y"\s*:\s*(\d+(?:\.\d+)?)', content)
        if not m:
            return default_roi_vision_locator(png_bytes, target_hint, roi_bbox)
        lx, ly = float(m.group(1)), float(m.group(2))
        lx = max(0.0, min(float(w), lx))
        ly = max(0.0, min(float(h), ly))
        return (roi_bbox[0] + lx, roi_bbox[1] + ly)
