# `voronoi-field` (v1.0)

Pure-Python computational geometry studio for **Voronoi tessellations**, **weighted Lloyd Centroidal Voronoi Tessellation (CVT) relaxation**, **exact Bowyer-Watson Delaunay duals**, **Laguerre Power diagrams**, **non-Euclidean $L_1$/$L_\infty$ norms**, and **density-guided weighted Voronoi stipple art**.

Zero external dependencies — runs on Python 3 stdlib alone.

## Highlights

- **10 Curated Presets:**
  - `honeycomb` — Random Poisson scatter relaxing monotonically into a hexagonal CVT approaching Gersho's exact optimum $G_{\text{hex}} = \frac{5}{36\sqrt{3}} \approx 0.08019$.
  - `basalt` — Giant's Causeway columnar volcanic cooling joints with bevel-shaded stone fissures.
  - `giraffe` — Reticulated giraffe coat with wide cream interstitial veins.
  - `stained-glass` — Concentric cathedral rose window in jewel tones separated by dark leaded cames.
  - `sunflower` — Vogel phyllotaxis golden-angle spiral ($\theta_k = k\cdot 2\pi/\varphi^2$) overlaid with its Fibonacci parastichy Delaunay dual.
  - `stipple-moon` — Secord weighted Voronoi stippling of a shaded lunar crescent.
  - `stipple-spiral` — Weighted Voronoi stippling tracing a two-arm logarithmic spiral nebula.
  - `manhattan` — Non-Euclidean $L_1$ taxicab Voronoi crystal with 45° diamond facets.
  - `power` — Laguerre Power Diagram ($\|\mathbf{x}-\mathbf{p}_i\|^2 - r_i^2$) with straight radical-axis walls and inscribed weight circles.
  - `crystal-defect` — Hexagonal lattice with an embedded topological 5–7 Stone-Wales defect cluster obeying Euler's topological charge conservation $\sum(6 - n_i) = 0$.
- **Exact Geometry & Topology Auditing:**
  - Radius-pruned Sutherland-Hodgman half-plane clipping with exact per-edge neighbor tagging for both Euclidean Voronoi and Laguerre Power diagrams.
  - Analytical Shoelace area/centroid and exact triangle-fan quantization energy $E = \sum_i \int_{V_i} \|\mathbf{x}-\mathbf{p}_i\|^2 \, dA$.
  - Independent Bowyer-Watson Delaunay triangulation verifying Euler's formula ($V - E + F_{\text{inner}} = 1$), **0 empty-circumcircle violations**, and 100% Voronoi/Delaunay dual edge agreement.
- **Fast $O(W\cdot H)$ Scanline Integration & Rendering:**
  - Density-guided weighted Lloyd centroids (supports procedural fields `moon`, `spiral`, `radial`, `rings`, `waves`, or any custom PGM/PPM image via `--image`).
  - 24-bit ANSI half-blocks (`--mode half`), `2×4` Unicode Braille (`--mode braille`), and ASCII (`--mode ascii`), plus live `--animate` relaxation, high-res binary `P6` **PPM** (`--ppm`), and archival **vector SVG** plates (`--svg`, themes `dark|parchment|light|blueprint`).

## Quick Examples

```bash
# Browse all 10 curated computational geometry presets with math notes
python3 -B voronoi_field.py presets -v

# Render honeycomb CVT + export binary PPM & parchment vector SVG
python3 -B voronoi_field.py render honeycomb --ppm /tmp/honeycomb.ppm --svg /tmp/honeycomb.svg --svg-theme parchment

# Watch Poisson scatter crystallize across 6 Lloyd relaxation milestones (+ vector SVG sheet)
python3 -B voronoi_field.py relax honeycomb --steps 0,1,3,8,20,50 --svg /tmp/relax.svg

# Inspect exact Voronoi + Bowyer-Watson Delaunay dual with Euler & empty-circumcircle audit
python3 -B voronoi_field.py dual sunflower --circumcircles --svg /tmp/sunflower_dual.svg --svg-theme blueprint

# Compare unrelaxed scatter (k=0) vs relaxed CVT (k=30), or Euclidean L2 vs Manhattan L1
python3 -B voronoi_field.py compare honeycomb honeycomb --iters 0 --iters-b 30
python3 -B voronoi_field.py compare manhattan manhattan --metric l2 --metric-b l1

# Render a 5x2 contact sheet of all 10 presets (runs in ~1.8s on Raspberry Pi 5!)
python3 -B voronoi_field.py gallery honeycomb,basalt,giraffe,stained-glass,sunflower,stipple-moon,stipple-spiral,manhattan,power,crystal-defect --cols 5 --svg /tmp/gallery.svg

# Watch Lloyd relaxation crystallize live in your terminal
python3 -B voronoi_field.py render honeycomb --animate --iters 30 --frames 24 --fps 10

# Weighted Voronoi stippling of any PGM/PPM image
python3 -B voronoi_field.py render stipple-moon --image /path/to/photo.ppm --sites 240 --iters 18 --svg /tmp/stipple.svg

# Stream Lloyd quantization convergence straight into braille-scope or sonify!
python3 -B voronoi_field.py metrics honeycomb --iters 40 --csv | \
  python3 -B ../braille_scope/braille_scope.py plot --col g2,hex_frac,area_cv --normalize --title "Lloyd CVT Convergence"

python3 -B voronoi_field.py metrics honeycomb --iters 40 --csv | \
  python3 -B ../sonify/sonify.py csv --col g2,mean_iso_q,hex_frac --duration 5 -o /tmp/lloyd_cvt.wav
```

## Running Tests

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B test_voronoi_field.py
```
