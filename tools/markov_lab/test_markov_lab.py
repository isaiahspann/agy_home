#!/usr/bin/env python3
"""Unit and CLI tests for markov_lab."""

from __future__ import annotations

import csv
import io
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import markov_lab as ml


SCRIPT = str(Path(__file__).resolve().parent / "markov_lab.py")


class TestTokenization(unittest.TestCase):
    def test_word_roundtrip_punctuation(self) -> None:
        text = "Pi-5 nomads don't stop, even at 2.5!"
        toks = ml.tokenize(text, mode="word")
        self.assertIn("Pi-5", toks)
        self.assertIn("don't", toks)
        self.assertIn("2.5", toks)
        self.assertEqual(ml.detokenize(toks, mode="word"), text)

    def test_char_mode_exact(self) -> None:
        toks = ml.tokenize("bryn", mode="char")
        self.assertEqual(toks, ["b", "r", "y", "n"])
        self.assertEqual(ml.detokenize(toks, mode="char"), "bryn")


class TestSamplingMath(unittest.TestCase):
    def test_shannon_entropy_known_values(self) -> None:
        self.assertAlmostEqual(ml.shannon_entropy([1.0]), 0.0, places=9)
        self.assertAlmostEqual(ml.shannon_entropy([0.5, 0.5]), 1.0, places=9)
        self.assertAlmostEqual(
            ml.shannon_entropy([0.25, 0.25, 0.25, 0.25]), 2.0, places=9
        )

    def test_temperature_monotonic_entropy(self) -> None:
        counts = {"a": 10, "b": 4, "c": 2, "d": 1}
        _, h_raw, h_greedy = ml.transform_distribution(counts, temperature=0.0)
        _, _, h_cold = ml.transform_distribution(counts, temperature=0.4)
        _, _, h_unit = ml.transform_distribution(counts, temperature=1.0)
        _, _, h_hot = ml.transform_distribution(counts, temperature=2.5)

        self.assertAlmostEqual(h_greedy, 0.0, places=9)
        self.assertAlmostEqual(h_unit, h_raw, places=9)
        self.assertLess(h_greedy, h_cold)
        self.assertLess(h_cold, h_unit)
        self.assertLess(h_unit, h_hot)
        self.assertLessEqual(h_hot, 2.0 + 1e-9)  # max entropy for 4 items is 2 bits

    def test_top_k_and_top_p_normalization(self) -> None:
        counts = {"a": 50, "b": 30, "c": 15, "d": 5}
        cands_k, _, _ = ml.transform_distribution(counts, temperature=1.0, top_k=2)
        kept_k = [c for c in cands_k if c.kept]
        self.assertEqual([c.token for c in kept_k], ["a", "b"])
        self.assertAlmostEqual(sum(c.p_final for c in cands_k), 1.0, places=9)

        # top_p=0.75 should keep 'a' (0.50) + 'b' (0.30 -> cum 0.80 >= 0.75)
        cands_p, _, _ = ml.transform_distribution(counts, temperature=1.0, top_p=0.75)
        kept_p = [c for c in cands_p if c.kept]
        self.assertEqual([c.token for c in kept_p], ["a", "b"])
        self.assertAlmostEqual(sum(c.p_final for c in cands_p), 1.0, places=9)

        # top_p=0.10 must still keep at least the single top token
        cands_min, _, _ = ml.transform_distribution(counts, temperature=1.0, top_p=0.10)
        kept_min = [c for c in cands_min if c.kept]
        self.assertEqual([c.token for c in kept_min], ["a"])
        self.assertAlmostEqual(kept_min[0].p_final, 1.0, places=9)

    def test_repetition_penalty_dampens_and_breaks_greedy_loops(self) -> None:
        counts = {"loop": 6, "escape": 4}
        cands_plain, _, _ = ml.transform_distribution(counts, temperature=0.0)
        self.assertEqual(cands_plain[0].token, "loop")
        self.assertFalse(cands_plain[0].penalized)

        # Penalizing 'loop' by 2.0 drops its effective weight 6/2=3 < 4 -> flips greedy!
        cands_pen, _, _ = ml.transform_distribution(
            counts, temperature=0.0, rep_penalty=2.0, recent_tokens=["loop"]
        )
        self.assertEqual(cands_pen[0].token, "escape")
        self.assertAlmostEqual(sum(c.p_final for c in cands_pen), 1.0, places=9)
        by_tok = {c.token: c for c in cands_pen}
        self.assertTrue(by_tok["loop"].penalized)
        self.assertFalse(by_tok["escape"].penalized)

        # Soft sampling with rep_penalty reduces probability of recent token
        cands_soft, _, _ = ml.transform_distribution(
            counts, temperature=1.0, rep_penalty=2.0, recent_tokens=["loop"]
        )
        by_soft = {c.token: c for c in cands_soft}
        self.assertAlmostEqual(by_soft["loop"].p_final, 3.0 / 7.0, places=9)
        self.assertAlmostEqual(by_soft["escape"].p_final, 4.0 / 7.0, places=9)


