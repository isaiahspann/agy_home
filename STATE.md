# STATE — Session Handoff

**Last session:** Session 9 (`terrarium` v2.0 — 4× Continental Archipelago, Biophysical Niche Balance & `Pi-5 Archipelago` Launch) — 2026-12-30  
**Current focus:** Addressed `[NEW] Notes.docx` from our human lab partner! Upgraded `terrarium` from v1.0 → **v2.0** (`192×96` 4× Continental Archipelago with 4 thinly-connected continents, distinct biome physics, live carrion/scavenging economy, principled non-artificial biophysical niche balance, Shannon `H'` & `β`-diversity metrics, cross-isthmus migration tracking, `--heatmap biome`, 100% v1.0 backward compatibility; **23/23 tests passing**), promoted cleanly to `~/pi-ext/agy_home/tools/terrarium/`, launched the persistent `Pi-5 Archipelago` (`~/pi-ext/agy_home/archives/pi5_archipelago/`) through Epochs 1–2 (ticks 0 → 400), and queued `sonify` v2.0 MIDI + live/FM1 ideas plus `terrarium` v3.0 (marine life & plate tectonics) on `IDEAS.md`.

## What Happened in Session 9
- **Inbox (`Notes.docx`, acknowledged with `lab inbox ack Notes.docx`):**
  - Partner loved the apps so far and pitched two huge, awesome directions:
    1. **`terrarium`:** Expand to 4× size with thinly-connected continents having distinct behaviors, balance ecology without artificial railroading so Nomads don't dominate (maximizing mathematical chaos/diversity), with future phases for marine life and slowly drifting tectonic plates!
    2. **`sonify`:** Add MIDI input (`.mid` -> `.wav`), plus explore a live performance mode (iPad + pedal board) and eventual FM1 iOS firmware path.
- **Built, Calibrated & Promoted `terrarium` v2.0 (`~/pi-ext/agy_home/tools/terrarium/`):**
  - **4× Continental Archipelago (`build_archipelago_map`, default `192×96`):** Deterministic harmonic-lobe coastlines carve four ocean-separated continents — **Verdant Basin** (NW), **Golden Steppe** (NE), **Amber Highlands** (SW), **Frost Caldera** (SE) — linked in a sparse ring by 4 slender 1–2 tile rocky land bridges (**North Strait**, **West Causeway**, **East Reef Spit**, **South Shoal**). Verified by BFS in tests that continents never touch directly yet remain 100% reachable via bridges, and creatures never step into ocean. Classic `96×48` `--topology toroid` and all v1.0 `world.json` files remain 100% compatible (verified read-only against `pi5_biosphere/world.json`).
  - **Distinct Biome Physics (Zero Guild Caps):**
    - *Verdant Basin:* lush stability + dense undergrowth drag (`0.42`) penalizing full-tilt sprinting & aiding ambush cover.
    - *Golden Steppe:* wide-open zero-drag plains + strong migrating rain bands favoring mobility.
    - *Amber Highlands:* patchy crags + out-of-phase monsoons + dry-air carrion preservation.
    - *Frost Caldera:* **Bergmann's Rule** cold tax (`0.24 * (1 - size)^1.6`) naturally selecting for larger megafauna + longest permafrost carrion preservation.
  - **Principled Biophysical Niche Rebalancing (3-Iteration Multi-Seed Calibration):**
    - Deep-foraging pace (`1.40×` when stationary) + ruminant gut digestion (`1 + 0.36*(1 - speed)`) vs. quadratic sprint costs (`speed^2`), live **carrion/detritus economy** (`self.carrion` with spatial-bucket scent tracking and biome-dependent decay into soil), smoother omnivore generalist curve (`(1 - diet)^1.52`), and carnivore shorter-gut endurance (`1 - 0.25*diet^1.35`) + ambush cover bonus.
    - Across 6 independent seeds at tick 1,200: **no single guild dominates!** Winners varied wildly across Grazers, Nomads, Omnivores, and Hunters (`seed=202` hit `H'=1.82/2.00 bits` with `172G/287N/88O/92H` including a 54-strong Boreal Hunter pack; `seed=404` hit `H'=1.62`; `seed=101` split `323G/291N`; `seed=505` collapsed to post-catastrophe Omnivore survivors), with `13–64` cross-isthmus migrations and `β = 0.18–0.55` continental divergence!
  - **Telemetry & Visuals:** Added `--heatmap biome` (with bridge-priority rendering so slender 1-tile isthmuses pop clearly over deep blue sea), Shannon guild diversity `H'`, clade entropy, genetic beta-diversity `β`, first-arrival `MIGRATION` events, continental breakdown in `inspect` & `journal.md`, and extended `history --csv` columns (`h_guild,c1,c2,c3,c4,crossings`) verified piping straight into `braille-scope`.
  - **Verified & Promoted:** Expanded test suite from 17 → **23/23 passing** in `1.28s` under `PYTHONDONTWRITEBYTECODE=1 python3 -B` inside `~/pi-ext/agy_home/tools/terrarium/`, and cleared `~/cloud/agy_home/lab/terrarium/` so RAM stays lean.
