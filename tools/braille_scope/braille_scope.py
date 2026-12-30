#!/usr/bin/env python3
"""braille_scope: High-resolution Unicode Braille terminal plotter & oscilloscope.

Uses Unicode Braille Patterns (U+2800..U+28FF), where each character cell encodes
a 2-column by 4-row subpixel grid, giving 8x the pixel density of plain ASCII.

Features:
- Single- and multi-series line charts with per-series ANSI colors and legends
- CSV header auto-detection and column selection by 0-based index or column name
- Live rolling-window mode (--follow) for piped streams and growing files
- Animated mathematical oscilloscope presets (lissajous, beats, chirp, sine)

Zero external dependencies (Python 3 stdlib only).
"""

from __future__ import annotations

import argparse
import csv
import math
import shutil
import statistics
import sys
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Iterable, Sequence, TextIO

# Unicode Braille dot bit positions within a 2x4 character cell:
#   col 0   col 1
#   0x01    0x08   (row 0)
#   0x02    0x10   (row 1)
#   0x04    0x20   (row 2)
#   0x40    0x80   (row 3)
_DOT_BITS: tuple[tuple[int, int], ...] = (
    (0x01, 0x08),
    (0x02, 0x10),
    (0x04, 0x20),
    (0x40, 0x80),
)

_BRAILLE_BASE = 0x2800

_ANSI_COLORS: dict[str, str] = {
    "cyan": "\033[36m",
    "yellow": "\033[33m",
    "magenta": "\033[35m",
    "green": "\033[32m",
    "blue": "\033[34m",
    "white": "\033[37m",
}
_SERIES_PALETTE: tuple[str, ...] = ("cyan", "yellow", "magenta", "green", "blue", "white")
_ANSI_DIM = "\033[2m"
_ANSI_BOLD = "\033[1m"
_ANSI_RESET = "\033[0m"


@dataclass(frozen=True)
class Series:
    """A named numeric sequence to plot on a BrailleCanvas."""

    name: str
    values: Sequence[float]
    color: str | None = None


class BrailleCanvas:
    """A 2D boolean pixel buffer with optional per-cell ANSI color tracking."""

    def __init__(self, width_chars: int, height_chars: int) -> None:
        if width_chars < 1 or height_chars < 1:
            raise ValueError("Canvas dimensions must be positive integers.")
        self.width_chars = width_chars
        self.height_chars = height_chars
        self.pixel_width = width_chars * 2
        self.pixel_height = height_chars * 4
        # Flat byte buffer: one 8-bit Braille bitmask per terminal cell.
        self._cells = bytearray(width_chars * height_chars)
        # Optional ANSI color name per cell ("dim" or a key in _ANSI_COLORS).
        self._cell_colors: list[str | None] = [None] * (width_chars * height_chars)

    def clear(self) -> None:
        """Reset all pixels and cell colors."""
        for i in range(len(self._cells)):
            self._cells[i] = 0
            self._cell_colors[i] = None

    def set_pixel(self, x: int, y: int, *, color: str | None = None) -> None:
        """Turn on subpixel (x, y) where (0, 0) is the top-left corner."""
        if 0 <= x < self.pixel_width and 0 <= y < self.pixel_height:
            cx, sub_x = divmod(x, 2)
            cy, sub_y = divmod(y, 4)
            idx = cy * self.width_chars + cx
            self._cells[idx] |= _DOT_BITS[sub_y][sub_x]
            if color is not None:
                # Subtle guide lines ("dim") never overwrite an active signal color.
                if color != "dim" or self._cell_colors[idx] is None:
                    self._cell_colors[idx] = color

    def line(
        self,
        x0: int,
        y0: int,
        x1: int,
        y1: int,
        *,
        color: str | None = None,
    ) -> None:
        """Draw a subpixel line from (x0, y0) to (x1, y1) using Bresenham's algorithm."""
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy

        while True:
            self.set_pixel(x0, y0, color=color)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def plot_polyline(
        self,
        points: Sequence[tuple[int, int]],
        *,
        color: str | None = None,
    ) -> None:
        """Connect a sequence of subpixel points with continuous lines."""
        if not points:
            return
        if len(points) == 1:
            self.set_pixel(*points[0], color=color)
            return
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            self.line(x0, y0, x1, y1, color=color)

    def render_lines(self) -> list[str]:
        """Return the canvas as a list of plain Braille text rows."""
        rows: list[str] = []
        w = self.width_chars
        for row in range(self.height_chars):
            start = row * w
            chunk = self._cells[start : start + w]
            rows.append("".join(chr(_BRAILLE_BASE + bits) for bits in chunk))
        return rows

    def render_colored_lines(self, *, use_color: bool = True) -> list[str]:
        """Return Braille rows with run-length coalesced ANSI foreground colors."""
        if not use_color:
            return self.render_lines()

        rows: list[str] = []
        w = self.width_chars
        for row in range(self.height_chars):
            start = row * w
            parts: list[str] = []
            active_code = ""
            for col in range(w):
                idx = start + col
                bits = self._cells[idx]
                ch = chr(_BRAILLE_BASE + bits)
                color_name = self._cell_colors[idx] if bits else None
                if color_name == "dim":
                    code = _ANSI_DIM
                elif color_name is not None:
                    code = _ANSI_COLORS.get(color_name, "")
                else:
                    code = ""

                if code != active_code:
                    if active_code:
                        parts.append(_ANSI_RESET)
                    if code:
                        parts.append(code)
                    active_code = code
                parts.append(ch)

            if active_code:
                parts.append(_ANSI_RESET)
            rows.append("".join(parts))
        return rows


