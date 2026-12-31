#!/usr/bin/env python3
"""wave-tank — Pure-Python 2D FDTD Shallow-Water & Acoustic Ripple Tank Simulator.

Simulates the 2D damped variable-medium wave equation via second-order leapfrog
Finite-Difference Time-Domain (FDTD) integration with an isotropic 9-point
Laplacian (0.02% directional anisotropy at 8 cells/wavelength) and Mur 1st-order
Absorbing Boundary Conditions paired with a quadratic sponge rim:

    d^2u/dt^2 + gamma(x,y) * du/dt = c(x,y)^2 * Lap(u) + S(x,y,t)

Features 10 curated wave-physics scenarios (Young's double-slit interference,
single-slit & 4-slit grating diffraction, biconvex refractive Snell lens,
parabolic acoustic mirror, elliptical whispering gallery, subsonic Doppler
shift, supersonic Mach shock cone, acoustic beats, and resonant standing-wave
cavities), 24-bit ANSI half-block live animation, time-averaged intensity maps,
1D fringe profile analysis vs analytical wave optics, virtual hydrophone probes
with Hann-windowed spectral analysis, direct stereo .wav audio synthesis,
binary P6 PPM & vector SVG plate exports, and --csv telemetry streaming into
braille-scope and sonify.

Zero external dependencies: pure Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import html as html_lib
import math
import os
import struct
import sys
import time
import wave
from typing import Callable, Dict, List, Optional, Sequence, Tuple

__version__ = "1.0.0"

# =============================================================================
# Presets — 10 Curated Acoustic & Optical Ripple-Tank Scenarios
# =============================================================================


@dataclasses.dataclass(frozen=True)
class TankPreset:
    name: str
    title: str
    category: str
    bc: str               # "open", "reflect", "periodic"
    wavelength: float     # carrier wavelength in grid cells (at c0=1.0)
    default_steps: int    # recommended simulation steps to reach steady pattern
    default_field: str    # "wave", "intensity", "energy"
    colormap: str         # default colormap for wave or intensity
    mach: float           # source speed / c0 (0 for stationary)
    lens_index: float     # refractive index n = c0/c inside refractive medium
    description: str
    physics_note: str


PRESETS: Dict[str, TankPreset] = {
    "double-slit": TankPreset(
        name="double-slit",
        title="Young's Double-Slit Interference",
        category="diffraction",
        bc="open",
        wavelength=7.5,
        default_steps=260,
        default_field="wave",
        colormap="ocean",
        mach=0.0,
        lens_index=1.0,
        description="Plane wave illuminating two narrow slits — hyperbolic nodal lines & interference fringes",
        physics_note="Constructive fringes at |r1 - r2| = m * lambda; small-angle spacing dy ~ lambda * L / d",
    ),
    "single-slit": TankPreset(
        name="single-slit",
        title="Single-Slit Fraunhofer Diffraction",
        category="diffraction",
        bc="open",
        wavelength=7.0,
        default_steps=240,
        default_field="wave",
        colormap="ocean",
        mach=0.0,
        lens_index=1.0,
        description="Plane wave spreading through a single aperture into a central lobe and side minima",
        physics_note="First diffraction minima near sin(theta) = +/- lambda / a",
    ),
    "grating": TankPreset(
        name="grating",
        title="4-Slit Diffraction Grating",
        category="diffraction",
        bc="open",
        wavelength=6.2,
        default_steps=280,
        default_field="intensity",
        colormap="thermal",
        mach=0.0,
        lens_index=1.0,
        description="Four periodic slits sharpening interference fringes into narrow principal maxima",
        physics_note="Principal maxima at d * sin(theta) = m * lambda; peak sharpness scales with N^2",
    ),
    "lens": TankPreset(
        name="lens",
        title="Biconvex Refractive Lens (Snell's Law)",
        category="refraction",
        bc="open",
        wavelength=8.0,
        default_steps=260,
        default_field="intensity",
        colormap="plasma",
        mach=0.0,
        lens_index=1.65,
        description="Slow refractive medium (n=1.65) bends flat wavefronts into a glowing caustic focus",
        physics_note="Snell's law n1*sin(t1)=n2*sin(t2); thin-lens focus 1/f ~ (n-1)*(2/R)",
    ),
    "parabola": TankPreset(
        name="parabola",
        title="Parabolic Acoustic Reflector",
        category="reflection",
        bc="open",
        wavelength=7.5,
        default_steps=280,
        default_field="intensity",
        colormap="thermal",
        mach=0.0,
        lens_index=1.0,
        description="Incoming plane wave reflects off a parabolic dish and concentrates on its geometric focus",
        physics_note="Every axial ray travels equal path length to focus (x_v - p, y_c) for x = x_v - (y-y_c)^2/(4p)",
    ),
    "whisper": TankPreset(
        name="whisper",
        title="Elliptical Whispering Gallery",
        category="reflection",
        bc="reflect",
        wavelength=7.5,
        default_steps=260,
        default_field="intensity",
        colormap="plasma",
        mach=0.0,
        lens_index=1.0,
        description="Waves emitted from focus F1 bounce around an elliptical chamber and refocus sharply at F2",
        physics_note="Constant focal sum r1 + r2 = 2a ensures every wall reflection arrives in phase at F2",
    ),
    "doppler": TankPreset(
        name="doppler",
        title="Subsonic Doppler Moving Source (M=0.45)",
        category="doppler",
        bc="open",
        wavelength=10.0,
        default_steps=230,
        default_field="wave",
        colormap="seismic",
        mach=0.45,
        lens_index=1.0,
        description="Oscillating source gliding right at 0.45*c0 compresses crests ahead and stretches them behind",
        physics_note="Observed frequencies f_front = f0/(1 - M) and f_rear = f0/(1 + M)",
    ),
    "mach": TankPreset(
        name="mach",
        title="Supersonic Mach Shock Cone (M=1.35)",
        category="doppler",
        bc="open",
        wavelength=8.0,
        default_steps=115,
        default_field="wave",
        colormap="seismic",
        mach=1.35,
        lens_index=1.0,
        description="Source outrunning its own waves at 1.35*c0 carves a razor-sharp V-shaped Mach shock cone",
        physics_note="Mach cone half-angle obeys sin(alpha) = 1 / M (47.8 deg at M=1.35)",
    ),
    "beats": TankPreset(
        name="beats",
        title="Twin Detuned Oscillators (Acoustic Beats)",
        category="interference",
        bc="open",
        wavelength=8.0,
        default_steps=280,
        default_field="wave",
        colormap="ocean",
        mach=0.0,
        lens_index=1.0,
        description="Two nearby sources detuned by 12% produce drifting interference hyperbolas and beat pulses",
        physics_note="Superposition modulates envelope at f_beat = |f1 - f2| while interference fringes drift",
    ),
    "cavity": TankPreset(
        name="cavity",
        title="Resonant Standing-Wave Room (Chladni Modes)",
        category="resonance",
        bc="reflect",
        wavelength=12.0,
        default_steps=320,
        default_field="wave",
        colormap="seismic",
        mach=0.0,
        lens_index=1.0,
        description="Closed reflective rectangular cavity excited into crisp standing-wave acoustic eigenmodes",
        physics_note="Rectangular eigenfrequencies f_{m,n} = (c0/2) * sqrt((m/Lx)^2 + (n/Ly)^2)",
    ),
}

# =============================================================================
# Colormaps (24-bit RGB stops for signed diverging waves & unsigned intensity)
# =============================================================================

RGB = Tuple[int, int, int]

COLORMAPS: Dict[str, List[Tuple[float, RGB]]] = {
    # Diverging signed wave colormaps (0.0 = trough, 0.5 = zero, 1.0 = crest)
    "ocean": [
        (0.00, (8, 22, 64)),
        (0.22, (16, 78, 148)),
        (0.42, (24, 130, 178)),
        (0.50, (14, 28, 42)),
        (0.58, (32, 168, 172)),
        (0.78, (116, 224, 218)),
        (1.00, (242, 252, 255)),
    ],
    "seismic": [
        (0.00, (12, 34, 118)),
        (0.25, (44, 110, 214)),
        (0.46, (176, 206, 238)),
        (0.50, (18, 22, 30)),
        (0.54, (238, 186, 164)),
        (0.75, (226, 86, 56)),
        (1.00, (255, 234, 176)),
    ],
    "mint": [
        (0.00, (48, 16, 88)),
        (0.25, (116, 48, 168)),
        (0.46, (168, 132, 204)),
        (0.50, (16, 22, 28)),
        (0.54, (110, 208, 176)),
        (0.75, (52, 226, 152)),
        (1.00, (232, 255, 238)),
    ],
    # Sequential intensity / energy colormaps (0.0 = dark node, 1.0 = bright focus)
    "thermal": [
        (0.00, (8, 10, 18)),
        (0.20, (48, 16, 68)),
        (0.45, (148, 34, 72)),
        (0.70, (234, 114, 34)),
        (0.88, (252, 206, 64)),
        (1.00, (255, 252, 228)),
    ],
    "plasma": [
        (0.00, (10, 10, 26)),
        (0.22, (58, 18, 128)),
        (0.48, (156, 38, 152)),
        (0.72, (234, 96, 98)),
        (0.90, (252, 192, 68)),
        (1.00, (252, 252, 196)),
    ],
    "ice": [
        (0.00, (8, 14, 24)),
        (0.25, (18, 56, 98)),
        (0.55, (42, 142, 188)),
        (0.80, (132, 222, 236)),
        (1.00, (244, 252, 255)),
    ],
}

WALL_COLOR: RGB = (126, 134, 148)
WALL_HIGHLIGHT: RGB = (164, 172, 186)
LENS_EDGE_COLOR: RGB = (92, 214, 236)
PROBE_COLORS: List[RGB] = [
    (255, 214, 68),   # Probe A: warm gold
    (102, 246, 156),  # Probe B: mint green
    (255, 118, 168),  # Probe C: coral pink
    (112, 206, 255),  # Probe D: sky blue
]
SOURCE_COLOR: RGB = (255, 108, 92)


def sample_colormap(name: str, t: float) -> RGB:
    """Interpolate a 24-bit RGB color from a named colormap for t in [0, 1]."""
    stops = COLORMAPS.get(name, COLORMAPS["ocean"])
    if t <= 0.0:
        return stops[0][1]
    if t >= 1.0:
        return stops[-1][1]
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        if t0 <= t <= t1:
            u = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
            return (
                int(c0[0] + (c1[0] - c0[0]) * u + 0.5),
                int(c0[1] + (c1[1] - c0[1]) * u + 0.5),
                int(c0[2] + (c1[2] - c0[2]) * u + 0.5),
            )
    return stops[-1][1]


def blend_rgb(a: RGB, b: RGB, alpha: float) -> RGB:
    inv = 1.0 - alpha
    return (
        int(a[0] * inv + b[0] * alpha + 0.5),
        int(a[1] * inv + b[1] * alpha + 0.5),
        int(a[2] * inv + b[2] * alpha + 0.5),
    )


def ansi_fg(rgb: RGB) -> str:
    return f"\x1b[38;2;{rgb[0]};{rgb[1]};{rgb[2]}m"


def ansi_bg(rgb: RGB) -> str:
    return f"\x1b[48;2;{rgb[0]};{rgb[1]};{rgb[2]}m"


ANSI_RESET = "\x1b[0m"
ANSI_BOLD = "\x1b[1m"
ANSI_DIM = "\x1b[2m"

# =============================================================================
# Sources, Probes & Scenario Metadata
# =============================================================================


@dataclasses.dataclass
class WaveSource:
    kind: str              # "point", "plane_x", "pulse", "moving"
    x: float               # center x (0..W-1)
    y: float               # center y (0..H-1)
    freq: float            # cycles per unit time (c0 / wavelength)
    amp: float = 1.0
    phase: float = 0.0
    vx: float = 0.0        # velocity for moving source (cells / unit time)
    vy: float = 0.0
    y_min: int = 0         # vertical span for plane_x
    y_max: int = 0
    t_stop: float = 1e9    # stop time (for pulses / tone bursts)
    sigma: float = 1.0     # spatial Gaussian width
    label: str = "S"


@dataclasses.dataclass
class HydrophoneProbe:
    label: str
    x: int
    y: int
    role: str = ""
    samples: List[float] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class ScenarioInfo:
    preset: str
    title: str
    bc: str
    wavelength: float
    c0: float
    dt: float
    dx: float
    mach: float
    lens_index: float
    screen_x: Optional[int] = None
    slit_x: Optional[int] = None
    slit_ys: List[float] = dataclasses.field(default_factory=list)
    slit_width: float = 0.0
    focus: Optional[Tuple[float, float]] = None
    focus2: Optional[Tuple[float, float]] = None
    lens_bounds: Optional[Tuple[float, float, float, float, float]] = None  # cx, cy, r_curv, half_h, half_t
    notes: Dict[str, float] = dataclasses.field(default_factory=dict)


# =============================================================================
# Analytical Wave-Physics Formulas (for Quantitative Verification & Overlays)
# =============================================================================


def young_fringe_positions(
    wavelength: float,
    slit_ys: Sequence[float],
    screen_dist: float,
    height: int,
    max_order: int = 5,
) -> List[Tuple[int, float]]:
    """Exact hyperbolic path-length-difference constructive fringe y-positions.

    For two slits at y1, y2 separated by d and screen at distance L:
        sqrt(L^2 + (y - y1)^2) - sqrt(L^2 + (y - y2)^2) = m * lambda
    Returns sorted list of (order m, y_coord) inside [2, height - 3].
    """
    if len(slit_ys) < 2 or screen_dist <= 0 or wavelength <= 0:
        return []
    y1, y2 = slit_ys[0], slit_ys[-1]
    if len(slit_ys) > 2:
        # Use adjacent slit spacing for multi-slit grating
        y1, y2 = slit_ys[0], slit_ys[1]
    d = abs(y2 - y1)
    y_mid = 0.5 * (slit_ys[0] + slit_ys[-1])
    results: List[Tuple[int, float]] = []
    for m in range(-max_order, max_order + 1):
        delta = m * wavelength
        if abs(delta) >= d * 0.98:
            continue
        # Exact solution of hyperbola for symmetric slits around y_mid:
        # (y - y_mid)^2 / (delta/2)^2 - L^2 / ((d/2)^2 - (delta/2)^2) = 1
        a2 = (0.5 * delta) ** 2
        b2 = (0.5 * d) ** 2 - a2
        if b2 <= 1e-9:
            continue
        dy = math.sqrt(a2 * (1.0 + (screen_dist * screen_dist) / b2))
        y_pos = y_mid + (dy if m >= 0 else -dy)
        if 2.0 <= y_pos <= height - 3.0:
            results.append((m, y_pos))
    return results


def doppler_frequencies(f0: float, mach: float) -> Tuple[Optional[float], float]:
    """Analytical Doppler frequencies (f_approach, f_recede) for Mach number M."""
    f_recede = f0 / (1.0 + abs(mach))
    if abs(mach) < 1.0:
        f_approach: Optional[float] = f0 / (1.0 - abs(mach))
    else:
        f_approach = None
    return f_approach, f_recede


def mach_half_angle_deg(mach: float) -> Optional[float]:
    """Supersonic Mach cone half-angle alpha = arcsin(1 / M) in degrees."""
    if mach <= 1.0:
        return None
    return math.degrees(math.asin(1.0 / mach))


def cavity_eigenmodes(
    c0: float, lx: float, ly: float, max_m: int = 5, max_n: int = 5
) -> List[Tuple[int, int, float]]:
    """Analytical 2D rectangular Dirichlet cavity eigenfrequencies f_{m,n}."""
    modes: List[Tuple[int, int, float]] = []
    if lx <= 0 or ly <= 0:
        return modes
    for m in range(1, max_m + 1):
        for n in range(1, max_n + 1):
            f = 0.5 * c0 * math.hypot(m / lx, n / ly)
            modes.append((m, n, f))
    modes.sort(key=lambda item: item[2])
    return modes


def thin_lens_focal_length(n_lens: float, r_curv: float) -> float:
    """Lensmaker's thin-lens focal length for symmetric biconvex lens."""
    if n_lens <= 1.0001 or r_curv <= 0:
        return float("inf")
    return r_curv / (2.0 * (n_lens - 1.0))


