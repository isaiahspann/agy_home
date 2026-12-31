#!/usr/bin/env python3
"""
l_garden.py — Pure-Python L-System & Procedural Botany / Fractal Grammar Renderer.

Zero-dependency Python 3 studio for formal Lindenmayer systems:
  - Deterministic (DOL), Stochastic weighted (SOL), and Context-Sensitive (IL) grammars
  - 2D turtle interpreter with phototropism/gravitropism torque, branch tapering,
    organic jitter, and terminal leaf/blossom clusters
  - Multi-scale box-counting fractal dimension (D_box) & CSV morphometry telemetry
    (pipes directly into braille-scope and sonify)
  - 24-bit true-color 2x4 Unicode Braille terminal rendering, animated growth
    timelapses, multi-specimen herbarium galleries, and standalone vector SVG plates

Usage examples:
  python3 l_garden.py presets
  python3 l_garden.py render fern
  python3 l_garden.py render blossom --seed 7 --svg /tmp/blossom.svg
  python3 l_garden.py render willow --animate
  python3 l_garden.py gallery fern,blossom,willow,dragon,hilbert,koch
  python3 l_garden.py metrics dragon --iter 12 --csv
  python3 l_garden.py render --axiom "F" --rule "F=FF-[-F+F+F]+[+F-F-F]" --angle 22.5 --iter 4
"""

from __future__ import annotations

import argparse
import collections
import csv
import dataclasses
import io
import json
import math
import os
import random
import sys
import time
from typing import Dict, Iterable, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape as xml_escape

__version__ = "1.0.0"

# ---------------------------------------------------------------------------
# Unicode Braille encoding constants (2x4 subpixels per terminal cell)
# ---------------------------------------------------------------------------
# Bit positions inside U+2800..U+28FF:
#   col 0: row 0 -> 0x01, row 1 -> 0x02, row 2 -> 0x04, row 3 -> 0x40
#   col 1: row 0 -> 0x08, row 1 -> 0x10, row 2 -> 0x20, row 3 -> 0x80
BRAILLE_BASE = 0x2800
BRAILLE_BITS = (
    (0x01, 0x08),
    (0x02, 0x10),
    (0x04, 0x20),
    (0x40, 0x80),
)

RGB = Tuple[int, int, int]


class GrammarBudgetError(RuntimeError):
    """Raised when L-system expansion exceeds the safety symbol/segment limit."""


# ---------------------------------------------------------------------------
# Color palettes (24-bit RGB stops interpolated linearly along [0.0, 1.0])
# ---------------------------------------------------------------------------
PALETTES: Dict[str, Dict[str, object]] = {
    "botanical": {
        "stops": [
            (0.00, (116, 84, 60)),    # warm bark brown
            (0.32, (98, 122, 66)),    # olive twig
            (0.68, (88, 178, 92)),    # fresh frond green
            (1.00, (176, 232, 128)),  # sunlit tip chartreuse
        ],
        "blossom": (244, 218, 112),
    },
    "sakura": {
        "stops": [
            (0.00, (82, 58, 56)),     # dark cherry bark
            (0.45, (118, 78, 78)),    # plum branch
            (0.78, (166, 116, 126)),  # rose-tinted twig
            (1.00, (242, 184, 206)),  # soft blossom pink
        ],
        "blossom": (255, 198, 220),
    },
    "willow": {
        "stops": [
            (0.00, (108, 90, 72)),    # weathered willow trunk
            (0.35, (114, 134, 96)),   # sage bough
            (0.72, (132, 182, 128)),  # weeping silver-green
            (1.00, (194, 228, 176)),  # luminous pendant tips
        ],
        "blossom": (218, 238, 184),
    },
    "kelp": {
        "stops": [
            (0.00, (44, 96, 98)),     # deep holdfast teal
            (0.38, (56, 146, 128)),   # sea-green stipe
            (0.74, (98, 196, 148)),   # sunlit blade emerald
            (1.00, (172, 236, 184)),  # translucent seafoam tip
        ],
        "blossom": (182, 244, 216),
    },
    "meadow": {
        "stops": [
            (0.00, (86, 116, 68)),    # herbaceous stem
            (0.45, (108, 166, 86)),   # leafy green
            (0.80, (148, 204, 122)),  # tender shoot
            (1.00, (206, 182, 244)),  # wildflower bud
        ],
        "blossom": (218, 168, 255),
    },
    "spectrum": {
        "stops": [
            (0.00, (88, 136, 255)),   # cobalt blue
            (0.25, (64, 218, 208)),   # cyan
            (0.50, (138, 236, 122)),  # spring green
            (0.75, (250, 196, 92)),   # warm amber
            (1.00, (244, 108, 148)),  # coral rose
        ],
        "blossom": (255, 232, 164),
    },
    "aurora": {
        "stops": [
            (0.00, (74, 102, 224)),   # deep indigo
            (0.35, (64, 198, 222)),   # glacial cyan
            (0.70, (112, 238, 174)),  # aurora mint
            (1.00, (220, 166, 252)),  # violet shimmer
        ],
        "blossom": (244, 214, 255),
    },
    "frost": {
        "stops": [
            (0.00, (96, 144, 206)),   # winter steel
            (0.45, (146, 196, 242)),  # crystal ice blue
            (0.80, (204, 232, 255)),  # frost rim
            (1.00, (242, 248, 255)),  # snow highlight
        ],
        "blossom": (246, 250, 255),
    },
    "amber": {
        "stops": [
            (0.00, (148, 72, 42)),    # burnt sienna
            (0.40, (212, 124, 54)),   # copper ochre
            (0.75, (246, 186, 82)),   # golden honey
            (1.00, (255, 232, 152)),  # pale sunlight
        ],
        "blossom": (255, 228, 138),
    },
    "sunset": {
        "stops": [
            (0.00, (118, 64, 158)),   # twilight violet
            (0.35, (204, 84, 128)),   # crimson rose
            (0.70, (244, 146, 86)),   # tangerine
            (1.00, (255, 222, 134)),  # warm gold
        ],
        "blossom": (255, 226, 168),
    },
    "mono": {
        "stops": [
            (0.00, (180, 190, 202)),
            (1.00, (238, 244, 250)),
        ],
        "blossom": (248, 250, 252),
    },
}


def sample_palette(palette_name: str, t: float) -> RGB:
    """Linearly interpolate an RGB tuple from a named palette at t in [0, 1]."""
    pal = PALETTES.get(palette_name, PALETTES["botanical"])
    stops: List[Tuple[float, RGB]] = pal["stops"]  # type: ignore[assignment]
    t = max(0.0, min(1.0, t))
    if t <= stops[0][0]:
        return stops[0][1]
    for idx in range(1, len(stops)):
        t0, c0 = stops[idx - 1]
        t1, c1 = stops[idx]
        if t <= t1:
            u = 0.0 if t1 == t0 else (t - t0) / (t1 - t0)
            return (
                int(round(c0[0] + (c1[0] - c0[0]) * u)),
                int(round(c0[1] + (c1[1] - c0[1]) * u)),
                int(round(c0[2] + (c1[2] - c0[2]) * u)),
            )
    return stops[-1][1]


def palette_blossom_color(palette_name: str) -> RGB:
    pal = PALETTES.get(palette_name, PALETTES["botanical"])
    return pal["blossom"]  # type: ignore[return-value]


def rgb_hex(rgb: RGB) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


# ---------------------------------------------------------------------------
# Formal L-System Data Structures & Grammar Engine
# ---------------------------------------------------------------------------
@dataclasses.dataclass(frozen=True)
class ProductionOption:
    replacement: str
    weight: float = 1.0


@dataclasses.dataclass(frozen=True)
class ProductionRule:
    symbol: str
    options: Tuple[ProductionOption, ...]
    left_context: Optional[str] = None
    right_context: Optional[str] = None

    @property
    def is_stochastic(self) -> bool:
        return len(self.options) > 1

    @property
    def is_context_sensitive(self) -> bool:
        return self.left_context is not None or self.right_context is not None

    def format_human(self) -> str:
        lhs = self.symbol
        if self.left_context is not None:
            lhs = f"{self.left_context}<{lhs}"
        if self.right_context is not None:
            lhs = f"{lhs}>{self.right_context}"
        if len(self.options) == 1:
            return f"{lhs} -> {self.options[0].replacement}"
        total = sum(o.weight for o in self.options) or 1.0
        parts = [f"{o.weight / total:.2f}:{o.replacement}" for o in self.options]
        return f"{lhs} -> " + " | ".join(parts)


