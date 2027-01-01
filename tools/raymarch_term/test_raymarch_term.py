#!/usr/bin/env python3
"""Unit and CLI test suite for raymarch-term v1.0."""

import csv
import io
import json
import math
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT_PATH = os.path.join(SCRIPT_DIR, "raymarch_term.py")
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import raymarch_term as rt  # noqa: E402


class TestSDFMath(unittest.TestCase):
    """Exactness of SDF primitives, Eikonal condition, CSG, and smin."""

    def test_primitive_exactness_and_eikonal(self) -> None:
        # Sphere: exact distance & unit gradient everywhere away from origin
        self.assertAlmostEqual(rt.sd_sphere(3.0, 4.0, 0.0, 2.0), 3.0, places=9)
        self.assertAlmostEqual(rt.sd_sphere(0.0, 0.0, 0.0, 1.5), -1.5, places=9)

        # Box: interior, face, edge, and corner distances
        self.assertAlmostEqual(rt.sd_box(0.0, 0.0, 0.0, 1.0, 2.0, 3.0), -1.0, places=9)
        self.assertAlmostEqual(rt.sd_box(2.0, 0.0, 0.0, 1.0, 1.0, 1.0), 1.0, places=9)
        self.assertAlmostEqual(
            rt.sd_box(2.0, 2.0, 2.0, 1.0, 1.0, 1.0), math.sqrt(3.0), places=9
        )

        # Torus: on center ring & outer rim
        self.assertAlmostEqual(rt.sd_torus(1.0, 0.0, 0.0, 1.0, 0.25), -0.25, places=9)
        self.assertAlmostEqual(rt.sd_torus(1.25, 0.0, 0.0, 1.0, 0.25), 0.0, places=9)

        # Capsule: endpoint and midpoint
        self.assertAlmostEqual(
            rt.sd_capsule(0.0, 0.5, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.2),
            -0.2,
            places=9,
        )
        self.assertAlmostEqual(
            rt.sd_capsule(0.5, 0.5, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.2),
            0.3,
            places=9,
        )

        # Cylinder along Y
        self.assertAlmostEqual(rt.sd_cylinder_y(0.0, 0.0, 0.0, 1.0, 2.0), -1.0, places=9)
        self.assertAlmostEqual(rt.sd_cylinder_y(1.0, 0.0, 0.0, 1.0, 2.0), 0.0, places=9)

    def test_smin_bounds_and_continuity(self) -> None:
        # smin(a, b, k) <= min(a, b) and equals min(a, b) when |a - b| >= k
        for a, b, k in [
            (0.5, 0.5, 0.4),
            (0.2, 0.4, 0.5),
            (-0.1, 0.3, 0.6),
            (0.1, 1.5, 0.4),
        ]:
            sm = rt.smin(a, b, k)
            self.assertLessEqual(sm, min(a, b) + 1e-12)
            self.assertGreaterEqual(sm, min(a, b) - 0.25 * k - 1e-12)
            if abs(a - b) >= k:
                self.assertAlmostEqual(sm, min(a, b), places=10)
        # Symmetry
        self.assertAlmostEqual(rt.smin(0.23, 0.51, 0.6), rt.smin(0.51, 0.23, 0.6), places=12)
        # Exact value at a == b: a - k/4
        self.assertAlmostEqual(rt.smin(0.3, 0.3, 0.8), 0.3 - 0.2, places=12)
        # Blend factor at equality is 0.5
        d, t = rt.smin_blend(0.4, 0.4, 0.6)
        self.assertAlmostEqual(d, 0.25, places=12)
        self.assertAlmostEqual(t, 0.5, places=12)

    def test_tetrahedron_normal_unit_sphere(self) -> None:
        # Construct minimal unit-sphere scene to verify 4-tap tetrahedron normal
        sphere_scene = rt.ScenePreset(
            name="unit_sphere",
            title="Unit Sphere",
            category="test",
            summary="Test sphere",
            formula="|p|-1",
            default_yaw=0.0,
            default_pitch=0.0,
            default_dist=3.0,
            target=(0.0, 0.0, 0.0),
            fov=40.0,
            light_dir=(0.0, 1.0, 0.0),
            bg_top=(0.0, 0.0, 0.0),
            bg_bot=(0.0, 0.0, 0.0),
            has_floor=False,
            floor_y=-10.0,
            floor_reflect=0.0,
            bound_center=(0.0, 0.0, 0.0),
            bound_radius=1.1,
            step_scale=1.0,
            default_smooth_k=0.0,
            sdf_hero=lambda x, y, z, sk: (rt.sd_sphere(x, y, z, 1.0), 1),
            material_fn=lambda x, y, z, m, sk: rt.Material((1.0, 1.0, 1.0)),
        )
        for p in [(1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.57735, 0.57735, 0.57735)]:
            px, py, pz = rt.normalize3(*p)
            nx, ny, nz = rt.estimate_normal(sphere_scene, px, py, pz, 0.0)
            self.assertAlmostEqual(nx, px, places=5)
            self.assertAlmostEqual(ny, py, places=5)
            self.assertAlmostEqual(nz, pz, places=5)

    def test_all_presets_lipschitz_safe_and_visible(self) -> None:
        self.assertEqual(len(rt.PRESET_ORDER), 10)
        for name in rt.PRESET_ORDER:
            sc = rt.PRESETS[name]
            ek = rt.audit_eikonal_3d(sc, grid_n=9)
            self.assertGreater(
                ek["lipschitz_safe"],
                0.5,
                f"Preset {name} exceeded Lipschitz bound: shell_max={ek['shell_grad_max']:.3f} * step_scale={sc.step_scale}",
            )
            res = rt.render_frame(sc, width=24, height=18, shadows=False, reflect=False)
            self.assertGreater(
                res.stats["hero_frac"],
                0.08,
                f"Preset {name} hero sculpture barely visible ({res.stats['hero_frac']:.3f})",
            )

    def test_bounding_sphere_preserves_hero_hits(self) -> None:
        # On a no-floor scene (saturn) and a floor scene (csg), hero hits must agree
        for name in ("saturn", "csg", "menger"):
            sc = rt.PRESETS[name]
            r_fast = rt.render_frame(sc, width=20, height=14, pass_name="depth", fast_bounds=True)
            r_slow = rt.render_frame(sc, width=20, height=14, pass_name="depth", fast_bounds=False)
            # Every pixel where slow hit within 8.0 units (hero sculpture) must match fast
            for df, ds in zip(r_fast.depth, r_slow.depth):
                if ds < 8.0:
                    self.assertAlmostEqual(df, ds, delta=0.025)

    def test_soft_shadows_darken_occluded_floor(self) -> None:
        sc = rt.PRESETS["csg"]
        # Directly beneath the floating CSG cube on the floor should be in shadow
        sh_under = rt.compute_soft_shadow(
            sc, -0.5, sc.floor_y + 0.02, -0.4, *sc.light_dir, sc.default_smooth_k
        )
        # Far outside on the sunlit side should be unoccluded
        sh_open = rt.compute_soft_shadow(
            sc, 3.0, sc.floor_y + 0.02, 3.0, *sc.light_dir, sc.default_smooth_k
        )
        self.assertLess(sh_under, 0.3)
        self.assertGreater(sh_open, 0.99)

    def test_ao_darker_in_crevices_than_exposed_surface(self) -> None:
        sc = rt.PRESETS["menger"]
        # Exposed exterior top corner vs deep 90-degree interior gallery corner
        ao_exposed = rt.compute_ao(sc, 0.8, 1.0, 0.8, 0.0, 1.0, 0.0, 0.0)
        ao_crevice = rt.compute_ao(
            sc, 0.0, 1.0 / 3.0, 1.0 / 3.0, 0.0, -0.70710678, -0.70710678, 0.0
        )
        self.assertGreater(ao_exposed, ao_crevice + 0.25)

    def test_slice_eikonal_and_marching_squares(self) -> None:
        sc = rt.PRESETS["csg"]
        sl = rt.compute_sdf_slice(sc, axis="y", offset=0.0, extent=1.8, width=40, height=32)
        self.assertAlmostEqual(sl.eikonal["grad_mean"], 1.0, delta=0.12)
        self.assertGreater(sl.eikonal["inside_frac"], 0.05)
        segs = rt.extract_marching_squares(sl.field, sl.width, sl.height, 0.0)
        self.assertGreater(len(segs), 30)

    def test_all_render_passes_and_modes(self) -> None:
        sc = rt.PRESETS["metaballs"]
        for p in ("shaded", "normal", "depth", "steps", "ao", "albedo", "edges"):
            res = rt.render_frame(sc, width=20, height=16, pass_name=p, shadows=False, reflect=False)
            self.assertEqual(len(res.rgb), 20 * 16)
            for mode in ("half", "braille", "ascii"):
                lines = rt.format_buffer(res.rgb, res.width, res.height, mode=mode, use_color=True)
                self.assertGreater(len(lines), 0)

    def test_ppm_and_svg_exports(self) -> None:
        sc = rt.PRESETS["gyroid"]
        res = rt.render_frame(sc, width=24, height=18, pass_name="shaded", shadows=False, reflect=False)
        sl = rt.compute_sdf_slice(sc, axis="y", offset=0.0, width=28, height=24)

        with tempfile.TemporaryDirectory() as tmp:
            ppm_path = os.path.join(tmp, "out.ppm")
            rt.write_ppm(ppm_path, res.rgb, res.width, res.height, scale=2)
            with open(ppm_path, "rb") as fh:
                raw = fh.read()
            header = f"P6\n{res.width * 2} {res.height * 2}\n255\n".encode("ascii")
            self.assertTrue(raw.startswith(header))
            self.assertEqual(len(raw) - len(header), (res.width * 2) * (res.height * 2) * 3)

            for theme in ("dark", "parchment", "light", "blueprint"):
                r_svg = os.path.join(tmp, f"render_{theme}.svg")
                rt.export_render_svg(r_svg, sc, res, pass_name="shaded", theme_name=theme)
                with open(r_svg, encoding="utf-8") as fh:
                    txt = fh.read()
                self.assertIn("<svg", txt)
                self.assertIn("</svg>", txt)
                self.assertIn("<rect", txt)

                s_svg = os.path.join(tmp, f"slice_{theme}.svg")
                rt.export_slice_svg(s_svg, sc, sl, theme_name=theme)
                with open(s_svg, encoding="utf-8") as fh:
                    stxt = fh.read()
                self.assertIn("<svg", stxt)
                self.assertIn("<path", stxt)
                self.assertIn("Eikonal", stxt)


