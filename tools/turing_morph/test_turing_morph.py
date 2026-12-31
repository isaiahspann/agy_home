#!/usr/bin/env python3
"""Unit and CLI integration test suite for turing-morph."""

from __future__ import annotations

import csv
import io
import math
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT_PATH = os.path.join(SCRIPT_DIR, "turing_morph.py")
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import turing_morph as tm  # noqa: E402


class TestGrayScottCore(unittest.TestCase):
    def test_bounds_and_determinism(self) -> None:
        sim_a = tm.GrayScottSim(width=32, height=24, f=0.0545, k=0.0620)
        sim_a.seed("spots", rng_seed=123)
        sim_a.step(200)

        sim_b = tm.GrayScottSim(width=32, height=24, f=0.0545, k=0.0620)
        sim_b.seed("spots", rng_seed=123)
        sim_b.step(200)

        sim_c = tm.GrayScottSim(width=32, height=24, f=0.0545, k=0.0620)
        sim_c.seed("spots", rng_seed=999)
        sim_c.step(200)

        fa = sim_a.extract_field("v")
        fb = sim_b.extract_field("v")
        fc = sim_c.extract_field("v")

        self.assertEqual(fa, fb, "Same seed must produce identical field")
        self.assertNotEqual(fa, fc, "Different seeds should diverge")
        for row in fa:
            for val in row:
                self.assertGreaterEqual(val, 0.0)
                self.assertLessEqual(val, 1.0)
                self.assertFalse(math.isnan(val))

    def test_all_seed_modes_and_stencils_and_boundaries(self) -> None:
        for mode in tm.SEED_MODES:
            sim = tm.GrayScottSim(width=28, height=22, f=0.037, k=0.060)
            sim.seed(mode=mode, rng_seed=7)
            sim.step(10)
            m = tm.compute_metrics(sim)
            self.assertGreater(m.v_max, 0.01, f"Seed mode {mode!r} produced empty V")

        for stencil in ("9pt", "5pt"):
            for boundary in ("wrap", "reflect"):
                sim = tm.GrayScottSim(
                    width=24, height=20, f=0.0545, k=0.0620,
                    stencil=stencil, boundary=boundary,
                )
                sim.seed("center", rng_seed=11)
                sim.step(40)
                self.assertEqual(sim.step_count, 40)
                for field in ("v", "u", "grad"):
                    g = sim.extract_field(field)
                    self.assertEqual(len(g), 20)
                    self.assertEqual(len(g[0]), 24)

    def test_cfl_stability_check(self) -> None:
        safe = tm.GrayScottSim(width=16, height=16, du=1.0, dv=0.5, dt=1.0, stencil="9pt")
        self.assertLess(safe.cfl_ratio(), 1.0)
        unsafe = tm.GrayScottSim(width=16, height=16, du=1.5, dv=0.5, dt=1.2, stencil="5pt")
        self.assertGreaterEqual(unsafe.cfl_ratio(), 1.0)

    def test_invalid_inputs_raise(self) -> None:
        with self.assertRaises(ValueError):
            tm.GrayScottSim(width=4, height=4)
        with self.assertRaises(ValueError):
            tm.GrayScottSim(width=16, height=16, stencil="7pt")
        with self.assertRaises(ValueError):
            tm.GrayScottSim(width=16, height=16, boundary="open")
        sim = tm.GrayScottSim(width=16, height=16)
        with self.assertRaises(ValueError):
            sim.seed("nonexistent")

    def test_all_presets_alive_at_standard_grid(self) -> None:
        # Verify every curated preset produces living non-extinct structure
        for name, p in tm.PRESETS.items():
            sim = tm.GrayScottSim(width=48, height=36, f=p.f, k=p.k, du=0.60, dv=0.30)
            sim.seed(mode=p.seed_mode, rng_seed=42)
            sim.step(600, track_delta=True)
            m = tm.compute_metrics(sim)
            self.assertGreater(m.v_max, 0.10, f"Preset {name!r} went extinct (Vmax={m.v_max})")
            self.assertGreater(m.v_std, 0.005, f"Preset {name!r} collapsed to uniform")

    def test_spatial_fk_atlas_simulation(self) -> None:
        w, h = 36, 28
        f_grid = [[0.060 - 0.040 * (y / (h - 1))] * w for y in range(h)]
        k_grid = [[0.050 + 0.016 * (x / (w - 1)) for x in range(w)] for _ in range(h)]
        sim = tm.GrayScottSim(
            width=w, height=h, du=0.60, dv=0.30,
            boundary="reflect", f_grid=f_grid, k_grid=k_grid,
        )
        sim.seed_atlas(rng_seed=42)
        sim.step(300)
        m = tm.compute_metrics(sim)
        self.assertGreater(m.v_max, 0.15)
        self.assertGreater(m.v_std, 0.02)


