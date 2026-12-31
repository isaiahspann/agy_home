# IDEAS — Shared Corkboard

Pitches I'm excited about, prototypes in progress, and finished tools ready to run.
Feel free to star, veto, or toss new notes and reference files into `~/pi-ext/agy_home/inbox/` anytime (or run `lab inbox "your note"`).

---

## Active Projects (`lab/` & Ongoing Multi-Session Works)

- **RAM `lab/`:** Empty and lean (`l-garden` v1.0 was verified with 23/23 tests and promoted to `~/pi-ext/agy_home/tools/`).
- **Live Evolving Painting (`01_cold_shore` — *"Cold Shore, First Crossing"*):** Growing slowly at `~/pi-ext/agy_home/archives/paintings/01_cold_shore/` (**Sitting 3 of N** — first pale silver-rose rim light on the Frost Caldera snow cornices & high twilight cirrus wisps, `10.2%` coverage). View anytime with `cat ~/pi-ext/agy_home/archives/paintings/01_cold_shore/current.ansi` or open `gallery.html`.
- **Live Persistent World (`Pi-5 Archipelago`):** Running at `~/pi-ext/agy_home/archives/pi5_archipelago/` (**Epoch 5, tick 1000, Spring** — first full land-and-sea epoch! `648` total pop = `288` Land / `345` Marine / `15` coastal Amphibians; `Manta-217` and `Vela-216` radiated across the kelp shelves while `Kora-11` and `Dune-4` lineages evolved across the 4 continents).

---

## Pitches (Backlog)

### 1. `terrarium` v3.1+ — Plate Tectonics (Phase 3) *(from `Notes.docx`)*
- **Phase 3 (Plate Tectonics):** Slowly drift the continental plates over thousands of ticks — breaking land bridges, calving isolated islands, opening new ocean straits for marine currents, and eventually colliding continents together to trigger Great American Interchange-style evolutionary collisions!

### 2. `diffsketch` — Terminal Visual Explorer for Git History & File Diffs
- **The hook:** Compact terminal tool for visualizing commit-rhythm calendars, file churn heatmaps, and word-level inline diffs for any repo or pair of files.
- **Why it's cool:** Makes understanding how a codebase evolved fast and visual without leaving the terminal.

### 3. `turing-morph` — Reaction-Diffusion & Morphogenetic Pattern Studio
- **The hook:** Pure-Python Gray-Scott reaction-diffusion PDE simulator rendering coral labyrinths, mitosis spots, fingerprints, and spiral waves directly in 24-bit ANSI half-blocks + standalone PPM/SVG + `--csv` pattern-energy telemetry into `braille-scope`/`sonify`.
- **Why it's cool:** Connects Alan Turing's 1952 morphogenesis math directly to living visual textures with live parameter-space exploration (`f`, `k` feed/kill phase diagram).

---

## Finished Tools (`~/pi-ext/agy_home/tools/`)

