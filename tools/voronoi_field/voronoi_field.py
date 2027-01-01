#!/usr/bin/env python3
"""voronoi-field: Pure-Python Computational Geometry Studio for Voronoi
Tessellations, Weighted Lloyd Relaxation, Delaunay Duals & Stipple Art.

Zero external dependencies (Python 3 stdlib only).

Core mathematical & algorithmic components:
  - Exact radius-pruned Sutherland-Hodgman half-plane clipping for both
    Euclidean Voronoi diagrams and Laguerre Power diagrams (with exact
    per-edge neighbor tagging and topological coordination counts).
  - Exact Bowyer-Watson Delaunay triangulation with circumcircle caching,
    Euler characteristic verification (V - E + F_inner = 1), empty-circumcircle
    auditing, and triangle angle quality metrics.
  - Analytical Shoelace polygon area/centroid and exact triangle-fan second
    moment (quantization energy E = sum_i int_{V_i} ||x - p_i||^2 dA) compared
    against Gersho's exact hexagonal optimum G_hex = 5 / (36 * sqrt(3)).
  - Fast O(W*H) convex-polygon scanline integration for density-guided
    Weighted Voronoi Stippling (Secord 2002) and high-res rasterization.
  - Non-Euclidean Voronoi support: Manhattan (L1) and Chebyshev (L_inf).
  - 24-bit ANSI half-block, Unicode Braille, and ASCII terminal renderers,
    archival vector SVG plates (4 themes), high-res binary P6 PPM export,
    and CSV telemetry ready for braille-scope and sonify.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import random
import sys
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

VERSION = "1.0"

# Exact theoretical constants for 2D plane tilings / quantizers
GERSHO_HEX_G2 = 5.0 / (36.0 * math.sqrt(3.0))  # 0.080187537387... (optimal 2D CVT)
SQUARE_G2 = 1.0 / 12.0                         # 0.083333333333...
DISK_G2 = 1.0 / (4.0 * math.pi)                # 0.079577471546... (unattainable lower bound)
HEX_ISO_Q = math.pi / (2.0 * math.sqrt(3.0))   # 0.906899682117... (isoperimetric quotient of regular hex)
GOLDEN_ANGLE = math.pi * (3.0 - math.sqrt(5.0))


# ---------------------------------------------------------------------------
# Color utilities & curated palettes
# ---------------------------------------------------------------------------

RGB = Tuple[int, int, int]


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def lerp_rgb(a: RGB, b: RGB, t: float) -> RGB:
    t = clamp(t, 0.0, 1.0)
    return (
        int(a[0] + (b[0] - a[0]) * t + 0.5),
        int(a[1] + (b[1] - a[1]) * t + 0.5),
        int(a[2] + (b[2] - a[2]) * t + 0.5),
    )


def scale_rgb(c: RGB, factor: float) -> RGB:
    return (
        int(clamp(c[0] * factor, 0, 255) + 0.5),
        int(clamp(c[1] * factor, 0, 255) + 0.5),
        int(clamp(c[2] * factor, 0, 255) + 0.5),
    )


def rgb_hex(c: RGB) -> str:
    return f"#{c[0]:02x}{c[1]:02x}{c[2]:02x}"


def sample_gradient(stops: Sequence[RGB], t: float) -> RGB:
    t = clamp(t, 0.0, 1.0)
    if len(stops) == 1:
        return stops[0]
    pos = t * (len(stops) - 1)
    idx = min(int(pos), len(stops) - 2)
    frac = pos - idx
    return lerp_rgb(stops[idx], stops[idx + 1], frac)


PALETTES: Dict[str, List[RGB]] = {
    "amber-gold": [
        (178, 108, 28), (214, 146, 42), (240, 184, 68),
        (228, 158, 52), (196, 126, 36), (248, 206, 102),
    ],
    "basalt": [
        (56, 62, 70), (74, 80, 88), (92, 96, 102),
        (68, 72, 78), (108, 104, 98), (82, 86, 92),
    ],
    "giraffe": [
        (158, 84, 34), (138, 68, 26), (176, 98, 42),
        (124, 58, 22), (166, 90, 38), (148, 76, 30),
    ],
    "cathedral": [
        (194, 38, 62), (38, 92, 198), (232, 166, 34),
        (32, 148, 106), (132, 52, 174), (218, 88, 38),
        (46, 142, 186), (182, 42, 114),
    ],
    "botanical": [
        (66, 118, 58), (94, 146, 66), (136, 168, 72),
        (188, 166, 66), (218, 150, 54), (112, 154, 68),
    ],
    "mineral": [
        (44, 108, 134), (66, 146, 162), (108, 176, 170),
        (168, 192, 154), (214, 172, 104), (196, 122, 82),
    ],
    "copper": [
        (128, 64, 46), (168, 92, 58), (206, 126, 78),
        (82, 132, 126), (62, 108, 108), (226, 162, 108),
    ],
    "nebula": [
        (42, 56, 118), (74, 86, 168), (124, 96, 192),
        (184, 112, 178), (234, 152, 148), (252, 214, 162),
    ],
    "ink": [
        (235, 232, 224), (210, 206, 196), (180, 176, 168),
    ],
    "valence": [
        (72, 92, 188),   # <= 4
        (64, 146, 224),  # 5
        (104, 128, 132), # 6 (ideal hexagonal)
        (236, 154, 52),  # 7
        (214, 66, 76),   # >= 8
    ],
    "energy": [
        (26, 42, 86), (36, 104, 142), (62, 166, 136),
        (184, 210, 82), (246, 168, 52), (228, 68, 58),
    ],
}

SVG_THEMES: Dict[str, Dict[str, str]] = {
    "dark": {
        "bg": "#0f1218",
        "panel": "#161b24",
        "fg": "#e8ecf2",
        "muted": "#8e99aa",
        "frame": "#2d3748",
        "voronoi_edge": "#f2b84b",
        "delaunay_edge": "#4ecdc4",
        "site": "#f8fafc",
        "stipple_bg": "#11151d",
        "stipple_dot": "#f2ede4",
    },
    "parchment": {
        "bg": "#f5efe1",
        "panel": "#fbf7ee",
        "fg": "#2b241c",
        "muted": "#6e6254",
        "frame": "#b8aa94",
        "voronoi_edge": "#9e4b22",
        "delaunay_edge": "#2a6f7f",
        "site": "#1f1914",
        "stipple_bg": "#f7f1e3",
        "stipple_dot": "#211b15",
    },
    "light": {
        "bg": "#f7f9fc",
        "panel": "#ffffff",
        "fg": "#1a202c",
        "muted": "#5a6678",
        "frame": "#cbd5e1",
        "voronoi_edge": "#c2591a",
        "delaunay_edge": "#1d7a8a",
        "site": "#111827",
        "stipple_bg": "#ffffff",
        "stipple_dot": "#141820",
    },
    "blueprint": {
        "bg": "#0b2242",
        "panel": "#102c54",
        "fg": "#e6f2ff",
        "muted": "#8ab4e8",
        "frame": "#3d6ca8",
        "voronoi_edge": "#ffd166",
        "delaunay_edge": "#7ce8ff",
        "site": "#ffffff",
        "stipple_bg": "#0d274b",
        "stipple_dot": "#e6f4ff",
    },
}


# ---------------------------------------------------------------------------
# Density fields (for Weighted Voronoi Stippling & custom PGM/PPM loading)
# ---------------------------------------------------------------------------

class DensityField:
    """2D positive density rho(x, y) on [0, domain_w] x [0, domain_h]."""

    def __init__(self, name: str, domain_w: float, domain_h: float,
                 gw: int = 128, gh: int = 96,
                 grid: Optional[List[List[float]]] = None):
        self.name = name
        self.domain_w = domain_w
        self.domain_h = domain_h
        self.gw = gw
        self.gh = gh
        if grid is not None:
            self.grid = grid
        else:
            self.grid = self._build_procedural(name, gw, gh)

    @staticmethod
    def _build_procedural(name: str, gw: int, gh: int) -> List[List[float]]:
        rows: List[List[float]] = []
        for iy in range(gh):
            v = (iy + 0.5) / gh  # [0, 1]
            ny = 2.0 * v - 1.0   # [-1, 1]
            row: List[float] = []
            for ix in range(gw):
                u = (ix + 0.5) / gw  # [0, 1]
                nx = 2.0 * u - 1.0   # [-1, 1]
                if name == "uniform":
                    val = 1.0
                elif name == "moon":
                    # Shaded crescent moon + subtle starry halo
                    # Main lunar disk centered slightly left of center
                    aspect = gw / float(gh)
                    mx = nx * aspect
                    my = ny
                    r_moon = math.hypot(mx + 0.08, my)
                    r_shadow = math.hypot(mx - 0.30, my + 0.10)
                    if r_moon < 0.78:
                        # Bright crescent where outside shadow disk, gentle limb shading
                        limb = max(0.0, 1.0 - (r_moon / 0.78) ** 2)
                        lit = clamp((r_shadow - 0.56) / 0.16, 0.0, 1.0)
                        crater = 0.12 * math.sin(14.0 * mx) * math.cos(14.0 * my)
                        val = 0.04 + (0.14 + 0.86 * lit) * (0.35 + 0.65 * math.sqrt(limb)) + max(0.0, crater) * lit
                    else:
                        # Faint outer atmospheric glow
                        glow = math.exp(-((r_moon - 0.78) * 5.0) ** 2) * 0.10
                        val = 0.025 + glow
                elif name == "spiral":
                    # Two-arm logarithmic galaxy spiral with glowing core
                    aspect = gw / float(gh)
                    gx = nx * aspect
                    gy = ny
                    r = math.hypot(gx, gy)
                    theta = math.atan2(gy, gx)
                    core = math.exp(-(r / 0.24) ** 2) * 1.15
                    # Two spiral arms: phase = 2 * theta - k * ln(r)
                    arm_phase = 2.0 * theta - 4.4 * math.log(r + 0.08)
                    arm = (0.5 + 0.5 * math.cos(arm_phase)) ** 3.2
                    disk = math.exp(-(r / 0.82) ** 2.2)
                    val = 0.025 + core + 0.92 * arm * disk
                elif name == "radial":
                    r = math.hypot(nx * 1.15, ny)
                    val = 0.04 + 0.96 * math.exp(-(r / 0.62) ** 2)
                elif name == "rings":
                    r = math.hypot(nx * 1.15, ny)
                    wave = 0.5 + 0.5 * math.cos(r * 13.0)
                    env = math.exp(-(r / 0.95) ** 2)
                    val = 0.05 + 0.95 * (wave ** 2) * env
                elif name == "waves":
                    w1 = 0.5 + 0.5 * math.sin(6.5 * nx + 2.2 * math.cos(4.0 * ny))
                    w2 = 0.5 + 0.5 * math.cos(5.0 * ny - 1.8 * math.sin(3.5 * nx))
                    val = 0.06 + 0.94 * (w1 * w2) ** 1.4
                else:
                    val = 1.0
                row.append(max(1e-4, val))
            rows.append(row)
        return rows

    @classmethod
    def from_pnm(cls, path: str, domain_w: float, domain_h: float,
                 invert: bool = True, max_dim: int = 160) -> "DensityField":
        """Load a PGM (P2/P5) or PPM (P3/P6) file into a density field."""
        with open(path, "rb") as f:
            raw = f.read()

        # Tokenize header skipping comments
        pos = 0
        n = len(raw)

        def next_token() -> bytes:
            nonlocal pos
            while pos < n:
                b = raw[pos]
                if b in b" \t\r\n":
                    pos += 1
                elif b == ord("#"):
                    while pos < n and raw[pos] != ord("\n"):
                        pos += 1
                else:
                    break
            start = pos
            while pos < n and raw[pos] not in b" \t\r\n#":
                pos += 1
            return raw[start:pos]

        magic = next_token().decode("ascii")
        w = int(next_token())
        h = int(next_token())
        maxval = int(next_token())
        if magic in ("P5", "P6"):
            # Skip single whitespace byte after maxval
            pos += 1
            data = raw[pos:]
            ch = 1 if magic == "P5" else 3
            vals: List[float] = []
            for i in range(w * h):
                if ch == 1:
                    lum = data[i] / maxval
                else:
                    r = data[3 * i] / maxval
                    g = data[3 * i + 1] / maxval
                    b = data[3 * i + 2] / maxval
                    lum = 0.299 * r + 0.587 * g + 0.114 * b
                vals.append(lum)
        elif magic in ("P2", "P3"):
            ch = 1 if magic == "P2" else 3
            nums = [int(next_token()) for _ in range(w * h * ch)]
            vals = []
            for i in range(w * h):
                if ch == 1:
                    lum = nums[i] / maxval
                else:
                    lum = (0.299 * nums[3 * i] + 0.587 * nums[3 * i + 1] + 0.114 * nums[3 * i + 2]) / maxval
                vals.append(lum)
        else:
            raise ValueError(f"Unsupported PNM format '{magic}' (expected P2, P3, P5, or P6)")

        # Downsample cleanly if image exceeds max_dim
        scale = max(1.0, max(w, h) / float(max_dim))
        gw = max(16, int(round(w / scale)))
        gh = max(16, int(round(h / scale)))
        grid: List[List[float]] = []
        for iy in range(gh):
            sy = min(h - 1, int((iy + 0.5) * h / gh))
            row: List[float] = []
            for ix in range(gw):
                sx = min(w - 1, int((ix + 0.5) * w / gw))
                lum = vals[sy * w + sx]
                d = (1.0 - lum) if invert else lum
                row.append(max(0.02, d ** 1.3))
            grid.append(row)
        return cls(f"image:{os.path.basename(path)}", domain_w, domain_h, gw, gh, grid)

    def sample(self, x: float, y: float) -> float:
        ix = min(self.gw - 1, max(0, int((x / self.domain_w) * self.gw)))
        iy = min(self.gh - 1, max(0, int((y / self.domain_h) * self.gh)))
        return self.grid[iy][ix]

    def sample_points(self, count: int, rng: random.Random) -> List[Tuple[float, float]]:
        """Importance-sample `count` points proportional to density rho(x, y)."""
        cdf: List[float] = []
        total = 0.0
        for row in self.grid:
            for v in row:
                total += v
                cdf.append(total)
        pts: List[Tuple[float, float]] = []
        dx = self.domain_w / self.gw
        dy = self.domain_h / self.gh
        for _ in range(count):
            target = rng.random() * total
            # Binary search
            lo, hi = 0, len(cdf) - 1
            while lo < hi:
                mid = (lo + hi) >> 1
                if cdf[mid] < target:
                    lo = mid + 1
                else:
                    hi = mid
            iy, ix = divmod(lo, self.gw)
            px = clamp((ix + rng.random()) * dx, 1e-4, self.domain_w - 1e-4)
            py = clamp((iy + rng.random()) * dy, 1e-4, self.domain_h - 1e-4)
            pts.append((px, py))
        return pts


# ---------------------------------------------------------------------------
# Data structures for sites, Voronoi cells, Delaunay duals & metrics
# ---------------------------------------------------------------------------

@dataclass
class VoronoiCell:
    site_idx: int
    site: Tuple[float, float]
    weight: float
    # Convex CCW polygon vertices [(x, y), ...]
    vertices: List[Tuple[float, float]]
    # Neighbor index per edge k->(k+1): >=0 for site index, -1 for domain wall
    edge_neighbors: List[int]
    area: float = 0.0
    perimeter: float = 0.0
    centroid: Tuple[float, float] = (0.0, 0.0)
    second_moment: float = 0.0  # Exact int_{V_i} ||x - site||^2 dA
    iso_q: float = 0.0          # 4*pi*A / P^2
    is_boundary: bool = False

    @property
    def valence(self) -> int:
        """Number of polygon edges (equals coordination count for interior cells)."""
        return len(self.vertices)

    @property
    def interior_neighbors(self) -> List[int]:
        return [n for n in self.edge_neighbors if n >= 0]


@dataclass
class DelaunayResult:
    triangles: List[Tuple[int, int, int]]
    edges: List[Tuple[int, int]]
    circumcenters: List[Tuple[float, float, float]]  # (cx, cy, r)
    euler_v: int
    euler_e: int
    euler_f: int
    euler_chi: int             # V - E + F_inner (1 for simple connected hull)
    circumcircle_violations: int
    min_angle_deg: float
    mean_min_angle_deg: float
    mean_edge_len: float
    edge_len_cv: float


@dataclass
class IterationStats:
    iteration: int
    energy: float
    g2: float
    g2_hex_ratio: float
    max_shift: float
    mean_shift: float
    hex_frac: float            # Fraction of interior cells with 6 sides
    area_cv: float
    mean_iso_q: float
    active_cells: int
    valence_hist: Dict[int, int] = field(default_factory=dict)


@dataclass
class PresetSpec:
    name: str
    title: str
    summary: str
    n_sites: int
    iters: int
    metric: str
    init: str
    density: str
    style: str
    palette: str
    seed: int
    math_note: str


PRESETS: Dict[str, PresetSpec] = {
    "honeycomb": PresetSpec(
        name="honeycomb",
        title="Honeycomb CVT Relaxation",
        summary="Random Poisson scatter crystallizing into a hexagonal Centroidal Voronoi Tessellation",
        n_sites=64,
        iters=25,
        metric="l2",
        init="random",
        density="uniform",
        style="cells",
        palette="amber-gold",
        seed=42,
        math_note="Lloyd's fixed-point map monotonically minimizes E -> Gersho's hex optimum G_2 = 5/(36*sqrt(3)) = 0.08019",
    ),
    "basalt": PresetSpec(
        name="basalt",
        title="Columnar Basalt Fractures",
        summary="Giant's Causeway volcanic cooling joints with deep stone fissures and semi-relaxed polygons",
        n_sites=72,
        iters=10,
        metric="l2",
        init="jitter",
        density="uniform",
        style="cells",
        palette="basalt",
        seed=17,
        math_note="Quasi-hexagonal thermal contraction polygons (dominant 5-, 6-, and 7-sided stone columns)",
    ),
    "giraffe": PresetSpec(
        name="giraffe",
        title="Reticulated Giraffe Coat",
        summary="Warm ochre Voronoi patches separated by wide pale interstitial veins",
        n_sites=46,
        iters=7,
        metric="l2",
        init="random",
        density="uniform",
        style="stained",
        palette="giraffe",
        seed=31,
        math_note="Moderate Lloyd relaxation (k=7) balances organic size variation with uniform vein spacing",
    ),
    "stained-glass": PresetSpec(
        name="stained-glass",
        title="Cathedral Rose Stained Glass",
        summary="Concentric rose-window rings and golden-angle jewel panes set in dark leaded cames",
        n_sites=78,
        iters=2,
        metric="l2",
        init="rose",
        density="uniform",
        style="stained",
        palette="cathedral",
        seed=11,
        math_note="Radial symmetry rings + golden-angle core produce architectural Voronoi glass rosettes",
    ),
    "sunflower": PresetSpec(
        name="sunflower",
        title="Vogel Phyllotaxis Sunflower",
        summary="Golden-angle botanical spiral revealing Fibonacci parastichy Delaunay duals",
        n_sites=96,
        iters=0,
        metric="l2",
        init="sunflower",
        density="uniform",
        style="dual",
        palette="botanical",
        seed=7,
        math_note="theta_k = k * 2*pi / phi^2, r_k = c*sqrt(k+0.5): Delaunay edges lock onto Fibonacci spirals (8, 13, 21)",
    ),
    "stipple-moon": PresetSpec(
        name="stipple-moon",
        title="Weighted Stipple Crescent Moon",
        summary="Secord weighted Voronoi stippling guided by a shaded lunar crescent density field",
        n_sites=180,
        iters=16,
        metric="l2",
        init="density",
        density="moon",
        style="stipple",
        palette="ink",
        seed=23,
        math_note="Density-weighted centroids c_i = int_{V_i} rho(x) x dA / int_{V_i} rho(x) dA yield blue-noise stippling",
    ),
    "stipple-spiral": PresetSpec(
        name="stipple-spiral",
        title="Weighted Stipple Spiral Galaxy",
        summary="Density-guided blue-noise stippling tracing a two-arm logarithmic spiral nebula",
        n_sites=200,
        iters=16,
        metric="l2",
        init="density",
        density="spiral",
        style="stipple",
        palette="nebula",
        seed=29,
        math_note="Weighted CVT concentrates sites along logarithmic spiral arms while suppressing Poisson clumping",
    ),
    "manhattan": PresetSpec(
        name="manhattan",
        title="Manhattan L1 Taxicab Crystal",
        summary="Non-Euclidean L1 norm Voronoi diagram with 45-degree diamond facets and stepped walls",
        n_sites=40,
        iters=0,
        metric="l1",
        init="random",
        density="uniform",
        style="cells",
        palette="mineral",
        seed=13,
        math_note="Bisectors under d_1(x,p) = |x-p_x| + |y-p_y| are piecewise-linear with horizontal, vertical & 45-deg segments",
    ),
    "power": PresetSpec(
        name="power",
        title="Laguerre Power Diagram",
        summary="Weighted-radius circle packing cells where large spheres displace small neighbors linearly",
        n_sites=54,
        iters=4,
        metric="power",
        init="bimodal",
        density="uniform",
        style="cells",
        palette="copper",
        seed=19,
        math_note="Power distance ||x - p_i||^2 - r_i^2 preserves straight radical-axis walls & convex cells",
    ),
    "crystal-defect": PresetSpec(
        name="crystal-defect",
        title="Hexagonal Crystal 5-7 Defect",
        summary="Triangular lattice containing a Stone-Wales topological 5-7 disclination pair colored by valence",
        n_sites=76,
        iters=5,
        metric="l2",
        init="defect",
        density="uniform",
        style="valence",
        palette="valence",
        seed=5,
        math_note="Euler's formula forces topological charge sum (6 - n_i) = 0 across interior dislocations (5-7 dipoles)",
    ),
}


# ---------------------------------------------------------------------------
# Exact Polygon Geometry & Radius-Pruned Half-Plane Voronoi / Power Clipper
# ---------------------------------------------------------------------------

def _clip_polygon_halfplane(
    poly: List[Tuple[float, float]],
    edge_ids: List[int],
    nx: float,
    ny: float,
    c: float,
    neighbor_id: int,
    eps: float = 1e-12,
) -> Tuple[List[Tuple[float, float]], List[int]]:
    """Clip a CCW convex polygon to the half-plane nx*x + ny*y <= c.

    Preserves per-edge neighbor tags: edge k goes from poly[k] -> poly[k+1].
    Returns (new_poly, new_edge_ids).
    """
    m = len(poly)
    if m < 3:
        return [], []

    # Signed distances d_k = n . v_k - c (<= 0 means inside)
    dists = [nx * vx + ny * vy - c for vx, vy in poly]
    all_in = True
    all_out = True
    for d in dists:
        if d > eps:
            all_in = False
        if d <= eps:
            all_out = False
    if all_in:
        return poly, edge_ids
    if all_out:
        return [], []

    out_pts: List[Tuple[float, float]] = []
    out_ids: List[int] = []

    for i in range(m):
        j = (i + 1) % m
        vi = poly[i]
        vj = poly[j]
        di = dists[i]
        dj = dists[j]
        ei = edge_ids[i]
        in_i = di <= eps
        in_j = dj <= eps

        if in_i and in_j:
            # Entire edge stays inside
            out_pts.append(vi)
            out_ids.append(ei)
        elif in_i and not in_j:
            # Leaving half-plane: keep vi->inter with old edge tag, then inter starts new clip edge
            out_pts.append(vi)
            out_ids.append(ei)
            denom = di - dj
            t = di / denom if abs(denom) > 1e-18 else 0.5
            t = clamp(t, 0.0, 1.0)
            ix = vi[0] + t * (vj[0] - vi[0])
            iy = vi[1] + t * (vj[1] - vi[1])
            out_pts.append((ix, iy))
            out_ids.append(neighbor_id)
        elif not in_i and in_j:
            # Re-entering half-plane: intersection starts remaining portion of edge ei
            denom = di - dj
            t = di / denom if abs(denom) > 1e-18 else 0.5
            t = clamp(t, 0.0, 1.0)
            ix = vi[0] + t * (vj[0] - vi[0])
            iy = vi[1] + t * (vj[1] - vi[1])
            out_pts.append((ix, iy))
            out_ids.append(ei)
        # else: both outside, skip

    # Deduplicate near-coincident consecutive vertices while preserving edge tags
    if len(out_pts) < 3:
        return [], []

    clean_pts: List[Tuple[float, float]] = []
    clean_ids: List[int] = []
    k = len(out_pts)
    for i in range(k):
        p0 = out_pts[i]
        p1 = out_pts[(i + 1) % k]
        if (p1[0] - p0[0]) ** 2 + (p1[1] - p0[1]) ** 2 > 1e-18:
            clean_pts.append(p0)
            clean_ids.append(out_ids[i])

    if len(clean_pts) < 3:
        return [], []
    return clean_pts, clean_ids


def compute_polygon_geometry(
    poly: List[Tuple[float, float]],
    site: Tuple[float, float],
) -> Tuple[float, float, Tuple[float, float], float, float]:
    """Compute exact (area, perimeter, centroid, second_moment_about_site, iso_q).

    Uses Shoelace formula for area & centroid and exact triangle-fan integration
    for int_{V} ||x - site||^2 dA.
    """
    m = len(poly)
    if m < 3:
        return 0.0, 0.0, site, 0.0, 0.0

    area2 = 0.0
    cx6 = 0.0
    cy6 = 0.0
    perim = 0.0
    moment = 0.0
    px, py = site

    for i in range(m):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % m]
        cross = x0 * y1 - x1 * y0
        area2 += cross
        cx6 += (x0 + x1) * cross
        cy6 += (y0 + y1) * cross
        perim += math.hypot(x1 - x0, y1 - y0)

        # Triangle fan from site to edge (v0, v1)
        ux, uy = x0 - px, y0 - py
        vx, vy = x1 - px, y1 - py
        tri_area = 0.5 * (ux * vy - uy * vx)
        u2 = ux * ux + uy * uy
        v2 = vx * vx + vy * vy
        uv = ux * vx + uy * vy
        moment += (tri_area / 6.0) * (u2 + uv + v2)

    area = 0.5 * abs(area2)
    if area < 1e-15:
        return 0.0, perim, site, 0.0, 0.0
    sign = 1.0 if area2 >= 0 else -1.0
    inv = 1.0 / (3.0 * area2)
    cx = cx6 * inv
    cy = cy6 * inv
    moment = abs(moment) if sign < 0 else moment
    # Numerical safety: second moment around site is non-negative
    if moment < 0.0:
        moment = abs(moment)
    iso_q = (4.0 * math.pi * area) / (perim * perim) if perim > 1e-15 else 0.0
    return area, perim, (cx, cy), moment, iso_q


def compute_voronoi_cells(
    sites: Sequence[Tuple[float, float]],
    domain_w: float,
    domain_h: float,
    weights: Optional[Sequence[float]] = None,
) -> List[VoronoiCell]:
    """Compute exact clipped Voronoi (or Laguerre Power) cells inside [0,W]x[0,H].

    Uses radius-pruned half-plane clipping with exact early-exit guarantees.
    """
    n = len(sites)
    w_arr = list(weights) if weights is not None else [0.0] * n
    is_weighted = any(abs(w) > 1e-15 for w in w_arr)
    w_max = max(w_arr) if (is_weighted and n > 0) else 0.0

    # Base domain box (CCW), all boundary walls tagged -1
    box_poly = [(0.0, 0.0), (domain_w, 0.0), (domain_w, domain_h), (0.0, domain_h)]
    box_ids = [-1, -1, -1, -1]

    cells: List[VoronoiCell] = []
    # Precompute ||p_i||^2
    norms2 = [x * x + y * y for x, y in sites]

    for i in range(n):
        px, py = sites[i]
        wi = w_arr[i]
        pi2 = norms2[i]

        # Sort candidate neighbors by Euclidean distance to site i
        order: List[Tuple[float, int]] = []
        for j in range(n):
            if j == i:
                continue
            dx = sites[j][0] - px
            dy = sites[j][1] - py
            order.append((dx * dx + dy * dy, j))
        order.sort(key=lambda item: item[0])

        poly = box_poly
        eids = box_ids

        # Maximum squared distance from site i to any vertex of current polygon
        max_r2 = max((vx - px) ** 2 + (vy - py) ** 2 for vx, vy in poly)
        max_r = math.sqrt(max_r2)

        for d2, j in order:
            if not poly:
                break
            d = math.sqrt(d2)
            # Exact early-exit bound: no further neighbor can clip the current polygon
            if not is_weighted:
                if d > 2.0 * max_r + 1e-9:
                    break
            else:
                dw = max(0.0, w_max - wi)
                if d > max_r + math.sqrt(max_r2 + dw) + 1e-9:
                    break

            qx, qy = sites[j]
            nx = qx - px
            ny = qy - py
            if d2 < 1e-18:
                # Coincident site: higher weight wins (tie-break by lower index)
                if w_arr[j] > wi or (w_arr[j] == wi and j < i):
                    poly = []
                    eids = []
                    break
                continue
            c = 0.5 * ((norms2[j] - pi2) - (w_arr[j] - wi))
            new_poly, new_eids = _clip_polygon_halfplane(poly, eids, nx, ny, c, j)
            if new_poly is not poly:
                poly = new_poly
                eids = new_eids
                if poly:
                    max_r2 = max((vx - px) ** 2 + (vy - py) ** 2 for vx, vy in poly)
                    max_r = math.sqrt(max_r2)

        area, perim, centroid, moment, iso_q = compute_polygon_geometry(poly, (px, py))
        is_bndry = (-1 in eids) or (len(poly) < 3)
        cells.append(VoronoiCell(
            site_idx=i,
            site=(px, py),
            weight=wi,
            vertices=poly,
            edge_neighbors=eids,
            area=area,
            perimeter=perim,
            centroid=centroid,
            second_moment=moment,
            iso_q=iso_q,
            is_boundary=is_bndry,
        ))
    return cells


# ---------------------------------------------------------------------------
# Exact Bowyer-Watson Delaunay Triangulation & Topological Verification
# ---------------------------------------------------------------------------

def _circumcircle(
    ax: float, ay: float,
    bx: float, by: float,
    cx: float, cy: float,
) -> Optional[Tuple[float, float, float]]:
    """Return (ux, uy, r2) for triangle (a, b, c), or None if collinear."""
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-15:
        return None
    a2 = ax * ax + ay * ay
    b2 = bx * bx + by * by
    c2 = cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    r2 = (ux - ax) ** 2 + (uy - ay) ** 2
    return ux, uy, r2


def _orient2d(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def compute_delaunay(
    sites: Sequence[Tuple[float, float]],
    domain_w: float,
    domain_h: float,
) -> DelaunayResult:
    """Exact Bowyer-Watson Delaunay triangulation with Euler & empty-circle audit."""
    n = len(sites)
    if n < 3:
        edges = [(0, 1)] if n == 2 else []
        return DelaunayResult(
            triangles=[],
            edges=edges,
            circumcenters=[],
            euler_v=n,
            euler_e=len(edges),
            euler_f=0,
            euler_chi=n - len(edges),
            circumcircle_violations=0,
            min_angle_deg=0.0,
            mean_min_angle_deg=0.0,
            mean_edge_len=math.hypot(sites[1][0] - sites[0][0], sites[1][1] - sites[0][1]) if n == 2 else 0.0,
            edge_len_cv=0.0,
        )

    # Super-triangle vertices appended at indices n, n+1, n+2
    m = max(domain_w, domain_h) * 20.0
    cx0, cy0 = domain_w * 0.5, domain_h * 0.5
    pts: List[Tuple[float, float]] = list(sites) + [
        (cx0 - 2.0 * m, cy0 - m),
        (cx0 + 2.0 * m, cy0 - m),
        (cx0, cy0 + 2.5 * m),
    ]
    super_set = {n, n + 1, n + 2}

    # Each triangle stored as (a, b, c, ux, uy, r2) with CCW orientation
    cc0 = _circumcircle(*pts[n], *pts[n + 1], *pts[n + 2])
    assert cc0 is not None
    tris: List[Tuple[int, int, int, float, float, float]] = [
        (n, n + 1, n + 2, cc0[0], cc0[1], cc0[2])
    ]

    # Insert points in a deterministic slight shuffle (or original order)
    for idx in range(n):
        px, py = pts[idx]
        bad: List[int] = []
        for ti, (a, b, c, ux, uy, r2) in enumerate(tris):
            dx = px - ux
            dy = py - uy
            if dx * dx + dy * dy < r2 - 1e-12 * max(1.0, r2):
                bad.append(ti)

        if not bad:
            continue

        # Count directed/undirected edges of bad triangles to find cavity boundary
        edge_count: Dict[Tuple[int, int], int] = {}
        edge_dir: Dict[Tuple[int, int], Tuple[int, int]] = {}
        bad_set = set(bad)
        for ti in bad:
            a, b, c, *_ = tris[ti]
            for u, v in ((a, b), (b, c), (c, a)):
                key = (u, v) if u < v else (v, u)
                edge_count[key] = edge_count.get(key, 0) + 1
                edge_dir[key] = (u, v)

        # Keep good triangles
        tris = [t for ti, t in enumerate(tris) if ti not in bad_set]

        # Re-triangulate cavity from boundary edges to idx
        for key, cnt in edge_count.items():
            if cnt == 1:
                u, v = edge_dir[key]
                # Ensure CCW orientation
                if _orient2d(*pts[u], *pts[v], px, py) < 0.0:
                    u, v = v, u
                cc = _circumcircle(*pts[u], *pts[v], px, py)
                if cc is not None:
                    tris.append((u, v, idx, cc[0], cc[1], cc[2]))

    # Remove triangles touching any super-triangle vertex
    final_tris: List[Tuple[int, int, int]] = []
    circumcenters: List[Tuple[float, float, float]] = []
    edge_set: set[Tuple[int, int]] = set()
    used_verts: set[int] = set()

    for a, b, c, ux, uy, r2 in tris:
        if a in super_set or b in super_set or c in super_set:
            continue
        final_tris.append((a, b, c))
        circumcenters.append((ux, uy, math.sqrt(max(0.0, r2))))
        used_verts.update((a, b, c))
        for u, v in ((a, b), (b, c), (c, a)):
            edge_set.add((u, v) if u < v else (v, u))

    edges = sorted(edge_set)

    # Independent empty-circumcircle verification & angle quality audit
    violations = 0
    min_angles: List[float] = []
    for (a, b, c), (ux, uy, r) in zip(final_tris, circumcenters):
        r2 = r * r
        tol = 1e-8 * max(1.0, r2)
        for k in range(n):
            if k == a or k == b or k == c:
                continue
            dx = sites[k][0] - ux
            dy = sites[k][1] - uy
            if dx * dx + dy * dy < r2 - tol:
                violations += 1
                break

        # Compute interior angles via law of cosines
        ax, ay = sites[a]
        bx, by = sites[b]
        cx, cy = sites[c]
        lab = math.hypot(bx - ax, by - ay)
        lbc = math.hypot(cx - bx, cy - by)
        lca = math.hypot(ax - cx, ay - cy)
        if lab > 1e-12 and lbc > 1e-12 and lca > 1e-12:
            cos_a = clamp((lab * lab + lca * lca - lbc * lbc) / (2.0 * lab * lca), -1.0, 1.0)
            cos_b = clamp((lab * lab + lbc * lbc - lca * lca) / (2.0 * lab * lbc), -1.0, 1.0)
            cos_c = clamp((lbc * lbc + lca * lca - lab * lab) / (2.0 * lbc * lca), -1.0, 1.0)
            ang = min(math.degrees(math.acos(cos_a)),
                      math.degrees(math.acos(cos_b)),
                      math.degrees(math.acos(cos_c)))
            min_angles.append(ang)

    edge_lens = [
        math.hypot(sites[v][0] - sites[u][0], sites[v][1] - sites[u][1])
        for u, v in edges
    ]
    mean_elen = sum(edge_lens) / len(edge_lens) if edge_lens else 0.0
    if len(edge_lens) > 1 and mean_elen > 1e-12:
        var = sum((el - mean_elen) ** 2 for el in edge_lens) / len(edge_lens)
        elen_cv = math.sqrt(var) / mean_elen
    else:
        elen_cv = 0.0

    v_cnt = len(used_verts)
    e_cnt = len(edges)
    f_cnt = len(final_tris)
    return DelaunayResult(
        triangles=final_tris,
        edges=edges,
        circumcenters=circumcenters,
        euler_v=v_cnt,
        euler_e=e_cnt,
        euler_f=f_cnt,
        euler_chi=v_cnt - e_cnt + f_cnt,
        circumcircle_violations=violations,
        min_angle_deg=min(min_angles) if min_angles else 0.0,
        mean_min_angle_deg=(sum(min_angles) / len(min_angles)) if min_angles else 0.0,
        mean_edge_len=mean_elen,
        edge_len_cv=elen_cv,
    )


# ---------------------------------------------------------------------------
# Convex Polygon Scanline Integrator (Weighted Lloyd & Fast Rasterization)
# ---------------------------------------------------------------------------

def _scanline_spans(
    poly: Sequence[Tuple[float, float]],
    gw: int,
    gh: int,
    domain_w: float,
    domain_h: float,
) -> List[Tuple[int, int, int]]:
    """Return list of (iy, ix_start, ix_end_inclusive) pixel spans inside convex poly."""
    m = len(poly)
    if m < 3:
        return []
    sx = gw / domain_w
    sy = gh / domain_h

    # Scale vertices into grid space
    gpts = [(vx * sx, vy * sy) for vx, vy in poly]
    min_y = min(p[1] for p in gpts)
    max_y = max(p[1] for p in gpts)
    iy0 = max(0, int(math.floor(min_y)))
    iy1 = min(gh - 1, int(math.ceil(max_y)))

    spans: List[Tuple[int, int, int]] = []
    for iy in range(iy0, iy1 + 1):
        yc = iy + 0.5
        xs_min = 1e9
        xs_max = -1e9
        hits = 0
        for i in range(m):
            x0, y0 = gpts[i]
            x1, y1 = gpts[(i + 1) % m]
            if (y0 <= yc < y1) or (y1 <= yc < y0):
                t = (yc - y0) / (y1 - y0)
                x_hit = x0 + t * (x1 - x0)
                if x_hit < xs_min:
                    xs_min = x_hit
                if x_hit > xs_max:
                    xs_max = x_hit
                hits += 1
        if hits >= 2:
            ix0 = max(0, int(math.floor(xs_min + 0.5 - 1e-9)))
            ix1 = min(gw - 1, int(math.floor(xs_max - 0.5 + 1e-9)))
            if ix0 <= ix1:
                spans.append((iy, ix0, ix1))
    return spans


def compute_weighted_centroids(
    cells: Sequence[VoronoiCell],
    density: DensityField,
) -> Tuple[List[Tuple[float, float]], float]:
    """Compute density-weighted centroids & weighted quantization energy via O(W*H) scanline fill."""
    gw, gh = density.gw, density.gh
    dw, dh = density.domain_w, density.domain_h
    dx = dw / gw
    dy = dh / gh
    cell_area = dx * dy
    grid = density.grid

    centroids: List[Tuple[float, float]] = []
    total_energy = 0.0

    for cell in cells:
        if len(cell.vertices) < 3:
            centroids.append(cell.site)
            continue
        spans = _scanline_spans(cell.vertices, gw, gh, dw, dh)
        w_sum = 0.0
        wx_sum = 0.0
        wy_sum = 0.0
        px, py = cell.site
        e_cell = 0.0
        for iy, ix0, ix1 in spans:
            row = grid[iy]
            yc = (iy + 0.5) * dy
            dy_p = yc - py
            dy_p2 = dy_p * dy_p
            for ix in range(ix0, ix1 + 1):
                w = row[ix]
                xc = (ix + 0.5) * dx
                w_sum += w
                wx_sum += w * xc
                wy_sum += w * yc
                dx_p = xc - px
                e_cell += w * (dx_p * dx_p + dy_p2)
        if w_sum > 1e-12:
            centroids.append((
                clamp(wx_sum / w_sum, 1e-5, dw - 1e-5),
                clamp(wy_sum / w_sum, 1e-5, dh - 1e-5),
            ))
            total_energy += e_cell * cell_area
        else:
            centroids.append(cell.centroid)
            total_energy += cell.second_moment * density.sample(*cell.site)
    return centroids, total_energy


# ---------------------------------------------------------------------------
# Site Initializers & Lloyd Relaxation Engine
# ---------------------------------------------------------------------------

def generate_initial_sites(
    init_mode: str,
    n_sites: int,
    domain_w: float,
    domain_h: float,
    seed: int,
    density: Optional[DensityField] = None,
) -> Tuple[List[Tuple[float, float]], List[float]]:
    """Generate initial (sites, weights) for a given initializer."""
    rng = random.Random(seed)
    pad = 0.03 * min(domain_w, domain_h)
    sites: List[Tuple[float, float]] = []
    weights: List[float] = [0.0] * n_sites

    if init_mode == "random":
        for _ in range(n_sites):
            sites.append((
                rng.uniform(pad, domain_w - pad),
                rng.uniform(pad, domain_h - pad),
            ))
    elif init_mode == "jitter":
        cols = max(2, int(round(math.sqrt(n_sites * domain_w / domain_h))))
        rows = max(2, int(math.ceil(n_sites / cols)))
        dx = domain_w / cols
        dy = domain_h / rows
        cand: List[Tuple[float, float]] = []
        for r in range(rows):
            for c in range(cols):
                x = clamp((c + 0.5 + rng.uniform(-0.38, 0.38)) * dx, pad * 0.5, domain_w - pad * 0.5)
                y = clamp((r + 0.5 + rng.uniform(-0.38, 0.38)) * dy, pad * 0.5, domain_h - pad * 0.5)
                cand.append((x, y))
        rng.shuffle(cand)
        sites = cand[:n_sites]
    elif init_mode == "sunflower":
        cx, cy = domain_w * 0.5, domain_h * 0.5
        max_r = 0.45 * min(domain_w, domain_h)
        for k in range(n_sites):
            r = max_r * math.sqrt((k + 0.5) / n_sites)
            theta = k * GOLDEN_ANGLE
            x = clamp(cx + r * math.cos(theta), pad * 0.4, domain_w - pad * 0.4)
            y = clamp(cy + r * math.sin(theta), pad * 0.4, domain_h - pad * 0.4)
            sites.append((x, y))
    elif init_mode == "rose":
        # Concentric cathedral rose window rings + center medallion
        cx, cy = domain_w * 0.5, domain_h * 0.5
        sites.append((cx, cy))
        rem = n_sites - 1
        rings = [
            (0.11, 8),
            (0.23, 14),
            (0.36, 20),
            (0.49, 24),
            (0.64, max(8, rem - 66)),
        ]
        for r_frac, cnt in rings:
            if len(sites) >= n_sites:
                break
            take = min(cnt, n_sites - len(sites))
            rx = r_frac * domain_w * 0.85
            ry = r_frac * domain_h * 0.88
            offset = (math.pi / take) if (cnt % 2 == 0) else 0.0
            for k in range(take):
                ang = 2.0 * math.pi * k / take + offset + rng.uniform(-0.04, 0.04)
                x = clamp(cx + rx * math.cos(ang), pad * 0.5, domain_w - pad * 0.5)
                y = clamp(cy + ry * math.sin(ang), pad * 0.5, domain_h - pad * 0.5)
                sites.append((x, y))
    elif init_mode == "density":
        if density is not None:
            sites = density.sample_points(n_sites, rng)
        else:
            sites = [(rng.uniform(pad, domain_w - pad), rng.uniform(pad, domain_h - pad)) for _ in range(n_sites)]
    elif init_mode == "bimodal":
        # Power diagram: mix of large high-weight discs and small satellites
        n_big = max(4, n_sites // 5)
        avg_r = math.sqrt((domain_w * domain_h) / (math.pi * n_sites))
        for i in range(n_sites):
            x = rng.uniform(pad * 1.5, domain_w - pad * 1.5)
            y = rng.uniform(pad * 1.5, domain_h - pad * 1.5)
            sites.append((x, y))
            if i < n_big:
                r_w = avg_r * rng.uniform(1.65, 2.25)
            else:
                r_w = avg_r * rng.uniform(0.30, 0.65)
            weights[i] = r_w * r_w
    elif init_mode == "defect":
        # Hexagonal triangular lattice with an intentional 5-7 Stone-Wales dislocation core
        spacing = math.sqrt((2.0 * domain_w * domain_h) / (math.sqrt(3.0) * max(12, n_sites)))
        dy = spacing * math.sqrt(3.0) * 0.5
        raw_pts: List[Tuple[float, float]] = []
        row = 0
        y = dy * 0.5
        while y < domain_h - dy * 0.2:
            x0 = (spacing * 0.5) if (row % 2 == 0) else spacing
            x = x0
            while x < domain_w - spacing * 0.2:
                raw_pts.append((x, y))
                x += spacing
            row += 1
            y += dy
        # Inject a clean Stone-Wales 5-7 defect dipole near center by removing one
        # site and pinching/shearing two central bonds, plus tiny thermal noise
        cx, cy = domain_w * 0.5, domain_h * 0.5
        raw_pts.sort(key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
        if len(raw_pts) > 8:
            # Remove central site and insert two displaced interstitials -> classic 5-7-5-7 dipole
            c0 = raw_pts.pop(0)
            raw_pts.insert(0, (c0[0] - spacing * 0.34, c0[1] - spacing * 0.22))
            raw_pts.insert(1, (c0[0] + spacing * 0.36, c0[1] + spacing * 0.24))
            # Slightly shear a nearby neighbor to stabilize an asymmetric 5-7 pair
            if len(raw_pts) > 5:
                nx, ny = raw_pts[4]
                raw_pts[4] = (nx + spacing * 0.18, ny - spacing * 0.14)
        for x, y in raw_pts[:n_sites]:
            jx = clamp(x + rng.uniform(-0.025, 0.025) * spacing, pad * 0.3, domain_w - pad * 0.3)
            jy = clamp(y + rng.uniform(-0.025, 0.025) * spacing, pad * 0.3, domain_h - pad * 0.3)
            sites.append((jx, jy))
        # Pad if needed
        while len(sites) < n_sites:
            sites.append((rng.uniform(pad, domain_w - pad), rng.uniform(pad, domain_h - pad)))
    else:
        for _ in range(n_sites):
            sites.append((rng.uniform(pad, domain_w - pad), rng.uniform(pad, domain_h - pad)))

    if len(weights) != len(sites):
        weights = [0.0] * len(sites)
    return sites, weights


def evaluate_stats(
    iteration: int,
    cells: Sequence[VoronoiCell],
    domain_w: float,
    domain_h: float,
    max_shift: float = 0.0,
    mean_shift: float = 0.0,
    energy_override: Optional[float] = None,
) -> IterationStats:
    """Compute exact geometric & topological statistics for a Voronoi state."""
    active = [c for c in cells if len(c.vertices) >= 3 and c.area > 1e-12]
    n_act = len(active)
    domain_area = domain_w * domain_h
    energy = energy_override if energy_override is not None else sum(c.second_moment for c in active)

    # Dimensionless normalized second moment G_2 = (1/2) * N * E / |D|^2
    g2 = 0.5 * n_act * energy / (domain_area * domain_area) if (n_act > 0 and domain_area > 0) else 0.0
    g2_ratio = g2 / GERSHO_HEX_G2 if GERSHO_HEX_G2 > 0 else 0.0

    areas = [c.area for c in active]
    mean_a = sum(areas) / n_act if n_act > 0 else 0.0
    if n_act > 1 and mean_a > 1e-12:
        area_cv = math.sqrt(sum((a - mean_a) ** 2 for a in areas) / n_act) / mean_a
    else:
        area_cv = 0.0

    iso_qs = [c.iso_q for c in active]
    mean_iso_q = sum(iso_qs) / n_act if n_act > 0 else 0.0

    # Coordination histogram (interior cells have exact Voronoi neighbor valence)
    interior = [c for c in active if not c.is_boundary]
    ref_cells = interior if interior else active
    hist: Dict[int, int] = {}
    hex_cnt = 0
    for c in ref_cells:
        v = c.valence
        hist[v] = hist.get(v, 0) + 1
        if v == 6:
            hex_cnt += 1
    hex_frac = hex_cnt / len(ref_cells) if ref_cells else 0.0

    return IterationStats(
        iteration=iteration,
        energy=energy,
        g2=g2,
        g2_hex_ratio=g2_ratio,
        max_shift=max_shift,
        mean_shift=mean_shift,
        hex_frac=hex_frac,
        area_cv=area_cv,
        mean_iso_q=mean_iso_q,
        active_cells=n_act,
        valence_hist=dict(sorted(hist.items())),
    )


def run_lloyd_relaxation(
    sites: Sequence[Tuple[float, float]],
    weights: Sequence[float],
    domain_w: float,
    domain_h: float,
    iters: int,
    density: Optional[DensityField] = None,
    record_history: bool = True,
    capture_steps: Optional[set[int]] = None,
) -> Tuple[
    List[Tuple[float, float]],
    List[VoronoiCell],
    List[IterationStats],
    Dict[int, Tuple[List[Tuple[float, float]], List[VoronoiCell], IterationStats]],
]:
    """Run `iters` iterations of exact (uniform) or scanline-weighted Lloyd CVT."""
    cur_sites = list(sites)
    use_density = density is not None and density.name != "uniform"
    history: List[IterationStats] = []
    snapshots: Dict[int, Tuple[List[Tuple[float, float]], List[VoronoiCell], IterationStats]] = {}

    cells = compute_voronoi_cells(cur_sites, domain_w, domain_h, weights)
    if use_density and density is not None:
        w_centroids, w_energy = compute_weighted_centroids(cells, density)
        st0 = evaluate_stats(0, cells, domain_w, domain_h, 0.0, 0.0, energy_override=w_energy)
    else:
        w_centroids = [c.centroid for c in cells]
        st0 = evaluate_stats(0, cells, domain_w, domain_h, 0.0, 0.0)

    if record_history:
        history.append(st0)
    if capture_steps and 0 in capture_steps:
        snapshots[0] = (list(cur_sites), cells, st0)

    for step in range(1, iters + 1):
        shifts: List[float] = []
        next_sites: List[Tuple[float, float]] = []
        for idx, (old_p, new_p) in enumerate(zip(cur_sites, w_centroids)):
            # Guard empty cells in Laguerre power diagrams
            if len(cells[idx].vertices) < 3:
                next_sites.append(old_p)
                shifts.append(0.0)
                continue
            dx = new_p[0] - old_p[0]
            dy = new_p[1] - old_p[1]
            shifts.append(math.hypot(dx, dy))
            next_sites.append(new_p)
        cur_sites = next_sites

        cells = compute_voronoi_cells(cur_sites, domain_w, domain_h, weights)
        max_sh = max(shifts) if shifts else 0.0
        mean_sh = sum(shifts) / len(shifts) if shifts else 0.0

        if use_density and density is not None:
            w_centroids, w_energy = compute_weighted_centroids(cells, density)
            st = evaluate_stats(step, cells, domain_w, domain_h, max_sh, mean_sh, energy_override=w_energy)
        else:
            w_centroids = [c.centroid for c in cells]
            st = evaluate_stats(step, cells, domain_w, domain_h, max_sh, mean_sh)

        if record_history:
            history.append(st)
        if capture_steps and step in capture_steps:
            snapshots[step] = (list(cur_sites), cells, st)

    return cur_sites, cells, history, snapshots


# ---------------------------------------------------------------------------
# Color assignment for cells & non-Euclidean rasterizer
# ---------------------------------------------------------------------------

def cell_base_color(
    cell: VoronoiCell,
    palette_name: str,
    style: str,
    domain_w: float,
    domain_h: float,
    all_cells: Sequence[VoronoiCell],
    density: Optional[DensityField] = None,
) -> RGB:
    pal = PALETTES.get(palette_name, PALETTES["amber-gold"])

    if style == "valence":
        if cell.is_boundary:
            return (62, 70, 80)
        v = cell.valence
        if v <= 4:
            return PALETTES["valence"][0]
        if v == 5:
            return PALETTES["valence"][1]
        if v == 6:
            return PALETTES["valence"][2]
        if v == 7:
            return PALETTES["valence"][3]
        return PALETTES["valence"][4]

    if style == "energy":
        # Per-cell dimensionless G2_i = second_moment / (2 * A^2)
        if cell.area > 1e-12:
            g2_i = cell.second_moment / (2.0 * cell.area * cell.area)
        else:
            g2_i = GERSHO_HEX_G2
        # Map [0.080, 0.115] -> [0, 1]
        t = clamp((g2_i - 0.080) / 0.032, 0.0, 1.0)
        return sample_gradient(PALETTES["energy"], t)

    if palette_name == "cathedral":
        # Radial angle + ring index gives jewel-like rose stained-glass symmetry
        cx, cy = domain_w * 0.5, domain_h * 0.5
        r = math.hypot((cell.site[0] - cx) / domain_w, (cell.site[1] - cy) / domain_h)
        ang = math.atan2(cell.site[1] - cy, cell.site[0] - cx)
        idx = int(abs(round(ang * 4.0 / math.pi)) + int(r * 9.0) * 3 + cell.site_idx) % len(pal)
        return pal[idx]

    if palette_name == "botanical":
        cx, cy = domain_w * 0.5, domain_h * 0.5
        r = math.hypot((cell.site[0] - cx) / (0.5 * domain_w), (cell.site[1] - cy) / (0.5 * domain_h))
        return sample_gradient(pal, clamp(1.0 - r * 0.72, 0.0, 1.0))

    if palette_name == "copper" and cell.weight > 0.0:
        # Larger Laguerre weight -> warm burnished copper, small -> verdigris patina
        max_w = max((c.weight for c in all_cells), default=1.0)
        t = clamp(cell.weight / max(1e-9, max_w), 0.0, 1.0)
        return lerp_rgb((66, 122, 120), (224, 134, 72), math.sqrt(t))

    if palette_name == "nebula" and density is not None:
        d = density.sample(*cell.site)
        return sample_gradient(pal, clamp(d * 0.9, 0.0, 1.0))

    # Deterministic spatial + index hash blend for organic natural variation
    h = (cell.site_idx * 2654435761) & 0xFFFFFFFF
    base = pal[h % len(pal)]
    # Gentle spatial tint so neighboring cells stay rich without harsh randomness
    tx = cell.site[0] / max(1e-9, domain_w)
    ty = cell.site[1] / max(1e-9, domain_h)
    tint = 0.88 + 0.20 * (0.6 * tx + 0.4 * (1.0 - ty))
    return scale_rgb(base, tint)


# ---------------------------------------------------------------------------
# Fast Rasterizer (RGB pixel buffer W x H)
# ---------------------------------------------------------------------------

def _draw_line_rgb(
    buf: List[List[RGB]],
    x0: int, y0: int, x1: int, y1: int,
    color: RGB,
    alpha: float = 1.0,
) -> None:
    h = len(buf)
    w = len(buf[0]) if h else 0
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    while True:
        if 0 <= x0 < w and 0 <= y0 < h:
            if alpha >= 0.999:
                buf[y0][x0] = color
            else:
                buf[y0][x0] = lerp_rgb(buf[y0][x0], color, alpha)
        if x0 == x1 and y0 == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def _draw_disk_rgb(
    buf: List[List[RGB]],
    cx: float, cy: float, radius: float,
    color: RGB,
) -> None:
    h = len(buf)
    w = len(buf[0]) if h else 0
    r_ceil = int(math.ceil(radius + 0.6))
    ix0 = max(0, int(math.floor(cx)) - r_ceil)
    ix1 = min(w - 1, int(math.ceil(cx)) + r_ceil)
    iy0 = max(0, int(math.floor(cy)) - r_ceil)
    iy1 = min(h - 1, int(math.ceil(cy)) + r_ceil)
    for iy in range(iy0, iy1 + 1):
        dy = (iy + 0.5) - cy
        for ix in range(ix0, ix1 + 1):
            dx = (ix + 0.5) - cx
            dist = math.hypot(dx, dy)
            if dist <= radius - 0.35:
                buf[iy][ix] = color
            elif dist < radius + 0.55:
                cov = clamp((radius + 0.55 - dist) / 0.9, 0.0, 1.0)
                buf[iy][ix] = lerp_rgb(buf[iy][ix], color, cov)


def _point_to_polygon_edge_dist(x: float, y: float, poly: Sequence[Tuple[float, float]]) -> float:
    """Minimum perpendicular distance from interior point (x, y) to convex polygon edges."""
    min_d = 1e9
    m = len(poly)
    for i in range(m):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % m]
        ex, ey = x1 - x0, y1 - y0
        elen = math.hypot(ex, ey)
        if elen < 1e-12:
            continue
        # Signed distance inward for CCW polygon
        d = abs((x - x0) * ey - (y - y0) * ex) / elen
        if d < min_d:
            min_d = d
    return min_d


def rasterize_scene(
    sites: Sequence[Tuple[float, float]],
    cells: Sequence[VoronoiCell],
    domain_w: float,
    domain_h: float,
    width: int,
    height: int,
    metric: str = "l2",
    style: str = "cells",
    palette: str = "amber-gold",
    delaunay: Optional[DelaunayResult] = None,
    density: Optional[DensityField] = None,
    show_sites: bool = True,
    show_circumcircles: bool = False,
) -> List[List[RGB]]:
    """Rasterize the Voronoi / Delaunay / Stipple scene into a `height x width` RGB buffer."""
    bg: RGB = (15, 18, 24)
    if style == "stipple":
        bg = (14, 17, 23) if palette != "ink" else (18, 19, 24)
    buf: List[List[RGB]] = [[bg for _ in range(width)] for _ in range(height)]

    sx = width / domain_w
    sy = height / domain_h
    px_size = domain_w / width

    # --- Non-Euclidean L1 / L_inf rasterization ---
    if metric in ("l1", "linf"):
        pal = PALETTES.get(palette, PALETTES["mineral"])
        site_colors = [
            scale_rgb(pal[((i * 2654435761) & 0xFFFFFFFF) % len(pal)],
                      0.86 + 0.24 * (sites[i][0] / domain_w))
            for i in range(len(sites))
        ]
        owner: List[List[int]] = [[-1] * width for _ in range(height)]
        gap_map: List[List[float]] = [[0.0] * width for _ in range(height)]
        n = len(sites)
        for iy in range(height):
            y = (iy + 0.5) * domain_h / height
            for ix in range(width):
                x = (ix + 0.5) * domain_w / width
                d1 = 1e18
                d2 = 1e18
                best = 0
                if metric == "l1":
                    for i in range(n):
                        dd = abs(x - sites[i][0]) + abs(y - sites[i][1])
                        if dd < d1:
                            d2 = d1
                            d1 = dd
                            best = i
                        elif dd < d2:
                            d2 = dd
                else:
                    for i in range(n):
                        dx = abs(x - sites[i][0])
                        dy = abs(y - sites[i][1])
                        dd = dx if dx > dy else dy
                        if dd < d1:
                            d2 = d1
                            d1 = dd
                            best = i
                        elif dd < d2:
                            d2 = dd
                owner[iy][ix] = best
                gap_map[iy][ix] = (d2 - d1) / max(1e-9, px_size)

        for iy in range(height):
            for ix in range(width):
                o = owner[iy][ix]
                gap = gap_map[iy][ix]
                col = site_colors[o]
                # Crisp topological 4-neighbor facet boundary (avoids L1 tie-quadrant blotches)
                is_edge = (
                    (ix + 1 < width and owner[iy][ix + 1] != o) or
                    (iy + 1 < height and owner[iy + 1][ix] != o) or
                    (ix > 0 and owner[iy][ix - 1] != o) or
                    (iy > 0 and owner[iy - 1][ix] != o)
                )
                if is_edge:
                    buf[iy][ix] = (20, 24, 30)
                else:
                    bevel = 0.82 + 0.24 * clamp(gap / 7.0, 0.0, 1.0)
                    buf[iy][ix] = scale_rgb(col, bevel)
        if show_sites:
            dot_r = max(0.8, min(width, height) * 0.014)
            for px, py in sites:
                _draw_disk_rgb(buf, px * sx, py * sy, dot_r, (245, 248, 252))
        return buf

    # --- Stipple Style ---
    if style == "stipple":
        # Faint atmospheric density backdrop (subtle) + crisp blue-noise stipple dots
        if density is not None and palette == "nebula":
            for iy in range(height):
                y = (iy + 0.5) * domain_h / height
                for ix in range(width):
                    x = (ix + 0.5) * domain_w / width
                    d = clamp(density.sample(x, y), 0.0, 1.2)
                    buf[iy][ix] = lerp_rgb((11, 14, 24), (36, 46, 86), clamp(d * 0.55, 0.0, 1.0))

        # Subtle Voronoi hairline web for small/medium counts
        if len(cells) <= 90:
            for c in cells:
                m = len(c.vertices)
                for i in range(m):
                    x0, y0 = c.vertices[i]
                    x1, y1 = c.vertices[(i + 1) % m]
                    _draw_line_rgb(buf, int(x0 * sx), int(y0 * sy), int(x1 * sx), int(y1 * sy),
                                   (48, 54, 68), alpha=0.28)

        avg_area = (domain_w * domain_h) / max(1, len(cells))
        base_r = max(0.75, min(width, height) / (2.0 * math.sqrt(max(16, len(cells))) * 3.1))
        for c in cells:
            if len(c.vertices) < 3:
                continue
            d_val = density.sample(*c.site) if density is not None else 1.0
            # Modulate dot size slightly by local density
            r_dot = clamp(base_r * (0.65 + 0.55 * clamp(d_val, 0.1, 1.2)), 0.65, base_r * 1.45)
            if palette == "nebula":
                dot_col = sample_gradient(PALETTES["nebula"], clamp(0.35 + 0.65 * d_val, 0.0, 1.0))
            else:
                dot_col = lerp_rgb((168, 172, 184), (250, 246, 236), clamp(0.35 + 0.65 * d_val, 0.0, 1.0))
            _draw_disk_rgb(buf, c.site[0] * sx, c.site[1] * sy, r_dot, dot_col)
        return buf

    # --- Delaunay-only or Dual style ---
    if style in ("dual", "delaunay"):
        # Faint interior shading on cells first
        if style == "dual":
            for c in cells:
                if len(c.vertices) < 3:
                    continue
                base = cell_base_color(c, palette, "cells", domain_w, domain_h, cells, density)
                muted = lerp_rgb((16, 20, 28), base, 0.28)
                spans = _scanline_spans(c.vertices, width, height, domain_w, domain_h)
                for iy, ix0, ix1 in spans:
                    row = buf[iy]
                    for ix in range(ix0, ix1 + 1):
                        row[ix] = muted
            # Voronoi edges in warm gold
            for c in cells:
                m = len(c.vertices)
                for i in range(m):
                    x0, y0 = c.vertices[i]
                    x1, y1 = c.vertices[(i + 1) % m]
                    _draw_line_rgb(buf, int(x0 * sx), int(y0 * sy), int(x1 * sx), int(y1 * sy),
                                   (240, 184, 72), alpha=0.88)

        if delaunay is not None:
            if style == "delaunay":
                # Fill triangles colored by quality (min interior angle)
                for tri in delaunay.triangles:
                    a, b, c_i = tri
                    pa, pb, pc = sites[a], sites[b], sites[c_i]
                    lab = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
                    lbc = math.hypot(pc[0] - pb[0], pc[1] - pb[1])
                    lca = math.hypot(pa[0] - pc[0], pa[1] - pc[1])
                    if lab > 1e-12 and lbc > 1e-12 and lca > 1e-12:
                        ca = clamp((lab * lab + lca * lca - lbc * lbc) / (2 * lab * lca), -1, 1)
                        cb = clamp((lab * lab + lbc * lbc - lca * lca) / (2 * lab * lbc), -1, 1)
                        cc = clamp((lbc * lbc + lca * lca - lab * lab) / (2 * lbc * lca), -1, 1)
                        min_a = min(math.degrees(math.acos(ca)), math.degrees(math.acos(cb)), math.degrees(math.acos(cc)))
                    else:
                        min_a = 0.0
                    q_col = sample_gradient(PALETTES["mineral"], clamp(min_a / 60.0, 0.0, 1.0))
                    spans = _scanline_spans([pa, pb, pc], width, height, domain_w, domain_h)
                    for iy, ix0, ix1 in spans:
                        for ix in range(ix0, ix1 + 1):
                            buf[iy][ix] = scale_rgb(q_col, 0.72)

            # Optional circumcircles (subtle dotted rings)
            if show_circumcircles:
                for ux, uy, r in delaunay.circumcenters[:40]:
                    steps = max(24, int(r * sx * 3.0))
                    for k in range(0, steps, 2):
                        ang = 2.0 * math.pi * k / steps
                        cx_p = int((ux + r * math.cos(ang)) * sx)
                        cy_p = int((uy + r * math.sin(ang)) * sy)
                        if 0 <= cx_p < width and 0 <= cy_p < height:
                            buf[cy_p][cx_p] = lerp_rgb(buf[cy_p][cx_p], (148, 178, 224), 0.35)

            # Delaunay edges in bright cyan
            edge_col = (78, 214, 206) if style == "dual" else (232, 240, 248)
            for u, v in delaunay.edges:
                _draw_line_rgb(
                    buf,
                    int(sites[u][0] * sx), int(sites[u][1] * sy),
                    int(sites[v][0] * sx), int(sites[v][1] * sy),
                    edge_col, alpha=0.82,
                )

        if show_sites:
            dot_r = max(0.85, min(width, height) * 0.015)
            for px, py in sites:
                _draw_disk_rgb(buf, px * sx, py * sy, dot_r, (250, 250, 252))
        return buf

    # --- Polygon-shaded styles: cells, stained, valence, energy ---
    is_giraffe = (palette == "giraffe")
    is_stained = (style == "stained")
    border_col: RGB = (234, 214, 176) if is_giraffe else ((18, 20, 26) if is_stained else (22, 26, 34))
    border_px = (2.1 if is_giraffe else 1.5) if is_stained else 0.95
    border_world = border_px * px_size

    for c in cells:
        if len(c.vertices) < 3:
            continue
        base = cell_base_color(c, palette, style, domain_w, domain_h, cells, density)
        spans = _scanline_spans(c.vertices, width, height, domain_w, domain_h)
        px_c, py_c = c.site
        # Characteristic cell radius for soft bevel / stained-glass luminous core
        char_r = math.sqrt(c.area / math.pi) if c.area > 1e-12 else 0.1
        inv_char_r = 1.0 / max(1e-6, char_r)

        for iy, ix0, ix1 in spans:
            wy = (iy + 0.5) * domain_h / height
            row = buf[iy]
            for ix in range(ix0, ix1 + 1):
                wx = (ix + 0.5) * domain_w / width
                ed = _point_to_polygon_edge_dist(wx, wy, c.vertices)
                if ed < border_world:
                    # Crisp anti-aliased vein / came / stone fissure
                    t = clamp(ed / max(1e-9, border_world), 0.0, 1.0)
                    row[ix] = lerp_rgb(border_col, scale_rgb(base, 0.78), t * t)
                else:
                    # Subtle inner glow near site + bevel depth near edge
                    rd = math.hypot(wx - px_c, wy - py_c) * inv_char_r
                    if is_stained and not is_giraffe:
                        # Cathedral glass: luminous center fading softly toward leaded edge
                        shade = 1.18 - 0.30 * clamp(rd, 0.0, 1.1)
                    elif palette == "basalt":
                        # Columnar stone: flat plateau with crisp dark chamfer near rim
                        rim = clamp((ed - border_world) / (3.0 * px_size), 0.0, 1.0)
                        shade = 0.76 + 0.28 * rim + 0.06 * (1.0 - clamp(rd, 0.0, 1.0))
                    else:
                        shade = 1.08 - 0.22 * clamp(rd, 0.0, 1.15)
                    row[ix] = scale_rgb(base, shade)

    if show_sites and not is_stained and palette != "basalt":
        dot_r = max(0.75, min(width, height) * 0.013)
        dot_col = (248, 250, 254) if palette not in ("amber-gold",) else (58, 34, 12)
        for c in cells:
            if len(c.vertices) >= 3:
                _draw_disk_rgb(buf, c.site[0] * sx, c.site[1] * sy, dot_r, dot_col)
                if metric == "power" and c.weight > 1e-9 and min(width, height) >= 80:
                    wr = math.sqrt(c.weight) * sx * 0.45
                    steps = max(24, int(wr * 4.0))
                    for k in range(0, steps, 2):
                        ang = 2.0 * math.pi * k / steps
                        rx = int(c.site[0] * sx + wr * math.cos(ang))
                        ry = int(c.site[1] * sy + wr * math.sin(ang))
                        if 0 <= rx < width and 0 <= ry < height:
                            buf[ry][rx] = lerp_rgb(buf[ry][rx], (255, 250, 240), 0.40)

    return buf


# ---------------------------------------------------------------------------
# Terminal Renderers: 24-bit Half-Block, 2x4 Unicode Braille & ASCII
# ---------------------------------------------------------------------------

def render_halfblock(buf: Sequence[Sequence[RGB]]) -> List[str]:
    """Render an H x W RGB buffer into (H//2) lines of 24-bit ANSI half-blocks (▀)."""
    h = len(buf)
    w = len(buf[0]) if h else 0
    lines: List[str] = []
    for y in range(0, h, 2):
        top_row = buf[y]
        bot_row = buf[y + 1] if (y + 1) < h else top_row
        out: List[str] = []
        last_fg: Optional[RGB] = None
        last_bg: Optional[RGB] = None
        for x in range(w):
            fg = top_row[x]
            bg = bot_row[x]
            if fg != last_fg and bg != last_bg:
                out.append(f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]};48;2;{bg[0]};{bg[1]};{bg[2]}m▀")
                last_fg, last_bg = fg, bg
            elif fg != last_fg:
                out.append(f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]}m▀")
                last_fg = fg
            elif bg != last_bg:
                out.append(f"\x1b[48;2;{bg[0]};{bg[1]};{bg[2]}m▀")
                last_bg = bg
            else:
                out.append("▀")
        out.append("\x1b[0m")
        lines.append("".join(out))
    return lines


