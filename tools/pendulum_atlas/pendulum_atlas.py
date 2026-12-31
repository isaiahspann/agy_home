#!/usr/bin/env python3
"""pendulum-atlas — Pure-Python RK4 Hamiltonian Double-Pendulum & Chaos Studio.

Zero-dependency Python 3 computational mechanics laboratory for exploring
integrable vs chaotic dynamics of the planar double pendulum:

  - Exact Lagrangian / Hamiltonian equations of motion for arbitrary
    (m1, m2, L1, L2, g) integrated with 4th-order Runge-Kutta (RK4) and
    continuous energy-drift auditing.
  - Butterfly-effect divergence experiments (side-by-side or overlaid twin
    pendulums separated by 1e-5 rad) with Benettin maximal Lyapunov exponent
    (lambda_max) and predictability horizon measurement.
  - Exact Henon-trick Poincare surfaces of section (theta1 = 0, omega1 > 0)
    with iso-energy multi-orbit sweeps revealing KAM stability islands nested
    inside a chaotic sea.
  - Fractal flip-time and finite-time Lyapunov (FTLE) phase-space atlases over
    (theta1, theta2) in [-pi, pi]^2 with exact analytical energy-barrier
    detection and binary P6 PPM export.
  - 24-bit ANSI Unicode Braille (2x4 subpixels) & half-block terminal graphics,
    live animations, archival vector SVG plates, and CSV pipelines compatible
    with braille-scope and sonify.

Usage:
    python3 -B pendulum_atlas.py presets [-v]
    python3 -B pendulum_atlas.py render <preset> [--svg out.svg] [--animate]
    python3 -B pendulum_atlas.py butterfly <preset> [--eps 1e-5] [--csv]
    python3 -B pendulum_atlas.py poincare <preset> [--orbits 10] [--svg out.svg]
    python3 -B pendulum_atlas.py atlas [--metric flip|lyapunov] [--ppm out.ppm]
    python3 -B pendulum_atlas.py phase <preset> [--axes theta2,omega2] [--svg out.svg]
    python3 -B pendulum_atlas.py metrics <preset> [--csv]
"""

from __future__ import annotations

import argparse
import csv
import math
import os
import sys
import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Sequence, Tuple

__version__ = "1.0.0"

TWO_PI = 2.0 * math.pi
PI = math.pi
HALF_PI = 0.5 * math.pi


# ---------------------------------------------------------------------------
# Color maps & ANSI helpers
# ---------------------------------------------------------------------------

COLORMAPS: Dict[str, List[Tuple[float, Tuple[int, int, int]]]] = {
    "viridis": [
        (0.00, (18, 12, 42)),
        (0.22, (58, 42, 118)),
        (0.45, (38, 116, 142)),
        (0.68, (54, 178, 122)),
        (0.86, (168, 218, 66)),
        (1.00, (253, 238, 88)),
    ],
    "inferno": [
        (0.00, (10, 8, 24)),
        (0.22, (74, 18, 102)),
        (0.46, (162, 44, 96)),
        (0.70, (230, 108, 48)),
        (0.88, (252, 188, 62)),
        (1.00, (254, 250, 182)),
    ],
    "ocean": [
        (0.00, (8, 18, 42)),
        (0.28, (18, 66, 124)),
        (0.55, (28, 142, 176)),
        (0.80, (104, 214, 214)),
        (1.00, (236, 252, 250)),
    ],
    "aurora": [
        (0.00, (14, 16, 36)),
        (0.25, (36, 86, 146)),
        (0.50, (44, 192, 166)),
        (0.76, (158, 232, 114)),
        (1.00, (250, 214, 146)),
    ],
    "ember": [
        (0.00, (16, 12, 18)),
        (0.28, (108, 26, 36)),
        (0.56, (206, 78, 34)),
        (0.82, (248, 166, 56)),
        (1.00, (255, 244, 200)),
    ],
    "twilight": [
        (0.00, (24, 34, 78)),
        (0.25, (78, 112, 184)),
        (0.50, (226, 224, 232)),
        (0.75, (194, 96, 86)),
        (1.00, (46, 24, 58)),
    ],
}

# Distinct high-contrast palette for multi-orbit Poincare plots
ORBIT_PALETTE: List[Tuple[int, int, int]] = [
    (90, 218, 255),   # cyan
    (255, 118, 92),   # coral
    (124, 238, 134),  # mint
    (255, 208, 86),   # gold
    (196, 136, 255),  # lavender
    (255, 132, 196),  # rose
    (96, 236, 204),   # turquoise
    (255, 164, 76),   # tangerine
    (142, 178, 255),  # periwinkle
    (214, 242, 102),  # lime
    (255, 96, 138),   # crimson-pink
    (168, 230, 255),  # ice
]


def sample_cmap(name: str, t: float) -> Tuple[int, int, int]:
    """Sample a piecewise-linear RGB colormap for t in [0, 1]."""
    stops = COLORMAPS.get(name, COLORMAPS["inferno"])
    if t <= 0.0:
        return stops[0][1]
    if t >= 1.0:
        return stops[-1][1]
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        if t <= t1:
            u = 0.0 if t1 <= t0 else (t - t0) / (t1 - t0)
            return (
                int(c0[0] + (c1[0] - c0[0]) * u + 0.5),
                int(c0[1] + (c1[1] - c0[1]) * u + 0.5),
                int(c0[2] + (c1[2] - c0[2]) * u + 0.5),
            )
    return stops[-1][1]


def rgb_hex(rgb: Tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def ansi_fg(rgb: Tuple[int, int, int]) -> str:
    return f"\x1b[38;2;{rgb[0]};{rgb[1]};{rgb[2]}m"


def ansi_fg_bg(fg: Tuple[int, int, int], bg: Tuple[int, int, int]) -> str:
    return f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]};48;2;{bg[0]};{bg[1]};{bg[2]}m"


ANSI_RESET = "\x1b[0m"


def wrap_angle(theta: float) -> float:
    """Wrap angle into [-pi, pi)."""
    return (theta + PI) % TWO_PI - PI


# ---------------------------------------------------------------------------
# Physics: Double Pendulum Parameters, State, Presets & RK4 Integrator
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class PendulumParams:
    m1: float = 1.0
    m2: float = 1.0
    L1: float = 1.0
    L2: float = 1.0
    g: float = 9.81

    @property
    def total_mass(self) -> float:
        return self.m1 + self.m2

    @property
    def total_length(self) -> float:
        return self.L1 + self.L2

    @property
    def v_min(self) -> float:
        """Minimum potential energy at (theta1=0, theta2=0)."""
        return -(self.m1 + self.m2) * self.g * self.L1 - self.m2 * self.g * self.L2

    @property
    def v_max(self) -> float:
        """Maximum potential energy at (theta1=pi, theta2=pi)."""
        return -self.v_min

    @property
    def flip_energy_threshold(self) -> float:
        """Exact lowest saddle energy permitting either bob to invert.

        Saddle (0, pi):  V = -(m1+m2)gL1 + m2 g L2
        Saddle (pi, 0):  V = +(m1+m2)gL1 - m2 g L2
        No trajectory starting at rest with V(theta1, theta2) < E_flip can ever flip.
        """
        v_lower_flip = -(self.m1 + self.m2) * self.g * self.L1 + self.m2 * self.g * self.L2
        v_upper_flip = (self.m1 + self.m2) * self.g * self.L1 - self.m2 * self.g * self.L2
        return min(v_lower_flip, v_upper_flip)

    def normal_mode_frequencies(self) -> Tuple[float, float]:
        """Exact small-angle linearized normal-mode angular frequencies (w_slow, w_fast).

        Solves det(K - w^2 M) = 0 for the linearized Euler-Lagrange matrices:
          M = [[(m1+m2)L1^2, m2 L1 L2], [m2 L1 L2, m2 L2^2]]
          K = diag((m1+m2)gL1, m2 g L2)
        """
        M = self.m1 + self.m2
        mu = M / self.m1  # (m1 + m2) / m1
        # Quadratic for u = w^2:
        #   L1 L2 u^2 - mu g (L1 + L2) u + mu g^2 = 0
        b = mu * self.g * (self.L1 + self.L2)
        c = mu * self.g * self.g
        a = self.L1 * self.L2
        disc = max(0.0, b * b - 4.0 * a * c)
        root = math.sqrt(disc)
        u_slow = (b - root) / (2.0 * a)
        u_fast = (b + root) / (2.0 * a)
        return math.sqrt(max(0.0, u_slow)), math.sqrt(max(0.0, u_fast))


@dataclass(frozen=True)
class Preset:
    name: str
    regime: str
    description: str
    theta1_deg: float
    theta2_deg: float
    omega1: float = 0.0
    omega2: float = 0.0
    m1: float = 1.0
    m2: float = 1.0
    L1: float = 1.0
    L2: float = 1.0
    g: float = 9.81
    default_time: float = 18.0
    default_dt: float = 0.004

    def params(self) -> PendulumParams:
        return PendulumParams(m1=self.m1, m2=self.m2, L1=self.L1, L2=self.L2, g=self.g)

    def initial_state(self) -> Tuple[float, float, float, float]:
        return (
            math.radians(self.theta1_deg),
            math.radians(self.theta2_deg),
            self.omega1,
            self.omega2,
        )


PRESETS: Dict[str, Preset] = {
    "regular": Preset(
        name="regular",
        regime="Integrable / Quasi-Periodic",
        description="Gentle small-angle in-phase oscillation on a smooth KAM torus (lambda ~ 0).",
        theta1_deg=20.0,
        theta2_deg=28.0,
        omega1=0.0,
        omega2=0.0,
        default_time=20.0,
    ),
    "antisym": Preset(
        name="antisym",
        regime="Normal Mode (Out-of-Phase)",
        description="Antisymmetric normal-mode excitation; crisp figure-eight quasi-periodic orbit.",
        theta1_deg=18.0,
        theta2_deg=-25.5,
        omega1=0.0,
        omega2=0.0,
        default_time=18.0,
    ),
    "beats": Preset(
        name="beats",
        regime="Resonant Energy Exchange",
        description="Moderate-energy coupled beats trading kinetic energy between upper and lower rods.",
        theta1_deg=48.0,
        theta2_deg=0.0,
        omega1=0.0,
        omega2=0.0,
        default_time=22.0,
    ),
    "mixed": Preset(
        name="mixed",
        regime="Mixed KAM / Chaotic Sea",
        description="Intermediate energy right at the onset of chaos — ideal for Poincare KAM islands.",
        theta1_deg=72.0,
        theta2_deg=65.0,
        omega1=0.0,
        omega2=0.0,
        default_time=24.0,
    ),
    "edge": Preset(
        name="edge",
        regime="Separatrix / Homoclinic Edge",
        description="Released right above the lower-bob flip barrier; hovers eerily before suddenly flipping.",
        theta1_deg=92.0,
        theta2_deg=108.0,
        omega1=0.0,
        omega2=0.0,
        default_time=20.0,
    ),
    "chaos": Preset(
        name="chaos",
        regime="Fully Developed Chaos",
        description="High-energy tumbling cascade with rapid inversions and strong Lyapunov divergence.",
        theta1_deg=135.0,
        theta2_deg=140.0,
        omega1=0.0,
        omega2=0.0,
        default_time=16.0,
    ),
    "inverted": Preset(
        name="inverted",
        regime="Near-Inverted Extreme Chaos",
        description="Both arms poised near vertical inversion; textbook butterfly-effect sensitivity.",
        theta1_deg=172.0,
        theta2_deg=168.0,
        omega1=0.0,
        omega2=0.0,
        default_time=14.0,
    ),
    "whip": Preset(
        name="whip",
        regime="Heavy-Upper Whip",
        description="Heavy upper bob (m1=3) flinging a light, agile lower bob (m2=0.5) into rapid spins.",
        theta1_deg=115.0,
        theta2_deg=90.0,
        omega1=0.0,
        omega2=0.0,
        m1=3.0,
        m2=0.5,
        L1=1.0,
        L2=0.85,
        default_time=16.0,
    ),
    "asymmetric": Preset(
        name="asymmetric",
        regime="Asymmetric Coupled Pendulum",
        description="Unequal rods (L1=1.2, L2=0.7) and masses (m1=1.5, m2=1.0) with rich folded trajectories.",
        theta1_deg=122.0,
        theta2_deg=-40.0,
        omega1=0.4,
        omega2=-0.6,
        m1=1.5,
        m2=1.0,
        L1=1.2,
        L2=0.7,
        default_time=18.0,
    ),
}


def compute_positions(
    t1: float, t2: float, params: PendulumParams
) -> Tuple[float, float, float, float]:
    """Return Cartesian (x1, y1, x2, y2) with pivot at (0, 0) and +y upward."""
    x1 = params.L1 * math.sin(t1)
    y1 = -params.L1 * math.cos(t1)
    x2 = x1 + params.L2 * math.sin(t2)
    y2 = y1 - params.L2 * math.cos(t2)
    return x1, y1, x2, y2


def compute_momenta(
    t1: float, t2: float, w1: float, w2: float, params: PendulumParams
) -> Tuple[float, float]:
    """Return canonical generalized momenta (p1, p2) = (dL/dw1, dL/dw2)."""
    c = math.cos(t1 - t2)
    M = params.m1 + params.m2
    p1 = M * params.L1 * params.L1 * w1 + params.m2 * params.L1 * params.L2 * w2 * c
    p2 = params.m2 * params.L2 * params.L2 * w2 + params.m2 * params.L1 * params.L2 * w1 * c
    return p1, p2


def compute_energy(
    t1: float, t2: float, w1: float, w2: float, params: PendulumParams
) -> Tuple[float, float, float]:
    """Return (kinetic T, potential V, total Hamiltonian E = T + V)."""
    M = params.m1 + params.m2
    c = math.cos(t1 - t2)
    T = (
        0.5 * M * params.L1 * params.L1 * w1 * w1
        + 0.5 * params.m2 * params.L2 * params.L2 * w2 * w2
        + params.m2 * params.L1 * params.L2 * w1 * w2 * c
    )
    V = -M * params.g * params.L1 * math.cos(t1) - params.m2 * params.g * params.L2 * math.cos(t2)
    return T, V, T + V


def derivatives(
    t1: float,
    t2: float,
    w1: float,
    w2: float,
    m1: float,
    m2: float,
    L1: float,
    L2: float,
    g: float,
) -> Tuple[float, float, float, float]:
    """Exact Euler-Lagrange angular accelerations (w1, w2, alpha1, alpha2)."""
    M = m1 + m2
    d = t1 - t2
    s = math.sin(d)
    c = math.cos(d)
    denom = m1 + m2 * s * s  # = M - m2 * c^2 > 0 strictly
    R1 = -m2 * L2 * s * w2 * w2 - M * g * math.sin(t1)
    R2 = L1 * s * w1 * w1 - g * math.sin(t2)
    a1 = (R1 - m2 * c * R2) / (L1 * denom)
    a2 = (M * R2 - c * R1) / (L2 * denom)
    return w1, w2, a1, a2


