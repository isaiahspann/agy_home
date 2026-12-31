#!/usr/bin/env python3
"""Unit & CLI tests for atelier (multi-session Braille painting studio)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import atelier


class TestBrailleCanvas(unittest.TestCase):
    def test_plot_blend_and_erase(self) -> None:
        c = atelier.BrailleCanvas(cols=12, rows=6)
        c.plot_dot(0, 0, (200.0, 100.0, 50.0), alpha=1.0)
        self.assertEqual(c.mask[0], 0x01)
        self.assertEqual(c.fg[0], (200.0, 100.0, 50.0))
        # Blend another dot in same cell
        c.plot_dot(1, 3, (0.0, 100.0, 250.0), alpha=0.5)
        self.assertEqual(c.mask[0], 0x01 | 0x80)
        self.assertAlmostEqual(c.fg[0][0], 100.0, places=3)
        self.assertAlmostEqual(c.fg[0][2], 150.0, places=3)
        # Erase both dots clears mask and fg
        c.clear_dot(0, 0)
        c.clear_dot(1, 3)
        self.assertEqual(c.mask[0], 0)
        self.assertIsNone(c.fg[0])

    def test_all_painterly_ops_and_determinism(self) -> None:
        sitting = {
            "title": "Test Layer",
            "ops": [
                {"op": "prime", "stops": [[0.0, "#101420"], [1.0, "#202838"]]},
                {"op": "wash", "shape": "band", "y0": 8, "y1": 14, "feather": 2, "color": "#403048", "alpha": 0.4},
                {"op": "curve", "points": [[2, 18], [16, 6], [30, 18]], "color": "#d0d8e0", "width": 1.0, "seed": 7},
                {"op": "drybrush", "x0": 4, "y0": 20, "x1": 28, "y1": 30, "strokes": 10, "color": "#708090", "seed": 8},
                {"op": "stipple", "shape": "ellipse", "cx": 16, "cy": 10, "rx": 6, "ry": 4, "density": 0.5, "color": "#f0d090", "seed": 9},
                {"op": "tint", "shape": "rect", "x0": 0, "y0": 0, "x1": 32, "y1": 16, "color": "#ffaa66", "alpha": 0.2, "target": "both"},
                {"op": "erase", "shape": "ellipse", "cx": 16, "cy": 10, "rx": 2, "ry": 2, "strength": 1.0, "seed": 10},
            ],
        }
        c1 = atelier.BrailleCanvas(cols=20, rows=10)
        c2 = atelier.BrailleCanvas(cols=20, rows=10)
        c1.apply_sitting(sitting)
        c2.apply_sitting(sitting)
        self.assertEqual(c1.mask, c2.mask)
        self.assertEqual(c1.fg, c2.fg)
        self.assertEqual(c1.bg, c2.bg)
        self.assertGreater(c1.coverage_stats()["dots"], 20)
        ansi = c1.render_ansi(title="T", use_color=True)
        self.assertIn("\x1b[38;2;", ansi)
        self.assertIn("\x1b[48;2;", ansi)

    def test_cli_multi_sitting_lifecycle_and_diff(self) -> None:
        script = os.path.join(SCRIPT_DIR, "atelier.py")
        with tempfile.TemporaryDirectory() as tmp:
            pdir = os.path.join(tmp, "study")
            r1 = subprocess.run(
                [sys.executable, "-B", script, "init", pdir, "--title", "Quiet Bay", "--cols", "24", "--rows", "10", "--intent", "Dusk"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(r1.returncode, 0, msg=r1.stderr)

            s1_path = os.path.join(tmp, "s1.json")
            with open(s1_path, "w", encoding="utf-8") as fh:
                json.dump({
                    "title": "Underdrawing",
                    "session": "Session 10",
                    "mood": "Quiet",
                    "note": "Initial horizon sketch.",
                    "ops": [
                        {"op": "prime", "color": "#11151d"},
                        {"op": "curve", "points": [[2, 20], [24, 18], [46, 20]], "color": "#8894a8", "seed": 1},
                    ],
                }, fh)
            r2 = subprocess.run(
                [sys.executable, "-B", script, "apply", pdir, s1_path, "--quiet"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(r2.returncode, 0, msg=r2.stderr)
            self.assertTrue(os.path.exists(os.path.join(pdir, "current.ansi")))
            self.assertTrue(os.path.exists(os.path.join(pdir, "gallery.html")))
            self.assertTrue(os.path.exists(os.path.join(pdir, "studio_log.md")))

            s2_path = os.path.join(tmp, "s2.json")
            with open(s2_path, "w", encoding="utf-8") as fh:
                json.dump({
                    "title": "Erase & Highlight",
                    "ops": [
                        {"op": "erase", "shape": "rect", "x0": 20, "y0": 16, "x1": 28, "y1": 24, "strength": 1.0, "seed": 2},
                        {"op": "stipple", "shape": "rect", "x0": 6, "y0": 4, "x1": 16, "y1": 10, "density": 0.4, "color": "#f4d6a0", "seed": 3},
                    ],
                }, fh)
            r3 = subprocess.run(
                [sys.executable, "-B", script, "apply", pdir, s2_path, "--quiet"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(r3.returncode, 0, msg=r3.stderr)

            r_diff = subprocess.run(
                [sys.executable, "-B", script, "diff", pdir, "1", "2"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(r_diff.returncode, 0, msg=r_diff.stderr)
            self.assertIn("dots added", r_diff.stdout)
            self.assertIn("dots erased", r_diff.stdout)

            r_view = subprocess.run(
                [sys.executable, "-B", script, "view", pdir, "--sitting", "1", "--notes", "--no-color"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(r_view.returncode, 0, msg=r_view.stderr)
            self.assertIn("Quiet Bay", r_view.stdout)
            self.assertIn("Initial horizon sketch.", r_view.stdout)


if __name__ == "__main__":
    unittest.main()
