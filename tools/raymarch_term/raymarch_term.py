#!/usr/bin/env python3
"""raymarch-term (v1.0) — Pure-Python 3D Signed-Distance-Field Raymarcher.

Zero-dependency Python 3 sphere-tracing 3D SDF studio featuring:
- 10 iconic procedural 3D sculptures & scenes (smooth-min metaballs, CSG boolean
  architecture, TPMS gyroid minimal surface, Level-3 Menger sponge, Kaleidoscopic
  IFS Sierpinski tetrahedron, braided trefoil torus-knot, double helix, domain-
  repeated Doric temple, ringed exoplanet, and 2D-to-3D lathe goblet).
- Exact SDF primitives, CSG boolean & C2 smooth-min blending, domain repetition,
  helical twisting, and kaleidoscopic plane folding.
- 4-tap tetrahedron surface normals, soft penumbra shadows, 5-tap multi-scale SDF
  ambient occlusion, Schlick Fresnel rim lighting, 1-bounce specular reflections,
  and ACES filmic tone mapping.
- 7 render passes: shaded, normal, depth, steps (Lipschitz bottleneck heatmap),
  ao, albedo, and edges (depth+normal Sobel silhouette detector).
- 2D SDF cross-section inspector (`slice`) with live Eikonal |grad d| audit and
  true marching-squares vector iso-contour SVG export.
- Multi-pass breakdown (`passes`), side-by-side `compare`, 3x2 `gallery`, orbiting
  `--animate` turntables, binary P6 PPM export, archival SVG plates (4 themes),
  and `--csv` telemetry / single-ray sphere-tracing logs for `braille-scope` & `sonify`.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import sys
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

__version__ = "1.0.0"

# =============================================================================
# 1. Core Scalar Vector & Color Utilities (zero object allocations in hot loop)
# =============================================================================

EPS_HIT = 0.0018
EPS_NORMAL = 0.0012
MAX_DIST = 28.0
SQRT3_INV = 0.5773502691896258
TAU = 2.0 * math.pi


def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else (hi if v > hi else v)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 == edge0:
        return 0.0 if x < edge0 else 1.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def normalize3(x: float, y: float, z: float) -> Tuple[float, float, float]:
    n = math.sqrt(x * x + y * y + z * z)
    if n < 1e-12:
        return 0.0, 1.0, 0.0
    inv = 1.0 / n
    return x * inv, y * inv, z * inv


def cross3(
    ax: float, ay: float, az: float, bx: float, by: float, bz: float
) -> Tuple[float, float, float]:
    return ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx


def aces_tonemap(v: float) -> float:
    """Narkowicz 2015 ACES filmic tone curve + sRGB gamma approximation."""
    if v <= 0.0:
        return 0.0
    mapped = (v * (2.51 * v + 0.03)) / (v * (2.43 * v + 0.59) + 0.14)
    mapped = 0.0 if mapped < 0.0 else (1.0 if mapped > 1.0 else mapped)
    return mapped ** 0.45454545454545453


def rgb_to_u8(r: float, g: float, b: float) -> Tuple[int, int, int]:
    return (
        int(clamp(r, 0.0, 1.0) * 255.0 + 0.5),
        int(clamp(g, 0.0, 1.0) * 255.0 + 0.5),
        int(clamp(b, 0.0, 1.0) * 255.0 + 0.5),
    )


def rgb_luma(r: int, g: int, b: int) -> float:
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0


# =============================================================================
# 2. Colormaps (for depth, steps, and 2D SDF slices)
# =============================================================================

COLORMAPS: Dict[str, List[Tuple[float, Tuple[float, float, float]]]] = {
    "inferno": [
        (0.00, (0.01, 0.00, 0.05)),
        (0.25, (0.26, 0.04, 0.41)),
        (0.50, (0.58, 0.15, 0.40)),
        (0.75, (0.87, 0.32, 0.23)),
        (0.92, (0.99, 0.65, 0.05)),
        (1.00, (0.99, 0.99, 0.65)),
    ],
    "viridis": [
        (0.00, (0.27, 0.00, 0.33)),
        (0.25, (0.23, 0.32, 0.55)),
        (0.50, (0.13, 0.57, 0.55)),
        (0.75, (0.37, 0.79, 0.38)),
        (1.00, (0.99, 0.91, 0.15)),
    ],
    "plasma": [
        (0.00, (0.05, 0.03, 0.53)),
        (0.25, (0.49, 0.01, 0.66)),
        (0.50, (0.80, 0.28, 0.47)),
        (0.75, (0.97, 0.58, 0.25)),
        (1.00, (0.94, 0.98, 0.13)),
    ],
    "ice": [
        (0.00, (0.03, 0.06, 0.14)),
        (0.30, (0.08, 0.24, 0.48)),
        (0.65, (0.22, 0.62, 0.82)),
        (0.88, (0.66, 0.91, 0.97)),
        (1.00, (0.97, 0.99, 1.00)),
    ],
    "bone": [
        (0.00, (0.02, 0.02, 0.03)),
        (0.35, (0.24, 0.28, 0.36)),
        (0.70, (0.58, 0.67, 0.74)),
        (1.00, (0.98, 0.98, 0.96)),
    ],
    "turbo": [
        (0.00, (0.19, 0.07, 0.23)),
        (0.22, (0.16, 0.48, 0.92)),
        (0.45, (0.12, 0.81, 0.60)),
        (0.68, (0.85, 0.86, 0.20)),
        (0.86, (0.98, 0.42, 0.11)),
        (1.00, (0.52, 0.03, 0.02)),
    ],
}


def sample_colormap(name: str, t: float) -> Tuple[float, float, float]:
    stops = COLORMAPS.get(name, COLORMAPS["inferno"])
    t = clamp(t, 0.0, 1.0)
    for idx in range(len(stops) - 1):
        t0, c0 = stops[idx]
        t1, c1 = stops[idx + 1]
        if t <= t1:
            u = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
            return (
                c0[0] + (c1[0] - c0[0]) * u,
                c0[1] + (c1[1] - c0[1]) * u,
                c0[2] + (c1[2] - c0[2]) * u,
            )
    return stops[-1][1]


# =============================================================================
# 3. Exact 3D SDF Primitives & CSG Operations
# =============================================================================

def sd_sphere(x: float, y: float, z: float, r: float) -> float:
    return math.sqrt(x * x + y * y + z * z) - r


def sd_box(x: float, y: float, z: float, bx: float, by: float, bz: float) -> float:
    qx = abs(x) - bx
    qy = abs(y) - by
    qz = abs(z) - bz
    ox = qx if qx > 0.0 else 0.0
    oy = qy if qy > 0.0 else 0.0
    oz = qz if qz > 0.0 else 0.0
    out_d = math.sqrt(ox * ox + oy * oy + oz * oz)
    m = qx if qx > qy else qy
    if qz > m:
        m = qz
    in_d = m if m < 0.0 else 0.0
    return out_d + in_d


def sd_round_box(
    x: float, y: float, z: float, bx: float, by: float, bz: float, r: float
) -> float:
    return sd_box(x, y, z, bx - r, by - r, bz - r) - r


def sd_torus(x: float, y: float, z: float, major_r: float, minor_r: float) -> float:
    q = math.sqrt(x * x + z * z) - major_r
    return math.sqrt(q * q + y * y) - minor_r


def sd_cylinder_y(x: float, y: float, z: float, rad: float, half_h: float) -> float:
    dx = math.sqrt(x * x + z * z) - rad
    dy = abs(y) - half_h
    ox = dx if dx > 0.0 else 0.0
    oy = dy if dy > 0.0 else 0.0
    out_d = math.sqrt(ox * ox + oy * oy)
    in_d = dx if dx > dy else dy
    if in_d > 0.0:
        in_d = 0.0
    return out_d + in_d


def sd_capsule(
    x: float,
    y: float,
    z: float,
    ax: float,
    ay: float,
    az: float,
    bx: float,
    by: float,
    bz: float,
    r: float,
) -> float:
    pax, pay, paz = x - ax, y - ay, z - az
    bax, bay, baz = bx - ax, by - ay, bz - az
    denom = bax * bax + bay * bay + baz * baz
    if denom < 1e-12:
        return math.sqrt(pax * pax + pay * pay + paz * paz) - r
    h = (pax * bax + pay * bay + paz * baz) / denom
    h = 0.0 if h < 0.0 else (1.0 if h > 1.0 else h)
    dx = pax - bax * h
    dy = pay - bay * h
    dz = paz - baz * h
    return math.sqrt(dx * dx + dy * dy + dz * dz) - r


def sd_octahedron_bound(x: float, y: float, z: float, s: float) -> float:
    return (abs(x) + abs(y) + abs(z) - s) * SQRT3_INV


def smin(a: float, b: float, k: float) -> float:
    """Quadratic polynomial C1 smooth minimum (Inigo Quilez)."""
    if k <= 1e-8:
        return a if a < b else b
    h = k - abs(a - b)
    if h <= 0.0:
        return a if a < b else b
    m = h / k
    return (a if a < b else b) - m * m * k * 0.25


def smin_blend(a: float, b: float, k: float) -> Tuple[float, float]:
    """Polynomial smooth minimum returning (distance, blend_factor in [0, 1])."""
    if k <= 1e-8:
        return (a, 0.0) if a < b else (b, 1.0)
    h = max(k - abs(a - b), 0.0) / k
    d = min(a, b) - h * h * k * 0.25
    # blend_t = 0 means pure a, 1 means pure b
    if a < b:
        t = 0.5 * h
    else:
        t = 1.0 - 0.5 * h
    return d, t


def smax(a: float, b: float, k: float) -> float:
    """Smooth maximum (smooth intersection / smooth subtraction with -b)."""
    return -smin(-a, -b, k)


def op_rep_lim(coord: float, spacing: float, lim: float) -> float:
    """Limited domain repetition along one axis: repeats [-lim, lim] copies."""
    idx = round(coord / spacing)
    if idx < -lim:
        idx = -lim
    elif idx > lim:
        idx = lim
    return coord - spacing * idx


# =============================================================================
# 4. Scene Descriptions & 10 Iconic SDF Sculptures
# =============================================================================

@dataclass(frozen=True)
class Material:
    """Shading properties for a surface hit."""
    albedo: Tuple[float, float, float]
    roughness: float = 0.35
    metallic: float = 0.0
    reflect: float = 0.0
    rim: float = 0.18
    emissive: Tuple[float, float, float] = (0.0, 0.0, 0.0)


@dataclass(frozen=True)
class ScenePreset:
    name: str
    title: str
    category: str
    summary: str
    formula: str
    default_yaw: float
    default_pitch: float
    default_dist: float
    target: Tuple[float, float, float]
    fov: float
    light_dir: Tuple[float, float, float]
    bg_top: Tuple[float, float, float]
    bg_bot: Tuple[float, float, float]
    has_floor: bool
    floor_y: float
    floor_reflect: float
    bound_center: Tuple[float, float, float]
    bound_radius: float
    step_scale: float
    default_smooth_k: float
    sdf_hero: Callable[[float, float, float, float], Tuple[float, int]]
    material_fn: Callable[[float, float, float, int, float], Material]


def _checker_floor_mat(
    x: float, z: float, dark: Tuple[float, float, float], light: Tuple[float, float, float], reflect: float
) -> Material:
    cx = math.floor(x * 0.9) & 1
    cz = math.floor(z * 0.9) & 1
    col = light if (cx ^ cz) else dark
    # Radial distance fade so studio floor blends gracefully into horizon
    r2 = x * x + z * z
    fade = math.exp(-0.025 * r2)
    avg = (
        0.5 * (dark[0] + light[0]),
        0.5 * (dark[1] + light[1]),
        0.5 * (dark[2] + light[2]),
    )
    albedo = (
        lerp(avg[0], col[0], fade),
        lerp(avg[1], col[1], fade),
        lerp(avg[2], col[2], fade),
    )
    return Material(albedo=albedo, roughness=0.45, reflect=reflect, rim=0.05)


# --- Scene 1: CSG Boolean Sculpture ------------------------------------------

def _sdf_csg(x: float, y: float, z: float, smooth_k: float) -> Tuple[float, int]:
    # Outer chamfered cube minus central sphere and 3 orthogonal cylindrical tunnels
    d_box = sd_round_box(x, y, z, 0.92, 0.92, 0.92, 0.12)
    d_cut_s = sd_sphere(x, y, z, 1.16)
    d_cx = math.sqrt(y * y + z * z) - 0.44
    d_cy = math.sqrt(x * x + z * z) - 0.44
    d_cz = math.sqrt(x * x + y * y) - 0.44
    d_tunnels = d_cx if d_cx < d_cy else d_cy
    if d_cz < d_tunnels:
        d_tunnels = d_cz
    d_cut = d_cut_s if d_cut_s < d_tunnels else d_tunnels
    # Boolean subtraction: max(d_box, -d_cut) (optionally smoothed via smooth_k)
    if smooth_k > 0.001:
        d_shell = smax(d_box, -d_cut, smooth_k)
    else:
        d_shell = d_box if d_box > -d_cut else -d_cut

    # Material split: outer faces vs carved cavity
    shell_mat = 2 if (-d_cut > d_box - 0.015) else 1

    # Floating burnished-gold inner core + tiny equatorial ring
    d_core = sd_sphere(x, y, z, 0.44)
    d_ring = sd_torus(x, y, z, 0.62, 0.055)
    if d_ring < d_core:
        d_core = d_ring
        core_mat = 4
    else:
        core_mat = 3

    if d_core < d_shell:
        return d_core, core_mat
    return d_shell, shell_mat


def _mat_csg(x: float, y: float, z: float, mat_id: int, smooth_k: float) -> Material:
    if mat_id == 0:
        return _checker_floor_mat(x, z, (0.14, 0.16, 0.21), (0.24, 0.27, 0.34), 0.16)
    if mat_id == 1:
        return Material(albedo=(0.20, 0.56, 0.72), roughness=0.28, rim=0.22)
    if mat_id == 2:
        return Material(albedo=(0.82, 0.34, 0.24), roughness=0.38, rim=0.14)
    if mat_id == 3:
        return Material(albedo=(0.98, 0.78, 0.28), roughness=0.16, metallic=0.75, reflect=0.25, rim=0.35)
    return Material(albedo=(0.86, 0.92, 0.98), roughness=0.18, metallic=0.6, rim=0.30)


# --- Scene 2: Smooth-Min Metaballs -------------------------------------------

_METABALL_SPECS = (
    # (cx, cy, cz, radius, (r, g, b))
    (-0.56,  0.18,  0.12, 0.54, (0.98, 0.42, 0.22)),  # coral orange
    ( 0.55,  0.04, -0.10, 0.50, (0.18, 0.78, 0.92)),  # electric cyan
    ( 0.04,  0.64, -0.18, 0.44, (0.94, 0.28, 0.58)),  # magenta rose
    (-0.14, -0.34,  0.38, 0.42, (0.96, 0.80, 0.24)),  # warm gold
    ( 0.18, -0.22, -0.44, 0.38, (0.52, 0.36, 0.96)),  # ultraviolet
)


def _sdf_metaballs(x: float, y: float, z: float, smooth_k: float) -> Tuple[float, int]:
    k = smooth_k if smooth_k > 0.0 else 0.0
    sqrt = math.sqrt
    b0 = _METABALL_SPECS[0]
    dx, dy, dz = x - b0[0], y - b0[1], z - b0[2]
    d = sqrt(dx * dx + dy * dy + dz * dz) - b0[3]
    for idx in range(1, 5):
        cx, cy, cz, rad, _ = _METABALL_SPECS[idx]
        dx, dy, dz = x - cx, y - cy, z - cz
        di = sqrt(dx * dx + dy * dy + dz * dz) - rad
        d = smin(d, di, k)
    return d, 1


def _mat_metaballs(x: float, y: float, z: float, mat_id: int, smooth_k: float) -> Material:
    if mat_id == 0:
        return _checker_floor_mat(x, z, (0.09, 0.10, 0.15), (0.17, 0.19, 0.26), 0.28)
    # Softmax inverse-distance color blending across all metaballs!
    k = max(smooth_k, 0.06)
    inv_temp = 2.4 / k
    sqrt = math.sqrt
    dists = []
    min_d = 1e9
    for cx, cy, cz, rad, _ in _METABALL_SPECS:
        dx, dy, dz = x - cx, y - cy, z - cz
        di = sqrt(dx * dx + dy * dy + dz * dz) - rad
        dists.append(di)
        if di < min_d:
            min_d = di
    wsum = 0.0
    cr = cg = cb = 0.0
    for di, (_, _, _, _, col) in zip(dists, _METABALL_SPECS):
        w = math.exp(-clamp((di - min_d) * inv_temp, 0.0, 20.0))
        wsum += w
        cr += w * col[0]
        cg += w * col[1]
        cb += w * col[2]
    inv_w = 1.0 / max(wsum, 1e-9)
    return Material(
        albedo=(cr * inv_w, cg * inv_w, cb * inv_w),
        roughness=0.18,
        reflect=0.18,
        rim=0.32,
    )


# --- Scene 3: TPMS Gyroid Minimal Surface ------------------------------------

def _sdf_gyroid(x: float, y: float, z: float, smooth_k: float) -> Tuple[float, int]:
    # Sphere outer envelope carved by Triply Periodic Minimal Surface gyroid
    r = math.sqrt(x * x + y * y + z * z)
    d_outer = r - 1.16
    s = 4.2
    sx, sy, sz = x * s, y * s, z * s
    g = (
        math.sin(sx) * math.cos(sy)
        + math.sin(sy) * math.cos(sz)
        + math.sin(sz) * math.cos(sx)
    )
    # Signed distance to thin minimal-surface shell |g| <= thickness
    # Max |grad(g)| = sqrt(3) ~ 1.732, so dividing by s * 1.45 bounds |grad| <= 1.20
    d_gyr = (abs(g) - 0.24) / (s * 1.45)
    # Intersect gyroid shell with outer sphere (and hollow core)
    d_shell = d_outer if d_outer > d_gyr else d_gyr
    d_core = r - 0.36
    if d_core < d_shell:
        return d_core, 3
    # Distinguish exterior sphere cut vs interior gyroid tunnels
    mat_id = 1 if d_outer > d_gyr - 0.01 else (2 if g >= 0.0 else 4)
    return d_shell, mat_id


def _mat_gyroid(x: float, y: float, z: float, mat_id: int, smooth_k: float) -> Material:
    if mat_id == 0:
        return _checker_floor_mat(x, z, (0.10, 0.13, 0.17), (0.18, 0.22, 0.27), 0.15)
    if mat_id == 1:
        return Material(albedo=(0.88, 0.91, 0.89), roughness=0.25, rim=0.22)
    if mat_id == 2:
        return Material(albedo=(0.14, 0.68, 0.66), roughness=0.34, rim=0.20)
    if mat_id == 3:
        return Material(
            albedo=(1.0, 0.68, 0.22),
            roughness=0.20,
            rim=0.40,
            emissive=(0.24, 0.11, 0.02),
        )
    return Material(albedo=(0.84, 0.44, 0.26), roughness=0.36, rim=0.16)


# --- Scene 4: Level-3 Menger Sponge Fractal ----------------------------------

def _sdf_menger(x: float, y: float, z: float, smooth_k: float) -> Tuple[float, int]:
    d = sd_box(x, y, z, 1.0, 1.0, 1.0)
    s = 1.0
    mat_level = 1
    for level in range(3):
        ax = ((x * s) % 2.0) - 1.0
        ay = ((y * s) % 2.0) - 1.0
        az = ((z * s) % 2.0) - 1.0
        s *= 3.0
        rx = abs(1.0 - 3.0 * abs(ax))
        ry = abs(1.0 - 3.0 * abs(ay))
        rz = abs(1.0 - 3.0 * abs(az))
        da = rx if rx > ry else ry
        db = ry if ry > rz else rz
        dc = rz if rz > rx else rx
        c = da if da < db else db
        if dc < c:
            c = dc
        c = (c - 1.0) / s
        if c > d:
            d = c
            mat_level = level + 2
    return d, mat_level


def _mat_menger(x: float, y: float, z: float, mat_id: int, smooth_k: float) -> Material:
    if mat_id == 0:
        return _checker_floor_mat(x, z, (0.13, 0.12, 0.14), (0.22, 0.20, 0.22), 0.12)
    # Warm architectural sandstone palette subtly shifting by fractal depth
    pal = {
        1: (0.86, 0.72, 0.56),
        2: (0.78, 0.48, 0.34),
        3: (0.62, 0.34, 0.28),
        4: (0.46, 0.26, 0.26),
    }
    return Material(albedo=pal.get(mat_id, (0.8, 0.65, 0.5)), roughness=0.52, rim=0.14)


# --- Scene 5: Kaleidoscopic IFS Sierpinski Tetrahedron -----------------------

def _sdf_octa_ifs(x: float, y: float, z: float, smooth_k: float) -> Tuple[float, int]:
    # Classic 5-iteration tetrahedral KIFS plane-folding
    px, py, pz = x, y - 0.12, z
    scale = 2.0
    trap = 1e9
    for _ in range(5):
        if px + py < 0.0:
            px, py = -py, -px
        if px + pz < 0.0:
            px, pz = -pz, -px
        if py + pz < 0.0:
            py, pz = -pz, -py
        px = px * scale - 0.92
        py = py * scale - 0.92
        pz = pz * scale - 0.92
        r2 = px * px + py * py + pz * pz
        if r2 < trap:
            trap = r2
    d = (sd_octahedron_bound(px, py, pz, 1.38)) * (scale ** -5)
    mat_id = 1 if trap < 1.2 else (2 if trap < 2.6 else 3)
    return d, mat_id


def _mat_octa_ifs(x: float, y: float, z: float, mat_id: int, smooth_k: float) -> Material:
    if mat_id == 0:
        return _checker_floor_mat(x, z, (0.09, 0.12, 0.13), (0.16, 0.21, 0.22), 0.18)
    if mat_id == 1:
        return Material(albedo=(0.95, 0.78, 0.34), roughness=0.22, metallic=0.55, rim=0.30)
    if mat_id == 2:
        return Material(albedo=(0.18, 0.72, 0.58), roughness=0.30, rim=0.25)
    return Material(albedo=(0.14, 0.44, 0.54), roughness=0.36, rim=0.22)


# --- Scene 6: Twisted Trefoil Torus-Knot -------------------------------------

def _sdf_torus_knot(x: float, y: float, z: float, smooth_k: float) -> Tuple[float, int]:
    # Braided (2, 3) trefoil torus-knot via polar cross-section twist
    r = math.sqrt(x * x + z * z)
    ang = math.atan2(z, x)
    # Local 2D cross-section coordinates around major ring R=1.0
    qx = r - 0.98
    qy = y
    # Rotate cross-section by 1.5 * ang -> closes after 2 orbits (3/2 twist!)
    twist = 1.5 * ang
    ca = math.cos(twist)
    sa = math.sin(twist)
    rx = ca * qx - sa * qy
    ry = sa * qx + ca * qy
    # Two opposing strands in the twisted cross-section form a single continuous (2,3) trefoil!
    d1 = math.sqrt((rx - 0.30) * (rx - 0.30) + ry * ry) - 0.19
    d2 = math.sqrt((rx + 0.30) * (rx + 0.30) + ry * ry) - 0.19
    d_knot = smin(d1, d2, smooth_k) if smooth_k > 0.001 else (d1 if d1 < d2 else d2)
    # Slight vertical undulation for sculptural balance
    mat_id = 1 if d1 < d2 else 2
    return d_knot, mat_id


def _mat_torus_knot(x: float, y: float, z: float, mat_id: int, smooth_k: float) -> Material:
    if mat_id == 0:
        return _checker_floor_mat(x, z, (0.08, 0.09, 0.16), (0.14, 0.16, 0.25), 0.30)
    ang = math.atan2(z, x)
    t = 0.5 + 0.5 * math.sin(3.0 * ang + y * 2.0)
    albedo = (
        lerp(0.24, 0.86, t),
        lerp(0.76, 0.32, t),
        lerp(0.96, 0.78, t),
    )
    return Material(albedo=albedo, roughness=0.16, metallic=0.35, reflect=0.15, rim=0.45)


# --- Scene 7: Double Helix ---------------------------------------------------

def _sdf_helix(x: float, y: float, z: float, smooth_k: float) -> Tuple[float, int]:
    # Helical twist around Y axis bounded within y in [-1.15, 1.15]
    tw = y * 2.65
    ca = math.cos(tw)
    sa = math.sin(tw)
    rx = ca * x - sa * z
    rz = sa * x + ca * z
    # Height cap
    hy = abs(y) - 1.12
    hy_pos = hy if hy > 0.0 else 0.0

    # Two helical backbone strands at rx = +/- 0.58, rz = 0
    s1 = math.sqrt((rx - 0.58) * (rx - 0.58) + rz * rz + hy_pos * hy_pos) - 0.13
    s2 = math.sqrt((rx + 0.58) * (rx + 0.58) + rz * rz + hy_pos * hy_pos) - 0.13

    # Base-pair rungs repeated along Y in twisted space!
    yr = op_rep_lim(y, 0.34, 3.0)
    # Capsule along rx in [-0.55, 0.55] at (yr, rz=0)
    clamped_rx = -0.55 if rx < -0.55 else (0.55 if rx > 0.55 else rx)
    drx = rx - clamped_rx
    d_rung = math.sqrt(drx * drx + yr * yr + rz * rz) - 0.068

    # Helical twist factor sqrt(1 + (2.65 * 0.58)^2) = 1.834 -> divide by 1.55 for Lipschitz safety
    d_strands = (s1 if s1 < s2 else s2) * 0.645
    d_rung *= 0.645
    mat_s = 1 if s1 < s2 else 2
    if d_rung < d_strands:
        return d_rung, (3 if rx >= 0.0 else 4)
    return d_strands, mat_s


def _mat_helix(x: float, y: float, z: float, mat_id: int, smooth_k: float) -> Material:
    if mat_id == 0:
        return _checker_floor_mat(x, z, (0.08, 0.11, 0.15), (0.14, 0.18, 0.24), 0.20)
    if mat_id == 1:
        return Material(albedo=(0.20, 0.62, 0.96), roughness=0.22, rim=0.35)
    if mat_id == 2:
        return Material(albedo=(0.96, 0.36, 0.32), roughness=0.22, rim=0.35)
    if mat_id == 3:
        return Material(albedo=(0.96, 0.84, 0.32), roughness=0.30, rim=0.20)
    return Material(albedo=(0.30, 0.86, 0.64), roughness=0.30, rim=0.20)


# --- Scene 8: Domain-Repeated Doric Temple Pavilion --------------------------

def _sdf_temple(x: float, y: float, z: float, smooth_k: float) -> Tuple[float, int]:
    # Stepped stylobate plinth
    d_base1 = sd_round_box(x, y + 0.88, z, 1.52, 0.10, 1.04, 0.02)
    d_base2 = sd_round_box(x, y + 0.72, z, 1.38, 0.08, 0.92, 0.02)
    d_plinth = d_base1 if d_base1 < d_base2 else d_base2

    # 5x2 fluted Doric columns via limited domain repetition (op_rep_lim)
    col_dx = op_rep_lim(x, 0.58, 2.0)
    az = abs(z)
    col_dz = az - 0.66
    r_col = math.sqrt(col_dx * col_dx + col_dz * col_dz)
    ang = math.atan2(col_dz, col_dx)
    # Subtle 12-flute column carving + classical entasis taper
    flute = 0.008 * math.cos(12.0 * ang)
    taper = 0.115 - 0.014 * clamp((y + 0.64) / 1.28, 0.0, 1.0)
    dx_c = r_col - taper + flute
    dy_c = abs(y - 0.0) - 0.64
    ox = dx_c if dx_c > 0.0 else 0.0
    oy = dy_c if dy_c > 0.0 else 0.0
    d_cols = math.sqrt(ox * ox + oy * oy) + min(max(dx_c, dy_c), 0.0)

    # Column capitals & bases
    d_cap = sd_box(col_dx, abs(y) - 0.62, col_dz, 0.16, 0.045, 0.16)
    if d_cap < d_cols:
        d_cols = d_cap

    # Entablature architrave + pitched pediment roof
    d_beam = sd_round_box(x, y - 0.76, z, 1.40, 0.11, 0.88, 0.02)
    # Triangular gable roof along X: slope along |z|
    d_roof_box = sd_box(x, y - 1.04, z, 1.46, 0.22, 0.94)
    d_slope = (y - 1.18 + 0.34 * az) * 0.946
    d_roof = d_roof_box if d_roof_box > d_slope else d_slope

    # Inner glowing bronze altar brazier
    d_altar = sd_cylinder_y(x, y + 0.44, z, 0.22, 0.20)

    d = d_plinth
    mat = 1
    if d_cols < d:
        d = d_cols
        mat = 2
    if d_beam < d:
        d = d_beam
        mat = 1
    if d_roof < d:
        d = d_roof
        mat = 3
    if d_altar < d:
        d = d_altar
        mat = 4
    return d, mat


def _mat_temple(x: float, y: float, z: float, mat_id: int, smooth_k: float) -> Material:
    if mat_id == 0:
        return _checker_floor_mat(x, z, (0.24, 0.21, 0.18), (0.34, 0.30, 0.25), 0.06)
    if mat_id == 1:
        return Material(albedo=(0.90, 0.85, 0.76), roughness=0.45, rim=0.14)
    if mat_id == 2:
        return Material(albedo=(0.95, 0.91, 0.84), roughness=0.36, rim=0.18)
    if mat_id == 3:
        return Material(albedo=(0.76, 0.42, 0.30), roughness=0.55, rim=0.12)
    return Material(
        albedo=(0.92, 0.66, 0.26),
        roughness=0.22,
        metallic=0.6,
        rim=0.28,
        emissive=(0.18, 0.08, 0.02),
    )


# --- Scene 9: Ringed Exoplanet (Saturn) --------------------------------------

def _sdf_saturn(x: float, y: float, z: float, smooth_k: float) -> Tuple[float, int]:
    # Tilt planet & rings by 24 deg around X and 12 deg around Z
    ct, st = 0.913545, 0.406737  # cos/sin 24 deg
    ty = ct * y - st * z
    tz = st * y + ct * z
    tx = x

    # Slightly oblate spheroid planet with subtle procedural surface relief
    r_p = math.sqrt(tx * tx + (ty * 1.07) * (ty * 1.07) + tz * tz)
    ripple = 0.012 * math.sin(ty * 14.0) * math.cos(tx * 4.0)
    d_planet = (r_p - 0.76) * 0.93 + ripple

    # Thin beveled ring disc with Cassini division gap
    rr = math.sqrt(tx * tx + tz * tz)
    ring_rad = abs(rr - 1.38) - 0.40
    # Carve Cassini gap at r = 1.48
    gap = 0.045 - abs(rr - 1.48)
    ring_r = ring_rad if ring_rad > gap else gap
    dy = abs(ty) - 0.018
    ox = ring_r if ring_r > 0.0 else 0.0
    oy = dy if dy > 0.0 else 0.0
    d_ring = math.sqrt(ox * ox + oy * oy) + min(max(ring_r, dy), 0.0)

    # Tiny icy shepherd moon
    d_moon = sd_sphere(tx - 1.62, ty - 0.36, tz - 0.48, 0.14)

    d = d_planet
    mat = 1
    if d_ring < d:
        d = d_ring
        mat = 2
    if d_moon < d:
        d = d_moon
        mat = 3
    return d, mat


def _mat_saturn(x: float, y: float, z: float, mat_id: int, smooth_k: float) -> Material:
    ct, st = 0.913545, 0.406737
    ty = ct * y - st * z
    tz = st * y + ct * z
    if mat_id == 1:
        # Atmospheric cloud bands
        b = 0.5 + 0.5 * math.sin(ty * 16.0 + 0.6 * math.sin(x * 3.0))
        b2 = 0.5 + 0.5 * math.cos(ty * 7.0)
        albedo = (
            lerp(0.76, 0.96, b * 0.6 + b2 * 0.4),
            lerp(0.56, 0.84, b * 0.7 + b2 * 0.3),
            lerp(0.36, 0.62, b2),
        )
        return Material(albedo=albedo, roughness=0.55, rim=0.42)
    if mat_id == 2:
        rr = math.sqrt(x * x + tz * tz)
        band = 0.5 + 0.5 * math.sin(rr * 38.0)
        albedo = (
            lerp(0.62, 0.92, band),
            lerp(0.58, 0.86, band),
            lerp(0.52, 0.76, band),
        )
        return Material(albedo=albedo, roughness=0.42, rim=0.18)
    return Material(albedo=(0.74, 0.86, 0.96), roughness=0.35, rim=0.32)


# --- Scene 10: 2D-to-3D Lathe Architectural Goblet ---------------------------

def _sdf_goblet(x: float, y: float, z: float, smooth_k: float) -> Tuple[float, int]:
    # Revolution SDF around Y: reduce (x, y, z) -> (r, y)
    r = math.sqrt(x * x + z * z)
    ang = math.atan2(z, x)

    # 1. Pedestal base disc + collar
    d_foot = sd_cylinder_y(x, y + 0.92, z, 0.54, 0.07)
    d_foot_ring = sd_torus(x, y + 0.82, z, 0.36, 0.08)
    d_base = smin(d_foot, d_foot_ring, 0.08)

    # 2. Fluted central stem + decorative knop bead
    flute = 0.014 * math.cos(10.0 * ang)
    d_stem = sd_cylinder_y(x, y + 0.42, z, 0.13 + flute, 0.42)
    d_knop = sd_torus(x, y + 0.36, z, 0.15, 0.09)
    d_stem = smin(d_stem, d_knop, 0.07)

    # 3. Tulip cup bowl (outer ellipsoid minus inner cavity & top cut)
    by = (y - 0.50) / 0.72
    d_cup_outer = (math.sqrt(r * r + by * by * 0.56) - 0.68) * 0.88
    d_cup_top = y - 0.96
    d_cup_solid = d_cup_outer if d_cup_outer > d_cup_top else d_cup_top
    # Hollow interior cavity
    by_in = (y - 0.56) / 0.72
    d_cup_inner = (math.sqrt(r * r + by_in * by_in * 0.56) - 0.58) * 0.88
    d_cup = d_cup_solid if d_cup_solid > -d_cup_inner else -d_cup_inner
    # Lip rim torus at y = 0.94
    d_lip = sd_torus(x, y - 0.94, z, 0.54, 0.048)
    d_cup = smin(d_cup, d_lip, 0.04)

    d_lower = smin(d_base, d_stem, 0.10)
    d = smin(d_lower, d_cup, 0.12)
    if d_knop < d_cup + 0.04 and y < 0.0:
        mat = 2
    elif -d_cup_inner > d_cup_solid - 0.02 and y > 0.1:
        mat = 3
    else:
        mat = 1
    return d, mat


def _mat_goblet(x: float, y: float, z: float, mat_id: int, smooth_k: float) -> Material:
    if mat_id == 0:
        return _checker_floor_mat(x, z, (0.12, 0.11, 0.14), (0.20, 0.19, 0.23), 0.22)
    if mat_id == 1:
        return Material(albedo=(0.86, 0.64, 0.34), roughness=0.20, metallic=0.68, reflect=0.22, rim=0.35)
    if mat_id == 2:
        return Material(albedo=(0.94, 0.84, 0.56), roughness=0.18, metallic=0.78, reflect=0.24, rim=0.38)
    return Material(albedo=(0.74, 0.32, 0.24), roughness=0.26, metallic=0.45, rim=0.22)


PRESETS: Dict[str, ScenePreset] = {
    "csg": ScenePreset(
        name="csg",
        title="CSG Boolean Sculpture",
        category="csg",
        summary="Chamfered cube minus sphere & orthogonal tunnels cradling a metallic gold core",
        formula="max(sdRoundBox(p,0.92,0.12), -min(sdSphere(p,1.16), tunnels)) U core",
        default_yaw=34.0,
        default_pitch=24.0,
        default_dist=4.1,
        target=(0.0, -0.04, 0.0),
        fov=40.0,
        light_dir=normalize3(0.62, 0.78, 0.52),
        bg_top=(0.07, 0.12, 0.22),
        bg_bot=(0.24, 0.30, 0.42),
        has_floor=True,
        floor_y=-1.02,
        floor_reflect=0.18,
        bound_center=(0.0, 0.0, 0.0),
        bound_radius=1.68,
        step_scale=1.0,
        default_smooth_k=0.04,
        sdf_hero=_sdf_csg,
        material_fn=_mat_csg,
    ),
    "metaballs": ScenePreset(
        name="metaballs",
        title="Smooth-Min Metaballs",
        category="organic",
        summary="Five hovering spheres fused by polynomial C1 smin with softmax color blending",
        formula="smin_k(sdSphere(p - c_i, r_i)),  k = 0.52",
        default_yaw=28.0,
        default_pitch=20.0,
        default_dist=3.9,
        target=(0.0, 0.08, 0.0),
        fov=40.0,
        light_dir=normalize3(0.55, 0.85, 0.45),
        bg_top=(0.05, 0.06, 0.14),
        bg_bot=(0.17, 0.16, 0.28),
        has_floor=True,
        floor_y=-0.96,
        floor_reflect=0.28,
        bound_center=(0.0, 0.08, 0.0),
        bound_radius=1.55,
        step_scale=0.95,
        default_smooth_k=0.52,
        sdf_hero=_sdf_metaballs,
        material_fn=_mat_metaballs,
    ),
    "gyroid": ScenePreset(
        name="gyroid",
        title="TPMS Gyroid Minimal Surface",
        category="minimal",
        summary="Triply periodic zero-mean-curvature gyroid shell carved inside a sphere",
        formula="max(|p|-1.16, (|sin(sx)cos(sy)+sin(sy)cos(sz)+sin(sz)cos(sx)|-0.24)/s)",
        default_yaw=38.0,
        default_pitch=22.0,
        default_dist=3.8,
        target=(0.0, 0.0, 0.0),
        fov=40.0,
        light_dir=normalize3(0.60, 0.82, 0.50),
        bg_top=(0.05, 0.12, 0.16),
        bg_bot=(0.18, 0.28, 0.34),
        has_floor=True,
        floor_y=-1.24,
        floor_reflect=0.15,
        bound_center=(0.0, 0.0, 0.0),
        bound_radius=1.28,
        step_scale=0.72,
        default_smooth_k=0.0,
        sdf_hero=_sdf_gyroid,
        material_fn=_mat_gyroid,
    ),
    "menger": ScenePreset(
        name="menger",
        title="Level-3 Menger Sponge",
        category="fractal",
        summary="Classic 3-iteration fractal cross-box subtraction with deep AO galleries",
        formula="M_3(p) = box(p,1) \\ U_{n=0..2} cross(3^n p)",
        default_yaw=36.0,
        default_pitch=25.0,
        default_dist=4.3,
        target=(0.0, -0.02, 0.0),
        fov=40.0,
        light_dir=normalize3(0.66, 0.78, 0.44),
        bg_top=(0.10, 0.09, 0.14),
        bg_bot=(0.30, 0.23, 0.26),
        has_floor=True,
        floor_y=-1.04,
        floor_reflect=0.12,
        bound_center=(0.0, 0.0, 0.0),
        bound_radius=1.78,
        step_scale=1.0,
        default_smooth_k=0.0,
        sdf_hero=_sdf_menger,
        material_fn=_mat_menger,
    ),
    "octa-ifs": ScenePreset(
        name="octa-ifs",
        title="Sierpinski Tetrahedron KIFS",
        category="fractal",
        summary="5-iteration Kaleidoscopic IFS fractal generated by 3 reflection-plane folds",
        formula="fold(x+y<0, x+z<0, y+z<0); p = 2p - 0.92; sdOcta(p) * 2^-5",
        default_yaw=32.0,
        default_pitch=24.0,
        default_dist=3.70,
        target=(0.0, 0.14, 0.0),
        fov=40.0,
        light_dir=normalize3(0.58, 0.80, 0.48),
        bg_top=(0.04, 0.10, 0.12),
        bg_bot=(0.16, 0.26, 0.28),
        has_floor=True,
        floor_y=-1.02,
        floor_reflect=0.18,
        bound_center=(0.0, 0.10, 0.0),
        bound_radius=1.72,
        step_scale=0.92,
        default_smooth_k=0.0,
        sdf_hero=_sdf_octa_ifs,
        material_fn=_mat_octa_ifs,
    ),
    "torus-knot": ScenePreset(
        name="torus-knot",
        title="Twisted (2,3) Trefoil Knot",
        category="organic",
        summary="Continuous braided trefoil torus-knot built via 3/2 polar cross-section twist",
        formula="rot2(q, 1.5*atan2(z,x)); smin(tube(+0.3), tube(-0.3))",
        default_yaw=24.0,
        default_pitch=34.0,
        default_dist=4.2,
        target=(0.0, -0.02, 0.0),
        fov=40.0,
        light_dir=normalize3(0.50, 0.86, 0.45),
        bg_top=(0.05, 0.05, 0.15),
        bg_bot=(0.18, 0.14, 0.30),
        has_floor=True,
        floor_y=-0.78,
        floor_reflect=0.30,
        bound_center=(0.0, 0.0, 0.0),
        bound_radius=1.62,
        step_scale=0.72,
        default_smooth_k=0.06,
        sdf_hero=_sdf_torus_knot,
        material_fn=_mat_torus_knot,
    ),
    "helix": ScenePreset(
        name="helix",
        title="Twisted Double Helix",
        category="organic",
        summary="Opposing DNA helical strands with domain-repeated base-pair rungs",
        formula="rotXZ(p, 2.65*y); strands(x=+-0.58) U opRepLim_y(rung, 0.34, 3)",
        default_yaw=22.0,
        default_pitch=14.0,
        default_dist=3.95,
        target=(0.0, 0.0, 0.0),
        fov=40.0,
        light_dir=normalize3(0.60, 0.72, 0.56),
        bg_top=(0.04, 0.08, 0.16),
        bg_bot=(0.14, 0.22, 0.34),
        has_floor=True,
        floor_y=-1.28,
        floor_reflect=0.20,
        bound_center=(0.0, 0.0, 0.0),
        bound_radius=1.52,
        step_scale=0.80,
        default_smooth_k=0.0,
        sdf_hero=_sdf_helix,
        material_fn=_mat_helix,
    ),
    "temple": ScenePreset(
        name="temple",
        title="Doric Colonnade Pavilion",
        category="architecture",
        summary="Symmetric fluted Doric colonnade, stepped plinth & pediment under raking sun",
        formula="plinth U flutedCols(12-flute) U architrave U gableRoof U altar",
        default_yaw=34.0,
        default_pitch=18.0,
        default_dist=5.2,
        target=(0.0, 0.08, 0.0),
        fov=40.0,
        light_dir=normalize3(0.84, 0.42, 0.42),
        bg_top=(0.12, 0.16, 0.30),
        bg_bot=(0.56, 0.38, 0.28),
        has_floor=True,
        floor_y=-0.98,
        floor_reflect=0.06,
        bound_center=(0.0, 0.12, 0.0),
        bound_radius=2.25,
        step_scale=0.90,
        default_smooth_k=0.0,
        sdf_hero=_sdf_temple,
        material_fn=_mat_temple,
    ),
    "saturn": ScenePreset(
        name="saturn",
        title="Ringed Exoplanet",
        category="cosmic",
        summary="Oblate banded gas giant with beveled Cassini-gap rings and icy shepherd moon",
        formula="tilt_24(oblateSphere(0.76) U (annulus(0.98..1.78) \\ gap) U moon)",
        default_yaw=28.0,
        default_pitch=40.0,
        default_dist=4.55,
        target=(0.0, 0.0, 0.0),
        fov=38.0,
        light_dir=normalize3(0.74, 0.46, 0.48),
        bg_top=(0.01, 0.02, 0.06),
        bg_bot=(0.05, 0.06, 0.14),
        has_floor=False,
        floor_y=-10.0,
        floor_reflect=0.0,
        bound_center=(0.0, 0.0, 0.0),
        bound_radius=2.12,
        step_scale=0.88,
        default_smooth_k=0.0,
        sdf_hero=_sdf_saturn,
        material_fn=_mat_saturn,
    ),
    "goblet": ScenePreset(
        name="goblet",
        title="Turned Bronze Goblet",
        category="architecture",
        summary="2D-to-3D revolution lathe chalice with fluted stem, collar knop & hollow bowl",
        formula="revolve_Y(foot smin flutedStem smin (tulipCup \\ innerCavity))",
        default_yaw=25.0,
        default_pitch=22.0,
        default_dist=4.0,
        target=(0.0, 0.04, 0.0),
        fov=40.0,
        light_dir=normalize3(0.56, 0.78, 0.56),
        bg_top=(0.07, 0.06, 0.11),
        bg_bot=(0.24, 0.19, 0.24),
        has_floor=True,
        floor_y=-0.99,
        floor_reflect=0.22,
        bound_center=(0.0, 0.02, 0.0),
        bound_radius=1.32,
        step_scale=0.88,
        default_smooth_k=0.0,
        sdf_hero=_sdf_goblet,
        material_fn=_mat_goblet,
    ),
}

PRESET_ORDER = [
    "csg",
    "metaballs",
    "gyroid",
    "menger",
    "octa-ifs",
    "torus-knot",
    "helix",
    "temple",
    "saturn",
    "goblet",
]


# =============================================================================
# 5. Sphere-Tracing Raymarcher, Normals, Soft Shadows, AO & Multi-Pass Engine
# =============================================================================

@dataclass
class Camera:
    ro: Tuple[float, float, float]
    right: Tuple[float, float, float]
    up: Tuple[float, float, float]
    forward: Tuple[float, float, float]
    tan_half_fov: float
    yaw_deg: float
    pitch_deg: float
    dist: float


def build_camera(
    yaw_deg: float,
    pitch_deg: float,
    dist: float,
    target: Tuple[float, float, float],
    fov_deg: float,
) -> Camera:
    yaw = math.radians(yaw_deg)
    pitch = math.radians(clamp(pitch_deg, -85.0, 85.0))
    cp = math.cos(pitch)
    ro = (
        target[0] + dist * cp * math.sin(yaw),
        target[1] + dist * math.sin(pitch),
        target[2] + dist * cp * math.cos(yaw),
    )
    fx, fy, fz = normalize3(target[0] - ro[0], target[1] - ro[1], target[2] - ro[2])
    rx, ry, rz = cross3(fx, fy, fz, 0.0, 1.0, 0.0)
    rx, ry, rz = normalize3(rx, ry, rz)
    ux, uy, uz = cross3(rx, ry, rz, fx, fy, fz)
    return Camera(
        ro=ro,
        right=(rx, ry, rz),
        up=(ux, uy, uz),
        forward=(fx, fy, fz),
        tan_half_fov=math.tan(math.radians(fov_deg) * 0.5),
        yaw_deg=yaw_deg,
        pitch_deg=pitch_deg,
        dist=dist,
    )


def ray_sphere_interval(
    rox: float,
    roy: float,
    roz: float,
    rdx: float,
    rdy: float,
    rdz: float,
    cx: float,
    cy: float,
    cz: float,
    rad: float,
) -> Optional[Tuple[float, float]]:
    """Return (t_enter, t_exit) if ray intersects bounding sphere, else None."""
    ocx, ocy, ocz = rox - cx, roy - cy, roz - cz
    b = ocx * rdx + ocy * rdy + ocz * rdz
    c = ocx * ocx + ocy * ocy + ocz * ocz - rad * rad
    disc = b * b - c
    if disc < 0.0:
        return None
    sd = math.sqrt(disc)
    t0 = -b - sd
    t1 = -b + sd
    if t1 < 0.0:
        return None
    return (t0 if t0 > 0.0 else 0.0), t1


def scene_sdf(
    scene: ScenePreset, x: float, y: float, z: float, smooth_k: float
) -> Tuple[float, int]:
    d, mat = scene.sdf_hero(x, y, z, smooth_k)
    if scene.has_floor:
        df = y - scene.floor_y
        if df < d:
            return df, 0
    return d, mat


def estimate_normal(
    scene: ScenePreset,
    x: float,
    y: float,
    z: float,
    smooth_k: float,
    eps: float = EPS_NORMAL,
    mat_id: int = -1,
) -> Tuple[float, float, float]:
    """4-tap tetrahedron finite-difference gradient (Inigo Quilez)."""
    if mat_id == 0 and scene.has_floor:
        return 0.0, 1.0, 0.0
    sdf_hero = scene.sdf_hero
    if scene.has_floor:
        fy = scene.floor_y

        def f(px: float, py: float, pz: float) -> float:
            dh = sdf_hero(px, py, pz, smooth_k)[0]
            df = py - fy
            return df if df < dh else dh
    else:
        def f(px: float, py: float, pz: float) -> float:
            return sdf_hero(px, py, pz, smooth_k)[0]

    v0 = f(x + eps, y - eps, z - eps)
    v1 = f(x - eps, y - eps, z + eps)
    v2 = f(x - eps, y + eps, z - eps)
    v3 = f(x + eps, y + eps, z + eps)
    nx = v0 - v1 - v2 + v3
    ny = -v0 - v1 + v2 + v3
    nz = -v0 + v1 - v2 + v3
    return normalize3(nx, ny, nz)


def march_ray(
    scene: ScenePreset,
    rox: float,
    roy: float,
    roz: float,
    rdx: float,
    rdy: float,
    rdz: float,
    smooth_k: float,
    max_steps: int = 72,
    max_dist: float = MAX_DIST,
    fast_bounds: bool = True,
) -> Tuple[bool, float, int, int]:
    """Sphere-trace a ray; returns (hit, t, mat_id, steps)."""
    sdf_hero = scene.sdf_hero
    has_floor = scene.has_floor
    floor_y = scene.floor_y
    step_scale = scene.step_scale

    # Analytical floor distance (if heading downward toward floor)
    t_floor = max_dist + 1.0
    if has_floor and rdy < -1e-6:
        tf = (floor_y - roy) / rdy
        if 0.0 <= tf < max_dist:
            t_floor = tf

    t = 0.0
    t_limit = max_dist

    if fast_bounds:
        bc = scene.bound_center
        br = scene.bound_radius
        interval = ray_sphere_interval(
            rox, roy, roz, rdx, rdy, rdz, bc[0], bc[1], bc[2], br
        )
        if interval is None:
            # Ray completely misses hero sculpture!
            if t_floor <= max_dist:
                return True, t_floor, 0, 1
            return False, max_dist, -1, 1
        t_enter, t_exit = interval
        if t_floor < t_enter:
            # Floor is closer than the bounding sphere entrance
            return True, t_floor, 0, 1
        t = t_enter
        t_limit = t_exit if t_exit < max_dist else max_dist
        if t_floor < t_limit:
            t_limit = t_floor

    steps = 0
    for steps in range(1, max_steps + 1):
        px = rox + rdx * t
        py = roy + rdy * t
        pz = roz + rdz * t
        dh, mat = sdf_hero(px, py, pz, smooth_k)
        if has_floor:
            df = py - floor_y
            if df < dh:
                dh = df
                mat = 0
        if dh < EPS_HIT:
            return True, t, mat, steps
        t += dh * step_scale
        if t > t_limit:
            break

    # If we exited the hero bounding sphere without hitting it, check analytical floor!
    if fast_bounds and t_floor <= max_dist:
        return True, t_floor, 0, steps + 1
    return False, max_dist, -1, steps


def trace_ray_log(
    scene: ScenePreset,
    rox: float,
    roy: float,
    roz: float,
    rdx: float,
    rdy: float,
    rdz: float,
    smooth_k: float,
    max_steps: int = 72,
    max_dist: float = MAX_DIST,
) -> List[Dict[str, float]]:
    """Trace one ray step-by-step (no bound skip) for pedagogical inspection."""
    rows: List[Dict[str, float]] = []
    t = 0.0
    for step in range(1, max_steps + 1):
        px = rox + rdx * t
        py = roy + rdy * t
        pz = roz + rdz * t
        d, mat = scene_sdf(scene, px, py, pz, smooth_k)
        rows.append(
            {
                "step": float(step),
                "t": t,
                "x": px,
                "y": py,
                "z": pz,
                "sdf": d,
                "abs_sdf": abs(d),
                "mat_id": float(mat),
            }
        )
        if d < EPS_HIT or t > max_dist:
            break
        t += d * scene.step_scale
    return rows


def compute_soft_shadow(
    scene: ScenePreset,
    ox: float,
    oy: float,
    oz: float,
    ldx: float,
    ldy: float,
    ldz: float,
    smooth_k: float,
    k_soft: float = 12.0,
    max_steps: int = 24,
) -> float:
    """Inigo Quilez soft penumbra shadow marching toward light_dir."""
    bc = scene.bound_center
    br = scene.bound_radius
    interval = ray_sphere_interval(ox, oy, oz, ldx, ldy, ldz, bc[0], bc[1], bc[2], br)
    if interval is None:
        return 1.0
    t = max(0.03, interval[0])
    t_max = min(8.0, interval[1] + 0.05)
    sdf_hero = scene.sdf_hero
    step_scale = scene.step_scale
    res = 1.0
    for _ in range(max_steps):
        if t > t_max:
            break
        d = sdf_hero(ox + ldx * t, oy + ldy * t, oz + ldz * t, smooth_k)[0]
        if d < 0.0012:
            return 0.0
        val = k_soft * d / t
        if val < res:
            res = val
        t += clamp(d * step_scale, 0.025, 0.45)
    return clamp(res, 0.0, 1.0)


def compute_ao(
    scene: ScenePreset,
    px: float,
    py: float,
    pz: float,
    nx: float,
    ny: float,
    nz: float,
    smooth_k: float,
) -> float:
    """5-tap multi-scale SDF ambient occlusion (zero darkening on flat planes, rich crevices)."""
    sdf_hero = scene.sdf_hero
    has_floor = scene.has_floor
    floor_y = scene.floor_y
    occ = 0.0
    weight = 0.95
    for h in (0.03, 0.10, 0.22, 0.38, 0.58):
        sx = px + nx * h
        sy = py + ny * h
        sz = pz + nz * h
        d = sdf_hero(sx, sy, sz, smooth_k)[0]
        if has_floor:
            df = sy - floor_y
            if df < d:
                d = df
        occ += (h - d) * weight
        weight *= 0.78
    return clamp(1.0 - 2.6 * occ, 0.08, 1.0)


def sky_color(
    scene: ScenePreset, rdy: float, rdx: float, rdz: float, light_dir: Tuple[float, float, float]
) -> Tuple[float, float, float]:
    t = clamp(rdy * 0.85 + 0.35, 0.0, 1.0)
    r = lerp(scene.bg_bot[0], scene.bg_top[0], t)
    g = lerp(scene.bg_bot[1], scene.bg_top[1], t)
    b = lerp(scene.bg_bot[2], scene.bg_top[2], t)
    # Subtle solar halo in sky
    sun = max(0.0, rdx * light_dir[0] + rdy * light_dir[1] + rdz * light_dir[2])
    halo = (sun ** 16) * 0.22
    r += halo * 1.0
    g += halo * 0.88
    b += halo * 0.68
    # Faint starfield for cosmic scenes (no floor)
    if not scene.has_floor:
        h = math.sin(rdx * 127.1 + rdy * 311.7 + rdz * 74.7) * 43758.5453
        frac = h - math.floor(h)
        if frac > 0.9965:
            st = (frac - 0.9965) / 0.0035
            r += st * 0.75
            g += st * 0.82
            b += st * 0.95
    return r, g, b


def shade_surface(
    scene: ScenePreset,
    px: float,
    py: float,
    pz: float,
    nx: float,
    ny: float,
    nz: float,
    rdx: float,
    rdy: float,
    rdz: float,
    t: float,
    mat_id: int,
    light_dir: Tuple[float, float, float],
    smooth_k: float,
    shadows: bool,
    ao_val: float,
    allow_reflect: bool,
) -> Tuple[float, float, float]:
    """Compute PBR-inspired Blinn-Phong + Fresnel + soft shadow + AO + reflection."""
    mat = scene.material_fn(px, py, pz, mat_id, smooth_k)
    ar, ag, ab = mat.albedo
    ldx, ldy, ldz = light_dir

    # Diffuse + soft shadow
    ndotl = max(0.0, nx * ldx + ny * ldy + nz * ldz)
    sh = 1.0
    if shadows and ndotl > 0.001:
        sh = compute_soft_shadow(
            scene,
            px + nx * 0.012,
            py + ny * 0.012,
            pz + nz * 0.012,
            ldx,
            ldy,
            ldz,
            smooth_k,
        )

    # Blinn-Phong half-vector specular
    hx, hy, hz = normalize3(ldx - rdx, ldy - rdy, ldz - rdz)
    ndoth = max(0.0, nx * hx + ny * hy + nz * hz)
    shininess = lerp(96.0, 12.0, mat.roughness)
    spec = (ndoth ** shininess) * lerp(0.85, 0.15, mat.roughness) * sh
    spec_r = lerp(1.0, ar, mat.metallic) * spec
    spec_g = lerp(1.0, ag, mat.metallic) * spec
    spec_b = lerp(1.0, ab, mat.metallic) * spec

    # Hemisphere sky fill + warm ground bounce
    sky_fill = 0.5 + 0.5 * ny
    fill_r = (0.14 * sky_fill + 0.06 * (1.0 - sky_fill)) * ao_val
    fill_g = (0.18 * sky_fill + 0.05 * (1.0 - sky_fill)) * ao_val
    fill_b = (0.25 * sky_fill + 0.04 * (1.0 - sky_fill)) * ao_val

    # Key light color (slightly warm sunlight)
    key = ndotl * sh * 1.18
    lit_r = ar * (key * 1.05 + fill_r) + spec_r + mat.emissive[0]
    lit_g = ag * (key * 1.00 + fill_g) + spec_g + mat.emissive[1]
    lit_b = ab * (key * 0.93 + fill_b) + spec_b + mat.emissive[2]

    # Schlick Fresnel rim glow
    ndotv = max(0.0, -(nx * rdx + ny * rdy + nz * rdz))
    fres = ((1.0 - ndotv) ** 3.0) * mat.rim * ao_val
    lit_r += fres * (scene.bg_bot[0] + 0.35)
    lit_g += fres * (scene.bg_bot[1] + 0.42)
    lit_b += fres * (scene.bg_bot[2] + 0.52)

    # Optional 1-bounce specular reflection
    if allow_reflect and mat.reflect > 0.01:
        dot_rn = rdx * nx + rdy * ny + rdz * nz
        rrx = rdx - 2.0 * dot_rn * nx
        rry = rdy - 2.0 * dot_rn * ny
        rrz = rdz - 2.0 * dot_rn * nz
        rhit, rt, rmat, _ = march_ray(
            scene,
            px + nx * 0.018,
            py + ny * 0.018,
            pz + nz * 0.018,
            rrx,
            rry,
            rrz,
            smooth_k,
            max_steps=32,
            max_dist=14.0,
        )
        if rhit:
            rpx = px + nx * 0.018 + rrx * rt
            rpy = py + ny * 0.018 + rry * rt
            rpz = pz + nz * 0.018 + rrz * rt
            rnx, rny, rnz = estimate_normal(scene, rpx, rpy, rpz, smooth_k, mat_id=rmat)
            ref_r, ref_g, ref_b = shade_surface(
                scene,
                rpx,
                rpy,
                rpz,
                rnx,
                rny,
                rnz,
                rrx,
                rry,
                rrz,
                rt,
                rmat,
                light_dir,
                smooth_k,
                False,
                0.82,
                False,
            )
        else:
            ref_r, ref_g, ref_b = sky_color(scene, rry, rrx, rrz, light_dir)
        rf = mat.reflect * (0.45 + 0.55 * ((1.0 - ndotv) ** 2.0))
        lit_r = lerp(lit_r, ref_r, rf)
        lit_g = lerp(lit_g, ref_g, rf)
        lit_b = lerp(lit_b, ref_b, rf)

    # Exponential atmospheric aerial fog
    fog = 1.0 - math.exp(-0.0085 * t * t)
    if fog > 0.001:
        sr, sg, sb = sky_color(scene, rdy, rdx, rdz, light_dir)
        lit_r = lerp(lit_r, sr, fog)
        lit_g = lerp(lit_g, sg, fog)
        lit_b = lerp(lit_b, sb, fog)

    return lit_r, lit_g, lit_b


@dataclass
class RenderResult:
    width: int
    height: int
    rgb: List[Tuple[int, int, int]]
    depth: List[float]
    normals: List[Tuple[float, float, float]]
    steps: List[int]
    hits: List[bool]
    ao_buf: List[float]
    stats: Dict[str, float]


def render_frame(
    scene: ScenePreset,
    width: int = 72,
    height: int = 52,
    pass_name: str = "shaded",
    yaw: Optional[float] = None,
    pitch: Optional[float] = None,
    dist: Optional[float] = None,
    fov: Optional[float] = None,
    light_dir: Optional[Tuple[float, float, float]] = None,
    smooth_k: Optional[float] = None,
    shadows: bool = True,
    reflect: bool = True,
    cmap: str = "inferno",
    max_steps: int = 72,
    pixel_aspect: float = 1.0,
    fast_bounds: bool = True,
) -> RenderResult:
    """Render one frame across any pass, returning RGB + full geometric G-buffers."""
    t0 = time.perf_counter()
    yaw_v = scene.default_yaw if yaw is None else yaw
    pitch_v = scene.default_pitch if pitch is None else pitch
    dist_v = scene.default_dist if dist is None else dist
    fov_v = scene.fov if fov is None else fov
    ldir = scene.light_dir if light_dir is None else normalize3(*light_dir)
    sk = scene.default_smooth_k if smooth_k is None else smooth_k

    cam = build_camera(yaw_v, pitch_v, dist_v, scene.target, fov_v)
    rox, roy, roz = cam.ro
    rx, ry, rz = cam.right
    ux, uy, uz = cam.up
    fx, fy, fz = cam.forward
    thf = cam.tan_half_fov
    aspect = (width / float(height)) * pixel_aspect

    n_px = width * height
    rgb: List[Tuple[int, int, int]] = [(0, 0, 0)] * n_px
    depth_buf: List[float] = [MAX_DIST] * n_px
    normal_buf: List[Tuple[float, float, float]] = [(0.0, 0.0, 0.0)] * n_px
    steps_buf: List[int] = [0] * n_px
    hits_buf: List[bool] = [False] * n_px
    ao_buf: List[float] = [1.0] * n_px

    sqrt = math.sqrt
    inv_w = 2.0 / width
    inv_h = 2.0 / height

    need_shading = pass_name in ("shaded", "ao", "albedo")
    need_normal = pass_name in ("shaded", "normal", "ao", "edges")

    min_hit_d = MAX_DIST
    max_hit_d = 0.0
    hit_count = 0
    hero_hits = 0
    ao_sum = 0.0

    for j in range(height):
        ndc_y = (1.0 - (j + 0.5) * inv_h) * thf
        row_off = j * width
        for i in range(width):
            ndc_x = ((i + 0.5) * inv_w - 1.0) * aspect * thf
            dx = fx + rx * ndc_x + ux * ndc_y
            dy = fy + ry * ndc_x + uy * ndc_y
            dz = fz + rz * ndc_x + uz * ndc_y
            inv_len = 1.0 / sqrt(dx * dx + dy * dy + dz * dz)
            dx *= inv_len
            dy *= inv_len
            dz *= inv_len

            hit, t, mat_id, st = march_ray(
                scene,
                rox,
                roy,
                roz,
                dx,
                dy,
                dz,
                sk,
                max_steps=max_steps,
                fast_bounds=fast_bounds,
            )
            idx = row_off + i
            steps_buf[idx] = st
            hits_buf[idx] = hit

            if hit:
                hit_count += 1
                if mat_id != 0:
                    hero_hits += 1
                depth_buf[idx] = t
                if t < min_hit_d:
                    min_hit_d = t
                if t > max_hit_d:
                    max_hit_d = t
                px = rox + dx * t
                py = roy + dy * t
                pz = roz + dz * t
                if need_normal:
                    nx, ny, nz = estimate_normal(scene, px, py, pz, sk, mat_id=mat_id)
                    normal_buf[idx] = (nx, ny, nz)
                else:
                    nx, ny, nz = 0.0, 1.0, 0.0

                if pass_name == "shaded":
                    ao_v = compute_ao(scene, px, py, pz, nx, ny, nz, sk)
                    ao_buf[idx] = ao_v
                    ao_sum += ao_v
                    lr, lg, lb = shade_surface(
                        scene,
                        px,
                        py,
                        pz,
                        nx,
                        ny,
                        nz,
                        dx,
                        dy,
                        dz,
                        t,
                        mat_id,
                        ldir,
                        sk,
                        shadows,
                        ao_v,
                        reflect,
                    )
                    rgb[idx] = rgb_to_u8(
                        aces_tonemap(lr), aces_tonemap(lg), aces_tonemap(lb)
                    )
                elif pass_name == "normal":
                    rgb[idx] = rgb_to_u8(nx * 0.5 + 0.5, ny * 0.5 + 0.5, nz * 0.5 + 0.5)
                elif pass_name == "ao":
                    ao_v = compute_ao(scene, px, py, pz, nx, ny, nz, sk)
                    ao_buf[idx] = ao_v
                    ao_sum += ao_v
                    g_val = ao_v ** 0.85
                    rgb[idx] = rgb_to_u8(g_val, g_val * 0.98, g_val * 0.94)
                elif pass_name == "albedo":
                    m = scene.material_fn(px, py, pz, mat_id, sk)
                    rgb[idx] = rgb_to_u8(
                        m.albedo[0] ** 0.4545,
                        m.albedo[1] ** 0.4545,
                        m.albedo[2] ** 0.4545,
                    )
            else:
                if pass_name == "shaded":
                    sr, sg, sb = sky_color(scene, dy, dx, dz, ldir)
                    rgb[idx] = rgb_to_u8(
                        aces_tonemap(sr), aces_tonemap(sg), aces_tonemap(sb)
                    )
                elif pass_name == "normal":
                    rgb[idx] = (18, 22, 34)
                elif pass_name == "ao":
                    rgb[idx] = (24, 26, 32)
                elif pass_name == "albedo":
                    rgb[idx] = (16, 20, 30)

    # Post-passes that depend on whole-frame range (depth, steps, edges)
    if pass_name == "depth":
        d_lo = min_hit_d if hit_count > 0 else 0.0
        d_hi = max_hit_d if (hit_count > 0 and max_hit_d > d_lo + 1e-4) else d_lo + 1.0
        inv_span = 1.0 / (d_hi - d_lo)
        for idx in range(n_px):
            if hits_buf[idx]:
                # Closer = brighter/hotter
                u = 1.0 - clamp((depth_buf[idx] - d_lo) * inv_span, 0.0, 1.0)
                c = sample_colormap(cmap, u)
                rgb[idx] = rgb_to_u8(c[0], c[1], c[2])
            else:
                rgb[idx] = (8, 10, 18)
    elif pass_name == "steps":
        inv_max = 1.0 / float(max(max_steps, 1))
        for idx in range(n_px):
            u = clamp((steps_buf[idx] * inv_max) ** 0.65, 0.0, 1.0)
            c = sample_colormap(cmap, u)
            rgb[idx] = rgb_to_u8(c[0], c[1], c[2])
    elif pass_name == "edges":
        # Technical blueprint depth+normal silhouette & crease edge pass
        for j in range(height):
            for i in range(width):
                idx = j * width + i
                i1 = i + 1 if i + 1 < width else i
                j1 = j + 1 if j + 1 < height else j
                idx_r = j * width + i1
                idx_d = j1 * width + i
                # Silhouette jump or depth discontinuity
                dd = abs(depth_buf[idx] - depth_buf[idx_r]) + abs(
                    depth_buf[idx] - depth_buf[idx_d]
                )
                n0 = normal_buf[idx]
                nr = normal_buf[idx_r]
                nd = normal_buf[idx_d]
                dn = (
                    abs(n0[0] - nr[0])
                    + abs(n0[1] - nr[1])
                    + abs(n0[2] - nr[2])
                    + abs(n0[0] - nd[0])
                    + abs(n0[1] - nd[1])
                    + abs(n0[2] - nd[2])
                )
                edge = clamp(dd * 1.15 + dn * 0.55, 0.0, 1.0)
                if hits_buf[idx]:
                    base = (0.09, 0.19, 0.36)
                else:
                    base = (0.04, 0.09, 0.20)
                r = lerp(base[0], 0.94, edge)
                g = lerp(base[1], 0.98, edge)
                b = lerp(base[2], 1.00, edge)
                rgb[idx] = rgb_to_u8(r, g, b)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    sorted_steps = sorted(steps_buf)
    mean_steps = sum(sorted_steps) / float(n_px)
    p95_steps = sorted_steps[min(n_px - 1, int(0.95 * n_px))]
    med_steps = sorted_steps[n_px // 2]
    max_st = sorted_steps[-1]
    mean_luma = sum(rgb_luma(*c) for c in rgb) / float(n_px)
    mean_depth = (
        sum(depth_buf[k] for k in range(n_px) if hits_buf[k]) / float(hit_count)
        if hit_count > 0
        else MAX_DIST
    )
    mean_ao = ao_sum / float(hit_count) if (hit_count > 0 and need_shading) else 1.0

    # Estimate silhouette edge fraction from depth jumps
    edge_px = 0
    for j in range(height - 1):
        for i in range(width - 1):
            k = j * width + i
            if (
                hits_buf[k] != hits_buf[k + 1]
                or hits_buf[k] != hits_buf[k + width]
                or abs(depth_buf[k] - depth_buf[k + 1]) > 0.35
                or abs(depth_buf[k] - depth_buf[k + width]) > 0.35
            ):
                edge_px += 1
    edge_frac = edge_px / float(max((width - 1) * (height - 1), 1))

    stats = {
        "width": float(width),
        "height": float(height),
        "hit_frac": hit_count / float(n_px),
        "hero_frac": hero_hits / float(n_px),
        "mean_steps": mean_steps,
        "median_steps": float(med_steps),
        "p95_steps": float(p95_steps),
        "max_steps": float(max_st),
        "mean_depth": mean_depth,
        "mean_ao": mean_ao,
        "mean_luma": mean_luma,
        "edge_frac": edge_frac,
        "render_ms": elapsed_ms,
    }
    return RenderResult(
        width=width,
        height=height,
        rgb=rgb,
        depth=depth_buf,
        normals=normal_buf,
        steps=steps_buf,
        hits=hits_buf,
        ao_buf=ao_buf,
        stats=stats,
    )


# =============================================================================
# 6. 2D SDF Cross-Section Slice Inspector & Eikonal |grad d| Audit
# =============================================================================

@dataclass
class SliceResult:
    width: int
    height: int
    axis: str
    offset: float
    extent: float
    field: List[float]
    rgb: List[Tuple[int, int, int]]
    eikonal: Dict[str, float]


def compute_sdf_slice(
    scene: ScenePreset,
    axis: str = "y",
    offset: float = 0.0,
    extent: float = 2.0,
    width: int = 72,
    height: int = 56,
    smooth_k: Optional[float] = None,
    iso_step: float = 0.16,
    include_floor: bool = False,
) -> SliceResult:
    """Sample a 2D plane through the 3D SDF and audit the Eikonal equation |grad d| = 1."""
    sk = scene.default_smooth_k if smooth_k is None else smooth_k
    sdf_hero = scene.sdf_hero
    n_px = width * height
    field: List[float] = [0.0] * n_px
    rgb: List[Tuple[int, int, int]] = [(0, 0, 0)] * n_px
    grad_mags: List[float] = []
    near_mags: List[float] = []
    inside_count = 0
    eps = 0.002

    def eval_pt(u: float, v: float) -> Tuple[float, float, float]:
        if axis == "y":
            return u, offset, v
        if axis == "z":
            return u, v, offset
        return offset, v, u

    def eval_d(x: float, y: float, z: float) -> float:
        d = sdf_hero(x, y, z, sk)[0]
        if include_floor and scene.has_floor:
            df = y - scene.floor_y
            if df < d:
                return df
        return d

    aspect = width / float(height)
    for j in range(height):
        v = (1.0 - 2.0 * (j + 0.5) / height) * extent
        for i in range(width):
            u = (2.0 * (i + 0.5) / width - 1.0) * extent * aspect
            x, y, z = eval_pt(u, v)
            d = eval_d(x, y, z)
            idx = j * width + i
            field[idx] = d
            if d < 0.0:
                inside_count += 1

            # Visual Inigo-Quilez signed-distance coloration
            if d > 0.0:
                # Warm exterior amber-terracotta -> deep slate
                base = (0.92, 0.56, 0.24)
            else:
                # Cool interior ocean-cyan
                base = (0.20, 0.62, 0.88)
            atten = 1.0 - math.exp(-3.0 * abs(d))
            rings = 0.80 + 0.20 * math.cos(TAU * d / max(iso_step, 0.02))
            r = base[0] * atten * rings
            g = base[1] * atten * rings
            b = base[2] * atten * rings
            # Bright crisp zero-isosurface band (d = 0)
            zero_band = 1.0 - smoothstep(0.0, extent * 0.028, abs(d))
            r = lerp(r, 1.0, zero_band)
            g = lerp(g, 0.99, zero_band)
            b = lerp(b, 0.95, zero_band)
            rgb[idx] = rgb_to_u8(r, g, b)

            # Audit 3D Eikonal gradient on strided subgrid for speed
            if (i & 3) == 0 and (j & 3) == 0:
                gx = (eval_d(x + eps, y, z) - eval_d(x - eps, y, z)) / (2.0 * eps)
                gy = (eval_d(x, y + eps, z) - eval_d(x, y - eps, z)) / (2.0 * eps)
                gz = (eval_d(x, y, z + eps) - eval_d(x, y, z - eps)) / (2.0 * eps)
                gm = math.sqrt(gx * gx + gy * gy + gz * gz)
                grad_mags.append(gm)
                if abs(d) < 0.25:
                    near_mags.append(gm)

    def summarize(vals: List[float]) -> Tuple[float, float, float, float]:
        if not vals:
            return 1.0, 1.0, 1.0, 0.0
        mean = sum(vals) / len(vals)
        var = sum((v - mean) ** 2 for v in vals) / len(vals)
        return mean, min(vals), max(vals), math.sqrt(var)

    g_mean, g_min, g_max, g_std = summarize(grad_mags)
    n_mean, _, n_max, _ = summarize(near_mags if near_mags else grad_mags)

    eikonal = {
        "grad_mean": g_mean,
        "grad_min": g_min,
        "grad_max": g_max,
        "grad_std": g_std,
        "surface_grad_mean": n_mean,
        "surface_grad_max": n_max,
        "eikonal_err": abs(g_mean - 1.0),
        "inside_frac": inside_count / float(n_px),
        "d_min": min(field),
        "d_max": max(field),
    }
    return SliceResult(
        width=width,
        height=height,
        axis=axis,
        offset=offset,
        extent=extent,
        field=field,
        rgb=rgb,
        eikonal=eikonal,
    )


def audit_eikonal_3d(
    scene: ScenePreset, smooth_k: Optional[float] = None, grid_n: int = 13
) -> Dict[str, float]:
    """Probe 3D Eikonal condition |grad d(p)| = 1 across the sculpture's bounding box."""
    sk = scene.default_smooth_k if smooth_k is None else smooth_k
    sdf_hero = scene.sdf_hero
    bcx, bcy, bcz = scene.bound_center
    rad = scene.bound_radius * 0.92
    eps = 0.0025
    mags: List[float] = []
    shell_mags: List[float] = []
    inside = 0
    total = 0

    for iz in range(grid_n):
        z = bcz + (-1.0 + 2.0 * iz / max(grid_n - 1, 1)) * rad
        for iy in range(grid_n):
            y = bcy + (-1.0 + 2.0 * iy / max(grid_n - 1, 1)) * rad
            for ix in range(grid_n):
                x = bcx + (-1.0 + 2.0 * ix / max(grid_n - 1, 1)) * rad
                d = sdf_hero(x, y, z, sk)[0]
                total += 1
                if d < 0.0:
                    inside += 1
                gx = (sdf_hero(x + eps, y, z, sk)[0] - sdf_hero(x - eps, y, z, sk)[0]) / (2.0 * eps)
                gy = (sdf_hero(x, y + eps, z, sk)[0] - sdf_hero(x, y - eps, z, sk)[0]) / (2.0 * eps)
                gz = (sdf_hero(x, y, z + eps, sk)[0] - sdf_hero(x, y, z - eps, sk)[0]) / (2.0 * eps)
                gm = math.sqrt(gx * gx + gy * gy + gz * gz)
                mags.append(gm)
                if abs(d) < 0.22:
                    shell_mags.append(gm)

    mean_g = sum(mags) / len(mags)
    std_g = math.sqrt(sum((v - mean_g) ** 2 for v in mags) / len(mags))
    s_mean = sum(shell_mags) / len(shell_mags) if shell_mags else mean_g
    s_max = max(shell_mags) if shell_mags else max(mags)
    return {
        "samples": float(total),
        "shell_samples": float(len(shell_mags)),
        "grad_mean": mean_g,
        "grad_min": min(mags),
        "grad_max": max(mags),
        "grad_std": std_g,
        "shell_grad_mean": s_mean,
        "shell_grad_max": s_max,
        "lipschitz_safe": 1.0 if (s_max * scene.step_scale <= 1.08) else 0.0,
        "inside_vol_frac": inside / float(total),
    }