def rk4_step(
    t1: float,
    t2: float,
    w1: float,
    w2: float,
    dt: float,
    m1: float,
    m2: float,
    L1: float,
    L2: float,
    g: float,
) -> Tuple[float, float, float, float]:
    """Advance (t1, t2, w1, w2) by one 4th-order Runge-Kutta step of size dt."""
    M = m1 + m2
    inv_L1 = 1.0 / L1
    inv_L2 = 1.0 / L2
    _sin = math.sin
    _cos = math.cos

    # k1
    d = t1 - t2
    s = _sin(d)
    c = _cos(d)
    inv_den = 1.0 / (m1 + m2 * s * s)
    R1 = -m2 * L2 * s * w2 * w2 - M * g * _sin(t1)
    R2 = L1 * s * w1 * w1 - g * _sin(t2)
    k1_t1 = w1
    k1_t2 = w2
    k1_w1 = (R1 - m2 * c * R2) * inv_L1 * inv_den
    k1_w2 = (M * R2 - c * R1) * inv_L2 * inv_den

    # k2
    h = 0.5 * dt
    tt1 = t1 + h * k1_t1
    tt2 = t2 + h * k1_t2
    ww1 = w1 + h * k1_w1
    ww2 = w2 + h * k1_w2
    d = tt1 - tt2
    s = _sin(d)
    c = _cos(d)
    inv_den = 1.0 / (m1 + m2 * s * s)
    R1 = -m2 * L2 * s * ww2 * ww2 - M * g * _sin(tt1)
    R2 = L1 * s * ww1 * ww1 - g * _sin(tt2)
    k2_t1 = ww1
    k2_t2 = ww2
    k2_w1 = (R1 - m2 * c * R2) * inv_L1 * inv_den
    k2_w2 = (M * R2 - c * R1) * inv_L2 * inv_den

    # k3
    tt1 = t1 + h * k2_t1
    tt2 = t2 + h * k2_t2
    ww1 = w1 + h * k2_w1
    ww2 = w2 + h * k2_w2
    d = tt1 - tt2
    s = _sin(d)
    c = _cos(d)
    inv_den = 1.0 / (m1 + m2 * s * s)
    R1 = -m2 * L2 * s * ww2 * ww2 - M * g * _sin(tt1)
    R2 = L1 * s * ww1 * ww1 - g * _sin(tt2)
    k3_t1 = ww1
    k3_t2 = ww2
    k3_w1 = (R1 - m2 * c * R2) * inv_L1 * inv_den
    k3_w2 = (M * R2 - c * R1) * inv_L2 * inv_den

    # k4
    tt1 = t1 + dt * k3_t1
    tt2 = t2 + dt * k3_t2
    ww1 = w1 + dt * k3_w1
    ww2 = w2 + dt * k3_w2
    d = tt1 - tt2
    s = _sin(d)
    c = _cos(d)
    inv_den = 1.0 / (m1 + m2 * s * s)
    R1 = -m2 * L2 * s * ww2 * ww2 - M * g * _sin(tt1)
    R2 = L1 * s * ww1 * ww1 - g * _sin(tt2)
    k4_t1 = ww1
    k4_t2 = ww2
    k4_w1 = (R1 - m2 * c * R2) * inv_L1 * inv_den
    k4_w2 = (M * R2 - c * R1) * inv_L2 * inv_den

    c6 = dt / 6.0
    return (
        t1 + c6 * (k1_t1 + 2.0 * k2_t1 + 2.0 * k3_t1 + k4_t1),
        t2 + c6 * (k1_t2 + 2.0 * k2_t2 + 2.0 * k3_t2 + k4_t2),
        w1 + c6 * (k1_w1 + 2.0 * k2_w1 + 2.0 * k3_w1 + k4_w1),
        w2 + c6 * (k1_w2 + 2.0 * k2_w2 + 2.0 * k3_w2 + k4_w2),
    )


def henon_section_step(
    t_now: float,
    t1: float,
    t2: float,
    w1: float,
    w2: float,
    target_t1: float,
    params: PendulumParams,
) -> Tuple[float, float, float, float, float]:
    """Exact Henon trick: integrate with theta1 as independent variable to target_t1.

    Rewrites dy/dt = f(y) as dy/d(theta1) = f(y) / omega1 (plus dt/d(theta1) = 1/omega1)
    and takes a single RK4 step of size h = target_t1 - t1, landing on theta1 == target_t1
    with O(h^5) accuracy instead of linear interpolation error.
    """
    m1, m2, L1, L2, g = params.m1, params.m2, params.L1, params.L2, params.g
    h = target_t1 - t1

    def rhs_theta1(
        cur_t1: float, cur_t2: float, cur_w1: float, cur_w2: float
    ) -> Tuple[float, float, float, float]:
        # Returns (dt/dt1, dt2/dt1, dw1/dt1, dw2/dt1)
        _, _, a1, a2 = derivatives(cur_t1, cur_t2, cur_w1, cur_w2, m1, m2, L1, L2, g)
        inv_w1 = 1.0 / cur_w1
        return inv_w1, cur_w2 * inv_w1, a1 * inv_w1, a2 * inv_w1

    if abs(w1) < 1e-9:
        return t_now, target_t1, t2, w1, w2

    k1 = rhs_theta1(t1, t2, w1, w2)
    k2 = rhs_theta1(
        t1 + 0.5 * h,
        t2 + 0.5 * h * k1[1],
        w1 + 0.5 * h * k1[2],
        w2 + 0.5 * h * k1[3],
    )
    k3 = rhs_theta1(
        t1 + 0.5 * h,
        t2 + 0.5 * h * k2[1],
        w1 + 0.5 * h * k2[2],
        w2 + 0.5 * h * k2[3],
    )
    k4 = rhs_theta1(
        t1 + h,
        t2 + h * k3[1],
        w1 + h * k3[2],
        w2 + h * k3[3],
    )
    c6 = h / 6.0
    t_hit = t_now + c6 * (k1[0] + 2.0 * k2[0] + 2.0 * k3[0] + k4[0])
    t2_hit = t2 + c6 * (k1[1] + 2.0 * k2[1] + 2.0 * k3[1] + k4[1])
    w1_hit = w1 + c6 * (k1[2] + 2.0 * k2[2] + 2.0 * k3[2] + k4[2])
    w2_hit = w2 + c6 * (k1[3] + 2.0 * k2[3] + 2.0 * k3[3] + k4[3])
    return t_hit, target_t1, t2_hit, w1_hit, w2_hit


def solve_iso_energy_omega1(
    theta2: float,
    omega2: float,
    target_energy: float,
    params: PendulumParams,
) -> Optional[float]:
    """Solve for omega1 > 0 on the Poincare section theta1=0 at fixed energy E.

    At theta1 = 0:
      T = 0.5*M*L1^2*w1^2 + m2*L1*L2*cos(t2)*w2*w1 + 0.5*m2*L2^2*w2^2
      V = -M*g*L1 - m2*g*L2*cos(t2)
    Returns positive root w1 > 0 if energetically accessible, else None.
    """
    M = params.m1 + params.m2
    V = -M * params.g * params.L1 - params.m2 * params.g * params.L2 * math.cos(theta2)
    T_avail = target_energy - V
    if T_avail <= 1e-12:
        return None
    a = 0.5 * M * params.L1 * params.L1
    b = params.m2 * params.L1 * params.L2 * math.cos(theta2) * omega2
    c = 0.5 * params.m2 * params.L2 * params.L2 * omega2 * omega2 - T_avail
    disc = b * b - 4.0 * a * c
    if disc <= 1e-12:
        return None
    w1 = (-b + math.sqrt(disc)) / (2.0 * a)
    return w1 if w1 > 1e-6 else None


# ---------------------------------------------------------------------------
# Simulation Runners: Trajectory, Butterfly/Lyapunov, Poincare, Atlas
# ---------------------------------------------------------------------------

@dataclass
class TrajectorySample:
    step: int
    t: float
    t1: float
    t2: float
    w1: float
    w2: float
    x1: float
    y1: float
    x2: float
    y2: float
    kinetic: float
    potential: float
    energy: float
    flips: int


@dataclass
class SimulationResult:
    params: PendulumParams
    samples: List[TrajectorySample]
    dt: float
    e0: float
    max_energy_err: float
    total_flips: int
    first_flip_time: Optional[float]


def simulate_trajectory(
    init_state: Tuple[float, float, float, float],
    params: PendulumParams,
    duration: float = 16.0,
    dt: float = 0.004,
    sample_every: int = 1,
) -> SimulationResult:
    """Integrate a single double pendulum and record sampled states & energy drift."""
    t1, t2, w1, w2 = init_state
    m1, m2, L1, L2, g = params.m1, params.m2, params.L1, params.L2, params.g
    steps = max(1, int(round(duration / dt)))
    sample_every = max(1, sample_every)

    T0, V0, E0 = compute_energy(t1, t2, w1, w2, params)
    max_err = 0.0

    # Track full-turn/inversion flips: count crossings of odd multiples of pi
    def flip_index(angle: float) -> int:
        return int(math.floor((angle + PI) / TWO_PI))

    idx1 = flip_index(t1)
    idx2 = flip_index(t2)
    flips = 0
    first_flip: Optional[float] = None

    x1, y1, x2, y2 = compute_positions(t1, t2, params)
    samples: List[TrajectorySample] = [
        TrajectorySample(0, 0.0, t1, t2, w1, w2, x1, y1, x2, y2, T0, V0, E0, 0)
    ]

    for step in range(1, steps + 1):
        t1, t2, w1, w2 = rk4_step(t1, t2, w1, w2, dt, m1, m2, L1, L2, g)
        t_now = step * dt

        n_idx1 = flip_index(t1)
        n_idx2 = flip_index(t2)
        if n_idx1 != idx1:
            flips += abs(n_idx1 - idx1)
            idx1 = n_idx1
            if first_flip is None:
                first_flip = t_now
        if n_idx2 != idx2:
            flips += abs(n_idx2 - idx2)
            idx2 = n_idx2
            if first_flip is None:
                first_flip = t_now

        if step % sample_every == 0 or step == steps:
            T, V, E = compute_energy(t1, t2, w1, w2, params)
            err = abs(E - E0)
            if err > max_err:
                max_err = err
            x1, y1, x2, y2 = compute_positions(t1, t2, params)
            samples.append(
                TrajectorySample(step, t_now, t1, t2, w1, w2, x1, y1, x2, y2, T, V, E, flips)
            )

    return SimulationResult(
        params=params,
        samples=samples,
        dt=dt,
        e0=E0,
        max_energy_err=max_err,
        total_flips=flips,
        first_flip_time=first_flip,
    )


@dataclass
class ButterflySample:
    step: int
    t: float
    state_a: Tuple[float, float, float, float]
    state_b: Tuple[float, float, float, float]
    x2_a: float
    y2_a: float
    x2_b: float
    y2_b: float
    sep: float
    dtheta1: float
    dtheta2: float
    energy_a: float
    energy_b: float


@dataclass
class ButterflyResult:
    params: PendulumParams
    eps: float
    dt: float
    samples: List[ButterflySample]
    horizon_time: Optional[float]
    horizon_threshold: float
    lyapunov_benettin: float
    lyapunov_time: Optional[float]
    predicted_horizon: Optional[float]
    max_energy_err_a: float
    max_energy_err_b: float


