#!/usr/bin/env python3
"""Unit and CLI tests for fluid-smoke (2D Stable Fluids Navier-Stokes studio)."""

from __future__ import annotations

import contextlib
import csv
import io
import json
import math
import os
import tempfile
import unittest

import fluid_smoke as fs


class TestFluidPhysics(unittest.TestCase):
    def test_helmholtz_hodge_projection_removes_divergence(self) -> None:
        sim = fs.FluidSim(width=36, height=28, bc="periodic", pressure_iters=24)
        # Seed a strongly divergent velocity field (radial source/sink)
        for y in range(1, sim.h + 1):
            r = y * sim.gw
            for x in range(1, sim.w + 1):
                sim.u[r + x] = math.sin(2.0 * math.pi * x / sim.w)
                sim.v[r + x] = math.sin(2.0 * math.pi * y / sim.h)
        sim._project(extra_iters=24)
        self.assertGreater(sim.last_div_before, 0.05)
        self.assertLess(sim.last_div_after, sim.last_div_before * 0.05)

    def test_taylor_green_analytical_viscous_decay(self) -> None:
        sim, _ = fs.build_simulation(
            "taylor-green", width=36, height=36, dt=0.30, visc=0.09, vorticity=0.0,
            advect="maccormack", pressure_iters=20,
        )
        m0 = sim.compute_metrics()
        # For square Taylor-Green, enstrophy / KE == k_x^2 + k_y^2 (up to discrete stencil)
        ratio0 = m0["enstrophy"] / m0["kinetic_energy"]
        self.assertAlmostEqual(ratio0, sim.tg_k2, delta=0.015 * sim.tg_k2 + 0.002)
        for _ in range(35):
            sim.step()
        m1 = sim.compute_metrics()
        self.assertIn("exact_ke", m1)
        self.assertLess(m1["kinetic_energy"], m0["kinetic_energy"])
        self.assertLess(m1["ke_rel_err"], 0.06)
        self.assertLess(m1["div_rms"], 1e-3)

    def test_solid_obstacle_impermeability_and_zero_dye_leak(self) -> None:
        sim, _ = fs.build_simulation("karman", width=44, height=26, pressure_iters=16)
        self.assertTrue(sim.has_obstacles)
        for _ in range(25):
            sim.step()
        solid_count = 0
        for y in range(1, sim.h + 1):
            r = y * sim.gw
            for x in range(1, sim.w + 1):
                i = r + x
                if sim.solid[i]:
                    solid_count += 1
                    self.assertEqual(sim.u[i], 0.0)
                    self.assertEqual(sim.v[i], 0.0)
                    self.assertEqual(sim.dye_a[i], 0.0)
                    self.assertEqual(sim.dye_b[i], 0.0)
        self.assertGreater(solid_count, 5)

    def test_maccormack_preserves_dye_peak_better_than_semilag(self) -> None:
        def run_advect(method: str) -> float:
            sim = fs.FluidSim(width=36, height=24, bc="periodic", dt=0.5, visc=0.0,
                              diff=0.0, vorticity=0.0, advect_method=method, pressure_iters=10)
            for y in range(1, sim.h + 1):
                r = y * sim.gw
                for x in range(1, sim.w + 1):
                    i = r + x
                    sim.u[i] = 1.2
                    sim.v[i] = 0.4
                    d2 = (x - 12.0) ** 2 + (y - 12.0) ** 2
                    sim.dye_a[i] = math.exp(-d2 / 6.0)
            for _ in range(18):
                sim.step()
            return max(sim.dye_a[y * sim.gw + x] for y in range(1, sim.h + 1) for x in range(1, sim.w + 1))

        peak_mc = run_advect("maccormack")
        peak_sl = run_advect("semilag")
        self.assertGreater(peak_mc, peak_sl + 0.08)

    def test_vorticity_confinement_boosts_enstrophy(self) -> None:
        sim0, _ = fs.build_simulation("kelvin", width=40, height=28, vorticity=0.0, pressure_iters=12)
        sim1, _ = fs.build_simulation("kelvin", width=40, height=28, vorticity=2.8, pressure_iters=12)
        for _ in range(28):
            sim0.step()
            sim1.step()
        self.assertGreater(sim1.compute_metrics()["enstrophy"], sim0.compute_metrics()["enstrophy"] * 1.05)

    def test_karman_wake_oscillates_with_nonzero_strouhal(self) -> None:
        sim, preset = fs.build_simulation("karman", width=56, height=30, pressure_iters=14)
        v_trace = []
        for _ in range(90):
            sim.step()
            v_trace.append(sim.probe_at(*preset.probe_xy)["v"])
        spec = fs.analyze_probe_spectrum(v_trace[25:], sim.dt)
        self.assertGreater(spec["rms"], 0.01)
        self.assertGreater(spec["peak_freq"], 0.0)

    def test_venturi_bernoulli_throat_acceleration(self) -> None:
        sim, preset = fs.build_simulation("venturi", width=56, height=30, pressure_iters=16)
        for _ in range(45):
            sim.step()
        throat = sim.probe_at(0.40, 0.50)
        inlet = sim.probe_at(0.10, 0.50)
        # Continuity accelerates flow through constriction; Bernoulli lowers throat pressure
        self.assertGreater(throat["speed"], inlet["speed"] * 1.35)
        self.assertLess(throat["pressure"], inlet["pressure"])

    def test_rayleigh_taylor_buoyancy_instability_grows_ke(self) -> None:
        sim, _ = fs.build_simulation("rayleigh", width=36, height=28, pressure_iters=14)
        ke0 = sim.compute_metrics()["kinetic_energy"]
        for _ in range(30):
            sim.step()
        ke1 = sim.compute_metrics()["kinetic_energy"]
        self.assertLess(ke0, 1e-6)
        self.assertGreater(ke1, 0.02)

    def test_lid_driven_cavity_primary_recirculation(self) -> None:
        sim, _ = fs.build_simulation("cavity", width=32, height=28, pressure_iters=14)
        for _ in range(45):
            sim.step()
        # Top lid shear moves right (+u); lower cavity return flow moves left (-u)
        top_u = sim.probe_at(0.50, 0.04)["u"]
        bot_u = sim.probe_at(0.50, 0.65)["u"]
        self.assertGreater(top_u, 0.5)
        self.assertLess(bot_u, -0.05)
        self.assertGreater(sim.compute_metrics()["max_vort"], 0.2)

    def test_all_10_presets_build_and_step_cleanly(self) -> None:
        self.assertEqual(len(fs.PRESET_ORDER), 10)
        for name in fs.PRESET_ORDER:
            sim, preset = fs.build_simulation(name, width=32, height=24, pressure_iters=10)
            for _ in range(8):
                sim.step()
            m = sim.compute_metrics()
            self.assertTrue(math.isfinite(m["kinetic_energy"]))
            self.assertTrue(math.isfinite(m["div_rms"]))
            self.assertGreater(m["max_speed"], 0.01, msg=f"Preset {name} had zero velocity")
            rgb = fs.field_to_rgb_grid(sim, field=preset.default_field, cmap=preset.cmap, dye_theme=preset.dye_theme)
            self.assertEqual(len(rgb), 24)
            self.assertEqual(len(rgb[0]), 32)


