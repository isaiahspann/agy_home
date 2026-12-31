#!/usr/bin/env python3
"""Unit and CLI integration tests for pendulum-atlas."""

from __future__ import annotations

import csv
import io
import math
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL_DIR = Path(__file__).resolve().parent
SCRIPT = TOOL_DIR / "pendulum_atlas.py"
sys.path.insert(0, str(TOOL_DIR))

import pendulum_atlas as pa  # noqa: E402


class TestPhysicsCore(unittest.TestCase):
    def test_energy_conservation_regular_and_chaos(self) -> None:
        # Small-angle regular orbit should conserve energy to < 1e-8 J
        p_reg = pa.PRESETS["regular"]
        sim_reg = pa.simulate_trajectory(p_reg.initial_state(), p_reg.params(), duration=10.0, dt=0.004)
        self.assertLess(sim_reg.max_energy_err, 1e-8)
        self.assertEqual(sim_reg.total_flips, 0)
        self.assertIsNone(sim_reg.first_flip_time)

        # High-energy chaotic tumbling should still conserve energy tightly (< 2e-4 J) and flip
        p_ch = pa.PRESETS["chaos"]
        sim_ch = pa.simulate_trajectory(p_ch.initial_state(), p_ch.params(), duration=10.0, dt=0.004)
        self.assertLess(sim_ch.max_energy_err, 2e-4)
        self.assertGreater(sim_ch.total_flips, 0)
        self.assertIsNotNone(sim_ch.first_flip_time)

    def test_simple_pendulum_limit_and_normal_modes(self) -> None:
        # For equal m1=m2=1, L1=L2=1, g=9.81, analytical normal modes are
        # w^2 = g * (2 +/- sqrt(2))
        params = pa.PendulumParams(m1=1.0, m2=1.0, L1=1.0, L2=1.0, g=9.81)
        w_slow, w_fast = params.normal_mode_frequencies()
        self.assertAlmostEqual(w_slow, math.sqrt(9.81 * (2.0 - math.sqrt(2.0))), places=9)
        self.assertAlmostEqual(w_fast, math.sqrt(9.81 * (2.0 + math.sqrt(2.0))), places=9)

        # Pure in-phase normal mode eigenvector for unit params: theta2 = +sqrt(2) * theta1
        eps = 1e-3
        ic = (eps, math.sqrt(2.0) * eps, 0.0, 0.0)
        period = 2.0 * math.pi / w_slow
        sim = pa.simulate_trajectory(ic, params, duration=period, dt=0.001, sample_every=1)
        final = sim.samples[-1]
        # After exactly one slow normal-mode period, both angles return very close to start
        self.assertAlmostEqual(final.t1, eps, delta=2e-5)
        self.assertAlmostEqual(final.t2, math.sqrt(2.0) * eps, delta=3e-5)

    def test_canonical_momenta_and_positions(self) -> None:
        params = pa.PendulumParams(m1=2.0, m2=1.5, L1=1.2, L2=0.8, g=9.81)
        x1, y1, x2, y2 = pa.compute_positions(0.0, 0.0, params)
        self.assertAlmostEqual(x1, 0.0, places=12)
        self.assertAlmostEqual(y1, -1.2, places=12)
        self.assertAlmostEqual(x2, 0.0, places=12)
        self.assertAlmostEqual(y2, -2.0, places=12)

        # Verify T == 0.5 * (p1*w1 + p2*w2) (Euler's homogeneous function theorem for quadratic T)
        t1, t2, w1, w2 = 0.7, -1.1, 2.3, -1.7
        p1, p2 = pa.compute_momenta(t1, t2, w1, w2, params)
        T, _, _ = pa.compute_energy(t1, t2, w1, w2, params)
        self.assertAlmostEqual(T, 0.5 * (p1 * w1 + p2 * w2), places=11)

    def test_exact_flip_energy_barrier(self) -> None:
        params = pa.PendulumParams(m1=1.0, m2=1.0, L1=1.0, L2=1.0, g=9.81)
        # Saddle (0, pi): V = -2g*1 + 1g*1 = -g = -9.81
        self.assertAlmostEqual(params.flip_energy_threshold, -9.81, places=10)
        # Just below barrier: must never flip
        _, _, e_sub = pa.compute_energy(math.radians(70.0), math.radians(60.0), 0.0, 0.0, params)
        self.assertLess(e_sub, params.flip_energy_threshold)
        sim = pa.simulate_trajectory((math.radians(70.0), math.radians(60.0), 0.0, 0.0), params, duration=12.0)
        self.assertEqual(sim.total_flips, 0)

    def test_time_reversibility_of_hamiltonian_flow(self) -> None:
        params = pa.PendulumParams()
        ic = (1.1, -0.8, 0.5, -0.4)
        sim_fwd = pa.simulate_trajectory(ic, params, duration=2.0, dt=0.002)
        s = sim_fwd.samples[-1]
        # Reverse velocities and integrate forward for 2.0s -> should return to initial angles
        sim_rev = pa.simulate_trajectory((s.t1, s.t2, -s.w1, -s.w2), params, duration=2.0, dt=0.002)
        r = sim_rev.samples[-1]
        self.assertAlmostEqual(r.t1, ic[0], delta=1e-5)
        self.assertAlmostEqual(r.t2, ic[1], delta=1e-5)
        self.assertAlmostEqual(-r.w1, ic[2], delta=1e-4)
        self.assertAlmostEqual(-r.w2, ic[3], delta=1e-4)