@dataclasses.dataclass
class LSystemSpec:
    name: str
    category: str
    description: str
    axiom: str
    rules: List[ProductionRule]
    angle: float
    default_iter: int
    start_heading: float = 90.0       # degrees; 90 = straight up, 0 = right
    draw_chars: str = "FG"            # symbols that advance turtle & draw a segment
    length_decay: float = 0.88        # per-branch-depth step length multiplier
    length_scale: float = 0.75        # multiplier for '>' / '<' symbols
    tropism: float = 0.0              # >0 phototropism (up), <0 gravitropism (droop)
    jitter: float = 0.0               # organic angle jitter in degrees
    palette: str = "botanical"
    color_by: str = "depth"           # "depth" (botanical) or "order" (fractals)
    blossoms: bool = False            # draw blossoms/leaves at '@' or terminal tips
    context_ignore: str = "+-<>|@"    # symbols ignored when matching IL context

    def to_dict(self) -> Dict[str, object]:
        return {
            "name": self.name,
            "category": self.category,
            "description": self.description,
            "axiom": self.axiom,
            "rules": [r.format_human() for r in self.rules],
            "angle": self.angle,
            "default_iter": self.default_iter,
            "start_heading": self.start_heading,
            "draw_chars": self.draw_chars,
            "length_decay": self.length_decay,
            "length_scale": self.length_scale,
            "tropism": self.tropism,
            "jitter": self.jitter,
            "palette": self.palette,
            "color_by": self.color_by,
            "blossoms": self.blossoms,
            "context_ignore": self.context_ignore,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, object]) -> "LSystemSpec":
        raw_rules = data.get("rules", [])
        if not isinstance(raw_rules, list):
            raise ValueError("Spec 'rules' must be a list of rule strings")
        parsed_rules = [parse_rule_spec(str(r)) for r in raw_rules]
        return cls(
            name=str(data.get("name", "custom")),
            category=str(data.get("category", "custom")),
            description=str(data.get("description", "Custom L-system specimen")),
            axiom=str(data["axiom"]),
            rules=parsed_rules,
            angle=float(data.get("angle", 25.0)),
            default_iter=int(data.get("default_iter", 4)),
            start_heading=float(data.get("start_heading", 90.0)),
            draw_chars=str(data.get("draw_chars", "FG")),
            length_decay=float(data.get("length_decay", 0.88)),
            length_scale=float(data.get("length_scale", 0.75)),
            tropism=float(data.get("tropism", 0.0)),
            jitter=float(data.get("jitter", 0.0)),
            palette=str(data.get("palette", "botanical")),
            color_by=str(data.get("color_by", "depth")),
            blossoms=bool(data.get("blossoms", False)),
            context_ignore=str(data.get("context_ignore", "+-<>|@")),
        )


def parse_rule_spec(rule_text: str) -> ProductionRule:
    """
    Parse a human-readable production rule string:
      - Deterministic:        "F=FF-[-F+F+F]+[+F-F-F]" or "F -> F+F"
      - Stochastic weighted:  "F -> 0.5:F[+F]F | 0.5:F[-F]F"
      - Stochastic equal:     "F=F[+F] | F[-F]"
      - Context-sensitive:    "1<0 -> 1", "a<b>c -> b", "S>F -> F[+S]"
    """
    text = rule_text.strip()
    if "->" in text:
        lhs_raw, rhs_raw = text.split("->", 1)
    elif "=" in text:
        lhs_raw, rhs_raw = text.split("=", 1)
    else:
        raise ValueError(f"Rule must contain '->' or '=': {rule_text!r}")

    lhs = lhs_raw.strip()
    left_ctx: Optional[str] = None
    right_ctx: Optional[str] = None

    if "<" in lhs:
        left_part, lhs = lhs.split("<", 1)
        left_ctx = left_part.strip()
        if len(left_ctx) != 1:
            raise ValueError(f"Left context must be a single symbol: {rule_text!r}")
    if ">" in lhs:
        lhs, right_part = lhs.split(">", 1)
        right_ctx = right_part.strip()
        if len(right_ctx) != 1:
            raise ValueError(f"Right context must be a single symbol: {rule_text!r}")

    symbol = lhs.strip()
    if len(symbol) != 1:
        raise ValueError(f"Rule predecessor must be a single symbol: {rule_text!r}")

    rhs_raw = rhs_raw.strip()
    # Split stochastic alternatives on '|' only when surrounded by spaces or
    # when multiple alternatives exist; note that turtle '|' is 180-deg turn,
    # so we split on ' | ' OR on '|' if weights like '0.5:' appear.
    if " | " in rhs_raw:
        branches = [part.strip() for part in rhs_raw.split(" | ")]
    elif "|" in rhs_raw and ":" in rhs_raw:
        branches = [part.strip() for part in rhs_raw.split("|")]
    else:
        branches = [rhs_raw]

    options: List[ProductionOption] = []
    for branch in branches:
        weight = 1.0
        replacement = branch
        if ":" in branch:
            maybe_w, rest = branch.split(":", 1)
            try:
                weight = float(maybe_w.strip())
                if weight <= 0:
                    raise ValueError(f"Rule weight must be positive: {rule_text!r}")
                replacement = rest.strip()
            except ValueError:
                # Not a numeric weight prefix; treat whole branch as replacement
                weight = 1.0
                replacement = branch
        options.append(ProductionOption(replacement=replacement, weight=weight))

    return ProductionRule(
        symbol=symbol,
        options=tuple(options),
        left_context=left_ctx,
        right_context=right_ctx,
    )


def _find_left_context(seq: str, idx: int, ignore: set) -> Optional[str]:
    """
    Find the biologically preceding symbol along the stem to the left of idx,
    skipping entire closed sibling branches `[...]` and ignored modifiers.
    """
    i = idx - 1
    skip_depth = 0
    while i >= 0:
        ch = seq[i]
        if ch == "]":
            skip_depth += 1
        elif ch == "[":
            if skip_depth > 0:
                skip_depth -= 1
            # Stepping out of our own branch onto parent stem is valid!
        elif skip_depth == 0 and ch not in ignore:
            return ch
        i -= 1
    return None


def _find_right_context(seq: str, idx: int, ignore: set) -> Optional[str]:
    """
    Find the biologically following symbol along the same stem to the right of idx,
    skipping sibling sub-branches `[...]` and stopping if our own branch ends `]`.
    """
    i = idx + 1
    n = len(seq)
    skip_depth = 0
    while i < n:
        ch = seq[i]
        if ch == "[":
            skip_depth += 1
        elif ch == "]":
            if skip_depth == 0:
                return None
            skip_depth -= 1
        elif skip_depth == 0 and ch not in ignore:
            return ch
        i += 1
    return None


def _choose_option(options: Tuple[ProductionOption, ...], rng: random.Random) -> str:
    if len(options) == 1:
        return options[0].replacement
    total = sum(o.weight for o in options)
    pick = rng.random() * total
    acc = 0.0
    for opt in options:
        acc += opt.weight
        if pick <= acc:
            return opt.replacement
    return options[-1].replacement


def rewrite_once(
    seq: str,
    rules: Sequence[ProductionRule],
    rng: random.Random,
    context_ignore: str = "+-<>|@",
    max_symbols: int = 250_000,
) -> str:
    """
    Apply one parallel Lindenmayer rewrite generation to `seq`.
    Context-sensitive rules take precedence over context-free rules for the same symbol.
    """
    # Group rules by predecessor symbol, ordering context-sensitive rules first.
    by_sym: Dict[str, List[ProductionRule]] = {}
    has_ctx = False
    for rule in rules:
        by_sym.setdefault(rule.symbol, []).append(rule)
        if rule.is_context_sensitive:
            has_ctx = True
    if has_ctx:
        for lst in by_sym.values():
            lst.sort(
                key=lambda r: (
                    int(r.left_context is not None) + int(r.right_context is not None)
                ),
                reverse=True,
            )

    ignore_set = set(context_ignore)
    out: List[str] = []
    out_len = 0

    for idx, ch in enumerate(seq):
        candidates = by_sym.get(ch)
        if not candidates:
            out.append(ch)
            out_len += 1
            if out_len > max_symbols:
                raise GrammarBudgetError(
                    f"Expanded string exceeded safety limit of {max_symbols:,} symbols. "
                    f"Use fewer --iter steps or raise --max-symbols."
                )
            continue

        matched: Optional[ProductionRule] = None
        left_cached: Optional[Tuple[bool, Optional[str]]] = None
        right_cached: Optional[Tuple[bool, Optional[str]]] = None

        for rule in candidates:
            if rule.left_context is not None:
                if left_cached is None:
                    left_cached = (True, _find_left_context(seq, idx, ignore_set))
                if left_cached[1] != rule.left_context:
                    continue
            if rule.right_context is not None:
                if right_cached is None:
                    right_cached = (True, _find_right_context(seq, idx, ignore_set))
                if right_cached[1] != rule.right_context:
                    continue
            matched = rule
            break

        replacement = _choose_option(matched.options, rng) if matched else ch
        out.append(replacement)
        out_len += len(replacement)
        if out_len > max_symbols:
            raise GrammarBudgetError(
                f"Expanded string exceeded safety limit of {max_symbols:,} symbols. "
                f"Use fewer --iter steps or raise --max-symbols."
            )

    return "".join(out)


