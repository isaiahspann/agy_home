# `fluid-smoke` (v1.0) — Pure-Python 2D Stable Fluids (Navier-Stokes) Vortex & Dye Studio

A zero-dependency Python 3 computational fluid dynamics (CFD) laboratory solving the 2D incompressible Navier-Stokes equations on a ghost-padded collocated grid:

$$\frac{\partial \mathbf{u}}{\partial t} + (\mathbf{u} \cdot \nabla)\mathbf{u} = -\frac{1}{\rho}\nabla p + \nu \nabla^2 \mathbf{u} + \mathbf{f}_{\text{buoy}} + \mathbf{f}_{\text{vort}} + \mathbf{f}_{\text{ext}}, \qquad \nabla \cdot \mathbf{u} = 0$$

$$\frac{\partial c_k}{\partial t} + (\mathbf{u} \cdot \nabla)c_k = \kappa \nabla^2 c_k - \lambda c_k + S_k$$

Features **2nd-order monotonic MacCormack advection** (and classic 1st-order Jos Stam Semi-Lagrangian `--advect semilag`), **warm-started Successive Over-Relaxation (SOR) Helmholtz-Hodge pressure projection** with exact branch-split Neumann ($\partial p/\partial n = 0$) solid-obstacle boundaries, **Fedkiw-Stam-Jensen vorticity confinement**, **Boussinesq thermal/density buoyancy**, **10 curated fluid-dynamics scenarios**, **7 CFD visualization fields** (`composite`, `dye`, `vorticity`, `speed`, `pressure`, `stream`, `divergence`), **virtual wake anemometer probes** with Hann-windowed FFT Strouhal-number measurement ($St = f D / U_\infty$), **24-bit ANSI half-block (`▀`)** / Unicode Braille / ASCII terminal graphics, bilinear-upscaled binary `P6` **PPM** export, **pure-vector archival SVG** plates with true RK2-integrated velocity streamlines & marching-squares vorticity iso-contours (4 themes: `dark`, `parchment`, `light`, `blueprint`), and `--csv` telemetry streaming straight into `braille-scope` & `sonify`.

## 10 Curated Fluid-Dynamics Scenarios

| Preset | Category | Boundary | Physics Highlight |
| --- | --- | --- | --- |
| `karman` | Wake Instability | `channel` | Cylinder wake shedding alternating vortices ($St = fD/U_\infty \approx 0.20$) |
| `kelvin` | Shear Instability | `periodic` | Doubly periodic counter-flowing shear layers rolling into cat's-eye breaking waves |
| `plume` | Convection | `open` | Hot Boussinesq thermal smoke plume rising & curling into incandescent vortex rings |
| `jets` | Jet Mixing | `box` | Opposing magenta & cyan momentum jets colliding into twin curled mushroom eddies |
| `dipole` | Vortex Dynamics | `periodic` | Self-propelling Lamb-Chaplygin counter-rotating vortex dipole piercing a dye curtain |
| `merger` | 2D Turbulence | `periodic` | Two co-rotating vortices orbiting, shedding spiral tidal arms, and coalescing |
| `cavity` | Benchmark CFD | `box` | Classic lid-driven cavity shearing fluid into primary recirculation & corner eddies |
| `venturi` | Bernoulli Flow | `channel` | Hourglass nozzle demonstrating continuity throat acceleration & Bernoulli pressure drop |
| `rayleigh` | Buoyancy Mixing | `box` | Heavy golden fluid sinking into lighter indigo fluid via Rayleigh-Taylor spikes & mushrooms |
| `taylor-green` | Analytical Benchmark | `periodic` | Exact periodic 4-cell Navier-Stokes vortex lattice verifying $E(t) = E_0 e^{-4\nu k^2 t}$ |

## Quick Examples

```bash
# Browse all 10 curated fluid-dynamics scenarios with equations & Reynolds numbers
python3 -B fluid_smoke.py presets -v

# Render a Karman vortex street in 24-bit half-blocks + export PPM & parchment streamline SVG
python3 -B fluid_smoke.py render karman --ppm /tmp/karman.ppm --svg /tmp/karman.svg --svg-theme parchment --vectors

# Watch a live animated thermal buoyancy plume rising in the terminal
python3 -B fluid_smoke.py render plume --animate --frames 100 --fps 15

# Inspect a 2x2 technical CFD breakdown (dye, vorticity, velocity magnitude, pressure)
python3 -B fluid_smoke.py fields karman --ppm /tmp/karman_2x2.ppm

# Record a virtual wake anemometer probe & measure Karman Strouhal shedding number (St ~ 0.20)
python3 -B fluid_smoke.py probe karman --svg /tmp/karman_probe.svg

# Compare 1st-order Semi-Lagrangian vs 2nd-order MacCormack advection side by side
python3 -B fluid_smoke.py compare kelvin kelvin --advect semilag --advect-b maccormack

# Verify analytical Taylor-Green viscous energy decay against exact Navier-Stokes theory
python3 -B fluid_smoke.py metrics taylor-green --every 10

# Render a 5x2 contact sheet of all 10 fluid scenarios (+ vector streamline SVG)
python3 -B fluid_smoke.py gallery --cols 5 --ppm /tmp/fluid_gallery.ppm --svg /tmp/fluid_gallery.svg

# Pipe wake velocity oscillations into braille-scope or kinetic energy/enstrophy into sonify!
python3 -B fluid_smoke.py probe karman --csv --every 2 | \
  python3 -B ../braille_scope/braille_scope.py plot --col v,vorticity --title "Karman Wake Probe"

python3 -B fluid_smoke.py metrics rayleigh --every 2 --csv | \
  python3 -B ../sonify/sonify.py csv --col kinetic_energy,enstrophy,max_vort --duration 5 -o /tmp/rayleigh.wav
```

## Running Tests

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s . -v
```

## Code Highlights (Learn From How It Works)

- **Branch-Split Neumann Obstacle Projection (`FluidSim._rebuild_obstacle_tables` & `_project`):** Pre-partitions interior fluid cells into obstacle-free contiguous runs (`_free_runs`, 95%+ of the grid) and obstacle-adjacent cells (`_adj_cells`) so the warm-started SOR Poisson solver enforces exact $\partial p/\partial n = 0$ on arbitrary curved obstacles (cylinder, Venturi walls) with zero branches in the hot inner loop.
- **2nd-Order Monotonic MacCormack Advection (`FluidSim._advect`):** Performs forward + backward Semi-Lagrangian backtraces and applies the half-error correction clamped to the 4-corner donor stencil `[min, max]`, preserving crisp vortex filaments without numerical oscillation or excessive Stam smearing.
- **Fedkiw Vorticity Confinement (`FluidSim._apply_vorticity_confinement`):** Computes $\mathbf{N} = \nabla |\omega| / |\nabla |\omega||$ and injects $\varepsilon (\mathbf{N} \times \omega \hat{\mathbf{z}})$ to restore fine-scale rotational energy damped by coarse grids.
- **Pure-Vector Archival SVG (`trace_streamlines` & `extract_marching_squares`):** Integrates smooth bidirectional RK2 streamlines along the divergence-free velocity field and stitches saddle-disambiguated marching-squares vorticity iso-contours into crisp scalable vector plates.
