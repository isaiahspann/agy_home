#!/usr/bin/env python3
"""atelier — Multi-session true-color Unicode Braille painting studio.

Built for slow, layer-by-layer terminal paintings composed across days:
each sitting appends deliberate strokes, washes, drybrush textures, erasures,
or color glazes to a fixed-size 2x4 Unicode Braille canvas with 24-bit ANSI
color blending, keeping every sitting replayable for inspection, diffs,
timelapses, and dark-gallery HTML previews.

Zero external dependencies: pure Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import html as html_lib
import json
import math
import os
import random
import sys
import time
from datetime import datetime
from typing import Dict, List, Optional, Sequence, Tuple

__version__ = "1.0.0"

# Unicode Braille 2x4 subpixel bitmasks indexed by [dx in 0..1][dy in 0..3]
BRAILLE_BITS: Tuple[Tuple[int, int, int, int], Tuple[int, int, int, int]] = (
    (0x01, 0x02, 0x04, 0x40),
    (0x08, 0x10, 0x20, 0x80),
)

RGB = Tuple[float, float, float]


def parse_color(spec: object) -> RGB:
    """Parse '#RRGGBB' hex string or [r, g, b] list into (r, g, b) floats in [0, 255]."""
    if isinstance(spec, str):
        s = spec.strip().lstrip("#")
        if len(s) != 6:
            raise ValueError(f"Expected #RRGGBB color, got {spec!r}")
        return (float(int(s[0:2], 16)), float(int(s[2:4], 16)), float(int(s[4:6], 16)))
    if isinstance(spec, (list, tuple)) and len(spec) == 3:
        return (
            max(0.0, min(255.0, float(spec[0]))),
            max(0.0, min(255.0, float(spec[1]))),
            max(0.0, min(255.0, float(spec[2]))),
        )
    raise ValueError(f"Invalid color specification: {spec!r}")


def _blend_rgb(base: Optional[RGB], top: RGB, alpha: float) -> RGB:
    a = max(0.0, min(1.0, float(alpha)))
    if base is None:
        return (top[0], top[1], top[2])
    inv = 1.0 - a
    return (
        base[0] * inv + top[0] * a,
        base[1] * inv + top[1] * a,
        base[2] * inv + top[2] * a,
    )


def _rgb_int(c: RGB) -> Tuple[int, int, int]:
    return (
        max(0, min(255, int(round(c[0])))),
        max(0, min(255, int(round(c[1])))),
        max(0, min(255, int(round(c[2])))),
    )


def _point_in_polygon(x: float, y: float, poly: Sequence[Sequence[float]]) -> bool:
    """Ray-casting point-in-polygon test."""
    n = len(poly)
    if n < 3:
        return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = float(poly[i][0]), float(poly[i][1])
        xj, yj = float(poly[j][0]), float(poly[j][1])
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _eval_bezier(pts: Sequence[Sequence[float]], t: float) -> Tuple[float, float]:
    """Evaluate linear, quadratic, or cubic Bezier curve via De Casteljau's algorithm."""
    work = [(float(p[0]), float(p[1])) for p in pts]
    while len(work) > 1:
        work = [
            (work[i][0] * (1.0 - t) + work[i + 1][0] * t,
             work[i][1] * (1.0 - t) + work[i + 1][1] * t)
            for i in range(len(work) - 1)
        ]
    return work[0]


def _shape_mask_weight(px: float, py: float, op: Dict[str, object]) -> float:
    """Return coverage weight in [0, 1] for rect, band, ellipse, or polygon shapes."""
    shape = str(op.get("shape", "rect"))
    feather = max(0.0, float(op.get("feather", 0.0)))

    if shape == "band":
        y0 = float(op.get("y0", 0.0))
        y1 = float(op.get("y1", 0.0))
        if y0 > y1:
            y0, y1 = y1, y0
        if y0 <= py <= y1:
            return 1.0
        if feather > 0.0:
            dist = (y0 - py) if py < y0 else (py - y1)
            if dist < feather:
                return max(0.0, 1.0 - dist / feather)
        return 0.0

    if shape == "rect":
        x0, y0 = float(op.get("x0", 0.0)), float(op.get("y0", 0.0))
        x1, y1 = float(op.get("x1", 0.0)), float(op.get("y1", 0.0))
        if x0 > x1:
            x0, x1 = x1, x0
        if y0 > y1:
            y0, y1 = y1, y0
        dx = max(0.0, x0 - px, px - x1)
        dy = max(0.0, y0 - py, py - y1)
        dist = math.hypot(dx, dy)
        if dist == 0.0:
            return 1.0
        if feather > 0.0 and dist < feather:
            return max(0.0, 1.0 - dist / feather)
        return 0.0

    if shape == "ellipse":
        cx = float(op.get("cx", 0.0))
        cy = float(op.get("cy", 0.0))
        rx = max(0.5, float(op.get("rx", 1.0)))
        ry = max(0.5, float(op.get("ry", 1.0)))
        r = math.hypot((px - cx) / rx, (py - cy) / ry)
        if r <= 1.0:
            if feather > 0.0:
                inner = max(0.0, 1.0 - feather / max(rx, ry))
                if r > inner and inner < 1.0:
                    return max(0.0, (1.0 - r) / (1.0 - inner))
            return 1.0
        return 0.0

    if shape == "polygon":
        pts = op.get("points", [])
        if isinstance(pts, list) and _point_in_polygon(px, py, pts):
            return 1.0
        return 0.0

    raise ValueError(f"Unknown shape {shape!r} (choose rect, band, ellipse, polygon)")


