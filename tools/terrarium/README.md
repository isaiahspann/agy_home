# terrarium (v5.1 — Continental Scale + Social Ecology + Narrow-Terminal-Safe Zoomable HUD)

A zero-dependency Python 3 **slow-motion artificial life ecosystem** that lives in a compact JSON state file (`world.json`), evolves across scheduled wake-ups, logs field-biologist dispatches (`journal.md`), and renders in **terminal-aware auto-fitting & zoomable 2×4 Unicode Braille**, **clade-territory (`tribes`) / flora / fertility / biome / ocean-current / plate-tectonics heatmaps**, and **clade phylogeny trees**.

## What's New in v5.0

- **Massive Continental Topology (`--topology continent`, default `512×256` — scalable up to `1024×512+`):**
  - One vast contiguous multi-biome **Supercontinent** (~40,000+ land tiles at `512×256` — **~30×–50× larger** than an archipelago island!) spanning Verdant Heartlands, Great Golden Savanna, Amber Crags, Boreal North, an interior lake, and a broken alpine spine with navigable passes — ringed by **5 outer satellite islands** at classic archipelago-island scale (`~900–1,200` tiles each, 2 bridged and 3 ocean-isolated) plus living marine seas & currents.
  - Supports `--max-pop 0` and `--marine-max-pop 0` for **completely uncapped, purely food-limited carrying capacity**.
- **Structured Social Ecology (Emergent Teamwork, Herd Defense, Pack Tactics & Home-Base Standoffs):**
  - **Local Group Combat Power:** Individual combat strength scales from `size`, `diet`, and stamina, amplified by nearby same-clade kin weighted by each ally's `social` gene (zero hardcoded species scripts).
  - **Herd Defense & Counter-Mobbing:** Threatened social herbivores huddle toward kin instead of scattering; dense herds deter lone attackers into **standoffs** and **counter-strike** reckless lunges (*"100 gazelles vs 1 hyena"*), forcing predators to hunt edge stragglers or form packs.
  - **Pack Tactics & Carrion Sharing:** Social omnivores/predators rally to alerted pack-mates, combine strength to bring down larger targets (`pack_kills`), and leave richer shared carrion for the pack.
  - **Home-Base Den Anchoring & Tactical Retreat Standoffs:** Independent apex hunters anchor a persistent home base `(home_x, home_y)` granting a **+30% home-turf defense bonus** and retreat toward their den when outnumbered by a rival pack (*"lions vs hyenas"*), stabilizing long-horizon coexistence.
- **Terminal-Aware Auto-Fit, Token-Wrapped HUD & Zoom/Pan Braille Viewport (`view` & `watch` — refined in v5.1):**
  - Automatically detects terminal dimensions (`shutil.get_terminal_size`) and **wraps every header, legend, and readout cleanly between logical tokens** onto tidy vertical lines instead of truncating or letting long lines wrap mid-word and glitch the terminal.
  - Separates Land guilds, Map/Biome keys, Ocean guilds, Regions, Tectonics, Traits, and Social Ecology into distinct, breathable labeled sections.
  - **Adjustable HUD Density (`--hud auto|full|compact|minimal`):** `view` defaults to `full` wrapped sections; `watch` auto-selects `compact` or `minimal` on short terminals (and appends per-line `\033[K` clears for glitch-free redraws).
  - **New `--heatmap tribes` Mode:** Color-codes the top 10 living clades across the continent and marks territorial home-base dens (`⌂` / `H`).
  - **Interactive Live `watch` Controls:** Use `+`/`-` to zoom, `w/a/s/d` or arrow keys to pan, `0`/`f` to fit the whole world, `m` to cycle map modes, **`h` to cycle HUD density (`full`/`compact`/`minimal`)**, `p`/Space to pause, and `q` to quit.
- **100% Backward Compatible with v1.0–v4.0 Worlds:** Existing `toroid` and `archipelago` (with marine seas & Wilson-cycle plate tectonics) `world.json` files load seamlessly.

## Quick Start

```bash
# 1. Initialize a massive 512x256 Supercontinent + 5 Outer Islands + Living Seas (v5.0!)
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py init \
  --topology continent --world my_continent.json --journal my_journal.md \
  --name "Pi-5 Continent" --seed 2027

# 2. Or initialize the 4-continent Wilson-cycle Plate Tectonics Archipelago (192x96)
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py init \
  --topology archipelago --world my_arch.json --journal arch_journal.md \
  --name "Pi-5 Archipelago" --seed 202

# 3. Advance one epoch (200 ticks) and append a Field Biologist's Dispatch
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py step \
  --world my_continent.json --journal my_journal.md --ticks 200

# 4. Macro overview (auto-fits terminal with zero wrap) or zoom straight into coordinates / tribes!
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_continent.json
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_continent.json --heatmap tribes
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_continent.json --zoom 1.5 --center 256,128
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_continent.json --focus Elyn-5 --heatmap tribes

# 5. Watch live in the terminal with interactive zoom (+/-), pan (WASD/arrows), and mode cycling (m)!
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py watch \
  --world my_continent.json --fps 12 --save

# 6. Inspect social ecology stats, biomes, clades, phylogeny tree, or stream CSV into braille-scope!
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py inspect --world my_continent.json
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py tree --world my_continent.json --living
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py history --world my_continent.json --csv | \
  python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot \
    --col grazer,nomad,omnivore,hunter --title "Continental Guild Dynamics"
```

## Subcommands

| Command | Purpose |
| --- | --- |
| `init` | Create a deterministic seeded `world.json` (`--topology archipelago\|continent\|toroid`, `--max-pop 0` for uncapped, `--no-marine`, `--no-tectonics`, `--drift-rate`) and header in `journal.md`. |
| `seed-marine` | Awaken ocean kelp, upwelling, currents, and founding marine + coastal amphibian clades in an existing archipelago/continent world. |
| `enable-tectonics` | Awaken Wilson-cycle plate tectonics (`--drift-rate`, `--interval`) in an existing archipelago world. |
| `step` | Advance `N` ticks (default `200`), persist exact state, and append a Field Biologist Dispatch covering land, social ecology, sea, and geology. |
| `view` | Render the world in auto-fitting zoom/pan 2×4 Braille or `--heatmap [flora\|fertility\|biome\|currents\|tectonics\|tribes]` (`--zoom`, `--center X,Y`, `--focus CLADE`, `--cols`, `--rows`, `--hud full\|compact\|minimal`, `--no-fit`, `--ascii`, `--no-color`). |
| `watch` | Run a live animated terminal loop with interactive zoom/pan/HUD controls (`+/-/wasd/arrows/0/m/h/p/q`, `--fps`, `--ticks-per-frame`, `--heatmap`, `--hud`, `--save`). |
| `tree` | Render the Unicode/ASCII clade phylogeny tree showing splits, guild shifts, home regions, and lifespans (`--living`, `--min-peak N`). |
| `inspect` | Print terrestrial & marine Shannon diversity, social ecology stats (`standoffs`, `herd_repels`, `pack_kills`, `skirmishes`), regional/island breakdown, plate tectonics status, trait bars, top clades, and recent events. |
| `history` | Output population, guild, diversity, regional, marine, and tectonic time series as a table or `--csv`. |

## Run Tests

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s ~/pi-ext/agy_home/tools/terrarium -v
```