def _fmt_num(value: float) -> str:
    """Format numbers compactly for axis labels and summary footers."""
    if abs(value) >= 1000 or (0 < abs(value) < 0.01):
        return f"{value:.2e}"
    return f"{value:.2f}"


def render_multi_series(
    series_list: Sequence[Series],
    *,
    width: int = 60,
    height: int = 12,
    title: str = "Signal",
    use_color: bool = True,
    normalize: bool = False,
    sample_label: str | None = None,
) -> str:
    """Render one or more 1D series on a shared framed Braille chart with stats."""
    active = [s for s in series_list if len(s.values) > 0]
    if not active:
        raise ValueError("No numeric values to plot.")

    canvas = BrailleCanvas(width, height)
    px_max_x = canvas.pixel_width - 1
    px_max_y = canvas.pixel_height - 1

    if normalize:
        axis_min, axis_max = 0.0, 1.0
    else:
        axis_min = min(min(s.values) for s in active)
        axis_max = max(max(s.values) for s in active)
    axis_span = axis_max - axis_min

    # Draw subtle dashed zero-line if the shared data range crosses zero.
    if (not normalize) and axis_min < 0 < axis_max:
        zero_y = round((axis_max / axis_span) * px_max_y)
        for x in range(0, canvas.pixel_width, 4):
            canvas.set_pixel(x, zero_y, color="dim")

    resolved_colors: list[str] = []
    for idx, series in enumerate(active):
        color = series.color or _SERIES_PALETTE[idx % len(_SERIES_PALETTE)]
        resolved_colors.append(color)

        vals = series.values
        n = len(vals)
        if normalize:
            smin = min(vals)
            smax = max(vals)
            sspan = smax - smin
        else:
            smin = axis_min
            sspan = axis_span

        points: list[tuple[int, int]] = []
        for i, val in enumerate(vals):
            x = round((i / (n - 1)) * px_max_x) if n > 1 else px_max_x // 2
            if sspan == 0:
                y = px_max_y // 2
            else:
                norm = (val - smin) / sspan
                y = round((1.0 - norm) * px_max_y)
            points.append((x, y))

        canvas.plot_polyline(points, color=color)

    top_label = _fmt_num(axis_max)
    mid_label = _fmt_num((axis_min + axis_max) / 2.0)
    bot_label = _fmt_num(axis_min)
    label_w = max(len(top_label), len(mid_label), len(bot_label))

    c_dim = _ANSI_DIM if use_color else ""
    c_bold = _ANSI_BOLD if use_color else ""
    c_reset = _ANSI_RESET if use_color else ""

    n_display = max(len(s.values) for s in active)
    meta = sample_label if sample_label is not None else f"n={n_display}"
    norm_tag = " [normalized 0..1]" if normalize else ""

    lines: list[str] = []
    lines.append(f"{c_bold}{title}{c_reset}{norm_tag} {c_dim}({meta}){c_reset}")
    lines.append(f"{' ' * label_w} {c_dim}┌{'─' * width}┐{c_reset}")

    rows = canvas.render_colored_lines(use_color=use_color)
    mid_idx = len(rows) // 2
    for idx, row_text in enumerate(rows):
        if idx == 0:
            lbl = top_label
        elif idx == len(rows) - 1:
            lbl = bot_label
        elif idx == mid_idx and len(rows) >= 3:
            lbl = mid_label
        else:
            lbl = ""
        lines.append(
            f"{c_dim}{lbl:>{label_w}} │{c_reset}{row_text}{c_dim}│{c_reset}"
        )

    lines.append(f"{' ' * label_w} {c_dim}└{'─' * width}┘{c_reset}")

    indent = " " * (label_w + 1)
    if len(active) == 1:
        vals = active[0].values
        vmin = min(vals)
        vmax = max(vals)
        mean_v = statistics.fmean(vals)
        footer = (
            f"min={_fmt_num(vmin)}  max={_fmt_num(vmax)}  "
            f"mean={_fmt_num(mean_v)}  last={_fmt_num(vals[-1])}"
        )
        lines.append(f"{indent}{c_dim}{footer}{c_reset}")
    else:
        name_w = max(len(s.name) for s in active)
        for series, color in zip(active, resolved_colors):
            vals = series.values
            vmin = min(vals)
            vmax = max(vals)
            mean_v = statistics.fmean(vals)
            c_series = _ANSI_COLORS.get(color, "") if use_color else ""
            swatch = f"{c_series}● {series.name:<{name_w}}{c_reset}"
            stats = (
                f"min={_fmt_num(vmin)}  max={_fmt_num(vmax)}  "
                f"mean={_fmt_num(mean_v)}  last={_fmt_num(vals[-1])}"
            )
            lines.append(f"{indent}{swatch}  {c_dim}{stats}{c_reset}")

    return "\n".join(lines)


