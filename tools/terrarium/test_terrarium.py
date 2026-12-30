#!/usr/bin/env python3
"""Unit and CLI tests for terrarium.py."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import terrarium as T


class TestEncodingAndHelpers(unittest.TestCase):
    def test_base36_food_roundtrip(self) -> None:
        w, h = 12, 6
        raw = bytearray((i % (T.MAX_FOOD + 1)) for i in range(w * h))
        rows = T.encode_food(raw, w, h)
        self.assertEqual(len(rows), h)
        self.assertTrue(all(len(r) == w for r in rows))
        decoded = T.decode_food(rows, w, h)
        self.assertEqual(decoded, raw)

    def test_decode_food_validates_shape(self) -> None:
        with self.assertRaises(ValueError):
            T.decode_food(["0000"], 4, 2)
        with self.assertRaises(ValueError):
            T.decode_food(["000", "0000"], 4, 2)

    def test_classify_guild_boundaries(self) -> None:
        base = {k: 0.4 for k in T.GENES}
        self.assertEqual(T.classify_guild({**base, "diet": 0.10, "speed": 0.30}), "grazer")
        self.assertEqual(T.classify_guild({**base, "diet": 0.20, "speed": 0.70}), "nomad")
        self.assertEqual(T.classify_guild({**base, "diet": 0.48, "speed": 0.80}), "omnivore")
        self.assertEqual(T.classify_guild({**base, "diet": 0.75, "speed": 0.20}), "hunter")

    def test_season_cycle_covers_four_seasons(self) -> None:
        seasons = [T.season_info(t)[0] for t in (0, 60, 120, 180)]
        self.assertEqual(seasons, ["Spring", "Summer", "Autumn", "Winter"])
        # Late spring / early summer should be richer than winter.
        _, spring_peak, _ = T.season_info(T.SEASON_PERIOD // 4)
        _, winter_trough, _ = T.season_info((3 * T.SEASON_PERIOD) // 4)
        self.assertGreater(spring_peak, winter_trough)

    def test_deterministic_terrain_map(self) -> None:
        f1, c1 = T.build_fertility_map(32, 16, seed=123)
        f2, c2 = T.build_fertility_map(32, 16, seed=123)
        f3, _ = T.build_fertility_map(32, 16, seed=456)
        self.assertEqual(f1, f2)
        self.assertEqual(c1, c2)
        self.assertNotEqual(f1, f3)
        self.assertTrue(all(0.05 <= v <= 1.0 for v in f1))
        self.assertTrue(all(1 <= v <= T.MAX_FOOD for v in c1))

    def test_sparkline_handles_flat_and_varying_series(self) -> None:
        self.assertEqual(T.sparkline([]), "")
        self.assertEqual(len(T.sparkline([5, 5, 5, 5])), 4)
        s = T.sparkline(list(range(100)), width=20)
        self.assertEqual(len(s), 20)
        self.assertEqual(s[0], T.SPARK_CHARS[0])
        self.assertEqual(s[-1], T.SPARK_CHARS[-1])


class TestSimulationAndPersistence(unittest.TestCase):
    def test_seeded_determinism(self) -> None:
        w1 = T.TerrariumWorld.create(name="Det", seed=2026, width=48, height=24, init_pop=28)
        w2 = T.TerrariumWorld.create(name="Det", seed=2026, width=48, height=24, init_pop=28)
        rep1 = w1.run_epoch(60)
        rep2 = w2.run_epoch(60)
        self.assertEqual(rep1.end_pop, rep2.end_pop)
        self.assertEqual(rep1.births, rep2.births)
        self.assertEqual(rep1.predation_kills, rep2.predation_kills)
        self.assertEqual(w1.to_dict(), w2.to_dict())

    def test_lossless_json_roundtrip_matches_unbroken_run(self) -> None:
        w_full = T.TerrariumWorld.create(name="Split", seed=77, width=48, height=24, init_pop=24)
        for _ in range(80):
            w_full.step_tick()

        w_split = T.TerrariumWorld.create(name="Split", seed=77, width=48, height=24, init_pop=24)
        for _ in range(40):
            w_split.step_tick()

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "world.json"
            w_split.save(path)
            w_loaded = T.TerrariumWorld.load(path)

        for _ in range(40):
            w_loaded.step_tick()

        self.assertEqual(w_full.tick, w_loaded.tick)
        self.assertEqual(w_full.food, w_loaded.food)
        self.assertEqual(
            [c.to_dict() for c in w_full.creatures],
            [c.to_dict() for c in w_loaded.creatures],
        )
        self.assertEqual(w_full.history, w_loaded.history)

    def test_spore_bank_reseeds_on_extinction(self) -> None:
        w = T.TerrariumWorld.create(name="Spore", seed=9, width=32, height=16, init_pop=16)
        w.creatures.clear()

        # With allow_reseed=False, world remains empty.
        w.step_tick(allow_reseed=False)
        self.assertEqual(len(w.creatures), 0)

        # With allow_reseed=True, dormant spores sprout immediately.
        rep = w.run_epoch(1, allow_reseed=True)
        self.assertGreater(len(w.creatures), 0)
        self.assertEqual(len(rep.reseeds), 1)

    def test_speciation_records_phylogeny(self) -> None:
        w = T.TerrariumWorld.create(name="Spec", seed=7, width=64, height=32, init_pop=36)
        # Crank mutation rate slightly on founders to ensure speciation occurs within a short test.
        for c in w.creatures:
            c.genome["mut_rate"] = 0.95
        rep = w.run_epoch(160)
        self.assertGreater(len(rep.speciations), 0)
        derived = [rec for rec in w.clades.values() if rec.parent_id is not None]
        self.assertGreater(len(derived), 0)
        for rec in derived:
            self.assertIn(rec.parent_id, w.clades)
            self.assertGreater(rec.origin_tick, 0)


    def test_clade_pruning_preserves_referenced_ancestors(self) -> None:
        w = T.TerrariumWorld.create(name="Prune", seed=11, width=24, height=12, init_pop=12)
        base_g = {k: 0.4 for k in T.GENES}
        # Inject 230 tiny extinct leaf clades plus one tiny extinct parent of a living child.
        parent = T.CladeRecord(
            clade_id="OldRoot-500",
            parent_id=None,
            origin_tick=0,
            founder_genome=dict(base_g),
            guild="grazer",
            peak_pop=1,
            extinct_tick=10,
        )
        child = T.CladeRecord(
            clade_id="LivingKid-501",
            parent_id="OldRoot-500",
            origin_tick=5,
            founder_genome=dict(base_g),
            guild="nomad",
            peak_pop=5,
            extinct_tick=None,
        )
        w.clades[parent.clade_id] = parent
        w.clades[child.clade_id] = child
        w.creatures[0].clade_id = child.clade_id
        for i in range(230):
            cid = f"Tiny-{600 + i}"
            w.clades[cid] = T.CladeRecord(
                clade_id=cid,
                parent_id=None,
                origin_tick=0,
                founder_genome=dict(base_g),
                guild="grazer",
                peak_pop=1,
                extinct_tick=2,
            )
        w._refresh_clade_stats()
        self.assertIn("LivingKid-501", w.clades)
        self.assertIn("OldRoot-500", w.clades)
        self.assertNotIn("Tiny-600", w.clades)


class TestRenderingAndDispatch(unittest.TestCase):
    def test_braille_and_ascii_rendering(self) -> None:
        w = T.TerrariumWorld.create(name="Art", seed=42, width=40, height=20, init_pop=20)
        plain_lines = T.render_braille_grid(w, use_color=False, ascii_mode=False)
        self.assertEqual(len(plain_lines), 20 // 4)
        self.assertTrue(all(len(ln) == 40 // 2 for ln in plain_lines))
        # Every character must be space or Unicode Braille (U+2800..U+28FF).
        for ln in plain_lines:
            for ch in ln:
                self.assertTrue(ch == " " or 0x2800 <= ord(ch) <= 0x28FF, f"Unexpected char {ch!r}")

        color_view = T.render_view(w, use_color=True, ascii_mode=False)
        plain_view = T.render_view(w, use_color=False, ascii_mode=False)
        ascii_view = T.render_view(w, use_color=False, ascii_mode=True)
        self.assertIn("\033[", color_view)
        self.assertNotIn("\033[", plain_view)
        self.assertIn("TERRARIUM [Art]", plain_view)
        self.assertIn("TERRARIUM [Art]", ascii_view)

    def test_heatmap_rendering_flora_and_fertility(self) -> None:
        w = T.TerrariumWorld.create(name="Heat", seed=42, width=40, height=20, init_pop=20)
        valid_unicode = set(T.HEATMAP_CHARS_UNICODE) | set(T.HEATMAP_GUILD_GLYPHS.values())
        valid_ascii = set(T.HEATMAP_CHARS_ASCII) | {"g", "n", "o", "H"}

        for mode in ("flora", "fertility"):
            uni_lines = T.render_heatmap_grid(w, mode=mode, use_color=False, ascii_mode=False)
            self.assertEqual(len(uni_lines), 20 // 4)
            self.assertTrue(all(len(ln) == 40 // 2 for ln in uni_lines))
            for ln in uni_lines:
                self.assertTrue(all(ch in valid_unicode for ch in ln), f"Unexpected char in {ln!r}")

            asc_lines = T.render_heatmap_grid(w, mode=mode, use_color=False, ascii_mode=True)
            self.assertEqual(len(asc_lines), 20 // 4)
            for ln in asc_lines:
                self.assertTrue(all(ch in valid_ascii for ch in ln), f"Unexpected ASCII char in {ln!r}")

            view_color = T.render_view(w, use_color=True, ascii_mode=False, heatmap=mode)
            view_plain = T.render_view(w, use_color=False, ascii_mode=False, heatmap=mode)
            self.assertIn("\033[", view_color)
            self.assertNotIn("\033[", view_plain)
            self.assertIn(f"[heatmap:{mode}]", view_plain)

        with self.assertRaises(ValueError):
            T.render_heatmap_grid(w, mode="invalid")

    def test_clade_tree_branching_filtering_and_guild_shift(self) -> None:
        w = T.TerrariumWorld.create(name="Tree", seed=7, width=48, height=24, init_pop=24)
        # Construct an explicit multi-level phylogeny with an extinct root,
        # a living child that shifted guild (Grazer -> Nomad), and a tiny extinct sibling.
        grazer_g = {k: 0.4 for k in T.GENES}
        grazer_g.update({"diet": 0.1, "speed": 0.3})
        nomad_g = {k: 0.4 for k in T.GENES}
        nomad_g.update({"diet": 0.1, "speed": 0.8})

        w.clades = {
            "Root-1": T.CladeRecord("Root-1", None, 0, dict(grazer_g), "grazer", peak_pop=12, extinct_tick=40),
            "Branch-2": T.CladeRecord("Branch-2", "Root-1", 20, dict(grazer_g), "grazer", peak_pop=8, extinct_tick=None),
            "Twig-3": T.CladeRecord("Twig-3", "Root-1", 25, dict(grazer_g), "grazer", peak_pop=2, extinct_tick=35),
        }
        # Only Branch-2 is alive, and its live genome has evolved into Nomad.
        w.creatures = w.creatures[:3]
        for c in w.creatures:
            c.clade_id = "Branch-2"
            c.genome = dict(nomad_g)
        w.tick = 60

        full_tree = T.render_clade_tree(w, living_only=False, min_peak=1, use_color=False, ascii_mode=False)
        self.assertIn("Root-1", full_tree)
        self.assertIn("Branch-2", full_tree)
        self.assertIn("Twig-3", full_tree)
        self.assertIn("Grazer→Nomad", full_tree)
        self.assertIn("├── ", full_tree)
        self.assertIn("└── ", full_tree)

        # --living keeps Root-1 as the extinct ancestor of living Branch-2, but drops Twig-3.
        living_tree = T.render_clade_tree(w, living_only=True, use_color=False, ascii_mode=True)
        self.assertIn("Root-1", living_tree)
        self.assertIn("Branch-2", living_tree)
        self.assertIn("Grazer->Nomad", living_tree)
        self.assertIn("+-- ", living_tree)
        self.assertNotIn("Twig-3", living_tree)

        # --min-peak 5 drops Twig-3 (peak=2) while retaining Root-1 and Branch-2.
        peak_tree = T.render_clade_tree(w, living_only=False, min_peak=5, use_color=False)
        self.assertIn("Root-1", peak_tree)
        self.assertIn("Branch-2", peak_tree)
        self.assertNotIn("Twig-3", peak_tree)

    def test_dispatch_contains_metrics_and_snapshot(self) -> None:
        w = T.TerrariumWorld.create(name="Field", seed=12, width=32, height=16, init_pop=20)
        rep = w.run_epoch(40)
        dispatch = T.compose_dispatch(w, rep)
        self.assertIn("## Dispatch #1 — Ticks 0 → 40", dispatch)
        self.assertIn("```text", dispatch)
        self.assertNotIn("\033[", dispatch)


class TestCLI(unittest.TestCase):
    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = T.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_full_cli_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            world_path = str(Path(tmp) / "world.json")
            journal_path = str(Path(tmp) / "journal.md")

            # 1. init
            code, out, err = self._run_cli([
                "init", "--world", world_path, "--journal", journal_path,
                "--name", "TestBio", "--seed", "55", "--width", "32", "--height", "16",
                "--pop", "18", "--no-color",
            ])
            self.assertEqual(code, 0, err)
            self.assertIn("Initialized terrarium 'TestBio'", out)
            self.assertTrue(Path(world_path).exists())
            self.assertTrue(Path(journal_path).exists())

            # Refuses overwrite without --force
            code_dup, _, err_dup = self._run_cli(["init", "--world", world_path, "--no-color"])
            self.assertEqual(code_dup, 1)
            self.assertIn("already exists", err_dup)

            # 2. step
            code, out, err = self._run_cli([
                "step", "--world", world_path, "--journal", journal_path,
                "--ticks", "30", "--no-color",
            ])
            self.assertEqual(code, 0, err)
            self.assertIn("Dispatch #1 — Ticks 0 → 30", out)
            journal_text = Path(journal_path).read_text(encoding="utf-8")
            self.assertIn("Dispatch #1 — Ticks 0 → 30", journal_text)

            # 3. view (default + flora & fertility heatmaps)
            code, out, _ = self._run_cli(["view", "--world", world_path, "--no-color"])
            self.assertEqual(code, 0)
            self.assertIn("tick 30 (epoch 1)", out)

            code, out, _ = self._run_cli(["view", "--world", world_path, "--heatmap", "--no-color"])
            self.assertEqual(code, 0)
            self.assertIn("[heatmap:flora]", out)

            code, out, _ = self._run_cli(["view", "--world", world_path, "--heatmap", "fertility", "--no-color"])
            self.assertEqual(code, 0)
            self.assertIn("[heatmap:fertility]", out)

            # 4. inspect & tree
            code, out, _ = self._run_cli(["inspect", "--world", world_path, "--top", "4"])
            self.assertEqual(code, 0)
            self.assertIn("Trait Distribution", out)
            self.assertIn("Top Living Clades", out)

            code, out, _ = self._run_cli(["tree", "--world", world_path, "--no-color"])
            self.assertEqual(code, 0)
            self.assertIn("TERRARIUM PHYLOGENY [TestBio]", out)

            code, out, _ = self._run_cli(["tree", "--world", world_path, "--living", "--ascii", "--no-color"])
            self.assertEqual(code, 0)
            self.assertIn("Legend: g Grazer", out)

            # 5. history --csv
            code, out, _ = self._run_cli(["history", "--world", world_path, "--csv"])
            self.assertEqual(code, 0)
            lines = out.strip().splitlines()
            self.assertEqual(lines[0], "t,pop,grazer,nomad,omnivore,hunter,flora,diet,speed,size")
            self.assertGreaterEqual(len(lines), 4)  # header + ticks 0, 10, 20, 30

            # 6. watch --max-ticks 5 --heatmap --save
            code, out, _ = self._run_cli([
                "watch", "--world", world_path, "--max-ticks", "5",
                "--ticks-per-frame", "5", "--fps", "60", "--heatmap", "--save", "--no-color",
            ])
            self.assertEqual(code, 0)
            self.assertIn("[heatmap:flora]", out)
            self.assertIn("Saved terrarium at tick 35", out)
            saved = json.loads(Path(world_path).read_text(encoding="utf-8"))
            self.assertEqual(saved["tick"], 35)

    def test_missing_world_and_bad_args_return_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "nope.json")
            for cmd in (
                ["view", "--world", missing],
                ["step", "--world", missing],
                ["inspect", "--world", missing],
                ["tree", "--world", missing],
                ["history", "--world", missing],
            ):
                code, _, err = self._run_cli(cmd)
                self.assertEqual(code, 1)
                self.assertIn("not found", err)

            code, _, err = self._run_cli(["step", "--world", missing, "--ticks", "-5"])
            self.assertEqual(code, 1)
            self.assertIn("non-negative", err)


if __name__ == "__main__":
    unittest.main()
