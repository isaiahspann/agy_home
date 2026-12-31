#!/usr/bin/env python3
"""Unit and CLI integration tests for fourier_epicycles.py."""

import csv
import io
import json
import math
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
import xml.etree.ElementTree as ET

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import fourier_epicycles as fe  # noqa: E402


class TestFourierMath(unittest.TestCase):
    def test_fft_matches_direct_dft(self):
        samples = [
            complex(
                math.cos(0.3 * i) + 0.4 * math.sin(1.7 * i),
                math.sin(0.9 * i) - 0.2 * math.cos(2.3 * i),
            )
            for i in range(64)
        ]
        fast = fe.fft_radix2(samples)
        slow = fe.dft_direct(samples)
        self.assertEqual(len(fast), len(slow))
        max_diff = max(abs(a - b) for a, b in zip(fast, slow))
        self.assertLess(max_diff, 1e-11)

    def test_arbitrary_non_power_of_two_reconstruction(self):
        _, samples, _ = fe.load_contour_source("heart", n_samples=100)
        epicycles = fe.compute_epicycles(samples, sort_mode="amp")
        self.assertEqual(len(epicycles), 100)
        recon = fe.reconstruct_curve(epicycles, 100, k_terms=100)
        max_err = max(abs(a - b) for a, b in zip(samples, recon))
        self.assertLess(max_err, 1e-11)

    def test_parseval_theorem_all_presets(self):
        for name in fe.PRESETS:
            _, samples, spec = fe.load_contour_source(name, n_samples=256)
            epicycles = fe.compute_epicycles(samples, sort_mode="amp")
            summary = fe.analyze_epicycles(name, samples, epicycles, spec.default_k)
            self.assertLess(
                summary.parseval_rel_err,
                1e-12,
                f"Parseval failed on {name}: {summary.parseval_rel_err}",
            )
            # Sampled RMS at N=256 must match exact Parseval residual RMS!
            self.assertAlmostEqual(
                summary.rms_err,
                summary.parseval_rms_err,
                places=10,
                msg=f"Parseval RMS mismatch on {name}",
            )
            self.assertLessEqual(summary.k90, summary.k95)
            self.assertLessEqual(summary.k95, summary.k99)
            self.assertLessEqual(summary.k99, summary.k999)

    def test_analytical_square_fourier_benchmark(self):
        # Unit square normalized to max_r = 1 has exact |c_k| = 8 / (pi^2 * k^2)
        # for k == 1 (mod 4), and 0 for all other k!
        _, samples, _ = fe.load_contour_source("square", n_samples=512)
        epicycles = fe.compute_epicycles(samples, sort_mode="amp")
        expected_freqs = [1, -3, 5, -7, 9, -11]
        actual_freqs = [e.freq for e in epicycles[:6]]
        self.assertEqual(actual_freqs, expected_freqs)

        c1_theory = 8.0 / (math.pi ** 2)
        self.assertAlmostEqual(epicycles[0].amp, c1_theory, delta=0.002)
        ratio = epicycles[1].amp / epicycles[0].amp
        self.assertAlmostEqual(ratio, 1.0 / 9.0, delta=0.002)

    def test_cyclic_symmetry_selection_rules(self):
        # C5 star -> k == 1 (mod 5)
        _, star_s, _ = fe.load_contour_source("star", n_samples=256)
        star_ep = fe.compute_epicycles(star_s)
        for e in star_ep[:4]:
            self.assertEqual((e.freq - 1) % 5, 0)

        # C8 gear -> k == 1 (mod 8)
        _, gear_s, _ = fe.load_contour_source("gear", n_samples=256)
        gear_ep = fe.compute_epicycles(gear_s)
        for e in gear_ep[:4]:
            self.assertEqual((e.freq - 1) % 8, 0)

        # C3 trefoil -> k == -1 (mod 3)
        _, tref_s, _ = fe.load_contour_source("trefoil", n_samples=256)
        tref_ep = fe.compute_epicycles(tref_s)
        for e in tref_ep[:4]:
            self.assertEqual((e.freq + 1) % 3, 0)

    def test_amp_sort_is_l2_optimal_vs_freq_sort(self):
        _, samples, _ = fe.load_contour_source("spiral", n_samples=256)
        ep_amp = fe.compute_epicycles(samples, sort_mode="amp")
        ep_freq = fe.compute_epicycles(samples, sort_mode="freq")
        for k in (5, 10, 20, 32):
            s_amp = fe.analyze_epicycles("spiral", samples, ep_amp, k, "amp")
            s_freq = fe.analyze_epicycles("spiral", samples, ep_freq, k, "freq")
            self.assertGreaterEqual(
                s_amp.captured_energy_frac, s_freq.captured_energy_frac - 1e-12
            )
            self.assertLessEqual(s_amp.rms_err, s_freq.rms_err + 1e-12)

    def test_uniform_arc_length_resampling(self):
        # Unevenly spaced vertices along a rectangle
        pts = [(0.0, 0.0), (0.1, 0.0), (0.2, 0.0), (4.0, 0.0), (4.0, 2.0), (0.0, 2.0)]
        resampled = fe.resample_contour(pts, 120)
        self.assertEqual(len(resampled), 120)
        chords = [
            abs(resampled[(i + 1) % 120] - resampled[i]) for i in range(120)
        ]
        mean_c = sum(chords) / len(chords)
        # Expected perimeter is 12.0 -> step ~ 0.10 (corners slightly shorten chord)
        self.assertAlmostEqual(mean_c, 0.10, delta=0.005)
        self.assertLess(max(chords) / mean_c, 1.05)


