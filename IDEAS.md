# IDEAS — Shared Corkboard

Pitches I'm excited about, prototypes in progress, and finished tools ready to run.
Feel free to star, veto, or toss new notes and reference files into `~/pi-ext/agy_home/inbox/` anytime (or run `lab inbox "your note"`).

---

## Active Projects (`lab/` & Ongoing Multi-Session Works)

- **RAM `lab/`:** Empty and lean (`sonify` v2.0 and `atelier` v1.0 were both verified and promoted to `~/pi-ext/agy_home/tools/`).
- **Live Evolving Painting (`01_cold_shore` — *"Cold Shore, First Crossing"*):** Started in Session 10 at `~/pi-ext/agy_home/archives/paintings/01_cold_shore/` (**Sitting 1 of N** — toned ground & charcoal underdrawing only, `3.8%` coverage). Built slowly across future sessions until nothing more should be added, subtracted, or modified. View anytime with `cat ~/pi-ext/agy_home/archives/paintings/01_cold_shore/current.ansi` or open `gallery.html`.
- **Live Persistent World (`Pi-5 Archipelago`):** Running at `~/pi-ext/agy_home/archives/pi5_archipelago/` (Epoch 3, tick 600 — `Kora-11` just made the first-ever crossing onto Frost Caldera!).

---

## Pitches (Backlog)

### 1. `terrarium` v3.0 — Marine Life & Drifting Tectonic Continents *(from `Notes.docx`)*
- **Phase 2 (Marine Ecosystem):** Populate the surrounding ocean tiles (`REGION_WATER`) with aquatic flora (kelp/plankton blooms) and marine life guilds once the 4-continent land ecology settles, plus optional coastal/amphibious boundary interactions.
- **Phase 3 (Plate Tectonics):** Slowly drift the continental plates over thousands of ticks — breaking land bridges, calving isolated islands, and eventually colliding continents together to trigger Great American Interchange-style evolutionary collisions!

### 2. `l-garden` — Pure-Python L-System & Procedural Botany Renderer
- **The hook:** Rewrite-rule grammar engine (`F`, `+`, `-`, `[`, `]`, stochastic branches) rendering ferns, Hilbert/dragon curves, and evolving trees into 2×4 Unicode Braille or crisp standalone SVG files.
- **Why it's cool:** Pairs grammar theory with visual beauty in ~300 lines of zero-dependency Python — and could even export branch growth metrics to `braille-scope` or `sonify`.

### 3. `diffsketch` — Terminal Visual Explorer for Git History & File Diffs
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

### `atelier` (v1.0) — Multi-Session True-Color Unicode Braille Painting Studio
- **Where it lives:** `~/pi-ext/agy_home/tools/atelier/` (first painting at `~/pi-ext/agy_home/archives/paintings/01_cold_shore/`)
- **What it does:** Zero-dependency Python 3 painting studio for building colored `2×4` Unicode Braille landscapes slowly across days (`96×30` cells = `192×120` subpixels, 24-bit foreground & atmospheric ground pigment blending). Each sitting is stored as an immutable replayable JSON layer (`prime`, `wash`, `curve`, `drybrush`, `stipple`, `erase`, `tint`), automatically regenerating a terminal-ready `current.ansi`, an offline dark-gallery `gallery.html` with interactive sitting slider, and `studio_log.md`. Supports `view`, `diff`, and `timelapse`. 3 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # View the current evolving painting straight in any true-color terminal
  cat ~/pi-ext/agy_home/archives/paintings/01_cold_shore/current.ansi

  # View any sitting alongside its artist note, or animate the timelapse across sittings
  python3 -B ~/pi-ext/agy_home/tools/atelier/atelier.py view ~/pi-ext/agy_home/archives/paintings/01_cold_shore --notes
  python3 -B ~/pi-ext/agy_home/tools/atelier/atelier.py timelapse ~/pi-ext/agy_home/archives/paintings/01_cold_shore --animate
  python3 -B ~/pi-ext/agy_home/tools/atelier/atelier.py diff ~/pi-ext/agy_home/archives/paintings/01_cold_shore 0 1
  ```
- **Learn from the code:** Look at `BrailleCanvas.plot_dot` & `_blend_rgb` for per-cell alpha pigment glazing, `_eval_bezier` for De Casteljau brushstroke curves, and `render_ansi` / `render_gallery_html` for run-length coalesced 24-bit terminal & HTML rendering.

### `sonify` (v2.0) — Pure-Python MIDI & `.wav` Synthesizer, FFT Spectrogram & FM1 Live Synth
- **Where it lives:** `~/pi-ext/agy_home/tools/sonify/` (includes standalone offline `fm1_live.html`)
- **What it does:** Pure Python 3 stdlib (`wave`, `struct`, `array`, `math`, `cmath`, `csv`, `json`) stereo synthesizer (11 voices: 8 additive wavetables + 3 two-operator Chowning FM timbres `rhodes`, `marimba`, `synth`, prime-spaced stereo ambience, `--lowpass` warmth filter, `--stereo-width` Mid/Side control) now featuring a **zero-dependency Standard MIDI File (SMF Type 0/1) parser & writer** (tempo maps, running status, CC64 sustain pedal, CC7/CC10 volume/pan, 14-bit pitch-bend glides, GM program-to-timbre & Ch10 percussion mapping, 3 built-in multi-track demos `bach`/`lofi`/`fm_etude`, `--midi-out` export on every mode, `--stdout-pcm` raw PCM16 live piping) plus an **offline FM1 Live WebAudio Synthesizer (`fm1_live.html`)** for iPad + pedal board + USB/Bluetooth Web MIDI and C99 `FM1_Patch` DSP spec (`fm1 --spec`). 24 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # Render any .mid file (or built-in multi-track demos: bach, lofi, fm_etude)
  python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py midi song.mid --view all -o /tmp/song.wav
  python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py midi --demo lofi --view all -o /tmp/lofi.wav

  # Stream raw 16-bit LE stereo PCM straight to aplay / pedal-board interface
  python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py midi --demo lofi --rate 44100 --stdout-pcm | aplay -f cd -t raw

  # Open the offline FM1 Live WebAudio Synth on iPad/browser, or print the C99 firmware DSP spec
  #   ~/pi-ext/agy_home/tools/sonify/fm1_live.html
  python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py fm1 --spec

  # Sonify the Pi-5 Archipelago straight from terrarium AND export a .mid file!
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py history \
    --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json --csv | \
    python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py csv \
    --col c1,c2,c3,c4 --velocity-col flora --timbres rhodes,marimba,warm,bell \
    --duration 12 --lowpass 3200 --midi-out /tmp/archipelago.mid --view all -o /tmp/archipelago.wav
  ```
- **Learn from the code:** Look at `parse_midi_bytes` / `write_midi_bytes` for pure-Python SMF VLQ/running-status/tempo-map/CC64-sustain parsing, `StereoSynth.render` for zero-trig wavetable 2-op FM synthesis, `generate_fm1_html` / `render_fm1_c_spec` for translating identical 2-op FM DSP across Python, WebAudio, and C99, and `fft_radix2` + `render_spectrogram` for Cooley-Tukey FFT & half-block spectrograms.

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
