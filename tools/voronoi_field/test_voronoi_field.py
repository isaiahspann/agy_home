#!/usr/bin/env python3
"""Unit & CLI verification suite for voronoi-field."""

import csv
import io
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voronoi_field as vf

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "voronoi_field.py")


class TestVoronoiGeometry(unittest.TestCase):
    def test_exact_square_partition_and_gersho_constant(self):
        # 4x4 regular square grid on [0, 1]^2 -> exact 16 squares of area 1/16, G2 = 1/12
        sites = [( (i + 0.5) / 4.0, (j + 0.5) / 4.0 ) for i in range(4) for j in range(4)]
        cells = vf.compute_voronoi_cells(sites, 1.0, 1.0)
        self.assertEqual(len(cells), 16)
        total_area = sum(c.area for c in cells)
        self.assertAlmostEqual(total_area, 1.0, places=10)
        for c in cells:
            self.assertAlmostEqual(c.area, 1.0 / 16.0, places=10)
            self.assertAlmostEqual(c.iso_q, math.pi / 4.0, places=9)
            self.assertEqual(c.valence, 4)
        st = vf.evaluate_stats(0, cells, 1.0, 1.0)
        self.assertAlmostEqual(st.g2, vf.SQUARE_G2, places=10)

    def test_parallel_axis_theorem_for_second_moment(self):
        # Verify exact triangle-fan I(p) == I(centroid) + A * ||p - centroid||^2
        poly = [(0.1, 0.2), (0.8, 0.15), (0.95, 0.65), (0.55, 0.9), (0.15, 0.7)]
        site = (0.37, 0.41)
        area, _, centroid, i_site, _ = vf.compute_polygon_geometry(poly, site)
        _, _, _, i_centroid, _ = vf.compute_polygon_geometry(poly, centroid)
        d2 = (site[0] - centroid[0]) ** 2 + (site[1] - centroid[1]) ** 2
        self.assertAlmostEqual(i_site, i_centroid + area * d2, places=12)

    def test_area_conservation_random_sites(self):
        sites, weights = vf.generate_initial_sites("random", 40, 1.3333, 1.0, seed=99)
        cells = vf.compute_voronoi_cells(sites, 1.3333, 1.0, weights)
        self.assertAlmostEqual(sum(c.area for c in cells), 1.3333, places=9)

    def test_lloyd_strict_energy_monotonicity(self):
        # Lloyd's algorithm on uniform density must monotonically decrease exact quantization energy
        sites, weights = vf.generate_initial_sites("random", 36, 1.2, 1.0, seed=123)
        _, _, history, _ = vf.run_lloyd_relaxation(sites, weights, 1.2, 1.0, iters=20)
        self.assertEqual(len(history), 21)
        for k in range(len(history) - 1):
            self.assertLessEqual(
                history[k + 1].energy,
                history[k].energy + 1e-12,
                f"Energy increased at iter {k+1}: {history[k].energy} -> {history[k+1].energy}",
            )
        # Significant relaxation toward Gersho's hex optimum
        self.assertLess(history[-1].energy, history[0].energy * 0.65)
        self.assertLess(history[-1].g2, 0.095)
        self.assertGreater(history[-1].mean_iso_q, history[0].mean_iso_q)

    def test_laguerre_power_diagram_area_and_dominance(self):
        # Large-weight site expands into neighbor's half-plane while conserving total domain area
        sites = [(0.3, 0.5), (0.7, 0.5)]
        cells_eq = vf.compute_voronoi_cells(sites, 1.0, 1.0, weights=[0.0, 0.0])
        cells_pw = vf.compute_voronoi_cells(sites, 1.0, 1.0, weights=[0.12, 0.0])
        self.assertAlmostEqual(sum(c.area for c in cells_pw), 1.0, places=10)
        self.assertAlmostEqual(cells_eq[0].area, 0.5, places=10)
        # Analytical bisector: 2*(0.4)*x <= (0.49 - 0.09) + 0.12 = 0.52 => x <= 0.65
        self.assertAlmostEqual(cells_pw[0].area, 0.65, places=10)
        self.assertAlmostEqual(cells_pw[1].area, 0.35, places=10)

    def test_delaunay_euler_and_empty_circumcircle_all_presets(self):
        # Verify Bowyer-Watson triangulation has V - E + F = 1 and 0 empty-circumcircle violations
        for name in ("honeycomb", "sunflower", "crystal-defect", "stained-glass", "basalt"):
            sc = vf.build_scene(name, n_sites=32, iters=3, need_delaunay=True)
            dl = sc["delaunay"]
            self.assertEqual(dl.euler_chi, 1, f"{name}: Euler chi != 1")
            self.assertEqual(dl.circumcircle_violations, 0, f"{name}: circumcircle violation")
            # Every interior Voronoi neighbor edge must be a valid Delaunay edge
            dl_edges = set(dl.edges)
            for c in sc["cells"]:
                for nb in c.interior_neighbors:
                    edge = (c.site_idx, nb) if c.site_idx < nb else (nb, c.site_idx)
                    self.assertIn(edge, dl_edges, f"{name}: Voronoi edge {edge} missing from Delaunay")

    def test_weighted_stippling_concentrates_in_high_density(self):
        density = vf.DensityField("radial", 1.2, 1.0, gw=64, gh=48)
        sites, weights = vf.generate_initial_sites("random", 50, 1.2, 1.0, seed=7)
        cx, cy = 0.6, 0.5
        r_before = sum(math.hypot(x - cx, y - cy) for x, y in sites) / len(sites)
        d_before = sum(density.sample(x, y) for x, y in sites) / len(sites)
        final_sites, _, hist, _ = vf.run_lloyd_relaxation(sites, weights, 1.2, 1.0, iters=18, density=density)
        r_after = sum(math.hypot(x - cx, y - cy) for x, y in final_sites) / len(final_sites)
        d_after = sum(density.sample(x, y) for x, y in final_sites) / len(final_sites)
        # Sites migrate inward toward the Gaussian peak, increasing sampled density & lowering weighted energy
        self.assertLess(r_after, r_before * 0.90)
        self.assertGreater(d_after, d_before * 1.10)
        self.assertLess(hist[-1].energy, hist[0].energy * 0.80)

    def test_pnm_image_density_loader(self):
        # Create a tiny P5 PGM image with a bright/dark vertical split and verify density loading
        with tempfile.TemporaryDirectory() as td:
            pgm_path = os.path.join(td, "test.pgm")
            w, h = 24, 16
            pixels = bytearray()
            for y in range(h):
                for x in range(w):
                    pixels.append(10 if x < w // 2 else 245)  # Left dark -> high density when invert=True
            with open(pgm_path, "wb") as f:
                f.write(f"P5\n{w} {h}\n255\n".encode("ascii"))
                f.write(pixels)
            df = vf.DensityField.from_pnm(pgm_path, 1.5, 1.0, invert=True)
            self.assertGreater(df.sample(0.25, 0.5), df.sample(1.25, 0.5) * 5.0)

    def test_topological_charge_conservation_crystal_defect(self):
        sc = vf.build_scene("crystal-defect")
        hist = sc["stats"].valence_hist
        # Interior topological charge sum (6 - n) * count == 0 for Stone-Wales 5-7 dipoles
        charge = sum((6 - k) * v for k, v in hist.items())
        self.assertEqual(charge, 0)
        self.assertGreater(hist.get(6, 0), 20)
        self.assertGreater(hist.get(5, 0), 0)
        self.assertGreater(hist.get(7, 0), 0)


class TestVoronoiCLI(unittest.TestCase):
    def _run(self, *args):
        return subprocess.run(
            [sys.executable, "-B", SCRIPT, *args],
            capture_output=True, text=True, check=True,
        )

    def test_cli_presets_verbose(self):
        res = self._run("presets", "-v")
        self.assertIn("honeycomb", res.stdout)
        self.assertIn("stipple-moon", res.stdout)
        self.assertIn("crystal-defect", res.stdout)

    def test_cli_render_json_ppm_svg_all_themes(self):
        with tempfile.TemporaryDirectory() as td:
            ppm = os.path.join(td, "hc.ppm")
            svg = os.path.join(td, "hc.svg")
            res = self._run(
                "render", "honeycomb", "--sites", "24", "--iters", "8",
                "--ppm", ppm, "--ppm-scale", "2",
                "--svg", svg, "--svg-theme", "parchment", "--json",
            )
            data = json.loads(res.stdout)
            self.assertEqual(data["preset"], "honeycomb")
            self.assertEqual(data["stats"]["active_cells"], 24)
            self.assertTrue(os.path.exists(ppm) and os.path.getsize(ppm) > 500)
            with open(ppm, "rb") as f:
                self.assertTrue(f.read(3) == b"P6\n")
            with open(svg, "r", encoding="utf-8") as f:
                txt = f.read()
            self.assertIn("<svg", txt)
            self.assertIn("<polygon", txt)
            self.assertIn("#f5efe1", txt)  # parchment background

    def test_cli_render_modes_and_metrics(self):
        # Braille mode on dual, ASCII mode on Manhattan L1, and Chebyshev L_inf
        r1 = self._run("render", "sunflower", "--sites", "24", "--mode", "braille")
        self.assertTrue(any(0x2800 <= ord(ch) <= 0x28FF for ch in r1.stdout))
        r2 = self._run("render", "manhattan", "--sites", "16", "--mode", "ascii", "--width", "32", "--height", "24")
        self.assertIn("metric=l1", r2.stdout)
        r3 = self._run("render", "manhattan", "--sites", "16", "--metric", "linf", "--json")
        self.assertEqual(json.loads(r3.stdout)["metric"], "linf")

    def test_cli_relax_dual_compare_gallery(self):
        with tempfile.TemporaryDirectory() as td:
            svg_r = os.path.join(td, "relax.svg")
            svg_d = os.path.join(td, "dual.svg")
            svg_c = os.path.join(td, "compare.svg")
            svg_g = os.path.join(td, "gallery.svg")

            r_relax = self._run("relax", "honeycomb", "--sites", "20", "--steps", "0,2,8", "--svg", svg_r)
            self.assertIn("G2/G_hex", r_relax.stdout)
            self.assertTrue(os.path.exists(svg_r))

            r_dual = self._run("dual", "sunflower", "--sites", "24", "--circumcircles", "--svg", svg_d, "--svg-theme", "blueprint")
            self.assertIn("violations = 0 (EXACT)", r_dual.stdout)
            self.assertIn("V - E + F = 1", r_dual.stdout)
            self.assertTrue(os.path.exists(svg_d))

            r_cmp = self._run("compare", "honeycomb", "honeycomb", "--sites", "18", "--iters", "0", "--iters-b", "10", "--svg", svg_c)
            self.assertIn("Compare honeycomb vs honeycomb", r_cmp.stdout)
            self.assertTrue(os.path.exists(svg_c))

            r_gal = self._run("gallery", "honeycomb,manhattan,power", "--tile-width", "20", "--tile-height", "16", "--svg", svg_g)
            self.assertIn("Gallery (3 presets)", r_gal.stdout)
            self.assertTrue(os.path.exists(svg_g))

    def test_cli_metrics_csv_and_cells_csv(self):
        r_csv = self._run("metrics", "honeycomb", "--sites", "20", "--iters", "6", "--csv")
        rows = list(csv.DictReader(io.StringIO(r_csv.stdout)))
        self.assertEqual(len(rows), 7)
        self.assertLess(float(rows[-1]["energy"]), float(rows[0]["energy"]))

        r_cells = self._run("metrics", "power", "--sites", "20", "--iters", "2", "--cells-csv")
        crows = list(csv.DictReader(io.StringIO(r_cells.stdout)))
        self.assertEqual(len(crows), 20)
        self.assertIn("valence", crows[0])

    def test_cli_custom_image_stippling(self):
        with tempfile.TemporaryDirectory() as td:
            pgm = os.path.join(td, "spot.pgm")
            svg = os.path.join(td, "spot.svg")
            w, h = 32, 24
            pix = bytearray()
            for y in range(h):
                for x in range(w):
                    r = math.hypot((x - w / 2) / (w / 2), (y - h / 2) / (h / 2))
                    pix.append(20 if r < 0.45 else 240)
            with open(pgm, "wb") as f:
                f.write(f"P5\n{w} {h}\n255\n".encode("ascii"))
                f.write(pix)
            res = self._run(
                "render", "stipple-moon", "--image", pgm, "--sites", "40", "--iters", "6",
                "--svg", svg, "--json",
            )
            data = json.loads(res.stdout)
            self.assertEqual(data["stats"]["active_cells"], 40)
            self.assertTrue(os.path.exists(svg))


if __name__ == "__main__":
    unittest.main(verbosity=2)
