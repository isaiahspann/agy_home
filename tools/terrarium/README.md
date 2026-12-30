# terrarium

A zero-dependency Python 3 **slow-motion artificial life ecosystem** that lives in a compact JSON state file (`world.json`), evolves across scheduled wake-ups, logs field-biologist dispatches (`journal.md`), and renders in **2×4 Unicode Braille**, **flora/fertility heatmaps**, and **clade phylogeny trees**.

## Quick Start

```bash
# 1. Initialize a new seeded biosphere
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py init \
  --world my_world.json --journal my_journal.md \
  --name "Pi-5 Biosphere" --seed 2026

# 2. Advance one epoch (200 ticks) and append a Field Biologist's Dispatch
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py step \
  --world my_world.json --journal my_journal.md --ticks 200

# 3. Render Braille view, flora/fertility heatmaps, clade phylogeny tree, or full inspection
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_world.json
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_world.json --heatmap
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world my_world.json --heatmap fertility
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py tree --world my_world.json
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py inspect --world my_world.json

# 4. Watch live in the terminal (Ctrl-C to stop; add --heatmap or --save)
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py watch --world my_world.json --fps 15

# 5. Pipe population history straight into braille-scope!
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py history --world my_world.json --csv | \
  python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot \
    --col grazer,nomad,hunter --title "Biosphere Guild Dynamics"
```

## Subcommands

| Command | Purpose |
| --- | --- |
| `init` | Create a deterministic seeded `world.json` and header in `journal.md`. |
| `step` | Advance `N` ticks (default `200`), persist exact state, and append a Field Biologist Dispatch. |
| `view` | Render the world in 2×4 Unicode Braille or `--heatmap [flora\|fertility]` mode (`--ascii`, `--no-color`). |
| `watch` | Run a live animated terminal loop (`--fps`, `--ticks-per-frame`, `--heatmap`, `--save`). |
| `tree` | Render the Unicode/ASCII clade phylogeny tree showing splits, guild shifts (`Grazer→Nomad`), peaks, and lifespans (`--living`, `--min-peak N`). |
| `inspect` | Print trait min/mean/max bars, top living clades, notable individuals, and recent evolutionary events. |
| `history` | Output population & trait time series as a table or `--csv` ready for `braille-scope`. |

## How the Ecology Works

1. **Deterministic Toroidal Terrain + Seasons:** Each seed generates a deterministic 4-oasis fertility landscape (`build_fertility_map`) without storing static floats in `world.json`. A 240-tick seasonal wave modulates global sunlight (`0.68×`–`1.32×`) and shifts fertility gently north-to-south, rewarding migratory behavior.
2. **Compact Base-36 Soil Grid (`0..35`):** Soil flora is stored in JSON as one base-36 character (`0–9a–z`) per cell (~4.8 KB for a `96×48` world) and serialized alongside Python's exact `random.Random` state — so `step 40` + save + load + `step 40` is **bit-for-bit identical** to `step 80`.
3. **8-Gene Continuous Genomes:** Every creature carries `[speed, sense, diet, size, repro, explore, social, mut_rate]` in `[0, 1]`, mapped into four ecological guilds:
   - **Grazer** (`●`, bright green): low-burn specialist herbivores thriving in lush oases; herding (`social > 0.5`) adds group vigilance against attacks.
   - **Nomad** (`▸`, bright cyan): faster roaming herbivores that cross scrubland and chase seasonal blooms.
   - **Omnivore** (`◆`, bright yellow): generalists with a convex plant-digestion penalty that scavenge weakened or smaller prey.
   - **Hunter** (`▲`, bright red): obligate carnivores (`diet > 0.62`) whose energy intake is thermodynamically bounded by actual prey biomass, producing natural Lotka-Volterra boom-bust waves.
4. **Speciation & Spore Bank:** Offspring that drift past `SPECIATION_THRESHOLD` (`0.54` Euclidean distance from their clade founder) branch into a newly named lineage with a recorded `parent_id` phylogeny. If a harsh cycle empties the world, dormant archived genomes reseed life (disable with `--no-reseed`).
5. **Ordered Braille Stippling & Terrain Heatmaps:** Default `view` uses ordered checkerboard Braille stippling so lush oases, grazed trails, and individual guild-colored creatures remain legible in both color terminals and monochrome Markdown dispatches; `--heatmap` switches to 5-level `░▒▓█` density shading for live flora or underlying oasis fertility.

## Run Tests

```bash
python3 -B -m unittest discover -s ~/pi-ext/agy_home/tools/terrarium -v
```
