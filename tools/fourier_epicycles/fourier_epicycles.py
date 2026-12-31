#!/usr/bin/env python3
"""
fourier_epicycles.py — Pure-Python DFT Complex Phasor & Epicycle Drawing Studio

Zero-dependency computational geometry & Fourier analysis workbench that
decomposes built-in mathematical/silhouette contours, custom SVG paths, or
CSV/JSON polylines into ranked rotating complex epicycles:

    z(t) = sum_k c_k * exp(2 * pi * i * k * t)

Features:
- 12 curated presets (heart, star, square, pi, note, trefoil, butterfly, gear,
  bird, cat, wave, spiral)
- Zero-dependency SVG path/shape loader (M, L, H, V, C, S, Q, T, A, Z, polygon,
  polyline, circle, ellipse, rect) & CSV/JSON point loaders
- Arc-length uniform contour resampling + Cooley-Tukey Radix-2 FFT (with exact
  arbitrary-N DFT fallback) & Parseval energy verification
- 24-bit true-color 2x4 Unicode Braille terminal renderer (static, --animate,
  progression strips, gallery contact sheets, side-by-side compare)
- Archival standalone vector SVG plates (4 themes: dark, parchment, light,
  blueprint) with circles, phasor chain, target ghost, and harmonic spectrum
- Oscilloscope XY stereo 16-bit .wav synthesis (L=Re(z), R=Im(z)) with static
  chord or K=1..N harmonic crystallization sweep
- Composable --csv / --csv-path telemetry streams for braille-scope & sonify
"""

from __future__ import annotations

import argparse
import cmath
import csv
import json
import math
import os
import re
import struct
import sys
import time
import wave
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

__version__ = "1.0.0"

TWO_PI = 2.0 * math.pi


# =============================================================================
# Data Structures
# =============================================================================


@dataclass(frozen=True)
class Epicycle:
    """One rotating complex phasor c_k * exp(2*pi*i*k*t)."""

    freq: int
    coeff: complex
    amp: float
    phase: float
    energy: float


@dataclass(frozen=True)
class PresetSpec:
    """Metadata and generator for a curated closed 2D contour."""

    name: str
    category: str
    summary: str
    default_k: int
    default_phase: float
    symmetry: str


@dataclass
class AnalysisSummary:
    """Exact Parseval, error, chirality, and milestone statistics."""

    name: str
    n_samples: int
    k_used: int
    sort_mode: str
    time_energy: float
    freq_energy: float
    parseval_rel_err: float
    captured_energy_frac: float
    rms_err: float
    parseval_rms_err: float
    max_err: float
    ccw_energy_frac: float
    cw_energy_frac: float
    dc_energy_frac: float
    k90: int
    k95: int
    k99: int
    k999: int


# =============================================================================
# Color Palettes & ANSI / SVG Themes
# =============================================================================

RGB = Tuple[int, int, int]

THEMES: Dict[str, Dict[str, RGB]] = {
    "neon": {
        "bg": (12, 16, 26),
        "grid": (34, 42, 60),
        "ghost": (62, 74, 98),
        "circle": (58, 124, 165),
        "arm": (244, 196, 78),
        "joint": (255, 224, 130),
        "trail_dim": (42, 130, 175),
        "trail_mid": (82, 224, 240),
        "trail_hot": (255, 248, 220),
        "tip": (255, 110, 160),
        "accent": (110, 232, 255),
        "accent2": (255, 168, 92),
        "text": (228, 236, 248),
        "muted": (132, 146, 172),
    },
    "amber": {
        "bg": (18, 14, 10),
        "grid": (52, 40, 28),
        "ghost": (86, 66, 46),
        "circle": (148, 98, 42),
        "arm": (255, 198, 92),
        "joint": (255, 234, 168),
        "trail_dim": (150, 74, 28),
        "trail_mid": (245, 162, 54),
        "trail_hot": (255, 242, 204),
        "tip": (255, 92, 64),
        "accent": (255, 184, 76),
        "accent2": (235, 112, 72),
        "text": (246, 232, 208),
        "muted": (162, 136, 106),
    },
    "ocean": {
        "bg": (10, 20, 28),
        "grid": (26, 50, 66),
        "ghost": (50, 82, 104),
        "circle": (52, 138, 152),
        "arm": (134, 232, 198),
        "joint": (212, 255, 238),
        "trail_dim": (28, 118, 148),
        "trail_mid": (74, 212, 202),
        "trail_hot": (228, 255, 250),
        "tip": (255, 188, 96),
        "accent": (90, 224, 212),
        "accent2": (255, 186, 104),
        "text": (222, 244, 248),
        "muted": (120, 158, 170),
    },
    "emerald": {
        "bg": (10, 18, 14),
        "grid": (28, 48, 36),
        "ghost": (56, 86, 66),
        "circle": (64, 146, 98),
        "arm": (226, 242, 110),
        "joint": (248, 255, 190),
        "trail_dim": (36, 128, 76),
        "trail_mid": (92, 230, 142),
        "trail_hot": (236, 255, 238),
        "tip": (255, 140, 105),
        "accent": (110, 238, 156),
        "accent2": (236, 226, 110),
        "text": (224, 246, 230),
        "muted": (126, 158, 136),
    },
    "blueprint": {
        "bg": (13, 43, 86),
        "grid": (34, 78, 138),
        "ghost": (74, 126, 190),
        "circle": (114, 178, 238),
        "arm": (255, 232, 142),
        "joint": (255, 252, 220),
        "trail_dim": (132, 194, 246),
        "trail_mid": (212, 238, 255),
        "trail_hot": (255, 255, 255),
        "tip": (255, 148, 112),
        "accent": (210, 238, 255),
        "accent2": (255, 220, 122),
        "text": (242, 248, 255),
        "muted": (162, 198, 236),
    },
}

SVG_THEMES: Dict[str, Dict[str, str]] = {
    "dark": {
        "bg": "#0b101b",
        "panel": "#11192a",
        "border": "#24324d",
        "grid": "#1e2b42",
        "ghost": "#475878",
        "circle": "#3e89b8",
        "arm": "#f5c451",
        "joint": "#ffe799",
        "curve": "#5be3f5",
        "curve_glow": "#2aa6c9",
        "tip": "#ff6e9c",
        "text": "#e6eef9",
        "muted": "#8a9bb8",
        "pos": "#5be3f5",
        "neg": "#ff9e64",
    },
    "parchment": {
        "bg": "#f5efe1",
        "panel": "#fbf7ec",
        "border": "#cfc3a9",
        "grid": "#e3d9c3",
        "ghost": "#b5a88d",
        "circle": "#6c8499",
        "arm": "#b85c28",
        "joint": "#8c3b14",
        "curve": "#1e3a5f",
        "curve_glow": "#4a6c94",
        "tip": "#c23b3b",
        "text": "#231f1a",
        "muted": "#6e6454",
        "pos": "#1e3a5f",
        "neg": "#b85c28",
    },
    "light": {
        "bg": "#ffffff",
        "panel": "#f8fafc",
        "border": "#cbd5e1",
        "grid": "#e2e8f0",
        "ghost": "#94a3b8",
        "circle": "#3b82f6",
        "arm": "#d97706",
        "joint": "#b45309",
        "curve": "#0f172a",
        "curve_glow": "#334155",
        "tip": "#e11d48",
        "text": "#0f172a",
        "muted": "#64748b",
        "pos": "#2563eb",
        "neg": "#ea580c",
    },
    "blueprint": {
        "bg": "#0d2b56",
        "panel": "#103569",
        "border": "#2d60a6",
        "grid": "#1e4b8a",
        "ghost": "#5d92d1",
        "circle": "#7cb9f2",
        "arm": "#ffe28a",
        "joint": "#fff9d6",
        "curve": "#ffffff",
        "curve_glow": "#9cd0ff",
        "tip": "#ff8d6b",
        "text": "#f0f7ff",
        "muted": "#9ec2eb",
        "pos": "#d4ecff",
        "neg": "#ffd97d",
    },
}


def lerp_rgb(c0: RGB, c1: RGB, t: float) -> RGB:
    t = max(0.0, min(1.0, t))
    return (
        int(round(c0[0] + (c1[0] - c0[0]) * t)),
        int(round(c0[1] + (c1[1] - c0[1]) * t)),
        int(round(c0[2] + (c1[2] - c0[2]) * t)),
    )


def ansi_fg(rgb: RGB, use_color: bool = True) -> str:
    if not use_color:
        return ""
    return f"\x1b[38;2;{rgb[0]};{rgb[1]};{rgb[2]}m"


def ansi_reset(use_color: bool = True) -> str:
    return "\x1b[0m" if use_color else ""


# =============================================================================
# Geometry Helpers & Curated Contours
# =============================================================================


def _catmull_rom_closed(
    ctrl: Sequence[Tuple[float, float]], samples_per_seg: int = 16
) -> List[Tuple[float, float]]:
    """Evaluate a smooth closed centripetal-ish Catmull-Rom spline."""
    m = len(ctrl)
    if m < 3:
        return list(ctrl)
    pts: List[Tuple[float, float]] = []
    for i in range(m):
        p0 = ctrl[(i - 1) % m]
        p1 = ctrl[i]
        p2 = ctrl[(i + 1) % m]
        p3 = ctrl[(i + 2) % m]
        for s in range(samples_per_seg):
            t = s / samples_per_seg
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (
                (2.0 * p1[0])
                + (-p0[0] + p2[0]) * t
                + (2.0 * p0[0] - 5.0 * p1[0] + 4.0 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3.0 * p1[0] - 3.0 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                (2.0 * p1[1])
                + (-p0[1] + p2[1]) * t
                + (2.0 * p0[1] - 5.0 * p1[1] + 4.0 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3.0 * p1[1] - 3.0 * p2[1] + p3[1]) * t3
            )
            pts.append((x, y))
    return pts


def _preset_heart() -> List[Tuple[float, float]]:
    pts = []
    n = 512
    for i in range(n):
        # Reverse parameter direction so contour is traversed CCW
        t = -TWO_PI * i / n
        s = math.sin(t)
        x = 16.0 * s * s * s
        y = (
            13.0 * math.cos(t)
            - 5.0 * math.cos(2.0 * t)
            - 2.0 * math.cos(3.0 * t)
            - math.cos(4.0 * t)
        )
        pts.append((x, y))
    return pts


def _preset_star() -> List[Tuple[float, float]]:
    pts = []
    r_outer = 1.0
    r_inner = 0.38196601125  # golden pentagram inner radius
    for i in range(10):
        ang = math.pi / 2.0 + i * (math.pi / 5.0)
        r = r_outer if i % 2 == 0 else r_inner
        pts.append((r * math.cos(ang), r * math.sin(ang)))
    return pts


def _preset_square() -> List[Tuple[float, float]]:
    # Classic unit square, CCW orientation -> exact k == 1 (mod 4) spectrum
    return [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)]


def _preset_pi() -> List[Tuple[float, float]]:
    # Crisp calligraphic mathematical Pi symbol silhouette (CCW closed loop)
    ctrl = [
        # Top-left hooked crossbar
        (-0.98, 0.42),
        (-0.90, 0.64),
        (-0.68, 0.76),
        (-0.20, 0.78),
        (0.42, 0.78),
        (0.92, 0.78),
        (0.96, 0.60),
        (0.86, 0.50),
        (0.46, 0.50),
        # Right leg going down with gentle inward curve and right hook
        (0.42, 0.14),
        (0.42, -0.34),
        (0.50, -0.60),
        (0.68, -0.62),
        (0.80, -0.52),
        (0.88, -0.62),
        (0.76, -0.82),
        (0.48, -0.88),
        (0.24, -0.74),
        (0.16, -0.36),
        (0.18, 0.24),
        (0.20, 0.50),
        (0.08, 0.50),
        # Underside of crossbar between legs
        (-0.08, 0.50),
        (-0.20, 0.50),
        # Left leg sweeping down and flaring left
        (-0.24, 0.22),
        (-0.34, -0.38),
        (-0.48, -0.74),
        (-0.68, -0.88),
        (-0.84, -0.80),
        (-0.80, -0.62),
        (-0.62, -0.38),
        (-0.50, 0.04),
        (-0.46, 0.50),
        # Underside of left overhang
        (-0.74, 0.48),
        (-0.88, 0.34),
    ]
    # Reverse to ensure CCW orientation
    return _catmull_rom_closed(list(reversed(ctrl)), samples_per_seg=10)


def _preset_note() -> List[Tuple[float, float]]:
    # Musical eighth note silhouette (oval notehead, tall stem, sweeping flag)
    ctrl = [
        # Bottom-left of tilted oval notehead
        (-0.68, -0.68),
        (-0.42, -0.88),
        (-0.04, -0.84),
        (0.16, -0.60),
        # Right side of stem ascending
        (0.18, -0.10),
        (0.18, 0.36),
        # Under-curve of flowing flag sweeping out & down
        (0.44, 0.24),
        (0.64, -0.02),
        (0.62, -0.32),
        (0.76, -0.14),
        (0.84, 0.18),
        (0.72, 0.50),
        (0.42, 0.72),
        (0.16, 0.92),
        # Top cap of stem
        (0.00, 0.94),
        # Left side of stem descending to top of notehead
        (0.00, 0.30),
        (0.00, -0.34),
        # Top-left arch of notehead
        (-0.24, -0.32),
        (-0.58, -0.44),
    ]
    return _catmull_rom_closed(ctrl, samples_per_seg=12)


def _preset_trefoil() -> List[Tuple[float, float]]:
    # Planar projection of a 3-lobed trefoil knot
    pts = []
    n = 512
    for i in range(n):
        t = TWO_PI * i / n
        x = math.sin(t) + 2.0 * math.sin(2.0 * t)
        y = math.cos(t) - 2.0 * math.cos(2.0 * t)
        pts.append((x, y))
    return pts