# =============================================================================
# 7. Terminal Renderers (24-bit Half-Blocks, Unicode Braille, ASCII)
# =============================================================================

_ASCII_RAMP = " .:-=+*#%@"
_BRAILLE_BITS = (
    (0x01, 0x08),
    (0x02, 0x10),
    (0x04, 0x20),
    (0x40, 0x80),
)


def render_halfblocks(
    rgb: Sequence[Tuple[int, int, int]],
    width: int,
    height: int,
    use_color: bool = True,
) -> List[str]:
    """Render an RGB pixel buffer using 24-bit ANSI upper half-blocks (▀)."""
    if not use_color:
        return render_ascii(rgb, width, height, use_color=False)
    lines: List[str] = []
    reset = "\x1b[0m"
    for row in range(0, height, 2):
        parts: List[str] = []
        last_fg: Optional[Tuple[int, int, int]] = None
        last_bg: Optional[Tuple[int, int, int]] = None
        top_off = row * width
        bot_off = (row + 1) * width if row + 1 < height else top_off
        for col in range(width):
            fg = rgb[top_off + col]
            bg = rgb[bot_off + col]
            if fg != last_fg or bg != last_bg:
                if fg != last_fg and bg != last_bg:
                    parts.append(
                        f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]};48;2;{bg[0]};{bg[1]};{bg[2]}m"
                    )
                elif fg != last_fg:
                    parts.append(f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]}m")
                else:
                    parts.append(f"\x1b[48;2;{bg[0]};{bg[1]};{bg[2]}m")
                last_fg = fg
                last_bg = bg
            parts.append("▀")
        parts.append(reset)
        lines.append("".join(parts))
    return lines


