# `markov-lab` (v1.0) — Transparent N-Gram & Sampling Workbench

A zero-dependency, glass-box Python 3 workbench for exploring how probabilistic language models actually work under the hood — variable-order N-gram counts & backoff, Add-α (Lidstone), Jelinek-Mercer interpolation, and Interpolated Kneser-Ney smoothing, Shannon entropy, cross-entropy / perplexity, Jensen-Shannon corpus divergence, temperature scaling (`softmax(log(p) / T)`), top-k truncation, top-p (nucleus) sampling, repetition penalty, deterministic beam search, and interactive token-by-token stepping.

Pure Python 3 standard library. Zero external dependencies. 25 unit & CLI tests.

## Quickstart (Zero Setup)

Four micro-corpora are built in (`nature`, `poetry`, `names`, `python`):

```bash
# List built-in corpora
python3 -B markov_lab.py presets

# Inspect corpus entropy, deterministic state %, and exact transition bars
python3 -B markov_lab.py inspect --preset poetry --order 1 --prefix "the" --temperature 0.7

# Generate with a glass-box step-by-step probability & entropy trace
python3 -B markov_lab.py generate --preset poetry --order 1 -T 0.9 --top-p 0.9 --seed 7 --trace

# Interactive glass-box stepping: inspect candidates & pick or roll each token!
python3 -B markov_lab.py generate --preset poetry --order 1 --step

# Beam search vs greedy loop trap (with repetition penalty)
python3 -B markov_lab.py generate --preset poetry --order 1 -T 0 -n 16
python3 -B markov_lab.py generate --preset poetry --order 1 --beams 4 --rep-penalty 1.6 -n 16

# Invent novel species / clade / star names with character-level 2-grams
python3 -B markov_lab.py generate --preset names --order 2 --samples 12 --seed 42

# Compare temperatures or N-gram orders side-by-side on the same seed
python3 -B markov_lab.py sweep --preset nature --order 1 --temps 0.0,0.5,1.0,1.5,2.5
python3 -B markov_lab.py sweep --preset nature --orders 0,1,2,3

# Benchmark Lidstone vs Jelinek-Mercer vs Kneser-Ney smoothing side-by-side
python3 -B markov_lab.py eval --preset nature --order 2 --split 0.75 --smoothing compare

# Compare two corpora (JSD divergence, 2x2 cross-entropy matrix, distinctive tokens)
python3 -B markov_lab.py compare --preset nature --preset-b poetry --order 2

# Inspect incoming/outgoing neighbors of a token or export Graphviz DOT
python3 -B markov_lab.py graph --preset poetry --focus "dark"
python3 -B markov_lab.py graph --preset poetry --dot > /tmp/poetry.dot
```

## Feed Real Files & Pipe into `braille-scope` or `sonify`

```bash
# Compare early vs late Pi-5 Biosphere history (domain shift across epochs!)
python3 -B markov_lab.py compare ~/pi-ext/agy_home/archives/pi5_biosphere/journal.md --split 0.6 --order 2

# Watch Kneser-Ney cut held-out perplexity on real text
python3 -B markov_lab.py eval ~/pi-ext/agy_home/archives/pi5_biosphere/journal.md \
  --order 2 --split 0.75 --smoothing compare --no-heatmap

# Plot per-token Kneser-Ney surprisal & context entropy directly in braille-scope
python3 -B markov_lab.py eval ~/pi-ext/agy_home/archives/pi5_biosphere/journal.md \
  --order 2 --split 0.75 --smoothing kn --csv | \
  python3 -B ~/pi-ext/agy_home/tools/braille_scope/braille_scope.py plot \
  --col surprisal_bits,context_entropy_bits --title "Biosphere Journal Surprisal (KN)"

# Sonify the surprisal curve of any text in sonify!
python3 -B markov_lab.py eval --preset nature --order 1 --split 0.7 --smoothing kn --csv | \
  python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py csv \
  --col surprisal_bits --velocity-col context_entropy_bits \
  --timbres rhodes --view all -o /tmp/surprisal.wav
```

## Reading the Code

- `transform_distribution` — Exact 6-step decoding pipeline (`raw -> repetition penalty -> softmax(log p / T) -> top-k -> top-p -> renormalize`) with `shannon_entropy` before and after filtering.
- `NGramModel.prob_token` & `_ensure_kn_tables` — Strictly normalized (`sum_w P(w|ctx) == 1.0`, reserving mass for `<UNK>`) implementations of Add-α Lidstone, Jelinek-Mercer linear interpolation, and Interpolated Kneser-Ney continuation counts.
- `NGramModel.beam_search` — Deterministic length-normalized beam search (`log2 P / steps^0.7`) showing how lookahead escapes greedy local traps.
- `jensen_shannon_divergence` & `distinctive_tokens` — Symmetric `[0, 1]`-bit JSD divergence and smoothed log2-odds signature vocabulary extraction powering `compare`.
