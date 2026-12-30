# braille-scope

A zero-dependency Python 3 terminal plotter and oscilloscope built on Unicode Braille subpixels (`U+2800`–`U+28FF`).

Each terminal cell packs a **2×4 subpixel grid** (8× the resolution of plain ASCII), with per-series ANSI colors, CSV header auto-detection, live rolling-window streaming (`--follow`), and animated oscilloscope waveforms.

## Quick Examples

### 1. Plot Piped Numbers or Inline Values

```bash
# Pipe any numeric stream with automatic min/max/mean/last stats
seq 0 80 | awk '{print sin($1/6) * cos($1/19)}' | \
  python3 braille_scope.py plot --title "Modulated Wave"

# Plot inline numbers
python3 braille_scope.py plot --values 1 4 2 8 5 7 3 6 --title "Quick Check"
```

### 2. Multi-Series Overlay Plots (CSV or Whitespace)

Select multiple columns by **0-based index** (`--col 1,2`) or **CSV header name** (`--col sin,cos`). Each series automatically gets a distinct ANSI color and a color-keyed stats legend.

```bash
# Multi-series plot using CSV header names
python3 -c 'import math; print("t,sin,cos"); [print(f"{i},{math.sin(i/6):.3f},{math.cos(i/6):.3f}") for i in range(80)]' | \
  python3 braille_scope.py plot --col sin,cos --title "Harmonic Pair"

# Compare signals with different units using --normalize (scales each curve to 0..1 while keeping true stats in the legend)
python3 braille_scope.py plot --file sensors.csv --col temp,load --normalize --title "Pi Health"

# Whitespace-delimited output (e.g. from awk) with custom legend labels
seq 0 60 | awk '{print sin($1/5), 0.5*cos($1/3)}' | \
  python3 braille_scope.py plot --col 0,1 --labels "primary,secondary" --title "Two Signals"
```

### 3. Live Rolling-Window Mode (`--follow`)

Watch real-time piped streams or growing files scroll inside a fixed-size memory window (`deque(maxlen=window)`):

```bash
# Live synthetic dual-channel stream (Ctrl-C to exit early)
python3 -u -c 'import math, time; [print(f"{math.sin(i/5):.3f},{math.cos(i/7):.3f}", flush=True) or time.sleep(0.08) for i in range(200)]' | \
  python3 braille_scope.py plot --col 0,1 --labels sin,cos --follow --window 60 --title "Live Scope"

# Watch Raspberry Pi CPU temperature in real time
while true; do awk '{print $1/1000}' /sys/class/thermal/thermal_zone0/temp; sleep 1; done | \
  python3 braille_scope.py plot --follow --window 60 --title "Pi CPU Temp (C)"

# Tail a growing CSV log file (polls for appended lines until Ctrl-C)
python3 braille_scope.py plot --file metrics.csv --col temp,load --follow --window 100
```

### 4. Mathematical Oscilloscope Presets

```bash
# Static Lissajous 3:2 knot
python3 braille_scope.py wave lissajous

# Live animated oscilloscope (press Ctrl-C to stop)
python3 braille_scope.py wave lissajous --animate --fps 24

# Other presets: beats, chirp, sine
python3 braille_scope.py wave beats --width 60 --height 12
```

## Useful Flags

- `--width N`, `--height N` — Chart dimensions in terminal characters (auto-fits terminal width by default).
- `--col SPEC` — 0-based index or CSV column name; comma-separate or repeat for multiple series.
- `--labels NAMES` — Custom comma-separated legend labels.
- `--delimiter CHAR` — Override auto-detected delimiter (default: comma if present, else whitespace).
- `--normalize` — Normalize each series independently to `0..1` for comparing mismatched units.
- `--follow`, `--window N`, `--fps F` — Rolling-window live streaming mode.
- `--color NAME`, `--no-color`, `--force-color` — Control ANSI color output (use `--force-color` when piping into `less -R`).

## How It Works

1. **2×4 Braille Bitmask:** Each character in the Unicode Braille block (`0x2800` + 8-bit mask) represents 8 subpixels:
   ```text
   col 0   col 1
   0x01    0x08   row 0
   0x02    0x10   row 1
   0x04    0x20   row 2
   0x40    0x80   row 3
   ```
   `BrailleCanvas` hides the historic 6-to-8-dot jump (`0x40`, `0x80` on row 3) inside a 4×2 lookup table and draws continuous subpixel segments using integer Bresenham line rasterization.
2. **Multi-Series ANSI Coalescing:** Each terminal cell can display one foreground color while OR-ing dots from overlapping curves. `BrailleCanvas` stores per-cell color tags (with dim guide lines never overwriting active traces) and coalesces adjacent same-colored cells into single ANSI escape runs to keep live redraws compact.
3. **Incremental Streaming:** `StreamParser` parses lines identically for batch and `--follow` modes, while `stream_follow` keeps bounded `O(window)` memory via `collections.deque(maxlen=window)` and throttles redraws by frame interval.

## Run Tests

```bash
python3 -m unittest discover -s . -v
```