class TestVectorAndExports(unittest.TestCase):
    def test_streamlines_and_marching_squares_geometry(self) -> None:
        sim, _ = fs.build_simulation("taylor-green", width=32, height=24, pressure_iters=10)
        sim.step()
        streams = fs.trace_streamlines(sim, seed_cols=6, seed_rows=4, max_steps=20)
        self.assertGreater(len(streams), 5)
        for poly in streams:
            for px, py in poly:
                self.assertGreaterEqual(px, -0.01)
                self.assertLessEqual(px, 1.01)
                self.assertGreaterEqual(py, -0.01)
                self.assertLessEqual(py, 1.01)
        curl = sim.compute_vorticity()
        max_c = max(abs(x) for x in curl)
        segs = fs.extract_marching_squares(curl, sim.w, sim.h, sim.gw, 0.35 * max_c)
        self.assertGreater(len(segs), 8)

    def test_ppm_and_all_svg_themes_export(self) -> None:
        sim, preset = fs.build_simulation("dipole", width=32, height=24, pressure_iters=10)
        for _ in range(10):
            sim.step()
        rgb = fs.field_to_rgb_grid(sim, field="composite", cmap=preset.cmap, dye_theme=preset.dye_theme)
        with tempfile.TemporaryDirectory() as td:
            ppm_path = os.path.join(td, "dipole.ppm")
            w, h = fs.write_ppm(ppm_path, rgb, scale=2)
            self.assertEqual((w, h), (64, 48))
            with open(ppm_path, "rb") as f:
                raw = f.read()
            header = b"P6\n64 48\n255\n"
            self.assertTrue(raw.startswith(header))
            self.assertEqual(len(raw) - len(header), 64 * 48 * 3)

            for theme in ("dark", "parchment", "light", "blueprint"):
                svg_path = os.path.join(td, f"dipole_{theme}.svg")
                txt = fs.export_svg(
                    svg_path,
                    [(sim, "Dipole", "test", preset.probe_xy)],
                    cols=1,
                    theme_name=theme,
                    show_vectors=True,
                )
                self.assertIn("<svg", txt)
                self.assertIn("<path", txt)
                self.assertIn("</svg>", txt)
                self.assertTrue(os.path.exists(svg_path))


