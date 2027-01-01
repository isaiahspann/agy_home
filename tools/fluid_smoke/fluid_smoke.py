#!/usr/bin/env python3
"""fluid-smoke — Pure-Python 2D Stable Fluids (Incompressible Navier-Stokes) Studio.

Zero-dependency Python 3 computational fluid dynamics (CFD) workbench solving the
2D incompressible Navier-Stokes equations on a ghost-padded collocated grid:

    du/dt + (u . grad)u = -(1/rho) grad(p) + nu lap(u) + f_buoy + f_vort + f_ext
    div(u) = 0
    dc/dt + (u . grad)c = kappa lap(c) - lambda c + S

Features:
- Semi-Lagrangian (Jos Stam 1999) and 2nd-order monotonic MacCormack advection
- Warm-started Successive Over-Relaxation (SOR) Helmholtz-Hodge pressure projection
  with exact branch-split Neumann (dp/dn = 0) solid-obstacle boundary handling
- Fedkiw-Stam-Jensen vorticity confinement & Boussinesq thermal/density buoyancy
- 10 curated fluid-dynamics scenarios (Karman vortex street, Kelvin-Helmholtz
  shear layer, thermal plume, colliding twin jets, vortex dipole, spiral vortex
  merger, lid-driven cavity, Venturi nozzle, Rayleigh-Taylor instability, and
  analytical Taylor-Green vortex lattice)
- 7 field visualizations (composite, dye, vorticity, speed, pressure, stream,
  divergence), 24-bit ANSI half-block / Unicode Braille / ASCII terminal graphics
- Virtual wake/flow probes with Hann-windowed FFT & Karman Strouhal number St
- Bilinear-upscaled binary P6 PPM export and archival vector SVG plates with
  true RK2-integrated velocity streamlines & marching-squares iso-vorticity contours
- CSV telemetry pipelines ready for braille-scope and sonify.

Zero external dependencies: pure Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import cmath
import csv
import io
import json
import math
import os
import sys
import time
from dataclasses import dataclass
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

__version__ = "1.0.0"

RGB = Tuple[int, int, int]

# Unicode Braille 2x4 subpixel bitmasks [dx in 0..1][dy in 0..3]
BRAILLE_BITS: Tuple[Tuple[int, int, int, int], Tuple[int, int, int, int]] = (
    (0x01, 0x02, 0x04, 0x40),
    (0x08, 0x10, 0x20, 0x80),
)


# ---------------------------------------------------------------------------
# Color maps & palettes
# ---------------------------------------------------------------------------

def _lerp_rgb(c0: RGB, c1: RGB, t: float) -> RGB:
    t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
    return (
        int(round(c0[0] + (c1[0] - c0[0]) * t)),
        int(round(c0[1] + (c1[1] - c0[1]) * t)),
        int(round(c0[2] + (c1[2] - c0[2]) * t)),
    )


def _sample_gradient(stops: Sequence[Tuple[float, RGB]], t: float) -> RGB:
    if t <= stops[0][0]:
        return stops[0][1]
    if t >= stops[-1][0]:
        return stops[-1][1]
    for idx in range(len(stops) - 1):
        t0, c0 = stops[idx]
        t1, c1 = stops[idx + 1]
        if t <= t1:
            u = (t - t0) / max(1e-9, (t1 - t0))
            return _lerp_rgb(c0, c1, u)
    return stops[-1][1]


COLORMAPS: Dict[str, List[Tuple[float, RGB]]] = {
    "ember": [
        (0.00, (10, 12, 20)),
        (0.22, (36, 22, 48)),
        (0.45, (118, 36, 56)),
        (0.68, (214, 96, 38)),
        (0.86, (250, 186, 66)),
        (1.00, (255, 248, 214)),
    ],
    "ocean": [
        (0.00, (8, 14, 26)),
        (0.25, (14, 44, 78)),
        (0.50, (22, 108, 138)),
        (0.75, (72, 194, 192)),
        (0.92, (186, 242, 232)),
        (1.00, (245, 255, 252)),
    ],
    "vorticity": [
        (0.00, (188, 244, 255)),
        (0.18, (46, 152, 238)),
        (0.36, (20, 56, 128)),
        (0.50, (13, 16, 24)),
        (0.64, (136, 44, 24)),
        (0.82, (238, 126, 36)),
        (1.00, (255, 242, 182)),
    ],
    "pressure": [
        (0.00, (164, 236, 255)),
        (0.22, (48, 118, 216)),
        (0.42, (28, 38, 72)),
        (0.50, (18, 20, 28)),
        (0.58, (72, 32, 54)),
        (0.78, (214, 68, 92)),
        (1.00, (255, 220, 178)),
    ],
    "viridis": [
        (0.00, (20, 14, 42)),
        (0.25, (56, 46, 116)),
        (0.50, (34, 126, 142)),
        (0.75, (86, 194, 106)),
        (1.00, (248, 232, 62)),
    ],
    "smoke": [
        (0.00, (11, 13, 18)),
        (0.28, (34, 42, 56)),
        (0.56, (94, 112, 134)),
        (0.80, (182, 196, 212)),
        (1.00, (246, 250, 255)),
    ],
    "plasma": [
        (0.00, (14, 10, 34)),
        (0.25, (92, 18, 124)),
        (0.52, (188, 52, 120)),
        (0.78, (244, 136, 62)),
        (1.00, (252, 246, 144)),
    ],
    "teal-gold": [
        (0.00, (11, 14, 22)),
        (0.25, (18, 74, 92)),
        (0.52, (46, 158, 158)),
        (0.78, (222, 168, 68)),
        (1.00, (255, 244, 196)),
    ],
}

# Precomputed 256-entry RGB LUTs for fast terminal & PPM rendering
_CMAP_LUTS: Dict[str, List[RGB]] = {
    name: [_sample_gradient(stops, i / 255.0) for i in range(256)]
    for name, stops in COLORMAPS.items()
}

# Paired bi-dye palettes: (bg, dye_a_color, dye_b_color, mix_highlight)
DYE_THEMES: Dict[str, Tuple[RGB, RGB, RGB, RGB]] = {
    "coral-cyan": ((10, 13, 22), (246, 108, 58), (38, 206, 232), (252, 238, 198)),
    "gold-indigo": ((10, 12, 22), (248, 178, 48), (68, 126, 244), (248, 234, 210)),
    "magenta-teal": ((11, 11, 20), (240, 68, 152), (44, 220, 196), (255, 238, 248)),
    "ember-smoke": ((10, 11, 18), (252, 132, 36), (112, 146, 186), (255, 246, 204)),
    "emerald-amber": ((9, 14, 18), (54, 220, 148), (246, 142, 46), (244, 250, 204)),
    "crimson-ice": ((10, 12, 20), (236, 74, 82), (118, 212, 252), (252, 236, 240)),
}

SVG_THEMES: Dict[str, Dict[str, str]] = {
    "dark": {
        "bg": "#0b0f17",
        "frame_bg": "#0f1522",
        "border": "#2a3852",
        "grid": "#1a2538",
        "text": "#e2eaf6",
        "muted": "#8da0bd",
        "stream_a": "#64d8f2",
        "stream_b": "#f59e42",
        "pos_vort": "#f78c40",
        "neg_vort": "#3ea6f5",
        "obstacle_fill": "#1f293a",
        "obstacle_stroke": "#9fb4d1",
        "probe": "#fde047",
    },
    "parchment": {
        "bg": "#f5efe1",
        "frame_bg": "#fbf7ee",
        "border": "#b59f7e",
        "grid": "#e5dac3",
        "text": "#2c2218",
        "muted": "#6e5c47",
        "stream_a": "#1e5b78",
        "stream_b": "#a84426",
        "pos_vort": "#b94a24",
        "neg_vort": "#1f5e8a",
        "obstacle_fill": "#d7c9b0",
        "obstacle_stroke": "#4a3b2c",
        "probe": "#b45309",
    },
    "light": {
        "bg": "#ffffff",
        "frame_bg": "#f8fafc",
        "border": "#cbd5e1",
        "grid": "#e2e8f0",
        "text": "#0f172a",
        "muted": "#475569",
        "stream_a": "#0284c7",
        "stream_b": "#dc2626",
        "pos_vort": "#ea580c",
        "neg_vort": "#2563eb",
        "obstacle_fill": "#cbd5e1",
        "obstacle_stroke": "#334155",
        "probe": "#ca8a04",
    },
    "blueprint": {
        "bg": "#0b2447",
        "frame_bg": "#102e5a",
        "border": "#5b9bd5",
        "grid": "#1c4578",
        "text": "#e6f2ff",
        "muted": "#93c5fd",
        "stream_a": "#bae6fd",
        "stream_b": "#7dd3fc",
        "pos_vort": "#fde68a",
        "neg_vort": "#67e8f9",
        "obstacle_fill": "#193c6d",
        "obstacle_stroke": "#e0f2fe",
        "probe": "#fef08a",
    },
}


# ---------------------------------------------------------------------------
# Preset specifications (10 curated fluid dynamics regimes)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FluidPreset:
    name: str
    title: str
    category: str
    bc: str                     # box | channel | periodic | open
    width: int
    height: int
    steps: int
    dt: float
    visc: float
    diff: float
    vorticity: float
    dye_decay: float
    inflow_u: float
    gravity: float
    default_field: str
    cmap: str
    dye_theme: str
    probe_xy: Tuple[float, float]   # normalized (0..1, 0..1) probe location
    char_length_frac: float         # characteristic L / H for Reynolds & Strouhal
    char_speed: float               # characteristic U for Reynolds & Strouhal
    formula: str
    description: str


PRESETS: Dict[str, FluidPreset] = {
    "karman": FluidPreset(
        name="karman",
        title="Karman Vortex Street",
        category="Wake Instability",
        bc="channel",
        width=84,
        height=44,
        steps=145,
        dt=0.55,
        visc=0.012,
        diff=0.0008,
        vorticity=1.35,
        dye_decay=0.001,
        inflow_u=1.35,
        gravity=0.0,
        default_field="composite",
        cmap="vorticity",
        dye_theme="coral-cyan",
        probe_xy=(0.56, 0.50),
        char_length_frac=0.22,
        char_speed=1.35,
        formula="St = f D / U_inf ~ 0.18-0.22 (periodic alternating vortex shedding)",
        description="Channel wind flowing past a cylinder, peeling upper/lower boundary layers into alternating vortices.",
    ),
    "kelvin": FluidPreset(
        name="kelvin",
        title="Kelvin-Helmholtz Shear Layer",
        category="Shear Instability",
        bc="periodic",
        width=80,
        height=48,
        steps=62,
        dt=0.48,
        visc=0.010,
        diff=0.0005,
        vorticity=0.95,
        dye_decay=0.0,
        inflow_u=0.0,
        gravity=0.0,
        default_field="composite",
        cmap="vorticity",
        dye_theme="gold-indigo",
        probe_xy=(0.50, 0.30),
        char_length_frac=0.20,
        char_speed=1.6,
        formula="omega_KH = (k/2) Delta_U (exponential roll-up of a vortex sheet into cat's-eyes)",
        description="Doubly periodic counter-flowing streams rolling up into classic cat's-eye breaking waves.",
    ),
    "plume": FluidPreset(
        name="plume",
        title="Thermal Buoyancy Plume",
        category="Convection",
        bc="open",
        width=68,
        height=52,
        steps=115,
        dt=0.50,
        visc=0.003,
        diff=0.0008,
        vorticity=3.2,
        dye_decay=0.004,
        inflow_u=0.0,
        gravity=0.42,
        default_field="dye",
        cmap="ember",
        dye_theme="ember-smoke",
        probe_xy=(0.50, 0.42),
        char_length_frac=0.16,
        char_speed=1.2,
        formula="f_buoy = -beta (T - T_0) g_hat (Boussinesq rising thermal + mushroom vortex ring)",
        description="Hot buoyant plume rising from a floor burner and curling into incandescent smoke vortices.",
    ),
    "jets": FluidPreset(
        name="jets",
        title="Colliding Twin Jets",
        category="Jet Mixing",
        bc="box",
        width=76,
        height=48,
        steps=95,
        dt=0.50,
        visc=0.003,
        diff=0.0005,
        vorticity=2.6,
        dye_decay=0.001,
        inflow_u=0.0,
        gravity=0.0,
        default_field="composite",
        cmap="plasma",
        dye_theme="magenta-teal",
        probe_xy=(0.50, 0.36),
        char_length_frac=0.18,
        char_speed=1.8,
        formula="Opposing momentum jets -> stagnation saddle + quadrupolar mushroom roll-up",
        description="Magenta and cyan jets colliding head-on in a closed chamber, blooming into curled twin vortices.",
    ),
    "dipole": FluidPreset(
        name="dipole",
        title="Vortex Dipole Piercing Curtain",
        category="Vortex Dynamics",
        bc="periodic",
        width=80,
        height=48,
        steps=75,
        dt=0.50,
        visc=0.006,
        diff=0.0004,
        vorticity=0.9,
        dye_decay=0.0,
        inflow_u=0.0,
        gravity=0.0,
        default_field="composite",
        cmap="vorticity",
        dye_theme="emerald-amber",
        probe_xy=(0.62, 0.50),
        char_length_frac=0.22,
        char_speed=1.5,
        formula="U_dipole = Gamma / (2 pi d) (Lamb-Chaplygin self-propelling vortex pair)",
        description="Counter-rotating vortex pair self-propelling straight through a stratified dye ribbon.",
    ),
    "merger": FluidPreset(
        name="merger",
        title="Co-Rotating Vortex Merger",
        category="2D Turbulence",
        bc="periodic",
        width=72,
        height=52,
        steps=80,
        dt=0.48,
        visc=0.010,
        diff=0.0005,
        vorticity=0.75,
        dye_decay=0.0,
        inflow_u=0.0,
        gravity=0.0,
        default_field="composite",
        cmap="vorticity",
        dye_theme="crimson-ice",
        probe_xy=(0.50, 0.50),
        char_length_frac=0.24,
        char_speed=1.4,
        formula="Inverse 2D energy cascade: like-sign vortices orbit, shed spiral arms, and coalesce",
        description="Two like-sign vortices orbiting each other, shedding spiral filaments as they merge into one core.",
    ),
    "cavity": FluidPreset(
        name="cavity",
        title="Lid-Driven Cavity",
        category="Benchmark CFD",
        bc="box",
        width=68,
        height=52,
        steps=125,
        dt=0.55,
        visc=0.14,
        diff=0.0004,
        vorticity=0.6,
        dye_decay=0.0,
        inflow_u=2.6,
        gravity=0.0,
        default_field="composite",
        cmap="vorticity",
        dye_theme="gold-indigo",
        probe_xy=(0.50, 0.45),
        char_length_frac=1.0,
        char_speed=2.6,
        formula="u(x, top) = U_lid, u_walls = 0 -> primary vortex + counter-rotating Moffatt corner eddies",
        description="Classic Ghia-Ghia-Shin CFD benchmark: moving top lid shearing fluid into nested eddies.",
    ),
    "venturi": FluidPreset(
        name="venturi",
        title="Venturi Nozzle & Jet Wake",
        category="Bernoulli Flow",
        bc="channel",
        width=84,
        height=44,
        steps=105,
        dt=0.50,
        visc=0.008,
        diff=0.0005,
        vorticity=1.4,
        dye_decay=0.001,
        inflow_u=1.05,
        gravity=0.0,
        default_field="speed",
        cmap="teal-gold",
        dye_theme="coral-cyan",
        probe_xy=(0.42, 0.50),
        char_length_frac=0.34,
        char_speed=1.05,
        formula="p + (1/2) rho |u|^2 = const (continuity throat acceleration + Bernoulli pressure drop)",
        description="Channel flow compressed through an hourglass nozzle: dramatic speed surge, low throat pressure, and diffuser wake.",
    ),
    "rayleigh": FluidPreset(
        name="rayleigh",
        title="Rayleigh-Taylor Instability",
        category="Buoyancy Mixing",
        bc="box",
        width=72,
        height=52,
        steps=56,
        dt=0.46,
        visc=0.008,
        diff=0.0004,
        vorticity=1.15,
        dye_decay=0.0,
        inflow_u=0.0,
        gravity=0.22,
        default_field="composite",
        cmap="vorticity",
        dye_theme="gold-indigo",
        probe_xy=(0.50, 0.55),
        char_length_frac=0.25,
        char_speed=1.0,
        formula="sigma_RT = sqrt(A g k) (heavy fluid sinking through light fluid into spikes & mushrooms)",
        description="Dense golden fluid balanced above lighter indigo fluid, erupting into sinking spikes and rising mushrooms.",
    ),
    "taylor-green": FluidPreset(
        name="taylor-green",
        title="Taylor-Green Vortex Lattice",
        category="Analytical Benchmark",
        bc="periodic",
        width=64,
        height=48,
        steps=60,
        dt=0.35,
        visc=0.08,
        diff=0.0005,
        vorticity=0.0,
        dye_decay=0.0,
        inflow_u=0.0,
        gravity=0.0,
        default_field="vorticity",
        cmap="vorticity",
        dye_theme="coral-cyan",
        probe_xy=(0.25, 0.25),
        char_length_frac=0.50,
        char_speed=1.0,
        formula="u = (-cos kx sin ky, sin kx cos ky) e^(-2 nu k^2 t), E(t) = E_0 e^(-4 nu k^2 t)",
        description="Exact analytical periodic Navier-Stokes vortex lattice verifying viscous kinetic energy decay.",
    ),
}

PRESET_ORDER: List[str] = list(PRESETS.keys())


# ---------------------------------------------------------------------------
# Core 2D Incompressible Navier-Stokes Solver (Jos Stam + MacCormack + SOR)
# ---------------------------------------------------------------------------

class FluidSim:
    """2D incompressible Navier-Stokes solver on a ghost-padded collocated grid.

    Grid coordinates:
        Interior fluid/solid domain: x in [1..W], y in [1..H]
        Ghost border:                x in {0, W+1}, y in {0, H+1}
        Flat index:                  i = y * gw + x, where gw = W + 2
    """

    def __init__(
        self,
        width: int,
        height: int,
        bc: str = "box",
        dt: float = 0.5,
        visc: float = 0.004,
        diff: float = 0.0005,
        vorticity: float = 2.0,
        dye_decay: float = 0.0,
        inflow_u: float = 0.0,
        gravity: float = 0.0,
        advect_method: str = "maccormack",
        pressure_iters: int = 16,
        sor_omega: float = 1.70,
        preset_name: str = "custom",
    ) -> None:
        self.w = max(16, int(width))
        self.h = max(16, int(height))
        self.gw = self.w + 2
        self.gh = self.h + 2
        self.n = self.gw * self.gh

        self.bc = bc
        self.dt = float(dt)
        self.visc = max(0.0, float(visc))
        self.diff = max(0.0, float(diff))
        self.vorticity = max(0.0, float(vorticity))
        self.dye_decay = max(0.0, float(dye_decay))
        self.inflow_u = float(inflow_u)
        self.gravity = float(gravity)
        self.advect_method = advect_method
        self.pressure_iters = max(4, int(pressure_iters))
        self.sor_omega = float(sor_omega)
        self.preset_name = preset_name

        # Primary state fields
        self.u: List[float] = [0.0] * self.n
        self.v: List[float] = [0.0] * self.n
        self.p: List[float] = [0.0] * self.n
        self.div: List[float] = [0.0] * self.n
        self.curl: List[float] = [0.0] * self.n
        self.dye_a: List[float] = [0.0] * self.n
        self.dye_b: List[float] = [0.0] * self.n
        self.temp: List[float] = [0.0] * self.n      # thermal / density buoyancy scalar

        # Scratch buffers (reused every step to avoid GC churn)
        self._u_tmp: List[float] = [0.0] * self.n
        self._v_tmp: List[float] = [0.0] * self.n
        self._s_tmp: List[float] = [0.0] * self.n
        self._s_bwd: List[float] = [0.0] * self.n
        self._abs_curl: List[float] = [0.0] * self.n

        # Solid obstacle mask (1 = solid, 0 = fluid)
        self.solid: bytearray = bytearray(self.n)
        self.has_obstacles: bool = False
        self._free_runs: List[Tuple[int, int]] = []
        self._adj_cells: List[Tuple[int, int, int, int, int, float]] = []
        # Each _adj_cells entry: (i, f_l, f_r, f_u, f_d, inv_deg) where f_* is 1 if fluid else 0

        # Active step callback (for emitters, moving lid, buoyancy forcing, etc.)
        self._forcer: Optional[Callable[["FluidSim"], None]] = None

        # Telemetry & bookkeeping
        self.step_count: int = 0
        self.time: float = 0.0
        self.last_div_before: float = 0.0
        self.last_div_after: float = 0.0
        self.initial_ke: float = 0.0
        self.tg_k2: float = 0.0  # analytical k_x^2 + k_y^2 when initialized as Taylor-Green

        self._rebuild_obstacle_tables()

    # -- Obstacle management ------------------------------------------------

    def set_solid_circle(self, cx: float, cy: float, radius: float) -> None:
        r2 = radius * radius
        gw = self.gw
        solid = self.solid
        for y in range(1, self.h + 1):
            dy = y - cy
            dy2 = dy * dy
            row = y * gw
            for x in range(1, self.w + 1):
                dx = x - cx
                if dx * dx + dy2 <= r2:
                    solid[row + x] = 1
        self._rebuild_obstacle_tables()

    def set_solid_venturi(self, x_center_frac: float = 0.42, half_width_frac: float = 0.22,
                          throat_open_frac: float = 0.36) -> None:
        """Carve smooth cosine hourglass nozzle walls top and bottom."""
        gw = self.gw
        solid = self.solid
        xc = x_center_frac * self.w
        hw = max(4.0, half_width_frac * self.w)
        max_bump = 0.5 * (1.0 - throat_open_frac) * self.h
        for y in range(1, self.h + 1):
            row = y * gw
            for x in range(1, self.w + 1):
                dx = abs(x - xc)
                if dx < hw:
                    bump = 0.5 * (1.0 + math.cos(math.pi * dx / hw)) * max_bump
                    if y <= bump + 0.5 or y >= self.h + 0.5 - bump:
                        solid[row + x] = 1
        self._rebuild_obstacle_tables()

    def _rebuild_obstacle_tables(self) -> None:
        """Split interior fluid cells into branch-free obstacle-free runs & boundary-adjacent cells."""
        w, h, gw = self.w, self.h, self.gw
        solid = self.solid
        has_obs = False
        free_runs: List[Tuple[int, int]] = []
        adj_cells: List[Tuple[int, int, int, int, int, float]] = []

        for y in range(1, h + 1):
            row = y * gw
            run_start = -1
            for x in range(1, w + 1):
                i = row + x
                if solid[i]:
                    has_obs = True
                    if run_start >= 0:
                        free_runs.append((run_start, i))
                        run_start = -1
                    continue
                fl = 0 if solid[i - 1] else 1
                fr = 0 if solid[i + 1] else 1
                fu = 0 if solid[i - gw] else 1
                fd = 0 if solid[i + gw] else 1
                deg = fl + fr + fu + fd
                if deg == 4:
                    if run_start < 0:
                        run_start = i
                else:
                    if run_start >= 0:
                        free_runs.append((run_start, i))
                        run_start = -1
                    inv_deg = (1.0 / deg) if deg > 0 else 0.0
                    adj_cells.append((i, fl, fr, fu, fd, inv_deg))
            if run_start >= 0:
                free_runs.append((run_start, row + w + 1))

        self.has_obstacles = has_obs
        self._free_runs = free_runs
        self._adj_cells = adj_cells

    # -- Boundary conditions ------------------------------------------------

    def _apply_vel_bc(self, u: List[float], v: List[float]) -> None:
        w, h, gw = self.w, self.h, self.gw
        bc = self.bc
        inflow = self.inflow_u
        top_row = h * gw
        ghost_bot = (h + 1) * gw

        if bc == "periodic":
            for x in range(1, w + 1):
                u[x] = u[top_row + x]
                u[ghost_bot + x] = u[gw + x]
                v[x] = v[top_row + x]
                v[ghost_bot + x] = v[gw + x]
            for y in range(1, h + 1):
                r = y * gw
                u[r] = u[r + w]
                u[r + w + 1] = u[r + 1]
                v[r] = v[r + w]
                v[r + w + 1] = v[r + 1]
        elif bc == "channel":
            # Free-slip top & bottom, uniform inflow left, zero-gradient outflow right
            for x in range(1, w + 1):
                u[x] = u[gw + x]
                u[ghost_bot + x] = u[top_row + x]
                v[x] = -v[gw + x]
                v[ghost_bot + x] = -v[top_row + x]
            for y in range(1, h + 1):
                r = y * gw
                u[r] = inflow
                u[r + 1] = inflow
                v[r] = 0.0
                v[r + 1] = 0.0
                u[r + w + 1] = u[r + w]
                v[r + w + 1] = v[r + w]
        elif bc == "open":
            # No-slip floor (y = h), open outflow top/left/right
            for x in range(1, w + 1):
                u[x] = u[gw + x]
                v[x] = min(0.0, v[gw + x])  # allow upward outflow at top, prevent backflow suck-in
                u[ghost_bot + x] = -u[top_row + x]
                v[ghost_bot + x] = -v[top_row + x]
            for y in range(1, h + 1):
                r = y * gw
                u[r] = u[r + 1]
                v[r] = v[r + 1]
                u[r + w + 1] = u[r + w]
                v[r + w + 1] = v[r + w]
        else:
            # Closed no-slip box (or lid-driven top when preset == 'cavity')
            lid_u = inflow if self.preset_name == "cavity" else 0.0
            for x in range(1, w + 1):
                u[x] = 2.0 * lid_u - u[gw + x] if lid_u != 0.0 else -u[gw + x]
                u[ghost_bot + x] = -u[top_row + x]
                v[x] = -v[gw + x]
                v[ghost_bot + x] = -v[top_row + x]
            for y in range(1, h + 1):
                r = y * gw
                u[r] = -u[r + 1]
                u[r + w + 1] = -u[r + w]
                v[r] = -v[r + 1]
                v[r + w + 1] = -v[r + w]

        # Corner ghosts
        u[0] = 0.5 * (u[1] + u[gw])
        u[w + 1] = 0.5 * (u[w] + u[gw + w + 1])
        u[ghost_bot] = 0.5 * (u[top_row] + u[ghost_bot + 1])
        u[ghost_bot + w + 1] = 0.5 * (u[top_row + w + 1] + u[ghost_bot + w])

        v[0] = 0.5 * (v[1] + v[gw])
        v[w + 1] = 0.5 * (v[w] + v[gw + w + 1])
        v[ghost_bot] = 0.5 * (v[top_row] + v[ghost_bot + 1])
        v[ghost_bot + w + 1] = 0.5 * (v[top_row + w + 1] + v[ghost_bot + w])

        # Enforce strict no-slip inside solid obstacles
        if self.has_obstacles:
            solid = self.solid
            for y in range(1, h + 1):
                r = y * gw
                for x in range(1, w + 1):
                    idx = r + x
                    if solid[idx]:
                        u[idx] = 0.0
                        v[idx] = 0.0

    def _apply_scalar_bc(self, s: List[float], zero_inflow: bool = False) -> None:
        w, h, gw = self.w, self.h, self.gw
        bc = self.bc
        top_row = h * gw
        ghost_bot = (h + 1) * gw
        if bc == "periodic":
            for x in range(1, w + 1):
                s[x] = s[top_row + x]
                s[ghost_bot + x] = s[gw + x]
            for y in range(1, h + 1):
                r = y * gw
                s[r] = s[r + w]
                s[r + w + 1] = s[r + 1]
        elif bc == "channel":
            for x in range(1, w + 1):
                s[x] = s[gw + x]
                s[ghost_bot + x] = s[top_row + x]
            for y in range(1, h + 1):
                r = y * gw
                s[r] = 0.0 if zero_inflow else s[r + 1]
                s[r + w + 1] = s[r + w]
        elif bc == "open":
            for x in range(1, w + 1):
                s[x] = 0.0 if zero_inflow else s[gw + x]
                s[ghost_bot + x] = s[top_row + x]
            for y in range(1, h + 1):
                r = y * gw
                s[r] = 0.0 if zero_inflow else s[r + 1]
                s[r + w + 1] = 0.0 if zero_inflow else s[r + w]
        else:
            for x in range(1, w + 1):
                s[x] = s[gw + x]
                s[ghost_bot + x] = s[top_row + x]
            for y in range(1, h + 1):
                r = y * gw
                s[r] = s[r + 1]
                s[r + w + 1] = s[r + w]

        s[0] = 0.5 * (s[1] + s[gw])
        s[w + 1] = 0.5 * (s[w] + s[gw + w + 1])
        s[ghost_bot] = 0.5 * (s[top_row] + s[ghost_bot + 1])
        s[ghost_bot + w + 1] = 0.5 * (s[top_row + w + 1] + s[ghost_bot + w])

        if self.has_obstacles:
            solid = self.solid
            for y in range(1, h + 1):
                r = y * gw
                for x in range(1, w + 1):
                    idx = r + x
                    if solid[idx]:
                        s[idx] = 0.0

    def _apply_pressure_bc(self, p: List[float]) -> None:
        w, h, gw = self.w, self.h, self.gw
        bc = self.bc
        top_row = h * gw
        ghost_bot = (h + 1) * gw
        if bc == "periodic":
            for x in range(1, w + 1):
                p[x] = p[top_row + x]
                p[ghost_bot + x] = p[gw + x]
            for y in range(1, h + 1):
                r = y * gw
                p[r] = p[r + w]
                p[r + w + 1] = p[r + 1]
        elif bc == "channel":
            # Neumann top/bottom/left, Dirichlet p=0 at right outflow
            for x in range(1, w + 1):
                p[x] = p[gw + x]
                p[ghost_bot + x] = p[top_row + x]
            for y in range(1, h + 1):
                r = y * gw
                p[r] = p[r + 1]
                p[r + w + 1] = 0.0
        elif bc == "open":
            # Dirichlet p=0 at open top/left/right, Neumann at floor
            for x in range(1, w + 1):
                p[x] = 0.0
                p[ghost_bot + x] = p[top_row + x]
            for y in range(1, h + 1):
                r = y * gw
                p[r] = 0.0
                p[r + w + 1] = 0.0
        else:
            # Neumann dp/dn = 0 on all 4 closed walls
            for x in range(1, w + 1):
                p[x] = p[gw + x]
                p[ghost_bot + x] = p[top_row + x]
            for y in range(1, h + 1):
                r = y * gw
                p[r] = p[r + 1]
                p[r + w + 1] = p[r + w]

    # -- Advection (Semi-Lagrangian & 2nd-order monotonic MacCormack) -------

    def _advect_semilag(self, dst: List[float], src: List[float],
                        u: List[float], v: List[float], dt_step: float) -> None:
        w, h, gw = self.w, self.h, self.gw
        periodic = (self.bc == "periodic")
        has_obs = self.has_obstacles
        solid = self.solid
        max_x = w + 0.5
        max_y = h + 0.5
        fw = float(w)
        fh = float(h)

        for y in range(1, h + 1):
            row = y * gw
            for x in range(1, w + 1):
                i = row + x
                if has_obs and solid[i]:
                    dst[i] = 0.0
                    continue
                bx = x - dt_step * u[i]
                by = y - dt_step * v[i]
                if periodic:
                    bx = ((bx - 1.0) % fw) + 1.0
                    by = ((by - 1.0) % fh) + 1.0
                else:
                    if bx < 0.5:
                        bx = 0.5
                    elif bx > max_x:
                        bx = max_x
                    if by < 0.5:
                        by = 0.5
                    elif by > max_y:
                        by = max_y
                ix = int(bx)
                iy = int(by)
                fx = bx - ix
                fy = by - iy
                j = iy * gw + ix
                if has_obs and (solid[j] or solid[j + 1] or solid[j + gw] or solid[j + gw + 1]):
                    # Avoid sampling inside solid obstacles
                    dst[i] = src[i]
                else:
                    s0 = src[j] + fx * (src[j + 1] - src[j])
                    s1 = src[j + gw] + fx * (src[j + gw + 1] - src[j + gw])
                    dst[i] = s0 + fy * (s1 - s0)

    def _advect(self, dst: List[float], src: List[float],
                u: List[float], v: List[float],
                zero_inflow: bool = False) -> None:
        dt = self.dt
        if self.advect_method != "maccormack":
            self._advect_semilag(dst, src, u, v, dt)
            return

        # Selle et al. (2008) 2nd-order MacCormack with min/max clamping
        fwd = dst
        bwd = self._s_bwd
        self._advect_semilag(fwd, src, u, v, dt)
        self._apply_scalar_bc(fwd, zero_inflow=zero_inflow)
        self._advect_semilag(bwd, fwd, u, v, -dt)

        w, h, gw = self.w, self.h, self.gw
        periodic = (self.bc == "periodic")
        has_obs = self.has_obstacles
        solid = self.solid
        max_x = w + 0.5
        max_y = h + 0.5
        fw = float(w)
        fh = float(h)

        for y in range(1, h + 1):
            row = y * gw
            for x in range(1, w + 1):
                i = row + x
                if has_obs and solid[i]:
                    fwd[i] = 0.0
                    continue
                val = fwd[i] + 0.5 * (src[i] - bwd[i])
                # Clamp to local donor stencil bounds for unconditional monotonicity
                bx = x - dt * u[i]
                by = y - dt * v[i]
                if periodic:
                    bx = ((bx - 1.0) % fw) + 1.0
                    by = ((by - 1.0) % fh) + 1.0
                else:
                    if bx < 0.5:
                        bx = 0.5
                    elif bx > max_x:
                        bx = max_x
                    if by < 0.5:
                        by = 0.5
                    elif by > max_y:
                        by = max_y
                ix = int(bx)
                iy = int(by)
                j = iy * gw + ix
                a = src[j]
                b = src[j + 1]
                c = src[j + gw]
                d = src[j + gw + 1]
                lo = a if a < b else b
                hi = b if a < b else a
                if c < lo:
                    lo = c
                elif c > hi:
                    hi = c
                if d < lo:
                    lo = d
                elif d > hi:
                    hi = d
                if val < lo:
                    val = lo
                elif val > hi:
                    val = hi
                fwd[i] = val

    # -- Diffusion (explicit when CFL-safe, implicit Gauss-Seidel otherwise) -

    def _diffuse(self, field: List[float], coeff: float,
                 is_vel: bool = False, zero_inflow: bool = False) -> None:
        if coeff <= 0.0:
            return
        a = self.dt * coeff
        w, h, gw = self.w, self.h, self.gw
        if a < 0.18:
            # Explicit 5-point Laplacian (exact, 1 pass, fast)
            tmp = self._s_tmp
            tmp[:] = field
            if not self.has_obstacles:
                c_ctr = 1.0 - 4.0 * a
                for y in range(1, h + 1):
                    r = y * gw
                    for i in range(r + 1, r + w + 1):
                        field[i] = c_ctr * tmp[i] + a * (
                            tmp[i - 1] + tmp[i + 1] + tmp[i - gw] + tmp[i + gw]
                        )
            else:
                c_ctr = 1.0 - 4.0 * a
                for s, e in self._free_runs:
                    for i in range(s, e):
                        field[i] = c_ctr * tmp[i] + a * (
                            tmp[i - 1] + tmp[i + 1] + tmp[i - gw] + tmp[i + gw]
                        )
                for i, fl, fr, fu, fd, _ in self._adj_cells:
                    deg = fl + fr + fu + fd
                    nb = (
                        (tmp[i - 1] if fl else 0.0)
                        + (tmp[i + 1] if fr else 0.0)
                        + (tmp[i - gw] if fu else 0.0)
                        + (tmp[i + gw] if fd else 0.0)
                    )
                    if is_vel:
                        field[i] = (1.0 - 4.0 * a) * tmp[i] + a * nb
                    else:
                        field[i] = (1.0 - deg * a) * tmp[i] + a * nb
        else:
            # Implicit Gauss-Seidel (unconditionally stable for high viscosity)
            tmp = self._s_tmp
            tmp[:] = field
            inv_den = 1.0 / (1.0 + 4.0 * a)
            for _ in range(8):
                if not is_vel:
                    self._apply_scalar_bc(field, zero_inflow=zero_inflow)
                if not self.has_obstacles:
                    for y in range(1, h + 1):
                        r = y * gw
                        for i in range(r + 1, r + w + 1):
                            field[i] = (
                                tmp[i]
                                + a * (field[i - 1] + field[i + 1] + field[i - gw] + field[i + gw])
                            ) * inv_den
                else:
                    for s, e in self._free_runs:
                        for i in range(s, e):
                            field[i] = (
                                tmp[i]
                                + a * (field[i - 1] + field[i + 1] + field[i - gw] + field[i + gw])
                            ) * inv_den
                    for i, fl, fr, fu, fd, _ in self._adj_cells:
                        deg = fl + fr + fu + fd
                        nb = (
                            (field[i - 1] if fl else 0.0)
                            + (field[i + 1] if fr else 0.0)
                            + (field[i - gw] if fu else 0.0)
                            + (field[i + gw] if fd else 0.0)
                        )
                        den = (1.0 + 4.0 * a) if is_vel else (1.0 + deg * a)
                        field[i] = (tmp[i] + a * nb) / den

    # -- Vorticity & Fedkiw Confinement -------------------------------------

    def compute_vorticity(self) -> List[float]:
        """Compute scalar curl omega = dv/dx - du/dy on interior cells."""
        w, h, gw = self.w, self.h, self.gw
        u, v, curl = self.u, self.v, self.curl
        has_obs = self.has_obstacles
        solid = self.solid
        for y in range(1, h + 1):
            r = y * gw
            for x in range(1, w + 1):
                i = r + x
                if has_obs and solid[i]:
                    curl[i] = 0.0
                else:
                    curl[i] = 0.5 * ((v[i + 1] - v[i - 1]) - (u[i + gw] - u[i - gw]))
        self._apply_scalar_bc(curl)
        return curl

    def _apply_vorticity_confinement(self) -> None:
        eps = self.vorticity
        if eps <= 0.0:
            return
        w, h, gw = self.w, self.h, self.gw
        curl = self.compute_vorticity()
        ac = self._abs_curl
        for i in range(self.n):
            c = curl[i]
            ac[i] = -c if c < 0.0 else c

        u, v = self.u, self.v
        dt_eps = self.dt * eps * 0.12
        has_obs = self.has_obstacles
        solid = self.solid
        for y in range(2, h):
            r = y * gw
            for x in range(2, w):
                i = r + x
                if has_obs and solid[i]:
                    continue
                nx = 0.5 * (ac[i + 1] - ac[i - 1])
                ny = 0.5 * (ac[i + gw] - ac[i - gw])
                mag = math.hypot(nx, ny)
                if mag > 1e-6:
                    inv = dt_eps * curl[i] / mag
                    # N x (0, 0, omega) = (Ny * omega, -Nx * omega)
                    u[i] += ny * inv
                    v[i] -= nx * inv

    # -- Helmholtz-Hodge Incompressible Pressure Projection (SOR) -----------

    def _compute_div_rms(self) -> float:
        w, h, gw = self.w, self.h, self.gw
        u, v = self.u, self.v
        has_obs = self.has_obstacles
        solid = self.solid
        s2 = 0.0
        cnt = 0
        for y in range(1, h + 1):
            r = y * gw
            for x in range(1, w + 1):
                i = r + x
                if has_obs and solid[i]:
                    continue
                d = 0.5 * ((u[i + 1] - u[i - 1]) + (v[i + gw] - v[i - gw]))
                s2 += d * d
                cnt += 1
        return math.sqrt(s2 / max(1, cnt))

    def _project(self, extra_iters: int = 0) -> None:
        w, h, gw = self.w, self.h, self.gw
        u, v, p, div = self.u, self.v, self.p, self.div
        self._apply_vel_bc(u, v)

        # 1. Compute RHS divergence div = du/dx + dv/dy
        s2 = 0.0
        cnt = 0
        if not self.has_obstacles:
            for y in range(1, h + 1):
                r = y * gw
                for i in range(r + 1, r + w + 1):
                    d = 0.5 * ((u[i + 1] - u[i - 1]) + (v[i + gw] - v[i - gw]))
                    div[i] = d
                    s2 += d * d
                    cnt += 1
        else:
            for s, e in self._free_runs:
                for i in range(s, e):
                    d = 0.5 * ((u[i + 1] - u[i - 1]) + (v[i + gw] - v[i - gw]))
                    div[i] = d
                    s2 += d * d
                    cnt += 1
            for i, fl, fr, fu, fd, _ in self._adj_cells:
                # Zero normal velocity at solid faces
                ur = u[i + 1] if fr else 0.0
                ul = u[i - 1] if fl else 0.0
                vd = v[i + gw] if fd else 0.0
                vu = v[i - gw] if fu else 0.0
                d = 0.5 * ((ur - ul) + (vd - vu))
                div[i] = d
                s2 += d * d
                cnt += 1
        self.last_div_before = math.sqrt(s2 / max(1, cnt))

        # 2. Solve discrete Poisson equation lap(p) = div via warm-started SOR
        iters = self.pressure_iters + extra_iters + (14 if self.step_count == 0 else 0)
        omega = self.sor_omega
        om1 = 1.0 - omega
        qom = 0.25 * omega

        if not self.has_obstacles:
            for _ in range(iters):
                self._apply_pressure_bc(p)
                for y in range(1, h + 1):
                    r = y * gw
                    for i in range(r + 1, r + w + 1):
                        p[i] = om1 * p[i] + qom * (
                            p[i - 1] + p[i + 1] + p[i - gw] + p[i + gw] - div[i]
                        )
        else:
            free_runs = self._free_runs
            adj_cells = self._adj_cells
            for _ in range(iters):
                self._apply_pressure_bc(p)
                for s, e in free_runs:
                    for i in range(s, e):
                        p[i] = om1 * p[i] + qom * (
                            p[i - 1] + p[i + 1] + p[i - gw] + p[i + gw] - div[i]
                        )
                for i, fl, fr, fu, fd, inv_deg in adj_cells:
                    if inv_deg > 0.0:
                        nb = (
                            (p[i - 1] if fl else 0.0)
                            + (p[i + 1] if fr else 0.0)
                            + (p[i - gw] if fu else 0.0)
                            + (p[i + gw] if fd else 0.0)
                        )
                        p[i] = om1 * p[i] + omega * (nb - div[i]) * inv_deg

        self._apply_pressure_bc(p)

        # Remove constant nullspace drift for closed/periodic domains
        if self.bc in ("box", "periodic"):
            ps = 0.0
            for y in range(1, h + 1):
                r = y * gw
                for i in range(r + 1, r + w + 1):
                    ps += p[i]
            mean_p = ps / max(1, w * h)
            for i in range(self.n):
                p[i] -= mean_p

        # 3. Subtract grad(p) from velocity to make u divergence-free
        if not self.has_obstacles:
            for y in range(1, h + 1):
                r = y * gw
                for i in range(r + 1, r + w + 1):
                    u[i] -= 0.5 * (p[i + 1] - p[i - 1])
                    v[i] -= 0.5 * (p[i + gw] - p[i - gw])
        else:
            for s, e in self._free_runs:
                for i in range(s, e):
                    u[i] -= 0.5 * (p[i + 1] - p[i - 1])
                    v[i] -= 0.5 * (p[i + gw] - p[i - gw])
            for i, fl, fr, fu, fd, _ in self._adj_cells:
                pi = p[i]
                pr = p[i + 1] if fr else pi
                pl = p[i - 1] if fl else pi
                pd = p[i + gw] if fd else pi
                pu = p[i - gw] if fu else pi
                u[i] -= 0.5 * (pr - pl)
                v[i] -= 0.5 * (pd - pu)

        self._apply_vel_bc(u, v)
        self.last_div_after = self._compute_div_rms()

    # -- Full time step -----------------------------------------------------

    def step(self) -> None:
        """Advance fluid velocity, buoyancy, pressure, and scalar dyes by dt."""
        # 1. External forcing / emitters / buoyancy
        if self._forcer is not None:
            self._forcer(self)
        if self.gravity != 0.0:
            # Boussinesq buoyancy: positive temp rises (-y), negative temp sinks (+y)
            g_dt = self.gravity * self.dt
            temp = self.temp
            v = self.v
            has_obs = self.has_obstacles
            solid = self.solid
            w, h, gw = self.w, self.h, self.gw
            for y in range(1, h + 1):
                r = y * gw
                for x in range(1, w + 1):
                    i = r + x
                    if not (has_obs and solid[i]):
                        v[i] -= g_dt * temp[i]

        # 2. Vorticity confinement (restores fine-scale curls damped by grid)
        self._apply_vorticity_confinement()

        # 3. Velocity self-advection + viscous diffusion + Helmholtz-Hodge projection
        self._apply_vel_bc(self.u, self.v)
        self._u_tmp[:] = self.u
        self._v_tmp[:] = self.v
        self._advect(self.u, self._u_tmp, self._u_tmp, self._v_tmp)
        self._advect(self.v, self._v_tmp, self._u_tmp, self._v_tmp)
        self._apply_vel_bc(self.u, self.v)

        if self.visc > 0.0:
            self._diffuse(self.u, self.visc, is_vel=True)
            self._diffuse(self.v, self.visc, is_vel=True)
            self._apply_vel_bc(self.u, self.v)

        self._project()

        # 4. Passive scalar advection (dye_a, dye_b, and temp when buoyancy active) + diffusion + decay
        zero_in = self.bc in ("channel", "open")
        scalar_fields = (self.dye_a, self.dye_b, self.temp) if self.gravity != 0.0 else (self.dye_a, self.dye_b)
        for field in scalar_fields:
            self._s_tmp[:] = field
            self._apply_scalar_bc(self._s_tmp, zero_inflow=zero_in)
            self._advect(field, self._s_tmp, self.u, self.v, zero_inflow=zero_in)
            if self.diff > 0.0:
                self._diffuse(field, self.diff, is_vel=False, zero_inflow=zero_in)
            self._apply_scalar_bc(field, zero_inflow=zero_in)

        if self.dye_decay > 0.0:
            keep = max(0.0, 1.0 - self.dye_decay * self.dt)
            da, db, tp = self.dye_a, self.dye_b, self.temp
            if self.gravity != 0.0:
                for i in range(self.n):
                    da[i] *= keep
                    db[i] *= keep
                    tp[i] *= keep
            else:
                for i in range(self.n):
                    da[i] *= keep
                    db[i] *= keep

        self.step_count += 1
        self.time += self.dt

    # -- Sampling & diagnostics ---------------------------------------------

    def sample_velocity(self, gx: float, gy: float) -> Tuple[float, float]:
        """Bilinear velocity sample at interior coordinates gx in [1..W], gy in [1..H]."""
        w, h, gw = self.w, self.h, self.gw
        if self.bc == "periodic":
            gx = ((gx - 1.0) % w) + 1.0
            gy = ((gy - 1.0) % h) + 1.0
        else:
            gx = 1.0 if gx < 1.0 else (float(w) if gx > w else gx)
            gy = 1.0 if gy < 1.0 else (float(h) if gy > h else gy)
        ix = min(w, max(1, int(gx)))
        iy = min(h, max(1, int(gy)))
        fx = gx - ix
        fy = gy - iy
        j = iy * gw + ix
        u0 = self.u[j] + fx * (self.u[j + 1] - self.u[j])
        u1 = self.u[j + gw] + fx * (self.u[j + gw + 1] - self.u[j + gw])
        v0 = self.v[j] + fx * (self.v[j + 1] - self.v[j])
        v1 = self.v[j + gw] + fx * (self.v[j + gw + 1] - self.v[j + gw])
        return (u0 + fy * (u1 - u0), v0 + fy * (v1 - v0))

    def probe_at(self, norm_x: float, norm_y: float) -> Dict[str, float]:
        """Sample (u, v, speed, vorticity, pressure, dye) at normalized [0..1]^2 position."""
        gx = 1.0 + max(0.0, min(1.0, norm_x)) * (self.w - 1)
        gy = 1.0 + max(0.0, min(1.0, norm_y)) * (self.h - 1)
        ix = min(self.w, max(1, int(round(gx))))
        iy = min(self.h, max(1, int(round(gy))))
        i = iy * self.gw + ix
        u_val, v_val = self.sample_velocity(gx, gy)
        curl_val = 0.5 * ((self.v[i + 1] - self.v[i - 1]) - (self.u[i + self.gw] - self.u[i - self.gw]))
        return {
            "u": u_val,
            "v": v_val,
            "speed": math.hypot(u_val, v_val),
            "vorticity": curl_val,
            "pressure": self.p[i],
            "dye_a": self.dye_a[i],
            "dye_b": self.dye_b[i],
        }

    def compute_metrics(self) -> Dict[str, float]:
        """Compute global CFD energy, enstrophy, circulation, divergence, and CFL."""
        w, h, gw = self.w, self.h, self.gw
        u, v = self.u, self.v
        da, db = self.dye_a, self.dye_b
        curl = self.compute_vorticity()
        has_obs = self.has_obstacles
        solid = self.solid

        ke = 0.0
        enstrophy = 0.0
        circ = 0.0
        max_spd = 0.0
        max_vort = 0.0
        dye_sum = 0.0
        fluid_cells = 0

        for y in range(1, h + 1):
            r = y * gw
            for x in range(1, w + 1):
                i = r + x
                if has_obs and solid[i]:
                    continue
                fluid_cells += 1
                ui, vi = u[i], v[i]
                spd2 = ui * ui + vi * vi
                ke += 0.5 * spd2
                spd = math.sqrt(spd2)
                if spd > max_spd:
                    max_spd = spd
                ci = curl[i]
                enstrophy += 0.5 * ci * ci
                circ += ci
                ac = -ci if ci < 0.0 else ci
                if ac > max_vort:
                    max_vort = ac
                dye_sum += max(0.0, da[i]) + max(0.0, db[i])

        area = float(max(1, fluid_cells))
        out: Dict[str, float] = {
            "step": float(self.step_count),
            "t": self.time,
            "kinetic_energy": ke / area,
            "enstrophy": enstrophy / area,
            "circulation": circ / area,
            "max_speed": max_spd,
            "max_vort": max_vort,
            "div_before": self.last_div_before,
            "div_rms": self.last_div_after,
            "dye_total": dye_sum / area,
            "cfl": max_spd * self.dt,
        }
        if self.tg_k2 > 0.0 and self.initial_ke > 0.0:
            exact_ke = self.initial_ke * math.exp(-2.0 * self.visc * self.tg_k2 * self.time)
            out["exact_ke"] = exact_ke
            out["ke_rel_err"] = abs(out["kinetic_energy"] - exact_ke) / max(1e-12, exact_ke)
        return out


# ---------------------------------------------------------------------------
# Scenario Initializers & Per-Step Emitters (all 10 curated presets)
# ---------------------------------------------------------------------------

def _add_gaussian_vortex(sim: FluidSim, cx: float, cy: float, radius: float,
                         strength: float, dye_channel: Optional[str] = None,
                         dye_amp: float = 0.0) -> None:
    """Superpose a divergence-free Lamb-Oseen Gaussian vortex centered at (cx, cy)."""
    w, h, gw = sim.w, sim.h, sim.gw
    periodic = (sim.bc == "periodic")
    r2 = radius * radius
    u, v = sim.u, sim.v
    dye = sim.dye_a if dye_channel == "a" else (sim.dye_b if dye_channel == "b" else None)

    for y in range(1, h + 1):
        row = y * gw
        dy = y - cy
        if periodic:
            if dy > 0.5 * h:
                dy -= h
            elif dy < -0.5 * h:
                dy += h
        for x in range(1, w + 1):
            dx = x - cx
            if periodic:
                if dx > 0.5 * w:
                    dx -= w
                elif dx < -0.5 * w:
                    dx += w
            d2 = dx * dx + dy * dy
            if d2 > 16.0 * r2:
                continue
            g = math.exp(-d2 / r2)
            # Tangential velocity from streamfunction psi = strength * r^2/2 * exp(-d2/r2)
            i = row + x
            u[i] += -strength * (dy / radius) * g
            v[i] += strength * (dx / radius) * g
            if dye is not None and dye_amp > 0.0:
                dye[i] = min(1.5, dye[i] + dye_amp * g)


def build_simulation(
    preset_name: str,
    width: Optional[int] = None,
    height: Optional[int] = None,
    dt: Optional[float] = None,
    visc: Optional[float] = None,
    vorticity: Optional[float] = None,
    advect: str = "maccormack",
    pressure_iters: int = 16,
) -> Tuple[FluidSim, FluidPreset]:
    if preset_name not in PRESETS:
        raise ValueError(f"Unknown preset {preset_name!r}. Valid: {', '.join(PRESET_ORDER)}")
    p = PRESETS[preset_name]
    w = width if width is not None else p.width
    h = height if height is not None else p.height
    sim = FluidSim(
        width=w,
        height=h,
        bc=p.bc,
        dt=dt if dt is not None else p.dt,
        visc=visc if visc is not None else p.visc,
        diff=p.diff,
        vorticity=vorticity if vorticity is not None else p.vorticity,
        dye_decay=p.dye_decay,
        inflow_u=p.inflow_u,
        gravity=p.gravity,
        advect_method=advect,
        pressure_iters=pressure_iters,
        preset_name=preset_name,
    )
    gw = sim.gw

    if preset_name == "karman":
        cx = 0.24 * w
        cy = 0.50 * h
        rad = max(2.6, 0.11 * h)
        sim.set_solid_circle(cx, cy, rad)
        # Initialize uniform channel wind with a slight initial vertical asymmetry to seed shedding fast
        for y in range(1, h + 1):
            r = y * gw
            for x in range(1, w + 1):
                i = r + x
                if not sim.solid[i]:
                    sim.u[i] = p.inflow_u
                    if cx < x < cx + 3.2 * rad:
                        dy = (y - cy) / rad
                        sim.v[i] = 0.22 * math.exp(-0.5 * dy * dy) * math.sin((x - cx) * 0.7)

        def karman_forcer(s: FluidSim) -> None:
            # Dual dye ribbons just upstream of cylinder (upper coral, lower cyan)
            x_emit = max(2, int(round(0.08 * s.w)))
            y_mid = 0.50 * s.h
            band = max(1.6, 0.085 * s.h)
            for y in range(1, s.h + 1):
                dy_up = (y - (y_mid - 0.55 * band)) / (0.65 * band)
                dy_lo = (y - (y_mid + 0.55 * band)) / (0.65 * band)
                ga = math.exp(-dy_up * dy_up)
                gb = math.exp(-dy_lo * dy_lo)
                if ga > 0.05 or gb > 0.05:
                    for x in range(x_emit, min(s.w, x_emit + 3)):
                        idx = y * s.gw + x
                        if not s.solid[idx]:
                            if ga > 0.05:
                                s.dye_a[idx] = max(s.dye_a[idx], 1.15 * ga)
                            if gb > 0.05:
                                s.dye_b[idx] = max(s.dye_b[idx], 1.15 * gb)
            # Small early-time symmetry-breaking puff behind cylinder
            if s.step_count < 14:
                px = int(round(cx + rad + 2))
                py = int(round(cy + 0.6 * rad))
                if 2 <= px < s.w and 2 <= py < s.h:
                    idx = py * s.gw + px
                    if not s.solid[idx]:
                        s.v[idx] += 0.28 * math.sin(s.step_count * 0.45)

        sim._forcer = karman_forcer

    elif preset_name == "kelvin":
        # Double shear layer on periodic torus (zero net vorticity, 2 clean cat's-eye rows)
        y1 = 0.28 * h
        y2 = 0.72 * h
        thick = max(1.5, 0.055 * h)
        kx = 4.0 * math.pi / w  # 2 wavelengths across tank
        for y in range(1, h + 1):
            r = y * gw
            for x in range(1, w + 1):
                i = r + x
                # Smooth tanh double shear profile
                s1 = math.tanh((y - y1) / thick)
                s2 = math.tanh((y2 - y) / thick)
                u_val = 1.55 * (s1 * s2)
                # Sinusoidal transverse perturbation localized on both shear layers
                env = math.exp(-((y - y1) / (1.8 * thick)) ** 2) - math.exp(-((y - y2) / (1.8 * thick)) ** 2)
                v_val = 0.38 * math.sin(kx * x) * env
                sim.u[i] = u_val
                sim.v[i] = v_val
                # Dye: golden interior jet vs deep indigo outer streams
                in_band = 0.5 * (1.0 + s1 * s2)
                sim.dye_a[i] = 1.1 * in_band
                sim.dye_b[i] = 1.1 * (1.0 - in_band)

    elif preset_name == "plume":
        def plume_forcer(s: FluidSim) -> None:
            cx = 0.50 * s.w
            rad = max(2.2, 0.085 * s.w)
            y_base = s.h - 2
            # Subtle harmonic sway so the plume breaks into rich asymmetric curls
            sway = 0.22 * math.sin(s.time * 0.28) + 0.12 * math.cos(s.time * 0.17)
            for y in range(max(1, y_base - 3), s.h):
                ry = (y - y_base) / 2.2
                for x in range(1, s.w + 1):
                    rx = (x - cx) / rad
                    g = math.exp(-(rx * rx + ry * ry))
                    if g > 0.06:
                        idx = y * s.gw + x
                        s.temp[idx] = max(s.temp[idx], 1.45 * g)
                        s.dye_a[idx] = max(s.dye_a[idx], 1.35 * g)
                        s.dye_b[idx] = max(s.dye_b[idx], 0.45 * g * (1.0 - 0.5 * g))
                        s.v[idx] -= 0.55 * g * s.dt
                        s.u[idx] += sway * g * s.dt

        sim._forcer = plume_forcer

    elif preset_name == "jets":
        def jets_forcer(s: FluidSim) -> None:
            cy = 0.50 * s.h
            rad = max(1.8, 0.075 * s.h)
            # Slight opposite vertical offset creates dramatic rotational shear on impact
            y_left = cy - 0.35 * rad
            y_right = cy + 0.35 * rad
            for y in range(1, s.h + 1):
                gl = math.exp(-((y - y_left) / rad) ** 2)
                gr = math.exp(-((y - y_right) / rad) ** 2)
                if gl > 0.05:
                    for x in range(2, min(s.w, 6)):
                        idx = y * s.gw + x
                        s.u[idx] = max(s.u[idx], 2.15 * gl)
                        s.dye_a[idx] = max(s.dye_a[idx], 1.25 * gl)
                if gr > 0.05:
                    for x in range(max(1, s.w - 4), s.w):
                        idx = y * s.gw + x
                        s.u[idx] = min(s.u[idx], -2.15 * gr)
                        s.dye_b[idx] = max(s.dye_b[idx], 1.25 * gr)

        sim._forcer = jets_forcer

    elif preset_name == "dipole":
        # Counter-rotating Lamb-Oseen dipole at left shooting RIGHTWARD through stratified dye curtain
        # In screen coords (y down): negative strength above + positive below -> +x central jet!
        cx = 0.24 * w
        cy = 0.50 * h
        sep = max(3.0, 0.12 * h)
        rad = max(2.8, 0.11 * h)
        _add_gaussian_vortex(sim, cx, cy - sep, rad, -2.75, dye_channel="a", dye_amp=0.9)
        _add_gaussian_vortex(sim, cx, cy + sep, rad, +2.75, dye_channel="b", dye_amp=0.9)
        # Vertical stratified dye curtain at x = 0.48 * w
        x_curt = 0.48 * w
        cw = max(2.4, 0.055 * w)
        for y in range(1, h + 1):
            r = y * gw
            for x in range(1, w + 1):
                g = math.exp(-((x - x_curt) / cw) ** 2)
                if g > 0.02:
                    idx = r + x
                    if y <= 0.5 * h:
                        sim.dye_b[idx] = max(sim.dye_b[idx], 1.2 * g)
                    else:
                        sim.dye_a[idx] = max(sim.dye_a[idx], 1.2 * g)

    elif preset_name == "merger":
        # Two co-rotating like-sign Gaussian vortices orbiting & spiraling into coalescence
        cx, cy = 0.50 * w, 0.50 * h
        sep = max(4.0, 0.13 * min(w, h))
        rad = max(3.2, 0.13 * min(w, h))
        _add_gaussian_vortex(sim, cx - sep, cy - 0.2 * sep, rad, +2.35, dye_channel="a", dye_amp=1.25)
        _add_gaussian_vortex(sim, cx + sep, cy + 0.2 * sep, rad, +2.35, dye_channel="b", dye_amp=1.25)
        # Faint outer tracer ring to show spiral tidal arms
        r_ring = 2.4 * sep
        for y in range(1, h + 1):
            r = y * gw
            for x in range(1, w + 1):
                dist = math.hypot(x - cx, y - cy)
                g = math.exp(-((dist - r_ring) / 2.2) ** 2)
                if g > 0.05:
                    idx = r + x
                    if x < cx:
                        sim.dye_a[idx] = max(sim.dye_a[idx], 0.55 * g)
                    else:
                        sim.dye_b[idx] = max(sim.dye_b[idx], 0.55 * g)

    elif preset_name == "cavity":
        # Layered horizontal dye stripes that wind into the primary vortex & corner eddies
        for y in range(1, h + 1):
            r = y * gw
            yf = y / float(h)
            stripe = 0.5 + 0.5 * math.sin(6.0 * math.pi * yf)
            for x in range(1, w + 1):
                idx = r + x
                xf = x / float(w)
                sim.dye_a[idx] = 0.95 * stripe * (1.0 - 0.35 * xf)
                sim.dye_b[idx] = 0.95 * (1.0 - stripe) * (0.4 + 0.6 * xf)

        def cavity_forcer(s: FluidSim) -> None:
            # Smoothly tapered top moving lid belt (y = 1..2) driving primary cavity recirculation
            lid = s.inflow_u
            r1 = s.gw
            r2 = 2 * s.gw
            for x in range(2, s.w):
                # Taper near side walls so corner divergence stays smooth
                taper = math.sin(math.pi * (x - 1) / max(1, s.w - 1)) ** 0.35
                s.u[r1 + x] = lid * taper
                s.v[r1 + x] = 0.0
                s.u[r2 + x] = 0.55 * s.u[r2 + x] + 0.45 * (0.75 * lid * taper)

        sim._forcer = cavity_forcer

    elif preset_name == "venturi":
        sim.set_solid_venturi(x_center_frac=0.40, half_width_frac=0.22, throat_open_frac=0.38)
        for y in range(1, h + 1):
            r = y * gw
            for x in range(1, w + 1):
                i = r + x
                if not sim.solid[i]:
                    sim.u[i] = p.inflow_u

        def venturi_forcer(s: FluidSim) -> None:
            # Multi-streakline dye rakes entering from left to reveal throat acceleration & diffuser rollup
            x_emit = 3
            for y in range(2, s.h):
                yf = y / float(s.h)
                # 5 crisp streamlines
                s_val = math.sin(5.0 * math.pi * yf) ** 6
                if s_val > 0.12:
                    for x in range(x_emit, x_emit + 2):
                        idx = y * s.gw + x
                        if not s.solid[idx]:
                            if yf < 0.5:
                                s.dye_a[idx] = max(s.dye_a[idx], 1.15 * s_val)
                            else:
                                s.dye_b[idx] = max(s.dye_b[idx], 1.15 * s_val)

        sim._forcer = venturi_forcer

    elif preset_name == "rayleigh":
        # Heavy warm-gold fluid (temp = -1) atop light indigo fluid (temp = +1)
        thick = max(1.4, 0.045 * h)
        for y in range(1, h + 1):
            r = y * gw
            for x in range(1, w + 1):
                xf = x / float(w)
                # Multi-mode sinusoidal interface at y ~ 0.44 * h
                y_int = (
                    0.44 * h
                    + 0.055 * h * math.cos(4.0 * math.pi * xf)
                    + 0.030 * h * math.sin(6.0 * math.pi * xf + 0.7)
                    + 0.020 * h * math.cos(10.0 * math.pi * xf - 0.4)
                )
                heavy = 0.5 * (1.0 - math.tanh((y - y_int) / thick))
                idx = r + x
                sim.dye_a[idx] = 1.15 * heavy
                sim.dye_b[idx] = 1.05 * (1.0 - heavy)
                # Negative temp sinks (+y), positive temp rises (-y)
                sim.temp[idx] = 1.0 - 2.0 * heavy

    elif preset_name == "taylor-green":
        # Exact periodic 2x2 Taylor-Green vortex lattice:
        # u = -cos(kx x) sin(ky y), v = (kx/ky) sin(kx x) cos(ky y)  (div u = 0!)
        kx = 2.0 * math.pi / w
        ky = 2.0 * math.pi / h
        ratio = kx / ky
        for y in range(1, h + 1):
            r = y * gw
            yv = (y - 0.5) * ky
            sy, cy_v = math.sin(yv), math.cos(yv)
            for x in range(1, w + 1):
                xv = (x - 0.5) * kx
                sx, cx_v = math.sin(xv), math.cos(xv)
                i = r + x
                sim.u[i] = -cx_v * sy
                sim.v[i] = ratio * sx * cy_v
                w_sign = sx * sy
                sim.dye_a[i] = max(0.0, w_sign)
                sim.dye_b[i] = max(0.0, -w_sign)
        sim.tg_k2 = kx * kx + ky * ky

    sim._apply_vel_bc(sim.u, sim.v)
    sim._apply_scalar_bc(sim.dye_a)
    sim._apply_scalar_bc(sim.dye_b)
    sim._apply_scalar_bc(sim.temp)
    if preset_name != "taylor-green":
        sim._project(extra_iters=14)
    sim.initial_ke = sim.compute_metrics()["kinetic_energy"]
    return sim, p


# ---------------------------------------------------------------------------
# Field-to-RGB colorization & rendering (24-bit half-blocks, Braille, ASCII)
# ---------------------------------------------------------------------------

def _lut_color(cmap_name: str, t: float) -> RGB:
    lut = _CMAP_LUTS.get(cmap_name, _CMAP_LUTS["ember"])
    idx = int(round(max(0.0, min(1.0, t)) * 255.0))
    return lut[idx]


def field_to_rgb_grid(
    sim: FluidSim,
    field: str = "composite",
    cmap: str = "vorticity",
    dye_theme: str = "coral-cyan",
) -> List[List[RGB]]:
    """Convert any CFD field into an H x W grid of 24-bit RGB tuples."""
    w, h, gw = sim.w, sim.h, sim.gw
    solid = sim.solid
    has_obs = sim.has_obstacles
    obs_rgb = (68, 78, 96)
    obs_rim = (146, 166, 194)

    curl = sim.compute_vorticity() if field in ("vorticity", "composite", "stream") else sim.curl
    bg, ca, cb, cmix = DYE_THEMES.get(dye_theme, DYE_THEMES["coral-cyan"])

    # Compute adaptive robust scales so every preset uses rich dynamic range
    if field in ("vorticity", "composite"):
        max_c = 0.0
        for y in range(1, h + 1):
            r = y * gw
            for x in range(1, w + 1):
                i = r + x
                if not (has_obs and solid[i]):
                    ac = abs(curl[i])
                    if ac > max_c:
                        max_c = ac
        vort_scale = max(0.18, max_c * 0.72)

    if field in ("speed", "stream"):
        max_s = 0.0
        for y in range(1, h + 1):
            r = y * gw
            for x in range(1, w + 1):
                i = r + x
                if not (has_obs and solid[i]):
                    sp = math.hypot(sim.u[i], sim.v[i])
                    if sp > max_s:
                        max_s = sp
        spd_scale = max(0.25, max_s * 0.92)

    if field == "pressure":
        max_p = 0.0
        for y in range(1, h + 1):
            r = y * gw
            for x in range(1, w + 1):
                i = r + x
                if not (has_obs and solid[i]):
                    ap = abs(sim.p[i])
                    if ap > max_p:
                        max_p = ap
        p_scale = max(0.05, max_p * 0.85)

    if field == "divergence":
        max_d = 0.0
        for y in range(1, h + 1):
            r = y * gw
            for x in range(1, w + 1):
                i = r + x
                if not (has_obs and solid[i]):
                    d = abs(0.5 * ((sim.u[i + 1] - sim.u[i - 1]) + (sim.v[i + gw] - sim.v[i - gw])))
                    if d > max_d:
                        max_d = d
        d_scale = max(1e-4, max_d)

    grid: List[List[RGB]] = []
    for y in range(1, h + 1):
        r = y * gw
        row_out: List[RGB] = []
        for x in range(1, w + 1):
            i = r + x
            if has_obs and solid[i]:
                # Highlight obstacle rim adjacent to fluid
                is_rim = (
                    not solid[i - 1] or not solid[i + 1]
                    or not solid[i - gw] or not solid[i + gw]
                )
                row_out.append(obs_rim if is_rim else obs_rgb)
                continue

            if field == "dye":
                if sim.preset_name == "plume" and cmap == "ember":
                    val = max(0.0, min(1.0, 0.78 * sim.dye_a[i] + 0.35 * sim.temp[i]))
                    row_out.append(_lut_color("ember", val ** 0.82))
                else:
                    a = max(0.0, min(1.2, sim.dye_a[i]))
                    b = max(0.0, min(1.2, sim.dye_b[i]))
                    tot = min(1.0, (a + b) ** 0.85)
                    mix_overlap = min(1.0, 2.2 * min(a, b))
                    rr = bg[0] + a * (ca[0] - bg[0]) * 0.92 + b * (cb[0] - bg[0]) * 0.92
                    gg = bg[1] + a * (ca[1] - bg[1]) * 0.92 + b * (cb[1] - bg[1]) * 0.92
                    bb = bg[2] + a * (ca[2] - bg[2]) * 0.92 + b * (cb[2] - bg[2]) * 0.92
                    if mix_overlap > 0.05:
                        k = 0.25 * mix_overlap * tot
                        rr = rr * (1.0 - k) + cmix[0] * k
                        gg = gg * (1.0 - k) + cmix[1] * k
                        bb = bb * (1.0 - k) + cmix[2] * k
                    row_out.append((
                        max(0, min(255, int(rr))),
                        max(0, min(255, int(gg))),
                        max(0, min(255, int(bb))),
                    ))

            elif field == "composite":
                a = max(0.0, min(1.15, sim.dye_a[i]))
                b = max(0.0, min(1.15, sim.dye_b[i]))
                # Base bi-dye color
                rr = bg[0] + a * (ca[0] - bg[0]) * 0.90 + b * (cb[0] - bg[0]) * 0.90
                gg = bg[1] + a * (ca[1] - bg[1]) * 0.90 + b * (cb[1] - bg[1]) * 0.90
                bb = bg[2] + a * (ca[2] - bg[2]) * 0.90 + b * (cb[2] - bg[2]) * 0.90
                # Subtle vorticity luminance rim-light so vortex cores glow even in clear fluid
                vn = math.tanh(curl[i] / vort_scale)
                v_mag = abs(vn)
                vc = _lut_color("vorticity", 0.5 + 0.5 * vn)
                blend = 0.38 * v_mag
                rr = rr * (1.0 - blend) + vc[0] * blend
                gg = gg * (1.0 - blend) + vc[1] * blend
                bb = bb * (1.0 - blend) + vc[2] * blend
                row_out.append((
                    max(0, min(255, int(rr))),
                    max(0, min(255, int(gg))),
                    max(0, min(255, int(bb))),
                ))

            elif field == "vorticity":
                t = 0.5 + 0.5 * math.tanh(curl[i] / vort_scale)
                row_out.append(_lut_color("vorticity", t))

            elif field == "speed":
                sp = math.hypot(sim.u[i], sim.v[i])
                t = max(0.0, min(1.0, (sp / spd_scale) ** 0.85))
                row_out.append(_lut_color(cmap if cmap != "vorticity" else "teal-gold", t))

            elif field == "pressure":
                t = 0.5 + 0.5 * math.tanh(sim.p[i] / p_scale)
                row_out.append(_lut_color("pressure", t))

            elif field == "stream":
                # Speed backdrop + bright iso-vorticity ribbons
                sp = math.hypot(sim.u[i], sim.v[i])
                t = max(0.0, min(1.0, (sp / spd_scale) ** 0.85))
                base = _lut_color("ocean", t)
                stripe = abs(math.sin(curl[i] * 5.0))
                if stripe > 0.92:
                    row_out.append(_lerp_rgb(base, (255, 244, 196), 0.55))
                else:
                    row_out.append(base)

            else:  # divergence
                d = abs(0.5 * ((sim.u[i + 1] - sim.u[i - 1]) + (sim.v[i + gw] - sim.v[i - gw])))
                t = max(0.0, min(1.0, math.sqrt(d / d_scale)))
                row_out.append(_lut_color("plasma", t))

        grid.append(row_out)
    return grid


def render_halfblocks(rgb_grid: List[List[RGB]], use_color: bool = True) -> List[str]:
    """Render an H x W RGB image as H/2 lines of 24-bit ANSI half-blocks ('▀')."""
    h = len(rgb_grid)
    if h == 0:
        return []
    w = len(rgb_grid[0])
    lines: List[str] = []
    if not use_color:
        ramp = " .:-=+*#%@"
        for y in range(0, h, 2):
            row0 = rgb_grid[y]
            row1 = rgb_grid[y + 1] if y + 1 < h else row0
            chars = []
            for x in range(w):
                r0, g0, b0 = row0[x]
                r1, g1, b1 = row1[x]
                lum = (0.299 * (r0 + r1) + 0.587 * (g0 + g1) + 0.114 * (b0 + b1)) / 510.0
                chars.append(ramp[min(len(ramp) - 1, int(lum * len(ramp)))])
            lines.append("".join(chars))
        return lines

    for y in range(0, h, 2):
        row0 = rgb_grid[y]
        row1 = rgb_grid[y + 1] if y + 1 < h else row0
        parts: List[str] = []
        last_fg: Optional[RGB] = None
        last_bg: Optional[RGB] = None
        for x in range(w):
            fg = row0[x]
            bg = row1[x]
            if fg != last_fg or bg != last_bg:
                parts.append(f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]};48;2;{bg[0]};{bg[1]};{bg[2]}m")
                last_fg = fg
                last_bg = bg
            parts.append("▀")
        parts.append("\x1b[0m")
        lines.append("".join(parts))
    return lines


def render_braille(rgb_grid: List[List[RGB]], use_color: bool = True) -> List[str]:
    """Render an H x W RGB image as (H/4) x (W/2) 24-bit Unicode Braille."""
    h = len(rgb_grid)
    if h == 0:
        return []
    w = len(rgb_grid[0])
    # Compute mean luminance threshold
    lums = [
        (0.299 * r + 0.587 * g + 0.114 * b)
        for row in rgb_grid
        for (r, g, b) in row
    ]
    thresh = max(36.0, sum(lums) / max(1, len(lums)) * 0.85)
    lines: List[str] = []
    for cy in range(0, h, 4):
        parts: List[str] = []
        last_col: Optional[RGB] = None
        for cx in range(0, w, 2):
            mask = 0
            sr = sg = sb = cnt = 0
            for dy in range(4):
                yy = cy + dy
                if yy >= h:
                    continue
                row = rgb_grid[yy]
                for dx in range(2):
                    xx = cx + dx
                    if xx >= w:
                        continue
                    r, g, b = row[xx]
                    if 0.299 * r + 0.587 * g + 0.114 * b >= thresh:
                        mask |= BRAILLE_BITS[dx][dy]
                        sr += r
                        sg += g
                        sb += b
                        cnt += 1
            ch = chr(0x2800 + mask)
            if use_color and cnt > 0:
                col = (sr // cnt, sg // cnt, sb // cnt)
                if col != last_col:
                    parts.append(f"\x1b[38;2;{col[0]};{col[1]};{col[2]}m")
                    last_col = col
            parts.append(ch)
        if use_color:
            parts.append("\x1b[0m")
        lines.append("".join(parts))
    return lines


def render_ascii(rgb_grid: List[List[RGB]], use_color: bool = True) -> List[str]:
    """Render an H x W RGB image as H/2 ASCII luminance rows."""
    ramp = " .'`^\",:;Il!i><~+_-?][}{1)(|/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"
    h = len(rgb_grid)
    if h == 0:
        return []
    w = len(rgb_grid[0])
    lines: List[str] = []
    for y in range(0, h, 2):
        row = rgb_grid[y]
        parts: List[str] = []
        last_col: Optional[RGB] = None
        for x in range(w):
            r, g, b = row[x]
            lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
            ch = ramp[min(len(ramp) - 1, int(lum * len(ramp)))]
            if use_color:
                col = (r, g, b)
                if col != last_col:
                    parts.append(f"\x1b[38;2;{r};{g};{b}m")
                    last_col = col
            parts.append(ch)
        if use_color:
            parts.append("\x1b[0m")
        lines.append("".join(parts))
    return lines


def render_grid_terminal(rgb_grid: List[List[RGB]], mode: str = "half",
                         use_color: bool = True) -> List[str]:
    if mode == "braille":
        return render_braille(rgb_grid, use_color=use_color)
    if mode == "ascii":
        return render_ascii(rgb_grid, use_color=use_color)
    return render_halfblocks(rgb_grid, use_color=use_color)


# ---------------------------------------------------------------------------
# Binary P6 PPM Export (bilinear upscaling + multi-panel sheet compositor)
# ---------------------------------------------------------------------------

def upscale_rgb_bilinear(rgb_grid: List[List[RGB]], scale: int = 4) -> List[List[RGB]]:
    h = len(rgb_grid)
    if h == 0 or scale <= 1:
        return rgb_grid
    w = len(rgb_grid[0])
    out_h = h * scale
    out_w = w * scale
    out: List[List[RGB]] = []
    inv_s = 1.0 / scale
    for oy in range(out_h):
        sy = (oy + 0.5) * inv_s - 0.5
        sy = 0.0 if sy < 0.0 else (h - 1.0001 if sy >= h - 1 else sy)
        y0 = int(sy)
        y1 = min(h - 1, y0 + 1)
        fy = sy - y0
        r0_row = rgb_grid[y0]
        r1_row = rgb_grid[y1]
        row_out: List[RGB] = []
        for ox in range(out_w):
            sx = (ox + 0.5) * inv_s - 0.5
            sx = 0.0 if sx < 0.0 else (w - 1.0001 if sx >= w - 1 else sx)
            x0 = int(sx)
            x1 = min(w - 1, x0 + 1)
            fx = sx - x0
            c00 = r0_row[x0]
            c10 = r0_row[x1]
            c01 = r1_row[x0]
            c11 = r1_row[x1]
            omx = 1.0 - fx
            omy = 1.0 - fy
            w00 = omx * omy
            w10 = fx * omy
            w01 = omx * fy
            w11 = fx * fy
            row_out.append((
                int(c00[0] * w00 + c10[0] * w10 + c01[0] * w01 + c11[0] * w11),
                int(c00[1] * w00 + c10[1] * w10 + c01[1] * w01 + c11[1] * w11),
                int(c00[2] * w00 + c10[2] * w10 + c01[2] * w01 + c11[2] * w11),
            ))
        out.append(row_out)
    return out


def write_ppm(path: str, rgb_grid: List[List[RGB]], scale: int = 4) -> Tuple[int, int]:
    """Write a binary P6 PPM image (bilinearly upscaled by `scale`)."""
    img = upscale_rgb_bilinear(rgb_grid, scale=scale)
    h = len(img)
    w = len(img[0]) if h else 0
    buf = bytearray(w * h * 3)
    pos = 0
    for row in img:
        for r, g, b in row:
            buf[pos] = r
            buf[pos + 1] = g
            buf[pos + 2] = b
            pos += 3
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as f:
        f.write(f"P6\n{w} {h}\n255\n".encode("ascii"))
        f.write(buf)
    return (w, h)


def compose_rgb_grid_sheet(panels: Sequence[List[List[RGB]]], cols: int,
                           pad: int = 4, bg: RGB = (14, 18, 28)) -> List[List[RGB]]:
    """Tile same-or-varied-size RGB panels into a clean multi-column contact sheet."""
    if not panels:
        return []
    cols = max(1, min(cols, len(panels)))
    rows_n = (len(panels) + cols - 1) // cols
    pw = max(len(p[0]) for p in panels)
    ph = max(len(p) for p in panels)
    total_w = cols * pw + (cols + 1) * pad
    total_h = rows_n * ph + (rows_n + 1) * pad
    canvas: List[List[RGB]] = [[bg] * total_w for _ in range(total_h)]
    for idx, panel in enumerate(panels):
        r_idx = idx // cols
        c_idx = idx % cols
        oy = pad + r_idx * (ph + pad) + (ph - len(panel)) // 2
        ox = pad + c_idx * (pw + pad) + (pw - len(panel[0])) // 2
        for y, row in enumerate(panel):
            canvas[oy + y][ox:ox + len(row)] = row
    return canvas


# ---------------------------------------------------------------------------
# Vector Geometry: RK2 Streamlines & Marching-Squares Vorticity Iso-Contours
# ---------------------------------------------------------------------------

def trace_streamlines(
    sim: FluidSim,
    seed_cols: int = 11,
    seed_rows: int = 7,
    max_steps: int = 42,
    step_len: float = 0.65,
) -> List[List[Tuple[float, float]]]:
    """Trace smooth RK2 velocity streamlines in normalized [0..1]x[0..1] coordinates."""
    w, h, gw = sim.w, sim.h, sim.gw
    solid = sim.solid
    has_obs = sim.has_obstacles
    periodic = (sim.bc == "periodic")
    lines: List[List[Tuple[float, float]]] = []

    def integrate_dir(sx: float, sy: float, sign: float) -> List[Tuple[float, float]]:
        pts: List[Tuple[float, float]] = []
        x, y = sx, sy
        for _ in range(max_steps):
            u1, v1 = sim.sample_velocity(x, y)
            spd1 = math.hypot(u1, v1)
            if spd1 < 1e-3:
                break
            dx1 = sign * step_len * (u1 / spd1)
            dy1 = sign * step_len * (v1 / spd1)
            mx = x + 0.5 * dx1
            my = y + 0.5 * dy1
            if not periodic and (mx < 1.0 or mx > w or my < 1.0 or my > h):
                break
            u2, v2 = sim.sample_velocity(mx, my)
            spd2 = math.hypot(u2, v2)
            if spd2 < 1e-3:
                break
            nx = x + sign * step_len * (u2 / spd2)
            ny = y + sign * step_len * (v2 / spd2)
            if periodic:
                if nx < 1.0 or nx > w or ny < 1.0 or ny > h:
                    break  # stop cleanly at periodic frame edge so SVG never draws wrap chords
            else:
                if nx < 1.0 or nx > w or ny < 1.0 or ny > h:
                    break
            ix = min(w, max(1, int(round(nx))))
            iy = min(h, max(1, int(round(ny))))
            if has_obs and solid[iy * gw + ix]:
                break
            x, y = nx, ny
            pts.append(((x - 1.0) / max(1, w - 1), (y - 1.0) / max(1, h - 1)))
        return pts

    for r_i in range(seed_rows):
        sy = 1.0 + (r_i + 0.5) * (h - 1) / seed_rows
        for c_i in range(seed_cols):
            sx = 1.0 + (c_i + 0.5) * (w - 1) / seed_cols
            ix = min(w, max(1, int(round(sx))))
            iy = min(h, max(1, int(round(sy))))
            if has_obs and solid[iy * gw + ix]:
                continue
            u0, v0 = sim.sample_velocity(sx, sy)
            if math.hypot(u0, v0) < 0.03:
                continue
            bwd = integrate_dir(sx, sy, -1.0)
            bwd.reverse()
            fwd = integrate_dir(sx, sy, +1.0)
            mid = ((sx - 1.0) / max(1, w - 1), (sy - 1.0) / max(1, h - 1))
            poly = bwd + [mid] + fwd
            if len(poly) >= 3:
                lines.append(poly)
    return lines


def extract_marching_squares(
    field: List[float],
    w: int,
    h: int,
    gw: int,
    level: float,
) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    """Extract normalized [0..1]^2 iso-contour line segments at `level`."""
    segs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    inv_w = 1.0 / max(1, w - 1)
    inv_h = 1.0 / max(1, h - 1)

    def interp(x0: float, y0: float, v0: float, x1: float, y1: float, v1: float) -> Tuple[float, float]:
        dv = v1 - v0
        t = 0.5 if abs(dv) < 1e-12 else (level - v0) / dv
        t = 0.0 if t < 0.0 else (1.0 if t > 1.0 else t)
        return ((x0 + t * (x1 - x0) - 1.0) * inv_w, (y0 + t * (y1 - y0) - 1.0) * inv_h)

    for y in range(1, h):
        r0 = y * gw
        r1 = (y + 1) * gw
        for x in range(1, w):
            v00 = field[r0 + x]
            v10 = field[r0 + x + 1]
            v11 = field[r1 + x + 1]
            v01 = field[r1 + x]
            idx = (
                (1 if v00 >= level else 0)
                | (2 if v10 >= level else 0)
                | (4 if v11 >= level else 0)
                | (8 if v01 >= level else 0)
            )
            if idx == 0 or idx == 15:
                continue
            pts: List[Tuple[float, float]] = []
            if (v00 >= level) != (v10 >= level):
                pts.append(interp(x, y, v00, x + 1, y, v10))
            if (v10 >= level) != (v11 >= level):
                pts.append(interp(x + 1, y, v10, x + 1, y + 1, v11))
            if (v11 >= level) != (v01 >= level):
                pts.append(interp(x + 1, y + 1, v11, x, y + 1, v01))
            if (v01 >= level) != (v00 >= level):
                pts.append(interp(x, y + 1, v01, x, y, v00))
            if len(pts) == 2:
                segs.append((pts[0], pts[1]))
            elif len(pts) == 4:
                center = 0.25 * (v00 + v10 + v11 + v01)
                if (center >= level) == (v00 >= level):
                    segs.append((pts[0], pts[3]))
                    segs.append((pts[1], pts[2]))
                else:
                    segs.append((pts[0], pts[1]))
                    segs.append((pts[2], pts[3]))
    return segs


def _svg_panel_elements(
    sim: FluidSim,
    x0: float,
    y0: float,
    pw: float,
    ph: float,
    title: str,
    subtitle: str,
    theme: Dict[str, str],
    show_vectors: bool = False,
    probe_xy: Optional[Tuple[float, float]] = None,
) -> List[str]:
    """Build pure vector SVG elements (iso-vorticity contours, RK2 streamlines, obstacles)."""
    el: List[str] = []
    # Panel frame
    el.append(
        f'<rect x="{x0:.1f}" y="{y0:.1f}" width="{pw:.1f}" height="{ph:.1f}" '
        f'rx="6" fill="{theme["frame_bg"]}" stroke="{theme["border"]}" stroke-width="1.2"/>'
    )
    # Subtle coordinate grid
    for k in range(1, 6):
        gx = x0 + pw * k / 6.0
        el.append(
            f'<line x1="{gx:.1f}" y1="{y0:.1f}" x2="{gx:.1f}" y2="{y0 + ph:.1f}" '
            f'stroke="{theme["grid"]}" stroke-width="0.6"/>'
        )
    for k in range(1, 4):
        gy = y0 + ph * k / 4.0
        el.append(
            f'<line x1="{x0:.1f}" y1="{gy:.1f}" x2="{x0 + pw:.1f}" y2="{gy:.1f}" '
            f'stroke="{theme["grid"]}" stroke-width="0.6"/>'
        )

    # Marching-squares vorticity iso-contours (positive amber/coral, negative cyan/blue)
    curl = sim.compute_vorticity()
    max_c = max((abs(curl[y * sim.gw + x]) for y in range(1, sim.h + 1) for x in range(1, sim.w + 1)), default=0.0)
    if max_c > 1e-4:
        for frac, sw, op in ((0.22, 0.85, 0.50), (0.45, 1.15, 0.72), (0.70, 1.45, 0.90)):
            for sign, col in ((+1.0, theme["pos_vort"]), (-1.0, theme["neg_vort"])):
                segs = extract_marching_squares(curl, sim.w, sim.h, sim.gw, sign * frac * max_c)
                if segs:
                    d_parts = [
                        f"M{x0 + a[0] * pw:.1f},{y0 + a[1] * ph:.1f}L{x0 + b[0] * pw:.1f},{y0 + b[1] * ph:.1f}"
                        for a, b in segs
                    ]
                    el.append(
                        f'<path d="{"".join(d_parts)}" fill="none" stroke="{col}" '
                        f'stroke-width="{sw:.2f}" stroke-opacity="{op:.2f}" stroke-linecap="round"/>'
                    )

    # RK2 velocity streamlines
    streams = trace_streamlines(sim, seed_cols=10, seed_rows=6, max_steps=38, step_len=0.7)
    if streams:
        d_parts = []
        for poly in streams:
            coords = "L".join(f"{x0 + px * pw:.1f},{y0 + py * ph:.1f}" for px, py in poly)
            d_parts.append("M" + coords)
        el.append(
            f'<path d="{"".join(d_parts)}" fill="none" stroke="{theme["stream_a"]}" '
            f'stroke-width="1.05" stroke-opacity="0.72" stroke-linecap="round" stroke-linejoin="round"/>'
        )

    # Optional velocity quiver arrows
    if show_vectors:
        q_parts = []
        nx_q, ny_q = 14, 8
        max_spd = max(0.25, sim.compute_metrics()["max_speed"])
        arrow_len = min(pw / nx_q, ph / ny_q) * 0.65
        for j in range(ny_q):
            gy = 1.0 + (j + 0.5) * (sim.h - 1) / ny_q
            for i in range(nx_q):
                gx = 1.0 + (i + 0.5) * (sim.w - 1) / nx_q
                ix, iy = int(round(gx)), int(round(gy))
                if sim.has_obstacles and sim.solid[iy * sim.gw + ix]:
                    continue
                u_v, v_v = sim.sample_velocity(gx, gy)
                sp = math.hypot(u_v, v_v)
                if sp < 0.05 * max_spd:
                    continue
                sx = x0 + (gx - 1.0) / max(1, sim.w - 1) * pw
                sy = y0 + (gy - 1.0) / max(1, sim.h - 1) * ph
                ll = arrow_len * min(1.0, sp / max_spd)
                ex = sx + ll * (u_v / sp)
                ey = sy + ll * (v_v / sp)
                q_parts.append(f"M{sx:.1f},{sy:.1f}L{ex:.1f},{ey:.1f}")
        if q_parts:
            el.append(
                f'<path d="{"".join(q_parts)}" fill="none" stroke="{theme["stream_b"]}" '
                f'stroke-width="1.0" stroke-opacity="0.80" stroke-linecap="round"/>'
            )

    # Solid obstacle blocks (vector rects per solid cell)
    if sim.has_obstacles:
        cw = pw / sim.w
        ch = ph / sim.h
        obs_rects = []
        for y in range(1, sim.h + 1):
            r = y * sim.gw
            x = 1
            while x <= sim.w:
                if sim.solid[r + x]:
                    x_start = x
                    while x <= sim.w and sim.solid[r + x]:
                        x += 1
                    rx = x0 + (x_start - 1) * cw
                    ry = y0 + (y - 1) * ch
                    rw = (x - x_start) * cw
                    obs_rects.append(
                        f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{rw + 0.4:.1f}" height="{ch + 0.4:.1f}" '
                        f'fill="{theme["obstacle_fill"]}"/>'
                    )
                else:
                    x += 1
        el.extend(obs_rects)

    # Optional probe crosshair
    if probe_xy is not None:
        px = x0 + probe_xy[0] * pw
        py = y0 + probe_xy[1] * ph
        el.append(
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.5" fill="none" '
            f'stroke="{theme["probe"]}" stroke-width="1.5"/>'
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="1.4" fill="{theme["probe"]}"/>'
        )

    # Titles
    el.append(
        f'<text x="{x0 + 8:.1f}" y="{y0 - 8:.1f}" fill="{theme["text"]}" '
        f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="12.5" font-weight="600">'
        f'{_xml_esc(title)}</text>'
    )
    if subtitle:
        el.append(
            f'<text x="{x0 + pw - 6:.1f}" y="{y0 - 8:.1f}" text-anchor="end" fill="{theme["muted"]}" '
            f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5">'
            f'{_xml_esc(subtitle)}</text>'
        )
    return el


def _xml_esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def export_svg(
    path: str,
    panels: Sequence[Tuple[FluidSim, str, str, Optional[Tuple[float, float]]]],
    cols: int = 1,
    theme_name: str = "dark",
    heading: str = "fluid-smoke — 2D Incompressible Navier-Stokes",
    show_vectors: bool = False,
) -> str:
    """Export one or more fluid simulations as an archival pure-vector SVG plate."""
    theme = SVG_THEMES.get(theme_name, SVG_THEMES["dark"])
    cols = max(1, min(cols, len(panels)))
    rows = (len(panels) + cols - 1) // cols
    pw = 540.0 if cols == 1 else (340.0 if cols == 2 else 230.0)
    ph = pw * 0.58
    margin_x = 28.0
    margin_top = 64.0
    gap_x = 24.0
    gap_y = 38.0
    total_w = margin_x * 2 + cols * pw + (cols - 1) * gap_x
    total_h = margin_top + rows * ph + (rows - 1) * gap_y + 34.0

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w:.0f} {total_h:.0f}" '
        f'width="{total_w:.0f}" height="{total_h:.0f}">',
        f'<rect width="100%" height="100%" fill="{theme["bg"]}"/>',
        f'<text x="{margin_x:.1f}" y="30" fill="{theme["text"]}" '
        f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="16" font-weight="700">'
        f'{_xml_esc(heading)}</text>',
        f'<text x="{total_w - margin_x:.1f}" y="30" text-anchor="end" fill="{theme["muted"]}" '
        f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11">'
        f'RK2 streamlines + iso-vorticity contours (theme: {theme_name})</text>',
    ]
    for idx, (sim, title, subtitle, probe_xy) in enumerate(panels):
        r_i = idx // cols
        c_i = idx % cols
        x0 = margin_x + c_i * (pw + gap_x)
        y0 = margin_top + r_i * (ph + gap_y)
        parts.extend(
            _svg_panel_elements(
                sim, x0, y0, pw, ph, title, subtitle, theme,
                show_vectors=show_vectors, probe_xy=probe_xy,
            )
        )
    parts.append(
        f'<text x="{margin_x:.1f}" y="{total_h - 12:.1f}" fill="{theme["muted"]}" '
        f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10">'
        f'fluid-smoke v{__version__} · pure-Python 2D Stable Fluids (SOR projection + MacCormack advection)</text>'
    )
    parts.append("</svg>\n")
    svg_text = "\n".join(parts)
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(svg_text)
    return svg_text


# ---------------------------------------------------------------------------
# Spectral Analysis for Virtual Wake Probes (Hann-windowed Radix-2 FFT)
# ---------------------------------------------------------------------------

def _fft_radix2(samples: List[complex]) -> List[complex]:
    n = len(samples)
    if n <= 1:
        return list(samples)
    # Pad to power of 2
    m = 1
    while m < n:
        m <<= 1
    a = list(samples) + [0j] * (m - n)
    # Bit-reversal permutation
    j = 0
    for i in range(1, m):
        bit = m >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            a[i], a[j] = a[j], a[i]
    length = 2
    while length <= m:
        ang = -2.0 * math.pi / length
        wlen = complex(math.cos(ang), math.sin(ang))
        half = length >> 1
        for i in range(0, m, length):
            w = 1.0 + 0j
            for k in range(half):
                u = a[i + k]
                v = a[i + k + half] * w
                a[i + k] = u + v
                a[i + k + half] = u - v
                w *= wlen
        length <<= 1
    return a


def analyze_probe_spectrum(series: Sequence[float], dt: float) -> Dict[str, float]:
    """Compute dominant oscillation frequency via Hann-windowed FFT + parabolic peak interpolation."""
    n = len(series)
    if n < 8:
        return {"peak_freq": 0.0, "peak_period": 0.0, "peak_amp": 0.0, "rms": 0.0}
    mean_v = sum(series) / n
    centered = [x - mean_v for x in series]
    rms = math.sqrt(sum(x * x for x in centered) / n)
    windowed = [
        complex(centered[i] * 0.5 * (1.0 - math.cos(2.0 * math.pi * i / max(1, n - 1))), 0.0)
        for i in range(n)
    ]
    spec = _fft_radix2(windowed)
    m = len(spec)
    mags = [abs(spec[k]) for k in range(m // 2)]
    if len(mags) <= 2:
        return {"peak_freq": 0.0, "peak_period": 0.0, "peak_amp": 0.0, "rms": rms}
    # Ignore DC (bin 0)
    k_peak = max(range(1, len(mags)), key=lambda k: mags[k])
    peak_k = float(k_peak)
    if 1 <= k_peak < len(mags) - 1:
        y0, y1, y2 = mags[k_peak - 1], mags[k_peak], mags[k_peak + 1]
        denom = (y0 - 2.0 * y1 + y2)
        if abs(denom) > 1e-12:
            delta = 0.5 * (y0 - y2) / denom
            if -0.5 <= delta <= 0.5:
                peak_k += delta
    freq = peak_k / (m * dt)
    period = (1.0 / freq) if freq > 1e-9 else 0.0
    return {
        "peak_freq": freq,
        "peak_period": period,
        "peak_amp": (2.0 * mags[k_peak]) / n,
        "rms": rms,
    }


def _sparkline(values: Sequence[float], width: int = 56) -> str:
    blocks = " ▁▂▃▄▅▆▇█"
    if not values:
        return ""
    if len(values) > width:
        step = len(values) / width
        sampled = [values[int(i * step)] for i in range(width)]
    else:
        sampled = list(values)
    lo = min(sampled)
    hi = max(sampled)
    span = hi - lo
    if span < 1e-12:
        return "▄" * len(sampled)
    return "".join(blocks[min(8, max(0, int((v - lo) / span * 8.999)))] for v in sampled)


# ---------------------------------------------------------------------------
# Subcommand handlers
# ---------------------------------------------------------------------------

def _use_color(args: argparse.Namespace) -> bool:
    if getattr(args, "no_color", False):
        return False
    return True


def cmd_presets(args: argparse.Namespace) -> int:
    print(f"fluid-smoke v{__version__} — {len(PRESET_ORDER)} Curated 2D Navier-Stokes Scenarios\n")
    print(f"{'PRESET':<14} {'CATEGORY':<20} {'BC':<9} {'GRID':<8} {'STEPS':<6} {'FIELD':<10} TITLE")
    print("-" * 92)
    for name in PRESET_ORDER:
        p = PRESETS[name]
        print(
            f"{p.name:<14} {p.category:<20} {p.bc:<9} "
            f"{p.width}x{p.height:<4} {p.steps:<6} {p.default_field:<10} {p.title}"
        )
        if args.verbose:
            re_num = (p.char_speed * (p.char_length_frac * p.height)) / max(1e-9, p.visc)
            print(f"    {p.description}")
            print(f"    Physics: {p.formula}  |  Re ~ {re_num:.0f}, dt={p.dt}, nu={p.visc}, vort={p.vorticity}")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    sim, preset = build_simulation(
        args.preset,
        width=args.width,
        height=args.height,
        dt=args.dt,
        visc=args.visc,
        vorticity=args.vorticity,
        advect=args.advect,
        pressure_iters=args.pressure_iters,
    )
    field = args.field or preset.default_field
    cmap = args.cmap or preset.cmap
    dye_theme = args.dye_theme or preset.dye_theme
    steps = args.steps if args.steps is not None else preset.steps
    use_color = _use_color(args)

    if args.animate:
        spf = max(1, args.step_per_frame)
        frames = max(1, args.frames)
        delay = 1.0 / max(1.0, args.fps)
        # Warm-up a few steps if requested
        for _ in range(max(0, args.warmup)):
            sim.step()
        sys.stdout.write("\x1b[2J\x1b[H")
        try:
            for f_idx in range(frames):
                for _ in range(spf):
                    sim.step()
                rgb = field_to_rgb_grid(sim, field=field, cmap=cmap, dye_theme=dye_theme)
                lines = render_grid_terminal(rgb, mode=args.mode, use_color=use_color)
                m = sim.compute_metrics()
                header = (
                    f"fluid-smoke [{preset.name}] {preset.title} | field={field} | "
                    f"step={sim.step_count} t={sim.time:.1f} | KE={m['kinetic_energy']:.4f} "
                    f"Z={m['enstrophy']:.4f} |div|={m['div_rms']:.2e}"
                )
                sys.stdout.write("\x1b[H" + header + "\n" + "\n".join(lines) + "\n")
                sys.stdout.flush()
                if f_idx + 1 < frames:
                    time.sleep(delay)
        except KeyboardInterrupt:
            pass
        return 0

    t0 = time.perf_counter()
    for _ in range(steps):
        sim.step()
    elapsed = time.perf_counter() - t0
    metrics = sim.compute_metrics()

    if args.json:
        payload = {
            "preset": preset.name,
            "title": preset.title,
            "grid": [sim.w, sim.h],
            "bc": sim.bc,
            "advect": sim.advect_method,
            "field": field,
            "elapsed_sec": round(elapsed, 4),
            "metrics": {k: round(v, 6) for k, v in metrics.items()},
        }
        print(json.dumps(payload, indent=2))
        return 0

    rgb = field_to_rgb_grid(sim, field=field, cmap=cmap, dye_theme=dye_theme)
    lines = render_grid_terminal(rgb, mode=args.mode, use_color=use_color)
    re_num = (preset.char_speed * (preset.char_length_frac * sim.h)) / max(1e-9, sim.visc)
    print(
        f"fluid-smoke [{preset.name}] {preset.title} ({sim.w}x{sim.h}, bc={sim.bc}, {sim.advect_method}) "
        f"| step={sim.step_count} t={sim.time:.1f} | field={field}"
    )
    print("\n".join(lines))
    extra = ""
    if "exact_ke" in metrics:
        extra = f" | TG exact_KE={metrics['exact_ke']:.5f} (err={metrics['ke_rel_err']*100:.2f}%)"
    print(
        f"KE={metrics['kinetic_energy']:.5f}  Z(enstrophy)={metrics['enstrophy']:.5f}  "
        f"max|u|={metrics['max_speed']:.3f}  |div|={metrics['div_rms']:.2e}  "
        f"CFL={metrics['cfl']:.2f}  Re~{re_num:.0f}  ({elapsed:.2f}s){extra}"
    )

    if args.ppm:
        pw, ph = write_ppm(args.ppm, rgb, scale=args.ppm_scale)
        print(f"Saved PPM: {args.ppm} ({pw}x{ph})")
    if args.svg:
        sub = f"step={sim.step_count} t={sim.time:.1f} | KE={metrics['kinetic_energy']:.4f} |div|={metrics['div_rms']:.1e}"
        export_svg(
            args.svg,
            [(sim, f"{preset.title} ({preset.name})", sub, preset.probe_xy)],
            cols=1,
            theme_name=args.svg_theme,
            heading=f"fluid-smoke — {preset.title}",
            show_vectors=args.vectors,
        )
        print(f"Saved SVG: {args.svg} (theme={args.svg_theme})")
    return 0


def cmd_fields(args: argparse.Namespace) -> int:
    """2x2 technical CFD breakdown: composite dye, vorticity, speed, and pressure."""
    sim, preset = build_simulation(
        args.preset,
        width=args.width,
        height=args.height,
        dt=args.dt,
        visc=args.visc,
        vorticity=args.vorticity,
        advect=args.advect,
        pressure_iters=args.pressure_iters,
    )
    steps = args.steps if args.steps is not None else preset.steps
    t0 = time.perf_counter()
    for _ in range(steps):
        sim.step()
    elapsed = time.perf_counter() - t0
    m = sim.compute_metrics()

    spec = [
        ("composite", preset.cmap, "1. Dye + Vorticity"),
        ("vorticity", "vorticity", "2. Curl / Vorticity (w)"),
        ("speed", "teal-gold", "3. Velocity Magnitude |u|"),
        ("pressure", "pressure", "4. Pressure Field (p)"),
    ]
    grids = [field_to_rgb_grid(sim, field=f, cmap=cm, dye_theme=preset.dye_theme) for f, cm, _ in spec]
    use_color = _use_color(args)
    rendered = [render_grid_terminal(g, mode=args.mode, use_color=use_color) for g in grids]

    print(
        f"fluid-smoke fields [{preset.name}] {preset.title} ({sim.w}x{sim.h}, step={sim.step_count}, "
        f"t={sim.time:.1f}, |div|={m['div_rms']:.2e}, {elapsed:.2f}s)"
    )
    pad_w = sim.w if args.mode != "braille" else (sim.w + 1) // 2
    for row_pair in ((0, 1), (2, 3)):
        a_i, b_i = row_pair
        print(f"{spec[a_i][2]:<{pad_w}}   {spec[b_i][2]}")
        for la, lb in zip(rendered[a_i], rendered[b_i]):
            print(f"{la}   {lb}")
        print()

    if args.ppm:
        sheet = compose_rgb_grid_sheet(grids, cols=2, pad=3)
        pw, ph = write_ppm(args.ppm, sheet, scale=args.ppm_scale)
        print(f"Saved 2x2 PPM: {args.ppm} ({pw}x{ph})")
    if args.svg:
        export_svg(
            args.svg,
            [(sim, f"{preset.title} — Streamlines & Iso-Vorticity", f"step={sim.step_count} t={sim.time:.1f}", preset.probe_xy)],
            cols=1,
            theme_name=args.svg_theme,
            heading=f"fluid-smoke — {preset.title} Technical Plate",
            show_vectors=True,
        )
        print(f"Saved SVG: {args.svg}")
    return 0


def cmd_probe(args: argparse.Namespace) -> int:
    """Record virtual wake/anemometer time-series & FFT spectrum (Strouhal number for wakes)."""
    sim, preset = build_simulation(
        args.preset,
        width=args.width,
        height=args.height,
        dt=args.dt,
        visc=args.visc,
        vorticity=args.vorticity,
        advect=args.advect,
        pressure_iters=args.pressure_iters,
    )
    steps = args.steps if args.steps is not None else max(preset.steps, 160)
    every = max(1, args.every)
    if args.at:
        px, py = (float(tok) for tok in args.at.split(","))
    else:
        px, py = preset.probe_xy

    rows: List[Dict[str, float]] = []
    t0 = time.perf_counter()
    for s in range(1, steps + 1):
        sim.step()
        if s % every == 0:
            pr = sim.probe_at(px, py)
            rows.append({
                "step": float(s),
                "t": sim.time,
                "u": pr["u"],
                "v": pr["v"],
                "speed": pr["speed"],
                "vorticity": pr["vorticity"],
                "pressure": pr["pressure"],
            })
    elapsed = time.perf_counter() - t0

    if args.csv:
        w = csv.writer(sys.stdout)
        w.writerow(["step", "t", "u", "v", "speed", "vorticity", "pressure"])
        for r in rows:
            w.writerow([
                int(r["step"]),
                f"{r['t']:.4f}",
                f"{r['u']:.6f}",
                f"{r['v']:.6f}",
                f"{r['speed']:.6f}",
                f"{r['vorticity']:.6f}",
                f"{r['pressure']:.6f}",
            ])
        return 0

    # Skip initial 25% transient when measuring steady wake shedding frequency
    skip = len(rows) // 4
    v_series = [r["v"] for r in rows[skip:]]
    w_series = [r["vorticity"] for r in rows[skip:]]
    spec_v = analyze_probe_spectrum(v_series, sim.dt * every)
    spec_w = analyze_probe_spectrum(w_series, sim.dt * every)

    char_l = preset.char_length_frac * sim.h
    strouhal = (spec_v["peak_freq"] * char_l / max(1e-9, preset.char_speed)) if preset.char_speed > 0 else 0.0

    print(
        f"fluid-smoke probe [{preset.name}] @ ({px:.2f}, {py:.2f}) | {steps} steps "
        f"(dt={sim.dt}, {elapsed:.2f}s)"
    )
    print(f"  v(t)    : {_sparkline([r['v'] for r in rows])}  (rms={spec_v['rms']:.4f})")
    print(f"  curl(t) : {_sparkline([r['vorticity'] for r in rows])}  (rms={spec_w['rms']:.4f})")
    print(f"  p(t)    : {_sparkline([r['pressure'] for r in rows])}")
    print(
        f"  Spectrum (v): peak_f={spec_v['peak_freq']:.5f} cyc/t  "
        f"T={spec_v['peak_period']:.2f}  amp={spec_v['peak_amp']:.4f}  "
        f"St=(f*L/U)={strouhal:.3f}"
    )
    if args.svg:
        export_svg(
            args.svg,
            [(sim, f"{preset.title} — Probe @ ({px:.2f}, {py:.2f})",
              f"f={spec_v['peak_freq']:.4f} St={strouhal:.3f}", (px, py))],
            cols=1,
            theme_name=args.svg_theme,
            heading=f"fluid-smoke probe — {preset.title}",
            show_vectors=True,
        )
        print(f"Saved SVG: {args.svg}")
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    """Side-by-side comparison of two scenarios, fields, advection schemes, or parameters."""
    sim_a, pa = build_simulation(
        args.preset_a,
        width=args.width,
        height=args.height,
        dt=args.dt,
        visc=args.visc,
        vorticity=args.vorticity,
        advect=args.advect,
        pressure_iters=args.pressure_iters,
    )
    sim_b, pb = build_simulation(
        args.preset_b,
        width=args.width if args.width is not None else sim_a.w,
        height=args.height if args.height is not None else sim_a.h,
        dt=args.dt_b if args.dt_b is not None else args.dt,
        visc=args.visc_b if args.visc_b is not None else args.visc,
        vorticity=args.vorticity_b if args.vorticity_b is not None else args.vorticity,
        advect=args.advect_b or args.advect,
        pressure_iters=args.pressure_iters,
    )
    steps_a = args.steps if args.steps is not None else pa.steps
    steps_b = args.steps_b if args.steps_b is not None else (args.steps if args.steps is not None else pb.steps)
    for _ in range(steps_a):
        sim_a.step()
    for _ in range(steps_b):
        sim_b.step()

    fa = args.field or pa.default_field
    fb = args.field_b or args.field or pb.default_field
    rgb_a = field_to_rgb_grid(sim_a, field=fa, cmap=pa.cmap, dye_theme=pa.dye_theme)
    rgb_b = field_to_rgb_grid(sim_b, field=fb, cmap=pb.cmap, dye_theme=pb.dye_theme)

    ma = sim_a.compute_metrics()
    mb = sim_b.compute_metrics()
    label_a = f"A: {pa.name} ({fa}, {sim_a.advect_method}, v={sim_a.vorticity})"
    label_b = f"B: {pb.name} ({fb}, {sim_b.advect_method}, v={sim_b.vorticity})"
    use_color = _use_color(args)
    la = render_grid_terminal(rgb_a, mode=args.mode, use_color=use_color)
    lb = render_grid_terminal(rgb_b, mode=args.mode, use_color=use_color)
    pad_w = sim_a.w if args.mode != "braille" else (sim_a.w + 1) // 2

    print(f"{label_a:<{pad_w}}   {label_b}")
    for xa, xb in zip(la, lb):
        print(f"{xa}   {xb}")
    print(
        f"A: KE={ma['kinetic_energy']:.5f} Z={ma['enstrophy']:.5f} max|u|={ma['max_speed']:.3f} |div|={ma['div_rms']:.1e}\n"
        f"B: KE={mb['kinetic_energy']:.5f} Z={mb['enstrophy']:.5f} max|u|={mb['max_speed']:.3f} |div|={mb['div_rms']:.1e}"
    )

    if args.ppm:
        sheet = compose_rgb_grid_sheet([rgb_a, rgb_b], cols=2, pad=3)
        pw, ph = write_ppm(args.ppm, sheet, scale=args.ppm_scale)
        print(f"Saved comparison PPM: {args.ppm} ({pw}x{ph})")
    if args.svg:
        export_svg(
            args.svg,
            [
                (sim_a, label_a, f"KE={ma['kinetic_energy']:.4f} Z={ma['enstrophy']:.4f}", pa.probe_xy),
                (sim_b, label_b, f"KE={mb['kinetic_energy']:.4f} Z={mb['enstrophy']:.4f}", pb.probe_xy),
            ],
            cols=2,
            theme_name=args.svg_theme,
            heading=f"fluid-smoke compare — {pa.name} vs {pb.name}",
            show_vectors=args.vectors,
        )
        print(f"Saved comparison SVG: {args.svg}")
    return 0


def cmd_gallery(args: argparse.Namespace) -> int:
    """Render a multi-panel contact sheet of fluid-dynamics presets."""
    names = [s.strip() for s in args.presets.split(",") if s.strip()]
    cols = max(1, min(6, args.cols))
    w = args.width or 60
    h = args.height or 38
    scale_steps = args.steps_scale

    t0 = time.perf_counter()
    sims: List[Tuple[FluidSim, FluidPreset, List[List[RGB]]]] = []
    for name in names:
        sim, preset = build_simulation(
            name, width=w, height=h, advect=args.advect,
            pressure_iters=args.pressure_iters,
        )
        n_steps = max(25, int(round(preset.steps * scale_steps)))
        for _ in range(n_steps):
            sim.step()
        f = args.field or preset.default_field
        rgb = field_to_rgb_grid(sim, field=f, cmap=preset.cmap, dye_theme=preset.dye_theme)
        sims.append((sim, preset, rgb))
    elapsed = time.perf_counter() - t0

    use_color = _use_color(args)
    print(f"fluid-smoke gallery ({len(sims)} presets @ {w}x{h}, {elapsed:.2f}s)")
    pad_w = w if args.mode != "braille" else (w + 1) // 2
    for row_start in range(0, len(sims), cols):
        chunk = sims[row_start:row_start + cols]
        hdr = "  ".join(f"{p.name} ({p.default_field})".ljust(pad_w) for _, p, _ in chunk)
        print(hdr)
        rendered = [render_grid_terminal(rgb, mode=args.mode, use_color=use_color) for _, _, rgb in chunk]
        for line_tuple in zip(*rendered):
            print("  ".join(line_tuple))
        print()

    if args.ppm:
        sheet = compose_rgb_grid_sheet([rgb for _, _, rgb in sims], cols=cols, pad=3)
        pw, ph = write_ppm(args.ppm, sheet, scale=args.ppm_scale)
        print(f"Saved gallery PPM: {args.ppm} ({pw}x{ph})")
    if args.svg:
        svg_panels = [
            (sim, f"{p.name} — {p.title}", f"bc={p.bc} step={sim.step_count}", p.probe_xy)
            for sim, p, _ in sims
        ]
        export_svg(
            args.svg,
            svg_panels,
            cols=cols,
            theme_name=args.svg_theme,
            heading="fluid-smoke — 2D Incompressible Navier-Stokes Gallery",
            show_vectors=args.vectors,
        )
        print(f"Saved gallery SVG: {args.svg}")
    return 0


def cmd_metrics(args: argparse.Namespace) -> int:
    """Stream global CFD telemetry (energy, enstrophy, divergence, CFL) as table or CSV."""
    sim, preset = build_simulation(
        args.preset,
        width=args.width,
        height=args.height,
        dt=args.dt,
        visc=args.visc,
        vorticity=args.vorticity,
        advect=args.advect,
        pressure_iters=args.pressure_iters,
    )
    steps = args.steps if args.steps is not None else preset.steps
    every = max(1, args.every)

    records: List[Dict[str, float]] = [sim.compute_metrics()]
    for s in range(1, steps + 1):
        sim.step()
        if s % every == 0 or s == steps:
            records.append(sim.compute_metrics())

    if args.csv:
        cols = ["step", "t", "kinetic_energy", "enstrophy", "max_speed", "max_vort", "div_rms", "dye_total", "cfl"]
        if "exact_ke" in records[-1]:
            cols.extend(["exact_ke", "ke_rel_err"])
        w = csv.writer(sys.stdout)
        w.writerow(cols)
        for rec in records:
            w.writerow([
                int(rec["step"]) if c == "step" else f"{rec.get(c, 0.0):.6f}"
                for c in cols
            ])
        return 0

    print(f"fluid-smoke metrics [{preset.name}] {preset.title} ({sim.w}x{sim.h}, bc={sim.bc}, {sim.advect_method})")
    hdr = f"{'STEP':>5} {'T':>6} {'KE':>10} {'ENSTROPHY':>10} {'MAX|u|':>8} {'MAX|w|':>8} {'|div|':>10} {'CFL':>6}"
    if "exact_ke" in records[-1]:
        hdr += f" {'EXACT_KE':>10} {'ERR%':>7}"
    print(hdr)
    print("-" * len(hdr))
    for rec in records:
        line = (
            f"{int(rec['step']):>5} {rec['t']:>6.2f} {rec['kinetic_energy']:>10.6f} "
            f"{rec['enstrophy']:>10.6f} {rec['max_speed']:>8.4f} {rec['max_vort']:>8.4f} "
            f"{rec['div_rms']:>10.2e} {rec['cfl']:>6.2f}"
        )
        if "exact_ke" in rec:
            line += f" {rec['exact_ke']:>10.6f} {rec['ke_rel_err']*100:>6.2f}%"
        print(line)
    return 0


# ---------------------------------------------------------------------------
# CLI Parser
# ---------------------------------------------------------------------------

def _add_sim_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--width", type=int, default=None, help="Grid width (cells)")
    p.add_argument("--height", type=int, default=None, help="Grid height (cells)")
    p.add_argument("--steps", type=int, default=None, help="Simulation steps")
    p.add_argument("--dt", type=float, default=None, help="Time step dt")
    p.add_argument("--visc", type=float, default=None, help="Kinematic viscosity nu")
    p.add_argument("--vorticity", type=float, default=None, help="Vorticity confinement strength")
    p.add_argument("--advect", choices=("maccormack", "semilag"), default="maccormack",
                   help="Advection scheme (default: maccormack 2nd-order)")
    p.add_argument("--pressure-iters", type=int, default=16, help="SOR pressure iterations per step")


def _add_render_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--field", choices=("composite", "dye", "vorticity", "speed", "pressure", "stream", "divergence"),
                   default=None, help="Fluid field to visualize")
    p.add_argument("--cmap", choices=sorted(COLORMAPS.keys()), default=None, help="Colormap")
    p.add_argument("--dye-theme", choices=sorted(DYE_THEMES.keys()), default=None, help="Paired bi-dye palette")
    p.add_argument("--mode", choices=("half", "braille", "ascii"), default="half", help="Terminal render mode")
    p.add_argument("--no-color", action="store_true", help="Disable ANSI color escapes")
    p.add_argument("--ppm", type=str, default=None, help="Export bilinear-upscaled binary P6 PPM")
    p.add_argument("--ppm-scale", type=int, default=4, help="PPM upscale factor (default: 4)")
    p.add_argument("--svg", type=str, default=None, help="Export pure-vector streamline/vorticity SVG")
    p.add_argument("--svg-theme", choices=sorted(SVG_THEMES.keys()), default="dark", help="SVG color theme")
    p.add_argument("--vectors", action="store_true", help="Overlay velocity quiver arrows in SVG")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fluid-smoke",
        description="Pure-Python 2D Stable Fluids (Incompressible Navier-Stokes) Vortex & Dye Studio",
    )
    parser.add_argument("--version", action="version", version=f"fluid-smoke {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pre = sub.add_parser("presets", help="List all 10 curated fluid-dynamics scenarios")
    p_pre.add_argument("-v", "--verbose", action="store_true", help="Show governing equations & Reynolds estimates")
    p_pre.set_defaults(func=cmd_presets)

    p_ren = sub.add_parser("render", help="Simulate and render a 2D Navier-Stokes scenario")
    p_ren.add_argument("preset", choices=PRESET_ORDER, help="Fluid scenario name")
    _add_sim_args(p_ren)
    _add_render_args(p_ren)
    p_ren.add_argument("--animate", action="store_true", help="Play live animated terminal simulation")
    p_ren.add_argument("--frames", type=int, default=80, help="Animation frame count")
    p_ren.add_argument("--fps", type=float, default=15.0, help="Animation target FPS")
    p_ren.add_argument("--step-per-frame", type=int, default=2, help="Simulation steps per animation frame")
    p_ren.add_argument("--warmup", type=int, default=0, help="Warmup steps before animation starts")
    p_ren.add_argument("--json", action="store_true", help="Emit structured JSON summary")
    p_ren.set_defaults(func=cmd_render)

    p_fld = sub.add_parser("fields", help="2x2 technical CFD breakdown (dye, vorticity, speed, pressure)")
    p_fld.add_argument("preset", choices=PRESET_ORDER, help="Fluid scenario name")
    _add_sim_args(p_fld)
    p_fld.add_argument("--mode", choices=("half", "braille", "ascii"), default="half")
    p_fld.add_argument("--no-color", action="store_true")
    p_fld.add_argument("--ppm", type=str, default=None)
    p_fld.add_argument("--ppm-scale", type=int, default=4)
    p_fld.add_argument("--svg", type=str, default=None)
    p_fld.add_argument("--svg-theme", choices=sorted(SVG_THEMES.keys()), default="dark")
    p_fld.set_defaults(func=cmd_fields)

    p_prb = sub.add_parser("probe", help="Record virtual wake anemometer time-series & FFT Strouhal spectrum")
    p_prb.add_argument("preset", choices=PRESET_ORDER, help="Fluid scenario name")
    _add_sim_args(p_prb)
    p_prb.add_argument("--at", type=str, default=None, help="Normalized probe position 'x,y' in [0..1]^2")
    p_prb.add_argument("--every", type=int, default=1, help="Sampling stride (steps)")
    p_prb.add_argument("--csv", action="store_true", help="Emit CSV stream for braille-scope / sonify")
    p_prb.add_argument("--svg", type=str, default=None, help="Export flow plate with probe marker")
    p_prb.add_argument("--svg-theme", choices=sorted(SVG_THEMES.keys()), default="dark")
    p_prb.set_defaults(func=cmd_probe)

    p_cmp = sub.add_parser("compare", help="Compare two presets, fields, or solver parameters side-by-side")
    p_cmp.add_argument("preset_a", choices=PRESET_ORDER)
    p_cmp.add_argument("preset_b", choices=PRESET_ORDER)
    _add_sim_args(p_cmp)
    _add_render_args(p_cmp)
    p_cmp.add_argument("--steps-b", type=int, default=None)
    p_cmp.add_argument("--dt-b", type=float, default=None)
    p_cmp.add_argument("--visc-b", type=float, default=None)
    p_cmp.add_argument("--vorticity-b", type=float, default=None)
    p_cmp.add_argument("--advect-b", choices=("maccormack", "semilag"), default=None)
    p_cmp.add_argument("--field-b", choices=("composite", "dye", "vorticity", "speed", "pressure", "stream", "divergence"),
                       default=None)
    p_cmp.set_defaults(func=cmd_compare)

    p_gal = sub.add_parser("gallery", help="Render a multi-panel contact sheet of presets")
    p_gal.add_argument("presets", nargs="?", default="karman,kelvin,plume,jets,dipole,merger,cavity,venturi,rayleigh,taylor-green",
                       help="Comma-separated preset names")
    p_gal.add_argument("--cols", type=int, default=5, help="Columns in contact sheet (1..6)")
    p_gal.add_argument("--width", type=int, default=52)
    p_gal.add_argument("--height", type=int, default=32)
    p_gal.add_argument("--steps-scale", type=float, default=0.72, help="Step-count multiplier for fast gallery previews")
    p_gal.add_argument("--advect", choices=("maccormack", "semilag"), default="maccormack")
    p_gal.add_argument("--pressure-iters", type=int, default=14)
    p_gal.add_argument("--field", choices=("composite", "dye", "vorticity", "speed", "pressure", "stream", "divergence"),
                       default=None)
    p_gal.add_argument("--mode", choices=("half", "braille", "ascii"), default="half")
    p_gal.add_argument("--no-color", action="store_true")
    p_gal.add_argument("--ppm", type=str, default=None)
    p_gal.add_argument("--ppm-scale", type=int, default=3)
    p_gal.add_argument("--svg", type=str, default=None)
    p_gal.add_argument("--svg-theme", choices=sorted(SVG_THEMES.keys()), default="dark")
    p_gal.add_argument("--vectors", action="store_true")
    p_gal.set_defaults(func=cmd_gallery)

    p_met = sub.add_parser("metrics", help="Print or stream CFD energy, enstrophy & divergence telemetry")
    p_met.add_argument("preset", choices=PRESET_ORDER)
    _add_sim_args(p_met)
    p_met.add_argument("--every", type=int, default=5, help="Telemetry sampling interval")
    p_met.add_argument("--csv", action="store_true", help="Emit CSV for braille-scope / sonify")
    p_met.set_defaults(func=cmd_metrics)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