def expand_generations(
    spec: LSystemSpec,
    iterations: int,
    seed: int = 42,
    max_symbols: int = 250_000,
) -> List[str]:
    """Return list of rewritten strings from generation 0 (axiom) through `iterations`."""
    if iterations < 0:
        raise ValueError("iterations must be >= 0")
    rng = random.Random(seed)
    gens = [spec.axiom]
    cur = spec.axiom
    for _ in range(iterations):
        cur = rewrite_once(
            cur,
            spec.rules,
            rng=rng,
            context_ignore=spec.context_ignore,
            max_symbols=max_symbols,
        )
        gens.append(cur)
    return gens


# ---------------------------------------------------------------------------
# 2D Turtle Geometry & Tropism Physics
# ---------------------------------------------------------------------------
@dataclasses.dataclass(frozen=True)
class Segment:
    x0: float
    y0: float
    x1: float
    y1: float
    depth: int
    order: int
    length: float
    is_tip: bool
    symbol: str


@dataclasses.dataclass(frozen=True)
class Blossom:
    x: float
    y: float
    depth: int
    order: int
    symbol: str


@dataclasses.dataclass
class TurtleDrawing:
    segments: List[Segment]
    blossoms: List[Blossom]
    branches: int
    max_depth: int
    min_x: float
    min_y: float
    max_x: float
    max_y: float
    total_length: float

    @property
    def width(self) -> float:
        return self.max_x - self.min_x

    @property
    def height(self) -> float:
        return self.max_y - self.min_y

    @property
    def tip_count(self) -> int:
        return sum(1 for s in self.segments if s.is_tip)


def interpret_turtle(
    seq: str,
    spec: LSystemSpec,
    seed: int = 42,
    max_segments: int = 120_000,
) -> TurtleDrawing:
    """
    Interpret an L-system string into 2D segments & blossoms with optional
    phototropism/gravitropism torque, branch depth length decay, and jitter.
    """
    rng = random.Random(seed + 7919)
    draw_set = set(spec.draw_chars)

    x = 0.0
    y = 0.0
    heading = math.radians(spec.start_heading)
    angle_rad = math.radians(spec.angle)
    jitter_rad = math.radians(spec.jitter)
    step_len = 1.0
    depth = 0
    branches = 0
    max_depth = 0
    tropism = spec.tropism

    stack: List[Tuple[float, float, float, float, int]] = []
    segments: List[Segment] = []
    blossoms: List[Blossom] = []
    total_length = 0.0

    min_x = max_x = 0.0
    min_y = max_y = 0.0

    n = len(seq)
    for idx, ch in enumerate(seq):
        if ch in draw_set:
            if len(segments) >= max_segments:
                raise GrammarBudgetError(
                    f"Geometry exceeded safety limit of {max_segments:,} segments. "
                    f"Reduce --iter or raise --max-segments."
                )
            eff_len = step_len * (spec.length_decay ** depth)
            if jitter_rad > 0.0:
                eff_len *= 1.0 + rng.uniform(-0.08, 0.08)
            nx = x + math.cos(heading) * eff_len
            ny = y + math.sin(heading) * eff_len

            # Determine if this segment is a terminal twig (no subsequent draw
            # step or child branch before this branch closes or the string ends).
            is_tip = False
            j = idx + 1
            while j < n and seq[j] not in draw_set and seq[j] not in "[]":
                j += 1
            if j >= n or seq[j] == "]":
                is_tip = True

            seg = Segment(
                x0=x,
                y0=y,
                x1=nx,
                y1=ny,
                depth=depth,
                order=len(segments),
                length=eff_len,
                is_tip=is_tip,
                symbol=ch,
            )
            segments.append(seg)
            total_length += eff_len

            x, y = nx, ny
            if x < min_x:
                min_x = x
            if x > max_x:
                max_x = x
            if y < min_y:
                min_y = y
            if y > max_y:
                max_y = y

            # Apply physical tropism torque after step:
            # 2D cross product H x (0, 1) = cos(heading).
            # tropism > 0 bends branches smoothly toward +Y (sunlight);
            # tropism < 0 bends branches smoothly toward -Y (gravity droop).
            if tropism != 0.0:
                heading += tropism * math.cos(heading)

        elif ch == "f":
            eff_len = step_len * (spec.length_decay ** depth)
            x += math.cos(heading) * eff_len
            y += math.sin(heading) * eff_len
            min_x = min(min_x, x)
            max_x = max(max_x, x)
            min_y = min(min_y, y)
            max_y = max(max_y, y)

        elif ch == "+":
            delta = angle_rad
            if jitter_rad > 0.0:
                delta += rng.uniform(-jitter_rad, jitter_rad)
            heading += delta

        elif ch == "-":
            delta = angle_rad
            if jitter_rad > 0.0:
                delta += rng.uniform(-jitter_rad, jitter_rad)
            heading -= delta

        elif ch == "|":
            heading += math.pi

        elif ch == ">":
            step_len *= spec.length_scale

        elif ch == "<":
            if spec.length_scale != 0.0:
                step_len /= spec.length_scale

        elif ch == "[":
            stack.append((x, y, heading, step_len, depth))
            depth += 1
            branches += 1
            if depth > max_depth:
                max_depth = depth

        elif ch == "]":
            if stack:
                x, y, heading, step_len, depth = stack.pop()

        elif ch in ("@", "*"):
            blossoms.append(
                Blossom(x=x, y=y, depth=depth, order=len(segments), symbol=ch)
            )
            min_x = min(min_x, x)
            max_x = max(max_x, x)
            min_y = min(min_y, y)
            max_y = max(max_y, y)

    # If the spec requests automatic tip blossoms and none were explicitly placed
    # via '@'/'*', scatter subtle blossoms at terminal branch tips.
    if spec.blossoms and not blossoms:
        for seg in segments:
            if seg.is_tip:
                blossoms.append(
                    Blossom(
                        x=seg.x1,
                        y=seg.y1,
                        depth=seg.depth,
                        order=seg.order,
                        symbol="*",
                    )
                )

    return TurtleDrawing(
        segments=segments,
        blossoms=blossoms,
        branches=branches,
        max_depth=max_depth,
        min_x=min_x,
        min_y=min_y,
        max_x=max_x,
        max_y=max_y,
        total_length=total_length,
    )


# ---------------------------------------------------------------------------
# Morphometry & Box-Counting Fractal Dimension (D_box)
# ---------------------------------------------------------------------------
def estimate_box_dimension(
    drawing: TurtleDrawing,
    scales: Sequence[int] = (4, 8, 16, 32, 64),
) -> float:
    """
    Estimate the 2D box-counting (Minkowski-Bouligand) fractal dimension D_box
    of the drawing via OLS regression of log(occupied_boxes) vs log(grid_size).
    """
    if not drawing.segments:
        return 0.0
    span = max(drawing.width, drawing.height)
    if span <= 1e-9:
        return 0.0

    # Normalize coordinates into [0, 1) inside a square bounding box preserving aspect.
    ox = drawing.min_x
    oy = drawing.min_y
    inv_span = 1.0 / span

    xs_log: List[float] = []
    ys_log: List[float] = []

    for grid in scales:
        occupied = set()
        eps = grid - 1e-9
        for seg in drawing.segments:
            u0 = (seg.x0 - ox) * inv_span * eps
            v0 = (seg.y0 - oy) * inv_span * eps
            u1 = (seg.x1 - ox) * inv_span * eps
            v1 = (seg.y1 - oy) * inv_span * eps
            steps = max(1, int(math.ceil(max(abs(u1 - u0), abs(v1 - v0)) * 1.5)))
            for s in range(steps + 1):
                t = s / steps
                gx = int(u0 + (u1 - u0) * t)
                gy = int(v0 + (v1 - v0) * t)
                occupied.add((gx, gy))
        if len(occupied) > 0:
            xs_log.append(math.log(grid))
            ys_log.append(math.log(len(occupied)))

    if len(xs_log) < 2:
        return 0.0

    mean_x = sum(xs_log) / len(xs_log)
    mean_y = sum(ys_log) / len(ys_log)
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs_log, ys_log))
    den = sum((x - mean_x) ** 2 for x in xs_log)
    if den <= 1e-12:
        return 0.0
    return max(0.0, min(2.0, num / den))


@dataclasses.dataclass(frozen=True)
class GenerationMetrics:
    generation: int
    symbols: int
    segments: int
    branches: int
    max_depth: int
    tips: int
    blossoms: int
    total_length: float
    bbox_w: float
    bbox_h: float
    box_dim: float