def discrete_spectrum(
    samples: Sequence[float], dt: float, n_bins: int = 128
) -> Tuple[List[float], List[float], float, float]:
    """Hann-windowed DFT magnitude spectrum with parabolic peak interpolation.

    Returns (freqs, mags, peak_freq, peak_mag) over [0, f_nyquist * 0.5].
    """
    n = len(samples)
    if n < 8 or dt <= 0:
        return [], [], 0.0, 0.0
    mean = sum(samples) / n
    windowed = [
        (samples[i] - mean) * (0.5 - 0.5 * math.cos(2.0 * math.pi * i / (n - 1)))
        for i in range(n)
    ]
    # Limit frequency grid up to 0.35 / dt (well above all FDTD wave frequencies)
    f_max = 0.35 / dt
    freqs: List[float] = []
    mags: List[float] = []
    inv_n = 2.0 / n
    two_pi_dt = 2.0 * math.pi * dt
    for b in range(1, n_bins + 1):
        f = f_max * b / n_bins
        w = two_pi_dt * f
        re = 0.0
        im = 0.0
        for i, x in enumerate(windowed):
            ang = w * i
            re += x * math.cos(ang)
            im -= x * math.sin(ang)
        mag = math.hypot(re, im) * inv_n
        freqs.append(f)
        mags.append(mag)
    if not mags:
        return freqs, mags, 0.0, 0.0
    peak_i = max(range(len(mags)), key=lambda i: mags[i])
    peak_f = freqs[peak_i]
    peak_m = mags[peak_i]
    # Parabolic peak refinement when interior bin
    if 0 < peak_i < len(mags) - 1:
        y0, y1, y2 = mags[peak_i - 1], mags[peak_i], mags[peak_i + 1]
        denom = y0 - 2.0 * y1 + y2
        if abs(denom) > 1e-12:
            delta = 0.5 * (y0 - y2) / denom
            if abs(delta) < 1.0:
                df = freqs[1] - freqs[0]
                peak_f = freqs[peak_i] + delta * df
    return freqs, mags, peak_f, peak_m


# =============================================================================
# 2D Variable-Medium FDTD Wave Tank Engine
# =============================================================================


class WaveTankSim:
    """Fast pure-Python 2D FDTD ripple-tank simulator with ghost-padded arrays."""

    def __init__(
        self,
        width: int = 96,
        height: int = 64,
        bc: str = "open",
        stencil: str = "9pt",
        c0: float = 1.0,
        dt: float = 0.5,
        dx: float = 1.0,
        damping: float = 0.0,
        sponge_width: int = 6,
        sponge_gamma: float = 0.36,
    ) -> None:
        self.width = max(24, int(width))
        self.height = max(20, int(height))
        self.bc = bc
        self.stencil = stencil
        self.c0 = float(c0)
        self.dt = float(dt)
        self.dx = float(dx)
        self.damping = max(0.0, float(damping))
        self.sponge_width = max(0, int(sponge_width)) if bc == "open" else 0
        self.sponge_gamma = float(sponge_gamma)

        # Ghost-padded grid: active cells are r in [1..H], c in [1..W]
        self.stride = self.width + 2
        self.total_cells = (self.width + 2) * (self.height + 2)

        self.u_prev: List[float] = [0.0] * self.total_cells
        self.u_cur: List[float] = [0.0] * self.total_cells
        self.u_next: List[float] = [0.0] * self.total_cells

        # Physical property fields (active interior indexed via idx(x, y))
        self.wall: List[int] = [0] * self.total_cells        # 1 = rigid solid wall
        self.n_index: List[float] = [1.0] * self.total_cells  # refractive index n >= 1
        self.gamma: List[float] = [0.0] * self.total_cells    # damping coefficient

        # Precomputed branchless leapfrog coefficients
        self.c_cur: List[float] = [0.0] * self.total_cells
        self.c_prev: List[float] = [0.0] * self.total_cells
        self.c_lap: List[float] = [0.0] * self.total_cells
        self.mur_coeff: float = 0.0

        # Time-averaged intensity accumulator <u^2>
        self.intensity_acc: List[float] = [0.0] * self.total_cells
        self.intensity_count: int = 0
        self.intensity_start_step: int = 0

        self.sources: List[WaveSource] = []
        self.probes: List[HydrophoneProbe] = []
        self.info: Optional[ScenarioInfo] = None

        self.step_count: int = 0
        self.time: float = 0.0
        self._rebuild_coefficients()

    def idx(self, x: int, y: int) -> int:
        """Convert active coordinates (0 <= x < W, 0 <= y < H) to ghost-padded index."""
        return (y + 1) * self.stride + (x + 1)

    def set_wall(self, x: int, y: int, is_wall: int = 1) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            self.wall[self.idx(x, y)] = 1 if is_wall else 0

    def set_refractive_index(self, x: int, y: int, n: float) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            self.n_index[self.idx(x, y)] = max(1.0, float(n))

    def cfl_max(self) -> float:
        """Maximum Courant number r = c_max * dt / dx across fluid cells."""
        return (self.c0 * self.dt) / self.dx

    def cfl_limit(self) -> float:
        """Analytical 2D CFL stability limit for the active stencil."""
        return math.sqrt(3.0) / 2.0 if self.stencil == "9pt" else 1.0 / math.sqrt(2.0)

    def _rebuild_coefficients(self) -> None:
        """Precompute branchless leapfrog update coefficients & sponge rim."""
        W = self.width
        H = self.height
        stride = self.stride
        dt = self.dt
        dx = self.dx
        c0 = self.c0
        sw = self.sponge_width
        sg = self.sponge_gamma
        base_g = self.damping

        r0 = c0 * dt / dx
        self.mur_coeff = (r0 - 1.0) / (r0 + 1.0)

        for y in range(H):
            row = (y + 1) * stride
            dy_edge = min(y, H - 1 - y)
            for x in range(W):
                i = row + x + 1
                if self.wall[i]:
                    self.gamma[i] = 0.0
                    self.c_cur[i] = 0.0
                    self.c_prev[i] = 0.0
                    self.c_lap[i] = 0.0
                    continue
                g = base_g
                if sw > 0:
                    dx_edge = min(x, W - 1 - x)
                    dist = dx_edge if dx_edge < dy_edge else dy_edge
                    if dist < sw:
                        frac = (sw - dist) / float(sw)
                        g += sg * frac * frac
                self.gamma[i] = g
                d = 0.5 * g * dt
                inv = 1.0 / (1.0 + d)
                c_local = c0 / self.n_index[i]
                r_local = c_local * dt / dx
                self.c_cur[i] = 2.0 * inv
                self.c_prev[i] = (1.0 - d) * inv
                self.c_lap[i] = (r_local * r_local) * inv

        # Ensure ghost border stays zeroed for non-periodic BCs
        for i in range(self.total_cells):
            y_pad = i // stride
            x_pad = i % stride
            if y_pad == 0 or y_pad == H + 1 or x_pad == 0 or x_pad == W + 1:
                self.c_cur[i] = 0.0
                self.c_prev[i] = 0.0
                self.c_lap[i] = 0.0

    def finalize_setup(self, intensity_start_step: int = 0) -> None:
        """Finalize precomputed coefficients after building walls and lenses."""
        self.intensity_start_step = max(0, int(intensity_start_step))
        self._rebuild_coefficients()

    def inject_gaussian_pulse(
        self, cx: float, cy: float, amp: float = 1.5, sigma: float = 2.2
    ) -> None:
        """Seed a smooth initial displacement Gaussian pulse at t=0 (zero velocity)."""
        rad = max(2, int(math.ceil(3.5 * sigma)))
        inv2s2 = 1.0 / (2.0 * sigma * sigma)
        x0 = max(0, int(cx) - rad)
        x1 = min(self.width - 1, int(cx) + rad)
        y0 = max(0, int(cy) - rad)
        y1 = min(self.height - 1, int(cy) + rad)
        for y in range(y0, y1 + 1):
            dy2 = (y - cy) ** 2
            for x in range(x0, x1 + 1):
                i = self.idx(x, y)
                if self.wall[i]:
                    continue
                val = amp * math.exp(-((x - cx) ** 2 + dy2) * inv2s2)
                self.u_cur[i] += val
                self.u_prev[i] += val

    def _sync_periodic_ghosts(self, u: List[float]) -> None:
        W = self.width
        H = self.height
        s = self.stride
        # Copy top/bottom rows
        top_src = H * s
        bot_dst = (H + 1) * s
        for x in range(1, W + 1):
            u[x] = u[top_src + x]
            u[bot_dst + x] = u[s + x]
        # Copy left/right columns (including corners)
        for y in range(0, H + 2):
            row = y * s
            u[row] = u[row + W]
            u[row + W + 1] = u[row + 1]

    def _apply_sources(self, u_target: List[float]) -> None:
        t = self.time
        W = self.width
        H = self.height
        ramp = min(1.0, (self.step_count + 1) / 14.0)
        dt2 = self.dt * self.dt
        for src in self.sources:
            if t > src.t_stop:
                continue
            if src.kind == "plane_x":
                val = src.amp * ramp * math.sin(2.0 * math.pi * src.freq * t + src.phase) * dt2
                xi = int(round(src.x))
                if not (1 <= xi < W - 1):
                    continue
                y0 = max(1, src.y_min)
                y1 = min(H - 2, src.y_max)
                taper = 4.0
                for y in range(y0, y1 + 1):
                    edge = min(y - y0, y1 - y)
                    w = 1.0 if edge >= taper else 0.5 * (1.0 - math.cos(math.pi * (edge + 0.5) / taper))
                    i = self.idx(xi, y)
                    if not self.wall[i]:
                        u_target[i] += val * w
            elif src.kind == "point":
                val = src.amp * ramp * math.sin(2.0 * math.pi * src.freq * t + src.phase) * dt2
                self._deposit_gaussian(u_target, src.x, src.y, val, src.sigma)
            elif src.kind == "pulse":
                # Smooth Ricker-like / Hann-windowed tone burst
                env = math.sin(math.pi * min(1.0, t / max(src.t_stop, 1e-6))) ** 2
                val = src.amp * env * math.sin(2.0 * math.pi * src.freq * t + src.phase) * dt2
                self._deposit_gaussian(u_target, src.x, src.y, val, src.sigma)
            elif src.kind == "moving":
                sx = src.x + src.vx * t
                sy = src.y + src.vy * t
                if 2.0 <= sx <= W - 3.0 and 2.0 <= sy <= H - 3.0:
                    val = src.amp * ramp * math.sin(2.0 * math.pi * src.freq * t + src.phase) * dt2
                    self._deposit_gaussian(u_target, sx, sy, val, src.sigma)

    def _deposit_gaussian(
        self, u_target: List[float], cx: float, cy: float, val: float, sigma: float
    ) -> None:
        rad = max(1, int(math.ceil(2.2 * sigma)))
        inv2s2 = 1.0 / (2.0 * sigma * sigma)
        ix = int(round(cx))
        iy = int(round(cy))
        x0 = max(1, ix - rad)
        x1 = min(self.width - 2, ix + rad)
        y0 = max(1, iy - rad)
        y1 = min(self.height - 2, iy + rad)
        weights: List[Tuple[int, float]] = []
        wsum = 0.0
        for y in range(y0, y1 + 1):
            dy2 = (y - cy) ** 2
            for x in range(x0, x1 + 1):
                i = self.idx(x, y)
                if self.wall[i]:
                    continue
                w = math.exp(-((x - cx) ** 2 + dy2) * inv2s2)
                weights.append((i, w))
                wsum += w
        if wsum > 1e-12:
            scale = val / wsum
            for i, w in weights:
                u_target[i] += scale * w

    def step(self, steps: int = 1) -> None:
        """Advance the 2D FDTD wave field by `steps` iterations."""
        W = self.width
        H = self.height
        s = self.stride
        c_cur = self.c_cur
        c_prev = self.c_prev
        c_lap = self.c_lap
        use_9pt = self.stencil == "9pt"
        is_open = self.bc == "open"
        is_periodic = self.bc == "periodic"
        mur = self.mur_coeff

        for _ in range(steps):
            u_cur = self.u_cur
            u_prev = self.u_prev
            u_next = self.u_next

            if is_periodic:
                self._sync_periodic_ghosts(u_cur)

            if use_9pt:
                # 9-point isotropic Laplacian:
                # L9(u) = (2/3)*axial + (1/6)*diagonal - (10/3)*center
                w_ax = 2.0 / 3.0
                w_dg = 1.0 / 6.0
                w_c = 10.0 / 3.0
                for r in range(1, H + 1):
                    row = r * s
                    up = row - s
                    dn = row + s
                    for c in range(1, W + 1):
                        i = row + c
                        uc = u_cur[i]
                        lap = (
                            w_ax * (u_cur[i - 1] + u_cur[i + 1] + u_cur[up + c] + u_cur[dn + c])
                            + w_dg * (
                                u_cur[up + c - 1]
                                + u_cur[up + c + 1]
                                + u_cur[dn + c - 1]
                                + u_cur[dn + c + 1]
                            )
                            - w_c * uc
                        )
                        u_next[i] = c_cur[i] * uc - c_prev[i] * u_prev[i] + c_lap[i] * lap
            else:
                for r in range(1, H + 1):
                    row = r * s
                    up = row - s
                    dn = row + s
                    for c in range(1, W + 1):
                        i = row + c
                        uc = u_cur[i]
                        lap = (
                            u_cur[i - 1] + u_cur[i + 1] + u_cur[up + c] + u_cur[dn + c]
                            - 4.0 * uc
                        )
                        u_next[i] = c_cur[i] * uc - c_prev[i] * u_prev[i] + c_lap[i] * lap

            # Apply Mur 1st-order Absorbing Boundary Condition on the outer active ring
            if is_open:
                wall = self.wall
                # Left & right edges (c = 1 and c = W)
                for r in range(1, H + 1):
                    row = r * s
                    il = row + 1
                    if not wall[il]:
                        u_next[il] = u_cur[il + 1] + mur * (u_next[il + 1] - u_cur[il])
                    ir = row + W
                    if not wall[ir]:
                        u_next[ir] = u_cur[ir - 1] + mur * (u_next[ir - 1] - u_cur[ir])
                # Top & bottom edges (r = 1 and r = H)
                top_row = s
                top_in = 2 * s
                bot_row = H * s
                bot_in = (H - 1) * s
                for c in range(1, W + 1):
                    it = top_row + c
                    if not wall[it]:
                        u_next[it] = u_cur[top_in + c] + mur * (u_next[top_in + c] - u_cur[it])
                    ib = bot_row + c
                    if not wall[ib]:
                        u_next[ib] = u_cur[bot_in + c] + mur * (u_next[bot_in + c] - u_cur[ib])

            # Inject soft acoustic/ripple sources
            self._apply_sources(u_next)

            # Rotate buffers (zero allocation)
            self.u_prev, self.u_cur, self.u_next = u_cur, u_next, u_prev
            self.step_count += 1
            self.time = self.step_count * self.dt

            # Record hydrophone probe samples
            cur = self.u_cur
            for p in self.probes:
                p.samples.append(cur[self.idx(p.x, p.y)])

            # Accumulate steady-state time-averaged intensity <u^2>
            if self.step_count >= self.intensity_start_step:
                acc = self.intensity_acc
                for r in range(1, H + 1):
                    row = r * s
                    for c in range(1, W + 1):
                        i = row + c
                        v = cur[i]
                        acc[i] += v * v
                self.intensity_count += 1

    def compute_energy(self) -> Tuple[float, float, float]:
        """Compute instantaneous (kinetic, potential, total) discrete wave energy.

        Uses exact leapfrog symplectic energy form:
            K = 0.5 * sum(((u_cur - u_prev)/dt)^2)
            V = 0.5 * sum(c^2 * (-u_cur * Lap(u_prev)))
        which is conserved to machine precision (~1e-13) for undamped closed tanks!
        """
        W = self.width
        H = self.height
        s = self.stride
        u_cur = self.u_cur
        u_prev = self.u_prev
        wall = self.wall
        n_index = self.n_index
        inv_dt2 = 1.0 / (self.dt * self.dt)
        inv_dx2 = 1.0 / (self.dx * self.dx)
        c0_sq = self.c0 * self.c0
        use_9pt = self.stencil == "9pt"

        if self.bc == "periodic":
            self._sync_periodic_ghosts(u_prev)

        ke = 0.0
        pe = 0.0
        w_ax = 2.0 / 3.0
        w_dg = 1.0 / 6.0
        w_c = 10.0 / 3.0

        for r in range(1, H + 1):
            row = r * s
            up = row - s
            dn = row + s
            for c in range(1, W + 1):
                i = row + c
                if wall[i]:
                    continue
                du = u_cur[i] - u_prev[i]
                ke += du * du
                if use_9pt:
                    lap_p = (
                        w_ax * (u_prev[i - 1] + u_prev[i + 1] + u_prev[up + c] + u_prev[dn + c])
                        + w_dg * (
                            u_prev[up + c - 1]
                            + u_prev[up + c + 1]
                            + u_prev[dn + c - 1]
                            + u_prev[dn + c + 1]
                        )
                        - w_c * u_prev[i]
                    )
                else:
                    lap_p = (
                        u_prev[i - 1] + u_prev[i + 1] + u_prev[up + c] + u_prev[dn + c]
                        - 4.0 * u_prev[i]
                    )
                c_sq = c0_sq / (n_index[i] * n_index[i])
                pe += -c_sq * u_cur[i] * lap_p * inv_dx2

        ke *= 0.5 * inv_dt2
        pe *= 0.5
        return ke, pe, ke + pe

    def extract_field_grid(self, field: str = "wave") -> List[List[float]]:
        """Extract an H x W 2D matrix of the requested field ('wave', 'intensity', 'energy')."""
        W = self.width
        H = self.height
        s = self.stride
        u_cur = self.u_cur
        u_prev = self.u_prev
        grid: List[List[float]] = []

        if field == "intensity":
            inv_cnt = 1.0 / max(1, self.intensity_count)
            acc = self.intensity_acc
            for y in range(H):
                row = (y + 1) * s + 1
                grid.append([acc[row + x] * inv_cnt for x in range(W)])
            return grid

        if field == "energy":
            inv_dt = 1.0 / self.dt
            c0 = self.c0
            n_index = self.n_index
            for y in range(H):
                row = (y + 1) * s
                up = row - s
                dn = row + s
                out_row: List[float] = []
                for x in range(W):
                    i = row + x + 1
                    if self.wall[i]:
                        out_row.append(0.0)
                        continue
                    v = (u_cur[i] - u_prev[i]) * inv_dt
                    ux = 0.5 * (u_cur[i + 1] - u_cur[i - 1])
                    uy = 0.5 * (u_cur[dn + x + 1] - u_cur[up + x + 1])
                    c_loc = c0 / n_index[i]
                    out_row.append(0.5 * (v * v + c_loc * c_loc * (ux * ux + uy * uy)))
                grid.append(out_row)
            return grid

        # Default: signed wave displacement u(x, y)
        for y in range(H):
            row = (y + 1) * s + 1
            grid.append([u_cur[row + x] for x in range(W)])
        return grid

    def stats(self) -> Dict[str, float]:
        """Compute summary field & energy statistics across active fluid cells."""
        W = self.width
        H = self.height
        s = self.stride
        u_cur = self.u_cur
        wall = self.wall
        sum_sq = 0.0
        peak = 0.0
        count = 0
        for r in range(1, H + 1):
            row = r * s
            for c in range(1, W + 1):
                i = row + c
                if wall[i]:
                    continue
                v = u_cur[i]
                av = abs(v)
                if av > peak:
                    peak = av
                sum_sq += v * v
                count += 1
        rms = math.sqrt(sum_sq / max(1, count))
        ke, pe, tot = self.compute_energy()
        return {
            "step": float(self.step_count),
            "time": self.time,
            "energy": tot,
            "kinetic": ke,
            "potential": pe,
            "rms_amp": rms,
            "peak_amp": peak,
            "cfl_max": self.cfl_max(),
        }

    def current_source_positions(self) -> List[Tuple[float, float, str]]:
        """Return current (x, y, label) positions of active sources for overlay rendering."""
        pts: List[Tuple[float, float, str]] = []
        for src in self.sources:
            if src.kind == "moving":
                sx = src.x + src.vx * self.time
                sy = src.y + src.vy * self.time
                if 0 <= sx < self.width and 0 <= sy < self.height:
                    pts.append((sx, sy, src.label))
            elif src.kind in ("point", "pulse"):
                pts.append((src.x, src.y, src.label))
        return pts


