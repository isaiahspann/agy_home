#!/usr/bin/env python3
"""Unit and CLI tests for l_garden.py (L-System & Procedural Botany Renderer)."""

from __future__ import annotations

import csv
import io
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import l_garden as lg  # noqa: E402


class TestRuleParsingAndRewriting(unittest.TestCase):
    def test_parse_deterministic_rules(self) -> None:
        r1 = lg.parse_rule_spec("F=FF-[-F+F+F]+[+F-F-F]")
        self.assertEqual(r1.symbol, "F")
        self.assertFalse(r1.is_stochastic)
        self.assertFalse(r1.is_context_sensitive)
        self.assertEqual(r1.options[0].replacement, "FF-[-F+F+F]+[+F-F-F]")

        r2 = lg.parse_rule_spec("X -> F+[[X]-X]-F[-FX]+X")
        self.assertEqual(r2.symbol, "X")
        self.assertEqual(r2.options[0].replacement, "F+[[X]-X]-F[-FX]+X")

    def test_parse_stochastic_weighted_rule(self) -> None:
        rule = lg.parse_rule_spec("F -> 0.6:F[+F] | 0.4:F[-F]")
        self.assertTrue(rule.is_stochastic)
        self.assertEqual(len(rule.options), 2)
        self.assertAlmostEqual(rule.options[0].weight, 0.6)
        self.assertAlmostEqual(rule.options[1].weight, 0.4)
        self.assertEqual(rule.options[0].replacement, "F[+F]")
        self.assertEqual(rule.options[1].replacement, "F[-F]")

    def test_parse_context_sensitive_rule(self) -> None:
        rule = lg.parse_rule_spec("a<b>c -> X")
        self.assertTrue(rule.is_context_sensitive)
        self.assertEqual(rule.left_context, "a")
        self.assertEqual(rule.symbol, "b")
        self.assertEqual(rule.right_context, "c")
        self.assertEqual(rule.options[0].replacement, "X")

    def test_parse_invalid_rules_raise(self) -> None:
        with self.assertRaises(ValueError):
            lg.parse_rule_spec("F F+F")
        with self.assertRaises(ValueError):
            lg.parse_rule_spec("FF -> F")
        with self.assertRaises(ValueError):
            lg.parse_rule_spec("ab<c -> d")

    def test_classic_lindenmayer_algae_fibonacci(self) -> None:
        # Lindenmayer's original 1968 Anabaena algae: A -> AB, B -> A
        # Generation lengths must follow Fibonacci numbers: 1, 2, 3, 5, 8, 13, 21
        spec = lg.LSystemSpec(
            name="algae",
            category="test",
            description="Fibonacci algae",
            axiom="A",
            rules=[lg.parse_rule_spec("A -> AB"), lg.parse_rule_spec("B -> A")],
            angle=90.0,
            default_iter=6,
        )
        gens = lg.expand_generations(spec, iterations=6)
        self.assertEqual([len(g) for g in gens], [1, 2, 3, 5, 8, 13, 21])
        self.assertEqual(gens[4], "ABAABABA")

    def test_context_sensitive_skips_closed_branches(self) -> None:
        # In "1[+F][-F]0", left biological context of '0' along main stem is '1'
        rules = [
            lg.parse_rule_spec("1<0 -> 1"),
            lg.parse_rule_spec("1 -> 0"),
        ]
        res = lg.rewrite_once("1[+F][-F]00", rules, rng=random.Random(1), context_ignore="+-F")
        self.assertEqual(res, "0[+F][-F]10")

    def test_stochastic_seed_reproducibility_and_variation(self) -> None:
        spec = lg.PRESETS["bonsai"]
        g1 = lg.expand_generations(spec, iterations=4, seed=123)[-1]
        g2 = lg.expand_generations(spec, iterations=4, seed=123)[-1]
        g3 = lg.expand_generations(spec, iterations=4, seed=999)[-1]
        self.assertEqual(g1, g2)
        self.assertNotEqual(g1, g3)

    def test_symbol_budget_guard(self) -> None:
        spec = lg.PRESETS["koch"]
        with self.assertRaises(lg.GrammarBudgetError):
            lg.expand_generations(spec, iterations=8, max_symbols=500)