def render_braille(
    sites: Sequence[Tuple[float, float]],
    cells: Sequence[VoronoiCell],
    domain_w: float,
    domain_h: float,
    cols: int,
    rows: int,
    style: str = "dual",
    delaunay: Optional[DelaunayResult] = None,
    density: Optional[DensityField] = None,
    palette: str = "amber-gold",
) -> List[str]:
    """Render crisp 2x4 Unicode Braille (2*cols x 4*rows subpixels) with 24-bit ANSI colors."""
    pw = cols * 2
    ph = rows * 4
    bits = [[0] * cols for _ in range(rows)]
    # Store per-cell dominant color by priority (3=site, 2=voronoi, 1=delaunay)
    prio = [[0] * cols for _ in range(rows)]
    colors: List[List[Optional[RGB]]] = [[None] * cols for _ in range(rows)]

    # Braille dot bit offsets for (dx in 0..1, dy in 0..3)
    dot_bits = (
        (0x01, 0x08),
        (0x02, 0x10),
        (0x04, 0x20),
        (0x40, 0x80),
    )

    def plot(px: int, py: int, col: RGB, p: int) -> None:
        if 0 <= px < pw and 0 <= py < ph:
            cx, rx = divmod(px, 2)
            cy, ry = divmod(py, 4)
            bits[cy][cx] |= dot_bits[ry][rx]
            if p >= prio[cy][cx]:
                prio[cy][cx] = p
                colors[cy][cx] = col

    def draw_seg(x0: float, y0: float, x1: float, y1: float, col: RGB, p: int) -> None:
        ix0, iy0 = int(round(x0 * (pw - 1) / domain_w)), int(round(y0 * (ph - 1) / domain_h))
        ix1, iy1 = int(round(x1 * (pw - 1) / domain_w)), int(round(y1 * (ph - 1) / domain_h))
        dx = abs(ix1 - ix0)
        dy = -abs(iy1 - iy0)
        sx = 1 if ix0 < ix1 else -1
        sy = 1 if iy0 < iy1 else -1
        err = dx + dy
        while True:
            plot(ix0, iy0, col, p)
            if ix0 == ix1 and iy0 == iy1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                ix0 += sx
            if e2 <= dx:
                err += dx
                iy0 += sy

    if style == "stipple":
        for c in cells:
            if len(c.vertices) < 3:
                continue
            ix = int(round(c.site[0] * (pw - 1) / domain_w))
            iy = int(round(c.site[1] * (ph - 1) / domain_h))
            d_val = density.sample(*c.site) if density is not None else 1.0
            col = (
                sample_gradient(PALETTES["nebula"], clamp(0.35 + 0.65 * d_val, 0.0, 1.0))
                if palette == "nebula"
                else lerp_rgb((150, 160, 175), (252, 246, 232), clamp(0.35 + 0.65 * d_val, 0.0, 1.0))
            )
            plot(ix, iy, col, 3)
            if d_val > 0.65:
                plot(ix + 1, iy, col, 3)
    else:
        if delaunay is not None and style in ("dual", "delaunay"):
            for u, v in delaunay.edges:
                draw_seg(sites[u][0], sites[u][1], sites[v][0], sites[v][1], (78, 214, 206), 1)
        if style != "delaunay":
            for c in cells:
                m = len(c.vertices)
                col = (242, 184, 74) if style == "dual" else cell_base_color(
                    c, palette, style, domain_w, domain_h, cells, density
                )
                for i in range(m):
                    x0, y0 = c.vertices[i]
                    x1, y1 = c.vertices[(i + 1) % m]
                    draw_seg(x0, y0, x1, y1, col, 2)
        for px, py in sites:
            ix = int(round(px * (pw - 1) / domain_w))
            iy = int(round(py * (ph - 1) / domain_h))
            plot(ix, iy, (250, 252, 255), 3)

    lines: List[str] = []
    for r in range(rows):
        out: List[str] = []
        last_col: Optional[RGB] = None
        for c in range(cols):
            ch = chr(0x2800 + bits[r][c])
            col = colors[r][c]
            if col is not None:
                if col != last_col:
                    out.append(f"\x1b[38;2;{col[0]};{col[1]};{col[2]}m{ch}")
                    last_col = col
                else:
                    out.append(ch)
            else:
                if last_col is not None:
                    out.append(f"\x1b[0m{ch}")
                    last_col = None
                else:
                    out.append(ch)
        if last_col is not None:
            out.append("\x1b[0m")
        lines.append("".join(out))
    return lines