# =============================================================================
# Scenario Builder (Constructs Geometry, Lenses, Sources & Probes)
# =============================================================================


def parse_probes_arg(spec: str, width: int, height: int) -> List[HydrophoneProbe]:
    """Parse --probes 'x1,y1;x2,y2' into HydrophoneProbe list."""
    probes: List[HydrophoneProbe] = []
    labels = "ABCDEFGH"
    parts = [p.strip() for p in spec.split(";") if p.strip()]
    for idx, part in enumerate(parts):
        xy = [v.strip() for v in part.split(",")]
        if len(xy) != 2:
            raise ValueError(f"Invalid probe coordinate '{part}' — expected x,y")
        px = max(1, min(width - 2, int(round(float(xy[0])))))
        py = max(1, min(height - 2, int(round(float(xy[1])))))
        lbl = labels[idx % len(labels)]
        probes.append(HydrophoneProbe(label=lbl, x=px, y=py, role=f"custom({px},{py})"))
    return probes


def build_scenario(
    preset_name: str,
    width: int = 96,
    height: int = 64,
    bc_override: Optional[str] = None,
    stencil: str = "9pt",
    wavelength_override: Optional[float] = None,
    mach_override: Optional[float] = None,
    lens_index_override: Optional[float] = None,
    damping: float = 0.0,
    custom_probes: Optional[str] = None,
    intensity_start_frac: float = 0.45,
    total_steps: Optional[int] = None,
) -> WaveTankSim:
    """Build a fully configured WaveTankSim for one of the 10 curated scenarios."""
    if preset_name not in PRESETS:
        valid = ", ".join(sorted(PRESETS))
        raise ValueError(f"Unknown preset '{preset_name}'. Choose from: {valid}")

    p = PRESETS[preset_name]
    bc = bc_override or p.bc
    lam = float(wavelength_override) if wavelength_override is not None else p.wavelength
    lam = max(4.0, lam)
    mach = float(mach_override) if mach_override is not None else p.mach
    n_lens = float(lens_index_override) if lens_index_override is not None else p.lens_index
    n_lens = max(1.0, n_lens)
    steps_ref = total_steps if total_steps is not None else p.default_steps

    # Keep wavelength proportional if user requests a tiny/huge grid without override
    scale_x = width / 96.0
    scale_y = height / 64.0
    scale = min(scale_x, scale_y)
    if wavelength_override is None and scale < 0.85:
        lam = max(5.2, lam * scale)

    c0 = 1.0
    dt = 0.5
    dx = 1.0
    freq = c0 / lam

    sim = WaveTankSim(
        width=width,
        height=height,
        bc=bc,
        stencil=stencil,
        c0=c0,
        dt=dt,
        dx=dx,
        damping=damping,
        sponge_width=max(4, min(7, int(round(6 * scale)))) if bc == "open" else 0,
    )

    sw = sim.sponge_width
    cy = height / 2.0
    info = ScenarioInfo(
        preset=preset_name,
        title=p.title,
        bc=bc,
        wavelength=lam,
        c0=c0,
        dt=dt,
        dx=dx,
        mach=mach,
        lens_index=n_lens,
    )

    if preset_name == "double-slit":
        src_x = max(sw + 3, int(round(width * 0.11)))
        wall_x = int(round(width * 0.34))
        screen_x = min(width - sw - 4, int(round(width * 0.80)))
        slit_sep = max(10, int(round(height * 0.34)))
        slit_w = max(2, int(round(height * 0.05)))
        y1 = int(round(cy - slit_sep / 2.0))
        y2 = int(round(cy + slit_sep / 2.0))
        # Build barrier (2 cells thick for clean acoustic blocking)
        for y in range(0, height):
            in_slit1 = abs(y - y1) <= slit_w // 2
            in_slit2 = abs(y - y2) <= slit_w // 2
            if not (in_slit1 or in_slit2):
                sim.set_wall(wall_x, y, 1)
                sim.set_wall(wall_x + 1, y, 1)
        sim.sources.append(
            WaveSource(
                kind="plane_x",
                x=float(src_x),
                y=cy,
                freq=freq,
                amp=1.6,
                y_min=sw + 2,
                y_max=height - sw - 3,
                label="PW",
            )
        )
        # Predict 1st minimum position for probe B
        L = float(screen_x - wall_x)
        dy_fringe = lam * L / max(1.0, float(y2 - y1))
        py_node = max(sw + 2, min(height - sw - 3, int(round(cy + 0.5 * dy_fringe))))
        py_max1 = max(sw + 2, min(height - sw - 3, int(round(cy - dy_fringe))))
        sim.probes = [
            HydrophoneProbe("A", screen_x, int(round(cy)), "m=0 central max"),
            HydrophoneProbe("B", screen_x, py_node, "m=0.5 nodal min"),
            HydrophoneProbe("C", screen_x, py_max1, "m=1 bright fringe"),
        ]
        info.screen_x = screen_x
        info.slit_x = wall_x
        info.slit_ys = [float(y1), float(y2)]
        info.slit_width = float(slit_w)
        info.notes["slit_sep_d"] = float(y2 - y1)
        info.notes["screen_dist_L"] = L
        info.notes["dy_theory"] = dy_fringe

    elif preset_name == "single-slit":
        src_x = max(sw + 3, int(round(width * 0.11)))
        wall_x = int(round(width * 0.34))
        screen_x = min(width - sw - 4, int(round(width * 0.80)))
        slit_w = max(5, int(round(height * 0.16)))
        half_w = slit_w / 2.0
        for y in range(0, height):
            if abs(y - cy) > half_w:
                sim.set_wall(wall_x, y, 1)
                sim.set_wall(wall_x + 1, y, 1)
        sim.sources.append(
            WaveSource(
                kind="plane_x",
                x=float(src_x),
                y=cy,
                freq=freq,
                amp=1.6,
                y_min=sw + 2,
                y_max=height - sw - 3,
                label="PW",
            )
        )
        L = float(screen_x - wall_x)
        # First diffraction minimum sin(theta) = lambda / a
        sin_m1 = min(0.85, lam / max(1.0, float(slit_w)))
        dy_min1 = L * sin_m1 / math.sqrt(max(0.05, 1.0 - sin_m1 * sin_m1))
        py_min = max(sw + 2, min(height - sw - 3, int(round(cy + dy_min1))))
        sim.probes = [
            HydrophoneProbe("A", screen_x, int(round(cy)), "central lobe"),
            HydrophoneProbe("B", screen_x, py_min, "1st diffraction min"),
        ]
        info.screen_x = screen_x
        info.slit_x = wall_x
        info.slit_ys = [cy]
        info.slit_width = float(slit_w)
        info.notes["aperture_a"] = float(slit_w)
        info.notes["screen_dist_L"] = L
        info.notes["first_min_dy"] = dy_min1

    elif preset_name == "grating":
        src_x = max(sw + 3, int(round(width * 0.11)))
        wall_x = int(round(width * 0.34))
        screen_x = min(width - sw - 4, int(round(width * 0.78)))
        pitch = max(9, int(round(height * 0.19)))
        slit_ys = [cy + (k - 1.5) * pitch for k in range(4)]
        for y in range(0, height):
            is_open_slit = any(abs(y - sy) <= 1.1 for sy in slit_ys)
            if not is_open_slit:
                sim.set_wall(wall_x, y, 1)
                sim.set_wall(wall_x + 1, y, 1)
        sim.sources.append(
            WaveSource(
                kind="plane_x",
                x=float(src_x),
                y=cy,
                freq=freq,
                amp=1.7,
                y_min=sw + 2,
                y_max=height - sw - 3,
                label="PW",
            )
        )
        L = float(screen_x - wall_x)
        dy_m1 = lam * L / max(1.0, float(pitch))
        sim.probes = [
            HydrophoneProbe("A", screen_x, int(round(cy)), "m=0 principal max"),
            HydrophoneProbe("B", screen_x, max(sw + 2, min(height - sw - 3, int(round(cy + 0.5 * dy_m1)))), "dark inter-order"),
            HydrophoneProbe("C", screen_x, max(sw + 2, min(height - sw - 3, int(round(cy - min(dy_m1, height * 0.35))))), "m=1 principal max"),
        ]
        info.screen_x = screen_x
        info.slit_x = wall_x
        info.slit_ys = slit_ys
        info.slit_width = 2.0
        info.notes["grating_pitch_d"] = float(pitch)
        info.notes["screen_dist_L"] = L
        info.notes["dy_theory"] = dy_m1

    elif preset_name == "lens":
        src_x = max(sw + 3, int(round(width * 0.11)))
        lens_cx = width * 0.38
        half_h = height * 0.36
        r_curv = max(14.0, height * 0.56)
        sag = r_curv - math.sqrt(max(1.0, r_curv * r_curv - half_h * half_h))
        half_t = max(4.0, sag + 1.2)
        c_left = lens_cx + r_curv - half_t
        c_right = lens_cx - r_curv + half_t
        for y in range(height):
            dy = y - cy
            if abs(dy) > half_h:
                continue
            for x in range(width):
                d1 = math.hypot(x - c_left, dy)
                d2 = math.hypot(x - c_right, dy)
                if d1 <= r_curv and d2 <= r_curv:
                    sim.set_refractive_index(x, y, n_lens)
        f_len = thin_lens_focal_length(n_lens, r_curv)
        # Finite-thickness lens shifts focus slightly inward
        fx = min(width - sw - 4.0, lens_cx + f_len * 0.88)
        sim.sources.append(
            WaveSource(
                kind="plane_x",
                x=float(src_x),
                y=cy,
                freq=freq,
                amp=1.5,
                y_min=max(sw + 2, int(round(cy - half_h))),
                y_max=min(height - sw - 3, int(round(cy + half_h))),
                label="PW",
            )
        )
        fxi = max(sw + 2, min(width - sw - 3, int(round(fx))))
        sim.probes = [
            HydrophoneProbe("A", fxi, int(round(cy)), "caustic focus"),
            HydrophoneProbe("B", fxi, max(sw + 2, int(round(cy - half_h * 0.72))), "off-axis shadow"),
            HydrophoneProbe("C", int(round(src_x + 8)), int(round(cy)), "incident wave"),
        ]
        info.screen_x = fxi
        info.focus = (fx, cy)
        info.lens_bounds = (lens_cx, cy, r_curv, half_h, half_t)
        info.notes["refractive_index_n"] = n_lens
        info.notes["radius_curv_R"] = r_curv
        info.notes["focal_length_f"] = f_len

    elif preset_name == "parabola":
        src_x = max(sw + 3, int(round(width * 0.14)))
        x_vertex = width * 0.84
        focal_p = width * 0.24
        fx = x_vertex - focal_p
        half_ap = height * 0.38
        # Build rigid parabolic mirror: x(y) = x_vertex - (y - cy)^2 / (4 * focal_p)
        for y in range(height):
            dy = y - cy
            if abs(dy) > half_ap:
                continue
            xp = x_vertex - (dy * dy) / (4.0 * focal_p)
            ix = int(round(xp))
            for dx_w in (0, 1, 2):
                sim.set_wall(ix + dx_w, y, 1)
        sim.sources.append(
            WaveSource(
                kind="plane_x",
                x=float(src_x),
                y=cy,
                freq=freq,
                amp=1.5,
                y_min=max(sw + 2, int(round(cy - half_ap + 2))),
                y_max=min(height - sw - 3, int(round(cy + half_ap - 2))),
                label="PW",
            )
        )
        fxi = max(sw + 2, min(width - sw - 3, int(round(fx))))
        sim.probes = [
            HydrophoneProbe("A", fxi, int(round(cy)), "parabolic focus"),
            HydrophoneProbe("B", fxi, max(sw + 2, int(round(cy - half_ap * 0.65))), "off-focus ref"),
        ]
        info.screen_x = fxi
        info.focus = (fx, cy)
        info.notes["vertex_x"] = x_vertex
        info.notes["focal_dist_p"] = focal_p

    elif preset_name == "whisper":
        cx = width / 2.0
        a = width * 0.43
        b = height * 0.40
        c_foc = math.sqrt(max(1.0, a * a - b * b))
        f1x = cx - c_foc
        f2x = cx + c_foc
        # Carve rigid elliptical chamber wall outside (x-cx)^2/a^2 + (y-cy)^2/b^2 <= 1
        for y in range(height):
            ny = (y - cy) / b
            for x in range(width):
                nx = (x - cx) / a
                if nx * nx + ny * ny >= 1.0:
                    sim.set_wall(x, y, 1)
        sim.sources.append(
            WaveSource(
                kind="point",
                x=f1x,
                y=cy,
                freq=freq,
                amp=3.4,
                sigma=1.1,
                label="F1",
            )
        )
        sim.probes = [
            HydrophoneProbe("A", int(round(f2x)), int(round(cy)), "twin focus F2"),
            HydrophoneProbe("B", int(round(cx)), int(round(cy - b * 0.52)), "off-focus chamber"),
        ]
        info.screen_x = int(round(f2x))
        info.focus = (f1x, cy)
        info.focus2 = (f2x, cy)
        info.notes["semi_major_a"] = a
        info.notes["semi_minor_b"] = b
        info.notes["focal_offset_c"] = c_foc

    elif preset_name == "doppler":
        vx = mach * c0
        start_x = max(sw + 8.0, width * 0.17)
        sim.sources.append(
            WaveSource(
                kind="moving",
                x=start_x,
                y=cy,
                freq=freq,
                amp=3.6,
                vx=vx,
                vy=0.0,
                sigma=0.95,
                label="M",
            )
        )
        px_front = min(width - sw - 3, int(round(width * 0.88)))
        px_rear = max(sw + 2, int(round(width * 0.10)))
        sim.probes = [
            HydrophoneProbe("A", px_front, int(round(cy)), "approaching (blue)"),
            HydrophoneProbe("B", px_rear, int(round(cy)), "receding (red)"),
            HydrophoneProbe("C", int(round(width * 0.52)), max(sw + 3, int(round(cy - height * 0.24))), "flyby side"),
        ]
        f_app, f_rec = doppler_frequencies(freq, mach)
        info.notes["f0"] = freq
        if f_app is not None:
            info.notes["f_approach_theory"] = f_app
        info.notes["f_recede_theory"] = f_rec

    elif preset_name == "mach":
        vx = mach * c0
        start_x = max(sw + 5.0, width * 0.12)
        sim.sources.append(
            WaveSource(
                kind="moving",
                x=start_x,
                y=cy,
                freq=freq,
                amp=4.2,
                vx=vx,
                vy=0.0,
                sigma=0.90,
                label="M+",
            )
        )
        sim.probes = [
            HydrophoneProbe("A", int(round(width * 0.58)), max(sw + 3, int(round(cy - height * 0.22))), "upper shock cone"),
            HydrophoneProbe("B", int(round(width * 0.58)), min(height - sw - 4, int(round(cy + height * 0.22))), "lower shock cone"),
        ]
        alpha = mach_half_angle_deg(mach)
        info.notes["mach_number"] = mach
        if alpha is not None:
            info.notes["mach_angle_deg"] = alpha

    elif preset_name == "beats":
        s_sep = max(10.0, height * 0.30)
        sx = width * 0.28
        f1 = freq
        f2 = freq * 1.12
        sim.sources.append(
            WaveSource(kind="point", x=sx, y=cy - s_sep / 2.0, freq=f1, amp=3.2, sigma=1.1, label="S1")
        )
        sim.sources.append(
            WaveSource(kind="point", x=sx, y=cy + s_sep / 2.0, freq=f2, amp=3.2, sigma=1.1, label="S2")
        )
        screen_x = min(width - sw - 4, int(round(width * 0.78)))
        sim.probes = [
            HydrophoneProbe("A", screen_x, int(round(cy)), "midline beat"),
            HydrophoneProbe("B", screen_x, max(sw + 3, int(round(cy - height * 0.22))), "upper beat"),
        ]
        info.screen_x = screen_x
        info.notes["f1"] = f1
        info.notes["f2"] = f2
        info.notes["f_beat_theory"] = abs(f2 - f1)

    elif preset_name == "cavity":
        # Rigid reflective perimeter wall (1 cell border inside grid)
        for x in range(width):
            sim.set_wall(x, 0, 1)
            sim.set_wall(x, height - 1, 1)
        for y in range(height):
            sim.set_wall(0, y, 1)
            sim.set_wall(width - 1, y, 1)
        lx = float(width - 2)
        ly = float(height - 2)
        # Pick clean odd-odd eigenmode (m=5, n=3) driven at cavity center so even modes cancel!
        m_mode, n_mode = 5, 3
        f_mode = 0.5 * c0 * math.hypot(m_mode / lx, n_mode / ly)
        # If user explicitly overrode wavelength, use that frequency instead
        f_drive = freq if wavelength_override is not None else f_mode
        info.wavelength = c0 / f_drive
        sx = 1.0 + lx * 0.5
        sy = 1.0 + ly * 0.5
        sim.sources.append(
            WaveSource(kind="point", x=sx, y=sy, freq=f_drive, amp=2.6, sigma=1.2, label="D")
        )
        # Probe A at antinode (3.5/5, 1.5/3), Probe B at exact nodal crossing (2/5, 1/3)
        pa_x = int(round(1.0 + lx * (3.5 / m_mode)))
        pa_y = int(round(1.0 + ly * (1.5 / n_mode)))
        pb_x = int(round(1.0 + lx * (2.0 / m_mode)))
        pb_y = int(round(1.0 + ly * (1.0 / n_mode)))
        sim.probes = [
            HydrophoneProbe("A", pa_x, pa_y, f"antinode ({m_mode},{n_mode})"),
            HydrophoneProbe("B", pb_x, pb_y, f"nodal crossing"),
        ]
        info.screen_x = pa_x
        info.notes["cavity_Lx"] = lx
        info.notes["cavity_Ly"] = ly
        info.notes["target_m"] = float(m_mode)
        info.notes["target_n"] = float(n_mode)
        info.notes["f_mode_theory"] = f_mode

    if custom_probes:
        sim.probes = parse_probes_arg(custom_probes, width, height)

    sim.info = info
    sim.finalize_setup(intensity_start_step=int(round(steps_ref * intensity_start_frac)))
    return sim