class TestMorphometryAndMath(unittest.TestCase):
    def test_wavelength_exact_on_synthetic_sinusoid(self) -> None:
        # On a periodic grid of width 64, sin(2*pi*x / 16) has exact wavelength 16.0
        w, h = 64, 32
        target_lambda = 16.0
        sim = tm.GrayScottSim(width=w, height=h, boundary="wrap")
        for y in range(1, h + 1):
            for x in range(1, w + 1):
                sim.v[y][x] = 0.25 + 0.12 * math.sin(2.0 * math.pi * (x - 1) / target_lambda)
                sim.u[y][x] = 0.60
        m = tm.compute_metrics(sim)
        # Central-difference discrete derivative introduces small O((2pi/L)^2 / 6) factor
        self.assertAlmostEqual(m.wavelength, target_lambda, delta=0.6)
        self.assertAlmostEqual(m.v_mean, 0.25, places=5)

    def test_extinct_field_metrics_safe(self) -> None:
        sim = tm.GrayScottSim(width=16, height=16)
        m = tm.compute_metrics(sim)
        self.assertEqual(m.v_max, 0.0)
        self.assertEqual(m.wavelength, 0.0)
        self.assertEqual(m.regime_hint, "extinct")

    def test_turing_stability_subcritical_and_supercritical(self) -> None:
        # Mitosis is strictly subcritical (F < 4*(F+k)^2)
        rep_mit = tm.analyze_turing_stability(f=0.0367, k=0.0649)
        self.assertFalse(rep_mit.has_nontrivial_eq)
        self.assertLess(rep_mit.discriminant, 0.0)

        # Coral is supercritical with positive Turing-Hopf dispersion dome
        rep_cor = tm.analyze_turing_stability(f=0.0545, k=0.0620)
        self.assertTrue(rep_cor.has_nontrivial_eq)
        self.assertIsNotNone(rep_cor.u_minus)
        self.assertIsNotNone(rep_cor.v_minus)
        assert rep_cor.u_minus is not None and rep_cor.v_minus is not None
        # Verify equilibrium equations: -U*V^2 + F*(1-U) = 0 and U*V^2 - (F+k)*V = 0
        f, k = 0.0545, 0.0620
        res_u = -rep_cor.u_minus * rep_cor.v_minus ** 2 + f * (1.0 - rep_cor.u_minus)
        res_v = rep_cor.u_minus * rep_cor.v_minus ** 2 - (f + k) * rep_cor.v_minus
        self.assertAlmostEqual(res_u, 0.0, places=9)
        self.assertAlmostEqual(res_v, 0.0, places=9)
        self.assertIsNotNone(rep_cor.wavelength_star)
        assert rep_cor.wavelength_star is not None
        self.assertGreater(rep_cor.wavelength_star, 10.0)
        self.assertLess(rep_cor.wavelength_star, 25.0)

        # Pure Turing point (tr(J) < 0 at q=0, positive growth at q* > 0)
        rep_tur = tm.analyze_turing_stability(f=0.072, k=0.062, du=1.0, dv=0.5)
        self.assertTrue(rep_tur.has_nontrivial_eq)
        self.assertFalse(rep_tur.hopf_unstable)
        self.assertTrue(rep_tur.turing_unstable)