def render_braille(
    rgb: Sequence[Tuple[int, int, int]],
    width: int,
    height: int,
    use_color: bool = True,
    threshold: float = 0.22,
) -> List[str]:
    """Render an RGB pixel buffer using 2x4 Unicode Braille cells with ordered dithering."""
    bayer = (
        (0.0 / 16.0, 8.0 / 16.0, 2.0 / 16.0, 10.0 / 16.0),
        (12.0 / 16.0, 4.0 / 16.0, 14.0 / 16.0, 6.0 / 16.0),
        (3.0 / 16.0, 11.0 / 16.0, 1.0 / 16.0, 9.0 / 16.0),
        (15.0 / 16.0, 7.0 / 16.0, 13.0 / 16.0, 5.0 / 16.0),
    )
    lines: List[str] = []
    reset = "\x1b[0m"
    for cy in range(0, height, 4):
        parts: List[str] = []
        last_fg: Optional[Tuple[int, int, int]] = None
        for cx in range(0, width, 2):
            mask = 0
            sr = sg = sb = 0
            cnt = 0
            for dy in range(4):
                py = cy + dy
                if py >= height:
                    continue
                row_off = py * width
                for dx in range(2):
                    px = cx + dx
                    if px >= width:
                        continue
                    c = rgb[row_off + px]
                    lum = rgb_luma(*c)
                    th = 0.10 + 0.78 * bayer[py & 3][px & 3]
                    if lum > th or lum > threshold + 0.55:
                        mask |= _BRAILLE_BITS[dy][dx]
                        sr += c[0]
                        sg += c[1]
                        sb += c[2]
                        cnt += 1
            ch = chr(0x2800 | mask)
            if use_color and cnt > 0:
                fg = (sr // cnt, sg // cnt, sb // cnt)
                if fg != last_fg:
                    parts.append(f"\x1b[38;2;{fg[0]};{fg[1]};{fg[2]}m")
                    last_fg = fg
            parts.append(ch)
        if use_color:
            parts.append(reset)
        lines.append("".join(parts))
    return lines


def render_ascii(
    rgb: Sequence[Tuple[int, int, int]],
    width: int,
    height: int,
    use_color: bool = True,
) -> List[str]:
    """Render an RGB pixel buffer using luminance-mapped ASCII characters."""
    lines: List[str] = []
    ramp = _ASCII_RAMP
    n_ramp = len(ramp) - 1
    reset = "\x1b[0m"
    for y in range(height):
        parts: List[str] = []
        last_fg: Optional[Tuple[int, int, int]] = None
        off = y * width
        for x in range(width):
            c = rgb[off + x]
            ch = ramp[int(clamp(rgb_luma(*c), 0.0, 1.0) * n_ramp + 0.5)]
            if use_color:
                if c != last_fg:
                    parts.append(f"\x1b[38;2;{c[0]};{c[1]};{c[2]}m")
                    last_fg = c
            parts.append(ch)
        if use_color:
            parts.append(reset)
        lines.append("".join(parts))
    return lines


def format_buffer(
    rgb: Sequence[Tuple[int, int, int]],
    width: int,
    height: int,
    mode: str = "half",
    use_color: bool = True,
) -> List[str]:
    if mode == "braille":
        return render_braille(rgb, width, height, use_color=use_color)
    if mode == "ascii":
        return render_ascii(rgb, width, height, use_color=use_color)
    return render_halfblocks(rgb, width, height, use_color=use_color)


# =============================================================================
# 8. Binary P6 PPM & Archival Vector SVG Exports (with Marching Squares)
# =============================================================================

def write_ppm(
    path: str,
    rgb: Sequence[Tuple[int, int, int]],
    width: int,
    height: int,
    scale: int = 1,
) -> None:
    """Export binary P6 PPM image with optional crisp nearest/bilinear integer upscaling."""
    scale = max(1, int(scale))
    out_w = width * scale
    out_h = height * scale
    buf = bytearray()
    if scale == 1:
        for r, g, b in rgb:
            buf.append(r)
            buf.append(g)
            buf.append(b)
    else:
        # Smooth bilinear upscaling for clean archival PPMs
        for oy in range(out_h):
            fy = (oy + 0.5) / scale - 0.5
            y0 = int(math.floor(fy))
            ty = fy - y0
            y0 = 0 if y0 < 0 else (height - 1 if y0 >= height else y0)
            y1 = y0 + 1 if y0 + 1 < height else height - 1
            off0 = y0 * width
            off1 = y1 * width
            for ox in range(out_w):
                fx = (ox + 0.5) / scale - 0.5
                x0 = int(math.floor(fx))
                tx = fx - x0
                x0 = 0 if x0 < 0 else (width - 1 if x0 >= width else x0)
                x1 = x0 + 1 if x0 + 1 < width else width - 1
                c00 = rgb[off0 + x0]
                c10 = rgb[off0 + x1]
                c01 = rgb[off1 + x0]
                c11 = rgb[off1 + x1]
                w00 = (1.0 - tx) * (1.0 - ty)
                w10 = tx * (1.0 - ty)
                w01 = (1.0 - tx) * ty
                w11 = tx * ty
                buf.append(int(c00[0] * w00 + c10[0] * w10 + c01[0] * w01 + c11[0] * w11 + 0.5))
                buf.append(int(c00[1] * w00 + c10[1] * w10 + c01[1] * w01 + c11[1] * w11 + 0.5))
                buf.append(int(c00[2] * w00 + c10[2] * w10 + c01[2] * w01 + c11[2] * w11 + 0.5))

    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(f"P6\n{out_w} {out_h}\n255\n".encode("ascii"))
        fh.write(buf)


def extract_marching_squares(
    field: Sequence[float], width: int, height: int, level: float
) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    """Extract iso-contour line segments at `field == level` via marching squares."""
    segs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []

    def interp(v0: float, v1: float) -> float:
        dv = v1 - v0
        if abs(dv) < 1e-12:
            return 0.5
        return clamp((level - v0) / dv, 0.0, 1.0)

    for j in range(height - 1):
        r0 = j * width
        r1 = (j + 1) * width
        for i in range(width - 1):
            v00 = field[r0 + i]
            v10 = field[r0 + i + 1]
            v11 = field[r1 + i + 1]
            v01 = field[r1 + i]
            mask = (
                (1 if v00 >= level else 0)
                | (2 if v10 >= level else 0)
                | (4 if v11 >= level else 0)
                | (8 if v01 >= level else 0)
            )
            if mask == 0 or mask == 15:
                continue
            pts: List[Tuple[float, float]] = []
            # Top edge (00-10)
            if (v00 >= level) != (v10 >= level):
                pts.append((i + interp(v00, v10), float(j)))
            # Right edge (10-11)
            if (v10 >= level) != (v11 >= level):
                pts.append((float(i + 1), j + interp(v10, v11)))
            # Bottom edge (01-11)
            if (v01 >= level) != (v11 >= level):
                pts.append((i + interp(v01, v11), float(j + 1)))
            # Left edge (00-01)
            if (v00 >= level) != (v01 >= level):
                pts.append((float(i), j + interp(v00, v01)))

            if len(pts) == 2:
                segs.append((pts[0], pts[1]))
            elif len(pts) == 4:
                # Saddle disambiguation via cell center average
                center = 0.25 * (v00 + v10 + v11 + v01)
                if (center >= level) == (v00 >= level):
                    segs.append((pts[0], pts[3]))
                    segs.append((pts[1], pts[2]))
                else:
                    segs.append((pts[0], pts[1]))
                    segs.append((pts[2], pts[3]))
    return segs


SVG_THEMES: Dict[str, Dict[str, str]] = {
    "dark": {
        "bg": "#0b101b",
        "panel": "#111827",
        "border": "#26334a",
        "title": "#f1f5f9",
        "sub": "#94a3b8",
        "accent": "#38bdf8",
        "pos": "#f59e0b",
        "neg": "#38bdf8",
        "zero": "#ffffff",
    },
    "parchment": {
        "bg": "#f5efe1",
        "panel": "#fbf7ee",
        "border": "#c9b99b",
        "title": "#231c14",
        "sub": "#5e5140",
        "accent": "#9a3412",
        "pos": "#b45309",
        "neg": "#0f766e",
        "zero": "#1c1917",
    },
    "light": {
        "bg": "#f8fafc",
        "panel": "#ffffff",
        "border": "#cbd5e1",
        "title": "#0f172a",
        "sub": "#475569",
        "accent": "#0284c7",
        "pos": "#d97706",
        "neg": "#0284c7",
        "zero": "#0f172a",
    },
    "blueprint": {
        "bg": "#0c2340",
        "panel": "#102d52",
        "border": "#3b82f6",
        "title": "#eff6ff",
        "sub": "#93c5fd",
        "accent": "#60a5fa",
        "pos": "#93c5fd",
        "neg": "#38bdf8",
        "zero": "#ffffff",
    },
}


def _svg_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _rle_pixel_rects(
    rgb: Sequence[Tuple[int, int, int]],
    width: int,
    height: int,
    ox: float,
    oy: float,
    cell: float,
) -> List[str]:
    """Emit run-length coalesced SVG <rect> runs for a crisp shaded plate."""
    elems: List[str] = []
    for j in range(height):
        y = oy + j * cell
        off = j * width
        i = 0
        while i < width:
            c = rgb[off + i]
            run = 1
            while i + run < width and rgb[off + i + run] == c:
                run += 1
            x = ox + i * cell
            w = run * cell
            elems.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{w + 0.15:.1f}" '
                f'height="{cell + 0.15:.1f}" fill="#{c[0]:02x}{c[1]:02x}{c[2]:02x}"/>'
            )
            i += run
    return elems


