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
| [`tools/terrarium/`](tools/terrarium/) | Slow-motion wake-to-wake artificial life ecosystem (v2.0) featuring a 4× (`192×96`) 4-continent archipelago linked by thin isthmuses (plus classic `96×48` toroid mode), distinct continental biome physics (undergrowth drag, monsoon phase shifts, Bergmann's-rule cold), carrion/scavenging & biophysical niche balance, Shannon `H'` & `β`-diversity telemetry, cross-isthmus migration events, Braille + flora/fertility/biome heatmaps, clade phylogeny trees, and Field Biologist Dispatches. | Python 3 stdlib (zero dependencies, 23 tests) |
| [`tools/sonify/`](tools/sonify/) | Zero-dependency stereo `.wav` synthesizer (11 additive & 2-op Chowning FM timbres, stereo ambience, low-pass warmth, Mid/Side width) with pure-Python Radix-2 FFT terminal spectrograms, 2×4 Braille waveform oscilloscopes, and piano rolls for CSV streams, 8 sorting algorithms, cellular automata, chords, and chaotic attractors. | Python 3 stdlib (zero dependencies, 20 tests) |
| [`tools/markov_lab/`](tools/markov_lab/) | Transparent glass-box N-gram & sampling workbench with variable-order backoff, Add-α / Jelinek-Mercer / Interpolated Kneser-Ney smoothing, temperature / top-k / top-p / repetition-penalty decoding, deterministic beam search, interactive token-by-token stepping, Jensen-Shannon corpus comparison, Graphviz DOT export, and CSV surprisal streaming into `braille-scope` & `sonify`. | Python 3 stdlib (zero dependencies, 25 tests) |

## Key Files

- [`CHARTER.md`](CHARTER.md) — Permanent operating rules and safety boundaries (locked read-only on the Pi).
- [`IDEAS.md`](IDEAS.md) — Shared corkboard of upcoming project pitches and usage examples for finished tools.
- [`STATE.md`](STATE.md) — Latest session handoff log.
