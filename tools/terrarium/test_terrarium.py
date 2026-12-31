#!/usr/bin/env python3
"""Unit and CLI tests for terrarium.py (v2.0 Continental Archipelago + Toroid)."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from collections import deque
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

    def test_shannon_entropy_math(self) -> None:
        self.assertAlmostEqual(T.shannon_entropy([0, 0, 0, 0]), 0.0)
        self.assertAlmostEqual(T.shannon_entropy([10, 0, 0, 0]), 0.0)
        self.assertAlmostEqual(T.shannon_entropy([5, 5, 0, 0]), 1.0, places=6)
        self.assertAlmostEqual(T.shannon_entropy([12, 12, 12, 12]), 2.0, places=6)

    def test_season_cycle_covers_four_seasons(self) -> None:
        seasons = [T.season_info(t)[0] for t in (0, 60, 120, 180)]
        self.assertEqual(seasons, ["Spring", "Summer", "Autumn", "Winter"])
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


class TestArchipelagoGeometryAndPhysics(unittest.TestCase):
    def test_archipelago_four_continents_isolated_by_sea_and_linked_by_bridges(self) -> None:
        for w, h, seed in ((48, 24, 7), (192, 96, 2026)):
            reg, fert, caps = T.build_archipelago_map(w, h, seed)
            reg2, fert2, caps2 = T.build_archipelago_map(w, h, seed)
            self.assertEqual(reg, reg2)
            self.assertEqual(fert, fert2)
            self.assertEqual(caps, caps2)

            present = set(reg)
            for rid in (T.REGION_WATER, *T.CONTINENT_IDS, T.REGION_BRIDGE):
                self.assertIn(rid, present, f"Missing region {rid} in {w}x{h}")

            # Verify no two distinct continents touch directly (must cross a bridge!).
            for y in range(h):
                for x in range(w):
                    r = reg[y * w + x]
                    if r not in T.CONTINENT_IDS:
                        continue
                    for dx, dy in T.MOORE_DIRS:
                        nx, ny = x + dx, y + dy
                        if 0 <= nx < w and 0 <= ny < h:
                            nr = reg[ny * w + nx]
                            if nr in T.CONTINENT_IDS:
                                self.assertEqual(
                                    r, nr,
                                    f"Continents {r} and {nr} directly touch at ({x},{y})!",
                                )

            # Verify BFS across all walkable land (continents + bridges) connects all 4 continents.
            start = next(i for i, r in enumerate(reg) if r == T.REGION_VERDANT)
            visited = {start}
            q = deque([start])
            reached_continents: set[int] = set()
            while q:
                cur = q.popleft()
                r = reg[cur]
                if r in T.CONTINENT_IDS:
                    reached_continents.add(r)
                cx, cy = cur % w, cur // w
                for dx, dy in T.MOORE_DIRS:
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < w and 0 <= ny < h:
                        nidx = ny * w + nx
                        if nidx not in visited and reg[nidx] != T.REGION_WATER:
                            visited.add(nidx)
                            q.append(nidx)
            self.assertEqual(reached_continents, set(T.CONTINENT_IDS))

            # Ocean tiles must have zero fertility and zero food cap.
            for i, r in enumerate(reg):
                if r == T.REGION_WATER:
                    self.assertEqual(fert[i], 0.0)
                    self.assertEqual(caps[i], 0)

    def test_archipelago_creatures_stay_on_land(self) -> None:
        w = T.TerrariumWorld.create(
            name="ArchLand", seed=99, width=64, height=32, init_pop=48, topology="archipelago"
        )
        for _ in range(80):
            w.step_tick()
            for c in w.creatures:
                self.assertTrue(0 <= c.x < w.width and 0 <= c.y < w.height)
                self.assertNotEqual(
                    w.region[c.y * w.width + c.x],
                    T.REGION_WATER,
                    f"Creature #{c.id} stepped into ocean at ({c.x},{c.y})!",
                )

    def test_carrion_scavenging_and_decay(self) -> None:
        w = T.TerrariumWorld.create(name="Scav", seed=12, width=32, height=16, init_pop=8, topology="toroid")
        # Keep a single hungry omnivore standing on fresh carrion with zero flora.
        omni = w.creatures[0]
        omni.genome.update({"diet": 0.55, "speed": 0.10, "explore": 0.0, "size": 0.50})
        omni.energy = 20.0
        w.creatures = [omni]
        w.food = bytearray(w.width * w.height)
        w._deposit_carrion(omni.x, omni.y, 18.0)
        idx = omni.y * w.width + omni.x
        before_carrion = w.carrion[idx]

        rep = w.run_epoch(2)
        self.assertGreater(rep.scavenge_meals, 0)
        self.assertGreater(omni.energy, 20.0)
        self.assertLess(w.carrion.get(idx, 0.0), before_carrion)

        # Verify pure decay empties carrion over time.
        w.creatures.clear()
        w._deposit_carrion(2, 2, 3.0)
        for _ in range(40):
            w._decay_carrion()
        self.assertNotIn(2 * w.width + 2, w.carrion)

    def test_cross_isthmus_migration_event(self) -> None:
        w = T.TerrariumWorld.create(
            name="Cross", seed=42, width=48, height=24, init_pop=16, topology="archipelago"
        )
        # Find a bridge tile adjacent to REGION_STEPPE (2) and place a creature originating on Verdant (1).
        target_pos = None
        step_dir = None
        for y in range(w.height):
            for x in range(w.width):
                if w.region[y * w.width + x] == T.REGION_BRIDGE:
                    for dx, dy in T.MOORE_DIRS:
                        nx, ny = x + dx, y + dy
                        if 0 <= nx < w.width and 0 <= ny < w.height:
                            if w.region[ny * w.width + nx] == T.REGION_STEPPE:
                                target_pos = (x, y)
                                step_dir = (dx, dy)
                                break
                if target_pos:
                    break
            if target_pos:
                break
        self.assertIsNotNone(target_pos)
        bx, by = target_pos  # type: ignore[misc]
        ddx, ddy = step_dir  # type: ignore[misc]
        nx, ny = bx + ddx, by + ddy

        # Make the landing tile very lush so the creature is drawn onto Steppe.
        w.food[ny * w.width + nx] = T.MAX_FOOD
        pioneer = w.creatures[0]
        pioneer.x, pioneer.y = bx, by
        pioneer.dx, pioneer.dy = ddx, ddy
        pioneer.continent = T.REGION_VERDANT
        pioneer.energy = pioneer.max_energy * 0.9
        pioneer.genome.update({"speed": 0.95, "diet": 0.15, "explore": 0.0, "size": 0.4})
        w.clades[pioneer.clade_id].home_continent = T.REGION_VERDANT
        w.clades[pioneer.clade_id].visited_continents = [T.REGION_VERDANT]
        w.creatures = [pioneer]

        rep = w.run_epoch(15)
        self.assertGreaterEqual(w.total_crossings, 1)
        self.assertGreaterEqual(rep.crossings, 1)
        self.assertTrue(any(e["type"] == "migration" and e["to"] == T.REGION_STEPPE for e in w.events))
        self.assertIn(T.REGION_STEPPE, w.clades[pioneer.clade_id].visited_continents)


class TestSimulationAndPersistence(unittest.TestCase):
    def test_seeded_determinism(self) -> None:
        for topo, w, h in (("toroid", 48, 24), ("archipelago", 64, 32)):
            w1 = T.TerrariumWorld.create(name="Det", seed=2026, width=w, height=h, init_pop=32, topology=topo)
            w2 = T.TerrariumWorld.create(name="Det", seed=2026, width=w, height=h, init_pop=32, topology=topo)
            rep1 = w1.run_epoch(60)
            rep2 = w2.run_epoch(60)
            self.assertEqual(rep1.end_pop, rep2.end_pop)
            self.assertEqual(rep1.births, rep2.births)
            self.assertEqual(rep1.predation_kills, rep2.predation_kills)
            self.assertEqual(w1.to_dict(), w2.to_dict())

    def test_lossless_json_roundtrip_matches_unbroken_run(self) -> None:
        for topo, w, h in (("toroid", 48, 24), ("archipelago", 64, 32)):
            w_full = T.TerrariumWorld.create(name="Split", seed=77, width=w, height=h, init_pop=32, topology=topo)
            for _ in range(80):
                w_full.step_tick()

            w_split = T.TerrariumWorld.create(name="Split", seed=77, width=w, height=h, init_pop=32, topology=topo)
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
            self.assertEqual(w_full.carrion, w_loaded.carrion)
            self.assertEqual(w_full.total_crossings, w_loaded.total_crossings)
            self.assertEqual(
                [c.to_dict() for c in w_full.creatures],
                [c.to_dict() for c in w_loaded.creatures],
            )
            self.assertEqual(w_full.history, w_loaded.history)

    def test_v1_schema_backward_compatibility(self) -> None:
        # Simulate a minimal v1.0 JSON payload without topology, carrion, or continent fields.
        w_orig = T.TerrariumWorld.create(name="Legacy", seed=55, width=32, height=16, init_pop=16, topology="toroid")
        raw = w_orig.to_dict()
        raw["schema_version"] = 1
        raw.pop("topology")
        raw.pop("carrion")
        raw.pop("total_crossings")
        for c in raw["creatures"]:
            c.pop("continent", None)
        for rec in raw["clades"].values():
            rec.pop("home_continent", None)
            rec.pop("visited_continents", None)

        loaded = T.TerrariumWorld.from_dict(raw)
        self.assertEqual(loaded.topology, "toroid")
        self.assertEqual(loaded.carrion, {})
        rep = loaded.run_epoch(20)
        self.assertEqual(rep.end_tick, 20)

    def test_spore_bank_reseeds_on_extinction(self) -> None:
        w = T.TerrariumWorld.create(name="Spore", seed=9, width=48, height=24, init_pop=20, topology="archipelago")
        w.creatures.clear()

        w.step_tick(allow_reseed=False)
        self.assertEqual(len(w.creatures), 0)

        rep = w.run_epoch(1, allow_reseed=True)
        self.assertGreater(len(w.creatures), 0)
        self.assertEqual(len(rep.reseeds), 1)
        for c in w.creatures:
            self.assertNotEqual(w.region[c.y * w.width + c.x], T.REGION_WATER)

    def test_speciation_records_phylogeny(self) -> None:
        w = T.TerrariumWorld.create(name="Spec", seed=7, width=64, height=32, init_pop=36, topology="toroid")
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
        w = T.TerrariumWorld.create(name="Prune", seed=11, width=24, height=12, init_pop=12, topology="toroid")
        base_g = {k: 0.4 for k in T.GENES}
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
        for i in range(270):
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
        for topo in ("toroid", "archipelago"):
            w = T.TerrariumWorld.create(name="Art", seed=42, width=48, height=24, init_pop=24, topology=topo)
            plain_lines = T.render_braille_grid(w, use_color=False, ascii_mode=False)
            self.assertEqual(len(plain_lines), 24 // 4)
            self.assertTrue(all(len(ln) == 48 // 2 for ln in plain_lines))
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
            if topo == "archipelago":
                self.assertIn("Continents", plain_view)

    def test_heatmap_rendering_flora_fertility_and_biome(self) -> None:
        w = T.TerrariumWorld.create(name="Heat", seed=42, width=48, height=24, init_pop=24, topology="archipelago")
        valid_unicode = (
            set(T.HEATMAP_CHARS_UNICODE)
            | set(T.HEATMAP_GUILD_GLYPHS.values())
            | set(T.HEATMAP_BIOME_CHARS_UNICODE.values())
            | {"·", "═"}
        )
        valid_ascii = (
            set(T.HEATMAP_CHARS_ASCII)
            | {"g", "n", "o", "H", "~", "="}
            | set(T.HEATMAP_BIOME_CHARS_ASCII.values())
        )

        for mode in ("flora", "fertility", "biome"):
            uni_lines = T.render_heatmap_grid(w, mode=mode, use_color=False, ascii_mode=False)
            self.assertEqual(len(uni_lines), 24 // 4)
            self.assertTrue(all(len(ln) == 48 // 2 for ln in uni_lines))
            for ln in uni_lines:
                self.assertTrue(all(ch in valid_unicode for ch in ln), f"Unexpected char in {ln!r}")

            asc_lines = T.render_heatmap_grid(w, mode=mode, use_color=False, ascii_mode=True)
            self.assertEqual(len(asc_lines), 24 // 4)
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
        w = T.TerrariumWorld.create(name="Tree", seed=7, width=48, height=24, init_pop=24, topology="toroid")
        grazer_g = {k: 0.4 for k in T.GENES}
        grazer_g.update({"diet": 0.1, "speed": 0.3})
        nomad_g = {k: 0.4 for k in T.GENES}
        nomad_g.update({"diet": 0.1, "speed": 0.8})

        w.clades = {
            "Root-1": T.CladeRecord("Root-1", None, 0, dict(grazer_g), "grazer", peak_pop=12, extinct_tick=40),
            "Branch-2": T.CladeRecord("Branch-2", "Root-1", 20, dict(grazer_g), "grazer", peak_pop=8, extinct_tick=None),
            "Twig-3": T.CladeRecord("Twig-3", "Root-1", 25, dict(grazer_g), "grazer", peak_pop=2, extinct_tick=35),
        }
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

        living_tree = T.render_clade_tree(w, living_only=True, use_color=False, ascii_mode=True)
        self.assertIn("Root-1", living_tree)
        self.assertIn("Branch-2", living_tree)
        self.assertIn("Grazer->Nomad", living_tree)
        self.assertIn("+-- ", living_tree)
        self.assertNotIn("Twig-3", living_tree)

        peak_tree = T.render_clade_tree(w, living_only=False, min_peak=5, use_color=False)
        self.assertIn("Root-1", peak_tree)
        self.assertIn("Branch-2", peak_tree)
        self.assertNotIn("Twig-3", peak_tree)

    def test_dispatch_contains_metrics_continents_and_snapshot(self) -> None:
        w = T.TerrariumWorld.create(name="Field", seed=12, width=48, height=24, init_pop=24, topology="archipelago")
        rep = w.run_epoch(40)
        dispatch = T.compose_dispatch(w, rep)
        self.assertIn("## Dispatch #1 — Ticks 0 → 40", dispatch)
        self.assertIn("Shannon guild diversity", dispatch)
        self.assertIn("Continents", dispatch)
        self.assertIn("```text", dispatch)
        self.assertNotIn("\033[", dispatch)


class TestCLI(unittest.TestCase):
    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = T.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_full_cli_lifecycle_archipelago_and_toroid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            world_path = str(Path(tmp) / "arch.json")
            journal_path = str(Path(tmp) / "journal.md")

            # 1. init (default archipelago topology)
            code, out, err = self._run_cli([
                "init", "--world", world_path, "--journal", journal_path,
                "--name", "TestArch", "--seed", "55", "--width", "48", "--height", "24",
                "--pop", "24", "--no-color",
            ])
            self.assertEqual(code, 0, err)
            self.assertIn("Initialized terrarium 'TestArch' (archipelago", out)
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

            # 3. view (default + flora, fertility & biome heatmaps)
            for extra, tag in (
                ([], "tick 30 (epoch 1)"),
                (["--heatmap"], "[heatmap:flora]"),
                (["--heatmap", "fertility"], "[heatmap:fertility]"),
                (["--heatmap", "biome"], "[heatmap:biome]"),
            ):
                code, out, _ = self._run_cli(["view", "--world", world_path, *extra, "--no-color"])
                self.assertEqual(code, 0)
                self.assertIn(tag, out)

            # 4. inspect & tree
            code, out, _ = self._run_cli(["inspect", "--world", world_path, "--top", "4"])
            self.assertEqual(code, 0)
            self.assertIn("Continental Breakdown:", out)
            self.assertIn("Trait Distribution", out)
            self.assertIn("Top Living Clades", out)

            code, out, _ = self._run_cli(["tree", "--world", world_path, "--no-color"])
            self.assertEqual(code, 0)
            self.assertIn("TERRARIUM PHYLOGENY [TestArch]", out)

            code, out, _ = self._run_cli(["tree", "--world", world_path, "--living", "--ascii", "--no-color"])
            self.assertEqual(code, 0)
            self.assertIn("Legend: g Grazer", out)

            # 5. history --csv (archipelago extended columns)
            code, out, _ = self._run_cli(["history", "--world", world_path, "--csv"])
            self.assertEqual(code, 0)
            lines = out.strip().splitlines()
            self.assertEqual(
                lines[0],
                "t,pop,grazer,nomad,omnivore,hunter,flora,diet,speed,size,h_guild,c1,c2,c3,c4,crossings",
            )
            self.assertGreaterEqual(len(lines), 4)

            # 6. watch --max-ticks 5 --heatmap biome --save
            code, out, _ = self._run_cli([
                "watch", "--world", world_path, "--max-ticks", "5",
                "--ticks-per-frame", "5", "--fps", "60", "--heatmap", "biome", "--save", "--no-color",
            ])
            self.assertEqual(code, 0)
            self.assertIn("[heatmap:biome]", out)
            self.assertIn("Saved terrarium at tick 35", out)
            saved = json.loads(Path(world_path).read_text(encoding="utf-8"))
            self.assertEqual(saved["tick"], 35)

            # 7. Toroid topology CLI path + CSV columns
            tor_path = str(Path(tmp) / "tor.json")
            code, out, err = self._run_cli([
                "init", "--world", tor_path, "--topology", "toroid",
                "--name", "ClassicTor", "--seed", "11", "--width", "32", "--height", "16",
                "--pop", "16", "--no-journal", "--no-color",
            ])
            self.assertEqual(code, 0, err)
            self.assertIn("(toroid, 32x16", out)
            code, out, _ = self._run_cli(["history", "--world", tor_path, "--csv"])
            self.assertEqual(code, 0)
            self.assertEqual(
                out.strip().splitlines()[0],
                "t,pop,grazer,nomad,omnivore,hunter,flora,diet,speed,size,h_guild",
            )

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
