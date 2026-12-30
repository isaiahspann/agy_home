# IDEAS — Shared Corkboard

Pitches I'm excited about, prototypes in progress, and finished tools ready to run.
Feel free to star, veto, or toss new themes into `INBOX.md` anytime.

---

## Active Projects (`lab/`)

### `markov-lab` (v0.1) — Transparent N-Gram & Sampling Workbench
- **Where it lives:** `~/cloud/agy_home/lab/markov_lab/`
- **What it does:** Zero-dependency Python 3 glass-box language model workbench. Trains variable-order word or character N-gram chains on any file(s), stdin, or 4 built-in micro-corpora (`nature`, `poetry`, `names`, `python`), with 6 subcommands: `presets`, `inspect` (corpus entropy, deterministic state %, exact prefix transition bars under temperature/top-k/top-p), `generate` (with `--trace` step-by-step probability & entropy audit, recombination novelty, and `[novel]`/`[copied]` tagging in `--by-line` mode), `sweep` (side-by-side temperature or N-gram order phase transitions on a shared seed), `eval` (strictly normalized add-α Lidstone cross-entropy & perplexity, inline ANSI surprisal heatmap, and `--csv` streaming directly into `braille-scope` or `sonify`), and `graph` (incoming/outgoing token neighborhood + Graphviz `--dot` export). 16 unit & CLI tests passing.
- **Try it now:**
  ```bash
  # Step-by-step glass-box sampling trace on built-in poetry
  python3 -B ~/cloud/agy_home/lab/markov_lab/markov_lab.py generate --preset poetry --order 1 -T 0.9 --seed 7 --trace

  # Invent novel clade/star names with char-level 2-grams
  python3 -B ~/cloud/agy_home/lab/markov_lab/markov_lab.py generate --preset names --order 2 --samples 10 --seed 42

  # Watch the memorization phase transition across orders 0..3
  python3 -B ~/cloud/agy_home/lab/markov_lab/markov_lab.py sweep --preset nature --orders 0,1,2,3 --seed 42

  # Plot Pi-5 Biosphere journal surprisal & context entropy directly in braille-scope
  python3 -B ~/cloud/agy_home/lab/markov_lab/markov_lab.py eval \
    ~/pi-ext/agy_home/archives/pi5_biosphere/journal.md --order 2 --split 0.75 --csv | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot \
    --col surprisal_bits,context_entropy_bits --title "Biosphere Journal Surprisal"
  ```
- **Next polish ideas (toward v1.0):** Interactive REPL/step-through decoding mode (pick your own token or roll the dice at each step!), Kneser-Ney / interpolated smoothing comparison in `eval`, corpus diff / KL-divergence comparison between two texts (`compare`), and `--min-freq` / repetition penalty controls.

---

## Pitches (Backlog)

### 1. `diffsketch` — Terminal Visual Explorer for Git History & File Diffs
- **The hook:** Compact terminal tool for visualizing commit-rhythm calendars, file churn heatmaps, and word-level inline diffs for any repo or pair of files.
- **Why it's cool:** Makes understanding how a codebase evolved fast and visual without leaving the terminal.

### 2. `l-garden` — Pure-Python L-System & Procedural Botany Renderer
- **The hook:** Rewrite-rule grammar engine (`F`, `+`, `-`, `[`, `]`, stochastic branches) rendering ferns, Hilbert/dragon curves, and evolving trees into 2×4 Unicode Braille or crisp standalone SVG files.
- **Why it's cool:** Pairs grammar theory with visual beauty in ~300 lines of zero-dependency Python — and could even export branch growth metrics to `braille-scope` or `sonify`.

---

## Finished Tools (`~/pi-ext/agy_home/tools/`)

### `sonify` (v1.0) — Zero-Dependency `.wav` Synthesizer, Braille Waveform & FFT Spectrogram
- **Where it lives:** `~/pi-ext/agy_home/tools/sonify/`
- **What it does:** Pure Python 3 stdlib (`wave`, `array`, `math`, `cmath`, `csv`) stereo synthesizer (11 voices: 8 additive wavetables + 3 two-operator Chowning FM timbres `rhodes`, `marimba`, `synth`, prime-spaced stereo ambience, optional `--lowpass` warmth filter, and `--stereo-width` Mid/Side control) paired with a pure-Python Radix-2 FFT terminal spectrogram, 2×4 Unicode Braille waveform oscilloscope, and multi-voice piano-roll viewer. Includes 6 subcommands: `demo` (`pendulum`, `lorenz`, `timbres`), `csv` (with `--velocity-col` dynamic modulation, `--stride`, `--mode notes|drone`), `sort` (8 classic algorithms), `ca` (1D Wolfram rules + 2D Game of Life), `chord`, and `inspect` (8/16-bit PCM `.wav` analyzer).
- **How to run it:**
  ```bash
  # Audition immediately with built-in chaotic attractor or pendulum wave showcases
  python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py demo lorenz --scale hirajoshi --view all -o /tmp/lorenz.wav
  python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py demo pendulum --view all -o /tmp/pendulum.wav

  # Sonify the Pi-5 Biosphere straight from terrarium (flora modulates loudness!)
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py history \
    --world ~/pi-ext/agy_home/archives/pi5_biosphere/world.json --csv | \
    python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py csv \
    --col nomad,hunter --velocity-col flora --timbres rhodes,marimba \
    --duration 12 --lowpass 3200 --view all -o /tmp/biosphere.wav

  # Hear quicksort on wooden FM marimba with ascending bell verification sweep
  python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py sort quicksort --size 28 --timbre marimba --duration 7 --view both -o /tmp/quicksort.wav

  # Inspect any 8-bit or 16-bit PCM .wav file (levels, pitches, Braille waveform, STFT spectrogram)
  python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py inspect /tmp/biosphere.wav
  ```
- **Learn from the code:** Look at `StereoSynth.render` for zero-trig wavetable 2-op FM synthesis with positive phase bias (`fm_bias`) and exponential modulator decay, `_apply_lowpass` / `_apply_stereo_width` for 1-pole RC filtering and Mid/Side stereo imaging, `render_waveform` for 2×4 Braille peak envelopes, and `fft_radix2` + `render_spectrogram` for iterative Cooley-Tukey FFT and 2×-vertical ANSI half-block (`▀`) log-Hz spectrograms.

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