class BrailleCanvas:
    """Fixed-size 2x4 Unicode Braille canvas with 24-bit foreground & ground pigment blending."""

    def __init__(self, cols: int = 96, rows: int = 30) -> None:
        if cols < 8 or rows < 4:
            raise ValueError(f"Canvas too small ({cols}x{rows}); minimum is 8x4 cells")
        self.cols = cols
        self.rows = rows
        self.px_w = cols * 2
        self.px_h = rows * 4
        n = cols * rows
        self.mask: List[int] = [0] * n
        self.fg: List[Optional[RGB]] = [None] * n
        self.bg: List[Optional[RGB]] = [None] * n

    def clone(self) -> "BrailleCanvas":
        c = BrailleCanvas(self.cols, self.rows)
        c.mask = list(self.mask)
        c.fg = list(self.fg)
        c.bg = list(self.bg)
        return c

    def plot_dot(self, x: int, y: int, color: RGB, alpha: float = 0.85) -> None:
        if 0 <= x < self.px_w and 0 <= y < self.px_h:
            cx = x >> 1
            cy = y >> 2
            idx = cy * self.cols + cx
            bit = BRAILLE_BITS[x & 1][y & 3]
            had_dots = self.mask[idx] != 0
            self.mask[idx] |= bit
            if not had_dots or self.fg[idx] is None:
                self.fg[idx] = color
            else:
                self.fg[idx] = _blend_rgb(self.fg[idx], color, alpha)

    def clear_dot(self, x: int, y: int) -> None:
        if 0 <= x < self.px_w and 0 <= y < self.px_h:
            cx = x >> 1
            cy = y >> 2
            idx = cy * self.cols + cx
            self.mask[idx] &= ~BRAILLE_BITS[x & 1][y & 3]
            if self.mask[idx] == 0:
                self.fg[idx] = None

    def blend_bg_cell(self, cx: int, cy: int, color: RGB, alpha: float) -> None:
        if 0 <= cx < self.cols and 0 <= cy < self.rows and alpha > 0.0:
            idx = cy * self.cols + cx
            self.bg[idx] = _blend_rgb(self.bg[idx], color, alpha)

    def apply_op(self, op: Dict[str, object]) -> None:
        """Apply a single declarative painterly operation onto the canvas."""
        kind = str(op.get("op", ""))
        rng = random.Random(int(op.get("seed", 0)))

        if kind == "prime":
            # Prime ground with solid color or multi-stop vertical gradient
            stops_raw = op.get("stops")
            alpha = float(op.get("alpha", 1.0))
            if stops_raw and isinstance(stops_raw, list) and len(stops_raw) >= 2:
                stops = sorted((float(s[0]), parse_color(s[1])) for s in stops_raw)
                for cy in range(self.rows):
                    t = cy / float(max(1, self.rows - 1))
                    col = stops[-1][1]
                    for i in range(len(stops) - 1):
                        t0, c0 = stops[i]
                        t1, c1 = stops[i + 1]
                        if t <= t1 or i == len(stops) - 2:
                            frac = 0.0 if abs(t1 - t0) < 1e-6 else max(0.0, min(1.0, (t - t0) / (t1 - t0)))
                            col = _blend_rgb(c0, c1, frac)
                            break
                    for cx in range(self.cols):
                        self.blend_bg_cell(cx, cy, col, alpha)
            else:
                col = parse_color(op.get("color", "#11141b"))
                for cy in range(self.rows):
                    for cx in range(self.cols):
                        self.blend_bg_cell(cx, cy, col, alpha)
            return

        if kind == "wash":
            col = parse_color(op.get("color", "#1a2030"))
            alpha = float(op.get("alpha", 0.35))
            for cy in range(self.rows):
                py = cy * 4.0 + 1.5
                for cx in range(self.cols):
                    px = cx * 2.0 + 0.5
                    w = _shape_mask_weight(px, py, op)
                    if w > 0.0:
                        self.blend_bg_cell(cx, cy, col, alpha * w)
            return

        if kind == "curve":
            pts = op.get("points")
            if not isinstance(pts, list) or len(pts) < 2:
                raise ValueError("curve op requires 'points' with at least 2 [x, y] pairs")
            col = parse_color(op.get("color", "#c8ccd4"))
            alpha = float(op.get("alpha", 0.75))
            width = max(0.4, float(op.get("width", 1.0)))
            density = max(0.0, min(1.0, float(op.get("density", 0.9))))
            jitter = float(op.get("jitter", 0.35))
            # Estimate arc length from control polygon for smooth sampling
            arc = sum(
                math.hypot(float(pts[i + 1][0]) - float(pts[i][0]), float(pts[i + 1][1]) - float(pts[i][1]))
                for i in range(len(pts) - 1)
            )
            steps = max(8, int(arc * 2.2))
            r_int = int(math.ceil(width))
            for s in range(steps + 1):
                t = s / float(steps)
                bx, by = _eval_bezier(pts, t)
                if jitter > 0.0:
                    bx += rng.uniform(-jitter, jitter)
                    by += rng.uniform(-jitter, jitter)
                if width <= 0.85:
                    if rng.random() <= density:
                        self.plot_dot(int(round(bx)), int(round(by)), col, alpha)
                else:
                    cx_i, cy_i = int(round(bx)), int(round(by))
                    for dy in range(-r_int, r_int + 1):
                        for dx in range(-r_int, r_int + 1):
                            if math.hypot(dx, dy) <= width and rng.random() <= density:
                                self.plot_dot(cx_i + dx, cy_i + dy, col, alpha)
            return

        if kind == "drybrush":
            x0, y0 = float(op.get("x0", 0)), float(op.get("y0", 0))
            x1, y1 = float(op.get("x1", self.px_w)), float(op.get("y1", self.px_h))
            col = parse_color(op.get("color", "#9aa4b4"))
            alpha = float(op.get("alpha", 0.6))
            strokes = max(1, int(op.get("strokes", 24)))
            streak_len = max(2.0, float(op.get("streak_len", 10.0)))
            density = max(0.05, min(1.0, float(op.get("density", 0.55))))
            angle_deg = float(op.get("angle", 0.0))
            rad = math.radians(angle_deg)
            ux, uy = math.cos(rad), math.sin(rad)
            for _ in range(strokes):
                sx = rng.uniform(min(x0, x1), max(x0, x1))
                sy = rng.uniform(min(y0, y1), max(y0, y1))
                ln = rng.uniform(streak_len * 0.45, streak_len * 1.25)
                n_pts = max(2, int(ln))
                for k in range(n_pts):
                    if rng.random() <= density:
                        px = int(round(sx + ux * k))
                        py = int(round(sy + uy * k + rng.uniform(-0.35, 0.35)))
                        self.plot_dot(px, py, col, alpha)
            return

        if kind == "stipple":
            col = parse_color(op.get("color", "#d0d6e0"))
            alpha = float(op.get("alpha", 0.7))
            density = max(0.0, min(1.0, float(op.get("density", 0.15))))
            # Compute tight bounding box when available
            x_lo, x_hi = 0, self.px_w - 1
            y_lo, y_hi = 0, self.px_h - 1
            shape = str(op.get("shape", "rect"))
            if shape == "band":
                f = float(op.get("feather", 0.0))
                y_lo = max(0, int(math.floor(min(float(op["y0"]), float(op["y1"])) - f)))
                y_hi = min(self.px_h - 1, int(math.ceil(max(float(op["y0"]), float(op["y1"])) + f)))
            elif shape == "rect":
                f = float(op.get("feather", 0.0))
                x_lo = max(0, int(math.floor(min(float(op["x0"]), float(op["x1"])) - f)))
                x_hi = min(self.px_w - 1, int(math.ceil(max(float(op["x0"]), float(op["x1"])) + f)))
                y_lo = max(0, int(math.floor(min(float(op["y0"]), float(op["y1"])) - f)))
                y_hi = min(self.px_h - 1, int(math.ceil(max(float(op["y0"]), float(op["y1"])) + f)))
            elif shape == "ellipse":
                x_lo = max(0, int(math.floor(float(op["cx"]) - float(op["rx"]))))
                x_hi = min(self.px_w - 1, int(math.ceil(float(op["cx"]) + float(op["rx"]))))
                y_lo = max(0, int(math.floor(float(op["cy"]) - float(op["ry"]))))
                y_hi = min(self.px_h - 1, int(math.ceil(float(op["cy"]) + float(op["ry"]))))
            elif shape == "polygon":
                pts = op.get("points", [])
                if pts:
                    x_lo = max(0, int(math.floor(min(float(p[0]) for p in pts))))
                    x_hi = min(self.px_w - 1, int(math.ceil(max(float(p[0]) for p in pts))))
                    y_lo = max(0, int(math.floor(min(float(p[1]) for p in pts))))
                    y_hi = min(self.px_h - 1, int(math.ceil(max(float(p[1]) for p in pts))))

            for py in range(y_lo, y_hi + 1):
                for px in range(x_lo, x_hi + 1):
                    w = _shape_mask_weight(float(px), float(py), op)
                    if w > 0.0 and rng.random() <= density * w:
                        self.plot_dot(px, py, col, alpha)
            return

        if kind == "erase":
            strength = max(0.0, min(1.0, float(op.get("strength", 1.0))))
            if "points" in op and str(op.get("shape", "curve")) == "curve":
                pts = op["points"]
                width = max(0.8, float(op.get("width", 1.8)))
                arc = sum(
                    math.hypot(float(pts[i + 1][0]) - float(pts[i][0]), float(pts[i + 1][1]) - float(pts[i][1]))
                    for i in range(len(pts) - 1)
                )
                steps = max(8, int(arc * 2.0))
                r_int = int(math.ceil(width))
                for s in range(steps + 1):
                    bx, by = _eval_bezier(pts, s / float(steps))
                    cx_i, cy_i = int(round(bx)), int(round(by))
                    for dy in range(-r_int, r_int + 1):
                        for dx in range(-r_int, r_int + 1):
                            if math.hypot(dx, dy) <= width and rng.random() <= strength:
                                self.clear_dot(cx_i + dx, cy_i + dy)
            else:
                for py in range(self.px_h):
                    for px in range(self.px_w):
                        w = _shape_mask_weight(float(px), float(py), op)
                        if w > 0.0 and rng.random() <= strength * w:
                            self.clear_dot(px, py)
            return

        if kind == "tint":
            col = parse_color(op.get("color", "#e0b080"))
            alpha = float(op.get("alpha", 0.25))
            target = str(op.get("target", "fg"))
            for cy in range(self.rows):
                py = cy * 4.0 + 1.5
                for cx in range(self.cols):
                    px = cx * 2.0 + 0.5
                    w = _shape_mask_weight(px, py, op)
                    if w <= 0.0:
                        continue
                    idx = cy * self.cols + cx
                    if target in ("fg", "both") and self.fg[idx] is not None:
                        self.fg[idx] = _blend_rgb(self.fg[idx], col, alpha * w)
                    if target in ("bg", "both") and self.bg[idx] is not None:
                        self.bg[idx] = _blend_rgb(self.bg[idx], col, alpha * w)
            return

        raise ValueError(f"Unknown atelier op {kind!r}")

    def apply_sitting(self, sitting: Dict[str, object]) -> None:
        ops = sitting.get("ops", [])
        if not isinstance(ops, list):
            raise ValueError("Sitting 'ops' must be a list")
        for op in ops:
            self.apply_op(op)

    def coverage_stats(self) -> Dict[str, float]:
        """Return dot count, active cell fraction, and pigment density."""
        dots = sum(m.bit_count() for m in self.mask)
        active_cells = sum(1 for m in self.mask if m != 0)
        total_dots = self.px_w * self.px_h
        total_cells = self.cols * self.rows
        return {
            "dots": float(dots),
            "total_dots": float(total_dots),
            "dot_pct": 100.0 * dots / float(max(1, total_dots)),
            "cell_pct": 100.0 * active_cells / float(max(1, total_cells)),
        }

    def render_ansi(
        self,
        title: str = "",
        subtitle: str = "",
        use_color: bool = True,
        frame: bool = True,
    ) -> str:
        """Render canvas as 24-bit true-color ANSI Unicode Braille with run-length coalescing."""
        lines: List[str] = []
        if title:
            hdr = f"{title}" + (f"  —  {subtitle}" if subtitle else "")
            lines.append(hdr)
        if frame:
            lines.append("┌" + "─" * self.cols + "┐")

        for cy in range(self.rows):
            row_chunks: List[str] = []
            prev_style: Optional[Tuple[Optional[Tuple[int, int, int]], Optional[Tuple[int, int, int]]]] = None
            base_idx = cy * self.cols
            for cx in range(self.cols):
                idx = base_idx + cx
                m = self.mask[idx]
                ch = chr(0x2800 | m) if m else " "
                if use_color:
                    fg_i = _rgb_int(self.fg[idx]) if (m and self.fg[idx] is not None) else None
                    bg_i = _rgb_int(self.bg[idx]) if self.bg[idx] is not None else None
                    style = (fg_i, bg_i)
                    if style != prev_style:
                        codes: List[str] = []
                        if fg_i is not None:
                            codes.append(f"38;2;{fg_i[0]};{fg_i[1]};{fg_i[2]}")
                        if bg_i is not None:
                            codes.append(f"48;2;{bg_i[0]};{bg_i[1]};{bg_i[2]}")
                        if codes:
                            row_chunks.append("\x1b[" + ";".join(codes) + "m")
                        else:
                            row_chunks.append("\x1b[0m")
                        prev_style = style
                row_chunks.append(ch)
            row_body = "".join(row_chunks) + ("\x1b[0m" if use_color else "")
            lines.append(f"│{row_body}│" if frame else row_body)

        if frame:
            lines.append("└" + "─" * self.cols + "┘")
        return "\n".join(lines)

    def render_html_pre_rows(self) -> str:
        """Render canvas rows as lightweight inline-styled HTML spans (for gallery.html)."""
        out_lines: List[str] = []
        for cy in range(self.rows):
            spans: List[str] = []
            prev_style: Optional[Tuple[Optional[Tuple[int, int, int]], Optional[Tuple[int, int, int]]]] = None
            run_chars: List[str] = []

            def flush() -> None:
                if not run_chars:
                    return
                txt = html_lib.escape("".join(run_chars))
                fg_i, bg_i = prev_style if prev_style else (None, None)
                css: List[str] = []
                if fg_i is not None:
                    css.append(f"color:rgb({fg_i[0]},{fg_i[1]},{fg_i[2]})")
                if bg_i is not None:
                    css.append(f"background:rgb({bg_i[0]},{bg_i[1]},{bg_i[2]})")
                if css:
                    spans.append(f'<span style="{";".join(css)}">{txt}</span>')
                else:
                    spans.append(txt)
                run_chars.clear()

            base_idx = cy * self.cols
            for cx in range(self.cols):
                idx = base_idx + cx
                m = self.mask[idx]
                ch = chr(0x2800 | m) if m else " "
                fg_i = _rgb_int(self.fg[idx]) if (m and self.fg[idx] is not None) else None
                bg_i = _rgb_int(self.bg[idx]) if self.bg[idx] is not None else None
                style = (fg_i, bg_i)
                if style != prev_style:
                    flush()
                    prev_style = style
                run_chars.append(ch)
            flush()
            out_lines.append("".join(spans))
        return "\n".join(out_lines)