def estimate_benettin_lyapunov(
    init_state: Tuple[float, float, float, float],
    params: PendulumParams,
    duration: float = 20.0,
    dt: float = 0.004,
    renorm_interval: float = 0.2,
    delta0: float = 1e-7,
) -> float:
    """Compute the Maximal Lyapunov Exponent (lambda_max) via Benettin rescaling.

    Integrates a reference trajectory z(t) and a nearby shadow trajectory
    z'(t) = z(t) + dz(t) in 4D phase space (theta1, theta2, omega1, omega2).
    Every `renorm_interval` seconds, records log(||dz|| / delta0) and rescales
    dz back to norm delta0 along its current stretching direction.
    """
    m1, m2, L1, L2, g = params.m1, params.m2, params.L1, params.L2, params.g
    t1, t2, w1, w2 = init_state
    # Initial perturbation along theta2 (unit norm * delta0)
    p_t1, p_t2, p_w1, p_w2 = t1, t2 + delta0, w1, w2

    steps = max(1, int(round(duration / dt)))
    renorm_steps = max(1, int(round(renorm_interval / dt)))

    # Skip brief initial transient alignment before accumulating if duration is long enough
    warmup_steps = min(steps // 6, int(round(2.0 / dt)))
    log_sum = 0.0
    accum_time = 0.0

    for step in range(1, steps + 1):
        t1, t2, w1, w2 = rk4_step(t1, t2, w1, w2, dt, m1, m2, L1, L2, g)
        p_t1, p_t2, p_w1, p_w2 = rk4_step(p_t1, p_t2, p_w1, p_w2, dt, m1, m2, L1, L2, g)

        if step % renorm_steps == 0:
            dt1 = p_t1 - t1
            dt2 = p_t2 - t2
            dw1 = p_w1 - w1
            dw2 = p_w2 - w2
            dist = math.sqrt(dt1 * dt1 + dt2 * dt2 + dw1 * dw1 + dw2 * dw2)
            if dist <= 1e-30:
                p_t1, p_t2, p_w1, p_w2 = t1, t2 + delta0, w1, w2
                continue
            if step > warmup_steps:
                log_sum += math.log(dist / delta0)
                accum_time += renorm_steps * dt
            scale = delta0 / dist
            p_t1 = t1 + dt1 * scale
            p_t2 = t2 + dt2 * scale
            p_w1 = w1 + dw1 * scale
            p_w2 = w2 + dw2 * scale

    if accum_time <= 0.0:
        return 0.0
    return log_sum / accum_time


def run_butterfly(
    init_state: Tuple[float, float, float, float],
    params: PendulumParams,
    eps: float = 1e-5,
    duration: float = 16.0,
    dt: float = 0.004,
    sample_every: int = 2,
    horizon_threshold: float = 0.5,
) -> ButterflyResult:
    """Run twin pendulums separated by `eps` rad on theta2 + Benettin Lyapunov analysis."""
    m1, m2, L1, L2, g = params.m1, params.m2, params.L1, params.L2, params.g
    a1, a2, aw1, aw2 = init_state
    b1, b2, bw1, bw2 = a1, a2 + eps, aw1, aw2

    _, _, e0_a = compute_energy(a1, a2, aw1, aw2, params)
    _, _, e0_b = compute_energy(b1, b2, bw1, bw2, params)
    max_err_a = 0.0
    max_err_b = 0.0

    steps = max(1, int(round(duration / dt)))
    sample_every = max(1, sample_every)
    horizon_time: Optional[float] = None

    def make_sample(step: int, t_now: float) -> ButterflySample:
        nonlocal max_err_a, max_err_b
        _, _, ea = compute_energy(a1, a2, aw1, aw2, params)
        _, _, eb = compute_energy(b1, b2, bw1, bw2, params)
        max_err_a = max(max_err_a, abs(ea - e0_a))
        max_err_b = max(max_err_b, abs(eb - e0_b))
        _, _, x2a, y2a = compute_positions(a1, a2, params)
        _, _, x2b, y2b = compute_positions(b1, b2, params)
        d1 = abs(wrap_angle(b1 - a1))
        d2 = abs(wrap_angle(b2 - a2))
        sep = math.sqrt(d1 * d1 + d2 * d2)
        return ButterflySample(
            step=step,
            t=t_now,
            state_a=(a1, a2, aw1, aw2),
            state_b=(b1, b2, bw1, bw2),
            x2_a=x2a,
            y2_a=y2a,
            x2_b=x2b,
            y2_b=y2b,
            sep=sep,
            dtheta1=d1,
            dtheta2=d2,
            energy_a=ea,
            energy_b=eb,
        )

    samples: List[ButterflySample] = [make_sample(0, 0.0)]

    for step in range(1, steps + 1):
        a1, a2, aw1, aw2 = rk4_step(a1, a2, aw1, aw2, dt, m1, m2, L1, L2, g)
        b1, b2, bw1, bw2 = rk4_step(b1, b2, bw1, bw2, dt, m1, m2, L1, L2, g)
        t_now = step * dt

        if horizon_time is None:
            d1 = wrap_angle(b1 - a1)
            d2 = wrap_angle(b2 - a2)
            if math.hypot(d1, d2) >= horizon_threshold:
                horizon_time = t_now

        if step % sample_every == 0 or step == steps:
            samples.append(make_sample(step, t_now))

    # Benettin maximal Lyapunov exponent over at least 20s for cleaner convergence
    lyap_duration = max(duration, 20.0)
    lam = estimate_benettin_lyapunov(init_state, params, duration=lyap_duration, dt=dt)
    lyap_time = (1.0 / lam) if lam > 0.05 else None
    pred_horizon = (
        math.log(max(horizon_threshold / max(eps, 1e-15), 1.0)) / lam
        if lam > 0.05
        else None
    )

    return ButterflyResult(
        params=params,
        eps=eps,
        dt=dt,
        samples=samples,
        horizon_time=horizon_time,
        horizon_threshold=horizon_threshold,
        lyapunov_benettin=lam,
        lyapunov_time=lyap_time,
        predicted_horizon=pred_horizon,
        max_energy_err_a=max_err_a,
        max_energy_err_b=max_err_b,
    )


@dataclass
class PoincarePoint:
    orbit: int
    crossing: int
    t: float
    theta2: float
    omega2: float
    p2: float
    energy: float


@dataclass
class PoincareResult:
    params: PendulumParams
    target_energy: float
    orbits_run: int
    points: List[PoincarePoint]
    max_energy_err: float


def compute_poincare_section(
    base_state: Tuple[float, float, float, float],
    params: PendulumParams,
    orbits: int = 8,
    duration: float = 90.0,
    dt: float = 0.006,
    max_points_per_orbit: int = 240,
) -> PoincareResult:
    """Compute exact Poincare section (theta1 = 0 mod 2pi, omega1 > 0) via Henon trick.

    When orbits == 1, integrates the given initial state directly.
    When orbits > 1, includes the base orbit plus (orbits - 1) additional orbits
    sampled across the exact same Hamiltonian energy shell H = E0 so KAM islands
    and surrounding chaotic regions emerge simultaneously.
    """
    m1, m2, L1, L2, g = params.m1, params.m2, params.L1, params.L2, params.g
    _, _, E0 = compute_energy(*base_state, params)

    initial_conditions: List[Tuple[float, float, float, float]] = [base_state]
    if orbits > 1:
        # Determine energetically accessible theta2 range at theta1=0, omega2=0
        M = m1 + m2
        cos_limit = -(E0 + M * g * L1) / (m2 * g * L2)
        if cos_limit <= -1.0:
            t2_max = PI * 0.96
        elif cos_limit >= 1.0:
            t2_max = 0.0
        else:
            t2_max = math.acos(max(-1.0, min(1.0, cos_limit))) * 0.95

        extra = orbits - 1
        # Mix zero-omega2 angles and a couple of nonzero-omega2 kicks to probe both
        # central islands and peripheral resonant tori.
        for idx in range(extra):
            frac = (idx + 0.5) / extra
            # Alternate symmetric sweep from small to large angles
            t2_0 = (2.0 * frac - 1.0) * t2_max
            w2_0 = 0.0 if (idx % 3 != 2) else (1.4 if (idx % 2 == 0) else -1.4)
            w1_0 = solve_iso_energy_omega1(t2_0, w2_0, E0, params)
            if w1_0 is None:
                w1_0 = solve_iso_energy_omega1(t2_0, 0.0, E0, params)
                w2_0 = 0.0
            if w1_0 is not None:
                initial_conditions.append((0.0, t2_0, w1_0, w2_0))

    points: List[PoincarePoint] = []
    max_err = 0.0
    steps = max(1, int(round(duration / dt)))

    for orbit_idx, ic in enumerate(initial_conditions):
        t1, t2, w1, w2 = ic
        prev_u1 = wrap_angle(t1)
        crossings = 0

        for step in range(1, steps + 1):
            p_t1, p_t2, p_w1, p_w2 = t1, t2, w1, w2
            t1, t2, w1, w2 = rk4_step(t1, t2, w1, w2, dt, m1, m2, L1, L2, g)
            cur_u1 = wrap_angle(t1)

            # Detect upward crossing of theta1 = 0 (mod 2pi) with omega1 > 0
            if prev_u1 < 0.0 <= cur_u1 and (cur_u1 - prev_u1) < PI and w1 > 0.0 and p_w1 > 0.0:
                # Nearest multiple of 2pi to p_t1 that lies ahead of p_t1
                k_turn = round((p_t1 - prev_u1) / TWO_PI)
                target_t1 = k_turn * TWO_PI
                t_prev = (step - 1) * dt
                t_hit, _, t2_hit, w1_hit, w2_hit = henon_section_step(
                    t_prev, p_t1, p_t2, p_w1, p_w2, target_t1, params
                )
                _, _, E_hit = compute_energy(target_t1, t2_hit, w1_hit, w2_hit, params)
                max_err = max(max_err, abs(E_hit - E0))
                _, p2_hit = compute_momenta(target_t1, t2_hit, w1_hit, w2_hit, params)
                crossings += 1
                points.append(
                    PoincarePoint(
                        orbit=orbit_idx,
                        crossing=crossings,
                        t=t_hit,
                        theta2=wrap_angle(t2_hit),
                        omega2=w2_hit,
                        p2=p2_hit,
                        energy=E_hit,
                    )
                )
                if crossings >= max_points_per_orbit:
                    break

            prev_u1 = cur_u1

    return PoincareResult(
        params=params,
        target_energy=E0,
        orbits_run=len(initial_conditions),
        points=points,
        max_energy_err=max_err,
    )


@dataclass
class AtlasResult:
    width: int
    height: int
    metric: str
    t_max: float
    dt: float
    params: PendulumParams
    grid: List[List[float]]       # normalized [0, 1] or -1.0 for energetically forbidden / unflipped
    raw_grid: List[List[float]]   # flip time in seconds (inf if never flipped) or FTLE (s^-1)
    forbidden_count: int
    flipped_count: int
    unflipped_accessible: int


def compute_phase_atlas(
    params: PendulumParams,
    width: int = 64,
    height: int = 48,
    t_max: float = 10.0,
    dt: float = 0.025,
    metric: str = "flip",
) -> AtlasResult:
    """Compute a 2D (theta1, theta2) in [-pi, pi]^2 flip-time or FTLE chaos atlas.

    Uses exact analytical potential energy barrier E_flip to instantly identify
    the central energetically forbidden non-flipping basin in `flip` mode.
    """
    m1, m2, L1, L2, g = params.m1, params.m2, params.L1, params.L2, params.g
    M = m1 + m2
    e_flip = params.flip_energy_threshold
    steps = max(1, int(round(t_max / dt)))

    raw_grid: List[List[float]] = []
    forbidden_count = 0
    flipped_count = 0
    unflipped_accessible = 0

    _sin = math.sin
    _cos = math.cos
    inv_L1 = 1.0 / L1
    inv_L2 = 1.0 / L2
    c6 = dt / 6.0
    h = 0.5 * dt

    for j in range(height):
        # Top row = +pi, bottom row = -pi (standard Cartesian orientation)
        t2_0 = PI - (j + 0.5) * (TWO_PI / height)
        row_raw: List[float] = []
        v2_term = -m2 * g * L2 * _cos(t2_0)

        for i in range(width):
            t1_0 = -PI + (i + 0.5) * (TWO_PI / width)
            v0 = -M * g * L1 * _cos(t1_0) + v2_term

            if metric == "flip":
                if v0 < e_flip - 1e-9:
                    forbidden_count += 1
                    row_raw.append(-1.0)  # sentinel: energetically forbidden
                    continue

                t1, t2, w1, w2 = t1_0, t2_0, 0.0, 0.0
                flip_t = math.inf
                for s_idx in range(1, steps + 1):
                    # Inlined RK4 for inner-loop speed on Pi 5
                    d = t1 - t2
                    s = _sin(d)
                    c = _cos(d)
                    inv_den = 1.0 / (m1 + m2 * s * s)
                    R1 = -m2 * L2 * s * w2 * w2 - M * g * _sin(t1)
                    R2 = L1 * s * w1 * w1 - g * _sin(t2)
                    k1_t1 = w1
                    k1_t2 = w2
                    k1_w1 = (R1 - m2 * c * R2) * inv_L1 * inv_den
                    k1_w2 = (M * R2 - c * R1) * inv_L2 * inv_den

                    tt1 = t1 + h * k1_t1
                    tt2 = t2 + h * k1_t2
                    ww1 = w1 + h * k1_w1
                    ww2 = w2 + h * k1_w2
                    d = tt1 - tt2
                    s = _sin(d)
                    c = _cos(d)
                    inv_den = 1.0 / (m1 + m2 * s * s)
                    R1 = -m2 * L2 * s * ww2 * ww2 - M * g * _sin(tt1)
                    R2 = L1 * s * ww1 * ww1 - g * _sin(tt2)
                    k2_t1 = ww1
                    k2_t2 = ww2
                    k2_w1 = (R1 - m2 * c * R2) * inv_L1 * inv_den
                    k2_w2 = (M * R2 - c * R1) * inv_L2 * inv_den

                    tt1 = t1 + h * k2_t1
                    tt2 = t2 + h * k2_t2
                    ww1 = w1 + h * k2_w1
                    ww2 = w2 + h * k2_w2
                    d = tt1 - tt2
                    s = _sin(d)
                    c = _cos(d)
                    inv_den = 1.0 / (m1 + m2 * s * s)
                    R1 = -m2 * L2 * s * ww2 * ww2 - M * g * _sin(tt1)
                    R2 = L1 * s * ww1 * ww1 - g * _sin(tt2)
                    k3_t1 = ww1
                    k3_t2 = ww2
                    k3_w1 = (R1 - m2 * c * R2) * inv_L1 * inv_den
                    k3_w2 = (M * R2 - c * R1) * inv_L2 * inv_den

                    tt1 = t1 + dt * k3_t1
                    tt2 = t2 + dt * k3_t2
                    ww1 = w1 + dt * k3_w1
                    ww2 = w2 + dt * k3_w2
                    d = tt1 - tt2
                    s = _sin(d)
                    c = _cos(d)
                    inv_den = 1.0 / (m1 + m2 * s * s)
                    R1 = -m2 * L2 * s * ww2 * ww2 - M * g * _sin(tt1)
                    R2 = L1 * s * ww1 * ww1 - g * _sin(tt2)
                    k4_t1 = ww1
                    k4_t2 = ww2
                    k4_w1 = (R1 - m2 * c * R2) * inv_L1 * inv_den
                    k4_w2 = (M * R2 - c * R1) * inv_L2 * inv_den

                    t1 += c6 * (k1_t1 + 2.0 * k2_t1 + 2.0 * k3_t1 + k4_t1)
                    t2 += c6 * (k1_t2 + 2.0 * k2_t2 + 2.0 * k3_t2 + k4_t2)
                    w1 += c6 * (k1_w1 + 2.0 * k2_w1 + 2.0 * k3_w1 + k4_w1)
                    w2 += c6 * (k1_w2 + 2.0 * k2_w2 + 2.0 * k3_w2 + k4_w2)

                    if t1 >= PI or t1 <= -PI or t2 >= PI or t2 <= -PI:
                        flip_t = s_idx * dt
                        break

                if math.isfinite(flip_t):
                    flipped_count += 1
                else:
                    unflipped_accessible += 1
                row_raw.append(flip_t)
            else:
                # Finite-time Lyapunov exponent (FTLE) with periodic rescaling
                delta0 = 1e-6
                t1, t2, w1, w2 = t1_0, t2_0, 0.0, 0.0
                p1, p2, pw1, pw2 = t1_0, t2_0 + delta0, 0.0, 0.0
                renorm_every = max(1, int(round(0.4 / dt)))
                log_sum = 0.0
                for s_idx in range(1, steps + 1):
                    t1, t2, w1, w2 = rk4_step(t1, t2, w1, w2, dt, m1, m2, L1, L2, g)
                    p1, p2, pw1, pw2 = rk4_step(p1, p2, pw1, pw2, dt, m1, m2, L1, L2, g)
                    if s_idx % renorm_every == 0:
                        d1 = p1 - t1
                        d2 = p2 - t2
                        dw1 = pw1 - w1
                        dw2 = pw2 - w2
                        dist = math.sqrt(d1 * d1 + d2 * d2 + dw1 * dw1 + dw2 * dw2)
                        if dist > 1e-30:
                            log_sum += math.log(dist / delta0)
                            sc = delta0 / dist
                            p1 = t1 + d1 * sc
                            p2 = t2 + d2 * sc
                            pw1 = w1 + dw1 * sc
                            pw2 = w2 + dw2 * sc
                ftle = max(0.0, log_sum / t_max)
                row_raw.append(ftle)
        raw_grid.append(row_raw)

    # Normalize into [0, 1] for rendering
    norm_grid: List[List[float]] = []
    if metric == "flip":
        # Logarithmic compression highlights both rapid flips (0.5-2s) and slow chaotic tendrils
        log_max = math.log1p(t_max)
        for row in raw_grid:
            nrow: List[float] = []
            for v in row:
                if v < 0.0:
                    nrow.append(-2.0)  # energetically forbidden
                elif not math.isfinite(v):
                    nrow.append(-1.0)  # accessible, did not flip within t_max
                else:
                    # Fast flips bright (1.0), slow flips deep (0.12)
                    val = 1.0 - (math.log1p(v) / log_max) * 0.88
                    nrow.append(max(0.05, min(1.0, val)))
            norm_grid.append(nrow)
    else:
        vals = [v for row in raw_grid for v in row if v > 0.0]
        vmax = max(vals) if vals else 1.0
        # Use 98th percentile clamp for vivid contrast
        if vals:
            svals = sorted(vals)
            vmax = max(0.2, svals[int(0.98 * (len(svals) - 1))])
        for row in raw_grid:
            norm_grid.append([max(0.0, min(1.0, v / vmax)) for v in row])

    return AtlasResult(
        width=width,
        height=height,
        metric=metric,
        t_max=t_max,
        dt=dt,
        params=params,
        grid=norm_grid,
        raw_grid=raw_grid,
        forbidden_count=forbidden_count,
        flipped_count=flipped_count,
        unflipped_accessible=unflipped_accessible,
    )


# ---------------------------------------------------------------------------
# Terminal Canvases: 24-bit Unicode Braille (2x4) & Half-Blocks
# ---------------------------------------------------------------------------

# Standard Unicode Braille bit layout within a 2x4 cell:
#   (0,0):0x01  (1,0):0x08
#   (0,1):0x02  (1,1):0x10
#   (0,2):0x04  (1,2):0x20
#   (0,3):0x40  (1,3):0x80
BRAILLE_BITS = (
    (0x01, 0x08),
    (0x02, 0x10),
    (0x04, 0x20),
    (0x40, 0x80),
)


class BrailleCanvas:
    """True-color 2x4 subpixel Unicode Braille terminal canvas."""

    def __init__(self, cols: int, rows: int) -> None:
        self.cols = max(4, cols)
        self.rows = max(4, rows)
        self.px_w = self.cols * 2
        self.px_h = self.rows * 4
        self.masks: List[List[int]] = [[0] * self.cols for _ in range(self.rows)]
        self.colors: List[List[Optional[Tuple[int, int, int]]]] = [
            [None] * self.cols for _ in range(self.rows)
        ]
        self.priorities: List[List[int]] = [[-1] * self.cols for _ in range(self.rows)]

    def set_pixel(
        self,
        x: int,
        y: int,
        color: Tuple[int, int, int],
        priority: int = 1,
    ) -> None:
        if 0 <= x < self.px_w and 0 <= y < self.px_h:
            cx = x >> 1
            cy = y >> 2
            self.masks[cy][cx] |= BRAILLE_BITS[y & 3][x & 1]
            if priority >= self.priorities[cy][cx]:
                self.colors[cy][cx] = color
                self.priorities[cy][cx] = priority

    def draw_disc(
        self,
        cx: int,
        cy: int,
        radius: int,
        color: Tuple[int, int, int],
        priority: int = 5,
    ) -> None:
        r2 = radius * radius
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                if dx * dx + dy * dy <= r2:
                    self.set_pixel(cx + dx, cy + dy, color, priority=priority)

    def draw_line(
        self,
        x0: int,
        y0: int,
        x1: int,
        y1: int,
        color: Tuple[int, int, int],
        priority: int = 1,
        dashed: bool = False,
    ) -> None:
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        step = 0
        while True:
            if not dashed or (step % 4) < 2:
                self.set_pixel(x0, y0, color, priority=priority)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy
            step += 1

    def draw_axes(
        self,
        x_zero: Optional[int],
        y_zero: Optional[int],
        color: Tuple[int, int, int] = (72, 82, 102),
    ) -> None:
        if x_zero is not None and 0 <= x_zero < self.px_w:
            for y in range(0, self.px_h, 2):
                self.set_pixel(x_zero, y, color, priority=0)
        if y_zero is not None and 0 <= y_zero < self.px_h:
            for x in range(0, self.px_w, 2):
                self.set_pixel(x, y_zero, color, priority=0)

    def render_lines(self, use_color: bool = True) -> List[str]:
        lines: List[str] = []
        for cy in range(self.rows):
            row_masks = self.masks[cy]
            row_cols = self.colors[cy]
            out: List[str] = []
            last_rgb: Optional[Tuple[int, int, int]] = None
            for cx in range(self.cols):
                m = row_masks[cx]
                if m == 0:
                    if use_color and last_rgb is not None:
                        out.append(ANSI_RESET)
                        last_rgb = None
                    out.append(" ")
                else:
                    ch = chr(0x2800 | m)
                    rgb = row_cols[cx]
                    if use_color and rgb is not None:
                        if rgb != last_rgb:
                            out.append(ansi_fg(rgb))
                            last_rgb = rgb
                    out.append(ch)
            if use_color and last_rgb is not None:
                out.append(ANSI_RESET)
            lines.append("".join(out))
        return lines


def render_halfblock_grid(
    rgb_grid: List[List[Tuple[int, int, int]]],
    use_color: bool = True,
) -> List[str]:
    """Render an HxW RGB image using 24-bit ANSI upper half-block characters."""
    h = len(rgb_grid)
    w = len(rgb_grid[0]) if h else 0
    lines: List[str] = []
    ascii_ramp = " .:-=+*#%@"

    for y in range(0, h, 2):
        top_row = rgb_grid[y]
        bot_row = rgb_grid[y + 1] if (y + 1) < h else top_row
        if not use_color:
            chars: List[str] = []
            for x in range(w):
                r, g, b = top_row[x]
                lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
                idx = min(len(ascii_ramp) - 1, max(0, int(lum * (len(ascii_ramp) - 1) + 0.5)))
                chars.append(ascii_ramp[idx])
            lines.append("".join(chars))
            continue

        out: List[str] = []
        last_pair: Optional[Tuple[Tuple[int, int, int], Tuple[int, int, int]]] = None
        for x in range(w):
            fg = top_row[x]
            bg = bot_row[x]
            pair = (fg, bg)
            if pair != last_pair:
                out.append(ansi_fg_bg(fg, bg))
                last_pair = pair
            out.append("▀")
        out.append(ANSI_RESET)
        lines.append("".join(out))
    return lines


def box_frame(
    title: str,
    body_lines: List[str],
    footer: str = "",
    inner_width: int = 0,
    use_color: bool = True,
) -> str:
    """Wrap rendered canvas lines in a clean Unicode box with header and footer."""
    border_c = ansi_fg((94, 108, 132)) if use_color else ""
    title_c = ansi_fg((228, 236, 250)) if use_color else ""
    foot_c = ansi_fg((152, 168, 192)) if use_color else ""
    rst = ANSI_RESET if use_color else ""

    w = max(inner_width, 10)
    disp_title = title
    max_t = max(1, w - 4)
    if len(disp_title) > max_t:
        disp_title = disp_title[: max(1, max_t - 1)] + "…"
    top_pad = max(0, w - len(disp_title) - 3)
    top = f"{border_c}╭─{rst}{title_c} {disp_title} {rst}{border_c}{'─' * top_pad}╮{rst}"
    bot = f"{border_c}╰{'─' * w}╯{rst}"
    out = [top]
    for line in body_lines:
        out.append(f"{border_c}│{rst}{line}{border_c}│{rst}")
    out.append(bot)
    if footer:
        out.append(f"{foot_c}{footer}{rst}")
    return "\n".join(out)


def stitch_side_by_side(left_lines: List[str], right_lines: List[str], gap: str = "  ") -> List[str]:
    """Horizontally join two equal-height lists of terminal lines."""
    n = max(len(left_lines), len(right_lines))
    out: List[str] = []
    for i in range(n):
        l = left_lines[i] if i < len(left_lines) else ""
        r = right_lines[i] if i < len(right_lines) else ""
        out.append(f"{l}{gap}{r}")
    return out


# ---------------------------------------------------------------------------
# Coordinate Mapping & Trajectory Rendering
# ---------------------------------------------------------------------------

def world_to_canvas(
    x: float,
    y: float,
    xmin: float,
    xmax: float,
    ymin: float,
    ymax: float,
    canvas: BrailleCanvas,
    pad: int = 2,
) -> Tuple[int, int]:
    """Map world (x, y) into integer Braille pixel coordinates (px, py)."""
    span_x = max(1e-9, xmax - xmin)
    span_y = max(1e-9, ymax - ymin)
    ux = (x - xmin) / span_x
    uy = (ymax - y) / span_y
    px = int(round(pad + ux * (canvas.px_w - 1 - 2 * pad)))
    py = int(round(pad + uy * (canvas.px_h - 1 - 2 * pad)))
    return px, py


def render_trajectory_canvas(
    sim: SimulationResult,
    cols: int = 64,
    rows: int = 26,
    cmap: str = "inferno",
    show_bob1: bool = True,
    tail_only: Optional[int] = None,
) -> BrailleCanvas:
    """Plot a double-pendulum real-space trajectory + final rods/bobs on a BrailleCanvas."""
    canvas = BrailleCanvas(cols, rows)
    R = sim.params.total_length * 1.08
    # Keep aspect ratio circular in terminal cells (typical cell is ~1:2 width:height,
    # while Braille is 2:4 subpixels per cell -> subpixels are roughly 1:1 square!).
    aspect = canvas.px_w / max(1, canvas.px_h)
    if aspect >= 1.0:
        xmax = R * aspect
        ymax = R
    else:
        xmax = R
        ymax = R / aspect
    xmin, ymin = -xmax, -ymax

    p0x, p0y = world_to_canvas(0.0, 0.0, xmin, xmax, ymin, ymax, canvas)
    canvas.draw_axes(p0x, p0y, color=(56, 66, 84))

    samples = sim.samples[-tail_only:] if tail_only else sim.samples
    n = len(samples)

    # Subtle inner bob-1 arc
    if show_bob1 and n >= 2:
        bob1_c = (72, 114, 152)
        for i in range(1, n):
            a = samples[i - 1]
            b = samples[i]
            x0, y0 = world_to_canvas(a.x1, a.y1, xmin, xmax, ymin, ymax, canvas)
            x1, y1 = world_to_canvas(b.x1, b.y1, xmin, xmax, ymin, ymax, canvas)
            canvas.draw_line(x0, y0, x1, y1, bob1_c, priority=1)

    # Vibrant time-graded outer bob-2 trajectory
    if n >= 2:
        for i in range(1, n):
            a = samples[i - 1]
            b = samples[i]
            u = i / max(1, n - 1)
            col = sample_cmap(cmap, 0.18 + 0.82 * u)
            x0, y0 = world_to_canvas(a.x2, a.y2, xmin, xmax, ymin, ymax, canvas)
            x1, y1 = world_to_canvas(b.x2, b.y2, xmin, xmax, ymin, ymax, canvas)
            canvas.draw_line(x0, y0, x1, y1, col, priority=2)

    # Draw final pendulum rods & bobs sharply on top
    last = samples[-1]
    b1x, b1y = world_to_canvas(last.x1, last.y1, xmin, xmax, ymin, ymax, canvas)
    b2x, b2y = world_to_canvas(last.x2, last.y2, xmin, xmax, ymin, ymax, canvas)
    canvas.draw_line(p0x, p0y, b1x, b1y, (210, 224, 244), priority=4)
    canvas.draw_line(b1x, b1y, b2x, b2y, (242, 246, 255), priority=4)
    canvas.draw_disc(p0x, p0y, 1, (164, 178, 198), priority=5)
    canvas.draw_disc(b1x, b1y, 2, (112, 208, 255), priority=6)
    canvas.draw_disc(b2x, b2y, 2, (255, 232, 118), priority=7)
    return canvas


def render_butterfly_canvases(
    res: ButterflyResult,
    cols: int = 38,
    rows: int = 20,
    overlay: bool = False,
    upto_idx: Optional[int] = None,
    tail: Optional[int] = None,
    use_color: bool = True,
) -> Tuple[List[str], List[str]]:
    """Render either overlaid twin trails or side-by-side Pendulum A vs Pendulum B + log10(sep) curve."""
    samples = res.samples[:upto_idx] if upto_idx is not None else res.samples
    if tail is not None and len(samples) > tail:
        draw_samples = samples[-tail:]
    else:
        draw_samples = samples

    R = res.params.total_length * 1.08
    col_a_lo, col_a_hi = (36, 130, 178), (98, 232, 255)
    col_b_lo, col_b_hi = (168, 56, 68), (255, 132, 102)

    def lerp_rgb(c0: Tuple[int, int, int], c1: Tuple[int, int, int], u: float) -> Tuple[int, int, int]:
        return (
            int(c0[0] + (c1[0] - c0[0]) * u),
            int(c0[1] + (c1[1] - c0[1]) * u),
            int(c0[2] + (c1[2] - c0[2]) * u),
        )

    def draw_one(
        canvas: BrailleCanvas,
        use_b: bool,
        c_lo: Tuple[int, int, int],
        c_hi: Tuple[int, int, int],
        prio_base: int = 2,
    ) -> None:
        aspect = canvas.px_w / max(1, canvas.px_h)
        xmax = R * aspect if aspect >= 1.0 else R
        ymax = R if aspect >= 1.0 else R / aspect
        xmin, ymin = -xmax, -ymax
        p0x, p0y = world_to_canvas(0.0, 0.0, xmin, xmax, ymin, ymax, canvas)
        canvas.draw_axes(p0x, p0y, color=(52, 62, 78))

        n = len(draw_samples)
        for i in range(1, n):
            sa = draw_samples[i - 1]
            sb = draw_samples[i]
            u = i / max(1, n - 1)
            col = lerp_rgb(c_lo, c_hi, u)
            if use_b:
                x0, y0 = world_to_canvas(sa.x2_b, sa.y2_b, xmin, xmax, ymin, ymax, canvas)
                x1, y1 = world_to_canvas(sb.x2_b, sb.y2_b, xmin, xmax, ymin, ymax, canvas)
            else:
                x0, y0 = world_to_canvas(sa.x2_a, sa.y2_a, xmin, xmax, ymin, ymax, canvas)
                x1, y1 = world_to_canvas(sb.x2_a, sb.y2_a, xmin, xmax, ymin, ymax, canvas)
            canvas.draw_line(x0, y0, x1, y1, col, priority=prio_base)

        last = draw_samples[-1]
        st = last.state_b if use_b else last.state_a
        lx1, ly1, lx2, ly2 = compute_positions(st[0], st[1], res.params)
        b1x, b1y = world_to_canvas(lx1, ly1, xmin, xmax, ymin, ymax, canvas)
        b2x, b2y = world_to_canvas(lx2, ly2, xmin, xmax, ymin, ymax, canvas)
        rod_col = (240, 188, 178) if use_b else (182, 232, 248)
        canvas.draw_line(p0x, p0y, b1x, b1y, rod_col, priority=prio_base + 2)
        canvas.draw_line(b1x, b1y, b2x, b2y, c_hi, priority=prio_base + 3)
        canvas.draw_disc(p0x, p0y, 1, (164, 178, 198), priority=prio_base + 4)
        canvas.draw_disc(b2x, b2y, 2, c_hi, priority=prio_base + 5)

    # Build divergence log10(sep) curve panel
    div_cols = cols if overlay else (cols * 2 + 4)
    div_rows = 8
    div_canvas = BrailleCanvas(div_cols, div_rows)
    t_end = max(1e-6, res.samples[-1].t)
    log_min = math.floor(math.log10(max(res.eps, 1e-12))) - 0.5
    log_max = 1.0
    # Draw horizon threshold line
    h_log = math.log10(max(res.horizon_threshold, 1e-12))
    _, hy = world_to_canvas(0.0, h_log, 0.0, t_end, log_min, log_max, div_canvas, pad=1)
    div_canvas.draw_line(1, hy, div_canvas.px_w - 2, hy, (124, 94, 72), priority=0, dashed=True)

    # Draw theoretical Lyapunov slope line if positive
    if res.lyapunov_benettin > 0.05:
        slope_log10 = res.lyapunov_benettin / math.log(10.0)
        y0_th = math.log10(max(res.eps, 1e-12))
        t_cap = min(t_end, (log_max - y0_th) / max(slope_log10, 1e-6))
        x0_l, y0_l = world_to_canvas(0.0, y0_th, 0.0, t_end, log_min, log_max, div_canvas, pad=1)
        x1_l, y1_l = world_to_canvas(
            t_cap, min(log_max, y0_th + slope_log10 * t_cap),
            0.0, t_end, log_min, log_max, div_canvas, pad=1
        )
        div_canvas.draw_line(x0_l, y0_l, x1_l, y1_l, (132, 198, 128), priority=1, dashed=True)

    for i in range(1, len(samples)):
        s0 = samples[i - 1]
        s1 = samples[i]
        v0 = max(log_min, min(log_max, math.log10(max(s0.sep, 1e-12))))
        v1 = max(log_min, min(log_max, math.log10(max(s1.sep, 1e-12))))
        px0, py0 = world_to_canvas(s0.t, v0, 0.0, t_end, log_min, log_max, div_canvas, pad=1)
        px1, py1 = world_to_canvas(s1.t, v1, 0.0, t_end, log_min, log_max, div_canvas, pad=1)
        col = (255, 118, 92) if s1.sep >= res.horizon_threshold else (98, 224, 255)
        div_canvas.draw_line(px0, py0, px1, py1, col, priority=3)

    if overlay:
        ov = BrailleCanvas(cols, rows)
        draw_one(ov, False, col_a_lo, col_a_hi, prio_base=2)
        draw_one(ov, True, col_b_lo, col_b_hi, prio_base=3)
        return ov.render_lines(use_color), div_canvas.render_lines(use_color)

    ca = BrailleCanvas(cols, rows)
    cb = BrailleCanvas(cols, rows)
    draw_one(ca, False, col_a_lo, col_a_hi, prio_base=2)
    draw_one(cb, True, col_b_lo, col_b_hi, prio_base=2)
    return (ca.render_lines(use_color), cb.render_lines(use_color)), div_canvas.render_lines(use_color)  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Exporters: Binary P6 PPM & Archival Vector SVG Plates
# ---------------------------------------------------------------------------

def write_ppm(
    path: str,
    rgb_grid: List[List[Tuple[int, int, int]]],
    scale: int = 4,
) -> None:
    """Write a binary P6 PPM image with crisp nearest/box upscaling."""
    h = len(rgb_grid)
    w = len(rgb_grid[0]) if h else 0
    scale = max(1, scale)
    out_w = w * scale
    out_h = h * scale
    buf = bytearray()
    for y in range(h):
        row = rgb_grid[y]
        row_bytes = bytearray()
        for x in range(w):
            r, g, b = row[x]
            px = bytes((r, g, b))
            row_bytes.extend(px * scale)
        for _ in range(scale):
            buf.extend(row_bytes)
    with open(path, "wb") as fh:
        fh.write(f"P6\n{out_w} {out_h}\n255\n".encode("ascii"))
        fh.write(buf)


SVG_THEMES: Dict[str, Dict[str, str]] = {
    "dark": {
        "bg": "#0e131d",
        "panel": "#141b29",
        "border": "#2b374e",
        "grid": "#243046",
        "text": "#e6edf8",
        "muted": "#8fa0bc",
        "rod": "#d8e4f8",
    },
    "parchment": {
        "bg": "#f6f1e4",
        "panel": "#fbf7ee",
        "border": "#c9bca4",
        "grid": "#e2d9c6",
        "text": "#2c241b",
        "muted": "#6e614e",
        "rod": "#3e3326",
    },
    "light": {
        "bg": "#ffffff",
        "panel": "#f7f9fc",
        "border": "#cfd8e3",
        "grid": "#e5ecf4",
        "text": "#1b2430",
        "muted": "#5a687a",
        "rod": "#243242",
    },
    "transparent": {
        "bg": "none",
        "panel": "none",
        "border": "#56657e",
        "grid": "#445268",
        "text": "#dce6f5",
        "muted": "#8c9cb5",
        "rod": "#d8e4f8",
    },
}


def _svg_escape(s: str) -> str:
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def export_trajectory_svg(
    path: str,
    sim: SimulationResult,
    title: str,
    subtitle: str,
    cmap: str = "inferno",
    theme: str = "dark",
) -> None:
    """Export a clean vector SVG plate of a double-pendulum trajectory."""
    th = SVG_THEMES.get(theme, SVG_THEMES["dark"])
    W, H = 760, 780
    pad_l, pad_r, pad_t, pad_b = 54, 54, 84, 68
    plot_w = W - pad_l - pad_r
    plot_h = H - pad_t - pad_b
    R = sim.params.total_length * 1.08

    def sx(x: float) -> float:
        return pad_l + (x + R) / (2.0 * R) * plot_w

    def sy(y: float) -> float:
        return pad_t + (R - y) / (2.0 * R) * plot_h

    lines: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
    ]
    if th["bg"] != "none":
        lines.append(f'  <rect width="{W}" height="{H}" fill="{th["bg"]}"/>')
    if th["panel"] != "none":
        lines.append(
            f'  <rect x="{pad_l}" y="{pad_t}" width="{plot_w}" height="{plot_h}" '
            f'rx="8" fill="{th["panel"]}" stroke="{th["border"]}" stroke-width="1.2"/>'
        )
    else:
        lines.append(
            f'  <rect x="{pad_l}" y="{pad_t}" width="{plot_w}" height="{plot_h}" '
            f'rx="8" fill="none" stroke="{th["border"]}" stroke-width="1.2"/>'
        )

    # Coordinate crosshairs & reach circles
    cx0, cy0 = sx(0.0), sy(0.0)
    r_inner = sim.params.L1 / (2.0 * R) * plot_w
    r_outer = sim.params.total_length / (2.0 * R) * plot_w
    lines.append(
        f'  <line x1="{pad_l}" y1="{cy0:.1f}" x2="{W - pad_r}" y2="{cy0:.1f}" '
        f'stroke="{th["grid"]}" stroke-width="1" stroke-dasharray="4 4"/>'
    )
    lines.append(
        f'  <line x1="{cx0:.1f}" y1="{pad_t}" x2="{cx0:.1f}" y2="{H - pad_b}" '
        f'stroke="{th["grid"]}" stroke-width="1" stroke-dasharray="4 4"/>'
    )
    lines.append(
        f'  <circle cx="{cx0:.1f}" cy="{cy0:.1f}" r="{r_inner:.1f}" fill="none" '
        f'stroke="{th["grid"]}" stroke-width="0.9" stroke-dasharray="3 4"/>'
    )
    lines.append(
        f'  <circle cx="{cx0:.1f}" cy="{cy0:.1f}" r="{r_outer:.1f}" fill="none" '
        f'stroke="{th["grid"]}" stroke-width="1.0"/>'
    )

    # Bob 1 subtle path
    pts1 = " ".join(f"{sx(s.x1):.1f},{sy(s.y1):.1f}" for s in sim.samples[::2])
    lines.append(
        f'  <polyline points="{pts1}" fill="none" stroke="#5b88b5" '
        f'stroke-width="1.0" stroke-opacity="0.38"/>'
    )

    # Bob 2 segmented color-graded trail (24 quantized bins for compact SVG)
    n = len(sim.samples)
    bins = 24
    if n >= 2:
        for b in range(bins):
            i0 = int(b * (n - 1) / bins)
            i1 = int((b + 1) * (n - 1) / bins)
            if i1 <= i0:
                continue
            u = (b + 0.5) / bins
            col = rgb_hex(sample_cmap(cmap, 0.16 + 0.84 * u))
            seg = " ".join(
                f"{sx(sim.samples[k].x2):.2f},{sy(sim.samples[k].y2):.2f}"
                for k in range(i0, i1 + 1)
            )
            lines.append(
                f'  <polyline points="{seg}" fill="none" stroke="{col}" '
                f'stroke-width="{1.2 + 0.9 * u:.2f}" stroke-linecap="round" '
                f'stroke-linejoin="round" stroke-opacity="{0.45 + 0.55 * u:.2f}"/>'
            )

    # Final rods and bobs
    last = sim.samples[-1]
    bx1, by1 = sx(last.x1), sy(last.y1)
    bx2, by2 = sx(last.x2), sy(last.y2)
    lines.append(
        f'  <line x1="{cx0:.1f}" y1="{cy0:.1f}" x2="{bx1:.1f}" y2="{by1:.1f}" '
        f'stroke="{th["rod"]}" stroke-width="2.4" stroke-linecap="round"/>'
    )
    lines.append(
        f'  <line x1="{bx1:.1f}" y1="{by1:.1f}" x2="{bx2:.1f}" y2="{by2:.1f}" '
        f'stroke="{th["rod"]}" stroke-width="2.4" stroke-linecap="round"/>'
    )
    lines.append(f'  <circle cx="{cx0:.1f}" cy="{cy0:.1f}" r="4.5" fill="{th["muted"]}"/>')
    lines.append(f'  <circle cx="{bx1:.1f}" cy="{by1:.1f}" r="6.5" fill="#64c8ff" stroke="{th["bg"] if th["bg"] != "none" else "#111"}" stroke-width="1.5"/>')
    lines.append(f'  <circle cx="{bx2:.1f}" cy="{by2:.1f}" r="7.5" fill="#ffe066" stroke="{th["bg"] if th["bg"] != "none" else "#111"}" stroke-width="1.5"/>')

    # Typography
    lines.append(
        f'  <text x="{pad_l}" y="38" fill="{th["text"]}" font-family="ui-monospace, Menlo, monospace" '
        f'font-size="20" font-weight="bold">{_svg_escape(title)}</text>'
    )
    lines.append(
        f'  <text x="{pad_l}" y="62" fill="{th["muted"]}" font-family="ui-monospace, Menlo, monospace" '
        f'font-size="12">{_svg_escape(subtitle)}</text>'
    )
    footer = (
        f"m1={sim.params.m1:g} m2={sim.params.m2:g} L1={sim.params.L1:g} L2={sim.params.L2:g} "
        f"| E={sim.e0:.4f} J | max|dE|={sim.max_energy_err:.2e} | flips={sim.total_flips}"
    )
    lines.append(
        f'  <text x="{pad_l}" y="{H - 26}" fill="{th["muted"]}" font-family="ui-monospace, Menlo, monospace" '
        f'font-size="11.5">{_svg_escape(footer)}</text>'
    )
    lines.append("</svg>\n")

    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def export_butterfly_svg(
    path: str,
    res: ButterflyResult,
    title: str,
    theme: str = "dark",
) -> None:
    """Export an archival vector SVG showing twin trajectories + log10 divergence curve."""
    th = SVG_THEMES.get(theme, SVG_THEMES["dark"])
    W, H = 860, 680
    pad = 44
    panel_w = 370
    panel_h = 370
    top_y = 82
    R = res.params.total_length * 1.08

    def map_panel(x: float, y: float, ox: float, oy: float) -> Tuple[float, float]:
        return ox + (x + R) / (2.0 * R) * panel_w, oy + (R - y) / (2.0 * R) * panel_h

    lines: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
    ]
    if th["bg"] != "none":
        lines.append(f'  <rect width="{W}" height="{H}" fill="{th["bg"]}"/>')

    # Left (A) & Right (B) trajectory panels
    ox_a, ox_b = pad, W - pad - panel_w
    for label, ox, is_b, stroke_col in (
        ("Pendulum A (reference)", ox_a, False, "#58dcff"),
        (f"Pendulum B (+{res.eps:.1e} rad)", ox_b, True, "#ff765c"),
    ):
        fill = th["panel"] if th["panel"] != "none" else "none"
        lines.append(
            f'  <rect x="{ox}" y="{top_y}" width="{panel_w}" height="{panel_h}" '
            f'rx="8" fill="{fill}" stroke="{th["border"]}" stroke-width="1.1"/>'
        )
        cx, cy = map_panel(0.0, 0.0, ox, top_y)
        lines.append(
            f'  <line x1="{ox}" y1="{cy:.1f}" x2="{ox + panel_w}" y2="{cy:.1f}" '
            f'stroke="{th["grid"]}" stroke-dasharray="3 4"/>'
        )
        lines.append(
            f'  <line x1="{cx:.1f}" y1="{top_y}" x2="{cx:.1f}" y2="{top_y + panel_h}" '
            f'stroke="{th["grid"]}" stroke-dasharray="3 4"/>'
        )
        pts = " ".join(
            f"{map_panel(s.x2_b if is_b else s.x2_a, s.y2_b if is_b else s.y2_a, ox, top_y)[0]:.1f},"
            f"{map_panel(s.x2_b if is_b else s.x2_a, s.y2_b if is_b else s.y2_a, ox, top_y)[1]:.1f}"
            for s in res.samples
        )
        lines.append(
            f'  <polyline points="{pts}" fill="none" stroke="{stroke_col}" '
            f'stroke-width="1.4" stroke-opacity="0.88"/>'
        )
        last = res.samples[-1]
        st = last.state_b if is_b else last.state_a
        lx1, ly1, lx2, ly2 = compute_positions(st[0], st[1], res.params)
        b1x, b1y = map_panel(lx1, ly1, ox, top_y)
        b2x, b2y = map_panel(lx2, ly2, ox, top_y)
        lines.append(
            f'  <line x1="{cx:.1f}" y1="{cy:.1f}" x2="{b1x:.1f}" y2="{b1y:.1f}" '
            f'stroke="{th["rod"]}" stroke-width="2.0"/>'
        )
        lines.append(
            f'  <line x1="{b1x:.1f}" y1="{b1y:.1f}" x2="{b2x:.1f}" y2="{b2y:.1f}" '
            f'stroke="{stroke_col}" stroke-width="2.2"/>'
        )
        lines.append(f'  <circle cx="{b2x:.1f}" cy="{b2y:.1f}" r="5.5" fill="{stroke_col}"/>')
        lines.append(
            f'  <text x="{ox + 12}" y="{top_y + 22}" fill="{stroke_col}" '
            f'font-family="ui-monospace, Menlo, monospace" font-size="12" font-weight="bold">'
            f'{_svg_escape(label)}</text>'
        )

    # Bottom divergence curve
    dy_top = top_y + panel_h + 32
    dw = W - 2 * pad
    dh = 148
    fill = th["panel"] if th["panel"] != "none" else "none"
    lines.append(
        f'  <rect x="{pad}" y="{dy_top}" width="{dw}" height="{dh}" '
        f'rx="8" fill="{fill}" stroke="{th["border"]}" stroke-width="1.1"/>'
    )
    t_end = max(1e-6, res.samples[-1].t)
    log_min = math.floor(math.log10(max(res.eps, 1e-12))) - 0.5
    log_max = 1.0

    def dx_map(t: float) -> float:
        return pad + 18 + (t / t_end) * (dw - 36)

    def dy_map(lv: float) -> float:
        clamped = max(log_min, min(log_max, lv))
        return dy_top + 24 + (log_max - clamped) / (log_max - log_min) * (dh - 38)

    hy = dy_map(math.log10(max(res.horizon_threshold, 1e-12)))
    lines.append(
        f'  <line x1="{pad + 18}" y1="{hy:.1f}" x2="{W - pad - 18}" y2="{hy:.1f}" '
        f'stroke="#cc8855" stroke-width="1.1" stroke-dasharray="5 4"/>'
    )
    dpts = " ".join(
        f"{dx_map(s.t):.1f},{dy_map(math.log10(max(s.sep, 1e-12))):.1f}"
        for s in res.samples
    )
    lines.append(
        f'  <polyline points="{dpts}" fill="none" stroke="#6ce2ff" stroke-width="1.8"/>'
    )
    lines.append(
        f'  <text x="{pad + 14}" y="{dy_top + 18}" fill="{th["muted"]}" '
        f'font-family="ui-monospace, Menlo, monospace" font-size="11.5">'
        f'log10(||delta theta||) vs time (0 .. {t_end:.1f}s)  |  dashed = horizon ({res.horizon_threshold:g} rad)</text>'
    )

    h_str = f"{res.horizon_time:.2f}s" if res.horizon_time is not None else "none"
    sub = (
        f"eps={res.eps:.1e} rad | lambda_max={res.lyapunov_benettin:.3f} s^-1 "
        f"| horizon={h_str} | max|dE|={max(res.max_energy_err_a, res.max_energy_err_b):.2e}"
    )
    lines.append(
        f'  <text x="{pad}" y="38" fill="{th["text"]}" font-family="ui-monospace, Menlo, monospace" '
        f'font-size="20" font-weight="bold">{_svg_escape(title)}</text>'
    )
    lines.append(
        f'  <text x="{pad}" y="62" fill="{th["muted"]}" font-family="ui-monospace, Menlo, monospace" '
        f'font-size="12">{_svg_escape(sub)}</text>'
    )
    lines.append("</svg>\n")

    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def export_scatter_svg(
    path: str,
    title: str,
    subtitle: str,
    xlabel: str,
    ylabel: str,
    groups: List[Tuple[Tuple[int, int, int], List[Tuple[float, float]]]],
    xmin: float,
    xmax: float,
    ymin: float,
    ymax: float,
    mode: str = "dots",
    theme: str = "dark",
) -> None:
    """Export a vector SVG scatter (Poincare section) or polyline (phase portrait)."""
    th = SVG_THEMES.get(theme, SVG_THEMES["dark"])
    W, H = 780, 620
    pl, pr, pt, pb = 68, 42, 80, 64
    pw, ph = W - pl - pr, H - pt - pb

    def sx(x: float) -> float:
        return pl + (x - xmin) / max(1e-9, xmax - xmin) * pw

    def sy(y: float) -> float:
        return pt + (ymax - y) / max(1e-9, ymax - ymin) * ph

    lines: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
    ]
    if th["bg"] != "none":
        lines.append(f'  <rect width="{W}" height="{H}" fill="{th["bg"]}"/>')
    fill = th["panel"] if th["panel"] != "none" else "none"
    lines.append(
        f'  <rect x="{pl}" y="{pt}" width="{pw}" height="{ph}" rx="8" '
        f'fill="{fill}" stroke="{th["border"]}" stroke-width="1.2"/>'
    )

    if xmin < 0.0 < xmax:
        xz = sx(0.0)
        lines.append(
            f'  <line x1="{xz:.1f}" y1="{pt}" x2="{xz:.1f}" y2="{H - pb}" '
            f'stroke="{th["grid"]}" stroke-dasharray="4 4"/>'
        )
    if ymin < 0.0 < ymax:
        yz = sy(0.0)
        lines.append(
            f'  <line x1="{pl}" y1="{yz:.1f}" x2="{W - pr}" y2="{yz:.1f}" '
            f'stroke="{th["grid"]}" stroke-dasharray="4 4"/>'
        )

    for rgb, pts in groups:
        if not pts:
            continue
        col = rgb_hex(rgb)
        if mode == "line":
            pstr = " ".join(f"{sx(x):.2f},{sy(y):.2f}" for x, y in pts)
            lines.append(
                f'  <polyline points="{pstr}" fill="none" stroke="{col}" '
                f'stroke-width="1.4" stroke-opacity="0.88"/>'
            )
        else:
            lines.append(f'  <g fill="{col}" fill-opacity="0.88">')
            for x, y in pts:
                lines.append(f'    <circle cx="{sx(x):.2f}" cy="{sy(y):.2f}" r="2.2"/>')
            lines.append("  </g>")

    lines.append(
        f'  <text x="{pl}" y="36" fill="{th["text"]}" font-family="ui-monospace, Menlo, monospace" '
        f'font-size="19" font-weight="bold">{_svg_escape(title)}</text>'
    )
    lines.append(
        f'  <text x="{pl}" y="58" fill="{th["muted"]}" font-family="ui-monospace, Menlo, monospace" '
        f'font-size="11.5">{_svg_escape(subtitle)}</text>'
    )
    lines.append(
        f'  <text x="{pl + pw / 2:.1f}" y="{H - 22}" text-anchor="middle" fill="{th["muted"]}" '
        f'font-family="ui-monospace, Menlo, monospace" font-size="12">'
        f'{_svg_escape(xlabel)}  [{xmin:.2f} .. {xmax:.2f}]</text>'
    )
    lines.append(
        f'  <text x="20" y="{pt + ph / 2:.1f}" text-anchor="middle" '
        f'transform="rotate(-90 20 {pt + ph / 2:.1f})" fill="{th["muted"]}" '
        f'font-family="ui-monospace, Menlo, monospace" font-size="12">'
        f'{_svg_escape(ylabel)}  [{ymin:.2f} .. {ymax:.2f}]</text>'
    )
    lines.append("</svg>\n")

    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