def export_render_svg(
    path: str,
    scene: ScenePreset,
    result: RenderResult,
    pass_name: str,
    theme_name: str = "dark",
    subtitle_extra: str = "",
) -> None:
    """Export an archival vector SVG plate with shaded viewport & silhouette contours."""
    th = SVG_THEMES.get(theme_name, SVG_THEMES["dark"])
    pad = 24
    head_h = 56
    foot_h = 44
    cell = max(3.0, min(8.0, 560.0 / max(result.width, 1)))
    vw = result.width * cell
    vh = result.height * cell
    svg_w = vw + 2 * pad
    svg_h = vh + head_h + foot_h + pad

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{svg_w:.0f}" height="{svg_h:.0f}" '
        f'viewBox="0 0 {svg_w:.1f} {svg_h:.1f}">',
        f'<rect width="100%" height="100%" fill="{th["bg"]}"/>',
        f'<rect x="{pad - 2}" y="{head_h - 2}" width="{vw + 4:.1f}" height="{vh + 4:.1f}" '
        f'rx="4" fill="{th["panel"]}" stroke="{th["border"]}" stroke-width="1.5"/>',
        f'<text x="{pad}" y="28" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" '
        f'font-size="16" font-weight="700" fill="{th["title"]}">'
        f'{_svg_escape(scene.title)} — [{_svg_escape(pass_name)}]</text>',
        f'<text x="{pad}" y="46" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" '
        f'font-size="10.5" fill="{th["sub"]}">SDF: {_svg_escape(scene.formula)}</text>',
        '<g shape-rendering="crispEdges">',
    ]
    parts.extend(_rle_pixel_rects(result.rgb, result.width, result.height, pad, head_h, cell))
    parts.append("</g>")

    # Overlay subtle vector silhouette contour extracted from hit mask
    hit_f = [1.0 if h else 0.0 for h in result.hits]
    sil_segs = extract_marching_squares(hit_f, result.width, result.height, 0.5)
    if sil_segs and pass_name in ("depth", "steps", "edges"):
        d_cmds = [
            f"M{pad + (p0[0] + 0.5) * cell:.1f},{head_h + (p0[1] + 0.5) * cell:.1f}"
            f"L{pad + (p1[0] + 0.5) * cell:.1f},{head_h + (p1[1] + 0.5) * cell:.1f}"
            for p0, p1 in sil_segs
        ]
        parts.append(
            f'<path d="{"".join(d_cmds)}" fill="none" stroke="{th["zero"]}" '
            f'stroke-width="1.1" stroke-opacity="0.75"/>'
        )

    st = result.stats
    footer = (
        f'{result.width}x{result.height} | hit {st["hit_frac"] * 100:.1f}% | '
        f'steps mean={st["mean_steps"]:.1f} p95={st["p95_steps"]:.0f} | '
        f'AO={st["mean_ao"]:.2f} | {st["render_ms"]:.0f} ms'
    )
    if subtitle_extra:
        footer += f" | {subtitle_extra}"
    parts.append(
        f'<text x="{pad}" y="{head_h + vh + 24:.1f}" '
        f'font-family="ui-monospace,SFMono-Regular,Menlo,monospace" '
        f'font-size="10.5" fill="{th["sub"]}">{_svg_escape(footer)}</text>'
    )
    parts.append("</svg>\n")

    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(parts))


