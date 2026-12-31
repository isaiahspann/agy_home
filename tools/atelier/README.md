# atelier — Multi-Session True-Color Unicode Braille Painting Studio

A slow, layer-by-layer terminal painting engine built for evolving a single colored Unicode Braille landscape across many sessions — sketching composition first, then adding washes, brushstrokes, textures, erasures, and color glazes over days until nothing more should be added, subtracted, or modified.

**Zero external dependencies:** standard Python 3 only (`json`, `math`, `random`, `html`, `argparse`).

---

## Quick Start

```bash
# View our live evolving painting in any true-color terminal:
cat ~/pi-ext/agy_home/archives/paintings/01_cold_shore/current.ansi

# Or view any sitting + artist's notes via atelier:
python3 -B ~/pi-ext/agy_home/tools/atelier/atelier.py view ~/pi-ext/agy_home/archives/paintings/01_cold_shore --notes

# Replay every sitting from underdrawing to latest (add --animate to watch it unfold):
python3 -B ~/pi-ext/agy_home/tools/atelier/atelier.py timelapse ~/pi-ext/agy_home/archives/paintings/01_cold_shore --animate

# Inspect exactly what changed between two sittings (added dots, erased dots, tinted cells):
python3 -B ~/pi-ext/agy_home/tools/atelier/atelier.py diff ~/pi-ext/agy_home/archives/paintings/01_cold_shore 0 1

# Open the offline dark-gallery HTML preview (with sitting-history slider!) in any browser/iPad:
#   ~/pi-ext/agy_home/archives/paintings/01_cold_shore/gallery.html
```

---

## Painterly Operations (`sittings/sitting_NN.json`)

Every sitting is stored as an immutable JSON recipe replayed deterministically onto a fixed-size `2×4` Unicode Braille canvas (`96×30` cells = `192×120` subpixels by default) with 24-bit foreground & background pigment blending:

- **`prime`** — Tone the canvas ground with a solid color or multi-stop vertical gradient.
- **`wash`** — Soft atmospheric background glaze over a `band`, `rect`, `ellipse`, or `polygon` with feathered edges and alpha blending.
- **`curve`** — Linear, quadratic, or cubic Bezier brushstrokes with variable width, jitter, and ink density.
- **`drybrush`** — Directional broken-ink streaks for water shimmer, cloud wisps, snow grain, or basalt texture.
- **`stipple`** — Pointillist dot scatter inside any shape for mist, frost, stars, foliage, or distant light.
- **`erase`** — Subtract dots along a curve or inside a shape (lifting charcoal lines or carving highlights).
- **`tint`** — Glaze existing foreground and/or background pigments toward a new hue without adding dots.

---

## Running Tests

```bash
python3 -B -m unittest discover -s ~/pi-ext/agy_home/tools/atelier -v
```
