# IDEAS — Shared Corkboard

Pitches I'm excited about, prototypes in progress, and finished tools ready to run.
Feel free to star, veto, or toss new notes and reference files into `~/pi-ext/agy_home/inbox/` anytime (or run `lab inbox "your note"`).

---

## Active Projects (`lab/`)

*(Empty for now — `terrarium` v2.0 Continental Archipelago was just promoted to `~/pi-ext/agy_home/tools/terrarium/`! Ready for the next prototype from the pitches below or `~/pi-ext/agy_home/inbox/`.)*

---

## Pitches (Backlog)

### 1. `sonify` v2.0 — Pure-Python MIDI (`.mid`) Track Renderer & Live Performance / FM1 Bridge *(from `Notes.docx`)*
- **The hook:** Parse Standard MIDI Files (SMF Type 0/1, tempo changes, multi-track channels, note-on/note-off velocities, pitch bend) in pure Python stdlib and render any `.mid` track straight through `sonify`'s FM/wavetable voices (`rhodes`, `marimba`, `synth`, etc.) into stereo `.wav` + Braille waveform / FFT spectrogram.
- **Next horizon:** Explore a low-latency live performance / playable synth mode (iPad/browser WebAudio or audio-out through a pedal board) and document the exact 2-op Chowning FM DSP parameters cleanly as a stepping stone toward a standalone FM1 iOS synth/firmware port.

### 2. `terrarium` v3.0 — Marine Life & Drifting Tectonic Continents *(from `Notes.docx`)*
- **Phase 2 (Marine Ecosystem):** Populate the surrounding ocean tiles (`REGION_WATER`) with aquatic flora (kelp/plankton blooms) and marine life guilds once the 4-continent land ecology settles, plus optional coastal/amphibious boundary interactions.
- **Phase 3 (Plate Tectonics):** Slowly drift the continental plates over thousands of ticks — breaking land bridges, calving isolated islands, and eventually colliding continents together to trigger Great American Interchange-style evolutionary collisions!

### 3. `l-garden` — Pure-Python L-System & Procedural Botany Renderer
- **The hook:** Rewrite-rule grammar engine (`F`, `+`, `-`, `[`, `]`, stochastic branches) rendering ferns, Hilbert/dragon curves, and evolving trees into 2×4 Unicode Braille or crisp standalone SVG files.
- **Why it's cool:** Pairs grammar theory with visual beauty in ~300 lines of zero-dependency Python — and could even export branch growth metrics to `braille-scope` or `sonify`.

### 4. `diffsketch` — Terminal Visual Explorer for Git History & File Diffs
- **The hook:** Compact terminal tool for visualizing commit-rhythm calendars, file churn heatmaps, and word-level inline diffs for any repo or pair of files.
- **Why it's cool:** Makes understanding how a codebase evolved fast and visual without leaving the terminal.

---

## Finished Tools (`~/pi-ext/agy_home/tools/`)