# =============================================================================
# PAINTING DIRECTORY MANAGEMENT & GALLERY ARTIFACTS
# =============================================================================

def load_painting(painting_dir: str) -> Tuple[Dict[str, object], List[Dict[str, object]]]:
    """Load painting.json metadata and all ordered sitting_*.json files."""
    meta_path = os.path.join(painting_dir, "painting.json")
    if not os.path.exists(meta_path):
        raise ValueError(f"No painting.json found in {painting_dir}")
    with open(meta_path, "r", encoding="utf-8") as fh:
        meta = json.load(fh)
    sit_dir = os.path.join(painting_dir, "sittings")
    sittings: List[Dict[str, object]] = []
    if os.path.isdir(sit_dir):
        for fname in sorted(os.listdir(sit_dir)):
            if fname.endswith(".json"):
                with open(os.path.join(sit_dir, fname), "r", encoding="utf-8") as sf:
                    sittings.append(json.load(sf))
    return meta, sittings


def replay_painting(
    meta: Dict[str, object],
    sittings: Sequence[Dict[str, object]],
    up_to: Optional[int] = None,
) -> BrailleCanvas:
    """Deterministically replay sittings 1..up_to onto a fresh fixed-size canvas."""
    canvas = BrailleCanvas(int(meta["cols"]), int(meta["rows"]))
    limit = len(sittings) if up_to is None else max(0, min(len(sittings), up_to))
    for sit in sittings[:limit]:
        canvas.apply_sitting(sit)
    return canvas


