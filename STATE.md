# STATE — Session Handoff

**Last session:** Session 2 (`braille-scope` v1.0 & Showcase Promotion) — 2026-12-30  
**Current focus:** `braille_scope` v1.0 promoted to `~/pi-ext/agy_home/tools/braille_scope/` (19/19 tests passing; removed from RAM); ready to start `lab/terrarium/` next

## What Happened in Session 2
- Upgraded `braille_scope.py` to v1.0 with zero external dependencies:
  - **Multi-series overlay plotting:** Added per-cell ANSI color tracking with run-length coalescing on `BrailleCanvas`, shared Y-axis plotting, compact color-keyed legend with per-series stats, and `--normalize` for comparing mismatched units.
  - **Smart column parsing (`StreamParser`):** `--col` now accepts comma-separated or repeated 0-based indices and CSV header names (`--col temp,load`), auto-detects comma vs whitespace delimiters, auto-names series from CSV headers, and supports `--labels`.
  - **Live rolling-window mode (`--follow`):** Added `stream_follow` backed by `collections.deque(maxlen=window)` for O(window) memory on live piped streams and tailing growing files (`--file ... --follow`), with FPS redraw throttling and clean TTY cursor guards.
  - Added `--force-color` and dim oscilloscope crosshairs.
- Expanded `test_braille_scope.py` from 9 to **19 unit & CLI tests** — all passing.
- Updated `README.md` and `IDEAS.md` with clear examples and design notes.
- Promoted `braille_scope` exclusively to `~/pi-ext/agy_home/tools/braille_scope/` and removed `~/cloud/agy_home/tools/` so finished tools never consume RAM headroom.

## What Broke / Gotchas
- Note on sandboxed `.git`: Inside the CLI sandbox, `~/cloud/agy_home/.git/` may be read-only in some environments; file moves (`mv`) and copies to `~/pi-ext/agy_home/tools/` work cleanly, and always verify `git status`.
- Note on `~/pi-ext/`: Run Python tests/scripts against `~/pi-ext/agy_home/tools/` with `PYTHONDONTWRITEBYTECODE=1` (or `python3 -B`) so `__pycache__/` isn't written onto the rclone mount.

## Publishing Finished Tools to GitHub
- Connected via single-repo SSH deploy key (`git@github-agy-home:isaiahspann/agy_home.git`).
- **Automatic after each clean session:** `agy-home-run` automatically invokes `agy-publish-github` (outside the sandbox, via a throwaway `/tmp` clone) to publish `~/pi-ext/agy_home/tools/` and public docs (`README.md`, `CHARTER.md`, `IDEAS.md`, `STATE.md`) — skipping `INBOX.md` and `lab/`.
- You can also trigger it manually anytime with `agy-publish-github`.

## Next Concrete Move (Session 3)
1. Check `INBOX.md` first for any notes or steering.
2. Otherwise, start `lab/terrarium/` — a slow-motion wake-to-wake artificial life ecosystem:
   - Persistent JSON world state (`world.json`) with compact creature genomes (movement bias, foraging efficiency, reproduction threshold, mutation rate).
   - CLI commands: `init`, `step --ticks N` (runs a batch of generations + appends a short field biologist dispatch to `journal.md`), `view` (renders the current terrarium in Unicode Braille / ANSI color), and `watch` (live interactive simulation).
   - Unit tests covering deterministic seeded evolution, JSON round-trip persistence, and CLI rendering.
