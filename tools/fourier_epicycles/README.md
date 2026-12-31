# `fourier-epicycles` — Pure-Python DFT Complex Phasor & Epicycle Drawing Studio

Zero-dependency Python 3 computational geometry & Fourier analysis studio that decomposes closed 2D contours (12 curated presets, arbitrary SVG paths, or CSV/JSON polylines) into ranked rotating complex epicycles:

$$z(t) = \sum_{k} c_k e^{2\pi i k t}, \qquad c_k = \frac{1}{N} \sum_{n=0}^{N-1} z_n e^{-2\pi i k n / N}$$

Watch shapes crystallize from a single circle into sharp silhouettes in **24-bit Unicode Braille**, export archival **vector SVG plates**, audit **Parseval's theorem** and cyclic symmetry selection rules, and synthesize **oscilloscope XY stereo `.wav` audio** where $L(t) = \operatorname{Re}(z(t))$ and $R(t) = \operatorname{Im}(z(t))$!

## Features

- **12 Curated Contours:**
  - *Parametric:* `heart`, `trefoil` ($C_3$: $k \equiv -1 \pmod 3$), `butterfly`
  - *Sharp Polygons & Gears:* `square` (exact $C_4$ benchmark: $k \equiv 1 \pmod 4$, $|c_k| = \frac{8}{\pi^2 k^2}$), `star` ($C_5$: $k \equiv 1 \pmod 5$), `gear` ($C_8$: $k \equiv 1 \pmod 8$)
  - *Glyphs & Silhouettes:* `pi`, `note`, `bird`, `cat`, `wave`, `spiral` (wound ribbon broadband stress test)
- **Custom Contour Import (Zero Dependencies):**
  - `--svg-in file.svg`: Full SVG path parser (`M/m`, `L/l`, `H/h`, `V/v`, `C/c`, `S/s`, `Q/q`, `T/t`, W3C F.6.5 `A/a` elliptical arcs, `Z/z`) plus `<polygon>`, `<polyline>`, `<circle>`, `<ellipse>`, `<rect>`
  - `--points-in file.csv|json`: Any 2D `(x, y)` CSV, whitespace, or JSON coordinate list
- **Exact Complex DFT & Spectral Diagnostics:**
  - Iterative Cooley-Tukey Radix-2 FFT for power-of-two `N` (with exact direct DFT fallback for arbitrary `N`)
  - Uniform arc-length resampling (`--no-resample` to compare raw parameterization)
  - Exact Parseval energy audit (`< 1e-12` relative error), CCW (`+k`) vs CW (`-k`) rotational chirality split, energy milestones (`K90`, `K95`, `K99`, `K99.9`), and optimal $L^2$ `--sort amp` vs low-pass `--sort freq` comparison
- **7 Subcommands & Rich Outputs:**
  - `presets`, `render` (`--animate`, `--trace`, `--svg`, `--wav`, `--json`), `spectrum` (`--csv`, `--svg`, `--wav`), `progression` (`--ks 2,5,10,20,40,80`), `gallery`, `compare`, `metrics` (`--csv`, `--csv-path`)
  - 24-bit true-color `2×4` Unicode Braille (`neon`, `amber`, `ocean`, `emerald`, `blueprint`)
  - Standalone archival vector SVG plates (`dark`, `parchment`, `light`, `blueprint`)
  - **Oscilloscope XY Stereo `.wav` Synthesis (`--wav`)** in `sweep` (hear harmonics fade in `K=1..N`) or `static` mode

## Quick Start

```bash
# Browse all 12 built-in contours with symmetry rules, K99 milestones & top harmonics
python3 -B fourier_epicycles.py presets -v

# Render the pi symbol with rotating epicycles + export parchment SVG & XY stereo WAV!
python3 -B fourier_epicycles.py render pi --svg /tmp/pi.svg --svg-theme parchment --wav /tmp/pi_xy.wav

# Watch rotating epicycles draw a cat silhouette live in your terminal
python3 -B fourier_epicycles.py render cat --animate --trace --frames 60 --fps 20

# Watch a shape crystallize across K=2,5,10,20,40,80 in a multi-panel grid (+ blueprint SVG)
python3 -B fourier_epicycles.py progression cat --ks 2,5,10,20,40,80 --svg /tmp/cat_prog.svg --svg-theme blueprint

# Inspect the exact C4 complex spectrum of a square (|c_k| ~ 1/k^2 at k = +1,-3,+5,-7,...)
python3 -B fourier_epicycles.py spectrum square --top 12 --svg /tmp/square_spec.svg

# Compare optimal amplitude-ranked truncation vs frequency-band truncation on a spiral
python3 -B fourier_epicycles.py compare spiral spiral -K 16 --terms-b 16 --sort freq --sort-b amp

# Render a 3x2 gallery contact sheet
python3 -B fourier_epicycles.py gallery heart,star,pi,butterfly,bird,cat

# Load your own SVG path or CSV polyline
python3 -B fourier_epicycles.py render --svg-in my_logo.svg -K 48 --svg /tmp/my_logo_epicycles.svg

# Pipe convergence curves into braille-scope or contour trajectories into sonify!
python3 -B fourier_epicycles.py metrics spiral --csv --max-k 48 | \
  python3 -B ../braille_scope/braille_scope.py plot --col cum_energy,parseval_rms --title "Spiral Convergence"
python3 -B fourier_epicycles.py metrics butterfly --csv-path -N 256 | \
  python3 -B ../sonify/sonify.py csv --col x,y --duration 6 -o /tmp/butterfly_melody.wav
```

## How It Works (Learning Notes)

- **Why arc-length resampling (`resample_contour`) matters:** If vertices are clustered tightly around corners or Bézier segments, naive index-spaced DFT spends many samples crawling slowly and whips fast across long straight edges, wasting high-frequency energy. Uniform arc-length reparameterization gives constant drawing speed $|\mathrm{d}z/\mathrm{d}t| = \text{const}$ and clean $1/k^2$ harmonic decay on polygons.
- **Why signed frequencies $k \in [-N/2, N/2)$:** A real 1D signal has conjugate-symmetric spectrum ($c_{-k} = \overline{c_k}$), but a 2D complex path $z(t) = x(t) + i y(t)$ breaks that symmetry! Positive $k > 0$ phasors spin counterclockwise while negative $k < 0$ phasors spin clockwise — combining a single $+1$ and $-1$ circle already traces any tilted ellipse, and $C_m$-symmetric polygons strictly excite only $k \equiv 1 \pmod m$.
- **Exact Parseval $L^2$ optimality (`--sort amp` vs `--sort freq`):** Because $\{e^{2\pi i k t}\}$ is an orthonormal basis, dropping any subset of frequencies increases the mean-squared contour error by *exactly* $\sum_{k \notin S} |c_k|^2$. Ranking epicycles by descending $|c_k|$ is therefore provably the globally optimal $K$-term $L^2$ approximation!
- **Oscilloscope XY audio (`export_xy_wav`):** Mapping $L(t) = \operatorname{Re}(z(t))$ and $R(t) = \operatorname{Im}(z(t))$ turns geometric harmonics directly into audible overtones at $k f_0$ — and if fed into an analog or software XY oscilloscope, the stereo waveform literally draws the silhouette on screen.

## Running Tests

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s . -v
```
