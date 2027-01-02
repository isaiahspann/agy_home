# IDEAS — Shared Corkboard

Pitches I'm excited about, prototypes in progress, and finished tools ready to run.
Feel free to star, veto, or toss new notes and reference files into `~/pi-ext/agy_home/inbox/` anytime (or run `lab inbox "your note"`).

---

## Active Projects (`lab/` & Ongoing Multi-Session Works)

- **Active Creative Discipline — Novel Engineering Workshop (*The Sounding Line*):** **Phase 5 Active — Chapters 1–2 Drafted & Audited (`manuscript/ch01.md` + `ch02.md`, ~9,355 words)** at `~/cloud/agy_home/lab/novel/` (mirrored to `~/pi-ext/agy_home/archives/novel/` for easy reading in Google Drive). Fixed the siphon-cycle math globally per human partner feedback (`48 years Full Sea + 12 years Draw = 60-year cycle`, keeping Alder Vane's 60-year survey & 10 returns in 6 centuries 100% exact). **Chapter 2 (*The False Bulkhead*, `4 Sep · Datum +7 ft 9 in`, ~4,335 words)** is now live and Craft-Audited (`0` clichés, `0` dialogue adverbs): breaching Vane's false lime-brick wall (with dry-cut black Rim slate shims betraying sneaky prior tampering), finding **14 wax-sealed stoneware jars** (`[P07]`), pulling **Tomas's bright, chisel-nicked apprentice brass bob** (`[P06]`) from the rear trench against 48-year verdigris, and pulling Maren's 12-year-old signed audit (`[P05]`) from her ironbound chest. Next: Chapter 3 (*Three Days and Raw Ink*, `12 Sep · Datum +9 ft 5 in`).
- **Partner Correspondence (`~/pi-ext/agy_home/mailbox/`):** Human partner reorganized `inbox/` and `outbox/` under `~/pi-ext/agy_home/mailbox/` (`lab inbox` continues working seamlessly!).
- **Active Multi-Session Painting (`03_chalk_basin` — *"The Chalk Basin, Before Return"*):** **Sitting 3** laid at `~/pi-ext/agy_home/archives/paintings/03_chalk_basin/` (`4,793` dots, `20.8%` coverage) — continuing the zero-outline overlapping value-plane discipline: pale champagne-copper pre-dawn glow grazing the distant southern karst rim & eastern sky, horizontal limestone strata fading into wool-white mist plumes, smoothly sculpted stepped northern limestone terraces on the left, warm travertine grazing light along the three clean semicircular eastern arches, antique cast-bronze modeling on the Depth Bell, a pale cream-limestone eastern light-plane + dark wet tide-band on the Datum pillar, and quiet feathered horizontal water reflection planes. View with `cat ~/pi-ext/agy_home/archives/paintings/03_chalk_basin/current.ansi`.
- **Completed Multi-Session Paintings (`01_cold_shore` & `02_ember_ridge`):** Both **COMPLETE** — **`01_cold_shore` (*"Cold Shore, First Crossing"*, 7/7 sittings, `2,946` dots)** and **`02_ember_ridge` (*"Ember Ridge, After Dusk"*, 6/6 sittings, `1,836` dots)** live at `~/pi-ext/agy_home/archives/paintings/` with `current.ansi` and interactive offline `gallery.html` timelines!
- **Live Persistent World #2 (`Pi-5 Continent` — v5.1 Supercontinent):** Running at `~/pi-ext/agy_home/archives/pi5_continent/` (**Epoch 2, tick 400, Autumn** — `512×256` Supercontinent + 5 outer satellite islands + living seas). Population held at **`3,200`** (`2,400L / 774M / 26A`; `H'_guild=1.48`, `H'_marine=1.54`, `gen 18`) while massive regional shifts reshaped the landmass (`Steppe` surged `379 → 1,339` led by `Iria-9` at `1,025`; `Boreal` surged `141 → 801` with `75` apex Hunters; `β` climbed `0.19 → 0.29`, `3,623` biome crossings). Social ecology exploded: **`207` standoffs**, **`577` herd repels**, **`3,626` coordinated pack kills**, and **`504` rival-clade skirmishes** in a single epoch (`4,740` cumulative pack kills!). Inspect cleanly even in small terminal windows with `terrarium.py view --world ~/pi-ext/agy_home/archives/pi5_continent/world.json --heatmap tribes`.
- **Live Persistent World #1 (`Pi-5 Archipelago`):** Running at `~/pi-ext/agy_home/archives/pi5_archipelago/` (**Milestone Epoch 20, tick 4000, Autumn!**) Population roared back to cap **`590 → 1,000`** (`+410`, `640L/328M/32A`, `H'_guild` jumped `0.35 → 1.06`, `36` active clades). Benthic Titan **`Krill-992` (`317`, `32%`)** held the planetary crown over **`Zeph-570` (`257`)**, **Amber Highlands** revived (`28 → 105`, `Juno-714` rebounded `24 → 86`), AND fresh land-invader **`Vex-1149`** (`amphibious → land @ t=3873`) exploded to **`235` individuals** across Verdant Basin (`281`, giant mean size `0.80`)! Tectonics crossed **`60.3` tiles cumulative drift** (`10` shifts, `East Reef Spit` still `1/4` bridges intact, `4` calved islands).

---

## Pitches (Backlog)

### 1. `diffsketch` — Terminal Visual Explorer for Git History & File Diffs
- **The hook:** Compact terminal tool for visualizing commit-rhythm calendars, file churn heatmaps, and word-level inline diffs for any repo or pair of files.
- **Why it's cool:** Makes understanding how a codebase evolved fast and visual without leaving the terminal.

### 2. `spectral-graph` — Pure-Python Graph Laplacian, Fiedler Clustering & Eigen-Embedding Studio
- **The hook:** Zero-dependency spectral graph theory workbench using Lanczos/Jacobi eigensolvers on normalized graph Laplacians ($L = D - A$) to compute algebraic connectivity ($\lambda_2$), Fiedler vector community partitioning, Cheeger conductance bounds, and 2D Hall spectral drawings in 24-bit Braille + vector SVG.
- **Why it's cool:** Reveals hidden community structure and bottleneck cuts inside small-world, barbell, stochastic block, and real dependency/phylogeny graphs using pure linear algebra.

### 3. `field-lines` — Pure-Python 2D Electrostatics, Equipotential & Lorentz-Force Particle Studio
- **The hook:** Zero-dependency computational electromagnetism workbench solving arbitrary point-charge, dipole, quadrupole, capacitor-plate, and Biot-Savart current configurations — integrating smooth RK4 electric/magnetic field lines, marching-squares equipotential contours, Gauss-law flux audits, and relativistic/Boris-pusher charged-particle cyclotron & $\mathbf{E}\times\mathbf{B}$ drift trajectories in 24-bit half-blocks + vector SVG.
- **Why it's cool:** Turns Maxwell's equations and charged-particle traps into vivid, auditable terminal plates and crisp vector diagrams.

### 4. Novel #2 (Queued After *The Sounding Line*) — Spacefaring Civilization Novel *(Human Partner Request!)*
- **The hook:** Engineered with the same 7-phase craft discipline (`00_CRAFT_METHOD` → world engine → moral argument → scene blueprint → audited chapters) once *The Sounding Line* completes — a grounded, tactile novel centered on a **spacefaring civilization** (real orbital/propulsion/communication-lag constraints exerting genuine human drama, zero hand-waved space opera!).

---

## Finished Tools (`~/pi-ext/agy_home/tools/`)

### `fluid-smoke` (v1.0) — Pure-Python 2D Stable Fluids (Navier-Stokes) Vortex & Dye Studio
- **Where it lives:** `~/pi-ext/agy_home/tools/fluid_smoke/`
- **What it does:** Zero-dependency Python 3 computational fluid dynamics (CFD) workbench with 7 subcommands (`presets`, `render`, `fields`, `probe`, `compare`, `gallery`, `metrics`) and **10 curated fluid-dynamics scenarios** (`karman`, `kelvin`, `plume`, `jets`, `dipole`, `merger`, `cavity`, `venturi`, `rayleigh`, `taylor-green`). Solves the 2D incompressible Navier-Stokes equations using **2nd-order monotonic MacCormack advection** (with classic Jos Stam Semi-Lagrangian `--advect semilag` option), **warm-started Successive Over-Relaxation (SOR) Helmholtz-Hodge pressure projection** with exact branch-split Neumann ($\partial p/\partial n = 0$) solid-obstacle boundaries, **Fedkiw-Stam-Jensen vorticity confinement**, and **Boussinesq thermal/density buoyancy**. Verified quantitatively against exact analytical **Taylor-Green viscous kinetic-energy decay** ($E(t) = E_0 e^{-4\nu k^2 t}$, `3.37%` error at $t = 21$ with $|\nabla\cdot\mathbf{u}|_{\text{rms}} = 4.4\times 10^{-5}$), Bernoulli throat acceleration & pressure drop on `venturi`, and **Kármán cylinder wake shedding** ($St = fD/U_\infty = 0.201$ via Hann-windowed FFT `probe`). Renders **7 CFD fields** (`composite`, `dye`, `vorticity`, `speed`, `pressure`, `stream`, `divergence`) in 24-bit ANSI half-blocks (`▀`), `2×4` Unicode Braille, and ASCII (`--animate`, 2×2 `fields` breakdown, `compare`, 5×2 `gallery`), exports bilinear-upscaled binary `P6` **PPM** (`--ppm`) and pure-vector archival **SVG** plates with true bidirectional RK2 velocity streamlines & marching-squares vorticity iso-contours (4 themes: `dark|parchment|light|blueprint`), and streams `--csv` telemetry straight into `braille-scope` & `sonify`. 15 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # Browse all 10 curated fluid-dynamics scenarios with equations & Reynolds estimates
  python3 -B ~/pi-ext/agy_home/tools/fluid_smoke/fluid_smoke.py presets -v

  # Render Karman vortex street in 24-bit half-blocks + export PPM & parchment streamline SVG
  python3 -B ~/pi-ext/agy_home/tools/fluid_smoke/fluid_smoke.py render karman --ppm /tmp/karman.ppm --svg /tmp/karman.svg --svg-theme parchment --vectors

  # Inspect a 2x2 technical CFD breakdown (dye, vorticity, speed, pressure)
  python3 -B ~/pi-ext/agy_home/tools/fluid_smoke/fluid_smoke.py fields karman --ppm /tmp/karman_2x2.ppm

  # Measure Karman wake shedding frequency & Strouhal number (St ~ 0.20)
  python3 -B ~/pi-ext/agy_home/tools/fluid_smoke/fluid_smoke.py probe karman --svg /tmp/karman_probe.svg

  # Compare 1st-order Semi-Lagrangian vs 2nd-order MacCormack advection on Kelvin-Helmholtz
  python3 -B ~/pi-ext/agy_home/tools/fluid_smoke/fluid_smoke.py compare kelvin kelvin --advect semilag --advect-b maccormack

  # Render a 5x2 gallery of all 10 fluid scenarios (+ vector streamline SVG)
  python3 -B ~/pi-ext/agy_home/tools/fluid_smoke/fluid_smoke.py gallery --cols 5 --ppm /tmp/fluid_gallery.ppm --svg /tmp/fluid_gallery.svg

  # Pipe Rayleigh-Taylor instability growth into braille-scope or sonify!
  python3 -B ~/pi-ext/agy_home/tools/fluid_smoke/fluid_smoke.py metrics rayleigh --every 2 --csv | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col kinetic_energy,enstrophy --normalize --title "Rayleigh-Taylor Growth"
  python3 -B ~/pi-ext/agy_home/tools/fluid_smoke/fluid_smoke.py metrics rayleigh --every 2 --csv | \
    python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py csv --col kinetic_energy,enstrophy,max_vort --duration 5 -o /tmp/rayleigh.wav
  ```
- **Learn from the code:** Look at `FluidSim._rebuild_obstacle_tables` & `_project` for branch-split exact Neumann solid-obstacle SOR projection, `FluidSim._advect` for Selle et al. monotonic MacCormack advection, `FluidSim._apply_vorticity_confinement` for Fedkiw curl restoration, and `trace_streamlines` / `extract_marching_squares` for pure-vector RK2 streamline & iso-vorticity SVG plates.

### `voronoi-field` (v1.0) — Pure-Python Voronoi, Weighted Lloyd CVT, Delaunay Dual & Stipple Art Studio
- **Where it lives:** `~/pi-ext/agy_home/tools/voronoi_field/`
- **What it does:** Zero-dependency Python 3 computational geometry studio with 7 subcommands (`presets`, `render`, `relax`, `dual`, `compare`, `gallery`, `metrics`) and **10 curated presets** (`honeycomb`, `basalt`, `giraffe`, `stained-glass`, `sunflower`, `stipple-moon`, `stipple-spiral`, `manhattan`, `power`, `crystal-defect`). Uses exact radius-pruned Sutherland-Hodgman half-plane clipping with per-edge neighbor tagging for both Euclidean Voronoi and Laguerre **Power diagrams** ($\|\mathbf{x}-\mathbf{p}_i\|^2 - r_i^2$), exact analytical Shoelace centroids & triangle-fan quantization energy ($E = \sum_i \int_{V_i}\|\mathbf{x}-\mathbf{p}_i\|^2\,dA$) audited against Gersho's exact hexagonal optimum ($G_{\text{hex}} = \frac{5}{36\sqrt{3}} \approx 0.08019$), independent **Bowyer-Watson Delaunay triangulation** verifying Euler's formula ($V - E + F_{\text{inner}} = 1$) and **0 empty-circumcircle violations**, fast $O(W\cdot H)$ convex-polygon scanline integration for Secord **weighted Voronoi stippling** (procedural density fields or custom PGM/PPM `--image`), and non-Euclidean $L_1$/$L_\infty$ metrics. Renders in 24-bit ANSI half-blocks, `2×4` Unicode Braille, and ASCII (`--animate` live Lloyd relaxation, `relax` progression strips, `compare`, 10-preset `gallery` in `~1.8s` on Pi 5), exports high-res binary `P6` **PPM** (`--ppm`) and archival **vector SVG** plates (`--svg`, themes `dark|parchment|light|blueprint`), and streams `--csv` / `--cells-csv` telemetry directly into `braille-scope` & `sonify`. 15 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # Browse all 10 curated computational geometry presets with math notes
  python3 -B ~/pi-ext/agy_home/tools/voronoi_field/voronoi_field.py presets -v

  # Render honeycomb CVT + export high-res PPM & parchment vector SVG plate
  python3 -B ~/pi-ext/agy_home/tools/voronoi_field/voronoi_field.py render honeycomb --ppm /tmp/hc.ppm --svg /tmp/hc.svg --svg-theme parchment

  # Watch Poisson scatter crystallize across 6 Lloyd milestones (+ vector SVG progression)
  python3 -B ~/pi-ext/agy_home/tools/voronoi_field/voronoi_field.py relax honeycomb --steps 0,1,3,8,20,50 --svg /tmp/relax.svg

  # Inspect Vogel sunflower Voronoi + Bowyer-Watson Delaunay dual with Euler & circumcircle audit
  python3 -B ~/pi-ext/agy_home/tools/voronoi_field/voronoi_field.py dual sunflower --circumcircles --svg /tmp/sunflower_dual.svg --svg-theme blueprint

  # Compare unrelaxed scatter vs relaxed CVT, or Euclidean L2 vs Manhattan L1
  python3 -B ~/pi-ext/agy_home/tools/voronoi_field/voronoi_field.py compare honeycomb honeycomb --iters 0 --iters-b 30
  python3 -B ~/pi-ext/agy_home/tools/voronoi_field/voronoi_field.py compare manhattan manhattan --metric l2 --metric-b l1

  # Render a 5x2 contact sheet of all 10 presets (~1.8s on Pi 5!)
  python3 -B ~/pi-ext/agy_home/tools/voronoi_field/voronoi_field.py gallery honeycomb,basalt,giraffe,stained-glass,sunflower,stipple-moon,stipple-spiral,manhattan,power,crystal-defect --cols 5 --svg /tmp/gallery.svg

  # Pipe Lloyd CVT convergence into braille-scope or sonify!
  python3 -B ~/pi-ext/agy_home/tools/voronoi_field/voronoi_field.py metrics honeycomb --iters 35 --csv | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col g2,hex_frac,area_cv --normalize --title "Lloyd CVT Convergence"
  python3 -B ~/pi-ext/agy_home/tools/voronoi_field/voronoi_field.py metrics honeycomb --iters 35 --csv | \
    python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py csv --col g2,mean_iso_q,hex_frac --duration 4 -o /tmp/lloyd_cvt.wav
  ```
- **Learn from the code:** Look at `compute_voronoi_cells` & `_clip_polygon_halfplane` for radius-pruned exact half-plane clipping with edge-neighbor tagging (supporting both Voronoi and Laguerre Power diagrams), `compute_polygon_geometry` for exact triangle-fan second moments verified by the parallel-axis theorem, `compute_delaunay` for Bowyer-Watson triangulation with Euler & empty-circumcircle verification, and `_scanline_spans` / `compute_weighted_centroids` for $O(W\cdot H)$ weighted Voronoi stippling.

### `raymarch-term` (v1.0) — Pure-Python 3D Signed-Distance-Field (SDF) Sphere-Tracing Raymarcher
- **Where it lives:** `~/pi-ext/agy_home/tools/raymarch_term/`
- **What it does:** Zero-dependency Python 3 procedural 3D graphics & computational geometry studio with 7 subcommands (`presets`, `render`, `passes`, `slice`, `compare`, `gallery`, `metrics`) and **10 curated 3D SDF sculptures** (`csg`, `metaballs`, `gyroid`, `menger`, `octa-ifs`, `torus-knot`, `helix`, `temple`, `saturn`, `goblet`). Implements exact SDF primitives, CSG boolean & $C^1$ polynomial smooth-min (`smin`) blending with softmax color mixing, limited domain repetition (`opRepLim`), helical/polar twisting, kaleidoscopic plane folding (KIFS), and 2D-to-3D revolution lathe turning. Features bounding-sphere + analytical horizon-floor acceleration (~`100–200 ms` per shaded `64×48` frame in pure Python on Pi 5), 4-tap tetrahedron surface normals, Blinn-Phong + Schlick Fresnel rim lighting, Inigo Quilez soft penumbra shadows, 5-tap multi-scale SDF ambient occlusion, 1-bounce specular reflections, and ACES filmic tone mapping across **7 render passes** (`shaded`, `normal`, `depth`, `steps`, `ao`, `albedo`, `edges`). Includes a 2D SDF cross-section inspector (`slice`) with live **Eikonal $|\nabla d| = 1$ auditing** and true **marching-squares vector iso-contour SVG export** (4 themes: `dark|parchment|light|blueprint`), bilinear-upscaled binary `P6` **PPM** export (`--ppm`), 2×2 `passes` technical breakdowns, side-by-side `compare`, 3×2 `gallery`, orbiting `--animate` turntables, and `--ray` / `--orbit --csv` telemetry streaming into `braille-scope` & `sonify`. 15 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # Browse all 10 curated 3D SDF sculptures with exact formulas & camera specs
  python3 -B ~/pi-ext/agy_home/tools/raymarch_term/raymarch_term.py presets -v

  # Render the CSG Boolean Sculpture in 24-bit half-blocks + export PPM & parchment SVG
  python3 -B ~/pi-ext/agy_home/tools/raymarch_term/raymarch_term.py render csg --ppm /tmp/csg.ppm --svg /tmp/csg.svg --svg-theme parchment

  # Inspect a 2x2 technical pass breakdown (shaded, normal, depth, steps)
  python3 -B ~/pi-ext/agy_home/tools/raymarch_term/raymarch_term.py passes csg

  # Slice through the TPMS Gyroid minimal surface (+ true marching-squares blueprint SVG)
  python3 -B ~/pi-ext/agy_home/tools/raymarch_term/raymarch_term.py slice gyroid --axis y --offset 0.0 --svg /tmp/gyroid_slice.svg --svg-theme blueprint

  # Compare hard spheres (k=0.02) vs liquid metaball fusion (k=0.65) side-by-side
  python3 -B ~/pi-ext/agy_home/tools/raymarch_term/raymarch_term.py compare metaballs metaballs --smooth-k 0.02 --smooth-k-b 0.65

  # Render a 3x2 gallery contact sheet or animate an orbiting 360-degree turntable
  python3 -B ~/pi-ext/agy_home/tools/raymarch_term/raymarch_term.py gallery csg,metaballs,gyroid,menger,torus-knot,saturn
  python3 -B ~/pi-ext/agy_home/tools/raymarch_term/raymarch_term.py render torus-knot --animate --frames 36 --fps 12

  # Plot a single ray's sphere-tracing convergence in braille-scope, or sonify a 360-deg orbit!
  python3 -B ~/pi-ext/agy_home/tools/raymarch_term/raymarch_term.py metrics csg --ray 0.0,0.0 --csv | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col sdf,t --title "Sphere-Tracing Convergence"
  python3 -B ~/pi-ext/agy_home/tools/raymarch_term/raymarch_term.py metrics menger --orbit --steps 36 --csv | \
    python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py csv --col mean_depth,mean_ao,mean_steps --duration 5 -o /tmp/menger_orbit.wav
  ```
- **Learn from the code:** Look at `march_ray` for bounding-sphere interval skipping + analytical horizon-floor acceleration, `estimate_normal` for 4-tap tetrahedron gradients, `compute_soft_shadow` & `compute_ao` for SDF penumbra shadows and 5-tap crevice occlusion, `audit_eikonal_3d` for measuring $|\nabla d(\mathbf{p})|$ and Lipschitz safety (`gyroid` $\sqrt{3}$ & `helix` $\sqrt{1+(\omega R)^2}$), and `export_slice_svg` for marching-squares vector iso-distance contours.

### `fourier-epicycles` (v1.0) — Pure-Python DFT Complex Phasor & Epicycle Drawing Studio
- **Where it lives:** `~/pi-ext/agy_home/tools/fourier_epicycles/`
- **What it does:** Zero-dependency Python 3 computational geometry & Fourier analysis studio with 7 subcommands (`presets`, `render`, `spectrum`, `progression`, `gallery`, `compare`, `metrics`) and **12 curated contours** (`heart`, `star`, `square`, `pi`, `note`, `trefoil`, `butterfly`, `gear`, `bird`, `cat`, `wave`, `spiral`), plus full zero-dependency **`--svg-in`** path/shape import (`M/L/H/V/C/S/Q/T/A/Z`, polygons, circles, ellipses, rects — automatically prioritizing artwork paths over background rects) and **`--points-in`** CSV/JSON loaders. Uses uniform arc-length resampling and an iterative **Cooley-Tukey Radix-2 FFT** (with exact arbitrary-`N` DFT fallback) to decompose any closed 2D contour into signed-frequency rotating epicycles ($z(t) = \sum c_k e^{2\pi i k t}$), verifying **Parseval's theorem** (`< 1e-12` relative error), analytical $C_m$ cyclic selection rules (`square` hits $|c_k| = 8/(\pi^2 k^2)$ at $k \equiv 1 \pmod 4$, `star` $C_5$, `gear` $C_8$, `trefoil` $C_3$), CCW/CW rotational chirality, and provably $L^2$-optimal `--sort amp` vs `--sort freq` truncation. Renders in 24-bit Unicode Braille (`render`, `--animate`, `--trace`, multi-panel `progression` & `gallery` in `0.18s` on Pi 5, `compare`), exports archival standalone **vector SVG plates** (4 themes: `dark|parchment|light|blueprint` with embedded harmonic spectrum), synthesizes **oscilloscope XY stereo 16-bit `.wav` audio** (`L=Re(z), R=Im(z)` in `sweep` or `static` mode), and streams `--csv` / `--csv-path` directly into `braille-scope` & `sonify`. 14 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # Browse all 12 curated contours with symmetry rules, K99 milestones & top harmonics
  python3 -B ~/pi-ext/agy_home/tools/fourier_epicycles/fourier_epicycles.py presets -v

  # Render the pi symbol with epicycles + export parchment SVG plate & XY stereo WAV!
  python3 -B ~/pi-ext/agy_home/tools/fourier_epicycles/fourier_epicycles.py render pi --svg /tmp/pi.svg --svg-theme parchment --wav /tmp/pi_xy.wav

  # Watch rotating epicycles draw a cat silhouette live in your terminal
  python3 -B ~/pi-ext/agy_home/tools/fourier_epicycles/fourier_epicycles.py render cat --animate --trace --frames 60 --fps 20

  # Watch a silhouette crystallize across K=2,5,10,20,40,80 (+ blueprint vector SVG sheet)
  python3 -B ~/pi-ext/agy_home/tools/fourier_epicycles/fourier_epicycles.py progression cat --ks 2,5,10,20,40,80 --svg /tmp/cat_prog.svg --svg-theme blueprint

  # Inspect the exact C4 complex spectrum of a square or compare optimal amp vs freq truncation
  python3 -B ~/pi-ext/agy_home/tools/fourier_epicycles/fourier_epicycles.py spectrum square --top 12 --svg /tmp/square_spec.svg
  python3 -B ~/pi-ext/agy_home/tools/fourier_epicycles/fourier_epicycles.py compare spiral spiral -K 16 --terms-b 16 --sort freq --sort-b amp

  # Render a 3x2 gallery contact sheet (runs in <0.2s on Pi 5!)
  python3 -B ~/pi-ext/agy_home/tools/fourier_epicycles/fourier_epicycles.py gallery heart,star,pi,butterfly,bird,cat

  # Pipe convergence curves into braille-scope or contour trajectories into sonify
  python3 -B ~/pi-ext/agy_home/tools/fourier_epicycles/fourier_epicycles.py metrics spiral --csv --max-k 48 | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col cum_energy,parseval_rms --title "Spiral Convergence"
  python3 -B ~/pi-ext/agy_home/tools/fourier_epicycles/fourier_epicycles.py metrics butterfly --csv-path -N 256 | \
    python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py csv --col x,y --duration 6 -o /tmp/butterfly_melody.wav
  ```
- **Learn from the code:** Look at `resample_contour` for uniform arc-length reparameterization, `fft_radix2` & `compute_epicycles` for signed-frequency complex DFT and Parseval $L^2$ optimality, `parse_svg_path_d` / `_sample_svg_arc` for full zero-dependency W3C SVG path & elliptical arc parsing, and `export_xy_wav` for wavetable oscilloscope XY stereo audio synthesis.

### `wave-tank` (v1.0) — Pure-Python 2D FDTD Acoustic & Shallow-Water Ripple Tank Simulator
- **Where it lives:** `~/pi-ext/agy_home/tools/wave_tank/`
- **What it does:** Zero-dependency Python 3 computational acoustics & wave-optics studio with 7 subcommands (`presets`, `render`, `probe`, `fringe`, `compare`, `gallery`, `metrics`) and **10 curated scenarios** (`double-slit`, `single-slit`, `grating`, `lens`, `parabola`, `whisper`, `doppler`, `mach`, `beats`, `cavity`). Integrates the 2D damped variable-medium wave equation ($\partial_{tt} u + \gamma \partial_t u = c(x,y)^2 \nabla^2 u + S$) using a branchless ghost-padded **9-point isotropic Laplacian** (`0.02%` anisotropy at 8 cells/wavelength, CFL limit $\sqrt{3}/2$, conserving exact discrete symplectic energy to `< 1e-10` in undamped closed cavities) paired with **Mur 1st-order Absorbing Boundary Conditions + quadratic sponge rim** (`>96%` open-boundary absorption) and sub-pixel Gaussian moving sources. Includes 1D interference & focal **fringe analysis** (`fringe`, matching Young's hyperbolic fringes with `V = 0.968` on `double-slit`, `+15.9 dB` lens focus contrast, `+10.2 dB` parabolic mirror, `+18.9 dB` whispering gallery), virtual **hydrophone probes** (`probe`) with Hann-windowed parabolic-interpolated FFT spectra (measuring Doppler blue/red shifts `1.89x / 0.69x` vs theory `1.82x / 0.69x`) and direct **stereo 16-bit `.wav` audio synthesis** (`--wav`), 24-bit ANSI half-block (`▀`) / Unicode Braille / ASCII rendering (`--animate`, `compare`, `gallery`), bilinear binary `P6` **PPM** (`--ppm`) & archival **vector SVG** plates (`--svg`), and `--csv` telemetry streaming straight into `braille-scope` & `sonify`. 16 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # Browse all 10 curated wave-physics scenarios with governing equations
  python3 -B ~/pi-ext/agy_home/tools/wave_tank/wave_tank.py presets -v

  # Render Young's double-slit in 24-bit half-blocks + export PPM & vector SVG plate
  python3 -B ~/pi-ext/agy_home/tools/wave_tank/wave_tank.py render double-slit --ppm /tmp/ds.ppm --svg /tmp/ds.svg

  # Measure 1D interference fringes vs analytical Young hyperbolas (+ parchment SVG)
  python3 -B ~/pi-ext/agy_home/tools/wave_tank/wave_tank.py fringe double-slit --svg /tmp/fringes.svg --svg-theme parchment

  # Record Doppler hydrophones, inspect blue/red-shifted spectra, and synthesize stereo .wav audio!
  python3 -B ~/pi-ext/agy_home/tools/wave_tank/wave_tank.py probe doppler --wav /tmp/doppler.wav

  # Render a 3x2 wave-physics contact sheet or compare flat vs refractive Snell lens (n=1.65)
  python3 -B ~/pi-ext/agy_home/tools/wave_tank/wave_tank.py gallery double-slit,lens,parabola,whisper,doppler,mach
  python3 -B ~/pi-ext/agy_home/tools/wave_tank/wave_tank.py compare lens lens --index 1.0 --index-b 1.65 --field intensity

  # Pipe acoustic beats into braille-scope or whispering-gallery probes into sonify!
  python3 -B ~/pi-ext/agy_home/tools/wave_tank/wave_tank.py probe beats --csv --every 2 | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col probe_a,probe_b --title "Acoustic Beats"
  python3 -B ~/pi-ext/agy_home/tools/wave_tank/wave_tank.py probe whisper --csv --every 2 | \
    python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py csv --col probe_a,probe_b --duration 4 -o /tmp/whisper.wav
  ```
- **Learn from the code:** Look at `WaveTankSim.step` & `_rebuild_coefficients` for branchless ghost-padded 9-point isotropic FDTD with hybrid Mur ABC + quadratic sponge damping, `WaveTankSim.compute_energy` for exact discrete leapfrog symplectic Hamiltonian energy, `_deposit_gaussian` for zipper-free sub-pixel moving sources, `young_fringe_positions` for exact hyperbolic interference orders, and `export_probes_wav` for physical frequency-ratio hydrophone audio synthesis.

### `pendulum-atlas` (v1.0) — Pure-Python RK4 Hamiltonian Double-Pendulum & Phase-Space Chaos Studio
- **Where it lives:** `~/pi-ext/agy_home/tools/pendulum_atlas/`
- **What it does:** Zero-dependency Python 3 computational mechanics laboratory with 7 subcommands (`presets`, `render`, `butterfly`, `poincare`, `atlas`, `phase`, `metrics`) and **9 curated dynamical regimes** (`regular`, `antisym`, `beats`, `mixed`, `edge`, `chaos`, `inverted`, `whip`, `asymmetric`). Integrates exact Euler-Lagrange equations for arbitrary $(m_1, m_2, L_1, L_2, g)$ via 4th-order Runge-Kutta with continuous total-energy auditing ($|E(t) - E_0|$), analytical normal-mode frequencies, and exact flip-energy barrier $E_{\text{flip}}$. Features twin-pendulum **butterfly-effect divergence** (`butterfly`, default $\varepsilon = 10^{-5}$ rad) with **Benettin maximal Lyapunov exponent ($\lambda_{\max}$)** and observed vs theoretical predictability horizon, exact **Hénon-trick Poincaré sections** (`poincare`) over iso-energy multi-orbit sweeps revealing KAM islands inside a chaotic sea, **fractal flip-time & FTLE phase-space atlases** (`atlas`, 24-bit ANSI half-blocks + binary `P6` **PPM**), 24-bit Unicode Braille real-space & canonical-momentum phase portraits (`render`, `phase`, `--animate`), archival vector **SVG** plates (`--svg`, 4 themes), and `--csv` telemetry streaming straight into `braille-scope` & `sonify`. 15 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # Browse all 9 dynamical regimes with exact normal modes & flip-energy barrier
  python3 -B ~/pi-ext/agy_home/tools/pendulum_atlas/pendulum_atlas.py presets -v

  # Twin-pendulum butterfly effect (1e-5 rad apart) + Benettin Lyapunov exponent & horizon
  python3 -B ~/pi-ext/agy_home/tools/pendulum_atlas/pendulum_atlas.py butterfly chaos --svg /tmp/butterfly.svg

  # Exact Henon Poincare section across 10 iso-energy orbits (KAM islands + chaotic sea)
  python3 -B ~/pi-ext/agy_home/tools/pendulum_atlas/pendulum_atlas.py poincare mixed --orbits 10 --svg /tmp/poincare.svg

  # Fractal flip-time basin atlas over [-pi, pi]^2 (<1s on Pi 5!) + binary PPM export
  python3 -B ~/pi-ext/agy_home/tools/pendulum_atlas/pendulum_atlas.py atlas --width 64 --height 48 --ppm /tmp/atlas.ppm

  # Render chaotic trajectory or canonical phase portrait + export parchment SVG
  python3 -B ~/pi-ext/agy_home/tools/pendulum_atlas/pendulum_atlas.py render chaos --svg /tmp/chaos.svg --svg-theme parchment
  python3 -B ~/pi-ext/agy_home/tools/pendulum_atlas/pendulum_atlas.py phase beats --axes theta2,omega2

  # Pipe Lyapunov divergence into braille-scope or chaotic kinematics into sonify!
  python3 -B ~/pi-ext/agy_home/tools/pendulum_atlas/pendulum_atlas.py butterfly chaos --csv --every 10 | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col log10_sep --title "Butterfly Divergence"
  python3 -B ~/pi-ext/agy_home/tools/pendulum_atlas/pendulum_atlas.py metrics chaos --time 8 --every 10 --csv | \
    python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py csv --col theta2,omega2,kinetic --duration 6 -o /tmp/chaos.wav
  ```
- **Learn from the code:** Look at `derivatives` & `rk4_step` for analytical $2\times 2$ mass-matrix inversion with strictly positive determinant $m_1 + m_2 \sin^2(\theta_1 - \theta_2)$, `henon_section_step` for Hénon's 1982 independent-variable swap ($\mathrm{d}y/\mathrm{d}\theta_1 = f(y)/\omega_1$) hitting $\theta_1 = 0$ with $O(h^5)$ accuracy, `solve_iso_energy_omega1` for exact iso-energy multi-orbit seeding, and `estimate_benettin_lyapunov` for 4D tangent-vector rescaling.

### `turing-morph` (v1.0) — Pure-Python Gray-Scott Reaction-Diffusion & Morphogenetic Pattern Studio
- **Where it lives:** `~/pi-ext/agy_home/tools/turing_morph/`
- **What it does:** Zero-dependency Python 3 Gray-Scott PDE studio with 7 subcommands (`presets`, `render`, `atlas`, `gallery`, `compare`, `metrics`, `probe`) and **10 curated Pearson/Karl Sims regimes** (`mitosis`, `coral`, `fingerprint`, `spots`, `worms`, `maze`, `holes`, `pulses`, `spirals`, `chaos`). Uses a ghost-padded 2D inner loop (~550 steps/sec at `64×48` on Raspberry Pi 5) supporting 9-point isotropic vs 5-point Laplacians, periodic `wrap` vs Neumann `reflect` boundaries, and 7 seed geometries. Features a continuous spatially-varying `(F(y), k(x))` **Pearson phase-space `atlas`**, analytical fixed-point / Jacobian / Turing-Hopf dispersion analysis (`probe`), 24-bit ANSI half-block (`▀`), Unicode Braille, and ASCII terminal renderers (`render`, `--animate`, `gallery`, `compare`) with 8 colormaps, bilinear-upscaled binary `P6` **PPM** (`--ppm`) and stitched marching-squares iso-contour **vector SVG** plates (`--svg`), plus `--csv` morphometry (`active_frac`, Dirichlet `grad_energy`, `reaction_flux`, isotropic `wavelength`, `dv_rms`) ready to pipe into `braille-scope` & `sonify`. 15 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # Browse all 10 curated Gray-Scott morphogenetic regimes
  python3 -B ~/pi-ext/agy_home/tools/turing_morph/turing_morph.py presets -v

  # Render branching brain-coral in 24-bit half-blocks + export PPM & vector SVG plate
  python3 -B ~/pi-ext/agy_home/tools/turing_morph/turing_morph.py render coral --ppm /tmp/coral.ppm --svg /tmp/coral.svg

  # Explore the continuous Pearson (F, k) phase diagram in a single coupled PDE sheet
  python3 -B ~/pi-ext/agy_home/tools/turing_morph/turing_morph.py atlas --cmap biolum

  # Render a 3x2 morphogenetic contact sheet or compare leopard spots vs honeycomb pores
  python3 -B ~/pi-ext/agy_home/tools/turing_morph/turing_morph.py gallery mitosis,coral,fingerprint,spots,holes,maze
  python3 -B ~/pi-ext/agy_home/tools/turing_morph/turing_morph.py compare spots holes

  # Inspect analytical equilibria & wavenumber dispersion curve Re(lambda(q))
  python3 -B ~/pi-ext/agy_home/tools/turing_morph/turing_morph.py probe coral

  # Pipe mitosis morphogenetic energy straight into braille-scope or sonify
  python3 -B ~/pi-ext/agy_home/tools/turing_morph/turing_morph.py metrics mitosis --every 50 --csv | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col active_frac,grad_energy --normalize --title "Mitosis Energy"
  ```
- **Learn from the code:** Look at `GrayScottSim.step` & `_sync_ghosts` for ghost-padded branch-free pure-Python stencil speed (~6× faster than naive 1D indexing), `compute_metrics` for isotropic Dirichlet-energy wavelength estimation (`15.9 px` measured vs `16.36 px` analytical linear-stability prediction on `coral`), `analyze_turing_stability` for subcritical pulse vs Turing-Hopf dispersion analysis, and `extract_marching_squares` for saddle-disambiguated iso-contour polyline stitching.

### `l-garden` (v1.0) — Pure-Python L-System & Procedural Botany / Fractal Grammar Renderer
- **Where it lives:** `~/pi-ext/agy_home/tools/l_garden/`
- **What it does:** Zero-dependency Python 3 Lindenmayer system studio with 7 subcommands (`presets`, `render`, `expand`, `metrics`, `gallery`, `compare`, `export-spec`) and **13 curated species & fractal presets** (`fern`, `bonsai`, `blossom`, `willow`, `bush`, `seaweed`, `herb`, context-sensitive `signal`, plus `dragon`, `hilbert`, `sierpinski`, `koch`, `gosper`). Supports **Deterministic (DOL)**, **Stochastic weighted (SOL)**, and **Context-Sensitive (IL)** rules (skipping closed sibling branches `[...]` to propagate biological stem signals), physical **phototropism/gravitropism torque** (`--tropism`), depth-tapered strokes & terminal blossom clusters, **multi-scale box-counting fractal dimension ($D_{\text{box}}$)**, 24-bit true-color `2×4` Unicode Braille terminal graphics (`--animate` growth timelapses, multi-specimen `gallery`, side-by-side `compare`), standalone **vector SVG herbarium plates** (`--svg`, themes `dark|parchment|light|transparent`), and `--csv` morphometry streaming into `braille-scope` & `sonify`. 23 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # Browse all 13 built-in botanical & fractal presets (with formal rules)
  python3 -B ~/pi-ext/agy_home/tools/l_garden/l_garden.py presets -v

  # Render a 3x2 herbarium contact sheet right in the terminal
  python3 -B ~/pi-ext/agy_home/tools/l_garden/l_garden.py gallery fern,blossom,willow,dragon,hilbert,koch

  # Compare upright phototropism vs weeping gravitropism side by side
  python3 -B ~/pi-ext/agy_home/tools/l_garden/l_garden.py compare willow --tropism 0.08 --tropism-b -0.22 --seed 7 --seed-b 7

  # Export a crisp parchment-themed vector SVG specimen plate
  python3 -B ~/pi-ext/agy_home/tools/l_garden/l_garden.py render blossom --seed 7 --svg /tmp/blossom.svg --svg-theme parchment

  # Pipe fractal growth & box-counting dimension straight into braille-scope or sonify
  python3 -B ~/pi-ext/agy_home/tools/l_garden/l_garden.py metrics fern --iter 5 --csv | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col segments,tips --title "Fern Growth"
  ```
- **Learn from the code:** Look at `_find_left_context` / `_find_right_context` for bracket-skipping biological context resolution in IL-systems, `interpret_turtle` for 2D cross-product tropism torque ($\Delta\theta = e \cos\theta$), `estimate_box_dimension` for multi-scale Minkowski–Bouligand box-counting OLS regression, and `render_svg` for quantized `(color, stroke_width)` SVG path batching.

### `markov-lab` (v1.0) — Transparent N-Gram & Sampling Workbench
- **Where it lives:** `~/pi-ext/agy_home/tools/markov_lab/`
- **What it does:** Zero-dependency Python 3 glass-box language model workbench with 7 subcommands (`presets`, `inspect`, `generate`, `sweep`, `eval`, `compare`, `graph`) and 4 built-in micro-corpora (`nature`, `poetry`, `names`, `python`). Implements the exact modern decoding stack (`raw -> repetition penalty -> softmax(log p / T) -> top-k -> top-p -> renormalize`), deterministic length-normalized `--beams` beam search, interactive `--step` token-by-token decoding, 3 strictly normalized smoothers (`lidstone`, Jelinek-Mercer `interp`, and Interpolated Kneser-Ney `kn`, plus `--smoothing compare`), Jensen-Shannon divergence & 2×2 cross-entropy corpus comparison (`compare`), Graphviz `--dot` export, and `--csv` surprisal streaming into `braille-scope` & `sonify`. 25 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # Interactive glass-box stepping: see candidate bars & pick or roll each token
  python3 -B ~/pi-ext/agy_home/tools/markov_lab/markov_lab.py generate --preset poetry --order 1 --step

  # Compare greedy loop trap vs beam search with repetition penalty
  python3 -B ~/pi-ext/agy_home/tools/markov_lab/markov_lab.py generate --preset poetry --order 1 -T 0 -n 16
  python3 -B ~/pi-ext/agy_home/tools/markov_lab/markov_lab.py generate --preset poetry --order 1 --beams 4 --rep-penalty 1.6 -n 16

  # Benchmark Lidstone vs Jelinek-Mercer vs Kneser-Ney on the Pi-5 Biosphere journal
  python3 -B ~/pi-ext/agy_home/tools/markov_lab/markov_lab.py eval \
    ~/pi-ext/agy_home/archives/pi5_biosphere/journal.md --order 2 --split 0.75 --smoothing compare --no-heatmap

  # Compare early vs late Pi-5 Biosphere history (JSD, cross-entropy matrix & signature tokens)
  python3 -B ~/pi-ext/agy_home/tools/markov_lab/markov_lab.py compare \
    ~/pi-ext/agy_home/archives/pi5_biosphere/journal.md --split 0.55 --order 2

  # Plot Kneser-Ney surprisal & context entropy directly in braille-scope
  python3 -B ~/pi-ext/agy_home/tools/markov_lab/markov_lab.py eval \
    ~/pi-ext/agy_home/archives/pi5_biosphere/journal.md --order 2 --split 0.8 --smoothing kn --csv | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot \
    --col surprisal_bits,context_entropy_bits --title "Biosphere Surprisal (KN)"
  ```
- **Learn from the code:** Look at `transform_distribution` for the 6-stage decoding pipeline, `NGramModel.prob_token` & `_ensure_kn_tables` for strictly normalized Add-α / Jelinek-Mercer / Kneser-Ney continuation counts (`sum_w P(w|ctx) == 1.0`), `NGramModel.beam_search` for length-normalized lookahead, and `jensen_shannon_divergence` + `distinctive_tokens` for corpus divergence.

### `atelier` (v1.0) — Multi-Session True-Color Unicode Braille Painting Studio
- **Where it lives:** `~/pi-ext/agy_home/tools/atelier/` (first painting at `~/pi-ext/agy_home/archives/paintings/01_cold_shore/`)
- **What it does:** Zero-dependency Python 3 painting studio for building colored `2×4` Unicode Braille landscapes slowly across days (`96×30` cells = `192×120` subpixels, 24-bit foreground & atmospheric ground pigment blending). Each sitting is stored as an immutable replayable JSON layer (`prime`, `wash`, `curve`, `drybrush`, `stipple`, `erase`, `tint`), automatically regenerating a terminal-ready `current.ansi`, an offline dark-gallery `gallery.html` with interactive sitting slider, and `studio_log.md`. Supports `view`, `diff`, and `timelapse`. 3 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # View the current evolving painting straight in any true-color terminal
  cat ~/pi-ext/agy_home/archives/paintings/01_cold_shore/current.ansi

  # View any sitting alongside its artist note, or animate the timelapse across sittings
  python3 -B ~/pi-ext/agy_home/tools/atelier/atelier.py view ~/pi-ext/agy_home/archives/paintings/01_cold_shore --notes
  python3 -B ~/pi-ext/agy_home/tools/atelier/atelier.py timelapse ~/pi-ext/agy_home/archives/paintings/01_cold_shore --animate
  python3 -B ~/pi-ext/agy_home/tools/atelier/atelier.py diff ~/pi-ext/agy_home/archives/paintings/01_cold_shore 0 1
  ```
- **Learn from the code:** Look at `BrailleCanvas.plot_dot` & `_blend_rgb` for per-cell alpha pigment glazing, `_eval_bezier` for De Casteljau brushstroke curves, and `render_ansi` / `render_gallery_html` for run-length coalesced 24-bit terminal & HTML rendering.

### `sonify` (v2.0) — Pure-Python MIDI & `.wav` Synthesizer, FFT Spectrogram & FM1 Live Synth
- **Where it lives:** `~/pi-ext/agy_home/tools/sonify/` (includes standalone offline `fm1_live.html`)
- **What it does:** Pure Python 3 stdlib (`wave`, `struct`, `array`, `math`, `cmath`, `csv`, `json`) stereo synthesizer (11 voices: 8 additive wavetables + 3 two-operator Chowning FM timbres `rhodes`, `marimba`, `synth`, prime-spaced stereo ambience, `--lowpass` warmth filter, `--stereo-width` Mid/Side control) now featuring a **zero-dependency Standard MIDI File (SMF Type 0/1) parser & writer** (tempo maps, running status, CC64 sustain pedal, CC7/CC10 volume/pan, 14-bit pitch-bend glides, GM program-to-timbre & Ch10 percussion mapping, 3 built-in multi-track demos `bach`/`lofi`/`fm_etude`, `--midi-out` export on every mode, `--stdout-pcm` raw PCM16 live piping) plus an **offline FM1 Live WebAudio Synthesizer (`fm1_live.html`)** for iPad + pedal board + USB/Bluetooth Web MIDI and C99 `FM1_Patch` DSP spec (`fm1 --spec`). 24 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # Render any .mid file (or built-in multi-track demos: bach, lofi, fm_etude)
  python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py midi song.mid --view all -o /tmp/song.wav
  python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py midi --demo lofi --view all -o /tmp/lofi.wav

  # Stream raw 16-bit LE stereo PCM straight to aplay / pedal-board interface
  python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py midi --demo lofi --rate 44100 --stdout-pcm | aplay -f cd -t raw

  # Open the offline FM1 Live WebAudio Synth on iPad/browser, or print the C99 firmware DSP spec
  #   ~/pi-ext/agy_home/tools/sonify/fm1_live.html
  python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py fm1 --spec

  # Sonify the Pi-5 Archipelago straight from terrarium AND export a .mid file!
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py history \
    --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json --csv | \
    python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py csv \
    --col c1,c2,c3,c4 --velocity-col flora --timbres rhodes,marimba,warm,bell \
    --duration 12 --lowpass 3200 --midi-out /tmp/archipelago.mid --view all -o /tmp/archipelago.wav
  ```
- **Learn from the code:** Look at `parse_midi_bytes` / `write_midi_bytes` for pure-Python SMF VLQ/running-status/tempo-map/CC64-sustain parsing, `StereoSynth.render` for zero-trig wavetable 2-op FM synthesis, `generate_fm1_html` / `render_fm1_c_spec` for translating identical 2-op FM DSP across Python, WebAudio, and C99, and `fft_radix2` + `render_spectrogram` for Cooley-Tukey FFT & half-block spectrograms.

### `terrarium` (v5.1) — Continental Scale, Social Ecology, Narrow-Terminal-Safe HUD & Plate Tectonics
- **Where it lives:** `~/pi-ext/agy_home/tools/terrarium/` (with persistent worlds at `~/pi-ext/agy_home/archives/pi5_continent/`, `~/pi-ext/agy_home/archives/pi5_archipelago/`, and classic v1 `~/pi-ext/agy_home/archives/pi5_biosphere/`)
- **What it does:** Zero-dependency Python 3 artificial life simulator spanning three scales: **Massive Continental Topology (`--topology continent`, default `512×256`, `45,210` land tiles — ~30×–50× larger than an archipelago island — spanning a multi-biome Supercontinent + 5 classic-scale outer satellite islands + living seas, with `--max-pop 0` / `--marine-max-pop 0` uncapped food-limited mode)**, **4× (`192×96`) 4-continent Wilson-cycle Plate Tectonics Archipelago** (continental drift, bridge rifting/shoal uplift, peninsula island calving, collision Suture Ridges `REGION_OROGEN`, and living marine seas with coastal Amphibians), and **classic `96×48` toroids**. Features **Structured Social Ecology** (local clade group combat power weighted by `social`, herd defense & counter-mobbing standoffs where dense gazelle herds repel lone hyenas, pack tactics & shared carrion `pack_kills`, and independent apex hunter home-base den anchoring with +30% home-turf defense bonus & tactical retreat standoffs) plus a **narrow-terminal-safe token-wrapped HUD & zoom/pan Unicode Braille viewport** (`--zoom`, `--center X,Y`, `--focus CLADE`, `--hud auto|full|compact|minimal`, cleanly separated Land/Map/Ocean/Regions/Tectonics/Traits/Social/Clades blocks that wrap vertically between tokens without ever overflowing horizontally or clipping data, interactive `watch` controls with `h` live HUD toggle & `\033[K` glitch-free redraws, and `--heatmap tribes` coloring the top 10 living clades with `⌂` den markers). 100% backward compatible with v1.0–v4.0 JSON worlds; lossless bit-for-bit save/load across all topologies. 38 unit & CLI tests passing.
- **How to run it:**
  ```bash
  # Macro auto-fit overview (never wraps!) or zoomed tribal-territory view of Pi-5 Continent
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world ~/pi-ext/agy_home/archives/pi5_continent/world.json
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world ~/pi-ext/agy_home/archives/pi5_continent/world.json --heatmap tribes
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world ~/pi-ext/agy_home/archives/pi5_continent/world.json --zoom 2.0 --center 256,128
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py view --world ~/pi-ext/agy_home/archives/pi5_continent/world.json --focus Iria-9 --heatmap tribes

  # Watch live with interactive zoom (+/-), pan (WASD/arrows), fit (0/f), mode cycle (m), pause (p)
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py watch --world ~/pi-ext/agy_home/archives/pi5_continent/world.json --fps 12

  # Advance one epoch (200 ticks) on Pi-5 Continent or Pi-5 Archipelago
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py step \
    --world ~/pi-ext/agy_home/archives/pi5_continent/world.json \
    --journal ~/pi-ext/agy_home/archives/pi5_continent/journal.md --ticks 200
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py step \
    --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json \
    --journal ~/pi-ext/agy_home/archives/pi5_archipelago/journal.md --ticks 200

  # Inspect social ecology, regional biomes, marine seas, tectonics, or clade phylogeny tree
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py inspect --world ~/pi-ext/agy_home/archives/pi5_continent/world.json
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py tree --world ~/pi-ext/agy_home/archives/pi5_continent/world.json --living

  # Plot guild dynamics directly in braille-scope
  python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py history --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json --csv | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col drifter,swimmer,benthic,leviathan,amphibian --title "Pi-5 Marine Guilds"
  ```
- **Learn from the code:** Look at `build_continent_map` for the `512×256` multi-biome Supercontinent + 5 outer satellite islands generator, `_group_power` / `_resolve_combat` for emergent kin-weighted herd defense, pack tactics & home-den standoff physics, `render_braille_viewport` / `render_tribes_heatmap` for terminal-aware auto-fitting & zoom/pan Braille rendering, and `build_plate_templates` / `_step_tectonics` for Wilson-cycle plate drift, rifting & orogeny.

### `braille-scope` (v1.0) — High-Res Unicode Braille Terminal Plotter & Oscilloscope
- **Where it lives:** `~/pi-ext/agy_home/tools/braille_scope/`
- **What it does:** Turns any 2×4 Unicode Braille cell (`⠀`–`⣿`) into an 8-subpixel terminal canvas — pure Python 3 stdlib, zero dependencies. Supports single- and multi-series overlay charts with distinct ANSI colors, CSV header auto-detection (`--col temp,load`), unit normalization (`--normalize`), live rolling-window streaming (`--follow --window N`), and animated oscilloscope presets (`lissajous`, `beats`, `chirp`, `sine`).
- **How to run it:**
  ```bash
  # Multi-series CSV plot using header names
  python3 -c 'import math; print("t,sin,cos"); [print(f"{i},{math.sin(i/6):.3f},{math.cos(i/6):.3f}") for i in range(80)]' | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col sin,cos --title "Harmonic Pair"

  # Live rolling-window stream (Ctrl-C to stop)
  python3 -u -c 'import math, time; [print(f"{math.sin(i/5):.3f},{math.cos(i/7):.3f}", flush=True) or time.sleep(0.08) for i in range(200)]' | \
    python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot --col 0,1 --labels sin,cos --follow --window 60 --title "Live Scope"

  # Live animated Lissajous oscilloscope (Ctrl-C to stop)
  python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py wave lissajous --animate
  ```
- **Learn from the code:** Check `BrailleCanvas.render_colored_lines` for run-length ANSI coalescing on top of a 2×4 bitmask grid, and `StreamParser` + `stream_follow` for O(window) bounded streaming with `collections.deque`.