class TestTurtleAndPhysics(unittest.TestCase):
    def test_koch_snowflake_closes_precisely(self) -> None:
        spec = lg.PRESETS["koch"]
        seq = lg.expand_generations(spec, iterations=3)[-1]
        drawing = lg.interpret_turtle(seq, spec)
        # 3 * 4^3 = 192 segments
        self.assertEqual(len(drawing.segments), 192)
        # Closed loop returns to origin (0, 0)
        last = drawing.segments[-1]
        self.assertAlmostEqual(last.x1, 0.0, places=6)
        self.assertAlmostEqual(last.y1, 0.0, places=6)

    def test_tropism_bends_branches_up_and_down(self) -> None:
        # Horizontal right-pointing branch ('F' x 6 starting at heading 0 deg)
        base = lg.LSystemSpec(
            name="trop_test",
            category="test",
            description="tropism test",
            axiom="FFFFFF",
            rules=[],
            angle=25.0,
            default_iter=0,
            start_heading=0.0,
            length_decay=1.0,
        )
        up_spec = lg.LSystemSpec(**{**base.__dict__, "tropism": 0.15})
        down_spec = lg.LSystemSpec(**{**base.__dict__, "tropism": -0.15})
        flat = lg.interpret_turtle("FFFFFF", base)
        up = lg.interpret_turtle("FFFFFF", up_spec)
        down = lg.interpret_turtle("FFFFFF", down_spec)

        self.assertAlmostEqual(flat.segments[-1].y1, 0.0, places=6)
        self.assertGreater(up.segments[-1].y1, 1.0)
        self.assertLess(down.segments[-1].y1, -1.0)

    def test_branch_stack_and_length_decay(self) -> None:
        spec = lg.LSystemSpec(
            name="fork",
            category="test",
            description="fork",
            axiom="F[+F][-F]F",
            rules=[],
            angle=45.0,
            default_iter=0,
            start_heading=90.0,
            length_decay=0.5,
        )
        drawing = lg.interpret_turtle(spec.axiom, spec)
        self.assertEqual(len(drawing.segments), 4)
        self.assertEqual(drawing.branches, 2)
        self.assertEqual(drawing.max_depth, 1)
        # Trunk segments (depth 0) have length 1.0, branch segments (depth 1) have 0.5
        self.assertAlmostEqual(drawing.segments[0].length, 1.0)
        self.assertAlmostEqual(drawing.segments[1].length, 0.5)
        self.assertAlmostEqual(drawing.segments[2].length, 0.5)
        self.assertAlmostEqual(drawing.segments[3].length, 1.0)
        # Terminal tips: two lateral branches + final trunk tip = 3
        self.assertEqual(drawing.tip_count, 3)

    def test_segment_budget_guard(self) -> None:
        spec = lg.PRESETS["dragon"]
        seq = lg.expand_generations(spec, iterations=10)[-1]
        with self.assertRaises(lg.GrammarBudgetError):
            lg.interpret_turtle(seq, spec, max_segments=100)


class TestFractalDimensionAndRendering(unittest.TestCase):
    def test_box_dimension_ordering(self) -> None:
        # Straight line (~1.0) < Koch (~1.26) < Sierpinski (~1.52+) < Hilbert (~1.8+)
        line_spec = lg.LSystemSpec(
            name="line",
            category="test",
            description="line",
            axiom="F" * 32,
            rules=[],
            angle=0.0,
            default_iter=0,
            length_decay=1.0,
        )
        d_line = lg.estimate_box_dimension(lg.interpret_turtle(line_spec.axiom, line_spec))
        d_koch = lg.estimate_box_dimension(
            lg.interpret_turtle(lg.expand_generations(lg.PRESETS["koch"], 4)[-1], lg.PRESETS["koch"])
        )
        d_sierp = lg.estimate_box_dimension(
            lg.interpret_turtle(
                lg.expand_generations(lg.PRESETS["sierpinski"], 6)[-1], lg.PRESETS["sierpinski"]
            )
        )
        d_hilb = lg.estimate_box_dimension(
            lg.interpret_turtle(lg.expand_generations(lg.PRESETS["hilbert"], 5)[-1], lg.PRESETS["hilbert"])
        )

        self.assertAlmostEqual(d_line, 1.0, delta=0.08)
        self.assertTrue(1.18 <= d_koch <= 1.36, f"Unexpected Koch D_box: {d_koch}")
        self.assertGreater(d_sierp, d_koch + 0.15)
        self.assertGreater(d_hilb, d_sierp + 0.15)

    def test_braille_canvas_and_frame_alignment(self) -> None:
        spec = lg.PRESETS["fern"]
        seq = lg.expand_generations(spec, iterations=4)[-1]
        drawing = lg.interpret_turtle(seq, spec)
        lines = lg.render_braille(drawing, spec, cols=40, rows=14, color=False)
        self.assertEqual(len(lines), 14)
        self.assertTrue(all(len(line) == 40 for line in lines))
        # Must actually contain non-empty Braille glyphs
        self.assertTrue(any(0x2800 <= ord(ch) <= 0x28FF for line in lines for ch in line))

        # Framed panel (even with very long footer) must have strictly identical row widths
        framed = lg.frame_panel(
            lines,
            title="A very long botanical title that forces truncation on narrow panels",
            footer="iter 4 · 25° · 360 segs · depth 8 · D≈1.40 · trop +0.02 · seed 42",
            color=False,
        )
        f_lines = framed.splitlines()
        widths = {len(line) for line in f_lines}
        self.assertEqual(widths, {42})

    def test_color_render_emits_ansi_and_resets(self) -> None:
        spec = lg.PRESETS["dragon"]
        drawing = lg.interpret_turtle(lg.expand_generations(spec, 6)[-1], spec)
        lines = lg.render_braille(drawing, spec, cols=30, rows=10, color=True)
        joined = "\n".join(lines)
        self.assertIn("\033[38;2;", joined)
        self.assertIn("\033[0m", joined)
        # Stripped width must still be exactly 30 on every row
        self.assertTrue(all(len(lg._strip_ansi(ln)) == 30 for ln in lines))

    def test_svg_output_is_valid_xml_with_paths_and_blossoms(self) -> None:
        spec = lg.PRESETS["blossom"]
        seq = lg.expand_generations(spec, iterations=4, seed=7)[-1]
        drawing = lg.interpret_turtle(seq, spec, seed=7)
        svg = lg.render_svg(drawing, spec, iterations=4, seed=7, theme="parchment")
        root = ET.fromstring(svg)
        self.assertTrue(root.tag.endswith("svg"))
        paths = root.findall(".//{http://www.w3.org/2000/svg}path")
        circles = root.findall(".//{http://www.w3.org/2000/svg}circle")
        texts = root.findall(".//{http://www.w3.org/2000/svg}text")
        self.assertGreater(len(paths), 0)
        self.assertGreater(len(circles), 0)
        self.assertGreaterEqual(len(texts), 2)

    def test_all_builtin_presets_render_cleanly(self) -> None:
        self.assertGreaterEqual(len(lg.PRESETS), 12)
        for name, spec in lg.PRESETS.items():
            with self.subTest(preset=name):
                gens = lg.expand_generations(spec, iterations=min(spec.default_iter, 4), seed=42)
                drawing = lg.interpret_turtle(gens[-1], spec, seed=42)
                self.assertGreater(len(drawing.segments), 0)
                lines = lg.render_braille(drawing, spec, cols=24, rows=10, color=False)
                self.assertEqual(len(lines), 10)

    def test_spec_json_roundtrip(self) -> None:
        orig = lg.PRESETS["signal"]
        raw = json.dumps(orig.to_dict())
        loaded = lg.LSystemSpec.from_dict(json.loads(raw))
        self.assertEqual(loaded.name, orig.name)
        self.assertEqual(loaded.axiom, orig.axiom)
        self.assertEqual(loaded.angle, orig.angle)
        self.assertEqual(len(loaded.rules), len(orig.rules))
        self.assertEqual(
            lg.expand_generations(orig, 4, seed=9)[-1],
            lg.expand_generations(loaded, 4, seed=9)[-1],
        )


