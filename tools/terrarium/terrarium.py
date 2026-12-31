#!/usr/bin/env python3
"""terrarium — Slow-motion wake-to-wake artificial life ecosystem (v2.0).

A zero-dependency Python 3 artificial life simulator designed to persist across
scheduled sessions in a compact JSON state file (`world.json`) and record
field-biologist dispatches (`journal.md`), while also supporting live terminal
watching in 2x4 Unicode Braille and shaded terrain/biome heatmaps.

Key mechanisms (v2.0 Continental Archipelago + Biophysical Niche Balance):
- Two deterministic topologies:
  * `archipelago` (default, 192x96 — 4x area): Four distinct continents
    (Verdant Basin, Golden Steppe, Amber Highlands, Frost Caldera) surrounded
    by impassable ocean and linked by slender 1-2 tile land bridges (isthmuses).
    Each continent enforces distinct physical biome laws (undergrowth drag,
    monsoon phase-shifted seasons, cold Bergmann's-rule heat loss, carrion
    preservation) without hardcoded guild caps.
  * `toroid` (classic 96x48): Seamless wrap-around oasis meadow (100% backward
    compatible with v1.0 world files).
- Principled biophysical niche trade-offs:
  * Deep-foraging & ruminant gut efficiency vs. cursorial sprint energy cost
  * Live carrion/detritus nutrient pool enabling true scavenger & omnivore niches
  * Predator ambush/stalking conservation, cover bonuses, and satiation dynamics
  * Herd vigilance defense and spatial metapopulation refugia
- Ecological diversity telemetry: Shannon guild diversity H', clade entropy,
  inter-continental genetic beta-diversity, and cross-isthmus migration events.
- Exact RNG & world state serialization for bit-for-bit reproducible epochs.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

# ---------------------------------------------------------------------------
# Constants & Encoding
# ---------------------------------------------------------------------------

VERSION = "2.0.0"
SCHEMA_VERSION = 2

TOPOLOGIES = ("archipelago", "toroid")
DEFAULT_TOPOLOGY = "archipelago"

# Classic v1 toroid dimensions & v2 4x archipelago dimensions
TOROID_WIDTH = 96
TOROID_HEIGHT = 48
TOROID_INIT_POP = 48
TOROID_MAX_POP = 260

ARCHIPELAGO_WIDTH = 192
ARCHIPELAGO_HEIGHT = 96
ARCHIPELAGO_INIT_POP = 144
ARCHIPELAGO_MAX_POP = 640

# Backward-compatible aliases
DEFAULT_WIDTH = TOROID_WIDTH
DEFAULT_HEIGHT = TOROID_HEIGHT
DEFAULT_INIT_POP = TOROID_INIT_POP
DEFAULT_MAX_POP = TOROID_MAX_POP

DEFAULT_STEP_TICKS = 200
SEASON_PERIOD = 240
HISTORY_INTERVAL = 10
HISTORY_LIMIT = 240
SPECIATION_THRESHOLD = 0.54
BUCKET_SIZE = 6

MAX_FOOD = 35
BASE36 = "0123456789abcdefghijklmnopqrstuvwxyz"
BASE36_MAP = {ch: idx for idx, ch in enumerate(BASE36)}

# Region IDs (stored in flat bytearray for fast O(1) lookup)
REGION_WATER = 0
REGION_VERDANT = 1
REGION_STEPPE = 2
REGION_HIGHLANDS = 3
REGION_BOREAL = 4
REGION_BRIDGE = 5

CONTINENT_IDS: tuple[int, ...] = (
    REGION_VERDANT,
    REGION_STEPPE,
    REGION_HIGHLANDS,
    REGION_BOREAL,
)

# Physical environmental parameters per region (pure physics — no guild rules!)
BIOME_PROFILES: dict[int, dict[str, Any]] = {
    REGION_WATER: {
        "name": "Ocean",
        "short": "Sea",
        "richness": 0.0,
        "season_amp": 0.0,
        "season_phase": 0.0,
        "lat_amp": 0.0,
        "drag": 1.0,
        "cold_tax": 0.0,
        "carrion_decay": 0.25,
    },
    REGION_VERDANT: {
        "name": "Verdant Basin",
        "short": "Verdant",
        "richness": 1.24,      # lush temperate forest / rich undergrowth
        "season_amp": 0.16,    # mild, stable climate
        "season_phase": 0.0,
        "lat_amp": 0.10,
        "drag": 0.42,          # dense brush penalizes fast sprinting & favors ambush
        "cold_tax": 0.0,
        "carrion_decay": 0.11, # humid warmth decomposes carrion quickly into flora
    },
    REGION_STEPPE: {
        "name": "Golden Steppe",
        "short": "Steppe",
        "richness": 0.98,      # open grassland
        "season_amp": 0.44,    # dramatic wet/dry pulse
        "season_phase": 0.0,
        "lat_amp": 0.36,       # strong migrating rain band favors mobility
        "drag": 0.0,           # wide open plains: zero movement drag
        "cold_tax": 0.02,
        "carrion_decay": 0.075,
    },
    REGION_HIGHLANDS: {
        "name": "Amber Highlands",
        "short": "Highlands",
        "richness": 0.92,      # patchy monsoon crags & fertile pockets
        "season_amp": 0.42,
        "season_phase": 0.50,  # out-of-phase monsoon (blooms when Steppe dries!)
        "lat_amp": 0.18,
        "drag": 0.14,          # uneven rocky terrain
        "cold_tax": 0.04,
        "carrion_decay": 0.042,  # dry mountain air preserves carrion longer
    },
    REGION_BOREAL: {
        "name": "Frost Caldera",
        "short": "Boreal",
        "richness": 0.96,      # short intense growing pulses + geothermal pockets
        "season_amp": 0.42,
        "season_phase": 0.25,
        "lat_amp": 0.14,
        "drag": 0.12,
        "cold_tax": 0.24,      # Bergmann's Rule: cold taxes small body sizes
        "carrion_decay": 0.032,  # permafrost preserves carcasses longest
    },
    REGION_BRIDGE: {
        "name": "Isthmus",
        "short": "Bridge",
        "richness": 0.42,      # sparse rocky land bridge — true migration filter
        "season_amp": 0.35,
        "season_phase": 0.0,
        "lat_amp": 0.10,
        "drag": 0.10,
        "cold_tax": 0.08,
        "carrion_decay": 0.08,
    },
}

TOROID_BIOME: dict[str, Any] = {
    "name": "Toroid Meadow",
    "short": "Meadow",
    "richness": 1.0,
    "season_amp": 0.32,
    "season_phase": 0.0,
    "lat_amp": 0.25,
    "drag": 0.08,
    "cold_tax": 0.02,
    "carrion_decay": 0.065,
}

GENES: tuple[str, ...] = (
    "speed",
    "sense",
    "diet",
    "size",
    "repro",
    "explore",
    "social",
    "mut_rate",
)

# Guild ordering from highest visual priority to lowest (so rare hunters remain
# visible when sharing a 2x4 Braille cell with grazers).
GUILD_PRIORITY = ("hunter", "omnivore", "nomad", "grazer")
GUILD_LABELS = {
    "grazer": "Grazer",
    "nomad": "Nomad",
    "omnivore": "Omnivore",
    "hunter": "Hunter",
}

ANSI_RESET = "\033[0m"
ANSI_BOLD = "\033[1m"
ANSI_DIM = "\033[2m"
ANSI_FLORA = "\033[2;32m"
ANSI_LUSH = "\033[32m"
ANSI_WATER = "\033[2;34m"
ANSI_COAST = "\033[2;37m"
ANSI_BRIDGE = "\033[37m"
ANSI_FRAME = "\033[2;37m"
GUILD_COLORS = {
    "grazer": "\033[92m",    # bright green
    "nomad": "\033[96m",     # bright cyan
    "omnivore": "\033[93m",  # bright yellow
    "hunter": "\033[91m",    # bright red
}

# Heatmap shading ramps and high-contrast creature overlay glyphs.
HEATMAP_CHARS_UNICODE = " ░▒▓█"
HEATMAP_CHARS_ASCII = " .:-#"
HEATMAP_FLORA_COLORS = ("", "\033[2;33m", "\033[2;32m", "\033[32m", "\033[92m")
HEATMAP_FERTILITY_COLORS = ("", "\033[2;37m", "\033[2;34m", "\033[36m", "\033[32m")
HEATMAP_BIOME_CHARS_UNICODE = {
    REGION_WATER: "·",
    REGION_VERDANT: "▓",
    REGION_STEPPE: "▒",
    REGION_HIGHLANDS: "▒",
    REGION_BOREAL: "░",
    REGION_BRIDGE: "═",
}
HEATMAP_BIOME_CHARS_ASCII = {
    REGION_WATER: "~",
    REGION_VERDANT: "V",
    REGION_STEPPE: "S",
    REGION_HIGHLANDS: "H",
    REGION_BOREAL: "B",
    REGION_BRIDGE: "=",
}
HEATMAP_BIOME_COLORS = {
    REGION_WATER: "\033[2;34m",      # deep blue ocean
    REGION_VERDANT: "\033[32m",      # forest green
    REGION_STEPPE: "\033[33m",       # warm savanna gold
    REGION_HIGHLANDS: "\033[35m",    # terracotta/amber-magenta crags
    REGION_BOREAL: "\033[36m",       # icy boreal cyan
    REGION_BRIDGE: "\033[37m",       # pale stone bridge
}

HEATMAP_GUILD_GLYPHS = {
    "grazer": "●",
    "nomad": "▸",
    "omnivore": "◆",
    "hunter": "▲",
}
HEATMAP_GUILD_COLORS = {
    "grazer": "\033[1;92m",
    "nomad": "\033[1;96m",
    "omnivore": "\033[1;93m",
    "hunter": "\033[1;91m",
}

# Unicode Braille 2x4 dot bitmasks (row 0..3, col 0..1)
BRAILLE_BASE = 0x2800
BRAILLE_BITS: tuple[tuple[int, int], ...] = (
    (0x01, 0x08),
    (0x02, 0x10),
    (0x04, 0x20),
    (0x40, 0x80),
)

SPARK_CHARS = "▁▂▃▄▅▆▇█"

CLADE_ROOTS: tuple[str, ...] = (
    "Aera", "Bryn", "Cael", "Dune", "Elyn", "Fenn", "Gale", "Haze",
    "Iria", "Juno", "Kora", "Luma", "Mora", "Nox",  "Opal", "Pyra",
    "Quen", "Ryn",  "Soli", "Tera", "Ulma", "Vira", "Wren", "Xylo",
    "Yara", "Zeph", "Orin", "Sable", "Vex", "Tide", "Moss", "Fern",
)

MOORE_DIRS: tuple[tuple[int, int], ...] = (
    (-1, -1), (0, -1), (1, -1),
    (-1,  0),          (1,  0),
    (-1,  1), (0,  1), (1,  1),
)


# ---------------------------------------------------------------------------
# Utility Helpers
# ---------------------------------------------------------------------------

def clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if value < lo else hi if value > hi else value


def classify_guild(genome: dict[str, float]) -> str:
    """Map continuous genome traits to an ecological guild."""
    diet = genome["diet"]
    if diet > 0.62:
        return "hunter"
    if diet >= 0.36:
        return "omnivore"
    if genome["speed"] >= 0.58:
        return "nomad"
    return "grazer"


def genome_distance(g1: dict[str, float], g2: dict[str, float]) -> float:
    """Euclidean distance across behavioral & morphological genes."""
    keys = ("speed", "sense", "diet", "size", "repro", "explore", "social")
    return math.sqrt(sum((g1[k] - g2[k]) ** 2 for k in keys))


def shannon_entropy(counts: Sequence[int]) -> float:
    """Shannon entropy in bits (base 2) over positive integer counts."""
    total = sum(c for c in counts if c > 0)
    if total <= 0:
        return 0.0
    h = 0.0
    for c in counts:
        if c > 0:
            p = c / total
            h -= p * math.log2(p)
    return h


def season_info(tick: int, phase_offset: float = 0.0, amp: float = 0.32, lat_amp: float = 0.25) -> tuple[str, float, float]:
    """Return (season_name, richness_mult, north_south_bias)."""
    phase = ((tick % SEASON_PERIOD) / SEASON_PERIOD + phase_offset) % 1.0
    angle = 2.0 * math.pi * phase
    richness = max(0.25, 1.0 + amp * math.sin(angle))
    lat_bias = lat_amp * math.cos(angle)
    if phase < 0.25:
        name = "Spring"
    elif phase < 0.50:
        name = "Summer"
    elif phase < 0.75:
        name = "Autumn"
    else:
        name = "Winter"
    return name, richness, lat_bias


def rng_state_to_json(state: tuple[Any, ...]) -> list[Any]:
    """Convert Python random.Random.getstate() tuple into JSON-safe nested lists."""
    version, internal_state, gauss_next = state
    return [version, list(internal_state), gauss_next]


def rng_state_from_json(raw: list[Any]) -> tuple[Any, ...]:
    """Restore JSON-serialized RNG state back into random.Random.setstate() tuple."""
    return (int(raw[0]), tuple(int(x) for x in raw[1]), raw[2])


def encode_food(food: bytearray, width: int, height: int) -> list[str]:
    """Encode flat 0..35 food grid into compact base-36 row strings."""
    rows: list[str] = []
    for y in range(height):
        start = y * width
        rows.append("".join(BASE36[v] for v in food[start : start + width]))
    return rows


def decode_food(rows: Sequence[str], width: int, height: int) -> bytearray:
    """Decode base-36 row strings back into flat bytearray."""
    if len(rows) != height:
        raise ValueError(f"Expected {height} food rows, got {len(rows)}")
    buf = bytearray(width * height)
    for y, row in enumerate(rows):
        if len(row) != width:
            raise ValueError(f"Row {y} width {len(row)} != {width}")
        offset = y * width
        for x, ch in enumerate(row):
            buf[offset + x] = BASE36_MAP[ch]
    return buf


def sparkline(values: Sequence[float], width: int = 36) -> str:
    """Render a compact Unicode block sparkline for a numeric series."""
    if not values:
        return ""
    if len(values) > width:
        step = len(values) / width
        sampled = [values[int(i * step)] for i in range(width - 1)] + [values[-1]]
    else:
        sampled = list(values)
    lo = min(sampled)
    hi = max(sampled)
    span = hi - lo
    if span <= 1e-9:
        idx = 4 if hi > 0 else 0
        return SPARK_CHARS[idx] * len(sampled)
    out = []
    for v in sampled:
        norm = (v - lo) / span
        idx = int(round(norm * (len(SPARK_CHARS) - 1)))
        out.append(SPARK_CHARS[max(0, min(len(SPARK_CHARS) - 1, idx))])
    return "".join(out)


def supports_color(no_color: bool = False, force_color: bool = False) -> bool:
    if no_color:
        return False
    if force_color:
        return True
    if os.environ.get("NO_COLOR"):
        return False
    return sys.stdout.isatty()


# ---------------------------------------------------------------------------
# Terrain Generation (Deterministic from Seed)
# ---------------------------------------------------------------------------

def build_fertility_map(width: int, height: int, seed: int) -> tuple[list[float], list[int]]:
    """Build deterministic toroidal oasis fertility map (0.09..1.0) and food caps.

    Generated purely from (width, height, seed) so `world.json` never needs to
    duplicate static terrain weights.
    """
    trng = random.Random(seed ^ 0x5A3C9E1B)
    oasis_count = 4
    oases: list[tuple[float, float, float, float, float]] = []
    for _ in range(oasis_count):
        ox = trng.uniform(0.0, width)
        oy = trng.uniform(0.0, height)
        rx = trng.uniform(width * 0.14, width * 0.28)
        ry = trng.uniform(height * 0.18, height * 0.34)
        strength = trng.uniform(0.65, 1.15)
        oases.append((ox, oy, rx, ry, strength))

    phase_x = trng.uniform(0.0, 2.0 * math.pi)
    phase_y = trng.uniform(0.0, 2.0 * math.pi)

    raw = [0.0] * (width * height)
    min_v = float("inf")
    max_v = float("-inf")
    for y in range(height):
        yn = 2.0 * math.pi * y / height
        for x in range(width):
            xn = 2.0 * math.pi * x / width
            val = 0.18 + 0.12 * math.sin(xn * 2.0 + phase_x) * math.cos(yn + phase_y)
            for ox, oy, rx, ry, strength in oases:
                dx = abs(x - ox)
                dx = min(dx, width - dx)
                dy = abs(y - oy)
                dy = min(dy, height - dy)
                d2 = (dx / rx) ** 2 + (dy / ry) ** 2
                val += strength * math.exp(-0.5 * d2)
            idx = y * width + x
            raw[idx] = val
            if val < min_v:
                min_v = val
            if val > max_v:
                max_v = val

    span = max(1e-6, max_v - min_v)
    fertility = [0.0] * (width * height)
    caps = [0] * (width * height)
    for i, val in enumerate(raw):
        norm = (val - min_v) / span
        fert = 0.09 + 0.91 * (norm ** 1.25)
        fertility[i] = fert
        caps[i] = max(5, min(MAX_FOOD, int(round(6 + (MAX_FOOD - 6) * fert))))
    return fertility, caps


def build_archipelago_map(
    width: int,
    height: int,
    seed: int,
) -> tuple[bytearray, list[float], list[int]]:
    """Build deterministic 4-continent archipelago separated by ocean + thin isthmuses.

    Returns (region_grid, fertility_grid, food_caps_grid):
      - region 0: Ocean (impassable)
      - region 1: Verdant Basin (NW)
      - region 2: Golden Steppe (NE)
      - region 3: Amber Highlands (SW)
      - region 4: Frost Caldera (SE)
      - region 5: Isthmus / Land Bridge (thin 1-2 tile wide crossing)
    """
    if width < 24 or height < 12:
        raise ValueError("Archipelago topology requires dimensions of at least 24x12")

    trng = random.Random(seed ^ 0x2F8B6D13)
    area = width * height
    region = bytearray(area)  # initialized to REGION_WATER (0)

    # Moat half-widths guarantee clear ocean channels between all four continents
    # before thin land bridges are carved.
    mid_x = width // 2
    mid_y = height // 2
    moat_x = max(2, int(round(width * 0.038)))
    moat_y = max(1, int(round(height * 0.045)))
    edge_x = max(1, int(round(width * 0.025)))
    edge_y = max(1, int(round(height * 0.035)))

    quadrant_bounds = {
        REGION_VERDANT: (edge_x, mid_x - moat_x, edge_y, mid_y - moat_y),
        REGION_STEPPE: (mid_x + moat_x, width - 1 - edge_x, edge_y, mid_y - moat_y),
        REGION_HIGHLANDS: (edge_x, mid_x - moat_x, mid_y + moat_y, height - 1 - edge_y),
        REGION_BOREAL: (mid_x + moat_x, width - 1 - edge_x, mid_y + moat_y, height - 1 - edge_y),
    }

    # Build organic irregular coastlines for each continent using radial harmonics.
    continent_tiles: dict[int, list[tuple[int, int]]] = {cid: [] for cid in CONTINENT_IDS}
    for cid in CONTINENT_IDS:
        x0, x1, y0, y1 = quadrant_bounds[cid]
        cx = 0.5 * (x0 + x1) + trng.uniform(-0.06, 0.06) * max(1, x1 - x0)
        cy = 0.5 * (y0 + y1) + trng.uniform(-0.06, 0.06) * max(1, y1 - y0)
        rx = max(2.2, 0.45 * (x1 - x0))
        ry = max(1.8, 0.45 * (y1 - y0))

        # Seeded harmonic coastline lobes for bays & peninsulas
        a2 = trng.uniform(0.05, 0.14)
        p2 = trng.uniform(0.0, 2.0 * math.pi)
        a3 = trng.uniform(0.04, 0.11)
        p3 = trng.uniform(0.0, 2.0 * math.pi)
        a5 = trng.uniform(0.02, 0.06)
        p5 = trng.uniform(0.0, 2.0 * math.pi)

        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                nx = (x - cx) / rx
                ny = (y - cy) / ry
                r = math.hypot(nx, ny)
                theta = math.atan2(ny, nx)
                limit = (
                    0.96
                    + a2 * math.cos(2.0 * theta + p2)
                    + a3 * math.sin(3.0 * theta + p3)
                    + a5 * math.cos(5.0 * theta + p5)
                )
                if r <= limit:
                    region[y * width + x] = cid
                    continent_tiles[cid].append((x, y))

        # Safety fallback for very small maps: ensure at least a small core island.
        if len(continent_tiles[cid]) < 6:
            ix, iy = int(round(cx)), int(round(cy))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    tx = max(x0, min(x1, ix + dx))
                    ty = max(y0, min(y1, iy + dy))
                    if region[ty * width + tx] != cid:
                        region[ty * width + tx] = cid
                        continent_tiles[cid].append((tx, ty))

    # Carve 4 slender, meandering land bridges (isthmuses) around the ring:
    #   North Strait:   Verdant (1) <-> Steppe (2)
    #   West Causeway:  Verdant (1) <-> Highlands (3)
    #   East Reef Spit: Steppe  (2) <-> Boreal (4)
    #   South Shoal:    Highlands (3) <-> Boreal (4)
    def pick_anchor(cid: int, target_x: float, target_y: float) -> tuple[int, int]:
        tiles = continent_tiles[cid]
        return min(tiles, key=lambda p: (p[0] - target_x) ** 2 + (p[1] - target_y) ** 2)

    def carve_bridge(ax: int, ay: int, bx: int, by: int, bend_amp: float, thicken_prob: float) -> None:
        dist = max(1, int(math.ceil(math.hypot(bx - ax, by - ay))))
        steps = max(dist * 2, 4)
        # Unit normal to the bridge line for natural coastal meandering.
        ux = -(by - ay) / max(1e-6, math.hypot(bx - ax, by - ay))
        uy = (bx - ax) / max(1e-6, math.hypot(bx - ax, by - ay))
        prev_x, prev_y = ax, ay
        bend_dir = 1.0 if trng.random() < 0.5 else -1.0
        for i in range(steps + 1):
            t = i / steps
            wobble = bend_dir * bend_amp * math.sin(math.pi * t)
            px = int(round(ax + (bx - ax) * t + ux * wobble))
            py = int(round(ay + (by - ay) * t + uy * wobble))
            px = max(1, min(width - 2, px))
            py = max(1, min(height - 2, py))

            # Ensure 4-connectivity between consecutive bridge pixels so the
            # crossing is always genuinely traversable without diagonal gaps.
            cx_cur, cy_cur = prev_x, prev_y
            while cx_cur != px or cy_cur != py:
                if abs(px - cx_cur) >= abs(py - cy_cur):
                    cx_cur += 1 if px > cx_cur else -1
                else:
                    cy_cur += 1 if py > cy_cur else -1
                idx = cy_cur * width + cx_cur
                if region[idx] == REGION_WATER:
                    region[idx] = REGION_BRIDGE
                    # Occasional 1-tile shoal widening (average ~1.25 tiles wide).
                    if trng.random() < thicken_prob:
                        nx = cx_cur + (0 if abs(bx - ax) > abs(by - ay) else 1)
                        ny = cy_cur + (1 if abs(bx - ax) > abs(by - ay) else 0)
                        if 1 <= nx < width - 1 and 1 <= ny < height - 1:
                            nidx = ny * width + nx
                            if region[nidx] == REGION_WATER:
                                region[nidx] = REGION_BRIDGE
            prev_x, prev_y = px, py

    north_y = height * trng.uniform(0.22, 0.34)
    south_y = height * trng.uniform(0.66, 0.78)
    west_x = width * trng.uniform(0.18, 0.30)
    east_x = width * trng.uniform(0.70, 0.82)

    # North Strait (Verdant <-> Steppe)
    a1 = pick_anchor(REGION_VERDANT, mid_x, north_y)
    b1 = pick_anchor(REGION_STEPPE, mid_x, north_y)
    carve_bridge(a1[0], a1[1], b1[0], b1[1], bend_amp=max(0.8, height * 0.03), thicken_prob=0.22)

    # West Causeway (Verdant <-> Highlands)
    a2 = pick_anchor(REGION_VERDANT, west_x, mid_y)
    b2 = pick_anchor(REGION_HIGHLANDS, west_x, mid_y)
    carve_bridge(a2[0], a2[1], b2[0], b2[1], bend_amp=max(0.8, width * 0.02), thicken_prob=0.20)

    # East Reef Spit (Steppe <-> Boreal) — extra slender!
    a3 = pick_anchor(REGION_STEPPE, east_x, mid_y)
    b3 = pick_anchor(REGION_BOREAL, east_x, mid_y)
    carve_bridge(a3[0], a3[1], b3[0], b3[1], bend_amp=max(1.0, width * 0.025), thicken_prob=0.08)

    # South Shoal (Highlands <-> Boreal)
    a4 = pick_anchor(REGION_HIGHLANDS, mid_x, south_y)
    b4 = pick_anchor(REGION_BOREAL, mid_x, south_y)
    carve_bridge(a4[0], a4[1], b4[0], b4[1], bend_amp=max(0.8, height * 0.03), thicken_prob=0.18)

    # Now build distinct biome fertility patterns on each continent!
    # Each continent gets seeded internal oases/ridges appropriate to its biome.
    oases_by_cid: dict[int, list[tuple[float, float, float, float, float]]] = {}
    for cid in CONTINENT_IDS:
        x0, x1, y0, y1 = quadrant_bounds[cid]
        w_q = max(4.0, float(x1 - x0))
        h_q = max(4.0, float(y1 - y0))
        n_oases = 3 if cid in (REGION_HIGHLANDS, REGION_BOREAL) else 2
        lst: list[tuple[float, float, float, float, float]] = []
        for _ in range(n_oases):
            ox = trng.uniform(x0 + 0.18 * w_q, x1 - 0.18 * w_q)
            oy = trng.uniform(y0 + 0.18 * h_q, y1 - 0.18 * h_q)
            if cid == REGION_HIGHLANDS:
                # Patchy high-contrast oases surrounded by rocky crags
                rx = trng.uniform(0.14 * w_q, 0.24 * w_q)
                ry = trng.uniform(0.16 * h_q, 0.26 * h_q)
                strength = trng.uniform(0.85, 1.25)
            elif cid == REGION_VERDANT:
                # Broad lush basins
                rx = trng.uniform(0.28 * w_q, 0.44 * w_q)
                ry = trng.uniform(0.28 * h_q, 0.44 * h_q)
                strength = trng.uniform(0.85, 1.15)
            elif cid == REGION_STEPPE:
                # Sweeping prairie swells
                rx = trng.uniform(0.24 * w_q, 0.38 * w_q)
                ry = trng.uniform(0.22 * h_q, 0.36 * h_q)
                strength = trng.uniform(0.65, 0.98)
            else:
                # Boreal geothermal pockets
                rx = trng.uniform(0.16 * w_q, 0.28 * w_q)
                ry = trng.uniform(0.16 * h_q, 0.28 * h_q)
                strength = trng.uniform(0.75, 1.15)
            lst.append((ox, oy, rx, ry, strength))
        oases_by_cid[cid] = lst

    phase_x = trng.uniform(0.0, 2.0 * math.pi)
    phase_y = trng.uniform(0.0, 2.0 * math.pi)

    fertility = [0.0] * area
    caps = [0] * area

    for y in range(height):
        yn = 2.0 * math.pi * y / height
        row_off = y * width
        for x in range(width):
            idx = row_off + x
            reg = region[idx]
            if reg == REGION_WATER:
                continue
            if reg == REGION_BRIDGE:
                # Thin barren bridge: minimal scrub so crossing takes energy reserves
                wob = 0.03 * math.sin(0.6 * x + 0.5 * y + phase_x)
                fert = clamp(0.11 + wob, 0.08, 0.16)
                fertility[idx] = fert
                caps[idx] = max(3, min(6, int(round(3 + 16 * fert))))
                continue

            xn = 2.0 * math.pi * x / width
            wave = 0.12 * math.sin(xn * 4.0 + phase_x) * math.cos(yn * 3.0 + phase_y)
            val = 0.16 + wave
            for ox, oy, rx, ry, strength in oases_by_cid[reg]:
                d2 = ((x - ox) / rx) ** 2 + ((y - oy) / ry) ** 2
                val += strength * math.exp(-0.5 * d2)

            # Shape fertility per biome without hard caps on any guild.
            if reg == REGION_VERDANT:
                fert = clamp(0.28 + 0.62 * clamp(val / 1.35), 0.22, 1.0)
                cap = max(10, min(MAX_FOOD, int(round(10 + (MAX_FOOD - 10) * fert))))
            elif reg == REGION_STEPPE:
                fert = clamp(0.14 + 0.58 * clamp(val / 1.30), 0.12, 0.84)
                cap = max(6, min(MAX_FOOD, int(round(6 + (MAX_FOOD - 9) * fert))))
            elif reg == REGION_HIGHLANDS:
                norm = clamp(val / 1.45)
                fert = clamp(0.08 + 0.86 * (norm ** 1.55), 0.08, 0.96)
                cap = max(4, min(MAX_FOOD, int(round(4 + (MAX_FOOD - 5) * fert))))
            else:  # REGION_BOREAL
                norm = clamp(val / 1.40)
                fert = clamp(0.10 + 0.78 * (norm ** 1.35), 0.10, 0.92)
                cap = max(5, min(MAX_FOOD, int(round(5 + (MAX_FOOD - 6) * fert))))

            fertility[idx] = fert
            caps[idx] = cap

    return region, fertility, caps


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------

@dataclass
class Creature:
    id: int
    x: int
    y: int
    dx: int
    dy: int
    energy: float
    age: int
    gen: int
    clade_id: str
    genome: dict[str, float]
    offspring: int = 0
    kills: int = 0
    continent: int = 0
    alive: bool = True

    @property
    def guild(self) -> str:
        return classify_guild(self.genome)

    @property
    def max_energy(self) -> float:
        # Larger bodies and carnivorous builds carry proportionally higher fat/glycogen reserves.
        return 46.0 + 82.0 * self.genome["size"] + 10.0 * self.genome["diet"]

    @property
    def max_age(self) -> int:
        return int(215 + 195 * self.genome["size"])

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "id": self.id,
            "x": self.x,
            "y": self.y,
            "dx": self.dx,
            "dy": self.dy,
            "energy": self.energy,
            "age": self.age,
            "gen": self.gen,
            "clade_id": self.clade_id,
            "genome": {k: self.genome[k] for k in GENES},
            "offspring": self.offspring,
            "kills": self.kills,
        }
        if self.continent:
            d["continent"] = self.continent
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Creature":
        return cls(
            id=int(data["id"]),
            x=int(data["x"]),
            y=int(data["y"]),
            dx=int(data["dx"]),
            dy=int(data["dy"]),
            energy=float(data["energy"]),
            age=int(data["age"]),
            gen=int(data["gen"]),
            clade_id=str(data["clade_id"]),
            genome={k: float(data["genome"][k]) for k in GENES},
            offspring=int(data.get("offspring", 0)),
            kills=int(data.get("kills", 0)),
            continent=int(data.get("continent", 0)),
            alive=True,
        )


@dataclass
class CladeRecord:
    clade_id: str
    parent_id: str | None
    origin_tick: int
    founder_genome: dict[str, float]
    guild: str
    peak_pop: int = 1
    extinct_tick: int | None = None
    home_continent: int = 0
    visited_continents: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "clade_id": self.clade_id,
            "parent_id": self.parent_id,
            "origin_tick": self.origin_tick,
            "founder_genome": {k: self.founder_genome[k] for k in GENES},
            "guild": self.guild,
            "peak_pop": self.peak_pop,
            "extinct_tick": self.extinct_tick,
        }
        if self.home_continent:
            d["home_continent"] = self.home_continent
        if self.visited_continents:
            d["visited_continents"] = list(self.visited_continents)
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CladeRecord":
        return cls(
            clade_id=str(data["clade_id"]),
            parent_id=data.get("parent_id"),
            origin_tick=int(data["origin_tick"]),
            founder_genome={k: float(data["founder_genome"][k]) for k in GENES},
            guild=str(data["guild"]),
            peak_pop=int(data.get("peak_pop", 1)),
            extinct_tick=data.get("extinct_tick"),
            home_continent=int(data.get("home_continent", 0)),
            visited_continents=[int(c) for c in data.get("visited_continents", [])],
        )


@dataclass
class EpochReport:
    start_tick: int
    end_tick: int
    start_pop: int
    end_pop: int
    min_pop: int
    max_pop: int
    start_traits: dict[str, float]
    end_traits: dict[str, float]
    start_guilds: dict[str, int]
    end_guilds: dict[str, int]
    births: int = 0
    starvations: int = 0
    senescence: int = 0
    predation_kills: int = 0
    scavenge_meals: int = 0
    crossings: int = 0
    migrations: list[dict[str, Any]] = field(default_factory=list)
    speciations: list[dict[str, Any]] = field(default_factory=list)
    extinctions: list[dict[str, Any]] = field(default_factory=list)
    reseeds: list[int] = field(default_factory=list)


# ---------------------------------------------------------------------------
# World Simulation Engine
# ---------------------------------------------------------------------------

class TerrariumWorld:
    """Self-contained artificial life world (archipelago or toroid) with lossless JSON."""

    def __init__(
        self,
        name: str,
        seed: int,
        width: int = TOROID_WIDTH,
        height: int = TOROID_HEIGHT,
        max_pop: int = TOROID_MAX_POP,
        topology: str = "toroid",
    ) -> None:
        if topology not in TOPOLOGIES:
            raise ValueError(f"Unsupported topology: {topology!r} (expected one of {TOPOLOGIES})")
        if topology == "archipelago":
            if width < 24 or height < 12:
                raise ValueError("Archipelago dimensions must be at least 24x12")
        else:
            if width < 8 or height < 8:
                raise ValueError("World dimensions must be at least 8x8")

        self.name = name
        self.seed = seed
        self.width = width
        self.height = height
        self.max_pop = max_pop
        self.topology = topology
        self.tick = 0
        self.epoch = 0
        self.next_creature_id = 1
        self.next_clade_num = 1
        self.total_crossings = 0
        self.rng = random.Random(seed)

        if topology == "archipelago":
            self.region, self.fertility, self.food_caps = build_archipelago_map(width, height, seed)
            self.land_indices = [i for i, r in enumerate(self.region) if r != REGION_WATER]
            self.continent_indices: dict[int, list[int]] = {
                cid: [i for i, r in enumerate(self.region) if r == cid]
                for cid in CONTINENT_IDS
            }
        else:
            self.region = bytearray([REGION_VERDANT] * (width * height))
            self.fertility, self.food_caps = build_fertility_map(width, height, seed)
            self.land_indices = list(range(width * height))
            self.continent_indices = {}

        self.food = bytearray(width * height)
        self.carrion: dict[int, float] = {}
        self.creatures: list[Creature] = []
        self.clades: dict[str, CladeRecord] = {}
        self.history: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.spore_bank: list[dict[str, float]] = []

    @classmethod
    def create(
        cls,
        name: str = "Genesis",
        seed: int | None = None,
        width: int | None = None,
        height: int | None = None,
        init_pop: int | None = None,
        max_pop: int | None = None,
        topology: str = "toroid",
    ) -> "TerrariumWorld":
        if topology not in TOPOLOGIES:
            raise ValueError(f"Unsupported topology: {topology!r}")

        if topology == "archipelago":
            w = ARCHIPELAGO_WIDTH if width is None else width
            h = ARCHIPELAGO_HEIGHT if height is None else height
            pop0 = ARCHIPELAGO_INIT_POP if init_pop is None else init_pop
            cap_pop = ARCHIPELAGO_MAX_POP if max_pop is None else max_pop
        else:
            w = TOROID_WIDTH if width is None else width
            h = TOROID_HEIGHT if height is None else height
            pop0 = TOROID_INIT_POP if init_pop is None else init_pop
            cap_pop = TOROID_MAX_POP if max_pop is None else max_pop

        actual_seed = seed if seed is not None else random.SystemRandom().randint(1, 2**31 - 1)
        world = cls(name=name, seed=actual_seed, width=w, height=h, max_pop=cap_pop, topology=topology)

        # Seed initial lushness proportional to land terrain caps (~75% full).
        for idx in world.land_indices:
            cap = world.food_caps[idx]
            world.food[idx] = max(1, min(cap, int(round(cap * world.rng.uniform(0.55, 0.90)))))

        # Seed balanced founding archetypes so every trophic niche has raw genetic variance.
        archetypes = [
            # Grazer
            (0.32, {"speed": 0.30, "sense": 0.44, "diet": 0.12, "size": 0.48, "repro": 0.44, "explore": 0.28, "social": 0.66, "mut_rate": 0.34}),
            # Nomad
            (0.26, {"speed": 0.72, "sense": 0.56, "diet": 0.16, "size": 0.34, "repro": 0.42, "explore": 0.66, "social": 0.42, "mut_rate": 0.36}),
            # Omnivore
            (0.24, {"speed": 0.50, "sense": 0.58, "diet": 0.50, "size": 0.52, "repro": 0.48, "explore": 0.52, "social": 0.48, "mut_rate": 0.38}),
            # Hunter
            (0.18, {"speed": 0.68, "sense": 0.72, "diet": 0.78, "size": 0.64, "repro": 0.54, "explore": 0.54, "social": 0.30, "mut_rate": 0.34}),
        ]

        if topology == "archipelago":
            # Give every continent its own independent founding clades covering all 4 niches!
            clades_per_continent: dict[int, list[str]] = {cid: [] for cid in CONTINENT_IDS}
            for cid in CONTINENT_IDS:
                for _, tmpl in archetypes:
                    genome = {k: clamp(tmpl[k] + world.rng.gauss(0.0, 0.06)) for k in GENES}
                    clade = world._register_clade(genome, parent_id=None, continent=cid)
                    clades_per_continent[cid].append(clade.clade_id)

            for i in range(pop0):
                cont = CONTINENT_IDS[i % len(CONTINENT_IDS)]
                cids = clades_per_continent[cont]
                # Cycle across archetypes weighted gently toward herbivores + omnivores
                arch_order = (0, 1, 2, 0, 3, 2, 1, 0)
                clade_id = cids[arch_order[(i // len(CONTINENT_IDS)) % len(arch_order)]]
                base = world.clades[clade_id].founder_genome
                genome = {k: clamp(base[k] + world.rng.gauss(0.0, 0.05)) for k in GENES}
                bx, by = world._sample_fertile_spot(continent=cont)
                dx, dy = world.rng.choice(MOORE_DIRS)
                world.creatures.append(
                    Creature(
                        id=world._alloc_creature_id(),
                        x=bx,
                        y=by,
                        dx=dx,
                        dy=dy,
                        energy=40.0 + 38.0 * genome["size"],
                        age=world.rng.randint(0, 20),
                        gen=1,
                        clade_id=clade_id,
                        genome=genome,
                        continent=cont,
                    )
                )
        else:
            founding_clades = max(4, min(10, pop0 // 5))
            clade_ids: list[str] = []
            for idx in range(founding_clades):
                if idx < len(archetypes):
                    tmpl = archetypes[idx][1]
                else:
                    r = world.rng.random()
                    acc = 0.0
                    tmpl = archetypes[0][1]
                    for w_a, t in archetypes:
                        acc += w_a
                        if r <= acc:
                            tmpl = t
                            break
                genome = {k: clamp(tmpl[k] + world.rng.gauss(0.0, 0.07)) for k in GENES}
                clade = world._register_clade(genome, parent_id=None, continent=0)
                clade_ids.append(clade.clade_id)

            for i in range(pop0):
                cid = clade_ids[i % len(clade_ids)]
                base = world.clades[cid].founder_genome
                genome = {k: clamp(base[k] + world.rng.gauss(0.0, 0.05)) for k in GENES}
                bx, by = world._sample_fertile_spot()
                dx, dy = world.rng.choice(MOORE_DIRS)
                world.creatures.append(
                    Creature(
                        id=world._alloc_creature_id(),
                        x=bx,
                        y=by,
                        dx=dx,
                        dy=dy,
                        energy=40.0 + 38.0 * genome["size"],
                        age=world.rng.randint(0, 20),
                        gen=1,
                        clade_id=cid,
                        genome=genome,
                        continent=0,
                    )
                )

        world._refresh_clade_stats()
        world._record_history_snapshot()
        return world

    def _alloc_creature_id(self) -> int:
        cid = self.next_creature_id
        self.next_creature_id += 1
        return cid

    def _register_clade(
        self,
        genome: dict[str, float],
        parent_id: str | None,
        continent: int = 0,
    ) -> CladeRecord:
        root = CLADE_ROOTS[(self.next_clade_num - 1) % len(CLADE_ROOTS)]
        clade_id = f"{root}-{self.next_clade_num}"
        self.next_clade_num += 1
        visited = [continent] if continent in CONTINENT_IDS else []
        rec = CladeRecord(
            clade_id=clade_id,
            parent_id=parent_id,
            origin_tick=self.tick,
            founder_genome={k: genome[k] for k in GENES},
            guild=classify_guild(genome),
            peak_pop=1,
            extinct_tick=None,
            home_continent=continent,
            visited_continents=visited,
        )
        self.clades[clade_id] = rec
        return rec

    def _is_walkable(self, x: int, y: int) -> bool:
        if self.topology == "toroid":
            return True
        if x < 0 or x >= self.width or y < 0 or y >= self.height:
            return False
        return self.region[y * self.width + x] != REGION_WATER

    def _step_coord(self, x: int, y: int, dx: int, dy: int) -> tuple[int, int] | None:
        if self.topology == "toroid":
            return (x + dx) % self.width, (y + dy) % self.height
        nx = x + dx
        ny = y + dy
        if 0 <= nx < self.width and 0 <= ny < self.height:
            if self.region[ny * self.width + nx] != REGION_WATER:
                return nx, ny
        return None

    def _biome_at(self, idx: int) -> dict[str, Any]:
        if self.topology == "toroid":
            return TOROID_BIOME
        return BIOME_PROFILES[self.region[idx]]

    def _sample_fertile_spot(self, continent: int | None = None) -> tuple[int, int]:
        """Pick the most fertile of 4 random walkable land coordinates."""
        if continent is not None and continent in self.continent_indices and self.continent_indices[continent]:
            pool = self.continent_indices[continent]
        else:
            pool = self.land_indices
        n = len(pool)
        best_idx = pool[self.rng.randrange(n)]
        best_f = self.fertility[best_idx]
        for _ in range(3):
            cand = pool[self.rng.randrange(n)]
            f = self.fertility[cand]
            if f > best_f:
                best_idx, best_f = cand, f
        return best_idx % self.width, best_idx // self.width

    # ------------------------------------------------------------------
    # Ecological & Diversity Metrics
    # ------------------------------------------------------------------

    def guild_counts(self) -> dict[str, int]:
        counts = {g: 0 for g in GUILD_PRIORITY}
        for c in self.creatures:
            if c.alive:
                counts[c.guild] += 1
        return counts

    def guild_diversity(self) -> float:
        """Shannon diversity H' across the 4 ecological guilds (0.0 .. 2.0 bits)."""
        gc = self.guild_counts()
        return shannon_entropy(list(gc.values()))

    def clade_diversity(self) -> float:
        """Shannon entropy H' across living clades (bits)."""
        counts = Counter(c.clade_id for c in self.creatures if c.alive)
        return shannon_entropy(list(counts.values()))

    def continent_stats(self) -> dict[int, dict[str, Any]]:
        """Per-continent population, guild counts, mean traits, and top clade."""
        if self.topology != "archipelago":
            return {}
        buckets: dict[int, list[Creature]] = {cid: [] for cid in CONTINENT_IDS}
        on_bridge = 0
        for c in self.creatures:
            if not c.alive:
                continue
            reg = self.region[c.y * self.width + c.x]
            if reg in buckets:
                buckets[reg].append(c)
            else:
                on_bridge += 1
                # Attribute bridge travelers to their last continent if known
                if c.continent in buckets:
                    buckets[c.continent].append(c)

        out: dict[int, dict[str, Any]] = {}
        for cid in CONTINENT_IDS:
            members = buckets[cid]
            gc = {g: 0 for g in GUILD_PRIORITY}
            for m in members:
                gc[m.guild] += 1
            n = len(members)
            if n > 0:
                traits = {k: sum(m.genome[k] for m in members) / n for k in GENES}
                clade_cnts = Counter(m.clade_id for m in members)
                top_clade, top_n = clade_cnts.most_common(1)[0]
                h_g = shannon_entropy(list(gc.values()))
            else:
                traits = {k: 0.0 for k in GENES}
                top_clade, top_n, h_g = "-", 0, 0.0
            out[cid] = {
                "name": BIOME_PROFILES[cid]["name"],
                "short": BIOME_PROFILES[cid]["short"],
                "pop": n,
                "guilds": gc,
                "traits": traits,
                "top_clade": top_clade,
                "top_clade_pop": top_n,
                "h_guild": h_g,
            }
        return out

    def continental_beta_diversity(self) -> float:
        """Mean pairwise Euclidean genome divergence between populated continents."""
        if self.topology != "archipelago":
            return 0.0
        stats = self.continent_stats()
        active = [s["traits"] for s in stats.values() if s["pop"] >= 3]
        if len(active) < 2:
            return 0.0
        dists: list[float] = []
        for i in range(len(active)):
            for j in range(i + 1, len(active)):
                dists.append(genome_distance(active[i], active[j]))
        return sum(dists) / len(dists)

    def mean_traits(self) -> dict[str, float]:
        if not self.creatures:
            return {k: 0.0 for k in GENES}
        n = len(self.creatures)
        return {k: sum(c.genome[k] for c in self.creatures) / n for k in GENES}

    def mean_flora(self) -> float:
        if not self.land_indices:
            return 0.0
        food = self.food
        return sum(food[i] for i in self.land_indices) / len(self.land_indices)

    def living_clades(self) -> list[tuple[str, int, CladeRecord]]:
        counts = Counter(c.clade_id for c in self.creatures if c.alive)
        items = [(cid, cnt, self.clades[cid]) for cid, cnt in counts.items() if cid in self.clades]
        items.sort(key=lambda item: (-item[1], item[0]))
        return items

    def max_generation(self) -> int:
        return max((c.gen for c in self.creatures), default=0)

    def _record_history_snapshot(self) -> None:
        guilds = self.guild_counts()
        traits = self.mean_traits()
        h_g = shannon_entropy(list(guilds.values()))
        snap: dict[str, Any] = {
            "t": self.tick,
            "pop": len(self.creatures),
            "grazer": guilds["grazer"],
            "nomad": guilds["nomad"],
            "omnivore": guilds["omnivore"],
            "hunter": guilds["hunter"],
            "flora": round(self.mean_flora(), 2),
            "diet": round(traits["diet"], 3),
            "speed": round(traits["speed"], 3),
            "size": round(traits["size"], 3),
            "h_guild": round(h_g, 3),
        }
        if self.topology == "archipelago":
            c_counts = {cid: 0 for cid in CONTINENT_IDS}
            for c in self.creatures:
                if not c.alive:
                    continue
                reg = self.region[c.y * self.width + c.x]
                if reg in c_counts:
                    c_counts[reg] += 1
                elif c.continent in c_counts:
                    c_counts[c.continent] += 1
            snap["c1"] = c_counts[REGION_VERDANT]
            snap["c2"] = c_counts[REGION_STEPPE]
            snap["c3"] = c_counts[REGION_HIGHLANDS]
            snap["c4"] = c_counts[REGION_BOREAL]
            snap["crossings"] = self.total_crossings

        if self.history and self.history[-1]["t"] == self.tick:
            self.history[-1] = snap
        else:
            self.history.append(snap)
            if len(self.history) > HISTORY_LIMIT:
                self.history = self.history[-HISTORY_LIMIT:]

    def _refresh_clade_stats(self, report: EpochReport | None = None) -> None:
        counts = Counter(c.clade_id for c in self.creatures if c.alive)
        for cid, cnt in counts.items():
            rec = self.clades.get(cid)
            if rec is not None:
                if cnt > rec.peak_pop:
                    rec.peak_pop = cnt
                rec.extinct_tick = None
        for cid, rec in self.clades.items():
            if counts.get(cid, 0) == 0 and rec.extinct_tick is None:
                rec.extinct_tick = self.tick
                if rec.peak_pop >= 4:
                    evt = {
                        "type": "extinction",
                        "tick": self.tick,
                        "clade": cid,
                        "guild": rec.guild,
                        "peak_pop": rec.peak_pop,
                    }
                    self._log_event(evt)
                    if report is not None:
                        report.extinctions.append(evt)
        # Keep clade registry lean over long runs while preserving living clades,
        # notable extinct clades, and all referenced ancestors.
        if len(self.clades) > 260:
            referenced_parents = {
                rec.parent_id for rec in self.clades.values() if rec.parent_id is not None
            }
            to_drop = [
                cid for cid, rec in self.clades.items()
                if rec.extinct_tick is not None
                and rec.peak_pop < 4
                and cid not in referenced_parents
            ]
            for cid in to_drop:
                del self.clades[cid]

    def _log_event(self, event: dict[str, Any]) -> None:
        self.events.append(event)
        if len(self.events) > 160:
            self.events = self.events[-160:]

    # ------------------------------------------------------------------
    # Single-Tick Simulation Step
    # ------------------------------------------------------------------

    def _regrow_flora(self) -> None:
        food = self.food
        fertility = self.fertility
        caps = self.food_caps
        w = self.width
        h = self.height
        rng = self.rng
        land = self.land_indices
        n_land = len(land)
        if n_land == 0:
            return

        samples = max(18, int(n_land * 0.056))
        if self.topology == "toroid":
            _, richness, lat_bias = season_info(
                self.tick,
                phase_offset=TOROID_BIOME["season_phase"],
                amp=TOROID_BIOME["season_amp"],
                lat_amp=TOROID_BIOME["lat_amp"],
            )
            for _ in range(samples):
                idx = rng.randrange(n_land)
                cur = food[idx]
                cap = caps[idx]
                if cur >= cap:
                    continue
                y = idx // w
                lat = 1.0 - 2.0 * (y / max(1, h - 1))
                fert = fertility[idx]
                prob = fert * richness * (1.0 + lat_bias * lat)
                if rng.random() < prob:
                    step_grow = 2 if fert >= 0.58 else 1
                    food[idx] = min(cap, cur + step_grow)
        else:
            # Precompute per-biome seasonal multipliers once per tick.
            season_by_reg: dict[int, tuple[float, float]] = {}
            for reg_id in (REGION_VERDANT, REGION_STEPPE, REGION_HIGHLANDS, REGION_BOREAL, REGION_BRIDGE):
                prof = BIOME_PROFILES[reg_id]
                _, r_mult, l_bias = season_info(
                    self.tick,
                    phase_offset=prof["season_phase"],
                    amp=prof["season_amp"],
                    lat_amp=prof["lat_amp"],
                )
                season_by_reg[reg_id] = (prof["richness"] * r_mult, l_bias)

            region = self.region
            inv_h = 1.0 / max(1, h - 1)
            for _ in range(samples):
                idx = land[rng.randrange(n_land)]
                cur = food[idx]
                cap = caps[idx]
                if cur >= cap:
                    continue
                reg = region[idx]
                rich_mult, lat_bias = season_by_reg[reg]
                y = idx // w
                lat = 1.0 - 2.0 * (y * inv_h)
                fert = fertility[idx]
                prob = fert * rich_mult * (1.0 + lat_bias * lat)
                if rng.random() < prob:
                    step_grow = 2 if (fert >= 0.55 and reg != REGION_BRIDGE) else 1
                    food[idx] = min(cap, cur + step_grow)

    def _decay_carrion(self) -> None:
        if not self.carrion:
            return
        to_delete: list[int] = []
        food = self.food
        caps = self.food_caps
        region = self.region
        is_arch = self.topology == "archipelago"
        for idx, amount in list(self.carrion.items()):
            prof = BIOME_PROFILES[region[idx]] if is_arch else TOROID_BIOME
            decay = max(0.35, amount * prof["carrion_decay"])
            rem = amount - decay
            if rem <= 0.6:
                to_delete.append(idx)
                # Final decomposition returns nutrients to soil flora
                if food[idx] < caps[idx]:
                    food[idx] = min(caps[idx], food[idx] + 1)
            else:
                self.carrion[idx] = rem
        for idx in to_delete:
            del self.carrion[idx]

    def _deposit_carrion(self, x: int, y: int, energy_amount: float) -> None:
        idx = y * self.width + x
        cur = self.carrion.get(idx, 0.0)
        self.carrion[idx] = min(45.0, cur + energy_amount)

    def _build_spatial_buckets(
        self,
    ) -> tuple[
        dict[tuple[int, int], list[Creature]],
        Counter[tuple[int, int]],
        dict[tuple[int, int], list[int]],
    ]:
        buckets: dict[tuple[int, int], list[Creature]] = {}
        tile_counts: Counter[tuple[int, int]] = Counter()
        for c in self.creatures:
            if not c.alive:
                continue
            key = (c.x // BUCKET_SIZE, c.y // BUCKET_SIZE)
            buckets.setdefault(key, []).append(c)
            tile_counts[(c.x, c.y)] += 1

        carrion_buckets: dict[tuple[int, int], list[int]] = {}
        if self.carrion:
            w = self.width
            for idx in self.carrion:
                key = ((idx % w) // BUCKET_SIZE, (idx // w) // BUCKET_SIZE)
                carrion_buckets.setdefault(key, []).append(idx)
        return buckets, tile_counts, carrion_buckets

    def _delta(self, ax: int, ay: int, bx: int, by: int) -> tuple[int, int]:
        dx = bx - ax
        dy = by - ay
        if self.topology == "toroid":
            if dx > self.width // 2:
                dx -= self.width
            elif dx < -(self.width // 2):
                dx += self.width
            if dy > self.height // 2:
                dy -= self.height
            elif dy < -(self.height // 2):
                dy += self.height
        return dx, dy

    def _nearby_creatures(
        self,
        creature: Creature,
        radius: int,
        buckets: dict[tuple[int, int], list[Creature]],
    ) -> list[tuple[Creature, int, int, int]]:
        """Return (other, dx, dy, dist_chebyshev) for creatures within `radius`."""
        bx_count = max(1, (self.width + BUCKET_SIZE - 1) // BUCKET_SIZE)
        by_count = max(1, (self.height + BUCKET_SIZE - 1) // BUCKET_SIZE)
        cbx = creature.x // BUCKET_SIZE
        cby = creature.y // BUCKET_SIZE
        span = (radius + BUCKET_SIZE - 1) // BUCKET_SIZE
        is_toroid = self.topology == "toroid"
        visited_keys: set[tuple[int, int]] = set()
        found: list[tuple[Creature, int, int, int]] = []

        for ox in range(-span, span + 1):
            nbx = (cbx + ox) % bx_count if is_toroid else (cbx + ox)
            if not is_toroid and (nbx < 0 or nbx >= bx_count):
                continue
            for oy in range(-span, span + 1):
                nby = (cby + oy) % by_count if is_toroid else (cby + oy)
                if not is_toroid and (nby < 0 or nby >= by_count):
                    continue
                key = (nbx, nby)
                if key in visited_keys:
                    continue
                visited_keys.add(key)
                for other in buckets.get(key, ()):
                    if not other.alive or other.id == creature.id:
                        continue
                    dx, dy = self._delta(creature.x, creature.y, other.x, other.y)
                    dist = max(abs(dx), abs(dy))
                    if dist <= radius:
                        found.append((other, dx, dy, dist))
        return found

    def _nearest_carrion_vec(
        self,
        creature: Creature,
        radius: int,
        carrion_buckets: dict[tuple[int, int], list[int]],
    ) -> tuple[float, float] | None:
        if not carrion_buckets:
            return None
        bx_count = max(1, (self.width + BUCKET_SIZE - 1) // BUCKET_SIZE)
        by_count = max(1, (self.height + BUCKET_SIZE - 1) // BUCKET_SIZE)
        cbx = creature.x // BUCKET_SIZE
        cby = creature.y // BUCKET_SIZE
        span = (radius + BUCKET_SIZE - 1) // BUCKET_SIZE
        is_toroid = self.topology == "toroid"
        w = self.width
        best_score = 0.0
        best_vec: tuple[float, float] | None = None
        visited_keys: set[tuple[int, int]] = set()
        for ox in range(-span, span + 1):
            nbx = (cbx + ox) % bx_count if is_toroid else (cbx + ox)
            if not is_toroid and (nbx < 0 or nbx >= bx_count):
                continue
            for oy in range(-span, span + 1):
                nby = (cby + oy) % by_count if is_toroid else (cby + oy)
                if not is_toroid and (nby < 0 or nby >= by_count):
                    continue
                key = (nbx, nby)
                if key in visited_keys:
                    continue
                visited_keys.add(key)
                for idx in carrion_buckets.get(key, ()):
                    amount = self.carrion.get(idx, 0.0)
                    if amount <= 0.0:
                        continue
                    dx, dy = self._delta(creature.x, creature.y, idx % w, idx // w)
                    dist = max(abs(dx), abs(dy))
                    if 0 < dist <= radius:
                        score = amount / dist
                        if score > best_score:
                            best_score = score
                            inv = 1.0 / dist
                            best_vec = (dx * inv, dy * inv)
        return best_vec

    def _choose_direction(
        self,
        creature: Creature,
        nearby: list[tuple[Creature, int, int, int]],
        radius: int,
        carrion_buckets: dict[tuple[int, int], list[int]],
    ) -> tuple[int, int]:
        g = creature.genome
        diet = g["diet"]
        plant_w = ((1.0 - diet) ** 1.30) if diet <= 0.65 else 0.0
        hunt_w = diet ** 1.35
        scav_w = math.exp(-((diet - 0.56) / 0.28) ** 2) if diet >= 0.24 else 0.0
        soc_pref = (g["social"] - 0.5) * 2.0  # -1 solitary .. +1 herding

        w = self.width
        h = self.height
        cx, cy = creature.x, creature.y
        food = self.food
        is_arch = self.topology == "archipelago"
        region = self.region

        # Stay put when sitting on rich browse (for herbivores) or fresh carrion (for scavengers)
        # if no immediate predator is closing in.
        here_idx = cy * w + cx
        here_food = food[here_idx]
        here_carrion = self.carrion.get(here_idx, 0.0)

        vx = 0.0
        vy = 0.0

        # 1. Flora gradient sensing (check immediate walkable ring + sense-radius ring).
        if plant_w > 0.14:
            # Slow grazers appreciate staying on rich patches; nomads wander more readily.
            stay_bias = 1.18 + 0.45 * (1.0 - g["speed"])
            best_score = here_food * stay_bias
            best_dx, best_dy = 0, 0
            for ddx, ddy in MOORE_DIRS:
                nxt = self._step_coord(cx, cy, ddx, ddy)
                if nxt is None:
                    continue
                nx, ny = nxt
                score = float(food[ny * w + nx])
                if radius >= 2:
                    fx = cx + ddx * radius
                    fy = cy + ddy * radius
                    if is_arch:
                        if 0 <= fx < w and 0 <= fy < h and region[fy * w + fx] != REGION_WATER:
                            score += 0.55 * food[fy * w + fx]
                    else:
                        score += 0.55 * food[(fy % h) * w + (fx % w)]
                if score > best_score:
                    best_score = score
                    best_dx, best_dy = ddx, ddy
            if best_dx or best_dy:
                vx += best_dx * 1.40 * plant_w
                vy += best_dy * 1.40 * plant_w

        # 2. Carrion scent tracking for scavengers / omnivores / hungry hunters.
        if scav_w > 0.25 and here_carrion < 3.0 and creature.energy < creature.max_energy * 0.88:
            cvec = self._nearest_carrion_vec(creature, radius, carrion_buckets)
            if cvec is not None:
                vx += cvec[0] * 2.1 * scav_w
                vy += cvec[1] * 2.1 * scav_w

        # 3. Sociality, threat avoidance, and prey pursuit.
        nearest_prey_dist = 999
        prey_vec = (0.0, 0.0)
        threat_near = False
        for other, dx, dy, dist in nearby:
            inv = 1.0 / max(1.0, float(dist))
            # Evade larger/stronger predators from other clades.
            if (
                other.genome["diet"] > 0.54
                and other.clade_id != creature.clade_id
                and other.genome["size"] + 0.20 >= g["size"]
                and diet < 0.72
            ):
                vx -= dx * inv * 2.5
                vy -= dy * inv * 2.5
                threat_near = True
                continue

            # Chase valid prey if carnivorous/omnivorous and hungry.
            if (
                hunt_w > 0.20
                and creature.energy < creature.max_energy * 0.86
                and other.clade_id != creature.clade_id
                and other.genome["size"] <= g["size"] + 0.24
                and (other.genome["diet"] < 0.65 or g["size"] > other.genome["size"] + 0.10)
            ):
                if diet <= 0.62:
                    # Omnivores chase weakened or smaller targets
                    if not (other.energy < other.max_energy * 0.58 or other.genome["size"] < g["size"] - 0.10):
                        continue
                if dist < nearest_prey_dist:
                    nearest_prey_dist = dist
                    prey_vec = (dx * inv, dy * inv)

            # Kin/same-guild herding or territoriality.
            if other.clade_id == creature.clade_id or other.guild == creature.guild:
                vx += dx * inv * 0.42 * soc_pref
                vy += dy * inv * 0.42 * soc_pref

        if nearest_prey_dist < 999:
            vx += prey_vec[0] * 2.75 * hunt_w
            vy += prey_vec[1] * 2.75 * hunt_w

        # If sitting on a strong resource (or satiated carnivore) with no threat, prefer resting/feeding!
        if not threat_near and nearest_prey_dist == 999:
            if scav_w > 0.35 and here_carrion >= 3.0 and creature.energy < creature.max_energy * 0.90:
                return 0, 0
            if plant_w > 0.30 and here_food >= 10 and g["speed"] < 0.55 and self.rng.random() < (0.65 - 0.6 * g["explore"]):
                return 0, 0
            if diet > 0.62 and creature.energy > creature.max_energy * 0.82 and self.rng.random() < 0.72:
                return 0, 0

        # 4. Exploration momentum + stochastic wander.
        explore = g["explore"]
        vx += creature.dx * (0.45 + 0.85 * explore)
        vy += creature.dy * (0.45 + 0.85 * explore)
        jitter = 0.25 + 1.15 * explore
        vx += self.rng.uniform(-jitter, jitter)
        vy += self.rng.uniform(-jitter, jitter)

        if abs(vx) < 0.18 and abs(vy) < 0.18:
            return 0, 0
        dx_out = 1 if vx > 0.18 else (-1 if vx < -0.18 else 0)
        dy_out = 1 if vy > 0.18 else (-1 if vy < -0.18 else 0)

        # In archipelago mode, if desired heading steps into ocean, pick the
        # closest walkable angular neighbor (prevents bonking into coastlines).
        if is_arch and self._step_coord(cx, cy, dx_out, dy_out) is None:
            best_alt = (0, 0)
            best_dot = -1e9
            for adx, ady in MOORE_DIRS:
                if self._step_coord(cx, cy, adx, ady) is None:
                    continue
                dot = (adx * vx + ady * vy) / math.hypot(adx, ady)
                if dot > best_dot:
                    best_dot = dot
                    best_alt = (adx, ady)
            return best_alt
        return dx_out, dy_out

    def _recycle_biomass(self, x: int, y: int, amount: int) -> None:
        idx = y * self.width + x
        cap = max(self.food_caps[idx], min(MAX_FOOD, self.food[idx] + amount))
        self.food[idx] = min(cap, self.food[idx] + amount)

    def _mutate_genome(self, parent: dict[str, float]) -> dict[str, float]:
        rate = 0.20 + 0.55 * parent["mut_rate"]
        sigma = 0.026 + 0.095 * parent["mut_rate"]
        child: dict[str, float] = {}
        for k in GENES:
            v = parent[k]
            if self.rng.random() < rate:
                v = clamp(v + self.rng.gauss(0.0, sigma))
            child[k] = v
        return child

    def _reseed_spores(self, report: EpochReport | None = None) -> None:
        """Recover from total extinction using dormant spores so long runs live on."""
        for idx in self.land_indices:
            cap = self.food_caps[idx]
            if self.food[idx] < cap // 2:
                self.food[idx] = max(self.food[idx], int(cap * 0.65))

        spores_to_spawn = min(28, max(12, self.max_pop // 16))
        templates = list(self.spore_bank)
        if not templates:
            templates = [
                {"speed": 0.34, "sense": 0.46, "diet": 0.14, "size": 0.46, "repro": 0.46, "explore": 0.36, "social": 0.58, "mut_rate": 0.40},
                {"speed": 0.68, "sense": 0.56, "diet": 0.20, "size": 0.36, "repro": 0.44, "explore": 0.62, "social": 0.45, "mut_rate": 0.42},
                {"speed": 0.52, "sense": 0.60, "diet": 0.50, "size": 0.52, "repro": 0.50, "explore": 0.50, "social": 0.45, "mut_rate": 0.42},
            ]

        for i in range(spores_to_spawn):
            base = templates[i % len(templates)]
            genome = {k: clamp(base[k] + self.rng.gauss(0.0, 0.10)) for k in GENES}
            genome["diet"] = min(genome["diet"], 0.52)
            cont = CONTINENT_IDS[i % len(CONTINENT_IDS)] if self.topology == "archipelago" else 0
            clade = self._register_clade(genome, parent_id=None, continent=cont)
            x, y = self._sample_fertile_spot(continent=cont if cont else None)
            dx, dy = self.rng.choice(MOORE_DIRS)
            self.creatures.append(
                Creature(
                    id=self._alloc_creature_id(),
                    x=x,
                    y=y,
                    dx=dx,
                    dy=dy,
                    energy=40.0 + 30.0 * genome["size"],
                    age=0,
                    gen=1,
                    clade_id=clade.clade_id,
                    genome=genome,
                    continent=cont,
                )
            )
        evt = {"type": "reseed", "tick": self.tick, "count": spores_to_spawn}
        self._log_event(evt)
        if report is not None:
            report.reseeds.append(self.tick)

    def step_tick(
        self,
        report: EpochReport | None = None,
        allow_reseed: bool = True,
    ) -> None:
        """Advance the terrarium by exactly one simulation tick."""
        self.tick += 1
        self._regrow_flora()
        self._decay_carrion()

        if not self.creatures:
            if allow_reseed:
                self._reseed_spores(report)
            if self.tick % HISTORY_INTERVAL == 0:
                self._record_history_snapshot()
            return

        # Periodically archive healthy genomes into the dormant spore bank.
        if self.tick % 40 == 0 and len(self.creatures) >= 6:
            sample = self.rng.sample(self.creatures, min(10, len(self.creatures)))
            self.spore_bank = [{k: c.genome[k] for k in GENES} for c in sample]

        buckets, tile_counts, carrion_buckets = self._build_spatial_buckets()
        order = list(self.creatures)
        self.rng.shuffle(order)

        newborns: list[Creature] = []
        current_pop = len(self.creatures)
        is_arch = self.topology == "archipelago"
        region = self.region
        w = self.width

        for c in order:
            if not c.alive:
                continue

            g = c.genome
            c.age += 1
            size = g["size"]
            speed = g["speed"]
            sense = g["sense"]
            diet = g["diet"]
            idx = c.y * w + c.x
            biome = BIOME_PROFILES[region[idx]] if is_arch else TOROID_BIOME

            # 1. Sense neighborhood & decide whether/where to move.
            radius = 1 + int(round(sense * 5.0))
            nearby = self._nearby_creatures(c, radius, buckets)
            agility = clamp(speed - 0.22 * size, 0.05, 1.0)
            move_prob = 0.20 + 0.80 * agility
            planned_steps = 0
            if self.rng.random() < move_prob:
                planned_steps = 1
                # High-drag forest undergrowth suppresses double-step sprinting.
                if agility > 0.72 and biome["drag"] < 0.25 and self.rng.random() < (agility - 0.72) * 1.55:
                    planned_steps = 2

            steps_taken = 0
            if planned_steps > 0:
                ddx, ddy = self._choose_direction(c, nearby, radius, carrion_buckets)
                if ddx or ddy:
                    c.dx, c.dy = ddx, ddy
                    for _ in range(planned_steps):
                        nxt = self._step_coord(c.x, c.y, ddx, ddy)
                        if nxt is None:
                            break
                        tile_counts[(c.x, c.y)] -= 1
                        c.x, c.y = nxt
                        tile_counts[(c.x, c.y)] += 1
                        steps_taken += 1

                        # Check for continental migration across an isthmus!
                        if is_arch:
                            nreg = region[c.y * w + c.x]
                            if nreg in CONTINENT_IDS:
                                if c.continent == 0:
                                    c.continent = nreg
                                elif c.continent != nreg:
                                    from_c = c.continent
                                    c.continent = nreg
                                    self.total_crossings += 1
                                    if report is not None:
                                        report.crossings += 1
                                    rec = self.clades.get(c.clade_id)
                                    first_arrival = False
                                    if rec is not None and nreg not in rec.visited_continents:
                                        rec.visited_continents.append(nreg)
                                        first_arrival = True
                                    if first_arrival or self.total_crossings <= 6:
                                        evt = {
                                            "type": "migration",
                                            "tick": self.tick,
                                            "clade": c.clade_id,
                                            "guild": c.guild,
                                            "from": from_c,
                                            "to": nreg,
                                            "first": first_arrival,
                                        }
                                        self._log_event(evt)
                                        if report is not None:
                                            report.migrations.append(evt)

            idx = c.y * w + c.x
            biome = BIOME_PROFILES[region[idx]] if is_arch else TOROID_BIOME

            # 2. Biophysical energy expenditure:
            #    - Shorter carnivore gut slightly lowers basal metabolic cost
            #    - Resting/stalking (steps_taken == 0) saves ~22% basal power
            #    - Cold biomes tax smaller bodies (Bergmann's Rule)
            #    - Locomotion scales nonlinearly with speed^2 + biome terrain drag
            hunt_eff = diet ** 1.65
            gut_factor = 1.0 - 0.25 * (diet ** 1.35)
            rest_factor = 0.78 if steps_taken == 0 else 1.0
            cold_cost = biome["cold_tax"] * ((1.0 - size) ** 1.6)
            basal = (
                (0.46 + 0.78 * (size ** 1.50) + 0.50 * (speed ** 2.0) + 0.13 * sense)
                * gut_factor
                * rest_factor
                + cold_cost
            )
            c.energy -= basal

            if steps_taken > 0:
                drag_cost = biome["drag"] * (speed ** 1.8) * 1.15
                move_cost = steps_taken * (0.20 + 0.50 * (speed ** 2.0) + 0.36 * (size ** 1.35) + drag_cost)
                c.energy -= move_cost

            # 3. Plant grazing (ruminant handling & gut specialization trade-off):
            #    - Slow/stationary grazers extract deeper calories per bite;
            #      sprinting creatures lose forage handling efficiency.
            #    - Balanced convex exponent below diet 0.65 keeps Omnivores viable
            #      as an evolutionary bridge while rewarding specialist herbivores.
            plant_eff = ((1.0 - diet) ** 1.52) if diet <= 0.65 else 0.0
            cell_food = self.food[idx]
            if cell_food > 0 and plant_eff > 0.08:
                forage_pace = 1.40 if steps_taken == 0 else (1.0 if steps_taken == 1 else 0.58)
                gut_digest = 1.0 + 0.36 * (1.0 - speed)
                max_bite = max(1, int(round(3.4 * plant_eff * (0.62 + 0.58 * size) * forage_pace)))
                bite = min(cell_food, max_bite)
                self.food[idx] = cell_food - bite
                c.energy += bite * (0.54 + 0.66 * plant_eff) * gut_digest

            # 4. Carrion scavenging (peaks smoothly in the Omnivore/Scavenger band,
            #    also helps hungry Hunters survive lean prey troughs!).
            scav_amount = self.carrion.get(idx, 0.0)
            if scav_amount > 0.0 and diet >= 0.24 and c.energy < c.max_energy * 0.94:
                scav_eff = math.exp(-((diet - 0.58) / 0.28) ** 2)
                if scav_eff > 0.12:
                    bite_c = min(scav_amount, (5.5 + 6.5 * size) * scav_eff)
                    c.energy += bite_c * (0.72 + 0.58 * scav_eff)
                    rem = scav_amount - bite_c
                    if rem <= 0.4:
                        del self.carrion[idx]
                    else:
                        self.carrion[idx] = rem
                    if report is not None:
                        report.scavenge_meals += 1

            # 5. Predation:
            #    - Hunters (diet > 0.62) can stalk/ambush healthy prey when below 86% energy.
            #    - Omnivores (0.36..0.62) can take weakened (<58% energy) or smaller prey.
            #    - Cover/ambush posture (steps==0 or dense undergrowth) boosts strike odds,
            #      while herd vigilance & prey agility/size provide real defenses.
            if diet >= 0.36 and c.energy < c.max_energy * 0.86:
                is_hunter = diet > 0.62
                prey_target: Creature | None = None
                best_prey_score = -1e9
                for other, _, _, _ in nearby:
                    if not other.alive or other.id == c.id:
                        continue
                    dx, dy = self._delta(c.x, c.y, other.x, other.y)
                    if max(abs(dx), abs(dy)) > 1:
                        continue
                    if other.clade_id == c.clade_id:
                        continue
                    if is_hunter:
                        if other.genome["size"] > size + 0.24:
                            continue
                    else:
                        weak = other.energy < other.max_energy * 0.58
                        smaller = other.genome["size"] < size - 0.10
                        if not (weak or smaller):
                            continue
                    score = (other.energy + 12.0 * other.genome["size"]) - 30.0 * other.genome["diet"]
                    if score > best_prey_score:
                        best_prey_score = score
                        prey_target = other

                if prey_target is not None:
                    c.energy -= 0.65  # lunge stamina cost
                    prey_agility = clamp(prey_target.genome["speed"] - 0.24 * prey_target.genome["size"], 0.05, 1.0)
                    allies = sum(
                        1
                        for other, _, _, _ in nearby
                        if other.alive
                        and other.id != prey_target.id
                        and other.clade_id == prey_target.clade_id
                        and max(abs(self._delta(prey_target.x, prey_target.y, other.x, other.y)[0]),
                                abs(self._delta(prey_target.x, prey_target.y, other.x, other.y)[1])) <= 3
                    )
                    herd_defense = min(0.26, 0.065 * allies) if prey_target.genome["social"] > 0.5 else 0.0
                    ambush_bonus = 0.14 if (steps_taken == 0 or biome["drag"] >= 0.25) else 0.0
                    size_adv = size - prey_target.genome["size"]
                    agil_adv = agility - prey_agility
                    capture_prob = clamp(
                        0.32 + 0.50 * hunt_eff + 0.36 * size_adv + 0.32 * agil_adv + ambush_bonus - herd_defense,
                        0.12,
                        0.88,
                    )
                    if self.rng.random() < capture_prob:
                        prey_target.alive = False
                        current_pop -= 1
                        c.kills += 1
                        prey_biomass = 14.0 + 13.0 * prey_target.genome["size"] + 0.68 * max(0.0, prey_target.energy)
                        gain = prey_biomass * (0.58 + 0.44 * hunt_eff)
                        c.energy += gain
                        # Leave scraps as carrion & recycle trace nutrients to soil
                        self._deposit_carrion(prey_target.x, prey_target.y, 4.0 + 6.0 * prey_target.genome["size"])
                        self._recycle_biomass(prey_target.x, prey_target.y, 1)
                        if report is not None:
                            report.predation_kills += 1

            # Clamp energy store to body capacity.
            max_e = c.max_energy
            if c.energy > max_e:
                c.energy = max_e

            # 6. Tile crowding stress.
            crowd = tile_counts[(c.x, c.y)]
            if crowd > 2:
                c.energy -= 0.45 * (crowd - 2)

            # 7. Mortality (starvation or natural senescence) + carrion & nutrient cycling.
            if c.energy <= 0.0 or c.age >= c.max_age:
                c.alive = False
                current_pop -= 1
                self._deposit_carrion(c.x, c.y, 7.0 + 15.0 * size)
                self._recycle_biomass(c.x, c.y, 1 + int(round(2 * size)))
                if report is not None:
                    if c.energy <= 0.0:
                        report.starvations += 1
                    else:
                        report.senescence += 1
                continue

            # 8. Asexual budding with mutation & speciation check.
            repro_thresh = max_e * (0.48 + 0.36 * g["repro"])
            if c.energy >= repro_thresh and c.age >= 14 and current_pop < self.max_pop:
                child_energy = c.energy * 0.43
                c.energy = c.energy * 0.51 - 2.2
                c.offspring += 1
                child_genome = self._mutate_genome(g)
                clade_id = c.clade_id
                parent_clade = self.clades.get(clade_id)
                cur_cont = region[idx] if (is_arch and region[idx] in CONTINENT_IDS) else c.continent
                if parent_clade is not None:
                    dist = genome_distance(child_genome, parent_clade.founder_genome)
                    if dist >= SPECIATION_THRESHOLD:
                        new_clade = self._register_clade(
                            child_genome,
                            parent_id=clade_id,
                            continent=cur_cont,
                        )
                        clade_id = new_clade.clade_id
                        evt = {
                            "type": "speciation",
                            "tick": self.tick,
                            "clade": clade_id,
                            "parent": parent_clade.clade_id,
                            "guild": new_clade.guild,
                            "continent": cur_cont,
                        }
                        self._log_event(evt)
                        if report is not None:
                            report.speciations.append(evt)

                # Spawn child on a walkable adjacent tile (fallback: parent's tile).
                spawn_pos: tuple[int, int] | None = None
                off_dx, off_dy = self.rng.choice(MOORE_DIRS)
                cand = self._step_coord(c.x, c.y, off_dx, off_dy)
                if cand is not None:
                    spawn_pos = cand
                else:
                    walkable_dirs = [d for d in MOORE_DIRS if self._step_coord(c.x, c.y, d[0], d[1]) is not None]
                    if walkable_dirs:
                        off_dx, off_dy = self.rng.choice(walkable_dirs)
                        spawn_pos = self._step_coord(c.x, c.y, off_dx, off_dy)
                    else:
                        spawn_pos = (c.x, c.y)
                sx, sy = spawn_pos
                child_cont = region[sy * w + sx] if (is_arch and region[sy * w + sx] in CONTINENT_IDS) else c.continent
                child = Creature(
                    id=self._alloc_creature_id(),
                    x=sx,
                    y=sy,
                    dx=off_dx,
                    dy=off_dy,
                    energy=max(9.0, child_energy),
                    age=0,
                    gen=c.gen + 1,
                    clade_id=clade_id,
                    genome=child_genome,
                    continent=child_cont,
                )
                newborns.append(child)
                current_pop += 1
                if report is not None:
                    report.births += 1

        self.creatures = [c for c in self.creatures if c.alive] + newborns
        self._refresh_clade_stats(report)

        if not self.creatures and allow_reseed:
            self._reseed_spores(report)
            self._refresh_clade_stats(report)

        if self.tick % HISTORY_INTERVAL == 0:
            self._record_history_snapshot()

    def run_epoch(self, ticks: int, allow_reseed: bool = True) -> EpochReport:
        """Advance `ticks` ticks and return a structured ecological EpochReport."""
        if ticks < 0:
            raise ValueError("ticks must be non-negative")
        start_pop = len(self.creatures)
        report = EpochReport(
            start_tick=self.tick,
            end_tick=self.tick + ticks,
            start_pop=start_pop,
            end_pop=start_pop,
            min_pop=start_pop,
            max_pop=start_pop,
            start_traits=self.mean_traits(),
            end_traits=self.mean_traits(),
            start_guilds=self.guild_counts(),
            end_guilds=self.guild_counts(),
        )
        for _ in range(ticks):
            self.step_tick(report=report, allow_reseed=allow_reseed)
            pop = len(self.creatures)
            if pop < report.min_pop:
                report.min_pop = pop
            if pop > report.max_pop:
                report.max_pop = pop

        self.epoch += 1
        report.end_tick = self.tick
        report.end_pop = len(self.creatures)
        report.end_traits = self.mean_traits()
        report.end_guilds = self.guild_counts()
        self._record_history_snapshot()
        return report

    # ------------------------------------------------------------------
    # Serialization (Lossless JSON Round-Trip + v1.0 Backward Compat)
    # ------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "version": VERSION,
            "topology": self.topology,
            "name": self.name,
            "seed": self.seed,
            "width": self.width,
            "height": self.height,
            "max_pop": self.max_pop,
            "tick": self.tick,
            "epoch": self.epoch,
            "next_creature_id": self.next_creature_id,
            "next_clade_num": self.next_clade_num,
            "total_crossings": self.total_crossings,
            "rng_state": rng_state_to_json(self.rng.getstate()),
            "food": encode_food(self.food, self.width, self.height),
            "carrion": [[idx, val] for idx, val in sorted(self.carrion.items())],
            "creatures": [c.to_dict() for c in self.creatures],
            "clades": {cid: rec.to_dict() for cid, rec in self.clades.items()},
            "history": self.history,
            "events": self.events,
            "spore_bank": self.spore_bank,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TerrariumWorld":
        topology = str(data.get("topology", "toroid"))
        world = cls(
            name=str(data["name"]),
            seed=int(data["seed"]),
            width=int(data["width"]),
            height=int(data["height"]),
            max_pop=int(data.get("max_pop", TOROID_MAX_POP)),
            topology=topology,
        )
        world.tick = int(data["tick"])
        world.epoch = int(data.get("epoch", 0))
        world.next_creature_id = int(data["next_creature_id"])
        world.next_clade_num = int(data["next_clade_num"])
        world.total_crossings = int(data.get("total_crossings", 0))
        world.rng.setstate(rng_state_from_json(data["rng_state"]))
        world.food = decode_food(data["food"], world.width, world.height)
        world.carrion = {int(pair[0]): float(pair[1]) for pair in data.get("carrion", [])}
        world.creatures = [Creature.from_dict(c) for c in data.get("creatures", [])]
        world.clades = {
            cid: CladeRecord.from_dict(rec)
            for cid, rec in data.get("clades", {}).items()
        }
        world.history = list(data.get("history", []))
        world.events = list(data.get("events", []))
        world.spore_bank = list(data.get("spore_bank", []))
        return world

    def save(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, separators=(",", ":"))
            fh.write("\n")
        tmp.replace(target)

    @classmethod
    def load(cls, path: str | Path) -> "TerrariumWorld":
        with Path(path).open("r", encoding="utf-8") as fh:
            return cls.from_dict(json.load(fh))


# ---------------------------------------------------------------------------
# Braille, Heatmap & Phylogeny Renderers
# ---------------------------------------------------------------------------

def render_braille_grid(
    world: TerrariumWorld,
    use_color: bool = True,
    ascii_mode: bool = False,
) -> list[str]:
    """Render continents, ocean, flora & creatures onto a 2x4 Unicode Braille canvas."""
    cols = (world.width + 1) // 2
    rows = (world.height + 3) // 4
    is_arch = world.topology == "archipelago"

    creature_mask = [[0] * cols for _ in range(rows)]
    creature_prio = [[99] * cols for _ in range(rows)]
    flora_mask = [[0] * cols for _ in range(rows)]
    flora_sum = [[0] * cols for _ in range(rows)]
    land_mask = [[0] * cols for _ in range(rows)]
    bridge_mask = [[0] * cols for _ in range(rows)]

    prio_map = {g: i for i, g in enumerate(GUILD_PRIORITY)}

    for c in world.creatures:
        if not c.alive:
            continue
        cx = c.x // 2
        cy = c.y // 4
        if 0 <= cx < cols and 0 <= cy < rows:
            bit = BRAILLE_BITS[c.y & 3][c.x & 1]
            creature_mask[cy][cx] |= bit
            p = prio_map[c.guild]
            if p < creature_prio[cy][cx]:
                creature_prio[cy][cx] = p

    w = world.width
    food = world.food
    region = world.region
    for y in range(world.height):
        cy = y // 4
        sub_y = y & 3
        row_off = y * w
        for x in range(w):
            idx = row_off + x
            reg = region[idx] if is_arch else REGION_VERDANT
            if reg == REGION_WATER:
                continue
            cx = x // 2
            bit = BRAILLE_BITS[sub_y][x & 1]
            if reg == REGION_BRIDGE:
                bridge_mask[cy][cx] |= bit
            else:
                land_mask[cy][cx] |= bit

            lvl = food[idx]
            flora_sum[cy][cx] += lvl
            if lvl >= 24:
                show = ((x + y) & 1) == 0
            elif lvl >= 14:
                show = (x & 1) == 0 and (y & 1) == 0
            elif lvl >= 7:
                show = (x & 1) == 0 and (y & 3) == 0
            else:
                show = False
            if show:
                flora_mask[cy][cx] |= bit

    lines: list[str] = []
    ascii_guild = {"grazer": "g", "nomad": "n", "omnivore": "o", "hunter": "H"}
    for cy in range(rows):
        out: list[str] = []
        active_color = ""
        for cx in range(cols):
            cmask = creature_mask[cy][cx]
            if cmask:
                guild = GUILD_PRIORITY[creature_prio[cy][cx]]
                ch = ascii_guild[guild] if ascii_mode else chr(BRAILLE_BASE | cmask)
                color = GUILD_COLORS[guild] if use_color else ""
            elif is_arch and bridge_mask[cy][cx]:
                bmask = bridge_mask[cy][cx]
                ch = "=" if ascii_mode else chr(BRAILLE_BASE | bmask)
                color = ANSI_BRIDGE if use_color else ""
            else:
                fmask = flora_mask[cy][cx]
                lmask = land_mask[cy][cx]
                avg_food = flora_sum[cy][cx] / 8.0
                if is_arch and lmask == 0:
                    # Pure ocean cell
                    ch = "~" if ascii_mode else " "
                    color = ANSI_WATER if (use_color and ascii_mode) else ""
                elif fmask:
                    if ascii_mode:
                        ch = ":" if avg_food >= 14 else "."
                    else:
                        ch = chr(BRAILLE_BASE | fmask)
                    color = (ANSI_LUSH if avg_food >= 14 else ANSI_FLORA) if use_color else ""
                elif is_arch and lmask != 0xFF:
                    # Coastline outline dot so continent boundaries stay legible even when grazed bare!
                    ch = "," if ascii_mode else chr(BRAILLE_BASE | (lmask & 0x55))
                    color = ANSI_COAST if use_color else ""
                else:
                    if ascii_mode:
                        ch = "." if (not is_arch and avg_food >= 4) else " "
                    else:
                        ch = " "
                    color = ""

            if use_color and color != active_color:
                if active_color:
                    out.append(ANSI_RESET)
                if color:
                    out.append(color)
                active_color = color
            out.append(ch)
        if use_color and active_color:
            out.append(ANSI_RESET)
        lines.append("".join(out))
    return lines


def render_heatmap_grid(
    world: TerrariumWorld,
    mode: str = "flora",
    use_color: bool = True,
    ascii_mode: bool = False,
) -> list[str]:
    """Render a 2x4-averaged flora, fertility, or biome heatmap with creature overlay."""
    if mode not in ("flora", "fertility", "biome"):
        raise ValueError(f"Unsupported heatmap mode: {mode!r}")

    cols = (world.width + 1) // 2
    rows = (world.height + 3) // 4
    is_arch = world.topology == "archipelago"

    creature_prio = [[99] * cols for _ in range(rows)]
    val_sum = [[0.0] * cols for _ in range(rows)]
    val_cnt = [[0] * cols for _ in range(rows)]
    land_cnt = [[0] * cols for _ in range(rows)]
    has_bridge = [[False] * cols for _ in range(rows)]
    reg_votes: list[list[Counter[int]]] = [[Counter() for _ in range(cols)] for _ in range(rows)]

    prio_map = {g: i for i, g in enumerate(GUILD_PRIORITY)}
    for c in world.creatures:
        if not c.alive:
            continue
        cx = c.x // 2
        cy = c.y // 4
        if 0 <= cx < cols and 0 <= cy < rows:
            p = prio_map[c.guild]
            if p < creature_prio[cy][cx]:
                creature_prio[cy][cx] = p

    w = world.width
    is_flora = mode == "flora"
    source = world.food if is_flora else world.fertility
    scale = float(MAX_FOOD) if is_flora else 1.0
    region = world.region

    for y in range(world.height):
        cy = y // 4
        row_off = y * w
        for x in range(w):
            cx = x // 2
            idx = row_off + x
            reg = region[idx] if is_arch else REGION_VERDANT
            if reg == REGION_BRIDGE:
                has_bridge[cy][cx] = True
            if reg != REGION_WATER:
                land_cnt[cy][cx] += 1
                reg_votes[cy][cx][reg] += 1
                if mode != "biome":
                    val_sum[cy][cx] += source[idx] / scale
                    val_cnt[cy][cx] += 1
            elif mode != "biome" and not is_arch:
                val_sum[cy][cx] += source[idx] / scale
                val_cnt[cy][cx] += 1

    ramp = HEATMAP_CHARS_ASCII if ascii_mode else HEATMAP_CHARS_UNICODE
    palette = HEATMAP_FLORA_COLORS if is_flora else HEATMAP_FERTILITY_COLORS
    thresholds = (0.08, 0.24, 0.44, 0.68) if is_flora else (0.16, 0.34, 0.56, 0.78)
    biome_chars = HEATMAP_BIOME_CHARS_ASCII if ascii_mode else HEATMAP_BIOME_CHARS_UNICODE
    ascii_guild = {"grazer": "g", "nomad": "n", "omnivore": "o", "hunter": "H"}

    lines: list[str] = []
    for cy in range(rows):
        out: list[str] = []
        active_color = ""
        for cx in range(cols):
            prio = creature_prio[cy][cx]
            if prio < 99:
                guild = GUILD_PRIORITY[prio]
                ch = ascii_guild[guild] if ascii_mode else HEATMAP_GUILD_GLYPHS[guild]
                color = HEATMAP_GUILD_COLORS[guild] if use_color else ""
            elif mode == "biome":
                if has_bridge[cy][cx]:
                    dom_reg = REGION_BRIDGE
                elif land_cnt[cy][cx] == 0:
                    dom_reg = REGION_WATER
                else:
                    dom_reg = reg_votes[cy][cx].most_common(1)[0][0]
                ch = biome_chars[dom_reg]
                color = HEATMAP_BIOME_COLORS[dom_reg] if use_color else ""
            else:
                if is_arch and land_cnt[cy][cx] == 0:
                    ch = "~" if ascii_mode else "·"
                    color = ANSI_WATER if use_color else ""
                elif is_arch and has_bridge[cy][cx] and land_cnt[cy][cx] <= 3:
                    ch = "=" if ascii_mode else "═"
                    color = ANSI_BRIDGE if use_color else ""
                else:
                    avg = val_sum[cy][cx] / max(1, val_cnt[cy][cx])
                    if avg < thresholds[0]:
                        lvl = 0
                    elif avg < thresholds[1]:
                        lvl = 1
                    elif avg < thresholds[2]:
                        lvl = 2
                    elif avg < thresholds[3]:
                        lvl = 3
                    else:
                        lvl = 4
                    ch = ramp[lvl]
                    color = palette[lvl] if use_color else ""

            if use_color and color != active_color:
                if active_color:
                    out.append(ANSI_RESET)
                if color:
                    out.append(color)
                active_color = color
            out.append(ch)
        if use_color and active_color:
            out.append(ANSI_RESET)
        lines.append("".join(out))
    return lines


def render_view(
    world: TerrariumWorld,
    use_color: bool = True,
    ascii_mode: bool = False,
    show_sparkline: bool = True,
    heatmap: str | None = None,
) -> str:
    """Render full terrarium frame: header, viewport, legend, traits & clade/continent summary."""
    season, richness, _ = season_info(world.tick)
    guilds = world.guild_counts()
    traits = world.mean_traits()
    h_guild = world.guild_diversity()
    if heatmap:
        grid_lines = render_heatmap_grid(
            world, mode=heatmap, use_color=use_color, ascii_mode=ascii_mode
        )
    else:
        grid_lines = render_braille_grid(world, use_color=use_color, ascii_mode=ascii_mode)
    inner_w = len(grid_lines[0]) if not use_color else (world.width + 1) // 2

    def style(text: str, code: str) -> str:
        return f"{code}{text}{ANSI_RESET}" if use_color and code else text

    mode_tag = f"  [heatmap:{heatmap}]" if heatmap else ""
    topo_tag = "archipelago" if world.topology == "archipelago" else "toroid"
    header = (
        f"TERRARIUM [{world.name}] ({topo_tag})  "
        f"tick {world.tick} (epoch {world.epoch})  "
        f"{season}  pop {len(world.creatures)}  gen {world.max_generation()}  "
        f"H'={h_guild:.2f}b  flora {world.mean_flora():.1f}/{MAX_FOOD}{mode_tag}"
    )

    h_bar = "─" * inner_w
    top_border = style(f"┌{h_bar}┐", ANSI_FRAME)
    bot_border = style(f"└{h_bar}┘", ANSI_FRAME)
    side = style("│", ANSI_FRAME)

    out: list[str] = [style(header, ANSI_BOLD), top_border]
    for line in grid_lines:
        out.append(f"{side}{line}{side}")
    out.append(bot_border)

    # Guild legend line
    legend_parts = []
    ascii_guild = {"grazer": "g", "nomad": "n", "omnivore": "o", "hunter": "H"}
    for g in ("grazer", "nomad", "omnivore", "hunter"):
        if ascii_mode:
            sym = ascii_guild[g] if heatmap else g[0].upper()
        else:
            sym = HEATMAP_GUILD_GLYPHS[g] if heatmap else "●"
        color = HEATMAP_GUILD_COLORS[g] if heatmap else GUILD_COLORS[g]
        dot = style(sym, color)
        legend_parts.append(f"{dot} {GUILD_LABELS[g]}:{guilds[g]}")
    if heatmap == "biome":
        bchars = HEATMAP_BIOME_CHARS_ASCII if ascii_mode else HEATMAP_BIOME_CHARS_UNICODE
        for rid in (REGION_VERDANT, REGION_STEPPE, REGION_HIGHLANDS, REGION_BOREAL, REGION_BRIDGE):
            legend_parts.append(
                f"{style(bchars[rid], HEATMAP_BIOME_COLORS[rid])}{BIOME_PROFILES[rid]['short']}"
            )
    elif heatmap:
        ramp = (HEATMAP_CHARS_ASCII if ascii_mode else HEATMAP_CHARS_UNICODE)[1:]
        palette = HEATMAP_FLORA_COLORS if heatmap == "flora" else HEATMAP_FERTILITY_COLORS
        styled_ramp = "".join(style(ch, palette[i + 1]) for i, ch in enumerate(ramp))
        legend_parts.append(f"{styled_ramp} {heatmap.capitalize()}")
    else:
        legend_parts.append(f"{style('⣿' if not ascii_mode else ':', ANSI_FLORA)} Flora")
    out.append("  ".join(legend_parts))

    # Per-continent compact strip for archipelago worlds
    if world.topology == "archipelago":
        cstats = world.continent_stats()
        c_bits = []
        for cid in CONTINENT_IDS:
            st = cstats[cid]
            gc = st["guilds"]
            c_bits.append(
                f"{st['short']}:{st['pop']}({gc['grazer']}G/{gc['nomad']}N/{gc['omnivore']}O/{gc['hunter']}H)"
            )
        beta = world.continental_beta_diversity()
        out.append("Continents  " + "  ".join(c_bits) + f"  | xings:{world.total_crossings}  β:{beta:.2f}")

    # Mean trait summary
    out.append(
        f"Traits  diet:{traits['diet']:.2f}  speed:{traits['speed']:.2f}  "
        f"size:{traits['size']:.2f}  sense:{traits['sense']:.2f}  "
        f"social:{traits['social']:.2f}  mut:{traits['mut_rate']:.2f}  "
        f"carrion:{len(world.carrion)}"
    )

    # Top living clades
    top_clades = world.living_clades()[:5]
    if top_clades:
        clade_bits = [
            f"{cid}({cnt}, {GUILD_LABELS[rec.guild][0]})"
            for cid, cnt, rec in top_clades
        ]
        out.append("Clades  " + "  ".join(clade_bits))

    # Population sparkline
    if show_sparkline and len(world.history) >= 2:
        pops = [snap["pop"] for snap in world.history]
        spark = sparkline(pops, width=min(inner_w - 14, 48))
        out.append(f"Pop trend [{min(pops)}..{max(pops)}] {spark}")

    return "\n".join(out)


def render_clade_tree(
    world: TerrariumWorld,
    living_only: bool = False,
    min_peak: int = 1,
    use_color: bool = True,
    ascii_mode: bool = False,
) -> str:
    """Render an ASCII/Unicode clade phylogeny tree with lineage splits and guild shifts."""
    live_counts: Counter[str] = Counter()
    clade_members: dict[str, list[Creature]] = {}
    for c in world.creatures:
        if c.alive:
            live_counts[c.clade_id] += 1
            clade_members.setdefault(c.clade_id, []).append(c)

    keep: set[str] = set()
    for cid, rec in world.clades.items():
        if live_counts.get(cid, 0) > 0:
            keep.add(cid)
        elif not living_only and rec.peak_pop >= min_peak:
            keep.add(cid)

    for cid in list(keep):
        cur = world.clades[cid].parent_id
        seen: set[str] = {cid}
        while cur is not None and cur in world.clades and cur not in seen:
            keep.add(cur)
            seen.add(cur)
            cur = world.clades[cur].parent_id

    children: dict[str, list[str]] = {cid: [] for cid in keep}
    roots: list[str] = []
    for cid in keep:
        pid = world.clades[cid].parent_id
        if pid is not None and pid in keep:
            children[pid].append(cid)
        else:
            roots.append(cid)

    def sort_key(cid: str) -> tuple[int, int, int, int, str]:
        rec = world.clades[cid]
        cnt = live_counts.get(cid, 0)
        return (0 if cnt > 0 else 1, -cnt, -rec.peak_pop, rec.origin_tick, cid)

    roots.sort(key=sort_key)
    for kids in children.values():
        kids.sort(key=sort_key)

    def style(text: str, code: str) -> str:
        return f"{code}{text}{ANSI_RESET}" if use_color and code else text

    total_clades = len(world.clades)
    living_clade_count = sum(1 for cid in world.clades if live_counts.get(cid, 0) > 0)
    speciation_count = sum(1 for rec in world.clades.values() if rec.parent_id is not None)

    header = (
        f"TERRARIUM PHYLOGENY [{world.name}]  tick {world.tick} (epoch {world.epoch})  "
        f"clades: {living_clade_count} living / {total_clades} recorded "
        f"({speciation_count} speciations)"
    )
    lines: list[str] = [style(header, ANSI_BOLD)]

    if not roots:
        lines.append("  (no clades match filter)")
        return "\n".join(lines)

    arrow = "->" if ascii_mode else "→"
    branch_mid = "|-- " if ascii_mode else "├── "
    branch_end = "+-- " if ascii_mode else "└── "
    cont_pipe = "|   " if ascii_mode else "│   "
    cont_blank = "    "
    dead_mark = "x" if ascii_mode else "○"
    ascii_guild = {"grazer": "g", "nomad": "n", "omnivore": "o", "hunter": "H"}

    def format_node(cid: str) -> str:
        rec = world.clades[cid]
        cnt = live_counts.get(cid, 0)
        alive = cnt > 0
        cont_tag = ""
        if world.topology == "archipelago" and rec.home_continent in BIOME_PROFILES:
            home = BIOME_PROFILES[rec.home_continent]["short"]
            extra = len(rec.visited_continents)
            cont_tag = f" @{home}" + (f"({extra}c)" if extra > 1 else "")
        if alive:
            members = clade_members[cid]
            mean_g = {k: sum(m.genome[k] for m in members) / cnt for k in GENES}
            cur_guild = classify_guild(mean_g)
            guild_str = (
                GUILD_LABELS[cur_guild]
                if cur_guild == rec.guild
                else f"{GUILD_LABELS[rec.guild]}{arrow}{GUILD_LABELS[cur_guild]}"
            )
            guild_tag = f"[{guild_str}]"
            icon = ascii_guild[cur_guild] if ascii_mode else HEATMAP_GUILD_GLYPHS[cur_guild]
            status = f"live={cnt:<3} peak={rec.peak_pop:<3} t{rec.origin_tick}..now{cont_tag}"
            color = GUILD_COLORS[cur_guild]
            body = f"{icon} {cid:<10} {guild_tag:<18} {status}"
            return style(body, color)
        else:
            guild_tag = f"[{GUILD_LABELS[rec.guild]}]"
            end_t = rec.extinct_tick if rec.extinct_tick is not None else world.tick
            status = f"extinct  peak={rec.peak_pop:<3} t{rec.origin_tick}..t{end_t}{cont_tag}"
            body = f"{dead_mark} {cid:<10} {guild_tag:<18} {status}"
            return style(body, ANSI_DIM)

    def walk(cid: str, prefix: str) -> None:
        kids = children[cid]
        for idx, kid in enumerate(kids):
            is_last = idx == len(kids) - 1
            connector = branch_end if is_last else branch_mid
            lines.append(f"{style(prefix + connector, ANSI_FRAME)}{format_node(kid)}")
            walk(kid, prefix + (cont_blank if is_last else cont_pipe))

    for root in roots:
        lines.append(format_node(root))
        walk(root, "")

    if ascii_mode:
        legend = "Legend: g Grazer  n Nomad  o Omnivore  H Hunter  x extinct"
    else:
        legend = (
            f"Legend: "
            f"{style('●', GUILD_COLORS['grazer'])} Grazer  "
            f"{style('▸', GUILD_COLORS['nomad'])} Nomad  "
            f"{style('◆', GUILD_COLORS['omnivore'])} Omnivore  "
            f"{style('▲', GUILD_COLORS['hunter'])} Hunter  "
            f"{style('○', ANSI_DIM)} Extinct"
        )
    lines.append(legend)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Field Biologist's Dispatch (Markdown Journal)
# ---------------------------------------------------------------------------

def compose_dispatch(world: TerrariumWorld, report: EpochReport) -> str:
    """Compose a concise, legible field biologist dispatch for `journal.md`."""
    season, _, _ = season_info(world.tick)
    delta_pop = report.end_pop - report.start_pop
    sign = "+" if delta_pop >= 0 else ""

    notes: list[str] = []
    if report.reseeds:
        notes.append(
            f"A **mass extinction** emptied the terrarium before dormant spores "
            f"reseeded life at tick {', '.join(str(t) for t in report.reseeds)}."
        )
    elif delta_pop >= 12:
        notes.append(
            f"Population surged from **{report.start_pop}** to **{report.end_pop}** "
            f"({sign}{delta_pop}, peaking at {report.max_pop}) under {season} conditions."
        )
    elif delta_pop <= -12:
        notes.append(
            f"A sharp contraction pared the population from **{report.start_pop}** "
            f"down to **{report.end_pop}** ({delta_pop}, trough {report.min_pop})."
        )
    else:
        notes.append(
            f"Population held relatively steady ({report.start_pop} -> {report.end_pop}, "
            f"range {report.min_pop}–{report.max_pop}) entering {season}."
        )

    eg = report.end_guilds
    if report.predation_kills > 0:
        notes.append(
            f"Trophic pressure accounted for **{report.predation_kills} predation kills** "
            f"and {report.scavenge_meals} carrion scavenge meals "
            f"(alongside {report.births} births, {report.starvations} starvations, "
            f"and {report.senescence} old-age deaths)."
        )
    else:
        notes.append(
            f"No predation occurred this epoch ({report.births} births, "
            f"{report.scavenge_meals} scavenge meals, {report.starvations} starvations, "
            f"and {report.senescence} old-age deaths)."
        )

    if world.topology == "archipelago":
        if report.crossings > 0:
            firsts = [m for m in report.migrations if m.get("first")]
            mig_note = f"Inter-continental crossings: **{report.crossings}** across the isthmuses"
            if firsts:
                samples = ", ".join(
                    f"`{m['clade']}` ({GUILD_LABELS[m['guild']]}: "
                    f"{BIOME_PROFILES[m['from']]['short']} → {BIOME_PROFILES[m['to']]['short']} @ t={m['tick']})"
                    for m in firsts[:3]
                )
                mig_note += f", including first-time colonizations by {samples}"
            notes.append(mig_note + ".")
        else:
            notes.append("All four continents remained isolated this epoch (0 isthmus crossings).")

    drifts: list[str] = []
    for trait in ("diet", "speed", "size", "sense", "social"):
        diff = report.end_traits[trait] - report.start_traits[trait]
        if abs(diff) >= 0.04:
            direction = "rose" if diff > 0 else "fell"
            drifts.append(f"`{trait}` {direction} ({diff:+.2f})")
    if drifts:
        notes.append("Evolutionary drift: " + ", ".join(drifts) + ".")

    if report.speciations:
        sample_sp = report.speciations[:3]
        sp_text = ", ".join(
            f"`{s['clade']}` ({GUILD_LABELS[s['guild']]}, from `{s['parent']}` @ t={s['tick']})"
            for s in sample_sp
        )
        extra = f" (+{len(report.speciations) - 3} more)" if len(report.speciations) > 3 else ""
        notes.append(f"Speciation observed: {sp_text}{extra}.")

    if report.extinctions:
        sample_ex = report.extinctions[:3]
        ex_text = ", ".join(f"`{e['clade']}` (peak {e['peak_pop']})" for e in sample_ex)
        extra = f" (+{len(report.extinctions) - 3} more)" if len(report.extinctions) > 3 else ""
        notes.append(f"Notable clade extinctions: {ex_text}{extra}.")

    living = world.living_clades()
    if living:
        dom_id, dom_cnt, dom_rec = living[0]
        share = (100.0 * dom_cnt / max(1, report.end_pop))
        notes.append(
            f"Dominant lineage: **`{dom_id}`** ({GUILD_LABELS[dom_rec.guild]}, "
            f"{dom_cnt} individuals, {share:.0f}% of pop; {len(living)} active clades)."
        )

    snapshot_lines = render_braille_grid(world, use_color=False, ascii_mode=False)
    frame_w = len(snapshot_lines[0])
    framed = [f"┌{'─' * frame_w}┐"]
    framed.extend(f"│{ln}│" for ln in snapshot_lines)
    framed.append(f"└{'─' * frame_w}┘")

    lines = [
        f"## Dispatch #{world.epoch} — Ticks {report.start_tick} → {report.end_tick} ({season})",
        "",
        f"- **Population:** {report.end_pop} ({sign}{delta_pop}) — "
        f"Grazers: {eg['grazer']}, Nomads: {eg['nomad']}, "
        f"Omnivores: {eg['omnivore']}, Hunters: {eg['hunter']} "
        f"(Shannon guild diversity `H'={world.guild_diversity():.2f}` / 2.00 bits)",
        f"- **Mean Traits:** diet `{report.end_traits['diet']:.2f}`, "
        f"speed `{report.end_traits['speed']:.2f}`, size `{report.end_traits['size']:.2f}`, "
        f"sense `{report.end_traits['sense']:.2f}`, flora `{world.mean_flora():.1f}/{MAX_FOOD}`",
    ]
    if world.topology == "archipelago":
        cstats = world.continent_stats()
        cont_parts = []
        for cid in CONTINENT_IDS:
            st = cstats[cid]
            gc = st["guilds"]
            cont_parts.append(
                f"{st['short']}={st['pop']} ({gc['grazer']}G/{gc['nomad']}N/{gc['omnivore']}O/{gc['hunter']}H, "
                f"sz `{st['traits']['size']:.2f}`, spd `{st['traits']['speed']:.2f}`)"
            )
        lines.append(
            f"- **Continents (`β={world.continental_beta_diversity():.2f}`):** "
            + " | ".join(cont_parts)
        )

    lines.extend([
        "",
        " ".join(notes),
        "",
        "```text",
        *framed,
        "```",
        "",
    ])
    return "\n".join(lines)


def init_journal(path: Path, world: TerrariumWorld) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    season, _, _ = season_info(world.tick)
    guilds = world.guild_counts()
    topo_desc = (
        "4-continent archipelago with thin isthmuses & distinct biome physics"
        if world.topology == "archipelago"
        else "toroidal grid"
    )
    header = (
        f"# Terrarium Field Journal — {world.name}\n\n"
        f"- **Seed:** `{world.seed}`\n"
        f"- **Dimensions:** `{world.width}×{world.height}` ({topo_desc})\n"
        f"- **Founding Population:** {len(world.creatures)} "
        f"(Grazers: {guilds['grazer']}, Nomads: {guilds['nomad']}, "
        f"Omnivores: {guilds['omnivore']}, Hunters: {guilds['hunter']})\n"
        f"- **Initial Season:** {season}\n\n"
        f"---\n\n"
    )
    path.write_text(header, encoding="utf-8")


def append_journal(path: Path, dispatch: str, world: TerrariumWorld) -> None:
    if not path.exists():
        init_journal(path, world)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(dispatch)


# ---------------------------------------------------------------------------
# CLI Commands
# ---------------------------------------------------------------------------

def cmd_init(args: argparse.Namespace) -> int:
    world_path = Path(args.world)
    if world_path.exists() and not args.force:
        print(f"Error: {world_path} already exists (use --force to overwrite).", file=sys.stderr)
        return 1

    world = TerrariumWorld.create(
        name=args.name,
        seed=args.seed,
        width=args.width,
        height=args.height,
        init_pop=args.pop,
        max_pop=args.max_pop,
        topology=args.topology,
    )
    world.save(world_path)
    if not args.no_journal:
        init_journal(Path(args.journal), world)

    use_color = supports_color(args.no_color, args.force_color)
    print(
        f"Initialized terrarium '{world.name}' ({world.topology}, "
        f"{world.width}x{world.height}, seed={world.seed}) -> {world_path}"
    )
    print(render_view(world, use_color=use_color, ascii_mode=args.ascii))
    return 0


def cmd_step(args: argparse.Namespace) -> int:
    if args.ticks < 0:
        print("Error: --ticks must be non-negative.", file=sys.stderr)
        return 1
    world_path = Path(args.world)
    if not world_path.exists():
        print(f"Error: {world_path} not found. Run `terrarium.py init` first.", file=sys.stderr)
        return 1

    world = TerrariumWorld.load(world_path)
    report = world.run_epoch(ticks=args.ticks, allow_reseed=not args.no_reseed)
    world.save(world_path)

    dispatch = compose_dispatch(world, report)
    if not args.no_journal:
        append_journal(Path(args.journal), dispatch, world)

    if not args.quiet:
        use_color = supports_color(args.no_color, args.force_color)
        print(render_view(world, use_color=use_color, ascii_mode=args.ascii))
        print()
        summary_lines = [ln for ln in dispatch.splitlines() if not ln.startswith(("```", "┌", "│", "└"))]
        print("\n".join(summary_lines).strip())
    return 0


def cmd_view(args: argparse.Namespace) -> int:
    world_path = Path(args.world)
    if not world_path.exists():
        print(f"Error: {world_path} not found. Run `terrarium.py init` first.", file=sys.stderr)
        return 1

    world = TerrariumWorld.load(world_path)
    use_color = supports_color(args.no_color, args.force_color)
    print(
        render_view(
            world,
            use_color=use_color,
            ascii_mode=args.ascii,
            show_sparkline=not args.no_sparkline,
            heatmap=args.heatmap,
        )
    )
    return 0


def cmd_watch(args: argparse.Namespace) -> int:
    world_path = Path(args.world)
    if world_path.exists():
        world = TerrariumWorld.load(world_path)
    else:
        world = TerrariumWorld.create(
            name=args.name,
            seed=args.seed,
            width=args.width,
            height=args.height,
            topology=args.topology,
        )

    use_color = supports_color(args.no_color, args.force_color)
    frame_delay = 1.0 / max(0.5, args.fps)
    is_tty = sys.stdout.isatty()
    ran_ticks = 0
    try:
        if is_tty:
            sys.stdout.write("\033[?25l\033[2J")
        while args.max_ticks is None or ran_ticks < args.max_ticks:
            t0 = time.monotonic()
            for _ in range(args.ticks_per_frame):
                if args.max_ticks is not None and ran_ticks >= args.max_ticks:
                    break
                world.step_tick(allow_reseed=not args.no_reseed)
                ran_ticks += 1
            frame = render_view(
                world,
                use_color=use_color,
                ascii_mode=args.ascii,
                heatmap=args.heatmap,
            )
            if is_tty:
                sys.stdout.write("\033[H" + frame + "\033[J\n")
            else:
                sys.stdout.write(frame + "\n\n")
            sys.stdout.flush()
            if args.max_ticks is not None and ran_ticks >= args.max_ticks:
                break
            elapsed = time.monotonic() - t0
            if elapsed < frame_delay:
                time.sleep(frame_delay - elapsed)
    except KeyboardInterrupt:
        pass
    finally:
        if is_tty:
            sys.stdout.write("\033[?25h")
            sys.stdout.flush()
        if args.save:
            world.save(world_path)
            print(f"Saved terrarium at tick {world.tick} -> {world_path}")
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    world_path = Path(args.world)
    if not world_path.exists():
        print(f"Error: {world_path} not found.", file=sys.stderr)
        return 1
    world = TerrariumWorld.load(world_path)
    season, richness, _ = season_info(world.tick)
    guilds = world.guild_counts()
    traits = world.mean_traits()

    print(
        f"Terrarium: {world.name} ({world.topology}, seed={world.seed}, "
        f"{world.width}x{world.height})"
    )
    print(f"Tick: {world.tick} | Epoch: {world.epoch} | Season: {season} ({richness:.2f}x)")
    print(
        f"Population: {len(world.creatures)} (max gen {world.max_generation()}) | "
        f"Grazers:{guilds['grazer']} Nomads:{guilds['nomad']} "
        f"Omnivores:{guilds['omnivore']} Hunters:{guilds['hunter']}"
    )
    print(
        f"Diversity: H'_guild={world.guild_diversity():.3f}/2.000 bits | "
        f"H'_clade={world.clade_diversity():.3f} bits | "
        f"Mean flora: {world.mean_flora():.2f}/{MAX_FOOD} | Carrion sites: {len(world.carrion)}"
    )
    if world.topology == "archipelago":
        print(
            f"Archipelago: inter-continental crossings={world.total_crossings} | "
            f"genetic beta-diversity={world.continental_beta_diversity():.3f}"
        )
        print()
        print("Continental Breakdown:")
        cstats = world.continent_stats()
        print(f"  {'Continent':<16} {'Pop':>4} {'G':>4} {'N':>4} {'O':>4} {'H':>4} {'H_g':>5} {'diet':>5} {'spd':>5} {'sz':>5}  Top Clade")
        for cid in CONTINENT_IDS:
            st = cstats[cid]
            gc = st["guilds"]
            tr = st["traits"]
            print(
                f"  {st['name']:<16} {st['pop']:>4} {gc['grazer']:>4} {gc['nomad']:>4} "
                f"{gc['omnivore']:>4} {gc['hunter']:>4} {st['h_guild']:>5.2f} "
                f"{tr['diet']:>5.2f} {tr['speed']:>5.2f} {tr['size']:>5.2f}  "
                f"{st['top_clade']}({st['top_clade_pop']})"
            )
    print()

    print("Trait Distribution (min / mean / max):")
    if world.creatures:
        for k in GENES:
            vals = [c.genome[k] for c in world.creatures]
            bar_pos = int(round(traits[k] * 20))
            bar = "─" * bar_pos + "●" + "─" * (20 - bar_pos)
            print(f"  {k:<8} {min(vals):.2f} [{bar}] {max(vals):.2f}  (avg {traits[k]:.2f})")
    print()

    print(f"Top Living Clades (showing up to {args.top}):")
    living = world.living_clades()
    if not living:
        print("  (none)")
    for cid, cnt, rec in living[: args.top]:
        members = [c for c in world.creatures if c.clade_id == cid]
        avg_diet = sum(c.genome["diet"] for c in members) / cnt
        avg_spd = sum(c.genome["speed"] for c in members) / cnt
        avg_sz = sum(c.genome["size"] for c in members) / cnt
        parent = f"<- {rec.parent_id}" if rec.parent_id else "(founder)"
        cont_s = ""
        if world.topology == "archipelago" and rec.home_continent in BIOME_PROFILES:
            cont_s = f" @{BIOME_PROFILES[rec.home_continent]['short']}"
            if len(rec.visited_continents) > 1:
                cont_s += f"({len(rec.visited_continents)}c)"
        print(
            f"  {cid:<10} pop={cnt:<3} peak={rec.peak_pop:<3} "
            f"{GUILD_LABELS[rec.guild]:<8} origin=t{rec.origin_tick:<5} {parent:<12} "
            f"diet={avg_diet:.2f} spd={avg_spd:.2f} sz={avg_sz:.2f}{cont_s}"
        )

    if world.creatures:
        oldest = max(world.creatures, key=lambda c: c.age)
        most_fertile = max(world.creatures, key=lambda c: c.offspring)
        print()
        print(
            f"Notable individuals: oldest #{oldest.id} ({oldest.clade_id}, {oldest.guild}, "
            f"age {oldest.age}, gen {oldest.gen}); "
            f"top parent #{most_fertile.id} ({most_fertile.clade_id}, {most_fertile.offspring} offspring)"
        )

    if world.events:
        print()
        print("Recent Evolutionary & Biogeographic Events:")
        for evt in world.events[-10:]:
            et = evt["type"]
            if et == "speciation":
                c_tag = ""
                if evt.get("continent") in BIOME_PROFILES:
                    c_tag = f" on {BIOME_PROFILES[evt['continent']]['short']}"
                print(f"  t={evt['tick']:<5} SPECIATION {evt['clade']} ({evt['guild']}) split from {evt['parent']}{c_tag}")
            elif et == "extinction":
                print(f"  t={evt['tick']:<5} EXTINCTION {evt['clade']} ({evt['guild']}, peak {evt['peak_pop']})")
            elif et == "migration":
                f_name = BIOME_PROFILES.get(evt["from"], {}).get("short", str(evt["from"]))
                t_name = BIOME_PROFILES.get(evt["to"], {}).get("short", str(evt["to"]))
                badge = " [FIRST ARRIVAL]" if evt.get("first") else ""
                print(f"  t={evt['tick']:<5} MIGRATION  {evt['clade']} ({evt['guild']}) {f_name} -> {t_name}{badge}")
            elif et == "reseed":
                print(f"  t={evt['tick']:<5} RESEED     {evt['count']} dormant spores sprouted")
    return 0


def cmd_tree(args: argparse.Namespace) -> int:
    world_path = Path(args.world)
    if not world_path.exists():
        print(f"Error: {world_path} not found.", file=sys.stderr)
        return 1
    world = TerrariumWorld.load(world_path)
    use_color = supports_color(args.no_color, args.force_color)
    print(
        render_clade_tree(
            world,
            living_only=args.living,
            min_peak=max(1, args.min_peak),
            use_color=use_color,
            ascii_mode=args.ascii,
        )
    )
    return 0


def cmd_history(args: argparse.Namespace) -> int:
    world_path = Path(args.world)
    if not world_path.exists():
        print(f"Error: {world_path} not found.", file=sys.stderr)
        return 1
    world = TerrariumWorld.load(world_path)
    rows = world.history[-args.tail :] if args.tail else world.history
    is_arch = world.topology == "archipelago"
    cols: tuple[str, ...] = (
        "t", "pop", "grazer", "nomad", "omnivore", "hunter",
        "flora", "diet", "speed", "size", "h_guild",
    )
    if is_arch:
        cols = cols + ("c1", "c2", "c3", "c4", "crossings")

    if args.csv:
        print(",".join(cols))
        for snap in rows:
            print(",".join(str(snap.get(c, 0)) for c in cols))
    else:
        hdr = f"{'tick':>6} {'pop':>4} {'grz':>4} {'nom':>4} {'omn':>4} {'hnt':>4} {'flora':>6} {'diet':>5} {'spd':>5} {'sz':>5} {'H_g':>5}"
        if is_arch:
            hdr += f" {'Vrd':>4} {'Stp':>4} {'Hgh':>4} {'Bor':>4} {'xng':>4}"
        print(hdr)
        for snap in rows:
            line = (
                f"{snap['t']:>6} {snap['pop']:>4} {snap['grazer']:>4} "
                f"{snap['nomad']:>4} {snap['omnivore']:>4} {snap['hunter']:>4} "
                f"{snap['flora']:>6.1f} {snap['diet']:>5.2f} {snap['speed']:>5.2f} "
                f"{snap['size']:>5.2f} {snap.get('h_guild', 0.0):>5.2f}"
            )
            if is_arch:
                line += (
                    f" {snap.get('c1', 0):>4} {snap.get('c2', 0):>4} "
                    f"{snap.get('c3', 0):>4} {snap.get('c4', 0):>4} "
                    f"{snap.get('crossings', 0):>4}"
                )
            print(line)
    return 0


# ---------------------------------------------------------------------------
# Argument Parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="terrarium.py",
        description="Slow-motion wake-to-wake artificial life ecosystem (v2.0 Continental Archipelago).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # init
    p_init = sub.add_parser("init", help="Create a new persistent terrarium world.")
    p_init.add_argument("--world", default="world.json", help="Path to world JSON file.")
    p_init.add_argument("--journal", default="journal.md", help="Path to field biologist journal.")
    p_init.add_argument("--name", default="Genesis", help="Name for this terrarium.")
    p_init.add_argument(
        "--topology",
        choices=TOPOLOGIES,
        default=DEFAULT_TOPOLOGY,
        help="World topology: 4-continent archipelago (default, 192x96) or classic toroid (96x48).",
    )
    p_init.add_argument("--seed", type=int, default=None, help="Deterministic RNG seed.")
    p_init.add_argument("--width", type=int, default=None, help="World width in cells (defaults by topology).")
    p_init.add_argument("--height", type=int, default=None, help="World height in cells (defaults by topology).")
    p_init.add_argument("--pop", type=int, default=None, help="Initial population (defaults by topology).")
    p_init.add_argument("--max-pop", type=int, default=None, help="Population cap (defaults by topology).")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing world file.")
    p_init.add_argument("--no-journal", action="store_true", help="Do not create journal.md.")
    p_init.add_argument("--no-color", action="store_true", help="Disable ANSI colors.")
    p_init.add_argument("--force-color", action="store_true", help="Force ANSI colors.")
    p_init.add_argument("--ascii", action="store_true", help="Render plain ASCII instead of Braille.")
    p_init.set_defaults(func=cmd_init)

    # step
    p_step = sub.add_parser("step", help="Advance the terrarium by N ticks and log a dispatch.")
    p_step.add_argument("--world", default="world.json", help="Path to world JSON file.")
    p_step.add_argument("--journal", default="journal.md", help="Path to field biologist journal.")
    p_step.add_argument("--ticks", type=int, default=DEFAULT_STEP_TICKS, help="Ticks to simulate.")
    p_step.add_argument("--no-journal", action="store_true", help="Skip appending to journal.md.")
    p_step.add_argument("--no-reseed", action="store_true", help="Disable spore-bank recovery on extinction.")
    p_step.add_argument("--no-color", action="store_true", help="Disable ANSI colors.")
    p_step.add_argument("--force-color", action="store_true", help="Force ANSI colors.")
    p_step.add_argument("--ascii", action="store_true", help="Render plain ASCII instead of Braille.")
    p_step.add_argument("--quiet", action="store_true", help="Suppress terminal output.")
    p_step.set_defaults(func=cmd_step)

    # view
    p_view = sub.add_parser("view", help="Render the current terrarium state.")
    p_view.add_argument("--world", default="world.json", help="Path to world JSON file.")
    p_view.add_argument(
        "--heatmap",
        nargs="?",
        const="flora",
        default=None,
        choices=("flora", "fertility", "biome"),
        help="Render a shaded flora (default), fertility, or continental biome heatmap.",
    )
    p_view.add_argument("--no-color", action="store_true", help="Disable ANSI colors.")
    p_view.add_argument("--force-color", action="store_true", help="Force ANSI colors.")
    p_view.add_argument("--ascii", action="store_true", help="Render plain ASCII instead of Braille.")
    p_view.add_argument("--no-sparkline", action="store_true", help="Omit population sparkline.")
    p_view.set_defaults(func=cmd_view)

    # watch
    p_watch = sub.add_parser("watch", help="Run a live animated simulation in the terminal.")
    p_watch.add_argument("--world", default="world.json", help="Path to world JSON file (created in memory if absent).")
    p_watch.add_argument("--name", default="Live", help="World name if starting fresh.")
    p_watch.add_argument("--topology", choices=TOPOLOGIES, default=DEFAULT_TOPOLOGY, help="Topology if starting fresh.")
    p_watch.add_argument("--seed", type=int, default=None, help="Seed if starting fresh.")
    p_watch.add_argument("--width", type=int, default=None, help="Width if starting fresh.")
    p_watch.add_argument("--height", type=int, default=None, help="Height if starting fresh.")
    p_watch.add_argument("--fps", type=float, default=12.0, help="Target frames per second.")
    p_watch.add_argument("--ticks-per-frame", type=int, default=1, help="Simulation ticks per frame.")
    p_watch.add_argument("--max-ticks", type=int, default=None, help="Stop after N ticks (default: run until Ctrl-C).")
    p_watch.add_argument("--save", action="store_true", help="Persist updated world back to --world on exit.")
    p_watch.add_argument("--no-reseed", action="store_true", help="Disable spore-bank recovery.")
    p_watch.add_argument(
        "--heatmap",
        nargs="?",
        const="flora",
        default=None,
        choices=("flora", "fertility", "biome"),
        help="Render a shaded flora (default), fertility, or continental biome heatmap.",
    )
    p_watch.add_argument("--no-color", action="store_true", help="Disable ANSI colors.")
    p_watch.add_argument("--force-color", action="store_true", help="Force ANSI colors.")
    p_watch.add_argument("--ascii", action="store_true", help="Render plain ASCII instead of Braille.")
    p_watch.set_defaults(func=cmd_watch)

    # inspect
    p_inspect = sub.add_parser("inspect", help="Inspect trait distributions, continents, clades, and events.")
    p_inspect.add_argument("--world", default="world.json", help="Path to world JSON file.")
    p_inspect.add_argument("--top", type=int, default=8, help="Number of top clades to display.")
    p_inspect.set_defaults(func=cmd_inspect)

    # tree
    p_tree = sub.add_parser("tree", help="Render the clade phylogeny tree with lineage splits and guild shifts.")
    p_tree.add_argument("--world", default="world.json", help="Path to world JSON file.")
    p_tree.add_argument("--living", action="store_true", help="Show only living clades (plus required ancestors).")
    p_tree.add_argument("--min-peak", type=int, default=1, help="Hide extinct leaf clades with peak pop below N.")
    p_tree.add_argument("--no-color", action="store_true", help="Disable ANSI colors.")
    p_tree.add_argument("--force-color", action="store_true", help="Force ANSI colors.")
    p_tree.add_argument("--ascii", action="store_true", help="Render plain ASCII connectors and guild markers.")
    p_tree.set_defaults(func=cmd_tree)

    # history
    p_hist = sub.add_parser("history", help="Print or export population & trait time series (pipes cleanly into braille_scope).")
    p_hist.add_argument("--world", default="world.json", help="Path to world JSON file.")
    p_hist.add_argument("--csv", action="store_true", help="Output RFC-style CSV with header row.")
    p_hist.add_argument("--tail", type=int, default=0, help="Show only the last N snapshots.")
    p_hist.set_defaults(func=cmd_history)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