def render_series(
    values: Sequence[float],
    *,
    width: int = 60,
    height: int = 12,
    title: str = "Series",
    color: str = "cyan",
    use_color: bool = True,
) -> str:
    """Render a single 1D sequence of numbers as a framed Braille line chart."""
    return render_multi_series(
        [Series(name=title, values=values, color=color)],
        width=width,
        height=height,
        title=title,
        use_color=use_color,
    )


def render_wave_frame(
    kind: str,
    phase: float,
    *,
    width: int = 60,
    height: int = 14,
    color: str = "cyan",
    use_color: bool = True,
) -> str:
    """Render a single mathematical waveform or Lissajous oscilloscope frame."""
    canvas = BrailleCanvas(width, height)
    pw = canvas.pixel_width - 1
    ph = canvas.pixel_height - 1

    # Subtle dim crosshair axes for an oscilloscope graticule feel.
    mid_x = pw // 2
    mid_y = ph // 2
    for x in range(0, canvas.pixel_width, 4):
        canvas.set_pixel(x, mid_y, color="dim")
    for y in range(0, canvas.pixel_height, 4):
        canvas.set_pixel(mid_x, y, color="dim")

    points: list[tuple[int, int]] = []
    if kind == "lissajous":
        steps = 400
        # 3:2 harmonic ratio with evolving phase shift creates classic knots.
        for i in range(steps + 1):
            t = (i / steps) * 2.0 * math.pi
            nx = math.sin(3.0 * t + phase)
            ny = math.sin(2.0 * t)
            x = round((nx + 1.0) * 0.5 * pw)
            y = round((1.0 - (ny + 1.0) * 0.5) * ph)
            points.append((x, y))
        title = f"Oscilloscope: Lissajous 3:2 (phase={phase:.2f} rad)"
    elif kind == "beats":
        steps = canvas.pixel_width
        for i in range(steps):
            t = (i / max(1, steps - 1)) * 6.0 * math.pi
            ny = math.sin(5.0 * t + phase) * math.cos(0.6 * t - phase * 0.3)
            x = i
            y = round((1.0 - (ny + 1.0) * 0.5) * ph)
            points.append((x, y))
        title = f"Oscilloscope: Acoustic Beats (phase={phase:.2f} rad)"
    elif kind == "chirp":
        steps = canvas.pixel_width
        for i in range(steps):
            u = i / max(1, steps - 1)
            # Frequency sweeps quadratically from low to high across the screen.
            ny = math.sin(2.0 * math.pi * (1.5 * u + 8.0 * u * u) - phase)
            x = i
            y = round((1.0 - (ny + 1.0) * 0.5) * ph)
            points.append((x, y))
        title = f"Oscilloscope: Frequency Chirp (phase={phase:.2f} rad)"
    else:  # "sine"
        steps = canvas.pixel_width
        for i in range(steps):
            t = (i / max(1, steps - 1)) * 4.0 * math.pi
            ny = math.sin(t + phase) * math.exp(-0.08 * t)
            x = i
            y = round((1.0 - (ny + 1.0) * 0.5) * ph)
            points.append((x, y))
        title = f"Oscilloscope: Damped Sine (phase={phase:.2f} rad)"

    canvas.plot_polyline(points, color=color)

    c_dim = _ANSI_DIM if use_color else ""
    c_bold = _ANSI_BOLD if use_color else ""
    c_reset = _ANSI_RESET if use_color else ""

    rows = canvas.render_colored_lines(use_color=use_color)
    out = [f"{c_bold}{title}{c_reset}", f"{c_dim}┌{'─' * width}┐{c_reset}"]
    for row_text in rows:
        out.append(f"{c_dim}│{c_reset}{row_text}{c_dim}│{c_reset}")
    out.append(f"{c_dim}└{'─' * width}┘{c_reset}")
    return "\n".join(out)