# =============================================================================
# 1D Fringe & Profile Analysis
# =============================================================================


@dataclasses.dataclass
class FringeReport:
    axis: str                  # "y" (vertical slice at x) or "x" (horizontal slice at y)
    slice_pos: int
    positions: List[int]
    values: List[float]
    peaks: List[Tuple[int, float]]
    troughs: List[Tuple[int, float]]
    visibility: float
    mean_spacing: Optional[float]
    theory_spacing: Optional[float]
    focus_gain_db: Optional[float]
    theory_fringes: List[Tuple[int, float]]


def analyze_fringe_profile(
    sim: WaveTankSim,
    slice_x: Optional[int] = None,
    slice_y: Optional[int] = None,
) -> FringeReport:
    """Measure a 1D intensity cross-section and compare peaks against analytical optics."""
    grid = sim.extract_field_grid("intensity")
    W, H = sim.width, sim.height
    sw = sim.sponge_width

    if slice_y is not None:
        sy = max(0, min(H - 1, int(slice_y)))
        axis = "x"
        pos_idx = sy
        lo = sw + 1
        hi = W - sw - 2
        positions = list(range(lo, hi + 1))
        values = [grid[sy][x] for x in positions]
    else:
        sx = slice_x
        if sx is None:
            if sim.info and sim.info.screen_x is not None:
                sx = sim.info.screen_x
            else:
                sx = int(round(W * 0.78))
        sx = max(0, min(W - 1, int(sx)))
        axis = "y"
        pos_idx = sx
        lo = sw + 1
        hi = H - sw - 2
        positions = list(range(lo, hi + 1))
        values = [grid[y][sx] for y in positions]

    vmax = max(values) if values else 0.0
    # Smooth lightly (3-tap [0.2, 0.6, 0.2]) for robust peak finding
    sm = list(values)
    for i in range(1, len(values) - 1):
        sm[i] = 0.2 * values[i - 1] + 0.6 * values[i] + 0.2 * values[i + 1]

    peaks: List[Tuple[int, float]] = []
    troughs: List[Tuple[int, float]] = []
    thresh = vmax * 0.14
    for i in range(1, len(sm) - 1):
        if sm[i] >= sm[i - 1] and sm[i] > sm[i + 1] and sm[i] >= thresh:
            peaks.append((positions[i], values[i]))
        elif sm[i] <= sm[i - 1] and sm[i] < sm[i + 1]:
            troughs.append((positions[i], values[i]))

    # Fringe visibility V = (Imax - Imin) / (Imax + Imin) between central peaks
    vis = 0.0
    if peaks and troughs:
        p_top = max(v for _, v in peaks)
        # Pick minimum trough located between outer peaks if possible
        if len(peaks) >= 2:
            p_lo, p_hi = peaks[0][0], peaks[-1][0]
            mid_t = [v for pos, v in troughs if p_lo < pos < p_hi]
            t_min = min(mid_t) if mid_t else min(v for _, v in troughs)
        else:
            t_min = min(v for _, v in troughs)
        if p_top + t_min > 1e-15:
            vis = (p_top - t_min) / (p_top + t_min)

    mean_spacing: Optional[float] = None
    if len(peaks) >= 2:
        spacings = [peaks[i + 1][0] - peaks[i][0] for i in range(len(peaks) - 1)]
        mean_spacing = sum(spacings) / len(spacings)

    theory_spacing: Optional[float] = None
    theory_fringes: List[Tuple[int, float]] = []
    if sim.info and axis == "y":
        if "dy_theory" in sim.info.notes:
            theory_spacing = sim.info.notes["dy_theory"]
        if len(sim.info.slit_ys) >= 2 and sim.info.slit_x is not None:
            dist = abs(pos_idx - sim.info.slit_x)
            theory_fringes = young_fringe_positions(
                sim.info.wavelength, sim.info.slit_ys, float(dist), H
            )

    focus_gain_db: Optional[float] = None
    if values:
        v_mean = sum(values) / len(values)
        if v_mean > 1e-15 and vmax > 0:
            focus_gain_db = 10.0 * math.log10(vmax / v_mean)

    return FringeReport(
        axis=axis,
        slice_pos=pos_idx,
        positions=positions,
        values=values,
        peaks=peaks,
        troughs=troughs,
        visibility=vis,
        mean_spacing=mean_spacing,
        theory_spacing=theory_spacing,
        focus_gain_db=focus_gain_db,
        theory_fringes=theory_fringes,
    )