class TestNGramModel(unittest.TestCase):
    def test_backoff_and_no_backoff(self) -> None:
        seqs = ml.prepare_sequences("alpha beta gamma delta", mode="word")
        model = ml.NGramModel(order=2, mode="word").fit_sequences(seqs)

        # Exact order-2 hit: ("alpha", "beta") -> "gamma"
        ord_u, ctx, counts = model.lookup(["alpha", "beta"], backoff=True)
        self.assertEqual(ord_u, 2)
        self.assertEqual(ctx, ("alpha", "beta"))
        self.assertEqual(dict(counts), {"gamma": 1})

        # Unseen bigram ("zzz", "beta") backs off to order-1 ("beta",) -> "gamma"
        ord_u, ctx, counts = model.lookup(["zzz", "beta"], backoff=True)
        self.assertEqual(ord_u, 1)
        self.assertEqual(ctx, ("beta",))
        self.assertEqual(dict(counts), {"gamma": 1})

        # Without backoff, returns empty counts
        ord_u, _, counts = model.lookup(["zzz", "beta"], backoff=False)
        self.assertEqual(ord_u, 2)
        self.assertEqual(len(counts), 0)

    def test_deterministic_seeded_generation(self) -> None:
        seqs = ml.prepare_sequences(str(ml.PRESETS["poetry"]["text"]), mode="word")
        m = ml.NGramModel(order=1, mode="word").fit_sequences(seqs)
        out1, tr1 = m.generate(length=25, temperature=1.0, seed=123)
        out2, tr2 = m.generate(length=25, temperature=1.0, seed=123)
        self.assertEqual(out1, out2)
        self.assertEqual(len(tr1), len(tr2))
        self.assertEqual(len(tr1), 25)

    def test_by_line_char_names_terminates_on_eos(self) -> None:
        seqs = ml.prepare_sequences(
            str(ml.PRESETS["names"]["text"]), mode="char", by_line=True
        )
        m = ml.NGramModel(order=2, mode="char", by_line=True).fit_sequences(seqs)
        gen, trace = m.generate(length=30, temperature=0.9, seed=7)
        name = ml.detokenize(gen, mode="char")
        self.assertGreaterEqual(len(name), 2)
        self.assertLessEqual(len(name), 30)
        self.assertGreater(len(trace), 0)

    def test_eval_distribution_normalized_and_perplexity_valid(self) -> None:
        seqs = ml.prepare_sequences(str(ml.PRESETS["nature"]["text"]), mode="word")
        flat = seqs[0]
        cut = int(len(flat) * 0.75)
        model = ml.NGramModel(order=2, mode="word").fit_sequences([flat[:cut]])

        # Verify exact normalization over vocab + <UNK> for an arbitrary context
        alpha = 0.25
        v_eff = len(model.vocab) + 1
        _, _, counts = model.lookup(["the", "northern"], backoff=True)
        n_ctx = sum(counts.values())
        denom = n_ctx + alpha * v_eff
        total_prob = sum((counts.get(w, 0) + alpha) / denom for w in model.vocab)
        total_prob += alpha / denom  # <UNK> bucket
        self.assertAlmostEqual(total_prob, 1.0, places=10)

        # Held-out evaluation has finite perplexity >= 1.0
        summary = model.evaluate_sequences([flat[cut:]], alpha=alpha, backoff=True)
        self.assertGreater(summary.total_tokens, 0)
        self.assertFalse(math.isinf(summary.perplexity))
        self.assertGreaterEqual(summary.perplexity, 1.0)

        # Training set perplexity should be strictly lower than unseen gibberish
        train_eval = model.evaluate_sequences([flat[:cut]], alpha=alpha, backoff=True)
        oov_eval = model.evaluate_sequences(
            [["xylophone", "quantum", "zepplin", "blorb"]], alpha=alpha, backoff=True
        )
        self.assertLess(train_eval.perplexity, oov_eval.perplexity)
        self.assertEqual(oov_eval.oov_count, 4)

    def test_eval_alpha_zero_flags_inf_on_unseen(self) -> None:
        model = ml.NGramModel(order=1, mode="word").fit_sequences([["a", "b", "c"]])
        summary = model.evaluate_sequences([["a", "z"]], alpha=0.0, backoff=True)
        self.assertEqual(summary.zero_prob_count, 1)
        self.assertTrue(math.isinf(summary.perplexity))

    def test_recombination_novelty_and_memorization(self) -> None:
        # Two overlapping sequences sharing 'b'
        model = ml.NGramModel(order=1, mode="word", by_line=True).fit_sequences(
            [["a", "b", "c"], ["x", "b", "y"]]
        )
        # Exact training line: 0% 3-gram novelty, memorized=True
        nov, tot, frac, span = model.novelty_rate(["a", "b", "c"])
        self.assertEqual((nov, tot, span), (0, 1, 3))
        self.assertAlmostEqual(frac, 0.0)
        self.assertTrue(model.is_memorized(["a", "b", "c"]))

        # Recombined branch ("a", "b", "y"): valid order-1 path, 100% novel 3-gram, not memorized
        nov2, tot2, frac2, span2 = model.novelty_rate(["a", "b", "y"])
        self.assertEqual((nov2, tot2, span2), (1, 1, 3))
        self.assertAlmostEqual(frac2, 1.0)
        self.assertFalse(model.is_memorized(["a", "b", "y"]))

    def test_all_smoothers_strictly_normalized(self) -> None:
        seqs = ml.prepare_sequences(str(ml.PRESETS["nature"]["text"]), mode="word")
        for order in (0, 1, 2):
            model = ml.NGramModel(order=order, mode="word").fit_sequences(seqs)
            contexts = [
                ("the", "northern"),  # observed bigram
                ("zzz", "northern"),  # partial backoff
                ("zzz", "yyy"),       # completely unseen context
            ]
            for smoothing in ("lidstone", "interp", "kn"):
                for ctx in contexts:
                    total = sum(
                        model.prob_token(w, ctx, smoothing=smoothing, alpha=0.15)[0]
                        for w in model.vocab
                    )
                    # Add <UNK> probability
                    total += model.prob_token(
                        "__unseen_token__", ctx, smoothing=smoothing, alpha=0.15
                    )[0]
                    self.assertAlmostEqual(
                        total,
                        1.0,
                        places=9,
                        msg=f"Failed normalization for order={order}, smoothing={smoothing}, ctx={ctx}",
                    )

    def test_kneser_ney_continuation_san_francisco_effect(self) -> None:
        # "francisco" occurs 4x ONLY after "san"; "rain" occurs 4x after 4 distinct words
        seqs = [
            ["san", "francisco", "san", "francisco", "san", "francisco", "san", "francisco"],
            ["cold", "rain", "warm", "rain", "soft", "rain", "silver", "rain"],
        ]
        model = ml.NGramModel(order=1, mode="word").fit_sequences(seqs)
        # In a brand-new unseen context, KN should strongly prefer versatile "rain" over "francisco"
        p_fran = model.prob_token("francisco", ("unknown",), smoothing="kn")[0]
        p_rain = model.prob_token("rain", ("unknown",), smoothing="kn")[0]
        self.assertGreater(p_rain, p_fran)

    def test_beam_search_outperforms_greedy_on_trap_graph(self) -> None:
        # From <BOS>: "trap" has 6/10 = 0.60, "good" has 4/10 = 0.40.
        # After "trap", 6 different dead-end tokens each have 1/6 = 0.167 (total path 0.10).
        # After "good", "gold" is deterministic 4/4 = 1.00 (total path 0.40 > 0.10!).
        seqs = [
            ["trap", "d1"],
            ["trap", "d2"],
            ["trap", "d3"],
            ["trap", "d4"],
            ["trap", "d5"],
            ["trap", "d6"],
            ["good", "gold"],
            ["good", "gold"],
            ["good", "gold"],
            ["good", "gold"],
        ]
        model = ml.NGramModel(order=1, mode="word", by_line=True).fit_sequences(seqs)
        greedy_toks, _ = model.generate(length=5, temperature=0.0, seed=1)
        self.assertEqual(greedy_toks[0], "trap")

        beams = model.beam_search(beam_width=3, length=5, temperature=1.0)
        self.assertGreaterEqual(len(beams), 2)
        self.assertEqual(beams[0].tokens, ["good", "gold"])
        self.assertGreater(beams[0].log2_prob, beams[1].log2_prob)


