#!/usr/bin/env python3
"""Comprehensive physics & CLI test suite for wave-tank v1.0."""

from __future__ import annotations

import contextlib
import csv
import io
import math
import os
import tempfile
import unittest
import wave
import xml.etree.ElementTree as ET

import wave_tank as wt


class TestWaveTankPhysics(unittest.TestCase):
    """Verify core 2D FDTD numerical invariants & wave-physics laws."""

    def test_exact_symplectic_energy_conservation_reflect_9pt(self) -> None:
        """Undamped closed reflective tank preserves discrete leapfrog energy to ~1e-12."""
        sim = wt.WaveTankSim(width=40, height=32, bc="reflect", stencil="9pt", damping=0.0)
        sim.inject_gaussian_pulse(20.0, 16.0, amp=1.8, sigma=2.5)
        sim.step(1)
        _, _, e0 = sim.compute_energy()
        self.assertGreater(e0, 1.0)
        sim.step(160)
        _, _, e1 = sim.compute_energy()
        rel_err = abs(e1 - e0) / e0
        self.assertLess(rel_err, 1e-10, f"Energy drifted: e0={e0}, e1={e1}, rel={rel_err}")

    def test_exact_symplectic_energy_conservation_periodic_5pt(self) -> None:
        """Undamped periodic tank with 5-pt stencil also preserves discrete energy."""
        sim = wt.WaveTankSim(width=36, height=28, bc="periodic", stencil="5pt", damping=0.0)
        sim.inject_gaussian_pulse(18.0, 14.0, amp=1.5, sigma=2.2)
        sim.step(1)
        _, _, e0 = sim.compute_energy()
        sim.step(120)
        _, _, e1 = sim.compute_energy()
        rel_err = abs(e1 - e0) / e0
        self.assertLess(rel_err, 1e-10, f"Periodic 5pt energy drift: rel={rel_err}")

    def test_cfl_limits_and_stability(self) -> None:
        sim9 = wt.WaveTankSim(stencil="9pt")
        sim5 = wt.WaveTankSim(stencil="5pt")
        self.assertAlmostEqual(sim9.cfl_limit(), math.sqrt(3.0) / 2.0, places=6)
        self.assertAlmostEqual(sim5.cfl_limit(), 1.0 / math.sqrt(2.0), places=6)
        self.assertLess(sim9.cfl_max(), sim9.cfl_limit())
        self.assertLess(sim5.cfl_max(), sim5.cfl_limit())

    def test_9pt_stencil_isotropy_beats_5pt(self) -> None:
        """9-pt isotropic Laplacian radiates cleaner circular wavefronts than 5-pt."""
        def radial_anisotropy(stencil: str) -> float:
            sim = wt.WaveTankSim(width=72, height=72, bc="open", stencil=stencil)
            # High-wavenumber sharp impulse exposes directional phase-speed error
            sim.inject_gaussian_pulse(36.0, 36.0, amp=3.0, sigma=0.85)
            sim.step(48)
            # Compare peak wavefront radius along 0 deg axis vs 45 deg diagonal
            r_ax = max(range(12, 30), key=lambda r: sim.u_cur[sim.idx(36 + r, 36)])
            r_dg = max(range(9, 22), key=lambda d: sim.u_cur[sim.idx(36 + d, 36 + d)]) * math.sqrt(2.0)
            return abs(r_ax - r_dg) / max(float(r_ax), 1.0)

        aniso_9 = radial_anisotropy("9pt")
        aniso_5 = radial_anisotropy("5pt")
        self.assertLess(aniso_9, 0.05)
        self.assertLessEqual(aniso_9, aniso_5)

    def test_open_boundary_mur_sponge_absorbs_energy(self) -> None:
        """Open tank with Mur ABC + sponge absorbs >96% of an outgoing pulse."""
        sim = wt.WaveTankSim(width=48, height=48, bc="open", stencil="9pt")
        sim.inject_gaussian_pulse(24.0, 24.0, amp=2.0, sigma=2.2)
        sim.step(1)
        _, _, e0 = sim.compute_energy()
        sim.step(140)
        _, _, e1 = sim.compute_energy()
        self.assertLess(e1 / e0, 0.04, f"Too much reflection left: {e1/e0:.3f}")

    def test_wall_cells_remain_strictly_zero(self) -> None:
        """Rigid solid obstacle cells stay identically 0.0 throughout integration."""
        sim = wt.build_scenario("double-slit", width=64, height=44, total_steps=120)
        sim.step(120)
        for y in range(sim.height):
            for x in range(sim.width):
                i = sim.idx(x, y)
                if sim.wall[i]:
                    self.assertEqual(sim.u_cur[i], 0.0)

    def test_young_double_slit_fringes_match_theory(self) -> None:
        """Double-slit produces high-contrast fringes matching Young's spacing."""
        sim = wt.build_scenario("double-slit", width=96, height=64, total_steps=260)
        sim.step(260)
        rep = wt.analyze_fringe_profile(sim)
        self.assertGreaterEqual(len(rep.peaks), 3)
        self.assertGreater(rep.visibility, 0.85)
        self.assertIsNotNone(rep.mean_spacing)
        self.assertIsNotNone(rep.theory_spacing)
        rel = abs(rep.mean_spacing - rep.theory_spacing) / rep.theory_spacing
        self.assertLess(rel, 0.12, f"Spacing {rep.mean_spacing} vs theory {rep.theory_spacing}")

    def test_biconvex_lens_focuses_above_incident_and_flat_control(self) -> None:
        """Refractive lens (n=1.65) concentrates intensity sharply vs n=1.0 control."""
        sim_lens = wt.build_scenario("lens", width=96, height=64, lens_index_override=1.65, total_steps=260)
        fx, fy = sim_lens.probes[0].x, sim_lens.probes[0].y
        sim_lens.step(260)
        sim_flat = wt.build_scenario(
            "lens", width=96, height=64, lens_index_override=1.0,
            custom_probes=f"{fx},{fy}", total_steps=260,
        )
        sim_flat.step(260)

        rms_focus = math.sqrt(sum(v * v for v in sim_lens.probes[0].samples[120:]) / 140)
        rms_shadow = math.sqrt(sum(v * v for v in sim_lens.probes[1].samples[120:]) / 140)
        rms_incident = math.sqrt(sum(v * v for v in sim_lens.probes[2].samples[120:]) / 140)
        rms_flat = math.sqrt(sum(v * v for v in sim_flat.probes[0].samples[120:]) / 140)

        rep_lens = wt.analyze_fringe_profile(sim_lens, slice_x=fx)
        rep_flat = wt.analyze_fringe_profile(sim_flat, slice_x=fx)

        self.assertGreater(rms_focus, rms_shadow * 3.0)
        self.assertGreater(rms_focus, rms_incident * 2.0)
        self.assertGreater(rms_focus, rms_flat * 1.5)
        self.assertGreater(rep_lens.focus_gain_db, rep_flat.focus_gain_db + 4.0)

    def test_parabolic_reflector_and_whispering_gallery_focus_gain(self) -> None:
        """Both parabolic dish and elliptical whispering gallery focus onto geometric foci."""
        for preset, min_ratio in (("parabola", 2.4), ("whisper", 4.5)):
            sim = wt.build_scenario(preset, width=96, height=64, total_steps=280)
            sim.step(280)
            seg_a = sim.probes[0].samples[140:]
            seg_b = sim.probes[1].samples[140:]
            rms_a = math.sqrt(sum(v * v for v in seg_a) / len(seg_a))
            rms_b = math.sqrt(sum(v * v for v in seg_b) / len(seg_b))
            self.assertGreater(rms_a / max(rms_b, 1e-9), min_ratio, f"{preset} gain too low")

    def test_subsonic_doppler_frequency_shift(self) -> None:
        """Approaching probe measures blue-shifted frequency; receding measures red-shifted."""
        sim = wt.build_scenario("doppler", width=96, height=64, total_steps=230)
        sim.step(230)
        f0 = sim.c0 / sim.info.wavelength

        def peak_freq(samples):
            pk = max(abs(v) for v in samples)
            onset = next((k for k, v in enumerate(samples) if abs(v) >= pk * 0.08), 0)
            _, _, pf, _ = wt.discrete_spectrum(samples[onset:], sim.dt, n_bins=128)
            return pf

        f_front = peak_freq(sim.probes[0].samples)
        f_rear = peak_freq(sim.probes[1].samples)
        f_app_th, f_rec_th = wt.doppler_frequencies(f0, sim.info.mach)

        self.assertGreater(f_front, f0 * 1.60)
        self.assertLess(f_rear, f0 * 0.78)
        self.assertLess(abs(f_front - f_app_th) / f_app_th, 0.12)
        self.assertLess(abs(f_rear - f_rec_th) / f_rec_th, 0.08)

    def test_supersonic_mach_cone_causality(self) -> None:
        """Supersonic source leaves fluid strictly ahead of its current position undisturbed."""
        sim = wt.build_scenario("mach", width=96, height=64, total_steps=90)
        sim.step(90)
        src = sim.sources[0]
        cur_x = src.x + src.vx * sim.time
        ahead_x = min(sim.width - 8, int(cur_x) + 12)
        self.assertAlmostEqual(sim.u_cur[sim.idx(ahead_x, sim.height // 2)], 0.0, places=5)
        self.assertGreater(sim.stats()["rms_amp"], 0.05)
        self.assertAlmostEqual(wt.mach_half_angle_deg(1.35), 47.7946, places=3)

    def test_analytical_helpers_and_dft_accuracy(self) -> None:
        """Verify analytical formulas and Hann-windowed DFT parabolic peak accuracy."""
        dt = 0.5
        f_true = 0.137
        samples = [math.sin(2.0 * math.pi * f_true * i * dt) for i in range(256)]
        _, _, f_est, mag = wt.discrete_spectrum(samples, dt, n_bins=128)
        self.assertLess(abs(f_est - f_true), 0.002)
        self.assertGreater(mag, 0.4)

        modes = wt.cavity_eigenmodes(1.0, 94.0, 62.0, max_m=3, max_n=3)
        self.assertEqual(modes[0][:2], (1, 1))
        self.assertAlmostEqual(wt.thin_lens_focal_length(1.5, 40.0), 40.0, places=5)
        fringes = wt.young_fringe_positions(7.5, [21.0, 43.0], 44.0, 64)
        self.assertTrue(any(m == 0 and abs(y - 32.0) < 1e-6 for m, y in fringes))


class TestWaveTankExportsAndCLI(unittest.TestCase):
    """Verify PPM, SVG, WAV exporters and all 7 CLI subcommands."""

    def test_ppm_svg_and_wav_exports(self) -> None:
        sim = wt.build_scenario("double-slit", width=48, height=32, total_steps=110)
        sim.step(110)
        rep = wt.analyze_fringe_profile(sim)

        with tempfile.TemporaryDirectory() as tmp:
            ppm_path = os.path.join(tmp, "tank.ppm")
            svg_path = os.path.join(tmp, "tank.svg")
            wav_path = os.path.join(tmp, "tank.wav")

            wt.export_ppm(sim, ppm_path, field="wave", scale_px=2)
            with open(ppm_path, "rb") as f:
                data = f.read()
            header_end = data.index(b"\n255\n") + 5
            self.assertEqual(data[:header_end], b"P6\n96 64\n255\n")
            self.assertEqual(len(data) - header_end, 96 * 64 * 3)

            wt.export_svg_plate(sim, svg_path, field="intensity", theme="parchment", fringe=rep)
            tree = ET.parse(svg_path)
            root = tree.getroot()
            self.assertTrue(root.tag.endswith("svg"))
            with open(svg_path, encoding="utf-8") as sf:
                svg_text = sf.read()
            self.assertIn("<polyline", svg_text)
            self.assertIn("<circle", svg_text)

            n_frames, dur, ch = wt.export_probes_wav(sim, wav_path, sample_rate=11025, duration_sec=0.5)
            self.assertEqual(ch, 2)
            self.assertGreaterEqual(dur, 0.5)
            with wave.open(wav_path, "rb") as wf:
                self.assertEqual(wf.getnchannels(), 2)
                self.assertEqual(wf.getsampwidth(), 2)
                self.assertEqual(wf.getframerate(), 11025)
                self.assertEqual(wf.getnframes(), n_frames)

    def test_cli_presets_and_render_modes(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = wt.main(["presets", "-v", "--no-color"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        for name in wt.PRESETS:
            self.assertIn(name, out)

        for mode in ("half", "braille", "ascii"):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = wt.main([
                    "render", "single-slit", "--width", "36", "--height", "24",
                    "--steps", "40", "--mode", mode, "--no-color",
                ])
            self.assertEqual(rc, 0)
            self.assertIn("╭─", buf.getvalue())

    def test_cli_probe_fringe_metrics_csv(self) -> None:
        # probe --csv
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = wt.main([
                "probe", "beats", "--width", "40", "--height", "28",
                "--steps", "60", "--every", "5", "--csv",
            ])
        self.assertEqual(rc, 0)
        rows = list(csv.reader(io.StringIO(buf.getvalue())))
        self.assertEqual(rows[0][:4], ["step", "time", "probe_a", "probe_b"])
        self.assertEqual(len(rows), 13)

        # fringe --csv
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = wt.main([
                "fringe", "double-slit", "--width", "44", "--height", "30",
                "--steps", "80", "--csv",
            ])
        self.assertEqual(rc, 0)
        rows = list(csv.reader(io.StringIO(buf.getvalue())))
        self.assertEqual(rows[0], ["y", "intensity", "norm_intensity"])
        self.assertGreater(len(rows), 10)

        # metrics --csv
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = wt.main([
                "metrics", "cavity", "--width", "36", "--height", "24",
                "--steps", "50", "--every", "10", "--csv",
            ])
        self.assertEqual(rc, 0)
        rows = list(csv.reader(io.StringIO(buf.getvalue())))
        self.assertIn("energy", rows[0])
        self.assertIn("cfl_max", rows[0])

    def test_cli_compare_gallery_and_custom_probes(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = wt.main([
                "compare", "lens", "lens", "--index", "1.0", "--index-b", "1.65",
                "--width", "36", "--height", "24", "--steps", "50", "--no-color",
            ])
        self.assertEqual(rc, 0)
        self.assertIn("n=1.00", buf.getvalue())
        self.assertIn("n=1.65", buf.getvalue())

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = wt.main([
                "gallery", "double-slit,mach", "--cols", "2",
                "--width", "30", "--height", "20", "--steps", "40", "--no-color",
            ])
        self.assertEqual(rc, 0)
        self.assertIn("2 ripple tanks", buf.getvalue())

        probes = wt.parse_probes_arg("10,12;30,20", 48, 32)
        self.assertEqual([(p.label, p.x, p.y) for p in probes], [("A", 10, 12), ("B", 30, 20)])


if __name__ == "__main__":
    unittest.main()