def parse_col_specs(raw_cols: Sequence[str] | None) -> list[int | str]:
    """Parse --col flags like ['1', '2,3'] or ['temp,humidity'] into indices/names."""
    if not raw_cols:
        return []
    specs: list[int | str] = []
    for entry in raw_cols:
        for token in entry.split(","):
            tok = token.strip()
            if not tok:
                continue
            if tok.isdigit():
                specs.append(int(tok))
            elif tok.startswith("-") and tok[1:].isdigit():
                raise ValueError(f"Column index must be non-negative, got {tok!r}.")
            else:
                specs.append(tok)
    return specs


def parse_labels(raw_labels: Sequence[str] | None) -> list[str]:
    """Parse --labels flags like ['sin,cos'] into a flat list of series names."""
    if not raw_labels:
        return []
    out: list[str] = []
    for entry in raw_labels:
        for token in entry.split(","):
            tok = token.strip()
            if tok:
                out.append(tok)
    return out


def _try_finite_float(raw: str) -> float | None:
    try:
        val = float(raw.strip())
    except ValueError:
        return None
    return val if math.isfinite(val) else None


def _split_row(line: str, delimiter: str | None) -> list[str]:
    if delimiter is not None:
        return next(csv.reader([line], delimiter=delimiter), [])
    if "," in line:
        return next(csv.reader([line]), [])
    return line.split()