class TestChaosAndSections(unittest.TestCase):
    def test_lyapunov_distinguishes_regular_vs_chaos(self) -> None:
        p_reg = pa.PRESETS["regular"]
        lam_reg = pa.estimate_benettin_lyapunov(p_reg.initial_state(), p_reg.params(), duration=15.0, dt=0.005)
        self.assertLess(lam_reg, 0.12)

        p_ch = pa.PRESETS["chaos"]
        lam_ch = pa.estimate_benettin_lyapunov(p_ch.initial_state(), p_ch.params(), duration=18.0, dt=0.005)
        self.assertGreater(lam_ch, 0.6)

    def test_butterfly_divergence_and_horizon(self) -> None:
        p_reg = pa.PRESETS["regular"]
        b_reg = pa.run_butterfly(p_reg.initial_state(), p_reg.params(), eps=1e-5, duration=8.0, dt=0.005)
        self.assertIsNone(b_reg.horizon_time)
        self.assertLess(b_reg.samples[-1].sep, 1e-3)

        p_ch = pa.PRESETS["chaos"]
        b_ch = pa.run_butterfly(p_ch.initial_state(), p_ch.params(), eps=1e-5, duration=12.0, dt=0.004)
        self.assertIsNotNone(b_ch.horizon_time)
        self.assertGreater(b_ch.horizon_time, 1.0)
        self.assertGreater(b_ch.lyapunov_benettin, 0.6)
        self.assertLess(b_ch.max_energy_err_a, 2e-4)

    def test_henon_poincare_section_exact_energy_shell(self) -> None:
        p_mix = pa.PRESETS["mixed"]
        res = pa.compute_poincare_section(
            p_mix.initial_state(), p_mix.params(), orbits=5, duration=30.0, dt=0.005
        )
        self.assertEqual(res.orbits_run, 5)
        self.assertGreater(len(res.points), 30)
        self.assertLess(res.max_energy_err, 5e-4)
        # All points should have wrapped theta2 in [-pi, pi]
        for pt in res.points:
            self.assertGreaterEqual(pt.theta2, -math.pi - 1e-9)
            self.assertLessEqual(pt.theta2, math.pi + 1e-9)

    def test_iso_energy_solver(self) -> None:
        params = pa.PendulumParams()
        target_e = -12.0
        w1 = pa.solve_iso_energy_omega1(0.4, -0.5, target_e, params)
        self.assertIsNotNone(w1)
        assert w1 is not None
        _, _, e_check = pa.compute_energy(0.0, 0.4, w1, -0.5, params)
        self.assertAlmostEqual(e_check, target_e, places=10)

        # Inaccessible energy below V_min returns None
        self.assertIsNone(pa.solve_iso_energy_omega1(0.0, 0.0, params.v_min - 1.0, params))

    def test_phase_atlas_flip_and_ftle(self) -> None:
        params = pa.PendulumParams()
        res_flip = pa.compute_phase_atlas(params, width=16, height=12, t_max=5.0, dt=0.025, metric="flip")
        self.assertEqual(len(res_flip.grid), 12)
        self.assertEqual(len(res_flip.grid[0]), 16)
        self.assertGreater(res_flip.forbidden_count, 20)
        self.assertGreater(res_flip.flipped_count, 20)
        # Center cell near (0, 0) must be energetically forbidden (-2.0)
        self.assertEqual(res_flip.grid[6][8], -2.0)

        res_ftle = pa.compute_phase_atlas(params, width=10, height=8, t_max=4.0, dt=0.025, metric="lyapunov")
        self.assertEqual(len(res_ftle.grid), 8)
        self.assertGreater(max(max(r) for r in res_ftle.raw_grid), 0.2)