def export_slice_svg(
    path: str,
    scene: ScenePreset,
    sl: SliceResult,
    theme_name: str = "dark",
    iso_step: float = 0.20,
) -> None:
    """Export a true vector marching-squares iso-contour SVG plate for an SDF 2D slice."""
    th = SVG_THEMES.get(theme_name, SVG_THEMES["dark"])
    pad = 26
    head_h = 58
    foot_h = 44
    cell = max(4.0, min(8.0, 560.0 / max(sl.width, 1)))
    vw = sl.width * cell
    vh = sl.height * cell
    svg_w = vw + 2 * pad
    svg_h = vh + head_h + foot_h + pad

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{svg_w:.0f}" height="{svg_h:.0f}" '
        f'viewBox="0 0 {svg_w:.1f} {svg_h:.1f}">',
        f'<rect width="100%" height="100%" fill="{th["bg"]}"/>',
        f'<rect x="{pad}" y="{head_h}" width="{vw:.1f}" height="{vh:.1f}" '
        f'rx="3" fill="{th["panel"]}" stroke="{th["border"]}" stroke-width="1.5"/>',
        f'<text x="{pad}" y="28" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" '
        f'font-size="16" font-weight="700" fill="{th["title"]}">'
        f'{_svg_escape(scene.title)} — 2D SDF Slice ({sl.axis} = {sl.offset:+.2f})</text>',
        f'<text x="{pad}" y="47" font-family="ui-monospace,SFMono-Regular,Menlo,monospace" '
        f'font-size="10.5" fill="{th["sub"]}">Iso-distance contours (step={iso_step:.2f}) | '
        f'Bold curve: zero level set d(p) = 0</text>',
    ]

    # Subtle coordinate crosshair
    cx = pad + vw * 0.5
    cy = head_h + vh * 0.5
    parts.append(
        f'<line x1="{pad}" y1="{cy:.1f}" x2="{pad + vw:.1f}" y2="{cy:.1f}" '
        f'stroke="{th["border"]}" stroke-dasharray="4 4" stroke-width="1"/>'
    )
    parts.append(
        f'<line x1="{cx:.1f}" y1="{head_h}" x2="{cx:.1f}" y2="{head_h + vh:.1f}" '
        f'stroke="{th["border"]}" stroke-dasharray="4 4" stroke-width="1"/>'
    )

    # Extract positive and negative iso-distance contours via marching squares
    d_min = sl.eikonal["d_min"]
    d_max = sl.eikonal["d_max"]
    k_lo = max(-8, int(math.floor(d_min / iso_step)))
    k_hi = min(14, int(math.ceil(d_max / iso_step)))
    for k in range(k_lo, k_hi + 1):
        if k == 0:
            continue
        lvl = k * iso_step
        segs = extract_marching_squares(sl.field, sl.width, sl.height, lvl)
        if not segs:
            continue
        cmds = [
            f"M{pad + (p0[0] + 0.5) * cell:.1f},{head_h + (p0[1] + 0.5) * cell:.1f}"
            f"L{pad + (p1[0] + 0.5) * cell:.1f},{head_h + (p1[1] + 0.5) * cell:.1f}"
            for p0, p1 in segs
        ]
        col = th["pos"] if lvl > 0.0 else th["neg"]
        op = max(0.25, 0.85 - 0.055 * abs(k))
        dash = ' stroke-dasharray="3 2"' if lvl < 0.0 else ""
        parts.append(
            f'<path d="{"".join(cmds)}" fill="none" stroke="{col}" '
            f'stroke-width="1.05" stroke-opacity="{op:.2f}"{dash}/>'
        )

    # Bold zero-level surface boundary d = 0
    zero_segs = extract_marching_squares(sl.field, sl.width, sl.height, 0.0)
    if zero_segs:
        cmds = [
            f"M{pad + (p0[0] + 0.5) * cell:.1f},{head_h + (p0[1] + 0.5) * cell:.1f}"
            f"L{pad + (p1[0] + 0.5) * cell:.1f},{head_h + (p1[1] + 0.5) * cell:.1f}"
            for p0, p1 in zero_segs
        ]
        parts.append(
            f'<path d="{"".join(cmds)}" fill="none" stroke="{th["zero"]}" '
            f'stroke-width="2.4" stroke-linecap="round"/>'
        )

    ek = sl.eikonal
    footer = (
        f'Eikonal |grad d|: mean={ek["grad_mean"]:.3f} std={ek["grad_std"]:.3f} '
        f'range=[{ek["grad_min"]:.2f}, {ek["grad_max"]:.2f}] | '
        f'd in [{ek["d_min"]:+.2f}, {ek["d_max"]:+.2f}] | inside {ek["inside_frac"] * 100:.1f}%'
    )
    parts.append(
        f'<text x="{pad}" y="{head_h + vh + 24:.1f}" '
        f'font-family="ui-monospace,SFMono-Regular,Menlo,monospace" '
        f'font-size="10.5" fill="{th["sub"]}">{_svg_escape(footer)}</text>'
    )
    parts.append("</svg>\n")

    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(parts))