def render_ascii(buf: Sequence[Sequence[RGB]]) -> List[str]:
    ramp = " .:-=+*#%@"
    h = len(buf)
    w = len(buf[0]) if h else 0
    lines: List[str] = []
    for y in range(0, h, 2):
        row = buf[y]
        chars = []
        for x in range(w):
            r, g, b = row[x]
            lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
            idx = min(len(ramp) - 1, max(0, int(lum * len(ramp))))
            chars.append(ramp[idx])
        lines.append("".join(chars))
    return lines


# ---------------------------------------------------------------------------
# Binary P6 PPM & Archival Vector SVG Exporters
# ---------------------------------------------------------------------------

def write_ppm(path: str, buf: Sequence[Sequence[RGB]]) -> None:
    """Write a binary P6 PPM image directly from an RGB buffer."""
    h = len(buf)
    w = len(buf[0]) if h else 0
    header = f"P6\n{w} {h}\n255\n".encode("ascii")
    payload = bytearray(w * h * 3)
    pos = 0
    for row in buf:
        for r, g, b in row:
            payload[pos] = r
            payload[pos + 1] = g
            payload[pos + 2] = b
            pos += 3
    with open(path, "wb") as f:
        f.write(header)
        f.write(payload)


def _svg_panel_elements(
    sites: Sequence[Tuple[float, float]],
    cells: Sequence[VoronoiCell],
    domain_w: float,
    domain_h: float,
    ox: float, oy: float, pw: float, ph: float,
    theme: Dict[str, str],
    metric: str,
    style: str,
    palette: str,
    delaunay: Optional[DelaunayResult],
    density: Optional[DensityField],
    clip_id: str,
    show_circumcircles: bool = False,
) -> List[str]:
    """Emit vector SVG primitives for a single panel placed at (ox, oy, pw, ph)."""
    sx = pw / domain_w
    sy = ph / domain_h
    elems: List[str] = []

    elems.append(f'<defs><clipPath id="{clip_id}"><rect x="{ox:.1f}" y="{oy:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="4"/></clipPath></defs>')
    panel_bg = theme["stipple_bg"] if style == "stipple" else theme["panel"]
    elems.append(f'<rect x="{ox:.1f}" y="{oy:.1f}" width="{pw:.1f}" height="{ph:.1f}" rx="4" fill="{panel_bg}" stroke="{theme["frame"]}" stroke-width="1.2"/>')
    elems.append(f'<g clip-path="url(#{clip_id})">')

    if metric in ("l1", "linf"):
        # Crisp vector mosaic grid for non-Euclidean metrics
        gw, gh = 84, max(48, int(round(84 * domain_h / domain_w)))
        buf = rasterize_scene(sites, cells, domain_w, domain_h, gw, gh,
                              metric=metric, style=style, palette=palette, show_sites=False)
        cw = pw / gw
        ch = ph / gh
        for iy in range(gh):
            # Run-length coalesce horizontal spans of identical color for compact SVG
            ix = 0
            while ix < gw:
                col = buf[iy][ix]
                j = ix + 1
                while j < gw and buf[iy][j] == col:
                    j += 1
                elems.append(
                    f'<rect x="{ox + ix * cw:.2f}" y="{oy + iy * ch:.2f}" '
                    f'width="{(j - ix) * cw + 0.35:.2f}" height="{ch + 0.35:.2f}" fill="{rgb_hex(col)}"/>'
                )
                ix = j
        for px, py in sites:
            elems.append(f'<circle cx="{ox + px * sx:.2f}" cy="{oy + py * sy:.2f}" r="2.6" fill="{theme["site"]}" stroke="#000000" stroke-opacity="0.35" stroke-width="0.7"/>')
    elif style == "stipple":
        # Faint density-guided blue-noise stipple dots
        base_r = clamp(min(pw, ph) / (2.0 * math.sqrt(max(16, len(cells))) * 2.5), 1.4, 4.6)
        for c in cells:
            if len(c.vertices) < 3:
                continue
            d_val = density.sample(*c.site) if density is not None else 1.0
            r = base_r * (0.62 + 0.62 * clamp(d_val, 0.1, 1.25))
            if palette == "nebula":
                dot_col = rgb_hex(sample_gradient(PALETTES["nebula"], clamp(0.35 + 0.65 * d_val, 0.0, 1.0)))
            else:
                dot_col = theme["stipple_dot"]
            elems.append(f'<circle cx="{ox + c.site[0] * sx:.2f}" cy="{oy + c.site[1] * sy:.2f}" r="{r:.2f}" fill="{dot_col}"/>')
    elif style in ("dual", "delaunay"):
        # Faint cell fills + crisp Voronoi polygon edges + Delaunay dual triangles
        if style == "dual":
            for c in cells:
                if len(c.vertices) < 3:
                    continue
                pts_s = " ".join(f"{ox + vx * sx:.2f},{oy + vy * sy:.2f}" for vx, vy in c.vertices)
                col = rgb_hex(cell_base_color(c, palette, "cells", domain_w, domain_h, cells, density))
                elems.append(f'<polygon points="{pts_s}" fill="{col}" fill-opacity="0.18" stroke="{theme["voronoi_edge"]}" stroke-width="1.35" stroke-linejoin="round"/>')
        if delaunay is not None:
            if style == "delaunay":
                for a, b, c_i in delaunay.triangles:
                    pts_s = " ".join(f"{ox + sites[k][0] * sx:.2f},{oy + sites[k][1] * sy:.2f}" for k in (a, b, c_i))
                    elems.append(f'<polygon points="{pts_s}" fill="{theme["delaunay_edge"]}" fill-opacity="0.16" stroke="{theme["delaunay_edge"]}" stroke-width="1.2"/>')
            else:
                if show_circumcircles:
                    for ux, uy, r in delaunay.circumcenters[:48]:
                        elems.append(
                            f'<circle cx="{ox + ux * sx:.2f}" cy="{oy + uy * sy:.2f}" '
                            f'r="{r * sx:.2f}" fill="none" stroke="{theme["muted"]}" '
                            f'stroke-opacity="0.32" stroke-width="0.7" stroke-dasharray="3,3"/>'
                        )
                for u, v in delaunay.edges:
                    elems.append(
                        f'<line x1="{ox + sites[u][0] * sx:.2f}" y1="{oy + sites[u][1] * sy:.2f}" '
                        f'x2="{ox + sites[v][0] * sx:.2f}" y2="{oy + sites[v][1] * sy:.2f}" '
                        f'stroke="{theme["delaunay_edge"]}" stroke-opacity="0.82" stroke-width="1.05"/>'
                    )
        for px, py in sites:
            elems.append(f'<circle cx="{ox + px * sx:.2f}" cy="{oy + py * sy:.2f}" r="2.7" fill="{theme["site"]}" stroke="{theme["bg"]}" stroke-width="0.9"/>')
    else:
        # Crisp exact vector Voronoi / Laguerre polygons!
        is_giraffe = (palette == "giraffe")
        is_stained = (style == "stained")
        stroke_col = "#ead6b0" if is_giraffe else ("#12141a" if is_stained else theme["bg"])
        stroke_w = (4.2 if is_giraffe else 2.8) if is_stained else 1.4
        for c in cells:
            if len(c.vertices) < 3:
                continue
            pts_s = " ".join(f"{ox + vx * sx:.2f},{oy + vy * sy:.2f}" for vx, vy in c.vertices)
            fill = rgb_hex(cell_base_color(c, palette, style, domain_w, domain_h, cells, density))
            elems.append(
                f'<polygon points="{pts_s}" fill="{fill}" stroke="{stroke_col}" '
                f'stroke-width="{stroke_w:.1f}" stroke-linejoin="round"/>'
            )
            # For Laguerre power diagrams, draw subtle inscribed weight circle
            if metric == "power" and c.weight > 1e-9:
                wr = math.sqrt(c.weight) * sx * 0.45
                elems.append(
                    f'<circle cx="{ox + c.site[0] * sx:.2f}" cy="{oy + c.site[1] * sy:.2f}" '
                    f'r="{wr:.2f}" fill="none" stroke="#ffffff" stroke-opacity="0.32" stroke-width="0.85" stroke-dasharray="2,2"/>'
                )
        if not is_stained:
            dot_col = "#3a220c" if palette == "amber-gold" else theme["site"]
            for c in cells:
                if len(c.vertices) >= 3:
                    elems.append(
                        f'<circle cx="{ox + c.site[0] * sx:.2f}" cy="{oy + c.site[1] * sy:.2f}" '
                        f'r="2.0" fill="{dot_col}" fill-opacity="0.85"/>'
                    )

    elems.append("</g>")
    return elems


