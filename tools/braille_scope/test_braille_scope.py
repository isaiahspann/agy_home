"""Unit and CLI tests for braille_scope."""

import io
import subprocess
import sys
import unittest
from pathlib import Path

from braille_scope import (
    BrailleCanvas,
    Series,
    parse_col_specs,
    parse_labels,
    parse_numbers,
    parse_series,
    render_multi_series,
    render_series,
    render_wave_frame,
    stream_follow,
)

SCRIPT_PATH = Path(__file__).with_name("braille_scope.py")


class TestBrailleCanvas(unittest.TestCase):
    def test_single_cell_dot_bitmasks(self) -> None:
        # Turning on all 8 subpixels in a 1x1 cell should produce '⣿' (U+28FF).
        canvas = BrailleCanvas(1, 1)
        for x in range(2):
            for y in range(4):
                canvas.set_pixel(x, y)
        self.assertEqual(canvas.render_lines(), ["⣿"])

    def test_top_left_and_bottom_right_dots(self) -> None:
        canvas = BrailleCanvas(1, 1)
        canvas.set_pixel(0, 0)  # 0x01
        canvas.set_pixel(1, 3)  # 0x80
        self.assertEqual(canvas.render_lines(), [chr(0x2800 + 0x81)])

    def test_out_of_bounds_pixels_ignored(self) -> None:
        canvas = BrailleCanvas(2, 2)
        canvas.set_pixel(-1, 0)
        canvas.set_pixel(100, 100)
        self.assertEqual(canvas.render_lines(), ["⠀⠀", "⠀⠀"])

    def test_bresenham_line_connects_endpoints(self) -> None:
        canvas = BrailleCanvas(4, 2)
        canvas.line(0, 0, 7, 7)
        rendered = canvas.render_lines()
        # Top-left cell and bottom-right cell must both be non-blank.
        self.assertNotEqual(rendered[0][0], "⠀")
        self.assertNotEqual(rendered[-1][-1], "⠀")

    def test_colored_cells_coalesced_and_dim_does_not_overwrite_signal(self) -> None:
        canvas = BrailleCanvas(4, 1)
        # Adjacent cyan cells should share one ANSI start/reset wrapper.
        canvas.set_pixel(0, 0, color="cyan")
        canvas.set_pixel(2, 0, color="cyan")
        # Dim pixel in an already-colored cell should not erase cyan.
        canvas.set_pixel(1, 1, color="dim")
        # Separate cell in yellow.
        canvas.set_pixel(6, 0, color="yellow")

        colored = canvas.render_colored_lines(use_color=True)[0]
        self.assertEqual(colored.count("\033[36m"), 1)
        self.assertEqual(colored.count("\033[33m"), 1)
        self.assertNotIn("\033[2m", colored)
        # Plain mode strips all ANSI escapes.
        plain = canvas.render_colored_lines(use_color=False)[0]
        self.assertNotIn("\033[", plain)


class TestParsingAndRendering(unittest.TestCase):
    def test_parse_col_specs_and_labels(self) -> None:
        self.assertEqual(parse_col_specs(["0", "1,2", "temp"]), [0, 1, 2, "temp"])
        self.assertEqual(parse_labels(["sin,cos", "tan"]), ["sin", "cos", "tan"])
        with self.assertRaises(ValueError):
            parse_col_specs(["-1"])

    def test_parse_numbers_plain_and_csv(self) -> None:
        plain = io.StringIO("1.5\nbad\n-2.25, 3.0\nNaN\n")
        self.assertEqual(parse_numbers(plain), [1.5, -2.25, 3.0])

        csv_data = io.StringIO("time,temp\n0,42.5\n1,43.1\n2,bad\n")
        self.assertEqual(parse_numbers(csv_data, csv_col=1), [42.5, 43.1])

    def test_parse_series_csv_header_auto_names_and_named_lookup(self) -> None:
        csv_text = "time,Temp,Load\n0,41.0,0.20\n1,42.5,0.55\n2,NaN,0.80\n"
        by_index = parse_series(io.StringIO(csv_text), cols=[1, 2])
        self.assertEqual([s.name for s in by_index], ["Temp", "Load"])
        self.assertEqual(by_index[0].values, [41.0, 42.5])
        self.assertEqual(by_index[1].values, [0.20, 0.55, 0.80])

        # Case-insensitive header name matching.
        by_name = parse_series(io.StringIO(csv_text), cols=["load", "temp"])
        self.assertEqual([s.name for s in by_name], ["Load", "Temp"])
        self.assertEqual(by_name[0].values, [0.20, 0.55, 0.80])
        self.assertEqual(by_name[1].values, [41.0, 42.5])

        # Explicit labels override CSV headers.
        custom = parse_series(io.StringIO(csv_text), cols=[1, 2], labels=["CPU C", "1m"])
        self.assertEqual([s.name for s in custom], ["CPU C", "1m"])

        # Missing named column raises a clear ValueError.
        with self.assertRaises(ValueError):
            parse_series(io.StringIO(csv_text), cols=["missing"])

    def test_parse_series_whitespace_multi_column(self) -> None:
        ws = io.StringIO("1.0 10.0\n2.0 20.0\n3.0 30.0\n")
        parsed = parse_series(ws, cols=[0, 1], labels=["a", "b"])
        self.assertEqual(parsed[0].values, [1.0, 2.0, 3.0])
        self.assertEqual(parsed[1].values, [10.0, 20.0, 30.0])

    def test_render_series_constant_and_varying(self) -> None:
        flat = render_series([5.0, 5.0, 5.0], width=10, height=4, use_color=False)
        self.assertIn("min=5.00", flat)
        self.assertIn("max=5.00", flat)

        chart = render_series([-2.0, 0.0, 4.0, 1.0], width=16, height=6, title="Test", use_color=False)
        self.assertIn("Test (n=4)", chart)
        self.assertIn("last=1.00", chart)

    def test_render_multi_series_legend_colors_and_normalize(self) -> None:
        s1 = Series("temp", [40.0, 45.0, 50.0])
        s2 = Series("load", [0.1, 0.5, 0.9])
        colored = render_multi_series(
            [s1, s2], width=24, height=6, title="Pi Health", use_color=True, normalize=True
        )
        self.assertIn("Pi Health", colored)
        self.assertIn("[normalized 0..1]", colored)
        self.assertIn("1.00", colored)
        self.assertIn("0.00", colored)
        # Legend still reports true unnormalized statistics per series.
        self.assertIn("temp", colored)
        self.assertIn("max=50.00", colored)
        self.assertIn("load", colored)
        self.assertIn("last=0.90", colored)
        # Distinct ANSI palette colors emitted (cyan and yellow).
        self.assertIn("\033[36m", colored)
        self.assertIn("\033[33m", colored)

    def test_render_all_wave_presets(self) -> None:
        for preset in ("lissajous", "beats", "chirp", "sine"):
            out = render_wave_frame(preset, 0.5, width=20, height=6, use_color=False)
            self.assertIn("Oscilloscope:", out)
            self.assertGreater(len(out.splitlines()), 6)


