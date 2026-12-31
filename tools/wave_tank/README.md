# `wave-tank` (v1.0) — Pure-Python 2D FDTD Acoustic & Shallow-Water Ripple Tank

A zero-dependency Python 3 computational acoustics and wave-optics laboratory that integrates the 2D damped variable-medium wave equation via second-order leapfrog FDTD:

$$\frac{\partial^2 u}{\partial t^2} + \gamma(x,y)\frac{\partial u}{\partial t} = c(x,y)^2 \nabla^2 u + S(x,y,t)$$

Uses a **9-point isotropic Laplacian** (0.02% directional anisotropy at 8 cells/wavelength, CFL limit $\sqrt{3}/2 \approx 0.866$), **Mur 1st-order Absorbing Boundary Conditions** paired with a quadratic sponge rim (`--bc open`), reflective & periodic boundary modes (`--bc reflect|periodic`), sub-pixel Gaussian moving sources, virtual **hydrophone probes** with Hann-windowed spectral analysis, direct stereo 16-bit **`.wav`** audio synthesis, **24-bit ANSI half-block (`▀`)** / Unicode Braille / ASCII terminal graphics, binary `P6` **PPM** & standalone **vector SVG** plate exports, and `--csv` streaming directly into `braille-scope` and `sonify`.

## 10 Curated Wave-Physics Scenarios

| Preset | Category | Physics Highlight |
| --- | --- | --- |
| `double-slit` | Diffraction | Young's two-slit hyperbolic interference (`V = 0.97`, exact match to $\lambda L / d$) |
| `single-slit` | Diffraction | Fraunhofer/Fresnel single-aperture diffraction lobe & minima |
| `grating` | Diffraction | 4-slit periodic grating sharpening principal interference maxima |
| `lens` | Refraction | Biconvex slow medium ($n = 1.65$) focusing plane waves (`+15.9 dB` focal gain) |
| `parabola` | Reflection | Rigid parabolic acoustic mirror focusing axial waves (`+10.2 dB` focus contrast) |
| `whisper` | Reflection | Elliptical whispering gallery refocusing $F_1 \to F_2$ (`+18.9 dB` focus contrast) |
| `doppler` | Doppler | Subsonic moving source ($M = 0.45$) blue-shifting ahead ($1.82\times$) & red-shifting behind ($0.69\times$) |
| `mach` | Doppler | Supersonic source ($M = 1.35$) carving a V-shaped Mach shock cone ($\alpha = 47.8^\circ$) |
| `beats` | Interference | Two 12%-detuned sources creating drifting hyperbolas & audible amplitude beats |
| `cavity` | Resonance | Closed reflective room driven at standing-wave eigenmode $(5, 3)$ |

## Quick Examples

```bash
# Browse all 10 curated scenarios with governing physics notes
python3 -B wave_tank.py presets -v

# Render Young's double-slit in 24-bit half-blocks + export PPM & vector SVG plate
python3 -B wave_tank.py render double-slit --ppm /tmp/double_slit.ppm --svg /tmp/double_slit.svg

# Watch a live animated supersonic Mach shock cone in the terminal
python3 -B wave_tank.py render mach --animate --fps 20 --step-per-frame 2

# Measure 1D double-slit intensity fringes vs exact analytical Young hyperbolas (+ parchment SVG)
python3 -B wave_tank.py fringe double-slit --svg /tmp/fringes.svg --svg-theme parchment

# Record Doppler hydrophones, view shifted spectra, and synthesize stereo .wav audio!
python3 -B wave_tank.py probe doppler --wav /tmp/doppler_flyby.wav

# Compare flat medium (n=1.0) vs biconvex refractive lens (n=1.65) side by side
python3 -B wave_tank.py compare lens lens --index 1.0 --index-b 1.65 --field intensity

# Render a 3x2 wave-physics contact sheet in under a second
python3 -B wave_tank.py gallery double-slit,lens,parabola,whisper,doppler,mach

# Pipe acoustic beats straight into braille-scope, or whispering-gallery echoes into sonify!
python3 -B wave_tank.py probe beats --csv --every 2 | \
  python3 -B ../braille_scope/braille_scope.py plot --col probe_a,probe_b --title "Acoustic Beats"

python3 -B wave_tank.py probe whisper --csv --every 2 | \
  python3 -B ../sonify/sonify.py csv --col probe_a,probe_b --duration 4 -o /tmp/whisper.wav
```

## Running Tests

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s . -v
```

## Code Highlights (Learn From How It Works)

- **Branchless Ghost-Padded 9-Point Isotropic FDTD (`WaveTankSim.step`):** Precomputes per-cell leapfrog weights (`c_cur`, `c_prev`, `c_lap`) with wall cells zeroed out so the 2D inner loop contains zero conditional branches while preserving rotational wavefront isotropy (`(2/3) axial + (1/6) diagonal - (10/3) center`).
- **Exact Discrete Symplectic Energy (`WaveTankSim.compute_energy`):** Evaluates the leapfrog Hamiltonian $E^{n+1/2} = \frac{1}{2}\sum |\dot{u}|^2 - \frac{1}{2}\sum c^2 u^{n+1} \nabla^2 u^n$, conserved to `< 1e-10` relative error in undamped closed cavities.
- **Hybrid Mur 1st-Order ABC + Quadratic Sponge (`_rebuild_coefficients` & `step`):** Absorbs `>96%` of outgoing wave energy in just 6 border cells without wasting tank interior space.
- **Sub-Pixel Moving Sources (`_deposit_gaussian`):** Distributes Doppler/Mach moving emitters smoothly across a normalized Gaussian footprint to prevent integer-grid zipper noise.
- **Hydrophone Audio Synthesis (`export_probes_wav`):** Maps the tank carrier frequency cleanly to an audible pitch (default `330 Hz`) while preserving exact physical Doppler ratios, beat envelopes, and stereo probe balance.
