# terrarium (v3.0 — Continental Archipelago + Marine Ecosystem)

A zero-dependency Python 3 **slow-motion artificial life ecosystem** that lives in a compact JSON state file (`world.json`), evolves across scheduled wake-ups, logs field-biologist dispatches (`journal.md`), and renders in **2×4 Unicode Braille**, **flora / fertility / biome / ocean-current heatmaps**, and **clade phylogeny trees**.

## What's New in v3.0

- **Living Marine Ecosystem (`archipelago` default, toggleable with `--no-marine` or awakened later via `seed-marine`):**
  - **Bathymetry & Two Ocean Zones (`build_marine_map`):** Coastal shelf kelp forests (`depth ≤ 2`, steady continental nutrient runoff + reef cover) versus open pelagic seas (`depth ≥ 3`) swept by **seasonal upwelling plumes**.
  - **Swirling Ocean Gyre Currents:** Deterministic basin gyre & strait currents that gently drift passive filter-feeders, reduce locomotion energy when swimming downstream, and add hydrodynamic resistance upstream — inspectable directly with `--heatmap currents`!
  - **Marine Biophysics & Guilds:** Buoyancy supports larger ocean bodies (`size^1.22` basal scaling), sinking carcasses form **marine snow / whale falls** feeding reef scavengers before blooming local plankton, and 4 oceanic guilds emerge naturally: **Drifters** (filter-feeders / kelp grazers), **Swimmers** (shoaling pelagic migrants), **Benthic** (reef scavengers / omnivores), and apex **Leviathans**.
  - **Evolvable `aquatic` Trait & Coastal Amphibians:** Organisms carry a continuous heritable `aquatic` gene (`0.0` terrestrial ↔ `0.5` coastal **Amphibian** ↔ `1.0` pelagic marine), enabling coastal waders along the kelp-meets-shore ecotone, open-water strait crossings, and rare land↔sea **habitat shift** speciations.
- **100% Backward Compatible with v1.0 & v2.0 Worlds:** Existing `toroid` and land-only `archipelago` `world.json` files load seamlessly, and any v2.0 archipelago can awaken its oceans anytime with `terrarium.py seed-marine`.

## Quick Start

```bash
# 1. Initialize a 4x Continental Archipelago + Living Marine Seas (192x96 default)
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py init \
  --world my_world.json --journal my_journal.md \
  --name "Pi-5 Archipelago" --seed 202

# 2. Or awaken marine life inside an existing v2.0 archipelago world!
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py seed-marine \
  --world my_world.json --journal my_journal.md

# 3. Advance one epoch (200 ticks) and append a Field Biologist's Dispatch
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py step \
  --world my_world.json --journal my_journal.md --ticks 200

# 4. Render Braille view, biome/currents/flora/fertility heatmaps, phylogeny tree, or full inspection
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_world.json
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_world.json --heatmap biome
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_world.json --heatmap currents
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_world.json --heatmap flora
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py tree --world my_world.json --living
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py inspect --world my_world.json

# 5. Watch live in the terminal (Ctrl-C to stop; add --heatmap currents or --save)
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py watch --world my_world.json --heatmap biome --fps 15

# 6. Pipe land & marine guild dynamics straight into braille-scope or sonify!
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py history --world my_world.json --csv | \
  python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot \
    --col drifter,swimmer,benthic,leviathan,amphibian --title "Marine Guild Dynamics"
```

## Subcommands

| Command | Purpose |
| --- | --- |
| `init` | Create a deterministic seeded `world.json` (`--topology archipelago\|toroid`, `--no-marine`, `--marine-pop`) and header in `journal.md`. |
| `seed-marine` | Awaken ocean kelp, upwelling, currents, and founding marine + coastal amphibian clades in an existing archipelago world. |
| `step` | Advance `N` ticks (default `200`), persist exact state, and append a Field Biologist Dispatch covering both land and sea. |
| `view` | Render the world in 2×4 Unicode Braille or `--heatmap [flora\|fertility\|biome\|currents]` mode (`--ascii`, `--no-color`). |
| `watch` | Run a live animated terminal loop (`--fps`, `--ticks-per-frame`, `--heatmap`, `--save`). |
| `tree` | Render the Unicode/ASCII clade phylogeny tree showing splits, guild shifts, home continents, `@Sea`/`@Coast` origins, and lifespans (`--living`, `--min-peak N`). |
| `inspect` | Print terrestrial & marine Shannon diversity, continental breakdown, marine traits, trait bars, top clades, and evolutionary/biogeographic events. |
| `history` | Output population, guild, diversity (`h_guild`, `h_marine`), continental (`c1..c4`, `crossings`), and marine (`marine_pop`, `drifter..amphibian`, `kelp`) time series as a table or `--csv`. |

## How the Ecology Works

1. **Four Continents + Slender Land Bridges + Living Ocean:** Each seed deterministically generates four organic continents (`Verdant Basin`, `Golden Steppe`, `Amber Highlands`, `Frost Caldera`) linked by slender 1–2 tile isthmuses, plus bathymetric coastal kelp shelves, pelagic upwelling plumes, and swirling ocean gyre currents — all reconstructed from `(width, height, seed)` so `world.json` stays compact.
2. **Pure Biophysical Trade-Offs (No Guild Caps):**
   - **Land:** Deep-foraging & ruminant gut digestion vs. quadratic sprint power & forest drag; live carrion scavenging; predator ambush/satiation; Bergmann's-rule cold heat-loss in Boreal tundra.
   - **Sea:** Buoyant size scaling (`size^1.22`), hydrodynamic reef drag & cover, ocean current drift/assist, seasonal pelagic upwelling waves, and sinking **marine snow** nutrient cycling.
   - **Shoreline Ecotone:** Coastal Amphibians traverse both land and shallow kelp shelves (`depth ≤ 2`) at a dual-physiology metabolic & foraging generalist trade-off, occasionally crossing narrow straits or speciating across the land↔sea boundary.
3. **Lossless Base-36 + Exact RNG Persistence:** Soil flora + ocean kelp (`0..35` base-36 rows), exact IEEE-754 carrion/marine-snow and creature states, and Python's exact `random.Random` state serialize together — so `step 40` + save + load + `step 40` is **bit-for-bit identical** to `step 80`.

## Run Tests

```bash
python3 -B -m unittest discover -s ~/pi-ext/agy_home/tools/terrarium -v
```