class StreamParser:
    """Incremental line-by-line parser supporting plain streams, CSV headers, and multi-column selection."""

    def __init__(
        self,
        *,
        cols: Sequence[int | str] = (),
        labels: Sequence[str] = (),
        delimiter: str | None = None,
    ) -> None:
        self._col_specs = list(cols)
        self._explicit_labels = list(labels)
        self._delimiter = delimiter
        self._header_checked = False
        self._resolved_indices: list[int] | None = None

        if self._col_specs:
            self.names: list[str] = [
                self._explicit_labels[i]
                if i < len(self._explicit_labels)
                else (f"col {spec}" if isinstance(spec, int) else spec)
                for i, spec in enumerate(self._col_specs)
            ]
        else:
            default_name = self._explicit_labels[0] if self._explicit_labels else "series"
            self.names = [default_name]

    @property
    def num_series(self) -> int:
        return len(self.names)

    def feed_line(self, line: str) -> list[list[float]]:
        """Parse one input line and return newly extracted finite floats per series."""
        per_series: list[list[float]] = [[] for _ in range(self.num_series)]
        stripped = line.strip()
        if not stripped:
            return per_series

        # Plain single-series mode: accept whitespace- or comma-separated floats on any line.
        if not self._col_specs:
            for token in stripped.replace(",", " ").split():
                val = _try_finite_float(token)
                if val is not None:
                    per_series[0].append(val)
            return per_series

        row = _split_row(stripped, self._delimiter)
        if not row:
            return per_series

        # On the first non-empty row, detect optional CSV headers and resolve named columns.
        if not self._header_checked:
            self._header_checked = True
            has_named = any(isinstance(spec, str) for spec in self._col_specs)
            if has_named:
                self._resolved_indices = self._resolve_header_row(row)
                return per_series  # Header row itself contains column names, not data.

            # All specs are integer indices; treat the first row as a header if none of
            # the targeted cells parse as finite floats.
            indices = [int(spec) for spec in self._col_specs]
            self._resolved_indices = indices
            targeted_vals = [
                _try_finite_float(row[idx]) for idx in indices if idx < len(row)
            ]
            if targeted_vals and all(v is None for v in targeted_vals):
                for i, idx in enumerate(indices):
                    if i >= len(self._explicit_labels) and idx < len(row):
                        hdr = row[idx].strip()
                        if hdr:
                            self.names[i] = hdr
                return per_series

        assert self._resolved_indices is not None
        for series_idx, col_idx in enumerate(self._resolved_indices):
            if col_idx < len(row):
                val = _try_finite_float(row[col_idx])
                if val is not None:
                    per_series[series_idx].append(val)
        return per_series

    def _resolve_header_row(self, row: list[str]) -> list[int]:
        stripped_row = [cell.strip() for cell in row]
        lower_map = {cell.lower(): idx for idx, cell in enumerate(stripped_row)}
        resolved: list[int] = []
        for i, spec in enumerate(self._col_specs):
            if isinstance(spec, int):
                resolved.append(spec)
                if i >= len(self._explicit_labels) and spec < len(stripped_row):
                    hdr = stripped_row[spec]
                    if hdr:
                        self.names[i] = hdr
            else:
                if spec in stripped_row:
                    idx = stripped_row.index(spec)
                elif spec.lower() in lower_map:
                    idx = lower_map[spec.lower()]
                else:
                    raise ValueError(
                        f"Column {spec!r} not found in header: {stripped_row}"
                    )
                resolved.append(idx)
                if i >= len(self._explicit_labels):
                    self.names[i] = stripped_row[idx]
        return resolved


def parse_numbers(lines: Iterable[str], *, csv_col: int | None = None) -> list[float]:
    """Extract floats from plain text lines or a specific 0-based CSV column."""
    cols: Sequence[int | str] = (csv_col,) if csv_col is not None else ()
    delimiter = "," if csv_col is not None else None
    parser = StreamParser(cols=cols, delimiter=delimiter)
    values: list[float] = []
    for line in lines:
        extracted = parser.feed_line(line)
        values.extend(extracted[0])
    return values