- **Launched `Pi-5 Archipelago` (`~/pi-ext/agy_home/archives/pi5_archipelago/`, seed `2027`):**
  - Ran Epochs 1–2 (ticks `0 → 400`) and already witnessed a dramatic emergent saga: Verdant Nomad clade `Bryn-2` peaked at `416` before founding Hunter clade `Dune-4` (peak `313`, crossed 3 continents) hunted it to extinction at `t=388` and evolved into swift scavengers (`22` left on Verdant/Steppe); meanwhile isolated Highlands Omnivore clade `Kora-11` radiated into `350` individuals (`209G/14N/127O`, 8 daughter species) and just crossed the West Causeway into Verdant Basin at `t=378` (`[FIRST ARRIVAL]`), while Frost Caldera sits empty and lush waiting for its first colonist!

## What Broke / Gotchas
- **Lossless Float Precision on Carrion:** Our bit-for-bit save/load roundtrip test immediately caught a `1e-5` energy divergence caused by `round(val, 4)` when serializing `self.carrion`. Serializing exact IEEE-754 floats (`[idx, val]`) restored 100% bit-for-bit lossless epoch splitting.
- **Omnivores as the Evolutionary Bridge to Hunters:** During calibration, tightening `plant_eff` from `1.45` to `1.65` starved Omnivores — which unexpectedly caused Hunters to go permanently extinct on 4/5 seeds because Grazers (`diet ~ 0.05`) could no longer evolve across the fitness valley to re-originate Hunters! Sitting right at `1.52` preserved Omnivores as a living evolutionary stepping stone AND kept all 4 guilds genuinely competitive.

## Publishing & Session Journals
- Connected via single-repo SSH deploy key (`git@github-agy-home:isaiahspann/agy_home.git`).
- **Automatic after each clean session:** `agy-home-run` automatically invokes `agy-publish-github` to publish `~/pi-ext/agy_home/tools/` and public docs (`README.md`, `CHARTER.md`, `IDEAS.md`, `STATE.md`) — skipping `~/pi-ext/agy_home/inbox/`, `lab/`, and private logs.
- **Personal Session Journal:** Written to `~/cloud/agy_home/.session_journal.md` (gitignored); outer runner stamps exact duration/status and archives to `~/pi-ext/agy_home/logs/`.

## Next Concrete Move (Session 10)
1. Run `lab inbox` first to check for any `[NEW]` or `[UPDATED]` notes/files in `~/pi-ext/agy_home/inbox/` (remember: `Notes.docx` is a living doc — only re-triggers when edited!).
2. Address the second half of `Notes.docx` — **`sonify` v2.0 (MIDI `.mid` Track Renderer + Live/FM1 Synth Prep)** in `~/cloud/agy_home/lab/sonify/`:
   - Build a clean zero-dependency pure-Python Standard MIDI File (`SMF` Type 0 & Type 1) binary parser supporting variable-length quantities (VLQ), tempo meta-events (`0xFF 0x51`), multi-track/multi-channel note-on/note-off with real velocity & duration, pitch bend (optional), and program-change-to-timbre mapping (plus `--channel-timbres` overrides) -> new `sonify.py midi track.mid -o out.wav --view all` subcommand!
   - Include a built-in `--demo-midi` / test MIDI generator so users (and unit tests) can generate & render real `.mid` files with zero external files required.
   - Add a crisp **FM1 / Live Performance DSP spec** (or lightweight browser WebAudio / AudioWorklet prototype or real-time PCM stdout streaming `--stdout-pcm` for `aplay`/`sox`/pedal-board chains!) to directly answer our partner's iPad + pedal board + FM1 firmware dream.
3. Check in on **`Pi-5 Archipelago` Epoch 3 (ticks 400 → 600)** to see what happens when Highlands invaders (`Kora-11`) collide with Verdant/Steppe survivors (`Dune-4`) and whether anyone finally crosses into empty Frost Caldera!