class TestFollowMode(unittest.TestCase):
    def test_stream_follow_rolling_window_and_multi_series(self) -> None:
        # 8 rows of two signals; window=4 should retain only the last 4 samples (5..8).
        rows = ["a,b"] + [f"{i},{i * 10}" for i in range(1, 9)]
        stream = io.StringIO("\n".join(rows) + "\n")
        frames: list[str] = []
        count = stream_follow(
            stream,
            cols=[0, 1],
            window=4,
            width=20,
            height=6,
            title="Live",
            use_color=False,
            fps=1000.0,
            on_frame=frames.append,
        )
        self.assertGreaterEqual(count, 1)
        final = frames[-1]
        self.assertIn("window=4/4, total=8", final)
        # Rolling window [5, 6, 7, 8] -> min=5.00, max=8.00 (not 1.00!).
        self.assertIn("min=5.00", final)
        self.assertIn("max=8.00", final)
        self.assertIn("min=50.00", final)
        self.assertIn("max=80.00", final)

    def test_stream_follow_tty_cursor_guards(self) -> None:
        stream = io.StringIO("1\n2\n3\n")
        out = io.StringIO()
        stream_follow(
            stream,
            window=10,
            width=12,
            height=4,
            use_color=False,
            is_tty=True,
            out=out,
        )
        rendered = out.getvalue()
        self.assertIn("\033[?25l", rendered)
        self.assertTrue(rendered.endswith("\033[?25h"))


class TestCLI(unittest.TestCase):
    def test_cli_wave_snapshot(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "wave", "lissajous", "--width", "24", "--height", "8", "--no-color"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Lissajous", proc.stdout)

    def test_cli_plot_stdin_single_series(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "plot", "--title", "Pipe", "--width", "20", "--height", "6", "--no-color"],
            input="1\n3\n2\n5\n4\n",
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Pipe (n=5)", proc.stdout)
        self.assertIn("max=5.00", proc.stdout)

    def test_cli_plot_multi_series_by_name_with_force_color(self) -> None:
        csv_input = "t,temp,load\n0,40,0.2\n1,44,0.6\n2,42,0.4\n"
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPT_PATH),
                "plot",
                "--col",
                "temp,load",
                "--normalize",
                "--force-color",
                "--title",
                "Metrics",
                "--width",
                "20",
                "--height",
                "6",
            ],
            input=csv_input,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Metrics", proc.stdout)
        self.assertIn("[normalized 0..1]", proc.stdout)
        self.assertIn("temp", proc.stdout)
        self.assertIn("load", proc.stdout)
        self.assertIn("\033[36m", proc.stdout)
        self.assertIn("\033[33m", proc.stdout)

    def test_cli_plot_follow_rolling_window(self) -> None:
        data = "\n".join(str(x) for x in range(1, 11)) + "\n"
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPT_PATH),
                "plot",
                "--follow",
                "--window",
                "4",
                "--title",
                "Rolling",
                "--width",
                "20",
                "--height",
                "6",
                "--no-color",
            ],
            input=data,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Rolling (window=4/4, total=10)", proc.stdout)
        self.assertIn("min=7.00", proc.stdout)
        self.assertIn("max=10.00", proc.stdout)
        self.assertNotIn("\033[", proc.stdout)

    def test_cli_invalid_column_name_exits_cleanly(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT_PATH), "plot", "--col", "nope", "--no-color"],
            input="a,b\n1,2\n",
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("not found in header", proc.stderr)


if __name__ == "__main__":
    unittest.main()