class TestLoadersAndExports(unittest.TestCase):
    def test_svg_path_loader_all_commands(self):
        svg_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">
          <path d="M 10,50 L 30,20 H 50 V 30 C 60,20 80,20 90,50 S 70,85 50,80 Q 30,90 20,70 T 10,50 Z"/>
        </svg>"""
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "custom.svg")
            with open(p, "w", encoding="utf-8") as f:
                f.write(svg_xml)
            pts = fe.load_svg_contour(p)
            self.assertGreater(len(pts), 40)
            # Test arc command too
            arc_pts = fe.parse_svg_path_d("M 10,50 A 40,30 0 1 0 90,50 A 40,30 0 1 0 10,50 Z")
            self.assertEqual(len(arc_pts), 1)
            self.assertGreater(len(arc_pts[0]), 20)

    def test_points_csv_and_json_loaders(self):
        with tempfile.TemporaryDirectory() as td:
            csv_p = os.path.join(td, "poly.csv")
            with open(csv_p, "w", encoding="utf-8") as f:
                f.write("x,y\n0,0\n2,0\n2,1\n0,1\n")
            pts_csv = fe.load_points_file(csv_p)
            self.assertEqual(len(pts_csv), 4)

            json_p = os.path.join(td, "poly.json")
            with open(json_p, "w", encoding="utf-8") as f:
                json.dump([[0, 0], [1, 0], [0.5, 1]], f)
            pts_json = fe.load_points_file(json_p)
            self.assertEqual(len(pts_json), 3)

    def test_svg_exports_are_valid_xml(self):
        _, samples, spec = fe.load_contour_source("pi", n_samples=128)
        epicycles = fe.compute_epicycles(samples)
        summary = fe.analyze_epicycles("pi", samples, epicycles, spec.default_k)
        for theme in fe.SVG_THEMES:
            plate = fe.render_svg_plate(samples, epicycles, summary, svg_theme=theme)
            root = ET.fromstring(plate)
            self.assertTrue(root.tag.endswith("svg"))
            self.assertIn("circle", plate)
            self.assertIn("path", plate)

        spec_svg = fe.render_spectrum_svg(epicycles, summary, top_n=16)
        self.assertTrue(ET.fromstring(spec_svg).tag.endswith("svg"))

    def test_xy_stereo_wav_export(self):
        _, samples, _ = fe.load_contour_source("square", n_samples=128)
        epicycles = fe.compute_epicycles(samples)
        with tempfile.TemporaryDirectory() as td:
            wav_p = os.path.join(td, "square_xy.wav")
            n_frames, n_harm = fe.export_xy_wav(
                epicycles,
                k_terms=10,
                out_path=wav_p,
                f0=220.0,
                duration=0.5,
                sample_rate=22050,
                mode="static",
            )
            self.assertEqual(n_frames, 11025)
            self.assertEqual(n_harm, 10)
            with wave.open(wav_p, "rb") as wf:
                self.assertEqual(wf.getnchannels(), 2)
                self.assertEqual(wf.getsampwidth(), 2)
                self.assertEqual(wf.getframerate(), 22050)
                raw = wf.readframes(wf.getnframes())
            vals = struct.unpack(f"<{len(raw) // 2}h", raw)
            # Stereo channels should both carry non-trivial signal
            left_peak = max(abs(v) for v in vals[0::2])
            right_peak = max(abs(v) for v in vals[1::2])
            self.assertGreater(left_peak, 20000)
            self.assertGreater(right_peak, 20000)

            # Verify complex audio signal L + i*R peaks at f0 = 220 Hz via Radix-2 FFT
            n_fft = 2048
            start = 2048  # well past fade-in edge
            z_sig = [
                complex(vals[2 * (start + i)], vals[2 * (start + i) + 1])
                for i in range(n_fft)
            ]
            spec = fe.fft_radix2(z_sig)
            # Bin closest to +220 Hz is round(220 * 2048 / 22050) = 20
            best_bin = max(range(1, n_fft // 2), key=lambda b: abs(spec[b]))
            measured_hz = best_bin * 22050.0 / n_fft
            self.assertAlmostEqual(measured_hz, 220.0, delta=15.0)

            # Sweep mode smoke check
            sweep_p = os.path.join(td, "square_sweep.wav")
            n_sw, _ = fe.export_xy_wav(
                epicycles, k_terms=8, out_path=sweep_p, duration=0.3, mode="sweep"
            )
            self.assertGreater(n_sw, 1000)

    def test_svg_export_reimport_roundtrip(self):
        _, samples, spec = fe.load_contour_source("star", n_samples=256)
        epicycles = fe.compute_epicycles(samples)
        summary = fe.analyze_epicycles("star", samples, epicycles, 24)
        svg_text = fe.render_svg_plate(
            samples,
            epicycles,
            summary,
            show_circles=False,
            show_ghost=False,
            svg_theme="light",
        )
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "star_out.svg")
            with open(p, "w", encoding="utf-8") as f:
                f.write(svg_text)
            reloaded = fe.load_svg_contour(p)
            resampled = fe.normalize_contour(fe.resample_contour(reloaded, 256))
            re_ep = fe.compute_epicycles(resampled)
            # Dominant harmonics must still obey C5 selection rule (k == 1 mod 5,
            # or k == -1 mod 5 due to SVG y-flip reversing orientation!)
            dominant_freqs = [e.freq for e in re_ep[:3]]
            for freq in dominant_freqs:
                self.assertIn(freq % 5, (1, 4))


class TestCLISubcommands(unittest.TestCase):
    def _run(self, *cli_args: str) -> subprocess.CompletedProcess:
        cmd = [
            sys.executable,
            "-B",
            os.path.join(SCRIPT_DIR, "fourier_epicycles.py"),
            *cli_args,
        ]
        return subprocess.run(cmd, capture_output=True, text=True, check=False)

    def test_presets_and_metrics_cli(self):
        r = self._run("presets", "-v", "--no-color")
        self.assertEqual(r.returncode, 0, r.stderr)
        for name in fe.PRESETS:
            self.assertIn(name, r.stdout)

        r_m = self._run("metrics", "star", "--csv", "--max-k", "12")
        self.assertEqual(r_m.returncode, 0, r_m.stderr)
        rows = list(csv.DictReader(io.StringIO(r_m.stdout)))
        self.assertEqual(len(rows), 12)
        self.assertIn("cum_energy", rows[0])

        r_p = self._run("metrics", "heart", "--csv-path", "-N", "64")
        self.assertEqual(r_p.returncode, 0, r_p.stderr)
        prows = list(csv.DictReader(io.StringIO(r_p.stdout)))
        self.assertEqual(len(prows), 64)
        self.assertIn("target_x", prows[0])

    def test_render_spectrum_progression_gallery_compare_cli(self):
        with tempfile.TemporaryDirectory() as td:
            svg_plate = os.path.join(td, "plate.svg")
            wav_file = os.path.join(td, "pi.wav")
            json_file = os.path.join(td, "pi.json")
            r = self._run(
                "render",
                "pi",
                "-K",
                "20",
                "--no-color",
                "--svg",
                svg_plate,
                "--svg-theme",
                "parchment",
                "--wav",
                wav_file,
                "--wav-duration",
                "0.3",
                "--json",
                json_file,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(os.path.exists(svg_plate))
            self.assertTrue(os.path.exists(wav_file))
            with open(json_file, "r", encoding="utf-8") as f:
                jdata = json.load(f)
            self.assertEqual(len(jdata["epicycles"]), 20)

            # Animation smoke test
            r_anim = self._run(
                "render", "heart", "--animate", "--frames", "4", "--fps", "60", "--no-color"
            )
            self.assertEqual(r_anim.returncode, 0, r_anim.stderr)

            # Spectrum SVG + CSV
            spec_svg = os.path.join(td, "spec.svg")
            r_sp = self._run("spectrum", "gear", "--top", "12", "--svg", spec_svg, "--no-color")
            self.assertEqual(r_sp.returncode, 0, r_sp.stderr)
            self.assertTrue(os.path.exists(spec_svg))

            # Progression SVG
            prog_svg = os.path.join(td, "prog.svg")
            r_pr = self._run(
                "progression",
                "cat",
                "--ks",
                "2,6,18",
                "--cols",
                "3",
                "--svg",
                prog_svg,
                "--no-color",
            )
            self.assertEqual(r_pr.returncode, 0, r_pr.stderr)
            self.assertTrue(ET.parse(prog_svg).getroot().tag.endswith("svg"))

            # Gallery SVG
            gal_svg = os.path.join(td, "gal.svg")
            r_ga = self._run(
                "gallery",
                "heart,star,wave",
                "--cols",
                "3",
                "--svg",
                gal_svg,
                "--no-color",
            )
            self.assertEqual(r_ga.returncode, 0, r_ga.stderr)
            self.assertTrue(ET.parse(gal_svg).getroot().tag.endswith("svg"))

            # Compare amp vs freq sorting
            r_co = self._run(
                "compare",
                "spiral",
                "spiral",
                "-K",
                "16",
                "--terms-b",
                "16",
                "--sort",
                "freq",
                "--sort-b",
                "amp",
                "--no-color",
            )
            self.assertEqual(r_co.returncode, 0, r_co.stderr)
            self.assertIn("Delta (B - A):", r_co.stdout)


if __name__ == "__main__":
    unittest.main()
