#!/usr/bin/env python3
"""terrarium — Slow-motion wake-to-wake artificial life ecosystem.

A zero-dependency Python 3 artificial life simulator designed to persist across
scheduled sessions in a compact JSON state file (`world.json`) and record
field-biologist dispatches (`journal.md`), while also supporting live terminal
watching in 2x4 Unicode Braille with ANSI guild colors.

Key mechanisms:
- Toroidal fertility terrain (deterministic oases + seasonal migration waves)
- Base-36 compact soil-flora grid (`0..35` energy per cell) with nutrient cycling
- 8-gene continuous creature genomes with evolvable mutation rates
- Spatial-hashed sensing, grazing, predation, kin-aware sociality, and speciation
- Exact RNG & world state serialization for bit-for-bit reproducible epochs
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import os
import random
import shutil
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

# ---------------------------------------------------------------------------
# Constants & Encoding
# ---------------------------------------------------------------------------

VERSION = "1.0.0"
SCHEMA_VERSION = 1

DEFAULT_WIDTH = 96
DEFAULT_HEIGHT = 48
DEFAULT_INIT_POP = 48
DEFAULT_MAX_POP = 260
DEFAULT_STEP_TICKS = 200
SEASON_PERIOD = 240
HISTORY_INTERVAL = 10
HISTORY_LIMIT = 240
SPECIATION_THRESHOLD = 0.54
BUCKET_SIZE = 6

MAX_FOOD = 35
BASE36 = "0123456789abcdefghijklmnopqrstuvwxyz"
BASE36_MAP = {ch: idx for idx, ch in enumerate(BASE36)}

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


def season_info(tick: int) -> tuple[str, float, float]:
    """Return (season_name, global_richness_mult, north_south_bias)."""
    phase = (tick % SEASON_PERIOD) / SEASON_PERIOD  # 0.0 .. 1.0
    angle = 2.0 * math.pi * phase
    # Global fertility pulse peaks in late Spring / Summer, dips in Winter.
    richness = 1.0 + 0.32 * math.sin(angle)
    # Gentle latitudinal shift encourages seasonal nomadism.
    lat_bias = 0.25 * math.cos(angle)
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
        # Downsample evenly across the series.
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
    """Build deterministic toroidal oasis fertility map (0.08..1.0) and food caps.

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
        # Slight power curve sharpens oases while keeping scrubland traversable.
        fert = 0.09 + 0.91 * (norm ** 1.25)
        fertility[i] = fert
        caps[i] = max(5, min(MAX_FOOD, int(round(6 + (MAX_FOOD - 6) * fert))))
    return fertility, caps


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
    alive: bool = True

    @property
    def guild(self) -> str:
        return classify_guild(self.genome)

    @property
    def max_energy(self) -> float:
        return 44.0 + 76.0 * self.genome["size"]

    @property
    def max_age(self) -> int:
        return int(210 + 180 * self.genome["size"])

    def to_dict(self) -> dict[str, Any]:
        return {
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

    def to_dict(self) -> dict[str, Any]:
        return {
            "clade_id": self.clade_id,
            "parent_id": self.parent_id,
            "origin_tick": self.origin_tick,
            "founder_genome": {k: self.founder_genome[k] for k in GENES},
            "guild": self.guild,
            "peak_pop": self.peak_pop,
            "extinct_tick": self.extinct_tick,
        }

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
    speciations: list[dict[str, Any]] = field(default_factory=list)
    extinctions: list[dict[str, Any]] = field(default_factory=list)
    reseeds: list[int] = field(default_factory=list)


# ---------------------------------------------------------------------------
# World Simulation Engine
# ---------------------------------------------------------------------------

class TerrariumWorld:
    """Self-contained toroidal artificial life world with exact JSON persistence."""

    def __init__(
        self,
        name: str,
        seed: int,
        width: int = DEFAULT_WIDTH,
        height: int = DEFAULT_HEIGHT,
        max_pop: int = DEFAULT_MAX_POP,
    ) -> None:
        if width < 8 or height < 8:
            raise ValueError("World dimensions must be at least 8x8")
        self.name = name
        self.seed = seed
        self.width = width
        self.height = height
        self.max_pop = max_pop
        self.tick = 0
        self.epoch = 0
        self.next_creature_id = 1
        self.next_clade_num = 1
        self.rng = random.Random(seed)
        self.fertility, self.food_caps = build_fertility_map(width, height, seed)
        self.food = bytearray(width * height)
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
        width: int = DEFAULT_WIDTH,
        height: int = DEFAULT_HEIGHT,
        init_pop: int = DEFAULT_INIT_POP,
        max_pop: int = DEFAULT_MAX_POP,
    ) -> "TerrariumWorld":
        actual_seed = seed if seed is not None else random.SystemRandom().randint(1, 2**31 - 1)
        world = cls(name=name, seed=actual_seed, width=width, height=height, max_pop=max_pop)
        # Seed initial lushness proportional to terrain caps (~75% full).
        for i, cap in enumerate(world.food_caps):
            world.food[i] = max(1, min(cap, int(round(cap * world.rng.uniform(0.55, 0.90)))))

        # Seed diverse founding clades: mostly grazers/nomads plus a few omnivores
        # and incipient hunters so trophic niches have raw genetic variance.
        archetypes = [
            # (weight, guild_template)
            (0.42, {"speed": 0.34, "sense": 0.42, "diet": 0.14, "size": 0.42, "repro": 0.45, "explore": 0.30, "social": 0.62, "mut_rate": 0.32}),
            (0.28, {"speed": 0.72, "sense": 0.58, "diet": 0.18, "size": 0.34, "repro": 0.42, "explore": 0.65, "social": 0.42, "mut_rate": 0.36}),
            (0.18, {"speed": 0.54, "sense": 0.56, "diet": 0.48, "size": 0.50, "repro": 0.52, "explore": 0.48, "social": 0.48, "mut_rate": 0.38}),
            (0.12, {"speed": 0.76, "sense": 0.72, "diet": 0.78, "size": 0.64, "repro": 0.58, "explore": 0.55, "social": 0.28, "mut_rate": 0.34}),
        ]
        founding_clades = max(4, min(10, init_pop // 5))
        clade_ids: list[str] = []
        for idx in range(founding_clades):
            # Guarantee at least one clade of each archetype when founding_clades >= 4.
            if idx < len(archetypes):
                tmpl = archetypes[idx][1]
            else:
                r = world.rng.random()
                acc = 0.0
                tmpl = archetypes[0][1]
                for w, t in archetypes:
                    acc += w
                    if r <= acc:
                        tmpl = t
                        break
            genome = {k: clamp(tmpl[k] + world.rng.gauss(0.0, 0.07)) for k in GENES}
            clade = world._register_clade(genome, parent_id=None)
            clade_ids.append(clade.clade_id)

        for i in range(init_pop):
            cid = clade_ids[i % len(clade_ids)]
            base = world.clades[cid].founder_genome
            genome = {k: clamp(base[k] + world.rng.gauss(0.0, 0.05)) for k in GENES}
            # Place founders biased slightly toward richer tiles.
            best_x, best_y = world._sample_fertile_spot()
            dx, dy = world.rng.choice(MOORE_DIRS)
            creature = Creature(
                id=world._alloc_creature_id(),
                x=best_x,
                y=best_y,
                dx=dx,
                dy=dy,
                energy=36.0 + 34.0 * genome["size"],
                age=world.rng.randint(0, 20),
                gen=1,
                clade_id=cid,
                genome=genome,
            )
            world.creatures.append(creature)

        world._refresh_clade_stats()
        world._record_history_snapshot()
        return world

    def _alloc_creature_id(self) -> int:
        cid = self.next_creature_id
        self.next_creature_id += 1
        return cid

    def _register_clade(self, genome: dict[str, float], parent_id: str | None) -> CladeRecord:
        root = CLADE_ROOTS[(self.next_clade_num - 1) % len(CLADE_ROOTS)]
        clade_id = f"{root}-{self.next_clade_num}"
        self.next_clade_num += 1
        rec = CladeRecord(
            clade_id=clade_id,
            parent_id=parent_id,
            origin_tick=self.tick,
            founder_genome={k: genome[k] for k in GENES},
            guild=classify_guild(genome),
            peak_pop=1,
            extinct_tick=None,
        )
        self.clades[clade_id] = rec
        return rec

    def _sample_fertile_spot(self) -> tuple[int, int]:
        """Pick the most fertile of 4 random candidate coordinates."""
        best_x = self.rng.randrange(self.width)
        best_y = self.rng.randrange(self.height)
        best_f = self.fertility[best_y * self.width + best_x]
        for _ in range(3):
            x = self.rng.randrange(self.width)
            y = self.rng.randrange(self.height)
            f = self.fertility[y * self.width + x]
            if f > best_f:
                best_x, best_y, best_f = x, y, f
        return best_x, best_y

    # ------------------------------------------------------------------
    # Ecological Metrics
    # ------------------------------------------------------------------

    def guild_counts(self) -> dict[str, int]:
        counts = {g: 0 for g in GUILD_PRIORITY}
        for c in self.creatures:
            if c.alive:
                counts[c.guild] += 1
        return counts

    def mean_traits(self) -> dict[str, float]:
        if not self.creatures:
            return {k: 0.0 for k in GENES}
        n = len(self.creatures)
        return {k: sum(c.genome[k] for c in self.creatures) / n for k in GENES}

    def mean_flora(self) -> float:
        return sum(self.food) / len(self.food)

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
        snap = {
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
        }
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
        # Keep clade registry lean over very long runs (retain all living,
        # notable extinct, and any ancestor referenced by another retained clade).
        if len(self.clades) > 220:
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
        if len(self.events) > 120:
            self.events = self.events[-120:]

    # ------------------------------------------------------------------
    # Single-Tick Simulation Step
    # ------------------------------------------------------------------

    def _regrow_flora(self) -> None:
        _, richness, lat_bias = season_info(self.tick)
        area = self.width * self.height
        # Probabilistic spatial sampling scales linearly with world area while
        # remaining fast in pure Python. Lush oases regrow faster (+2) than
        # dry scrubland (+1), preserving distinct ecological niches.
        samples = max(18, int(area * 0.052))
        food = self.food
        fertility = self.fertility
        caps = self.food_caps
        w = self.width
        h = self.height
        rng = self.rng
        for _ in range(samples):
            idx = rng.randrange(area)
            cur = food[idx]
            cap = caps[idx]
            if cur >= cap:
                continue
            y = idx // w
            # North (y=0) to South (y=h-1) normalized to +1..-1.
            lat = 1.0 - 2.0 * (y / max(1, h - 1))
            fert = fertility[idx]
            prob = fert * richness * (1.0 + lat_bias * lat)
            if rng.random() < prob:
                step_grow = 2 if fert >= 0.58 else 1
                food[idx] = min(cap, cur + step_grow)

    def _build_spatial_buckets(self) -> tuple[dict[tuple[int, int], list[Creature]], Counter[tuple[int, int]]]:
        buckets: dict[tuple[int, int], list[Creature]] = {}
        tile_counts: Counter[tuple[int, int]] = Counter()
        for c in self.creatures:
            if not c.alive:
                continue
            key = (c.x // BUCKET_SIZE, c.y // BUCKET_SIZE)
            buckets.setdefault(key, []).append(c)
            tile_counts[(c.x, c.y)] += 1
        return buckets, tile_counts

    def _toroidal_delta(self, ax: int, ay: int, bx: int, by: int) -> tuple[int, int]:
        dx = bx - ax
        if dx > self.width // 2:
            dx -= self.width
        elif dx < -(self.width // 2):
            dx += self.width
        dy = by - ay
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
        visited_keys: set[tuple[int, int]] = set()
        found: list[tuple[Creature, int, int, int]] = []
        for ox in range(-span, span + 1):
            nbx = (cbx + ox) % bx_count
            for oy in range(-span, span + 1):
                nby = (cby + oy) % by_count
                key = (nbx, nby)
                if key in visited_keys:
                    continue
                visited_keys.add(key)
                for other in buckets.get(key, ()):
                    if not other.alive or other.id == creature.id:
                        continue
                    dx, dy = self._toroidal_delta(creature.x, creature.y, other.x, other.y)
                    dist = max(abs(dx), abs(dy))
                    if dist <= radius:
                        found.append((other, dx, dy, dist))
        return found

    def _choose_direction(
        self,
        creature: Creature,
        nearby: list[tuple[Creature, int, int, int]],
        radius: int,
    ) -> tuple[int, int]:
        g = creature.genome
        diet = g["diet"]
        plant_w = (1.0 - diet) ** 1.35
        hunt_w = diet ** 1.35
        soc_pref = (g["social"] - 0.5) * 2.0  # -1 solitary .. +1 herding

        vx = 0.0
        vy = 0.0

        # 1. Flora gradient sensing (check immediate ring + sense-radius ring).
        if plant_w > 0.12:
            w = self.width
            h = self.height
            food = self.food
            cx, cy = creature.x, creature.y
            here_food = food[cy * w + cx]
            best_score = here_food * 1.05
            best_dx, best_dy = 0, 0
            for ddx, ddy in MOORE_DIRS:
                nx = (cx + ddx) % w
                ny = (cy + ddy) % h
                f1 = food[ny * w + nx]
                score = float(f1)
                if radius >= 2:
                    fx = (cx + ddx * radius) % w
                    fy = (cy + ddy * radius) % h
                    score += 0.55 * food[fy * w + fx]
                if score > best_score:
                    best_score = score
                    best_dx, best_dy = ddx, ddy
            if best_dx or best_dy:
                vx += best_dx * 1.35 * plant_w
                vy += best_dy * 1.35 * plant_w

        # 2. Sociality, threat avoidance, and prey pursuit.
        nearest_prey_dist = 999
        prey_vec = (0.0, 0.0)
        for other, dx, dy, dist in nearby:
            inv = 1.0 / max(1.0, float(dist))
            # Evade larger/stronger predators from other clades.
            if (
                other.genome["diet"] > 0.56
                and other.clade_id != creature.clade_id
                and other.genome["size"] + 0.18 >= g["size"]
                and diet < 0.72
            ):
                vx -= dx * inv * 2.4
                vy -= dy * inv * 2.4
                continue

            # Chase valid prey if carnivorous/omnivorous.
            if (
                hunt_w > 0.20
                and other.clade_id != creature.clade_id
                and other.genome["size"] <= g["size"] + 0.24
                and (other.genome["diet"] < 0.65 or g["size"] > other.genome["size"] + 0.10)
            ):
                if dist < nearest_prey_dist:
                    nearest_prey_dist = dist
                    prey_vec = (dx * inv, dy * inv)

            # Kin/same-guild herding or territoriality.
            if other.clade_id == creature.clade_id or other.guild == creature.guild:
                vx += dx * inv * 0.45 * soc_pref
                vy += dy * inv * 0.45 * soc_pref

        if nearest_prey_dist < 999:
            vx += prey_vec[0] * 2.6 * hunt_w
            vy += prey_vec[1] * 2.6 * hunt_w

        # 3. Exploration momentum + stochastic wander.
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
        # Refresh some soil flora first so spores have a fighting chance.
        for i, cap in enumerate(self.food_caps):
            if self.food[i] < cap // 2:
                self.food[i] = max(self.food[i], int(cap * 0.65))

        spores_to_spawn = min(20, max(12, self.max_pop // 14))
        templates = list(self.spore_bank)
        if not templates:
            templates = [
                {"speed": 0.40, "sense": 0.48, "diet": 0.18, "size": 0.42, "repro": 0.46, "explore": 0.40, "social": 0.55, "mut_rate": 0.40},
                {"speed": 0.68, "sense": 0.56, "diet": 0.22, "size": 0.36, "repro": 0.44, "explore": 0.62, "social": 0.45, "mut_rate": 0.42},
                {"speed": 0.58, "sense": 0.60, "diet": 0.52, "size": 0.50, "repro": 0.50, "explore": 0.50, "social": 0.45, "mut_rate": 0.42},
            ]

        for i in range(spores_to_spawn):
            base = templates[i % len(templates)]
            genome = {k: clamp(base[k] + self.rng.gauss(0.0, 0.10)) for k in GENES}
            # Ensure spores start able to eat flora so recovery succeeds.
            genome["diet"] = min(genome["diet"], 0.45)
            clade = self._register_clade(genome, parent_id=None)
            x, y = self._sample_fertile_spot()
            dx, dy = self.rng.choice(MOORE_DIRS)
            self.creatures.append(
                Creature(
                    id=self._alloc_creature_id(),
                    x=x,
                    y=y,
                    dx=dx,
                    dy=dy,
                    energy=38.0 + 28.0 * genome["size"],
                    age=0,
                    gen=1,
                    clade_id=clade.clade_id,
                    genome=genome,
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

        if not self.creatures:
            if allow_reseed:
                self._reseed_spores(report)
            if self.tick % HISTORY_INTERVAL == 0:
                self._record_history_snapshot()
            return

        # Periodically archive healthy genomes into the dormant spore bank.
        if self.tick % 40 == 0 and len(self.creatures) >= 6:
            sample = self.rng.sample(self.creatures, min(8, len(self.creatures)))
            self.spore_bank = [{k: c.genome[k] for k in GENES} for c in sample]

        buckets, tile_counts = self._build_spatial_buckets()
        order = list(self.creatures)
        self.rng.shuffle(order)

        newborns: list[Creature] = []
        current_pop = len(self.creatures)

        for c in order:
            if not c.alive:
                continue

            g = c.genome
            c.age += 1
            size = g["size"]
            speed = g["speed"]
            sense = g["sense"]
            diet = g["diet"]

            # 1. Allometric basal + muscle + neural + predatory upkeep.
            hunt_eff = diet ** 1.80
            basal = 0.52 + 0.88 * (size ** 1.55) + 0.48 * (speed ** 1.85) + 0.14 * sense + 0.10 * hunt_eff
            c.energy -= basal

            # 2. Sense neighborhood and move (effective agility trades off with mass).
            radius = 1 + int(round(sense * 5.0))
            nearby = self._nearby_creatures(c, radius, buckets)
            agility = clamp(speed - 0.25 * size, 0.05, 1.0)
            move_prob = 0.22 + 0.78 * agility
            steps = 0
            if self.rng.random() < move_prob:
                steps = 1
                if agility > 0.74 and self.rng.random() < (agility - 0.74) * 1.6:
                    steps = 2

            if steps > 0:
                ddx, ddy = self._choose_direction(c, nearby, radius)
                if ddx or ddy:
                    c.dx, c.dy = ddx, ddy
                    for _ in range(steps):
                        tile_counts[(c.x, c.y)] -= 1
                        c.x = (c.x + ddx) % self.width
                        c.y = (c.y + ddy) % self.height
                        tile_counts[(c.x, c.y)] += 1
                    c.energy -= steps * (0.20 + 0.44 * (speed ** 1.7) + 0.46 * (size ** 1.4))

            # 3. Plant grazing (steep convex tradeoff rewards true herbivores;
            # carnivores above diet 0.62 cannot digest flora).
            plant_eff = (1.0 - diet) ** 2.1 if diet <= 0.62 else 0.0
            idx = c.y * self.width + c.x
            cell_food = self.food[idx]
            if cell_food > 0 and plant_eff > 0.08:
                max_bite = max(1, int(round(3.6 * plant_eff * (0.65 + 0.55 * size))))
                bite = min(cell_food, max_bite)
                self.food[idx] = cell_food - bite
                c.energy += bite * (0.58 + 0.72 * plant_eff)

            # 4. Predation:
            # - True Hunters (diet > 0.62) can take healthy prey when hungry.
            # - Omnivores (0.46..0.62) are opportunistic: they can only take
            #   weakened (<50% energy) or distinctly smaller prey.
            # - Herd vigilance (nearby allies) helps grazers deter attacks.
            if diet >= 0.46 and c.energy < c.max_energy * 0.72:
                is_hunter = diet > 0.62
                prey_target: Creature | None = None
                best_prey_score = -1e9
                for other, _, _, _ in nearby:
                    if not other.alive or other.id == c.id:
                        continue
                    dx, dy = self._toroidal_delta(c.x, c.y, other.x, other.y)
                    if max(abs(dx), abs(dy)) > 1:
                        continue
                    if other.clade_id == c.clade_id:
                        continue
                    if is_hunter:
                        if other.genome["size"] > size + 0.22:
                            continue
                    else:
                        # Omnivores only scavenge/ambush weakened or much smaller prey.
                        weak = other.energy < other.max_energy * 0.45
                        smaller = other.genome["size"] < size - 0.18
                        if not (weak or smaller):
                            continue
                    score = (other.energy + 10.0 * other.genome["size"]) - 35.0 * other.genome["diet"]
                    if score > best_prey_score:
                        best_prey_score = score
                        prey_target = other

                if prey_target is not None:
                    c.energy -= 1.0  # lunge stamina cost
                    prey_agility = clamp(prey_target.genome["speed"] - 0.28 * prey_target.genome["size"], 0.05, 1.0)
                    # Count nearby allies of the prey for herd vigilance defense.
                    allies = sum(
                        1
                        for other, _, _, _ in nearby
                        if other.alive
                        and other.id != prey_target.id
                        and other.clade_id == prey_target.clade_id
                        and max(abs(self._toroidal_delta(prey_target.x, prey_target.y, other.x, other.y)[0]),
                                abs(self._toroidal_delta(prey_target.x, prey_target.y, other.x, other.y)[1])) <= 3
                    )
                    herd_defense = min(0.28, 0.07 * allies) if prey_target.genome["social"] > 0.5 else 0.0
                    size_adv = size - prey_target.genome["size"]
                    agil_adv = agility - prey_agility
                    capture_prob = clamp(
                        0.22 + 0.52 * hunt_eff + 0.38 * size_adv + 0.38 * agil_adv - herd_defense,
                        0.08,
                        0.84,
                    )
                    if self.rng.random() < capture_prob:
                        prey_target.alive = False
                        current_pop -= 1
                        c.kills += 1
                        prey_biomass = 11.0 + 10.0 * prey_target.genome["size"] + 0.65 * max(0.0, prey_target.energy)
                        gain = prey_biomass * (0.52 + 0.46 * hunt_eff)
                        c.energy += gain
                        self._recycle_biomass(prey_target.x, prey_target.y, 2)
                        if report is not None:
                            report.predation_kills += 1

            # Clamp energy store to body capacity.
            max_e = c.max_energy
            if c.energy > max_e:
                c.energy = max_e

            # 5. Tile crowding stress.
            crowd = tile_counts[(c.x, c.y)]
            if crowd > 2:
                c.energy -= 0.45 * (crowd - 2)

            # 6. Mortality (starvation or natural senescence) + nutrient cycling.
            if c.energy <= 0.0 or c.age >= c.max_age:
                c.alive = False
                current_pop -= 1
                self._recycle_biomass(c.x, c.y, 1 + int(round(2 * size)))
                if report is not None:
                    if c.energy <= 0.0:
                        report.starvations += 1
                    else:
                        report.senescence += 1
                continue

            # 7. Asexual budding with mutation & speciation check.
            repro_thresh = max_e * (0.48 + 0.38 * g["repro"])
            if c.energy >= repro_thresh and c.age >= 14 and current_pop < self.max_pop:
                child_energy = c.energy * 0.42
                c.energy = c.energy * 0.52 - 2.5
                c.offspring += 1
                child_genome = self._mutate_genome(g)
                clade_id = c.clade_id
                parent_clade = self.clades.get(clade_id)
                if parent_clade is not None:
                    dist = genome_distance(child_genome, parent_clade.founder_genome)
                    if dist >= SPECIATION_THRESHOLD:
                        new_clade = self._register_clade(child_genome, parent_id=clade_id)
                        clade_id = new_clade.clade_id
                        evt = {
                            "type": "speciation",
                            "tick": self.tick,
                            "clade": clade_id,
                            "parent": parent_clade.clade_id,
                            "guild": new_clade.guild,
                        }
                        self._log_event(evt)
                        if report is not None:
                            report.speciations.append(evt)
                off_dx, off_dy = self.rng.choice(MOORE_DIRS)
                child = Creature(
                    id=self._alloc_creature_id(),
                    x=(c.x + off_dx) % self.width,
                    y=(c.y + off_dy) % self.height,
                    dx=off_dx,
                    dy=off_dy,
                    energy=max(8.0, child_energy),
                    age=0,
                    gen=c.gen + 1,
                    clade_id=clade_id,
                    genome=child_genome,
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
    # Serialization (Lossless JSON Round-Trip)
    # ------------------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "version": VERSION,
            "name": self.name,
            "seed": self.seed,
            "width": self.width,
            "height": self.height,
            "max_pop": self.max_pop,
            "tick": self.tick,
            "epoch": self.epoch,
            "next_creature_id": self.next_creature_id,
            "next_clade_num": self.next_clade_num,
            "rng_state": rng_state_to_json(self.rng.getstate()),
            "food": encode_food(self.food, self.width, self.height),
            "creatures": [c.to_dict() for c in self.creatures],
            "clades": {cid: rec.to_dict() for cid, rec in self.clades.items()},
            "history": self.history,
            "events": self.events,
            "spore_bank": self.spore_bank,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TerrariumWorld":
        world = cls(
            name=str(data["name"]),
            seed=int(data["seed"]),
            width=int(data["width"]),
            height=int(data["height"]),
            max_pop=int(data.get("max_pop", DEFAULT_MAX_POP)),
        )
        world.tick = int(data["tick"])
        world.epoch = int(data.get("epoch", 0))
        world.next_creature_id = int(data["next_creature_id"])
        world.next_clade_num = int(data["next_clade_num"])
        world.rng.setstate(rng_state_from_json(data["rng_state"]))
        world.food = decode_food(data["food"], world.width, world.height)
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
# Braille & ASCII Terrarium Renderer
# ---------------------------------------------------------------------------

def render_braille_grid(
    world: TerrariumWorld,
    use_color: bool = True,
    ascii_mode: bool = False,
) -> list[str]:
    """Render flora + creatures onto a 2x4 Unicode Braille canvas (or ASCII)."""
    cols = (world.width + 1) // 2
    rows = (world.height + 3) // 4

    # Map creatures into cell coordinates for priority coloring.
    # For each Braille cell, track (mask, priority_index) for creatures and a
    # separate background mask for soil flora.
    creature_mask = [[0] * cols for _ in range(rows)]
    creature_prio = [[99] * cols for _ in range(rows)]
    flora_mask = [[0] * cols for _ in range(rows)]
    flora_sum = [[0] * cols for _ in range(rows)]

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
    for y in range(world.height):
        cy = y // 4
        sub_y = y & 3
        row_off = y * w
        for x in range(w):
            lvl = food[row_off + x]
            cx = x // 2
            flora_sum[cy][cx] += lvl
            # Ordered stippling keeps terrain airy so individual creatures pop
            # crisply in both ANSI color and monochrome journal snapshots.
            if lvl >= 24:
                show = ((x + y) & 1) == 0
            elif lvl >= 14:
                show = (x & 1) == 0 and (y & 1) == 0
            elif lvl >= 7:
                show = (x & 1) == 0 and (y & 3) == 0
            else:
                show = False
            if show:
                flora_mask[cy][cx] |= BRAILLE_BITS[sub_y][x & 1]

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
            else:
                fmask = flora_mask[cy][cx]
                avg_food = flora_sum[cy][cx] / 8.0
                if ascii_mode:
                    if avg_food >= 14:
                        ch = ":"
                    elif avg_food >= 4:
                        ch = "."
                    else:
                        ch = " "
                else:
                    ch = chr(BRAILLE_BASE | fmask) if fmask else " "
                if use_color and ch != " ":
                    color = ANSI_LUSH if avg_food >= 14 else ANSI_FLORA
                else:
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
    """Render a 2x4-averaged flora or fertility terrain heatmap with creature overlay."""
    if mode not in ("flora", "fertility"):
        raise ValueError(f"Unsupported heatmap mode: {mode!r}")

    cols = (world.width + 1) // 2
    rows = (world.height + 3) // 4

    creature_prio = [[99] * cols for _ in range(rows)]
    val_sum = [[0.0] * cols for _ in range(rows)]
    val_cnt = [[0] * cols for _ in range(rows)]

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

    for y in range(world.height):
        cy = y // 4
        row_off = y * w
        for x in range(w):
            cx = x // 2
            val_sum[cy][cx] += source[row_off + x] / scale
            val_cnt[cy][cx] += 1

    ramp = HEATMAP_CHARS_ASCII if ascii_mode else HEATMAP_CHARS_UNICODE
    palette = HEATMAP_FLORA_COLORS if is_flora else HEATMAP_FERTILITY_COLORS
    thresholds = (0.08, 0.24, 0.44, 0.68) if is_flora else (0.16, 0.34, 0.56, 0.78)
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
    """Render full terrarium frame: header, Braille/heatmap viewport, legend & clade summary."""
    season, richness, _ = season_info(world.tick)
    guilds = world.guild_counts()
    traits = world.mean_traits()
    if heatmap:
        grid_lines = render_heatmap_grid(
            world, mode=heatmap, use_color=use_color, ascii_mode=ascii_mode
        )
    else:
        grid_lines = render_braille_grid(world, use_color=use_color, ascii_mode=ascii_mode)
    inner_w = len(grid_lines[0]) if not use_color else (world.width + 1) // 2

    def style(text: str, code: str) -> str:
        return f"{code}{text}{ANSI_RESET}" if use_color else text

    mode_tag = f"  [heatmap:{heatmap}]" if heatmap else ""
    header = (
        f"TERRARIUM [{world.name}]  "
        f"tick {world.tick} (epoch {world.epoch})  "
        f"{season} ({richness:.2f}x)  "
        f"pop {len(world.creatures)}  gen {world.max_generation()}  "
        f"flora {world.mean_flora():.1f}/{MAX_FOOD}{mode_tag}"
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
    if heatmap:
        ramp = (HEATMAP_CHARS_ASCII if ascii_mode else HEATMAP_CHARS_UNICODE)[1:]
        palette = HEATMAP_FLORA_COLORS if heatmap == "flora" else HEATMAP_FERTILITY_COLORS
        styled_ramp = "".join(style(ch, palette[i + 1]) for i, ch in enumerate(ramp))
        legend_parts.append(f"{styled_ramp} {heatmap.capitalize()}")
    else:
        legend_parts.append(f"{style('⣿' if not ascii_mode else ':', ANSI_FLORA)} Flora")
    out.append("  ".join(legend_parts))

    # Mean trait summary
    out.append(
        f"Traits  diet:{traits['diet']:.2f}  speed:{traits['speed']:.2f}  "
        f"size:{traits['size']:.2f}  sense:{traits['sense']:.2f}  "
        f"social:{traits['social']:.2f}  mut:{traits['mut_rate']:.2f}"
    )

    # Top living clades
    top_clades = world.living_clades()[:4]
    if top_clades:
        clade_bits = [
            f"{cid}({cnt}, {GUILD_LABELS[rec.guild][0]})"
            for cid, cnt, rec in top_clades
        ]
        out.append("Clades  " + "  ".join(clade_bits))

    # Population sparkline
    if show_sparkline and len(world.history) >= 2:
        pops = [snap["pop"] for snap in world.history]
        spark = sparkline(pops, width=min(inner_w - 14, 44))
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

    # Determine which clades to display, preserving ancestor chains of kept nodes.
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
        if alive:
            members = clade_members[cid]
            mean_g = {
                k: sum(m.genome[k] for m in members) / cnt
                for k in GENES
            }
            cur_guild = classify_guild(mean_g)
            guild_str = (
                GUILD_LABELS[cur_guild]
                if cur_guild == rec.guild
                else f"{GUILD_LABELS[rec.guild]}{arrow}{GUILD_LABELS[cur_guild]}"
            )
            guild_tag = f"[{guild_str}]"
            icon = ascii_guild[cur_guild] if ascii_mode else HEATMAP_GUILD_GLYPHS[cur_guild]
            status = f"live={cnt:<3} peak={rec.peak_pop:<3} t{rec.origin_tick}..now"
            color = GUILD_COLORS[cur_guild]
            body = f"{icon} {cid:<10} {guild_tag:<18} {status}"
            return style(body, color)
        else:
            guild_tag = f"[{GUILD_LABELS[rec.guild]}]"
            end_t = rec.extinct_tick if rec.extinct_tick is not None else world.tick
            status = f"extinct  peak={rec.peak_pop:<3} t{rec.origin_tick}..t{end_t}"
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

    # Narrative observation sentences driven by real epoch data.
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

    # Highlight trophic / predation activity.
    eg = report.end_guilds
    if report.predation_kills > 0:
        notes.append(
            f"Trophic pressure accounted for **{report.predation_kills} predation kills** "
            f"(alongside {report.births} births, {report.starvations} starvations, "
            f"and {report.senescence} old-age deaths)."
        )
    else:
        notes.append(
            f"No predation occurred this epoch ({report.births} births, "
            f"{report.starvations} starvations, {report.senescence} old-age deaths)."
        )

    # Highlight notable trait drift (>= 0.04 change).
    drifts: list[str] = []
    for trait in ("diet", "speed", "size", "sense", "social"):
        diff = report.end_traits[trait] - report.start_traits[trait]
        if abs(diff) >= 0.04:
            direction = "rose" if diff > 0 else "fell"
            drifts.append(f"`{trait}` {direction} ({diff:+.2f})")
    if drifts:
        notes.append("Evolutionary drift: " + ", ".join(drifts) + ".")

    # Highlight speciation & dominant clade.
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

    # Plain Braille snapshot (no ANSI escapes so Markdown renders cleanly everywhere).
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
        f"Omnivores: {eg['omnivore']}, Hunters: {eg['hunter']}",
        f"- **Mean Traits:** diet `{report.end_traits['diet']:.2f}`, "
        f"speed `{report.end_traits['speed']:.2f}`, size `{report.end_traits['size']:.2f}`, "
        f"sense `{report.end_traits['sense']:.2f}`, flora `{world.mean_flora():.1f}/{MAX_FOOD}`",
        "",
        " ".join(notes),
        "",
        "```text",
        *framed,
        "```",
        "",
    ]
    return "\n".join(lines)


def init_journal(path: Path, world: TerrariumWorld) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    season, _, _ = season_info(world.tick)
    guilds = world.guild_counts()
    header = (
        f"# Terrarium Field Journal — {world.name}\n\n"
        f"- **Seed:** `{world.seed}`\n"
        f"- **Dimensions:** `{world.width}×{world.height}` toroidal grid\n"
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
    )
    world.save(world_path)
    if not args.no_journal:
        init_journal(Path(args.journal), world)

    use_color = supports_color(args.no_color, args.force_color)
    print(f"Initialized terrarium '{world.name}' (seed={world.seed}) -> {world_path}")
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
        # Print concise dispatch summary to stdout (without the duplicate ASCII block).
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

    print(f"Terrarium: {world.name} (seed={world.seed}, {world.width}x{world.height})")
    print(f"Tick: {world.tick} | Epoch: {world.epoch} | Season: {season} ({richness:.2f}x)")
    print(
        f"Population: {len(world.creatures)} (max gen {world.max_generation()}) | "
        f"Grazers:{guilds['grazer']} Nomads:{guilds['nomad']} "
        f"Omnivores:{guilds['omnivore']} Hunters:{guilds['hunter']}"
    )
    print(f"Mean flora: {world.mean_flora():.2f}/{MAX_FOOD}")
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
        print(
            f"  {cid:<10} pop={cnt:<3} peak={rec.peak_pop:<3} "
            f"{GUILD_LABELS[rec.guild]:<8} origin=t{rec.origin_tick:<5} {parent:<12} "
            f"diet={avg_diet:.2f} spd={avg_spd:.2f} sz={avg_sz:.2f}"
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
        print("Recent Evolutionary Events:")
        for evt in world.events[-8:]:
            et = evt["type"]
            if et == "speciation":
                print(f"  t={evt['tick']:<5} SPECIATION {evt['clade']} ({evt['guild']}) split from {evt['parent']}")
            elif et == "extinction":
                print(f"  t={evt['tick']:<5} EXTINCTION {evt['clade']} ({evt['guild']}, peak {evt['peak_pop']})")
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
    cols = ("t", "pop", "grazer", "nomad", "omnivore", "hunter", "flora", "diet", "speed", "size")
    if args.csv:
        print(",".join(cols))
        for snap in rows:
            print(",".join(str(snap[c]) for c in cols))
    else:
        print(f"{'tick':>6} {'pop':>4} {'grz':>4} {'nom':>4} {'omn':>4} {'hnt':>4} {'flora':>6} {'diet':>5} {'spd':>5} {'sz':>5}")
        for snap in rows:
            print(
                f"{snap['t']:>6} {snap['pop']:>4} {snap['grazer']:>4} "
                f"{snap['nomad']:>4} {snap['omnivore']:>4} {snap['hunter']:>4} "
                f"{snap['flora']:>6.1f} {snap['diet']:>5.2f} {snap['speed']:>5.2f} {snap['size']:>5.2f}"
            )
    return 0


# ---------------------------------------------------------------------------
# Argument Parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="terrarium.py",
        description="Slow-motion wake-to-wake artificial life ecosystem in Unicode Braille.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # init
    p_init = sub.add_parser("init", help="Create a new persistent terrarium world.")
    p_init.add_argument("--world", default="world.json", help="Path to world JSON file.")
    p_init.add_argument("--journal", default="journal.md", help="Path to field biologist journal.")
    p_init.add_argument("--name", default="Genesis", help="Name for this terrarium.")
    p_init.add_argument("--seed", type=int, default=None, help="Deterministic RNG seed.")
    p_init.add_argument("--width", type=int, default=DEFAULT_WIDTH, help="World width in cells.")
    p_init.add_argument("--height", type=int, default=DEFAULT_HEIGHT, help="World height in cells.")
    p_init.add_argument("--pop", type=int, default=DEFAULT_INIT_POP, help="Initial population.")
    p_init.add_argument("--max-pop", type=int, default=DEFAULT_MAX_POP, help="Population cap.")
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
        choices=("flora", "fertility"),
        help="Render a shaded flora (default) or fertility oasis heatmap with creature overlays.",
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
    p_watch.add_argument("--seed", type=int, default=None, help="Seed if starting fresh.")
    p_watch.add_argument("--width", type=int, default=DEFAULT_WIDTH, help="Width if starting fresh.")
    p_watch.add_argument("--height", type=int, default=DEFAULT_HEIGHT, help="Height if starting fresh.")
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
        choices=("flora", "fertility"),
        help="Render a shaded flora (default) or fertility oasis heatmap with creature overlays.",
    )
    p_watch.add_argument("--no-color", action="store_true", help="Disable ANSI colors.")
    p_watch.add_argument("--force-color", action="store_true", help="Force ANSI colors.")
    p_watch.add_argument("--ascii", action="store_true", help="Render plain ASCII instead of Braille.")
    p_watch.set_defaults(func=cmd_watch)

    # inspect
    p_inspect = sub.add_parser("inspect", help="Inspect trait distributions, clades, and events.")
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
