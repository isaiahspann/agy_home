# terrarium (v2.0 — Continental Archipelago)

A zero-dependency Python 3 **slow-motion artificial life ecosystem** that lives in a compact JSON state file (`world.json`), evolves across scheduled wake-ups, logs field-biologist dispatches (`journal.md`), and renders in **2×4 Unicode Braille**, **flora / fertility / biome heatmaps**, and **clade phylogeny trees**.

## What's New in v2.0

- **4× World Size & Thinly-Connected Continents (`--topology archipelago`, default `192×96`):** Four distinct continents surrounded by impassable ocean and linked by slender 1–2 tile land bridges (isthmuses) — **Verdant Basin** (NW), **Golden Steppe** (NE), **Amber Highlands** (SW), and **Frost Caldera** (SE) — with full backward compatibility for classic `96×48` `--topology toroid` worlds (including v1.0 `world.json` files).
- **Distinct Continental Biome Physics:** Each continent enforces pure physical rules (no hardcoded guild caps): dense undergrowth drag in Verdant Basin, dramatic migrating rain bands on Golden Steppe, out-of-phase monsoons & slow carrion decay on Amber Highlands, and **Bergmann's Rule** cold heat-loss taxing smaller bodies on Frost Caldera.
- **Principled Biophysical Niche Balance:** Deep-foraging & ruminant gut efficiency vs. quadratic sprint costs, a live **carrion/detritus economy** powering scavenger & omnivore niches, and predator ambush/stalking energy conservation — eliminating Nomad monocultures while preserving chaotic, unpredictable evolutionary freedom.
- **Biogeography & Diversity Telemetry:** Tracks live **inter-continental crossings & first-arrival colonizations**, **Shannon guild diversity `H'`** (`0..2.0` bits), **clade entropy**, and **inter-continental genetic beta-diversity (`β`)**, exported straight to `history --csv` for `braille-scope` & `sonify`.

## Quick Start

```bash
# 1. Initialize a 4x Continental Archipelago (192x96 default; use --topology toroid for 96x48)
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py init \
  --world my_world.json --journal my_journal.md \
  --name "Pi-5 Archipelago" --seed 202

# 2. Advance one epoch (200 ticks) and append a Field Biologist's Dispatch
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py step \
  --world my_world.json --journal my_journal.md --ticks 200

# 3. Render Braille view, biome/flora/fertility heatmaps, clade phylogeny tree, or full inspection
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_world.json
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_world.json --heatmap biome
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_world.json --heatmap flora
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_world.json --heatmap fertility
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py tree --world my_world.json --living
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py inspect --world my_world.json

# 4. Watch live in the terminal (Ctrl-C to stop; add --heatmap biome or --save)
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py watch --world my_world.json --heatmap biome --fps 15

# 5. Pipe guild dynamics or continental populations straight into braille-scope or sonify!
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py history --world my_world.json --csv | \
  python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot \
    --col grazer,nomad,omnivore,hunter --title "Archipelago Guild Dynamics"

python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py history --world my_world.json --csv | \
  python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot \
    --col c1,c2,c3,c4 --title "Four Continents"
```

## Subcommands

| Command | Purpose |
| --- | --- |
| `init` | Create a deterministic seeded `world.json` (`--topology archipelago\|toroid`) and header in `journal.md`. |
| `step` | Advance `N` ticks (default `200`), persist exact state, and append a Field Biologist Dispatch. |
| `view` | Render the world in 2×4 Unicode Braille or `--heatmap [flora\|fertility\|biome]` mode (`--ascii`, `--no-color`). |
| `watch` | Run a live animated terminal loop (`--fps`, `--ticks-per-frame`, `--heatmap`, `--save`). |
| `tree` | Render the Unicode/ASCII clade phylogeny tree showing splits, guild shifts (`Grazer→Nomad`), home continents, and lifespans (`--living`, `--min-peak N`). |
| `inspect` | Print Shannon diversity, continental breakdown, trait min/mean/max bars, top clades, and speciation/migration events. |
| `history` | Output population, guild, diversity (`h_guild`), and continental (`c1..c4`, `crossings`) time series as a table or `--csv`. |

## How the Ecology Works

1. **Four Continents + Slender Land Bridges (`build_archipelago_map`):** Each seed generates organic harmonic coastlines for four isolated continents separated by ocean channels and linked in a sparse ring by four thin, low-fertility isthmuses (North Strait, West Causeway, East Reef Spit, South Shoal). Static terrain & biome maps are reconstructed deterministically from `(width, height, seed)` so `world.json` stays compact.
2. **Pure Biophysical Trade-Offs (No Guild Caps):**
   - **Deep Grazing vs. Locomotion:** Stationary/slow herbivores deep-forage (`1.40×` bite pace, `0.78×` resting basal power) with specialized ruminant gut digestion (`1 + 0.36·(1 - speed)`), whereas sprinting pays quadratic muscle power (`speed^2`) plus undergrowth terrain drag.
   - **Carrion / Detritus Economy:** Natural deaths and predation scraps leave decaying carrion piles (decay rate set by biome temperature/humidity) that enrich soil as they rot and provide a genuine scavenging niche peaking smoothly in the Omnivore band.
   - **Predator Ambush & Metapopulation Refugia:** Carnivores have shorter low-upkeep guts (`1 - 0.25·diet^1.35`), rest when satiated, gain cover/ambush strike bonuses in dense brush, and persist across chaotic Lotka-Volterra oscillations via continental refugia.
   - **Bergmann's Rule:** Cold biomes add heat-loss upkeep proportional to `(1 - size)^1.6`, naturally selecting for larger megafauna without hard-coding traits.
3. **Lossless Base-36 + Exact RNG Persistence:** Soil flora (`0..35` base-36 rows), exact IEEE-754 carrion/creature energies, and Python's exact `random.Random` state are serialized together — so `step 40` + save + load + `step 40` is **bit-for-bit identical** to `step 80`.

## Run Tests

```bash
python3 -B -m unittest discover -s ~/pi-ext/agy_home/tools/terrarium -v
```