# ---------------------------------------------------------------------------
# Subcommand Handlers
# ---------------------------------------------------------------------------

def resolve_preset_and_state(
    args: argparse.Namespace,
) -> Tuple[Preset, PendulumParams, Tuple[float, float, float, float]]:
    """Resolve preset plus optional CLI overrides (--theta1, --theta2, --m1, ...)."""
    name = getattr(args, "preset", "chaos")
    if name not in PRESETS:
        valid = ", ".join(sorted(PRESETS.keys()))
        raise SystemExit(f"Unknown preset '{name}'. Available: {valid}")
    preset = PRESETS[name]

    m1 = args.m1 if getattr(args, "m1", None) is not None else preset.m1
    m2 = args.m2 if getattr(args, "m2", None) is not None else preset.m2
    L1 = args.L1 if getattr(args, "L1", None) is not None else preset.L1
    L2 = args.L2 if getattr(args, "L2", None) is not None else preset.L2
    g = args.g if getattr(args, "g", None) is not None else preset.g
    if min(m1, m2, L1, L2, g) <= 0.0:
        raise SystemExit("Physical parameters m1, m2, L1, L2, g must all be > 0.")

    params = PendulumParams(m1=m1, m2=m2, L1=L1, L2=L2, g=g)
    t1_deg = args.theta1 if getattr(args, "theta1", None) is not None else preset.theta1_deg
    t2_deg = args.theta2 if getattr(args, "theta2", None) is not None else preset.theta2_deg
    w1 = args.omega1 if getattr(args, "omega1", None) is not None else preset.omega1
    w2 = args.omega2 if getattr(args, "omega2", None) is not None else preset.omega2
    return preset, params, (math.radians(t1_deg), math.radians(t2_deg), w1, w2)