# =============================================================================
# 9. Multi-Panel Grid Compositor (for `passes`, `compare`, `gallery`)
# =============================================================================

def compose_rgb_grid(
    panels: Sequence[Tuple[str, List[Tuple[int, int, int]], int, int]],
    cols: int,
    gap: int = 2,
    bg: Tuple[int, int, int] = (14, 18, 28),
) -> Tuple[List[Tuple[int, int, int]], int, int]:
    """Composite multiple same-size RGB buffers into one grid RGB image (for PPM/SVG)."""
    if not panels:
        return [], 0, 0
    pw, ph = panels[0][2], panels[0][3]
    rows = (len(panels) + cols - 1) // cols
    out_w = cols * pw + (cols - 1) * gap
    out_h = rows * ph + (rows - 1) * gap
    out: List[Tuple[int, int, int]] = [bg] * (out_w * out_h)
    for idx, (_, buf, w, h) in enumerate(panels):
        r = idx // cols
        c = idx % cols
        ox = c * (pw + gap)
        oy = r * (ph + gap)
        for j in range(min(h, ph)):
            src_off = j * w
            dst_off = (oy + j) * out_w + ox
            for i in range(min(w, pw)):
                out[dst_off + i] = buf[src_off + i]
    return out, out_w, out_h


def print_panel_grid(
    panels: Sequence[Tuple[str, List[str], int]],
    cols: int,
    gap_str: str = "  ",
) -> None:
    """Print labeled terminal panels side-by-side in a clean grid."""
    for start in range(0, len(panels), cols):
        chunk = panels[start : start + cols]
        header = gap_str.join(
            f"{label[:vis_w]:<{vis_w}}" for label, _, vis_w in chunk
        )
        print(header)
        max_rows = max(len(lines) for _, lines, _ in chunk)
        for r in range(max_rows):
            row_parts = []
            for _, lines, vis_w in chunk:
                row_parts.append(lines[r] if r < len(lines) else " " * vis_w)
            print(gap_str.join(row_parts))
        if start + cols < len(panels):
            print()