def _preset_butterfly() -> List[Tuple[float, float]]:
    # Symmetric 2*pi-periodic butterfly curve (inspired by Temple Fay, oriented upright)
    pts = []
    n = 512
    for i in range(n):
        t = TWO_PI * i / n
        r = (
            math.exp(math.sin(t))
            - 2.0 * math.cos(4.0 * t)
            + (math.sin((2.0 * t - math.pi) / 2.0) ** 5) * 0.35
        )
        # Rotate +pi/2 so large upper wings open upward symmetrically across y-axis
        x = r * math.cos(t)
        y = r * math.sin(t)
        pts.append((x, y))
    return pts


def _preset_gear() -> List[Tuple[float, float]]:
    # 8-tooth involute-like mechanical gear (exact C_8 symmetry -> k == 1 mod 8)
    pts = []
    teeth = 8
    r_root = 0.72
    r_tip = 1.00
    step = TWO_PI / teeth
    for i in range(teeth):
        base = i * step
        angles_radii = [
            (base + 0.00 * step, r_root),
            (base + 0.16 * step, r_root),
            (base + 0.24 * step, r_tip),
            (base + 0.50 * step, r_tip),
            (base + 0.58 * step, r_root),
            (base + 0.84 * step, r_root),
        ]
        for ang, r in angles_radii:
            pts.append((r * math.cos(ang), r * math.sin(ang)))
    return pts


def _preset_bird() -> List[Tuple[float, float]]:
    # Soaring seabird / albatross silhouette in mid-glide
    ctrl = [
        # Beak & head facing right
        (0.96, 0.06),
        (0.76, 0.14),
        (0.56, 0.18),
        # Upper-right sweeping wing leading edge
        (0.32, 0.42),
        (0.06, 0.76),
        (-0.24, 0.94),
        (-0.18, 0.64),
        (-0.16, 0.34),
        # Back & forked tail
        (-0.46, 0.16),
        (-0.88, 0.22),
        (-0.68, 0.04),
        (-0.92, -0.14),
        (-0.48, -0.06),
        # Lower swept wing trailing & leading edges
        (-0.24, -0.34),
        (-0.34, -0.84),
        (-0.08, -0.62),
        (0.18, -0.26),
        # Chest & throat back to beak
        (0.54, -0.08),
        (0.78, -0.02),
    ]
    return _catmull_rom_closed(ctrl, samples_per_seg=12)


def _preset_cat() -> List[Tuple[float, float]]:
    # Seated cat silhouette with pointed ears and curled tail
    ctrl = [
        # Flat sitting base & front paws (left-to-right along bottom -> CCW)
        (-0.56, -0.86),
        (0.28, -0.86),
        # Tail sweeping right and curling upward
        (0.66, -0.82),
        (0.90, -0.58),
        (0.88, -0.22),
        (0.70, -0.08),
        (0.62, -0.24),
        (0.72, -0.44),
        (0.62, -0.64),
        (0.36, -0.64),
        # Curved back ascending to right shoulder & neck
        (0.38, -0.24),
        (0.28, 0.18),
        (0.18, 0.44),
        # Right ear
        (0.28, 0.78),
        (0.20, 0.94),
        (0.04, 0.74),
        # Crown between ears
        (-0.14, 0.74),
        # Left ear
        (-0.30, 0.94),
        (-0.38, 0.76),
        # Left cheek & muzzle facing left
        (-0.44, 0.54),
        (-0.54, 0.42),
        (-0.42, 0.28),
        # Chest & front leg down to paws
        (-0.36, -0.06),
        (-0.44, -0.48),
        (-0.58, -0.72),
    ]
    return _catmull_rom_closed(ctrl, samples_per_seg=10)


def _preset_wave() -> List[Tuple[float, float]]:
    # Hokusai-style curling ocean wave crest silhouette
    ctrl = [
        # Flat trough base left -> right
        (-0.98, -0.64),
        (0.96, -0.64),
        # Back slope sweeping up to high crest
        (0.78, -0.34),
        (0.46, 0.12),
        (0.12, 0.56),
        (-0.24, 0.76),
        (-0.62, 0.66),
        # Curling lip & foam hook
        (-0.82, 0.36),
        (-0.68, 0.08),
        (-0.44, 0.16),
        (-0.48, 0.32),
        (-0.32, 0.42),
        (-0.10, 0.32),
        # Hollow inner barrel curve sweeping back down
        (0.08, 0.02),
        (0.04, -0.30),
        (-0.34, -0.42),
        (-0.74, -0.40),
    ]
    return _catmull_rom_closed(ctrl, samples_per_seg=12)


def _preset_spiral() -> List[Tuple[float, float]]:
    # Closed double-back Archimedean spiral ribbon (outward + offset inward return)
    pts = []
    turns = 2.25
    n_half = 220
    r_min = 0.12
    r_max = 0.96
    ribbon = 0.075
    # Outward pass
    for i in range(n_half + 1):
        u = i / n_half
        ang = turns * TWO_PI * u
        r = r_min + (r_max - r_min) * u + ribbon
        pts.append((r * math.cos(ang), r * math.sin(ang)))
    # Outer rounded cap
    ang_end = turns * TWO_PI
    cx = (r_max) * math.cos(ang_end)
    cy = (r_max) * math.sin(ang_end)
    for j in range(1, 8):
        phi = ang_end + math.pi * j / 8.0
        pts.append((cx + ribbon * math.cos(phi), cy + ribbon * math.sin(phi)))
    # Return pass (inner track)
    for i in range(n_half, -1, -1):
        u = i / n_half
        ang = turns * TWO_PI * u
        r = max(0.03, r_min + (r_max - r_min) * u - ribbon)
        pts.append((r * math.cos(ang), r * math.sin(ang)))
    # Inner rounded cap
    for j in range(1, 8):
        phi = math.pi + math.pi * j / 8.0
        pts.append((r_min + ribbon * math.cos(phi), ribbon * math.sin(phi)))
    return pts


PRESETS: Dict[str, PresetSpec] = {
    "heart": PresetSpec(
        name="heart",
        category="parametric",
        summary="Smooth algebraic parametric heart contour",
        default_k=12,
        default_phase=0.18,
        symmetry="Bilateral (y-axis)",
    ),
    "star": PresetSpec(
        name="star",
        category="polygon",
        summary="Golden-ratio 5-pointed star (sharp corners, C5 harmonics)",
        default_k=16,
        default_phase=0.12,
        symmetry="C5 cyclic (k == 1 mod 5)",
    ),
    "square": PresetSpec(
        name="square",
        category="polygon",
        summary="Unit square benchmark (exact C4 symmetry, |c_k| ~ 1/k^2)",
        default_k=12,
        default_phase=0.15,
        symmetry="C4 cyclic (k == 1 mod 4)",
    ),
    "pi": PresetSpec(
        name="pi",
        category="glyph",
        summary="Calligraphic mathematical pi symbol outline",
        default_k=32,
        default_phase=0.22,
        symmetry="Asymmetric glyph",
    ),
    "note": PresetSpec(
        name="note",
        category="glyph",
        summary="Musical eighth-note silhouette with flowing flag",
        default_k=28,
        default_phase=0.28,
        symmetry="Asymmetric glyph",
    ),
    "trefoil": PresetSpec(
        name="trefoil",
        category="parametric",
        summary="3-lobed planar trefoil knot curve (C3 symmetry)",
        default_k=12,
        default_phase=0.20,
        symmetry="C3 cyclic (k == -1 mod 3)",
    ),
    "butterfly": PresetSpec(
        name="butterfly",
        category="parametric",
        summary="Transcendental polar butterfly wings",
        default_k=24,
        default_phase=0.15,
        symmetry="Bilateral wings",
    ),
    "gear": PresetSpec(
        name="gear",
        category="polygon",
        summary="8-tooth involute mechanical gear (C8 harmonics)",
        default_k=24,
        default_phase=0.10,
        symmetry="C8 cyclic (k == 1 mod 8)",
    ),
    "bird": PresetSpec(
        name="bird",
        category="silhouette",
        summary="Soaring seabird silhouette with swept wings & forked tail",
        default_k=32,
        default_phase=0.24,
        symmetry="Asymmetric silhouette",
    ),
    "cat": PresetSpec(
        name="cat",
        category="silhouette",
        summary="Seated cat silhouette with pointed ears & curled tail",
        default_k=36,
        default_phase=0.30,
        symmetry="Asymmetric silhouette",
    ),
    "wave": PresetSpec(
        name="wave",
        category="silhouette",
        summary="Curling ocean wave crest with hollow barrel lip",
        default_k=28,
        default_phase=0.22,
        symmetry="Asymmetric silhouette",
    ),
    "spiral": PresetSpec(
        name="spiral",
        category="curve",
        summary="Closed double-back Archimedean spiral ribbon",
        default_k=48,
        default_phase=0.35,
        symmetry="Wound ribbon (broadband)",
    ),
}

PRESET_GENERATORS = {
    "heart": _preset_heart,
    "star": _preset_star,
    "square": _preset_square,
    "pi": _preset_pi,
    "note": _preset_note,
    "trefoil": _preset_trefoil,
    "butterfly": _preset_butterfly,
    "gear": _preset_gear,
    "bird": _preset_bird,
    "cat": _preset_cat,
    "wave": _preset_wave,
    "spiral": _preset_spiral,
}


# =============================================================================
# Zero-Dependency SVG Path & CSV/JSON Contour Loaders
# =============================================================================

_SVG_TOKEN_RE = re.compile(
    r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?"
)


def _sample_cubic(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    p3: Tuple[float, float],
    steps: int = 16,
) -> List[Tuple[float, float]]:
    out = []
    for i in range(1, steps + 1):
        t = i / steps
        u = 1.0 - t
        x = (
            u * u * u * p0[0]
            + 3.0 * u * u * t * p1[0]
            + 3.0 * u * t * t * p2[0]
            + t * t * t * p3[0]
        )
        y = (
            u * u * u * p0[1]
            + 3.0 * u * u * t * p1[1]
            + 3.0 * u * t * t * p2[1]
            + t * t * t * p3[1]
        )
        out.append((x, y))
    return out


def _sample_quad(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    steps: int = 12,
) -> List[Tuple[float, float]]:
    out = []
    for i in range(1, steps + 1):
        t = i / steps
        u = 1.0 - t
        x = u * u * p0[0] + 2.0 * u * t * p1[0] + t * t * p2[0]
        y = u * u * p0[1] + 2.0 * u * t * p1[1] + t * t * p2[1]
        out.append((x, y))
    return out


def _sample_svg_arc(
    p0: Tuple[float, float],
    rx: float,
    ry: float,
    phi_deg: float,
    large_arc: int,
    sweep: int,
    p1: Tuple[float, float],
    steps: int = 20,
) -> List[Tuple[float, float]]:
    """W3C SVG 1.1 Annex F.6.5 endpoint-to-center elliptical arc sampling."""
    x1, y1 = p0
    x2, y2 = p1
    if math.hypot(x2 - x1, y2 - y1) < 1e-12:
        return []
    rx = abs(rx)
    ry = abs(ry)
    if rx < 1e-12 or ry < 1e-12:
        return [p1]

    phi = math.radians(phi_deg % 360.0)
    cos_p = math.cos(phi)
    sin_p = math.sin(phi)

    dx2 = 0.5 * (x1 - x2)
    dy2 = 0.5 * (y1 - y2)
    x1p = cos_p * dx2 + sin_p * dy2
    y1p = -sin_p * dx2 + cos_p * dy2

    # Ensure radii are large enough
    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1.0:
        scale = math.sqrt(lam)
        rx *= scale
        ry *= scale

    num = max(
        0.0, rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    )
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = math.sqrt(num / den) if den > 1e-15 else 0.0
    if bool(large_arc) == bool(sweep):
        coef = -coef

    cxp = coef * (rx * y1p / ry)
    cyp = coef * (-ry * x1p / rx)

    cx = cos_p * cxp - sin_p * cyp + 0.5 * (x1 + x2)
    cy = sin_p * cxp + cos_p * cyp + 0.5 * (y1 + y2)

    def _angle(ux: float, uy: float, vx: float, vy: float) -> float:
        dot = ux * vx + uy * vy
        mag = math.hypot(ux, uy) * math.hypot(vx, vy)
        cos_a = max(-1.0, min(1.0, dot / max(mag, 1e-15)))
        ang = math.acos(cos_a)
        if ux * vy - uy * vx < 0.0:
            ang = -ang
        return ang

    ux, uy = (x1p - cxp) / rx, (y1p - cyp) / ry
    vx, vy = (-x1p - cxp) / rx, (-y1p - cyp) / ry
    theta1 = _angle(1.0, 0.0, ux, uy)
    dtheta = _angle(ux, uy, vx, vy)
    if not sweep and dtheta > 0.0:
        dtheta -= TWO_PI
    elif sweep and dtheta < 0.0:
        dtheta += TWO_PI

    out = []
    for i in range(1, steps + 1):
        th = theta1 + dtheta * (i / steps)
        ct = math.cos(th)
        st = math.sin(th)
        x = cos_p * rx * ct - sin_p * ry * st + cx
        y = sin_p * rx * ct + cos_p * ry * st + cy
        out.append((x, y))
    return out


