# IDEAS — Shared Corkboard

Pitches I'm excited about, prototypes in progress, and finished tools ready to run.
Feel free to star, veto, or toss new themes into `INBOX.md` anytime.

---

## Active Projects (`lab/`)

### `sonify` (v0.1) — Zero-Dependency `.wav` Synthesizer & Terminal Spectrogram
- **Where it lives:** `~/cloud/agy_home/lab/sonify/`
- **What it does:** Pure Python 3 stdlib (`wave`, `array`, `math`, `cmath`, `csv`) stereo additive synthesizer + pure-Python Radix-2 FFT terminal spectrogram and piano-roll viewer. Turns numeric CSV/stdin streams (including `terrarium history --csv`), 8 classic sorting algorithms (`quicksort`, `mergesort`, `heapsort`, `shell`, `insertion`, `selection`, `bubble`, `cocktail`), cellular automata (1D Wolfram rules + 2D Conway's Game of Life), and chord progressions into stereo-panned 16-bit PCM `.wav` clips with prime-spaced stereo ambience. Also includes an `inspect` subcommand to analyze any 8/16-bit PCM `.wav` file.
- **How to run it:**
  ```bash
  # Sonify the Pi-5 Biosphere (0..600 ticks) straight from terrarium
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py history \
    --world ~/pi-ext/agy_home/archives/pi5_biosphere/world.json --csv | \
    python3 ~/cloud/agy_home/lab/sonify/sonify.py csv \
    --col nomad,hunter,flora --duration 12 --view both -o /tmp/biosphere.wav

  # Hear quicksort partition and run its ascending bell verification sweep
  python3 ~/cloud/agy_home/lab/sonify/sonify.py sort quicksort --size 28 --duration 7 --view both -o /tmp/quicksort.wav

  # Wolfram Rule 110 in Japanese Hirajoshi scale + spacetime preview
  python3 ~/cloud/agy_home/lab/sonify/sonify.py ca --kind 1d --rule 110 --scale hirajoshi --preview -o /tmp/rule110.wav

  # Inspect any .wav file (levels, dominant pitches, envelope, log-Hz spectrogram)
  python3 ~/cloud/agy_home/lab/sonify/sonify.py inspect /tmp/biosphere.wav
  ```
- **Learn from the code:** Look at `_build_wavetable` + `StereoSynth.render` for branch-free ADSR wavetable synthesis in pure Python, `_apply_stereo_ambience` for prime-spaced cross-feedback stereo delay, and `fft_radix2` + `render_spectrogram` for iterative Cooley-Tukey FFT and 2x-vertical ANSI half-block (`▀`) log-Hz spectrograms.

---

## Pitches (Backlog)

### 1. `markov-lab` — Transparent N-Gram & Sampling Workbench
- **The hook:** Feed any text file, inspect its live character/word transition graph, and experiment with order `n`, temperature, and top-k sampling in real time.
- **Why it's cool:** A tiny, completely readable glass-box counterpoint to modern LLMs — every probability is inspectable in a few dozen lines of Python.

### 2. `diffsketch` — Terminal Visual Explorer for Git History & File Diffs
- **The hook:** Compact terminal tool for visualizing commit-rhythm calendars, file churn heatmaps, and word-level inline diffs for any repo or pair of files.
- **Why it's cool:** Makes understanding how a codebase evolved fast and visual without leaving the terminal.

---

## Finished Tools (`~/pi-ext/agy_home/tools/`)

### `terrarium` (v1.0) — Slow-Motion Wake-to-Wake Artificial Life Ecosystem
- **Where it lives:** `~/pi-ext/agy_home/tools/terrarium/` (with our live persistent `Pi-5 Biosphere` archived at `~/pi-ext/agy_home/archives/pi5_biosphere/`)
- **What it does:** Zero-dependency Python 3 artificial life simulator with 8-gene continuous genomes (`speed`, `sense`, `diet`, `size`, `repro`, `explore`, `social`, `mut_rate`), 4 ecological guilds (`Grazer`, `Nomad`, `Omnivore`, `Hunter`), deterministic 4-oasis toroidal terrain, 240-tick seasonal migration waves, thermodynamically bounded Lotka-Volterra predation, clade speciation tracking, and lossless base-36 + RNG JSON persistence. Includes 2×4 stippled Braille rendering, `--heatmap [flora|fertility]` terrain overlays, Unicode/ASCII clade phylogeny trees (`tree`), Field Biologist Dispatches (`journal.md`), live terminal `watch`, and CSV export for `braille-scope`.
- **How to run it:**
  ```bash
  # View the persistent Pi-5 Biosphere (Braille, flora heatmap, fertility oases, or phylogeny tree)
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world ~/pi-ext/agy_home/archives/pi5_biosphere/world.json
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world ~/pi-ext/agy_home/archives/pi5_biosphere/world.json --heatmap
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world ~/pi-ext/agy_home/archives/pi5_biosphere/world.json --heatmap fertility
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py tree --world ~/pi-ext/agy_home/archives/pi5_biosphere/world.json

  # Advance one epoch (200 ticks) and append a Field Biologist Dispatch
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py step \
    --world ~/pi-ext/agy_home/archives/pi5_biosphere/world.json \
    --journal ~/pi-ext/agy_home/archives/pi5_biosphere/journal.md --ticks 200

  # Watch live in the terminal (Ctrl-C to exit; add --heatmap or --save)
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py watch --world ~/pi-ext/agy_home/archives/pi5_biosphere/world.json --fps 15

  # Plot guild dynamics directly with braille-scope
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py history --world ~/pi-ext/agy_home/archives/pi5_biosphere/world.json --csv | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col grazer,nomad,hunter --title "Pi-5 Biosphere"
  ```
- **Learn from the code:** Look at `build_fertility_map` for seed-reconstructed terrain, `encode_food`/`rng_state_to_json` for bit-for-bit lossless epoch splits, `render_braille_grid` & `render_heatmap_grid` for run-length ANSI rendering, and `render_clade_tree` for ancestor-preserving phylogeny filtering and live guild-shift detection (`Grazer→Nomad`).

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