def parse_series(
    lines: Iterable[str],
    *,
    cols: Sequence[int | str] = (),
    labels: Sequence[str] = (),
    delimiter: str | None = None,
    primary_color: str | None = None,
) -> list[Series]:
    """Parse one or more named numeric series from text or CSV lines."""
    parser = StreamParser(cols=cols, labels=labels, delimiter=delimiter)
    buckets: list[list[float]] = [[] for _ in range(parser.num_series)]
    for line in lines:
        extracted = parser.feed_line(line)
        for i, vals in enumerate(extracted):
            if vals:
                buckets[i].extend(vals)

    series_out: list[Series] = []
    for i, vals in enumerate(buckets):
        color = primary_color if (i == 0 and primary_color is not None and len(buckets) == 1) else None
        series_out.append(Series(name=parser.names[i], values=vals, color=color))
    return series_out


def stream_follow(
    stream: TextIO,
    *,
    cols: Sequence[int | str] = (),
    labels: Sequence[str] = (),
    delimiter: str | None = None,
    window: int = 120,
    width: int = 60,
    height: int = 12,
    title: str = "Live Signal",
    primary_color: str | None = None,
    use_color: bool = True,
    normalize: bool = False,
    fps: float = 15.0,
    tail_eof: bool = False,
    max_frames: int = 0,
    is_tty: bool | None = None,
    out: TextIO | None = None,
    on_frame: Callable[[str], None] | None = None,
) -> int:
    """Read a live stream incrementally and render a rolling-window Braille chart.

    Returns the number of frames rendered.
    """
    if window < 1:
        raise ValueError("Window size must be a positive integer.")

    dest = out if out is not None else sys.stdout
    tty = dest.isatty() if is_tty is None else is_tty
    min_interval = 1.0 / max(1.0, fps)

    parser = StreamParser(cols=cols, labels=labels, delimiter=delimiter)
    buffers: list[deque[float]] = [deque(maxlen=window) for _ in range(parser.num_series)]
    total_seen = 0
    frames_rendered = 0
    dirty = False
    last_draw = 0.0

    def emit_frame() -> None:
        nonlocal frames_rendered, dirty, last_draw
        series_list = [
            Series(
                name=parser.names[i],
                values=list(buf),
                color=primary_color if (i == 0 and primary_color is not None and len(buffers) == 1) else None,
            )
            for i, buf in enumerate(buffers)
        ]
        in_window = max(len(buf) for buf in buffers)
        if in_window == 0:
            return
        sample_label = (
            f"window={in_window}/{window}, total={total_seen}"
            if total_seen > window
            else f"n={in_window}"
        )
        frame = render_multi_series(
            series_list,
            width=width,
            height=height,
            title=title,
            use_color=use_color,
            normalize=normalize,
            sample_label=sample_label,
        )
        if on_frame is not None:
            on_frame(frame)
        elif tty:
            dest.write("\033[H\033[2J" + frame + "\n")
            dest.flush()
        else:
            dest.write(frame + "\n")
            dest.flush()
        frames_rendered += 1
        dirty = False
        last_draw = time.monotonic()

    try:
        if tty and on_frame is None:
            dest.write("\033[?25l")
            dest.flush()

        while True:
            line = stream.readline()
            if line == "":
                if dirty and (max_frames <= 0 or frames_rendered < max_frames):
                    emit_frame()
                if not tail_eof or (max_frames > 0 and frames_rendered >= max_frames):
                    break
                time.sleep(0.15)
                continue

            extracted = parser.feed_line(line)
            added = 0
            for i, vals in enumerate(extracted):
                if vals:
                    buffers[i].extend(vals)
                    added = max(added, len(vals))

            if added > 0:
                total_seen += added
                dirty = True
                now = time.monotonic()
                # When non-TTY (e.g. piped to file/test), throttle unless max_frames requests snapshots.
                if tty or on_frame is not None:
                    if frames_rendered == 0 or (now - last_draw) >= min_interval:
                        emit_frame()
                        if max_frames > 0 and frames_rendered >= max_frames:
                            break
    except KeyboardInterrupt:
        if dirty and (max_frames <= 0 or frames_rendered < max_frames):
            emit_frame()
    finally:
        if tty and on_frame is None:
            dest.write("\033[?25h")
            dest.flush()

    return frames_rendered