class TestRenderingAndCLI(unittest.TestCase):
    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), *args],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

    def test_presets_subcommand(self) -> None:
        proc = self._run_cli("presets", "-v", "--no-color")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for name in ("regular", "antisym", "beats", "mixed", "edge", "chaos", "inverted", "whip"):
            self.assertIn(name, proc.stdout)

    def test_render_and_svg_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            svg_path = Path(tmp) / "traj.svg"
            proc = self._run_cli(
                "render", "beats", "--time", "4", "--cols", "40", "--rows", "14",
                "--no-color", "--svg", str(svg_path), "--svg-theme", "parchment",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertNotIn("\x1b[", proc.stdout)
            self.assertTrue(svg_path.exists())
            svg_txt = svg_path.read_text(encoding="utf-8")
            self.assertIn("<svg", svg_txt)
            self.assertIn("<polyline", svg_txt)

    def test_butterfly_cli_and_csv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            svg_path = Path(tmp) / "bf.svg"
            proc = self._run_cli(
                "butterfly", "chaos", "--time", "6", "--cols", "30", "--rows", "12",
                "--no-color", "--svg", str(svg_path),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertNotIn("\x1b[", proc.stdout)
            self.assertIn("lambda_max=", proc.stdout)
            self.assertTrue(svg_path.exists())

            proc_csv = self._run_cli("butterfly", "chaos", "--time", "3", "--every", "10", "--csv")
            self.assertEqual(proc_csv.returncode, 0, proc_csv.stderr)
            rows = list(csv.DictReader(io.StringIO(proc_csv.stdout)))
            self.assertGreater(len(rows), 20)
            self.assertIn("log10_sep", rows[0])

    def test_poincare_and_phase_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p_svg = Path(tmp) / "poincare.svg"
            ph_svg = Path(tmp) / "phase.svg"
            proc_p = self._run_cli(
                "poincare", "mixed", "--orbits", "4", "--time", "20", "--no-color", "--svg", str(p_svg)
            )
            self.assertEqual(proc_p.returncode, 0, proc_p.stderr)
            self.assertTrue(p_svg.exists())

            proc_csv = self._run_cli("poincare", "beats", "--orbits", "2", "--time", "15", "--csv")
            self.assertEqual(proc_csv.returncode, 0, proc_csv.stderr)
            rows = list(csv.DictReader(io.StringIO(proc_csv.stdout)))
            self.assertGreater(len(rows), 5)
            self.assertIn("p2", rows[0])

            proc_ph = self._run_cli(
                "phase", "antisym", "--axes", "p1,p2", "--time", "5", "--no-color", "--svg", str(ph_svg)
            )
            self.assertEqual(proc_ph.returncode, 0, proc_ph.stderr)
            self.assertTrue(ph_svg.exists())

    def test_atlas_ppm_and_metrics_csv(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ppm_path = Path(tmp) / "atlas.ppm"
            proc_a = self._run_cli(
                "atlas", "--width", "20", "--height", "16", "--time", "4",
                "--ppm", str(ppm_path), "--scale", "2", "--no-color",
            )
            self.assertEqual(proc_a.returncode, 0, proc_a.stderr)
            self.assertTrue(ppm_path.exists())
            raw = ppm_path.read_bytes()
            self.assertTrue(raw.startswith(b"P6\n40 32\n255\n"))
            header_end = raw.index(b"255\n") + 4
            self.assertEqual(len(raw) - header_end, 40 * 32 * 3)

            proc_m = self._run_cli("metrics", "whip", "--time", "3", "--every", "10", "--csv")
            self.assertEqual(proc_m.returncode, 0, proc_m.stderr)
            rows = list(csv.DictReader(io.StringIO(proc_m.stdout)))
            self.assertGreater(len(rows), 30)
            self.assertIn("kinetic", rows[0])
            self.assertIn("energy_err", rows[0])


if __name__ == "__main__":
    unittest.main()