# =============================================================================
# Rendering Helpers: Field Normalization, 24-bit Half-Blocks, Braille, ASCII
# =============================================================================


def _compute_field_scale(grid: List[List[float]], signed: bool) -> float:
    """Robust high-percentile scale so faint fringes glow without clipping."""
    vals = [abs(v) if signed else max(0.0, v) for row in grid for v in row if v != 0.0]
    if not vals:
        return 1.0
    vals.sort()
    p98 = vals[min(len(vals) - 1, int(len(vals) * 0.985))]
    vmax = vals[-1]
    scale = max(p98 * 1.12, vmax * 0.55)
    return scale if scale > 1e-12 else 1.0


def _pixel_rgb(
    sim: WaveTankSim,
    grid: List[List[float]],
    x: int,
    y: int,
    signed: bool,
    scale: float,
    cmap: str,
    probe_map: Dict[Tuple[int, int], int],
    source_set: set,
) -> RGB:
    i = sim.idx(x, y)
    if sim.wall[i]:
        # Subtle bevel highlight on top/left edges of walls
        top_wall = y > 0 and sim.wall[sim.idx(x, y - 1)]
        return WALL_COLOR if top_wall else WALL_HIGHLIGHT

    val = grid[y][x]
    if signed:
        norm = max(-1.0, min(1.0, val / scale))
        # Gentle gamma boost around zero for crisp secondary ripples
        s = math.copysign(abs(norm) ** 0.82, norm)
        t = 0.5 + 0.5 * s
    else:
        norm = max(0.0, min(1.0, val / scale))
        t = norm ** 0.58

    rgb = sample_colormap(cmap, t)

    # Subtle cyan refractive-glass tint inside n > 1 medium, crisp edge contour
    if sim.n_index[i] > 1.01:
        is_edge = (
            (x > 0 and sim.n_index[sim.idx(x - 1, y)] <= 1.01)
            or (x + 1 < sim.width and sim.n_index[sim.idx(x + 1, y)] <= 1.01)
            or (y > 0 and sim.n_index[sim.idx(x, y - 1)] <= 1.01)
            or (y + 1 < sim.height and sim.n_index[sim.idx(x, y + 1)] <= 1.01)
        )
        rgb = blend_rgb(rgb, LENS_EDGE_COLOR, 0.55 if is_edge else 0.14)

    if (x, y) in source_set:
        rgb = SOURCE_COLOR
    elif (x, y) in probe_map:
        rgb = PROBE_COLORS[probe_map[(x, y)] % len(PROBE_COLORS)]

    return rgb


def render_halfblock(
    sim: WaveTankSim,
    field: str = "wave",
    cmap: Optional[str] = None,
    use_color: bool = True,
    show_overlays: bool = True,
) -> List[str]:
    """Render 2D wave tank as 24-bit ANSI upper half-block ('▀') rows."""
    grid = sim.extract_field_grid(field)
    signed = field == "wave"
    if cmap is None:
        cmap = "ocean" if signed else "thermal"
    scale = _compute_field_scale(grid, signed)
    W, H = sim.width, sim.height

    probe_map: Dict[Tuple[int, int], int] = {}
    source_set: set = set()
    if show_overlays:
        for idx, p in enumerate(sim.probes):
            probe_map[(p.x, p.y)] = idx
        for sx, sy, _ in sim.current_source_positions():
            source_set.add((int(round(sx)), int(round(sy))))

    if not use_color:
        return render_ascii(sim, field=field)

    lines: List[str] = []
    for y in range(0, H, 2):
        y2 = min(y + 1, H - 1)
        parts: List[str] = []
        last_fg: Optional[RGB] = None
        last_bg: Optional[RGB] = None
        for x in range(W):
            fg = _pixel_rgb(sim, grid, x, y, signed, scale, cmap, probe_map, source_set)
            bg = _pixel_rgb(sim, grid, x, y2, signed, scale, cmap, probe_map, source_set)
            if fg != last_fg:
                parts.append(ansi_fg(fg))
                last_fg = fg
            if bg != last_bg:
                parts.append(ansi_bg(bg))
                last_bg = bg
            parts.append("▀")
        parts.append(ANSI_RESET)
        lines.append("".join(parts))
    return lines