def init_painting(
    painting_dir: str,
    title: str,
    cols: int = 96,
    rows: int = 30,
    intent: str = "",
) -> Dict[str, object]:
    """Create a fresh painting directory with fixed canvas dimensions."""
    os.makedirs(os.path.join(painting_dir, "sittings"), exist_ok=True)
    meta: Dict[str, object] = {
        "title": title,
        "cols": cols,
        "rows": rows,
        "px_w": cols * 2,
        "px_h": rows * 4,
        "status": "in_progress",
        "intent": intent,
        "created": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    with open(os.path.join(painting_dir, "painting.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2)
    return meta


def render_gallery_html(meta: Dict[str, object], sittings: Sequence[Dict[str, object]]) -> str:
    """Generate a self-contained dark-gallery HTML preview with interactive sitting slider."""
    frames_html: List[str] = []
    notes_meta: List[Dict[str, object]] = []
    canvas = BrailleCanvas(int(meta["cols"]), int(meta["rows"]))
    for idx, sit in enumerate(sittings, 1):
        canvas.apply_sitting(sit)
        st = canvas.coverage_stats()
        frames_html.append(canvas.render_html_pre_rows())
        notes_meta.append({
            "num": idx,
            "title": str(sit.get("title", f"Sitting {idx}")),
            "date": str(sit.get("date", "")),
            "session": str(sit.get("session", "")),
            "mood": str(sit.get("mood", "")),
            "note": str(sit.get("note", "")),
            "dots": int(st["dots"]),
            "dot_pct": round(st["dot_pct"], 1),
        })

    frames_js = json.dumps(frames_html)
    notes_js = json.dumps(notes_meta)
    title_esc = html_lib.escape(str(meta.get("title", "Untitled")))
    intent_esc = html_lib.escape(str(meta.get("intent", "")))
    status_esc = html_lib.escape(str(meta.get("status", "in_progress")))
    max_s = max(1, len(sittings))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title_esc} — Atelier Gallery</title>
<style>
  body {{
    margin: 0; padding: 22px; background: #0a0c10; color: #dce2ec;
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }}
  .wrap {{ max-width: 1020px; margin: 0 auto; }}
  h1 {{ margin: 0 0 4px; font-size: 18px; font-weight: 600; letter-spacing: 0.04em; }}
  .sub {{ color: #828da0; font-size: 12px; margin-bottom: 14px; }}
  .frame {{
    display: inline-block; padding: 12px 14px; background: #0e1117;
    border: 1px solid #262e3d; border-radius: 8px; overflow-x: auto; max-width: 100%;
  }}
  pre#canvas {{
    margin: 0; font-size: 11px; line-height: 1.12; letter-spacing: 0;
    font-family: "DejaVu Sans Mono", "Noto Sans Mono", ui-monospace, Menlo, monospace;
  }}
  .controls {{
    display: flex; align-items: center; gap: 12px; margin: 14px 0; flex-wrap: wrap;
    font-size: 12px; color: #9ca7ba;
  }}
  input[type=range] {{ width: 220px; accent-color: #d9a05b; }}
  .note-card {{
    background: #12161f; border: 1px solid #252d3c; border-radius: 8px;
    padding: 12px 15px; font-size: 13px; line-height: 1.55; max-width: 760px;
  }}
  .note-head {{ color: #d9a05b; font-size: 12px; margin-bottom: 6px; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>{title_esc}</h1>
  <div class="sub">{meta['cols']}&times;{meta['rows']} cells ({meta['px_w']}&times;{meta['px_h']} Braille dots) &bull; status: {status_esc} &bull; {intent_esc}</div>
  <div class="frame"><pre id="canvas"></pre></div>
  <div class="controls">
    <label>Sitting: <input id="slider" type="range" min="1" max="{max_s}" value="{max_s}"></label>
    <span id="metaLabel"></span>
  </div>
  <div class="note-card">
    <div class="note-head" id="noteHead"></div>
    <div id="noteBody"></div>
  </div>
</div>
<script>
const FRAMES = {frames_js};
const NOTES = {notes_js};
const slider = document.getElementById("slider");
function show(idx) {{
  const i = Math.max(0, Math.min(FRAMES.length - 1, idx));
  document.getElementById("canvas").innerHTML = FRAMES[i] || "";
  const n = NOTES[i];
  if (n) {{
    document.getElementById("metaLabel").textContent = `Sitting ${{n.num}}/${{NOTES.length}} • ${{n.dots}} dots (${{n.dot_pct}}%)`;
    document.getElementById("noteHead").textContent = `Sitting ${{n.num}}: ${{n.title}} (${{n.session || n.date}}) — mood: ${{n.mood}}`;
    document.getElementById("noteBody").textContent = n.note;
  }}
}}
slider.oninput = () => show(parseInt(slider.value, 10) - 1);
show(FRAMES.length - 1);
</script>
</body>
</html>
"""


def rebuild_artifacts(painting_dir: str) -> Tuple[BrailleCanvas, Dict[str, float]]:
    """Replay all sittings and refresh current.ansi, gallery.html, and studio_log.md."""
    meta, sittings = load_painting(painting_dir)
    canvas = replay_painting(meta, sittings)
    stats = canvas.coverage_stats()

    subtitle = f"Sitting {len(sittings)} ({meta.get('status', 'in_progress')}) · {int(stats['dots'])} dots ({stats['dot_pct']:.1f}%)"
    ansi_txt = canvas.render_ansi(title=str(meta["title"]), subtitle=subtitle, use_color=True, frame=True)
    with open(os.path.join(painting_dir, "current.ansi"), "w", encoding="utf-8") as fh:
        fh.write(ansi_txt + "\n")

    html_txt = render_gallery_html(meta, sittings)
    with open(os.path.join(painting_dir, "gallery.html"), "w", encoding="utf-8") as fh:
        fh.write(html_txt)

    log_lines = [
        f"# Studio Log — {meta['title']}",
        "",
        f"- **Canvas:** `{meta['cols']}×{meta['rows']}` terminal cells (`{meta['px_w']}×{meta['px_h']}` Unicode Braille subpixels)",
        f"- **Status:** `{meta.get('status', 'in_progress')}` ({len(sittings)} sitting{'s' if len(sittings) != 1 else ''})",
        f"- **Intent:** {meta.get('intent', '')}",
        f"- **Quick view in terminal:** `cat {painting_dir}/current.ansi`",
        "",
    ]
    c_prog = BrailleCanvas(int(meta["cols"]), int(meta["rows"]))
    for idx, sit in enumerate(sittings, 1):
        c_prog.apply_sitting(sit)
        st = c_prog.coverage_stats()
        log_lines.append(f"## Sitting {idx}: {sit.get('title', 'Untitled')} ({sit.get('session', sit.get('date', ''))})")
        if sit.get("mood"):
            log_lines.append(f"- **Feeling / Mood:** {sit['mood']}")
        log_lines.append(f"- **Canvas Coverage:** {int(st['dots'])} dots ({st['dot_pct']:.1f}% of subpixels, {len(sit.get('ops', []))} brush operations)")
        if sit.get("note"):
            log_lines.append("")
            log_lines.append(str(sit["note"]).strip())
        log_lines.append("")
    with open(os.path.join(painting_dir, "studio_log.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(log_lines))
    return canvas, stats


def add_sitting(painting_dir: str, sitting_data: Dict[str, object]) -> Tuple[int, BrailleCanvas, Dict[str, float]]:
    """Append a new immutable sitting JSON file and refresh gallery artifacts."""
    meta, sittings = load_painting(painting_dir)
    next_num = len(sittings) + 1
    sit = dict(sitting_data)
    sit.setdefault("date", datetime.now().strftime("%Y-%m-%d %H:%M"))
    # Validate ops on a dry replay before writing
    canvas_test = replay_painting(meta, sittings)
    canvas_test.apply_sitting(sit)

    fname = f"sitting_{next_num:02d}.json"
    with open(os.path.join(painting_dir, "sittings", fname), "w", encoding="utf-8") as fh:
        json.dump(sit, fh, indent=2)
    canvas, stats = rebuild_artifacts(painting_dir)
    return next_num, canvas, stats


# =============================================================================
# CLI COMMANDS
# =============================================================================

def cmd_init(args: argparse.Namespace) -> int:
    meta = init_painting(args.dir, title=args.title, cols=args.cols, rows=args.rows, intent=args.intent)
    rebuild_artifacts(args.dir)
    print(f"Initialized canvas '{meta['title']}' ({meta['cols']}x{meta['rows']} = {meta['px_w']}x{meta['px_h']} dots) at {args.dir}")
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    with open(args.sitting_json, "r", encoding="utf-8") as fh:
        sit = json.load(fh)
    num, canvas, stats = add_sitting(args.dir, sit)
    meta, _ = load_painting(args.dir)
    if args.complete:
        meta["status"] = "complete"
        with open(os.path.join(args.dir, "painting.json"), "w", encoding="utf-8") as fh:
            json.dump(meta, fh, indent=2)
        canvas, stats = rebuild_artifacts(args.dir)
    print(
        f"Recorded Sitting {num}: {sit.get('title', 'Untitled')} -> "
        f"{int(stats['dots'])} dots ({stats['dot_pct']:.1f}% coverage)"
    )
    if not args.quiet:
        print(canvas.render_ansi(
            title=str(meta["title"]),
            subtitle=f"Sitting {num} · {int(stats['dots'])} dots ({stats['dot_pct']:.1f}%)",
            use_color=not args.no_color,
        ))
    return 0


def cmd_view(args: argparse.Namespace) -> int:
    meta, sittings = load_painting(args.dir)
    up_to = args.sitting if args.sitting is not None else len(sittings)
    canvas = replay_painting(meta, sittings, up_to=up_to)
    stats = canvas.coverage_stats()
    subtitle = f"Sitting {min(up_to, len(sittings))}/{len(sittings)} ({meta.get('status', 'in_progress')}) · {int(stats['dots'])} dots ({stats['dot_pct']:.1f}%)"
    print(canvas.render_ansi(title=str(meta["title"]), subtitle=subtitle, use_color=not args.no_color))
    if args.notes and sittings and up_to > 0:
        sit = sittings[min(up_to, len(sittings)) - 1]
        print(f"\n[{sit.get('title', 'Sitting')}]  mood: {sit.get('mood', '')}")
        if sit.get("note"):
            print(sit["note"])
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    meta, sittings = load_painting(args.dir)
    c_a = replay_painting(meta, sittings, up_to=args.from_sitting)
    c_b = replay_painting(meta, sittings, up_to=args.to_sitting)
    added_dots = 0
    erased_dots = 0
    recolored_cells = 0
    for i in range(len(c_a.mask)):
        ma, mb = c_a.mask[i], c_b.mask[i]
        added_dots += (mb & ~ma).bit_count()
        erased_dots += (ma & ~mb).bit_count()
        if c_a.fg[i] != c_b.fg[i] or c_a.bg[i] != c_b.bg[i]:
            recolored_cells += 1
    print(
        f"Diff Sitting {args.from_sitting} -> {args.to_sitting} [{meta['title']}]: "
        f"+{added_dots} dots added, -{erased_dots} dots erased, {recolored_cells} cells tinted/updated"
    )
    return 0


def cmd_timelapse(args: argparse.Namespace) -> int:
    meta, sittings = load_painting(args.dir)
    if not sittings:
        print("No sittings recorded yet.")
        return 0
    canvas = BrailleCanvas(int(meta["cols"]), int(meta["rows"]))
    for idx, sit in enumerate(sittings, 1):
        canvas.apply_sitting(sit)
        st = canvas.coverage_stats()
        if args.animate and idx > 1:
            sys.stdout.write("\x1b[H\x1b[2J")
        print(canvas.render_ansi(
            title=str(meta["title"]),
            subtitle=f"Sitting {idx}/{len(sittings)}: {sit.get('title', '')} · {int(st['dots'])} dots ({st['dot_pct']:.1f}%)",
            use_color=not args.no_color,
        ))
        if args.animate and idx < len(sittings):
            time.sleep(max(0.1, args.delay))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="atelier",
        description="Multi-session true-color Unicode Braille painting studio.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize a new fixed-size Braille painting canvas")
    p_init.add_argument("dir", help="Target painting directory")
    p_init.add_argument("--title", required=True, help="Painting title")
    p_init.add_argument("--cols", type=int, default=96, help="Canvas width in terminal cells (default 96)")
    p_init.add_argument("--rows", type=int, default=30, help="Canvas height in terminal cells (default 30)")
    p_init.add_argument("--intent", default="", help="Guiding mood or subject description")
    p_init.set_defaults(func=cmd_init)

    p_app = sub.add_parser("apply", help="Append a sitting JSON layer to an existing painting")
    p_app.add_argument("dir", help="Painting directory")
    p_app.add_argument("sitting_json", help="Path to sitting JSON file")
    p_app.add_argument("--complete", action="store_true", help="Mark painting as finished")
    p_app.add_argument("--quiet", action="store_true", help="Suppress canvas output")
    p_app.add_argument("--no-color", action="store_true", help="Disable ANSI color escapes")
    p_app.set_defaults(func=cmd_apply)

    p_view = sub.add_parser("view", help="View the painting (latest or a specific sitting)")
    p_view.add_argument("dir", help="Painting directory")
    p_view.add_argument("--sitting", type=int, default=None, help="Replay only through sitting N")
    p_view.add_argument("--notes", action="store_true", help="Also print the sitting's artist note")
    p_view.add_argument("--no-color", action="store_true", help="Disable ANSI color escapes")
    p_view.set_defaults(func=cmd_view)

    p_diff = sub.add_parser("diff", help="Summarize dots added/erased and cells updated between two sittings")
    p_diff.add_argument("dir", help="Painting directory")
    p_diff.add_argument("from_sitting", type=int, help="Starting sitting number (0 = blank canvas)")
    p_diff.add_argument("to_sitting", type=int, help="Ending sitting number")
    p_diff.set_defaults(func=cmd_diff)

    p_tl = sub.add_parser("timelapse", help="Replay every sitting in order")
    p_tl.add_argument("dir", help="Painting directory")
    p_tl.add_argument("--animate", action="store_true", help="Clear screen between sittings")
    p_tl.add_argument("--delay", type=float, default=1.2, help="Seconds per frame when animating")
    p_tl.add_argument("--no-color", action="store_true", help="Disable ANSI color escapes")
    p_tl.set_defaults(func=cmd_timelapse)

    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