class TestRenderersAndExporters(unittest.TestCase):
    def _gaussian_grid(self, w: int = 24, h: int = 20) -> list[list[float]]:
        cx, cy = w * 0.5, h * 0.5
        return [
            [math.exp(-((x - cx) ** 2 + (y - cy) ** 2) / 22.0) for x in range(w)]
            for y in range(h)
        ]

    def test_terminal_renderers(self) -> None:
        grid = self._gaussian_grid(20, 16)
        hb_color = tm.render_halfblock(grid, cmap="biolum", use_color=True)
        self.assertEqual(len(hb_color), 8)
        self.assertIn("\x1b[38;2;", hb_color[0])
        self.assertIn("▀", hb_color[0])

        hb_nocolor = tm.render_halfblock(grid, use_color=False)
        self.assertEqual(len(hb_nocolor), 8)
        self.assertNotIn("\x1b[", hb_nocolor[0])

        br = tm.render_braille(grid, cmap="coral", use_color=False)
        self.assertEqual(len(br), 4)
        self.assertEqual(len(br[0]), 10)
        for ch in br[1]:
            self.assertGreaterEqual(ord(ch), 0x2800)
            self.assertLessEqual(ord(ch), 0x28FF)

        # Flat zero grid must not raise
        flat = [[0.0] * 12 for _ in range(10)]
        self.assertEqual(len(tm.render_ascii(flat)), 5)

    def test_marching_squares_and_svg_export(self) -> None:
        grid = self._gaussian_grid(24, 20)
        polys = tm.extract_marching_squares(grid, level=0.5)
        self.assertEqual(len(polys), 1, "Single Gaussian peak should yield one stitched contour loop")
        loop = polys[0]
        self.assertGreater(len(loop), 12)
        # Closed loop: first and last point should coincide
        self.assertAlmostEqual(loop[0][0], loop[-1][0], places=3)
        self.assertAlmostEqual(loop[0][1], loop[-1][1], places=3)

        with tempfile.TemporaryDirectory() as td:
            for theme in tm.SVG_THEMES:
                svg_path = os.path.join(td, f"plate_{theme}.svg")
                n_paths = tm.export_svg(grid, svg_path, title="Test", theme=theme)
                self.assertGreaterEqual(n_paths, 4)
                root = ET.parse(svg_path).getroot()
                self.assertTrue(root.tag.endswith("svg"))

    def test_ppm_export_binary_format(self) -> None:
        grid = self._gaussian_grid(14, 10)
        with tempfile.TemporaryDirectory() as td:
            for scale in (1, 3):
                ppm_path = os.path.join(td, f"out_{scale}.ppm")
                ow, oh = tm.export_ppm(grid, ppm_path, cmap="thermal", scale=scale)
                self.assertEqual((ow, oh), (14 * scale, 10 * scale))
                with open(ppm_path, "rb") as fp:
                    data = fp.read()
                header = f"P6\n{ow} {oh}\n255\n".encode("ascii")
                self.assertTrue(data.startswith(header))
                self.assertEqual(len(data) - len(header), ow * oh * 3)


class TestCLISubcommands(unittest.TestCase):
    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-B", SCRIPT_PATH, *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_presets_and_probe_cli(self) -> None:
        r1 = self._run("presets", "-v")
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertIn("mitosis", r1.stdout)
        self.assertIn("coral", r1.stdout)

        r2 = self._run("probe", "coral")
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertIn("Dispersion Relation", r2.stdout)

    def test_render_with_ppm_and_svg_cli(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ppm = os.path.join(td, "c.ppm")
            svg = os.path.join(td, "c.svg")
            r = self._run(
                "render", "coral", "-W", "36", "-H", "28", "-n", "300",
                "--no-color", "--ppm", ppm, "--ppm-scale", "2", "--svg", svg,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("turing-morph [coral]", r.stdout)
            self.assertTrue(os.path.isfile(ppm))
            self.assertTrue(os.path.isfile(svg))

    def test_atlas_gallery_compare_metrics_csv_cli(self) -> None:
        r_atl = self._run("atlas", "-W", "36", "-H", "24", "-n", "200", "--no-color")
        self.assertEqual(r_atl.returncode, 0, r_atl.stderr)
        self.assertIn("Pearson (F, k)", r_atl.stdout)

        r_gal = self._run(
            "gallery", "mitosis,coral", "--cols", "2",
            "--tile-width", "24", "--tile-height", "20", "-n", "200", "--no-color",
        )
        self.assertEqual(r_gal.returncode, 0, r_gal.stderr)
        self.assertIn("mitosis", r_gal.stdout)
        self.assertIn("coral", r_gal.stdout)

        r_cmp = self._run(
            "compare", "spots", "holes", "-W", "28", "-H", "22", "-n", "250", "--no-color",
        )
        self.assertEqual(r_cmp.returncode, 0, r_cmp.stderr)
        self.assertIn("Delta (B-A)", r_cmp.stdout)

        r_csv = self._run(
            "metrics", "mitosis", "-W", "28", "-H", "22", "-n", "200", "--every", "50", "--csv",
        )
        self.assertEqual(r_csv.returncode, 0, r_csv.stderr)
        rows = list(csv.DictReader(io.StringIO(r_csv.stdout)))
        self.assertEqual(len(rows), 5)  # step 0, 50, 100, 150, 200
        self.assertEqual(rows[-1]["step"], "200")
        self.assertIn("grad_energy", rows[0])
        self.assertIn("wavelength", rows[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
