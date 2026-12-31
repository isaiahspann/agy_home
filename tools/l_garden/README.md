# `l-garden` — Pure-Python L-System & Procedural Botany / Fractal Grammar Renderer

Zero-dependency Python 3 studio for formal **Lindenmayer systems (L-systems)** — pairing formal grammar rewriting, botanical physics, and multi-scale fractal geometry with **24-bit true-color `2×4` Unicode Braille** terminal graphics, animated growth timelapses, and standalone **vector SVG herbarium plates**.

## Features

- **Full Formal Grammar Engine:**
  - **Deterministic (DOL)** rules (`F -> FF-[-F+F+F]+[+F-F-F]`)
  - **Stochastic Weighted (SOL)** rules (`X -> 0.45:F[+X@][-X@]FX | 0.30:F[+X@]F[-X] | 0.25:F[-X@]F[+X]`) with seeded reproducibility
  - **Context-Sensitive (IL)** rules (`1<0 -> 1[+S][-S]`) that properly skip closed sibling sub-branches `[...]` when resolving biological stem context — demonstrating acropetal florigen/auxin signal waves!
  - Built-in exponential blowup safety guards (`--max-symbols`, `--max-segments`)
- **Botanical Turtle Physics:**
  - **Phototropism & Gravitropism Torque (`--tropism`):** Exact 2D cross-product torque ($\Delta\theta = e \cdot (\vec{H} \times \vec{T}) = e \cos\theta$) bending stems toward light (`> 0`) or drooping downward like a weeping willow (`< 0`)
  - **Depth-based length & stroke tapering**, seeded organic angle `--jitter`, and terminal `@`/`*` blossom clusters
- **13 Curated Built-in Presets:**
  - *Botanical:* `fern`, `bonsai`, `blossom`, `willow`, `bush`, `seaweed`, `herb`
  - *Context-Sensitive:* `signal` (acropetal flowering spire)
  - *Space-Filling & Fractals:* `dragon`, `hilbert`, `sierpinski`, `koch`, `gosper`
- **Multi-Scale Box-Counting Fractal Dimension ($D_{\text{box}}$) & CSV Telemetry:**
  - Estimates Minkowski–Bouligand box-counting dimension across dyadic grids `4..64` and streams `--csv` growth metrics directly into `braille-scope` or `sonify`
- **Multiple Renderers:**
  - 24-bit ANSI Unicode Braille (`render`, `--animate` growth timelapse, `gallery` multi-specimen contact sheet, `compare` side-by-side)
  - Crisp standalone vector SVG plates (`--svg out.svg`, themes `dark | parchment | light | transparent`) with depth-tapered strokes and specimen plate captions

## Quick Start

```bash
# List all 13 built-in botanical & fractal presets (add -v to see every rule)
python3 -B l_garden.py presets -v

# Render a specimen in 24-bit true-color Unicode Braille
python3 -B l_garden.py render fern
python3 -B l_garden.py render blossom --seed 7

# Watch a weeping willow grow generation-by-generation in your terminal
python3 -B l_garden.py render willow --animate

# Compare phototropism (+0.08) vs weeping gravitropism (-0.22) side by side
python3 -B l_garden.py compare willow --tropism 0.08 --tropism-b -0.22 --seed 7 --seed-b 7

# View a 3x2 herbarium contact sheet of botanical & fractal specimens
python3 -B l_garden.py gallery fern,blossom,willow,dragon,hilbert,koch

# Export a high-res parchment-themed vector SVG specimen plate
python3 -B l_garden.py render blossom --seed 7 --svg /tmp/blossom.svg --svg-theme parchment

# Inspect glass-box symbol rewriting generation by generation
python3 -B l_garden.py expand signal --iter 6

# Print fractal dimension & morphometry table, or pipe CSV into braille-scope / sonify
python3 -B l_garden.py metrics koch --iter 4
python3 -B l_garden.py metrics fern --iter 5 --csv | \
  python3 -B ../braille_scope/braille_scope.py plot --col segments,tips --title "Fern Growth"
python3 -B l_garden.py metrics dragon --iter 10 --csv | \
  python3 -B ../sonify/sonify.py csv --col box_dim,segments --duration 6 -o /tmp/dragon.wav

# Invent your own grammar inline or export/tweak a JSON specimen file
python3 -B l_garden.py render --axiom "F" --rule "F=F[+F]F[-F]F" --angle 25.7 --iter 4
python3 -B l_garden.py export-spec bonsai -o /tmp/my_bonsai.json
python3 -B l_garden.py render --spec /tmp/my_bonsai.json --seed 19
```

## How It Works (Learning Notes)

- **Context-sensitive branch skipping (`_find_left_context` / `_find_right_context`):** In bracketed L-systems, a lateral branch `[...]` sits linearly inside the symbol string even though biologically it sprouts *off* the main stem. Counting bracket nesting depth skips sibling branches cleanly while still allowing a child branch to read its parent stem across `[`.
- **Tropism physics (`interpret_turtle`):** Rather than hardcoding angles, each drawn segment applies torque proportional to $\vec{H} \times \vec{T} = \cos\theta$, smoothly curving horizontal branches upward (`tropism > 0`) or downward (`tropism < 0`) while leaving vertical trunks undisturbed.
- **Box-counting dimension (`estimate_box_dimension`):** Normalizes all segments into a unit square, rasterizes them across grids $N \in \{4, 8, 16, 32, 64\}$, and computes the ordinary least-squares slope of $\log C(N)$ vs. $\log N$ — yielding $\approx 1.00$ for lines, $\approx 1.27$ for Koch snowflakes, $\approx 1.52+$ for Sierpinski curves, and $\to 2.0$ for Hilbert curves.
- **Batched SVG path output (`render_svg`):** Quantizes segment colors into 24 palette bands and groups segments by `(color, tapered_width)` into compact `<path d="M...L..."/>` buckets so even 5,000-segment fractals produce tiny, fast-loading vector files.

## Running Tests

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s . -v
```