def compute_generation_metrics(
    spec: LSystemSpec,
    iterations: int,
    seed: int = 42,
    max_symbols: int = 250_000,
    max_segments: int = 120_000,
) -> List[GenerationMetrics]:
    """Compute growth & fractal geometry metrics across generations 0..iterations."""
    gens = expand_generations(spec, iterations=iterations, seed=seed, max_symbols=max_symbols)
    results: List[GenerationMetrics] = []
    for gen_idx, seq in enumerate(gens):
        drawing = interpret_turtle(seq, spec, seed=seed, max_segments=max_segments)
        d_box = estimate_box_dimension(drawing)
        results.append(
            GenerationMetrics(
                generation=gen_idx,
                symbols=len(seq),
                segments=len(drawing.segments),
                branches=drawing.branches,
                max_depth=drawing.max_depth,
                tips=drawing.tip_count,
                blossoms=len(drawing.blossoms),
                total_length=drawing.total_length,
                bbox_w=drawing.width,
                bbox_h=drawing.height,
                box_dim=d_box,
            )
        )
    return results


# ---------------------------------------------------------------------------
# 24-bit True-Color Unicode Braille Canvas (2x4 subpixels per cell)
# ---------------------------------------------------------------------------
class BrailleGardenCanvas:
    """High-resolution 2x4 Unicode Braille canvas with 24-bit foreground color."""

    def __init__(self, cols: int, rows: int) -> None:
        if cols < 4 or rows < 2:
            raise ValueError("Canvas must be at least 4x2 cells")
        self.cols = cols
        self.rows = rows
        self.px_w = cols * 2
        self.px_h = rows * 4
        size = cols * rows
        self.bits = [0] * size
        # Store highest-priority pigment (priority, r, g, b) per cell so bright
        # tips/blossoms read cleanly over darker bark without muddying.
        self.prio = [-1.0] * size
        self.rgb: List[Optional[RGB]] = [None] * size

    def plot(self, px: int, py: int, color: RGB, priority: float = 0.0) -> None:
        if px < 0 or py < 0 or px >= self.px_w or py >= self.px_h:
            return
        cx = px >> 1
        cy = py >> 2
        idx = cy * self.cols + cx
        self.bits[idx] |= BRAILLE_BITS[py & 3][px & 1]
        if priority >= self.prio[idx] or self.rgb[idx] is None:
            self.prio[idx] = priority
            self.rgb[idx] = color

    def draw_line(
        self,
        x0: int,
        y0: int,
        x1: int,
        y1: int,
        color: RGB,
        priority: float = 0.0,
    ) -> None:
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        x, y = x0, y0
        while True:
            self.plot(x, y, color, priority=priority)
            if x == x1 and y == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x += sx
            if e2 <= dx:
                err += dx
                y += sy

    def draw_blossom(self, cx: int, cy: int, color: RGB, priority: float = 10.0) -> None:
        """Stamp a crisp 5-subpixel star/bud cluster."""
        for dx, dy in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)):
            self.plot(cx + dx, cy + dy, color, priority=priority)

    def render_lines(self, color: bool = True) -> List[str]:
        """Render rows with run-length coalesced 24-bit ANSI color escapes."""
        lines: List[str] = []
        for r in range(self.rows):
            row_offset = r * self.cols
            chunks: List[str] = []
            cur_rgb: Optional[RGB] = None
            for c in range(self.cols):
                idx = row_offset + c
                mask = self.bits[idx]
                ch = chr(BRAILLE_BASE | mask) if mask else " "
                if not color:
                    chunks.append(ch)
                else:
                    cell_rgb = self.rgb[idx] if mask else None
                    if cell_rgb != cur_rgb:
                        if cell_rgb is None:
                            chunks.append("\033[0m")
                        else:
                            chunks.append(
                                f"\033[38;2;{cell_rgb[0]};{cell_rgb[1]};{cell_rgb[2]}m"
                            )
                        cur_rgb = cell_rgb
                    chunks.append(ch)
            if color and cur_rgb is not None:
                chunks.append("\033[0m")
            lines.append("".join(chunks))
        return lines


def _compute_viewport(
    drawing: TurtleDrawing,
    px_w: int,
    px_h: int,
    pad: int = 2,
    aspect_correction: float = 1.0,
) -> Tuple[float, float, float, float]:
    """
    Compute isotropic mapping (scale, offset_x, offset_y) from mathematical Y-up
    drawing coordinates to canvas Y-down pixel coordinates.
    `aspect_correction` adjusts X scaling if terminal cell subpixels aren't square
    (for 2x4 Braille inside ~1:2 cells, subpixels are nearly square: ~1.0).
    """
    avail_w = max(1.0, (px_w - 2 * pad) / aspect_correction)
    avail_h = max(1.0, float(px_h - 2 * pad))
    w = max(drawing.width, 1e-6)
    h = max(drawing.height, 1e-6)
    scale = min(avail_w / w, avail_h / h)
    # Center drawing inside viewport
    mid_x = 0.5 * (drawing.min_x + drawing.max_x)
    mid_y = 0.5 * (drawing.min_y + drawing.max_y)
    cx = px_w * 0.5
    cy = px_h * 0.5
    return scale, mid_x, mid_y, aspect_correction


def render_braille(
    drawing: TurtleDrawing,
    spec: LSystemSpec,
    cols: int = 80,
    rows: int = 26,
    color: bool = True,
    palette: Optional[str] = None,
    color_by: Optional[str] = None,
    show_blossoms: Optional[bool] = None,
) -> List[str]:
    """Rasterize a TurtleDrawing onto a 2x4 Unicode Braille canvas."""
    pal = palette or spec.palette
    mode = color_by or spec.color_by
    draw_blossoms = spec.blossoms if show_blossoms is None else show_blossoms

    canvas = BrailleGardenCanvas(cols, rows)
    if not drawing.segments and not drawing.blossoms:
        return canvas.render_lines(color=color)

    scale, mid_x, mid_y, aspect = _compute_viewport(
        drawing, canvas.px_w, canvas.px_h, pad=2
    )
    cx = canvas.px_w * 0.5
    cy = canvas.px_h * 0.5

    def to_px(wx: float, wy: float) -> Tuple[int, int]:
        px = int(round(cx + (wx - mid_x) * scale * aspect))
        py = int(round(cy - (wy - mid_y) * scale))
        return px, py

    max_depth = max(1, drawing.max_depth)
    max_order = max(1, len(drawing.segments) - 1)

    for seg in drawing.segments:
        if mode == "order":
            t = seg.order / max_order
            prio = t
        else:
            # Botanical depth gradient: trunk (0.0) -> bough -> sunlit tips (1.0)
            t = min(1.0, (seg.depth + (0.35 if seg.is_tip else 0.0)) / max_depth)
            prio = t
        rgb = sample_palette(pal, t)
        x0, y0 = to_px(seg.x0, seg.y0)
        x1, y1 = to_px(seg.x1, seg.y1)
        canvas.draw_line(x0, y0, x1, y1, rgb, priority=prio)

    if draw_blossoms or drawing.blossoms:
        blossom_rgb = palette_blossom_color(pal)
        targets = drawing.blossoms
        if not targets and draw_blossoms:
            targets = [
                Blossom(s.x1, s.y1, s.depth, s.order, "*")
                for s in drawing.segments
                if s.is_tip
            ]
        for b in targets:
            bx, by = to_px(b.x, b.y)
            canvas.draw_blossom(bx, by, blossom_rgb, priority=5.0)

    return canvas.render_lines(color=color)


def frame_panel(
    lines: Sequence[str],
    title: str,
    footer: Optional[str] = None,
    color: bool = True,
) -> str:
    """Wrap Braille lines inside a crisp Unicode box-drawing herbarium plate."""
    # Compute visible width (ignore ANSI escape codes)
    inner_w = len(_strip_ansi(lines[0])) if lines else 40
    dim = "\033[38;2;92;108;126m" if color else ""
    hi = "\033[38;2;214;226;238m" if color else ""
    rst = "\033[0m" if color else ""

    title_str = f" {title} "
    if len(title_str) > inner_w - 2:
        title_str = title_str[: max(0, inner_w - 4)] + "… "
    left_bar = "─" * 2
    right_bar = "─" * max(0, inner_w - 2 - len(title_str))
    top = f"{dim}┌{left_bar}{hi}{title_str}{dim}{right_bar}┐{rst}"

    body = [f"{dim}│{rst}{line}{dim}│{rst}" for line in lines]

    if footer:
        foot_str = f" {footer} "
        if len(foot_str) > inner_w - 2:
            foot_str = foot_str[: max(0, inner_w - 4)] + "… "
        f_right = "─" * max(0, inner_w - 2 - len(foot_str))
        bot = f"{dim}└──{hi}{foot_str}{dim}{f_right}┘{rst}"
    else:
        bot = f"{dim}└{'─' * inner_w}┘{rst}"

    return "\n".join([top, *body, bot])