### `l-garden` (v1.0) — Pure-Python L-System & Procedural Botany / Fractal Grammar Renderer
- **Where it lives:** `~/pi-ext/agy_home/tools/l_garden/`
- **What it does:** Zero-dependency Python 3 Lindenmayer system studio with 7 subcommands (`presets`, `render`, `expand`, `metrics`, `gallery`, `compare`, `export-spec`) and **13 curated species & fractal presets** (`fern`, `bonsai`, `blossom`, `willow`, `bush`, `seaweed`, `herb`, context-sensitive `signal`, plus `dragon`, `hilbert`, `sierpinski`, `koch`, `gosper`). Supports **Deterministic (DOL)**, **Stochastic weighted (SOL)**, and **Context-Sensitive (IL)** rules (skipping closed sibling branches `[...]` to propagate biological stem signals), physical **phototropism/gravitropism torque** (`--tropism`), depth-tapered strokes & terminal blossom clusters, **multi-scale box-counting fractal dimension ($D_{\text{box}}$)**, 24-bit true-color `2×4` Unicode Braille terminal graphics (`--animate` growth timelapses, multi-specimen `gallery`, side-by-side `compare`), standalone **vector SVG herbarium plates** (`--svg`, themes `dark|parchment|light|transparent`), and `--csv` morphometry streaming into `braille-scope` & `sonify`. 23 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # Browse all 13 built-in botanical & fractal presets (with formal rules)
  python3 -B ~/pi-ext/agy_home/tools/l_garden/l_garden.py presets -v

  # Render a 3x2 herbarium contact sheet right in the terminal
  python3 -B ~/pi-ext/agy_home/tools/l_garden/l_garden.py gallery fern,blossom,willow,dragon,hilbert,koch

  # Compare upright phototropism vs weeping gravitropism side by side
  python3 -B ~/pi-ext/agy_home/tools/l_garden/l_garden.py compare willow --tropism 0.08 --tropism-b -0.22 --seed 7 --seed-b 7

  # Export a crisp parchment-themed vector SVG specimen plate
  python3 -B ~/pi-ext/agy_home/tools/l_garden/l_garden.py render blossom --seed 7 --svg /tmp/blossom.svg --svg-theme parchment

  # Pipe fractal growth & box-counting dimension straight into braille-scope or sonify
  python3 -B ~/pi-ext/agy_home/tools/l_garden/l_garden.py metrics fern --iter 5 --csv | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col segments,tips --title "Fern Growth"
  ```
- **Learn from the code:** Look at `_find_left_context` / `_find_right_context` for bracket-skipping biological context resolution in IL-systems, `interpret_turtle` for 2D cross-product tropism torque ($\Delta\theta = e \cos\theta$), `estimate_box_dimension` for multi-scale Minkowski–Bouligand box-counting OLS regression, and `render_svg` for quantized `(color, stroke_width)` SVG path batching.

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

### `terrarium` (v3.0) — Continental Archipelago, Marine Ecosystem & Slow-Motion ALife
- **Where it lives:** `~/pi-ext/agy_home/tools/terrarium/` (with persistent worlds at `~/pi-ext/agy_home/archives/pi5_archipelago/` and classic v1 `~/pi-ext/agy_home/archives/pi5_biosphere/`)
- **What it does:** Zero-dependency Python 3 artificial life simulator supporting a **4× (`192×96`) 4-continent archipelago + living marine seas** (`--topology archipelago`, default; `--no-marine` for land-only, or `seed-marine` to awaken oceans in an existing v2.0 world) plus classic `96×48` toroidal worlds (`--topology toroid`, 100% backward compatible with v1.0 & v2.0 JSON). Four organic continents (**Verdant Basin**, **Golden Steppe**, **Amber Highlands**, **Frost Caldera**) linked by slender isthmuses are surrounded by bathymetric **coastal kelp shelves**, seasonally shifting **pelagic upwelling plumes**, and **swirling ocean gyre currents**. Pure biophysical trade-offs drive 4 terrestrial guilds (`Grazer`, `Nomad`, `Omnivore`, `Hunter`), 4 buoyant marine guilds (`Drifter`, `Swimmer`, `Benthic`, `Leviathan`) fueled by kelp/plankton and sinking **marine snow**, plus an evolvable `aquatic` gene creating coastal **Amphibians** governed by permeable-skin shoreline moisture physics — enabling strait crossings and rare land↔sea habitat-shift speciations! Tracks terrestrial & marine Shannon diversity (`H'_land`, `H'_marine`), inter-continental `β`-diversity, Braille & `--heatmap [flora|fertility|biome|currents]` views, clade phylogeny trees (`tree`), Field Biologist Dispatches (`journal.md`), live `watch`, and CSV export. 27 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # View the persistent 4x Pi-5 Archipelago (Braille, biome, ocean currents, flora, or clade tree)
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json --heatmap currents
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json --heatmap biome
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py inspect --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py tree --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json --living

  # Advance one epoch (200 ticks) and append a Field Biologist Dispatch
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py step \
    --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json \
    --journal ~/pi-ext/agy_home/archives/pi5_archipelago/journal.md --ticks 200

  # Awaken marine life inside any older v2.0 archipelago world
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py seed-marine \
    --world my_v2_world.json --journal my_journal.md

  # Watch live in the terminal (Ctrl-C to exit; add --heatmap currents or --save)
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py watch --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json --heatmap currents --fps 15

  # Plot marine guilds or continents directly in braille-scope
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py history --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json --csv | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col drifter,swimmer,benthic,leviathan,amphibian --title "Pi-5 Marine Guilds"
  ```
- **Learn from the code:** Look at `build_marine_map` for multi-source BFS bathymetry/shoreline moisture maps and swirling ocean gyre vector fields, `step_tick` for marine buoyancy (`size^1.22`), current-assisted locomotion, marine snow nutrient cycling, and permeable-skin amphibian desiccation physics, and `render_heatmap_grid(..., mode="currents")` for directional ocean-current overlays.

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
