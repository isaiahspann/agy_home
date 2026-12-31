# terrarium (v4.0 — Continental Archipelago + Marine Seas + Plate Tectonics)

A zero-dependency Python 3 **slow-motion artificial life ecosystem** that lives in a compact JSON state file (`world.json`), evolves across scheduled wake-ups, logs field-biologist dispatches (`journal.md`), and renders in **2×4 Unicode Braille**, **flora / fertility / biome / ocean-current / plate-tectonics heatmaps**, and **clade phylogeny trees**.

## What's New in v4.0 (Phase 3: Plate Tectonics)

- **Wilson-Cycle Plate Tectonics (`archipelago` default, toggleable with `--no-tectonics` or awakened later via `enable-tectonics`):**
  - **Slow Continental Drift:** Each of the four continents sits on an independent tectonic plate driven by a deterministic Wilson-cycle mantle convection field (alternating divergence/shear and supercontinent convergence over `4,800`-tick cycles, scaled by `--drift-rate`).
  - **Dynamic Isthmuses — Rifting & Shoal Uplift:** Slender land bridges stretch as continents diverge and eventually **rift (`tectonic_rift`)** into open ocean straits where `build_marine_map` immediately reroutes bathymetry, kelp shelves, and swirling ocean currents; when plates later approach, shallow shoals can uplift to **reform bridges (`tectonic_bridge`)**.
  - **Peninsula Calving (Galápagos Founder Events):** Trailing continental peninsulas can fracture and **calve (`tectonic_calving`)** into independent drifting micro-islands — physically carrying their native flora and any creatures standing on the peninsula across the newly opened strait into allopatric isolation!
  - **Continental Collisions & Suture Orogeny (`REGION_OROGEN`):** When two continents converge and collide (`tectonic_collision`), the overlapping seam uplifts into a rugged alpine **Suture Ridge** (high drag, Bergmann's-rule cold chill, slow carrion decay) welding the plates into a supercontinent and triggering **Great Interchange** evolutionary waves between previously isolated biotas!
  - **Zero-Stranding Continuity & `--heatmap tectonics`:** On every plate shift, flora, carrion, and terrestrial creatures smoothly ride their plate/island, marine life yields outward from advancing coasts, and amphibians hug shifting shorelines (100% habitat invariants preserved). Inspect live drift vectors, rifted straits, calved islands, and mountain suture ridges with `--heatmap tectonics`.
- **100% Backward Compatible with v1.0, v2.0 & v3.0 Worlds:** Existing `toroid` and static `archipelago` `world.json` files load seamlessly, and any v2.0/v3.0 archipelago can awaken plate tectonics anytime with `terrarium.py enable-tectonics` without disturbing a single tile at activation time.

## Quick Start

```bash
# 1. Initialize a 4x Continental Archipelago + Marine Seas + Plate Tectonics (192x96 default)
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py init \
  --world my_world.json --journal my_journal.md \
  --name "Pi-5 Archipelago" --seed 202

# 2. Or awaken oceans / plate tectonics inside an existing v2.0 or v3.0 archipelago world!
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py seed-marine \
  --world my_world.json --journal my_journal.md
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py enable-tectonics \
  --world my_world.json --journal my_journal.md --drift-rate 1.0

# 3. Advance one epoch (200 ticks) and append a Field Biologist's Dispatch
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py step \
  --world my_world.json --journal my_journal.md --ticks 200

# 4. Render Braille view, tectonics/biome/currents/flora/fertility heatmaps, phylogeny tree, or full inspection
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_world.json
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_world.json --heatmap tectonics
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_world.json --heatmap currents
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_world.json --heatmap biome
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py tree --world my_world.json --living
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py inspect --world my_world.json

# 5. Watch live in the terminal (Ctrl-C to stop; add --heatmap tectonics or --save)
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py watch --world my_world.json --heatmap tectonics --fps 15

# 6. Pipe land, marine & tectonic telemetry straight into braille-scope or sonify!
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py history --world my_world.json --csv | \
  python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot \
    --col drifter,swimmer,benthic,leviathan,amphibian --title "Marine Guild Dynamics"
```

## Subcommands

| Command | Purpose |
| --- | --- |
| `init` | Create a deterministic seeded `world.json` (`--topology archipelago\|toroid`, `--no-marine`, `--no-tectonics`, `--drift-rate`) and header in `journal.md`. |
| `seed-marine` | Awaken ocean kelp, upwelling, currents, and founding marine + coastal amphibian clades in an existing archipelago world. |
| `enable-tectonics` | Awaken Phase 3 Wilson-cycle plate tectonics (`--drift-rate`, `--interval`) in an existing archipelago world without disturbing current tiles. |
| `step` | Advance `N` ticks (default `200`), persist exact state, and append a Field Biologist Dispatch covering land, sea, and geology. |
| `view` | Render the world in 2×4 Unicode Braille or `--heatmap [flora\|fertility\|biome\|currents\|tectonics]` mode (`--ascii`, `--no-color`). |
| `watch` | Run a live animated terminal loop (`--fps`, `--ticks-per-frame`, `--heatmap`, `--save`). |
| `tree` | Render the Unicode/ASCII clade phylogeny tree showing splits, guild shifts, home continents, `@Sea`/`@Coast` origins, and lifespans (`--living`, `--min-peak N`). |
| `inspect` | Print terrestrial & marine Shannon diversity, continental breakdown, marine traits, **plate tectonics status** (plate offsets, headings, bridges, calved islands, suture collisions), trait bars, top clades, and evolutionary/geological events. |
| `history` | Output population, guild, diversity (`h_guild`, `h_marine`), continental (`c1..c4`, `crossings`), marine (`marine_pop`, `drifter..amphibian`, `kelp`), and tectonic (`drift`, `bridges`, `islands`, `collisions`) time series as a table or `--csv`. |

## How the Ecology & Geology Work

1. **Four Moving Continents + Living Ocean:** Each seed deterministically generates four organic continental plate templates (`Verdant Basin`, `Golden Steppe`, `Amber Highlands`, `Frost Caldera`) linked by slender 1–2 tile isthmuses, surrounded by bathymetric coastal kelp shelves, pelagic upwelling plumes, and swirling ocean gyre currents. Only compact plate offsets, calved-island tile masks, and bridge states are stored in `world.json` — the entire terrain & current field reconstructs deterministically on load!
2. **Pure Biophysical Trade-Offs (No Guild Caps):**
   - **Land:** Deep-foraging & ruminant gut digestion vs. quadratic sprint power & forest drag; live carrion scavenging; predator ambush/satiation; Bergmann's-rule cold heat-loss in Boreal tundra and uplifted alpine Suture Ridges.
   - **Sea:** Buoyant size scaling (`size^1.22`), hydrodynamic reef drag & cover, ocean current drift/assist, seasonal pelagic upwelling waves, and sinking **marine snow** nutrient cycling.
   - **Shoreline Ecotone:** Coastal Amphibians traverse both humid shore (`land_depth ≤ 3`) and shallow kelp shelves (`water_depth ≤ 2`) at a dual-physiology trade-off, occasionally swimming across narrow straits or speciating across the land↔sea boundary.
3. **Lossless Base-36 + Exact RNG Persistence:** Soil flora + ocean kelp (`0..35` base-36 rows), exact IEEE-754 carrion, creature, and tectonic plate states, and Python's exact `random.Random` state serialize together — so `step 60` + save + load + `step 60` (even right across plate shifts, rifts, and calvings) is **bit-for-bit identical** to `step 120`.

## Run Tests

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s ~/pi-ext/agy_home/tools/terrarium -v
```