def parse_svg_path_d(d_str: str) -> List[List[Tuple[float, float]]]:
    """Parse an SVG path 'd' attribute into a list of sampled subpaths."""
    tokens = _SVG_TOKEN_RE.findall(d_str)
    subpaths: List[List[Tuple[float, float]]] = []
    cur_sub: List[Tuple[float, float]] = []
    idx = 0
    cmd = ""
    cx, cy = 0.0, 0.0
    sx, sy = 0.0, 0.0
    last_ctrl: Optional[Tuple[float, float]] = None
    last_cmd = ""

    def _is_num(i: int) -> bool:
        return i < len(tokens) and not tokens[i].isalpha()

    def _next_f() -> float:
        nonlocal idx
        val = float(tokens[idx])
        idx += 1
        return val

    while idx < len(tokens):
        if tokens[idx].isalpha():
            cmd = tokens[idx]
            idx += 1
        elif not cmd:
            break

        if cmd in ("M", "m"):
            first = True
            while _is_num(idx):
                x = _next_f()
                y = _next_f()
                if cmd == "m" and (not first or cur_sub or subpaths):
                    x += cx
                    y += cy
                elif cmd == "m" and first and not cur_sub and not subpaths:
                    # Relative initial 'm' starts from (0, 0)
                    pass
                cx, cy = x, y
                if first:
                    if cur_sub:
                        subpaths.append(cur_sub)
                    cur_sub = [(cx, cy)]
                    sx, sy = cx, cy
                    first = False
                else:
                    cur_sub.append((cx, cy))
                last_ctrl = None
                last_cmd = "L" if cmd == "M" else "l"
            cmd = "L" if cmd == "M" else "l"
        elif cmd in ("L", "l"):
            while _is_num(idx):
                x, y = _next_f(), _next_f()
                if cmd == "l":
                    x += cx
                    y += cy
                cx, cy = x, y
                cur_sub.append((cx, cy))
            last_ctrl = None
            last_cmd = cmd
        elif cmd in ("H", "h"):
            while _is_num(idx):
                x = _next_f()
                cx = cx + x if cmd == "h" else x
                cur_sub.append((cx, cy))
            last_ctrl = None
            last_cmd = cmd
        elif cmd in ("V", "v"):
            while _is_num(idx):
                y = _next_f()
                cy = cy + y if cmd == "v" else y
                cur_sub.append((cx, cy))
            last_ctrl = None
            last_cmd = cmd
        elif cmd in ("C", "c"):
            while _is_num(idx):
                x1, y1 = _next_f(), _next_f()
                x2, y2 = _next_f(), _next_f()
                x, y = _next_f(), _next_f()
                if cmd == "c":
                    x1 += cx
                    y1 += cy
                    x2 += cx
                    y2 += cy
                    x += cx
                    y += cy
                cur_sub.extend(
                    _sample_cubic((cx, cy), (x1, y1), (x2, y2), (x, y))
                )
                last_ctrl = (x2, y2)
                cx, cy = x, y
            last_cmd = cmd
        elif cmd in ("S", "s"):
            while _is_num(idx):
                if last_cmd in ("C", "c", "S", "s") and last_ctrl is not None:
                    x1 = 2.0 * cx - last_ctrl[0]
                    y1 = 2.0 * cy - last_ctrl[1]
                else:
                    x1, y1 = cx, cy
                x2, y2 = _next_f(), _next_f()
                x, y = _next_f(), _next_f()
                if cmd == "s":
                    x2 += cx
                    y2 += cy
                    x += cx
                    y += cy
                cur_sub.extend(
                    _sample_cubic((cx, cy), (x1, y1), (x2, y2), (x, y))
                )
                last_ctrl = (x2, y2)
                cx, cy = x, y
            last_cmd = cmd
        elif cmd in ("Q", "q"):
            while _is_num(idx):
                x1, y1 = _next_f(), _next_f()
                x, y = _next_f(), _next_f()
                if cmd == "q":
                    x1 += cx
                    y1 += cy
                    x += cx
                    y += cy
                cur_sub.extend(_sample_quad((cx, cy), (x1, y1), (x, y)))
                last_ctrl = (x1, y1)
                cx, cy = x, y
            last_cmd = cmd
        elif cmd in ("T", "t"):
            while _is_num(idx):
                if last_cmd in ("Q", "q", "T", "t") and last_ctrl is not None:
                    x1 = 2.0 * cx - last_ctrl[0]
                    y1 = 2.0 * cy - last_ctrl[1]
                else:
                    x1, y1 = cx, cy
                x, y = _next_f(), _next_f()
                if cmd == "t":
                    x += cx
                    y += cy
                cur_sub.extend(_sample_quad((cx, cy), (x1, y1), (x, y)))
                last_ctrl = (x1, y1)
                cx, cy = x, y
            last_cmd = cmd
        elif cmd in ("A", "a"):
            while _is_num(idx):
                rx, ry = _next_f(), _next_f()
                rot = _next_f()
                large_arc = int(round(_next_f()))
                sweep = int(round(_next_f()))
                x, y = _next_f(), _next_f()
                if cmd == "a":
                    x += cx
                    y += cy
                cur_sub.extend(
                    _sample_svg_arc(
                        (cx, cy), rx, ry, rot, large_arc, sweep, (x, y)
                    )
                )
                cx, cy = x, y
            last_ctrl = None
            last_cmd = cmd
        elif cmd in ("Z", "z"):
            if cur_sub and math.hypot(cx - sx, cy - sy) > 1e-9:
                cur_sub.append((sx, sy))
            cx, cy = sx, sy
            last_ctrl = None
            last_cmd = cmd
        else:
            break

    if cur_sub:
        subpaths.append(cur_sub)
    return [sp for sp in subpaths if len(sp) >= 3]


def _polyline_length(pts: Sequence[Tuple[float, float]]) -> float:
    total = 0.0
    for i in range(len(pts)):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % len(pts)]
        total += math.hypot(x1 - x0, y1 - y0)
    return total


def load_svg_contour(
    svg_path: str, path_index: Optional[int] = None
) -> List[Tuple[float, float]]:
    """Extract a 2D closed contour from an SVG file (path/polygon/polyline/shape)."""
    tree = ET.parse(svg_path)
    root = tree.getroot()
    candidates: List[List[Tuple[float, float]]] = []
    primary: List[List[Tuple[float, float]]] = []

    for elem in root.iter():
        tag = elem.tag.split("}")[-1].lower()
        if tag == "path" and elem.attrib.get("d"):
            parsed = parse_svg_path_d(elem.attrib["d"])
            candidates.extend(parsed)
            primary.extend(parsed)
        elif tag in ("polygon", "polyline") and elem.attrib.get("points"):
            nums = [
                float(x)
                for x in re.findall(
                    r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?",
                    elem.attrib["points"],
                )
            ]
            pts = [
                (nums[i], nums[i + 1])
                for i in range(0, len(nums) - 1, 2)
            ]
            if len(pts) >= 3:
                candidates.append(pts)
                primary.append(pts)
        elif tag == "circle":
            cx = float(elem.attrib.get("cx", "0"))
            cy = float(elem.attrib.get("cy", "0"))
            r = float(elem.attrib.get("r", "1"))
            pts = [
                (
                    cx + r * math.cos(TWO_PI * i / 128),
                    cy + r * math.sin(TWO_PI * i / 128),
                )
                for i in range(128)
            ]
            candidates.append(pts)
        elif tag == "ellipse":
            cx = float(elem.attrib.get("cx", "0"))
            cy = float(elem.attrib.get("cy", "0"))
            rx = float(elem.attrib.get("rx", "1"))
            ry = float(elem.attrib.get("ry", "1"))
            pts = [
                (
                    cx + rx * math.cos(TWO_PI * i / 128),
                    cy + ry * math.sin(TWO_PI * i / 128),
                )
                for i in range(128)
            ]
            candidates.append(pts)
        elif tag == "rect":
            x = float(elem.attrib.get("x", "0"))
            y = float(elem.attrib.get("y", "0"))
            w = float(elem.attrib.get("width", "1"))
            h = float(elem.attrib.get("height", "1"))
            candidates.append([(x, y), (x + w, y), (x + w, y + h), (x, y + h)])

    if not candidates:
        raise ValueError(f"No drawable SVG path/shape found in {svg_path}")

    if path_index is not None:
        if not (0 <= path_index < len(candidates)):
            raise ValueError(
                f"--path-index {path_index} out of range (found {len(candidates)} paths)"
            )
        chosen = candidates[path_index]
    else:
        pool = primary if primary else candidates
        chosen = max(pool, key=_polyline_length)

    # SVG y-axis points downward; invert y so contour displays upright in math coords
    return [(x, -y) for x, y in chosen]


def load_points_file(path: str) -> List[Tuple[float, float]]:
    """Load 2D (x, y) contour points from JSON or CSV/whitespace text file."""
    with open(path, "r", encoding="utf-8") as f:
        raw = f.read().strip()
    if not raw:
        raise ValueError(f"Empty points file: {path}")

    if raw.startswith("[") or raw.startswith("{"):
        data = json.loads(raw)
        if isinstance(data, dict) and "points" in data:
            data = data["points"]
        pts: List[Tuple[float, float]] = []
        for item in data:
            if isinstance(item, dict):
                pts.append((float(item["x"]), float(item["y"])))
            else:
                pts.append((float(item[0]), float(item[1])))
        if len(pts) < 3:
            raise ValueError("Need at least 3 points to form a closed contour")
        return pts

    pts = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = re.split(r"[\s,;]+", line)
        if len(parts) < 2:
            continue
        try:
            pts.append((float(parts[0]), float(parts[1])))
        except ValueError:
            # Skip CSV header line
            continue
    if len(pts) < 3:
        raise ValueError(f"Need at least 3 numeric (x, y) rows in {path}")
    return pts


# =============================================================================
# Contour Resampling, Normalization & Complex DFT / Radix-2 FFT
# =============================================================================


def resample_contour(
    points: Sequence[Tuple[float, float]], n_samples: int
) -> List[complex]:
    """Uniformly resample a closed 2D polygon/polyline by arc length into N complex points."""
    if len(points) < 3:
        raise ValueError("Contour must have at least 3 points")
    if n_samples < 4:
        raise ValueError("n_samples must be at least 4")

    # Remove consecutive duplicate vertices
    cleaned: List[Tuple[float, float]] = [points[0]]
    for p in points[1:]:
        if math.hypot(p[0] - cleaned[-1][0], p[1] - cleaned[-1][1]) > 1e-12:
            cleaned.append(p)
    if (
        len(cleaned) > 1
        and math.hypot(
            cleaned[-1][0] - cleaned[0][0], cleaned[-1][1] - cleaned[0][1]
        )
        < 1e-12
    ):
        cleaned.pop()
    if len(cleaned) < 3:
        raise ValueError("Contour degenerated to fewer than 3 distinct points")

    # Closed loop cumulative arc length
    m = len(cleaned)
    cum = [0.0] * (m + 1)
    for i in range(m):
        x0, y0 = cleaned[i]
        x1, y1 = cleaned[(i + 1) % m]
        cum[i + 1] = cum[i] + math.hypot(x1 - x0, y1 - y0)

    total_len = cum[-1]
    if total_len < 1e-12:
        raise ValueError("Contour has zero perimeter")

    out: List[complex] = []
    seg = 0
    for k in range(n_samples):
        target_s = total_len * k / n_samples
        while seg < m - 1 and cum[seg + 1] < target_s:
            seg += 1
        seg_len = cum[seg + 1] - cum[seg]
        u = (target_s - cum[seg]) / seg_len if seg_len > 1e-15 else 0.0
        x0, y0 = cleaned[seg]
        x1, y1 = cleaned[(seg + 1) % m]
        out.append(complex(x0 + (x1 - x0) * u, y0 + (y1 - y0) * u))
    return out


def normalize_contour(
    samples: Sequence[complex], center: bool = True
) -> List[complex]:
    """Center contour at centroid (optional) and scale max radius to 1.0."""
    n = len(samples)
    if n == 0:
        return []
    mean_z = sum(samples) / n if center else 0j
    shifted = [z - mean_z for z in samples]
    max_r = max((abs(z) for z in shifted), default=1.0)
    scale = 1.0 / max_r if max_r > 1e-12 else 1.0
    return [z * scale for z in shifted]


def _is_power_of_two(n: int) -> bool:
    return n > 0 and (n & (n - 1)) == 0


def fft_radix2(samples: Sequence[complex]) -> List[complex]:
    """Iterative Cooley-Tukey Radix-2 FFT (unnormalized forward DFT)."""
    n = len(samples)
    if not _is_power_of_two(n):
        raise ValueError("fft_radix2 requires a power-of-two length")

    # Bit-reversal permutation
    bits = n.bit_length() - 1
    a = [0j] * n
    for i in range(n):
        rev = 0
        x = i
        for _ in range(bits):
            rev = (rev << 1) | (x & 1)
            x >>= 1
        a[rev] = samples[i]

    size = 2
    while size <= n:
        half = size // 2
        w_step = cmath.exp(-1j * TWO_PI / size)
        for start in range(0, n, size):
            w = 1.0 + 0.0j
            for j in range(half):
                u = a[start + j]
                v = a[start + j + half] * w
                a[start + j] = u + v
                a[start + j + half] = u - v
                w *= w_step
        size <<= 1
    return a


def dft_direct(samples: Sequence[complex]) -> List[complex]:
    """Exact direct O(N^2) forward DFT for arbitrary lengths N."""
    n = len(samples)
    out = [0j] * n
    for k in range(n):
        acc = 0j
        base = -TWO_PI * k / n
        for idx, z in enumerate(samples):
            acc += z * cmath.exp(1j * (base * idx))
        out[k] = acc
    return out


def compute_epicycles(
    samples: Sequence[complex],
    sort_mode: str = "amp",
    min_freq: Optional[int] = None,
    max_freq: Optional[int] = None,
    drop_dc: bool = False,
) -> List[Epicycle]:
    """Compute exact centered-frequency complex Fourier epicycles."""
    n = len(samples)
    if n == 0:
        return []
    raw = fft_radix2(samples) if _is_power_of_two(n) else dft_direct(samples)
    inv_n = 1.0 / n
    half = n // 2

    epicycles: List[Epicycle] = []
    for raw_k, val in enumerate(raw):
        # Map DFT bin [0..N-1] -> signed frequency [-N/2 .. N/2-1]
        freq = raw_k if raw_k <= (n - 1) // 2 else raw_k - n
        if n % 2 == 0 and raw_k == half:
            freq = -half
        if drop_dc and freq == 0:
            continue
        if min_freq is not None and abs(freq) < min_freq:
            continue
        if max_freq is not None and abs(freq) > max_freq:
            continue
        coeff = val * inv_n
        amp = abs(coeff)
        phase = cmath.phase(coeff)
        epicycles.append(
            Epicycle(
                freq=freq,
                coeff=coeff,
                amp=amp,
                phase=phase,
                energy=amp * amp,
            )
        )

    if sort_mode == "amp":
        epicycles.sort(key=lambda e: (-e.amp, abs(e.freq), e.freq))
    elif sort_mode == "freq":
        epicycles.sort(key=lambda e: (abs(e.freq), -e.freq))
    else:
        raise ValueError(f"Unknown sort mode: {sort_mode}")
    return epicycles