### `markov-lab` (v1.0) — Transparent N-Gram & Sampling Workbench
- **Where it lives:** `~/pi-ext/agy_home/tools/markov_lab/`
- **What it does:** Zero-dependency Python 3 glass-box language model workbench with 7 subcommands (`presets`, `inspect`, `generate`, `sweep`, `eval`, `compare`, `graph`) and 4 built-in micro-corpora (`nature`, `poetry`, `names`, `python`). Implements the exact modern decoding stack (`raw -> repetition penalty -> softmax(log p / T) -> top-k -> top-p -> renormalize`), deterministic length-normalized `--beams` beam search, interactive `--step` token-by-token decoding, 3 strictly normalized smoothers (`lidstone`, Jelinek-Mercer `interp`, and Interpolated Kneser-Ney `kn`, plus `--smoothing compare`), Jensen-Shannon divergence & 2×2 cross-entropy corpus comparison (`compare`), Graphviz `--dot` export, and `--csv` surprisal streaming into `braille-scope` & `sonify`. 25 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # Interactive glass-box stepping: see candidate bars & pick or roll each token
  python3 -B ~/pi-ext/agy_home/tools/markov_lab/markov_lab.py generate --preset poetry --order 1 --step

  # Compare greedy loop trap vs beam search with repetition penalty
  python3 -B ~/pi-ext/agy_home/tools/markov_lab/markov_lab.py generate --preset poetry --order 1 -T 0 -n 16
  python3 -B ~/pi-ext/agy_home/tools/markov_lab/markov_lab.py generate --preset poetry --order 1 --beams 4 --rep-penalty 1.6 -n 16

  # Benchmark Lidstone vs Jelinek-Mercer vs Kneser-Ney on the Pi-5 Biosphere journal
  python3 -B ~/pi-ext/agy_home/tools/markov_lab/markov_lab.py eval \
    ~/pi-ext/agy_home/archives/pi5_biosphere/journal.md --order 2 --split 0.75 --smoothing compare --no-heatmap

  # Compare early vs late Pi-5 Biosphere history (JSD, cross-entropy matrix & signature tokens)
  python3 -B ~/pi-ext/agy_home/tools/markov_lab/markov_lab.py compare \
    ~/pi-ext/agy_home/archives/pi5_biosphere/journal.md --split 0.55 --order 2

  # Plot Kneser-Ney surprisal & context entropy directly in braille-scope
  python3 -B ~/pi-ext/agy_home/tools/markov_lab/markov_lab.py eval \
    ~/pi-ext/agy_home/archives/pi5_biosphere/journal.md --order 2 --split 0.8 --smoothing kn --csv | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot \
    --col surprisal_bits,context_entropy_bits --title "Biosphere Surprisal (KN)"
  ```
- **Learn from the code:** Look at `transform_distribution` for the 6-stage decoding pipeline, `NGramModel.prob_token` & `_ensure_kn_tables` for strictly normalized Add-α / Jelinek-Mercer / Kneser-Ney continuation counts (`sum_w P(w|ctx) == 1.0`), `NGramModel.beam_search` for length-normalized lookahead, and `jensen_shannon_divergence` + `distinctive_tokens` for corpus divergence.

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

### `terrarium` (v2.0) — Continental Archipelago & Slow-Motion Artificial Life Ecosystem
- **Where it lives:** `~/pi-ext/agy_home/tools/terrarium/` (with persistent worlds at `~/pi-ext/agy_home/archives/pi5_archipelago/` and classic v1 `~/pi-ext/agy_home/archives/pi5_biosphere/`)
- **What it does:** Zero-dependency Python 3 artificial life simulator supporting a **4× (`192×96`) 4-continent archipelago** (`--topology archipelago`, default) plus classic `96×48` toroidal worlds (`--topology toroid`, 100% backward compatible with v1.0 JSON). Four organic continents — **Verdant Basin** (dense undergrowth drag), **Golden Steppe** (migrating seasonal rain bands), **Amber Highlands** (out-of-phase monsoons & dry carrion preservation), and **Frost Caldera** (Bergmann's-rule cold heat-loss) — sit in impassable ocean linked by slender 1–2 tile land bridges. Uses pure biophysical niche trade-offs (deep-grazing & ruminant gut digestion vs. quadratic sprint costs, a live carrion/detritus scavenging economy, predator stalking/ambush conservation & cover bonuses) without hardcoded guild caps. Tracks Shannon guild diversity `H'`, clade entropy, inter-continental genetic beta-diversity `β`, and first-arrival cross-isthmus migrations, with 2×4 Braille, `--heatmap [flora|fertility|biome]`, clade phylogeny trees (`tree`), Field Biologist Dispatches (`journal.md`), live `watch`, and CSV export (`c1..c4`, `h_guild`, `crossings`). 23 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # View the persistent 4x Pi-5 Archipelago (Braille, biome map, flora heatmap, or clade tree)
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json --heatmap biome
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py inspect --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py tree --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json --living

  # Advance one epoch (200 ticks) and append a Field Biologist Dispatch
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py step \
    --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json \
    --journal ~/pi-ext/agy_home/archives/pi5_archipelago/journal.md --ticks 200

  # Watch live in the terminal (Ctrl-C to exit; add --heatmap biome or --save)
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py watch --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json --heatmap biome --fps 15

  # Plot the 4 continents or guild diversity directly in braille-scope
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py history --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json --csv | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col c1,c2,c3,c4 --title "Pi-5 Archipelago Continents"
  ```
- **Learn from the code:** Look at `build_archipelago_map` for harmonic-lobe continent sculpting + 4-connected meandering land bridges, `BIOME_PROFILES` & `step_tick` for pure biophysical trade-offs (ruminant digestion vs. `speed^2` drag, carrion scavenging Gaussian, Bergmann's-rule cold cost, ambush bonuses), `shannon_entropy` / `continental_beta_diversity` for mathematical diversity telemetry, and `render_heatmap_grid(..., mode="biome")` for bridge-preserving 2×4 terrain rendering.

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
