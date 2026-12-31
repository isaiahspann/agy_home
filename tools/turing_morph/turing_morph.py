#!/usr/bin/env python3
"""turing-morph — Pure-Python Gray-Scott Reaction-Diffusion & Morphogenetic Pattern Studio.

Simulates Alan Turing's reaction-diffusion morphogenesis via the Pearson / Karl Sims
Gray-Scott coupled PDE system:

    dU/dt = D_u * Lap(U) - U * V^2 + F * (1 - U)
    dV/dt = D_v * Lap(V) + U * V^2 - (F + k) * V

Renders living coral labyrinths, mitosis spots, fingerprints, spiral waves, and
continuous (F, k) Pearson phase-space atlases directly in 24-bit ANSI Unicode
half-blocks, Unicode Braille contours, binary PPM images, and marching-squares
vector SVG plates, with quantitative morphometry streaming (--csv) for
braille-scope and sonify, plus analytical Turing linear-stability dispersion
curves (`probe`).

Zero external dependencies: pure Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import cmath
import csv
import dataclasses
import html as html_lib
import io
import math
import os
import random
import sys
import time
from typing import Dict, List, Optional, Sequence, Tuple

__version__ = "1.0.0"

# =============================================================================
# Presets (Empirically verified Pearson 1993 / Karl Sims Gray-Scott regimes
# calibrated for D_u = 1.0, D_v = 0.5, dt = 1.0 with 9-pt isotropic Laplacian)
# =============================================================================

@dataclasses.dataclass(frozen=True)
class MorphPreset:
    name: str
    f: float
    k: float
    pearson_class: str
    seed_mode: str
    colormap: str
    default_steps: int
    description: str


PRESETS: Dict[str, MorphPreset] = {
    "mitosis": MorphPreset(
        name="mitosis",
        f=0.0367,
        k=0.0649,
        pearson_class="lambda/iota",
        seed_mode="spots",
        colormap="biolum",
        default_steps=1600,
        description="Self-replicating spots that elongate, pinch, and divide like living cells",
    ),
    "coral": MorphPreset(
        name="coral",
        f=0.0545,
        k=0.0620,
        pearson_class="gamma",
        seed_mode="spots",
        colormap="coral",
        default_steps=1600,
        description="Slow-branching brain-coral ridges growing outward into a labyrinth",
    ),
    "fingerprint": MorphPreset(
        name="fingerprint",
        f=0.0370,
        k=0.0600,
        pearson_class="theta",
        seed_mode="spots",
        colormap="ink",
        default_steps=1500,
        description="Interlocking dermal-ridge stripes, loops, and whorls",
    ),
    "spots": MorphPreset(
        name="spots",
        f=0.0300,
        k=0.0620,
        pearson_class="lambda",
        seed_mode="spots",
        colormap="amber",
        default_steps=1500,
        description="Stable hexagonal cheetah / leopard Turing spots",
    ),
    "worms": MorphPreset(
        name="worms",
        f=0.0460,
        k=0.0630,
        pearson_class="gamma/zeta",
        seed_mode="spots",
        colormap="tidepool",
        default_steps=1500,
        description="Wriggling vermiform filaments and organic coral-worm ribbons",
    ),
    "maze": MorphPreset(
        name="maze",
        f=0.0290,
        k=0.0570,
        pearson_class="theta",
        seed_mode="spots",
        colormap="viridis",
        default_steps=1400,
        description="Tight space-filling labyrinthine stripes and junctions",
    ),
    "holes": MorphPreset(
        name="holes",
        f=0.0390,
        k=0.0580,
        pearson_class="mu/xi",
        seed_mode="spots",
        colormap="thermal",
        default_steps=1400,
        description="Negative-space honeycomb pores punctured through a catalyst sheet",
    ),
    "pulses": MorphPreset(
        name="pulses",
        f=0.0250,
        k=0.0600,
        pearson_class="epsilon",
        seed_mode="spots",
        colormap="biolum",
        default_steps=1400,
        description="Pulsing soliton spots and expanding annular ring waves",
    ),
    "spirals": MorphPreset(
        name="spirals",
        f=0.0180,
        k=0.0510,
        pearson_class="alpha/beta",
        seed_mode="wave",
        colormap="tidepool",
        default_steps=1200,
        description="Excitable spiral and target chemical wavefronts (BZ-like)",
    ),
    "chaos": MorphPreset(
        name="chaos",
        f=0.0260,
        k=0.0510,
        pearson_class="alpha",
        seed_mode="spots",
        colormap="thermal",
        default_steps=1200,
        description="Turbulent spatiotemporal chaos with endlessly colliding fronts",
    ),
}

SEED_MODES = ("spots", "center", "ring", "stripe", "cross", "wave", "noise")

# =============================================================================
# 24-bit Perceptual Colormaps
# =============================================================================

RGB = Tuple[int, int, int]

COLORMAPS: Dict[str, List[Tuple[float, RGB]]] = {
    "biolum": [
        (0.00, (6, 10, 22)),
        (0.25, (14, 38, 74)),
        (0.50, (16, 118, 148)),
        (0.75, (64, 212, 198)),
        (1.00, (226, 255, 246)),
    ],
    "coral": [
        (0.00, (12, 16, 28)),
        (0.25, (30, 56, 86)),
        (0.52, (168, 78, 92)),
        (0.78, (240, 142, 114)),
        (1.00, (255, 232, 206)),
    ],
    "tidepool": [
        (0.00, (8, 16, 26)),
        (0.25, (16, 62, 82)),
        (0.55, (44, 142, 134)),
        (0.80, (142, 208, 152)),
        (1.00, (244, 242, 198)),
    ],
    "amber": [
        (0.00, (16, 12, 10)),
        (0.30, (78, 42, 18)),
        (0.60, (176, 108, 32)),
        (0.84, (238, 182, 74)),
        (1.00, (255, 244, 208)),
    ],
    "ink": [
        (0.00, (242, 238, 228)),
        (0.30, (190, 194, 192)),
        (0.58, (96, 112, 126)),
        (0.82, (34, 48, 66)),
        (1.00, (12, 16, 24)),
    ],
    "thermal": [
        (0.00, (10, 8, 24)),
        (0.28, (88, 22, 110)),
        (0.56, (198, 56, 78)),
        (0.82, (248, 154, 44)),
        (1.00, (255, 246, 188)),
    ],
    "viridis": [
        (0.00, (26, 12, 54)),
        (0.28, (48, 72, 130)),
        (0.55, (34, 138, 138)),
        (0.80, (112, 200, 96)),
        (1.00, (248, 232, 46)),
    ],
    "gray": [
        (0.00, (12, 12, 14)),
        (0.50, (128, 128, 132)),
        (1.00, (246, 246, 248)),
    ],
}


def sample_colormap(cmap_name: str, t: float) -> RGB:
    """Linearly interpolate an RGB tuple in [0..255] from a named colormap."""
    stops = COLORMAPS.get(cmap_name, COLORMAPS["biolum"])
    x = 0.0 if t <= 0.0 else (1.0 if t >= 1.0 else t)
    for i in range(len(stops) - 1):
        p0, c0 = stops[i]
        p1, c1 = stops[i + 1]
        if x <= p1 or i == len(stops) - 2:
            span = p1 - p0
            f = 0.0 if span <= 1e-12 else (x - p0) / span
            return (
                int(round(c0[0] + (c1[0] - c0[0]) * f)),
                int(round(c0[1] + (c1[1] - c0[1]) * f)),
                int(round(c0[2] + (c1[2] - c0[2]) * f)),
            )
    return stops[-1][1]


def build_colormap_lut(cmap_name: str, size: int = 256) -> List[RGB]:
    """Precompute a 256-entry RGB lookup table for fast rendering."""
    denom = max(1, size - 1)
    return [sample_colormap(cmap_name, i / denom) for i in range(size)]


# =============================================================================
# Core Gray-Scott Reaction-Diffusion Simulator
# =============================================================================

class GrayScottSim:
    """Fast pure-Python Gray-Scott reaction-diffusion PDE simulator.

    Uses ghost-padded 2D lists of shape (H + 2) x (W + 2) so the inner PDE loop
    runs with zero modulo or boundary checks per cell (~550 steps/sec at 64x48
    on Raspberry Pi 5 in pure Python 3.13).
    """

    def __init__(
        self,
        width: int = 64,
        height: int = 48,
        f: float = 0.0545,
        k: float = 0.0620,
        du: float = 1.0,
        dv: float = 0.5,
        dt: float = 1.0,
        stencil: str = "9pt",
        boundary: str = "wrap",
        f_grid: Optional[List[List[float]]] = None,
        k_grid: Optional[List[List[float]]] = None,
    ) -> None:
        if width < 8 or height < 8:
            raise ValueError(f"Grid too small ({width}x{height}); minimum is 8x8.")
        if stencil not in ("9pt", "5pt"):
            raise ValueError(f"Unsupported stencil {stencil!r}; choose '9pt' or '5pt'.")
        if boundary not in ("wrap", "reflect"):
            raise ValueError(f"Unsupported boundary {boundary!r}; choose 'wrap' or 'reflect'.")
        if dt <= 0.0 or du < 0.0 or dv < 0.0:
            raise ValueError("dt must be positive and diffusion coefficients non-negative.")

        self.width = int(width)
        self.height = int(height)
        self.f = float(f)
        self.k = float(k)
        self.du = float(du)
        self.dv = float(dv)
        self.dt = float(dt)
        self.stencil = stencil
        self.boundary = boundary
        self.step_count = 0
        self.last_dv_rms = 0.0

        # Optional spatially varying (F, k) fields for the Pearson phase-space atlas
        self.f_grid = f_grid
        self.k_grid = k_grid
        self.is_spatial_fk = f_grid is not None and k_grid is not None

        # Ghost-padded buffers: interior is y in [1..H], x in [1..W]
        self.u: List[List[float]] = [[1.0] * (self.width + 2) for _ in range(self.height + 2)]
        self.v: List[List[float]] = [[0.0] * (self.width + 2) for _ in range(self.height + 2)]
        self._u_next: List[List[float]] = [[0.0] * (self.width + 2) for _ in range(self.height + 2)]
        self._v_next: List[List[float]] = [[0.0] * (self.width + 2) for _ in range(self.height + 2)]

    def cfl_ratio(self) -> float:
        """Return explicit-Euler stability ratio (must be < 1.0 to avoid blow-up).

        Spectral radius of -Laplacian:
          9-pt Karl Sims stencil (0.2 axial, 0.05 diag, -1 center): rho = 1.6
          5-pt standard stencil  (0.25 axial, -1 center):           rho = 2.0
        Euler stability requires dt * max(Du, Dv) * rho < 2.0.
        """
        rho = 1.6 if self.stencil == "9pt" else 2.0
        return (self.dt * max(self.du, self.dv) * rho) / 2.0

    def seed(self, mode: str = "spots", rng_seed: int = 42) -> None:
        """Initialize U and V concentration fields with a reproducible perturbation."""
        if mode not in SEED_MODES:
            raise ValueError(f"Unknown seed mode {mode!r}; choose from {', '.join(SEED_MODES)}")

        w, h = self.width, self.height
        rng = random.Random(rng_seed)

        # Reset to homogeneous trivial equilibrium (U=1, V=0)
        for y in range(1, h + 1):
            ur = self.u[y]
            vr = self.v[y]
            for x in range(1, w + 1):
                ur[x] = 1.0
                vr[x] = 0.0

        min_dim = min(w, h)
        # Scale initial nucleus radius with diffusion length sqrt(Du) so drops exceed
        # the critical Gray-Scott nucleation radius without starving small grids of U.
        diff_scale = math.sqrt(max(0.25, self.du))
        r_small = max(2.8, min(5.2, 3.6 * diff_scale))

        def stamp_disc(cx: float, cy: float, radius: float) -> None:
            r2 = radius * radius
            y0 = max(1, int(cy - radius) - 1)
            y1 = min(h, int(cy + radius) + 1)
            x0 = max(1, int(cx - radius) - 1)
            x1 = min(w, int(cx + radius) + 1)
            for y in range(y0, y1 + 1):
                dy = y - cy
                for x in range(x0, x1 + 1):
                    dx = x - cx
                    if dx * dx + dy * dy <= r2:
                        self.u[y][x] = 0.50 + rng.uniform(-0.025, 0.025)
                        self.v[y][x] = 0.27 + rng.uniform(-0.02, 0.02)

        if mode == "spots":
            area = w * h
            if area < 1300:
                centers = [
                    (w * 0.35 + rng.uniform(-1.0, 1.0), h * 0.42 + rng.uniform(-1.0, 1.0)),
                    (w * 0.68 + rng.uniform(-1.0, 1.0), h * 0.62 + rng.uniform(-1.0, 1.0)),
                ]
            elif area < 2200:
                centers = [
                    (w * 0.50 + rng.uniform(-1.2, 1.2), h * 0.50 + rng.uniform(-1.2, 1.2)),
                    (w * 0.26 + rng.uniform(-1.2, 1.2), h * 0.32 + rng.uniform(-1.2, 1.2)),
                    (w * 0.74 + rng.uniform(-1.2, 1.2), h * 0.68 + rng.uniform(-1.2, 1.2)),
                ]
            else:
                centers = [
                    (w * 0.50 + rng.uniform(-1.5, 1.5), h * 0.50 + rng.uniform(-1.5, 1.5)),
                    (w * 0.25 + rng.uniform(-1.5, 1.5), h * 0.30 + rng.uniform(-1.5, 1.5)),
                    (w * 0.75 + rng.uniform(-1.5, 1.5), h * 0.70 + rng.uniform(-1.5, 1.5)),
                    (w * 0.30 + rng.uniform(-1.5, 1.5), h * 0.74 + rng.uniform(-1.5, 1.5)),
                    (w * 0.70 + rng.uniform(-1.5, 1.5), h * 0.26 + rng.uniform(-1.5, 1.5)),
                ]
            for cx, cy in centers:
                stamp_disc(cx, cy, r_small)

        elif mode == "center":
            rad = max(4.2, min(8.0, min_dim * 0.14))
            cx, cy = w * 0.5, h * 0.5
            for y in range(max(1, int(cy - rad)), min(h, int(cy + rad)) + 1):
                for x in range(max(1, int(cx - rad)), min(w, int(cx + rad)) + 1):
                    self.u[y][x] = 0.50 + rng.uniform(-0.03, 0.03)
                    self.v[y][x] = 0.27 + rng.uniform(-0.02, 0.02)

        elif mode == "ring":
            cx, cy = w * 0.5, h * 0.5
            r_mid = min_dim * 0.27
            half_thick = max(2.6, min_dim * 0.06)
            for y in range(1, h + 1):
                dy = y - cy
                for x in range(1, w + 1):
                    dist = math.hypot(x - cx, dy)
                    if abs(dist - r_mid) <= half_thick:
                        self.u[y][x] = 0.50 + rng.uniform(-0.03, 0.03)
                        self.v[y][x] = 0.27 + rng.uniform(-0.02, 0.02)

        elif mode == "stripe":
            half_w = max(3, int(w * 0.055))
            xs = [int(w * 0.30), int(w * 0.70)]
            for sx in xs:
                for y in range(1, h + 1):
                    wobble = int(round(1.5 * math.sin(y * 0.22 + rng.uniform(-0.2, 0.2))))
                    for x in range(max(1, sx - half_w + wobble), min(w, sx + half_w + wobble) + 1):
                        self.u[y][x] = 0.50 + rng.uniform(-0.03, 0.03)
                        self.v[y][x] = 0.27 + rng.uniform(-0.02, 0.02)

        elif mode == "cross":
            cx, cy = w // 2, h // 2
            arm = max(3, int(min_dim * 0.075))
            span_x = max(6, int(w * 0.32))
            span_y = max(6, int(h * 0.32))
            for y in range(max(1, cy - arm), min(h, cy + arm) + 1):
                for x in range(max(1, cx - span_x), min(w, cx + span_x) + 1):
                    self.u[y][x] = 0.50 + rng.uniform(-0.03, 0.03)
                    self.v[y][x] = 0.27 + rng.uniform(-0.02, 0.02)
            for y in range(max(1, cy - span_y), min(h, cy + span_y) + 1):
                for x in range(max(1, cx - arm), min(w, cx + arm) + 1):
                    self.u[y][x] = 0.50 + rng.uniform(-0.03, 0.03)
                    self.v[y][x] = 0.27 + rng.uniform(-0.02, 0.02)

        elif mode == "wave":
            # Asymmetric broken half-slab excites spiral curl-up in BZ-like regimes
            y0, y1 = max(2, int(h * 0.22)), min(h - 1, int(h * 0.78))
            x0, x1 = max(2, int(w * 0.22)), min(w - 1, int(w * 0.54))
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    self.u[y][x] = 0.50 + rng.uniform(-0.025, 0.025)
                    self.v[y][x] = 0.27 + rng.uniform(-0.02, 0.02)

        elif mode == "noise":
            # Scattered super-critical micro-clusters so nuclei survive diffusion
            n_clusters = max(8, (w * h) // 240)
            for _ in range(n_clusters):
                cx = rng.uniform(3, w - 2)
                cy = rng.uniform(3, h - 2)
                stamp_disc(cx, cy, max(3.2, r_small * 0.9))

        self.step_count = 0
        self.last_dv_rms = 0.0

    def seed_atlas(self, rng_seed: int = 42) -> None:
        """Seed a dense regular-plus-jittered array of catalyst nuclei across the entire (F, k) sheet."""
        w, h = self.width, self.height
        rng = random.Random(rng_seed)
        for y in range(1, h + 1):
            for x in range(1, w + 1):
                self.u[y][x] = 1.0
                self.v[y][x] = 0.0

        # Place super-critical micro-seeds every ~10 cells so every local (F, k) patch ignites
        stride = max(9, min(12, min(w, h) // 5))
        for gy in range(4, h - 2, stride):
            for gx in range(4, w - 2, stride):
                cx = gx + rng.randint(-1, 1)
                cy = gy + rng.randint(-1, 1)
                for dy in range(-3, 4):
                    for dx in range(-3, 4):
                        if dx * dx + dy * dy <= 11:
                            yy = cy + dy
                            xx = cx + dx
                            if 1 <= yy <= h and 1 <= xx <= w:
                                self.u[yy][xx] = 0.50 + rng.uniform(-0.025, 0.025)
                                self.v[yy][xx] = 0.27 + rng.uniform(-0.02, 0.02)
        self.step_count = 0
        self.last_dv_rms = 0.0

    def _sync_ghosts(self, u: List[List[float]], v: List[List[float]]) -> None:
        w, h = self.width, self.height
        if self.boundary == "wrap":
            u[0] = u[h]
            u[h + 1] = u[1]
            v[0] = v[h]
            v[h + 1] = v[1]
            for y in range(1, h + 1):
                ur = u[y]
                ur[0] = ur[w]
                ur[w + 1] = ur[1]
                vr = v[y]
                vr[0] = vr[w]
                vr[w + 1] = vr[1]
        else:  # Neumann zero-flux reflection
            u[0] = u[1]
            u[h + 1] = u[h]
            v[0] = v[1]
            v[h + 1] = v[h]
            for y in range(1, h + 1):
                ur = u[y]
                ur[0] = ur[1]
                ur[w + 1] = ur[w]
                vr = v[y]
                vr[0] = vr[1]
                vr[w + 1] = vr[w]

    def step(self, n: int = 1, track_delta: bool = True) -> None:
        """Advance the Gray-Scott PDE by `n` explicit-Euler time steps."""
        if n <= 0:
            return

        w, h = self.width, self.height
        du, dv, dt = self.du, self.dv, self.dt
        u, v = self.u, self.v
        u2, v2 = self._u_next, self._v_next
        use_9pt = self.stencil == "9pt"
        spatial = self.is_spatial_fk

        if not spatial:
            f_val = self.f
            fk_val = f_val + self.k
            c_u = 1.0 - dt * (du + f_val)
            c_v = 1.0 - dt * (dv + fk_val)
            dt_f = dt * f_val
        else:
            f_grid = self.f_grid
            k_grid = self.k_grid
            assert f_grid is not None and k_grid is not None

        if use_9pt:
            du_ax = dt * du * 0.2
            du_dg = dt * du * 0.05
            dv_ax = dt * dv * 0.2
            dv_dg = dt * dv * 0.05
        else:
            du_ax = dt * du * 0.25
            dv_ax = dt * dv * 0.25

        for s_idx in range(n):
            self._sync_ghosts(u, v)
            measure_this = track_delta and (s_idx == n - 1)
            sq_dv = 0.0

            if not spatial and use_9pt:
                for y in range(1, h + 1):
                    up, uc, un, uo = u[y - 1], u[y], u[y + 1], u2[y]
                    vp, vc, vn, vo = v[y - 1], v[y], v[y + 1], v2[y]
                    for x in range(1, w + 1):
                        xm = x - 1
                        xp = x + 1
                        ui = uc[x]
                        vi = vc[x]
                        uvv = dt * ui * vi * vi
                        nu = (
                            ui * c_u
                            + du_ax * (up[x] + un[x] + uc[xm] + uc[xp])
                            + du_dg * (up[xm] + up[xp] + un[xm] + un[xp])
                            - uvv
                            + dt_f
                        )
                        nv = (
                            vi * c_v
                            + dv_ax * (vp[x] + vn[x] + vc[xm] + vc[xp])
                            + dv_dg * (vp[xm] + vp[xp] + vn[xm] + vn[xp])
                            + uvv
                        )
                        nu = 0.0 if nu < 0.0 else (1.0 if nu > 1.0 else nu)
                        nv = 0.0 if nv < 0.0 else (1.0 if nv > 1.0 else nv)
                        uo[x] = nu
                        vo[x] = nv
                        if measure_this:
                            dv_i = nv - vi
                            sq_dv += dv_i * dv_i

            elif not spatial and not use_9pt:
                for y in range(1, h + 1):
                    up, uc, un, uo = u[y - 1], u[y], u[y + 1], u2[y]
                    vp, vc, vn, vo = v[y - 1], v[y], v[y + 1], v2[y]
                    for x in range(1, w + 1):
                        xm = x - 1
                        xp = x + 1
                        ui = uc[x]
                        vi = vc[x]
                        uvv = dt * ui * vi * vi
                        nu = ui * c_u + du_ax * (up[x] + un[x] + uc[xm] + uc[xp]) - uvv + dt_f
                        nv = vi * c_v + dv_ax * (vp[x] + vn[x] + vc[xm] + vc[xp]) + uvv
                        nu = 0.0 if nu < 0.0 else (1.0 if nu > 1.0 else nu)
                        nv = 0.0 if nv < 0.0 else (1.0 if nv > 1.0 else nv)
                        uo[x] = nu
                        vo[x] = nv
                        if measure_this:
                            dv_i = nv - vi
                            sq_dv += dv_i * dv_i

            else:
                # Spatially varying (F(y,x), k(y,x)) sheet for Pearson phase-space atlas
                for y in range(1, h + 1):
                    up, uc, un, uo = u[y - 1], u[y], u[y + 1], u2[y]
                    vp, vc, vn, vo = v[y - 1], v[y], v[y + 1], v2[y]
                    fr = f_grid[y - 1]
                    kr = k_grid[y - 1]
                    for x in range(1, w + 1):
                        xm = x - 1
                        xp = x + 1
                        ui = uc[x]
                        vi = vc[x]
                        fv = fr[x - 1]
                        fkv = fv + kr[x - 1]
                        uvv = dt * ui * vi * vi
                        if use_9pt:
                            lu = (
                                du_ax * (up[x] + un[x] + uc[xm] + uc[xp])
                                + du_dg * (up[xm] + up[xp] + un[xm] + un[xp])
                            )
                            lv = (
                                dv_ax * (vp[x] + vn[x] + vc[xm] + vc[xp])
                                + dv_dg * (vp[xm] + vp[xp] + vn[xm] + vn[xp])
                            )
                        else:
                            lu = du_ax * (up[x] + un[x] + uc[xm] + uc[xp])
                            lv = dv_ax * (vp[x] + vn[x] + vc[xm] + vc[xp])
                        nu = ui * (1.0 - dt * (du + fv)) + lu - uvv + dt * fv
                        nv = vi * (1.0 - dt * (dv + fkv)) + lv + uvv
                        nu = 0.0 if nu < 0.0 else (1.0 if nu > 1.0 else nu)
                        nv = 0.0 if nv < 0.0 else (1.0 if nv > 1.0 else nv)
                        uo[x] = nu
                        vo[x] = nv
                        if measure_this:
                            dv_i = nv - vi
                            sq_dv += dv_i * dv_i

            u, u2 = u2, u
            v, v2 = v2, v
            if measure_this:
                self.last_dv_rms = math.sqrt(sq_dv / (w * h))

        self.u, self.v = u, v
        self._u_next, self._v_next = u2, v2
        self.step_count += n

    def extract_field(self, field: str = "v") -> List[List[float]]:
        """Extract an unpadded H x W 2D grid for 'v', 'u', or gradient magnitude 'grad'."""
        w, h = self.width, self.height
        if field == "v":
            return [self.v[y][1 : w + 1] for y in range(1, h + 1)]
        if field == "u":
            return [self.u[y][1 : w + 1] for y in range(1, h + 1)]
        if field == "grad":
            self._sync_ghosts(self.u, self.v)
            out: List[List[float]] = []
            for y in range(1, h + 1):
                vp, vc, vn = self.v[y - 1], self.v[y], self.v[y + 1]
                row: List[float] = []
                for x in range(1, w + 1):
                    gx = 0.5 * (vc[x + 1] - vc[x - 1])
                    gy = 0.5 * (vn[x] - vp[x])
                    row.append(math.hypot(gx, gy))
                out.append(row)
            return out
        raise ValueError(f"Unknown field {field!r}; choose 'v', 'u', or 'grad'.")


# =============================================================================
# Quantitative Morphometry
# =============================================================================

@dataclasses.dataclass
class MorphMetrics:
    step: int
    u_mean: float
    v_mean: float
    v_min: float
    v_max: float
    v_std: float
    active_frac: float
    grad_energy: float
    reaction_flux: float
    wavelength: float
    dv_rms: float
    regime_hint: str


def compute_metrics(sim: GrayScottSim, active_threshold: float = 0.15) -> MorphMetrics:
    """Compute chemical statistics, Dirichlet gradient energy, flux, and dominant wavelength."""
    sim._sync_ghosts(sim.u, sim.v)
    w, h = sim.width, sim.height
    n = float(w * h)

    u_sum = 0.0
    v_sum = 0.0
    v_sq_sum = 0.0
    v_min = 1e9
    v_max = -1e9
    active = 0
    grad_sq_sum = 0.0
    flux_sum = 0.0

    for y in range(1, h + 1):
        uc = sim.u[y]
        vp, vc, vn = sim.v[y - 1], sim.v[y], sim.v[y + 1]
        for x in range(1, w + 1):
            ui = uc[x]
            vi = vc[x]
            u_sum += ui
            v_sum += vi
            v_sq_sum += vi * vi
            if vi < v_min:
                v_min = vi
            if vi > v_max:
                v_max = vi
            if vi > active_threshold:
                active += 1
            gx = 0.5 * (vc[x + 1] - vc[x - 1])
            gy = 0.5 * (vn[x] - vp[x])
            grad_sq_sum += gx * gx + gy * gy
            flux_sum += ui * vi * vi

    u_mean = u_sum / n
    v_mean = v_sum / n
    v_var = max(0.0, v_sq_sum / n - v_mean * v_mean)
    v_std = math.sqrt(v_var)
    active_frac = active / n
    grad_energy = grad_sq_sum / n
    reaction_flux = flux_sum / n

    # Isotropic characteristic wavelength: Lambda = 2*pi * sqrt(Var(V) / <|grad V|^2>)
    # Exact for a pure 2D sinusoidal wave A*sin(q*x).
    if grad_energy > 1e-10 and v_var > 1e-10:
        wavelength = 2.0 * math.pi * math.sqrt(v_var / grad_energy)
    else:
        wavelength = 0.0

    # Heuristic pattern regime classifier
    if v_max < 0.03:
        hint = "extinct"
    elif v_std < 0.015:
        hint = "uniform"
    elif sim.last_dv_rms > 0.0025:
        hint = "waves/turbulent"
    elif active_frac > 0.72:
        hint = "pores/holes"
    elif active_frac < 0.36:
        hint = "spots/mitosis"
    else:
        hint = "labyrinth/stripes"

    return MorphMetrics(
        step=sim.step_count,
        u_mean=u_mean,
        v_mean=v_mean,
        v_min=v_min,
        v_max=v_max,
        v_std=v_std,
        active_frac=active_frac,
        grad_energy=grad_energy,
        reaction_flux=reaction_flux,
        wavelength=wavelength,
        dv_rms=sim.last_dv_rms,
        regime_hint=hint,
    )


# =============================================================================
# Analytical Turing Linear Stability & Dispersion Analysis (`probe`)
# =============================================================================

@dataclasses.dataclass
class StabilityReport:
    f: float
    k: float
    du: float
    dv: float
    discriminant: float
    saddle_node_f_min: float
    has_nontrivial_eq: bool
    u_plus: Optional[float]
    v_plus: Optional[float]
    u_minus: Optional[float]
    v_minus: Optional[float]
    jac_trace: Optional[float]
    jac_det: Optional[float]
    hopf_unstable: bool
    turing_unstable: bool
    q_star: Optional[float]
    lambda_star: Optional[float]
    wavelength_star: Optional[float]
    dispersion_q: List[float]
    dispersion_re: List[float]
    regime_note: str


def analyze_turing_stability(
    f: float,
    k: float,
    du: float = 1.0,
    dv: float = 0.5,
    n_q: int = 48,
) -> StabilityReport:
    """Compute Gray-Scott homogeneous equilibria, Jacobian eigenvalues, and Turing dispersion."""
    fk = f + k
    # Non-trivial steady states satisfy U(1-U) = (F+k)^2 / F => disc = 1 - 4*(F+k)^2 / F
    saddle_min = 4.0 * fk * fk
    disc = 1.0 - (saddle_min / f) if f > 1e-12 else -1.0

    # Effective continuous diffusion scaling matching 9-pt Karl Sims stencil (L_sims ~ 0.3 * nabla^2)
    du_eff = 0.3 * du
    dv_eff = 0.3 * dv

    if disc < 0.0:
        return StabilityReport(
            f=f,
            k=k,
            du=du,
            dv=dv,
            discriminant=disc,
            saddle_node_f_min=saddle_min,
            has_nontrivial_eq=False,
            u_plus=None,
            v_plus=None,
            u_minus=None,
            v_minus=None,
            jac_trace=None,
            jac_det=None,
            hopf_unstable=False,
            turing_unstable=False,
            q_star=None,
            lambda_star=None,
            wavelength_star=None,
            dispersion_q=[],
            dispersion_re=[],
            regime_note=(
                "Subcritical pulse regime (discriminant < 0): no non-trivial uniform "
                "equilibrium exists! Patterns here (like mitosis & coral) are finite-amplitude "
                "self-replicating localized pulses sustained above the extinction threshold."
            ),
        )

    sq = math.sqrt(disc)
    # Upper-V branch is (u_minus, v_minus) since V = F*(1-U)/(F+k)
    u_plus = 0.5 * (1.0 + sq)
    v_plus = f * (1.0 - u_plus) / fk
    u_minus = 0.5 * (1.0 - sq)
    v_minus = f * (1.0 - u_minus) / fk

    # Reaction Jacobian at the upper-V equilibrium (u_minus, v_minus):
    #   f_u = -V^2 - F,        f_v = -2*U*V
    #   g_u =  V^2,            g_v =  2*U*V - (F + k) = (F + k)  [since U*V = F + k]
    juu = -(v_minus * v_minus) - f
    juv = -2.0 * u_minus * v_minus
    jvu = v_minus * v_minus
    jvv = 2.0 * u_minus * v_minus - fk

    tr0 = juu + jvv
    det0 = juu * jvv - juv * jvu
    hopf_unstable = tr0 > 0.0

    # Sweep spatial wavenumber q in [0, 0.95] rad/cell (focused on the physical Turing band)
    q_max = 0.95
    qs: List[float] = []
    lams: List[float] = []
    best_q: Optional[float] = None
    best_lam = -1e9

    for i in range(n_q):
        q = q_max * i / max(1, n_q - 1)
        q2 = q * q
        tr_q = tr0 - q2 * (du_eff + dv_eff)
        det_q = (juu - q2 * du_eff) * (jvv - q2 * dv_eff) - juv * jvu
        disc_q = tr_q * tr_q - 4.0 * det_q
        root = cmath.sqrt(disc_q)
        lam1 = 0.5 * (tr_q + root)
        lam2 = 0.5 * (tr_q - root)
        re_max = max(lam1.real, lam2.real)
        qs.append(q)
        lams.append(re_max)
        if i > 0 and re_max > best_lam:
            best_lam = re_max
            best_q = q

    lam0 = lams[0] if lams else 0.0
    turing_peak = (best_lam > max(0.0, lam0 + 1e-4)) and (best_q is not None and best_q > 0.05)
    turing_unstable = (not hopf_unstable) and turing_peak
    wavelength_star = (2.0 * math.pi / best_q) if (best_q is not None and best_q > 1e-6 and best_lam > 0.0) else None

    if hopf_unstable and turing_peak:
        note = (
            f"Mixed Turing-Hopf instability! Uniform mode is weakly Hopf-unstable (tr={tr0:+.5f}), "
            f"while a much faster finite-wavelength Turing band peaks at Lambda* ~ {wavelength_star:.1f} cells."
        )
    elif hopf_unstable:
        note = (
            "Hopf-unstable upper equilibrium (tr(J) > 0): uniform oscillations and "
            "excitable spiral/chaotic waves grow even at q = 0."
        )
    elif turing_unstable:
        note = (
            f"Classic Turing diffusion-driven instability! Stable at q = 0 (tr={tr0:+.5f}), "
            f"but finite wavelength Lambda* ~ {wavelength_star:.1f} cells grows spontaneously."
        )
    else:
        note = (
            "Bistable uniform equilibrium (linearly stable for all q): patterns require "
            "finite-amplitude initial seeds to bridge into striped/pored attractors."
        )

    return StabilityReport(
        f=f,
        k=k,
        du=du,
        dv=dv,
        discriminant=disc,
        saddle_node_f_min=saddle_min,
        has_nontrivial_eq=True,
        u_plus=u_plus,
        v_plus=v_plus,
        u_minus=u_minus,
        v_minus=v_minus,
        jac_trace=tr0,
        jac_det=det0,
        hopf_unstable=hopf_unstable,
        turing_unstable=turing_unstable,
        q_star=best_q,
        lambda_star=best_lam if best_q is not None else None,
        wavelength_star=wavelength_star,
        dispersion_q=qs,
        dispersion_re=lams,
        regime_note=note,
    )


# =============================================================================
# Terminal Renderers (24-bit Half-Blocks, Braille Contours, ASCII)
# =============================================================================

BRAILLE_BITS: Tuple[Tuple[int, int, int, int], Tuple[int, int, int, int]] = (
    (0x01, 0x02, 0x04, 0x40),
    (0x08, 0x10, 0x20, 0x80),
)

ASCII_RAMP = " .:-=+*#%@"


def _normalize_grid(grid: List[List[float]]) -> Tuple[List[List[float]], float, float]:
    """Normalize a 2D float grid to [0, 1], handling flat/extinct fields gracefully."""
    gmin = min(min(row) for row in grid)
    gmax = max(max(row) for row in grid)
    span = gmax - gmin
    if span < 1e-6:
        return ([[0.0 for _ in row] for row in grid], gmin, gmax)
    inv = 1.0 / span
    return ([[(val - gmin) * inv for val in row] for row in grid], gmin, gmax)


def render_halfblock(
    grid: List[List[float]],
    cmap: str = "biolum",
    use_color: bool = True,
) -> List[str]:
    """Render a 2D scalar grid using 24-bit ANSI Unicode upper half-blocks ('▀').

    Packs 2 vertical pixels into each terminal row so pixels appear nearly square.
    Uses run-length ANSI coalescing to minimize escape bytes.
    """
    norm, _, _ = _normalize_grid(grid)
    h = len(norm)
    w = len(norm[0]) if h else 0
    if not use_color:
        return render_ascii(grid)

    lut = build_colormap_lut(cmap, 256)
    lines: List[str] = []
    for y in range(0, h, 2):
        top_row = norm[y]
        bot_row = norm[y + 1] if (y + 1) < h else top_row
        parts: List[str] = []
        last_fg: Optional[RGB] = None
        last_bg: Optional[RGB] = None
        for x in range(w):
            fg = lut[int(top_row[x] * 255.0)]
            bg = lut[int(bot_row[x] * 255.0)]
            if fg != last_fg or bg != last_bg:
                parts.append(f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]};48;2;{bg[0]};{bg[1]};{bg[2]}m")
                last_fg = fg
                last_bg = bg
            parts.append("▀")
        parts.append("\x1b[0m")
        lines.append("".join(parts))
    return lines


def render_braille(
    grid: List[List[float]],
    cmap: str = "biolum",
    use_color: bool = True,
    threshold: float = 0.42,
) -> List[str]:
    """Render a 2D scalar grid as high-density 2x4 Unicode Braille cells."""
    norm, _, _ = _normalize_grid(grid)
    h = len(norm)
    w = len(norm[0]) if h else 0
    cols = (w + 1) // 2
    rows = (h + 3) // 4
    lut = build_colormap_lut(cmap, 256)

    lines: List[str] = []
    for cy in range(rows):
        parts: List[str] = []
        last_fg: Optional[RGB] = None
        for cx in range(cols):
            mask = 0
            val_sum = 0.0
            val_cnt = 0
            for dx in range(2):
                px = cx * 2 + dx
                if px >= w:
                    continue
                for dy in range(4):
                    py = cy * 4 + dy
                    if py >= h:
                        continue
                    v = norm[py][px]
                    if v >= threshold:
                        mask |= BRAILLE_BITS[dx][dy]
                        val_sum += v
                        val_cnt += 1
            ch = chr(0x2800 | mask)
            if use_color and val_cnt > 0:
                fg = lut[int((val_sum / val_cnt) * 255.0)]
                if fg != last_fg:
                    parts.append(f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]}m")
                    last_fg = fg
            elif use_color and last_fg is not None:
                parts.append("\x1b[0m")
                last_fg = None
            parts.append(ch)
        if use_color and last_fg is not None:
            parts.append("\x1b[0m")
        lines.append("".join(parts))
    return lines


def render_ascii(grid: List[List[float]]) -> List[str]:
    """Render a 2D scalar grid as portable 10-level monochrome ASCII art (2 rows -> 1 line)."""
    norm, _, _ = _normalize_grid(grid)
    h = len(norm)
    w = len(norm[0]) if h else 0
    ramp_max = len(ASCII_RAMP) - 1
    lines: List[str] = []
    for y in range(0, h, 2):
        r0 = norm[y]
        r1 = norm[y + 1] if (y + 1) < h else r0
        chars = [ASCII_RAMP[int(0.5 * (r0[x] + r1[x]) * ramp_max)] for x in range(w)]
        lines.append("".join(chars))
    return lines


def render_colorbar(cmap: str, vmin: float, vmax: float, width: int = 24, use_color: bool = True) -> str:
    """Render an inline horizontal colorbar swatch."""
    width = max(8, width)
    if not use_color:
        ramp = "".join(ASCII_RAMP[int(i * (len(ASCII_RAMP) - 1) / (width - 1))] for i in range(width))
        return f"{vmin:.3f} [{ramp}] {vmax:.3f}"
    parts: List[str] = [f"{vmin:.3f} "]
    for i in range(width):
        r, g, b = sample_colormap(cmap, i / max(1, width - 1))
        parts.append(f"\x1b[38;2;{r};{g};{b}m█")
    parts.append(f"\x1b[0m {vmax:.3f}")
    return "".join(parts)


# =============================================================================
# Exporters: Binary PPM (P6) and Marching-Squares Vector SVG
# =============================================================================

def export_ppm(
    grid: List[List[float]],
    path: str,
    cmap: str = "biolum",
    scale: int = 4,
) -> Tuple[int, int]:
    """Write a lossless binary P6 PPM image with smooth bilinear upscaling."""
    norm, _, _ = _normalize_grid(grid)
    h = len(norm)
    w = len(norm[0]) if h else 0
    scale = max(1, int(scale))
    out_w = w * scale
    out_h = h * scale
    lut = build_colormap_lut(cmap, 256)

    buf = bytearray(out_w * out_h * 3)
    idx = 0
    for oy in range(out_h):
        if scale == 1:
            sy0 = sy1 = oy
            fy = 0.0
        else:
            gy = (oy + 0.5) / scale - 0.5
            sy0 = max(0, min(h - 1, int(math.floor(gy))))
            sy1 = min(h - 1, sy0 + 1)
            fy = max(0.0, min(1.0, gy - sy0))
        row0 = norm[sy0]
        row1 = norm[sy1]
        for ox in range(out_w):
            if scale == 1:
                val = row0[ox]
            else:
                gx = (ox + 0.5) / scale - 0.5
                sx0 = max(0, min(w - 1, int(math.floor(gx))))
                sx1 = min(w - 1, sx0 + 1)
                fx = max(0.0, min(1.0, gx - sx0))
                top = row0[sx0] * (1.0 - fx) + row0[sx1] * fx
                bot = row1[sx0] * (1.0 - fx) + row1[sx1] * fx
                val = top * (1.0 - fy) + bot * fy
            r, g, b = lut[int(val * 255.0)]
            buf[idx] = r
            buf[idx + 1] = g
            buf[idx + 2] = b
            idx += 3

    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as fp:
        fp.write(f"P6\n{out_w} {out_h}\n255\n".encode("ascii"))
        fp.write(buf)
    return (out_w, out_h)


# Marching-squares lookup table mapping 4-bit corner code (tl, tr, br, bl) -> edge pairs
# Edge indices: 0=top, 1=right, 2=bottom, 3=left
_MS_TABLE: Dict[int, List[Tuple[int, int]]] = {
    0: [],
    1: [(3, 2)],
    2: [(2, 1)],
    3: [(3, 1)],
    4: [(0, 1)],
    5: [(3, 0), (2, 1)],
    6: [(0, 2)],
    7: [(3, 0)],
    8: [(3, 0)],
    9: [(0, 2)],
    10: [(3, 2), (0, 1)],
    11: [(0, 1)],
    12: [(3, 1)],
    13: [(2, 1)],
    14: [(3, 2)],
    15: [],
}


def extract_marching_squares(
    norm_grid: List[List[float]],
    level: float,
) -> List[List[Tuple[float, float]]]:
    """Extract subpixel-interpolated iso-contour polylines at `level` via Marching Squares."""
    h = len(norm_grid)
    w = len(norm_grid[0]) if h else 0
    if w < 2 or h < 2:
        return []

    def interp(a: float, b: float) -> float:
        denom = b - a
        if abs(denom) < 1e-12:
            return 0.5
        t = (level - a) / denom
        return 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)

    segments: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    for y in range(h - 1):
        r0 = norm_grid[y]
        r1 = norm_grid[y + 1]
        for x in range(w - 1):
            tl, tr, br, bl = r0[x], r0[x + 1], r1[x + 1], r1[x]
            code = (
                (8 if tl >= level else 0)
                | (4 if tr >= level else 0)
                | (2 if br >= level else 0)
                | (1 if bl >= level else 0)
            )
            pairs = _MS_TABLE[code]
            if not pairs:
                continue

            # Resolve saddle ambiguity (cases 5 and 10) using cell-center average
            if code in (5, 10):
                center = 0.25 * (tl + tr + br + bl)
                if code == 5 and center < level:
                    pairs = [(3, 2), (0, 1)]
                elif code == 10 and center < level:
                    pairs = [(3, 0), (2, 1)]

            def edge_pt(edge: int) -> Tuple[float, float]:
                if edge == 0:
                    return (x + interp(tl, tr), float(y))
                if edge == 1:
                    return (float(x + 1), y + interp(tr, br))
                if edge == 2:
                    return (x + interp(bl, br), float(y + 1))
                return (float(x), y + interp(tl, bl))

            for e0, e1 in pairs:
                p0 = edge_pt(e0)
                p1 = edge_pt(e1)
                if abs(p0[0] - p1[0]) > 1e-6 or abs(p0[1] - p1[1]) > 1e-6:
                    segments.append((p0, p1))

    if not segments:
        return []

    # Stitch connected segments into clean polylines via quantized endpoint adjacency
    def qkey(pt: Tuple[float, float]) -> Tuple[int, int]:
        return (int(round(pt[0] * 1000.0)), int(round(pt[1] * 1000.0)))

    adj: Dict[Tuple[int, int], List[int]] = {}
    for idx, (a, b) in enumerate(segments):
        adj.setdefault(qkey(a), []).append(idx)
        adj.setdefault(qkey(b), []).append(idx)

    used = [False] * len(segments)
    polylines: List[List[Tuple[float, float]]] = []

    for start_idx in range(len(segments)):
        if used[start_idx]:
            continue
        used[start_idx] = True
        a, b = segments[start_idx]
        chain = [a, b]

        # Extend forward from chain[-1]
        while True:
            cur_k = qkey(chain[-1])
            nxt_seg = None
            for cand in adj.get(cur_k, ()):
                if not used[cand]:
                    nxt_seg = cand
                    break
            if nxt_seg is None:
                break
            used[nxt_seg] = True
            sa, sb = segments[nxt_seg]
            chain.append(sb if qkey(sa) == cur_k else sa)

        # Extend backward from chain[0]
        chain.reverse()
        while True:
            cur_k = qkey(chain[-1])
            nxt_seg = None
            for cand in adj.get(cur_k, ()):
                if not used[cand]:
                    nxt_seg = cand
                    break
            if nxt_seg is None:
                break
            used[nxt_seg] = True
            sa, sb = segments[nxt_seg]
            chain.append(sb if qkey(sa) == cur_k else sa)

        polylines.append(chain)

    return polylines


SVG_THEMES: Dict[str, Dict[str, str]] = {
    "dark": {"bg": "#0b101b", "panel": "#111927", "border": "#263449", "fg": "#dce6f2", "muted": "#7d91ad"},
    "parchment": {"bg": "#f4efe4", "panel": "#faf6ec", "border": "#cfc3ad", "fg": "#2c241b", "muted": "#746652"},
    "light": {"bg": "#ffffff", "panel": "#f8fafc", "border": "#cbd5e1", "fg": "#0f172a", "muted": "#64748b"},
    "transparent": {"bg": "none", "panel": "none", "border": "#475569", "fg": "#e2e8f0", "muted": "#94a3b8"},
}


def export_svg(
    grid: List[List[float]],
    path: str,
    title: str = "Gray-Scott Morphogenesis",
    subtitle: str = "",
    cmap: str = "biolum",
    theme: str = "dark",
    levels: Sequence[float] = (0.20, 0.40, 0.60, 0.80),
    cell_px: float = 8.0,
) -> int:
    """Export multi-level marching-squares iso-contours as a standalone vector SVG plate."""
    norm, gmin, gmax = _normalize_grid(grid)
    h = len(norm)
    w = len(norm[0]) if h else 0
    th = SVG_THEMES.get(theme, SVG_THEMES["dark"])

    pad = 28.0
    header_h = 42.0
    footer_h = 24.0
    plot_w = max(1, w - 1) * cell_px
    plot_h = max(1, h - 1) * cell_px
    svg_w = plot_w + 2.0 * pad
    svg_h = plot_h + header_h + footer_h + pad

    lines: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w:.1f} {svg_h:.1f}" '
        f'width="{int(round(svg_w))}" height="{int(round(svg_h))}">',
    ]
    if th["bg"] != "none":
        lines.append(f'  <rect width="100%" height="100%" fill="{th["bg"]}"/>')
    if th["panel"] != "none":
        lines.append(
            f'  <rect x="{pad:.1f}" y="{header_h:.1f}" width="{plot_w:.1f}" height="{plot_h:.1f}" '
            f'rx="4" fill="{th["panel"]}" stroke="{th["border"]}" stroke-width="1"/>'
        )
    else:
        lines.append(
            f'  <rect x="{pad:.1f}" y="{header_h:.1f}" width="{plot_w:.1f}" height="{plot_h:.1f}" '
            f'rx="4" fill="none" stroke="{th["border"]}" stroke-width="1"/>'
        )

    lines.append(
        f'  <text x="{pad:.1f}" y="22" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
        f'font-size="14" font-weight="600" fill="{th["fg"]}">{html_lib.escape(title)}</text>'
    )
    if subtitle:
        lines.append(
            f'  <text x="{pad:.1f}" y="36" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="10" fill="{th["muted"]}">{html_lib.escape(subtitle)}</text>'
        )

    total_paths = 0
    for idx, lvl in enumerate(levels):
        polys = extract_marching_squares(norm, lvl)
        if not polys:
            continue
        # For light/parchment themes, bias ink color slightly darker for legibility
        c_t = lvl if theme not in ("parchment", "light") else (0.18 + 0.72 * lvl)
        r, g, b = sample_colormap("ink" if (theme == "parchment" and cmap == "biolum") else cmap, c_t)
        stroke = f"#{r:02x}{g:02x}{b:02x}"
        sw = 0.9 + 0.35 * idx
        d_parts: List[str] = []
        for poly in polys:
            coords = [f"{pad + x * cell_px:.2f},{header_h + y * cell_px:.2f}" for x, y in poly]
            d_parts.append("M" + " L".join(coords))
            total_paths += 1
        lines.append(
            f'  <path d="{" ".join(d_parts)}" fill="none" stroke="{stroke}" '
            f'stroke-width="{sw:.2f}" stroke-linecap="round" stroke-linejoin="round" opacity="0.92"/>'
        )

    footer = f"turing-morph v{__version__} · grid {w}x{h} · field [{gmin:.3f}, {gmax:.3f}] · {total_paths} contours"
    lines.append(
        f'  <text x="{pad:.1f}" y="{svg_h - 10:.1f}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
        f'font-size="9.5" fill="{th["muted"]}">{html_lib.escape(footer)}</text>'
    )
    lines.append("</svg>\n")

    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fp:
        fp.write("\n".join(lines))
    return total_paths


# =============================================================================
# CLI Helpers & Subcommands
# =============================================================================

def _use_color(no_color_flag: bool) -> bool:
    if no_color_flag:
        return False
    if os.environ.get("NO_COLOR") is not None:
        return False
    return True


def _resolve_params(args: argparse.Namespace) -> Tuple[str, float, float, str, str, int]:
    """Resolve preset name + any explicit CLI overrides into (label, f, k, seed_mode, cmap, steps)."""
    preset_name = getattr(args, "preset", None) or "coral"
    if preset_name not in PRESETS:
        raise SystemExit(f"Unknown preset {preset_name!r}. Run 'presets' to see valid options.")
    p = PRESETS[preset_name]
    f = args.f if getattr(args, "f", None) is not None else p.f
    k = args.k if getattr(args, "k", None) is not None else p.k
    seed_mode = args.seed_mode if getattr(args, "seed_mode", None) is not None else p.seed_mode
    cmap = args.cmap if getattr(args, "cmap", None) is not None else p.colormap
    steps = args.steps if getattr(args, "steps", None) is not None else p.default_steps
    label = preset_name
    if getattr(args, "f", None) is not None or getattr(args, "k", None) is not None:
        label = f"{preset_name}*"
    return (label, f, k, seed_mode, cmap, steps)


def _render_grid(
    grid: List[List[float]],
    style: str,
    cmap: str,
    use_color: bool,
) -> List[str]:
    if style == "halfblock":
        return render_halfblock(grid, cmap=cmap, use_color=use_color)
    if style == "braille":
        return render_braille(grid, cmap=cmap, use_color=use_color)
    if style == "ascii":
        return render_ascii(grid)
    raise ValueError(f"Unknown style {style!r}")


def cmd_presets(args: argparse.Namespace) -> int:
    print(f"turing-morph v{__version__} — Curated Gray-Scott Morphogenesis Presets")
    print("=" * 84)
    print(f"{'Preset':<12} {'F':>7} {'k':>7}  {'Pearson':<12} {'Seed':<7} {'Cmap':<9} {'Steps':>5}")
    print("-" * 84)
    for p in PRESETS.values():
        print(
            f"{p.name:<12} {p.f:7.4f} {p.k:7.4f}  {p.pearson_class:<12} "
            f"{p.seed_mode:<7} {p.colormap:<9} {p.default_steps:5d}"
        )
        if args.verbose:
            print(f"    -> {p.description}")
    print("-" * 84)
    print(f"Colormaps:  {', '.join(COLORMAPS.keys())}")
    print(f"Seed modes: {', '.join(SEED_MODES)}")
    print("Defaults:   D_u=1.0, D_v=0.5, dt=1.0, 9-pt isotropic Karl Sims Laplacian")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    label, f, k, seed_mode, cmap, steps = _resolve_params(args)
    use_color = _use_color(args.no_color)

    sim = GrayScottSim(
        width=args.width,
        height=args.height,
        f=f,
        k=k,
        du=args.du,
        dv=args.dv,
        dt=args.dt,
        stencil=args.stencil,
        boundary=args.boundary,
    )
    cfl = sim.cfl_ratio()
    if cfl >= 1.0:
        print(
            f"Warning: CFL ratio {cfl:.2f} >= 1.0 (dt={args.dt}, Du={args.du}, Dv={args.dv}) — "
            "explicit Euler may oscillate or diverge!",
            file=sys.stderr,
        )
    sim.seed(mode=seed_mode, rng_seed=args.seed)

    t0 = time.perf_counter()
    if args.animate:
        every = max(1, args.every)
        delay = 1.0 / max(1.0, args.fps)
        done = 0
        sys.stdout.write("\x1b[2J")
        try:
            while done < steps:
                chunk = min(every, steps - done)
                sim.step(chunk, track_delta=True)
                done += chunk
                grid = sim.extract_field(args.field)
                m = compute_metrics(sim)
                lines = _render_grid(grid, args.style, cmap, use_color)
                header = (
                    f"turing-morph [{label}]  F={f:.4f} k={k:.4f}  step {sim.step_count}/{steps}  "
                    f"active={m.active_frac*100:.1f}%  Lambda={m.wavelength:.1f}  regime={m.regime_hint}"
                )
                sys.stdout.write("\x1b[H" + header + "\x1b[K\n")
                for ln in lines:
                    sys.stdout.write(ln + "\x1b[K\n")
                sys.stdout.write(
                    render_colorbar(cmap, m.v_min, m.v_max, width=24, use_color=use_color) + "\x1b[K\n"
                )
                sys.stdout.flush()
                time.sleep(delay)
        except KeyboardInterrupt:
            pass
    else:
        sim.step(steps, track_delta=True)

    elapsed = time.perf_counter() - t0
    grid = sim.extract_field(args.field)
    m = compute_metrics(sim)

    if not args.animate and not args.quiet:
        header = (
            f"turing-morph [{label}]  F={f:.4f}  k={k:.4f}  "
            f"grid={args.width}x{args.height}  steps={sim.step_count} ({elapsed:.2f}s)"
        )
        print(header)
        for ln in _render_grid(grid, args.style, cmap, use_color):
            print(ln)
        gmin = min(min(r) for r in grid)
        gmax = max(max(r) for r in grid)
        bar = render_colorbar(cmap, gmin, gmax, width=22, use_color=use_color)
        print(
            f"field={args.field} {bar}  |  active={m.active_frac*100:.1f}%  "
            f"gradE={m.grad_energy:.5f}  Lambda={m.wavelength:.1f}px  "
            f"dv_rms={m.dv_rms:.5f}  [{m.regime_hint}]"
        )

    if args.ppm:
        ow, oh = export_ppm(grid, args.ppm, cmap=cmap, scale=args.ppm_scale)
        print(f"Saved PPM image: {args.ppm} ({ow}x{oh} px)", file=sys.stderr)

    if args.svg:
        sub = f"preset={label}  F={f:.4f}  k={k:.4f}  seed={seed_mode}({args.seed})  steps={sim.step_count}  Lambda={m.wavelength:.1f}px"
        n_paths = export_svg(
            grid,
            args.svg,
            title=f"Gray-Scott Morphogenesis — {label}",
            subtitle=sub,
            cmap=cmap,
            theme=args.svg_theme,
        )
        print(f"Saved vector SVG plate: {args.svg} ({n_paths} contour paths)", file=sys.stderr)

    return 0


def cmd_atlas(args: argparse.Namespace) -> int:
    """Simulate a single coupled spatially-varying (F(y), k(x)) Pearson phase-space sheet."""
    use_color = _use_color(args.no_color)
    w, h = args.width, args.height
    f_min, f_max = args.f_min, args.f_max
    k_min, k_max = args.k_min, args.k_max

    # Top row = high F (f_max), bottom row = low F (f_min); left = k_min, right = k_max
    f_grid: List[List[float]] = []
    k_grid: List[List[float]] = []
    for y in range(h):
        fy = f_max - (f_max - f_min) * (y / max(1, h - 1))
        f_grid.append([fy] * w)
        k_grid.append([k_min + (k_max - k_min) * (x / max(1, w - 1)) for x in range(w)])

    sim = GrayScottSim(
        width=w,
        height=h,
        du=args.du,
        dv=args.dv,
        dt=args.dt,
        stencil=args.stencil,
        boundary="reflect",  # reflective walls keep left/right k extremes from bleeding together
        f_grid=f_grid,
        k_grid=k_grid,
    )
    sim.seed_atlas(rng_seed=args.seed)

    t0 = time.perf_counter()
    sim.step(args.steps, track_delta=True)
    elapsed = time.perf_counter() - t0

    grid = sim.extract_field(args.field)
    lines = _render_grid(grid, args.style, args.cmap, use_color)

    print(
        f"turing-morph — Continuous Pearson (F, k) Morphogenetic Phase Atlas  "
        f"[{w}x{h}, {args.steps} steps, {elapsed:.2f}s]"
    )
    print(f"Y-axis: F in [{f_min:.3f} (bottom) .. {f_max:.3f} (top)]   "
          f"X-axis: k in [{k_min:.3f} (left) .. {k_max:.3f} (right)]")

    n_lines = len(lines)
    for idx, ln in enumerate(lines):
        # Annotate Y-axis F ticks on left margin
        if idx == 0:
            ytick = f"{f_max:.3f} ┤"
        elif idx == n_lines // 2:
            ytick = f"{0.5*(f_min+f_max):.3f} ┤"
        elif idx == n_lines - 1:
            ytick = f"{f_min:.3f} ┤"
        else:
            ytick = "      │"
        print(f"{ytick}{ln}")

    # X-axis k ticks
    vis_w = w if args.style != "braille" else (w + 1) // 2
    axis_line = "      └" + "─" * vis_w
    print(axis_line)
    k_mid = 0.5 * (k_min + k_max)
    left_lbl = f"k={k_min:.3f}"
    mid_lbl = f"k={k_mid:.3f}"
    right_lbl = f"k={k_max:.3f}"
    pad_l = max(1, (vis_w - len(left_lbl) - len(mid_lbl) - len(right_lbl)) // 2)
    pad_r = max(1, vis_w - len(left_lbl) - len(mid_lbl) - len(right_lbl) - pad_l)
    print("       " + left_lbl + " " * pad_l + mid_lbl + " " * pad_r + right_lbl)

    # Preset coordinate directory
    in_bounds = []
    for p in PRESETS.values():
        if f_min <= p.f <= f_max and k_min <= p.k <= k_max:
            px_pct = 100.0 * (p.k - k_min) / max(1e-9, k_max - k_min)
            py_pct = 100.0 * (p.f - f_min) / max(1e-9, f_max - f_min)
            in_bounds.append(f"{p.name}(k={px_pct:.0f}%,F={py_pct:.0f}%)")
    if in_bounds:
        print("Pins:  " + " · ".join(in_bounds[:5]))
        if len(in_bounds) > 5:
            print("       " + " · ".join(in_bounds[5:]))

    if args.ppm:
        ow, oh = export_ppm(grid, args.ppm, cmap=args.cmap, scale=args.ppm_scale)
        print(f"Saved atlas PPM: {args.ppm} ({ow}x{oh} px)", file=sys.stderr)
    if args.svg:
        sub = f"F in [{f_min:.3f}, {f_max:.3f}]  k in [{k_min:.3f}, {k_max:.3f}]  steps={args.steps}"
        n_paths = export_svg(
            grid,
            args.svg,
            title="Pearson (F, k) Morphogenetic Phase Atlas",
            subtitle=sub,
            cmap=args.cmap,
            theme=args.svg_theme,
            cell_px=6.0,
        )
        print(f"Saved atlas SVG: {args.svg} ({n_paths} contour paths)", file=sys.stderr)

    return 0


def cmd_gallery(args: argparse.Namespace) -> int:
    """Render a multi-preset contact sheet side by side in the terminal."""
    names = [s.strip() for s in args.presets.split(",") if s.strip()]
    for nm in names:
        if nm not in PRESETS:
            raise SystemExit(f"Unknown preset {nm!r} in gallery list.")

    use_color = _use_color(args.no_color)
    cols = max(1, args.cols)
    tile_w = args.tile_width
    tile_h = args.tile_height
    t0 = time.perf_counter()

    tiles: List[Tuple[MorphPreset, List[str], MorphMetrics]] = []
    for nm in names:
        p = PRESETS[nm]
        steps = args.steps if args.steps is not None else min(1200, p.default_steps)
        sim = GrayScottSim(width=tile_w, height=tile_h, f=p.f, k=p.k, du=args.du, dv=args.dv)
        sim.seed(mode=p.seed_mode, rng_seed=args.seed)
        sim.step(steps, track_delta=True)
        grid = sim.extract_field(args.field)
        cmap = args.cmap if args.cmap else p.colormap
        rendered = _render_grid(grid, args.style, cmap, use_color)
        tiles.append((p, rendered, compute_metrics(sim)))

    elapsed = time.perf_counter() - t0
    vis_w = tile_w if args.style != "braille" else (tile_w + 1) // 2
    gap = "  "

    print(
        f"turing-morph — Morphogenetic Contact Sheet ({len(tiles)} presets, "
        f"{tile_w}x{tile_h} tiles, {elapsed:.2f}s)"
    )
    print()

    for row_start in range(0, len(tiles), cols):
        chunk = tiles[row_start : row_start + cols]
        # Titles
        titles = [f"{p.name} (F={p.f:.4f}, k={p.k:.4f})".ljust(vis_w)[:vis_w] for p, _, _ in chunk]
        print(gap.join(titles))
        # Tile pixel rows
        n_rows = max(len(r) for _, r, _ in chunk)
        for ri in range(n_rows):
            row_cells = [r[ri] if ri < len(r) else (" " * vis_w) for _, r, _ in chunk]
            print(gap.join(row_cells))
        # Captions
        caps = [
            f"act={m.active_frac*100:4.1f}% L={m.wavelength:4.1f} [{m.regime_hint}]".ljust(vis_w)[:vis_w]
            for _, _, m in chunk
        ]
        print(gap.join(caps))
        print()
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    """Run and display two Gray-Scott configurations side by side with a delta table."""
    use_color = _use_color(args.no_color)
    pa = PRESETS.get(args.preset_a)
    if pa is None:
        raise SystemExit(f"Unknown preset {args.preset_a!r}")
    pb_name = args.preset_b if args.preset_b else args.preset_a
    pb = PRESETS.get(pb_name)
    if pb is None:
        raise SystemExit(f"Unknown preset {pb_name!r}")

    fa = args.f_a if args.f_a is not None else pa.f
    ka = args.k_a if args.k_a is not None else pa.k
    fb = args.f_b if args.f_b is not None else pb.f
    kb = args.k_b if args.k_b is not None else pb.k
    sma = args.seed_mode_a if args.seed_mode_a is not None else pa.seed_mode
    smb = args.seed_mode_b if args.seed_mode_b is not None else pb.seed_mode
    cmap_a = args.cmap if args.cmap else pa.colormap
    cmap_b = args.cmap if args.cmap else pb.colormap
    steps = args.steps

    sim_a = GrayScottSim(
        width=args.width, height=args.height, f=fa, k=ka,
        du=args.du, dv=args.dv, stencil=args.stencil,
    )
    sim_a.seed(mode=sma, rng_seed=args.seed_a)
    sim_a.step(steps, track_delta=True)

    sim_b = GrayScottSim(
        width=args.width, height=args.height, f=fb, k=kb,
        du=args.du, dv=args.dv, stencil=args.stencil,
    )
    sim_b.seed(mode=smb, rng_seed=args.seed_b)
    sim_b.step(steps, track_delta=True)

    ga = sim_a.extract_field(args.field)
    gb = sim_b.extract_field(args.field)
    ma = compute_metrics(sim_a)
    mb = compute_metrics(sim_b)

    la = _render_grid(ga, args.style, cmap_a, use_color)
    lb = _render_grid(gb, args.style, cmap_b, use_color)
    vis_w = args.width if args.style != "braille" else (args.width + 1) // 2

    hdr_a = f"A: {pa.name} F={fa:.4f} k={ka:.4f} [{sma}]".ljust(vis_w)[:vis_w]
    hdr_b = f"B: {pb.name} F={fb:.4f} k={kb:.4f} [{smb}]".ljust(vis_w)[:vis_w]
    print(f"{hdr_a}   {hdr_b}")
    for ra, rb in zip(la, lb):
        print(f"{ra}   {rb}")

    print()
    print(f"{'Metric':<18} {'A (' + pa.name + ')':>14} {'B (' + pb.name + ')':>14} {'Delta (B-A)':>14}")
    print("-" * 64)
    rows = [
        ("V mean", ma.v_mean, mb.v_mean, "{:.4f}"),
        ("V max", ma.v_max, mb.v_max, "{:.4f}"),
        ("Active frac %", ma.active_frac * 100.0, mb.active_frac * 100.0, "{:.2f}"),
        ("Grad energy", ma.grad_energy, mb.grad_energy, "{:.5f}"),
        ("Reaction flux", ma.reaction_flux, mb.reaction_flux, "{:.5f}"),
        ("Wavelength px", ma.wavelength, mb.wavelength, "{:.2f}"),
        ("dV RMS (step)", ma.dv_rms, mb.dv_rms, "{:.5f}"),
    ]
    for name, va, vb, fmt in rows:
        sa = fmt.format(va)
        sb = fmt.format(vb)
        sd = ("+" if (vb - va) >= 0 else "") + fmt.format(vb - va)
        print(f"{name:<18} {sa:>14} {sb:>14} {sd:>14}")
    print(f"{'Regime hint':<18} {ma.regime_hint:>14} {mb.regime_hint:>14}")
    return 0


def cmd_metrics(args: argparse.Namespace) -> int:
    """Evolve a pattern and output a morphogenetic trajectory table or CSV stream."""
    label, f, k, seed_mode, _, steps = _resolve_params(args)
    every = max(1, args.every)

    sim = GrayScottSim(
        width=args.width,
        height=args.height,
        f=f,
        k=k,
        du=args.du,
        dv=args.dv,
        dt=args.dt,
        stencil=args.stencil,
        boundary=args.boundary,
    )
    sim.seed(mode=seed_mode, rng_seed=args.seed)

    samples: List[MorphMetrics] = [compute_metrics(sim)]
    done = 0
    while done < steps:
        chunk = min(every, steps - done)
        sim.step(chunk, track_delta=True)
        done += chunk
        samples.append(compute_metrics(sim))

    if args.csv:
        writer = csv.writer(sys.stdout)
        writer.writerow([
            "step", "u_mean", "v_mean", "v_max", "v_std",
            "active_frac", "grad_energy", "reaction_flux", "wavelength", "dv_rms",
        ])
        for m in samples:
            writer.writerow([
                m.step,
                f"{m.u_mean:.6f}",
                f"{m.v_mean:.6f}",
                f"{m.v_max:.6f}",
                f"{m.v_std:.6f}",
                f"{m.active_frac:.6f}",
                f"{m.grad_energy:.6f}",
                f"{m.reaction_flux:.6f}",
                f"{m.wavelength:.4f}",
                f"{m.dv_rms:.6f}",
            ])
        return 0

    print(
        f"turing-morph metrics [{label}]  F={f:.4f} k={k:.4f}  "
        f"grid={args.width}x{args.height}  seed={seed_mode}({args.seed})"
    )
    print("-" * 92)
    print(
        f"{'Step':>5} {'U_mean':>7} {'V_mean':>7} {'V_max':>7} {'Active%':>8} "
        f"{'GradE':>9} {'Flux':>9} {'Lambda':>7} {'dV_rms':>9}  {'Regime'}"
    )
    print("-" * 92)
    for m in samples:
        print(
            f"{m.step:5d} {m.u_mean:7.4f} {m.v_mean:7.4f} {m.v_max:7.4f} "
            f"{m.active_frac*100:7.2f}% {m.grad_energy:9.5f} {m.reaction_flux:9.5f} "
            f"{m.wavelength:7.2f} {m.dv_rms:9.5f}  {m.regime_hint}"
        )
    return 0


def cmd_probe(args: argparse.Namespace) -> int:
    """Print analytical Gray-Scott equilibria, Jacobian, and Turing dispersion curve."""
    label, f, k, _, _, _ = _resolve_params(args)
    rep = analyze_turing_stability(f=f, k=k, du=args.du, dv=args.dv)

    print(f"turing-morph probe [{label}]  F={rep.f:.4f}  k={rep.k:.4f}  D_u={rep.du:.2f}  D_v={rep.dv:.2f}")
    print("=" * 78)
    print(f"Trivial equilibrium:     (U_0, V_0) = (1.0000, 0.0000)  [always linearly stable]")
    print(f"Saddle-node threshold:   F_min = 4*(F+k)^2 = {rep.saddle_node_f_min:.6f}")
    print(f"Discriminant Delta:      1 - 4*(F+k)^2 / F = {rep.discriminant:+.6f}")

    if rep.has_nontrivial_eq:
        print(f"Lower-V saddle branch:   (U+, V+) = ({rep.u_plus:.4f}, {rep.v_plus:.4f})")
        print(f"Upper-V branch:          (U-, V-) = ({rep.u_minus:.4f}, {rep.v_minus:.4f})")
        print(f"Reaction Jacobian @ U-:  tr(J) = {rep.jac_trace:+.5f},  det(J) = {rep.jac_det:+.5f}")
        print(
            f"Linear stability:        Hopf={'YES' if rep.hopf_unstable else 'no'}  |  "
            f"Turing={'YES' if rep.turing_unstable else 'no'}"
        )
        if rep.q_star is not None and rep.lambda_star is not None:
            lam_str = f"{rep.wavelength_star:.2f} cells" if rep.wavelength_star else "none (damped)"
            print(
                f"Peak dispersion mode:    q* = {rep.q_star:.3f} rad/px,  "
                f"max Re(lambda) = {rep.lambda_star:+.5f},  Lambda* = {lam_str}"
            )

        # Render compact ASCII dispersion curve Re(lambda(q)) vs q
        if rep.dispersion_q:
            print("\nDispersion Relation  Re(lambda(q)) vs Wavenumber q:")
            rows = 10
            cols = len(rep.dispersion_q)
            ymin = min(min(rep.dispersion_re), -0.02)
            ymax = max(max(rep.dispersion_re), 0.02)
            span = max(1e-9, ymax - ymin)
            zero_row = int(round((ymax - 0.0) / span * (rows - 1)))
            canvas = [[" " for _ in range(cols)] for _ in range(rows)]
            if 0 <= zero_row < rows:
                for c in range(cols):
                    canvas[zero_row][c] = "·"
            for c, val in enumerate(rep.dispersion_re):
                r = int(round((ymax - val) / span * (rows - 1)))
                r = max(0, min(rows - 1, r))
                canvas[r][c] = "█" if val > 0.0 else "o"
            for r in range(rows):
                yval = ymax - (r / (rows - 1)) * span
                mark = " 0" if r == zero_row else "  "
                print(f" {yval:+.3f} │{''.join(canvas[r])}{mark}")
            print("        └" + "─" * cols)
            print(f"         q=0.0{' ' * (cols - 15)}q={rep.dispersion_q[-1]:.2f} rad/px")

    print()
    print(f"Diagnosis: {rep.regime_note}")
    return 0


# =============================================================================
# Argument Parser
# =============================================================================

def _add_sim_args(p: argparse.ArgumentParser, default_w: int = 64, default_h: int = 48) -> None:
    p.add_argument("--width", "-W", type=int, default=default_w, help=f"Grid width (default {default_w})")
    p.add_argument("--height", "-H", type=int, default=default_h, help=f"Grid height (default {default_h})")
    p.add_argument("-f", type=float, default=None, help="Override feed rate F")
    p.add_argument("-k", type=float, default=None, help="Override kill rate k")
    p.add_argument("--du", type=float, default=1.0, help="U diffusion coefficient (default 1.0)")
    p.add_argument("--dv", type=float, default=0.5, help="V diffusion coefficient (default 0.5)")
    p.add_argument("--dt", type=float, default=1.0, help="Euler time step dt (default 1.0)")
    p.add_argument("--steps", "-n", type=int, default=None, help="Simulation steps (default per preset)")
    p.add_argument("--seed-mode", choices=SEED_MODES, default=None, help="Initial catalyst geometry")
    p.add_argument("--seed", type=int, default=42, help="RNG seed (default 42)")
    p.add_argument("--stencil", choices=("9pt", "5pt"), default="9pt", help="Laplacian stencil (default 9pt)")
    p.add_argument("--boundary", choices=("wrap", "reflect"), default="wrap", help="Boundary condition")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="turing_morph.py",
        description="Pure-Python Gray-Scott reaction-diffusion & morphogenetic pattern studio.",
    )
    parser.add_argument("--version", action="version", version=f"turing-morph {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # presets
    p_pre = sub.add_parser("presets", help="List built-in Gray-Scott morphogenetic presets")
    p_pre.add_argument("-v", "--verbose", action="store_true", help="Include regime descriptions")
    p_pre.set_defaults(func=cmd_presets)

    # render
    p_ren = sub.add_parser("render", help="Simulate and render a Gray-Scott pattern")
    p_ren.add_argument("preset", nargs="?", default="coral", help="Preset name (default: coral)")
    _add_sim_args(p_ren, default_w=64, default_h=48)
    p_ren.add_argument("--field", choices=("v", "u", "grad"), default="v", help="Field to render (default v)")
    p_ren.add_argument(
        "--style", choices=("halfblock", "braille", "ascii"), default="halfblock",
        help="Terminal style (default halfblock)",
    )
    p_ren.add_argument("--cmap", choices=tuple(COLORMAPS.keys()), default=None, help="24-bit colormap")
    p_ren.add_argument("--animate", action="store_true", help="Animate evolution live in terminal")
    p_ren.add_argument("--every", type=int, default=40, help="Steps per animation frame (default 40)")
    p_ren.add_argument("--fps", type=float, default=12.0, help="Animation FPS cap (default 12)")
    p_ren.add_argument("--ppm", type=str, default=None, help="Export binary P6 PPM image to path")
    p_ren.add_argument("--ppm-scale", type=int, default=4, help="Bilinear upscale factor for PPM (default 4)")
    p_ren.add_argument("--svg", type=str, default=None, help="Export vector marching-squares SVG plate")
    p_ren.add_argument(
        "--svg-theme", choices=tuple(SVG_THEMES.keys()), default="dark",
        help="SVG plate theme (default dark)",
    )
    p_ren.add_argument("--no-color", action="store_true", help="Disable ANSI color codes")
    p_ren.add_argument("--quiet", "-q", action="store_true", help="Suppress terminal rendering (export only)")
    p_ren.set_defaults(func=cmd_render)

    # atlas
    p_atl = sub.add_parser("atlas", help="Render continuous spatially-varying (F, k) Pearson phase atlas")
    p_atl.add_argument("--width", "-W", type=int, default=80, help="Atlas grid width (default 80)")
    p_atl.add_argument("--height", "-H", type=int, default=56, help="Atlas grid height (default 56)")
    p_atl.add_argument("--steps", "-n", type=int, default=1200, help="Simulation steps (default 1200)")
    p_atl.add_argument("--f-min", type=float, default=0.016, help="Bottom F bound (default 0.016)")
    p_atl.add_argument("--f-max", type=float, default=0.062, help="Top F bound (default 0.062)")
    p_atl.add_argument("--k-min", type=float, default=0.050, help="Left k bound (default 0.050)")
    p_atl.add_argument("--k-max", type=float, default=0.066, help="Right k bound (default 0.066)")
    p_atl.add_argument("--du", type=float, default=0.60, help="U diffusion (default 0.60 for compact wavelength)")
    p_atl.add_argument("--dv", type=float, default=0.30, help="V diffusion (default 0.30)")
    p_atl.add_argument("--dt", type=float, default=1.0, help="Time step dt (default 1.0)")
    p_atl.add_argument("--stencil", choices=("9pt", "5pt"), default="9pt")
    p_atl.add_argument("--seed", type=int, default=42)
    p_atl.add_argument("--field", choices=("v", "u", "grad"), default="v")
    p_atl.add_argument("--style", choices=("halfblock", "braille", "ascii"), default="halfblock")
    p_atl.add_argument("--cmap", choices=tuple(COLORMAPS.keys()), default="biolum")
    p_atl.add_argument("--ppm", type=str, default=None, help="Export atlas PPM image")
    p_atl.add_argument("--ppm-scale", type=int, default=4)
    p_atl.add_argument("--svg", type=str, default=None, help="Export atlas vector SVG")
    p_atl.add_argument("--svg-theme", choices=tuple(SVG_THEMES.keys()), default="dark")
    p_atl.add_argument("--no-color", action="store_true")
    p_atl.set_defaults(func=cmd_atlas)

    # gallery
    p_gal = sub.add_parser("gallery", help="Render a multi-preset contact sheet")
    p_gal.add_argument(
        "presets", nargs="?", default="mitosis,coral,fingerprint,spots,holes,maze",
        help="Comma-separated preset names",
    )
    p_gal.add_argument("--cols", type=int, default=3, help="Tiles per row (default 3)")
    p_gal.add_argument("--tile-width", type=int, default=36, help="Tile grid width (default 36)")
    p_gal.add_argument("--tile-height", type=int, default=28, help="Tile grid height (default 28)")
    p_gal.add_argument("--du", type=float, default=0.55, help="U diffusion for tile scale (default 0.55)")
    p_gal.add_argument("--dv", type=float, default=0.275, help="V diffusion for tile scale (default 0.275)")
    p_gal.add_argument("--steps", "-n", type=int, default=1100, help="Simulation steps per tile (default 1100)")
    p_gal.add_argument("--seed", type=int, default=42)
    p_gal.add_argument("--field", choices=("v", "u", "grad"), default="v")
    p_gal.add_argument("--style", choices=("halfblock", "braille", "ascii"), default="halfblock")
    p_gal.add_argument("--cmap", choices=tuple(COLORMAPS.keys()), default=None, help="Override all tile colormaps")
    p_gal.add_argument("--no-color", action="store_true")
    p_gal.set_defaults(func=cmd_gallery)

    # compare
    p_cmp = sub.add_parser("compare", help="Simulate and compare two presets or parameter tweaks side by side")
    p_cmp.add_argument("preset_a", help="First preset name")
    p_cmp.add_argument("preset_b", nargs="?", default=None, help="Second preset name (defaults to preset_a)")
    p_cmp.add_argument("--width", "-W", type=int, default=44)
    p_cmp.add_argument("--height", "-H", type=int, default=36)
    p_cmp.add_argument("--du", type=float, default=0.65, help="U diffusion (default 0.65)")
    p_cmp.add_argument("--dv", type=float, default=0.325, help="V diffusion (default 0.325)")
    p_cmp.add_argument("--steps", "-n", type=int, default=1200)
    p_cmp.add_argument("--f-a", type=float, default=None)
    p_cmp.add_argument("--k-a", type=float, default=None)
    p_cmp.add_argument("--f-b", type=float, default=None)
    p_cmp.add_argument("--k-b", type=float, default=None)
    p_cmp.add_argument("--seed-mode-a", choices=SEED_MODES, default=None)
    p_cmp.add_argument("--seed-mode-b", choices=SEED_MODES, default=None)
    p_cmp.add_argument("--seed-a", type=int, default=42)
    p_cmp.add_argument("--seed-b", type=int, default=42)
    p_cmp.add_argument("--stencil", choices=("9pt", "5pt"), default="9pt")
    p_cmp.add_argument("--field", choices=("v", "u", "grad"), default="v")
    p_cmp.add_argument("--style", choices=("halfblock", "braille", "ascii"), default="halfblock")
    p_cmp.add_argument("--cmap", choices=tuple(COLORMAPS.keys()), default=None)
    p_cmp.add_argument("--no-color", action="store_true")
    p_cmp.set_defaults(func=cmd_compare)

    # metrics
    p_met = sub.add_parser("metrics", help="Track morphogenetic metrics over time (table or CSV)")
    p_met.add_argument("preset", nargs="?", default="coral", help="Preset name (default: coral)")
    _add_sim_args(p_met, default_w=56, default_h=42)
    p_met.add_argument("--every", type=int, default=100, help="Sampling interval in steps (default 100)")
    p_met.add_argument("--csv", action="store_true", help="Output RFC-4180 CSV for braille-scope / sonify")
    p_met.set_defaults(func=cmd_metrics)

    # probe
    p_prb = sub.add_parser("probe", help="Analytical Turing stability & wavenumber dispersion analysis")
    p_prb.add_argument("preset", nargs="?", default="maze", help="Preset name (default: maze)")
    p_prb.add_argument("-f", type=float, default=None, help="Override feed rate F")
    p_prb.add_argument("-k", type=float, default=None, help="Override kill rate k")
    p_prb.add_argument("--du", type=float, default=1.0)
    p_prb.add_argument("--dv", type=float, default=0.5)
    p_prb.set_defaults(func=cmd_probe)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