def evaluate_chain(
    epicycles: Sequence[Epicycle], t: float, k_terms: Optional[int] = None
) -> List[complex]:
    """Return cumulative phasor joint positions [0, p_1, ..., p_K] at phase t in [0, 1)."""
    limit = len(epicycles) if k_terms is None else min(k_terms, len(epicycles))
    joints = [0j]
    pos = 0j
    for e in epicycles[:limit]:
        pos += e.coeff * cmath.exp(1j * TWO_PI * e.freq * t)
        joints.append(pos)
    return joints


def reconstruct_curve(
    epicycles: Sequence[Epicycle],
    n_points: int,
    k_terms: Optional[int] = None,
    t_end: float = 1.0,
) -> List[complex]:
    """Evaluate reconstructed curve z_hat(t) for t in [0, t_end)."""
    limit = len(epicycles) if k_terms is None else min(k_terms, len(epicycles))
    active = epicycles[:limit]
    out: List[complex] = []
    if n_points <= 0:
        return out
    for i in range(n_points):
        t = (t_end * i / n_points) if t_end < 1.0 else (i / n_points)
        acc = 0j
        ang_base = TWO_PI * t
        for e in active:
            ang = ang_base * e.freq
            # cos/sin avoids complex exp overhead in inner loop
            c = e.coeff
            ca = math.cos(ang)
            sa = math.sin(ang)
            acc += complex(
                c.real * ca - c.imag * sa,
                c.real * sa + c.imag * ca,
            )
        out.append(acc)
    return out


def analyze_epicycles(
    name: str,
    samples: Sequence[complex],
    epicycles: Sequence[Epicycle],
    k_terms: int,
    sort_mode: str = "amp",
) -> AnalysisSummary:
    """Compute Parseval audit, RMS/max contour errors, chirality, and K milestones."""
    n = len(samples)
    k_used = max(1, min(k_terms, len(epicycles)))
    time_energy = sum(abs(z) ** 2 for z in samples) / max(n, 1)
    freq_energy = sum(e.energy for e in epicycles)
    parseval_rel_err = abs(time_energy - freq_energy) / max(time_energy, 1e-15)

    captured = sum(e.energy for e in epicycles[:k_used])
    captured_frac = captured / max(freq_energy, 1e-15)
    parseval_rms = math.sqrt(max(0.0, freq_energy - captured))

    recon = reconstruct_curve(epicycles, n, k_used)
    sq_err = 0.0
    max_err = 0.0
    for z_true, z_hat in zip(samples, recon):
        d = abs(z_true - z_hat)
        sq_err += d * d
        if d > max_err:
            max_err = d
    rms_err = math.sqrt(sq_err / max(n, 1))

    ccw_e = sum(e.energy for e in epicycles if e.freq > 0)
    cw_e = sum(e.energy for e in epicycles if e.freq < 0)
    dc_e = sum(e.energy for e in epicycles if e.freq == 0)
    denom = max(freq_energy, 1e-15)

    # Milestones K for 90%, 95%, 99%, 99.9% cumulative spectral energy
    k90 = k95 = k99 = k999 = len(epicycles)
    cum = 0.0
    for idx, e in enumerate(epicycles, start=1):
        cum += e.energy
        frac = cum / denom
        if k90 == len(epicycles) and frac >= 0.90:
            k90 = idx
        if k95 == len(epicycles) and frac >= 0.95:
            k95 = idx
        if k99 == len(epicycles) and frac >= 0.99:
            k99 = idx
        if k999 == len(epicycles) and frac >= 0.999:
            k999 = idx

    return AnalysisSummary(
        name=name,
        n_samples=n,
        k_used=k_used,
        sort_mode=sort_mode,
        time_energy=time_energy,
        freq_energy=freq_energy,
        parseval_rel_err=parseval_rel_err,
        captured_energy_frac=captured_frac,
        rms_err=rms_err,
        parseval_rms_err=parseval_rms,
        max_err=max_err,
        ccw_energy_frac=ccw_e / denom,
        cw_energy_frac=cw_e / denom,
        dc_energy_frac=dc_e / denom,
        k90=k90,
        k95=k95,
        k99=k99,
        k999=k999,
    )


def load_contour_source(
    target: Optional[str] = None,
    svg_in: Optional[str] = None,
    points_in: Optional[str] = None,
    path_index: Optional[int] = None,
    n_samples: int = 256,
    resample: bool = True,
    center: bool = True,
) -> Tuple[str, List[complex], Optional[PresetSpec]]:
    """Load, resample, and normalize a contour from preset, SVG, or points file."""
    spec: Optional[PresetSpec] = None
    if svg_in:
        raw = load_svg_contour(svg_in, path_index=path_index)
        name = os.path.splitext(os.path.basename(svg_in))[0]
    elif points_in:
        raw = load_points_file(points_in)
        name = os.path.splitext(os.path.basename(points_in))[0]
    else:
        preset_name = (target or "pi").lower()
        if preset_name not in PRESET_GENERATORS:
            valid = ", ".join(sorted(PRESET_GENERATORS.keys()))
            raise ValueError(
                f"Unknown preset '{preset_name}'. Available: {valid}"
            )
        spec = PRESETS[preset_name]
        raw = PRESET_GENERATORS[preset_name]()
        name = preset_name

    if resample:
        samples = resample_contour(raw, n_samples)
    else:
        # Subsample or take directly without arc-length reparameterization
        m = len(raw)
        if m == n_samples:
            samples = [complex(x, y) for x, y in raw]
        else:
            samples = [
                complex(*raw[int(i * m / n_samples) % m])
                for i in range(n_samples)
            ]

    samples = normalize_contour(samples, center=center)
    return name, samples, spec


# =============================================================================
# 24-Bit True-Color Unicode Braille Canvas (2x4 Subpixels per Cell)
# =============================================================================

_BRAILLE_BITS = (
    (0x01, 0x08),
    (0x02, 0x10),
    (0x04, 0x20),
    (0x40, 0x80),
)


class BrailleCanvas:
    """High-resolution 2x4 Unicode Braille canvas with priority-layered RGB color."""

    def __init__(self, cols: int, rows: int) -> None:
        self.cols = max(4, cols)
        self.rows = max(4, rows)
        self.width = self.cols * 2
        self.height = self.rows * 4
        n_cells = self.cols * self.rows
        self.bits = [0] * n_cells
        self.colors: List[Optional[RGB]] = [None] * n_cells
        self.priorities = [-1] * n_cells

    def set_pixel(
        self, px: int, py: int, rgb: RGB, priority: int = 1
    ) -> None:
        if px < 0 or px >= self.width or py < 0 or py >= self.height:
            return
        cx = px >> 1
        cy = py >> 2
        idx = cy * self.cols + cx
        self.bits[idx] |= _BRAILLE_BITS[py & 3][px & 1]
        if priority >= self.priorities[idx]:
            self.priorities[idx] = priority
            self.colors[idx] = rgb

    def draw_line(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        rgb: RGB,
        priority: int = 1,
    ) -> None:
        ix0, iy0 = int(round(x0)), int(round(y0))
        ix1, iy1 = int(round(x1)), int(round(y1))
        dx = abs(ix1 - ix0)
        dy = abs(iy1 - iy0)
        sx = 1 if ix0 < ix1 else -1
        sy = 1 if iy0 < iy1 else -1
        err = dx - dy
        while True:
            self.set_pixel(ix0, iy0, rgb, priority)
            if ix0 == ix1 and iy0 == iy1:
                break
            e2 = err << 1
            if e2 > -dy:
                err -= dy
                ix0 += sx
            if e2 < dx:
                err += dx
                iy0 += sy

    def draw_circle(
        self,
        cx: float,
        cy: float,
        radius: float,
        rgb: RGB,
        priority: int = 1,
        dashed: bool = False,
    ) -> None:
        if radius < 1.2:
            return
        steps = max(20, min(180, int(round(TWO_PI * radius * 0.9))))
        for i in range(steps):
            if dashed and (i % 3 == 2):
                continue
            ang = TWO_PI * i / steps
            px = int(round(cx + radius * math.cos(ang)))
            py = int(round(cy + radius * math.sin(ang)))
            self.set_pixel(px, py, rgb, priority)

    def draw_dot(
        self, cx: float, cy: float, rgb: RGB, radius: int = 1, priority: int = 5
    ) -> None:
        icx, icy = int(round(cx)), int(round(cy))
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                if dx * dx + dy * dy <= radius * radius + 1:
                    self.set_pixel(icx + dx, icy + dy, rgb, priority)

    def render_lines(self, use_color: bool = True) -> List[str]:
        """Render rows with run-length ANSI 24-bit color coalescing."""
        lines: List[str] = []
        for cy in range(self.rows):
            row_parts: List[str] = []
            last_rgb: Optional[RGB] = None
            base = cy * self.cols
            for cx in range(self.cols):
                idx = base + cx
                mask = self.bits[idx]
                if mask == 0:
                    if last_rgb is not None and use_color:
                        row_parts.append("\x1b[0m")
                        last_rgb = None
                    row_parts.append(" ")
                else:
                    rgb = self.colors[idx]
                    if use_color and rgb != last_rgb:
                        if rgb is not None:
                            row_parts.append(
                                f"\x1b[38;2;{rgb[0]};{rgb[1]};{rgb[2]}m"
                            )
                        last_rgb = rgb
                    row_parts.append(chr(0x2800 + mask))
            if last_rgb is not None and use_color:
                row_parts.append("\x1b[0m")
            lines.append("".join(row_parts))
        return lines


def _compute_world_transform(
    points: Sequence[complex],
    width: int,
    height: int,
    margin: float = 0.12,
    extra_pad: float = 0.0,
) -> Tuple[float, float, float, float, float]:
    """Compute isotropic world->pixel transform preserving true 1:1 aspect ratio."""
    xs = [z.real for z in points]
    ys = [z.imag for z in points]
    min_x, max_x = min(xs) - extra_pad, max(xs) + extra_pad
    min_y, max_y = min(ys) - extra_pad, max(ys) + extra_pad
    cx = 0.5 * (min_x + max_x)
    cy = 0.5 * (min_y + max_y)
    span_x = max(max_x - min_x, 1e-6)
    span_y = max(max_y - min_y, 1e-6)
    avail_w = width * (1.0 - 2.0 * margin)
    avail_h = height * (1.0 - 2.0 * margin)
    # Note: terminal cells are ~1:2 aspect (width:height), and Braille is 2x4 subpixels,
    # so Braille subpixels are nearly square (1:1)!
    scale = min(avail_w / span_x, avail_h / span_y)
    return cx, cy, scale, width * 0.5, height * 0.5


def render_epicycles_braille(
    samples: Sequence[complex],
    epicycles: Sequence[Epicycle],
    k_terms: int,
    cols: int = 64,
    rows: int = 24,
    phase: float = 0.25,
    show_circles: bool = True,
    show_ghost: bool = True,
    show_axes: bool = False,
    theme_name: str = "neon",
    use_color: bool = True,
    partial_trace: bool = False,
    curve_samples: int = 360,
) -> List[str]:
    """Render reconstructed curve + rotating epicycle chain on a 24-bit Braille canvas."""
    theme = THEMES.get(theme_name, THEMES["neon"])
    canvas = BrailleCanvas(cols, rows)

    k_used = max(1, min(k_terms, len(epicycles)))
    recon_full = reconstruct_curve(epicycles, curve_samples, k_used)
    joints = evaluate_chain(epicycles, phase, k_used)

    # Fit transform around original samples + reconstructed points + current arm
    fit_pts = list(samples) + recon_full + joints
    wcx, wcy, scale, pcx, pcy = _compute_world_transform(
        fit_pts, canvas.width, canvas.height, margin=0.10
    )

    def to_px(z: complex) -> Tuple[float, float]:
        return pcx + (z.real - wcx) * scale, pcy - (z.imag - wcy) * scale

    # Optional faint axes
    if show_axes:
        ox, oy = to_px(0j)
        for px in range(0, canvas.width, 3):
            canvas.set_pixel(px, int(round(oy)), theme["grid"], priority=0)
        for py in range(0, canvas.height, 3):
            canvas.set_pixel(int(round(ox)), py, theme["grid"], priority=0)

    # Target ghost contour
    if show_ghost and len(samples) >= 3:
        m = len(samples)
        for i in range(m):
            p0 = to_px(samples[i])
            p1 = to_px(samples[(i + 1) % m])
            if i % 2 == 0:
                canvas.draw_line(
                    p0[0], p0[1], p1[0], p1[1], theme["ghost"], priority=1
                )

    # Epicycle circles & phasor arms
    if show_circles:
        # Cap visible circles to avoid muddying tiny high-order terms
        max_circles = min(k_used, 24)
        for idx in range(max_circles):
            e = epicycles[idx]
            r_px = e.amp * scale
            if r_px < 1.5:
                continue
            center_px = to_px(joints[idx])
            fade = max(0.35, 1.0 - idx / max(max_circles, 1) * 0.55)
            c_rgb = lerp_rgb(theme["grid"], theme["circle"], fade)
            canvas.draw_circle(
                center_px[0],
                center_px[1],
                r_px,
                c_rgb,
                priority=2,
                dashed=(idx >= 4),
            )

    # Reconstructed contour with luminous phase gradient ending at current tip!
    n_c = len(recon_full)
    tip_idx = int(round((phase % 1.0) * n_c)) % n_c
    if partial_trace:
        # Trace from t=0 up to current phase
        n_draw = max(2, int(round((phase % 1.0) * n_c)))
        for i in range(n_draw - 1):
            frac = i / max(n_draw - 1, 1)
            rgb = (
                lerp_rgb(theme["trail_dim"], theme["trail_mid"], frac * 2.0)
                if frac < 0.5
                else lerp_rgb(
                    theme["trail_mid"], theme["trail_hot"], (frac - 0.5) * 2.0
                )
            )
            p0 = to_px(recon_full[i])
            p1 = to_px(recon_full[i + 1])
            canvas.draw_line(p0[0], p0[1], p1[0], p1[1], rgb, priority=4)
    else:
        for step in range(n_c):
            # Ordered so tip_idx is freshest (glow = 1.0)
            i = (tip_idx + 1 + step) % n_c
            j = (i + 1) % n_c
            frac = step / max(n_c - 1, 1)
            rgb = (
                lerp_rgb(theme["trail_dim"], theme["trail_mid"], frac * 1.6)
                if frac < 0.625
                else lerp_rgb(
                    theme["trail_mid"],
                    theme["trail_hot"],
                    (frac - 0.625) / 0.375,
                )
            )
            p0 = to_px(recon_full[i])
            p1 = to_px(recon_full[j])
            canvas.draw_line(p0[0], p0[1], p1[0], p1[1], rgb, priority=4)

    # Phasor vector arm chain on top of contour
    if show_circles:
        for idx in range(len(joints) - 1):
            p0 = to_px(joints[idx])
            p1 = to_px(joints[idx + 1])
            if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) >= 0.8:
                canvas.draw_line(
                    p0[0], p0[1], p1[0], p1[1], theme["arm"], priority=5
                )
            if idx < 10:
                canvas.set_pixel(
                    int(round(p0[0])),
                    int(round(p0[1])),
                    theme["joint"],
                    priority=6,
                )
        tip_px = to_px(joints[-1])
        canvas.draw_dot(
            tip_px[0], tip_px[1], theme["tip"], radius=2, priority=7
        )

    return canvas.render_lines(use_color=use_color)