def cmd_presets(args: argparse.Namespace) -> int:
    use_color = not args.no_color and sys.stdout.isatty() or (not args.no_color and args.force_color)
    hdr = ansi_fg((110, 224, 255)) if use_color else ""
    dim = ansi_fg((148, 162, 184)) if use_color else ""
    rst = ANSI_RESET if use_color else ""

    print(f"{hdr}pendulum-atlas v{__version__} — Curated Double-Pendulum Dynamical Regimes{rst}")
    print(f"{dim}Angles in degrees from downward equilibrium (0 deg = down, 180 deg = inverted).{rst}\n")
    print(f"{'Preset':<12} {'Regime':<30} {'(th1, th2)':<15} {'E (J)':>8} {'E_flip':>8}")
    print("-" * 79)
    for name, p in PRESETS.items():
        params = p.params()
        _, _, E0 = compute_energy(*p.initial_state(), params)
        e_flip = params.flip_energy_threshold
        above = "*" if E0 >= e_flip else " "
        print(
            f"{hdr}{name:<12}{rst} {p.regime:<30} "
            f"({p.theta1_deg:>5.1f},{p.theta2_deg:>6.1f}) {E0:>7.2f}{above} {e_flip:>7.2f}"
        )
        if args.verbose:
            w_slow, w_fast = params.normal_mode_frequencies()
            print(
                f"  {dim}{p.description}{rst}\n"
                f"  {dim}m=({p.m1:g},{p.m2:g}) L=({p.L1:g},{p.L2:g}) w0=({p.omega1:g},{p.omega2:g}) "
                f"| normal modes: {w_slow:.2f}, {w_fast:.2f} rad/s{rst}"
            )
    print(f"\n{dim}* E >= E_flip (energetically above the lower-bob inversion barrier){rst}")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    preset, params, ic = resolve_preset_and_state(args)
    duration = args.time if args.time is not None else preset.default_time
    dt = args.dt if args.dt is not None else preset.default_dt
    use_color = not args.no_color

    sim = simulate_trajectory(ic, params, duration=duration, dt=dt, sample_every=max(1, args.every))

    if args.animate:
        step_stride = max(1, len(sim.samples) // max(20, int(duration * args.fps)))
        frame_delay = 1.0 / max(1.0, args.fps)
        try:
            for end_idx in range(2, len(sim.samples) + 1, step_stride):
                sub = SimulationResult(
                    params=sim.params,
                    samples=sim.samples[:end_idx],
                    dt=sim.dt,
                    e0=sim.e0,
                    max_energy_err=sim.max_energy_err,
                    total_flips=sim.samples[end_idx - 1].flips,
                    first_flip_time=sim.first_flip_time,
                )
                canvas = render_trajectory_canvas(
                    sub, cols=args.cols, rows=args.rows, cmap=args.cmap, tail_only=args.tail
                )
                s = sim.samples[end_idx - 1]
                title = f"pendulum-atlas :: {preset.name}  t={s.t:5.2f}s / {duration:.1f}s"
                footer = f"E={s.energy:.4f} J | dE={abs(s.energy - sim.e0):.2e} | flips={s.flips}"
                sys.stdout.write("\x1b[2J\x1b[H")
                sys.stdout.write(
                    box_frame(title, canvas.render_lines(use_color), footer, args.cols, use_color)
                )
                sys.stdout.write("\n")
                sys.stdout.flush()
                time.sleep(frame_delay)
        except KeyboardInterrupt:
            pass
    else:
        canvas = render_trajectory_canvas(
            sim, cols=args.cols, rows=args.rows, cmap=args.cmap, tail_only=args.tail
        )
        t1_d, t2_d = math.degrees(ic[0]), math.degrees(ic[1])
        title = f"pendulum-atlas :: {preset.name} ({preset.regime})"
        flip_s = f"first flip @ {sim.first_flip_time:.2f}s" if sim.first_flip_time else "no flips"
        footer = (
            f"init=({t1_d:.1f}°, {t2_d:.1f}°) | T={duration:g}s dt={dt:g}s | "
            f"E={sim.e0:.4f} J (max|dE|={sim.max_energy_err:.2e}) | flips={sim.total_flips} ({flip_s})"
        )
        print(box_frame(title, canvas.render_lines(use_color), footer, args.cols, use_color))

    if args.svg:
        t1_d, t2_d = math.degrees(ic[0]), math.degrees(ic[1])
        export_trajectory_svg(
            args.svg,
            sim,
            title=f"Double Pendulum — {preset.name} ({preset.regime})",
            subtitle=f"theta0=({t1_d:.1f} deg, {t2_d:.1f} deg), omega0=({ic[2]:g}, {ic[3]:g}) rad/s, T={duration:g}s",
            cmap=args.cmap,
            theme=args.svg_theme,
        )
        print(f"Saved vector SVG plate -> {args.svg}", file=sys.stderr)
    return 0


def cmd_butterfly(args: argparse.Namespace) -> int:
    preset, params, ic = resolve_preset_and_state(args)
    duration = args.time if args.time is not None else min(16.0, preset.default_time)
    dt = args.dt if args.dt is not None else preset.default_dt
    use_color = not args.no_color

    res = run_butterfly(
        ic,
        params,
        eps=args.eps,
        duration=duration,
        dt=dt,
        sample_every=max(1, args.every),
        horizon_threshold=args.horizon,
    )

    if args.csv:
        writer = csv.writer(sys.stdout)
        writer.writerow([
            "step", "t", "sep", "log10_sep", "dtheta1", "dtheta2",
            "theta2_a", "theta2_b", "omega2_a", "omega2_b", "energy_a", "energy_b",
        ])
        for s in res.samples:
            writer.writerow([
                s.step,
                f"{s.t:.5f}",
                f"{s.sep:.8e}",
                f"{math.log10(max(s.sep, 1e-12)):.5f}",
                f"{s.dtheta1:.8e}",
                f"{s.dtheta2:.8e}",
                f"{s.state_a[1]:.6f}",
                f"{s.state_b[1]:.6f}",
                f"{s.state_a[3]:.6f}",
                f"{s.state_b[3]:.6f}",
                f"{s.energy_a:.6f}",
                f"{s.energy_b:.6f}",
            ])
        return 0

    def render_frame(upto: Optional[int]) -> str:
        rendered, div_lines = render_butterfly_canvases(
            res,
            cols=args.cols,
            rows=args.rows,
            overlay=args.overlay,
            upto_idx=upto,
            tail=args.tail,
            use_color=use_color,
        )
        cur_s = res.samples[(upto - 1) if upto is not None else -1]
        if args.overlay:
            top_block = box_frame(
                f"Butterfly Overlay :: {preset.name} (cyan=A, coral=B +{args.eps:.1e} rad) t={cur_s.t:.2f}s",
                rendered,
                "",
                args.cols,
                use_color,
            )
            div_w = args.cols
        else:
            left_lines, right_lines = rendered  # type: ignore[misc]
            box_a = box_frame(f"Pendulum A ({preset.name})", left_lines, "", args.cols, use_color).splitlines()
            box_b = box_frame(f"Pendulum B (+{args.eps:.1e} rad)", right_lines, "", args.cols, use_color).splitlines()
            top_block = "\n".join(stitch_side_by_side(box_a, box_b, gap="  "))
            div_w = args.cols * 2 + 4

        h_obs = f"{res.horizon_time:.2f}s" if res.horizon_time is not None else "none (stable)"
        t_lyap = f"{res.lyapunov_time:.2f}s" if res.lyapunov_time is not None else "inf"
        h_pred = f"{res.predicted_horizon:.2f}s" if res.predicted_horizon is not None else "inf"
        footer = (
            f"lambda_max={res.lyapunov_benettin:.3f} s^-1 (T_L={t_lyap}) | "
            f"horizon(>={res.horizon_threshold:g}rad): obs={h_obs}, theory~{h_pred} | "
            f"final sep={cur_s.sep:.3e} rad | max|dE|={max(res.max_energy_err_a, res.max_energy_err_b):.2e}"
        )
        div_block = box_frame(
            "Divergence log10(||dtheta||) [cyan=pre, coral=diverged, green=Benettin]",
            div_lines,
            footer,
            div_w,
            use_color,
        )
        return f"{top_block}\n{div_block}"

    if args.animate:
        stride = max(1, len(res.samples) // max(20, int(duration * args.fps)))
        delay = 1.0 / max(1.0, args.fps)
        try:
            for idx in range(2, len(res.samples) + 1, stride):
                sys.stdout.write("\x1b[2J\x1b[H")
                sys.stdout.write(render_frame(idx))
                sys.stdout.write("\n")
                sys.stdout.flush()
                time.sleep(delay)
        except KeyboardInterrupt:
            pass
    else:
        print(render_frame(None))

    if args.svg:
        export_butterfly_svg(
            args.svg,
            res,
            title=f"Butterfly Divergence — {preset.name} ({preset.regime})",
            theme=args.svg_theme,
        )
        print(f"Saved vector SVG plate -> {args.svg}", file=sys.stderr)
    return 0


def cmd_poincare(args: argparse.Namespace) -> int:
    preset, params, ic = resolve_preset_and_state(args)
    use_color = not args.no_color

    res = compute_poincare_section(
        ic,
        params,
        orbits=max(1, args.orbits),
        duration=args.time,
        dt=args.dt,
        max_points_per_orbit=args.max_points,
    )

    if args.csv:
        writer = csv.writer(sys.stdout)
        writer.writerow(["orbit", "crossing", "t", "theta2", "omega2", "p2", "energy"])
        for pt in res.points:
            writer.writerow([
                pt.orbit,
                pt.crossing,
                f"{pt.t:.6f}",
                f"{pt.theta2:.6f}",
                f"{pt.omega2:.6f}",
                f"{pt.p2:.6f}",
                f"{pt.energy:.8f}",
            ])
        return 0

    use_p2 = args.y_axis == "p2"
    ys = [pt.p2 if use_p2 else pt.omega2 for pt in res.points]
    if ys:
        ymax = max(1.0, max(abs(y) for y in ys) * 1.08)
    else:
        ymax = 4.0
    ymin = -ymax
    xmin, xmax = -PI, PI

    canvas = BrailleCanvas(args.cols, args.rows)
    zx, zy = world_to_canvas(0.0, 0.0, xmin, xmax, ymin, ymax, canvas)
    canvas.draw_axes(zx, zy, color=(64, 74, 92))

    groups_dict: Dict[int, List[Tuple[float, float]]] = {}
    for pt in res.points:
        yv = pt.p2 if use_p2 else pt.omega2
        col = ORBIT_PALETTE[pt.orbit % len(ORBIT_PALETTE)]
        px, py = world_to_canvas(pt.theta2, yv, xmin, xmax, ymin, ymax, canvas)
        canvas.set_pixel(px, py, col, priority=2)
        groups_dict.setdefault(pt.orbit, []).append((pt.theta2, yv))

    ylabel = "p2 (canonical momentum)" if use_p2 else "omega2 (rad/s)"
    title = f"Poincare Section (theta1=0, omega1>0) :: {preset.name} | E={res.target_energy:.3f} J"
    footer = (
        f"orbits={res.orbits_run} | crossings={len(res.points)} | "
        f"x=theta2 [-pi..pi], y={ylabel} [{ymin:.2f}..{ymax:.2f}] | "
        f"Henon max|dE|={res.max_energy_err:.2e}"
    )
    print(box_frame(title, canvas.render_lines(use_color), footer, args.cols, use_color))

    if args.svg:
        groups = [
            (ORBIT_PALETTE[oid % len(ORBIT_PALETTE)], pts)
            for oid, pts in sorted(groups_dict.items())
        ]
        export_scatter_svg(
            args.svg,
            title=f"Poincare Surface of Section — {preset.name} (E = {res.target_energy:.3f} J)",
            subtitle=(
                f"Section: theta1 = 0 (mod 2pi), omega1 > 0 via exact Henon RK4 | "
                f"{res.orbits_run} iso-energy orbits, {len(res.points)} crossings, max|dE|={res.max_energy_err:.2e}"
            ),
            xlabel="theta2 (rad)",
            ylabel=ylabel,
            groups=groups,
            xmin=xmin,
            xmax=xmax,
            ymin=ymin,
            ymax=ymax,
            mode="dots",
            theme=args.svg_theme,
        )
        print(f"Saved vector SVG plate -> {args.svg}", file=sys.stderr)
    return 0


def cmd_atlas(args: argparse.Namespace) -> int:
    params = PendulumParams(m1=args.m1, m2=args.m2, L1=args.L1, L2=args.L2, g=args.g)
    use_color = not args.no_color

    t0 = time.perf_counter()
    res = compute_phase_atlas(
        params,
        width=args.width,
        height=args.height,
        t_max=args.time,
        dt=args.dt,
        metric=args.metric,
    )
    elapsed = time.perf_counter() - t0

    # Map normalized values to RGB image
    rgb_grid: List[List[Tuple[int, int, int]]] = []
    for row in res.grid:
        rgb_row: List[Tuple[int, int, int]] = []
        for v in row:
            if v <= -1.5:
                # Energetically forbidden central non-flipping basin
                rgb_row.append((14, 24, 42))
            elif v < 0.0:
                # Accessible above E_flip, survived without flipping up to t_max
                rgb_row.append((28, 42, 68))
            else:
                rgb_row.append(sample_cmap(args.cmap, v))
        rgb_grid.append(rgb_row)

    # Mark subtle analytical energy-barrier boundary pixels in flip mode
    if res.metric == "flip":
        for j in range(1, res.height - 1):
            for i in range(1, res.width - 1):
                if res.grid[j][i] <= -1.5:
                    if (
                        res.grid[j - 1][i] > -1.5
                        or res.grid[j + 1][i] > -1.5
                        or res.grid[j][i - 1] > -1.5
                        or res.grid[j][i + 1] > -1.5
                    ):
                        rgb_grid[j][i] = (86, 152, 198)

    lines = render_halfblock_grid(rgb_grid, use_color=use_color)
    metric_label = "Flip-Time Fractal Basin" if res.metric == "flip" else "FTLE Chaos Map"
    title = f"Phase-Space Atlas ({metric_label}) :: [-pi, pi]^2  ({res.width}x{res.height})"
    total_px = res.width * res.height
    if res.metric == "flip":
        footer = (
            f"T={res.t_max:g}s dt={res.dt:g}s ({elapsed:.2f}s) | "
            f"forbidden={res.forbidden_count}/{total_px} ({100.0 * res.forbidden_count / total_px:.1f}%) | "
            f"flipped={res.flipped_count} | unflipped={res.unflipped_accessible} | "
            f"bright=fast flip, blue contour=exact E_flip"
        )
    else:
        max_ftle = max((max(r) for r in res.raw_grid), default=0.0)
        footer = (
            f"T={res.t_max:g}s dt={res.dt:g}s ({elapsed:.2f}s) | "
            f"max FTLE={max_ftle:.3f} s^-1 | dark=regular KAM basin, bright=chaotic ridges"
        )
    print(box_frame(title, lines, footer, res.width, use_color))

    if args.ppm:
        write_ppm(args.ppm, rgb_grid, scale=args.scale)
        print(
            f"Saved binary P6 PPM ({res.width * args.scale}x{res.height * args.scale}) -> {args.ppm}",
            file=sys.stderr,
        )
    return 0


def cmd_phase(args: argparse.Namespace) -> int:
    preset, params, ic = resolve_preset_and_state(args)
    duration = args.time if args.time is not None else preset.default_time
    dt = args.dt if args.dt is not None else preset.default_dt
    use_color = not args.no_color

    sim = simulate_trajectory(ic, params, duration=duration, dt=dt, sample_every=max(1, args.every))

    axis_extractors: Dict[str, Tuple[str, Callable[[TrajectorySample], float]]] = {
        "theta1": ("theta1 (rad)", lambda s: wrap_angle(s.t1)),
        "theta2": ("theta2 (rad)", lambda s: wrap_angle(s.t2)),
        "omega1": ("omega1 (rad/s)", lambda s: s.w1),
        "omega2": ("omega2 (rad/s)", lambda s: s.w2),
        "p1": ("p1 (kg m^2/s)", lambda s: compute_momenta(s.t1, s.t2, s.w1, s.w2, params)[0]),
        "p2": ("p2 (kg m^2/s)", lambda s: compute_momenta(s.t1, s.t2, s.w1, s.w2, params)[1]),
    }

    parts = [p.strip() for p in args.axes.split(",")]
    if len(parts) != 2 or parts[0] not in axis_extractors or parts[1] not in axis_extractors:
        raise SystemExit(f"Invalid --axes '{args.axes}'. Choose two of: {', '.join(axis_extractors)}")

    xlabel, fx = axis_extractors[parts[0]]
    ylabel, fy = axis_extractors[parts[1]]
    pts = [(fx(s), fy(s)) for s in sim.samples]
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]

    xmin = -PI if parts[0].startswith("theta") else min(xs)
    xmax = PI if parts[0].startswith("theta") else max(xs)
    ymin = -PI if parts[1].startswith("theta") else min(ys)
    ymax = PI if parts[1].startswith("theta") else max(ys)
    if xmax - xmin < 1e-6:
        xmin -= 1.0
        xmax += 1.0
    if ymax - ymin < 1e-6:
        ymin -= 1.0
        ymax += 1.0
    # Slight margin for non-angle axes
    if not parts[0].startswith("theta"):
        m = 0.08 * (xmax - xmin)
        xmin -= m
        xmax += m
    if not parts[1].startswith("theta"):
        m = 0.08 * (ymax - ymin)
        ymin -= m
        ymax += m

    canvas = BrailleCanvas(args.cols, args.rows)
    zx = world_to_canvas(0.0, 0.0, xmin, xmax, ymin, ymax, canvas)[0] if xmin < 0 < xmax else None
    zy = world_to_canvas(0.0, 0.0, xmin, xmax, ymin, ymax, canvas)[1] if ymin < 0 < ymax else None
    canvas.draw_axes(zx, zy, color=(64, 74, 92))

    n = len(pts)
    for i in range(1, n):
        x0, y0 = pts[i - 1]
        x1, y1 = pts[i]
        # Avoid drawing wrap-around seam lines across [-pi, pi]
        if parts[0].startswith("theta") and abs(x1 - x0) > PI:
            continue
        if parts[1].startswith("theta") and abs(y1 - y0) > PI:
            continue
        u = i / max(1, n - 1)
        col = sample_cmap(args.cmap, 0.16 + 0.84 * u)
        px0, py0 = world_to_canvas(x0, y0, xmin, xmax, ymin, ymax, canvas)
        px1, py1 = world_to_canvas(x1, y1, xmin, xmax, ymin, ymax, canvas)
        canvas.draw_line(px0, py0, px1, py1, col, priority=2)

    title = f"Phase Portrait ({parts[0]} vs {parts[1]}) :: {preset.name} ({preset.regime})"
    footer = (
        f"x={xlabel} [{xmin:.2f}..{xmax:.2f}] | y={ylabel} [{ymin:.2f}..{ymax:.2f}] | "
        f"E={sim.e0:.4f} J | max|dE|={sim.max_energy_err:.2e}"
    )
    print(box_frame(title, canvas.render_lines(use_color), footer, args.cols, use_color))

    if args.svg:
        # Break polylines at angle wrap discontinuities
        segments: List[Tuple[Tuple[int, int, int], List[Tuple[float, float]]]] = []
        cur_seg: List[Tuple[float, float]] = [pts[0]]
        for i in range(1, n):
            x0, y0 = pts[i - 1]
            x1, y1 = pts[i]
            jump = (
                (parts[0].startswith("theta") and abs(x1 - x0) > PI)
                or (parts[1].startswith("theta") and abs(y1 - y0) > PI)
            )
            if jump:
                if len(cur_seg) >= 2:
                    u = i / max(1, n - 1)
                    segments.append((sample_cmap(args.cmap, 0.18 + 0.82 * u), cur_seg))
                cur_seg = [(x1, y1)]
            else:
                cur_seg.append((x1, y1))
        if len(cur_seg) >= 2:
            segments.append((sample_cmap(args.cmap, 0.92), cur_seg))

        export_scatter_svg(
            args.svg,
            title=f"Phase Portrait — {preset.name} ({parts[0]} vs {parts[1]})",
            subtitle=f"T={duration:g}s, E={sim.e0:.4f} J, max|dE|={sim.max_energy_err:.2e}, flips={sim.total_flips}",
            xlabel=xlabel,
            ylabel=ylabel,
            groups=segments,
            xmin=xmin,
            xmax=xmax,
            ymin=ymin,
            ymax=ymax,
            mode="line",
            theme=args.svg_theme,
        )
        print(f"Saved vector SVG plate -> {args.svg}", file=sys.stderr)
    return 0


def cmd_metrics(args: argparse.Namespace) -> int:
    preset, params, ic = resolve_preset_and_state(args)
    duration = args.time if args.time is not None else preset.default_time
    dt = args.dt if args.dt is not None else preset.default_dt

    sim = simulate_trajectory(ic, params, duration=duration, dt=dt, sample_every=max(1, args.every))

    if args.csv:
        writer = csv.writer(sys.stdout)
        writer.writerow([
            "step", "t", "theta1", "theta2", "omega1", "omega2",
            "p1", "p2", "x1", "y1", "x2", "y2",
            "kinetic", "potential", "energy", "energy_err", "flips",
        ])
        for s in sim.samples:
            p1, p2 = compute_momenta(s.t1, s.t2, s.w1, s.w2, params)
            writer.writerow([
                s.step,
                f"{s.t:.5f}",
                f"{s.t1:.6f}",
                f"{s.t2:.6f}",
                f"{s.w1:.6f}",
                f"{s.w2:.6f}",
                f"{p1:.6f}",
                f"{p2:.6f}",
                f"{s.x1:.6f}",
                f"{s.y1:.6f}",
                f"{s.x2:.6f}",
                f"{s.y2:.6f}",
                f"{s.kinetic:.6f}",
                f"{s.potential:.6f}",
                f"{s.energy:.8f}",
                f"{abs(s.energy - sim.e0):.3e}",
                s.flips,
            ])
        return 0

    lam = estimate_benettin_lyapunov(ic, params, duration=max(duration, 20.0), dt=dt)
    w_slow, w_fast = params.normal_mode_frequencies()
    max_w1 = max(abs(s.w1) for s in sim.samples)
    max_w2 = max(abs(s.w2) for s in sim.samples)
    max_T = max(s.kinetic for s in sim.samples)
    regime_est = "Chaotic (lambda > 0.1)" if lam > 0.1 else "Regular / Quasi-Periodic (lambda ~ 0)"

    print(f"pendulum-atlas metrics :: {preset.name} ({preset.regime})")
    print(f"  Parameters     : m1={params.m1:g}, m2={params.m2:g}, L1={params.L1:g}, L2={params.L2:g}, g={params.g:g}")
    print(f"  Initial state  : theta=({math.degrees(ic[0]):.2f}°, {math.degrees(ic[1]):.2f}°), omega=({ic[2]:.3f}, {ic[3]:.3f}) rad/s")
    print(f"  Integration    : T={duration:g}s, dt={dt:g}s ({len(sim.samples)} sampled points)")
    print(f"  Energy         : E0={sim.e0:.6f} J (E_rel={sim.e0 - params.v_min:.4f} J, E_flip={params.flip_energy_threshold:.4f} J)")
    print(f"  Conservation   : max |E(t) - E0| = {sim.max_energy_err:.3e} J")
    print(f"  Kinematics     : max |omega1|={max_w1:.3f} rad/s, max |omega2|={max_w2:.3f} rad/s, peak T={max_T:.3f} J")
    print(f"  Flips          : {sim.total_flips} total" + (f" (first at t={sim.first_flip_time:.3f}s)" if sim.first_flip_time else " (none)"))
    print(f"  Linear modes   : omega_slow={w_slow:.4f} rad/s, omega_fast={w_fast:.4f} rad/s")
    print(f"  Lyapunov (MLE) : lambda_max = {lam:.4f} s^-1 -> {regime_est}")
    return 0


# ---------------------------------------------------------------------------
# Argument Parser
# ---------------------------------------------------------------------------

def add_physics_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--theta1", type=float, default=None, help="Override initial theta1 in degrees")
    p.add_argument("--theta2", type=float, default=None, help="Override initial theta2 in degrees")
    p.add_argument("--omega1", type=float, default=None, help="Override initial omega1 in rad/s")
    p.add_argument("--omega2", type=float, default=None, help="Override initial omega2 in rad/s")
    p.add_argument("--m1", type=float, default=None, help="Upper bob mass (kg)")
    p.add_argument("--m2", type=float, default=None, help="Lower bob mass (kg)")
    p.add_argument("--L1", type=float, default=None, help="Upper rod length (m)")
    p.add_argument("--L2", type=float, default=None, help="Lower rod length (m)")
    p.add_argument("-g", "--gravity", dest="g", type=float, default=None, help="Gravity (m/s^2)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pendulum_atlas.py",
        description="Pure-Python RK4 Hamiltonian Double-Pendulum & Phase-Space Chaos Studio",
    )
    parser.add_argument("--version", action="version", version=f"pendulum-atlas {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # presets
    p_pre = sub.add_parser("presets", help="List curated double-pendulum dynamical regimes")
    p_pre.add_argument("-v", "--verbose", action="store_true", help="Show full physics details")
    p_pre.add_argument("--no-color", action="store_true", help="Disable ANSI color")
    p_pre.add_argument("--force-color", action="store_true", help="Force ANSI color even when piped")
    p_pre.set_defaults(func=cmd_presets)

    # render
    p_ren = sub.add_parser("render", help="Render real-space double-pendulum trajectory in Braille + SVG")
    p_ren.add_argument("preset", nargs="?", default="chaos", help="Preset name (default: chaos)")
    add_physics_args(p_ren)
    p_ren.add_argument("-t", "--time", type=float, default=None, help="Simulation duration in seconds")
    p_ren.add_argument("--dt", type=float, default=None, help="RK4 timestep in seconds")
    p_ren.add_argument("--every", type=int, default=2, help="Sample stride in RK4 steps")
    p_ren.add_argument("--cols", type=int, default=64, help="Terminal canvas width in Braille cells")
    p_ren.add_argument("--rows", type=int, default=26, help="Terminal canvas height in Braille cells")
    p_ren.add_argument("--cmap", choices=sorted(COLORMAPS), default="inferno", help="Trail colormap")
    p_ren.add_argument("--tail", type=int, default=None, help="Only draw last N sampled points")
    p_ren.add_argument("--animate", action="store_true", help="Animate trajectory in terminal")
    p_ren.add_argument("--fps", type=float, default=24.0, help="Animation frame rate")
    p_ren.add_argument("--svg", type=str, default=None, help="Export archival vector SVG plate")
    p_ren.add_argument("--svg-theme", choices=sorted(SVG_THEMES), default="dark", help="SVG theme")
    p_ren.add_argument("--no-color", action="store_true", help="Disable ANSI color")
    p_ren.set_defaults(func=cmd_render)

    # butterfly
    p_but = sub.add_parser("butterfly", help="Twin-pendulum butterfly divergence & Lyapunov analysis")
    p_but.add_argument("preset", nargs="?", default="chaos", help="Preset name (default: chaos)")
    add_physics_args(p_but)
    p_but.add_argument("--eps", type=float, default=1e-5, help="Initial theta2 perturbation in radians")
    p_but.add_argument("--horizon", type=float, default=0.5, help="Macroscopic divergence threshold (rad)")
    p_but.add_argument("-t", "--time", type=float, default=None, help="Simulation duration in seconds")
    p_but.add_argument("--dt", type=float, default=None, help="RK4 timestep in seconds")
    p_but.add_argument("--every", type=int, default=4, help="Sample stride in RK4 steps")
    p_but.add_argument("--cols", type=int, default=38, help="Per-panel width in Braille cells")
    p_but.add_argument("--rows", type=int, default=18, help="Panel height in Braille cells")
    p_but.add_argument("--overlay", action="store_true", help="Overlay both pendulums on one canvas")
    p_but.add_argument("--tail", type=int, default=None, help="Only draw last N sampled points")
    p_but.add_argument("--animate", action="store_true", help="Animate divergence live")
    p_but.add_argument("--fps", type=float, default=22.0, help="Animation frame rate")
    p_but.add_argument("--svg", type=str, default=None, help="Export twin divergence vector SVG")
    p_but.add_argument("--svg-theme", choices=sorted(SVG_THEMES), default="dark", help="SVG theme")
    p_but.add_argument("--csv", action="store_true", help="Output divergence time-series as CSV")
    p_but.add_argument("--no-color", action="store_true", help="Disable ANSI color")
    p_but.set_defaults(func=cmd_butterfly)

    # poincare
    p_poi = sub.add_parser("poincare", help="Exact Henon Poincare surface of section (theta1=0, omega1>0)")
    p_poi.add_argument("preset", nargs="?", default="mixed", help="Preset name (default: mixed)")
    add_physics_args(p_poi)
    p_poi.add_argument("--orbits", type=int, default=10, help="Number of iso-energy orbits to sample")
    p_poi.add_argument("-t", "--time", type=float, default=80.0, help="Integration time per orbit (s)")
    p_poi.add_argument("--dt", type=float, default=0.006, help="RK4 timestep (s)")
    p_poi.add_argument("--max-points", type=int, default=220, help="Max section crossings per orbit")
    p_poi.add_argument("--y-axis", choices=("omega2", "p2"), default="omega2", help="Vertical coordinate")
    p_poi.add_argument("--cols", type=int, default=72, help="Canvas width in Braille cells")
    p_poi.add_argument("--rows", type=int, default=24, help="Canvas height in Braille cells")
    p_poi.add_argument("--svg", type=str, default=None, help="Export Poincare section SVG")
    p_poi.add_argument("--svg-theme", choices=sorted(SVG_THEMES), default="dark", help="SVG theme")
    p_poi.add_argument("--csv", action="store_true", help="Output section crossings as CSV")
    p_poi.add_argument("--no-color", action="store_true", help="Disable ANSI color")
    p_poi.set_defaults(func=cmd_poincare)

    # atlas
    p_atl = sub.add_parser("atlas", help="2D (theta1, theta2) fractal flip-time or FTLE chaos atlas")
    p_atl.add_argument("--metric", choices=("flip", "lyapunov"), default="flip", help="Atlas metric")
    p_atl.add_argument("--width", type=int, default=64, help="Horizontal resolution in pixels/cols")
    p_atl.add_argument("--height", type=int, default=48, help="Vertical resolution in pixels (2px/row)")
    p_atl.add_argument("-t", "--time", type=float, default=10.0, help="Max integration horizon (s)")
    p_atl.add_argument("--dt", type=float, default=0.025, help="RK4 timestep (s)")
    p_atl.add_argument("--m1", type=float, default=1.0, help="Upper bob mass")
    p_atl.add_argument("--m2", type=float, default=1.0, help="Lower bob mass")
    p_atl.add_argument("--L1", type=float, default=1.0, help="Upper rod length")
    p_atl.add_argument("--L2", type=float, default=1.0, help="Lower rod length")
    p_atl.add_argument("-g", "--gravity", dest="g", type=float, default=9.81, help="Gravity")
    p_atl.add_argument("--cmap", choices=sorted(COLORMAPS), default="inferno", help="Atlas colormap")
    p_atl.add_argument("--ppm", type=str, default=None, help="Export binary P6 PPM image")
    p_atl.add_argument("--scale", type=int, default=4, help="Integer upscale factor for PPM export")
    p_atl.add_argument("--no-color", action="store_true", help="Disable ANSI color (ASCII fallback)")
    p_atl.set_defaults(func=cmd_atlas)

    # phase
    p_ph = sub.add_parser("phase", help="2D phase-space portrait (e.g., theta2,omega2 or p1,p2)")
    p_ph.add_argument("preset", nargs="?", default="beats", help="Preset name (default: beats)")
    add_physics_args(p_ph)
    p_ph.add_argument("--axes", type=str, default="theta2,omega2", help="Pair of axes: theta1,theta2,omega1,omega2,p1,p2")
    p_ph.add_argument("-t", "--time", type=float, default=None, help="Simulation duration (s)")
    p_ph.add_argument("--dt", type=float, default=None, help="RK4 timestep (s)")
    p_ph.add_argument("--every", type=int, default=2, help="Sample stride in RK4 steps")
    p_ph.add_argument("--cols", type=int, default=68, help="Canvas width in Braille cells")
    p_ph.add_argument("--rows", type=int, default=24, help="Canvas height in Braille cells")
    p_ph.add_argument("--cmap", choices=sorted(COLORMAPS), default="aurora", help="Trajectory colormap")
    p_ph.add_argument("--svg", type=str, default=None, help="Export vector SVG phase portrait")
    p_ph.add_argument("--svg-theme", choices=sorted(SVG_THEMES), default="dark", help="SVG theme")
    p_ph.add_argument("--no-color", action="store_true", help="Disable ANSI color")
    p_ph.set_defaults(func=cmd_phase)

    # metrics
    p_met = sub.add_parser("metrics", help="Dynamical summary or CSV telemetry for braille-scope & sonify")
    p_met.add_argument("preset", nargs="?", default="chaos", help="Preset name (default: chaos)")
    add_physics_args(p_met)
    p_met.add_argument("-t", "--time", type=float, default=None, help="Simulation duration (s)")
    p_met.add_argument("--dt", type=float, default=None, help="RK4 timestep (s)")
    p_met.add_argument("--every", type=int, default=5, help="Sample stride in RK4 steps")
    p_met.add_argument("--csv", action="store_true", help="Output CSV time-series to stdout")
    p_met.set_defaults(func=cmd_metrics)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