class TestCLISubcommands(unittest.TestCase):
    SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "l_garden.py")

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-B", self.SCRIPT, *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_cli_presets_and_expand(self) -> None:
        r1 = self.run_cli("presets", "--no-color")
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertIn("fern", r1.stdout)
        self.assertIn("signal", r1.stdout)

        r2 = self.run_cli("expand", "koch", "--iter", "2")
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertIn("gen 0", r2.stdout)
        self.assertIn("gen 2", r2.stdout)

    def test_cli_metrics_csv_format(self) -> None:
        res = self.run_cli("metrics", "fern", "--iter", "3", "--csv")
        self.assertEqual(res.returncode, 0, res.stderr)
        rows = list(csv.DictReader(io.StringIO(res.stdout)))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]["generation"], "0")
        self.assertEqual(int(rows[3]["tips"]), 16)
        self.assertGreater(float(rows[3]["box_dim"]), 1.0)

    def test_cli_custom_grammar_and_svg_and_spec_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            svg_path = os.path.join(tmp, "plant.svg")
            spec_path = os.path.join(tmp, "custom.json")

            r_svg = self.run_cli(
                "render",
                "--axiom", "F",
                "--rule", "F=F[+F]F[-F]F",
                "--angle", "25.7",
                "--iter", "3",
                "--quiet",
                "--svg", svg_path,
            )
            self.assertEqual(r_svg.returncode, 0, r_svg.stderr)
            self.assertTrue(os.path.exists(svg_path))
            ET.parse(svg_path)

            r_exp = self.run_cli("export-spec", "willow", "--tropism", "-0.25", "-o", spec_path)
            self.assertEqual(r_exp.returncode, 0, r_exp.stderr)
            r_load = self.run_cli("render", "--spec", spec_path, "--iter", "3", "--no-color", "-W", "76", "-H", "12")
            self.assertEqual(r_load.returncode, 0, r_load.stderr)
            self.assertIn("trop -0.25", r_load.stdout)

    def test_cli_gallery_and_compare(self) -> None:
        rg = self.run_cli("gallery", "fern,koch", "--columns", "2", "--iter", "3", "--no-color")
        self.assertEqual(rg.returncode, 0, rg.stderr)
        self.assertIn("fern", rg.stdout)
        self.assertIn("koch", rg.stdout)

        rc = self.run_cli(
            "compare", "willow", "--iter", "3", "--tropism", "0.08", "--tropism-b", "-0.20",
            "--no-color", "-W", "28", "-H", "10"
        )
        self.assertEqual(rc.returncode, 0, rc.stderr)
        self.assertIn("trop=+0.08", rc.stdout)
        self.assertIn("trop=-0.20", rc.stdout)

    def test_cli_budget_error_exit_code_2(self) -> None:
        res = self.run_cli("render", "koch", "--iter", "8", "--max-symbols", "500", "--no-color")
        self.assertEqual(res.returncode, 2)
        self.assertIn("Budget guard triggered", res.stderr)


if __name__ == "__main__":
    unittest.main()