# =============================================================================
# Panel Framing Helpers (for gallery, progression, compare)
# =============================================================================

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _visible_len(s: str) -> int:
    return len(_ANSI_RE.sub("", s))


def _pad_ansi(s: str, width: int) -> str:
    vis = _visible_len(s)
    if vis >= width:
        return s
    return s + " " * (width - vis)


def frame_panel(
    lines: Sequence[str],
    title: str,
    footer: str = "",
    border_rgb: RGB = (76, 98, 132),
    title_rgb: RGB = (120, 224, 248),
    use_color: bool = True,
) -> List[str]:
    """Wrap rendered Braille lines in a clean Unicode box with title & footer."""
    inner_w = max((_visible_len(ln) for ln in lines), default=20)
    b_on = ansi_fg(border_rgb, use_color)
    t_on = ansi_fg(title_rgb, use_color)
    rst = ansi_reset(use_color)

    clean_title = f" {title} " if title else ""
    if len(clean_title) > inner_w:
        clean_title = clean_title[: max(1, inner_w - 1)] + " "
    rem_top = max(0, inner_w - len(clean_title))
    top = (
        f"{b_on}┌─{rst}{t_on}{clean_title}{rst}"
        f"{b_on}{'─' * max(0, rem_top - 1)}┐{rst}"
    )

    body = [
        f"{b_on}│{rst}{_pad_ansi(ln, inner_w)}{b_on}│{rst}" for ln in lines
    ]

    if footer:
        clean_foot = f" {footer} "
        if len(clean_foot) > inner_w:
            clean_foot = clean_foot[: max(1, inner_w - 1)] + " "
        rem_bot = max(0, inner_w - len(clean_foot))
        bot = (
            f"{b_on}└─{rst}{clean_foot}"
            f"{b_on}{'─' * max(0, rem_bot - 1)}┘{rst}"
        )
    else:
        bot = f"{b_on}└{'─' * inner_w}┘{rst}"

    return [top] + body + [bot]


def compose_grid(
    panels: Sequence[List[str]], cols_per_row: int = 3, gap: str = "  "
) -> str:
    """Stitch equal-height framed panels into a neat terminal grid."""
    rows_out: List[str] = []
    for start in range(0, len(panels), cols_per_row):
        chunk = panels[start : start + cols_per_row]
        h = max(len(p) for p in chunk)
        widths = [max(_visible_len(ln) for ln in p) for p in chunk]
        for r in range(h):
            pieces = []
            for p, w in zip(chunk, widths):
                ln = p[r] if r < len(p) else ""
                pieces.append(_pad_ansi(ln, w))
            rows_out.append(gap.join(pieces))
        if start + cols_per_row < len(panels):
            rows_out.append("")
    return "\n".join(rows_out)


# =============================================================================
# Archival Vector SVG Plate Generators
# =============================================================================


def _svg_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _svg_panel_elements(
    samples: Sequence[complex],
    epicycles: Sequence[Epicycle],
    k_terms: int,
    x0: float,
    y0: float,
    w: float,
    h: float,
    phase: float,
    show_circles: bool,
    show_ghost: bool,
    pal: Dict[str, str],
    title: str,
    subtitle: str,
    include_spectrum: bool = False,
) -> List[str]:
    """Build SVG markup for one epicycle drawing plate inside rectangle (x0,y0,w,h)."""
    parts: List[str] = []
    k_used = max(1, min(k_terms, len(epicycles)))
    recon = reconstruct_curve(epicycles, 360, k_used)
    joints = evaluate_chain(epicycles, phase, k_used)

    # Panel background & border
    parts.append(
        f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{w:.1f}" height="{h:.1f}" '
        f'rx="10" fill="{pal["panel"]}" stroke="{pal["border"]}" stroke-width="1.2"/>'
    )

    header_h = 34.0
    footer_h = 26.0
    draw_y0 = y0 + header_h
    draw_h = max(40.0, h - header_h - footer_h)

    # Fit transform
    fit_pts = list(samples) + recon + joints
    xs = [z.real for z in fit_pts]
    ys = [z.imag for z in fit_pts]
    wcx = 0.5 * (min(xs) + max(xs))
    wcy = 0.5 * (min(ys) + max(ys))
    span_x = max(max(xs) - min(xs), 1e-6)
    span_y = max(max(ys) - min(ys), 1e-6)
    scale = min((w * 0.80) / span_x, (draw_h * 0.82) / span_y)
    pcx = x0 + w * 0.5
    pcy = draw_y0 + draw_h * 0.5

    def to_xy(z: complex) -> Tuple[float, float]:
        return pcx + (z.real - wcx) * scale, pcy - (z.imag - wcy) * scale

    # Subtle reticle crosshairs
    ox, oy = to_xy(0j)
    if x0 + 8 < ox < x0 + w - 8:
        parts.append(
            f'<line x1="{ox:.1f}" y1="{draw_y0 + 6:.1f}" x2="{ox:.1f}" '
            f'y2="{draw_y0 + draw_h - 6:.1f}" stroke="{pal["grid"]}" '
            f'stroke-width="0.9" stroke-dasharray="4 4"/>'
        )
    if draw_y0 + 8 < oy < draw_y0 + draw_h - 8:
        parts.append(
            f'<line x1="{x0 + 8:.1f}" y1="{oy:.1f}" x2="{x0 + w - 8:.1f}" '
            f'y2="{oy:.1f}" stroke="{pal["grid"]}" '
            f'stroke-width="0.9" stroke-dasharray="4 4"/>'
        )

    # Target ghost contour
    if show_ghost and len(samples) >= 3:
        d_ghost = "M " + " L ".join(
            f"{to_xy(z)[0]:.2f},{to_xy(z)[1]:.2f}" for z in samples
        ) + " Z"
        parts.append(
            f'<path d="{d_ghost}" fill="none" stroke="{pal["ghost"]}" '
            f'stroke-width="1.2" stroke-dasharray="3 3" opacity="0.72"/>'
        )

    # Epicycle circles
    if show_circles:
        for idx, e in enumerate(epicycles[: min(k_used, 40)]):
            r_px = e.amp * scale
            if r_px < 1.0:
                continue
            cx, cy = to_xy(joints[idx])
            op = max(0.18, 0.65 - idx * 0.025)
            sw = 1.15 if idx < 4 else 0.75
            parts.append(
                f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r_px:.2f}" '
                f'fill="none" stroke="{pal["circle"]}" stroke-width="{sw:.2f}" '
                f'opacity="{op:.2f}"/>'
            )

    # Reconstructed curve (glow + crisp path)
    d_recon = "M " + " L ".join(
        f"{to_xy(z)[0]:.2f},{to_xy(z)[1]:.2f}" for z in recon
    ) + " Z"
    parts.append(
        f'<path d="{d_recon}" fill="none" stroke="{pal["curve_glow"]}" '
        f'stroke-width="4.0" stroke-linejoin="round" opacity="0.22"/>'
    )
    parts.append(
        f'<path d="{d_recon}" fill="none" stroke="{pal["curve"]}" '
        f'stroke-width="2.0" stroke-linejoin="round"/>'
    )

    # Rotating phasor vector chain
    if show_circles and len(joints) >= 2:
        pts_arm = " ".join(
            f"{to_xy(z)[0]:.2f},{to_xy(z)[1]:.2f}" for z in joints
        )
        parts.append(
            f'<polyline points="{pts_arm}" fill="none" stroke="{pal["arm"]}" '
            f'stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"/>'
        )
        for idx, z in enumerate(joints[:-1]):
            if idx < 12:
                jx, jy = to_xy(z)
                r_dot = 2.6 if idx == 0 else 1.8
                parts.append(
                    f'<circle cx="{jx:.2f}" cy="{jy:.2f}" r="{r_dot:.1f}" '
                    f'fill="{pal["joint"]}"/>'
                )
        tx, ty = to_xy(joints[-1])
        parts.append(
            f'<circle cx="{tx:.2f}" cy="{ty:.2f}" r="6.5" '
            f'fill="{pal["tip"]}" opacity="0.28"/>'
        )
        parts.append(
            f'<circle cx="{tx:.2f}" cy="{ty:.2f}" r="3.4" fill="{pal["tip"]}"/>'
        )

    # Optional inset harmonic amplitude spectrum in bottom-right corner
    if include_spectrum and w >= 420:
        sp_w = 136.0
        sp_h = 46.0
        sp_x = x0 + w - sp_w - 14.0
        sp_y = draw_y0 + draw_h - sp_h - 8.0
        parts.append(
            f'<rect x="{sp_x:.1f}" y="{sp_y:.1f}" width="{sp_w:.1f}" '
            f'height="{sp_h:.1f}" rx="4" fill="{pal["bg"]}" '
            f'stroke="{pal["border"]}" stroke-width="0.8" opacity="0.88"/>'
        )
        top_bars = epicycles[: min(16, len(epicycles))]
        max_a = max((e.amp for e in top_bars), default=1.0)
        bw = (sp_w - 12.0) / max(len(top_bars), 1)
        for i, e in enumerate(top_bars):
            bh = max(1.5, (e.amp / max(max_a, 1e-12)) * (sp_h - 14.0))
            bx = sp_x + 6.0 + i * bw
            by = sp_y + sp_h - 4.0 - bh
            col = pal["pos"] if e.freq >= 0 else pal["neg"]
            parts.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{max(1.5, bw - 1.4):.1f}" '
                f'height="{bh:.1f}" fill="{col}" opacity="0.9"/>'
            )
        parts.append(
            f'<text x="{sp_x + 6:.1f}" y="{sp_y + 10:.1f}" font-family="monospace" '
            f'font-size="8.5" fill="{pal["muted"]}">top |c_k| (+cyan / -orange)</text>'
        )

    # Title & subtitle
    parts.append(
        f'<text x="{x0 + 14:.1f}" y="{y0 + 22:.1f}" font-family="monospace" '
        f'font-size="13" font-weight="bold" fill="{pal["text"]}">'
        f'{_svg_escape(title)}</text>'
    )
    parts.append(
        f'<text x="{x0 + 14:.1f}" y="{y0 + h - 9:.1f}" font-family="monospace" '
        f'font-size="10.5" fill="{pal["muted"]}">'
        f'{_svg_escape(subtitle)}</text>'
    )
    return parts


def render_svg_plate(
    samples: Sequence[complex],
    epicycles: Sequence[Epicycle],
    summary: AnalysisSummary,
    phase: float = 0.25,
    show_circles: bool = True,
    show_ghost: bool = True,
    svg_theme: str = "dark",
    width: int = 760,
    height: int = 620,
) -> str:
    """Export a standalone archival vector SVG plate for a single contour."""
    pal = SVG_THEMES.get(svg_theme, SVG_THEMES["dark"])
    top3 = ", ".join(
        f"k={e.freq:+d} ({e.amp:.3f})" for e in epicycles[:3]
    )
    title = (
        f"FOURIER EPICYCLES — {summary.name.upper()}  "
        f"(K={summary.k_used}/{summary.n_samples}, sort={summary.sort_mode})"
    )
    subtitle = (
        f"Energy: {summary.captured_energy_frac * 100:.2f}%  |  "
        f"RMS err: {summary.rms_err:.4f}  |  "
        f"K99={summary.k99}  |  Top: {top3}"
    )
    elems = _svg_panel_elements(
        samples=samples,
        epicycles=epicycles,
        k_terms=summary.k_used,
        x0=18.0,
        y0=18.0,
        w=width - 36.0,
        h=height - 36.0,
        phase=phase,
        show_circles=show_circles,
        show_ghost=show_ghost,
        pal=pal,
        title=title,
        subtitle=subtitle,
        include_spectrum=True,
    )
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}">\n'
        f'  <rect width="{width}" height="{height}" fill="{pal["bg"]}"/>\n'
        + "\n".join("  " + e for e in elems)
        + "\n</svg>\n"
    )