def render_ascii(sim: WaveTankSim, field: str = "wave") -> List[str]:
    """Render 2D wave tank as monochrome ASCII (2 rows -> 1 line aspect ratio)."""
    grid = sim.extract_field_grid(field)
    signed = field == "wave"
    scale = _compute_field_scale(grid, signed)
    W, H = sim.width, sim.height
    ramp_signed = " .:-=+*#%@"
    ramp_pos = " .'`^\",:;Il!i><~+_-?][}{1)(|/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"
    probe_lookup = {(p.x, p.y // 2): p.label for p in sim.probes}

    lines: List[str] = []
    for y in range(0, H, 2):
        y2 = min(y + 1, H - 1)
        row_chars: List[str] = []
        for x in range(W):
            if (x, y // 2) in probe_lookup:
                row_chars.append(probe_lookup[(x, y // 2)][0])
                continue
            if sim.wall[sim.idx(x, y)] or sim.wall[sim.idx(x, y2)]:
                row_chars.append("#")
                continue
            v = 0.5 * (grid[y][x] + grid[y2][x])
            if signed:
                t = max(0.0, min(1.0, 0.5 + 0.5 * (v / scale)))
                row_chars.append(ramp_signed[int(t * (len(ramp_signed) - 1))])
            else:
                t = max(0.0, min(1.0, (max(0.0, v) / scale) ** 0.6))
                row_chars.append(ramp_pos[int(t * (len(ramp_pos) - 1))])
        lines.append("".join(row_chars))
    return lines


def render_braille_field(
    sim: WaveTankSim,
    field: str = "wave",
    cmap: Optional[str] = None,
    use_color: bool = True,
) -> List[str]:
    """Render 2D wave crests & walls in high-resolution 2x4 Unicode Braille."""
    grid = sim.extract_field_grid(field)
    signed = field == "wave"
    if cmap is None:
        cmap = "ocean" if signed else "thermal"
    scale = _compute_field_scale(grid, signed)
    W, H = sim.width, sim.height
    cw = (W + 1) // 2
    ch = (H + 3) // 4
    bit_map = (
        (0x01, 0x08),
        (0x02, 0x10),
        (0x04, 0x20),
        (0x40, 0x80),
    )
    lines: List[str] = []
    for cy in range(ch):
        parts: List[str] = []
        last_fg: Optional[RGB] = None
        for cx in range(cw):
            bits = 0
            acc_v = 0.0
            cnt = 0
            is_wall_cell = False
            for dy in range(4):
                y = cy * 4 + dy
                if y >= H:
                    continue
                for dx in range(2):
                    x = cx * 2 + dx
                    if x >= W:
                        continue
                    if sim.wall[sim.idx(x, y)]:
                        bits |= bit_map[dy][dx]
                        is_wall_cell = True
                        continue
                    v = grid[y][x]
                    if signed:
                        if abs(v) >= scale * 0.22:
                            bits |= bit_map[dy][dx]
                            acc_v += v
                            cnt += 1
                    else:
                        if v >= scale * 0.16:
                            bits |= bit_map[dy][dx]
                            acc_v += v
                            cnt += 1
            ch_str = chr(0x2800 | bits)
            if use_color and bits:
                if is_wall_cell:
                    fg = WALL_HIGHLIGHT
                else:
                    mv = acc_v / max(1, cnt)
                    t = (
                        max(0.0, min(1.0, 0.5 + 0.5 * (mv / scale)))
                        if signed
                        else max(0.0, min(1.0, (mv / scale) ** 0.6))
                    )
                    fg = sample_colormap(cmap, t)
                if fg != last_fg:
                    parts.append(ansi_fg(fg))
                    last_fg = fg
            parts.append(ch_str)
        if use_color:
            parts.append(ANSI_RESET)
        lines.append("".join(parts))
    return lines


def render_braille_1d_plot(
    series_list: Sequence[Tuple[str, Sequence[float], RGB]],
    width_cells: int = 64,
    height_cells: int = 8,
    use_color: bool = True,
    signed: bool = True,
    markers_x: Optional[Sequence[float]] = None,
) -> List[str]:
    """Render one or more 1D waveforms / spectra / fringe curves in Unicode Braille."""
    pw = max(16, width_cells * 2)
    ph = max(8, height_cells * 4)
    bits = [[0] * width_cells for _ in range(height_cells)]
    colors: List[List[Optional[RGB]]] = [[None] * width_cells for _ in range(height_cells)]
    bit_map = (
        (0x01, 0x08),
        (0x02, 0x10),
        (0x04, 0x20),
        (0x40, 0x80),
    )

    all_vals = [v for _, ys, _ in series_list for v in ys]
    if not all_vals:
        return [" " * width_cells for _ in range(height_cells)]
    if signed:
        lim = max(abs(min(all_vals)), abs(max(all_vals)), 1e-12)
        y_lo, y_hi = -lim, lim
    else:
        y_lo = 0.0
        y_hi = max(max(all_vals), 1e-12)

    def plot_px(px: int, py: int, rgb: Optional[RGB]) -> None:
        if 0 <= px < pw and 0 <= py < ph:
            cx, cy = px // 2, py // 4
            bits[cy][cx] |= bit_map[py % 4][px % 2]
            if rgb is not None and colors[cy][cx] is None:
                colors[cy][cx] = rgb

    # Faint zero axis for signed curves
    if signed:
        y0 = int(round((y_hi / (y_hi - y_lo)) * (ph - 1)))
        for px in range(0, pw, 4):
            plot_px(px, y0, (90, 102, 118))

    # Optional vertical analytical markers (e.g. theoretical Young fringe positions)
    if markers_x:
        for frac in markers_x:
            px = int(round(frac * (pw - 1)))
            for py in range(0, ph, 3):
                plot_px(px, py, (140, 160, 190))

    # Plot each curve with Bresenham line segments
    for _, ys, rgb in series_list:
        n = len(ys)
        if n < 2:
            continue
        prev_px: Optional[int] = None
        prev_py: Optional[int] = None
        for px in range(pw):
            idx_f = (px / float(pw - 1)) * (n - 1)
            i0 = int(idx_f)
            i1 = min(n - 1, i0 + 1)
            frac = idx_f - i0
            v = ys[i0] * (1.0 - frac) + ys[i1] * frac
            norm = (v - y_lo) / (y_hi - y_lo)
            py = int(round((1.0 - max(0.0, min(1.0, norm))) * (ph - 1)))
            if prev_px is not None and prev_py is not None:
                steps = max(1, abs(py - prev_py))
                for s in range(steps + 1):
                    iy = int(round(prev_py + (py - prev_py) * s / steps))
                    plot_px(px, iy, rgb)
            else:
                plot_px(px, py, rgb)
            prev_px, prev_py = px, py

    lines: List[str] = []
    for cy in range(height_cells):
        parts: List[str] = []
        last_fg: Optional[RGB] = None
        for cx in range(width_cells):
            ch = chr(0x2800 | bits[cy][cx])
            fg = colors[cy][cx]
            if use_color and fg is not None and bits[cy][cx]:
                if fg != last_fg:
                    parts.append(ansi_fg(fg))
                    last_fg = fg
            parts.append(ch)
        if use_color:
            parts.append(ANSI_RESET)
        lines.append("".join(parts))
    return lines


def box_frame(
    lines: Sequence[str],
    inner_width: int,
    title: str = "",
    footer: str = "",
) -> List[str]:
    """Wrap rendered lines in a crisp Unicode box matching exact `inner_width`."""
    w = max(8, inner_width)
    if title:
        max_t = max(2, w - 4)
        t_clean = title if len(title) <= max_t else title[: max_t - 1] + "…"
        top = f"╭─ {t_clean} " + "─" * max(0, w - len(t_clean) - 3) + "╮"
    else:
        top = "╭" + "─" * w + "╮"
    out = [top]
    for ln in lines:
        out.append(f"│{ln}│")
    out.append("╰" + "─" * w + "╯")
    if footer:
        out.append(f"  {footer}")
    return out


# =============================================================================
# Archival Exporters: Binary P6 PPM, Archival Vector SVG, Stereo 16-bit WAV
# =============================================================================


def export_ppm(
    sim: WaveTankSim,
    path: str,
    field: str = "wave",
    cmap: Optional[str] = None,
    scale_px: int = 4,
) -> None:
    """Export the 2D wave tank as a crisp bilinear-upscaled binary P6 PPM image."""
    grid = sim.extract_field_grid(field)
    signed = field == "wave"
    if cmap is None:
        cmap = "ocean" if signed else "thermal"
    val_scale = _compute_field_scale(grid, signed)
    W, H = sim.width, sim.height
    sc = max(1, int(scale_px))
    out_w = W * sc
    out_h = H * sc

    probe_map = {(p.x, p.y): idx for idx, p in enumerate(sim.probes)}
    source_set = {(int(round(sx)), int(round(sy))) for sx, sy, _ in sim.current_source_positions()}

    buf = bytearray(out_w * out_h * 3)
    pos = 0
    for oy in range(out_h):
        fy = (oy + 0.5) / sc - 0.5
        y0 = max(0, min(H - 1, int(math.floor(fy))))
        y1 = min(H - 1, y0 + 1)
        wy = max(0.0, min(1.0, fy - y0))
        iy_near = min(H - 1, oy // sc)
        for ox in range(out_w):
            ix_near = min(W - 1, ox // sc)
            i_near = sim.idx(ix_near, iy_near)
            if sim.wall[i_near]:
                top_w = iy_near > 0 and sim.wall[sim.idx(ix_near, iy_near - 1)]
                r, g, b = WALL_COLOR if top_w else WALL_HIGHLIGHT
            else:
                fx = (ox + 0.5) / sc - 0.5
                x0 = max(0, min(W - 1, int(math.floor(fx))))
                x1 = min(W - 1, x0 + 1)
                wx = max(0.0, min(1.0, fx - x0))
                v00 = grid[y0][x0]
                v10 = grid[y0][x1]
                v01 = grid[y1][x0]
                v11 = grid[y1][x1]
                val = (
                    (v00 * (1.0 - wx) + v10 * wx) * (1.0 - wy)
                    + (v01 * (1.0 - wx) + v11 * wx) * wy
                )
                if signed:
                    norm = max(-1.0, min(1.0, val / val_scale))
                    s = math.copysign(abs(norm) ** 0.82, norm)
                    t = 0.5 + 0.5 * s
                else:
                    norm = max(0.0, min(1.0, val / val_scale))
                    t = norm ** 0.58
                rgb = sample_colormap(cmap, t)
                if sim.n_index[i_near] > 1.01:
                    is_edge = (
                        (ix_near > 0 and sim.n_index[sim.idx(ix_near - 1, iy_near)] <= 1.01)
                        or (ix_near + 1 < W and sim.n_index[sim.idx(ix_near + 1, iy_near)] <= 1.01)
                        or (iy_near > 0 and sim.n_index[sim.idx(ix_near, iy_near - 1)] <= 1.01)
                        or (iy_near + 1 < H and sim.n_index[sim.idx(ix_near, iy_near + 1)] <= 1.01)
                    )
                    rgb = blend_rgb(rgb, LENS_EDGE_COLOR, 0.55 if is_edge else 0.14)
                if (ix_near, iy_near) in source_set:
                    rgb = SOURCE_COLOR
                elif (ix_near, iy_near) in probe_map:
                    rgb = PROBE_COLORS[probe_map[(ix_near, iy_near)] % len(PROBE_COLORS)]
                r, g, b = rgb
            buf[pos] = r
            buf[pos + 1] = g
            buf[pos + 2] = b
            pos += 3

    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as f:
        f.write(f"P6\n{out_w} {out_h}\n255\n".encode("ascii"))
        f.write(buf)


def export_svg_plate(
    sim: WaveTankSim,
    path: str,
    field: str = "wave",
    cmap: Optional[str] = None,
    theme: str = "dark",
    fringe: Optional[FringeReport] = None,
) -> None:
    """Export an archival standalone vector SVG plate with wave field & optics overlay."""
    grid = sim.extract_field_grid(field)
    signed = field == "wave"
    if cmap is None:
        cmap = "ocean" if signed else "thermal"
    val_scale = _compute_field_scale(grid, signed)
    W, H = sim.width, sim.height

    themes = {
        "dark": ("#0b0f17", "#141c2b", "#e6edf3", "#8b949e", "#303b4f"),
        "parchment": ("#f4efe2", "#e8dfc8", "#231f1a", "#5c5346", "#bfb399"),
        "light": ("#ffffff", "#f3f5f8", "#1a202c", "#526072", "#cbd5e1"),
    }
    bg_hex, panel_hex, fg_hex, muted_hex, border_hex = themes.get(theme, themes["dark"])

    cell = 6
    pad = 24
    header_h = 46
    side_w = 180 if fringe is not None else 0
    footer_h = 34
    tank_w = W * cell
    tank_h = H * cell
    svg_w = pad * 2 + tank_w + (side_w + 18 if side_w else 0)
    svg_h = pad + header_h + tank_h + footer_h + pad

    ox = pad
    oy = pad + header_h

    title = sim.info.title if sim.info else "2D FDTD Ripple Tank"
    subtitle = (
        f"preset={sim.info.preset if sim.info else 'custom'} · field={field} · "
        f"grid={W}x{H} · step={sim.step_count} (t={sim.time:.1f}) · "
        f"bc={sim.bc} · stencil={sim.stencil}"
    )

    lines: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{svg_w}" height="{svg_h}" '
        f'viewBox="0 0 {svg_w} {svg_h}">',
        f'  <rect width="100%" height="100%" fill="{bg_hex}"/>',
        f'  <text x="{ox}" y="{pad + 18}" fill="{fg_hex}" '
        f'font-family="ui-monospace, Menlo, Consolas, monospace" font-size="16" font-weight="700">'
        f"{html_lib.escape(title)}</text>",
        f'  <text x="{ox}" y="{pad + 35}" fill="{muted_hex}" '
        f'font-family="ui-monospace, Menlo, Consolas, monospace" font-size="10.5">'
        f"{html_lib.escape(subtitle)}</text>",
        f'  <rect x="{ox - 1}" y="{oy - 1}" width="{tank_w + 2}" height="{tank_h + 2}" '
        f'fill="{panel_hex}" stroke="{border_hex}" stroke-width="1.5"/>',
    ]

    # Run-length merged horizontal rects per row for compact, crisp vector SVG
    probe_map: Dict[Tuple[int, int], int] = {}
    empty_set: set = set()
    lines.append('  <g shape-rendering="crispEdges">')
    for y in range(H):
        x = 0
        py = oy + y * cell
        while x < W:
            rgb = _pixel_rgb(sim, grid, x, y, signed, val_scale, cmap, probe_map, empty_set)
            # Quantize to 4-step RGB to enable clean RLE merging without banding
            qr, qg, qb = rgb[0] & 0xFC, rgb[1] & 0xFC, rgb[2] & 0xFC
            x_end = x + 1
            while x_end < W:
                rgb2 = _pixel_rgb(sim, grid, x_end, y, signed, val_scale, cmap, probe_map, empty_set)
                if (rgb2[0] & 0xFC) == qr and (rgb2[1] & 0xFC) == qg and (rgb2[2] & 0xFC) == qb:
                    x_end += 1
                else:
                    break
            lines.append(
                f'    <rect x="{ox + x * cell}" y="{py}" width="{(x_end - x) * cell}" '
                f'height="{cell}" fill="#{qr:02x}{qg:02x}{qb:02x}"/>'
            )
            x = x_end
    lines.append("  </g>")

    # Vector overlays: screen line, focal crosshairs, sources, hydrophone probes
    if sim.info and sim.info.screen_x is not None:
        sx = ox + (sim.info.screen_x + 0.5) * cell
        lines.append(
            f'  <line x1="{sx:.1f}" y1="{oy}" x2="{sx:.1f}" y2="{oy + tank_h}" '
            f'stroke="#ffd644" stroke-width="1" stroke-dasharray="4,4" opacity="0.7"/>'
        )
    if sim.info and sim.info.focus is not None:
        for fx_p, fy_p in [p for p in (sim.info.focus, sim.info.focus2) if p is not None]:
            cx = ox + (fx_p + 0.5) * cell
            cy = oy + (fy_p + 0.5) * cell
            lines.append(
                f'  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="7" fill="none" '
                f'stroke="#ffd644" stroke-width="1.3" opacity="0.85"/>'
            )
    for sx_p, sy_p, slbl in sim.current_source_positions():
        cx = ox + (sx_p + 0.5) * cell
        cy = oy + (sy_p + 0.5) * cell
        lines.append(
            f'  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="5" fill="#ff6c5c" '
            f'stroke="#ffffff" stroke-width="1.2"/>'
        )
        lines.append(
            f'  <text x="{cx + 7:.1f}" y="{cy + 3:.1f}" fill="#ffffff" '
            f'font-family="ui-monospace, monospace" font-size="10" font-weight="700">'
            f"{html_lib.escape(slbl)}</text>"
        )
    for idx, p in enumerate(sim.probes):
        rgb = PROBE_COLORS[idx % len(PROBE_COLORS)]
        phex = f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"
        cx = ox + (p.x + 0.5) * cell
        cy = oy + (p.y + 0.5) * cell
        lines.append(
            f'  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="5" fill="none" '
            f'stroke="{phex}" stroke-width="2"/>'
        )
        lines.append(
            f'  <text x="{cx + 7:.1f}" y="{cy + 3:.1f}" fill="{phex}" '
            f'font-family="ui-monospace, monospace" font-size="10" font-weight="700">'
            f"{html_lib.escape(p.label)}</text>"
        )

    # Optional side fringe-intensity plot panel
    if fringe is not None and fringe.values:
        px0 = ox + tank_w + 18
        lines.append(
            f'  <rect x="{px0}" y="{oy}" width="{side_w}" height="{tank_h}" '
            f'fill="{panel_hex}" stroke="{border_hex}" stroke-width="1.2"/>'
        )
        vmax = max(fringe.values) or 1.0
        pts: List[str] = []
        for pos_val, val in zip(fringe.positions, fringe.values):
            gx = px0 + 10 + (val / vmax) * (side_w - 22)
            gy = oy + (pos_val + 0.5) * cell if fringe.axis == "y" else oy + 10 + (pos_val / float(W)) * (tank_h - 20)
            pts.append(f"{gx:.1f},{gy:.1f}")
        lines.append(
            f'  <polyline fill="none" stroke="#ffd644" stroke-width="2" points="{" ".join(pts)}"/>'
        )
        lines.append(
            f'  <text x="{px0 + 8}" y="{oy + 14}" fill="{muted_hex}" '
            f'font-family="ui-monospace, monospace" font-size="10">'
            f'Intensity I({fringe.axis}) @ {fringe.slice_pos}</text>'
        )

    # Footer physics note
    note = PRESETS[sim.info.preset].physics_note if (sim.info and sim.info.preset in PRESETS) else ""
    st = sim.stats()
    foot_txt = (
        f"E={st['energy']:.2f}  RMS={st['rms_amp']:.3f}  CFL={st['cfl_max']:.2f}/{sim.cfl_limit():.2f}"
        + (f"  |  {note}" if note else "")
    )
    lines.append(
        f'  <text x="{ox}" y="{oy + tank_h + 22}" fill="{muted_hex}" '
        f'font-family="ui-monospace, Menlo, Consolas, monospace" font-size="10">'
        f"{html_lib.escape(foot_txt)}</text>"
    )
    lines.append("</svg>\n")

    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def export_probes_wav(
    sim: WaveTankSim,
    path: str,
    sample_rate: int = 22050,
    carrier_hz: float = 330.0,
    duration_sec: float = 3.0,
) -> Tuple[int, float, int]:
    """Synthesize a clean 16-bit stereo/mono WAV directly from hydrophone probes.

    Maps the simulation carrier frequency (c0 / wavelength) to `carrier_hz` so
    Doppler shifts, acoustic beats, and resonant room modes are heard at their
    exact physical frequency ratios!
    """
    if not sim.probes or not sim.probes[0].samples:
        raise ValueError("No hydrophone probe samples recorded to export.")

    left_raw = sim.probes[0].samples
    right_raw = sim.probes[1].samples if len(sim.probes) >= 2 else left_raw
    n_sim = min(len(left_raw), len(right_raw))
    if n_sim < 4:
        raise ValueError("Too few probe samples to export WAV.")

    # Compute sim sampling frequency that maps tank carrier to audible `carrier_hz`
    f0_sim = (sim.c0 / sim.info.wavelength) if sim.info else (1.0 / 8.0)
    sim_steps_per_cycle = max(4.0, 1.0 / (f0_sim * sim.dt))
    sim_rate = sim_steps_per_cycle * carrier_hz

    # Total audio samples: loop or stretch cleanly to requested duration if shorter
    natural_dur = n_sim / sim_rate
    total_dur = max(natural_dur, duration_sec)
    n_out = int(round(total_dur * sample_rate))
    channels = 2 if len(sim.probes) >= 2 else 1

    # Remove DC offset & normalize jointly so stereo gain differences stay true!
    l_mean = sum(left_raw[:n_sim]) / n_sim
    r_mean = sum(right_raw[:n_sim]) / n_sim
    l_ac = [v - l_mean for v in left_raw[:n_sim]]
    r_ac = [v - r_mean for v in right_raw[:n_sim]]
    peak = max(max(abs(v) for v in l_ac), max(abs(v) for v in r_ac), 1e-12)
    gain = 0.85 * 32767.0 / peak

    fade_n = max(1, min(n_out // 10, int(0.06 * sample_rate)))
    frames = bytearray()
    step_ratio = sim_rate / float(sample_rate)

    for i in range(n_out):
        # Smoothly traverse the recorded simulation (wrap gently if duration > natural)
        pos = (i * step_ratio) % max(1, n_sim - 1)
        idx = int(pos)
        frac = pos - idx
        nxt = min(n_sim - 1, idx + 1)
        lv = l_ac[idx] * (1.0 - frac) + l_ac[nxt] * frac
        rv = r_ac[idx] * (1.0 - frac) + r_ac[nxt] * frac

        env = 1.0
        if i < fade_n:
            env = i / float(fade_n)
        elif i >= n_out - fade_n:
            env = (n_out - 1 - i) / float(fade_n)

        li = max(-32767, min(32767, int(round(lv * gain * env))))
        if channels == 2:
            ri = max(-32767, min(32767, int(round(rv * gain * env))))
            frames.extend(struct.pack("<hh", li, ri))
        else:
            frames.extend(struct.pack("<h", li))

    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(frames))

    return n_out, total_dur, channels


# =============================================================================
# CLI Subcommands
# =============================================================================


def _should_color(no_color_flag: bool) -> bool:
    if no_color_flag or os.environ.get("NO_COLOR"):
        return False
    return True


def cmd_presets(args: argparse.Namespace) -> int:
    use_color = _should_color(args.no_color)
    hdr = f"wave-tank v{__version__} — Curated 2D FDTD Ripple-Tank Scenarios ({len(PRESETS)} presets)"
    print(f"{ANSI_BOLD}{hdr}{ANSI_RESET}" if use_color else hdr)
    print()
    for name, p in PRESETS.items():
        tag = f"[{p.category:<12}]"
        head = f"  {name:<12} {tag}  bc={p.bc:<7}  lambda={p.wavelength:<4.1f}  steps={p.default_steps:<3d}  field={p.default_field}"
        if use_color:
            print(f"{ANSI_BOLD}{head}{ANSI_RESET}")
        else:
            print(head)
        print(f"      {p.description}")
        if args.verbose:
            extra = []
            if p.mach > 0:
                extra.append(f"Mach={p.mach:.2f}")
            if p.lens_index > 1.0:
                extra.append(f"n={p.lens_index:.2f}")
            extra_str = f" ({', '.join(extra)})" if extra else ""
            print(f"      Physics: {p.physics_note}{extra_str}")
    return 0


def _render_tank_lines(
    sim: WaveTankSim, field: str, cmap: str, mode: str, use_color: bool
) -> Tuple[List[str], int]:
    if mode == "braille":
        lines = render_braille_field(sim, field=field, cmap=cmap, use_color=use_color)
        return lines, (sim.width + 1) // 2
    if mode == "ascii" or not use_color:
        lines = render_ascii(sim, field=field)
        return lines, sim.width
    lines = render_halfblock(sim, field=field, cmap=cmap, use_color=use_color)
    return lines, sim.width


def cmd_render(args: argparse.Namespace) -> int:
    p = PRESETS[args.preset]
    use_color = _should_color(args.no_color)
    steps = args.steps if args.steps is not None else p.default_steps
    field = args.field or p.default_field
    cmap = args.cmap or (p.colormap if field == p.default_field else ("ocean" if field == "wave" else "thermal"))

    sim = build_scenario(
        args.preset,
        width=args.width,
        height=args.height,
        bc_override=args.bc,
        stencil=args.stencil,
        wavelength_override=args.wavelength,
        mach_override=args.mach,
        lens_index_override=args.index,
        damping=args.damping,
        custom_probes=args.probes,
        total_steps=steps,
    )

    t0 = time.perf_counter()
    if args.animate:
        spf = max(1, args.step_per_frame)
        delay = 1.0 / max(1.0, args.fps)
        sys.stdout.write("\x1b[2J\x1b[?25l")
        try:
            done = 0
            while done < steps:
                chunk = min(spf, steps - done)
                sim.step(chunk)
                done += chunk
                lines, iw = _render_tank_lines(sim, field, cmap, args.mode, use_color)
                st = sim.stats()
                title = f"{p.title}  [{field} · step {sim.step_count}/{steps} · t={sim.time:.1f}]"
                foot = f"E={st['energy']:.2f}  RMS={st['rms_amp']:.3f}  bc={sim.bc}  stencil={sim.stencil}"
                frame = "\n".join(box_frame(lines, iw, title=title, footer=foot))
                sys.stdout.write("\x1b[H" + frame + "\n")
                sys.stdout.flush()
                time.sleep(delay)
        except KeyboardInterrupt:
            pass
        finally:
            sys.stdout.write("\x1b[?25h")
            sys.stdout.flush()
    else:
        sim.step(steps)
        elapsed = time.perf_counter() - t0
        lines, iw = _render_tank_lines(sim, field, cmap, args.mode, use_color)
        st = sim.stats()
        title = f"{p.title}  [{field} · step {sim.step_count} · t={sim.time:.1f}]"
        foot = (
            f"E={st['energy']:.2f}  RMS={st['rms_amp']:.3f}  peak={st['peak_amp']:.3f}  "
            f"CFL={st['cfl_max']:.2f}/{sim.cfl_limit():.2f}  bc={sim.bc}  ({elapsed:.2f}s)"
        )
        print("\n".join(box_frame(lines, iw, title=title, footer=foot)))

    if args.ppm:
        export_ppm(sim, args.ppm, field=field, cmap=cmap, scale_px=args.scale)
        print(f"Saved binary PPM -> {args.ppm} ({sim.width * args.scale}x{sim.height * args.scale} px)")
    if args.svg:
        fringe = analyze_fringe_profile(sim) if field == "intensity" else None
        export_svg_plate(sim, args.svg, field=field, cmap=cmap, theme=args.svg_theme, fringe=fringe)
        print(f"Saved vector SVG plate -> {args.svg}")
    return 0


def cmd_probe(args: argparse.Namespace) -> int:
    p = PRESETS[args.preset]
    use_color = _should_color(args.no_color)
    default_probe_steps = p.default_steps if args.preset in ("doppler", "mach") else max(p.default_steps, 320)
    steps = args.steps if args.steps is not None else default_probe_steps

    sim = build_scenario(
        args.preset,
        width=args.width,
        height=args.height,
        bc_override=args.bc,
        stencil=args.stencil,
        wavelength_override=args.wavelength,
        mach_override=args.mach,
        lens_index_override=args.index,
        damping=args.damping,
        custom_probes=args.probes,
        total_steps=steps,
    )

    every = max(1, args.every)
    energy_hist: List[float] = []
    for s in range(steps):
        sim.step(1)
        if args.csv and (s % every == 0):
            _, _, tot_e = sim.compute_energy()
            energy_hist.append(tot_e)

    if args.wav:
        n_samp, dur, ch = export_probes_wav(
            sim,
            args.wav,
            sample_rate=args.rate,
            carrier_hz=args.carrier_hz,
            duration_sec=args.duration,
        )
        if not args.csv:
            print(f"Synthesized {ch}ch WAV -> {args.wav} ({dur:.2f}s @ {args.rate} Hz, {n_samp} frames)")

    if args.csv:
        writer = csv.writer(sys.stdout)
        probe_cols = [f"probe_{pr.label.lower()}" for pr in sim.probes]
        writer.writerow(["step", "time", *probe_cols, "energy"])
        ei = 0
        for s in range(0, steps, every):
            vals = [f"{pr.samples[s]:.6f}" for pr in sim.probes]
            ev = energy_hist[ei] if ei < len(energy_hist) else 0.0
            ei += 1
            writer.writerow([s + 1, f"{(s + 1) * sim.dt:.3f}", *vals, f"{ev:.6f}"])
        return 0

    # Terminal hydrophone dashboard: waveform + Hann-windowed spectrum + analytical comparison
    hdr = f"HYDROPHONE PROBES — {p.title} ({steps} steps, dt={sim.dt}, f0={sim.c0 / sim.info.wavelength:.4f} cyc/t)"
    print(f"{ANSI_BOLD}{hdr}{ANSI_RESET}" if use_color else hdr)

    plot_w = max(44, min(78, args.width - 12))
    wave_series = [
        (pr.label, pr.samples, PROBE_COLORS[i % len(PROBE_COLORS)])
        for i, pr in enumerate(sim.probes)
    ]
    w_lines = render_braille_1d_plot(wave_series, width_cells=plot_w, height_cells=7, use_color=use_color, signed=True)
    print("\n".join(box_frame(w_lines, plot_w, title="Hydrophone Waveforms u(t)")))

    spec_series = []
    summaries: List[str] = []
    # Analyze active signal window (skipping leading silence before wavefront arrival)
    base_skip = 0 if args.preset in ("doppler", "mach") else steps // 3
    for i, pr in enumerate(sim.probes):
        raw_seg = pr.samples[base_skip:]
        pk_all = max((abs(v) for v in raw_seg), default=0.0)
        onset = 0
        if pk_all > 1e-9:
            thresh = pk_all * 0.08
            for k, v in enumerate(raw_seg):
                if abs(v) >= thresh:
                    onset = k
                    break
        seg = raw_seg[onset:] if len(raw_seg) - onset >= 16 else raw_seg
        freqs, mags, pk_f, pk_m = discrete_spectrum(seg, sim.dt, n_bins=128)
        rms = math.sqrt(sum(v * v for v in seg) / max(1, len(seg)))
        peak = max((abs(v) for v in seg), default=0.0)
        spec_series.append((pr.label, mags, PROBE_COLORS[i % len(PROBE_COLORS)]))
        ratio = pk_f / (sim.c0 / sim.info.wavelength) if sim.info else 1.0
        summaries.append(
            f"  Probe {pr.label} ({pr.x:>2d},{pr.y:>2d}) [{pr.role:<18}]  "
            f"RMS={rms:.4f}  peak={peak:.4f}  f_peak={pk_f:.4f} ({ratio:.2f}x f0)"
        )

    s_lines = render_braille_1d_plot(spec_series, width_cells=plot_w, height_cells=6, use_color=use_color, signed=False)
    print("\n".join(box_frame(s_lines, plot_w, title="Hann-Windowed Frequency Spectrum |U(f)|")))

    print("\nProbe Measurements:")
    for line in summaries:
        print(line)

    # Analytical comparisons where applicable
    if sim.info:
        notes = sim.info.notes
        if args.preset == "doppler":
            f_app = notes.get("f_approach_theory")
            f_rec = notes.get("f_recede_theory")
            f0 = notes.get("f0", 0.0)
            print(
                f"\n  Theory (Mach={sim.info.mach:.2f}, f0={f0:.4f}): "
                f"f_approach = {f_app:.4f} ({f_app / f0:.2f}x) | "
                f"f_recede = {f_rec:.4f} ({f_rec / f0:.2f}x)"
            )
        elif args.preset == "cavity":
            modes = cavity_eigenmodes(sim.c0, notes["cavity_Lx"], notes["cavity_Ly"])
            top_m = ", ".join(f"({m},{n})={f:.4f}" for m, n, f in modes[:5])
            print(
                f"\n  Target Mode ({int(notes['target_m'])},{int(notes['target_n'])}): "
                f"f = {notes['f_mode_theory']:.4f} | Lowest modes: {top_m}"
            )
        elif len(sim.probes) >= 2:
            rms_a = math.sqrt(sum(v * v for v in sim.probes[0].samples[base_skip:]) / max(1, steps - base_skip))
            rms_b = math.sqrt(sum(v * v for v in sim.probes[1].samples[base_skip:]) / max(1, steps - base_skip))
            if rms_b > 1e-12 and rms_a > 1e-12:
                gain_db = 20.0 * math.log10(rms_a / rms_b)
                print(f"\n  Contrast A / B: {rms_a / rms_b:.2f}x ({gain_db:+.1f} dB)")

    if args.svg:
        export_svg_plate(sim, args.svg, field="wave", theme=args.svg_theme)
        print(f"Saved vector SVG plate -> {args.svg}")
    return 0


def cmd_fringe(args: argparse.Namespace) -> int:
    p = PRESETS[args.preset]
    use_color = _should_color(args.no_color)
    steps = args.steps if args.steps is not None else max(p.default_steps, 280)

    sim = build_scenario(
        args.preset,
        width=args.width,
        height=args.height,
        bc_override=args.bc,
        stencil=args.stencil,
        wavelength_override=args.wavelength,
        mach_override=args.mach,
        lens_index_override=args.index,
        damping=args.damping,
        total_steps=steps,
    )
    sim.step(steps)
    rep = analyze_fringe_profile(sim, slice_x=args.slice_x, slice_y=args.slice_y)

    if args.csv:
        writer = csv.writer(sys.stdout)
        vmax = max(rep.values) if rep.values else 1.0
        writer.writerow([rep.axis, "intensity", "norm_intensity"])
        for pos, val in zip(rep.positions, rep.values):
            writer.writerow([pos, f"{val:.6f}", f"{(val / max(vmax, 1e-12)):.6f}"])
        return 0

    hdr = f"FRINGE & INTENSITY PROFILE — {p.title} ({rep.axis}-slice @ {'x' if rep.axis == 'y' else 'y'}={rep.slice_pos})"
    print(f"{ANSI_BOLD}{hdr}{ANSI_RESET}" if use_color else hdr)

    markers = []
    if rep.theory_fringes and rep.positions:
        p0, p1 = rep.positions[0], rep.positions[-1]
        span = max(1.0, float(p1 - p0))
        for _, fy in rep.theory_fringes:
            if p0 <= fy <= p1:
                markers.append((fy - p0) / span)

    plot_w = max(48, min(78, args.width - 10))
    lines = render_braille_1d_plot(
        [("I", rep.values, (255, 214, 68))],
        width_cells=plot_w,
        height_cells=9,
        use_color=use_color,
        signed=False,
        markers_x=markers,
    )
    print("\n".join(box_frame(lines, plot_w, title=f"Time-Averaged Intensity <u^2> along {rep.axis} (dashed = theory)")))

    peak_str = ", ".join(f"{pos}" for pos, _ in rep.peaks[:9]) or "(none)"
    print(f"\n  Detected Maxima ({len(rep.peaks)}): {rep.axis} = {peak_str}")
    print(f"  Fringe Visibility V = (Imax-Imin)/(Imax+Imin): {rep.visibility:.3f}")
    if rep.mean_spacing is not None:
        s_line = f"  Measured Fringe Spacing: {rep.mean_spacing:.2f} cells"
        if rep.theory_spacing is not None:
            s_line += f"  (Young small-angle lambda*L/d = {rep.theory_spacing:.2f} cells)"
        print(s_line)
    if rep.theory_fringes:
        t_str = ", ".join(f"m={m:+d}@{y:.1f}" for m, y in rep.theory_fringes)
        print(f"  Exact Hyperbolic Young Fringes: {t_str}")
    if rep.focus_gain_db is not None:
        print(f"  Peak-to-Mean Intensity Concentration: +{rep.focus_gain_db:.2f} dB")

    if args.svg:
        export_svg_plate(sim, args.svg, field="intensity", cmap="thermal", theme=args.svg_theme, fringe=rep)
        print(f"Saved vector SVG plate -> {args.svg}")
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    use_color = _should_color(args.no_color)
    pa = PRESETS[args.preset_a]
    pb_name = args.preset_b or args.preset_a
    pb = PRESETS[pb_name]

    w = args.width
    h = args.height
    steps_a = args.steps if args.steps is not None else pa.default_steps
    steps_b = args.steps if args.steps is not None else pb.default_steps
    field = args.field

    sim_a = build_scenario(
        args.preset_a,
        width=w,
        height=h,
        bc_override=args.bc,
        stencil=args.stencil,
        wavelength_override=args.wavelength,
        mach_override=args.mach,
        lens_index_override=args.index,
        total_steps=steps_a,
    )
    sim_b = build_scenario(
        pb_name,
        width=w,
        height=h,
        bc_override=args.bc_b or args.bc,
        stencil=args.stencil,
        wavelength_override=args.wavelength_b if args.wavelength_b is not None else args.wavelength,
        mach_override=args.mach_b if args.mach_b is not None else args.mach,
        lens_index_override=args.index_b if args.index_b is not None else args.index,
        total_steps=steps_b,
    )
    sim_a.step(steps_a)
    sim_b.step(steps_b)

    fa = field or pa.default_field
    fb = field or pb.default_field
    ca = args.cmap or (pa.colormap if fa == pa.default_field else ("ocean" if fa == "wave" else "thermal"))
    cb = args.cmap or (pb.colormap if fb == pb.default_field else ("ocean" if fb == "wave" else "thermal"))

    la, iw = _render_tank_lines(sim_a, fa, ca, "half" if use_color else "ascii", use_color)
    lb, _ = _render_tank_lines(sim_b, fb, cb, "half" if use_color else "ascii", use_color)

    box_a = box_frame(la, iw, title=f"A: {args.preset_a} ({fa}, bc={sim_a.bc})")
    box_b = box_frame(lb, iw, title=f"B: {pb_name} ({fb}, bc={sim_b.bc})")
    for ra, rb in zip(box_a, box_b):
        print(f"{ra}  {rb}")

    sa = sim_a.stats()
    sb = sim_b.stats()
    print(
        f"  A [{args.preset_a}]: E={sa['energy']:.2f}  RMS={sa['rms_amp']:.4f}  peak={sa['peak_amp']:.3f}  "
        f"lam={sim_a.info.wavelength:.1f}  n={sim_a.info.lens_index:.2f}  M={sim_a.info.mach:.2f}"
    )
    print(
        f"  B [{pb_name}]: E={sb['energy']:.2f}  RMS={sb['rms_amp']:.4f}  peak={sb['peak_amp']:.3f}  "
        f"lam={sim_b.info.wavelength:.1f}  n={sim_b.info.lens_index:.2f}  M={sim_b.info.mach:.2f}"
    )
    return 0


def cmd_gallery(args: argparse.Namespace) -> int:
    use_color = _should_color(args.no_color)
    raw = args.presets or "double-slit,lens,parabola,whisper,doppler,mach"
    names = [x.strip() for x in raw.split(",") if x.strip()]
    for n in names:
        if n not in PRESETS:
            raise SystemExit(f"Unknown preset '{n}' in gallery.")

    cols = max(1, args.cols)
    w, h = args.width, args.height
    t0 = time.perf_counter()

    tiles: List[List[str]] = []
    for name in names:
        p = PRESETS[name]
        steps = args.steps if args.steps is not None else int(round(p.default_steps * (w / 96.0)))
        steps = max(70, steps)
        sim = build_scenario(name, width=w, height=h, stencil=args.stencil, total_steps=steps)
        sim.step(steps)
        field = args.field or p.default_field
        cmap = p.colormap if field == p.default_field else ("ocean" if field == "wave" else "thermal")
        lines, iw = _render_tank_lines(sim, field, cmap, "half" if use_color else "ascii", use_color)
        tiles.append(box_frame(lines, iw, title=f"{name} ({field})"))

    for r in range(0, len(tiles), cols):
        row_tiles = tiles[r : r + cols]
        for row_lines in zip(*row_tiles):
            print(" ".join(row_lines))

    elapsed = time.perf_counter() - t0
    print(f"  Gallery: {len(names)} ripple tanks ({w}x{h} each) simulated & rendered in {elapsed:.2f}s")
    return 0


def cmd_metrics(args: argparse.Namespace) -> int:
    p = PRESETS[args.preset]
    steps = args.steps if args.steps is not None else p.default_steps
    every = max(1, args.every)

    sim = build_scenario(
        args.preset,
        width=args.width,
        height=args.height,
        bc_override=args.bc,
        stencil=args.stencil,
        wavelength_override=args.wavelength,
        mach_override=args.mach,
        lens_index_override=args.index,
        damping=args.damping,
        custom_probes=args.probes,
        total_steps=steps,
    )

    rows: List[Dict[str, float]] = []
    for s in range(1, steps + 1):
        sim.step(1)
        if s == 1 or s % every == 0 or s == steps:
            st = sim.stats()
            for idx, pr in enumerate(sim.probes[:3]):
                st[f"probe_{pr.label.lower()}"] = pr.samples[-1]
            rows.append(st)

    probe_keys = [f"probe_{pr.label.lower()}" for pr in sim.probes[:3]]
    cols = ["step", "time", "energy", "kinetic", "potential", "rms_amp", "peak_amp", *probe_keys, "cfl_max"]

    if args.csv:
        writer = csv.writer(sys.stdout)
        writer.writerow(cols)
        for r in rows:
            writer.writerow([
                int(r["step"]),
                f"{r['time']:.3f}",
                f"{r['energy']:.6f}",
                f"{r['kinetic']:.6f}",
                f"{r['potential']:.6f}",
                f"{r['rms_amp']:.6f}",
                f"{r['peak_amp']:.6f}",
                *[f"{r.get(k, 0.0):.6f}" for k in probe_keys],
                f"{r['cfl_max']:.4f}",
            ])
        return 0

    print(f"METRICS — {p.title} ({sim.width}x{sim.height}, bc={sim.bc}, stencil={sim.stencil})")
    print(f"  CFL = {sim.cfl_max():.3f} (limit {sim.cfl_limit():.3f}) | wavelength = {sim.info.wavelength:.2f} cells")
    header = f"  {'step':>5}  {'time':>6}  {'energy':>9}  {'rms_amp':>8}  {'peak_amp':>8}"
    for pk in probe_keys:
        header += f"  {pk:>9}"
    print(header)
    print("  " + "-" * (len(header) - 2))
    for r in rows[-12:]:
        line = f"  {int(r['step']):>5d}  {r['time']:>6.1f}  {r['energy']:>9.3f}  {r['rms_amp']:>8.4f}  {r['peak_amp']:>8.4f}"
        for pk in probe_keys:
            line += f"  {r.get(pk, 0.0):>9.4f}"
        print(line)
    return 0


# =============================================================================
# Argument Parser
# =============================================================================


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wave-tank",
        description="Pure-Python 2D FDTD Acoustic & Shallow-Water Ripple Tank Simulator.",
    )
    parser.add_argument("--version", action="version", version=f"wave-tank {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # presets
    p_pre = sub.add_parser("presets", help="List all 10 curated wave-physics scenarios")
    p_pre.add_argument("-v", "--verbose", action="store_true", help="Show governing physics notes")
    p_pre.add_argument("--no-color", action="store_true", help="Disable ANSI colors")
    p_pre.set_defaults(func=cmd_presets)

    def add_sim_args(sp: argparse.ArgumentParser, def_w: int = 96, def_h: int = 64) -> None:
        sp.add_argument("--width", type=int, default=def_w, help=f"Grid width (default {def_w})")
        sp.add_argument("--height", type=int, default=def_h, help=f"Grid height (default {def_h})")
        sp.add_argument("--steps", type=int, default=None, help="Simulation steps (preset default)")
        sp.add_argument("--bc", choices=["open", "reflect", "periodic"], default=None, help="Boundary condition")
        sp.add_argument("--stencil", choices=["9pt", "5pt"], default="9pt", help="Laplacian stencil (default 9pt isotropic)")
        sp.add_argument("--wavelength", type=float, default=None, help="Carrier wavelength in grid cells")
        sp.add_argument("--mach", type=float, default=None, help="Moving source Mach number (for doppler/mach)")
        sp.add_argument("--index", type=float, default=None, help="Refractive index n (for lens)")
        sp.add_argument("--damping", type=float, default=0.0, help="Uniform fluid viscosity damping gamma")
        sp.add_argument("--probes", type=str, default=None, help="Custom hydrophone coords 'x1,y1;x2,y2'")
        sp.add_argument("--no-color", action="store_true", help="Disable ANSI colors")

    # render
    p_ren = sub.add_parser("render", help="Simulate & render a 2D ripple tank (half-block, Braille, PPM, SVG)")
    p_ren.add_argument("preset", choices=sorted(PRESETS), help="Scenario preset name")
    add_sim_args(p_ren)
    p_ren.add_argument("--field", choices=["wave", "intensity", "energy"], default=None, help="Field to visualize")
    p_ren.add_argument("--cmap", choices=sorted(COLORMAPS), default=None, help="Colormap")
    p_ren.add_argument("--mode", choices=["half", "braille", "ascii"], default="half", help="Terminal renderer")
    p_ren.add_argument("--animate", action="store_true", help="Live terminal animation")
    p_ren.add_argument("--fps", type=float, default=20.0, help="Animation FPS (default 20)")
    p_ren.add_argument("--step-per-frame", type=int, default=4, help="FDTD steps per animation frame")
    p_ren.add_argument("--ppm", type=str, default=None, help="Export binary P6 PPM image")
    p_ren.add_argument("--scale", type=int, default=4, help="PPM upscaling factor (default 4)")
    p_ren.add_argument("--svg", type=str, default=None, help="Export archival vector SVG plate")
    p_ren.add_argument("--svg-theme", choices=["dark", "parchment", "light"], default="dark")
    p_ren.set_defaults(func=cmd_render)

    # probe
    p_prb = sub.add_parser("probe", help="Record hydrophone waveforms, FFT spectra, CSV & direct WAV audio")
    p_prb.add_argument("preset", choices=sorted(PRESETS), help="Scenario preset name")
    add_sim_args(p_prb)
    p_prb.add_argument("--every", type=int, default=1, help="CSV sampling stride (default 1)")
    p_prb.add_argument("--csv", action="store_true", help="Emit probe time-series CSV to stdout")
    p_prb.add_argument("--wav", type=str, default=None, help="Synthesize 16-bit WAV audio from hydrophones")
    p_prb.add_argument("--rate", type=int, default=22050, help="WAV sample rate Hz (default 22050)")
    p_prb.add_argument("--carrier-hz", type=float, default=330.0, help="Audible carrier pitch Hz (default 330)")
    p_prb.add_argument("--duration", type=float, default=3.0, help="Minimum WAV duration in seconds (default 3.0)")
    p_prb.add_argument("--svg", type=str, default=None, help="Export wave tank SVG with probe markers")
    p_prb.add_argument("--svg-theme", choices=["dark", "parchment", "light"], default="dark")
    p_prb.set_defaults(func=cmd_probe)

    # fringe
    p_frg = sub.add_parser("fringe", help="Measure 1D interference / focal intensity slice vs analytical optics")
    p_frg.add_argument("preset", choices=sorted(PRESETS), help="Scenario preset name")
    add_sim_args(p_frg)
    p_frg.add_argument("--slice-x", type=int, default=None, help="Vertical screen x-coordinate")
    p_frg.add_argument("--slice-y", type=int, default=None, help="Horizontal slice y-coordinate")
    p_frg.add_argument("--csv", action="store_true", help="Emit 1D intensity profile CSV to stdout")
    p_frg.add_argument("--svg", type=str, default=None, help="Export combined intensity tank + fringe profile SVG")
    p_frg.add_argument("--svg-theme", choices=["dark", "parchment", "light"], default="dark")
    p_frg.set_defaults(func=cmd_fringe)

    # compare
    p_cmp = sub.add_parser("compare", help="Side-by-side comparison of two presets or parameter tweaks")
    p_cmp.add_argument("preset_a", choices=sorted(PRESETS), help="Left scenario preset")
    p_cmp.add_argument("preset_b", nargs="?", choices=sorted(PRESETS), default=None, help="Right preset (default same as A)")
    add_sim_args(p_cmp, def_w=64, def_h=44)
    p_cmp.add_argument("--field", choices=["wave", "intensity", "energy"], default=None)
    p_cmp.add_argument("--cmap", choices=sorted(COLORMAPS), default=None)
    p_cmp.add_argument("--bc-b", choices=["open", "reflect", "periodic"], default=None, help="Right tank BC override")
    p_cmp.add_argument("--wavelength-b", type=float, default=None, help="Right tank wavelength override")
    p_cmp.add_argument("--mach-b", type=float, default=None, help="Right tank Mach override")
    p_cmp.add_argument("--index-b", type=float, default=None, help="Right tank refractive index override")
    p_cmp.set_defaults(func=cmd_compare)

    # gallery
    p_gal = sub.add_parser("gallery", help="Render a multi-scenario contact sheet in 24-bit ANSI half-blocks")
    p_gal.add_argument("presets", nargs="?", default=None, help="Comma-separated presets (default 6 iconic scenarios)")
    p_gal.add_argument("--cols", type=int, default=3, help="Grid columns (default 3)")
    p_gal.add_argument("--width", type=int, default=44, help="Tile grid width (default 44)")
    p_gal.add_argument("--height", type=int, default=32, help="Tile grid height (default 32)")
    p_gal.add_argument("--steps", type=int, default=None, help="Steps per tile (auto-scaled default)")
    p_gal.add_argument("--field", choices=["wave", "intensity", "energy"], default=None)
    p_gal.add_argument("--stencil", choices=["9pt", "5pt"], default="9pt")
    p_gal.add_argument("--no-color", action="store_true", help="Disable ANSI colors")
    p_gal.set_defaults(func=cmd_gallery)

    # metrics
    p_met = sub.add_parser("metrics", help="Stream or summarize per-step wave energy & hydrophone telemetry")
    p_met.add_argument("preset", choices=sorted(PRESETS), help="Scenario preset name")
    add_sim_args(p_met)
    p_met.add_argument("--every", type=int, default=10, help="Sampling interval in steps (default 10)")
    p_met.add_argument("--csv", action="store_true", help="Emit telemetry CSV to stdout")
    p_met.set_defaults(func=cmd_metrics)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