def _strip_ansi(s: str) -> str:
    out: List[str] = []
    i = 0
    n = len(s)
    while i < n:
        if s[i] == "\033" and i + 1 < n and s[i + 1] == "[":
            i += 2
            while i < n and s[i] != "m":
                i += 1
            i += 1
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


# ---------------------------------------------------------------------------
# Standalone Botanical Specimen Plate SVG Renderer
# ---------------------------------------------------------------------------
SVG_THEMES: Dict[str, Dict[str, str]] = {
    "dark": {
        "bg": "#0e131b",
        "border": "#263345",
        "title": "#d8e3ef",
        "meta": "#7d92ab",
    },
    "parchment": {
        "bg": "#f5efe1",
        "border": "#c9bca2",
        "title": "#2e2820",
        "meta": "#6e6250",
    },
    "light": {
        "bg": "#fafbfd",
        "border": "#d0d8e2",
        "title": "#1c2430",
        "meta": "#5d6b7c",
    },
    "transparent": {
        "bg": "none",
        "border": "none",
        "title": "#6b7b8e",
        "meta": "#6b7b8e",
    },
}


def render_svg(
    drawing: TurtleDrawing,
    spec: LSystemSpec,
    iterations: int,
    seed: int = 42,
    width: int = 900,
    height: int = 900,
    theme: str = "dark",
    palette: Optional[str] = None,
    color_by: Optional[str] = None,
    show_blossoms: Optional[bool] = None,
    caption: bool = True,
    d_box: Optional[float] = None,
) -> str:
    """Export a standalone vector SVG plate with tapered branches and caption."""
    th = SVG_THEMES.get(theme, SVG_THEMES["dark"])
    pal = palette or spec.palette
    mode = color_by or spec.color_by
    draw_blossoms = spec.blossoms if show_blossoms is None else show_blossoms

    margin = 52
    caption_h = 68 if caption else 0
    plot_w = max(60, width - 2 * margin)
    plot_h = max(60, height - 2 * margin - caption_h)

    span_w = max(drawing.width, 1e-6)
    span_h = max(drawing.height, 1e-6)
    scale = min(plot_w / span_w, plot_h / span_h)
    mid_x = 0.5 * (drawing.min_x + drawing.max_x)
    mid_y = 0.5 * (drawing.min_y + drawing.max_y)
    cx = width * 0.5
    cy = margin + plot_h * 0.5

    def sx(wx: float) -> float:
        return cx + (wx - mid_x) * scale

    def sy(wy: float) -> float:
        return cy - (wy - mid_y) * scale

    max_depth = max(1, drawing.max_depth)
    max_order = max(1, len(drawing.segments) - 1)
    is_botanical = mode == "depth"
    base_stroke = 4.2 if (is_botanical and max_depth > 0) else 1.8

    parts: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}">',
        f"  <title>{xml_escape(spec.name)} — L-Garden Specimen</title>",
    ]
    if th["bg"] != "none":
        parts.append(
            f'  <rect x="0" y="0" width="{width}" height="{height}" fill="{th["bg"]}"/>'
        )
    if th["border"] != "none":
        parts.append(
            f'  <rect x="18" y="18" width="{width - 36}" height="{height - 36}" '
            f'rx="8" fill="none" stroke="{th["border"]}" stroke-width="1.2"/>'
        )

    # Group segments by quantized (color, stroke_width) to keep SVG compact and fast!
    buckets: Dict[Tuple[str, str], List[str]] = collections.OrderedDict()
    for seg in drawing.segments:
        if mode == "order":
            t = seg.order / max_order
            sw = max(0.85, base_stroke)
        else:
            t = min(1.0, (seg.depth + (0.35 if seg.is_tip else 0.0)) / max_depth)
            sw = max(0.75, base_stroke * (0.76 ** seg.depth))
        # Quantize t into 24 palette bands so path batching stays tight & smooth
        qt = round(t * 24) / 24.0
        col = rgb_hex(sample_palette(pal, qt))
        sw_key = f"{sw:.2f}"
        key = (col, sw_key)
        cmd = f"M{sx(seg.x0):.2f},{sy(seg.y0):.2f}L{sx(seg.x1):.2f},{sy(seg.y1):.2f}"
        buckets.setdefault(key, []).append(cmd)

    parts.append('  <g fill="none" stroke-linecap="round" stroke-linejoin="round">')
    for (col, sw_key), cmds in buckets.items():
        d_attr = "".join(cmds)
        parts.append(f'    <path d="{d_attr}" stroke="{col}" stroke-width="{sw_key}"/>')
    parts.append("  </g>")

    # Blossoms / terminal buds
    blossoms = list(drawing.blossoms)
    if not blossoms and draw_blossoms:
        blossoms = [
            Blossom(s.x1, s.y1, s.depth, s.order, "*")
            for s in drawing.segments
            if s.is_tip
        ]
    if blossoms:
        b_col = rgb_hex(palette_blossom_color(pal))
        radius = max(2.2, min(5.5, scale * 0.28))
        parts.append(f'  <g fill="{b_col}" fill-opacity="0.88">')
        for b in blossoms:
            parts.append(
                f'    <circle cx="{sx(b.x):.2f}" cy="{sy(b.y):.2f}" r="{radius:.2f}"/>'
            )
        parts.append("  </g>")

    if caption:
        if d_box is None:
            d_box = estimate_box_dimension(drawing)
        y_title = height - 44
        y_meta = height - 26
        title_txt = f"L-GARDEN SPECIMEN  ·  {spec.name.upper()}"
        meta_txt = (
            f"iter={iterations}  angle={spec.angle:g}°  segments={len(drawing.segments):,}  "
            f"depth={drawing.max_depth}  D_box≈{d_box:.2f}  seed={seed}"
        )
        parts.append(
            f'  <text x="36" y="{y_title}" fill="{th["title"]}" '
            f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="14" letter-spacing="1.2">{xml_escape(title_txt)}</text>'
        )
        parts.append(
            f'  <text x="36" y="{y_meta}" fill="{th["meta"]}" '
            f'font-family="ui-monospace, SFMono-Regular, Menlo, monospace" '
            f'font-size="11">{xml_escape(meta_txt)}</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts) + "\n"


# ---------------------------------------------------------------------------
# Curated Built-in Species & Fractal Presets (13 presets)
# ---------------------------------------------------------------------------
def _make_presets() -> Dict[str, LSystemSpec]:
    items = [
        # --- Botanical (Deterministic & Stochastic) ---
        LSystemSpec(
            name="fern",
            category="botanical",
            description="Classic Barnsley-style fractal fern with graceful asymmetrical pinnae",
            axiom="X",
            rules=[
                parse_rule_spec("X -> F+[[X]-X]-F[-FX]+X"),
                parse_rule_spec("F -> FF"),
            ],
            angle=25.0,
            default_iter=5,
            start_heading=78.0,
            draw_chars="F",
            length_decay=0.95,
            tropism=0.02,
            palette="botanical",
            color_by="depth",
        ),
        LSystemSpec(
            name="bonsai",
            category="botanical-stochastic",
            description="Gnarled stochastic Japanese pine/bonsai with organic weighted branching",
            axiom="X",
            rules=[
                parse_rule_spec(
                    "X -> 0.42:F[+X][-X]FX | 0.33:F[+X]F[-X]+X | 0.25:F[-X]F[+X]-X"
                ),
                parse_rule_spec("F -> 0.72:FF | 0.28:F"),
            ],
            angle=26.0,
            default_iter=5,
            start_heading=90.0,
            draw_chars="F",
            length_decay=0.84,
            tropism=0.04,
            jitter=5.5,
            palette="botanical",
            color_by="depth",
        ),
        LSystemSpec(
            name="blossom",
            category="botanical-stochastic",
            description="Flowering cherry/sakura bough with pale pink blossom clusters at twig tips",
            axiom="X",
            rules=[
                parse_rule_spec(
                    "X -> 0.45:F[+X@][-X@]FX | 0.30:F[+X@]F[-X] | 0.25:F[-X@]F[+X]"
                ),
                parse_rule_spec("F -> 0.75:FF | 0.25:F"),
            ],
            angle=24.0,
            default_iter=5,
            start_heading=85.0,
            draw_chars="F",
            length_decay=0.86,
            tropism=0.03,
            jitter=4.5,
            palette="sakura",
            color_by="depth",
            blossoms=True,
        ),
        LSystemSpec(
            name="willow",
            category="botanical-stochastic",
            description="Weeping willow shaped by downward gravitropism torque (-0.18)",
            axiom="F",
            rules=[
                parse_rule_spec(
                    "F -> 0.40:FF[+F-F][-F+F] | 0.35:F[+FF][-F]F | 0.25:F[-FF][+F]F"
                ),
            ],
            angle=22.0,
            default_iter=4,
            start_heading=90.0,
            draw_chars="F",
            length_decay=0.88,
            tropism=-0.18,
            jitter=4.0,
            palette="willow",
            color_by="depth",
        ),
        LSystemSpec(
            name="bush",
            category="botanical",
            description="Dense woody edge-rewriting shrub (Lindenmayer Plant C)",
            axiom="F",
            rules=[
                parse_rule_spec("F -> FF-[-F+F+F]+[+F-F-F]"),
            ],
            angle=22.5,
            default_iter=4,
            start_heading=90.0,
            draw_chars="F",
            length_decay=0.90,
            palette="botanical",
            color_by="depth",
        ),
        LSystemSpec(
            name="seaweed",
            category="botanical",
            description="Buoyant swaying kelp frond rising gently in ocean current",
            axiom="F",
            rules=[
                parse_rule_spec("F -> FF+[+F-F-F]-[-F+F+F]"),
            ],
            angle=20.0,
            default_iter=4,
            start_heading=92.0,
            draw_chars="F",
            length_decay=0.92,
            tropism=0.09,
            palette="kelp",
            color_by="depth",
        ),
        LSystemSpec(
            name="herb",
            category="botanical",
            description="Delicate flowering meadow stalk with lavender terminal buds",
            axiom="X",
            rules=[
                parse_rule_spec("X -> F[+X@]F[-X@]+X"),
                parse_rule_spec("F -> FF"),
            ],
            angle=20.0,
            default_iter=5,
            start_heading=90.0,
            draw_chars="F",
            length_decay=0.92,
            tropism=0.03,
            palette="meadow",
            color_by="depth",
            blossoms=True,
        ),
        # --- Context-Sensitive (IL-System) ---
        LSystemSpec(
            name="signal",
            category="context-sensitive",
            description="Acropetal florigen wave (1<0 -> 1) blooming a pyramidal flowering spire",
            axiom="1000000",
            rules=[
                parse_rule_spec("1<0 -> 1[+S][-S]"),
                parse_rule_spec("1 -> FF"),
                parse_rule_spec("S -> F[+F@][-F@]S"),
            ],
            angle=26.0,
            default_iter=6,
            start_heading=90.0,
            draw_chars="F01",
            length_decay=0.86,
            tropism=0.05,
            palette="sakura",
            color_by="depth",
            blossoms=True,
            context_ignore="+-<>|@FS",
        ),
        # --- Mathematical / Space-Filling Fractals ---
        LSystemSpec(
            name="dragon",
            category="fractal",
            description="Heighway Dragon Curve — paper-folding fractal with arc-length spectrum",
            axiom="FX",
            rules=[
                parse_rule_spec("X -> X+YF+"),
                parse_rule_spec("Y -> -FX-Y"),
            ],
            angle=90.0,
            default_iter=10,
            start_heading=0.0,
            draw_chars="F",
            length_decay=1.0,
            palette="spectrum",
            color_by="order",
        ),
        LSystemSpec(
            name="hilbert",
            category="fractal",
            description="Hilbert space-filling curve (D_box -> 2.0) traced in aurora hues",
            axiom="A",
            rules=[
                parse_rule_spec("A -> -BF+AFA+FB-"),
                parse_rule_spec("B -> +AF-BFB-FA+"),
            ],
            angle=90.0,
            default_iter=5,
            start_heading=0.0,
            draw_chars="F",
            length_decay=1.0,
            palette="aurora",
            color_by="order",
        ),
        LSystemSpec(
            name="sierpinski",
            category="fractal",
            description="Sierpinski Arrowhead continuous single-stroke curve (D ≈ 1.585)",
            axiom="A",
            rules=[
                parse_rule_spec("A -> B-A-B"),
                parse_rule_spec("B -> A+B+A"),
            ],
            angle=60.0,
            default_iter=6,
            start_heading=0.0,
            draw_chars="AB",
            length_decay=1.0,
            palette="amber",
            color_by="order",
        ),
        LSystemSpec(
            name="koch",
            category="fractal",
            description="Classic Koch Snowflake closed island curve (D ≈ 1.262)",
            axiom="F--F--F",
            rules=[
                parse_rule_spec("F -> F+F--F+F"),
            ],
            angle=60.0,
            default_iter=4,
            start_heading=0.0,
            draw_chars="F",
            length_decay=1.0,
            palette="frost",
            color_by="order",
        ),
        LSystemSpec(
            name="gosper",
            category="fractal",
            description="Gosper Flowsnake hexagonal space-filling curve (Peano-Gosper)",
            axiom="A",
            rules=[
                parse_rule_spec("A -> A-B--B+A++AA+B-"),
                parse_rule_spec("B -> +A-BB--B-A++A+B"),
            ],
            angle=60.0,
            default_iter=4,
            start_heading=0.0,
            draw_chars="AB",
            length_decay=1.0,
            palette="sunset",
            color_by="order",
        ),
    ]
    return {spec.name: spec for spec in items}


PRESETS: Dict[str, LSystemSpec] = _make_presets()


# ---------------------------------------------------------------------------
# Spec Resolution Helpers (preset / JSON file / inline CLI grammar)
# ---------------------------------------------------------------------------
def resolve_spec(args: argparse.Namespace) -> Tuple[LSystemSpec, int]:
    """Build an effective LSystemSpec + iteration count from CLI args."""
    base: Optional[LSystemSpec] = None
    if getattr(args, "spec", None):
        with open(args.spec, "r", encoding="utf-8") as fh:
            base = LSystemSpec.from_dict(json.load(fh))
    elif getattr(args, "preset", None):
        key = args.preset.lower()
        if key not in PRESETS:
            available = ", ".join(PRESETS.keys())
            raise SystemExit(f"Unknown preset {args.preset!r}. Available: {available}")
        base = dataclasses.replace(PRESETS[key], rules=list(PRESETS[key].rules))
    elif getattr(args, "axiom", None):
        raw_rules = getattr(args, "rule", None) or []
        if not raw_rules:
            raise SystemExit("Custom grammar requires at least one --rule (e.g. --rule 'F=F[+F][-F]')")
        base = LSystemSpec(
            name="custom",
            category="custom",
            description="Inline custom L-system grammar",
            axiom=args.axiom,
            rules=[parse_rule_spec(r) for r in raw_rules],
            angle=25.0 if args.angle is None else args.angle,
            default_iter=4 if args.iter is None else args.iter,
        )
    else:
        raise SystemExit(
            "Provide a preset name (e.g. 'fern'), --spec FILE.json, or --axiom with --rule."
        )

    # Apply explicit CLI overrides on top of preset/spec
    if getattr(args, "axiom", None) and getattr(args, "preset", None):
        base.axiom = args.axiom
    if getattr(args, "rule", None) and (getattr(args, "preset", None) or getattr(args, "spec", None)):
        base.rules = [parse_rule_spec(r) for r in args.rule]
    if getattr(args, "angle", None) is not None:
        base.angle = args.angle
    if getattr(args, "heading", None) is not None:
        base.start_heading = args.heading
    if getattr(args, "draw_chars", None) is not None:
        base.draw_chars = args.draw_chars
    if getattr(args, "decay", None) is not None:
        base.length_decay = args.decay
    if getattr(args, "tropism", None) is not None:
        base.tropism = args.tropism
    if getattr(args, "jitter", None) is not None:
        base.jitter = args.jitter
    if getattr(args, "palette", None) is not None:
        base.palette = args.palette
    if getattr(args, "color_by", None) is not None:
        base.color_by = args.color_by
    if getattr(args, "blossoms", False):
        base.blossoms = True
    if getattr(args, "no_blossoms", False):
        base.blossoms = False

    iterations = base.default_iter if getattr(args, "iter", None) is None else args.iter
    return base, iterations


# ---------------------------------------------------------------------------
# Subcommand Implementations
# ---------------------------------------------------------------------------
def cmd_presets(args: argparse.Namespace) -> int:
    color = not args.no_color and sys.stdout.isatty()
    hi = "\033[1;38;2;176;232;128m" if color else ""
    cat_c = "\033[1;38;2;140;196;242m" if color else ""
    dim = "\033[38;2;128;144;164m" if color else ""
    rst = "\033[0m" if color else ""

    groups: Dict[str, List[LSystemSpec]] = collections.OrderedDict()
    for spec in PRESETS.values():
        groups.setdefault(spec.category, []).append(spec)

    print(f"{hi}L-GARDEN HERBARIUM & FRACTAL PRESETS ({len(PRESETS)} species){rst}")
    for cat, specs in groups.items():
        print(f"\n{cat_c}[{cat}]{rst}")
        for sp in specs:
            flags: List[str] = []
            if any(r.is_stochastic for r in sp.rules):
                flags.append("stochastic")
            if any(r.is_context_sensitive for r in sp.rules):
                flags.append("context-IL")
            if sp.tropism != 0.0:
                flags.append(f"tropism={sp.tropism:+.2f}")
            if sp.blossoms:
                flags.append("blossoms")
            flag_str = f" ({', '.join(flags)})" if flags else ""
            print(
                f"  {hi}{sp.name:<11}{rst} iter={sp.default_iter:<2} angle={sp.angle:<5g}° "
                f"pal={sp.palette:<9} {sp.description}{dim}{flag_str}{rst}"
            )
            if args.verbose:
                print(f"              {dim}axiom: {sp.axiom}{rst}")
                for r in sp.rules:
                    print(f"              {dim}rule:  {r.format_human()}{rst}")
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    spec, iterations = resolve_spec(args)
    use_color = not args.no_color

    if args.animate:
        gens = expand_generations(
            spec,
            iterations=iterations,
            seed=args.seed,
            max_symbols=args.max_symbols,
        )
        delay = max(0.05, args.delay)
        for gen_idx, seq in enumerate(gens):
            drawing = interpret_turtle(
                seq, spec, seed=args.seed, max_segments=args.max_segments
            )
            d_box = estimate_box_dimension(drawing)
            lines = render_braille(
                drawing,
                spec,
                cols=args.width,
                rows=args.height,
                color=use_color,
            )
            footer = (
                f"gen {gen_idx}/{iterations} · {len(drawing.segments):,} segs · "
                f"depth {drawing.max_depth} · D≈{d_box:.2f} · seed {args.seed}"
            )
            panel = frame_panel(
                lines, title=f"L-GARDEN · {spec.name}", footer=footer, color=use_color
            )
            if gen_idx > 0 and sys.stdout.isatty():
                sys.stdout.write("\033[H\033[2J")
            sys.stdout.write(panel + "\n")
            sys.stdout.flush()
            if gen_idx < iterations:
                time.sleep(delay)
        final_drawing = interpret_turtle(
            gens[-1], spec, seed=args.seed, max_segments=args.max_segments
        )
    else:
        gens = expand_generations(
            spec,
            iterations=iterations,
            seed=args.seed,
            max_symbols=args.max_symbols,
        )
        final_drawing = interpret_turtle(
            gens[-1], spec, seed=args.seed, max_segments=args.max_segments
        )
        d_box = estimate_box_dimension(final_drawing)
        if not args.quiet:
            lines = render_braille(
                final_drawing,
                spec,
                cols=args.width,
                rows=args.height,
                color=use_color,
            )
            if args.no_frame:
                print("\n".join(lines))
            else:
                trop = f" · trop {spec.tropism:+.2f}" if spec.tropism != 0 else ""
                footer = (
                    f"iter {iterations} · {spec.angle:g}° · {len(final_drawing.segments):,} segs · "
                    f"depth {final_drawing.max_depth} · D≈{d_box:.2f}{trop} · seed {args.seed}"
                )
                print(
                    frame_panel(
                        lines,
                        title=f"L-GARDEN · {spec.name}",
                        footer=footer,
                        color=use_color,
                    )
                )

    if args.svg:
        d_box_val = estimate_box_dimension(final_drawing)
        svg_text = render_svg(
            final_drawing,
            spec,
            iterations=iterations,
            seed=args.seed,
            width=args.svg_size,
            height=args.svg_size,
            theme=args.svg_theme,
            caption=not args.no_caption,
            d_box=d_box_val,
        )
        out_dir = os.path.dirname(os.path.abspath(args.svg))
        if out_dir and not os.path.exists(out_dir):
            os.makedirs(out_dir, exist_ok=True)
        with open(args.svg, "w", encoding="utf-8") as fh:
            fh.write(svg_text)
        print(
            f"Saved vector specimen plate -> {args.svg} "
            f"({len(final_drawing.segments):,} segments, {len(svg_text):,} bytes)",
            file=sys.stderr if args.quiet else sys.stdout,
        )

    return 0


def cmd_expand(args: argparse.Namespace) -> int:
    spec, iterations = resolve_spec(args)
    gens = expand_generations(
        spec,
        iterations=iterations,
        seed=args.seed,
        max_symbols=args.max_symbols,
    )
    print(f"L-System: {spec.name}  (axiom={spec.axiom!r}, angle={spec.angle:g}°, seed={args.seed})")
    for r in spec.rules:
        print(f"  rule: {r.format_human()}")
    print()
    preview_limit = args.limit
    for idx, seq in enumerate(gens):
        counts = collections.Counter(seq)
        top_syms = " ".join(f"{k}:{v}" for k, v in counts.most_common(6))
        if args.full or len(seq) <= preview_limit:
            preview = seq
        else:
            preview = seq[:preview_limit] + f"… (+{len(seq) - preview_limit:,} chars)"
        print(f"gen {idx:<2} | len={len(seq):<7,} | {top_syms}")
        print(f"       {preview}")
    return 0


def cmd_metrics(args: argparse.Namespace) -> int:
    spec, iterations = resolve_spec(args)
    rows = compute_generation_metrics(
        spec,
        iterations=iterations,
        seed=args.seed,
        max_symbols=args.max_symbols,
        max_segments=args.max_segments,
    )
    if args.csv:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "generation",
                "symbols",
                "segments",
                "branches",
                "max_depth",
                "tips",
                "blossoms",
                "total_length",
                "bbox_w",
                "bbox_h",
                "box_dim",
            ]
        )
        for m in rows:
            writer.writerow(
                [
                    m.generation,
                    m.symbols,
                    m.segments,
                    m.branches,
                    m.max_depth,
                    m.tips,
                    m.blossoms,
                    f"{m.total_length:.4f}",
                    f"{m.bbox_w:.4f}",
                    f"{m.bbox_h:.4f}",
                    f"{m.box_dim:.4f}",
                ]
            )
        sys.stdout.write(buf.getvalue())
        return 0

    print(f"Morphometry & Fractal Growth: {spec.name} (angle={spec.angle:g}°, seed={args.seed})")
    header = (
        f"{'gen':>3}  {'symbols':>8}  {'segments':>8}  {'branches':>8}  "
        f"{'depth':>5}  {'tips':>6}  {'length':>9}  {'bbox(WxH)':>13}  {'D_box':>6}"
    )
    print(header)
    print("─" * len(header))
    for m in rows:
        bbox = f"{m.bbox_w:.1f}x{m.bbox_h:.1f}"
        print(
            f"{m.generation:>3}  {m.symbols:>8,}  {m.segments:>8,}  {m.branches:>8,}  "
            f"{m.max_depth:>5}  {m.tips:>6,}  {m.total_length:>9.1f}  {bbox:>13}  {m.box_dim:>6.3f}"
        )
    return 0