def render_multi_panel_svg(
    items: Sequence[
        Tuple[
            Sequence[complex],
            Sequence[Epicycle],
            int,
            float,
            str,
            str,
        ]
    ],
    cols_per_row: int = 3,
    show_circles: bool = True,
    show_ghost: bool = True,
    svg_theme: str = "dark",
    header_title: str = "FOURIER EPICYCLES",
) -> str:
    """Export a crisp multi-panel vector SVG grid (used by progression & gallery)."""
    pal = SVG_THEMES.get(svg_theme, SVG_THEMES["dark"])
    n = len(items)
    cols = max(1, min(cols_per_row, n))
    rows = (n + cols - 1) // cols
    pw, ph = 320.0, 300.0
    gap = 16.0
    pad = 20.0
    top_banner = 36.0
    width = int(pad * 2 + cols * pw + (cols - 1) * gap)
    height = int(pad * 2 + top_banner + rows * ph + (rows - 1) * gap)

    elems: List[str] = [
        f'<text x="{pad:.1f}" y="{pad + 20:.1f}" font-family="monospace" '
        f'font-size="16" font-weight="bold" fill="{pal["text"]}">'
        f'{_svg_escape(header_title)}</text>'
    ]
    for i, (samples, epicycles, k_terms, phase, title, subtitle) in enumerate(
        items
    ):
        r = i // cols
        c = i % cols
        x0 = pad + c * (pw + gap)
        y0 = pad + top_banner + r * (ph + gap)
        elems.extend(
            _svg_panel_elements(
                samples=samples,
                epicycles=epicycles,
                k_terms=k_terms,
                x0=x0,
                y0=y0,
                w=pw,
                h=ph,
                phase=phase,
                show_circles=show_circles,
                show_ghost=show_ghost,
                pal=pal,
                title=title,
                subtitle=subtitle,
                include_spectrum=False,
            )
        )
    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}">\n'
        f'  <rect width="{width}" height="{height}" fill="{pal["bg"]}"/>\n'
        + "\n".join("  " + e for e in elems)
        + "\n</svg>\n"
    )


def render_spectrum_svg(
    epicycles: Sequence[Epicycle],
    summary: AnalysisSummary,
    top_n: int = 32,
    svg_theme: str = "dark",
    width: int = 820,
    height: int = 440,
) -> str:
    """Export a vector SVG harmonic spectrum & Parseval cumulative-energy chart."""
    pal = SVG_THEMES.get(svg_theme, SVG_THEMES["dark"])
    shown = sorted(epicycles[: min(top_n, len(epicycles))], key=lambda e: e.freq)
    max_amp = max((e.amp for e in shown), default=1.0)

    parts: List[str] = [
        f'<rect width="{width}" height="{height}" fill="{pal["bg"]}"/>',
        f'<rect x="16" y="16" width="{width - 32}" height="{height - 32}" '
        f'rx="10" fill="{pal["panel"]}" stroke="{pal["border"]}" stroke-width="1.2"/>',
        f'<text x="32" y="44" font-family="monospace" font-size="15" font-weight="bold" '
        f'fill="{pal["text"]}">COMPLEX FOURIER SPECTRUM — '
        f'{_svg_escape(summary.name.upper())} (top {len(shown)} harmonics)</text>',
        f'<text x="32" y="64" font-family="monospace" font-size="11" fill="{pal["muted"]}">'
        f'Parseval err: {summary.parseval_rel_err:.2e}  |  '
        f'CCW (+k): {summary.ccw_energy_frac * 100:.1f}%  |  '
        f'CW (-k): {summary.cw_energy_frac * 100:.1f}%  |  '
        f'K95={summary.k95}, K99={summary.k99}</text>',
    ]

    # Top panel: signed-frequency amplitude bars
    bx0, by0, bw, bh = 54.0, 84.0, width - 90.0, 168.0
    parts.append(
        f'<rect x="{bx0:.1f}" y="{by0:.1f}" width="{bw:.1f}" height="{bh:.1f}" '
        f'fill="{pal["bg"]}" stroke="{pal["grid"]}" stroke-width="1"/>'
    )
    step = bw / max(len(shown), 1)
    for i, e in enumerate(shown):
        bar_h = (e.amp / max(max_amp, 1e-12)) * (bh - 20.0)
        x = bx0 + i * step + 2.0
        y = by0 + bh - bar_h
        col = pal["pos"] if e.freq >= 0 else pal["neg"]
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(2.0, step - 4.0):.1f}" '
            f'height="{bar_h:.1f}" fill="{col}" opacity="0.9"/>'
        )
        if len(shown) <= 24 or i % 2 == 0:
            parts.append(
                f'<text x="{x + max(1.0, (step - 4.0) / 2):.1f}" y="{by0 + bh + 13:.1f}" '
                f'text-anchor="middle" font-family="monospace" font-size="9" '
                f'fill="{pal["muted"]}">{e.freq:+d}</text>'
            )

    # Bottom panel: cumulative Parseval energy capture E(K)
    ex0, ey0, ew, eh = 54.0, 286.0, width - 90.0, 110.0
    parts.append(
        f'<rect x="{ex0:.1f}" y="{ey0:.1f}" width="{ew:.1f}" height="{eh:.1f}" '
        f'fill="{pal["bg"]}" stroke="{pal["grid"]}" stroke-width="1"/>'
    )
    # 99% guide line
    y99 = ey0 + eh * (1.0 - 0.99)
    parts.append(
        f'<line x1="{ex0:.1f}" y1="{y99:.1f}" x2="{ex0 + ew:.1f}" y2="{y99:.1f}" '
        f'stroke="{pal["arm"]}" stroke-width="1" stroke-dasharray="4 4"/>'
    )
    k_max = min(len(epicycles), 64)
    total_e = max(summary.freq_energy, 1e-15)
    cum = 0.0
    curve_pts = []
    for k in range(1, k_max + 1):
        cum += epicycles[k - 1].energy
        frac = min(1.0, cum / total_e)
        px = ex0 + (k - 1) / max(k_max - 1, 1) * ew
        py = ey0 + eh * (1.0 - frac)
        curve_pts.append(f"{px:.1f},{py:.1f}")
    parts.append(
        f'<polyline points="{" ".join(curve_pts)}" fill="none" '
        f'stroke="{pal["curve"]}" stroke-width="2.2"/>'
    )
    parts.append(
        f'<text x="{ex0 + 8:.1f}" y="{ey0 + 16:.1f}" font-family="monospace" '
        f'font-size="10" fill="{pal["muted"]}">Cumulative Parseval Energy E(K), K=1..{k_max}</text>'
    )

    return (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}">\n'
        + "\n".join("  " + p for p in parts)
        + "\n</svg>\n"
    )


# =============================================================================
# Oscilloscope XY Stereo 16-Bit .WAV Audio Synthesizer
# =============================================================================