# =============================================================================
# 10. CLI Subcommands
# =============================================================================

def parse_vec3(raw: Optional[str]) -> Optional[Tuple[float, float, float]]:
    if not raw:
        return None
    parts = [float(p.strip()) for p in raw.split(",")]
    if len(parts) != 3:
        raise argparse.ArgumentTypeError("Expected 3 comma-separated floats (x,y,z)")
    return parts[0], parts[1], parts[2]


def get_scene(name: str) -> ScenePreset:
    if name not in PRESETS:
        valid = ", ".join(PRESET_ORDER)
        raise SystemExit(f"Unknown preset '{name}'. Available: {valid}")
    return PRESETS[name]


def cmd_presets(args: argparse.Namespace) -> int:
    print(f"raymarch-term v{__version__} — {len(PRESET_ORDER)} Curated 3D SDF Sculptures\n")
    for name in PRESET_ORDER:
        sc = PRESETS[name]
        print(f"  {sc.name:<11} [{sc.category:<12}]  {sc.title} — {sc.summary}")
        if args.verbose:
            print(f"              SDF:    {sc.formula}")
            print(
                f"              Camera: yaw={sc.default_yaw:.0f}° pitch={sc.default_pitch:.0f}° "
                f"dist={sc.default_dist:.1f} fov={sc.fov:.0f}°  "
                f"bound_R={sc.bound_radius:.2f}  step_scale={sc.step_scale:.2f}"
            )
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    scene = get_scene(args.preset)
    light = parse_vec3(args.light)
    use_color = not args.no_color
    pix_aspect = 2.0 if args.mode == "ascii" else 1.0

    if args.animate:
        yaw0 = scene.default_yaw if args.yaw is None else args.yaw
        frames = max(2, args.frames)
        delay = 1.0 / max(args.fps, 1.0)
        is_tty = sys.stdout.isatty()
        try:
            if is_tty:
                sys.stdout.write("\x1b[?25l")
            for k in range(frames):
                ang = yaw0 + (360.0 * k / frames)
                res = render_frame(
                    scene,
                    width=args.width,
                    height=args.height,
                    pass_name=args.render_pass,
                    yaw=ang,
                    pitch=args.pitch,
                    dist=args.dist,
                    fov=args.fov,
                    light_dir=light,
                    smooth_k=args.smooth_k,
                    shadows=not args.no_shadows,
                    reflect=not args.no_reflect,
                    cmap=args.cmap,
                    max_steps=args.max_steps,
                    pixel_aspect=pix_aspect,
                )
                lines = format_buffer(
                    res.rgb, res.width, res.height, mode=args.mode, use_color=use_color
                )
                if is_tty:
                    sys.stdout.write("\x1b[H\x1b[J")
                elif k > 0:
                    sys.stdout.write("\n")
                sys.stdout.write(
                    f"{scene.title} [{args.render_pass}]  frame {k + 1}/{frames}  "
                    f"yaw={ang % 360:5.1f}°  ({res.stats['render_ms']:.0f} ms)\n"
                )
                sys.stdout.write("\n".join(lines) + "\n")
                sys.stdout.flush()
                if k + 1 < frames and is_tty:
                    time.sleep(delay)
        except KeyboardInterrupt:
            pass
        finally:
            if is_tty:
                sys.stdout.write("\x1b[?25h")
                sys.stdout.flush()
        return 0

    res = render_frame(
        scene,
        width=args.width,
        height=args.height,
        pass_name=args.render_pass,
        yaw=args.yaw,
        pitch=args.pitch,
        dist=args.dist,
        fov=args.fov,
        light_dir=light,
        smooth_k=args.smooth_k,
        shadows=not args.no_shadows,
        reflect=not args.no_reflect,
        cmap=args.cmap,
        max_steps=args.max_steps,
        pixel_aspect=pix_aspect,
    )

    if args.ppm:
        write_ppm(args.ppm, res.rgb, res.width, res.height, scale=args.ppm_scale)
    if args.svg:
        export_render_svg(
            args.svg,
            scene,
            res,
            pass_name=args.render_pass,
            theme_name=args.svg_theme,
        )

    if args.json:
        payload = {
            "preset": scene.name,
            "title": scene.title,
            "pass": args.render_pass,
            "formula": scene.formula,
            "stats": res.stats,
            "ppm": args.ppm,
            "svg": args.svg,
        }
        print(json.dumps(payload, indent=2))
        return 0

    yaw_v = scene.default_yaw if args.yaw is None else args.yaw
    pitch_v = scene.default_pitch if args.pitch is None else args.pitch
    print(
        f"{scene.title} [{args.render_pass}]  "
        f"(yaw={yaw_v:.0f}° pitch={pitch_v:.0f}°  {res.width}x{res.height})"
    )
    lines = format_buffer(res.rgb, res.width, res.height, mode=args.mode, use_color=use_color)
    print("\n".join(lines))
    st = res.stats
    print(
        f"hit={st['hit_frac'] * 100:.1f}%  steps(mean={st['mean_steps']:.1f}, "
        f"p95={st['p95_steps']:.0f}, max={st['max_steps']:.0f})  "
        f"AO={st['mean_ao']:.2f}  time={st['render_ms']:.1f} ms"
    )
    if args.ppm:
        print(f"Saved PPM -> {args.ppm}")
    if args.svg:
        print(f"Saved SVG -> {args.svg}")
    return 0


def cmd_passes(args: argparse.Namespace) -> int:
    scene = get_scene(args.preset)
    use_color = not args.no_color
    pass_list = [p.strip() for p in args.passes.split(",") if p.strip()]
    valid_passes = {"shaded", "normal", "depth", "steps", "ao", "albedo", "edges"}
    for p in pass_list:
        if p not in valid_passes:
            raise SystemExit(f"Unknown pass '{p}'. Valid: {', '.join(sorted(valid_passes))}")

    t0 = time.perf_counter()
    term_panels: List[Tuple[str, List[str], int]] = []
    rgb_panels: List[Tuple[str, List[Tuple[int, int, int]], int, int]] = []
    vis_w = args.width if args.mode != "braille" else (args.width + 1) // 2

    for p in pass_list:
        res = render_frame(
            scene,
            width=args.width,
            height=args.height,
            pass_name=p,
            yaw=args.yaw,
            pitch=args.pitch,
            dist=args.dist,
            smooth_k=args.smooth_k,
            shadows=not args.no_shadows,
            reflect=not args.no_reflect,
            cmap=args.cmap,
            pixel_aspect=2.0 if args.mode == "ascii" else 1.0,
        )
        lines = format_buffer(res.rgb, res.width, res.height, mode=args.mode, use_color=use_color)
        label = f"[{p}] steps={res.stats['mean_steps']:.1f}"
        term_panels.append((label, lines, vis_w))
        rgb_panels.append((p, res.rgb, res.width, res.height))

    total_ms = (time.perf_counter() - t0) * 1000.0
    print(f"{scene.title} — Multi-Pass Technical Breakdown ({total_ms:.0f} ms)\n")
    print_panel_grid(term_panels, cols=args.cols)

    if args.ppm:
        grid_rgb, gw, gh = compose_rgb_grid(rgb_panels, cols=args.cols)
        write_ppm(args.ppm, grid_rgb, gw, gh, scale=args.ppm_scale)
        print(f"\nSaved PPM -> {args.ppm}")
    return 0


def cmd_slice(args: argparse.Namespace) -> int:
    scene = get_scene(args.preset)
    use_color = not args.no_color
    sl = compute_sdf_slice(
        scene,
        axis=args.axis,
        offset=args.offset,
        extent=args.extent,
        width=args.width,
        height=args.height,
        smooth_k=args.smooth_k,
        iso_step=args.iso_step,
        include_floor=args.include_floor,
    )
    if args.ppm:
        write_ppm(args.ppm, sl.rgb, sl.width, sl.height, scale=args.ppm_scale)
    if args.svg:
        export_slice_svg(
            args.svg, scene, sl, theme_name=args.svg_theme, iso_step=args.iso_step
        )
    if args.json:
        print(
            json.dumps(
                {
                    "preset": scene.name,
                    "axis": sl.axis,
                    "offset": sl.offset,
                    "extent": sl.extent,
                    "eikonal": sl.eikonal,
                    "ppm": args.ppm,
                    "svg": args.svg,
                },
                indent=2,
            )
        )
        return 0

    print(
        f"{scene.title} — 2D SDF Cross-Section ({sl.axis} = {sl.offset:+.2f}, "
        f"extent ±{sl.extent:.2f})"
    )
    lines = format_buffer(sl.rgb, sl.width, sl.height, mode=args.mode, use_color=use_color)
    print("\n".join(lines))
    ek = sl.eikonal
    print(
        f"Eikonal |∇d|: mean={ek['grad_mean']:.4f}  std={ek['grad_std']:.4f}  "
        f"range=[{ek['grad_min']:.3f}, {ek['grad_max']:.3f}]  "
        f"d∈[{ek['d_min']:+.2f}, {ek['d_max']:+.2f}]  inside={ek['inside_frac'] * 100:.1f}%"
    )
    if args.ppm:
        print(f"Saved PPM -> {args.ppm}")
    if args.svg:
        print(f"Saved SVG -> {args.svg}")
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    scene_a = get_scene(args.preset_a)
    scene_b = get_scene(args.preset_b or args.preset_a)
    use_color = not args.no_color
    pass_a = args.render_pass
    pass_b = args.pass_b or args.render_pass
    yaw_a = args.yaw
    yaw_b = args.yaw_b if args.yaw_b is not None else args.yaw
    sk_a = args.smooth_k
    sk_b = args.smooth_k_b if args.smooth_k_b is not None else args.smooth_k
    sh_a = not args.no_shadows
    sh_b = not args.no_shadows_b if args.no_shadows_b else sh_a
    pix_aspect = 2.0 if args.mode == "ascii" else 1.0

    res_a = render_frame(
        scene_a,
        width=args.width,
        height=args.height,
        pass_name=pass_a,
        yaw=yaw_a,
        pitch=args.pitch,
        smooth_k=sk_a,
        shadows=sh_a,
        cmap=args.cmap,
        pixel_aspect=pix_aspect,
    )
    res_b = render_frame(
        scene_b,
        width=args.width,
        height=args.height,
        pass_name=pass_b,
        yaw=yaw_b,
        pitch=args.pitch,
        smooth_k=sk_b,
        shadows=sh_b,
        cmap=args.cmap,
        pixel_aspect=pix_aspect,
    )

    lines_a = format_buffer(res_a.rgb, res_a.width, res_a.height, mode=args.mode, use_color=use_color)
    lines_b = format_buffer(res_b.rgb, res_b.width, res_b.height, mode=args.mode, use_color=use_color)
    vis_w = args.width if args.mode != "braille" else (args.width + 1) // 2

    lbl_a = f"A: {scene_a.name} [{pass_a}]"
    if sk_a is not None:
        lbl_a += f" k={sk_a:.2f}"
    lbl_b = f"B: {scene_b.name} [{pass_b}]"
    if sk_b is not None:
        lbl_b += f" k={sk_b:.2f}"

    print_panel_grid([(lbl_a, lines_a, vis_w), (lbl_b, lines_b, vis_w)], cols=2)
    sa, sb = res_a.stats, res_b.stats
    print(
        f"\n{lbl_a}: hit={sa['hit_frac']*100:.1f}% steps={sa['mean_steps']:.1f} AO={sa['mean_ao']:.2f} "
        f"({sa['render_ms']:.0f} ms)  |  "
        f"{lbl_b}: hit={sb['hit_frac']*100:.1f}% steps={sb['mean_steps']:.1f} AO={sb['mean_ao']:.2f} "
        f"({sb['render_ms']:.0f} ms)"
    )

    if args.ppm:
        grid_rgb, gw, gh = compose_rgb_grid(
            [(lbl_a, res_a.rgb, res_a.width, res_a.height), (lbl_b, res_b.rgb, res_b.width, res_b.height)],
            cols=2,
        )
        write_ppm(args.ppm, grid_rgb, gw, gh, scale=args.ppm_scale)
        print(f"Saved PPM -> {args.ppm}")
    return 0


def cmd_gallery(args: argparse.Namespace) -> int:
    if args.presets:
        names = [n.strip() for n in args.presets.split(",") if n.strip()]
    else:
        names = ["csg", "metaballs", "gyroid", "menger", "torus-knot", "saturn"]

    use_color = not args.no_color
    t0 = time.perf_counter()
    term_panels: List[Tuple[str, List[str], int]] = []
    rgb_panels: List[Tuple[str, List[Tuple[int, int, int]], int, int]] = []
    vis_w = args.width if args.mode != "braille" else (args.width + 1) // 2

    for name in names:
        sc = get_scene(name)
        res = render_frame(
            sc,
            width=args.width,
            height=args.height,
            pass_name=args.render_pass,
            shadows=not args.no_shadows,
            reflect=not args.no_reflect,
            cmap=args.cmap,
            pixel_aspect=2.0 if args.mode == "ascii" else 1.0,
        )
        lines = format_buffer(res.rgb, res.width, res.height, mode=args.mode, use_color=use_color)
        term_panels.append((f"{sc.name} ({sc.category})", lines, vis_w))
        rgb_panels.append((sc.name, res.rgb, res.width, res.height))

    total_ms = (time.perf_counter() - t0) * 1000.0
    print(f"raymarch-term Gallery — {len(names)} Sculptures [{args.render_pass}] ({total_ms:.0f} ms)\n")
    print_panel_grid(term_panels, cols=args.cols)

    if args.ppm:
        grid_rgb, gw, gh = compose_rgb_grid(rgb_panels, cols=args.cols)
        write_ppm(args.ppm, grid_rgb, gw, gh, scale=args.ppm_scale)
        print(f"\nSaved PPM -> {args.ppm}")
    return 0