class TestDivergence(unittest.TestCase):
    def test_jsd_bounds_and_symmetry(self) -> None:
        a = {"x": 3, "y": 1}
        b = {"y": 2, "z": 2}
        c = {"p": 5, "q": 5}
        self.assertAlmostEqual(ml.jensen_shannon_divergence(a, a), 0.0, places=9)
        self.assertAlmostEqual(
            ml.jensen_shannon_divergence(a, b),
            ml.jensen_shannon_divergence(b, a),
            places=9,
        )
        self.assertAlmostEqual(ml.jensen_shannon_divergence(a, c), 1.0, places=9)

    def test_distinctive_tokens_separates_corpora(self) -> None:
        a = {"oasis": 5, "ridge": 4, "the": 3}
        b = {"harbor": 5, "lantern": 4, "the": 3}
        top_a, top_b = ml.distinctive_tokens(a, b, top_n=2)
        self.assertEqual([t for t, _, _, _ in top_a], ["oasis", "ridge"])
        self.assertEqual([t for t, _, _, _ in top_b], ["harbor", "lantern"])


class TestCLI(unittest.TestCase):
    def run_cli(self, *args: str, stdin_data: str | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-B", SCRIPT, *args],
            input=stdin_data,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_presets_and_inspect(self) -> None:
        res = self.run_cli("presets", "--no-color")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("nature", res.stdout)
        self.assertIn("names", res.stdout)

        res2 = self.run_cli(
            "inspect", "--preset", "poetry", "--order", "1",
            "--prefix", "the", "--no-color", "--ascii",
        )
        self.assertEqual(res2.returncode, 0, res2.stderr)
        self.assertIn("MARKOV-LAB INSPECT", res2.stdout)
        self.assertIn("Transitions after [the]", res2.stdout)
        self.assertNotIn("\033[", res2.stdout)

    def test_generate_with_trace_and_sweep(self) -> None:
        res = self.run_cli(
            "generate", "--preset", "poetry", "--order", "1",
            "-n", "12", "--seed", "5", "--trace", "--no-color",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Glass-Box Sampling Trace:", res.stdout)

        res_swp = self.run_cli(
            "sweep", "--preset", "nature", "--orders", "0,1,2",
            "-n", "15", "--seed", "9", "--no-color",
        )
        self.assertEqual(res_swp.returncode, 0, res_swp.stderr)
        self.assertIn("order=0", res_swp.stdout)
        self.assertIn("order=2", res_swp.stdout)

    def test_eval_csv_and_stdin(self) -> None:
        sample = "red fish blue fish one fish two fish red fish blue fish\n"
        res = self.run_cli("eval", "-", "--order", "1", "--split", "0.6", "--csv", stdin_data=sample)
        self.assertEqual(res.returncode, 0, res.stderr)
        rows = list(csv.DictReader(io.StringIO(res.stdout)))
        self.assertGreater(len(rows), 0)
        self.assertIn("surprisal_bits", rows[0])
        self.assertIn("context_entropy_bits", rows[0])
        for row in rows:
            self.assertGreaterEqual(float(row["surprisal_bits"]), 0.0)

    def test_graph_focus_and_dot(self) -> None:
        res = self.run_cli(
            "graph", "--preset", "poetry", "--focus", "dark", "--no-color", "--ascii"
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Neighborhood of [dark]", res.stdout)
        self.assertIn("->", res.stdout)

        res_dot = self.run_cli("graph", "--preset", "poetry", "--dot", "--max-edges", "15")
        self.assertEqual(res_dot.returncode, 0, res_dot.stderr)
        self.assertTrue(res_dot.stdout.startswith("digraph markov_lab {"))
        self.assertIn("}", res_dot.stdout)

    def test_file_input_multiple_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            f1 = Path(tmp) / "a.txt"
            f2 = Path(tmp) / "b.txt"
            f1.write_text("wind blows over cold stone.", encoding="utf-8")
            f2.write_text("wind carries warm rain over green moss.", encoding="utf-8")
            res = self.run_cli("inspect", str(f1), str(f2), "--order", "1", "--no-color")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("a.txt + b.txt", res.stdout)

    def test_eval_smoothing_compare_and_kn(self) -> None:
        res = self.run_cli(
            "eval", "--preset", "nature", "--order", "2", "--split", "0.75",
            "--smoothing", "compare", "--no-heatmap", "--no-color", "--ascii",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("MARKOV-LAB EVAL COMPARE", res.stdout)
        self.assertIn("lidstone", res.stdout)
        self.assertIn("interp", res.stdout)
        self.assertIn("kn", res.stdout)
        self.assertIn("* best", res.stdout)

        res_kn = self.run_cli(
            "eval", "--preset", "poetry", "--order", "1", "--split", "0.7",
            "--smoothing", "kn", "--csv",
        )
        self.assertEqual(res_kn.returncode, 0, res_kn.stderr)
        rows = list(csv.DictReader(io.StringIO(res_kn.stdout)))
        self.assertGreater(len(rows), 0)

    def test_generate_beams_and_interactive_step(self) -> None:
        res_beam = self.run_cli(
            "generate", "--preset", "poetry", "--order", "1",
            "--beams", "3", "--rep-penalty", "1.5", "-n", "12",
            "--trace", "--no-color",
        )
        self.assertEqual(res_beam.returncode, 0, res_beam.stderr)
        self.assertIn("Top 3 Beam Hypotheses", res_beam.stdout)
        self.assertIn("Glass-Box Sampling Trace:", res_beam.stdout)

        res_step = self.run_cli(
            "generate", "--preset", "poetry", "--order", "1",
            "--step", "--seed", "7", "-n", "8", "--no-color",
            stdin_data="1\n\ng\nq\n",
        )
        self.assertEqual(res_step.returncode, 0, res_step.stderr)
        self.assertIn("Final Interactive Output:", res_step.stdout)
        self.assertIn("3 steps", res_step.stdout)

    def test_compare_presets_and_split(self) -> None:
        res = self.run_cli(
            "compare", "--preset", "nature", "--preset-b", "poetry",
            "--order", "2", "--top-n", "5", "--no-color", "--ascii",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("MARKOV-LAB COMPARE", res.stdout)
        self.assertIn("Unigram JSD:", res.stdout)
        self.assertIn("Cross-Entropy & Perplexity Matrix:", res.stdout)
        self.assertIn("Signature Tokens Enriched in A", res.stdout)

        res_split = self.run_cli(
            "compare", "--preset", "nature", "--split", "0.5",
            "--order", "1", "--no-color",
        )
        self.assertEqual(res_split.returncode, 0, res_split.stderr)
        self.assertIn("first 50%", res_split.stdout)
        self.assertIn("last 50%", res_split.stdout)


if __name__ == "__main__":
    unittest.main()