class TestCLI(unittest.TestCase):
    def _run_cli(self, argv: list[str]) -> Tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = fs.main(argv)
        return code, buf.getvalue()

    def test_presets_and_render_json(self) -> None:
        code, out = self._run_cli(["presets", "-v"])
        self.assertEqual(code, 0)
        self.assertIn("karman", out)
        self.assertIn("taylor-green", out)

        code, out = self._run_cli(["render", "plume", "--width", "28", "--height", "24", "--steps", "10", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["preset"], "plume")
        self.assertGreater(data["metrics"]["kinetic_energy"], 0.0)

    def test_render_modes_fields_compare_gallery(self) -> None:
        for mode in ("half", "braille", "ascii"):
            code, out = self._run_cli([
                "render", "jets", "--width", "28", "--height", "20",
                "--steps", "8", "--mode", mode, "--no-color",
            ])
            self.assertEqual(code, 0)
            self.assertIn("KE=", out)

        code, out = self._run_cli([
            "fields", "venturi", "--width", "28", "--height", "20", "--steps", "10", "--no-color",
        ])
        self.assertEqual(code, 0)
        self.assertIn("Pressure Field", out)

        code, out = self._run_cli([
            "compare", "kelvin", "kelvin", "--width", "26", "--height", "20",
            "--steps", "8", "--advect", "semilag", "--advect-b", "maccormack", "--no-color",
        ])
        self.assertEqual(code, 0)
        self.assertIn("maccormack", out)

        code, out = self._run_cli([
            "gallery", "karman,dipole", "--cols", "2", "--width", "26", "--height", "20",
            "--steps-scale", "0.15", "--no-color",
        ])
        self.assertEqual(code, 0)
        self.assertIn("fluid-smoke gallery", out)

    def test_metrics_and_probe_csv_pipelines(self) -> None:
        code, out = self._run_cli([
            "metrics", "taylor-green", "--width", "24", "--height", "24",
            "--steps", "12", "--every", "4", "--csv",
        ])
        self.assertEqual(code, 0)
        rows = list(csv.reader(io.StringIO(out)))
        self.assertIn("kinetic_energy", rows[0])
        self.assertIn("exact_ke", rows[0])
        self.assertGreaterEqual(len(rows), 4)

        code, out = self._run_cli([
            "probe", "karman", "--width", "30", "--height", "20",
            "--steps", "16", "--every", "2", "--csv",
        ])
        self.assertEqual(code, 0)
        rows = list(csv.reader(io.StringIO(out)))
        self.assertEqual(rows[0], ["step", "t", "u", "v", "speed", "vorticity", "pressure"])
        self.assertEqual(len(rows), 9)


if __name__ == "__main__":
    unittest.main()