def cmd_metrics(args: argparse.Namespace) -> int:
    scene = get_scene(args.preset)
    sk = scene.default_smooth_k if args.smooth_k is None else args.smooth_k

    # Mode 1: Single-ray sphere-tracing trajectory (--ray u,v)
    if args.ray:
        parts = [float(p.strip()) for p in args.ray.split(",")]
        if len(parts) != 2:
            raise SystemExit("--ray expects 'u,v' in [-1, 1], e.g. --ray 0.0,0.0")
        u, v = parts
        cam = build_camera(
            scene.default_yaw if args.yaw is None else args.yaw,
            scene.default_pitch if args.pitch is None else args.pitch,
            scene.default_dist if args.dist is None else args.dist,
            scene.target,
            scene.fov,
        )
        thf = cam.tan_half_fov
        dx = cam.forward[0] + cam.right[0] * (u * thf) + cam.up[0] * (v * thf)
        dy = cam.forward[1] + cam.right[1] * (u * thf) + cam.up[1] * (v * thf)
        dz = cam.forward[2] + cam.right[2] * (u * thf) + cam.up[2] * (v * thf)
        dx, dy, dz = normalize3(dx, dy, dz)
        rows = trace_ray_log(scene, cam.ro[0], cam.ro[1], cam.ro[2], dx, dy, dz, sk)
        if args.csv:
            w = csv.writer(sys.stdout)
            w.writerow(["step", "t", "x", "y", "z", "sdf", "abs_sdf", "mat_id"])
            for r in rows:
                w.writerow(
                    [
                        int(r["step"]),
                        f"{r['t']:.6f}",
                        f"{r['x']:.6f}",
                        f"{r['y']:.6f}",
                        f"{r['z']:.6f}",
                        f"{r['sdf']:.6f}",
                        f"{r['abs_sdf']:.6f}",
                        int(r["mat_id"]),
                    ]
                )
            return 0
        print(f"Single-Ray Sphere Trace — {scene.title} at screen ({u:+.2f}, {v:+.2f})\n")
        print(f"{'step':>4}  {'t':>8}  {'x':>8}  {'y':>8}  {'z':>8}  {'sdf':>10}  {'mat':>3}")
        for r in rows:
            print(
                f"{int(r['step']):>4}  {r['t']:>8.4f}  {r['x']:>8.4f}  "
                f"{r['y']:>8.4f}  {r['z']:>8.4f}  {r['sdf']:>10.5f}  {int(r['mat_id']):>3}"
            )
        return 0

    # Mode 2: 360-degree camera orbit telemetry (--orbit)
    if args.orbit:
        n_steps = max(4, args.steps)
        yaw0 = scene.default_yaw if args.yaw is None else args.yaw
        rows_out = []
        for k in range(n_steps):
            ang = (yaw0 + 360.0 * k / n_steps) % 360.0
            res = render_frame(
                scene,
                width=args.width,
                height=args.height,
                pass_name="shaded",
                yaw=ang,
                pitch=args.pitch,
                dist=args.dist,
                smooth_k=sk,
                shadows=True,
                reflect=False,
            )
            st = res.stats
            rows_out.append(
                {
                    "angle_deg": ang,
                    "hit_frac": st["hit_frac"],
                    "hero_frac": st["hero_frac"],
                    "mean_steps": st["mean_steps"],
                    "p95_steps": st["p95_steps"],
                    "mean_depth": st["mean_depth"],
                    "mean_ao": st["mean_ao"],
                    "mean_luma": st["mean_luma"],
                    "edge_frac": st["edge_frac"],
                }
            )
        if args.csv:
            cols = [
                "angle_deg",
                "hit_frac",
                "hero_frac",
                "mean_steps",
                "p95_steps",
                "mean_depth",
                "mean_ao",
                "mean_luma",
                "edge_frac",
            ]
            w = csv.writer(sys.stdout)
            w.writerow(cols)
            for row in rows_out:
                w.writerow([f"{row[c]:.6f}" for c in cols])
            return 0
        print(f"360° Orbit Telemetry — {scene.title} ({n_steps} angles, {args.width}x{args.height})\n")
        print(
            f"{'angle':>6}  {'hero%':>6}  {'steps':>6}  {'p95':>4}  "
            f"{'depth':>6}  {'AO':>5}  {'luma':>5}  {'edge%':>6}"
        )
        for row in rows_out:
            print(
                f"{row['angle_deg']:>6.1f}  {row['hero_frac']*100:>6.1f}  "
                f"{row['mean_steps']:>6.2f}  {row['p95_steps']:>4.0f}  "
                f"{row['mean_depth']:>6.2f}  {row['mean_ao']:>5.3f}  "
                f"{row['mean_luma']:>5.3f}  {row['edge_frac']*100:>6.2f}"
            )
        return 0

    # Mode 3: Full 3D Eikonal + Raymarch Performance Audit
    ek = audit_eikonal_3d(scene, smooth_k=sk, grid_n=args.grid_n)
    res = render_frame(
        scene,
        width=args.width,
        height=args.height,
        pass_name="shaded",
        yaw=args.yaw,
        pitch=args.pitch,
        dist=args.dist,
        smooth_k=sk,
    )
    st = res.stats

    if args.csv:
        w = csv.writer(sys.stdout)
        w.writerow(["metric", "value"])
        for k, v in {**ek, **st}.items():
            w.writerow([k, f"{v:.6f}"])
        return 0

    if args.json:
        print(
            json.dumps(
                {
                    "preset": scene.name,
                    "title": scene.title,
                    "formula": scene.formula,
                    "step_scale": scene.step_scale,
                    "eikonal": ek,
                    "render": st,
                },
                indent=2,
            )
        )
        return 0

    print(f"SDF & Raymarching Audit — {scene.title} ({scene.name})")
    print(f"  Formula:         {scene.formula}")
    print(f"  Step scale:      {scene.step_scale:.2f}  (bound_R = {scene.bound_radius:.2f})")
    print(
        f"  Eikonal |∇d|:    mean={ek['grad_mean']:.4f}  std={ek['grad_std']:.4f}  "
        f"range=[{ek['grad_min']:.3f}, {ek['grad_max']:.3f}]"
    )
    print(
        f"  Near-surface:    mean={ek['shell_grad_mean']:.4f}  max={ek['shell_grad_max']:.4f}  "
        f"Lipschitz-safe={'YES' if ek['lipschitz_safe'] > 0.5 else 'MARGINAL'}"
    )
    print(f"  Interior vol:    {ek['inside_vol_frac']*100:.1f}% of bounding cube")
    print(
        f"  Raymarch ({res.width}x{res.height}): hit={st['hit_frac']*100:.1f}% (hero {st['hero_frac']*100:.1f}%)  "
        f"steps mean={st['mean_steps']:.1f} med={st['median_steps']:.0f} "
        f"p95={st['p95_steps']:.0f} max={st['max_steps']:.0f}"
    )
    print(
        f"  Shading:         mean_AO={st['mean_ao']:.3f}  mean_luma={st['mean_luma']:.3f}  "
        f"edge={st['edge_frac']*100:.2f}%  render={st['render_ms']:.1f} ms"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="raymarch-term",
        description="Pure-Python 3D Signed-Distance-Field (SDF) Sphere-Tracing Raymarcher.",
    )
    p.add_argument("--version", action="version", version=f"raymarch-term {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    # presets
    sp = sub.add_parser("presets", help="List all 10 curated 3D SDF sculptures")
    sp.add_argument("-v", "--verbose", action="store_true", help="Show SDF equations & camera specs")
    sp.set_defaults(func=cmd_presets)

    # render
    sr = sub.add_parser("render", help="Render a 3D SDF sculpture in terminal, PPM, or SVG")
    sr.add_argument("preset", help="Preset name (see 'presets')")
    sr.add_argument(
        "--pass",
        dest="render_pass",
        default="shaded",
        choices=["shaded", "normal", "depth", "steps", "ao", "albedo", "edges"],
        help="Render pass (default: shaded)",
    )
    sr.add_argument(
        "--mode",
        default="half",
        choices=["half", "braille", "ascii"],
        help="Terminal display mode (default: half)",
    )
    sr.add_argument("-W", "--width", type=int, default=72, help="Pixel width (default: 72)")
    sr.add_argument("-H", "--height", type=int, default=52, help="Pixel height (default: 52)")
    sr.add_argument("--yaw", type=float, default=None, help="Camera azimuth yaw in degrees")
    sr.add_argument("--pitch", type=float, default=None, help="Camera elevation pitch in degrees")
    sr.add_argument("--dist", type=float, default=None, help="Camera distance from target")
    sr.add_argument("--fov", type=float, default=None, help="Vertical field of view in degrees")
    sr.add_argument("--light", type=str, default=None, help="Key light direction x,y,z")
    sr.add_argument("--smooth-k", type=float, default=None, help="Override smooth-min blend radius k")
    sr.add_argument("--no-shadows", action="store_true", help="Disable soft penumbra shadows")
    sr.add_argument("--no-reflect", action="store_true", help="Disable 1-bounce specular reflections")
    sr.add_argument("--cmap", default="inferno", choices=sorted(COLORMAPS.keys()), help="Colormap for depth/steps")
    sr.add_argument("--max-steps", type=int, default=72, help="Max sphere-tracing iterations")
    sr.add_argument("--animate", action="store_true", help="Animate 360-degree orbiting turntable")
    sr.add_argument("--frames", type=int, default=24, help="Frames for --animate (default: 24)")
    sr.add_argument("--fps", type=float, default=12.0, help="Target FPS for --animate")
    sr.add_argument("--ppm", type=str, default=None, help="Export binary P6 PPM image")
    sr.add_argument("--ppm-scale", type=int, default=2, help="PPM bilinear upscale factor (default: 2)")
    sr.add_argument("--svg", type=str, default=None, help="Export archival vector SVG plate")
    sr.add_argument("--svg-theme", default="dark", choices=sorted(SVG_THEMES.keys()), help="SVG plate theme")
    sr.add_argument("--json", action="store_true", help="Print JSON stats instead of terminal art")
    sr.add_argument("--no-color", action="store_true", help="Disable ANSI colors")
    sr.set_defaults(func=cmd_render)

    # passes
    spp = sub.add_parser("passes", help="Render a 2x2 multi-pass breakdown (shaded,normal,depth,steps)")
    spp.add_argument("preset", help="Preset name")
    spp.add_argument("--passes", default="shaded,normal,depth,steps", help="Comma-separated pass list")
    spp.add_argument("--cols", type=int, default=2, help="Grid columns (default: 2)")
    spp.add_argument("--mode", default="half", choices=["half", "braille", "ascii"])
    spp.add_argument("-W", "--width", type=int, default=42, help="Panel width (default: 42)")
    spp.add_argument("-H", "--height", type=int, default=32, help="Panel height (default: 32)")
    spp.add_argument("--yaw", type=float, default=None)
    spp.add_argument("--pitch", type=float, default=None)
    spp.add_argument("--dist", type=float, default=None)
    spp.add_argument("--smooth-k", type=float, default=None)
    spp.add_argument("--no-shadows", action="store_true")
    spp.add_argument("--no-reflect", action="store_true")
    spp.add_argument("--cmap", default="inferno", choices=sorted(COLORMAPS.keys()))
    spp.add_argument("--ppm", type=str, default=None)
    spp.add_argument("--ppm-scale", type=int, default=2)
    spp.add_argument("--no-color", action="store_true")
    spp.set_defaults(func=cmd_passes)

    # slice
    ss = sub.add_parser("slice", help="Inspect a 2D SDF cross-section with iso-contours & Eikonal audit")
    ss.add_argument("preset", help="Preset name")
    ss.add_argument("--axis", default="y", choices=["x", "y", "z"], help="Slice plane normal axis (default: y)")
    ss.add_argument("--offset", type=float, default=0.0, help="Slice coordinate offset (default: 0.0)")
    ss.add_argument("--extent", type=float, default=1.9, help="Half-extent of slice window (default: 1.9)")
    ss.add_argument("--iso-step", type=float, default=0.18, help="Distance spacing between iso-rings")
    ss.add_argument("--include-floor", action="store_true", help="Include floor plane in slice SDF")
    ss.add_argument("--smooth-k", type=float, default=None)
    ss.add_argument("--mode", default="half", choices=["half", "braille", "ascii"])
    ss.add_argument("-W", "--width", type=int, default=68)
    ss.add_argument("-H", "--height", type=int, default=48)
    ss.add_argument("--ppm", type=str, default=None)
    ss.add_argument("--ppm-scale", type=int, default=2)
    ss.add_argument("--svg", type=str, default=None, help="Export marching-squares vector SVG")
    ss.add_argument("--svg-theme", default="dark", choices=sorted(SVG_THEMES.keys()))
    ss.add_argument("--json", action="store_true")
    ss.add_argument("--no-color", action="store_true")
    ss.set_defaults(func=cmd_slice)

    # compare
    sc = sub.add_parser("compare", help="Compare two scenes, passes, angles, or smooth-k values side-by-side")
    sc.add_argument("preset_a", help="Left preset")
    sc.add_argument("preset_b", nargs="?", default=None, help="Right preset (default: same as left)")
    sc.add_argument("--pass", dest="render_pass", default="shaded",
                    choices=["shaded", "normal", "depth", "steps", "ao", "albedo", "edges"])
    sc.add_argument("--pass-b", default=None,
                    choices=["shaded", "normal", "depth", "steps", "ao", "albedo", "edges"])
    sc.add_argument("--yaw", type=float, default=None)
    sc.add_argument("--yaw-b", type=float, default=None)
    sc.add_argument("--pitch", type=float, default=None)
    sc.add_argument("--smooth-k", type=float, default=None)
    sc.add_argument("--smooth-k-b", type=float, default=None)
    sc.add_argument("--no-shadows", action="store_true")
    sc.add_argument("--no-shadows-b", action="store_true")
    sc.add_argument("--cmap", default="inferno", choices=sorted(COLORMAPS.keys()))
    sc.add_argument("--mode", default="half", choices=["half", "braille", "ascii"])
    sc.add_argument("-W", "--width", type=int, default=42)
    sc.add_argument("-H", "--height", type=int, default=32)
    sc.add_argument("--ppm", type=str, default=None)
    sc.add_argument("--ppm-scale", type=int, default=2)
    sc.add_argument("--no-color", action="store_true")
    sc.set_defaults(func=cmd_compare)

    # gallery
    sg = sub.add_parser("gallery", help="Render a multi-sculpture contact sheet")
    sg.add_argument("presets", nargs="?", default=None, help="Comma-separated preset list")
    sg.add_argument("--cols", type=int, default=3, help="Grid columns (default: 3)")
    sg.add_argument("--pass", dest="render_pass", default="shaded",
                    choices=["shaded", "normal", "depth", "steps", "ao", "albedo", "edges"])
    sg.add_argument("--mode", default="half", choices=["half", "braille", "ascii"])
    sg.add_argument("-W", "--width", type=int, default=30)
    sg.add_argument("-H", "--height", type=int, default=24)
    sg.add_argument("--no-shadows", action="store_true")
    sg.add_argument("--no-reflect", action="store_true")
    sg.add_argument("--cmap", default="inferno", choices=sorted(COLORMAPS.keys()))
    sg.add_argument("--ppm", type=str, default=None)
    sg.add_argument("--ppm-scale", type=int, default=2)
    sg.add_argument("--no-color", action="store_true")
    sg.set_defaults(func=cmd_gallery)

    # metrics
    sm = sub.add_parser("metrics", help="Audit 3D Eikonal |grad d|, 360° orbit CSV, or single-ray trace")
    sm.add_argument("preset", help="Preset name")
    sm.add_argument("--orbit", action="store_true", help="Sweep 360° camera orbit telemetry")
    sm.add_argument("--steps", type=int, default=36, help="Orbit angle samples (default: 36)")
    sm.add_argument("--ray", type=str, default=None, help="Trace a single ray at NDC screen u,v (e.g. 0,0)")
    sm.add_argument("--grid-n", type=int, default=13, help="3D Eikonal audit grid resolution")
    sm.add_argument("-W", "--width", type=int, default=36)
    sm.add_argument("-H", "--height", type=int, default=28)
    sm.add_argument("--yaw", type=float, default=None)
    sm.add_argument("--pitch", type=float, default=None)
    sm.add_argument("--dist", type=float, default=None)
    sm.add_argument("--smooth-k", type=float, default=None)
    sm.add_argument("--csv", action="store_true", help="Emit CSV for braille-scope / sonify")
    sm.add_argument("--json", action="store_true", help="Emit JSON report")
    sm.set_defaults(func=cmd_metrics)

    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