def cmd_gallery(args: argparse.Namespace) -> int:
    use_color = not args.no_color
    if args.names:
        names = [n.strip().lower() for n in args.names.split(",") if n.strip()]
    else:
        names = ["fern", "blossom", "willow", "dragon", "hilbert", "koch"]

    specs: List[LSystemSpec] = []
    for n in names:
        if n not in PRESETS:
            raise SystemExit(f"Unknown preset in gallery: {n!r}")
        specs.append(PRESETS[n])

    cols_grid = max(1, args.columns)
    tile_w = args.tile_width
    tile_h = args.tile_height

    panels: List[List[str]] = []
    for sp in specs:
        it = sp.default_iter if args.iter is None else args.iter
        gens = expand_generations(
            sp, iterations=it, seed=args.seed, max_symbols=args.max_symbols
        )
        drawing = interpret_turtle(
            gens[-1], sp, seed=args.seed, max_segments=args.max_segments
        )
        d_box = estimate_box_dimension(drawing)
        braille = render_braille(
            drawing, sp, cols=tile_w, rows=tile_h, color=use_color
        )
        framed = frame_panel(
            braille,
            title=f"{sp.name} (i={it})",
            footer=f"{len(drawing.segments):,} seg · D≈{d_box:.2f}",
            color=use_color,
        )
        panels.append(framed.splitlines())

    # Assemble rows of side-by-side framed tiles
    for start in range(0, len(panels), cols_grid):
        chunk = panels[start : start + cols_grid]
        row_count = len(chunk[0])
        for r in range(row_count):
            print("  ".join(tile[r] for tile in chunk))
        if start + cols_grid < len(panels):
            print()
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    """Compare two variations (e.g., different seeds, tropism, or iterations) side-by-side."""
    spec_a, iter_a = resolve_spec(args)
    spec_b = dataclasses.replace(spec_a, rules=list(spec_a.rules))
    iter_b = iter_a if args.iter_b is None else args.iter_b
    seed_a = args.seed
    seed_b = args.seed_b if args.seed_b is not None else (args.seed + 1)
    if args.tropism_b is not None:
        spec_b.tropism = args.tropism_b
    if args.angle_b is not None:
        spec_b.angle = args.angle_b

    use_color = not args.no_color
    seq_a = expand_generations(spec_a, iter_a, seed=seed_a, max_symbols=args.max_symbols)[-1]
    seq_b = expand_generations(spec_b, iter_b, seed=seed_b, max_symbols=args.max_symbols)[-1]
    draw_a = interpret_turtle(seq_a, spec_a, seed=seed_a, max_segments=args.max_segments)
    draw_b = interpret_turtle(seq_b, spec_b, seed=seed_b, max_segments=args.max_segments)

    da = estimate_box_dimension(draw_a)
    db = estimate_box_dimension(draw_b)

    lines_a = render_braille(draw_a, spec_a, cols=args.width, rows=args.height, color=use_color)
    lines_b = render_braille(draw_b, spec_b, cols=args.width, rows=args.height, color=use_color)

    panel_a = frame_panel(
        lines_a,
        title=f"A · {spec_a.name} (i={iter_a}, s={seed_a})",
        footer=f"ang={spec_a.angle:g}° trop={spec_a.tropism:+.2f} D≈{da:.2f}",
        color=use_color,
    ).splitlines()
    panel_b = frame_panel(
        lines_b,
        title=f"B · {spec_b.name} (i={iter_b}, s={seed_b})",
        footer=f"ang={spec_b.angle:g}° trop={spec_b.tropism:+.2f} D≈{db:.2f}",
        color=use_color,
    ).splitlines()

    for la, lb in zip(panel_a, panel_b):
        print(f"{la}  {lb}")
    return 0


