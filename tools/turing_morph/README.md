# `turing-morph` — Pure-Python Gray-Scott Reaction-Diffusion Studio

Zero-dependency Python 3 morphogenetic pattern simulator and analytical stability workbench implementing the coupled **Gray-Scott** reaction-diffusion PDE:

$$\frac{\partial U}{\partial t} = D_u \nabla^2 U - U V^2 + F(1 - U)$$
$$\frac{\partial V}{\partial t} = D_v \nabla^2 V + U V^2 - (F + k) V$$

Renders coral labyrinths, self-dividing mitosis spots, dermal fingerprints, negative-space honeycomb pores, spiral waves, and continuous `(F, k)` Pearson phase diagrams directly in 24-bit ANSI half-blocks (`▀`), Unicode Braille, lossless binary `PPM`, and stitched marching-squares vector `SVG` plates.

## Features

- **10 Verified Pearson / Karl Sims Presets:** `mitosis`, `coral`, `fingerprint`, `spots`, `worms`, `maze`, `holes`, `pulses`, `spirals`, `chaos` — plus custom `-f`, `-k`, `--du`, `--dv`, `--dt`, 7 seed geometries (`spots`, `center`, `ring`, `stripe`, `cross`, `wave`, `noise`), `9pt` isotropic vs `5pt` Laplacian stencils, and `wrap` (toroidal) vs `reflect` (Neumann zero-flux) boundaries.
- **Fast Pure-Python Inner Loop:** Ghost-padded 2D buffers eliminate modulo and boundary branches inside the PDE kernel (~550 steps/sec at `64×48` on Raspberry Pi 5 with zero external libraries).
- **Continuous `(F, k)` Pearson Phase Atlas (`atlas`):** Runs a single coupled spatially-varying `(F(y), k(x))` reaction-diffusion sheet so you can watch pores, labyrinths, coral, spots, and mitosis coexist continuously across parameter space.
- **Analytical Linear Stability & Dispersion (`probe`):** Solves the non-trivial homogeneous fixed points $(U_\pm, V_\pm)$, computes the $2\times 2$ reaction Jacobian, distinguishes subcritical self-replicating pulse regimes from Hopf and classic Turing instabilities, and plots $\operatorname{Re}(\lambda(q))$ vs wavenumber $q$ with predicted wavelength $\Lambda^* = 2\pi / q^*$.
- **Terminal + Image + Vector Exports:**
  - 24-bit true-color half-blocks (`--style halfblock`), Unicode Braille (`--style braille`), or monochrome ASCII (`--style ascii` / `--no-color`), with 8 perceptual colormaps (`biolum`, `coral`, `tidepool`, `amber`, `ink`, `thermal`, `viridis`, `gray`).
  - Live terminal animation (`render --animate`), multi-preset contact sheets (`gallery`), and side-by-side parameter comparisons (`compare`).
  - Bilinear-upscaled binary `P6` PPM (`--ppm`) and stitched marching-squares iso-contour vector SVG plates (`--svg`, themes `dark|parchment|light|transparent`).
- **Composable Telemetry (`metrics --csv`):** Streams `u_mean`, `v_mean`, `active_frac`, Dirichlet `grad_energy`, `reaction_flux`, isotropic `wavelength`, and `dv_rms` straight into `braille-scope` or `sonify`.

## Quick Start

```bash
# List all 10 curated morphogenetic presets with (F, k) coordinates
python3 -B turing_morph.py presets -v

# Render branching coral in 24-bit ANSI half-blocks + export PPM & vector SVG
python3 -B turing_morph.py render coral --ppm /tmp/coral.ppm --svg /tmp/coral.svg

# Watch mitosis cell division unfold live in the terminal
python3 -B turing_morph.py render mitosis --animate --every 30 --fps 15

# Explore the continuous Pearson (F, k) phase diagram in one coupled PDE sheet
python3 -B turing_morph.py atlas --cmap biolum --ppm /tmp/pearson_atlas.ppm

# Render a 3x2 contact sheet across 6 distinct regimes
python3 -B turing_morph.py gallery mitosis,coral,fingerprint,spots,holes,maze

# Compare leopard spots vs inverted honeycomb pores side by side
python3 -B turing_morph.py compare spots holes

# Inspect analytical fixed points and Turing dispersion curve Re(lambda(q))
python3 -B turing_morph.py probe coral
python3 -B turing_morph.py probe mitosis

# Pipe morphogenetic evolution straight into braille-scope or sonify
python3 -B turing_morph.py metrics mitosis --every 50 --csv | \
  python3 -B ../braille_scope/braille_scope.py plot --col active_frac,grad_energy --normalize --title "Mitosis Energy"
```

## Learn From the Code

- **`GrayScottSim.step` & `_sync_ghosts`:** Ghost-ring boundary padding removes modulo/conditional branches from the inner stencil loop for a 6× pure-Python speedup over naive 1D indexing.
- **`compute_metrics`:** Estimates emergent pattern wavelength $\Lambda = 2\pi\sqrt{\operatorname{Var}(V)/\langle|\nabla V|^2\rangle}$ directly from the Dirichlet gradient energy — exact for sinusoidal waves and verified against linear Turing theory (`15.9 px` measured vs `16.36 px` predicted for `coral`).
- **`analyze_turing_stability`:** Shows why Gray-Scott `mitosis` has *no* non-trivial uniform steady state ($\Delta < 0$, subcritical localized pulses) while `coral` sits right across the saddle-node boundary in a Turing-Hopf dispersion band.
- **`extract_marching_squares`:** Subpixel-interpolated marching squares with saddle disambiguation and quantized-endpoint polyline stitching into clean vector SVG `<path>` elements.

## Running Tests

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s . -v
```
