#!/usr/bin/env python3
"""terrarium — Slow-motion wake-to-wake artificial life ecosystem (v5.0).

A zero-dependency Python 3 artificial life simulator designed to persist across
scheduled sessions in a compact JSON state file (`world.json`) and record
field-biologist dispatches (`journal.md`), while also supporting live terminal
watching in terminal-aware zoom/pan 2x4 Unicode Braille and shaded terrain,
biome, ocean-current, plate-tectonics, and clade-territory (`tribes`) heatmaps.

Key mechanisms (v5.0 Continental Scale + Structured Social Ecology + Zoom Viewport):
- Three deterministic topologies:
  * `archipelago` (default, 192x96): Four distinct continents linked by slender
    isthmuses, living marine seas, and Wilson-cycle plate tectonics.
  * `continent` (v5.0, 512x256 default — scalable up to 1024x512+): One vast
    multi-biome supercontinent (Verdant Heartlands, Great Golden Savanna, Amber
    Crags, Boreal North, interior alpine ridge) ~35-50x larger than an archipelago
    island, ringed by 5 classic-sized outer satellite islands & living seas.
    Supports `--max-pop 0` for purely food-limited uncapped carrying capacity!
  * `toroid` (classic 96x48): Seamless wrap-around oasis meadow.
- Structured Social Ecology (v5.0):
  * Emergent individual & group combat power scaled by body size, diet, energy,
    and nearby kin `social` teamwork (no hardcoded species scripts).
  * Herd Defense & Counter-Mobbing: cohesive social herds deter lone attackers
    into standoffs and counter-strike reckless lunges ("100 gazelles vs 1 hyena").
  * Pack Tactics & Carrion Sharing: social pack hunters coordinate kills on
    larger targets and share fresh carrion.
  * Home-Base Den Anchoring & Tactical Retreat Standoffs: independent apex
    hunters anchor home territories with home-turf defense bonuses and fall back
    toward their den when outnumbered by a rival pack ("lions vs hyenas").
- Terminal-Aware Auto-Fit & Zoom/Pan Viewport (v5.0):
  * Auto-fits current terminal dimensions (`shutil.get_terminal_size`) so frames
    never word-wrap or glitch, with `--zoom`, `--center X,Y`, `--focus CLADE`,
    `--cols`, `--rows`, `--heatmap tribes`, and live `watch` keyboard zoom/pan.
- Exact RNG & world state serialization for bit-for-bit reproducible epochs.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import shutil
import sys
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

# ---------------------------------------------------------------------------
# Constants & Encoding
# ---------------------------------------------------------------------------

VERSION = "5.0.0"
SCHEMA_VERSION = 5

TOPOLOGIES = ("archipelago", "continent", "toroid")
DEFAULT_TOPOLOGY = "archipelago"

# Classic v1 toroid dimensions & v2/v3 4x archipelago dimensions
TOROID_WIDTH = 96
TOROID_HEIGHT = 48
TOROID_INIT_POP = 48
TOROID_MAX_POP = 260

ARCHIPELAGO_WIDTH = 192
ARCHIPELAGO_HEIGHT = 96
ARCHIPELAGO_INIT_POP = 144
ARCHIPELAGO_MAX_POP = 640
ARCHIPELAGO_MARINE_INIT_POP = 80
ARCHIPELAGO_MARINE_MAX_POP = 360

# Massive supercontinent + classic satellite islands (v5.0)
CONTINENT_WIDTH = 512
CONTINENT_HEIGHT = 256
CONTINENT_INIT_POP = 320
CONTINENT_MAX_POP = 2400
CONTINENT_MARINE_INIT_POP = 120
CONTINENT_MARINE_MAX_POP = 800

HEATMAP_MODES = ("flora", "fertility", "biome", "currents", "tectonics", "tribes")
HOME_DEN_RADIUS = 8
ANSI_RE = re.compile(r"\033\[[0-9;]*m")

# Aquatic trait domain boundaries (0.0 = terrestrial, 0.5 = amphibious, 1.0 = marine)
AMPHIBIOUS_LO = 0.34
AMPHIBIOUS_HI = 0.66
SHELF_MAX_DEPTH = 2
COAST_MOIST_DEPTH = 3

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

# Plate Tectonics parameters (v4.0 Phase 3)
TECTONIC_INTERVAL = 40
WILSON_PERIOD = 4800
BASE_PLATE_SPEED = 0.0062  # ~1.24 tiles per 200-tick epoch at drift_rate=1.0
MAX_PLATE_SPEED = 0.014

# Region IDs (stored in flat bytearray for fast O(1) lookup)
REGION_WATER = 0
REGION_VERDANT = 1
REGION_STEPPE = 2
REGION_HIGHLANDS = 3
REGION_BOREAL = 4
REGION_BRIDGE = 5
REGION_OROGEN = 6

CONTINENT_IDS: tuple[int, ...] = (
    REGION_VERDANT,
    REGION_STEPPE,
    REGION_HIGHLANDS,
    REGION_BOREAL,
)

BRIDGE_PAIRS: tuple[tuple[int, int, str, float], ...] = (
    (REGION_VERDANT, REGION_STEPPE, "North Strait", 1.00),
    (REGION_VERDANT, REGION_HIGHLANDS, "West Causeway", 1.00),
    (REGION_STEPPE, REGION_BOREAL, "East Reef Spit", 0.72),
    (REGION_HIGHLANDS, REGION_BOREAL, "South Shoal", 0.95),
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
    REGION_OROGEN: {
        "name": "Suture Ridge",
        "short": "Ridge",
        "richness": 0.62,      # alpine collision mountain chain between joined plates
        "season_amp": 0.36,
        "season_phase": 0.15,
        "lat_amp": 0.16,
        "drag": 0.28,          # steep rocky mountain passes
        "cold_tax": 0.20,      # alpine altitude chill favors hardy/larger bodies
        "carrion_decay": 0.036,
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

# Guild ordering from highest visual priority to lowest (so rare apex predators
# and coastal amphibians remain visible when sharing a 2x4 Braille cell).
LAND_GUILDS: tuple[str, ...] = ("grazer", "nomad", "omnivore", "hunter")
MARINE_GUILDS: tuple[str, ...] = ("drifter", "swimmer", "benthic", "leviathan")
ALL_GUILDS: tuple[str, ...] = (
    "grazer", "nomad", "omnivore", "hunter",
    "drifter", "swimmer", "benthic", "leviathan",
    "amphibian",
)
GUILD_PRIORITY = (
    "hunter",
    "leviathan",
    "amphibian",
    "omnivore",
    "benthic",
    "nomad",
    "swimmer",
    "grazer",
    "drifter",
)
GUILD_LABELS = {
    "grazer": "Grazer",
    "nomad": "Nomad",
    "omnivore": "Omnivore",
    "hunter": "Hunter",
    "drifter": "Drifter",
    "swimmer": "Swimmer",
    "benthic": "Benthic",
    "leviathan": "Leviathan",
    "amphibian": "Amphibian",
}

ANSI_RESET = "\033[0m"
ANSI_BOLD = "\033[1m"
ANSI_DIM = "\033[2m"
ANSI_FLORA = "\033[2;32m"
ANSI_LUSH = "\033[32m"
ANSI_KELP = "\033[2;36m"
ANSI_PLANKTON = "\033[2;34m"
ANSI_WATER = "\033[2;34m"
ANSI_SHELF = "\033[36m"
ANSI_COAST = "\033[2;37m"
ANSI_BRIDGE = "\033[37m"
ANSI_OROGEN = "\033[1;37m"
ANSI_FRAME = "\033[2;37m"
TRIBE_PALETTE: tuple[str, ...] = (
    "\033[92m",  # bright green
    "\033[93m",  # bright yellow
    "\033[91m",  # bright red
    "\033[96m",  # bright cyan
    "\033[95m",  # bright magenta
    "\033[94m",  # bright blue
    "\033[33m",  # warm amber
    "\033[32m",  # forest green
    "\033[35m",  # plum
    "\033[36m",  # teal
)
TRIBE_GLYPHS_UNICODE = "●◆▲■◉◈▼▣★✦"
TRIBE_GLYPHS_ASCII = "1234567890"
GUILD_COLORS = {
    "grazer": "\033[92m",      # bright green
    "nomad": "\033[96m",       # bright cyan
    "omnivore": "\033[93m",    # bright yellow
    "hunter": "\033[91m",      # bright red
    "drifter": "\033[36m",     # seafoam cyan
    "swimmer": "\033[94m",     # pelagic bright blue
    "benthic": "\033[35m",     # reef coral/purple
    "leviathan": "\033[95m",   # apex bright magenta
    "amphibian": "\033[1;96m", # bold coastal aqua
}

# Heatmap shading ramps and high-contrast creature overlay glyphs.
HEATMAP_CHARS_UNICODE = " ░▒▓█"
HEATMAP_CHARS_ASCII = " .:-#"
HEATMAP_FLORA_COLORS = ("", "\033[2;33m", "\033[2;32m", "\033[32m", "\033[92m")
HEATMAP_MARINE_FLORA_COLORS = ("", "\033[2;34m", "\033[34m", "\033[36m", "\033[96m")
HEATMAP_FERTILITY_COLORS = ("", "\033[2;37m", "\033[2;34m", "\033[36m", "\033[32m")
HEATMAP_BIOME_CHARS_UNICODE = {
    REGION_WATER: "·",
    REGION_VERDANT: "▓",
    REGION_STEPPE: "▒",
    REGION_HIGHLANDS: "▒",
    REGION_BOREAL: "░",
    REGION_BRIDGE: "═",
    REGION_OROGEN: "█",
}
HEATMAP_BIOME_CHARS_ASCII = {
    REGION_WATER: "~",
    REGION_VERDANT: "V",
    REGION_STEPPE: "S",
    REGION_HIGHLANDS: "H",
    REGION_BOREAL: "B",
    REGION_BRIDGE: "=",
    REGION_OROGEN: "M",
}
HEATMAP_BIOME_COLORS = {
    REGION_WATER: "\033[2;34m",      # deep blue ocean
    REGION_VERDANT: "\033[32m",      # forest green
    REGION_STEPPE: "\033[33m",       # warm savanna gold
    REGION_HIGHLANDS: "\033[35m",    # terracotta/amber-magenta crags
    REGION_BOREAL: "\033[36m",       # icy boreal cyan
    REGION_BRIDGE: "\033[37m",       # pale stone bridge
    REGION_OROGEN: "\033[1;37m",     # bright alpine collision suture ridge
}

HEATMAP_GUILD_GLYPHS = {
    "grazer": "●",
    "nomad": "▸",
    "omnivore": "◆",
    "hunter": "▲",
    "drifter": "◦",
    "swimmer": "▹",
    "benthic": "◇",
    "leviathan": "▽",
    "amphibian": "✦",
}
HEATMAP_GUILD_COLORS = {
    "grazer": "\033[1;92m",
    "nomad": "\033[1;96m",
    "omnivore": "\033[1;93m",
    "hunter": "\033[1;91m",
    "drifter": "\033[1;36m",
    "swimmer": "\033[1;94m",
    "benthic": "\033[1;35m",
    "leviathan": "\033[1;95m",
    "amphibian": "\033[1;97m",
}
ASCII_GUILD_GLYPHS = {
    "grazer": "g",
    "nomad": "n",
    "omnivore": "o",
    "hunter": "H",
    "drifter": "d",
    "swimmer": "s",
    "benthic": "b",
    "leviathan": "L",
    "amphibian": "A",
}
CURRENT_ARROWS_UNICODE: dict[tuple[int, int], str] = {
    (1, 0): "→", (1, -1): "↗", (0, -1): "↑", (-1, -1): "↖",
    (-1, 0): "←", (-1, 1): "↙", (0, 1): "↓", (1, 1): "↘",
    (0, 0): "·",
}
CURRENT_ARROWS_ASCII: dict[tuple[int, int], str] = {
    (1, 0): ">", (1, -1): "/", (0, -1): "^", (-1, -1): "\\",
    (-1, 0): "<", (-1, 1): "/", (0, 1): "v", (1, 1): "\\",
    (0, 0): "~",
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

MARINE_CLADE_ROOTS: tuple[str, ...] = (
    "Naut", "Kelm", "Pelag", "Siren", "Trench", "Cora", "Brine", "Vela",
    "Manta", "Atoll", "Drift", "Abyss", "Riptide", "Benth", "Shoal", "Krill",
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


def classify_domain(aquatic: float) -> str:
    """Map continuous aquatic trait (0..1) to habitat domain: land, amphibious, or marine."""
    if aquatic < AMPHIBIOUS_LO:
        return "land"
    if aquatic > AMPHIBIOUS_HI:
        return "marine"
    return "amphibious"


def classify_guild(genome: dict[str, float], aquatic: float = 0.0) -> str:
    """Map continuous genome traits (+ aquatic domain) to an ecological guild."""
    domain = classify_domain(aquatic)
    diet = genome["diet"]
    if domain == "amphibious":
        return "amphibian"
    if domain == "marine":
        if diet > 0.62:
            return "leviathan"
        if diet >= 0.36:
            return "benthic"
        if genome["speed"] >= 0.56:
            return "swimmer"
        return "drifter"
    if diet > 0.62:
        return "hunter"
    if diet >= 0.36:
        return "omnivore"
    if genome["speed"] >= 0.58:
        return "nomad"
    return "grazer"


def genome_distance(
    g1: dict[str, float],
    g2: dict[str, float],
    aq1: float = 0.0,
    aq2: float = 0.0,
) -> float:
    """Euclidean distance across behavioral, morphological & habitat genes."""
    keys = ("speed", "sense", "diet", "size", "repro", "explore", "social")
    return math.sqrt(sum((g1[k] - g2[k]) ** 2 for k in keys) + (aq1 - aq2) ** 2)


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


def build_continent_map(
    width: int,
    height: int,
    seed: int,
) -> tuple[bytearray, list[float], list[int], list[dict[str, Any]]]:
    """Build a massive multi-biome supercontinent ringed by classic-sized outer satellite islands.

    Returns (region_grid, fertility_grid, food_caps_grid, island_specs):
      - Central supercontinent (~30-50x the area of a single archipelago island at 512x256)
        spanning Verdant Heartlands, Great Golden Savanna, Amber Crags, Boreal North,
        and a broken interior alpine spine (`REGION_OROGEN`) with navigable mountain passes.
      - 5 outer satellite islands of classic archipelago-island scale separated by open sea,
        with 2 linked by slender land bridges (`REGION_BRIDGE`) and 3 isolated in the ocean.
    """
    if width < 48 or height < 24:
        raise ValueError("Continent topology requires dimensions of at least 48x24")

    trng = random.Random(seed ^ 0x6C3A91D5)
    area = width * height
    region = bytearray(area)  # REGION_WATER (0)

    # 1. Central Supercontinent silhouette (organic multi-harmonic coastline)
    cx = 0.50 * (width - 1) + trng.uniform(-0.025, 0.025) * width
    cy = 0.50 * (height - 1) + trng.uniform(-0.025, 0.025) * height
    rx = 0.315 * width
    ry = 0.335 * height

    a2, p2 = trng.uniform(0.05, 0.12), trng.uniform(0.0, 2.0 * math.pi)
    a3, p3 = trng.uniform(0.04, 0.10), trng.uniform(0.0, 2.0 * math.pi)
    a5, p5 = trng.uniform(0.025, 0.06), trng.uniform(0.0, 2.0 * math.pi)
    a7, p7 = trng.uniform(0.015, 0.035), trng.uniform(0.0, 2.0 * math.pi)

    # Biome partition wave phases across the supercontinent interior
    bp1 = trng.uniform(0.0, 2.0 * math.pi)
    bp2 = trng.uniform(0.0, 2.0 * math.pi)
    bp3 = trng.uniform(0.0, 2.0 * math.pi)

    # Optional scenic interior lake (for larger maps) so inland shorelines exist
    has_lake = width >= 140 and height >= 70
    lake_cx = cx + trng.uniform(-0.18, 0.14) * rx
    lake_cy = cy + trng.uniform(-0.10, 0.14) * ry
    lake_rx = max(3.0, 0.065 * rx)
    lake_ry = max(2.5, 0.085 * ry)

    # Interior broken alpine spine (oriented diagonally NW->SE or NE->SW with natural passes)
    spine_slope = trng.uniform(0.45, 0.85) * (1.0 if trng.random() < 0.5 else -1.0)
    spine_off = trng.uniform(-0.08, 0.08)
    spine_half_w = max(0.022, min(0.042, 3.2 / max(1.0, min(rx, ry))))
    pass_phases = (
        trng.uniform(-0.55, -0.20),
        trng.uniform(0.15, 0.50),
    )

    mainland_tiles: list[tuple[int, int]] = []
    # Bounding box for supercontinent evaluation (fast!)
    mx0 = max(2, int(cx - rx * 1.28))
    mx1 = min(width - 3, int(cx + rx * 1.28))
    my0 = max(2, int(cy - ry * 1.28))
    my1 = min(height - 3, int(cy + ry * 1.28))

    inv_rx = 1.0 / max(1.0, rx)
    inv_ry = 1.0 / max(1.0, ry)
    inv_lrx = 1.0 / max(1.0, lake_rx)
    inv_lry = 1.0 / max(1.0, lake_ry)

    for y in range(my0, my1 + 1):
        ny = (y - cy) * inv_ry
        row_off = y * width
        sin_ny2 = math.sin(ny * 3.2 + bp2)
        for x in range(mx0, mx1 + 1):
            nx = (x - cx) * inv_rx
            r2 = nx * nx + ny * ny
            if r2 > 1.56:
                continue
            r = math.sqrt(r2)
            theta = math.atan2(ny, nx)
            limit = (
                0.96
                + a2 * math.cos(2.0 * theta + p2)
                + a3 * math.sin(3.0 * theta + p3)
                + a5 * math.cos(5.0 * theta + p5)
                + a7 * math.sin(7.0 * theta + p7)
            )
            if r > limit:
                continue
            if has_lake:
                ldx = (x - lake_cx) * inv_lrx
                ldy = (y - lake_cy) * inv_lry
                if ldx * ldx + ldy * ldy < 1.0 + 0.18 * math.sin(3.0 * math.atan2(ldy, ldx) + bp3):
                    continue

            # Assign seamless interior macro-biome
            wob_n = 0.11 * math.sin(nx * 3.5 + bp1)
            wob_e = 0.14 * sin_ny2 + 0.06 * math.cos(nx * 2.5 + bp3)
            if ny < -0.34 + wob_n:
                reg = REGION_BOREAL
            elif ny > 0.28 + 0.10 * math.cos(nx * 3.0 + bp2) and nx < 0.30 + wob_e:
                reg = REGION_HIGHLANDS
            elif nx < -0.08 + wob_e:
                reg = REGION_VERDANT
            else:
                reg = REGION_STEPPE

            # Broken interior alpine mountain spine with navigable passes
            if r < limit - 0.10:
                spine_d = abs(ny - (spine_slope * nx + spine_off))
                if spine_d < spine_half_w:
                    in_pass = any(abs(nx - pp) < 0.13 for pp in pass_phases)
                    if not in_pass and -0.68 < nx < 0.68:
                        reg = REGION_OROGEN

            region[row_off + x] = reg
            mainland_tiles.append((x, y))

    # 2. Ring of 5 outer satellite islands (classic archipelago-island scale!)
    # At 512x256, rx~24, ry~15 -> ~1,130 tiles each (matching 192x96 archipelago islands!).
    isl_rx_base = min(26.0, max(4.2, width * 0.048))
    isl_ry_base = min(16.0, max(3.2, height * 0.060))
    island_anchors = [
        ("NW Atoll", 0.11, 0.16, REGION_VERDANT, True),
        ("NE Steppe Isle", 0.89, 0.17, REGION_STEPPE, False),
        ("SW Crag Isle", 0.11, 0.84, REGION_HIGHLANDS, False),
        ("SE Frost Isle", 0.89, 0.83, REGION_BOREAL, True),
        ("Far Rim Isle", 0.93 if trng.random() < 0.5 else 0.07, 0.50, REGION_HIGHLANDS, False),
    ]
    island_specs: list[dict[str, Any]] = []
    # Quick mainland coast sample for carving bridges to 2 of the 5 outer islands
    coast_sample = mainland_tiles[:: max(1, len(mainland_tiles) // 900)] if mainland_tiles else []

    for idx_i, (iname, fx, fy, ibiome, has_bridge) in enumerate(island_anchors):
        icx = fx * (width - 1) + trng.uniform(-0.015, 0.015) * width
        icy = fy * (height - 1) + trng.uniform(-0.02, 0.02) * height
        irx = isl_rx_base * trng.uniform(0.86, 1.14)
        iry = isl_ry_base * trng.uniform(0.86, 1.14)
        ia2, ip2 = trng.uniform(0.06, 0.15), trng.uniform(0.0, 2.0 * math.pi)
        ia3, ip3 = trng.uniform(0.04, 0.12), trng.uniform(0.0, 2.0 * math.pi)

        ix0 = max(2, int(icx - irx * 1.3))
        ix1 = min(width - 3, int(icx + irx * 1.3))
        iy0 = max(2, int(icy - iry * 1.3))
        iy1 = min(height - 3, int(icy + iry * 1.3))
        isl_tiles: list[tuple[int, int]] = []

        # Keep at least a 3-tile clear channel from the supercontinent before bridges
        pad = max(2, int(round(width * 0.008)))
        for y in range(iy0, iy1 + 1):
            ny = (y - icy) / max(1.0, iry)
            row_off = y * width
            for x in range(ix0, ix1 + 1):
                if region[row_off + x] != REGION_WATER:
                    continue
                nx = (x - icx) / max(1.0, irx)
                r = math.hypot(nx, ny)
                th = math.atan2(ny, nx)
                lim = 0.94 + ia2 * math.cos(2.0 * th + ip2) + ia3 * math.sin(3.0 * th + ip3)
                if r <= lim:
                    # Ensure open-water moat between island and supercontinent
                    mnx = (x - cx) * inv_rx
                    mny = (y - cy) * inv_ry
                    mr = math.hypot(mnx, mny)
                    mth = math.atan2(mny, mnx)
                    mlim = (
                        0.96
                        + a2 * math.cos(2.0 * mth + p2)
                        + a3 * math.sin(3.0 * mth + p3)
                        + a5 * math.cos(5.0 * mth + p5)
                        + a7 * math.sin(7.0 * mth + p7)
                    )
                    if mr > mlim + max(0.06, (pad + 1.5) / max(1.0, min(rx, ry))):
                        region[row_off + x] = ibiome
                        isl_tiles.append((x, y))

        if len(isl_tiles) < 8:
            # Fallback tiny island core at (icx, icy)
            cx_i = max(2, min(width - 3, int(round(icx))))
            cy_i = max(2, min(height - 3, int(round(icy))))
            for dy in (-1, 0, 1):
                for dx in (-2, -1, 0, 1, 2):
                    tx, ty = cx_i + dx, cy_i + dy
                    if 1 <= tx < width - 1 and 1 <= ty < height - 1 and region[ty * width + tx] == REGION_WATER:
                        region[ty * width + tx] = ibiome
                        isl_tiles.append((tx, ty))

        island_specs.append({
            "name": iname,
            "biome": ibiome,
            "cx": round(icx, 1),
            "cy": round(icy, 1),
            "tiles": len(isl_tiles),
            "bridged": has_bridge,
        })

        # Carve a slender sandbar bridge for selected islands
        if has_bridge and isl_tiles and coast_sample:
            isample = isl_tiles[:: max(1, len(isl_tiles) // 60)]
            best_p = min(
                ((ia, ma) for ia in isample for ma in coast_sample),
                key=lambda pp: (pp[0][0] - pp[1][0]) ** 2 + (pp[0][1] - pp[1][1]) ** 2,
            )
            carve_dynamic_bridge(
                region,
                [0.0] * area,  # fertility computed uniformly below
                [0] * area,
                width,
                height,
                best_p[0][0],
                best_p[0][1],
                best_p[1][0],
                best_p[1][1],
                seed=seed,
                salt=0x8831A41 ^ (idx_i * 0x1B2C3D),
                thicken_prob=0.14,
            )

    # 3. Fast precomputed harmonic + localized oasis fertility across all land tiles
    phase_x = trng.uniform(0.0, 2.0 * math.pi)
    phase_y = trng.uniform(0.0, 2.0 * math.pi)
    phase_x2 = trng.uniform(0.0, 2.0 * math.pi)
    phase_y2 = trng.uniform(0.0, 2.0 * math.pi)

    sin_x1 = [math.sin(2.0 * math.pi * x / width * 5.0 + phase_x) for x in range(width)]
    cos_y1 = [math.cos(2.0 * math.pi * y / height * 4.0 + phase_y) for y in range(height)]
    sin_x2 = [math.sin(2.0 * math.pi * x / width * 11.0 + phase_x2) for x in range(width)]
    cos_y2 = [math.cos(2.0 * math.pi * y / height * 9.0 + phase_y2) for y in range(height)]

    # Seed localized fertile river valleys / watering holes across the supercontinent
    oases: list[tuple[float, float, float, float, float]] = []
    for _ in range(10):
        ox = trng.uniform(cx - 0.85 * rx, cx + 0.85 * rx)
        oy = trng.uniform(cy - 0.85 * ry, cy + 0.85 * ry)
        orx = trng.uniform(0.09 * rx, 0.22 * rx)
        ory = trng.uniform(0.10 * ry, 0.24 * ry)
        ostrength = trng.uniform(0.55, 0.95)
        oases.append((ox, oy, orx, ory, ostrength))

    fertility = [0.0] * area
    caps = [0] * area

    for y in range(height):
        row_off = y * width
        cy1 = cos_y1[y]
        cy2 = cos_y2[y]
        # Pre-filter oases whose vertical envelope covers row y
        row_oases = [
            (ox, (y - oy) / ory, 1.0 / orx, ostrength)
            for ox, oy, orx, ory, ostrength in oases
            if abs(y - oy) < 2.8 * ory
        ]
        for x in range(width):
            idx = row_off + x
            reg = region[idx]
            if reg == REGION_WATER:
                continue
            if reg == REGION_BRIDGE:
                fert = clamp(0.11 + 0.03 * sin_x2[x] * cy2, 0.08, 0.16)
                fertility[idx] = fert
                caps[idx] = max(3, min(6, int(round(3 + 16 * fert))))
                continue

            wave = 0.20 * sin_x1[x] * cy1 + 0.11 * sin_x2[x] * cy2
            val = 0.44 + wave
            for ox, dy_n, inv_orx, ostrength in row_oases:
                dx_n = (x - ox) * inv_orx
                if abs(dx_n) < 2.8:
                    d2 = dx_n * dx_n + dy_n * dy_n
                    if d2 < 7.84:
                        val += ostrength * math.exp(-0.5 * d2)

            if reg == REGION_VERDANT:
                fert = clamp(0.30 + 0.62 * clamp(val / 1.30), 0.24, 1.0)
                cap = max(11, min(MAX_FOOD, int(round(11 + (MAX_FOOD - 11) * fert))))
            elif reg == REGION_STEPPE:
                fert = clamp(0.18 + 0.60 * clamp(val / 1.25), 0.14, 0.88)
                cap = max(7, min(MAX_FOOD, int(round(7 + (MAX_FOOD - 9) * fert))))
            elif reg == REGION_HIGHLANDS:
                norm = clamp(val / 1.38)
                fert = clamp(0.09 + 0.85 * (norm ** 1.48), 0.09, 0.96)
                cap = max(4, min(MAX_FOOD, int(round(4 + (MAX_FOOD - 5) * fert))))
            elif reg == REGION_OROGEN:
                fert = clamp(0.14 + 0.34 * clamp(val / 1.30), 0.10, 0.50)
                cap = max(5, min(16, int(round(5 + 18 * fert))))
            else:  # REGION_BOREAL
                norm = clamp(val / 1.35)
                fert = clamp(0.11 + 0.78 * (norm ** 1.30), 0.11, 0.92)
                cap = max(5, min(MAX_FOOD, int(round(5 + (MAX_FOOD - 6) * fert))))

            fertility[idx] = fert
            caps[idx] = cap

    return region, fertility, caps, island_specs


def build_plate_templates(
    width: int,
    height: int,
    seed: int,
    base_region: bytearray | None = None,
    base_fertility: list[float] | None = None,
    base_caps: list[int] | None = None,
) -> dict[str, Any]:
    """Extract per-continent plate masks, bounding boxes, and bridge anchor templates.

    Derived directly from `build_archipelago_map(width, height, seed)` so that at
    zero tectonic displacement (`ix=0, iy=0`, all 4 bridges intact, no calved islands)
    re-compositing the plates reproduces the exact v3.0 terrain bit-for-bit.
    """
    if base_region is None or base_fertility is None or base_caps is None:
        base_region, base_fertility, base_caps = build_archipelago_map(width, height, seed)

    plate_cells: dict[int, list[tuple[int, int, float, int]]] = {cid: [] for cid in CONTINENT_IDS}
    plate_xy_sets: dict[int, set[tuple[int, int]]] = {cid: set() for cid in CONTINENT_IDS}

    for y in range(height):
        row_off = y * width
        for x in range(width):
            idx = row_off + x
            reg = base_region[idx]
            if reg in plate_cells:
                plate_cells[reg].append((x, y, base_fertility[idx], base_caps[idx]))
                plate_xy_sets[reg].add((x, y))

    plate_bounds: dict[int, tuple[int, int, int, int]] = {}
    plate_centroids: dict[int, tuple[float, float]] = {}
    for cid in CONTINENT_IDS:
        cells = plate_cells[cid]
        xs = [c[0] for c in cells]
        ys = [c[1] for c in cells]
        plate_bounds[cid] = (min(xs), max(xs), min(ys), max(ys))
        plate_centroids[cid] = (sum(xs) / len(xs), sum(ys) / len(ys))

    # Partition initial REGION_BRIDGE connected components by the continent pair they touch.
    visited_b: set[int] = set()
    bridge_tiles_by_pair: dict[str, list[tuple[int, int, float, int]]] = {
        f"{a}-{b}": [] for a, b, _, _ in BRIDGE_PAIRS
    }
    bridge_anchors: dict[str, tuple[tuple[int, int], tuple[int, int]]] = {}
    valid_pair_keys = set(bridge_tiles_by_pair.keys())

    for idx, reg in enumerate(base_region):
        if reg != REGION_BRIDGE or idx in visited_b:
            continue
        comp: list[int] = []
        touched: dict[int, list[tuple[int, int]]] = {}
        q: deque[int] = deque([idx])
        visited_b.add(idx)
        while q:
            cur = q.popleft()
            comp.append(cur)
            cx, cy = cur % width, cur // width
            for dx, dy in MOORE_DIRS:
                nx, ny = cx + dx, cy + dy
                if 0 <= nx < width and 0 <= ny < height:
                    nidx = ny * width + nx
                    nreg = base_region[nidx]
                    if nreg == REGION_BRIDGE and nidx not in visited_b:
                        visited_b.add(nidx)
                        q.append(nidx)
                    elif nreg in plate_cells:
                        touched.setdefault(nreg, []).append((nx, ny))
        cids_hit = sorted(touched.keys())
        pair_key: str | None = None
        if len(cids_hit) == 2 and f"{cids_hit[0]}-{cids_hit[1]}" in valid_pair_keys:
            pair_key = f"{cids_hit[0]}-{cids_hit[1]}"
        else:
            # Fallback for tiny maps where two bridges might touch: pick closest pair midpoint.
            mx = sum(i % width for i in comp) / len(comp)
            my = sum(i // width for i in comp) / len(comp)
            best_pk = None
            best_d = 1e18
            for a, b, _, _ in BRIDGE_PAIRS:
                ca = plate_centroids[a]
                cb = plate_centroids[b]
                pmx, pmy = 0.5 * (ca[0] + cb[0]), 0.5 * (ca[1] + cb[1])
                d2 = (mx - pmx) ** 2 + (my - pmy) ** 2
                if d2 < best_d:
                    best_d = d2
                    best_pk = f"{a}-{b}"
            pair_key = best_pk
        if pair_key is not None:
            for bidx in comp:
                bx, by = bidx % width, bidx // width
                bridge_tiles_by_pair[pair_key].append((bx, by, base_fertility[bidx], base_caps[bidx]))
            a_id, b_id = (int(p) for p in pair_key.split("-"))
            if a_id in touched and b_id in touched and pair_key not in bridge_anchors:
                # Pick closest pair of touching coastal anchors across the strait.
                ta = touched[a_id]
                tb = touched[b_id]
                best_pair = min(
                    ((pa, pb) for pa in ta for pb in tb),
                    key=lambda pp: (pp[0][0] - pp[1][0]) ** 2 + (pp[0][1] - pp[1][1]) ** 2,
                )
                bridge_anchors[pair_key] = best_pair

    bridge_specs: dict[str, dict[str, Any]] = {}
    for pair_idx, (a, b, bname, stretch_scale) in enumerate(BRIDGE_PAIRS):
        pk = f"{a}-{b}"
        if pk in bridge_anchors:
            aa, ab = bridge_anchors[pk]
        else:
            ca = plate_centroids[a]
            cb = plate_centroids[b]
            midx, midy = 0.5 * (ca[0] + cb[0]), 0.5 * (ca[1] + cb[1])
            aa = min(plate_xy_sets[a], key=lambda p: (p[0] - midx) ** 2 + (p[1] - midy) ** 2)
            ab = min(plate_xy_sets[b], key=lambda p: (p[0] - midx) ** 2 + (p[1] - midy) ** 2)
        base_gap = math.hypot(ab[0] - aa[0], ab[1] - aa[1])
        bridge_specs[pk] = {
            "pair": (a, b),
            "name": bname,
            "stretch_scale": stretch_scale,
            "anchor_a": aa,
            "anchor_b": ab,
            "base_gap": base_gap,
            "salt": 0x4D2A91B7 ^ (pair_idx * 0x1F3D5B79),
            "thicken_prob": 0.08 if (a == REGION_STEPPE and b == REGION_BOREAL) else 0.18,
            "initial_tiles": bridge_tiles_by_pair[pk],
        }

    return {
        "plate_cells": plate_cells,
        "plate_bounds": plate_bounds,
        "plate_centroids": plate_centroids,
        "bridge_specs": bridge_specs,
    }


def carve_dynamic_bridge(
    region: bytearray,
    fertility: list[float],
    caps: list[int],
    width: int,
    height: int,
    ax: int,
    ay: int,
    bx: int,
    by: int,
    seed: int,
    salt: int,
    thicken_prob: float = 0.16,
) -> list[int]:
    """Deterministically carve a 4-connected meandering shoal bridge between two anchors."""
    brng = random.Random(seed ^ salt)
    dist = max(1, int(math.ceil(math.hypot(bx - ax, by - ay))))
    steps = max(dist * 2, 4)
    hypot_ab = max(1e-6, math.hypot(bx - ax, by - ay))
    ux = -(by - ay) / hypot_ab
    uy = (bx - ax) / hypot_ab
    bend_amp = max(0.6, min(2.2, hypot_ab * 0.14))
    bend_dir = 1.0 if brng.random() < 0.5 else -1.0
    phase_x = brng.uniform(0.0, 2.0 * math.pi)
    carved: list[int] = []

    prev_x, prev_y = ax, ay
    for i in range(steps + 1):
        t = i / steps
        wobble = bend_dir * bend_amp * math.sin(math.pi * t)
        px = max(1, min(width - 2, int(round(ax + (bx - ax) * t + ux * wobble))))
        py = max(1, min(height - 2, int(round(ay + (by - ay) * t + uy * wobble))))
        cx_cur, cy_cur = prev_x, prev_y
        while cx_cur != px or cy_cur != py:
            if abs(px - cx_cur) >= abs(py - cy_cur):
                cx_cur += 1 if px > cx_cur else -1
            else:
                cy_cur += 1 if py > cy_cur else -1
            idx = cy_cur * width + cx_cur
            if region[idx] == REGION_WATER:
                region[idx] = REGION_BRIDGE
                wob = 0.03 * math.sin(0.6 * cx_cur + 0.5 * cy_cur + phase_x)
                fert = clamp(0.11 + wob, 0.08, 0.16)
                fertility[idx] = fert
                caps[idx] = max(3, min(6, int(round(3 + 16 * fert))))
                carved.append(idx)
                if brng.random() < thicken_prob:
                    nx = cx_cur + (0 if abs(bx - ax) > abs(by - ay) else 1)
                    ny = cy_cur + (1 if abs(bx - ax) > abs(by - ay) else 0)
                    if 1 <= nx < width - 1 and 1 <= ny < height - 1:
                        nidx = ny * width + nx
                        if region[nidx] == REGION_WATER:
                            region[nidx] = REGION_BRIDGE
                            fertility[nidx] = fert
                            caps[nidx] = caps[idx]
                            carved.append(nidx)
        prev_x, prev_y = px, py
    return carved


def vector_compass(vx: float, vy: float) -> tuple[str, tuple[int, int]]:
    """Convert a 2D drift vector into a compact compass label and (-1/0/1) arrow key."""
    mag = math.hypot(vx, vy)
    if mag < 1e-6:
        return "·", (0, 0)
    nx = vx / mag
    ny = vy / mag
    ax = 1 if nx > 0.38 else (-1 if nx < -0.38 else 0)
    ay = 1 if ny > 0.38 else (-1 if ny < -0.38 else 0)
    labels = {
        (1, 0): "E", (1, -1): "NE", (0, -1): "N", (-1, -1): "NW",
        (-1, 0): "W", (-1, 1): "SW", (0, 1): "S", (1, 1): "SE", (0, 0): "·",
    }
    return labels[(ax, ay)], (ax, ay)


def build_marine_map(
    width: int,
    height: int,
    seed: int,
    region: bytearray,
) -> tuple[bytearray, bytearray, list[float], list[int], list[float], list[float]]:
    """Build deterministic bathymetry, coastal moisture distance, kelp fertility & gyre currents.

    Returns (water_depth, land_depth, marine_fertility, marine_caps, cur_x, cur_y):
      - water_depth[i] == 0 on land/bridges; 1..2 = coastal shelf kelp reefs; >=3 = pelagic sea
      - land_depth[i] == 0 in water; 1..3 = humid coastal shore; >=4 = dry continental interior
      - marine_fertility / marine_caps are 0 on land tiles and positive in REGION_WATER
      - (cur_x, cur_y) form a deterministic swirling gyre vector field over ocean tiles
    """
    area = width * height
    depth = bytearray(area)
    land_depth = bytearray(area)
    dist = [-1] * area
    ldist = [-1] * area
    q: deque[int] = deque()
    lq: deque[int] = deque()

    # Multi-source BFS from land->water (water_depth) and water->land (land_depth).
    for idx, reg in enumerate(region):
        if reg != REGION_WATER:
            dist[idx] = 0
            q.append(idx)
        else:
            ldist[idx] = 0
            lq.append(idx)

    while q:
        cur = q.popleft()
        d_next = dist[cur] + 1
        cx = cur % width
        cy = cur // width
        for dx, dy in MOORE_DIRS:
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < width and 0 <= ny < height:
                nidx = ny * width + nx
                if dist[nidx] == -1:
                    dist[nidx] = d_next
                    depth[nidx] = min(255, d_next)
                    q.append(nidx)

    while lq:
        cur = lq.popleft()
        d_next = ldist[cur] + 1
        cx = cur % width
        cy = cur // width
        for dx, dy in MOORE_DIRS:
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < width and 0 <= ny < height:
                nidx = ny * width + nx
                if ldist[nidx] == -1:
                    ldist[nidx] = d_next
                    land_depth[nidx] = min(255, d_next)
                    lq.append(nidx)

    mrng = random.Random(seed ^ 0x71C3A5E9)
    phase_a = mrng.uniform(0.0, 2.0 * math.pi)
    phase_b = mrng.uniform(0.0, 2.0 * math.pi)
    gyre_dir = 1.0 if mrng.random() < 0.5 else -1.0

    # Seeded pelagic upwelling plumes in open channels & outer sea.
    plumes: list[tuple[float, float, float, float, float]] = []
    for _ in range(5):
        px = mrng.uniform(0.08 * width, 0.92 * width)
        py = mrng.uniform(0.08 * height, 0.92 * height)
        rx = mrng.uniform(0.10 * width, 0.22 * width)
        ry = mrng.uniform(0.12 * height, 0.24 * height)
        strength = mrng.uniform(0.35, 0.72)
        plumes.append((px, py, rx, ry, strength))

    m_fert = [0.0] * area
    m_caps = [0] * area
    cur_x = [0.0] * area
    cur_y = [0.0] * area

    mid_x = 0.5 * (width - 1)
    mid_y = 0.5 * (height - 1)
    inv_w = 1.0 / max(1.0, float(width))
    inv_h = 1.0 / max(1.0, float(height))

    for y in range(height):
        yn = 2.0 * math.pi * y * inv_h
        row_off = y * width
        for x in range(width):
            idx = row_off + x
            if region[idx] != REGION_WATER:
                continue
            d = depth[idx]
            xn = 2.0 * math.pi * x * inv_w
            wave = 0.14 * math.sin(xn * 3.0 + phase_a) * math.cos(yn * 2.0 + phase_b)
            upwell = 0.0
            for px, py, rx, ry, strength in plumes:
                d2 = ((x - px) / rx) ** 2 + ((y - py) / ry) ** 2
                upwell += strength * math.exp(-0.5 * d2)

            if d <= SHELF_MAX_DEPTH:
                # Nutrient-rich coastal shelf kelp beds & tidal shoals
                shelf_bonus = 0.56 if d == 1 else 0.42
                fert = clamp(shelf_bonus + 0.28 * clamp(upwell) + wave, 0.34, 0.95)
                cap = max(12, min(MAX_FOOD, int(round(12 + (MAX_FOOD - 14) * fert))))
            else:
                # Open pelagic sea: lower baseline, punctuated by upwelling plumes
                fert = clamp(0.16 + 0.46 * clamp(upwell) + wave * 0.8, 0.11, 0.72)
                cap = max(6, min(MAX_FOOD, int(round(6 + (MAX_FOOD - 12) * fert))))
            m_fert[idx] = fert
            m_caps[idx] = cap

            # Swirling basin gyre + quadrant counter-eddies
            rx_c = (x - mid_x) * inv_w
            ry_c = (y - mid_y) * inv_h
            # Tangential gyre flow around the archipelago center
            gx = -ry_c * gyre_dir
            gy = rx_c * gyre_dir
            # Add harmonic channel currents through the central cross-straits
            gx += 0.28 * math.cos(yn * 2.0 + phase_a)
            gy += 0.28 * math.sin(xn * 2.0 + phase_b)
            mag = math.hypot(gx, gy)
            if mag > 1e-6:
                # Shelf currents are slightly gentler due to coastal friction
                scale = 0.65 if d <= SHELF_MAX_DEPTH else 0.95
                cur_x[idx] = (gx / mag) * scale
                cur_y[idx] = (gy / mag) * scale

    return depth, land_depth, m_fert, m_caps, cur_x, cur_y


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
    aquatic: float = 0.0
    home_x: int = -1
    home_y: int = -1
    alert: int = 0
    alive: bool = True

    def __post_init__(self) -> None:
        if self.home_x < 0:
            self.home_x = self.x
        if self.home_y < 0:
            self.home_y = self.y

    @property
    def domain(self) -> str:
        return classify_domain(self.aquatic)

    @property
    def guild(self) -> str:
        return classify_guild(self.genome, self.aquatic)

    @property
    def max_energy(self) -> float:
        # Larger bodies and carnivorous builds carry proportionally higher fat/glycogen reserves.
        # Marine buoyancy supports slightly larger lipid reserves in large swimmers/drifters.
        buoy = 8.0 * self.genome["size"] if self.aquatic > AMPHIBIOUS_HI else 0.0
        return 46.0 + 82.0 * self.genome["size"] + 10.0 * self.genome["diet"] + buoy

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
        if self.aquatic != 0.0:
            d["aquatic"] = self.aquatic
        if self.home_x != self.x or self.home_y != self.y:
            d["home_x"] = self.home_x
            d["home_y"] = self.home_y
        if self.alert > 0:
            d["alert"] = self.alert
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Creature":
        x = int(data["x"])
        y = int(data["y"])
        return cls(
            id=int(data["id"]),
            x=x,
            y=y,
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
            aquatic=float(data.get("aquatic", 0.0)),
            home_x=int(data.get("home_x", x)),
            home_y=int(data.get("home_y", y)),
            alert=int(data.get("alert", 0)),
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
    founder_aquatic: float = 0.0

    @property
    def domain(self) -> str:
        return classify_domain(self.founder_aquatic)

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
        if self.founder_aquatic != 0.0:
            d["founder_aquatic"] = self.founder_aquatic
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
            founder_aquatic=float(data.get("founder_aquatic", 0.0)),
        )


@dataclass
class TectonicPlate:
    """State of one moving continental tectonic plate."""
    plate_id: int
    ox: float = 0.0
    oy: float = 0.0
    ix: int = 0
    iy: int = 0
    vx: float = 0.0
    vy: float = 0.0
    total_drift: float = 0.0
    calved: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "plate_id": self.plate_id,
            "ox": self.ox,
            "oy": self.oy,
            "ix": self.ix,
            "iy": self.iy,
            "vx": self.vx,
            "vy": self.vy,
            "total_drift": self.total_drift,
            "calved": self.calved,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TectonicPlate":
        return cls(
            plate_id=int(data["plate_id"]),
            ox=float(data.get("ox", 0.0)),
            oy=float(data.get("oy", 0.0)),
            ix=int(data.get("ix", 0)),
            iy=int(data.get("iy", 0)),
            vx=float(data.get("vx", 0.0)),
            vy=float(data.get("vy", 0.0)),
            total_drift=float(data.get("total_drift", 0.0)),
            calved=bool(data.get("calved", False)),
        )


@dataclass
class CalvedIsland:
    """A detached coastal peninsula fragment drifting independently as a micro-island."""
    island_id: str
    parent_plate: int
    origin_tick: int
    tiles: list[tuple[int, int]]
    ox: float
    oy: float
    ix: int
    iy: int
    vx: float
    vy: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "island_id": self.island_id,
            "parent_plate": self.parent_plate,
            "origin_tick": self.origin_tick,
            "tiles": [[x, y] for x, y in self.tiles],
            "ox": self.ox,
            "oy": self.oy,
            "ix": self.ix,
            "iy": self.iy,
            "vx": self.vx,
            "vy": self.vy,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CalvedIsland":
        return cls(
            island_id=str(data["island_id"]),
            parent_plate=int(data["parent_plate"]),
            origin_tick=int(data["origin_tick"]),
            tiles=[(int(p[0]), int(p[1])) for p in data.get("tiles", [])],
            ox=float(data.get("ox", 0.0)),
            oy=float(data.get("oy", 0.0)),
            ix=int(data.get("ix", 0)),
            iy=int(data.get("iy", 0)),
            vx=float(data.get("vx", 0.0)),
            vy=float(data.get("vy", 0.0)),
        )


@dataclass
class TectonicState:
    """Full serializable state of the 4-plate Wilson-cycle tectonic system."""
    plates: dict[int, TectonicPlate]
    bridge_intact: dict[str, bool]
    active_collisions: list[list[int]] = field(default_factory=list)
    calved_islands: list[CalvedIsland] = field(default_factory=list)
    drift_rate: float = 1.0
    tectonic_interval: int = TECTONIC_INTERVAL
    pulses: int = 0
    total_rifts: int = 0
    total_bridges_formed: int = 0
    total_collisions: int = 0
    total_calvings: int = 0
    next_island_num: int = 1
    origin_tick: int = 0

    def total_drift_distance(self) -> float:
        return sum(p.total_drift for p in self.plates.values())

    def intact_bridge_count(self) -> int:
        welded = {f"{p[0]}-{p[1]}" for p in self.active_collisions}
        return sum(1 for k, v in self.bridge_intact.items() if v and k not in welded)

    def to_dict(self) -> dict[str, Any]:
        return {
            "plates": {str(pid): p.to_dict() for pid, p in sorted(self.plates.items())},
            "bridge_intact": dict(self.bridge_intact),
            "active_collisions": [list(pair) for pair in self.active_collisions],
            "calved_islands": [isl.to_dict() for isl in self.calved_islands],
            "drift_rate": self.drift_rate,
            "tectonic_interval": self.tectonic_interval,
            "pulses": self.pulses,
            "total_rifts": self.total_rifts,
            "total_bridges_formed": self.total_bridges_formed,
            "total_collisions": self.total_collisions,
            "total_calvings": self.total_calvings,
            "next_island_num": self.next_island_num,
            "origin_tick": self.origin_tick,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TectonicState":
        plates = {
            int(pid): TectonicPlate.from_dict(pdata)
            for pid, pdata in data["plates"].items()
        }
        bridge_intact = {
            str(k): bool(v)
            for k, v in data.get("bridge_intact", {f"{a}-{b}": True for a, b, _, _ in BRIDGE_PAIRS}).items()
        }
        return cls(
            plates=plates,
            bridge_intact=bridge_intact,
            active_collisions=[[int(p[0]), int(p[1])] for p in data.get("active_collisions", [])],
            calved_islands=[CalvedIsland.from_dict(i) for i in data.get("calved_islands", [])],
            drift_rate=float(data.get("drift_rate", 1.0)),
            tectonic_interval=int(data.get("tectonic_interval", TECTONIC_INTERVAL)),
            pulses=int(data.get("pulses", 0)),
            total_rifts=int(data.get("total_rifts", 0)),
            total_bridges_formed=int(data.get("total_bridges_formed", 0)),
            total_collisions=int(data.get("total_collisions", 0)),
            total_calvings=int(data.get("total_calvings", 0)),
            next_island_num=int(data.get("next_island_num", 1)),
            origin_tick=int(data.get("origin_tick", 0)),
        )


def build_initial_tectonic_state(
    seed: int,
    drift_rate: float = 1.0,
    tectonic_interval: int = TECTONIC_INTERVAL,
    origin_tick: int = 0,
) -> TectonicState:
    """Create deterministic initial plate velocities for a 4-continent Wilson cycle."""
    prng = random.Random(seed ^ 0x5E4C71A3)
    # Seeded shear + divergence/convergence bias: two adjacent plates drift apart
    # (straining slender isthmuses early) while an opposing pair drifts obliquely inward.
    base_angles = {
        REGION_VERDANT: math.radians(prng.uniform(-35.0, 25.0)),     # gently E/NE (toward Steppe or N)
        REGION_STEPPE: math.radians(prng.uniform(-120.0, -55.0)),    # gently N/NW (stretching East Reef Spit!)
        REGION_HIGHLANDS: math.radians(prng.uniform(115.0, 175.0)),  # gently W/SW (opening West Causeway)
        REGION_BOREAL: math.radians(prng.uniform(35.0, 95.0)),       # gently SE/S (widening East Reef Spit!)
    }
    plates: dict[int, TectonicPlate] = {}
    for cid in CONTINENT_IDS:
        spd = BASE_PLATE_SPEED * drift_rate * prng.uniform(0.85, 1.18)
        ang = base_angles[cid]
        plates[cid] = TectonicPlate(
            plate_id=cid,
            vx=math.cos(ang) * spd,
            vy=math.sin(ang) * spd,
        )
    bridge_intact = {f"{a}-{b}": True for a, b, _, _ in BRIDGE_PAIRS}
    return TectonicState(
        plates=plates,
        bridge_intact=bridge_intact,
        drift_rate=drift_rate,
        tectonic_interval=max(1, int(tectonic_interval)),
        origin_tick=origin_tick,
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
    # Marine ecosystem telemetry (v3.0)
    start_marine_pop: int = 0
    end_marine_pop: int = 0
    start_marine_guilds: dict[str, int] = field(default_factory=dict)
    end_marine_guilds: dict[str, int] = field(default_factory=dict)
    marine_predation_kills: int = 0
    marine_scavenge_meals: int = 0
    amphibious_crossings: int = 0
    habitat_shifts: list[dict[str, Any]] = field(default_factory=list)
    marine_reseeds: list[int] = field(default_factory=list)
    # Plate Tectonics telemetry (v4.0)
    tectonic_shifts: int = 0
    tectonic_rifts: list[dict[str, Any]] = field(default_factory=list)
    tectonic_bridges: list[dict[str, Any]] = field(default_factory=list)
    tectonic_collisions: list[dict[str, Any]] = field(default_factory=list)
    tectonic_calvings: list[dict[str, Any]] = field(default_factory=list)
    # Structured Social Ecology telemetry (v5.0)
    standoffs: int = 0
    herd_repels: int = 0
    pack_kills: int = 0
    skirmishes: int = 0


# ---------------------------------------------------------------------------
# World Simulation Engine
# ---------------------------------------------------------------------------

class TerrariumWorld:
    """Self-contained artificial life world (archipelago + marine + tectonics or toroid) with lossless JSON."""

    def __init__(
        self,
        name: str,
        seed: int,
        width: int = TOROID_WIDTH,
        height: int = TOROID_HEIGHT,
        max_pop: int = TOROID_MAX_POP,
        topology: str = "toroid",
        marine: bool = False,
        marine_max_pop: int | None = None,
        tectonics: bool = False,
        drift_rate: float = 1.0,
        tectonic_interval: int = TECTONIC_INTERVAL,
        tectonics_state: TectonicState | None = None,
    ) -> None:
        if topology not in TOPOLOGIES:
            raise ValueError(f"Unsupported topology: {topology!r} (expected one of {TOPOLOGIES})")
        if topology == "archipelago":
            if width < 24 or height < 12:
                raise ValueError("Archipelago dimensions must be at least 24x12")
        elif topology == "continent":
            if tectonics:
                raise ValueError("Plate tectonics is currently supported only in 'archipelago' topology")
            if width < 48 or height < 24:
                raise ValueError("Continent dimensions must be at least 48x24")
        else:
            if marine:
                raise ValueError("Marine ecosystem requires 'archipelago' or 'continent' topology")
            if tectonics:
                raise ValueError("Plate tectonics requires 'archipelago' topology")
            if width < 8 or height < 8:
                raise ValueError("World dimensions must be at least 8x8")

        self.name = name
        self.seed = seed
        self.width = width
        self.height = height
        self.max_pop = max(0, int(max_pop))  # 0 = uncapped (purely food-limited!)
        self.topology = topology
        self.has_ocean = topology in ("archipelago", "continent")
        self.marine = bool(marine)
        self.tectonics = bool(tectonics)
        self.tectonics_state: TectonicState | None = None
        self.plate_templates: dict[str, Any] | None = None
        self.island_specs: list[dict[str, Any]] = []
        self.base_fert_lookup: dict[int, dict[tuple[int, int], tuple[float, int]]] = {}
        self.plate_owner: list[int] = [0] * (width * height)
        self.tick = 0
        self.epoch = 0
        self.next_creature_id = 1
        self.next_clade_num = 1
        self.total_crossings = 0
        self.total_amphibious_crossings = 0
        self.total_standoffs = 0
        self.total_herd_repels = 0
        self.total_pack_kills = 0
        self.total_skirmishes = 0
        self.rng = random.Random(seed)

        if topology == "archipelago":
            self.region, self.fertility, self.food_caps = build_archipelago_map(width, height, seed)
            self.plate_templates = build_plate_templates(
                width, height, seed, self.region, self.fertility, self.food_caps
            )
            self.base_fert_lookup = {
                cid: {(x, y): (fert, cap) for x, y, fert, cap in cells}
                for cid, cells in self.plate_templates["plate_cells"].items()
            }
            self.plate_owner = [r if r in CONTINENT_IDS else 0 for r in self.region]
            (
                self.water_depth,
                self.land_depth,
                self.marine_fertility,
                self.marine_caps,
                self.cur_x,
                self.cur_y,
            ) = build_marine_map(width, height, seed, self.region)
            self.land_indices = [i for i, r in enumerate(self.region) if r != REGION_WATER]
            self.water_indices = [i for i, r in enumerate(self.region) if r == REGION_WATER]
            self.shelf_indices = [i for i in self.water_indices if self.water_depth[i] <= SHELF_MAX_DEPTH]
            self.pelagic_indices = [i for i in self.water_indices if self.water_depth[i] > SHELF_MAX_DEPTH]
            self.continent_indices: dict[int, list[int]] = {
                cid: [i for i, r in enumerate(self.region) if r == cid]
                for cid in CONTINENT_IDS
            }
            default_m_max = (
                ARCHIPELAGO_MARINE_MAX_POP
                if (width == ARCHIPELAGO_WIDTH and height == ARCHIPELAGO_HEIGHT)
                else max(24, int(round(len(self.water_indices) * 0.042)))
            )
            self.marine_max_pop = (
                default_m_max if marine_max_pop is None else max(0, int(marine_max_pop))
            )

            if self.tectonics:
                self.tectonics_state = (
                    tectonics_state
                    if tectonics_state is not None
                    else build_initial_tectonic_state(
                        seed, drift_rate=drift_rate, tectonic_interval=tectonic_interval
                    )
                )
                st = self.tectonics_state
                needs_rebuild = (
                    any(p.ix != 0 or p.iy != 0 for p in st.plates.values())
                    or any(not v for v in st.bridge_intact.values())
                    or bool(st.calved_islands)
                    or bool(st.active_collisions)
                )
                if needs_rebuild:
                    self._rebuild_tectonic_map(translate_world=False)
        elif topology == "continent":
            self.region, self.fertility, self.food_caps, self.island_specs = build_continent_map(
                width, height, seed
            )
            (
                self.water_depth,
                self.land_depth,
                self.marine_fertility,
                self.marine_caps,
                self.cur_x,
                self.cur_y,
            ) = build_marine_map(width, height, seed, self.region)
            self.land_indices = [i for i, r in enumerate(self.region) if r != REGION_WATER]
            self.water_indices = [i for i, r in enumerate(self.region) if r == REGION_WATER]
            self.shelf_indices = [i for i in self.water_indices if self.water_depth[i] <= SHELF_MAX_DEPTH]
            self.pelagic_indices = [i for i in self.water_indices if self.water_depth[i] > SHELF_MAX_DEPTH]
            self.continent_indices = {
                cid: [i for i, r in enumerate(self.region) if r == cid]
                for cid in CONTINENT_IDS
            }
            default_m_max = (
                CONTINENT_MARINE_MAX_POP
                if (width == CONTINENT_WIDTH and height == CONTINENT_HEIGHT)
                else max(32, int(round(len(self.water_indices) * 0.015)))
            )
            self.marine_max_pop = (
                default_m_max if marine_max_pop is None else max(0, int(marine_max_pop))
            )
        else:
            self.region = bytearray([REGION_VERDANT] * (width * height))
            self.fertility, self.food_caps = build_fertility_map(width, height, seed)
            self.water_depth = bytearray(width * height)
            self.land_depth = bytearray(width * height)
            self.marine_fertility = [0.0] * (width * height)
            self.marine_caps = [0] * (width * height)
            self.cur_x = [0.0] * (width * height)
            self.cur_y = [0.0] * (width * height)
            self.land_indices = list(range(width * height))
            self.water_indices = []
            self.shelf_indices = []
            self.pelagic_indices = []
            self.continent_indices = {}
            self.marine_max_pop = 0

        self.food = bytearray(width * height)
        self.carrion: dict[int, float] = {}
        self.creatures: list[Creature] = []
        self.clades: dict[str, CladeRecord] = {}
        self.history: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.spore_bank: list[dict[str, float]] = []
        self.marine_spore_bank: list[dict[str, float]] = []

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
        marine: bool | None = None,
        marine_pop: int | None = None,
        marine_max_pop: int | None = None,
        tectonics: bool | None = None,
        drift_rate: float = 1.0,
        tectonic_interval: int = TECTONIC_INTERVAL,
    ) -> "TerrariumWorld":
        if topology not in TOPOLOGIES:
            raise ValueError(f"Unsupported topology: {topology!r}")

        if topology == "archipelago":
            w = ARCHIPELAGO_WIDTH if width is None else width
            h = ARCHIPELAGO_HEIGHT if height is None else height
            pop0 = ARCHIPELAGO_INIT_POP if init_pop is None else init_pop
            cap_pop = ARCHIPELAGO_MAX_POP if max_pop is None else max_pop
            use_marine = True if marine is None else bool(marine)
            use_tectonics = True if tectonics is None else bool(tectonics)
        elif topology == "continent":
            w = CONTINENT_WIDTH if width is None else width
            h = CONTINENT_HEIGHT if height is None else height
            pop0 = CONTINENT_INIT_POP if init_pop is None else init_pop
            cap_pop = CONTINENT_MAX_POP if max_pop is None else max_pop
            use_marine = True if marine is None else bool(marine)
            use_tectonics = False if tectonics is None else bool(tectonics)
        else:
            w = TOROID_WIDTH if width is None else width
            h = TOROID_HEIGHT if height is None else height
            pop0 = TOROID_INIT_POP if init_pop is None else init_pop
            cap_pop = TOROID_MAX_POP if max_pop is None else max_pop
            use_marine = False if marine is None else bool(marine)
            use_tectonics = False if tectonics is None else bool(tectonics)

        actual_seed = seed if seed is not None else random.SystemRandom().randint(1, 2**31 - 1)
        world = cls(
            name=name,
            seed=actual_seed,
            width=w,
            height=h,
            max_pop=cap_pop,
            topology=topology,
            marine=use_marine,
            marine_max_pop=marine_max_pop,
            tectonics=use_tectonics,
            drift_rate=drift_rate,
            tectonic_interval=tectonic_interval,
        )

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
                        home_x=bx,
                        home_y=by,
                    )
                )
        elif topology == "continent":
            # Seed cohesive tribes across the vast supercontinent + isolated pioneers on outer islands!
            # Archetypes emphasize herd grazers, swift nomads, social pack omnivores ("hyenas"),
            # and powerful den-anchored apex hunters ("lions").
            cont_archetypes = [
                # Herd Grazer (gazelle/wildebeest-like cohesive herds)
                {"speed": 0.36, "sense": 0.48, "diet": 0.12, "size": 0.46, "repro": 0.44, "explore": 0.32, "social": 0.78, "mut_rate": 0.34},
                # Swift Plains Nomad (migratory herd runners)
                {"speed": 0.74, "sense": 0.58, "diet": 0.15, "size": 0.36, "repro": 0.42, "explore": 0.64, "social": 0.66, "mut_rate": 0.36},
                # Social Pack Omnivore/Scavenger (hyena-like cooperative packs)
                {"speed": 0.56, "sense": 0.62, "diet": 0.56, "size": 0.50, "repro": 0.48, "explore": 0.50, "social": 0.80, "mut_rate": 0.38},
                # Territorial Pride/Apex Hunter (lion-like powerful den-anchored hunters)
                {"speed": 0.66, "sense": 0.72, "diet": 0.80, "size": 0.74, "repro": 0.54, "explore": 0.46, "social": 0.34, "mut_rate": 0.34},
            ]
            # Reserve ~15% of initial land population for outer satellite islands!
            island_budget = min(max(10, pop0 // 6), max(10, len(world.island_specs) * 8))
            mainland_pop = max(8, pop0 - island_budget)

            # Seed 2 distinct regional hubs per biome so tribes start as real spatial clusters!
            tribe_seeds: list[tuple[str, int, int, int, int]] = []  # (clade_id, cont, hx, hy, weight)
            for cid in CONTINENT_IDS:
                for a_idx, tmpl in enumerate(cont_archetypes):
                    genome = {k: clamp(tmpl[k] + world.rng.gauss(0.0, 0.05)) for k in GENES}
                    clade = world._register_clade(genome, parent_id=None, continent=cid)
                    hx, hy = world._sample_fertile_spot(continent=cid)
                    weight = (4, 3, 3, 2)[a_idx]
                    tribe_seeds.append((clade.clade_id, cid, hx, hy, weight))

            # Distribute mainland founders in tight initial clusters around their tribal home bases
            weighted_tribes: list[tuple[str, int, int, int]] = []
            for cid_s, cont_id, hx, hy, wt in tribe_seeds:
                weighted_tribes.extend([(cid_s, cont_id, hx, hy)] * wt)

            for i in range(mainland_pop):
                clade_id, cont_id, hx, hy = weighted_tribes[i % len(weighted_tribes)]
                base = world.clades[clade_id].founder_genome
                genome = {k: clamp(base[k] + world.rng.gauss(0.0, 0.045)) for k in GENES}
                # Spawn within 6 tiles of tribal hub so packs & herds begin cohesive
                sx, sy = hx, hy
                for _ in range(10):
                    tx = max(1, min(w - 2, hx + world.rng.randint(-6, 6)))
                    ty = max(1, min(h - 2, hy + world.rng.randint(-6, 6)))
                    if world.region[ty * w + tx] != REGION_WATER:
                        sx, sy = tx, ty
                        break
                dx, dy = world.rng.choice(MOORE_DIRS)
                world.creatures.append(
                    Creature(
                        id=world._alloc_creature_id(),
                        x=sx,
                        y=sy,
                        dx=dx,
                        dy=dy,
                        energy=44.0 + 40.0 * genome["size"],
                        age=world.rng.randint(0, 20),
                        gen=1,
                        clade_id=clade_id,
                        genome=genome,
                        continent=cont_id,
                        home_x=hx,
                        home_y=hy,
                    )
                )

            # Seed independent island clades on each outer satellite island!
            per_isl = max(2, island_budget // max(1, len(world.island_specs)))
            for ispec in world.island_specs:
                icx, icy = int(round(ispec["cx"])), int(round(ispec["cy"]))
                ibiome = int(ispec["biome"])
                # Find walkable island tiles near (icx, icy)
                isl_pts: list[tuple[int, int]] = []
                rad = min(24, max(4, w // 18))
                for dy_i in range(-rad, rad + 1):
                    ty = icy + dy_i
                    if not (1 <= ty < h - 1):
                        continue
                    for dx_i in range(-rad, rad + 1):
                        tx = icx + dx_i
                        if 1 <= tx < w - 1 and world.region[ty * w + tx] == ibiome:
                            isl_pts.append((tx, ty))
                if not isl_pts:
                    continue
                for a_idx in (0, 2):  # grazer + omnivore pioneers on each outer island
                    tmpl = cont_archetypes[a_idx]
                    genome = {k: clamp(tmpl[k] + world.rng.gauss(0.0, 0.06)) for k in GENES}
                    clade = world._register_clade(genome, parent_id=None, continent=ibiome)
                    hx, hy = world.rng.choice(isl_pts)
                    for _ in range(max(1, per_isl // 2)):
                        sx, sy = world.rng.choice(isl_pts)
                        cg = {k: clamp(genome[k] + world.rng.gauss(0.0, 0.04)) for k in GENES}
                        dx, dy = world.rng.choice(MOORE_DIRS)
                        world.creatures.append(
                            Creature(
                                id=world._alloc_creature_id(),
                                x=sx,
                                y=sy,
                                dx=dx,
                                dy=dy,
                                energy=42.0 + 36.0 * cg["size"],
                                age=world.rng.randint(0, 18),
                                gen=1,
                                clade_id=clade.clade_id,
                                genome=cg,
                                continent=ibiome,
                                home_x=hx,
                                home_y=hy,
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

        if use_marine:
            world.seed_marine(
                init_pop=marine_pop,
                marine_max_pop=marine_max_pop,
                record_event=False,
            )

        world._refresh_clade_stats()
        world._record_history_snapshot()
        return world

    def seed_marine(
        self,
        init_pop: int | None = None,
        marine_max_pop: int | None = None,
        record_event: bool = True,
    ) -> dict[str, int]:
        """Awaken the marine ecosystem (kelp/plankton + ocean & coastal clades)."""
        if not self.has_ocean:
            raise ValueError("Marine ecosystem requires 'archipelago' or 'continent' topology")
        if not self.water_indices:
            raise ValueError("Archipelago has no ocean tiles to seed")

        self.marine = True
        if marine_max_pop is not None:
            self.marine_max_pop = max(0, int(marine_max_pop))

        # Bloom ocean kelp forests & pelagic plankton proportional to marine_caps.
        for idx in self.water_indices:
            cap = self.marine_caps[idx]
            if self.food[idx] < int(cap * 0.55):
                self.food[idx] = max(1, min(cap, int(round(cap * self.rng.uniform(0.58, 0.90)))))

        if init_pop is None:
            if self.topology == "archipelago" and self.width == ARCHIPELAGO_WIDTH and self.height == ARCHIPELAGO_HEIGHT:
                pop_m = ARCHIPELAGO_MARINE_INIT_POP
            elif self.topology == "continent" and self.width == CONTINENT_WIDTH and self.height == CONTINENT_HEIGHT:
                pop_m = CONTINENT_MARINE_INIT_POP
            else:
                scaled = max(16, int(round(len(self.water_indices) * 0.012)))
                pop_m = min(self.marine_max_pop // 2, scaled) if self.marine_max_pop > 0 else min(240, scaled)
        else:
            pop_m = max(0, int(init_pop))

        # Five oceanic archetypes: Filter-feeder Drifter, Shoaling Swimmer,
        # Reef Benthic scavenger, Apex Leviathan, and Coastal Amphibian.
        marine_archetypes: list[tuple[str, float, dict[str, float], bool]] = [
            # (zone, aquatic, genome, shelf_only)
            ("shelf",   0.90, {"speed": 0.28, "sense": 0.46, "diet": 0.12, "size": 0.62, "repro": 0.44, "explore": 0.30, "social": 0.70, "mut_rate": 0.34}, True),
            ("pelagic", 0.94, {"speed": 0.70, "sense": 0.58, "diet": 0.16, "size": 0.36, "repro": 0.44, "explore": 0.66, "social": 0.74, "mut_rate": 0.36}, False),
            ("shelf",   0.85, {"speed": 0.44, "sense": 0.58, "diet": 0.50, "size": 0.52, "repro": 0.48, "explore": 0.46, "social": 0.48, "mut_rate": 0.36}, True),
            ("pelagic", 0.95, {"speed": 0.68, "sense": 0.74, "diet": 0.78, "size": 0.72, "repro": 0.54, "explore": 0.56, "social": 0.30, "mut_rate": 0.34}, False),
            ("shelf",   0.50, {"speed": 0.46, "sense": 0.54, "diet": 0.32, "size": 0.44, "repro": 0.46, "explore": 0.52, "social": 0.50, "mut_rate": 0.38}, True),
        ]

        # Register 2 founding clades for each major marine guild + 1 amphibian lineage
        clade_specs: list[tuple[str, bool]] = []
        for idx_a, (zone, aq_base, tmpl, shelf_only) in enumerate(marine_archetypes):
            reps = 2 if idx_a < 4 else 1
            for _ in range(reps):
                genome = {k: clamp(tmpl[k] + self.rng.gauss(0.0, 0.05)) for k in GENES}
                aq = clamp(aq_base + self.rng.gauss(0.0, 0.03), 0.38 if idx_a == 4 else 0.76, 0.62 if idx_a == 4 else 0.98)
                clade = self._register_clade(genome, parent_id=None, continent=0, aquatic=aq)
                clade_specs.append((clade.clade_id, shelf_only))

        # Cycle across founding clades weighted toward primary producers/consumers
        arch_order = (0, 2, 4, 1, 3, 6, 5, 0, 2, 8, 7, 1)
        spawned = Counter()
        for i in range(pop_m):
            cid, shelf_only = clade_specs[arch_order[i % len(arch_order)] % len(clade_specs)]
            rec = self.clades[cid]
            genome = {k: clamp(rec.founder_genome[k] + self.rng.gauss(0.0, 0.05)) for k in GENES}
            if rec.domain == "amphibious":
                aq = clamp(rec.founder_aquatic + self.rng.gauss(0.0, 0.03), AMPHIBIOUS_LO + 0.02, AMPHIBIOUS_HI - 0.02)
            else:
                aq = clamp(rec.founder_aquatic + self.rng.gauss(0.0, 0.03), AMPHIBIOUS_HI + 0.06, 0.99)
            wx, wy = self._sample_marine_spot(shelf_only=shelf_only)
            dx, dy = self.rng.choice(MOORE_DIRS)
            c = Creature(
                id=self._alloc_creature_id(),
                x=wx,
                y=wy,
                dx=dx,
                dy=dy,
                energy=42.0 + 40.0 * genome["size"],
                age=self.rng.randint(0, 18),
                gen=1,
                clade_id=cid,
                genome=genome,
                continent=0,
                aquatic=aq,
            )
            self.creatures.append(c)
            spawned[c.guild] += 1

        if record_event:
            self._log_event({
                "type": "marine_genesis",
                "tick": self.tick,
                "count": pop_m,
                "guilds": dict(spawned),
            })
        self._refresh_clade_stats()
        self._record_history_snapshot()
        return dict(spawned)

    def enable_tectonics(
        self,
        drift_rate: float = 1.0,
        tectonic_interval: int = TECTONIC_INTERVAL,
        record_event: bool = True,
    ) -> TectonicState:
        """Awaken Phase 3 Plate Tectonics on an existing archipelago world without disturbing current tiles."""
        if self.topology != "archipelago":
            raise ValueError("Plate tectonics requires 'archipelago' topology")
        if drift_rate <= 0.0:
            raise ValueError("drift_rate must be positive")
        self.tectonics = True
        self.tectonics_state = build_initial_tectonic_state(
            self.seed,
            drift_rate=drift_rate,
            tectonic_interval=tectonic_interval,
            origin_tick=self.tick,
        )
        if record_event:
            self._log_event({
                "type": "tectonic_awakening",
                "tick": self.tick,
                "drift_rate": round(drift_rate, 3),
                "interval": max(1, int(tectonic_interval)),
            })
        self._record_history_snapshot()
        return self.tectonics_state

    def _plate_allowed_offsets(self, cid: int) -> tuple[float, float, float, float]:
        """Return safe (min_ox, max_ox, min_oy, max_oy) keeping plate inside a 1-tile ocean rim."""
        assert self.plate_templates is not None
        min_x, max_x, min_y, max_y = self.plate_templates["plate_bounds"][cid]
        return (
            float(1 - min_x),
            float((self.width - 2) - max_x),
            float(1 - min_y),
            float((self.height - 2) - max_y),
        )

    def _try_calve_island(
        self,
        cid: int,
        old_plate_ix: int,
        old_plate_iy: int,
        report: EpochReport | None = None,
    ) -> tuple[CalvedIsland, dict[tuple[int, int], tuple[int, int]]] | None:
        """Detach a small trailing peninsula lobe from plate `cid` into a drifting micro-island."""
        assert self.tectonics_state is not None and self.plate_templates is not None
        st = self.tectonics_state
        p = st.plates[cid]
        if p.calved:
            return None

        excluded = {
            xy for isl in st.calved_islands if isl.parent_plate == cid for xy in isl.tiles
        }
        base_xy = {
            (x, y) for x, y, _, _ in self.plate_templates["plate_cells"][cid]
            if (x, y) not in excluded
        }
        if len(base_xy) < 48:
            return None

        cx = sum(x for x, _ in base_xy) / len(base_xy)
        cy = sum(y for _, y in base_xy) / len(base_xy)
        vmag = math.hypot(p.vx, p.vy)
        if vmag > 1e-6:
            tx, ty = -p.vx / vmag, -p.vy / vmag
        else:
            tx, ty = (cx - 0.5 * self.width), (cy - 0.5 * self.height)
            tmag = max(1e-6, math.hypot(tx, ty))
            tx, ty = tx / tmag, ty / tmag

        # Seed calving on the trailing tip farthest along (-vx, -vy)
        def trail_score(pt: tuple[int, int]) -> float:
            return (pt[0] - cx) * tx + (pt[1] - cy) * ty

        seed_pt = max(base_xy, key=trail_score)
        target_n = max(8, min(24, int(round(len(base_xy) * 0.065))))

        # Grow a compact connected peninsula cluster from the trailing tip
        island_set: set[tuple[int, int]] = {seed_pt}
        frontier: list[tuple[int, int]] = [seed_pt]
        while len(island_set) < target_n and frontier:
            frontier.sort(key=trail_score, reverse=True)
            cur = frontier.pop(0)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nb = (cur[0] + dx, cur[1] + dy)
                if nb in base_xy and nb not in island_set:
                    island_set.add(nb)
                    frontier.append(nb)
                    if len(island_set) >= target_n:
                        break

        rem = base_xy - island_set
        if len(rem) < 32:
            return None

        # Verify main continent remains a single connected landmass (>= 92% in main component)
        start_r = next(iter(rem))
        vis: set[tuple[int, int]] = {start_r}
        q: deque[tuple[int, int]] = deque([start_r])
        while q:
            cur = q.popleft()
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nb = (cur[0] + dx, cur[1] + dy)
                if nb in rem and nb not in vis:
                    vis.add(nb)
                    q.append(nb)
        if len(vis) < int(len(rem) * 0.92):
            return None

        # Place the newly calved island 2 tiles back along trailing direction so a crisp strait opens
        sep_x = int(round(tx * 2.0))
        sep_y = int(round(ty * 2.0))
        if sep_x == 0 and sep_y == 0:
            sep_x = 1 if tx >= 0 else -1
        isl_ix = p.ix + sep_x
        isl_iy = p.iy + sep_y

        # Ensure island fits inside basin bounds [1, width-2] x [1, height-2]
        if any(
            not (1 <= x + isl_ix <= self.width - 2 and 1 <= y + isl_iy <= self.height - 2)
            for x, y in island_set
        ):
            sep_x = 1 if sep_x > 0 else (-1 if sep_x < 0 else 0)
            sep_y = 1 if sep_y > 0 else (-1 if sep_y < 0 else 0)
            isl_ix = p.ix + sep_x
            isl_iy = p.iy + sep_y
            if any(
                not (1 <= x + isl_ix <= self.width - 2 and 1 <= y + isl_iy <= self.height - 2)
                for x, y in island_set
            ):
                return None

        # Give the micro-island a slower, gently divergent velocity so it stays isolated
        isl_vx = p.vx * 0.25 + tx * BASE_PLATE_SPEED * st.drift_rate * 0.45
        isl_vy = p.vy * 0.25 + ty * BASE_PLATE_SPEED * st.drift_rate * 0.45
        isl_id = f"Isle-{st.next_island_num}"
        st.next_island_num += 1
        isl = CalvedIsland(
            island_id=isl_id,
            parent_plate=cid,
            origin_tick=self.tick,
            tiles=sorted(island_set),
            ox=float(isl_ix),
            oy=float(isl_iy),
            ix=isl_ix,
            iy=isl_iy,
            vx=isl_vx,
            vy=isl_vy,
        )
        st.calved_islands.append(isl)
        p.calved = True
        st.total_calvings += 1

        # Map pre-pulse world coordinates of these peninsula tiles to the island's jump delta
        # so flora and founder creatures physically ride the newly calved island!
        jump_dx = isl_ix - old_plate_ix
        jump_dy = isl_iy - old_plate_iy
        calved_map = {(bx + old_plate_ix, by + old_plate_iy): (jump_dx, jump_dy) for bx, by in island_set}

        evt = {
            "type": "tectonic_calving",
            "tick": self.tick,
            "island": isl_id,
            "parent": cid,
            "tiles": len(isl.tiles),
        }
        self._log_event(evt)
        if report is not None:
            report.tectonic_calvings.append(evt)
        return isl, calved_map

    def _find_nearest_walkable(
        self,
        sx: int,
        sy: int,
        aquatic: float,
        prefer_continent: int = 0,
    ) -> tuple[int, int]:
        """Local BFS finding the closest legal tile for a displaced creature after a tectonic shift."""
        w, h = self.width, self.height
        sx = max(0, min(w - 1, sx))
        sy = max(0, min(h - 1, sy))
        if self._is_walkable(sx, sy, aquatic):
            return sx, sy

        visited = {sy * w + sx}
        q: deque[tuple[int, int, int]] = deque([(sx, sy, 0)])
        fallback: tuple[int, int] | None = None
        while q:
            cx, cy, dist = q.popleft()
            if dist > 18 and fallback is not None:
                return fallback
            for dx, dy in MOORE_DIRS:
                nx, ny = cx + dx, cy + dy
                if 0 <= nx < w and 0 <= ny < h:
                    nidx = ny * w + nx
                    if nidx in visited:
                        continue
                    visited.add(nidx)
                    if self._is_walkable(nx, ny, aquatic):
                        if prefer_continent and self.region[nidx] == prefer_continent:
                            return nx, ny
                        if fallback is None:
                            fallback = (nx, ny)
                            if not prefer_continent or dist >= 5:
                                return fallback
                    if dist < 24:
                        q.append((nx, ny, dist + 1))
        if fallback is not None:
            return fallback
        # Ultimate global fallback (guaranteed non-empty)
        dom = classify_domain(aquatic)
        if dom == "marine" and self.water_indices:
            idx = self.water_indices[0]
            return idx % w, idx // w
        if dom == "amphibious":
            for idx in self.shelf_indices or self.land_indices:
                if self._is_walkable(idx % w, idx // w, aquatic):
                    return idx % w, idx // w
        idx = self.land_indices[0]
        return idx % w, idx // w

    def _rebuild_tectonic_map(
        self,
        translate_world: bool = True,
        old_plate_offsets: dict[int, tuple[int, int]] | None = None,
        old_isl_offsets: list[tuple[int, int]] | None = None,
        just_calved_map: dict[tuple[int, int], tuple[int, int]] | None = None,
        report: EpochReport | None = None,
    ) -> None:
        """Composite current tectonic plate offsets, suture ridges, calved islands & dynamic bridges."""
        assert self.tectonics_state is not None and self.plate_templates is not None
        st = self.tectonics_state
        tpl = self.plate_templates
        w, h = self.width, self.height
        area = w * h

        old_region = bytes(self.region) if translate_world else b""
        old_food = bytes(self.food) if translate_world else b""
        old_carrion = dict(self.carrion) if translate_world else {}
        old_owner = list(self.plate_owner) if translate_world else []

        calved_by_plate: dict[int, set[tuple[int, int]]] = {cid: set() for cid in CONTINENT_IDS}
        for isl in st.calved_islands:
            calved_by_plate[isl.parent_plate].update(isl.tiles)

        new_region = bytearray(area)
        new_fert = [0.0] * area
        new_caps = [0] * area
        new_owner = [0] * area
        colliding_pairs: set[tuple[int, int]] = set()
        shifted_plate_xy: dict[int, set[tuple[int, int]]] = {cid: set() for cid in CONTINENT_IDS}

        # 1. Stamp each of the 4 continental plates at its current (ix, iy) offset.
        for cid in CONTINENT_IDS:
            p = st.plates[cid]
            ix, iy = p.ix, p.iy
            excluded = calved_by_plate[cid]
            for bx, by, fert, cap in tpl["plate_cells"][cid]:
                if (bx, by) in excluded:
                    continue
                tx = bx + ix
                ty = by + iy
                if not (0 <= tx < w and 0 <= ty < h):
                    continue
                tidx = ty * w + tx
                prev_reg = new_region[tidx]
                if prev_reg == REGION_WATER:
                    new_region[tidx] = cid
                    new_fert[tidx] = fert
                    new_caps[tidx] = cap
                    new_owner[tidx] = cid
                elif prev_reg in CONTINENT_IDS and prev_reg != cid:
                    # Direct plate overlap -> tectonic suture orogeny!
                    colliding_pairs.add((min(prev_reg, cid), max(prev_reg, cid)))
                    avg_f = clamp(0.16 + 0.42 * 0.5 * (new_fert[tidx] + fert), 0.14, 0.58)
                    new_region[tidx] = REGION_OROGEN
                    new_fert[tidx] = avg_f
                    new_caps[tidx] = max(5, min(18, int(round(5 + 16 * avg_f))))
                    new_owner[tidx] = cid
                shifted_plate_xy[cid].add((tx, ty))

        # 2. Detect direct coast-to-coast contact between distinct continents -> uplift suture seam.
        seam_tiles: set[int] = set()
        for y in range(h):
            row_off = y * w
            for x in range(w):
                idx = row_off + x
                reg = new_region[idx]
                if reg not in CONTINENT_IDS:
                    continue
                if x + 1 < w:
                    r_right = new_region[idx + 1]
                    if r_right in CONTINENT_IDS and r_right != reg:
                        colliding_pairs.add((min(reg, r_right), max(reg, r_right)))
                        seam_tiles.add(idx)
                        seam_tiles.add(idx + 1)
                if y + 1 < h:
                    r_down = new_region[idx + w]
                    if r_down in CONTINENT_IDS and r_down != reg:
                        colliding_pairs.add((min(reg, r_down), max(reg, r_down)))
                        seam_tiles.add(idx)
                        seam_tiles.add(idx + w)
        for idx in seam_tiles:
            avg_f = clamp(0.16 + 0.38 * new_fert[idx], 0.14, 0.56)
            new_region[idx] = REGION_OROGEN
            new_fert[idx] = avg_f
            new_caps[idx] = max(5, min(18, int(round(5 + 16 * avg_f))))

        # 3. Stamp calved micro-islands (retaining their parent continent's biome physics).
        for k, isl in enumerate(st.calved_islands):
            owner_code = 100 + k
            fmap = self.base_fert_lookup[isl.parent_plate]
            for bx, by in isl.tiles:
                tx = bx + isl.ix
                ty = by + isl.iy
                if not (0 <= tx < w and 0 <= ty < h):
                    continue
                tidx = ty * w + tx
                fert, cap = fmap.get((bx, by), (0.35, 14))
                if new_region[tidx] == REGION_WATER:
                    new_region[tidx] = isl.parent_plate
                    new_fert[tidx] = fert
                    new_caps[tidx] = cap
                    new_owner[tidx] = owner_code
                elif new_region[tidx] in CONTINENT_IDS and new_region[tidx] != isl.parent_plate:
                    new_region[tidx] = REGION_OROGEN
                    new_fert[tidx] = clamp(0.18 + 0.35 * fert, 0.14, 0.55)
                    new_caps[tidx] = max(5, min(16, int(round(5 + 14 * new_fert[tidx]))))

        # 4. Evaluate and carve dynamic land bridges (stretching, rifting, re-uplift).
        for a, b, bname, stretch_scale in BRIDGE_PAIRS:
            pk = f"{a}-{b}"
            if (a, b) in colliding_pairs:
                continue
            spec = tpl["bridge_specs"][pk]
            pa = st.plates[a]
            pb = st.plates[b]
            ax0, ay0 = spec["anchor_a"]
            bx0, by0 = spec["anchor_b"]
            ax = max(1, min(w - 2, ax0 + pa.ix))
            ay = max(1, min(h - 2, ay0 + pa.iy))
            bx = max(1, min(w - 2, bx0 + pb.ix))
            by = max(1, min(h - 2, by0 + pb.iy))
            if (ax, ay) not in shifted_plate_xy[a] and shifted_plate_xy[a]:
                ax, ay = min(shifted_plate_xy[a], key=lambda pt: (pt[0] - ax) ** 2 + (pt[1] - ay) ** 2)
            if (bx, by) not in shifted_plate_xy[b] and shifted_plate_xy[b]:
                bx, by = min(shifted_plate_xy[b], key=lambda pt: (pt[0] - bx) ** 2 + (pt[1] - by) ** 2)

            cur_gap = math.hypot(bx - ax, by - ay)
            base_gap = spec["base_gap"]
            stretch_tol = max(1.8, min(4.2, w * 0.020)) * stretch_scale
            was_intact = st.bridge_intact.get(pk, True)

            if translate_world:
                if was_intact and cur_gap > base_gap + stretch_tol:
                    st.bridge_intact[pk] = False
                    st.total_rifts += 1
                    evt = {
                        "type": "tectonic_rift",
                        "tick": self.tick,
                        "pair": [a, b],
                        "name": bname,
                        "gap": round(cur_gap, 1),
                    }
                    self._log_event(evt)
                    if report is not None:
                        report.tectonic_rifts.append(evt)
                elif (not was_intact) and cur_gap <= max(2.0, base_gap - 0.4):
                    st.bridge_intact[pk] = True
                    st.total_bridges_formed += 1
                    evt = {
                        "type": "tectonic_bridge",
                        "tick": self.tick,
                        "pair": [a, b],
                        "name": bname,
                        "gap": round(cur_gap, 1),
                    }
                    self._log_event(evt)
                    if report is not None:
                        report.tectonic_bridges.append(evt)

            if st.bridge_intact.get(pk, False):
                if (
                    pa.ix == 0 and pa.iy == 0 and pb.ix == 0 and pb.iy == 0
                    and not st.calved_islands
                ):
                    for tx, ty, bfert, bcap in spec["initial_tiles"]:
                        tidx = ty * w + tx
                        if new_region[tidx] == REGION_WATER:
                            new_region[tidx] = REGION_BRIDGE
                            new_fert[tidx] = bfert
                            new_caps[tidx] = bcap
                else:
                    carve_dynamic_bridge(
                        new_region, new_fert, new_caps, w, h,
                        ax, ay, bx, by, self.seed, spec["salt"], spec["thicken_prob"],
                    )

        # 5. Log newly formed continental collisions or separations.
        prev_col = {tuple(pair) for pair in st.active_collisions}
        if translate_world:
            for pair in sorted(colliding_pairs - prev_col):
                st.total_collisions += 1
                evt = {
                    "type": "tectonic_collision",
                    "tick": self.tick,
                    "pair": [pair[0], pair[1]],
                }
                self._log_event(evt)
                if report is not None:
                    report.tectonic_collisions.append(evt)
            for pair in sorted(prev_col - colliding_pairs):
                self._log_event({
                    "type": "tectonic_separation",
                    "tick": self.tick,
                    "pair": [pair[0], pair[1]],
                })
        st.active_collisions = [list(pair) for pair in sorted(colliding_pairs)]

        # 6. Install new terrain & recompute marine bathymetry, moisture & ocean currents.
        self.region = new_region
        self.fertility = new_fert
        self.food_caps = new_caps
        self.plate_owner = new_owner
        (
            self.water_depth,
            self.land_depth,
            self.marine_fertility,
            self.marine_caps,
            self.cur_x,
            self.cur_y,
        ) = build_marine_map(w, h, self.seed, self.region)
        self.land_indices = [i for i, r in enumerate(self.region) if r != REGION_WATER]
        self.water_indices = [i for i, r in enumerate(self.region) if r == REGION_WATER]
        self.shelf_indices = [i for i in self.water_indices if self.water_depth[i] <= SHELF_MAX_DEPTH]
        self.pelagic_indices = [i for i in self.water_indices if self.water_depth[i] > SHELF_MAX_DEPTH]
        self.continent_indices = {
            cid: [i for i, r in enumerate(self.region) if r == cid]
            for cid in CONTINENT_IDS
        }

        if not translate_world:
            return

        # 7. Translate flora, carrion & creatures smoothly onto the shifted crust!
        owner_delta: dict[int, tuple[int, int]] = {}
        if old_plate_offsets:
            for cid in CONTINENT_IDS:
                ox0, oy0 = old_plate_offsets[cid]
                owner_delta[cid] = (st.plates[cid].ix - ox0, st.plates[cid].iy - oy0)
        if old_isl_offsets:
            for k, (ox0, oy0) in enumerate(old_isl_offsets):
                if k < len(st.calved_islands):
                    owner_delta[100 + k] = (st.calved_islands[k].ix - ox0, st.calved_islands[k].iy - oy0)

        calved_lookup = just_calved_map or {}
        new_food = bytearray(area)
        new_carrion: dict[int, float] = {}

        # First preserve stationary same-medium tiles (water->water, static bridges)
        for idx in range(area):
            if old_owner[idx] != 0:
                continue
            was_w = old_region[idx] == REGION_WATER
            now_w = new_region[idx] == REGION_WATER
            if was_w == now_w:
                cap = self.marine_caps[idx] if now_w else new_caps[idx]
                if now_w and not self.marine:
                    continue
                new_food[idx] = min(cap, old_food[idx])
                if idx in old_carrion:
                    new_carrion[idx] = old_carrion[idx]

        # Next translate plate & island flora/carrion along their exact displacement vectors
        for idx in range(area):
            own = old_owner[idx]
            if own == 0:
                continue
            ox_c, oy_c = idx % w, idx // w
            if (ox_c, oy_c) in calved_lookup:
                ddx, ddy = calved_lookup[(ox_c, oy_c)]
            else:
                ddx, ddy = owner_delta.get(own, (0, 0))
            nx, ny = ox_c + ddx, oy_c + ddy
            if 0 <= nx < w and 0 <= ny < h:
                nidx = ny * w + nx
                if new_region[nidx] != REGION_WATER:
                    new_food[nidx] = min(new_caps[nidx], max(new_food[nidx], old_food[idx]))
                    if idx in old_carrion:
                        new_carrion[nidx] = min(45.0, new_carrion.get(nidx, 0.0) + old_carrion[idx])

        # Seed nascent plankton in newly opened ocean straits and sparse scrub on newly uplifted land
        for idx in range(area):
            if new_region[idx] == REGION_WATER:
                if self.marine and old_region[idx] != REGION_WATER and new_food[idx] == 0:
                    new_food[idx] = max(1, int(self.marine_caps[idx] * 0.55))
            else:
                if old_region[idx] == REGION_WATER and new_food[idx] == 0:
                    new_food[idx] = max(1, int(new_caps[idx] * 0.35))

        self.food = new_food
        self.carrion = new_carrion

        # Relocate every living creature cleanly (land rides plates/islands, sea yields to coast,
        # amphibians hug shifting shorelines — 100% habitat invariant guaranteed!)
        for c in self.creatures:
            if not c.alive:
                continue
            old_idx = c.y * w + c.x
            if c.domain != "marine":
                if (c.x, c.y) in calved_lookup:
                    ddx, ddy = calved_lookup[(c.x, c.y)]
                else:
                    own = old_owner[old_idx]
                    ddx, ddy = owner_delta.get(own, (0, 0)) if own != 0 else (0, 0)
                nx = max(0, min(w - 1, c.x + ddx))
                ny = max(0, min(h - 1, c.y + ddy))
                if not self._is_walkable(nx, ny, c.aquatic):
                    nx, ny = self._find_nearest_walkable(nx, ny, c.aquatic, prefer_continent=c.continent)
                c.x, c.y = nx, ny
                reg_here = self.region[ny * w + nx]
                if reg_here in CONTINENT_IDS and c.continent == 0:
                    c.continent = reg_here
            else:
                if not self._is_walkable(c.x, c.y, c.aquatic):
                    c.x, c.y = self._find_nearest_walkable(c.x, c.y, c.aquatic)

    def _step_tectonics(self, report: EpochReport | None = None) -> None:
        """Advance continental plates by one Wilson-cycle geological pulse."""
        if not self.tectonics or self.tectonics_state is None or self.plate_templates is None:
            return
        st = self.tectonics_state
        tpl = self.plate_templates
        dt = float(st.tectonic_interval)
        st.pulses += 1

        elapsed = max(0, self.tick - st.origin_tick)
        wilson = math.sin(2.0 * math.pi * elapsed / WILSON_PERIOD)
        mid_x = 0.5 * (self.width - 1)
        mid_y = 0.5 * (self.height - 1)
        v_target = BASE_PLATE_SPEED * max(0.1, st.drift_rate)
        v_max = MAX_PLATE_SPEED * max(0.25, st.drift_rate)

        old_plate_offsets = {cid: (st.plates[cid].ix, st.plates[cid].iy) for cid in CONTINENT_IDS}
        old_isl_offsets = [(isl.ix, isl.iy) for isl in st.calved_islands]

        # Compute live plate centroids for inter-plate orogenic resistance
        centroids: dict[int, tuple[float, float]] = {}
        radii: dict[int, float] = {}
        for cid in CONTINENT_IDS:
            bcx, bcy = tpl["plate_centroids"][cid]
            p = st.plates[cid]
            centroids[cid] = (bcx + p.ox, bcy + p.oy)
            x0, x1, y0, y1 = tpl["plate_bounds"][cid]
            radii[cid] = 0.36 * math.hypot(x1 - x0, y1 - y0)

        for cid in CONTINENT_IDS:
            p = st.plates[cid]
            cx, cy = centroids[cid]
            rx = cx - mid_x
            ry = cy - mid_y
            rmag = max(1e-6, math.hypot(rx, ry))
            urx, ury = rx / rmag, ry / rmag

            # Wilson-cycle convection: gentle divergence/swirl when wilson > 0, convergence when wilson < 0
            accel_scale = v_target * 0.09
            if wilson >= 0.0:
                # Outward + slight rotational shear
                ax_f = (0.55 * urx - 0.45 * ury) * accel_scale * (0.35 + 0.65 * wilson)
                ay_f = (0.55 * ury + 0.45 * urx) * accel_scale * (0.35 + 0.65 * wilson)
            else:
                # Convergent supercontinent pull toward the central basin
                pull = -wilson
                ax_f = -urx * accel_scale * (0.45 + 0.75 * pull)
                ay_f = -ury * accel_scale * (0.45 + 0.75 * pull)

            # Deep-overlap orogenic resistance keeps colliding plates welded along a ridge
            # instead of sliding straight through each other.
            for other_cid in CONTINENT_IDS:
                if other_cid == cid:
                    continue
                ocx, ocy = centroids[other_cid]
                dx_c = cx - ocx
                dy_c = cy - ocy
                dist_c = max(1e-6, math.hypot(dx_c, dy_c))
                min_core = 0.68 * (radii[cid] + radii[other_cid])
                if dist_c < min_core:
                    push = (min_core - dist_c) / max(1.0, min_core)
                    ax_f += (dx_c / dist_c) * v_target * 0.55 * push
                    ay_f += (dy_c / dist_c) * v_target * 0.55 * push

            p.vx += ax_f
            p.vy += ay_f

            # Soft basin-margin cushion & velocity reflection
            min_ox, max_ox, min_oy, max_oy = self._plate_allowed_offsets(cid)
            margin = 2.0
            if p.ox < min_ox + margin and p.vx < 0:
                p.vx += v_target * 0.35
            elif p.ox > max_ox - margin and p.vx > 0:
                p.vx -= v_target * 0.35
            if p.oy < min_oy + margin and p.vy < 0:
                p.vy += v_target * 0.35
            elif p.oy > max_oy - margin and p.vy > 0:
                p.vy -= v_target * 0.35

            spd = math.hypot(p.vx, p.vy)
            if spd > v_max:
                s = v_max / spd
                p.vx *= s
                p.vy *= s
            elif spd < 0.45 * v_target and spd > 1e-9:
                s = (0.45 * v_target) / spd
                p.vx *= s
                p.vy *= s

            old_ox, old_oy = p.ox, p.oy
            p.ox += p.vx * dt
            p.oy += p.vy * dt
            if p.ox < min_ox:
                p.ox = min_ox
                p.vx = abs(p.vx) * 0.85
            elif p.ox > max_ox:
                p.ox = max_ox
                p.vx = -abs(p.vx) * 0.85
            if p.oy < min_oy:
                p.oy = min_oy
                p.vy = abs(p.vy) * 0.85
            elif p.oy > max_oy:
                p.oy = max_oy
                p.vy = -abs(p.vy) * 0.85
            p.total_drift += math.hypot(p.ox - old_ox, p.oy - old_oy)
            p.ix = int(round(p.ox))
            p.iy = int(round(p.oy))

        # Advance any detached calved micro-islands
        for isl in st.calved_islands:
            xs = [pt[0] for pt in isl.tiles]
            ys = [pt[1] for pt in isl.tiles]
            min_ox_i = float(1 - min(xs))
            max_ox_i = float((self.width - 2) - max(xs))
            min_oy_i = float(1 - min(ys))
            max_oy_i = float((self.height - 2) - max(ys))
            isl.ox += isl.vx * dt
            isl.oy += isl.vy * dt
            if isl.ox < min_ox_i:
                isl.ox = min_ox_i
                isl.vx = abs(isl.vx) * 0.8
            elif isl.ox > max_ox_i:
                isl.ox = max_ox_i
                isl.vx = -abs(isl.vx) * 0.8
            if isl.oy < min_oy_i:
                isl.oy = min_oy_i
                isl.vy = abs(isl.vy) * 0.8
            elif isl.oy > max_oy_i:
                isl.oy = max_oy_i
                isl.vy = -abs(isl.vy) * 0.8
            isl.ix = int(round(isl.ox))
            isl.iy = int(round(isl.oy))

        shifts = sum(
            1 for cid in CONTINENT_IDS
            if (st.plates[cid].ix, st.plates[cid].iy) != old_plate_offsets[cid]
        ) + sum(
            1 for k, isl in enumerate(st.calved_islands)
            if (isl.ix, isl.iy) != old_isl_offsets[k]
        )

        if shifts == 0:
            return

        if report is not None:
            report.tectonic_shifts += shifts

        # Check peninsula calving once a plate has drifted significantly
        calve_thresh = max(1.5, min(3.0, self.width * 0.016))
        just_calved_map: dict[tuple[int, int], tuple[int, int]] = {}
        for cid in CONTINENT_IDS:
            p = st.plates[cid]
            if not p.calved and p.total_drift >= calve_thresh:
                res = self._try_calve_island(
                    cid, old_plate_offsets[cid][0], old_plate_offsets[cid][1], report=report
                )
                if res is not None:
                    _, cmap = res
                    just_calved_map.update(cmap)

        self._rebuild_tectonic_map(
            translate_world=True,
            old_plate_offsets=old_plate_offsets,
            old_isl_offsets=old_isl_offsets,
            just_calved_map=just_calved_map,
            report=report,
        )

    def _alloc_creature_id(self) -> int:
        cid = self.next_creature_id
        self.next_creature_id += 1
        return cid

    def _register_clade(
        self,
        genome: dict[str, float],
        parent_id: str | None,
        continent: int = 0,
        aquatic: float = 0.0,
    ) -> CladeRecord:
        if aquatic >= AMPHIBIOUS_LO:
            root = MARINE_CLADE_ROOTS[(self.next_clade_num - 1) % len(MARINE_CLADE_ROOTS)]
        else:
            root = CLADE_ROOTS[(self.next_clade_num - 1) % len(CLADE_ROOTS)]
        clade_id = f"{root}-{self.next_clade_num}"
        self.next_clade_num += 1
        visited = [continent] if continent in CONTINENT_IDS else []
        rec = CladeRecord(
            clade_id=clade_id,
            parent_id=parent_id,
            origin_tick=self.tick,
            founder_genome={k: genome[k] for k in GENES},
            guild=classify_guild(genome, aquatic),
            peak_pop=1,
            extinct_tick=None,
            home_continent=continent,
            visited_continents=visited,
            founder_aquatic=aquatic,
        )
        self.clades[clade_id] = rec
        return rec

    def _is_walkable(self, x: int, y: int, aquatic: float = 0.0) -> bool:
        if self.topology == "toroid":
            return True
        if x < 0 or x >= self.width or y < 0 or y >= self.height:
            return False
        idx = y * self.width + x
        is_water = self.region[idx] == REGION_WATER
        if aquatic < AMPHIBIOUS_LO:
            return not is_water
        if aquatic > AMPHIBIOUS_HI:
            return is_water
        # Amphibious coastal waders traverse coastal shore (land_depth <= COAST_MOIST_DEPTH)
        # and shallow kelp shelf (water_depth <= SHELF_MAX_DEPTH), staying near moisture.
        if is_water:
            return self.water_depth[idx] <= SHELF_MAX_DEPTH
        return self.land_depth[idx] <= COAST_MOIST_DEPTH

    def _step_coord(self, x: int, y: int, dx: int, dy: int, aquatic: float = 0.0) -> tuple[int, int] | None:
        if self.topology == "toroid":
            return (x + dx) % self.width, (y + dy) % self.height
        nx = x + dx
        ny = y + dy
        if 0 <= nx < self.width and 0 <= ny < self.height:
            if self._is_walkable(nx, ny, aquatic):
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

    def _sample_marine_spot(self, shelf_only: bool = False) -> tuple[int, int]:
        """Pick the most productive of 4 random ocean tiles (shelf or open pelagic)."""
        if shelf_only and self.shelf_indices:
            pool = self.shelf_indices
        elif (not shelf_only) and self.pelagic_indices:
            pool = self.pelagic_indices
        else:
            pool = self.water_indices
        n = len(pool)
        best_idx = pool[self.rng.randrange(n)]
        best_f = self.marine_fertility[best_idx]
        for _ in range(3):
            cand = pool[self.rng.randrange(n)]
            f = self.marine_fertility[cand]
            if f > best_f:
                best_idx, best_f = cand, f
        return best_idx % self.width, best_idx // self.width

    # ------------------------------------------------------------------
    # Ecological & Diversity Metrics
    # ------------------------------------------------------------------

    def land_pop(self) -> int:
        return sum(1 for c in self.creatures if c.alive and c.domain == "land")

    def marine_pop(self) -> int:
        return sum(1 for c in self.creatures if c.alive and c.domain == "marine")

    def amphibian_pop(self) -> int:
        return sum(1 for c in self.creatures if c.alive and c.domain == "amphibious")

    def guild_counts(self) -> dict[str, int]:
        """Counts of the 4 terrestrial guilds (grazer, nomad, omnivore, hunter)."""
        counts = {g: 0 for g in LAND_GUILDS}
        for c in self.creatures:
            if c.alive and c.domain == "land":
                counts[c.guild] += 1
        return counts

    def marine_guild_counts(self) -> dict[str, int]:
        """Counts of the 4 marine guilds + coastal amphibians."""
        counts = {g: 0 for g in (*MARINE_GUILDS, "amphibian")}
        for c in self.creatures:
            if c.alive and c.domain != "land":
                counts[c.guild] += 1
        return counts

    def guild_diversity(self) -> float:
        """Shannon diversity H' across the 4 terrestrial guilds (0.0 .. 2.0 bits)."""
        gc = self.guild_counts()
        return shannon_entropy(list(gc.values()))

    def marine_diversity(self) -> float:
        """Shannon diversity H' across the 4 marine guilds (0.0 .. 2.0 bits)."""
        if not self.marine:
            return 0.0
        mc = self.marine_guild_counts()
        return shannon_entropy([mc[g] for g in MARINE_GUILDS])

    def clade_diversity(self) -> float:
        """Shannon entropy H' across living clades (bits)."""
        counts = Counter(c.clade_id for c in self.creatures if c.alive)
        return shannon_entropy(list(counts.values()))

    def continent_stats(self) -> dict[int, dict[str, Any]]:
        """Per-continent/biome population, guild counts, mean traits, and top clade (land fauna)."""
        if not self.has_ocean:
            return {}
        buckets: dict[int, list[Creature]] = {cid: [] for cid in CONTINENT_IDS}
        for c in self.creatures:
            if not c.alive or c.domain == "marine":
                continue
            reg = self.region[c.y * self.width + c.x]
            if reg in buckets:
                buckets[reg].append(c)
            elif c.continent in buckets:
                buckets[c.continent].append(c)

        out: dict[int, dict[str, Any]] = {}
        for cid in CONTINENT_IDS:
            members = buckets[cid]
            gc = {g: 0 for g in LAND_GUILDS}
            amph_cnt = 0
            for m in members:
                if m.guild in gc:
                    gc[m.guild] += 1
                else:
                    amph_cnt += 1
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
                "amphibians": amph_cnt,
                "traits": traits,
                "top_clade": top_clade,
                "top_clade_pop": top_n,
                "h_guild": h_g,
            }
        return out

    def continental_beta_diversity(self) -> float:
        """Mean pairwise Euclidean genome divergence between populated continents/biomes."""
        if not self.has_ocean:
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

    def mean_traits(self, domain: str | None = None) -> dict[str, float]:
        if domain is None:
            pool = [c for c in self.creatures if c.alive and (not self.marine or c.domain == "land")]
            if not pool:
                pool = [c for c in self.creatures if c.alive]
        else:
            pool = [c for c in self.creatures if c.alive and c.domain == domain]
        if not pool:
            return {k: 0.0 for k in GENES}
        n = len(pool)
        return {k: sum(c.genome[k] for c in pool) / n for k in GENES}

    def mean_marine_traits(self) -> dict[str, float]:
        return self.mean_traits(domain="marine")

    def mean_flora(self) -> float:
        if not self.land_indices:
            return 0.0
        food = self.food
        return sum(food[i] for i in self.land_indices) / len(self.land_indices)

    def mean_kelp(self) -> float:
        """Mean ocean kelp/plankton density across water tiles (0 if marine disabled)."""
        if not self.marine or not self.water_indices:
            return 0.0
        food = self.food
        return sum(food[i] for i in self.water_indices) / len(self.water_indices)

    def mean_shelf_kelp(self) -> float:
        if not self.marine or not self.shelf_indices:
            return 0.0
        food = self.food
        return sum(food[i] for i in self.shelf_indices) / len(self.shelf_indices)

    def mean_pelagic_plankton(self) -> float:
        if not self.marine or not self.pelagic_indices:
            return 0.0
        food = self.food
        return sum(food[i] for i in self.pelagic_indices) / len(self.pelagic_indices)

    def living_clades(self, domain: str | None = None) -> list[tuple[str, int, CladeRecord]]:
        counts = Counter(
            c.clade_id for c in self.creatures
            if c.alive and (domain is None or c.domain == domain)
        )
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
        if self.has_ocean:
            c_counts = {cid: 0 for cid in CONTINENT_IDS}
            for c in self.creatures:
                if not c.alive or c.domain == "marine":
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
        if self.marine:
            mg = self.marine_guild_counts()
            m_pop = self.marine_pop()
            snap["marine_pop"] = m_pop
            snap["drifter"] = mg["drifter"]
            snap["swimmer"] = mg["swimmer"]
            snap["benthic"] = mg["benthic"]
            snap["leviathan"] = mg["leviathan"]
            snap["amphibian"] = mg["amphibian"]
            snap["kelp"] = round(self.mean_kelp(), 2)
            snap["h_marine"] = round(self.marine_diversity(), 3)
        if self.tectonics and self.tectonics_state is not None:
            ts = self.tectonics_state
            snap["drift"] = round(ts.total_drift_distance(), 2)
            snap["bridges"] = ts.intact_bridge_count()
            snap["islands"] = len(ts.calved_islands)
            snap["collisions"] = len(ts.active_collisions)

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
            for reg_id in (REGION_VERDANT, REGION_STEPPE, REGION_HIGHLANDS, REGION_BOREAL, REGION_BRIDGE, REGION_OROGEN):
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

    def _regrow_marine_flora(self) -> None:
        """Regrow coastal kelp forests and seasonally shifting pelagic plankton blooms."""
        if not self.marine or not self.water_indices:
            return
        food = self.food
        m_fert = self.marine_fertility
        m_caps = self.marine_caps
        depth = self.water_depth
        w = self.width
        h = self.height
        rng = self.rng
        water = self.water_indices
        n_water = len(water)

        samples = max(16, int(n_water * 0.052))
        phase = (self.tick % SEASON_PERIOD) / SEASON_PERIOD
        angle = 2.0 * math.pi * phase
        shelf_mult = 1.08 + 0.18 * math.sin(angle)
        inv_w = 2.0 * math.pi / max(1, w)
        inv_h = 2.0 * math.pi / max(1, h)

        for _ in range(samples):
            idx = water[rng.randrange(n_water)]
            cur = food[idx]
            cap = m_caps[idx]
            if cur >= cap:
                continue
            fert = m_fert[idx]
            if depth[idx] <= SHELF_MAX_DEPTH:
                # Steady coastal kelp beds fed by continental runoff
                prob = fert * shelf_mult
                step_grow = 2 if fert >= 0.54 else 1
            else:
                # Travelling pelagic upwelling wave sweeps across open basins
                x = idx % w
                y = idx // w
                upwell_wave = 1.0 + 0.42 * math.sin(angle + x * inv_w - 0.5 * y * inv_h)
                prob = fert * upwell_wave
                step_grow = 2 if (fert >= 0.44 and upwell_wave > 1.15) else 1
            if rng.random() < prob:
                food[idx] = min(cap, cur + step_grow)

    def _decay_carrion(self) -> None:
        if not self.carrion:
            return
        to_delete: list[int] = []
        food = self.food
        caps = self.food_caps
        m_caps = self.marine_caps
        region = self.region
        is_arch = self.has_ocean
        for idx, amount in list(self.carrion.items()):
            is_water = is_arch and region[idx] == REGION_WATER
            if is_water:
                # Sinking marine snow / whale fall decays slowly on the seabed
                decay_rate = 0.048
                cap_here = m_caps[idx] if self.marine else 0
            else:
                prof = BIOME_PROFILES[region[idx]] if is_arch else TOROID_BIOME
                decay_rate = prof["carrion_decay"]
                cap_here = caps[idx]
            decay = max(0.35, amount * decay_rate)
            rem = amount - decay
            if rem <= 0.6:
                to_delete.append(idx)
                # Final decomposition returns nutrients to local flora / plankton
                if cap_here > 0 and food[idx] < cap_here:
                    food[idx] = min(cap_here, food[idx] + 1)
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
            for idx in sorted(self.carrion):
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
        best_idx = -1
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
                    cx_c, cy_c = idx % w, idx // w
                    if not self._is_walkable(cx_c, cy_c, creature.aquatic):
                        continue
                    dx, dy = self._delta(creature.x, creature.y, cx_c, cy_c)
                    dist = max(abs(dx), abs(dy))
                    if 0 < dist <= radius:
                        score = amount / dist
                        if score > best_score or (score == best_score and (best_idx < 0 or idx < best_idx)):
                            best_score = score
                            best_idx = idx
                            inv = 1.0 / dist
                            best_vec = (dx * inv, dy * inv)
        return best_vec

    def _indiv_strength(self, creature: Creature) -> float:
        """Emergent individual combat strength from physique, diet, and stamina."""
        g = creature.genome
        e_frac = clamp(creature.energy / max(1.0, creature.max_energy), 0.15, 1.0)
        return (0.32 + 1.35 * g["size"]) * (0.58 + 0.85 * g["diet"]) * (0.60 + 0.40 * e_frac)

    def _is_near_home(self, creature: Creature) -> bool:
        """True if creature is inside its anchored home-base den radius."""
        dx, dy = self._delta(creature.x, creature.y, creature.home_x, creature.home_y)
        return (dx * dx + dy * dy) <= (HOME_DEN_RADIUS * HOME_DEN_RADIUS)

    def _group_power(
        self,
        focal: Creature,
        pool: Sequence[tuple[Creature, int, int, int]],
        max_dist: int = 4,
    ) -> tuple[float, int]:
        """Compute local clade team power (self + social-weighted nearby kin + home-turf bonus)."""
        f_dom = focal.domain
        base = self._indiv_strength(focal)
        ally_power = 0.0
        allies = 0
        for other, _, _, _ in pool:
            if not other.alive or other.id == focal.id or other.clade_id != focal.clade_id:
                continue
            o_dom = other.domain
            if (f_dom == "land" and o_dom == "marine") or (f_dom == "marine" and o_dom == "land"):
                continue
            dx, dy = self._delta(focal.x, focal.y, other.x, other.y)
            if max(abs(dx), abs(dy)) <= max_dist:
                allies += 1
                taper = 1.0 if allies <= 6 else 0.65
                support = 0.18 + 0.82 * other.genome["social"]
                ally_power += self._indiv_strength(other) * support * taper
        total = base + ally_power
        # Territorial/predatory clades gain home-turf defense advantage inside their den radius!
        if focal.genome["diet"] > 0.50 and self._is_near_home(focal):
            total *= 1.30
        return total, allies

    def _choose_direction(
        self,
        creature: Creature,
        nearby: list[tuple[Creature, int, int, int]],
        radius: int,
        carrion_buckets: dict[tuple[int, int], list[int]],
    ) -> tuple[int, int]:
        g = creature.genome
        diet = g["diet"]
        aq = creature.aquatic
        c_dom = creature.domain
        plant_w = ((1.0 - diet) ** 1.30) if diet <= 0.65 else 0.0
        hunt_w = diet ** 1.35
        scav_w = math.exp(-((diet - 0.56) / 0.28) ** 2) if diet >= 0.24 else 0.0
        soc = g["social"]
        soc_pref = (soc - 0.5) * 2.0  # -1 solitary .. +1 herding

        w = self.width
        h = self.height
        cx, cy = creature.x, creature.y
        food = self.food
        is_arch = self.has_ocean
        region = self.region

        # Stay put when sitting on rich browse/kelp (for herbivores/drifters) or fresh carrion
        # if no immediate predator is closing in.
        here_idx = cy * w + cx
        here_food = food[here_idx]
        here_carrion = self.carrion.get(here_idx, 0.0)
        in_water = is_arch and region[here_idx] == REGION_WATER

        vx = 0.0
        vy = 0.0

        # 1. Flora / kelp-plankton gradient sensing (check immediate walkable ring + sense-radius ring).
        if plant_w > 0.14:
            stay_bias = 1.18 + 0.45 * (1.0 - g["speed"])
            best_score = here_food * stay_bias
            best_dx, best_dy = 0, 0
            for ddx, ddy in MOORE_DIRS:
                nxt = self._step_coord(cx, cy, ddx, ddy, aq)
                if nxt is None:
                    continue
                nx, ny = nxt
                score = float(food[ny * w + nx])
                if radius >= 2:
                    fx = cx + ddx * radius
                    fy = cy + ddy * radius
                    if is_arch:
                        if self._is_walkable(fx, fy, aq):
                            score += 0.55 * food[fy * w + fx]
                    else:
                        score += 0.55 * food[(fy % h) * w + (fx % w)]
                if score > best_score:
                    best_score = score
                    best_dx, best_dy = ddx, ddy
            if best_dx or best_dy:
                vx += best_dx * 1.40 * plant_w
                vy += best_dy * 1.40 * plant_w

        # 2. Carrion / marine-snow scent tracking for scavengers / omnivores / benthic feeders.
        if scav_w > 0.25 and here_carrion < 3.0 and creature.energy < creature.max_energy * 0.88:
            cvec = self._nearest_carrion_vec(creature, radius, carrion_buckets)
            if cvec is not None:
                vx += cvec[0] * 2.1 * scav_w
                vy += cvec[1] * 2.1 * scav_w

        # 3. Structured Sociality, Herd Huddles, Pack Rally, Threat Assessment & Prey Selection.
        my_power, my_allies = self._group_power(creature, nearby, max_dist=4)
        # Tally local clade power & counts among nearby creatures for fast force-ratio checks
        clade_local_power: dict[str, float] = {}
        clade_local_count: dict[str, int] = {}
        kin_vx = 0.0
        kin_vy = 0.0
        kin_cnt = 0
        alert_vx = 0.0
        alert_vy = 0.0
        alert_cnt = 0

        for other, dx, dy, dist in nearby:
            o_dom = other.domain
            if (c_dom == "land" and o_dom == "marine") or (c_dom == "marine" and o_dom == "land"):
                continue
            ocid = other.clade_id
            ostrength = self._indiv_strength(other) * (0.35 + 0.65 * other.genome["social"])
            clade_local_power[ocid] = clade_local_power.get(ocid, 0.0) + ostrength
            clade_local_count[ocid] = clade_local_count.get(ocid, 0) + 1
            if ocid == creature.clade_id:
                inv = 1.0 / max(1.0, float(dist))
                kin_vx += dx * inv
                kin_vy += dy * inv
                kin_cnt += 1
                if other.alert > 0:
                    alert_vx += dx * inv
                    alert_vy += dy * inv
                    alert_cnt += 1

        nearest_prey_score = 1e9
        prey_vec = (0.0, 0.0)
        threat_near = False
        max_threat_power = 0.0
        threat_evade_x = 0.0
        threat_evade_y = 0.0

        for other, dx, dy, dist in nearby:
            o_dom = other.domain
            if (c_dom == "land" and o_dom == "marine") or (c_dom == "marine" and o_dom == "land"):
                continue
            inv = 1.0 / max(1.0, float(dist))
            ocid = other.clade_id
            other_team_p = clade_local_power.get(ocid, self._indiv_strength(other))

            # Assess hostile threat: predators from other clades, or stronger rival packs!
            is_pred_threat = (
                other.genome["diet"] > 0.50
                and ocid != creature.clade_id
                and (
                    (other.genome["size"] + 0.22 >= g["size"] and diet < 0.72)
                    or (other_team_p > my_power * 1.15 and other.genome["diet"] >= 0.44)
                )
            )
            if is_pred_threat:
                threat_near = True
                if other_team_p > max_threat_power:
                    max_threat_power = other_team_p
                threat_evade_x -= dx * inv
                threat_evade_y -= dy * inv
                continue

            # Chase valid prey (or weaker rival predator) if carnivorous/omnivorous and hungry.
            # Prefer isolated stragglers and avoid suicidally charging superior herds/packs!
            if (
                hunt_w > 0.20
                and creature.energy < creature.max_energy * 0.86
                and ocid != creature.clade_id
                and other.genome["size"] <= g["size"] + 0.24 + (0.14 if my_allies >= 2 else 0.0)
                and (other.genome["diet"] < 0.65 or g["size"] > other.genome["size"] + 0.10 or my_power > other_team_p * 1.15)
            ):
                if diet <= 0.62:
                    # Omnivores & benthic feeders chase weakened, smaller, or pack-outnumbered targets
                    if not (
                        other.energy < other.max_energy * 0.58
                        or other.genome["size"] < g["size"] - 0.10
                        or (my_allies >= 2 and my_power > other_team_p * 1.25)
                    ):
                        continue
                # Deterrence: don't charge straight into a far stronger herd/pack unless starving!
                if other_team_p > my_power * 1.32 and creature.energy > creature.max_energy * 0.30:
                    threat_near = True
                    if other_team_p > max_threat_power:
                        max_threat_power = other_team_p
                    threat_evade_x -= dx * inv * 0.6
                    threat_evade_y -= dy * inv * 0.6
                    continue
                # Prefer close, isolated targets (stragglers on herd outskirts!)
                eff_dist = dist + 1.35 * max(0, clade_local_count.get(ocid, 1) - 1)
                if eff_dist < nearest_prey_score:
                    nearest_prey_score = eff_dist
                    prey_vec = (dx * inv, dy * inv)

            # Kin/same-guild herding or shoaling vs territoriality.
            if ocid == creature.clade_id:
                vx += dx * inv * 0.55 * soc_pref
                vy += dy * inv * 0.55 * soc_pref
            elif other.guild == creature.guild:
                vx += dx * inv * 0.28 * soc_pref
                vy += dy * inv * 0.28 * soc_pref

        # Apply threat response: herd huddle/stand-ground vs flight vs home-base tactical retreat!
        outnumbered = threat_near and (max_threat_power > my_power * 1.15)
        if threat_near:
            if diet < 0.42 and soc >= 0.50 and kin_cnt > 0:
                # Defensive herd huddle: pull tightly toward herd-mates instead of scattering!
                vx += (kin_vx / kin_cnt) * (1.70 * soc)
                vy += (kin_vy / kin_cnt) * (1.70 * soc)
                if my_power >= max_threat_power * 1.22:
                    # Confident large herd stands its ground against lone predator!
                    vx += threat_evade_x * 0.45
                    vy += threat_evade_y * 0.45
                else:
                    vx += threat_evade_x * 1.95
                    vy += threat_evade_y * 1.95
            else:
                vx += threat_evade_x * 2.45
                vy += threat_evade_y * 2.45

        # Pack rally: social hunters/omnivores converge when a pack-mate is in combat/alert!
        if diet >= 0.40 and soc >= 0.48 and alert_cnt > 0 and not outnumbered:
            vx += (alert_vx / alert_cnt) * (1.55 * soc)
            vy += (alert_vy / alert_cnt) * (1.55 * soc)

        # Home-base den anchoring & tactical retreat (independent apex hunters / prides!)
        if diet > 0.52 and (creature.home_x != cx or creature.home_y != cy):
            hdx, hdy = self._delta(cx, cy, creature.home_x, creature.home_y)
            hdist = math.hypot(hdx, hdy)
            if hdist > 1.0:
                if outnumbered or (creature.alert > 0 and creature.energy < creature.max_energy * 0.58):
                    # Tactical standoff retreat to home base where pride/turf defends!
                    vx += (hdx / hdist) * 2.35
                    vy += (hdy / hdist) * 2.35
                elif diet > 0.58 and hdist > 22.0 and creature.energy > creature.max_energy * 0.58:
                    # Gentle territorial tether keeps pride anchored around its home range
                    vx += (hdx / hdist) * 0.58
                    vy += (hdy / hdist) * 0.58

        if nearest_prey_score < 1e9 and not outnumbered:
            vx += prey_vec[0] * 2.75 * hunt_w
            vy += prey_vec[1] * 2.75 * hunt_w

        # If sitting on a strong resource (or satiated predator) with no threat, prefer resting/feeding!
        if not threat_near and nearest_prey_score >= 1e9:
            if scav_w > 0.35 and here_carrion >= 3.0 and creature.energy < creature.max_energy * 0.90:
                return 0, 0
            if plant_w > 0.30 and here_food >= 10 and g["speed"] < 0.55 and self.rng.random() < (0.65 - 0.6 * g["explore"]):
                return 0, 0
            if diet > 0.62 and creature.energy > creature.max_energy * 0.82 and self.rng.random() < 0.72:
                return 0, 0

        # 4. Ocean current drift (gentle bias for drifters/swimmers in water).
        if in_water and self.marine:
            drift_w = 0.36 * (1.0 - 0.45 * g["speed"])
            vx += self.cur_x[here_idx] * drift_w
            vy += self.cur_y[here_idx] * drift_w

        # 5. Exploration momentum + stochastic wander.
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

        # In ocean topologies, if desired heading crosses an impassable shoreline/deep boundary,
        # pick the closest legal angular neighbor (prevents bonking into coastlines).
        if is_arch and self._step_coord(cx, cy, dx_out, dy_out, aq) is None:
            best_alt = (0, 0)
            best_dot = -1e9
            for adx, ady in MOORE_DIRS:
                if self._step_coord(cx, cy, adx, ady, aq) is None:
                    continue
                dot = (adx * vx + ady * vy) / math.hypot(adx, ady)
                if dot > best_dot:
                    best_dot = dot
                    best_alt = (adx, ady)
            return best_alt
        return dx_out, dy_out

    def _recycle_biomass(self, x: int, y: int, amount: int) -> None:
        idx = y * self.width + x
        if self.has_ocean and self.region[idx] == REGION_WATER:
            if not self.marine:
                return
            cap = max(self.marine_caps[idx], min(MAX_FOOD, self.food[idx] + amount))
            self.food[idx] = min(cap, self.food[idx] + amount)
        else:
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

    def _mutate_aquatic(self, parent_aquatic: float, mut_rate: float) -> float:
        rate = 0.14 + 0.36 * mut_rate
        sigma = 0.018 + 0.055 * mut_rate
        v = parent_aquatic
        if self.rng.random() < rate:
            v = clamp(v + self.rng.gauss(0.0, sigma))
        return v

    def _reseed_spores(self, report: EpochReport | None = None) -> None:
        """Recover from total terrestrial extinction using dormant spores so long runs live on."""
        for idx in self.land_indices:
            cap = self.food_caps[idx]
            if self.food[idx] < cap // 2:
                self.food[idx] = max(self.food[idx], int(cap * 0.65))

        spores_to_spawn = min(28, max(12, (self.max_pop // 16) if self.max_pop > 0 else 28))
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
            cont = CONTINENT_IDS[i % len(CONTINENT_IDS)] if self.has_ocean else 0
            clade = self._register_clade(genome, parent_id=None, continent=cont, aquatic=0.0)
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
                    aquatic=0.0,
                    home_x=x,
                    home_y=y,
                )
            )
        evt = {"type": "reseed", "tick": self.tick, "count": spores_to_spawn}
        self._log_event(evt)
        if report is not None:
            report.reseeds.append(self.tick)

    def _reseed_marine_spores(self, report: EpochReport | None = None) -> None:
        """Recover from total marine extinction using benthic cysts/plankton spores."""
        if not self.marine or not self.water_indices:
            return
        for idx in self.water_indices:
            cap = self.marine_caps[idx]
            if self.food[idx] < cap // 2:
                self.food[idx] = max(self.food[idx], int(cap * 0.65))

        spores_to_spawn = min(20, max(10, (self.marine_max_pop // 16) if self.marine_max_pop > 0 else 20))
        templates = list(self.marine_spore_bank)
        if not templates:
            templates = [
                {"speed": 0.30, "sense": 0.46, "diet": 0.14, "size": 0.60, "repro": 0.44, "explore": 0.32, "social": 0.68, "mut_rate": 0.38},
                {"speed": 0.68, "sense": 0.56, "diet": 0.18, "size": 0.36, "repro": 0.44, "explore": 0.64, "social": 0.72, "mut_rate": 0.38},
                {"speed": 0.46, "sense": 0.56, "diet": 0.48, "size": 0.50, "repro": 0.48, "explore": 0.46, "social": 0.48, "mut_rate": 0.40},
            ]

        for i in range(spores_to_spawn):
            base = templates[i % len(templates)]
            genome = {k: clamp(base[k] + self.rng.gauss(0.0, 0.09)) for k in GENES}
            genome["diet"] = min(genome["diet"], 0.52)
            aq = clamp(0.88 + self.rng.gauss(0.0, 0.05), 0.76, 0.98)
            clade = self._register_clade(genome, parent_id=None, continent=0, aquatic=aq)
            x, y = self._sample_marine_spot(shelf_only=(i % 2 == 0))
            dx, dy = self.rng.choice(MOORE_DIRS)
            self.creatures.append(
                Creature(
                    id=self._alloc_creature_id(),
                    x=x,
                    y=y,
                    dx=dx,
                    dy=dy,
                    energy=42.0 + 34.0 * genome["size"],
                    age=0,
                    gen=1,
                    clade_id=clade.clade_id,
                    genome=genome,
                    continent=0,
                    aquatic=aq,
                )
            )
        evt = {"type": "marine_reseed", "tick": self.tick, "count": spores_to_spawn}
        self._log_event(evt)
        if report is not None:
            report.marine_reseeds.append(self.tick)

    def step_tick(
        self,
        report: EpochReport | None = None,
        allow_reseed: bool = True,
    ) -> None:
        """Advance the terrarium by exactly one simulation tick."""
        self.tick += 1
        if (
            self.tectonics
            and self.tectonics_state is not None
            and self.tick % self.tectonics_state.tectonic_interval == 0
        ):
            self._step_tectonics(report=report)
        self._regrow_flora()
        if self.marine:
            self._regrow_marine_flora()
        self._decay_carrion()

        if not self.creatures:
            if allow_reseed:
                self._reseed_spores(report)
                if self.marine:
                    self._reseed_marine_spores(report)
            if self.tick % HISTORY_INTERVAL == 0:
                self._record_history_snapshot()
            return

        # Periodically archive healthy genomes into the dormant spore banks.
        if self.tick % 40 == 0:
            land_pool = [c for c in self.creatures if c.domain == "land"]
            if len(land_pool) >= 6:
                sample = self.rng.sample(land_pool, min(10, len(land_pool)))
                self.spore_bank = [{k: c.genome[k] for k in GENES} for c in sample]
            if self.marine:
                sea_pool = [c for c in self.creatures if c.domain == "marine"]
                if len(sea_pool) >= 6:
                    msample = self.rng.sample(sea_pool, min(10, len(sea_pool)))
                    self.marine_spore_bank = [{k: c.genome[k] for k in GENES} for c in msample]

        buckets, tile_counts, carrion_buckets = self._build_spatial_buckets()
        order = list(self.creatures)
        self.rng.shuffle(order)

        newborns: list[Creature] = []
        land_pop_cur = sum(1 for c in self.creatures if c.domain == "land")
        marine_pop_cur = sum(1 for c in self.creatures if c.domain != "land")
        is_arch = self.has_ocean
        region = self.region
        water_depth = self.water_depth
        land_depth = self.land_depth
        w = self.width

        for c in order:
            if not c.alive:
                continue

            g = c.genome
            c.age += 1
            if c.alert > 0:
                c.alert -= 1
            size = g["size"]
            speed = g["speed"]
            sense = g["sense"]
            diet = g["diet"]
            aq = c.aquatic
            c_dom = c.domain
            idx = c.y * w + c.x
            in_water = is_arch and region[idx] == REGION_WATER
            if in_water:
                local_drag = 0.34 if water_depth[idx] <= SHELF_MAX_DEPTH else 0.18
            else:
                biome = BIOME_PROFILES[region[idx]] if is_arch else TOROID_BIOME
                local_drag = biome["drag"]

            # 1. Sense neighborhood & decide whether/where to move.
            radius = 1 + int(round(sense * 5.0))
            nearby = self._nearby_creatures(c, radius, buckets)
            agility = clamp(speed - 0.22 * size, 0.05, 1.0)
            move_prob = 0.20 + 0.80 * agility
            planned_steps = 0
            if self.rng.random() < move_prob:
                planned_steps = 1
                # High-drag undergrowth / dense kelp reefs suppress double-step sprinting.
                if agility > 0.72 and local_drag < 0.25 and self.rng.random() < (agility - 0.72) * 1.55:
                    planned_steps = 2

            steps_taken = 0
            cur_align_sum = 0.0
            if planned_steps > 0:
                ddx, ddy = self._choose_direction(c, nearby, radius, carrion_buckets)
                if ddx or ddy:
                    c.dx, c.dy = ddx, ddy
                    step_norm = math.hypot(ddx, ddy)
                    for _ in range(planned_steps):
                        prev_idx = c.y * w + c.x
                        prev_reg = region[prev_idx]
                        prev_was_water = is_arch and prev_reg == REGION_WATER
                        nxt = self._step_coord(c.x, c.y, ddx, ddy, aq)
                        if nxt is None:
                            break
                        if prev_was_water and self.marine:
                            cur_align_sum += (ddx * self.cur_x[prev_idx] + ddy * self.cur_y[prev_idx]) / step_norm
                        tile_counts[(c.x, c.y)] -= 1
                        c.x, c.y = nxt
                        tile_counts[(c.x, c.y)] += 1
                        steps_taken += 1

                        # Check for continental migration (via isthmus, suture ridge, OR amphibious swim!).
                        if is_arch and c_dom != "marine":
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
                                    if prev_was_water:
                                        self.total_amphibious_crossings += 1
                                        if report is not None:
                                            report.amphibious_crossings += 1
                                    via_orogen = prev_reg == REGION_OROGEN
                                    rec = self.clades.get(c.clade_id)
                                    first_arrival = False
                                    if rec is not None and nreg not in rec.visited_continents:
                                        rec.visited_continents.append(nreg)
                                        first_arrival = True
                                    if first_arrival or prev_was_water or (via_orogen and self.total_crossings <= 12) or self.total_crossings <= 6:
                                        evt = {
                                            "type": "migration",
                                            "tick": self.tick,
                                            "clade": c.clade_id,
                                            "guild": c.guild,
                                            "from": from_c,
                                            "to": nreg,
                                            "first": first_arrival,
                                            "amphibious": prev_was_water,
                                            "interchange": via_orogen,
                                        }
                                        self._log_event(evt)
                                        if report is not None:
                                            report.migrations.append(evt)

            idx = c.y * w + c.x
            in_water = is_arch and region[idx] == REGION_WATER

            # 2. Biophysical energy expenditure:
            #    - Shorter carnivore gut slightly lowers basal metabolic cost
            #    - Resting/stalking (steps_taken == 0) saves ~22% basal power
            #    - In water: buoyancy lowers size scaling (size^1.22), ocean currents
            #      assist/resist swimming, and kelp reefs create hydrodynamic drag
            #    - On land: cold biomes tax smaller bodies (Bergmann's Rule)
            #    - Amphibious dual physiology pays a small 10% basal overhead
            hunt_eff = diet ** 1.65
            gut_factor = 1.0 - 0.25 * (diet ** 1.35)
            rest_factor = 0.78 if steps_taken == 0 else 1.0
            if steps_taken == 0 and diet > 0.52 and self._is_near_home(c):
                rest_factor *= 0.90  # sheltered den rest efficiency
            amph_factor = 1.16 if c_dom == "amphibious" else 1.0

            if in_water:
                size_term = 0.60 * (size ** 1.22)
                cold_cost = 0.03 * ((1.0 - size) ** 1.4) if water_depth[idx] > SHELF_MAX_DEPTH else 0.0
                drag_here = 0.34 if water_depth[idx] <= SHELF_MAX_DEPTH else 0.18
                desiccation = 0.0
            else:
                biome = BIOME_PROFILES[region[idx]] if is_arch else TOROID_BIOME
                size_term = 0.78 * (size ** 1.50)
                cold_cost = biome["cold_tax"] * ((1.0 - size) ** 1.6)
                drag_here = biome["drag"]
                # Permeable-skin amphibians lose moisture when straying away from the shoreline
                desiccation = (
                    0.28 * max(0, land_depth[idx] - 1)
                    if (c_dom == "amphibious" and is_arch)
                    else 0.0
                )

            basal = (
                (0.46 + size_term + 0.50 * (speed ** 2.0) + 0.13 * sense)
                * gut_factor
                * rest_factor
                * amph_factor
                + cold_cost
                + desiccation
            )
            c.energy -= basal

            if steps_taken > 0:
                drag_cost = drag_here * (speed ** 1.8) * 1.15
                cur_mult = 1.0
                if in_water and self.marine:
                    avg_align = cur_align_sum / steps_taken
                    cur_mult = clamp(1.0 - 0.25 * avg_align, 0.72, 1.26)
                move_cost = steps_taken * (0.20 + 0.50 * (speed ** 2.0) + 0.36 * (size ** 1.35) + drag_cost) * cur_mult
                c.energy -= move_cost

            # 3. Plant grazing / marine kelp & plankton filter-feeding:
            #    - Slow/stationary grazers & filter-feeders extract deeper calories per bite
            #    - Buoyant marine filter-feeders scale slightly better with large body size
            plant_eff = ((1.0 - diet) ** 1.52) if diet <= 0.65 else 0.0
            cell_food = self.food[idx]
            if cell_food > 0 and plant_eff > 0.08 and (not in_water or self.marine):
                forage_pace = 1.40 if steps_taken == 0 else (1.0 if steps_taken == 1 else 0.58)
                gut_digest = 1.0 + 0.36 * (1.0 - speed)
                if c_dom == "amphibious":
                    gut_digest *= 0.86  # dual-habitat generalist feeding trade-off
                size_scoop = (0.68 + 0.66 * size) if in_water else (0.62 + 0.58 * size)
                max_bite = max(1, int(round(3.4 * plant_eff * size_scoop * forage_pace)))
                bite = min(cell_food, max_bite)
                self.food[idx] = cell_food - bite
                c.energy += bite * (0.54 + 0.66 * plant_eff) * gut_digest

            # 4. Carrion / marine-snow scavenging (peaks smoothly in the Omnivore/Benthic band).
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
                        if in_water or c_dom == "marine":
                            report.marine_scavenge_meals += 1

            # 5. Predation, Herd Counter-Mobbing, Pack Hunting & Territorial Standoffs (v5.0):
            if diet >= 0.36 and c.energy < c.max_energy * 0.86:
                is_hunter = diet > 0.62
                att_power, att_allies = self._group_power(c, nearby, max_dist=3)
                prey_target: Creature | None = None
                best_prey_score = -1e9
                for other, _, _, _ in nearby:
                    if not other.alive or other.id == c.id:
                        continue
                    other_in_water = is_arch and region[other.y * w + other.x] == REGION_WATER
                    if other_in_water != in_water and c_dom != "amphibious":
                        continue
                    dx, dy = self._delta(c.x, c.y, other.x, other.y)
                    if max(abs(dx), abs(dy)) > 1:
                        continue
                    if other.clade_id == c.clade_id:
                        continue
                    if is_hunter:
                        if other.genome["size"] > size + 0.24 + (0.14 if att_allies >= 2 else 0.0):
                            continue
                    else:
                        weak = other.energy < other.max_energy * 0.58
                        smaller = other.genome["size"] < size - 0.10
                        pack_edge = att_allies >= 2 and other.genome["size"] <= size + 0.16
                        if not (weak or smaller or pack_edge):
                            continue
                    score = (other.energy + 12.0 * other.genome["size"]) - 24.0 * other.genome["diet"]
                    if score > best_prey_score:
                        best_prey_score = score
                        prey_target = other

                if prey_target is not None:
                    def_power, def_allies = self._group_power(prey_target, nearby, max_dist=3)
                    force_ratio = att_power / max(0.25, def_power)
                    is_rival_clash = prey_target.genome["diet"] >= 0.42

                    # Standoff deterrence: outnumbered attacker backs off instead of suiciding!
                    if force_ratio < 0.62 and c.energy > c.max_energy * 0.28:
                        c.alert = 5
                        prey_target.alert = max(prey_target.alert, 3)
                        self.total_standoffs += 1
                        if report is not None:
                            report.standoffs += 1
                    else:
                        c.energy -= 0.65  # lunge stamina cost
                        prey_agility = clamp(prey_target.genome["speed"] - 0.24 * prey_target.genome["size"], 0.05, 1.0)
                        pack_bonus = min(0.22, 0.08 * att_allies) if (att_allies >= 1 and g["social"] > 0.35) else 0.0
                        force_term = clamp((force_ratio - 1.0) * 0.72, -0.78, 0.32)
                        ambush_bonus = 0.14 if (steps_taken == 0 or drag_here >= 0.25) else 0.0
                        size_adv = size - prey_target.genome["size"]
                        agil_adv = agility - prey_agility
                        capture_prob = clamp(
                            0.32 + 0.46 * hunt_eff + 0.30 * size_adv + 0.28 * agil_adv
                            + ambush_bonus + pack_bonus + force_term,
                            0.02,
                            0.88,
                        )
                        if self.rng.random() < capture_prob:
                            prey_target.alive = False
                            if prey_target.domain == "land":
                                land_pop_cur -= 1
                            else:
                                marine_pop_cur -= 1
                            c.kills += 1
                            prey_biomass = 14.0 + 13.0 * prey_target.genome["size"] + 0.68 * max(0.0, prey_target.energy)
                            gain = prey_biomass * (0.58 + 0.44 * hunt_eff)
                            c.energy += gain
                            # Pack kills leave richer shared carrion for assisting pack-mates!
                            scrap = (
                                (7.5 + 9.5 * prey_target.genome["size"])
                                if att_allies >= 1
                                else (4.0 + 6.0 * prey_target.genome["size"])
                            )
                            self._deposit_carrion(prey_target.x, prey_target.y, scrap)
                            self._recycle_biomass(prey_target.x, prey_target.y, 1)
                            # Slowly drift territorial home base toward successful hunting ground if far
                            if diet > 0.54:
                                hdx, hdy = self._delta(c.home_x, c.home_y, c.x, c.y)
                                if abs(hdx) + abs(hdy) > 16:
                                    nhx = c.home_x + (1 if hdx > 0 else (-1 if hdx < 0 else 0))
                                    nhy = c.home_y + (1 if hdy > 0 else (-1 if hdy < 0 else 0))
                                    if self._is_walkable(nhx, nhy, aq):
                                        c.home_x, c.home_y = nhx, nhy
                            if report is not None:
                                report.predation_kills += 1
                                if in_water or c_dom == "marine":
                                    report.marine_predation_kills += 1
                            if att_allies >= 1:
                                self.total_pack_kills += 1
                                if report is not None:
                                    report.pack_kills += 1
                            if is_rival_clash:
                                self.total_skirmishes += 1
                                if report is not None:
                                    report.skirmishes += 1
                        else:
                            # Failed lunge: cohesive herd or rival pack counter-strikes!
                            if def_allies >= 2 or force_ratio < 0.85 or is_rival_clash:
                                counter_dmg = (
                                    4.5
                                    + 3.6 * min(5, def_allies) * (0.45 + 0.55 * prey_target.genome["social"])
                                    + (3.5 * prey_target.genome["size"] if is_rival_clash else 0.0)
                                )
                                c.energy -= counter_dmg
                                c.alert = 6
                                prey_target.alert = max(prey_target.alert, 4)
                                # Rally nearby kin of the defender
                                for other, _, _, _ in nearby:
                                    if other.alive and other.clade_id == prey_target.clade_id:
                                        odx, ody = self._delta(prey_target.x, prey_target.y, other.x, other.y)
                                        if max(abs(odx), abs(ody)) <= 4:
                                            other.alert = max(other.alert, 4)
                                if is_rival_clash:
                                    self.total_skirmishes += 1
                                    if report is not None:
                                        report.skirmishes += 1
                                else:
                                    self.total_herd_repels += 1
                                    if report is not None:
                                        report.herd_repels += 1

            # Clamp energy store to body capacity.
            max_e = c.max_energy
            if c.energy > max_e:
                c.energy = max_e

            # 6. Tile crowding stress.
            crowd = tile_counts[(c.x, c.y)]
            if crowd > 2:
                c.energy -= 0.45 * (crowd - 2)

            # 7. Mortality (starvation or natural senescence) + carrion/marine-snow & nutrient cycling.
            if c.energy <= 0.0 or c.age >= c.max_age:
                c.alive = False
                if c_dom == "land":
                    land_pop_cur -= 1
                else:
                    marine_pop_cur -= 1
                self._deposit_carrion(c.x, c.y, 7.0 + 15.0 * size)
                self._recycle_biomass(c.x, c.y, 1 + int(round(2 * size)))
                if report is not None:
                    if c.energy <= 0.0:
                        report.starvations += 1
                    else:
                        report.senescence += 1
                continue

            # 8. Asexual budding with mutation, aquatic drift & speciation check.
            repro_thresh = max_e * (0.48 + 0.36 * g["repro"])
            has_room = (
                (self.max_pop == 0 or land_pop_cur < self.max_pop)
                if c_dom == "land"
                else (self.marine_max_pop == 0 or marine_pop_cur < self.marine_max_pop)
            )
            if c.energy >= repro_thresh and c.age >= 14 and has_room:
                child_energy = c.energy * 0.43
                c.energy = c.energy * 0.51 - 2.2
                c.offspring += 1
                child_genome = self._mutate_genome(g)
                child_aq = self._mutate_aquatic(aq, g["mut_rate"]) if self.marine else 0.0

                # Spawn child on a walkable adjacent tile matching child_aq (fallback: nudge child_aq).
                off_dx, off_dy = self.rng.choice(MOORE_DIRS)
                cand = self._step_coord(c.x, c.y, off_dx, off_dy, child_aq)
                if cand is not None:
                    spawn_pos = cand
                else:
                    walkable_dirs = [d for d in MOORE_DIRS if self._step_coord(c.x, c.y, d[0], d[1], child_aq) is not None]
                    if walkable_dirs:
                        off_dx, off_dy = self.rng.choice(walkable_dirs)
                        spawn_pos = self._step_coord(c.x, c.y, off_dx, off_dy, child_aq)
                    else:
                        # No tile supports the mutated habitat here; keep child viable on parent's tile.
                        spawn_pos = (c.x, c.y)
                        if not self._is_walkable(c.x, c.y, child_aq):
                            child_aq = aq
                sx, sy = spawn_pos  # type: ignore[misc]
                child_dom = classify_domain(child_aq)

                clade_id = c.clade_id
                parent_clade = self.clades.get(clade_id)
                cur_cont = region[sy * w + sx] if (is_arch and region[sy * w + sx] in CONTINENT_IDS) else (0 if child_dom == "marine" else c.continent)
                shifted_habitat = self.marine and (child_dom != c_dom)
                if parent_clade is not None:
                    dist = genome_distance(
                        child_genome,
                        parent_clade.founder_genome,
                        child_aq,
                        parent_clade.founder_aquatic,
                    )
                    if dist >= SPECIATION_THRESHOLD or shifted_habitat:
                        new_clade = self._register_clade(
                            child_genome,
                            parent_id=clade_id,
                            continent=cur_cont,
                            aquatic=child_aq,
                        )
                        clade_id = new_clade.clade_id
                        evt = {
                            "type": "speciation",
                            "tick": self.tick,
                            "clade": clade_id,
                            "parent": parent_clade.clade_id,
                            "guild": new_clade.guild,
                            "continent": cur_cont,
                            "domain": child_dom,
                        }
                        self._log_event(evt)
                        if report is not None:
                            report.speciations.append(evt)
                        if shifted_habitat:
                            hevt = {
                                "type": "habitat_shift",
                                "tick": self.tick,
                                "clade": clade_id,
                                "parent": parent_clade.clade_id,
                                "from_domain": c_dom,
                                "to_domain": child_dom,
                                "guild": new_clade.guild,
                            }
                            self._log_event(hevt)
                            if report is not None:
                                report.habitat_shifts.append(hevt)

                # Pride/den continuity: same-clade children near parent's home inherit the den;
                # new species or far dispersers establish their own home base!
                hd_x, hd_y = self._delta(sx, sy, c.home_x, c.home_y)
                keep_home = (
                    clade_id == c.clade_id
                    and child_genome["diet"] > 0.50
                    and (hd_x * hd_x + hd_y * hd_y) <= 26 * 26
                )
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
                    continent=cur_cont,
                    aquatic=child_aq,
                    home_x=(c.home_x if keep_home else sx),
                    home_y=(c.home_y if keep_home else sy),
                )
                newborns.append(child)
                if child_dom == "land":
                    land_pop_cur += 1
                else:
                    marine_pop_cur += 1
                if report is not None:
                    report.births += 1

        self.creatures = [c for c in self.creatures if c.alive] + newborns
        self._refresh_clade_stats(report)

        if allow_reseed:
            has_land = any(c.domain != "marine" for c in self.creatures)
            if not has_land:
                self._reseed_spores(report)
                self._refresh_clade_stats(report)
            if self.marine:
                has_sea = any(c.domain != "land" for c in self.creatures)
                if not has_sea:
                    self._reseed_marine_spores(report)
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
            start_marine_pop=self.marine_pop() + self.amphibian_pop(),
            end_marine_pop=self.marine_pop() + self.amphibian_pop(),
            start_marine_guilds=self.marine_guild_counts(),
            end_marine_guilds=self.marine_guild_counts(),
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
        report.end_marine_pop = self.marine_pop() + self.amphibian_pop()
        report.end_marine_guilds = self.marine_guild_counts()
        self._record_history_snapshot()
        return report

    # ------------------------------------------------------------------
    # Serialization (Lossless JSON Round-Trip + v1.0 / v2.0 Backward Compat)
    # ------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "version": VERSION,
            "topology": self.topology,
            "marine": self.marine,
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
        if self.marine:
            d["marine_max_pop"] = self.marine_max_pop
            d["total_amphibious_crossings"] = self.total_amphibious_crossings
            d["marine_spore_bank"] = self.marine_spore_bank
        if self.tectonics and self.tectonics_state is not None:
            d["tectonics"] = True
            d["tectonics_state"] = self.tectonics_state.to_dict()
        if (
            self.total_standoffs
            or self.total_herd_repels
            or self.total_pack_kills
            or self.total_skirmishes
        ):
            d["social_stats"] = {
                "standoffs": self.total_standoffs,
                "herd_repels": self.total_herd_repels,
                "pack_kills": self.total_pack_kills,
                "skirmishes": self.total_skirmishes,
            }
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TerrariumWorld":
        topology = str(data.get("topology", "toroid"))
        marine = bool(data.get("marine", False))
        marine_max_pop = data.get("marine_max_pop")
        tectonics = bool(data.get("tectonics", False))
        raw_tect = data.get("tectonics_state")
        tectonics_state = TectonicState.from_dict(raw_tect) if (tectonics and raw_tect) else None
        world = cls(
            name=str(data["name"]),
            seed=int(data["seed"]),
            width=int(data["width"]),
            height=int(data["height"]),
            max_pop=int(data.get("max_pop", TOROID_MAX_POP)),
            topology=topology,
            marine=marine,
            marine_max_pop=int(marine_max_pop) if marine_max_pop is not None else None,
            tectonics=tectonics,
            tectonics_state=tectonics_state,
        )
        world.tick = int(data["tick"])
        world.epoch = int(data.get("epoch", 0))
        world.next_creature_id = int(data["next_creature_id"])
        world.next_clade_num = int(data["next_clade_num"])
        world.total_crossings = int(data.get("total_crossings", 0))
        world.total_amphibious_crossings = int(data.get("total_amphibious_crossings", 0))
        sstats = data.get("social_stats") or {}
        world.total_standoffs = int(sstats.get("standoffs", 0))
        world.total_herd_repels = int(sstats.get("herd_repels", 0))
        world.total_pack_kills = int(sstats.get("pack_kills", 0))
        world.total_skirmishes = int(sstats.get("skirmishes", 0))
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
        world.marine_spore_bank = list(data.get("marine_spore_bank", []))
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
# Terminal-Aware Viewport, Braille, Heatmap & Phylogeny Renderers (v5.0)
# ---------------------------------------------------------------------------

@dataclass
class Viewport:
    """Camera window mapping world tile coordinates into terminal character cells."""
    x0: float
    y0: float
    view_w: float
    view_h: float
    cols: int
    rows: int
    zoom: float

    def is_full_native(self, world: TerrariumWorld) -> bool:
        return (
            abs(self.zoom - 1.0) < 1e-6
            and abs(self.x0) < 1e-6
            and abs(self.y0) < 1e-6
            and self.cols == (world.width + 1) // 2
            and self.rows == (world.height + 3) // 4
        )


def _visible_len(text: str) -> int:
    return len(ANSI_RE.sub("", text))


def _clip_ansi(text: str, max_cols: int) -> str:
    """Clip a possibly ANSI-colored line to at most `max_cols` visible columns."""
    if max_cols <= 0 or _visible_len(text) <= max_cols:
        return text
    out: list[str] = []
    vis = 0
    i = 0
    n = len(text)
    has_ansi = False
    limit = max(1, max_cols - 1)
    while i < n and vis < limit:
        if text[i] == "\033":
            m = ANSI_RE.match(text, i)
            if m:
                out.append(m.group(0))
                has_ansi = True
                i = m.end()
                continue
        out.append(text[i])
        vis += 1
        i += 1
    out.append("…")
    if has_ansi:
        out.append(ANSI_RESET)
    return "".join(out)


def _wrap_ansi_items(
    prefix: str,
    items: Sequence[str],
    max_cols: int,
    sep: str = "  ",
    cont_indent: str | None = None,
) -> list[str]:
    """Wrap indivisible ANSI-styled chips onto lines <= `max_cols` without mid-token splits.

    Never lets a horizontal line overflow `max_cols`; when `max_cols <= 0`, emits a
    single joined line. Falls back to `_clip_ansi` only if a single item alone exceeds
    the available width.
    """
    clean_items = [it for it in items if it]
    if not clean_items:
        return [_clip_ansi(prefix.rstrip(), max_cols)] if prefix.strip() else []
    if max_cols <= 0:
        return [prefix + sep.join(clean_items)]

    pref_w = _visible_len(prefix)
    if cont_indent is None:
        # Align continuations cleanly when prefix is a short label, else indent 2 spaces.
        cont_indent = " " * min(pref_w, 10) if pref_w <= max(4, max_cols // 3) else "  "
    cont_w = _visible_len(cont_indent)
    sep_w = _visible_len(sep)

    lines: list[str] = []
    cur = prefix
    cur_w = pref_w
    has_any_on_line = False

    for item in clean_items:
        item_w = _visible_len(item)
        if not has_any_on_line:
            if cur_w + item_w <= max_cols:
                cur += item
                cur_w += item_w
                has_any_on_line = True
            elif pref_w > cont_w and cont_w + item_w <= max_cols and not lines and prefix.strip():
                # Label alone on first line, item cleanly indented on next line
                lines.append(_clip_ansi(prefix.rstrip(), max_cols))
                cur = cont_indent + item
                cur_w = cont_w + item_w
                has_any_on_line = True
            else:
                lines.append(_clip_ansi(cur + item, max_cols))
                cur = cont_indent
                cur_w = cont_w
                has_any_on_line = False
        else:
            if cur_w + sep_w + item_w <= max_cols:
                cur += sep + item
                cur_w += sep_w + item_w
            else:
                lines.append(cur)
                if cont_w + item_w <= max_cols:
                    cur = cont_indent + item
                    cur_w = cont_w + item_w
                    has_any_on_line = True
                else:
                    lines.append(_clip_ansi(cont_indent + item, max_cols))
                    cur = cont_indent
                    cur_w = cont_w
                    has_any_on_line = False

    if has_any_on_line:
        lines.append(cur)
    return lines


HUD_MODES = ("auto", "full", "compact", "minimal")


def parse_center_arg(spec: str | None) -> tuple[float, float] | None:
    if not spec:
        return None
    parts = spec.replace(":", ",").split(",")
    if len(parts) != 2:
        raise ValueError(f"Invalid --center {spec!r}; expected X,Y (e.g. 256,128)")
    return float(parts[0].strip()), float(parts[1].strip())


def resolve_clade_center(world: TerrariumWorld, clade_query: str) -> tuple[float, float] | None:
    """Find the mean (x, y) centroid of a living clade (exact or prefix match)."""
    q = clade_query.strip().lower()
    if not q:
        return None
    exact = [c for c in world.creatures if c.alive and c.clade_id.lower() == q]
    members = exact or [c for c in world.creatures if c.alive and c.clade_id.lower().startswith(q)]
    if not members:
        return None
    return (
        sum(c.x for c in members) / len(members),
        sum(c.y for c in members) / len(members),
    )


def compute_viewport(
    world: TerrariumWorld,
    zoom: float | None = None,
    center: tuple[float, float] | None = None,
    cols: int | None = None,
    rows: int | None = None,
    fit: bool = False,
    hud_rows: int = 11,
) -> Viewport:
    """Compute a wrap-safe terminal Viewport for macro overview or coordinate zoom-in."""
    nat_cols = (world.width + 1) // 2
    nat_rows = (world.height + 3) // 4

    if not fit and zoom is None and center is None and cols is None and rows is None:
        return Viewport(
            x0=0.0,
            y0=0.0,
            view_w=float(world.width),
            view_h=float(world.height),
            cols=nat_cols,
            rows=nat_rows,
            zoom=1.0,
        )

    term_size = shutil.get_terminal_size(fallback=(100, 34))
    # Leave 2 border columns + 1 right-margin safety column so lines never trigger terminal autowrap
    max_cols = max(20, cols if cols is not None else (term_size.columns - 3))
    max_rows = max(6, rows if rows is not None else (term_size.lines - hud_rows))

    if zoom is None:
        # Auto-fit: stay exact 1:1 if world fits inside window; otherwise macro zoom-out!
        if nat_cols <= max_cols and nat_rows <= max_rows:
            eff_zoom = 1.0
            out_cols = nat_cols
            out_rows = nat_rows
        else:
            eff_zoom = min((max_cols * 2.0) / world.width, (max_rows * 4.0) / world.height)
            eff_zoom = max(0.05, min(1.0, eff_zoom))
            out_cols = max(12, min(max_cols, int(math.ceil((world.width * eff_zoom) / 2.0))))
            out_rows = max(6, min(max_rows, int(math.ceil((world.height * eff_zoom) / 4.0))))
    else:
        eff_zoom = clamp(float(zoom), 0.05, 8.0)
        if cols is not None:
            out_cols = max(12, cols)
        else:
            out_cols = max(12, min(max_cols, int(math.ceil((world.width * eff_zoom) / 2.0))))
        if rows is not None:
            out_rows = max(6, rows)
        else:
            out_rows = max(6, min(max_rows, int(math.ceil((world.height * eff_zoom) / 4.0))))

    view_w = min(float(world.width), (out_cols * 2.0) / eff_zoom)
    view_h = min(float(world.height), (out_rows * 4.0) / eff_zoom)
    cx = (world.width * 0.5) if center is None else float(center[0])
    cy = (world.height * 0.5) if center is None else float(center[1])
    x0 = clamp(cx - view_w * 0.5, 0.0, max(0.0, world.width - view_w))
    y0 = clamp(cy - view_h * 0.5, 0.0, max(0.0, world.height - view_h))
    return Viewport(
        x0=x0,
        y0=y0,
        view_w=view_w,
        view_h=view_h,
        cols=out_cols,
        rows=out_rows,
        zoom=eff_zoom,
    )


def render_braille_grid(
    world: TerrariumWorld,
    use_color: bool = True,
    ascii_mode: bool = False,
    viewport: Viewport | None = None,
) -> list[str]:
    """Render continents, ocean kelp/plankton, flora & land/marine creatures onto 2x4 Braille."""
    is_arch = world.has_ocean
    has_marine = world.marine
    prio_map = {g: i for i, g in enumerate(GUILD_PRIORITY)}

    # Zoomed / fitted viewport path (O(cols * rows + creatures) — fast even on 1024x512!)
    if viewport is not None and not viewport.is_full_native(world):
        cols = viewport.cols
        rows = viewport.rows
        sub_w = cols * 2
        sub_h = rows * 4
        x0 = viewport.x0
        y0 = viewport.y0
        step_x = viewport.view_w / max(1, sub_w)
        step_y = viewport.view_h / max(1, sub_h)
        inv_sx = 1.0 / max(1e-9, step_x)
        inv_sy = 1.0 / max(1e-9, step_y)

        creature_mask = [[0] * cols for _ in range(rows)]
        creature_prio = [[99] * cols for _ in range(rows)]
        flora_mask = [[0] * cols for _ in range(rows)]
        flora_sum = [[0.0] * cols for _ in range(rows)]
        kelp_mask = [[0] * cols for _ in range(rows)]
        shelf_cell = [[False] * cols for _ in range(rows)]
        land_mask = [[0] * cols for _ in range(rows)]
        coast_mask = [[0] * cols for _ in range(rows)]
        bridge_mask = [[0] * cols for _ in range(rows)]
        orogen_mask = [[0] * cols for _ in range(rows)]

        stamp = 2 if viewport.zoom >= 1.65 else 1
        x1 = x0 + viewport.view_w
        y1 = y0 + viewport.view_h
        for c in world.creatures:
            if not c.alive:
                continue
            if not (x0 <= c.x < x1 and y0 <= c.y < y1):
                continue
            px = int((c.x - x0) * inv_sx)
            py = int((c.y - y0) * inv_sy)
            p = prio_map[c.guild]
            for sy_s in range(stamp):
                ppy = py + sy_s
                if ppy < 0 or ppy >= sub_h:
                    continue
                cy = ppy >> 2
                by = ppy & 3
                for sx_s in range(stamp):
                    ppx = px + sx_s
                    if ppx < 0 or ppx >= sub_w:
                        continue
                    cx = ppx >> 1
                    creature_mask[cy][cx] |= BRAILLE_BITS[by][ppx & 1]
                    if p < creature_prio[cy][cx]:
                        creature_prio[cy][cx] = p

        w = world.width
        h = world.height
        food = world.food
        region = world.region
        depth = world.water_depth
        macro_out = step_x > 1.25 or step_y > 1.25

        for py in range(sub_h):
            cy = py >> 2
            by = py & 3
            wy0 = int(y0 + py * step_y)
            if wy0 < 0:
                wy0 = 0
            elif wy0 >= h:
                wy0 = h - 1
            wy1 = min(h - 1, int(y0 + (py + 0.85) * step_y)) if macro_out else wy0
            row_off0 = wy0 * w
            row_off1 = wy1 * w
            for px in range(sub_w):
                cx = px >> 1
                bit = BRAILLE_BITS[by][px & 1]
                wx0 = int(x0 + px * step_x)
                if wx0 < 0:
                    wx0 = 0
                elif wx0 >= w:
                    wx0 = w - 1
                wx1 = min(w - 1, int(x0 + (px + 0.85) * step_x)) if macro_out else wx0

                idx = row_off0 + wx0
                reg = region[idx] if is_arch else REGION_VERDANT
                if macro_out and is_arch:
                    # Sample 4 footprint corners so slender bridges, peaks & coastlines never vanish!
                    r_a = reg
                    r_b = region[row_off0 + wx1]
                    r_c = region[row_off1 + wx0]
                    r_d = region[row_off1 + wx1]
                    has_w = (r_a == REGION_WATER or r_b == REGION_WATER or r_c == REGION_WATER or r_d == REGION_WATER)
                    has_l = (r_a != REGION_WATER or r_b != REGION_WATER or r_c != REGION_WATER or r_d != REGION_WATER)
                    if r_a == REGION_OROGEN or r_b == REGION_OROGEN or r_c == REGION_OROGEN or r_d == REGION_OROGEN:
                        orogen_mask[cy][cx] |= bit
                        land_mask[cy][cx] |= bit
                        continue
                    if r_a == REGION_BRIDGE or r_b == REGION_BRIDGE or r_c == REGION_BRIDGE or r_d == REGION_BRIDGE:
                        bridge_mask[cy][cx] |= bit
                        land_mask[cy][cx] |= bit
                        continue
                    if has_w and has_l:
                        coast_mask[cy][cx] |= bit
                        land_mask[cy][cx] |= bit
                    elif has_l:
                        land_mask[cy][cx] |= bit
                    else:
                        if has_marine:
                            lvl = food[idx]
                            if depth[idx] <= SHELF_MAX_DEPTH:
                                shelf_cell[cy][cx] = True
                            if (lvl >= 22 and ((px + py) & 1) == 0 and (py & 1) == 0) or (
                                lvl >= 13 and (px & 1) == 0 and (py & 3) == 0
                            ):
                                kelp_mask[cy][cx] |= bit
                        continue
                    lvl = max(food[idx], food[row_off1 + wx1])
                else:
                    if reg == REGION_WATER:
                        if has_marine:
                            lvl = food[idx]
                            if depth[idx] <= SHELF_MAX_DEPTH:
                                shelf_cell[cy][cx] = True
                            if (lvl >= 22 and ((px + py) & 1) == 0 and (py & 1) == 0) or (
                                lvl >= 12 and (px & 1) == 0 and (py & 3) == 0
                            ):
                                kelp_mask[cy][cx] |= bit
                        continue
                    if reg == REGION_BRIDGE:
                        bridge_mask[cy][cx] |= bit
                    elif reg == REGION_OROGEN:
                        orogen_mask[cy][cx] |= bit
                        land_mask[cy][cx] |= bit
                    else:
                        land_mask[cy][cx] |= bit
                    lvl = food[idx]

                flora_sum[cy][cx] += lvl
                if lvl >= 24:
                    show = ((px + py) & 1) == 0
                elif lvl >= 14:
                    show = (px & 1) == 0 and (py & 1) == 0
                elif lvl >= 7:
                    show = (px & 1) == 0 and (py & 3) == 0
                else:
                    show = False
                if show:
                    flora_mask[cy][cx] |= bit

        lines: list[str] = []
        for cy in range(rows):
            out: list[str] = []
            active_color = ""
            for cx in range(cols):
                cmask = creature_mask[cy][cx]
                if cmask:
                    guild = GUILD_PRIORITY[creature_prio[cy][cx]]
                    ch = ASCII_GUILD_GLYPHS[guild] if ascii_mode else chr(BRAILLE_BASE | cmask)
                    color = GUILD_COLORS[guild] if use_color else ""
                elif is_arch and orogen_mask[cy][cx]:
                    ch = "M" if ascii_mode else chr(BRAILLE_BASE | orogen_mask[cy][cx])
                    color = ANSI_OROGEN if use_color else ""
                elif is_arch and bridge_mask[cy][cx]:
                    ch = "=" if ascii_mode else chr(BRAILLE_BASE | bridge_mask[cy][cx])
                    color = ANSI_BRIDGE if use_color else ""
                elif is_arch and coast_mask[cy][cx]:
                    ch = "," if ascii_mode else chr(BRAILLE_BASE | coast_mask[cy][cx])
                    color = ANSI_COAST if use_color else ""
                else:
                    fmask = flora_mask[cy][cx]
                    kmask = kelp_mask[cy][cx]
                    lmask = land_mask[cy][cx]
                    avg_food = flora_sum[cy][cx] / 8.0
                    if is_arch and lmask == 0:
                        if has_marine and kmask:
                            ch = "~" if ascii_mode else chr(BRAILLE_BASE | kmask)
                            color = (ANSI_KELP if shelf_cell[cy][cx] else ANSI_PLANKTON) if use_color else ""
                        else:
                            ch = "~" if ascii_mode else " "
                            color = ANSI_WATER if (use_color and ascii_mode) else ""
                    elif fmask:
                        ch = (":" if avg_food >= 14 else ".") if ascii_mode else chr(BRAILLE_BASE | fmask)
                        color = (ANSI_LUSH if avg_food >= 14 else ANSI_FLORA) if use_color else ""
                    elif is_arch and lmask != 0xFF:
                        ch = "," if ascii_mode else chr(BRAILLE_BASE | (lmask & 0x55))
                        color = ANSI_COAST if use_color else ""
                    else:
                        ch = ("." if (not is_arch and avg_food >= 4) else " ") if ascii_mode else " "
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

    # Native 1:1 full-map Braille fast path (exact v4.0 compatibility)
    cols = (world.width + 1) // 2
    rows = (world.height + 3) // 4

    creature_mask = [[0] * cols for _ in range(rows)]
    creature_prio = [[99] * cols for _ in range(rows)]
    flora_mask = [[0] * cols for _ in range(rows)]
    flora_sum = [[0] * cols for _ in range(rows)]
    kelp_mask = [[0] * cols for _ in range(rows)]
    kelp_sum = [[0] * cols for _ in range(rows)]
    shelf_cell = [[False] * cols for _ in range(rows)]
    land_mask = [[0] * cols for _ in range(rows)]
    bridge_mask = [[0] * cols for _ in range(rows)]
    orogen_mask = [[0] * cols for _ in range(rows)]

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
    depth = world.water_depth
    for y in range(world.height):
        cy = y // 4
        sub_y = y & 3
        row_off = y * w
        for x in range(w):
            idx = row_off + x
            cx = x // 2
            bit = BRAILLE_BITS[sub_y][x & 1]
            reg = region[idx] if is_arch else REGION_VERDANT
            if reg == REGION_WATER:
                if has_marine:
                    lvl = food[idx]
                    kelp_sum[cy][cx] += lvl
                    if depth[idx] <= SHELF_MAX_DEPTH:
                        shelf_cell[cy][cx] = True
                    if lvl >= 22:
                        show_k = ((x + y) & 1) == 0 and (y & 1) == 0
                    elif lvl >= 12:
                        show_k = (x & 1) == 0 and (y & 3) == 0
                    else:
                        show_k = False
                    if show_k:
                        kelp_mask[cy][cx] |= bit
                continue
            if reg == REGION_BRIDGE:
                bridge_mask[cy][cx] |= bit
            elif reg == REGION_OROGEN:
                orogen_mask[cy][cx] |= bit
                land_mask[cy][cx] |= bit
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

    lines = []
    for cy in range(rows):
        out = []
        active_color = ""
        for cx in range(cols):
            cmask = creature_mask[cy][cx]
            if cmask:
                guild = GUILD_PRIORITY[creature_prio[cy][cx]]
                ch = ASCII_GUILD_GLYPHS[guild] if ascii_mode else chr(BRAILLE_BASE | cmask)
                color = GUILD_COLORS[guild] if use_color else ""
            elif is_arch and orogen_mask[cy][cx]:
                omask = orogen_mask[cy][cx]
                ch = "M" if ascii_mode else chr(BRAILLE_BASE | omask)
                color = ANSI_OROGEN if use_color else ""
            elif is_arch and bridge_mask[cy][cx]:
                bmask = bridge_mask[cy][cx]
                ch = "=" if ascii_mode else chr(BRAILLE_BASE | bmask)
                color = ANSI_BRIDGE if use_color else ""
            else:
                fmask = flora_mask[cy][cx]
                kmask = kelp_mask[cy][cx]
                lmask = land_mask[cy][cx]
                avg_food = flora_sum[cy][cx] / 8.0
                if is_arch and lmask == 0:
                    if has_marine and kmask:
                        ch = "~" if ascii_mode else chr(BRAILLE_BASE | kmask)
                        color = (ANSI_KELP if shelf_cell[cy][cx] else ANSI_PLANKTON) if use_color else ""
                    else:
                        ch = "~" if ascii_mode else " "
                        color = ANSI_WATER if (use_color and ascii_mode) else ""
                elif fmask:
                    if ascii_mode:
                        ch = ":" if avg_food >= 14 else "."
                    else:
                        ch = chr(BRAILLE_BASE | fmask)
                    color = (ANSI_LUSH if avg_food >= 14 else ANSI_FLORA) if use_color else ""
                elif is_arch and lmask != 0xFF:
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
    viewport: Viewport | None = None,
) -> list[str]:
    """Render a flora, fertility, biome, ocean-currents, plate-tectonics, or tribes heatmap."""
    if mode not in HEATMAP_MODES:
        raise ValueError(f"Unsupported heatmap mode: {mode!r}")

    vp = viewport if viewport is not None else compute_viewport(world, fit=False)
    cols = vp.cols
    rows = vp.rows
    is_arch = world.has_ocean
    has_marine = world.marine
    cell_wx = vp.view_w / max(1, cols)
    cell_wy = vp.view_h / max(1, rows)
    inv_cwx = 1.0 / max(1e-9, cell_wx)
    inv_cwy = 1.0 / max(1e-9, cell_wy)
    x0, y0 = vp.x0, vp.y0
    x1, y1 = x0 + vp.view_w, y0 + vp.view_h

    # Tribes mode: map top 10 living clades to distinct palette indices + predator home dens!
    clade_rank: dict[str, int] = {}
    tribe_votes: list[list[Counter[int]]] = []
    den_cells: dict[tuple[int, int], int] = {}
    if mode == "tribes":
        for rank_i, (cid, _, _) in enumerate(world.living_clades()[: len(TRIBE_PALETTE)]):
            clade_rank[cid] = rank_i
        tribe_votes = [[Counter() for _ in range(cols)] for _ in range(rows)]
        for c in world.creatures:
            if not c.alive:
                continue
            rk = clade_rank.get(c.clade_id, -1)
            if x0 <= c.x < x1 and y0 <= c.y < y1:
                cx = min(cols - 1, max(0, int((c.x - x0) * inv_cwx)))
                cy = min(rows - 1, max(0, int((c.y - y0) * inv_cwy)))
                tribe_votes[cy][cx][rk] += 1
            if c.genome["diet"] > 0.54 and x0 <= c.home_x < x1 and y0 <= c.home_y < y1:
                hx = min(cols - 1, max(0, int((c.home_x - x0) * inv_cwx)))
                hy = min(rows - 1, max(0, int((c.home_y - y0) * inv_cwy)))
                if (hx, hy) not in den_cells:
                    den_cells[(hx, hy)] = rk

    creature_prio = [[99] * cols for _ in range(rows)]
    val_sum = [[0.0] * cols for _ in range(rows)]
    val_cnt = [[0] * cols for _ in range(rows)]
    sea_val_sum = [[0.0] * cols for _ in range(rows)]
    sea_val_cnt = [[0] * cols for _ in range(rows)]
    cur_x_sum = [[0.0] * cols for _ in range(rows)]
    cur_y_sum = [[0.0] * cols for _ in range(rows)]
    shelf_cnt = [[0] * cols for _ in range(rows)]
    land_cnt = [[0] * cols for _ in range(rows)]
    has_bridge = [[False] * cols for _ in range(rows)]
    has_orogen = [[False] * cols for _ in range(rows)]
    reg_votes: list[list[Counter[int]]] = [[Counter() for _ in range(cols)] for _ in range(rows)]

    # Precompute plate velocity arrows near each plate's centroid for --heatmap tectonics
    plate_arrow_cells: dict[tuple[int, int], tuple[str, str]] = {}
    if mode == "tectonics" and world.topology == "archipelago" and world.tectonics and world.tectonics_state is not None and world.plate_templates is not None:
        arrows = CURRENT_ARROWS_ASCII if ascii_mode else CURRENT_ARROWS_UNICODE
        for cid in CONTINENT_IDS:
            p = world.tectonics_state.plates[cid]
            bcx, bcy = world.plate_templates["plate_centroids"][cid]
            wx_p, wy_p = bcx + p.ox, bcy + p.oy
            if x0 <= wx_p < x1 and y0 <= wy_p < y1:
                ax_cell = max(0, min(cols - 1, int((wx_p - x0) * inv_cwx)))
                ay_cell = max(0, min(rows - 1, int((wy_p - y0) * inv_cwy)))
                _, akey = vector_compass(p.vx, p.vy)
                plate_arrow_cells[(ax_cell, ay_cell)] = (arrows[akey], ANSI_BOLD)

    prio_map = {g: i for i, g in enumerate(GUILD_PRIORITY)}
    if mode not in ("tectonics", "tribes"):
        for c in world.creatures:
            if not c.alive:
                continue
            if not (x0 <= c.x < x1 and y0 <= c.y < y1):
                continue
            cx = min(cols - 1, max(0, int((c.x - x0) * inv_cwx)))
            cy = min(rows - 1, max(0, int((c.y - y0) * inv_cwy)))
            p = prio_map[c.guild]
            if p < creature_prio[cy][cx]:
                creature_prio[cy][cx] = p

    w = world.width
    h = world.height
    is_flora = mode == "flora"
    source = world.food if is_flora else world.fertility
    sea_source = world.food if is_flora else world.marine_fertility
    scale = float(MAX_FOOD) if is_flora else 1.0
    region = world.region
    depth = world.water_depth

    # Sample up to 2x2 points per cell in viewport space (O(cols * rows) — fast at any scale!)
    if vp.is_full_native(world):
        for y in range(h):
            cy = y // 4
            row_off = y * w
            for x in range(w):
                cx = x // 2
                idx = row_off + x
                reg = region[idx] if is_arch else REGION_VERDANT
                if reg == REGION_BRIDGE:
                    has_bridge[cy][cx] = True
                elif reg == REGION_OROGEN:
                    has_orogen[cy][cx] = True
                if reg != REGION_WATER:
                    land_cnt[cy][cx] += 1
                    reg_votes[cy][cx][reg] += 1
                    if mode in ("flora", "fertility"):
                        val_sum[cy][cx] += source[idx] / scale
                        val_cnt[cy][cx] += 1
                else:
                    if is_arch:
                        if depth[idx] <= SHELF_MAX_DEPTH:
                            shelf_cnt[cy][cx] += 1
                        cur_x_sum[cy][cx] += world.cur_x[idx]
                        cur_y_sum[cy][cx] += world.cur_y[idx]
                        if mode in ("flora", "fertility") and has_marine:
                            sea_val_sum[cy][cx] += sea_source[idx] / scale
                            sea_val_cnt[cy][cx] += 1
                    elif mode in ("flora", "fertility"):
                        val_sum[cy][cx] += source[idx] / scale
                        val_cnt[cy][cx] += 1
    else:
        for cy in range(rows):
            wy_samples = (
                max(0, min(h - 1, int(y0 + (cy + 0.25) * cell_wy))),
                max(0, min(h - 1, int(y0 + (cy + 0.75) * cell_wy))),
            )
            for cx in range(cols):
                wx_samples = (
                    max(0, min(w - 1, int(x0 + (cx + 0.25) * cell_wx))),
                    max(0, min(w - 1, int(x0 + (cx + 0.75) * cell_wx))),
                )
                for wy in wy_samples:
                    row_off = wy * w
                    for wx in wx_samples:
                        idx = row_off + wx
                        reg = region[idx] if is_arch else REGION_VERDANT
                        if reg == REGION_BRIDGE:
                            has_bridge[cy][cx] = True
                        elif reg == REGION_OROGEN:
                            has_orogen[cy][cx] = True
                        if reg != REGION_WATER:
                            land_cnt[cy][cx] += 1
                            reg_votes[cy][cx][reg] += 1
                            if mode in ("flora", "fertility"):
                                val_sum[cy][cx] += source[idx] / scale
                                val_cnt[cy][cx] += 1
                        else:
                            if is_arch:
                                if depth[idx] <= SHELF_MAX_DEPTH:
                                    shelf_cnt[cy][cx] += 1
                                cur_x_sum[cy][cx] += world.cur_x[idx]
                                cur_y_sum[cy][cx] += world.cur_y[idx]
                                if mode in ("flora", "fertility") and has_marine:
                                    sea_val_sum[cy][cx] += sea_source[idx] / scale
                                    sea_val_cnt[cy][cx] += 1
                            elif mode in ("flora", "fertility"):
                                val_sum[cy][cx] += source[idx] / scale
                                val_cnt[cy][cx] += 1

    ramp = HEATMAP_CHARS_ASCII if ascii_mode else HEATMAP_CHARS_UNICODE
    palette = HEATMAP_FLORA_COLORS if is_flora else HEATMAP_FERTILITY_COLORS
    thresholds = (0.08, 0.24, 0.44, 0.68) if is_flora else (0.16, 0.34, 0.56, 0.78)
    biome_chars = HEATMAP_BIOME_CHARS_ASCII if ascii_mode else HEATMAP_BIOME_CHARS_UNICODE
    arrows = CURRENT_ARROWS_ASCII if ascii_mode else CURRENT_ARROWS_UNICODE
    t_glyphs = TRIBE_GLYPHS_ASCII if ascii_mode else TRIBE_GLYPHS_UNICODE

    lines: list[str] = []
    for cy in range(rows):
        out: list[str] = []
        active_color = ""
        for cx in range(cols):
            prio = creature_prio[cy][cx]
            if mode == "tribes":
                if (cx, cy) in den_cells:
                    rk = den_cells[(cx, cy)]
                    ch = "H" if ascii_mode else "⌂"
                    color = (ANSI_BOLD + (TRIBE_PALETTE[rk] if rk >= 0 else "\033[97m")) if use_color else ""
                elif tribe_votes[cy][cx]:
                    rk, _ = tribe_votes[cy][cx].most_common(1)[0]
                    if rk >= 0:
                        ch = t_glyphs[rk % len(t_glyphs)]
                        color = TRIBE_PALETTE[rk % len(TRIBE_PALETTE)] if use_color else ""
                    else:
                        ch = "*" if ascii_mode else "·"
                        color = ANSI_DIM if use_color else ""
                elif has_orogen[cy][cx]:
                    ch = biome_chars[REGION_OROGEN]
                    color = ANSI_DIM if use_color else ""
                elif has_bridge[cy][cx]:
                    ch = biome_chars[REGION_BRIDGE]
                    color = ANSI_BRIDGE if use_color else ""
                elif land_cnt[cy][cx] > 0:
                    ch = "." if ascii_mode else "░"
                    color = ANSI_DIM if use_color else ""
                else:
                    if shelf_cnt[cy][cx] > 0:
                        ch = "~" if ascii_mode else "≈"
                        color = ANSI_WATER if use_color else ""
                    else:
                        ch = " "
                        color = ""
            elif mode == "tectonics":
                if (cx, cy) in plate_arrow_cells:
                    ch, color = plate_arrow_cells[(cx, cy)]
                    if not use_color:
                        color = ""
                elif has_orogen[cy][cx]:
                    ch = biome_chars[REGION_OROGEN]
                    color = HEATMAP_BIOME_COLORS[REGION_OROGEN] if use_color else ""
                elif has_bridge[cy][cx]:
                    ch = biome_chars[REGION_BRIDGE]
                    color = HEATMAP_BIOME_COLORS[REGION_BRIDGE] if use_color else ""
                elif land_cnt[cy][cx] > 0:
                    dom_reg = reg_votes[cy][cx].most_common(1)[0][0]
                    ch = biome_chars[dom_reg]
                    color = HEATMAP_BIOME_COLORS[dom_reg] if use_color else ""
                else:
                    if shelf_cnt[cy][cx] > 0:
                        ch = "~" if ascii_mode else "≈"
                        color = ANSI_SHELF if use_color else ""
                    else:
                        ch = biome_chars[REGION_WATER]
                        color = HEATMAP_BIOME_COLORS[REGION_WATER] if use_color else ""
            elif prio < 99:
                guild = GUILD_PRIORITY[prio]
                ch = ASCII_GUILD_GLYPHS[guild] if ascii_mode else HEATMAP_GUILD_GLYPHS[guild]
                color = HEATMAP_GUILD_COLORS[guild] if use_color else ""
            elif mode == "currents":
                if has_orogen[cy][cx]:
                    ch = biome_chars[REGION_OROGEN]
                    color = HEATMAP_BIOME_COLORS[REGION_OROGEN] if use_color else ""
                elif has_bridge[cy][cx]:
                    ch = "=" if ascii_mode else "═"
                    color = ANSI_BRIDGE if use_color else ""
                elif land_cnt[cy][cx] > 0:
                    dom_reg = reg_votes[cy][cx].most_common(1)[0][0]
                    ch = biome_chars[dom_reg]
                    color = HEATMAP_BIOME_COLORS[dom_reg] if use_color else ""
                else:
                    vx = cur_x_sum[cy][cx]
                    vy = cur_y_sum[cy][cx]
                    mag = math.hypot(vx, vy)
                    if mag < 1e-4:
                        key = (0, 0)
                    else:
                        ax = 1 if vx / mag > 0.38 else (-1 if vx / mag < -0.38 else 0)
                        ay = 1 if vy / mag > 0.38 else (-1 if vy / mag < -0.38 else 0)
                        key = (ax, ay)
                    ch = arrows[key]
                    color = (ANSI_SHELF if shelf_cnt[cy][cx] > 0 else ANSI_WATER) if use_color else ""
            elif mode == "biome":
                if has_orogen[cy][cx]:
                    dom_reg = REGION_OROGEN
                    ch = biome_chars[dom_reg]
                    color = HEATMAP_BIOME_COLORS[dom_reg] if use_color else ""
                elif has_bridge[cy][cx]:
                    dom_reg = REGION_BRIDGE
                    ch = biome_chars[dom_reg]
                    color = HEATMAP_BIOME_COLORS[dom_reg] if use_color else ""
                elif land_cnt[cy][cx] == 0:
                    if has_marine and shelf_cnt[cy][cx] > 0:
                        ch = "~" if ascii_mode else "≈"
                        color = ANSI_SHELF if use_color else ""
                    else:
                        ch = biome_chars[REGION_WATER]
                        color = HEATMAP_BIOME_COLORS[REGION_WATER] if use_color else ""
                else:
                    dom_reg = reg_votes[cy][cx].most_common(1)[0][0]
                    ch = biome_chars[dom_reg]
                    color = HEATMAP_BIOME_COLORS[dom_reg] if use_color else ""
            else:
                if is_arch and land_cnt[cy][cx] == 0:
                    if has_marine and sea_val_cnt[cy][cx] > 0:
                        avg = sea_val_sum[cy][cx] / sea_val_cnt[cy][cx]
                        lvl = 0 if avg < thresholds[0] else (1 if avg < thresholds[1] else (2 if avg < thresholds[2] else (3 if avg < thresholds[3] else 4)))
                        ch = ("~" if ascii_mode else "·") if lvl == 0 else ramp[lvl]
                        color = (ANSI_WATER if lvl == 0 else HEATMAP_MARINE_FLORA_COLORS[lvl]) if use_color else ""
                    else:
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


def _resolve_hud_mode(hud: str, for_watch: bool = False) -> str:
    """Resolve 'auto' HUD density based on terminal height (watch favors compact on short screens)."""
    if hud in ("full", "compact", "minimal"):
        return hud
    if not for_watch:
        return "full"
    term_lines = shutil.get_terminal_size(fallback=(100, 34)).lines
    if term_lines <= 22:
        return "minimal"
    if term_lines <= 34:
        return "compact"
    return "full"


def render_view(
    world: TerrariumWorld,
    use_color: bool = True,
    ascii_mode: bool = False,
    show_sparkline: bool = True,
    heatmap: str | None = None,
    viewport: Viewport | None = None,
    fit: bool = False,
    zoom: float | None = None,
    center: tuple[float, float] | None = None,
    cols: int | None = None,
    rows: int | None = None,
    status_hint: str | None = None,
    hud: str = "full",
) -> str:
    """Render full terrarium frame with token-wrapped, narrow-terminal-safe HUD sections.

    Every readout & legend line wraps cleanly between logical tokens so narrow terminals
    scroll vertically without mid-line horizontal wrap glitches or clipped data.
    """
    eff_hud = _resolve_hud_mode(hud, for_watch=False)
    vp = (
        viewport
        if viewport is not None
        else compute_viewport(world, zoom=zoom, center=center, cols=cols, rows=rows, fit=fit)
    )
    season, richness, _ = season_info(world.tick)
    guilds = world.guild_counts()
    traits = world.mean_traits()
    h_guild = world.guild_diversity()
    if heatmap:
        grid_lines = render_heatmap_grid(
            world, mode=heatmap, use_color=use_color, ascii_mode=ascii_mode, viewport=vp
        )
    else:
        grid_lines = render_braille_grid(
            world, use_color=use_color, ascii_mode=ascii_mode, viewport=vp
        )
    inner_w = vp.cols
    if cols is not None:
        max_line_w = inner_w + 2
    elif fit:
        term_cols = shutil.get_terminal_size(fallback=(100, 34)).columns
        # Stay strictly inside term_cols - 1 to prevent deferred-wrap glitches on edge columns
        max_line_w = max(inner_w + 2, term_cols - 1) if sys.stdout.isatty() else max(inner_w + 2, min(term_cols - 1, 98))
    else:
        max_line_w = 0

    def style(text: str, code: str) -> str:
        return f"{code}{text}{ANSI_RESET}" if use_color and code else text

    def add_wrapped(
        target: list[str],
        label: str,
        items: Sequence[str],
        sep: str = "  ",
        label_code: str = ANSI_DIM,
        cont_indent: str | None = None,
    ) -> None:
        pref = style(label, label_code) if label else ""
        target.extend(_wrap_ansi_items(pref, items, max_line_w, sep=sep, cont_indent=cont_indent))

    mode_tag = f" [heatmap:{heatmap}]" if heatmap else ""
    if world.has_ocean:
        topo_bits = [world.topology]
        if world.marine:
            topo_bits.append("marine")
        if world.tectonics:
            topo_bits.append("tectonics")
        topo_tag = "+".join(topo_bits)
    else:
        topo_tag = "toroid"

    if world.marine:
        l_pop = world.land_pop()
        m_pop = world.marine_pop()
        a_pop = world.amphibian_pop()
        pop_desc = f"{len(world.creatures)} ({l_pop}L/{m_pop}M" + (f"/{a_pop}A)" if a_pop else ")")
        div_desc = f"H'={h_guild:.2f}L/{world.marine_diversity():.2f}M"
        food_desc = f"flora {world.mean_flora():.1f} · kelp {world.mean_kelp():.1f}"
    else:
        pop_desc = str(len(world.creatures))
        div_desc = f"H'={h_guild:.2f}b"
        food_desc = f"flora {world.mean_flora():.1f}/{MAX_FOOD}"

    header_items = [
        style(f"TERRARIUM [{world.name}]{mode_tag}", ANSI_BOLD),
        style(f"({topo_tag})", ANSI_DIM),
        style(f"tick {world.tick} (epoch {world.epoch})", ANSI_BOLD),
        season,
        f"pop {pop_desc}",
        f"gen {world.max_generation()}",
        div_desc,
        food_desc,
    ]

    h_bar = "─" * inner_w
    top_border = style(f"┌{h_bar}┐", ANSI_FRAME)
    bot_border = style(f"└{h_bar}┘", ANSI_FRAME)
    side = style("│", ANSI_FRAME)

    out: list[str] = []
    out.extend(_wrap_ansi_items("", header_items, max_line_w, sep="  ", cont_indent="  "))
    out.append(top_border)
    for line in grid_lines:
        out.append(f"{side}{line}{side}")
    out.append(bot_border)

    # Viewport coordinate & controls strip (wrapped cleanly across lines when narrow)
    if not vp.is_full_native(world) or status_hint:
        vx0 = int(round(vp.x0))
        vy0 = int(round(vp.y0))
        vx1 = min(world.width, int(round(vp.x0 + vp.view_w)))
        vy1 = min(world.height, int(round(vp.y0 + vp.view_h)))
        v_items = [
            style(f"x:{vx0}..{vx1} y:{vy0}..{vy1}", ANSI_DIM),
            style(f"zoom:{vp.zoom:.2f}x", ANSI_DIM),
            style(f"map:{world.width}x{world.height}", ANSI_DIM),
        ]
        if status_hint:
            v_items.append(style(status_hint, ANSI_DIM))
        add_wrapped(out, "View   ", v_items, sep="  ", label_code=ANSI_DIM, cont_indent="       ")

    # Legend block: Land guilds (or Tribes), separate Map Key line for heatmaps, and Ocean guilds
    if heatmap == "tribes":
        t_glyphs = TRIBE_GLYPHS_ASCII if ascii_mode else TRIBE_GLYPHS_UNICODE
        t_parts = [f"{style('H' if ascii_mode else '⌂', ANSI_BOLD)} Den"]
        max_tribes = 4 if eff_hud == "minimal" else 6
        for rk, (cid, cnt, rec) in enumerate(world.living_clades()[:max_tribes]):
            sym = style(t_glyphs[rk % len(t_glyphs)], TRIBE_PALETTE[rk % len(TRIBE_PALETTE)])
            t_parts.append(f"{sym} {cid}({cnt},{GUILD_LABELS[rec.guild][0]})")
        add_wrapped(out, "Tribes ", t_parts, sep="  ", label_code=ANSI_DIM, cont_indent="       ")
    else:
        land_parts = []
        for g in LAND_GUILDS:
            if ascii_mode:
                sym = ASCII_GUILD_GLYPHS[g] if heatmap else g[0].upper()
            else:
                sym = HEATMAP_GUILD_GLYPHS[g] if heatmap else "●"
            color = HEATMAP_GUILD_COLORS[g] if heatmap else GUILD_COLORS[g]
            land_parts.append(f"{style(sym, color)} {GUILD_LABELS[g]}:{guilds[g]}")
        if not heatmap:
            land_parts.append(f"{style('⣿' if not ascii_mode else ':', ANSI_FLORA)} Flora")
        add_wrapped(out, "Land   ", land_parts, sep="  ", label_code=ANSI_DIM, cont_indent="       ")

        # Put heatmap/biome key on its own uncluttered line instead of jamming into Land guilds
        if heatmap and eff_hud != "minimal":
            map_parts: list[str] = []
            if heatmap in ("biome", "currents", "tectonics"):
                bchars = HEATMAP_BIOME_CHARS_ASCII if ascii_mode else HEATMAP_BIOME_CHARS_UNICODE
                rids = (REGION_VERDANT, REGION_STEPPE, REGION_HIGHLANDS, REGION_BOREAL, REGION_BRIDGE, REGION_OROGEN)
                for rid in rids:
                    map_parts.append(
                        f"{style(bchars[rid], HEATMAP_BIOME_COLORS[rid])} {BIOME_PROFILES[rid]['short']}"
                    )
                if heatmap == "currents":
                    map_parts.append(f"{style('→' if not ascii_mode else '>', ANSI_SHELF)} Currents")
                elif heatmap == "tectonics":
                    map_parts.append(f"{style('→' if not ascii_mode else '>', ANSI_BOLD)} Drift")
                elif world.marine:
                    map_parts.append(f"{style('≈' if not ascii_mode else '~', ANSI_SHELF)} Shelf")
            else:
                ramp = (HEATMAP_CHARS_ASCII if ascii_mode else HEATMAP_CHARS_UNICODE)[1:]
                palette = HEATMAP_FLORA_COLORS if heatmap == "flora" else HEATMAP_FERTILITY_COLORS
                styled_ramp = "".join(style(ch, palette[i + 1]) for i, ch in enumerate(ramp))
                map_parts.append(f"{styled_ramp} {heatmap.capitalize()}")
            add_wrapped(out, "Map    ", map_parts, sep="  ", label_code=ANSI_DIM, cont_indent="       ")

    # Marine guild legend line (always shown when ocean active, except minimal hides kelp detail)
    if world.marine:
        mg = world.marine_guild_counts()
        m_parts = []
        for g in (*MARINE_GUILDS, "amphibian"):
            sym = ASCII_GUILD_GLYPHS[g] if ascii_mode else (HEATMAP_GUILD_GLYPHS[g] if heatmap else ("✦" if g == "amphibian" else "●"))
            color = HEATMAP_GUILD_COLORS[g] if heatmap else GUILD_COLORS[g]
            m_parts.append(f"{style(sym, color)} {GUILD_LABELS[g]}:{mg[g]}")
        if eff_hud != "minimal":
            m_parts.append(f"{style('≈' if not ascii_mode else '~', ANSI_KELP)} Kelp")
        add_wrapped(out, "Ocean  ", m_parts, sep="  ", label_code=ANSI_DIM, cont_indent="       ")

    if eff_hud == "minimal":
        return "\n".join(out)

    # Full-HUD regional & tectonic readouts
    if eff_hud == "full":
        if world.has_ocean:
            cstats = world.continent_stats()
            c_bits = []
            for cid in CONTINENT_IDS:
                st = cstats[cid]
                gc = st["guilds"]
                c_bits.append(
                    f"{st['short']}:{st['pop']}({gc['grazer']}G/{gc['nomad']}N/{gc['omnivore']}O/{gc['hunter']}H)"
                )
            beta = world.continental_beta_diversity()
            c_bits.append(f"xings:{world.total_crossings}")
            c_bits.append(f"β:{beta:.2f}")
            label = "Continents " if world.topology == "archipelago" else "Regions "
            add_wrapped(out, label, c_bits, sep="  ", label_code=ANSI_DIM, cont_indent="  ")

        if world.tectonics and world.tectonics_state is not None:
            ts = world.tectonics_state
            t_bits = [
                f"drift:{ts.total_drift_distance():.1f}t",
                f"bridges:{ts.intact_bridge_count()}/{len(BRIDGE_PAIRS)}",
                f"isles:{len(ts.calved_islands)}",
                f"collisions:{len(ts.active_collisions)}",
            ]
            for cid in CONTINENT_IDS:
                p = ts.plates[cid]
                comp, _ = vector_compass(p.vx, p.vy)
                short = BIOME_PROFILES[cid]["short"][:3]
                t_bits.append(f"{short}({p.ix:+d},{p.iy:+d}){comp}")
            add_wrapped(out, "Tectonics ", t_bits, sep="  ", label_code=ANSI_DIM, cont_indent="  ")

        # Mean trait summary (cleanly separated from social ecology!)
        trait_bits = [
            f"diet:{traits['diet']:.2f}",
            f"speed:{traits['speed']:.2f}",
            f"size:{traits['size']:.2f}",
            f"sense:{traits['sense']:.2f}",
            f"social:{traits['social']:.2f}",
            f"mut:{traits['mut_rate']:.2f}",
            f"carrion:{len(world.carrion)}",
        ]
        add_wrapped(out, "Traits ", trait_bits, sep="  ", label_code=ANSI_DIM, cont_indent="       ")

        if world.total_standoffs or world.total_herd_repels or world.total_pack_kills or world.total_skirmishes:
            social_bits = [
                f"standoffs:{world.total_standoffs}",
                f"repels:{world.total_herd_repels}",
                f"pack-kills:{world.total_pack_kills}",
                f"skirmishes:{world.total_skirmishes}",
            ]
            add_wrapped(out, "Social ", social_bits, sep="  ", label_code=ANSI_DIM, cont_indent="       ")
        elif world.marine and world.marine_pop() > 0:
            mt = world.mean_marine_traits()
            sea_bits = [
                f"diet:{mt['diet']:.2f}",
                f"spd:{mt['speed']:.2f}",
                f"sz:{mt['size']:.2f}",
            ]
            add_wrapped(out, "Sea    ", sea_bits, sep="  ", label_code=ANSI_DIM, cont_indent="       ")

    # Top living clades (compact shows top 3, full shows top 5)
    top_n = 3 if eff_hud == "compact" else 5
    top_clades = world.living_clades()[:top_n]
    if top_clades:
        clade_bits = [
            f"{cid}({cnt},{GUILD_LABELS[rec.guild][0]})"
            for cid, cnt, rec in top_clades
        ]
        add_wrapped(out, "Clades ", clade_bits, sep="  ", label_code=ANSI_DIM, cont_indent="       ")

    # Population sparkline (full HUD, auto-sized to stay strictly inside max_line_w)
    if eff_hud == "full" and show_sparkline and len(world.history) >= 2:
        pops = [snap["pop"] for snap in world.history]
        prefix = f"Pop trend [{min(pops)}..{max(pops)}] "
        avail_w = (max_line_w - len(prefix)) if max_line_w > 0 else (inner_w - 16)
        spark_w = max(8, min(avail_w, 48))
        spark = sparkline(pops, width=spark_w)
        line = prefix + spark
        out.append(_clip_ansi(line, max_line_w) if max_line_w > 0 else line)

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

    def format_node(cid: str) -> str:
        rec = world.clades[cid]
        cnt = live_counts.get(cid, 0)
        alive = cnt > 0
        cont_tag = ""
        if world.has_ocean:
            if rec.domain == "marine":
                cont_tag = " @Sea"
            elif rec.domain == "amphibious":
                cont_tag = " @Coast"
            elif rec.home_continent in BIOME_PROFILES:
                home = BIOME_PROFILES[rec.home_continent]["short"]
                extra = len(rec.visited_continents)
                cont_tag = f" @{home}" + (f"({extra}c)" if extra > 1 else "")
        if alive:
            members = clade_members[cid]
            mean_g = {k: sum(m.genome[k] for m in members) / cnt for k in GENES}
            mean_aq = sum(m.aquatic for m in members) / cnt
            cur_guild = classify_guild(mean_g, mean_aq)
            guild_str = (
                GUILD_LABELS[cur_guild]
                if cur_guild == rec.guild
                else f"{GUILD_LABELS[rec.guild]}{arrow}{GUILD_LABELS[cur_guild]}"
            )
            guild_tag = f"[{guild_str}]"
            icon = ASCII_GUILD_GLYPHS[cur_guild] if ascii_mode else HEATMAP_GUILD_GLYPHS[cur_guild]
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
        if world.marine:
            legend += "  | d Drifter  s Swimmer  b Benthic  L Leviathan  A Amphibian"
    else:
        legend = (
            f"Legend: "
            f"{style('●', GUILD_COLORS['grazer'])} Grazer  "
            f"{style('▸', GUILD_COLORS['nomad'])} Nomad  "
            f"{style('◆', GUILD_COLORS['omnivore'])} Omnivore  "
            f"{style('▲', GUILD_COLORS['hunter'])} Hunter  "
            f"{style('○', ANSI_DIM)} Extinct"
        )
        if world.marine:
            legend += (
                f"  | {style('◦', GUILD_COLORS['drifter'])} Drifter  "
                f"{style('▹', GUILD_COLORS['swimmer'])} Swimmer  "
                f"{style('◇', GUILD_COLORS['benthic'])} Benthic  "
                f"{style('▽', GUILD_COLORS['leviathan'])} Leviathan  "
                f"{style('✦', GUILD_COLORS['amphibian'])} Amphibian"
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

    if world.has_ocean:
        if report.crossings > 0:
            firsts = [m for m in report.migrations if m.get("first")]
            mig_note = (
                f"Inter-continental crossings: **{report.crossings}** across the isthmuses"
                if world.topology == "archipelago"
                else f"Regional biome migrations: **{report.crossings}** crossings"
            )
            if firsts:
                samples = ", ".join(
                    f"`{m['clade']}` ({GUILD_LABELS[m['guild']]}: "
                    f"{BIOME_PROFILES[m['from']]['short']} → {BIOME_PROFILES[m['to']]['short']} @ t={m['tick']})"
                    for m in firsts[:3]
                )
                mig_note += f", including first-time colonizations by {samples}"
            notes.append(mig_note + ".")
        elif world.topology == "archipelago":
            notes.append("All four continents remained isolated this epoch (0 isthmus crossings).")

    if report.standoffs or report.herd_repels or report.pack_kills or report.skirmishes:
        notes.append(
            f"Social dynamics logged **{report.standoffs} standoffs**, "
            f"**{report.herd_repels} herd counter-repels**, "
            f"**{report.pack_kills} coordinated pack kills**, and "
            f"**{report.skirmishes} rival-clade skirmishes**."
        )

    drifts: list[str] = []
    for trait in ("diet", "speed", "size", "sense", "social"):
        diff = report.end_traits[trait] - report.start_traits[trait]
        if abs(diff) >= 0.04:
            direction = "rose" if diff > 0 else "fell"
            drifts.append(f"`{trait}` {direction} ({diff:+.2f})")
    if drifts:
        notes.append("Evolutionary drift: " + ", ".join(drifts) + ".")

    if world.marine:
        mg = report.end_marine_guilds
        m_delta = report.end_marine_pop - report.start_marine_pop
        m_sign = "+" if m_delta >= 0 else ""
        notes.append(
            f"Marine seas hold **{world.marine_pop()}** oceanic organisms "
            f"({mg.get('drifter', 0)} Drifters, {mg.get('swimmer', 0)} Swimmers, "
            f"{mg.get('benthic', 0)} Benthic, {mg.get('leviathan', 0)} Leviathans) "
            f"plus **{mg.get('amphibian', 0)}** coastal Amphibians ({m_sign}{m_delta} ocean/coastal, "
            f"{report.marine_predation_kills} marine kills, {report.marine_scavenge_meals} marine-snow meals)."
        )
        if report.amphibious_crossings > 0:
            notes.append(f"Coastal amphibians completed **{report.amphibious_crossings}** open-water strait crossings!")
        if report.habitat_shifts:
            hs_text = ", ".join(
                f"`{h['clade']}` ({h['from_domain']}→{h['to_domain']} @ t={h['tick']})"
                for h in report.habitat_shifts[:3]
            )
            notes.append(f"Evolutionary habitat transition observed: {hs_text}!")

    if world.tectonics and world.tectonics_state is not None:
        ts = world.tectonics_state
        t_bits: list[str] = []
        if report.tectonic_rifts:
            r_names = ", ".join(f"**{r['name']}** (@ t={r['tick']})" for r in report.tectonic_rifts)
            t_bits.append(f"tectonic rifting snapped {r_names} into an open ocean strait")
        if report.tectonic_bridges:
            b_names = ", ".join(f"**{b['name']}** (@ t={b['tick']})" for b in report.tectonic_bridges)
            t_bits.append(f"shallow shoals uplifted to reform {b_names}")
        if report.tectonic_calvings:
            c_names = ", ".join(
                f"`{cv['island']}` ({cv['tiles']} tiles off {BIOME_PROFILES[cv['parent']]['short']} @ t={cv['tick']})"
                for cv in report.tectonic_calvings
            )
            t_bits.append(f"peninsula calving birthed isolated micro-island {c_names}")
        if report.tectonic_collisions:
            col_names = ", ".join(
                f"**{BIOME_PROFILES[co['pair'][0]]['name']} × {BIOME_PROFILES[co['pair'][1]]['name']}** (@ t={co['tick']})"
                for co in report.tectonic_collisions
            )
            t_bits.append(f"**continental collision** uplifted a suture mountain ridge joining {col_names} (Great Interchange!)")
        if t_bits:
            notes.append("Plate tectonics reshaped the map: " + "; ".join(t_bits) + ".")
        elif report.tectonic_shifts > 0:
            notes.append(
                f"Slow continental drift shifted plates by {report.tectonic_shifts} grid step(s) "
                f"(cumulative drift `{ts.total_drift_distance():.1f}` tiles, "
                f"{ts.intact_bridge_count()}/{len(BRIDGE_PAIRS)} bridges intact)."
            )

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

    snap_vp = (
        compute_viewport(world, cols=96, rows=24, fit=True)
        if (world.width > ARCHIPELAGO_WIDTH or world.height > ARCHIPELAGO_HEIGHT)
        else None
    )
    snapshot_lines = render_braille_grid(world, use_color=False, ascii_mode=False, viewport=snap_vp)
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
        f"sense `{report.end_traits['sense']:.2f}`, social `{report.end_traits['social']:.2f}`, "
        f"flora `{world.mean_flora():.1f}/{MAX_FOOD}`",
    ]
    if report.standoffs or report.herd_repels or report.pack_kills or report.skirmishes:
        lines.append(
            f"- **Social Ecology:** standoffs `{report.standoffs}` | herd repels `{report.herd_repels}` | "
            f"pack kills `{report.pack_kills}` | rival skirmishes `{report.skirmishes}`"
        )
    if world.has_ocean:
        cstats = world.continent_stats()
        cont_parts = []
        for cid in CONTINENT_IDS:
            st = cstats[cid]
            gc = st["guilds"]
            cont_parts.append(
                f"{st['short']}={st['pop']} ({gc['grazer']}G/{gc['nomad']}N/{gc['omnivore']}O/{gc['hunter']}H, "
                f"sz `{st['traits']['size']:.2f}`, spd `{st['traits']['speed']:.2f}`)"
            )
        reg_lbl = "Continents" if world.topology == "archipelago" else "Biomes"
        lines.append(
            f"- **{reg_lbl} (`β={world.continental_beta_diversity():.2f}`):** "
            + " | ".join(cont_parts)
        )
    if world.marine:
        mg = world.marine_guild_counts()
        mt = world.mean_marine_traits()
        lines.append(
            f"- **Marine Seas (`H'_marine={world.marine_diversity():.2f}` / 2.00 bits):** "
            f"Drifters: {mg['drifter']}, Swimmers: {mg['swimmer']}, "
            f"Benthic: {mg['benthic']}, Leviathans: {mg['leviathan']}, "
            f"Amphibians: {mg['amphibian']} | kelp `{world.mean_kelp():.1f}/{MAX_FOOD}` "
            f"(shelf `{world.mean_shelf_kelp():.1f}`, pelagic `{world.mean_pelagic_plankton():.1f}`, "
            f"mean sea sz `{mt['size']:.2f}`)"
        )
    if world.tectonics and world.tectonics_state is not None:
        ts = world.tectonics_state
        plate_str = ", ".join(
            f"{BIOME_PROFILES[cid]['short']} `({ts.plates[cid].ix:+d},{ts.plates[cid].iy:+d})`"
            for cid in CONTINENT_IDS
        )
        lines.append(
            f"- **Plate Tectonics:** cumulative drift `{ts.total_drift_distance():.1f}` tiles | "
            f"bridges `{ts.intact_bridge_count()}/{len(BRIDGE_PAIRS)}` | "
            f"calved islands `{len(ts.calved_islands)}` | "
            f"active collisions `{len(ts.active_collisions)}` ({plate_str})"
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
    if world.topology == "continent":
        features = ["multi-biome supercontinent", "5 outer satellite islands", "structured social ecology"]
        if world.marine:
            features.append("living marine seas")
        topo_desc = ", ".join(features[:-1]) + " & " + features[-1]
    elif world.topology == "archipelago":
        features = ["thin isthmuses", "distinct biome physics"]
        if world.marine:
            features.append("living marine seas")
        if world.tectonics:
            features.append("active plate tectonics")
        topo_desc = "4-continent archipelago with " + ", ".join(features[:-1]) + " & " + features[-1]
    else:
        topo_desc = "toroidal grid"
    marine_line = ""
    if world.marine:
        mg = world.marine_guild_counts()
        marine_line = (
            f"- **Founding Marine Life:** {world.marine_pop() + world.amphibian_pop()} "
            f"(Drifters: {mg['drifter']}, Swimmers: {mg['swimmer']}, "
            f"Benthic: {mg['benthic']}, Leviathans: {mg['leviathan']}, "
            f"Amphibians: {mg['amphibian']})\n"
        )
    header = (
        f"# Terrarium Field Journal — {world.name}\n\n"
        f"- **Seed:** `{world.seed}`\n"
        f"- **Dimensions:** `{world.width}×{world.height}` ({topo_desc})\n"
        f"- **Founding Population:** {world.land_pop()} land "
        f"(Grazers: {guilds['grazer']}, Nomads: {guilds['nomad']}, "
        f"Omnivores: {guilds['omnivore']}, Hunters: {guilds['hunter']})\n"
        f"{marine_line}"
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
        marine=(False if args.no_marine else None),
        marine_pop=args.marine_pop,
        marine_max_pop=args.marine_max_pop,
        tectonics=(False if args.no_tectonics else None),
        drift_rate=args.drift_rate,
    )
    world.save(world_path)
    if not args.no_journal:
        init_journal(Path(args.journal), world)

    use_color = supports_color(args.no_color, args.force_color)
    topo_bits = [world.topology]
    if world.marine:
        topo_bits.append("marine")
    if world.tectonics:
        topo_bits.append("tectonics")
    topo_desc = "+".join(topo_bits)
    print(
        f"Initialized terrarium '{world.name}' ({topo_desc}, "
        f"{world.width}x{world.height}, seed={world.seed}) -> {world_path}"
    )
    print(render_view(world, use_color=use_color, ascii_mode=args.ascii, fit=True))
    return 0


def cmd_enable_tectonics(args: argparse.Namespace) -> int:
    world_path = Path(args.world)
    if not world_path.exists():
        print(f"Error: {world_path} not found. Run `terrarium.py init` first.", file=sys.stderr)
        return 1
    if args.drift_rate <= 0.0:
        print("Error: --drift-rate must be positive.", file=sys.stderr)
        return 1
    world = TerrariumWorld.load(world_path)
    if world.topology != "archipelago":
        print("Error: enable-tectonics requires an 'archipelago' world.", file=sys.stderr)
        return 1
    if world.tectonics and not args.force:
        print(
            f"Error: {world_path} already has active plate tectonics (use --force to reset drift vectors).",
            file=sys.stderr,
        )
        return 1

    ts = world.enable_tectonics(
        drift_rate=args.drift_rate,
        tectonic_interval=args.interval,
        record_event=True,
    )
    world.save(world_path)

    if not args.no_journal:
        p_desc = ", ".join(
            f"{BIOME_PROFILES[cid]['short']} ({vector_compass(ts.plates[cid].vx, ts.plates[cid].vy)[0]})"
            for cid in CONTINENT_IDS
        )
        note = (
            f"## Tectonic Awakening — Tick {world.tick}\n\n"
            f"Deep mantle convection awakened beneath the four continental plates "
            f"(drift rate `{ts.drift_rate:.2f}x`, pulse every `{ts.tectonic_interval}` ticks; "
            f"initial plate headings: {p_desc}). Over coming epochs, land bridges may stretch and "
            f"rift into new marine straits, trailing peninsulas may calve isolated islands, and "
            f"converging plates may eventually collide to uplift alpine suture ridges.\n\n"
        )
        append_journal(Path(args.journal), note, world)

    use_color = supports_color(args.no_color, args.force_color)
    print(
        f"Enabled plate tectonics in '{world.name}' at tick {world.tick} "
        f"(drift_rate={ts.drift_rate:.2f}x, interval={ts.tectonic_interval}) -> {world_path}"
    )
    print(render_view(world, use_color=use_color, ascii_mode=args.ascii, heatmap="tectonics", fit=True))
    return 0


def cmd_seed_marine(args: argparse.Namespace) -> int:
    world_path = Path(args.world)
    if not world_path.exists():
        print(f"Error: {world_path} not found. Run `terrarium.py init` first.", file=sys.stderr)
        return 1
    world = TerrariumWorld.load(world_path)
    if not world.has_ocean:
        print("Error: seed-marine requires an 'archipelago' or 'continent' world.", file=sys.stderr)
        return 1
    if world.marine and not args.force:
        print(
            f"Error: {world_path} already has an active marine ecosystem (use --force to add another bloom).",
            file=sys.stderr,
        )
        return 1

    spawned = world.seed_marine(
        init_pop=args.pop,
        marine_max_pop=args.max_pop,
        record_event=True,
    )
    world.save(world_path)

    if not args.no_journal:
        mg = world.marine_guild_counts()
        note = (
            f"## Marine Genesis — Tick {world.tick}\n\n"
            f"Oceanic upwelling and kelp forests awakened across the {len(world.water_indices)} sea tiles "
            f"({len(world.shelf_indices)} coastal shelf, {len(world.pelagic_indices)} open pelagic). "
            f"Seeded **{sum(spawned.values())}** marine & coastal pioneers "
            f"(Drifters: {mg['drifter']}, Swimmers: {mg['swimmer']}, "
            f"Benthic: {mg['benthic']}, Leviathans: {mg['leviathan']}, "
            f"Amphibians: {mg['amphibian']}).\n\n"
        )
        append_journal(Path(args.journal), note, world)

    use_color = supports_color(args.no_color, args.force_color)
    print(
        f"Seeded marine ecosystem in '{world.name}' at tick {world.tick}: "
        f"+{sum(spawned.values())} ocean/coastal organisms -> {world_path}"
    )
    print(render_view(world, use_color=use_color, ascii_mode=args.ascii, fit=True))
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
        print(render_view(world, use_color=use_color, ascii_mode=args.ascii, fit=True))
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
    try:
        center = parse_center_arg(args.center)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if args.focus:
        fcenter = resolve_clade_center(world, args.focus)
        if fcenter is None:
            print(f"Error: no living clade matching {args.focus!r}.", file=sys.stderr)
            return 1
        center = fcenter

    zoom_val: float | None = None
    if args.zoom is not None and str(args.zoom).lower() != "auto":
        try:
            zoom_val = float(args.zoom)
        except ValueError:
            print(f"Error: invalid --zoom {args.zoom!r} (expected 'auto' or positive float).", file=sys.stderr)
            return 1
    elif args.focus and center is not None and args.zoom is None:
        zoom_val = 1.0

    print(
        render_view(
            world,
            use_color=use_color,
            ascii_mode=args.ascii,
            show_sparkline=not args.no_sparkline,
            heatmap=args.heatmap,
            fit=(not args.no_fit),
            zoom=zoom_val,
            center=center,
            cols=args.cols,
            rows=args.rows,
            hud=args.hud,
        )
    )
    return 0


def _poll_watch_key(timeout: float) -> str | None:
    """Non-blocking key reader for interactive TTY watch mode (supports arrows & WASD)."""
    if os.name == "nt":
        return None
    import select
    rlist, _, _ = select.select([sys.stdin], [], [], max(0.0, timeout))
    if not rlist:
        return None
    ch = os.read(sys.stdin.fileno(), 1).decode("utf-8", errors="ignore")
    if ch == "\033":
        r2, _, _ = select.select([sys.stdin], [], [], 0.01)
        if r2:
            seq = os.read(sys.stdin.fileno(), 2).decode("utf-8", errors="ignore")
            if seq == "[A":
                return "UP"
            if seq == "[B":
                return "DOWN"
            if seq == "[C":
                return "RIGHT"
            if seq == "[D":
                return "LEFT"
        return "ESC"
    return ch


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
    interactive = is_tty and sys.stdin.isatty() and os.name != "nt"

    try:
        center = parse_center_arg(args.center)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if args.focus:
        fcenter = resolve_clade_center(world, args.focus)
        if fcenter is not None:
            center = fcenter

    zoom_val: float | None = None
    if args.zoom is not None and str(args.zoom).lower() != "auto":
        try:
            zoom_val = float(args.zoom)
        except ValueError:
            print(f"Error: invalid --zoom {args.zoom!r}.", file=sys.stderr)
            return 1
    elif args.focus and center is not None:
        zoom_val = 1.0

    cx = world.width * 0.5 if center is None else center[0]
    cy = world.height * 0.5 if center is None else center[1]
    mode_cycle: list[str | None] = [None, "biome", "tribes", "flora", "fertility", "currents", "tectonics"]
    hud_cycle: list[str] = ["full", "compact", "minimal"]
    cur_mode: str | None = args.heatmap
    cur_hud: str = _resolve_hud_mode(args.hud, for_watch=True)
    paused = False
    ran_ticks = 0

    old_term = None
    if interactive:
        import termios
        import tty
        fd = sys.stdin.fileno()
        old_term = termios.tcgetattr(fd)
        tty.setcbreak(fd)

    try:
        if is_tty:
            sys.stdout.write("\033[?25l\033[2J")
        while args.max_ticks is None or ran_ticks < args.max_ticks:
            t0 = time.monotonic()
            if not paused:
                for _ in range(args.ticks_per_frame):
                    if args.max_ticks is not None and ran_ticks >= args.max_ticks:
                        break
                    world.step_tick(allow_reseed=not args.no_reseed)
                    ran_ticks += 1
            hud_reserve = {"minimal": 8, "compact": 12, "full": 18}.get(cur_hud, 14)
            vp = compute_viewport(
                world,
                zoom=zoom_val,
                center=(cx, cy),
                cols=args.cols,
                rows=args.rows,
                fit=(not args.no_fit),
                hud_rows=hud_reserve,
            )
            hint = (
                f"{'PAUSED ' if paused else ''}[+/- zoom · wasd/arrows pan · 0 fit · m mode · h hud:{cur_hud} · p pause · q quit]"
                if interactive
                else None
            )
            frame = render_view(
                world,
                use_color=use_color,
                ascii_mode=args.ascii,
                heatmap=cur_mode,
                viewport=vp,
                fit=(not args.no_fit),
                cols=args.cols,
                rows=args.rows,
                status_hint=hint,
                hud=cur_hud,
            )
            if is_tty:
                # Append clear-to-EOL (\033[K) on every line to prevent ghost chars on resize/mode switch
                clean_frame = "\033[K\n".join(frame.splitlines()) + "\033[K"
                sys.stdout.write("\033[H" + clean_frame + "\033[J\n")
            else:
                sys.stdout.write(frame + "\n\n")
            sys.stdout.flush()
            if args.max_ticks is not None and ran_ticks >= args.max_ticks:
                break

            elapsed = time.monotonic() - t0
            wait_s = max(0.0, frame_delay - elapsed)
            if interactive:
                key = _poll_watch_key(wait_s)
                if key:
                    pan_x = max(2.0, vp.view_w * 0.16)
                    pan_y = max(2.0, vp.view_h * 0.16)
                    if key in ("q", "Q", "\x03"):
                        break
                    elif key in ("+", "="):
                        zoom_val = clamp((zoom_val if zoom_val is not None else vp.zoom) * 1.35, 0.08, 6.0)
                    elif key in ("-", "_"):
                        zoom_val = clamp((zoom_val if zoom_val is not None else vp.zoom) / 1.35, 0.08, 6.0)
                    elif key in ("0", "f", "F"):
                        zoom_val = None
                        cx, cy = world.width * 0.5, world.height * 0.5
                    elif key in ("w", "W", "UP"):
                        cy = max(0.0, cy - pan_y)
                    elif key in ("s", "S", "DOWN"):
                        cy = min(float(world.height), cy + pan_y)
                    elif key in ("a", "A", "LEFT"):
                        cx = max(0.0, cx - pan_x)
                    elif key in ("d", "D", "RIGHT"):
                        cx = min(float(world.width), cx + pan_x)
                    elif key in ("m", "M"):
                        idx_m = mode_cycle.index(cur_mode) if cur_mode in mode_cycle else 0
                        cur_mode = mode_cycle[(idx_m + 1) % len(mode_cycle)]
                    elif key in ("h", "H"):
                        idx_h = hud_cycle.index(cur_hud) if cur_hud in hud_cycle else 0
                        cur_hud = hud_cycle[(idx_h + 1) % len(hud_cycle)]
                    elif key in ("p", "P", " "):
                        paused = not paused
            elif wait_s > 0:
                time.sleep(wait_s)
    except KeyboardInterrupt:
        pass
    finally:
        if interactive and old_term is not None:
            import termios
            termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, old_term)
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
    if (
        world.total_standoffs
        or world.total_herd_repels
        or world.total_pack_kills
        or world.total_skirmishes
    ):
        print(
            f"Social Ecology: standoffs={world.total_standoffs} | "
            f"herd_repels={world.total_herd_repels} | "
            f"pack_kills={world.total_pack_kills} | "
            f"rival_skirmishes={world.total_skirmishes}"
        )
    if world.has_ocean:
        lbl = "Archipelago" if world.topology == "archipelago" else "Continent"
        print(
            f"{lbl}: inter-regional crossings={world.total_crossings} "
            f"(amphibious={world.total_amphibious_crossings}) | "
            f"genetic beta-diversity={world.continental_beta_diversity():.3f}"
        )
        if world.island_specs:
            isl_summary = ", ".join(
                f"{sp['name']}({sp['tiles']}t{'+bridge' if sp['bridged'] else ''})"
                for sp in world.island_specs
            )
            print(f"Outer Satellite Islands ({len(world.island_specs)}): {isl_summary}")
        print()
        print("Continental Breakdown:" if world.topology == "archipelago" else "Regional Biome Breakdown:")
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
    if world.marine:
        mg = world.marine_guild_counts()
        mt = world.mean_marine_traits()
        print()
        print("Marine Ecosystem:")
        print(
            f"  Ocean Pop: {world.marine_pop()} marine + {world.amphibian_pop()} amphibious | "
            f"Drifters:{mg['drifter']} Swimmers:{mg['swimmer']} "
            f"Benthic:{mg['benthic']} Leviathans:{mg['leviathan']} Amphibians:{mg['amphibian']}"
        )
        print(
            f"  Diversity: H'_marine={world.marine_diversity():.3f}/2.000 bits | "
            f"Kelp/Plankton: {world.mean_kelp():.2f}/{MAX_FOOD} "
            f"(shelf {world.mean_shelf_kelp():.2f}, pelagic {world.mean_pelagic_plankton():.2f})"
        )
        if world.marine_pop() > 0:
            print(
                f"  Marine Traits: diet={mt['diet']:.2f} speed={mt['speed']:.2f} "
                f"size={mt['size']:.2f} sense={mt['sense']:.2f} social={mt['social']:.2f}"
            )
    if world.tectonics and world.tectonics_state is not None:
        ts = world.tectonics_state
        print()
        print("Plate Tectonics:")
        print(
            f"  Rate: {ts.drift_rate:.2f}x (pulse every {ts.tectonic_interval}t, {ts.pulses} pulses) | "
            f"Total drift: {ts.total_drift_distance():.2f} tiles | "
            f"Rifts: {ts.total_rifts} | Bridges formed: {ts.total_bridges_formed} | "
            f"Collisions: {ts.total_collisions} | Calvings: {ts.total_calvings}"
        )
        for cid in CONTINENT_IDS:
            p = ts.plates[cid]
            comp, _ = vector_compass(p.vx, p.vy)
            spd_ep = math.hypot(p.vx, p.vy) * DEFAULT_STEP_TICKS
            calved_tag = " [calved]" if p.calved else ""
            print(
                f"  {BIOME_PROFILES[cid]['name']:<16} offset=({p.ix:+3d},{p.iy:+3d}) "
                f"heading={comp:<2} ({spd_ep:.2f} t/epoch) drift={p.total_drift:.2f}t{calved_tag}"
            )
        b_states = []
        for a, b, bname, _ in BRIDGE_PAIRS:
            pk = f"{a}-{b}"
            if [a, b] in ts.active_collisions:
                st_lbl = "WELDED"
            elif ts.bridge_intact.get(pk, False):
                st_lbl = "intact"
            else:
                st_lbl = "RIFTED"
            b_states.append(f"{bname}:{st_lbl}")
        print("  Isthmuses: " + " | ".join(b_states))
        if ts.calved_islands:
            isl_desc = ", ".join(
                f"{isl.island_id}({len(isl.tiles)}t off {BIOME_PROFILES[isl.parent_plate]['short']}, off={isl.ix:+d},{isl.iy:+d})"
                for isl in ts.calved_islands
            )
            print(f"  Calved Islands: {isl_desc}")
        if ts.active_collisions:
            col_desc = ", ".join(
                f"{BIOME_PROFILES[p[0]]['short']}×{BIOME_PROFILES[p[1]]['short']}"
                for p in ts.active_collisions
            )
            print(f"  Active Suture Collisions: {col_desc}")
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
        if world.has_ocean:
            if rec.domain == "marine":
                cont_s = " @Sea"
            elif rec.domain == "amphibious":
                cont_s = " @Coast"
            elif rec.home_continent in BIOME_PROFILES:
                cont_s = f" @{BIOME_PROFILES[rec.home_continent]['short']}"
                if len(rec.visited_continents) > 1:
                    cont_s += f"({len(rec.visited_continents)}c)"
        print(
            f"  {cid:<10} pop={cnt:<3} peak={rec.peak_pop:<3} "
            f"{GUILD_LABELS[rec.guild]:<9} origin=t{rec.origin_tick:<5} {parent:<12} "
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
                if evt.get("domain") == "marine":
                    c_tag = " in Sea"
                elif evt.get("domain") == "amphibious":
                    c_tag = " on Coast"
                elif evt.get("continent") in BIOME_PROFILES:
                    c_tag = f" on {BIOME_PROFILES[evt['continent']]['short']}"
                print(f"  t={evt['tick']:<5} SPECIATION {evt['clade']} ({evt['guild']}) split from {evt['parent']}{c_tag}")
            elif et == "extinction":
                print(f"  t={evt['tick']:<5} EXTINCTION {evt['clade']} ({evt['guild']}, peak {evt['peak_pop']})")
            elif et == "migration":
                f_name = BIOME_PROFILES.get(evt["from"], {}).get("short", str(evt["from"]))
                t_name = BIOME_PROFILES.get(evt["to"], {}).get("short", str(evt["to"]))
                badge = " [FIRST ARRIVAL]" if evt.get("first") else ""
                if evt.get("amphibious"):
                    badge += " [SWAM]"
                if evt.get("interchange"):
                    badge += " [INTERCHANGE]"
                print(f"  t={evt['tick']:<5} MIGRATION  {evt['clade']} ({evt['guild']}) {f_name} -> {t_name}{badge}")
            elif et == "habitat_shift":
                print(
                    f"  t={evt['tick']:<5} HABITAT    {evt['clade']} ({evt['guild']}) "
                    f"{evt['from_domain']} -> {evt['to_domain']} from {evt['parent']}"
                )
            elif et == "marine_genesis":
                print(f"  t={evt['tick']:<5} SEA BLOOM  {evt['count']} marine & coastal pioneers awakened")
            elif et == "marine_reseed":
                print(f"  t={evt['tick']:<5} SEA RESEED {evt['count']} benthic spores sprouted")
            elif et == "tectonic_awakening":
                print(f"  t={evt['tick']:<5} TECTONICS  Plate tectonics awakened (rate {evt.get('drift_rate', 1.0)}x)")
            elif et == "tectonic_rift":
                print(f"  t={evt['tick']:<5} RIFT       {evt['name']} snapped into open strait (gap {evt['gap']})")
            elif et == "tectonic_bridge":
                print(f"  t={evt['tick']:<5} BRIDGE     {evt['name']} shoal bridge uplifted (gap {evt['gap']})")
            elif et == "tectonic_collision":
                a_n = BIOME_PROFILES[evt["pair"][0]]["short"]
                b_n = BIOME_PROFILES[evt["pair"][1]]["short"]
                print(f"  t={evt['tick']:<5} COLLISION  {a_n} x {b_n} uplifted suture mountain ridge!")
            elif et == "tectonic_separation":
                a_n = BIOME_PROFILES[evt["pair"][0]]["short"]
                b_n = BIOME_PROFILES[evt["pair"][1]]["short"]
                print(f"  t={evt['tick']:<5} SEPARATION {a_n} and {b_n} rifted apart")
            elif et == "tectonic_calving":
                p_n = BIOME_PROFILES[evt["parent"]]["short"]
                print(f"  t={evt['tick']:<5} CALVING    {evt['island']} ({evt['tiles']}t) detached from {p_n}")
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
    is_arch = world.has_ocean
    has_marine = world.marine
    has_tect = world.tectonics
    cols: tuple[str, ...] = (
        "t", "pop", "grazer", "nomad", "omnivore", "hunter",
        "flora", "diet", "speed", "size", "h_guild",
    )
    if is_arch:
        cols = cols + ("c1", "c2", "c3", "c4", "crossings")
    if has_marine:
        cols = cols + ("marine_pop", "drifter", "swimmer", "benthic", "leviathan", "amphibian", "kelp", "h_marine")
    if has_tect:
        cols = cols + ("drift", "bridges", "islands", "collisions")

    if args.csv:
        print(",".join(cols))
        for snap in rows:
            print(",".join(str(snap.get(c, 0)) for c in cols))
    else:
        hdr = f"{'tick':>6} {'pop':>4} {'grz':>4} {'nom':>4} {'omn':>4} {'hnt':>4} {'flora':>6} {'diet':>5} {'spd':>5} {'sz':>5} {'H_g':>5}"
        if is_arch:
            hdr += f" {'Vrd':>4} {'Stp':>4} {'Hgh':>4} {'Bor':>4} {'xng':>4}"
        if has_marine:
            hdr += f" {'sea':>4} {'drf':>4} {'swm':>4} {'bnt':>4} {'lev':>4} {'amp':>4} {'kelp':>5} {'H_m':>5}"
        if has_tect:
            hdr += f" {'drft':>5} {'brg':>3} {'isl':>3} {'col':>3}"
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
            if has_marine:
                line += (
                    f" {snap.get('marine_pop', 0):>4} {snap.get('drifter', 0):>4} "
                    f"{snap.get('swimmer', 0):>4} {snap.get('benthic', 0):>4} "
                    f"{snap.get('leviathan', 0):>4} {snap.get('amphibian', 0):>4} "
                    f"{snap.get('kelp', 0.0):>5.1f} {snap.get('h_marine', 0.0):>5.2f}"
                )
            if has_tect:
                line += (
                    f" {snap.get('drift', 0.0):>5.1f} {snap.get('bridges', 0):>3} "
                    f"{snap.get('islands', 0):>3} {snap.get('collisions', 0):>3}"
                )
            print(line)
    return 0


# ---------------------------------------------------------------------------
# Argument Parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="terrarium.py",
        description="Slow-motion wake-to-wake artificial life ecosystem (v5.0 Continent + Social Ecology + Zoom Viewport).",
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
        help="World topology: archipelago (4-continent, 192x96), continent (huge supercontinent + 5 outer islands, 512x256), or toroid (96x48).",
    )
    p_init.add_argument("--seed", type=int, default=None, help="Deterministic RNG seed.")
    p_init.add_argument("--width", type=int, default=None, help="World width in cells (defaults by topology).")
    p_init.add_argument("--height", type=int, default=None, help="World height in cells (defaults by topology).")
    p_init.add_argument("--pop", type=int, default=None, help="Initial land population (defaults by topology).")
    p_init.add_argument("--max-pop", type=int, default=None, help="Land population cap (0 = uncapped food-limited carrying capacity).")
    p_init.add_argument("--no-marine", action="store_true", help="Disable the marine ecosystem in archipelago/continent mode.")
    p_init.add_argument("--marine-pop", type=int, default=None, help="Initial marine/coastal population.")
    p_init.add_argument("--marine-max-pop", type=int, default=None, help="Marine population cap (0 = uncapped).")
    p_init.add_argument("--no-tectonics", action="store_true", help="Disable plate tectonics in archipelago mode.")
    p_init.add_argument("--drift-rate", type=float, default=1.0, help="Continental plate drift speed multiplier (default: 1.0).")
    p_init.add_argument("--force", action="store_true", help="Overwrite existing world file.")
    p_init.add_argument("--no-journal", action="store_true", help="Do not create journal.md.")
    p_init.add_argument("--no-color", action="store_true", help="Disable ANSI colors.")
    p_init.add_argument("--force-color", action="store_true", help="Force ANSI colors.")
    p_init.add_argument("--ascii", action="store_true", help="Render plain ASCII instead of Braille.")
    p_init.set_defaults(func=cmd_init)

    # seed-marine
    p_sea = sub.add_parser("seed-marine", help="Awaken marine kelp, currents & ocean clades in an archipelago world.")
    p_sea.add_argument("--world", default="world.json", help="Path to world JSON file.")
    p_sea.add_argument("--journal", default="journal.md", help="Path to field biologist journal.")
    p_sea.add_argument("--pop", type=int, default=None, help="Marine/coastal organisms to seed.")
    p_sea.add_argument("--max-pop", type=int, default=None, help="Marine carrying capacity cap.")
    p_sea.add_argument("--force", action="store_true", help="Allow reseeding even if marine ecosystem is already active.")
    p_sea.add_argument("--no-journal", action="store_true", help="Skip appending Marine Genesis entry to journal.md.")
    p_sea.add_argument("--no-color", action="store_true", help="Disable ANSI colors.")
    p_sea.add_argument("--force-color", action="store_true", help="Force ANSI colors.")
    p_sea.add_argument("--ascii", action="store_true", help="Render plain ASCII instead of Braille.")
    p_sea.set_defaults(func=cmd_seed_marine)

    # enable-tectonics
    p_tec = sub.add_parser("enable-tectonics", help="Awaken Phase 3 plate tectonics in an existing archipelago world.")
    p_tec.add_argument("--world", default="world.json", help="Path to world JSON file.")
    p_tec.add_argument("--journal", default="journal.md", help="Path to field biologist journal.")
    p_tec.add_argument("--drift-rate", type=float, default=1.0, help="Continental plate drift speed multiplier (default: 1.0).")
    p_tec.add_argument("--interval", type=int, default=TECTONIC_INTERVAL, help="Ticks between tectonic pulses (default: 40).")
    p_tec.add_argument("--force", action="store_true", help="Reset drift vectors even if tectonics is already active.")
    p_tec.add_argument("--no-journal", action="store_true", help="Skip appending Tectonic Awakening entry to journal.md.")
    p_tec.add_argument("--no-color", action="store_true", help="Disable ANSI colors.")
    p_tec.add_argument("--force-color", action="store_true", help="Force ANSI colors.")
    p_tec.add_argument("--ascii", action="store_true", help="Render plain ASCII instead of Braille.")
    p_tec.set_defaults(func=cmd_enable_tectonics)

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
    p_view = sub.add_parser("view", help="Render the current terrarium state with optional zoom/pan viewport.")
    p_view.add_argument("--world", default="world.json", help="Path to world JSON file.")
    p_view.add_argument(
        "--heatmap",
        nargs="?",
        const="flora",
        default=None,
        choices=HEATMAP_MODES,
        help="Render a shaded flora (default), fertility, biome, ocean currents, plate tectonics, or tribes heatmap.",
    )
    p_view.add_argument("--zoom", default=None, help="Zoom level ('auto' fits terminal; 1.0 = native 1:1 Braille; >1 = close-up; <1 = macro).")
    p_view.add_argument("--center", default=None, help="Center world coordinates X,Y (e.g. 256,128).")
    p_view.add_argument("--focus", default=None, help="Auto-center viewport on a living clade ID (exact or prefix match).")
    p_view.add_argument("--cols", type=int, default=None, help="Override viewport width in terminal columns.")
    p_view.add_argument("--rows", type=int, default=None, help="Override viewport height in terminal rows.")
    p_view.add_argument("--hud", choices=HUD_MODES, default="auto", help="HUD density: auto (full in view), full, compact, or minimal.")
    p_view.add_argument("--no-fit", action="store_true", help="Disable terminal auto-fit and dump full 1:1 native map.")
    p_view.add_argument("--no-color", action="store_true", help="Disable ANSI colors.")
    p_view.add_argument("--force-color", action="store_true", help="Force ANSI colors.")
    p_view.add_argument("--ascii", action="store_true", help="Render plain ASCII instead of Braille.")
    p_view.add_argument("--no-sparkline", action="store_true", help="Omit population sparkline.")
    p_view.set_defaults(func=cmd_view)

    # watch
    p_watch = sub.add_parser("watch", help="Run a live animated simulation in the terminal (interactive zoom/pan!).")
    p_watch.add_argument("--world", default="world.json", help="Path to world JSON file (created in memory if absent).")
    p_watch.add_argument("--name", default="Live", help="World name if starting fresh.")
    p_watch.add_argument("--topology", choices=TOPOLOGIES, default=DEFAULT_TOPOLOGY, help="Topology if starting fresh.")
    p_watch.add_argument("--seed", type=int, default=None, help="Seed if starting fresh.")
    p_watch.add_argument("--width", type=int, default=None, help="Width if starting fresh.")
    p_watch.add_argument("--height", type=int, default=None, help="Height if starting fresh.")
    p_watch.add_argument("--fps", type=float, default=12.0, help="Target frames per second.")
    p_watch.add_argument("--ticks-per-frame", type=int, default=1, help="Simulation ticks per frame.")
    p_watch.add_argument("--max-ticks", type=int, default=None, help="Stop after N ticks (default: run until Ctrl-C or q).")
    p_watch.add_argument("--save", action="store_true", help="Persist updated world back to --world on exit.")
    p_watch.add_argument("--no-reseed", action="store_true", help="Disable spore-bank recovery.")
    p_watch.add_argument(
        "--heatmap",
        nargs="?",
        const="flora",
        default=None,
        choices=HEATMAP_MODES,
        help="Render a shaded flora (default), fertility, biome, currents, tectonics, or tribes heatmap.",
    )
    p_watch.add_argument("--zoom", default=None, help="Initial zoom level ('auto', 1.0, 2.0, etc.).")
    p_watch.add_argument("--center", default=None, help="Initial camera center X,Y.")
    p_watch.add_argument("--focus", default=None, help="Auto-center camera on a living clade ID.")
    p_watch.add_argument("--cols", type=int, default=None, help="Override viewport width in columns.")
    p_watch.add_argument("--rows", type=int, default=None, help="Override viewport height in rows.")
    p_watch.add_argument("--hud", choices=HUD_MODES, default="auto", help="HUD density: auto (compact on short screens), full, compact, or minimal (press h live to cycle).")
    p_watch.add_argument("--no-fit", action="store_true", help="Disable terminal auto-fit.")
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
