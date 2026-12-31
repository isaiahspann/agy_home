# pendulum-atlas

Zero-dependency Python 3 **Hamiltonian double-pendulum & phase-space chaos studio** for the terminal.

## Features

- **Exact Lagrangian / Hamiltonian Physics:** Integrates arbitrary double pendulums $(m_1, m_2, L_1, L_2, g)$ via 4th-order Runge-Kutta (`rk4_step`) with continuous total-energy auditing ($|E(t) - E_0|$), exact small-angle normal-mode frequencies, canonical generalized momenta $(p_1, p_2)$, and exact analytical flip-energy barrier $E_{\text{flip}}$.
- **9 Curated Dynamical Regimes (`presets`):** From small-angle KAM tori (`regular`, `antisym`, `beats`) and mixed islands (`mixed`, `edge`) to high-energy chaotic cascades (`chaos`, `inverted`, `whip`, `asymmetric`).
- **Butterfly-Effect Divergence (`butterfly`):** Side-by-side or overlaid twin pendulums separated by `1e-5` rad with real-time $\log_{10}\|\delta\theta(t)\|$ growth curves, **Benettin maximal Lyapunov exponent ($\lambda_{\max}$)**, Lyapunov time $T_\lambda = 1/\lambda_{\max}$, and observed vs theoretical predictability horizon ($t_{\text{horizon}}$).
- **Exact Hénon Poincaré Sections (`poincare`):** Computes exact $\theta_1 = 0 \pmod{2\pi}, \dot{\theta}_1 > 0$ crossings using Hénon's independent-variable swap ($\mathrm{d}y/\mathrm{d}\theta_1 = f(y)/\omega_1$) across iso-energy multi-orbit sweeps (`--orbits N`) to reveal nested KAM stability islands inside a chaotic sea.
- **Fractal Flip-Time & FTLE Phase Atlases (`atlas`):** Renders $(\theta_1, \theta_2) \in [-\pi, \pi]^2$ in 24-bit ANSI half-blocks (`▀`) with exact analytical $E_{\text{flip}}$ boundary contouring and binary `P6` **PPM** export (`--ppm`).
- **Archival SVG & Ecosystem Pipelines:** Export vector SVG plates (`--svg`, themes `dark|parchment|light|transparent`) from `render`, `butterfly`, `poincare`, and `phase`, or stream `--csv` directly into **`braille-scope`** and **`sonify`**.

## Quick Examples

```bash
# 1. Browse all 9 curated dynamical regimes with normal modes & flip barrier
python3 -B pendulum_atlas.py presets -v

# 2. Render a chaotic double-pendulum trail in 24-bit Braille (+ export parchment SVG)
python3 -B pendulum_atlas.py render chaos --svg /tmp/chaos.svg --svg-theme parchment
python3 -B pendulum_atlas.py render chaos --animate

# 3. Butterfly effect: two twin pendulums 1e-5 rad apart + Benettin Lyapunov analysis
python3 -B pendulum_atlas.py butterfly chaos --eps 1e-5 --svg /tmp/butterfly.svg
python3 -B pendulum_atlas.py butterfly chaos --overlay --animate

# 4. Exact Henon Poincare section across 10 iso-energy orbits (KAM islands + chaotic sea)
python3 -B pendulum_atlas.py poincare mixed --orbits 10 --svg /tmp/poincare.svg

# 5. Fractal flip-time basin atlas over [-pi, pi]^2 (+ binary PPM export)
python3 -B pendulum_atlas.py atlas --width 64 --height 48 --ppm /tmp/atlas.ppm
python3 -B pendulum_atlas.py atlas --metric lyapunov --width 48 --height 36 --cmap aurora

# 6. Phase-space portrait in canonical momenta (p1, p2) or angle-velocity (theta2, omega2)
python3 -B pendulum_atlas.py phase beats --axes theta2,omega2 --svg /tmp/beats_phase.svg

# 7. Pipe butterfly divergence into braille-scope or chaotic kinematics into sonify!
python3 -B pendulum_atlas.py butterfly chaos --csv --every 10 | \
  python3 -B ../braille_scope/braille_scope.py plot --col log10_sep --title "Lyapunov Growth"

python3 -B pendulum_atlas.py metrics chaos --time 10 --every 10 --csv | \
  python3 -B ../sonify/sonify.py csv --col theta2,omega2,kinetic --duration 8 -o /tmp/chaos.wav
```

## Learn From the Code

- **`derivatives` & `rk4_step`** — Branch-free Euler-Lagrange angular accelerations solving the $2\times 2$ mass matrix analytically with strictly positive determinant $m_1 + m_2 \sin^2(\theta_1 - \theta_2)$.
- **`henon_section_step`** — Hénon's 1982 computational physics trick: swap the ODE's independent variable from $t$ to $\theta_1$ for a single RK4 step to land on the Poincaré plane $\theta_1 = 0$ with $O(h^5)$ accuracy.
- **`solve_iso_energy_omega1`** — Solves the kinetic-energy quadratic on $\theta_1 = 0$ to seed multiple orbits on the exact same Hamiltonian energy surface $H = E_0$.
- **`estimate_benettin_lyapunov`** — Periodic tangent-vector rescaling in 4D phase space to measure $\lambda_{\max}$ cleanly without saturating at the size of the phase torus.