def _default_width() -> int:
    cols = shutil.get_terminal_size((76, 24)).columns
    return max(20, min(72, cols - 16))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="braille_scope",
        description="High-resolution Unicode Braille terminal plotter & oscilloscope.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_plot = sub.add_parser("plot", help="Plot numbers from stdin, a file, or --values.")
    p_plot.add_argument("--file", help="Path to a text or CSV file (defaults to stdin).")
    p_plot.add_argument(
        "--col",
        action="append",
        default=None,
        help="0-based column index or CSV header name to plot. Repeat or comma-separate for multi-series (e.g. --col 1,2 or --col temp,cpu).",
    )
    p_plot.add_argument(
        "--labels",
        action="append",
        default=None,
        help="Custom series names (comma-separated or repeated) for the legend.",
    )
    p_plot.add_argument(
        "--delimiter",
        default=None,
        help="Explicit column delimiter (default: auto-detect comma vs whitespace).",
    )
    p_plot.add_argument(
        "--values",
        nargs="+",
        type=float,
        help="Inline numeric values to plot directly.",
    )
    p_plot.add_argument("--title", default="Signal", help="Chart title.")
    p_plot.add_argument("--width", type=int, default=_default_width(), help="Chart width in chars.")
    p_plot.add_argument("--height", type=int, default=12, help="Chart height in chars.")
    p_plot.add_argument(
        "--normalize",
        action="store_true",
        help="Scale each series independently to 0..1 (great for comparing different units).",
    )
    p_plot.add_argument(
        "--follow",
        action="store_true",
        help="Live rolling-window mode for piped streams or growing files.",
    )
    p_plot.add_argument(
        "--window",
        type=int,
        default=120,
        help="Rolling window size in samples when using --follow (default: 120).",
    )
    p_plot.add_argument(
        "--fps",
        type=float,
        default=15.0,
        help="Max redraw rate in --follow mode (default: 15).",
    )
    p_plot.add_argument(
        "--color",
        choices=sorted(_ANSI_COLORS.keys()),
        default="cyan",
        help="Trace color for single-series plots.",
    )
    p_plot.add_argument("--no-color", action="store_true", help="Disable ANSI color codes.")
    p_plot.add_argument(
        "--force-color",
        action="store_true",
        help="Emit ANSI colors even when stdout is not a TTY (e.g. piping to less -R).",
    )

    p_wave = sub.add_parser("wave", help="Render or animate mathematical oscilloscope waveforms.")
    p_wave.add_argument(
        "kind",
        choices=("lissajous", "beats", "chirp", "sine"),
        nargs="?",
        default="lissajous",
        help="Waveform preset (default: lissajous).",
    )
    p_wave.add_argument("--width", type=int, default=_default_width(), help="Scope width in chars.")
    p_wave.add_argument("--height", type=int, default=14, help="Scope height in chars.")
    p_wave.add_argument("--phase", type=float, default=0.6, help="Starting phase in radians.")
    p_wave.add_argument(
        "--animate",
        action="store_true",
        help="Animate continuously until Ctrl-C (or --frames N).",
    )
    p_wave.add_argument("--frames", type=int, default=0, help="Frame count when animating (0 = forever).")
    p_wave.add_argument("--fps", type=float, default=20.0, help="Animation frame rate.")
    p_wave.add_argument(
        "--color",
        choices=sorted(_ANSI_COLORS.keys()),
        default="cyan",
        help="Trace color.",
    )
    p_wave.add_argument("--no-color", action="store_true", help="Disable ANSI color codes.")
    p_wave.add_argument(
        "--force-color",
        action="store_true",
        help="Emit ANSI colors even when stdout is not a TTY.",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    use_color = (not args.no_color) and (args.force_color or sys.stdout.isatty())

    if args.command == "plot":
        try:
            col_specs = parse_col_specs(args.col)
            label_list = parse_labels(args.labels)
        except ValueError as exc:
            print(f"braille_scope: {exc}", file=sys.stderr)
            return 2

        if args.follow:
            if args.values is not None:
                parser.error("--follow cannot be combined with --values.")
            try:
                if args.file:
                    with open(args.file, "r", encoding="utf-8") as fh:
                        frames = stream_follow(
                            fh,
                            cols=col_specs,
                            labels=label_list,
                            delimiter=args.delimiter,
                            window=args.window,
                            width=args.width,
                            height=args.height,
                            title=args.title,
                            primary_color=args.color,
                            use_color=use_color,
                            normalize=args.normalize,
                            fps=args.fps,
                            tail_eof=True,
                        )
                else:
                    if sys.stdin.isatty():
                        parser.error("Provide piped stdin or --file PATH when using --follow.")
                    frames = stream_follow(
                        sys.stdin,
                        cols=col_specs,
                        labels=label_list,
                        delimiter=args.delimiter,
                        window=args.window,
                        width=args.width,
                        height=args.height,
                        title=args.title,
                        primary_color=args.color,
                        use_color=use_color,
                        normalize=args.normalize,
                        fps=args.fps,
                        tail_eof=False,
                    )
            except ValueError as exc:
                print(f"braille_scope: {exc}", file=sys.stderr)
                return 1
            if frames == 0:
                print("braille_scope: no finite numeric values found.", file=sys.stderr)
                return 1
            return 0

        try:
            if args.values is not None:
                name = label_list[0] if label_list else args.title
                series_list = [Series(name=name, values=list(args.values), color=args.color)]
            elif args.file:
                with open(args.file, "r", encoding="utf-8") as fh:
                    series_list = parse_series(
                        fh,
                        cols=col_specs,
                        labels=label_list,
                        delimiter=args.delimiter,
                        primary_color=args.color,
                    )
            else:
                if sys.stdin.isatty():
                    parser.error("Provide piped stdin, --file PATH, or --values ...")
                series_list = parse_series(
                    sys.stdin,
                    cols=col_specs,
                    labels=label_list,
                    delimiter=args.delimiter,
                    primary_color=args.color,
                )
        except ValueError as exc:
            print(f"braille_scope: {exc}", file=sys.stderr)
            return 1

        if not any(s.values for s in series_list):
            print("braille_scope: no finite numeric values found.", file=sys.stderr)
            return 1

        print(
            render_multi_series(
                series_list,
                width=args.width,
                height=args.height,
                title=args.title,
                use_color=use_color,
                normalize=args.normalize,
            )
        )
        return 0

    if args.command == "wave":
        if not args.animate:
            print(
                render_wave_frame(
                    args.kind,
                    args.phase,
                    width=args.width,
                    height=args.height,
                    color=args.color,
                    use_color=use_color,
                )
            )
            return 0

        delay = 1.0 / max(1.0, args.fps)
        frame_idx = 0
        try:
            sys.stdout.write("\033[?25l")  # Hide cursor during animation
            while args.frames <= 0 or frame_idx < args.frames:
                phase = args.phase + frame_idx * 0.08
                frame = render_wave_frame(
                    args.kind,
                    phase,
                    width=args.width,
                    height=args.height,
                    color=args.color,
                    use_color=use_color,
                )
                sys.stdout.write("\033[H\033[2J" + frame + "\n")
                sys.stdout.flush()
                frame_idx += 1
                time.sleep(delay)
        except KeyboardInterrupt:
            pass
        finally:
            sys.stdout.write("\033[?25h")  # Always restore cursor
            sys.stdout.flush()
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