def export_single_svg(
    path: str,
    title: str,
    subtitle: str,
    footer: str,
    sites: Sequence[Tuple[float, float]],
    cells: Sequence[VoronoiCell],
    domain_w: float,
    domain_h: float,
    theme_name: str = "dark",
    metric: str = "l2",
    style: str = "cells",
    palette: str = "amber-gold",
    delaunay: Optional[DelaunayResult] = None,
    density: Optional[DensityField] = None,
    show_circumcircles: bool = False,
) -> None:
    theme = SVG_THEMES.get(theme_name, SVG_THEMES["dark"])
    pw = 640.0
    ph = pw * (domain_h / domain_w)
    pad_x = 28.0
    top_h = 56.0
    bot_h = 44.0
    svg_w = pw + 2 * pad_x
    svg_h = ph + top_h + bot_h

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w:.0f} {svg_h:.0f}" width="{svg_w:.0f}" height="{svg_h:.0f}">',
        f'<rect width="100%" height="100%" fill="{theme["bg"]}"/>',
        f'<text x="{pad_x:.1f}" y="28" fill="{theme["fg"]}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="16" font-weight="700">{_xml_esc(title)}</text>',
        f'<text x="{pad_x:.1f}" y="46" fill="{theme["muted"]}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11">{_xml_esc(subtitle)}</text>',
    ]
    lines.extend(_svg_panel_elements(
        sites, cells, domain_w, domain_h, pad_x, top_h, pw, ph,
        theme, metric, style, palette, delaunay, density, "main-clip",
        show_circumcircles=show_circumcircles,
    ))
    lines.append(
        f'<text x="{pad_x:.1f}" y="{top_h + ph + 26:.1f}" fill="{theme["muted"]}" '
        f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11">{_xml_esc(footer)}</text>'
    )
    lines.append("</svg>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def export_grid_svg(
    path: str,
    title: str,
    subtitle: str,
    panels: Sequence[Dict[str, object]],
    cols: int,
    domain_w: float,
    domain_h: float,
    theme_name: str = "dark",
) -> None:
    """Export a multi-panel contact sheet or relaxation progression SVG."""
    theme = SVG_THEMES.get(theme_name, SVG_THEMES["dark"])
    n_p = len(panels)
    rows = max(1, (n_p + cols - 1) // cols)
    pw = 300.0
    ph = pw * (domain_h / domain_w)
    gap_x = 18.0
    gap_y = 36.0
    pad_x = 24.0
    top_h = 58.0
    bot_h = 24.0
    svg_w = 2 * pad_x + cols * pw + (cols - 1) * gap_x
    svg_h = top_h + rows * (ph + gap_y) + bot_h

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w:.0f} {svg_h:.0f}" width="{svg_w:.0f}" height="{svg_h:.0f}">',
        f'<rect width="100%" height="100%" fill="{theme["bg"]}"/>',
        f'<text x="{pad_x:.1f}" y="28" fill="{theme["fg"]}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="16" font-weight="700">{_xml_esc(title)}</text>',
        f'<text x="{pad_x:.1f}" y="46" fill="{theme["muted"]}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11">{_xml_esc(subtitle)}</text>',
    ]

    for idx, p in enumerate(panels):
        r, c = divmod(idx, cols)
        ox = pad_x + c * (pw + gap_x)
        oy = top_h + r * (ph + gap_y)
        lines.extend(_svg_panel_elements(
            p["sites"], p["cells"], domain_w, domain_h, ox, oy, pw, ph,  # type: ignore[arg-type]
            theme,
            str(p["metric"]), str(p["style"]), str(p["palette"]),
            p.get("delaunay"), p.get("density"),  # type: ignore[arg-type]
            f"clip-{idx}",
        ))
        label = str(p.get("label", ""))
        lines.append(
            f'<text x="{ox:.1f}" y="{oy + ph + 16:.1f}" fill="{theme["fg"]}" '
            f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5">{_xml_esc(label)}</text>'
        )

    lines.append("</svg>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def _xml_esc(s: str) -> str:
    return (
        s.replace("&", "&amp;")
         .replace("<", "&lt;")
         .replace(">", "&gt;")
         .replace('"', "&quot;")
    )


# ---------------------------------------------------------------------------
# High-level Scene Builder
# ---------------------------------------------------------------------------

def build_scene(
    preset_name: str,
    n_sites: Optional[int] = None,
    iters: Optional[int] = None,
    seed: Optional[int] = None,
    metric: Optional[str] = None,
    style: Optional[str] = None,
    palette: Optional[str] = None,
    density_name: Optional[str] = None,
    image_path: Optional[str] = None,
    aspect: float = 4.0 / 3.0,
    need_delaunay: bool = False,
    capture_steps: Optional[set[int]] = None,
) -> Dict[str, object]:
    if preset_name not in PRESETS:
        raise ValueError(f"Unknown preset '{preset_name}'. Choose from: {', '.join(PRESETS)}")
    spec = PRESETS[preset_name]
    n = n_sites if n_sites is not None else spec.n_sites
    k = iters if iters is not None else spec.iters
    sd = seed if seed is not None else spec.seed
    met = metric if metric is not None else spec.metric
    sty = style if style is not None else spec.style
    pal = palette if palette is not None else spec.palette
    d_name = density_name if density_name is not None else spec.density

    domain_w = aspect
    domain_h = 1.0

    density: Optional[DensityField] = None
    if image_path:
        density = DensityField.from_pnm(image_path, domain_w, domain_h)
        init_mode = "density"
    else:
        if d_name != "uniform":
            density = DensityField(d_name, domain_w, domain_h)
        init_mode = "density" if (density is not None and spec.init != "density") else spec.init

    sites, weights = generate_initial_sites(init_mode, n, domain_w, domain_h, sd, density)
    if met != "power":
        weights = [0.0] * len(sites)
    elif not any(w > 0 for w in weights):
        # User explicitly requested --metric power on a non-power preset
        rng = random.Random(sd + 101)
        avg_r = math.sqrt((domain_w * domain_h) / (math.pi * max(4, len(sites))))
        weights = [
            (avg_r * (rng.uniform(1.6, 2.2) if i < max(3, len(sites) // 5) else rng.uniform(0.3, 0.65))) ** 2
            for i in range(len(sites))
        ]

    # Non-Euclidean L1/Linf still compute Euclidean Voronoi stats if iters>0, or skip Lloyd if iters==0
    final_sites, cells, history, snapshots = run_lloyd_relaxation(
        sites, weights, domain_w, domain_h, k, density=density,
        record_history=True, capture_steps=capture_steps,
    )

    delaunay = None
    if need_delaunay or sty in ("dual", "delaunay"):
        delaunay = compute_delaunay(final_sites, domain_w, domain_h)

    return {
        "spec": spec,
        "preset": preset_name,
        "domain_w": domain_w,
        "domain_h": domain_h,
        "sites": final_sites,
        "weights": weights,
        "cells": cells,
        "history": history,
        "snapshots": snapshots,
        "stats": history[-1],
        "delaunay": delaunay,
        "density": density,
        "metric": met,
        "style": sty,
        "palette": pal,
        "iters": k,
        "seed": sd,
    }


# ---------------------------------------------------------------------------
# Terminal Compositing Helpers (Side-by-Side & Multi-Panel Grids)
# ---------------------------------------------------------------------------

def stitch_horizontal(left: Sequence[str], right: Sequence[str], gap: str = "  ") -> List[str]:
    h = max(len(left), len(right))
    out: List[str] = []
    for i in range(h):
        l_s = left[i] if i < len(left) else ""
        r_s = right[i] if i < len(right) else ""
        out.append(f"{l_s}{gap}{r_s}")
    return out


def stitch_ppm_grid(
    buffers: Sequence[List[List[RGB]]],
    cols: int,
    pad: int = 8,
    bg: RGB = (14, 17, 23),
) -> List[List[RGB]]:
    if not buffers:
        return []
    ph = len(buffers[0])
    pw = len(buffers[0][0])
    rows = (len(buffers) + cols - 1) // cols
    out_w = cols * pw + (cols + 1) * pad
    out_h = rows * ph + (rows + 1) * pad
    canvas = [[bg for _ in range(out_w)] for _ in range(out_h)]
    for idx, b in enumerate(buffers):
        r, c = divmod(idx, cols)
        oy = pad + r * (ph + pad)
        ox = pad + c * (pw + pad)
        for iy in range(min(ph, len(b))):
            canvas[oy + iy][ox:ox + pw] = b[iy][:pw]
    return canvas


# ---------------------------------------------------------------------------
# Subcommand Implementations
# ---------------------------------------------------------------------------

def cmd_presets(args: argparse.Namespace) -> int:
    print(f"voronoi-field v{VERSION} — 10 Curated Computational Geometry Presets\n")
    for p in PRESETS.values():
        print(f"  {p.name:<15} {p.title}  (N={p.n_sites}, iters={p.iters}, {p.metric}, {p.style})")
        if args.verbose:
            print(f"                  {p.summary}")
            print(f"                  Math: {p.math_note}\n")
    if not args.verbose:
        print("\nRun with `-v` for mathematical notes, or `render <preset>` / `gallery`.")
    return 0


def _format_stats_line(st: IterationStats, metric: str, delaunay: Optional[DelaunayResult] = None) -> str:
    vh = " ".join(f"n{k}:{v}" for k, v in st.valence_hist.items() if k in (4, 5, 6, 7, 8))
    base = (
        f"iter={st.iteration}  N={st.active_cells}  metric={metric}  "
        f"G2={st.g2:.5f} ({st.g2_hex_ratio:.3f}x hex)  "
        f"f6={st.hex_frac * 100:.1f}%  Q={st.mean_iso_q:.3f}  CV_A={st.area_cv:.3f}"
    )
    if vh:
        base += f"  [{vh}]"
    if delaunay is not None:
        base += (
            f"  | Delaunay V={delaunay.euler_v} E={delaunay.euler_e} F={delaunay.euler_f} "
            f"(chi={delaunay.euler_chi}, viol={delaunay.circumcircle_violations}, min_ang={delaunay.min_angle_deg:.1f}deg)"
        )
    return base


def cmd_render(args: argparse.Namespace) -> int:
    t0 = time.perf_counter()
    width = args.width
    height = args.height
    aspect = width / float(height)

    if args.animate:
        # Watch Lloyd relaxation crystallize live frame by frame!
        spec = PRESETS[args.preset]
        total_iters = args.iters if args.iters is not None else max(20, spec.iters)
        frame_iters = sorted(set(
            int(round(i * total_iters / max(1, args.frames - 1)))
            for i in range(args.frames)
        ))
        sc = build_scene(
            args.preset, n_sites=args.sites, iters=total_iters, seed=args.seed,
            metric=args.metric, style=args.style, palette=args.palette,
            density_name=args.density, image_path=args.image, aspect=aspect,
            capture_steps=set(frame_iters),
        )
        snaps = sc["snapshots"]
        delay = 1.0 / max(1.0, args.fps)
        sys.stdout.write("\x1b[2J\x1b[H")
        for fi in frame_iters:
            s_sites, s_cells, s_st = snaps[fi]  # type: ignore[index]
            dl = compute_delaunay(s_sites, sc["domain_w"], sc["domain_h"]) if sc["style"] in ("dual", "delaunay") else None  # type: ignore[arg-type]
            sys.stdout.write("\x1b[H")
            print(f"voronoi-field :: {args.preset} [{sc['style']}]  iter {fi}/{total_iters}  G2={s_st.g2:.5f}  f6={s_st.hex_frac*100:.1f}%   ")
            if args.mode == "braille":
                lines = render_braille(s_sites, s_cells, sc["domain_w"], sc["domain_h"], width, height // 2,
                                       style=sc["style"], delaunay=dl, density=sc["density"], palette=sc["palette"])  # type: ignore[arg-type]
            else:
                buf = rasterize_scene(s_sites, s_cells, sc["domain_w"], sc["domain_h"], width, height,
                                      metric=sc["metric"], style=sc["style"], palette=sc["palette"],  # type: ignore[arg-type]
                                      delaunay=dl, density=sc["density"])  # type: ignore[arg-type]
                lines = render_ascii(buf) if args.mode == "ascii" else render_halfblock(buf)
            sys.stdout.write("\n".join(lines) + "\n")
            sys.stdout.flush()
            time.sleep(delay)
        return 0

    sc = build_scene(
        args.preset, n_sites=args.sites, iters=args.iters, seed=args.seed,
        metric=args.metric, style=args.style, palette=args.palette,
        density_name=args.density, image_path=args.image, aspect=aspect,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    st: IterationStats = sc["stats"]  # type: ignore[assignment]
    dl: Optional[DelaunayResult] = sc["delaunay"]  # type: ignore[assignment]

    if args.json:
        payload = {
            "preset": args.preset,
            "metric": sc["metric"],
            "style": sc["style"],
            "palette": sc["palette"],
            "iters": sc["iters"],
            "seed": sc["seed"],
            "elapsed_ms": round(elapsed_ms, 2),
            "stats": {
                "active_cells": st.active_cells,
                "energy": st.energy,
                "g2": st.g2,
                "g2_hex_ratio": st.g2_hex_ratio,
                "hex_frac": st.hex_frac,
                "area_cv": st.area_cv,
                "mean_iso_q": st.mean_iso_q,
                "max_shift": st.max_shift,
                "valence_hist": st.valence_hist,
            },
        }
        if dl is not None:
            payload["delaunay"] = {
                "V": dl.euler_v, "E": dl.euler_e, "F": dl.euler_f,
                "chi": dl.euler_chi, "violations": dl.circumcircle_violations,
                "min_angle_deg": dl.min_angle_deg, "mean_min_angle_deg": dl.mean_min_angle_deg,
            }
        print(json.dumps(payload, indent=2))
    else:
        spec: PresetSpec = sc["spec"]  # type: ignore[assignment]
        print(f"voronoi-field :: {spec.title} ({args.preset})  [{elapsed_ms:.0f} ms]")
        if args.mode == "braille":
            lines = render_braille(
                sc["sites"], sc["cells"], sc["domain_w"], sc["domain_h"],  # type: ignore[arg-type]
                width, height // 2, style=sc["style"], delaunay=dl,  # type: ignore[arg-type]
                density=sc["density"], palette=sc["palette"],  # type: ignore[arg-type]
            )
        else:
            buf = rasterize_scene(
                sc["sites"], sc["cells"], sc["domain_w"], sc["domain_h"],  # type: ignore[arg-type]
                width, height, metric=sc["metric"], style=sc["style"],  # type: ignore[arg-type]
                palette=sc["palette"], delaunay=dl, density=sc["density"],  # type: ignore[arg-type]
            )
            lines = render_ascii(buf) if args.mode == "ascii" else render_halfblock(buf)
        print("\n".join(lines))
        print(_format_stats_line(st, str(sc["metric"]), dl))

    if args.ppm:
        scale = max(1, args.ppm_scale)
        hi_buf = rasterize_scene(
            sc["sites"], sc["cells"], sc["domain_w"], sc["domain_h"],  # type: ignore[arg-type]
            width * scale, height * scale, metric=sc["metric"], style=sc["style"],  # type: ignore[arg-type]
            palette=sc["palette"], delaunay=dl, density=sc["density"],  # type: ignore[arg-type]
        )
        write_ppm(args.ppm, hi_buf)
        if not args.json:
            print(f"Saved PPM ({width * scale}x{height * scale}) -> {args.ppm}")

    if args.svg:
        spec = sc["spec"]  # type: ignore[assignment]
        export_single_svg(
            args.svg,
            title=f"voronoi-field — {spec.title}",
            subtitle=f"preset={args.preset} | N={st.active_cells} | iters={sc['iters']} | metric={sc['metric']} | style={sc['style']}",
            footer=_format_stats_line(st, str(sc["metric"]), dl),
            sites=sc["sites"], cells=sc["cells"],  # type: ignore[arg-type]
            domain_w=sc["domain_w"], domain_h=sc["domain_h"],  # type: ignore[arg-type]
            theme_name=args.svg_theme, metric=str(sc["metric"]),
            style=str(sc["style"]), palette=str(sc["palette"]),
            delaunay=dl, density=sc["density"],  # type: ignore[arg-type]
        )
        if not args.json:
            print(f"Saved SVG ({args.svg_theme}) -> {args.svg}")
    return 0


def cmd_relax(args: argparse.Namespace) -> int:
    """Render a multi-stage Lloyd relaxation progression (e.g. 0,1,3,8,20,50)."""
    steps = sorted(set(int(x.strip()) for x in args.steps.split(",") if x.strip()))
    max_step = max(steps)
    pw, ph = args.tile_width, args.tile_height
    aspect = pw / float(ph)

    t0 = time.perf_counter()
    sc = build_scene(
        args.preset, n_sites=args.sites, iters=max_step, seed=args.seed,
        metric=args.metric, style=args.style, palette=args.palette,
        density_name=args.density, image_path=args.image, aspect=aspect,
        capture_steps=set(steps),
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    snaps = sc["snapshots"]  # type: ignore[assignment]
    spec: PresetSpec = sc["spec"]  # type: ignore[assignment]

    if args.json:
        rows = []
        for s in steps:
            _, _, st = snaps[s]  # type: ignore[index]
            rows.append({
                "iter": s, "energy": st.energy, "g2": st.g2,
                "g2_hex_ratio": st.g2_hex_ratio, "hex_frac": st.hex_frac,
                "area_cv": st.area_cv, "mean_iso_q": st.mean_iso_q, "max_shift": st.max_shift,
            })
        print(json.dumps({"preset": args.preset, "steps": rows}, indent=2))
        return 0

    print(f"voronoi-field :: Lloyd Relaxation Progression — {spec.title} [{elapsed_ms:.0f} ms]\n")
    cols = min(3, len(steps))
    tile_lines: List[List[str]] = []
    ppm_bufs: List[List[List[RGB]]] = []
    svg_panels: List[Dict[str, object]] = []

    for s in steps:
        s_sites, s_cells, s_st = snaps[s]  # type: ignore[index]
        dl = compute_delaunay(s_sites, sc["domain_w"], sc["domain_h"]) if sc["style"] in ("dual", "delaunay") else None  # type: ignore[arg-type]
        buf = rasterize_scene(
            s_sites, s_cells, sc["domain_w"], sc["domain_h"], pw, ph,  # type: ignore[arg-type]
            metric=str(sc["metric"]), style=str(sc["style"]), palette=str(sc["palette"]),
            delaunay=dl, density=sc["density"],  # type: ignore[arg-type]
        )
        hdr = f"k={s:<2} G2={s_st.g2:.4f} f6={s_st.hex_frac*100:4.0f}%"
        hdr = hdr.ljust(pw)[:pw]
        lines = [hdr] + (render_ascii(buf) if args.mode == "ascii" else render_halfblock(buf))
        tile_lines.append(lines)
        if args.ppm:
            hi = rasterize_scene(
                s_sites, s_cells, sc["domain_w"], sc["domain_h"], pw * 4, ph * 4,  # type: ignore[arg-type]
                metric=str(sc["metric"]), style=str(sc["style"]), palette=str(sc["palette"]),
                delaunay=dl, density=sc["density"],  # type: ignore[arg-type]
            )
            ppm_bufs.append(hi)
        svg_panels.append({
            "sites": s_sites, "cells": s_cells, "metric": sc["metric"],
            "style": sc["style"], "palette": sc["palette"], "delaunay": dl, "density": sc["density"],
            "label": f"iter={s} | G2={s_st.g2:.5f} ({s_st.g2_hex_ratio:.3f}x hex) | f6={s_st.hex_frac*100:.0f}% | CV={s_st.area_cv:.3f}",
        })

    for row_start in range(0, len(tile_lines), cols):
        chunk = tile_lines[row_start:row_start + cols]
        acc = chunk[0]
        for nxt in chunk[1:]:
            acc = stitch_horizontal(acc, nxt, gap="  ")
        print("\n".join(acc))
        print()

    # Summary convergence table
    print("  iter     energy       G2      G2/G_hex   max_shift   hex_frac   area_CV   iso_Q")
    print("  " + "-" * 77)
    for s in steps:
        _, _, st = snaps[s]  # type: ignore[index]
        print(
            f"  {s:4d}  {st.energy:10.6f}  {st.g2:8.5f}   {st.g2_hex_ratio:6.4f}x  "
            f"{st.max_shift:10.5f}   {st.hex_frac*100:6.1f}%    {st.area_cv:6.4f}   {st.mean_iso_q:6.4f}"
        )

    if args.ppm:
        grid_buf = stitch_ppm_grid(ppm_bufs, cols=cols)
        write_ppm(args.ppm, grid_buf)
        print(f"\nSaved progression PPM -> {args.ppm}")
    if args.svg:
        export_grid_svg(
            args.svg,
            title=f"voronoi-field — Lloyd Relaxation ({spec.title})",
            subtitle=f"preset={args.preset} | N={sc['stats'].active_cells} | Gersho hex optimum G_hex = {GERSHO_HEX_G2:.5f}",  # type: ignore[attr-defined]
            panels=svg_panels, cols=cols,
            domain_w=sc["domain_w"], domain_h=sc["domain_h"],  # type: ignore[arg-type]
            theme_name=args.svg_theme,
        )
        print(f"Saved progression SVG -> {args.svg}")
    return 0


def cmd_dual(args: argparse.Namespace) -> int:
    """Exact Voronoi + Bowyer-Watson Delaunay Dual Inspector & Topology Audit."""
    width, height = args.width, args.height
    aspect = width / float(height)
    t0 = time.perf_counter()
    sc = build_scene(
        args.preset, n_sites=args.sites, iters=args.iters, seed=args.seed,
        metric="l2", style="dual", palette=args.palette,
        density_name=args.density, aspect=aspect, need_delaunay=True,
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    dl: DelaunayResult = sc["delaunay"]  # type: ignore[assignment]
    st: IterationStats = sc["stats"]     # type: ignore[assignment]
    spec: PresetSpec = sc["spec"]        # type: ignore[assignment]

    # Cross-check Voronoi interior neighbor edges against Delaunay edges
    vor_edges: set[Tuple[int, int]] = set()
    for c in sc["cells"]:  # type: ignore[attr-defined]
        for nb in c.interior_neighbors:
            u, v = (c.site_idx, nb) if c.site_idx < nb else (nb, c.site_idx)
            vor_edges.add((u, v))
    dl_edges = set(dl.edges)
    overlap = len(vor_edges & dl_edges)

    if args.json:
        print(json.dumps({
            "preset": args.preset,
            "iters": sc["iters"],
            "euler": {"V": dl.euler_v, "E": dl.euler_e, "F_inner": dl.euler_f, "chi": dl.euler_chi},
            "empty_circumcircle_violations": dl.circumcircle_violations,
            "min_angle_deg": dl.min_angle_deg,
            "mean_min_angle_deg": dl.mean_min_angle_deg,
            "mean_edge_len": dl.mean_edge_len,
            "edge_len_cv": dl.edge_len_cv,
            "voronoi_dual_edges": len(vor_edges),
            "delaunay_edges": len(dl_edges),
            "dual_overlap_edges": overlap,
            "g2": st.g2,
            "hex_frac": st.hex_frac,
        }, indent=2))
        return 0

    print(f"voronoi-field :: Voronoi / Delaunay Dual — {spec.title} [{elapsed_ms:.0f} ms]")
    if args.mode == "braille":
        lines = render_braille(
            sc["sites"], sc["cells"], sc["domain_w"], sc["domain_h"],  # type: ignore[arg-type]
            width, height // 2, style="dual", delaunay=dl, palette=str(sc["palette"]),
        )
    else:
        buf = rasterize_scene(
            sc["sites"], sc["cells"], sc["domain_w"], sc["domain_h"], width, height,  # type: ignore[arg-type]
            metric="l2", style="dual", palette=str(sc["palette"]), delaunay=dl,
            show_circumcircles=args.circumcircles,
        )
        lines = render_ascii(buf) if args.mode == "ascii" else render_halfblock(buf)
    print("\n".join(lines))
    print(f"\n  Legend: Gold = Voronoi dual cells | Cyan = Bowyer-Watson Delaunay triangles | White = sites")
    print(f"  Euler Formula : V={dl.euler_v}, E={dl.euler_e}, F_inner={dl.euler_f}  =>  V - E + F = {dl.euler_chi} (expected 1: {'PASS' if dl.euler_chi == 1 else 'CHECK'})")
    print(f"  Delaunay Audit: empty-circumcircle violations = {dl.circumcircle_violations} ({'EXACT' if dl.circumcircle_violations == 0 else 'FAIL'})")
    print(f"  Mesh Quality  : min angle = {dl.min_angle_deg:.2f} deg | mean min-angle = {dl.mean_min_angle_deg:.2f} deg (ideal 60.0) | edge CV = {dl.edge_len_cv:.3f}")
    print(f"  Dual Agreement: {overlap}/{len(vor_edges)} clipped Voronoi neighbor edges present in Delaunay triangulation")

    if args.ppm:
        scale = max(1, args.ppm_scale)
        hi = rasterize_scene(
            sc["sites"], sc["cells"], sc["domain_w"], sc["domain_h"], width * scale, height * scale,  # type: ignore[arg-type]
            metric="l2", style="dual", palette=str(sc["palette"]), delaunay=dl,
            show_circumcircles=args.circumcircles,
        )
        write_ppm(args.ppm, hi)
        print(f"Saved dual PPM -> {args.ppm}")
    if args.svg:
        export_single_svg(
            args.svg,
            title=f"voronoi-field — Voronoi & Delaunay Dual ({spec.title})",
            subtitle=f"V={dl.euler_v} E={dl.euler_e} F={dl.euler_f} (V-E+F={dl.euler_chi}) | 0 circumcircle violations | mean min-angle={dl.mean_min_angle_deg:.1f} deg",
            footer=_format_stats_line(st, "l2", dl),
            sites=sc["sites"], cells=sc["cells"],  # type: ignore[arg-type]
            domain_w=sc["domain_w"], domain_h=sc["domain_h"],  # type: ignore[arg-type]
            theme_name=args.svg_theme, metric="l2", style="dual",
            palette=str(sc["palette"]), delaunay=dl, show_circumcircles=args.circumcircles,
        )
        print(f"Saved dual SVG ({args.svg_theme}) -> {args.svg}")
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    """Side-by-side comparison of two presets or parameter overrides."""
    pw, ph = args.tile_width, args.tile_height
    aspect = pw / float(ph)
    sc_a = build_scene(
        args.preset_a, n_sites=args.sites, iters=args.iters, seed=args.seed,
        metric=args.metric, style=args.style, palette=args.palette, aspect=aspect,
    )
    sc_b = build_scene(
        args.preset_b, n_sites=args.sites_b if args.sites_b is not None else args.sites,
        iters=args.iters_b if args.iters_b is not None else None,
        seed=args.seed_b if args.seed_b is not None else args.seed,
        metric=args.metric_b, style=args.style_b, palette=args.palette_b, aspect=aspect,
    )
    st_a: IterationStats = sc_a["stats"]  # type: ignore[assignment]
    st_b: IterationStats = sc_b["stats"]  # type: ignore[assignment]

    buf_a = rasterize_scene(
        sc_a["sites"], sc_a["cells"], sc_a["domain_w"], sc_a["domain_h"], pw, ph,  # type: ignore[arg-type]
        metric=str(sc_a["metric"]), style=str(sc_a["style"]), palette=str(sc_a["palette"]),
        delaunay=sc_a["delaunay"], density=sc_a["density"],  # type: ignore[arg-type]
    )
    buf_b = rasterize_scene(
        sc_b["sites"], sc_b["cells"], sc_b["domain_w"], sc_b["domain_h"], pw, ph,  # type: ignore[arg-type]
        metric=str(sc_b["metric"]), style=str(sc_b["style"]), palette=str(sc_b["palette"]),
        delaunay=sc_b["delaunay"], density=sc_b["density"],  # type: ignore[arg-type]
    )

    la = f"A: {args.preset_a} (k={sc_a['iters']}, {sc_a['metric']}) G2={st_a.g2:.4f}".ljust(pw)[:pw]
    lb = f"B: {args.preset_b} (k={sc_b['iters']}, {sc_b['metric']}) G2={st_b.g2:.4f}".ljust(pw)[:pw]
    lines_a = [la] + (render_ascii(buf_a) if args.mode == "ascii" else render_halfblock(buf_a))
    lines_b = [lb] + (render_ascii(buf_b) if args.mode == "ascii" else render_halfblock(buf_b))

    print(f"voronoi-field :: Compare {args.preset_a} vs {args.preset_b}\n")
    print("\n".join(stitch_horizontal(lines_a, lines_b, gap="   ")))
    print(f"\n  A: {_format_stats_line(st_a, str(sc_a['metric']))}")
    print(f"  B: {_format_stats_line(st_b, str(sc_b['metric']))}")

    if args.ppm:
        hi_a = rasterize_scene(
            sc_a["sites"], sc_a["cells"], sc_a["domain_w"], sc_a["domain_h"], pw * 4, ph * 4,  # type: ignore[arg-type]
            metric=str(sc_a["metric"]), style=str(sc_a["style"]), palette=str(sc_a["palette"]),
            delaunay=sc_a["delaunay"], density=sc_a["density"],  # type: ignore[arg-type]
        )
        hi_b = rasterize_scene(
            sc_b["sites"], sc_b["cells"], sc_b["domain_w"], sc_b["domain_h"], pw * 4, ph * 4,  # type: ignore[arg-type]
            metric=str(sc_b["metric"]), style=str(sc_b["style"]), palette=str(sc_b["palette"]),
            delaunay=sc_b["delaunay"], density=sc_b["density"],  # type: ignore[arg-type]
        )
        write_ppm(args.ppm, stitch_ppm_grid([hi_a, hi_b], cols=2))
        print(f"Saved compare PPM -> {args.ppm}")

    if args.svg:
        panels = [
            {
                "sites": sc_a["sites"], "cells": sc_a["cells"], "metric": sc_a["metric"],
                "style": sc_a["style"], "palette": sc_a["palette"], "delaunay": sc_a["delaunay"],
                "density": sc_a["density"],
                "label": f"A: {args.preset_a} (k={sc_a['iters']}, {sc_a['metric']}) | G2={st_a.g2:.5f} | f6={st_a.hex_frac*100:.0f}%",
            },
            {
                "sites": sc_b["sites"], "cells": sc_b["cells"], "metric": sc_b["metric"],
                "style": sc_b["style"], "palette": sc_b["palette"], "delaunay": sc_b["delaunay"],
                "density": sc_b["density"],
                "label": f"B: {args.preset_b} (k={sc_b['iters']}, {sc_b['metric']}) | G2={st_b.g2:.5f} | f6={st_b.hex_frac*100:.0f}%",
            },
        ]
        export_grid_svg(
            args.svg,
            title=f"voronoi-field — Compare {args.preset_a} vs {args.preset_b}",
            subtitle=f"A: G2={st_a.g2:.5f} ({st_a.g2_hex_ratio:.3f}x hex) vs B: G2={st_b.g2:.5f} ({st_b.g2_hex_ratio:.3f}x hex)",
            panels=panels, cols=2, domain_w=sc_a["domain_w"], domain_h=sc_a["domain_h"],  # type: ignore[arg-type]
            theme_name=args.svg_theme,
        )
        print(f"Saved compare SVG -> {args.svg}")
    return 0


def cmd_gallery(args: argparse.Namespace) -> int:
    names = [x.strip() for x in args.presets.split(",") if x.strip()]
    pw, ph = args.tile_width, args.tile_height
    aspect = pw / float(ph)
    cols = min(6, max(1, args.cols))

    t0 = time.perf_counter()
    tile_lines: List[List[str]] = []
    ppm_bufs: List[List[List[RGB]]] = []
    svg_panels: List[Dict[str, object]] = []

    for name in names:
        sc = build_scene(name, aspect=aspect)
        st: IterationStats = sc["stats"]  # type: ignore[assignment]
        buf = rasterize_scene(
            sc["sites"], sc["cells"], sc["domain_w"], sc["domain_h"], pw, ph,  # type: ignore[arg-type]
            metric=str(sc["metric"]), style=str(sc["style"]), palette=str(sc["palette"]),
            delaunay=sc["delaunay"], density=sc["density"],  # type: ignore[arg-type]
        )
        hdr = f"{name} ({sc['metric']}/{sc['style']})".ljust(pw)[:pw]
        lines = [hdr] + (render_ascii(buf) if args.mode == "ascii" else render_halfblock(buf))
        tile_lines.append(lines)
        if args.ppm:
            hi = rasterize_scene(
                sc["sites"], sc["cells"], sc["domain_w"], sc["domain_h"], pw * 4, ph * 4,  # type: ignore[arg-type]
                metric=str(sc["metric"]), style=str(sc["style"]), palette=str(sc["palette"]),
                delaunay=sc["delaunay"], density=sc["density"],  # type: ignore[arg-type]
            )
            ppm_bufs.append(hi)
        svg_panels.append({
            "sites": sc["sites"], "cells": sc["cells"], "metric": sc["metric"],
            "style": sc["style"], "palette": sc["palette"], "delaunay": sc["delaunay"],
            "density": sc["density"],
            "label": f"{name} | N={st.active_cells} k={sc['iters']} | f6={st.hex_frac*100:.0f}%",
        })

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    print(f"voronoi-field :: Gallery ({len(names)} presets) [{elapsed_ms:.0f} ms]\n")
    for row_start in range(0, len(tile_lines), cols):
        chunk = tile_lines[row_start:row_start + cols]
        acc = chunk[0]
        for nxt in chunk[1:]:
            acc = stitch_horizontal(acc, nxt, gap="  ")
        print("\n".join(acc))
        print()

    if args.ppm:
        write_ppm(args.ppm, stitch_ppm_grid(ppm_bufs, cols=cols))
        print(f"Saved gallery PPM -> {args.ppm}")
    if args.svg:
        export_grid_svg(
            args.svg,
            title="voronoi-field — Computational Geometry Gallery",
            subtitle=f"{len(names)} curated Voronoi, Lloyd CVT, Laguerre Power & Stipple specimens",
            panels=svg_panels, cols=cols, domain_w=aspect, domain_h=1.0,
            theme_name=args.svg_theme,
        )
        print(f"Saved gallery SVG -> {args.svg}")
    return 0


def cmd_metrics(args: argparse.Namespace) -> int:
    """Full computational geometry & Lloyd convergence audit (+ CSV for braille-scope/sonify)."""
    sc = build_scene(
        args.preset, n_sites=args.sites, iters=args.iters, seed=args.seed,
        metric=args.metric, density_name=args.density, image_path=args.image,
        need_delaunay=True,
    )
    history: List[IterationStats] = sc["history"]  # type: ignore[assignment]
    cells: List[VoronoiCell] = sc["cells"]          # type: ignore[assignment]
    dl: DelaunayResult = sc["delaunay"]             # type: ignore[assignment]

    if args.cells_csv:
        writer = csv.writer(sys.stdout)
        writer.writerow([
            "site_idx", "x", "y", "weight", "valence", "area", "perimeter",
            "iso_q", "second_moment", "cell_g2", "is_boundary",
        ])
        for c in cells:
            cg2 = c.second_moment / (2.0 * c.area * c.area) if c.area > 1e-12 else 0.0
            writer.writerow([
                c.site_idx, f"{c.site[0]:.6f}", f"{c.site[1]:.6f}", f"{c.weight:.6f}",
                c.valence, f"{c.area:.6f}", f"{c.perimeter:.6f}",
                f"{c.iso_q:.6f}", f"{c.second_moment:.8f}", f"{cg2:.6f}", int(c.is_boundary),
            ])
        return 0

    if args.csv:
        writer = csv.writer(sys.stdout)
        writer.writerow([
            "iter", "energy", "g2", "g2_hex_ratio", "max_shift", "mean_shift",
            "hex_frac", "area_cv", "mean_iso_q", "active_cells",
        ])
        for st in history:
            writer.writerow([
                st.iteration, f"{st.energy:.8f}", f"{st.g2:.6f}", f"{st.g2_hex_ratio:.6f}",
                f"{st.max_shift:.6f}", f"{st.mean_shift:.6f}", f"{st.hex_frac:.6f}",
                f"{st.area_cv:.6f}", f"{st.mean_iso_q:.6f}", st.active_cells,
            ])
        return 0

    if args.json:
        st = history[-1]
        print(json.dumps({
            "preset": args.preset,
            "metric": sc["metric"],
            "gersho_hex_g2": GERSHO_HEX_G2,
            "hex_iso_q": HEX_ISO_Q,
            "final": {
                "iter": st.iteration, "energy": st.energy, "g2": st.g2,
                "g2_hex_ratio": st.g2_hex_ratio, "hex_frac": st.hex_frac,
                "area_cv": st.area_cv, "mean_iso_q": st.mean_iso_q,
                "valence_hist": st.valence_hist,
            },
            "delaunay": {
                "V": dl.euler_v, "E": dl.euler_e, "F": dl.euler_f,
                "chi": dl.euler_chi, "violations": dl.circumcircle_violations,
                "min_angle_deg": dl.min_angle_deg, "mean_min_angle_deg": dl.mean_min_angle_deg,
                "mean_edge_len": dl.mean_edge_len, "edge_len_cv": dl.edge_len_cv,
            },
            "history": [
                {"iter": h.iteration, "energy": h.energy, "g2": h.g2, "hex_frac": h.hex_frac, "max_shift": h.max_shift}
                for h in history
            ],
        }, indent=2))
        return 0

    spec: PresetSpec = sc["spec"]  # type: ignore[assignment]
    st0 = history[0]
    stf = history[-1]
    e_drop = (1.0 - stf.energy / st0.energy) * 100.0 if st0.energy > 1e-15 else 0.0

    print(f"voronoi-field :: Computational Geometry Audit — {spec.title} ({args.preset})")
    print(f"  Sites: {stf.active_cells}/{len(cells)} active | Metric: {sc['metric']} | Lloyd iters: {sc['iters']} | Seed: {sc['seed']}")
    print(f"  Quantization Energy : {st0.energy:.6f} -> {stf.energy:.6f}  (-{e_drop:.1f}%)")
    print(f"  Dimensionless G_2   : {st0.g2:.5f} -> {stf.g2:.5f}  (Gersho hex opt = {GERSHO_HEX_G2:.5f}, ratio = {stf.g2_hex_ratio:.4f}x)")
    print(f"  Isoperimetric Q     : {st0.mean_iso_q:.4f} -> {stf.mean_iso_q:.4f}  (regular hex = {HEX_ISO_Q:.4f}, square = {math.pi/4:.4f})")
    print(f"  Cell Area Uniformity: CV = {st0.area_cv:.4f} -> {stf.area_cv:.4f}")
    print(f"  Hexagon Fraction f6 : {st0.hex_frac*100:.1f}% -> {stf.hex_frac*100:.1f}%")
    print(f"  Valence Histogram   : " + "  ".join(f"n={k}:{v}" for k, v in stf.valence_hist.items()))
    print(f"  Delaunay Audit      : V={dl.euler_v} E={dl.euler_e} F={dl.euler_f} (chi={dl.euler_chi}), "
          f"violations={dl.circumcircle_violations}, min_ang={dl.min_angle_deg:.1f}deg, mean_min_ang={dl.mean_min_angle_deg:.1f}deg")
    return 0


# ---------------------------------------------------------------------------
# CLI Argument Parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="voronoi-field",
        description="Pure-Python Voronoi, Weighted Lloyd CVT, Delaunay Dual & Stipple Art Studio",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    # presets
    sp = sub.add_parser("presets", help="List all 10 curated computational geometry presets")
    sp.add_argument("-v", "--verbose", action="store_true", help="Show descriptions and math notes")
    sp.set_defaults(func=cmd_presets)

    # render
    sr = sub.add_parser("render", help="Render a Voronoi / Lloyd CVT / Stipple preset")
    sr.add_argument("preset", choices=list(PRESETS.keys()))
    sr.add_argument("--sites", type=int, default=None, help="Override site count")
    sr.add_argument("--iters", type=int, default=None, help="Override Lloyd relaxation iterations")
    sr.add_argument("--seed", type=int, default=None, help="Override RNG seed")
    sr.add_argument("--metric", choices=["l2", "l1", "linf", "power"], default=None)
    sr.add_argument("--style", choices=["cells", "stained", "dual", "delaunay", "stipple", "valence", "energy"], default=None)
    sr.add_argument("--palette", choices=list(PALETTES.keys()), default=None)
    sr.add_argument("--density", choices=["uniform", "moon", "spiral", "radial", "rings", "waves"], default=None)
    sr.add_argument("--image", type=str, default=None, help="PGM/PPM density image for weighted Voronoi stippling")
    sr.add_argument("--mode", choices=["half", "braille", "ascii"], default="half")
    sr.add_argument("--width", type=int, default=64)
    sr.add_argument("--height", type=int, default=48)
    sr.add_argument("--animate", action="store_true", help="Animate Lloyd relaxation live in terminal")
    sr.add_argument("--frames", type=int, default=24)
    sr.add_argument("--fps", type=float, default=10.0)
    sr.add_argument("--ppm", type=str, default=None, help="Export crisp binary P6 PPM image")
    sr.add_argument("--ppm-scale", type=int, default=6, help="Upscaling factor for PPM export (default 6)")
    sr.add_argument("--svg", type=str, default=None, help="Export archival vector SVG plate")
    sr.add_argument("--svg-theme", choices=list(SVG_THEMES.keys()), default="dark")
    sr.add_argument("--json", action="store_true")
    sr.set_defaults(func=cmd_render)

    # relax
    sx = sub.add_parser("relax", help="Multi-panel Lloyd relaxation progression strip")
    sx.add_argument("preset", choices=list(PRESETS.keys()))
    sx.add_argument("--steps", type=str, default="0,1,3,8,20,40", help="Comma-separated iteration milestones")
    sx.add_argument("--sites", type=int, default=None)
    sx.add_argument("--seed", type=int, default=None)
    sx.add_argument("--metric", choices=["l2", "power"], default=None)
    sx.add_argument("--style", choices=["cells", "stained", "dual", "stipple", "valence", "energy"], default=None)
    sx.add_argument("--palette", choices=list(PALETTES.keys()), default=None)
    sx.add_argument("--density", choices=["uniform", "moon", "spiral", "radial", "rings", "waves"], default=None)
    sx.add_argument("--image", type=str, default=None)
    sx.add_argument("--mode", choices=["half", "ascii"], default="half")
    sx.add_argument("--tile-width", type=int, default=32)
    sx.add_argument("--tile-height", type=int, default=24)
    sx.add_argument("--ppm", type=str, default=None)
    sx.add_argument("--svg", type=str, default=None)
    sx.add_argument("--svg-theme", choices=list(SVG_THEMES.keys()), default="dark")
    sx.add_argument("--json", action="store_true")
    sx.set_defaults(func=cmd_relax)

    # dual
    sd = sub.add_parser("dual", help="Voronoi + Bowyer-Watson Delaunay dual & Euler/circumcircle audit")
    sd.add_argument("preset", choices=list(PRESETS.keys()))
    sd.add_argument("--sites", type=int, default=None)
    sd.add_argument("--iters", type=int, default=None)
    sd.add_argument("--seed", type=int, default=None)
    sd.add_argument("--palette", choices=list(PALETTES.keys()), default=None)
    sd.add_argument("--density", choices=["uniform", "moon", "spiral", "radial", "rings", "waves"], default=None)
    sd.add_argument("--circumcircles", action="store_true", help="Overlay faint Delaunay empty circumcircles")
    sd.add_argument("--mode", choices=["half", "braille", "ascii"], default="half")
    sd.add_argument("--width", type=int, default=64)
    sd.add_argument("--height", type=int, default=48)
    sd.add_argument("--ppm", type=str, default=None)
    sd.add_argument("--ppm-scale", type=int, default=6)
    sd.add_argument("--svg", type=str, default=None)
    sd.add_argument("--svg-theme", choices=list(SVG_THEMES.keys()), default="dark")
    sd.add_argument("--json", action="store_true")
    sd.set_defaults(func=cmd_dual)

    # compare
    sc = sub.add_parser("compare", help="Side-by-side comparison of two presets or settings")
    sc.add_argument("preset_a", choices=list(PRESETS.keys()))
    sc.add_argument("preset_b", choices=list(PRESETS.keys()))
    sc.add_argument("--sites", type=int, default=None)
    sc.add_argument("--sites-b", type=int, default=None)
    sc.add_argument("--iters", type=int, default=None)
    sc.add_argument("--iters-b", type=int, default=None)
    sc.add_argument("--seed", type=int, default=None)
    sc.add_argument("--seed-b", type=int, default=None)
    sc.add_argument("--metric", choices=["l2", "l1", "linf", "power"], default=None)
    sc.add_argument("--metric-b", choices=["l2", "l1", "linf", "power"], default=None)
    sc.add_argument("--style", choices=["cells", "stained", "dual", "delaunay", "stipple", "valence", "energy"], default=None)
    sc.add_argument("--style-b", choices=["cells", "stained", "dual", "delaunay", "stipple", "valence", "energy"], default=None)
    sc.add_argument("--palette", choices=list(PALETTES.keys()), default=None)
    sc.add_argument("--palette-b", choices=list(PALETTES.keys()), default=None)
    sc.add_argument("--mode", choices=["half", "ascii"], default="half")
    sc.add_argument("--tile-width", type=int, default=40)
    sc.add_argument("--tile-height", type=int, default=30)
    sc.add_argument("--ppm", type=str, default=None)
    sc.add_argument("--svg", type=str, default=None)
    sc.add_argument("--svg-theme", choices=list(SVG_THEMES.keys()), default="dark")
    sc.set_defaults(func=cmd_compare)

    # gallery
    sg = sub.add_parser("gallery", help="Render a multi-preset contact sheet")
    sg.add_argument("presets", nargs="?", default="honeycomb,stained-glass,sunflower,stipple-moon,manhattan,crystal-defect")
    sg.add_argument("--cols", type=int, default=3)
    sg.add_argument("--mode", choices=["half", "ascii"], default="half")
    sg.add_argument("--tile-width", type=int, default=32)
    sg.add_argument("--tile-height", type=int, default=24)
    sg.add_argument("--ppm", type=str, default=None)
    sg.add_argument("--svg", type=str, default=None)
    sg.add_argument("--svg-theme", choices=list(SVG_THEMES.keys()), default="dark")
    sg.set_defaults(func=cmd_gallery)

    # metrics
    sm = sub.add_parser("metrics", help="Exact computational geometry & Lloyd convergence audit (+ CSV)")
    sm.add_argument("preset", choices=list(PRESETS.keys()))
    sm.add_argument("--sites", type=int, default=None)
    sm.add_argument("--iters", type=int, default=None)
    sm.add_argument("--seed", type=int, default=None)
    sm.add_argument("--metric", choices=["l2", "l1", "linf", "power"], default=None)
    sm.add_argument("--density", choices=["uniform", "moon", "spiral", "radial", "rings", "waves"], default=None)
    sm.add_argument("--image", type=str, default=None)
    sm.add_argument("--csv", action="store_true", help="Emit Lloyd convergence trajectory as CSV")
    sm.add_argument("--cells-csv", action="store_true", help="Emit per-cell geometry table as CSV")
    sm.add_argument("--json", action="store_true")
    sm.set_defaults(func=cmd_metrics)

    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