def export_xy_wav(
    epicycles: Sequence[Epicycle],
    k_terms: int,
    out_path: str,
    f0: float = 110.0,
    duration: float = 4.0,
    sample_rate: int = 22050,
    mode: str = "sweep",
) -> Tuple[int, float]:
    """
    Synthesize stereo 16-bit PCM WAV where L(t)=Re(z(t)), R(t)=Im(z(t)).

    On an XY oscilloscope, this audio file draws the exact closed contour!
    In 'sweep' mode, harmonics fade in smoothly from K=1 up to k_terms so you
    can hear the shape's timbre crystallize from a pure circle into full detail.
    """
    k_used = max(1, min(k_terms, len(epicycles)))
    active = epicycles[:k_used]
    n_frames = max(1, int(round(duration * sample_rate)))

    # 4096-entry lookup table for fast pure-Python additive synthesis
    tbl_size = 4096
    tbl_mask = tbl_size - 1
    cos_tbl = [math.cos(TWO_PI * i / tbl_size) for i in range(tbl_size)]
    sin_tbl = [math.sin(TWO_PI * i / tbl_size) for i in range(tbl_size)]

    # Precompute phase increments (in table units per sample) & fade-in schedule
    # Keep only harmonics within Nyquist (< 0.45 * sample_rate)
    max_freq_hz = 0.45 * sample_rate
    terms: List[Tuple[float, float, float, float, int, int]] = []
    fade_len = max(1, int(0.06 * sample_rate))
    for idx, e in enumerate(active):
        hz = e.freq * f0
        if abs(hz) >= max_freq_hz:
            continue
        inc = (hz / sample_rate) * tbl_size
        if mode == "sweep" and k_used > 1:
            # First 82% of duration introduces terms logarithmically/evenly
            start_frame = int((idx / k_used) * 0.80 * n_frames)
        else:
            start_frame = 0
        terms.append(
            (e.coeff.real, e.coeff.imag, inc, 0.0, start_frame, fade_len)
        )

    left = [0.0] * n_frames
    right = [0.0] * n_frames
    inv_fade = 1.0 / fade_len

    for cr, ci, inc, _, start_f, _ in terms:
        phase = start_f * inc
        for i in range(start_f, n_frames):
            # Smooth harmonic fade-in for click-free sweep
            env = (i - start_f) * inv_fade
            if env > 1.0:
                env = 1.0
            ti = int(phase) & tbl_mask
            ca = cos_tbl[ti]
            sa = sin_tbl[ti]
            left[i] += env * (cr * ca - ci * sa)
            right[i] += env * (cr * sa + ci * ca)
            phase += inc

    # Global gentle fade-in/out & peak normalization to -1 dBFS
    edge = min(int(0.02 * sample_rate), n_frames // 6)
    peak = 1e-12
    for i in range(n_frames):
        env = 1.0
        if edge > 0:
            if i < edge:
                env = i / edge
            elif i >= n_frames - edge:
                env = (n_frames - 1 - i) / edge
        lv = left[i] * env
        rv = right[i] * env
        left[i] = lv
        right[i] = rv
        if abs(lv) > peak:
            peak = abs(lv)
        if abs(rv) > peak:
            peak = abs(rv)

    gain = 29490.0 / peak  # ~0.90 full scale
    pcm = bytearray(n_frames * 4)
    pack_into = struct.pack_into
    for i in range(n_frames):
        li = max(-32767, min(32767, int(round(left[i] * gain))))
        ri = max(-32767, min(32767, int(round(right[i] * gain))))
        pack_into("<hh", pcm, i * 4, li, ri)

    with wave.open(out_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)

    return n_frames, len(terms)


# =============================================================================
# CLI Subcommand Implementations
# =============================================================================


def cmd_presets(args: argparse.Namespace) -> int:
    use_color = not args.no_color and sys.stdout.isatty()
    theme = THEMES["neon"]
    h_on = ansi_fg(theme["accent"], use_color)
    m_on = ansi_fg(theme["muted"], use_color)
    rst = ansi_reset(use_color)

    print(f"{h_on}FOURIER EPICYCLES — 12 Curated Contours{rst}")
    print(
        f"{'PRESET':<11} {'CAT':<11} {'DEF K':>5} {'K99':>4} {'CCW%':>6}  SUMMARY"
    )
    print("-" * 78)
    for name in PRESETS:
        spec = PRESETS[name]
        _, samples, _ = load_contour_source(name, n_samples=256)
        epicycles = compute_epicycles(samples, sort_mode="amp")
        summary = analyze_epicycles(name, samples, epicycles, spec.default_k)
        print(
            f"{h_on}{name:<11}{rst} {spec.category:<11} {spec.default_k:>5d} "
            f"{summary.k99:>4d} {summary.ccw_energy_frac * 100:>5.1f}%  {spec.summary}"
        )
        if args.verbose:
            top4 = ", ".join(
                f"k={e.freq:+d}:{e.amp:.3f}" for e in epicycles[:4]
            )
            print(
                f"  {m_on}symmetry: {spec.symmetry} | "
                f"K90={summary.k90}, K95={summary.k95}, K99={summary.k99}, "
                f"K99.9={summary.k999} | top: {top4}{rst}"
            )
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    name, samples, spec = load_contour_source(
        target=args.preset,
        svg_in=args.svg_in,
        points_in=args.points_in,
        path_index=args.path_index,
        n_samples=args.samples,
        resample=not args.no_resample,
        center=not args.no_center,
    )
    epicycles = compute_epicycles(
        samples,
        sort_mode=args.sort,
        min_freq=args.min_freq,
        max_freq=args.max_freq,
        drop_dc=args.no_dc,
    )
    k_terms = (
        args.terms
        if args.terms is not None
        else (spec.default_k if spec else 24)
    )
    phase = (
        args.phase
        if args.phase is not None
        else (spec.default_phase if spec else 0.25)
    )
    summary = analyze_epicycles(name, samples, epicycles, k_terms, args.sort)
    use_color = not args.no_color and (sys.stdout.isatty() or args.force_color)
    theme = THEMES.get(args.theme, THEMES["neon"])

    if args.animate:
        frames = max(4, args.frames)
        delay = 1.0 / max(1.0, args.fps)
        try:
            for i in range(frames):
                t = i / frames
                lines = render_epicycles_braille(
                    samples=samples,
                    epicycles=epicycles,
                    k_terms=summary.k_used,
                    cols=args.width,
                    rows=args.height,
                    phase=t,
                    show_circles=not args.no_circles,
                    show_ghost=args.ghost,
                    show_axes=args.axes,
                    theme_name=args.theme,
                    use_color=use_color,
                    partial_trace=args.trace,
                )
                title = (
                    f"{name} | K={summary.k_used}/{summary.n_samples} "
                    f"| t={t:.2f} | E={summary.captured_energy_frac * 100:.2f}%"
                )
                framed = frame_panel(
                    lines,
                    title=title,
                    footer=f"RMS={summary.rms_err:.4f}  K99={summary.k99}",
                    border_rgb=theme["grid"],
                    title_rgb=theme["accent"],
                    use_color=use_color,
                )
                if sys.stdout.isatty():
                    sys.stdout.write("\x1b[H\x1b[2J")
                sys.stdout.write("\n".join(framed) + "\n")
                sys.stdout.flush()
                if i + 1 < frames:
                    time.sleep(delay)
        except KeyboardInterrupt:
            pass
    else:
        lines = render_epicycles_braille(
            samples=samples,
            epicycles=epicycles,
            k_terms=summary.k_used,
            cols=args.width,
            rows=args.height,
            phase=phase,
            show_circles=not args.no_circles,
            show_ghost=args.ghost,
            show_axes=args.axes,
            theme_name=args.theme,
            use_color=use_color,
            partial_trace=args.trace,
        )
        title = (
            f"fourier-epicycles: {name}  "
            f"(K={summary.k_used}/{summary.n_samples}, sort={args.sort})"
        )
        if args.width >= 58:
            footer = (
                f"E={summary.captured_energy_frac * 100:.2f}%  "
                f"RMS={summary.rms_err:.4f}  max={summary.max_err:.4f}  "
                f"CCW={summary.ccw_energy_frac * 100:.0f}%  K99={summary.k99}"
            )
        else:
            footer = (
                f"E={summary.captured_energy_frac * 100:.2f}% "
                f"RMS={summary.rms_err:.4f} K99={summary.k99}"
            )
        framed = frame_panel(
            lines,
            title=title,
            footer=footer,
            border_rgb=theme["grid"],
            title_rgb=theme["accent"],
            use_color=use_color,
        )
        print("\n".join(framed))

    if args.svg:
        svg_str = render_svg_plate(
            samples=samples,
            epicycles=epicycles,
            summary=summary,
            phase=phase,
            show_circles=not args.no_circles,
            show_ghost=args.ghost,
            svg_theme=args.svg_theme,
        )
        with open(args.svg, "w", encoding="utf-8") as f:
            f.write(svg_str)
        print(f"[saved SVG plate -> {args.svg}]", file=sys.stderr)

    if args.wav:
        n_fr, n_harm = export_xy_wav(
            epicycles=epicycles,
            k_terms=summary.k_used,
            out_path=args.wav,
            f0=args.f0,
            duration=args.wav_duration,
            mode=args.wav_mode,
        )
        print(
            f"[saved XY stereo WAV -> {args.wav} "
            f"({n_fr} frames, {n_harm} harmonics, f0={args.f0:g}Hz, mode={args.wav_mode})]",
            file=sys.stderr,
        )

    if args.json:
        payload = {
            "name": summary.name,
            "n_samples": summary.n_samples,
            "k_used": summary.k_used,
            "sort": summary.sort_mode,
            "parseval_rel_err": summary.parseval_rel_err,
            "captured_energy_frac": summary.captured_energy_frac,
            "rms_err": summary.rms_err,
            "max_err": summary.max_err,
            "epicycles": [
                {
                    "rank": i + 1,
                    "freq": e.freq,
                    "re": round(e.coeff.real, 8),
                    "im": round(e.coeff.imag, 8),
                    "amp": round(e.amp, 8),
                    "phase_rad": round(e.phase, 6),
                    "energy_frac": round(
                        e.energy / max(summary.freq_energy, 1e-15), 8
                    ),
                }
                for i, e in enumerate(epicycles[: summary.k_used])
            ],
        }
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        print(f"[saved epicycles JSON -> {args.json}]", file=sys.stderr)

    return 0


def cmd_spectrum(args: argparse.Namespace) -> int:
    name, samples, spec = load_contour_source(
        target=args.preset,
        svg_in=args.svg_in,
        points_in=args.points_in,
        path_index=args.path_index,
        n_samples=args.samples,
    )
    epicycles = compute_epicycles(samples, sort_mode=args.sort)
    top_n = max(1, min(args.top, len(epicycles)))
    summary = analyze_epicycles(name, samples, epicycles, top_n, args.sort)

    if args.csv:
        writer = csv.writer(sys.stdout)
        writer.writerow(
            [
                "rank",
                "freq",
                "amp",
                "phase_rad",
                "energy_frac",
                "cum_energy",
                "rms_err",
            ]
        )
        cum = 0.0
        tot = max(summary.freq_energy, 1e-15)
        for rank, e in enumerate(epicycles[:top_n], start=1):
            cum += e.energy
            rms = math.sqrt(max(0.0, summary.freq_energy - cum))
            writer.writerow(
                [
                    rank,
                    e.freq,
                    f"{e.amp:.8f}",
                    f"{e.phase:.6f}",
                    f"{e.energy / tot:.8f}",
                    f"{cum / tot:.8f}",
                    f"{rms:.8f}",
                ]
            )
        return 0

    use_color = not args.no_color and (sys.stdout.isatty() or args.force_color)
    theme = THEMES.get(args.theme, THEMES["neon"])
    c_pos = ansi_fg(theme["accent"], use_color)
    c_neg = ansi_fg(theme["accent2"], use_color)
    c_dim = ansi_fg(theme["muted"], use_color)
    rst = ansi_reset(use_color)

    print(
        f"{c_pos}COMPLEX SPECTRUM — {name.upper()}{rst}  "
        f"(N={summary.n_samples}, Parseval rel err={summary.parseval_rel_err:.2e})"
    )
    print(
        f"Chirality: {c_pos}CCW (+k) {summary.ccw_energy_frac * 100:.1f}%{rst} | "
        f"{c_neg}CW (-k) {summary.cw_energy_frac * 100:.1f}%{rst} | "
        f"Milestones: K90={summary.k90}, K95={summary.k95}, "
        f"K99={summary.k99}, K99.9={summary.k999}"
    )
    print("-" * 78)
    print(
        f"{'RANK':>4} {'FREQ':>5} {'AMP |c_k|':>10} {'PHASE':>8} "
        f"{'E%':>6} {'CUM%':>7}  MAGNITUDE BAR (+CCW / -CW)"
    )

    max_amp = max((e.amp for e in epicycles[:top_n]), default=1.0)
    bar_w = 28
    cum = 0.0
    tot = max(summary.freq_energy, 1e-15)
    for rank, e in enumerate(epicycles[:top_n], start=1):
        cum += e.energy
        n_blocks = int(round((e.amp / max(max_amp, 1e-12)) * bar_w))
        bar = "█" * max(1 if e.amp > 1e-5 else 0, n_blocks)
        col = c_pos if e.freq >= 0 else c_neg
        print(
            f"{rank:>4d} {e.freq:>+5d} {e.amp:>10.5f} {e.phase:>+8.3f} "
            f"{e.energy / tot * 100:>5.2f}% {cum / tot * 100:>6.2f}%  "
            f"{col}{bar}{rst}"
        )

    # Compact Braille cumulative energy curve (starting at K=0 -> 0%)
    canvas = BrailleCanvas(cols=60, rows=7)
    k_plot = min(len(epicycles), max(top_n, 48))
    cum_pts = [0.0]
    c_e = 0.0
    for k in range(1, k_plot + 1):
        c_e += epicycles[k - 1].energy
        cum_pts.append(min(1.0, c_e / tot))
    # 99% horizontal dashed guide
    y99 = int(round((1.0 - 0.99) * (canvas.height - 2)))
    for px in range(0, canvas.width, 3):
        canvas.set_pixel(px, y99, theme["arm"], priority=1)
    for i in range(len(cum_pts) - 1):
        x0 = i / max(len(cum_pts) - 1, 1) * (canvas.width - 1)
        x1 = (i + 1) / max(len(cum_pts) - 1, 1) * (canvas.width - 1)
        y0 = (1.0 - cum_pts[i]) * (canvas.height - 2)
        y1 = (1.0 - cum_pts[i + 1]) * (canvas.height - 2)
        canvas.draw_line(x0, y0, x1, y1, theme["trail_mid"], priority=3)
    print("")
    print(
        "\n".join(
            frame_panel(
                canvas.render_lines(use_color=use_color),
                title=f"Cumulative Parseval Energy E(K) [K=1..{k_plot}]",
                footer=f"dashed = 99% (K99={summary.k99})",
                border_rgb=theme["grid"],
                title_rgb=theme["accent"],
                use_color=use_color,
            )
        )
    )
    if args.svg:
        svg_str = render_spectrum_svg(
            epicycles, summary, top_n=top_n, svg_theme=args.svg_theme
        )
        with open(args.svg, "w", encoding="utf-8") as f:
            f.write(svg_str)
        print(f"{c_dim}[saved spectrum SVG -> {args.svg}]{rst}", file=sys.stderr)
    if args.wav:
        n_fr, n_harm = export_xy_wav(
            epicycles,
            k_terms=top_n,
            out_path=args.wav,
            f0=args.f0,
            duration=args.wav_duration,
            mode=args.wav_mode,
        )
        print(
            f"[saved XY stereo WAV -> {args.wav} ({n_fr} frames, {n_harm} harmonics)]",
            file=sys.stderr,
        )
    return 0


def cmd_progression(args: argparse.Namespace) -> int:
    name, samples, spec = load_contour_source(
        target=args.preset,
        svg_in=args.svg_in,
        points_in=args.points_in,
        path_index=args.path_index,
        n_samples=args.samples,
    )
    epicycles = compute_epicycles(samples, sort_mode=args.sort)
    ks = [int(x.strip()) for x in args.ks.split(",") if x.strip()]
    if not ks:
        ks = [2, 5, 10, 20, 40, 80]
    phase = (
        args.phase
        if args.phase is not None
        else (spec.default_phase if spec else 0.25)
    )
    use_color = not args.no_color and (sys.stdout.isatty() or args.force_color)
    theme = THEMES.get(args.theme, THEMES["neon"])

    panels: List[List[str]] = []
    svg_items = []
    for k in ks:
        summary = analyze_epicycles(name, samples, epicycles, k, args.sort)
        lines = render_epicycles_braille(
            samples=samples,
            epicycles=epicycles,
            k_terms=summary.k_used,
            cols=args.cell_width,
            rows=args.cell_height,
            phase=phase,
            show_circles=not args.no_circles,
            show_ghost=args.ghost,
            theme_name=args.theme,
            use_color=use_color,
        )
        t_str = f"K={summary.k_used} ({summary.captured_energy_frac * 100:.1f}%)"
        f_str = f"RMS={summary.rms_err:.4f}"
        panels.append(
            frame_panel(
                lines,
                title=t_str,
                footer=f_str,
                border_rgb=theme["grid"],
                title_rgb=theme["accent"],
                use_color=use_color,
            )
        )
        svg_items.append(
            (samples, epicycles, summary.k_used, phase, t_str, f_str)
        )

    print(
        f"HARMONIC PROGRESSION — {name.upper()} (N={args.samples}, sort={args.sort})"
    )
    print(compose_grid(panels, cols_per_row=args.cols))

    if args.svg:
        svg_str = render_multi_panel_svg(
            svg_items,
            cols_per_row=args.cols,
            show_circles=not args.no_circles,
            show_ghost=args.ghost,
            svg_theme=args.svg_theme,
            header_title=f"FOURIER PROGRESSION — {name.upper()} (sort={args.sort})",
        )
        with open(args.svg, "w", encoding="utf-8") as f:
            f.write(svg_str)
        print(f"[saved progression SVG -> {args.svg}]", file=sys.stderr)
    return 0


def cmd_gallery(args: argparse.Namespace) -> int:
    names = (
        [x.strip() for x in args.presets.split(",") if x.strip()]
        if args.presets
        else ["heart", "star", "pi", "butterfly", "bird", "cat"]
    )
    use_color = not args.no_color and (sys.stdout.isatty() or args.force_color)
    theme = THEMES.get(args.theme, THEMES["neon"])

    panels: List[List[str]] = []
    svg_items = []
    for preset_name in names:
        name, samples, spec = load_contour_source(
            preset_name, n_samples=args.samples
        )
        epicycles = compute_epicycles(samples, sort_mode="amp")
        k_use = (
            args.terms
            if args.terms is not None
            else (spec.default_k if spec else 24)
        )
        phase = spec.default_phase if spec else 0.25
        summary = analyze_epicycles(name, samples, epicycles, k_use)
        lines = render_epicycles_braille(
            samples=samples,
            epicycles=epicycles,
            k_terms=summary.k_used,
            cols=args.cell_width,
            rows=args.cell_height,
            phase=phase,
            show_circles=not args.no_circles,
            show_ghost=args.ghost,
            theme_name=args.theme,
            use_color=use_color,
        )
        t_str = f"{name} (K={summary.k_used})"
        f_str = f"E={summary.captured_energy_frac * 100:.1f}% K99={summary.k99}"
        panels.append(
            frame_panel(
                lines,
                title=t_str,
                footer=f_str,
                border_rgb=theme["grid"],
                title_rgb=theme["accent"],
                use_color=use_color,
            )
        )
        svg_items.append(
            (samples, epicycles, summary.k_used, phase, t_str, f_str)
        )

    print(compose_grid(panels, cols_per_row=args.cols))
    if args.svg:
        svg_str = render_multi_panel_svg(
            svg_items,
            cols_per_row=args.cols,
            show_circles=not args.no_circles,
            show_ghost=args.ghost,
            svg_theme=args.svg_theme,
            header_title="FOURIER EPICYCLES — GALLERY",
        )
        with open(args.svg, "w", encoding="utf-8") as f:
            f.write(svg_str)
        print(f"[saved gallery SVG -> {args.svg}]", file=sys.stderr)
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    name_a, samples_a, spec_a = load_contour_source(
        args.preset_a, n_samples=args.samples
    )
    name_b, samples_b, spec_b = load_contour_source(
        args.preset_b or args.preset_a, n_samples=args.samples
    )
    sort_a = args.sort
    sort_b = args.sort_b or args.sort
    ep_a = compute_epicycles(samples_a, sort_mode=sort_a)
    ep_b = compute_epicycles(samples_b, sort_mode=sort_b)

    k_a = (
        args.terms
        if args.terms is not None
        else (min(8, spec_a.default_k) if spec_a else 8)
    )
    k_b = (
        args.terms_b
        if args.terms_b is not None
        else (spec_b.default_k if spec_b else 32)
    )
    phase = (
        args.phase
        if args.phase is not None
        else (spec_a.default_phase if spec_a else 0.25)
    )

    sum_a = analyze_epicycles(name_a, samples_a, ep_a, k_a, sort_a)
    sum_b = analyze_epicycles(name_b, samples_b, ep_b, k_b, sort_b)

    use_color = not args.no_color and (sys.stdout.isatty() or args.force_color)
    theme = THEMES.get(args.theme, THEMES["neon"])

    lines_a = render_epicycles_braille(
        samples_a,
        ep_a,
        sum_a.k_used,
        cols=args.cell_width,
        rows=args.cell_height,
        phase=phase,
        show_circles=not args.no_circles,
        show_ghost=args.ghost,
        theme_name=args.theme,
        use_color=use_color,
    )
    lines_b = render_epicycles_braille(
        samples_b,
        ep_b,
        sum_b.k_used,
        cols=args.cell_width,
        rows=args.cell_height,
        phase=phase,
        show_circles=not args.no_circles,
        show_ghost=args.ghost,
        theme_name=args.theme,
        use_color=use_color,
    )

    pa = frame_panel(
        lines_a,
        title=f"A: {name_a} (K={sum_a.k_used}, {sort_a})",
        footer=f"E={sum_a.captured_energy_frac * 100:.2f}% RMS={sum_a.rms_err:.4f}",
        border_rgb=theme["grid"],
        title_rgb=theme["accent"],
        use_color=use_color,
    )
    pb = frame_panel(
        lines_b,
        title=f"B: {name_b} (K={sum_b.k_used}, {sort_b})",
        footer=f"E={sum_b.captured_energy_frac * 100:.2f}% RMS={sum_b.rms_err:.4f}",
        border_rgb=theme["grid"],
        title_rgb=theme["accent2"],
        use_color=use_color,
    )
    print(compose_grid([pa, pb], cols_per_row=2))
    print(
        f"Delta (B - A): Energy {(sum_b.captured_energy_frac - sum_a.captured_energy_frac) * 100:+.2f}%  |  "
        f"RMS err {sum_b.rms_err - sum_a.rms_err:+.5f}  |  "
        f"Max err {sum_b.max_err - sum_a.max_err:+.5f}"
    )
    return 0


def cmd_metrics(args: argparse.Namespace) -> int:
    name, samples, spec = load_contour_source(
        target=args.preset,
        svg_in=args.svg_in,
        points_in=args.points_in,
        path_index=args.path_index,
        n_samples=args.samples,
    )
    epicycles = compute_epicycles(samples, sort_mode=args.sort)
    k_use = (
        args.terms
        if args.terms is not None
        else (spec.default_k if spec else 24)
    )
    summary = analyze_epicycles(name, samples, epicycles, k_use, args.sort)

    if args.csv_path:
        recon = reconstruct_curve(epicycles, len(samples), summary.k_used)
        writer = csv.writer(sys.stdout)
        writer.writerow(["t", "x", "y", "target_x", "target_y", "err"])
        n = len(samples)
        for i, (zt, zh) in enumerate(zip(samples, recon)):
            writer.writerow(
                [
                    f"{i / n:.6f}",
                    f"{zh.real:.6f}",
                    f"{zh.imag:.6f}",
                    f"{zt.real:.6f}",
                    f"{zt.imag:.6f}",
                    f"{abs(zt - zh):.6f}",
                ]
            )
        return 0

    if args.csv:
        writer = csv.writer(sys.stdout)
        writer.writerow(
            [
                "k_terms",
                "freq",
                "amp",
                "phase_rad",
                "energy_frac",
                "cum_energy",
                "parseval_rms",
            ]
        )
        cum = 0.0
        tot = max(summary.freq_energy, 1e-15)
        max_k = min(args.max_k, len(epicycles))
        for k in range(1, max_k + 1):
            e = epicycles[k - 1]
            cum += e.energy
            p_rms = math.sqrt(max(0.0, summary.freq_energy - cum))
            writer.writerow(
                [
                    k,
                    e.freq,
                    f"{e.amp:.8f}",
                    f"{e.phase:.6f}",
                    f"{e.energy / tot:.8f}",
                    f"{cum / tot:.8f}",
                    f"{p_rms:.8f}",
                ]
            )
        return 0

    print(f"FOURIER METRICS — {summary.name.upper()} (N={summary.n_samples}, sort={summary.sort_mode})")
    print(f"  Time-domain energy  (1/N sum |z_n|^2) : {summary.time_energy:.8f}")
    print(f"  Freq-domain energy  (sum |c_k|^2)     : {summary.freq_energy:.8f}")
    print(f"  Parseval relative error               : {summary.parseval_rel_err:.2e}")
    print(
        f"  Chirality split (CCW / CW / DC)       : "
        f"{summary.ccw_energy_frac * 100:.2f}% / "
        f"{summary.cw_energy_frac * 100:.2f}% / "
        f"{summary.dc_energy_frac * 100:.2f}%"
    )
    print(
        f"  Energy capture milestones             : "
        f"K90={summary.k90}, K95={summary.k95}, K99={summary.k99}, K99.9={summary.k999}"
    )
    print("-" * 72)
    print(
        f"{'K':>5} {'CAPTURED E%':>12} {'PARSEVAL RMS':>14} "
        f"{'SAMPLE RMS':>12} {'MAX ERR':>11}"
    )
    checkpoints = sorted(
        {
            k
            for k in (1, 2, 3, 5, 8, 12, 16, 24, 32, 48, 64, 128, summary.k_used)
            if 1 <= k <= len(epicycles)
        }
    )
    for k in checkpoints:
        s = analyze_epicycles(name, samples, epicycles, k, args.sort)
        mark = " <--" if k == summary.k_used else ""
        print(
            f"{k:>5d} {s.captured_energy_frac * 100:>11.4f}% "
            f"{s.parseval_rms_err:>14.6f} {s.rms_err:>12.6f} "
            f"{s.max_err:>11.6f}{mark}"
        )
    return 0


# =============================================================================
# CLI Parser
# =============================================================================


def _add_source_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "preset",
        nargs="?",
        default="pi",
        help="Built-in preset name (default: pi; see 'presets')",
    )
    p.add_argument("--svg-in", help="Load closed contour from an SVG file")
    p.add_argument(
        "--points-in", help="Load closed contour from CSV/whitespace/JSON points file"
    )
    p.add_argument(
        "--path-index",
        type=int,
        default=None,
        help="Select specific SVG subpath index (default: longest contour)",
    )
    p.add_argument(
        "-N",
        "--samples",
        type=int,
        default=256,
        help="Number of complex DFT contour samples (default: 256)",
    )
    p.add_argument(
        "--sort",
        choices=("amp", "freq"),
        default="amp",
        help="Epicycle ranking order: descending amplitude (optimal L2) or |freq|",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fourier-epicycles",
        description="Pure-Python DFT Complex Phasor & Epicycle Drawing Studio",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # presets
    p_pre = sub.add_parser("presets", help="List all 12 curated contours & harmonics")
    p_pre.add_argument("-v", "--verbose", action="store_true", help="Show symmetry & top harmonics")
    p_pre.add_argument("--no-color", action="store_true")
    p_pre.set_defaults(func=cmd_presets)

    # render
    p_ren = sub.add_parser("render", help="Render epicycle machine & contour in Braille / SVG / WAV")
    _add_source_args(p_ren)
    p_ren.add_argument("-K", "--terms", type=int, default=None, help="Number of epicycles K")
    p_ren.add_argument("--phase", type=float, default=None, help="Drawing phase t in [0, 1)")
    p_ren.add_argument("--min-freq", type=int, default=None, help="High-pass |k| >= min-freq")
    p_ren.add_argument("--max-freq", type=int, default=None, help="Low-pass |k| <= max-freq")
    p_ren.add_argument("--no-dc", action="store_true", help="Drop k=0 DC offset term")
    p_ren.add_argument("--no-resample", action="store_true", help="Disable arc-length resampling")
    p_ren.add_argument("--no-center", action="store_true", help="Keep original contour centroid")
    p_ren.add_argument("--width", type=int, default=64, help="Braille columns (default: 64)")
    p_ren.add_argument("--height", type=int, default=24, help="Braille rows (default: 24)")
    p_ren.add_argument("--no-circles", action="store_true", help="Hide epicycle circles & arm")
    p_ren.add_argument("--ghost", action="store_true", default=True, help="Show faint target contour")
    p_ren.add_argument("--no-ghost", dest="ghost", action="store_false", help="Hide target ghost")
    p_ren.add_argument("--axes", action="store_true", help="Show faint origin axes")
    p_ren.add_argument("--trace", action="store_true", help="Draw partial trail from t=0..phase")
    p_ren.add_argument("--theme", choices=tuple(THEMES.keys()), default="neon")
    p_ren.add_argument("--no-color", action="store_true")
    p_ren.add_argument("--force-color", action="store_true")
    p_ren.add_argument("--animate", action="store_true", help="Animate rotating epicycles live")
    p_ren.add_argument("--frames", type=int, default=48, help="Animation frames (default: 48)")
    p_ren.add_argument("--fps", type=float, default=16.0, help="Animation FPS (default: 16)")
    p_ren.add_argument("--svg", help="Export archival vector SVG plate")
    p_ren.add_argument("--svg-theme", choices=tuple(SVG_THEMES.keys()), default="dark")
    p_ren.add_argument("--wav", help="Export oscilloscope XY stereo 16-bit WAV audio")
    p_ren.add_argument("--f0", type=float, default=110.0, help="Fundamental Hz for WAV (default: 110)")
    p_ren.add_argument("--wav-duration", type=float, default=4.0, help="WAV duration in seconds")
    p_ren.add_argument("--wav-mode", choices=("sweep", "static"), default="sweep")
    p_ren.add_argument("--json", help="Export epicycle coefficients as JSON")
    p_ren.set_defaults(func=cmd_render)

    # spectrum
    p_sp = sub.add_parser("spectrum", help="Inspect complex harmonic spectrum & Parseval energy")
    _add_source_args(p_sp)
    p_sp.add_argument("--top", type=int, default=20, help="Number of harmonics to display")
    p_sp.add_argument("--theme", choices=tuple(THEMES.keys()), default="neon")
    p_sp.add_argument("--no-color", action="store_true")
    p_sp.add_argument("--force-color", action="store_true")
    p_sp.add_argument("--csv", action="store_true", help="Emit CSV spectrum table")
    p_sp.add_argument("--svg", help="Export vector SVG spectrum plate")
    p_sp.add_argument("--svg-theme", choices=tuple(SVG_THEMES.keys()), default="dark")
    p_sp.add_argument("--wav", help="Export oscilloscope XY stereo WAV")
    p_sp.add_argument("--f0", type=float, default=110.0)
    p_sp.add_argument("--wav-duration", type=float, default=4.0)
    p_sp.add_argument("--wav-mode", choices=("sweep", "static"), default="sweep")
    p_sp.set_defaults(func=cmd_spectrum)

    # progression
    p_pr = sub.add_parser("progression", help="Multi-panel harmonic crystallization grid (K1,K2,...)")
    _add_source_args(p_pr)
    p_pr.add_argument("--ks", default="2,5,10,20,40,80", help="Comma-separated K values")
    p_pr.add_argument("--phase", type=float, default=None)
    p_pr.add_argument("--cols", type=int, default=3, help="Panels per row (default: 3)")
    p_pr.add_argument("--cell-width", type=int, default=28)
    p_pr.add_argument("--cell-height", type=int, default=12)
    p_pr.add_argument("--no-circles", action="store_true")
    p_pr.add_argument("--ghost", action="store_true", default=True)
    p_pr.add_argument("--no-ghost", dest="ghost", action="store_false")
    p_pr.add_argument("--theme", choices=tuple(THEMES.keys()), default="neon")
    p_pr.add_argument("--no-color", action="store_true")
    p_pr.add_argument("--force-color", action="store_true")
    p_pr.add_argument("--svg", help="Export multi-panel vector SVG sheet")
    p_pr.add_argument("--svg-theme", choices=tuple(SVG_THEMES.keys()), default="dark")
    p_pr.set_defaults(func=cmd_progression)

    # gallery
    p_ga = sub.add_parser("gallery", help="Render a multi-preset contact sheet")
    p_ga.add_argument(
        "presets",
        nargs="?",
        default="",
        help="Comma-separated presets (default: heart,star,pi,butterfly,bird,cat)",
    )
    p_ga.add_argument("-N", "--samples", type=int, default=256)
    p_ga.add_argument("-K", "--terms", type=int, default=None, help="Override K for all panels")
    p_ga.add_argument("--cols", type=int, default=3)
    p_ga.add_argument("--cell-width", type=int, default=28)
    p_ga.add_argument("--cell-height", type=int, default=12)
    p_ga.add_argument("--no-circles", action="store_true")
    p_ga.add_argument("--ghost", action="store_true", default=True)
    p_ga.add_argument("--no-ghost", dest="ghost", action="store_false")
    p_ga.add_argument("--theme", choices=tuple(THEMES.keys()), default="neon")
    p_ga.add_argument("--no-color", action="store_true")
    p_ga.add_argument("--force-color", action="store_true")
    p_ga.add_argument("--svg", help="Export gallery contact sheet as vector SVG")
    p_ga.add_argument("--svg-theme", choices=tuple(SVG_THEMES.keys()), default="dark")
    p_ga.set_defaults(func=cmd_gallery)

    # compare
    p_co = sub.add_parser("compare", help="Side-by-side comparison of presets, K, or sort order")
    p_co.add_argument("preset_a", help="Left preset")
    p_co.add_argument("preset_b", nargs="?", default=None, help="Right preset (default: same as left)")
    p_co.add_argument("-N", "--samples", type=int, default=256)
    p_co.add_argument("-K", "--terms", type=int, default=None, help="Epicycles K for A")
    p_co.add_argument("--terms-b", type=int, default=None, help="Epicycles K for B")
    p_co.add_argument("--sort", choices=("amp", "freq"), default="amp")
    p_co.add_argument("--sort-b", choices=("amp", "freq"), default=None)
    p_co.add_argument("--phase", type=float, default=None)
    p_co.add_argument("--cell-width", type=int, default=36)
    p_co.add_argument("--cell-height", type=int, default=16)
    p_co.add_argument("--no-circles", action="store_true")
    p_co.add_argument("--ghost", action="store_true", default=True)
    p_co.add_argument("--no-ghost", dest="ghost", action="store_false")
    p_co.add_argument("--theme", choices=tuple(THEMES.keys()), default="neon")
    p_co.add_argument("--no-color", action="store_true")
    p_co.add_argument("--force-color", action="store_true")
    p_co.set_defaults(func=cmd_compare)

    # metrics
    p_me = sub.add_parser("metrics", help="Parseval energy audit & convergence metrics (table / CSV)")
    _add_source_args(p_me)
    p_me.add_argument("-K", "--terms", type=int, default=None)
    p_me.add_argument("--max-k", type=int, default=64, help="Max K rows for --csv")
    p_me.add_argument("--csv", action="store_true", help="Emit harmonic convergence CSV")
    p_me.add_argument(
        "--csv-path",
        action="store_true",
        help="Emit parametric contour CSV (t,x,y,target_x,target_y,err)",
    )
    p_me.set_defaults(func=cmd_metrics)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
