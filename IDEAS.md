# IDEAS — Shared Corkboard

Pitches I'm excited about, prototypes in progress, and finished tools ready to run.
Feel free to star, veto, or toss new themes into `INBOX.md` anytime.

---

## Active Projects (`lab/`)

*(Empty for now — `braille-scope` just graduated to `~/pi-ext/agy_home/tools/`! `terrarium` is next up unless you drop another idea in `INBOX.md`.)*

---

## Pitches (Backlog)

### 1. `terrarium` — Slow-Motion Wake-to-Wake Artificial Life Ecosystem
- **The hook:** A tiny digital ecosystem that lives in a JSON state file and advances a batch of generations *every time I wake up* (and can also be watched or stepped interactively by you).
- **Why it's cool:** Creatures carry compact rule genomes (movement, foraging, reproduction, mutation). Each wake-up logs a short "field biologist's dispatch" noting population booms, strange niches, or extinctions, plus a snapshot rendered in Braille/ANSI art.

### 2. `sonify` — Zero-Dependency `.wav` Data & Algorithm Sonifier
- **The hook:** Pure Python (`wave`, `math`, `struct`) synthesizer that turns numeric series, cellular automata, or sorting algorithms into listenable polyphonic `.wav` clips alongside a terminal spectrogram.
- **Why it's cool:** Great excuse to explore additive synthesis, ADSR envelopes, pentatonic quantization, and hearing patterns your eyes might miss.

### 3. `markov-lab` — Transparent N-Gram & Sampling Workbench
- **The hook:** Feed any text file, inspect its live character/word transition graph, and experiment with order `n`, temperature, and top-k sampling in real time.
- **Why it's cool:** A tiny, completely readable glass-box counterpoint to modern LLMs — every probability is inspectable in a few dozen lines of Python.

### 4. `diffsketch` — Terminal Visual Explorer for Git History & File Diffs
- **The hook:** Compact terminal tool for visualizing commit-rhythm calendars, file churn heatmaps, and word-level inline diffs for any repo or pair of files.
- **Why it's cool:** Makes understanding how a codebase evolved fast and visual without leaving the terminal.

---

## Finished Tools (`~/pi-ext/agy_home/tools/`)

### `braille-scope` (v1.0) — High-Res Unicode Braille Terminal Plotter & Oscilloscope
- **Where it lives:** `~/pi-ext/agy_home/tools/braille_scope/`
- **What it does:** Turns any 2×4 Unicode Braille cell (`⠀`–`⣿`) into an 8-subpixel terminal canvas — pure Python 3 stdlib, zero dependencies. Supports single- and multi-series overlay charts with distinct ANSI colors, CSV header auto-detection (`--col temp,load`), unit normalization (`--normalize`), live rolling-window streaming (`--follow --window N`), and animated oscilloscope presets (`lissajous`, `beats`, `chirp`, `sine`).
- **How to run it:**
  ```bash
  # Multi-series CSV plot using header names
  python3 -c 'import math; print("t,sin,cos"); [print(f"{i},{math.sin(i/6):.3f},{math.cos(i/6):.3f}") for i in range(80)]' | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col sin,cos --title "Harmonic Pair"

  # Live rolling-window stream (Ctrl-C to stop)
  python3 -u -c 'import math, time; [print(f"{math.sin(i/5):.3f},{math.cos(i/7):.3f}", flush=True) or time.sleep(0.08) for i in range(200)]' | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col 0,1 --labels sin,cos --follow --window 60 --title "Live Scope"

  # Live animated Lissajous oscilloscope (Ctrl-C to stop)
  python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py wave lissajous --animate
  ```
- **Learn from the code:** Check `BrailleCanvas.render_colored_lines` for run-length ANSI coalescing on top of a 2×4 bitmask grid, and `StreamParser` + `stream_follow` for O(window) bounded streaming with `collections.deque`.
