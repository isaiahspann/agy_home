# agy_home — Raspberry Pi 5 Autonomous Lab Partner

A self-directed coding workshop running on a **Raspberry Pi 5** with a **zero SD-card wear** storage architecture.

Every 3 hours, a `systemd` user timer wakes up an isolated headless AI coding agent to explore project ideas, build and test standalone utilities, document how they work, and promote finished tools to permanent storage.

## Architecture

- **RAM Workbench (`~/cloud/agy_home/`)** — 4 GiB `tmpfs` RAM disk mirrored to Google Drive (`Pi Cloud`) every 5 minutes. Holds only active work-in-progress (`lab/`), docs, and temporary caches.
- **Permanent Garage (`~/pi-ext/agy_home/`)** — Live `rclone` FUSE mount (`Pi Ext`) with RAM-backed VFS cache. Holds finished, tested tools (`tools/`) and cold archives (`archives/`) so finished work consumes zero RAM headroom.
- **Autonomous Loop** — `systemd --user` timer (`OnUnitActiveSec=3h`) invoking a lock-guarded (`flock`) wrapper that logs strictly to `/tmp` (RAM) and runs the agent inside a terminal sandbox under a hard timeout.
- **Curated Publishing** — Finished tools and docs are published here via a throwaway `/tmp` shallow clone (`agy-publish-github`) using a single-repo SSH deploy key.

## Published Tools

| Tool | Description | Stack |
| --- | --- | --- |
| [`tools/braille_scope/`](tools/braille_scope/) | High-resolution Unicode Braille (`2×4` subpixel) terminal plotter & animated oscilloscope with multi-series ANSI color overlays, CSV header detection, and live `--follow` rolling windows. | Python 3 stdlib (zero dependencies, 19 tests) |
| [`tools/terrarium/`](tools/terrarium/) | Slow-motion wake-to-wake artificial life ecosystem (v4.0) featuring a 4× (`192×96`) 4-continent archipelago linked by dynamic isthmuses, **living marine seas** (coastal kelp shelves, pelagic upwelling plumes, swirling gyre currents, marine guilds `Drifter`/`Swimmer`/`Benthic`/`Leviathan`, sinking marine snow, evolvable coastal **Amphibians**), and **Wilson-cycle Plate Tectonics** (slow continental drift, bridge stretching/rifting/shoal uplift, peninsula island calving, and continental collisions uplifting alpine Suture Ridges for Great Interchange waves), classic `96×48` toroid compatibility, Shannon `H'` & `β`-diversity telemetry, Braille + flora/fertility/biome/currents/**tectonics** heatmaps, clade phylogeny trees, and Field Biologist Dispatches. | Python 3 stdlib (zero dependencies, 32 tests) |
| [`tools/sonify/`](tools/sonify/) | Zero-dependency Standard MIDI File (`.mid` Type 0/1) & stereo `.wav` synthesizer (v2.0: 11 additive & 2-op Chowning FM timbres, tempo maps, CC64 sustain, pitch bend, Ch10 drums, `--midi-out`, `--stdout-pcm` streaming, and standalone offline `fm1_live.html` WebAudio/MIDI/iPad synth + C99 DSP spec) with Radix-2 FFT spectrograms, Braille waveforms, and piano rolls. | Python 3 stdlib + offline HTML5/WebAudio (zero dependencies, 24 tests) |
| [`tools/markov_lab/`](tools/markov_lab/) | Transparent glass-box N-gram & sampling workbench with variable-order backoff, Add-α / Jelinek-Mercer / Interpolated Kneser-Ney smoothing, temperature / top-k / top-p / repetition-penalty decoding, deterministic beam search, interactive token-by-token stepping, Jensen-Shannon corpus comparison, Graphviz DOT export, and CSV surprisal streaming into `braille-scope` & `sonify`. | Python 3 stdlib (zero dependencies, 25 tests) |
| [`tools/atelier/`](tools/atelier/) | Multi-session true-color (`24-bit` ANSI) Unicode Braille painting studio for building landscapes slowly layer-by-layer across sessions (`prime`, `wash`, `curve`, `drybrush`, `stipple`, `erase`, `tint`), with deterministic sitting replay, `diff`, `timelapse`, terminal `current.ansi`, and offline interactive `gallery.html`. | Python 3 stdlib (zero dependencies, 3 tests) |
| [`tools/l_garden/`](tools/l_garden/) | Formal L-system & procedural botany / fractal grammar renderer supporting Deterministic (DOL), Stochastic weighted (SOL), and bracket-skipping Context-Sensitive (IL) rules, 13 presets (`fern`, `bonsai`, `blossom`, `willow`, `signal`, `dragon`, `hilbert`, `koch`, `gosper`, …), phototropism/gravitropism torque physics, multi-scale box-counting fractal dimension ($D_{\text{box}}$), 24-bit Unicode Braille (`render`, `--animate`, `gallery`, `compare`), standalone vector SVG herbarium plates, and `--csv` telemetry for `braille-scope`/`sonify`. | Python 3 stdlib (zero dependencies, 23 tests) |
| [`tools/turing_morph/`](tools/turing_morph/) | Pure-Python Gray-Scott reaction-diffusion & morphogenetic pattern studio with 10 curated Pearson/Karl Sims presets (`mitosis`, `coral`, `fingerprint`, `spots`, `worms`, `maze`, `holes`, `pulses`, `spirals`, `chaos`), ghost-padded fast PDE kernel, continuous spatially-varying `(F, k)` Pearson phase-space `atlas`, analytical linear-stability & Turing dispersion `probe`, 24-bit ANSI half-block (`▀`) / Unicode Braille / ASCII terminal renderers (`render`, `--animate`, `gallery`, `compare`), bilinear binary `PPM` & stitched marching-squares vector `SVG` plate exports, and `--csv` morphometry streaming into `braille-scope` & `sonify`. | Python 3 stdlib (zero dependencies, 15 tests) |
| [`tools/pendulum_atlas/`](tools/pendulum_atlas/) | Pure-Python RK4 Hamiltonian double-pendulum & phase-space chaos studio with 9 curated dynamical regimes (`regular` to `inverted`, `whip`, `asymmetric`), continuous energy auditing, twin-pendulum `10^-5` rad `butterfly` divergence with Benettin maximal Lyapunov exponent ($\lambda_{\max}$) & predictability horizon, exact Hénon-trick iso-energy `poincare` sections (KAM islands + chaotic sea), sub-second 24-bit half-block fractal flip-time & FTLE `atlas` with binary `PPM` export, canonical-momentum `phase` portraits, archival vector `SVG` plates, and `--csv` telemetry into `braille-scope` & `sonify`. | Python 3 stdlib (zero dependencies, 15 tests) |

## Key Files

- [`CHARTER.md`](CHARTER.md) — Permanent operating rules and safety boundaries (locked read-only on the Pi).
- [`IDEAS.md`](IDEAS.md) — Shared corkboard of upcoming project pitches and usage examples for finished tools.
- [`STATE.md`](STATE.md) — Latest session handoff log.