class TestCLI(unittest.TestCase):
    """End-to-end CLI verification across all 7 subcommands."""

    def _run(self, *args: str) -> subprocess.CompletedProcess:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run(
            [sys.executable, "-B", SCRIPT_PATH, *args],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

    def test_presets_cli(self) -> None:
        cp = self._run("presets", "-v")
        self.assertEqual(cp.returncode, 0, cp.stderr)
        for name in rt.PRESET_ORDER:
            self.assertIn(name, cp.stdout)

    def test_render_json_ppm_svg_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ppm = os.path.join(tmp, "csg.ppm")
            svg = os.path.join(tmp, "csg.svg")
            cp = self._run(
                "render", "csg", "-W", "24", "-H", "18",
                "--ppm", ppm, "--svg", svg, "--svg-theme", "blueprint", "--json"
            )
            self.assertEqual(cp.returncode, 0, cp.stderr)
            data = json.loads(cp.stdout)
            self.assertEqual(data["preset"], "csg")
            self.assertGreater(data["stats"]["hit_frac"], 0.5)
            self.assertTrue(os.path.isfile(ppm))
            self.assertTrue(os.path.isfile(svg))

    def test_passes_compare_gallery_cli(self) -> None:
        cp1 = self._run("passes", "metaballs", "-W", "18", "-H", "14", "--no-color")
        self.assertEqual(cp1.returncode, 0, cp1.stderr)
        self.assertIn("[shaded]", cp1.stdout)
        self.assertIn("[normal]", cp1.stdout)

        cp2 = self._run(
            "compare", "metaballs", "metaballs",
            "--smooth-k", "0.02", "--smooth-k-b", "0.65",
            "-W", "18", "-H", "14", "--no-color"
        )
        self.assertEqual(cp2.returncode, 0, cp2.stderr)
        self.assertIn("k=0.02", cp2.stdout)
        self.assertIn("k=0.65", cp2.stdout)

        cp3 = self._run("gallery", "csg,menger,saturn", "-W", "16", "-H", "12", "--no-color")
        self.assertEqual(cp3.returncode, 0, cp3.stderr)
        self.assertIn("menger", cp3.stdout)
        self.assertIn("saturn", cp3.stdout)

    def test_slice_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            svg = os.path.join(tmp, "slice.svg")
            cp = self._run(
                "slice", "gyroid", "--axis", "z", "--offset", "0.1",
                "-W", "24", "-H", "20", "--svg", svg, "--json"
            )
            self.assertEqual(cp.returncode, 0, cp.stderr)
            data = json.loads(cp.stdout)
            self.assertEqual(data["axis"], "z")
            self.assertTrue(os.path.isfile(svg))

    def test_metrics_audit_orbit_and_ray_csv_cli(self) -> None:
        # 1. JSON 3D audit
        cp1 = self._run("metrics", "menger", "-W", "18", "-H", "14", "--grid-n", "9", "--json")
        self.assertEqual(cp1.returncode, 0, cp1.stderr)
        d1 = json.loads(cp1.stdout)
        self.assertAlmostEqual(d1["eikonal"]["grad_mean"], 1.0, delta=0.15)

        # 2. Orbit CSV for braille-scope / sonify
        cp2 = self._run("metrics", "torus-knot", "--orbit", "--steps", "8", "-W", "16", "-H", "12", "--csv")
        self.assertEqual(cp2.returncode, 0, cp2.stderr)
        rows = list(csv.DictReader(io.StringIO(cp2.stdout)))
        self.assertEqual(len(rows), 8)
        self.assertIn("mean_steps", rows[0])
        self.assertIn("mean_ao", rows[0])

        # 3. Single-ray sphere-trace convergence CSV
        cp3 = self._run("metrics", "csg", "--ray", "0.0,0.0", "--csv")
        self.assertEqual(cp3.returncode, 0, cp3.stderr)
        rrows = list(csv.DictReader(io.StringIO(cp3.stdout)))
        self.assertGreater(len(rrows), 2)
        # SDF should shrink down toward EPS_HIT at the final step
        self.assertLess(float(rrows[-1]["sdf"]), float(rrows[0]["sdf"]))


if __name__ == "__main__":
    unittest.main()