def cmd_export_spec(args: argparse.Namespace) -> int:
    spec, iterations = resolve_spec(args)
    spec.default_iter = iterations
    text = json.dumps(spec.to_dict(), indent=2) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"Exported spec -> {args.out}")
    else:
        sys.stdout.write(text)
    return 0


# ---------------------------------------------------------------------------
# Argument Parser
# ---------------------------------------------------------------------------
def _add_grammar_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "preset",
        nargs="?",
        help="Built-in preset name (see 'presets' subcommand)",
    )
    parser.add_argument("--spec", help="Load L-system specimen from a JSON file")
    parser.add_argument("--axiom", help="Override or define the initial axiom string")
    parser.add_argument(
        "--rule",
        action="append",
        help="Production rule (repeatable), e.g. 'F=FF-[-F+F+F]+[+F-F-F]' or 'X -> 0.5:F[+X] | 0.5:F[-X]'",
    )
    parser.add_argument("--iter", type=int, help="Number of rewrite generations")
    parser.add_argument("--angle", type=float, help="Turning angle in degrees")
    parser.add_argument("--heading", type=float, help="Initial turtle heading in degrees (90=up, 0=right)")
    parser.add_argument("--draw-chars", dest="draw_chars", help="Symbols that draw forward (default preset-specific)")
    parser.add_argument("--decay", type=float, help="Branch-depth step-length decay factor (e.g. 0.88)")
    parser.add_argument("--tropism", type=float, help="Tropism torque (>0 phototropism up, <0 gravity droop)")
    parser.add_argument("--jitter", type=float, help="Organic angle jitter in degrees")
    parser.add_argument(
        "--palette",
        choices=sorted(PALETTES.keys()),
        help="Color palette",
    )
    parser.add_argument(
        "--color-by",
        dest="color_by",
        choices=["depth", "order"],
        help="Color gradient driver: 'depth' (bark->tips) or 'order' (arc-length)",
    )
    parser.add_argument("--blossoms", action="store_true", help="Enable blossoms/buds on tips")
    parser.add_argument("--no-blossoms", dest="no_blossoms", action="store_true", help="Disable blossoms")
    parser.add_argument("--seed", type=int, default=42, help="RNG seed for stochastic rules & jitter")
    parser.add_argument("--max-symbols", dest="max_symbols", type=int, default=250_000, help="Safety symbol cap")
    parser.add_argument("--max-segments", dest="max_segments", type=int, default=120_000, help="Safety segment cap")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="l_garden",
        description="Pure-Python L-System & Procedural Botany / Fractal Grammar Renderer.",
    )
    parser.add_argument("--version", action="version", version=f"l_garden {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # presets
    p_pre = sub.add_parser("presets", help="List built-in botanical & fractal presets")
    p_pre.add_argument("-v", "--verbose", action="store_true", help="Show full axioms and production rules")
    p_pre.add_argument("--no-color", action="store_true", help="Disable ANSI color escapes")
    p_pre.set_defaults(func=cmd_presets)

    # render
    p_ren = sub.add_parser("render", help="Render an L-system to 24-bit Unicode Braille and/or vector SVG")
    _add_grammar_args(p_ren)
    p_ren.add_argument("-W", "--width", type=int, default=80, help="Canvas width in terminal columns (default 80)")
    p_ren.add_argument("-H", "--height", type=int, default=26, help="Canvas height in terminal rows (default 26)")
    p_ren.add_argument("--no-color", action="store_true", help="Disable 24-bit ANSI colors")
    p_ren.add_argument("--no-frame", action="store_true", help="Omit decorative herbarium border")
    p_ren.add_argument("--quiet", action="store_true", help="Suppress terminal output (useful with --svg)")
    p_ren.add_argument("--animate", action="store_true", help="Animate growth across generations 0..iter")
    p_ren.add_argument("--delay", type=float, default=0.55, help="Seconds per frame for --animate (default 0.55)")
    p_ren.add_argument("--svg", help="Export crisp standalone vector SVG plate to this path")
    p_ren.add_argument("--svg-size", dest="svg_size", type=int, default=900, help="SVG width/height in px (default 900)")
    p_ren.add_argument(
        "--svg-theme",
        dest="svg_theme",
        choices=sorted(SVG_THEMES.keys()),
        default="dark",
        help="SVG background theme (default dark)",
    )
    p_ren.add_argument("--no-caption", dest="no_caption", action="store_true", help="Omit specimen caption in SVG")
    p_ren.set_defaults(func=cmd_render)

    # expand
    p_exp = sub.add_parser("expand", help="Inspect symbol rewriting and symbol counts generation by generation")
    _add_grammar_args(p_exp)
    p_exp.add_argument("--limit", type=int, default=96, help="Max preview chars per generation (default 96)")
    p_exp.add_argument("--full", action="store_true", help="Print complete untruncated strings")
    p_exp.set_defaults(func=cmd_expand)

    # metrics
    p_met = sub.add_parser("metrics", help="Compute morphometry & box-counting fractal dimension (supports --csv)")
    _add_grammar_args(p_met)
    p_met.add_argument("--csv", action="store_true", help="Emit CSV telemetry (pipes into braille-scope / sonify)")
    p_met.set_defaults(func=cmd_metrics)

    # gallery
    p_gal = sub.add_parser("gallery", help="Render a multi-specimen Unicode Braille contact sheet")
    p_gal.add_argument(
        "names",
        nargs="?",
        help="Comma-separated preset names (default: fern,blossom,willow,dragon,hilbert,koch)",
    )
    p_gal.add_argument("--columns", type=int, default=3, help="Tiles per row (default 3)")
    p_gal.add_argument("--tile-width", dest="tile_width", type=int, default=28, help="Tile width in cols (default 28)")
    p_gal.add_argument("--tile-height", dest="tile_height", type=int, default=12, help="Tile height in rows (default 12)")
    p_gal.add_argument("--iter", type=int, help="Override iteration count for all tiles")
    p_gal.add_argument("--seed", type=int, default=42, help="RNG seed")
    p_gal.add_argument("--no-color", action="store_true", help="Disable ANSI color escapes")
    p_gal.add_argument("--max-symbols", dest="max_symbols", type=int, default=250_000)
    p_gal.add_argument("--max-segments", dest="max_segments", type=int, default=120_000)
    p_gal.set_defaults(func=cmd_gallery)

    # compare
    p_cmp = sub.add_parser("compare", help="Compare two seeds, angles, iterations, or tropisms side-by-side")
    _add_grammar_args(p_cmp)
    p_cmp.add_argument("--seed-b", dest="seed_b", type=int, help="Seed for panel B (default seed+1)")
    p_cmp.add_argument("--iter-b", dest="iter_b", type=int, help="Iteration count for panel B")
    p_cmp.add_argument("--tropism-b", dest="tropism_b", type=float, help="Tropism torque for panel B")
    p_cmp.add_argument("--angle-b", dest="angle_b", type=float, help="Turn angle for panel B")
    p_cmp.add_argument("-W", "--width", type=int, default=38, help="Per-panel width in cols (default 38)")
    p_cmp.add_argument("-H", "--height", type=int, default=20, help="Per-panel height in rows (default 20)")
    p_cmp.add_argument("--no-color", action="store_true", help="Disable ANSI color escapes")
    p_cmp.set_defaults(func=cmd_compare)

    # export-spec
    p_exs = sub.add_parser("export-spec", help="Export a preset (with optional overrides) as editable JSON")
    _add_grammar_args(p_exs)
    p_exs.add_argument("-o", "--out", help="Write JSON to file instead of stdout")
    p_exs.set_defaults(func=cmd_export_spec)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except GrammarBudgetError as exc:
        print(f"Budget guard triggered: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
