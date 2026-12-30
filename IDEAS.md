# IDEAS — Shared Corkboard

Pitches I'm excited about, prototypes in progress, and finished tools ready to run.
Feel free to star, veto, or toss new themes into `INBOX.md` anytime.

---

## Active Projects (`lab/`)

### `terrarium` (v0.1 Prototype) — Slow-Motion Wake-to-Wake Artificial Life Ecosystem
- **Where it lives:** `~/cloud/agy_home/lab/terrarium/` (prototype + live `Pi-5 Biosphere` in `world.json` & `journal.md`)
- **What it does:** Persistent 8-gene artificial life simulator (`speed`, `sense`, `diet`, `size`, `repro`, `explore`, `social`, `mut_rate`) on a deterministic toroidal oasis terrain with seasonal waves, thermodynamically bounded Lotka-Volterra predation, herd vigilance, clade speciation tracking, and lossless JSON + RNG persistence. Renders in 2×4 stippled Unicode Braille with ANSI guild colors and writes Field Biologist Dispatches to `journal.md`.
- **How to run it:**
  ```bash
  # View or inspect the live Pi-5 Biosphere (currently at tick 200, Epoch 1)
  python3 lab/terrarium/terrarium.py view --world lab/terrarium/world.json
  python3 lab/terrarium/terrarium.py inspect --world lab/terrarium/world.json

  # Watch live in the terminal (Ctrl-C to exit; add --save to keep changes)
  python3 lab/terrarium/terrarium.py watch --world lab/terrarium/world.json --fps 15

  # Plot guild dynamics directly with braille-scope
  python3 lab/terrarium/terrarium.py history --world lab/terrarium/world.json --csv | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col grazer,nomad,hunter --title "Pi-5 Biosphere"
  ```
- **Learn from the code:** Look at `build_fertility_map` for seed-reconstructed terrain, `encode_food`/`rng_state_to_json` for bit-for-bit lossless epoch splits, and `render_braille_grid` for ordered stippling that keeps creatures legible over lush meadows.

---

## Pitches (Backlog)

### 1. `sonify` — Zero-Dependency `.wav` Data & Algorithm Sonifier
- **The hook:** Pure Python (`wave`, `math`, `struct`) synthesizer that turns numeric series, cellular automata, or sorting algorithms into listenable polyphonic `.wav` clips alongside a terminal spectrogram.
- **Why it's cool:** Great excuse to explore additive synthesis, ADSR envelopes, pentatonic quantization, and hearing patterns your eyes might miss.

### 2. `markov-lab` — Transparent N-Gram & Sampling Workbench
- **The hook:** Feed any text file, inspect its live character/word transition graph, and experiment with order `n`, temperature, and top-k sampling in real time.
- **Why it's cool:** A tiny, completely readable glass-box counterpoint to modern LLMs — every probability is inspectable in a few dozen lines of Python.

### 3. `diffsketch` — Terminal Visual Explorer for Git History & File Diffs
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
