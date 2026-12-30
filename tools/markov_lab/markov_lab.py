#!/usr/bin/env python3
"""markov_lab — Transparent Zero-Dependency N-Gram & Sampling Workbench.

A glass-box counterpoint to modern language models: train variable-order word
or character N-gram chains on any text (or built-in corpora), inspect exact
transition probabilities, experiment with temperature / top-k / top-p (nucleus)
/ repetition-penalty sampling, compare beam search against greedy & stochastic
decoding, step through generation interactively, compare corpora with
Jensen-Shannon divergence & cross-entropy matrices, compare Lidstone vs
Jelinek-Mercer interpolation vs Kneser-Ney smoothing, render transition graphs,
and stream token-by-token surprisal CSV into braille-scope and sonify.

Pure Python 3 standard library. Zero external dependencies.
"""

from __future__ import annotations

import argparse
import collections
import csv
import math
import random
import re
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

__version__ = "1.0.0"

# ---------------------------------------------------------------------------
# Special sentinel tokens
# ---------------------------------------------------------------------------

BOS = "<BOS>"
EOS = "<EOS>"
UNK = "<UNK>"

# ---------------------------------------------------------------------------
# Built-in micro-corpora (zero setup required to explore)
# ---------------------------------------------------------------------------

PRESETS: Dict[str, Dict[str, object]] = {
    "nature": {
        "description": "Natural history & biosphere field observations (word-level)",
        "default_mode": "word",
        "default_by_line": False,
        "text": """\
Dawn settles over the northern basin as cool mist rises from the reeds.
Fast nomads cross the dry ridge before sunrise, following fresh shoots along the western oasis.
Slow grazers linger near the wet meadow where moss and wild clover grow thick after rain.
When autumn wind cools the valley, the herds turn south toward warmer springs.
At dusk a lone hunter watches from the basalt shelf, waiting for stragglers near the creek.
Spring rain softens the clay floor and wakes dormant seeds beneath the ferns.
Along the eastern creek, bright lichens spread across the damp stone while beetles trace narrow trails.
When food grows scarce in winter, small lineages vanish from the ridge and only patient foragers endure.
A sudden thaw floods the low marsh, drawing flocks of swift nomads back to the northern oasis.
Over many seasons the valley remembers every migration, every drought, and every quiet recovery.
Tall grasses bend in the morning wind as the eastern herd moves calmly along the shallow river.
Beneath the canopy, pale fungi break down fallen bark and return dark richness to the soil.
Every autumn the northern basin grows quiet while the southern springs hum with restless grazers.
Whenever the marsh dries out, swift scouts range far across the sand to locate hidden water.
By noon the basalt ridge shimmers with heat and the hunters retreat into narrow shade.
""",
    },
    "poetry": {
        "description": "Rhythmic short verses about tides, stars, and glass machines",
        "default_mode": "word",
        "default_by_line": True,
        "text": """\
Silver waves remember the quiet shore beneath a pale moon.
Quiet stars drift above the dark sea while glass clocks hum.
A silver lantern burns beside the cold harbor in winter mist.
Cold wind carries salt across the dark pier and wakes the tide.
Beneath the pale stars, small gears turn in silver light.
The quiet tide returns to the dark shore with every moon.
Warm copper wires hum softly inside a cold glass lantern.
Along the harbor wall, wet stone shines under silver rain.
A distant bell rings across the winter sea before the dawn.
Pale mist folds over the quiet water while the harbor sleeps.
Every wave traces a silver arc across the dark sand.
Inside the small workshop, brass clocks measure the quiet night.
The winter moon leans low above the cold salt wind.
Soft rain taps the glass window as the tide climbs high.
Beneath the harbor lantern, dark water mirrors a pale star.
""",
    },
    "names": {
        "description": "Botanical, clade & star names (great in --mode char --by-line)",
        "default_mode": "char",
        "default_by_line": True,
        "text": """\
aera
alder
amara
arion
astra
bryn
cael
calyx
cinder
cora
cyra
dune
elyn
ember
fenn
flora
gale
haze
iria
juno
kael
kora
lira
luma
lyra
mira
mora
nava
nova
nyx
opal
orion
pyra
quen
riven
rowan
ryn
sable
sera
soli
sora
sylva
tala
tera
thorn
vale
vega
vera
wren
zephyr
""",
    },
    "python": {
        "description": "Idiomatic Python functions (fun for syntax vs identifier entropy)",
        "default_mode": "word",
        "default_by_line": False,
        "text": """\
def clamp(value, low, high):
    if value < low:
        return low
    if value > high:
        return high
    return value

def mean(values):
    if not values:
        return 0.0
    total = 0.0
    for value in values:
        total += value
    return total / len(values)

def moving_average(values, window):
    result = []
    running = 0.0
    for index, value in enumerate(values):
        running += value
        if index >= window:
            running -= values[index - window]
        count = min(index + 1, window)
        result.append(running / count)
    return result

def normalize(values):
    if not values:
        return []
    low = min(values)
    high = max(values)
    span = high - low
    if span == 0:
        return [0.0 for _ in values]
    return [(value - low) / span for value in values]

def histogram(items):
    counts = {}
    for item in items:
        counts[item] = counts.get(item, 0) + 1
    return counts
""",
    },
}

# ---------------------------------------------------------------------------
# ANSI styling helpers
# ---------------------------------------------------------------------------

ANSI_RESET = "\033[0m"
ANSI_BOLD = "\033[1m"
ANSI_DIM = "\033[2m"
ANSI_CYAN = "\033[36m"
ANSI_GREEN = "\033[32m"
ANSI_YELLOW = "\033[33m"
ANSI_MAGENTA = "\033[35m"
ANSI_RED = "\033[31m"
ANSI_BLUE = "\033[34m"
ANSI_WHITE = "\033[97m"


class Style:
    """Thin wrapper around ANSI escape codes with --no-color and --ascii modes."""

    def __init__(self, use_color: bool = True, use_ascii: bool = False) -> None:
        self.use_color = use_color
        self.use_ascii = use_ascii

    def wrap(self, text: str, *codes: str) -> str:
        if not self.use_color or not codes:
            return text
        return "".join(codes) + text + ANSI_RESET

    def bold(self, text: str) -> str:
        return self.wrap(text, ANSI_BOLD)

    def dim(self, text: str) -> str:
        return self.wrap(text, ANSI_DIM)

    def cyan(self, text: str) -> str:
        return self.wrap(text, ANSI_CYAN)

    def green(self, text: str) -> str:
        return self.wrap(text, ANSI_GREEN)

    def yellow(self, text: str) -> str:
        return self.wrap(text, ANSI_YELLOW)

    def magenta(self, text: str) -> str:
        return self.wrap(text, ANSI_MAGENTA)

    def red(self, text: str) -> str:
        return self.wrap(text, ANSI_RED)

    def blue(self, text: str) -> str:
        return self.wrap(text, ANSI_BLUE)

    def bar(self, fraction: float, width: int = 20) -> str:
        """Render a crisp sub-cell horizontal bar in Unicode or ASCII."""
        frac = max(0.0, min(1.0, fraction))
        if self.use_ascii:
            filled = int(round(frac * width))
            return "#" * filled + "." * (width - filled)
        blocks = " ▏▎▍▌▋▊▉█"
        exact = frac * width
        full = int(exact)
        rem = exact - full
        partial_idx = int(round(rem * 8))
        if partial_idx == 8:
            full += 1
            partial_idx = 0
        bar = "█" * min(full, width)
        if full < width:
            bar += blocks[partial_idx] if partial_idx > 0 else "·"
            bar += "·" * max(0, width - full - 1)
        return bar

    def surprisal_color(self, bits: float) -> str:
        if not self.use_color:
            return ""
        if math.isinf(bits) or bits >= 8.0:
            return ANSI_RED + ANSI_BOLD
        if bits >= 5.0:
            return ANSI_YELLOW
        if bits >= 2.5:
            return ANSI_GREEN
        return ANSI_DIM + ANSI_CYAN


# ---------------------------------------------------------------------------
# Tokenization & Detokenization
# ---------------------------------------------------------------------------

# Matches:
# - contractions/hyphenated words/numbers (e.g. "Pi-5", "don't", "3.14", "Bryn-2")
# - identifiers with underscores (e.g. "moving_average")
# - multi-char punctuation like "->", "==", ">=", "<=", "+=", "-=", "..."
# - single non-whitespace punctuation symbols
WORD_TOKEN_RE = re.compile(
    r"[A-Za-z0-9_]+(?:['’-][A-Za-z0-9_]+)*(?:\.[0-9]+)?|"
    r"->|==|!=|<=|>=|\+=|-=|\.\.\.|[^\sA-Za-z0-9_]"
)

NO_SPACE_BEFORE = {".", ",", "!", "?", ";", ":", ")", "]", "}", "%", "..."}
NO_SPACE_AFTER = {"(", "[", "{"}


def tokenize(text: str, mode: str = "word", lowercase: bool = False) -> List[str]:
    """Split text into word or character tokens."""
    if lowercase:
        text = text.lower()
    if mode == "char":
        # Collapse runs of newlines/spaces? Keep exact characters except \r.
        return [ch for ch in text.replace("\r\n", "\n").replace("\r", "\n")]
    if mode == "word":
        return WORD_TOKEN_RE.findall(text)
    raise ValueError(f"Unsupported mode: {mode!r} (expected 'word' or 'char')")


def detokenize(tokens: Sequence[str], mode: str = "word") -> str:
    """Reassemble tokens into readable text."""
    clean = [t for t in tokens if t not in (BOS, EOS)]
    if mode == "char":
        return "".join(clean)
    out: List[str] = []
    for tok in clean:
        if not out:
            out.append(tok)
            continue
        prev = out[-1]
        if tok in NO_SPACE_BEFORE or prev in NO_SPACE_AFTER:
            out.append(tok)
        elif tok == "'" and prev.isalnum():
            out.append(tok)
        else:
            out.append(" " + tok)
    return "".join(out)


def display_token(tok: str) -> str:
    """Make whitespace and sentinel tokens unmistakably visible in tables."""
    if tok == " ":
        return "<SP>"
    if tok == "\n":
        return "<NL>"
    if tok == "\t":
        return "<TAB>"
    return tok


def prepare_sequences(
    text: str,
    mode: str = "word",
    by_line: bool = False,
    lowercase: bool = False,
) -> List[List[str]]:
    """Turn raw corpus text into one or more token sequences for training."""
    if by_line:
        seqs: List[List[str]] = []
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            toks = tokenize(line, mode=mode, lowercase=lowercase)
            if toks:
                seqs.append(toks)
        return seqs
    toks = tokenize(text, mode=mode, lowercase=lowercase)
    return [toks] if toks else []


# ---------------------------------------------------------------------------
# Glass-Box Sampling & Information Theory Primitives
# ---------------------------------------------------------------------------


@dataclass
class CandidateProb:
    """One candidate token tracked through raw -> penalty -> temp -> filtered."""

    token: str
    count: int
    p_raw: float
    p_temp: float
    p_final: float
    kept: bool
    penalized: bool = False


@dataclass
class SampleStep:
    """Complete glass-box audit record for a single sampling decision."""

    step: int
    context: Tuple[str, ...]
    order_used: int
    requested_order: int
    chosen: str
    chosen_prob: float
    surprisal_bits: float
    entropy_raw_bits: float
    entropy_final_bits: float
    candidates: List[CandidateProb]
    support_raw: int
    support_final: int


@dataclass
class BeamResult:
    """One hypothesis returned by deterministic beam search."""

    tokens: List[str]
    log2_prob: float
    mean_log2_prob: float
    perplexity: float
    steps: int
    ended_eos: bool
    trace: List[SampleStep]


def shannon_entropy(probs: Iterable[float]) -> float:
    """Compute Shannon entropy H = -sum(p * log2(p)) in bits."""
    h = 0.0
    for p in probs:
        if p > 0.0:
            h -= p * math.log2(p)
    return max(0.0, h)


def transform_distribution(
    counts: Dict[str, int],
    temperature: float = 1.0,
    top_k: int = 0,
    top_p: float = 1.0,
    rep_penalty: float = 1.0,
    recent_tokens: Optional[Iterable[str]] = None,
) -> Tuple[List[CandidateProb], float, float]:
    """Transform empirical counts through rep-penalty -> temperature -> top-k -> top-p.

    Returns (candidates_sorted_desc, raw_entropy_bits, final_entropy_bits).

    Math:
      1. Empirical distribution: p_raw[w] = count[w] / sum(counts)
      2. Repetition penalty (when rep_penalty != 1.0):
           For tokens recently emitted, dampen weight by 1 / rep_penalty
           (equivalently subtracting log(rep_penalty) from the logit), then
           renormalize to p_adj.
      3. Temperature scaling:
           - T <= 0: greedy argmax (p_temp = 1.0 for best token)
           - T > 0:  p_temp[w] = softmax(log(p_adj[w]) / T)
      4. Top-k truncation: keep top k items by p_temp (deterministic tie-break).
      5. Top-p (nucleus) truncation: keep smallest prefix with cumsum >= top_p.
      6. Re-normalize kept probabilities to sum to 1.0.
    """
    if not counts:
        return [], 0.0, 0.0
    if rep_penalty <= 0.0:
        raise ValueError("rep_penalty must be > 0.0")

    total = sum(counts.values())
    if total <= 0:
        return [], 0.0, 0.0

    # Deterministic order: highest count first, then lexicographical token
    items = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    raw_probs = {tok: cnt / total for tok, cnt in items}
    h_raw = shannon_entropy(raw_probs.values())

    # Step 2: Repetition penalty over recently generated tokens
    penalized_set: set[str] = set()
    if abs(rep_penalty - 1.0) > 1e-12 and recent_tokens is not None:
        recent = {t for t in recent_tokens if t not in (BOS, EOS)}
        penalized_set = {tok for tok, _ in items if tok in recent}

    if penalized_set:
        adj_weights = {
            tok: (raw_probs[tok] / rep_penalty if tok in penalized_set else raw_probs[tok])
            for tok, _ in items
        }
        adj_sum = sum(adj_weights.values())
        adj_probs = {tok: w / adj_sum for tok, w in adj_weights.items()}
    else:
        adj_probs = raw_probs

    # Step 3: Temperature scaling over log-probabilities
    if temperature <= 0.0:
        best_tok = min(items, key=lambda kv: (-adj_probs[kv[0]], -kv[1], kv[0]))[0]
        temp_probs = {tok: (1.0 if tok == best_tok else 0.0) for tok, _ in items}
    else:
        logits = {tok: math.log(p) / temperature for tok, p in adj_probs.items()}
        max_logit = max(logits.values())
        exps = {tok: math.exp(val - max_logit) for tok, val in logits.items()}
        z = sum(exps.values())
        temp_probs = {tok: val / z for tok, val in exps.items()}

    # Sort descending by temperature-adjusted probability (deterministic tie-break)
    ordered = sorted(
        items,
        key=lambda kv: (-temp_probs[kv[0]], -adj_probs[kv[0]], -kv[1], kv[0]),
    )

    # Step 4: Top-k truncation
    k_limit = len(ordered) if top_k <= 0 else min(top_k, len(ordered))
    after_k = ordered[:k_limit]

    # Step 5: Top-p (nucleus) truncation on the remaining candidates
    if 0.0 < top_p < 1.0:
        k_sum = sum(temp_probs[tok] for tok, _ in after_k)
        kept_tokens = set()
        cum = 0.0
        for tok, _ in after_k:
            kept_tokens.add(tok)
            p_norm = (temp_probs[tok] / k_sum) if k_sum > 0 else 0.0
            cum += p_norm
            if cum >= top_p - 1e-12:
                break
    else:
        kept_tokens = {tok for tok, _ in after_k}

    # Step 6: Final re-normalization
    kept_sum = sum(temp_probs[tok] for tok in kept_tokens)
    if kept_sum <= 0.0:
        top_tok = ordered[0][0]
        kept_tokens = {top_tok}
        final_probs = {tok: (1.0 if tok == top_tok else 0.0) for tok, _ in ordered}
    else:
        final_probs = {
            tok: (temp_probs[tok] / kept_sum if tok in kept_tokens else 0.0)
            for tok, _ in ordered
        }

    h_final = shannon_entropy(p for p in final_probs.values() if p > 0.0)

    candidates = [
        CandidateProb(
            token=tok,
            count=cnt,
            p_raw=raw_probs[tok],
            p_temp=temp_probs[tok],
            p_final=final_probs[tok],
            kept=(tok in kept_tokens and final_probs[tok] > 0.0),
            penalized=(tok in penalized_set),
        )
        for tok, cnt in ordered
    ]
    return candidates, h_raw, h_final


def draw_from_candidates(
    candidates: Sequence[CandidateProb], rng: random.Random
) -> CandidateProb:
    """Sample one candidate proportionally to p_final."""
    kept = [c for c in candidates if c.kept and c.p_final > 0.0]
    if not kept:
        return candidates[0]
    r = rng.random()
    acc = 0.0
    for cand in kept:
        acc += cand.p_final
        if r <= acc:
            return cand
    return kept[-1]


# ---------------------------------------------------------------------------
# Variable-Order N-Gram Model
# ---------------------------------------------------------------------------


@dataclass
class TokenEval:
    """Per-token evaluation record for perplexity & surprisal heatmaps."""

    step: int
    token: str
    context: Tuple[str, ...]
    order_used: int
    prob: float
    surprisal_bits: float
    context_entropy_bits: float
    is_oov: bool


@dataclass
class EvalSummary:
    """Aggregate evaluation metrics across a sequence of tokens."""

    total_tokens: int
    cross_entropy_bits: float
    perplexity: float
    mean_order_used: float
    exact_order_rate: float
    oov_count: int
    oov_rate: float
    zero_prob_count: int
    records: List[TokenEval]


class NGramModel:
    """Transparent variable-order N-gram language model (orders 0 .. order).

    For a given `order` (e.g. order=2 means bigram context -> 3-gram model):
      - `tables[0][()]` holds unigram counts.
      - `tables[1][(w_{t-1},)]` holds 1-token context -> next-token counts.
      - `tables[k][(w_{t-k}, ..., w_{t-1})]` holds k-token context counts.

    Storing every sub-order 0..order enables exact variable-order backoff,
    context entropy inspection, and verbatim novelty checks in tiny memory.
    """

    def __init__(self, order: int = 2, mode: str = "word", by_line: bool = False) -> None:
        if order < 0:
            raise ValueError("order must be >= 0")
        self.order = order
        self.mode = mode
        self.by_line = by_line
        self.tables: List[Dict[Tuple[str, ...], collections.Counter]] = [
            collections.defaultdict(collections.Counter) for _ in range(order + 1)
        ]
        self.vocab: set[str] = set()
        self.total_tokens: int = 0
        self.num_sequences: int = 0
        # Store observed (order+2)-grams to measure genuine branch recombination
        # (since an order-k chain only samples observed (k+1)-grams by definition),
        # plus full training sequences for exact memorization checks in by_line mode.
        self.novelty_span: int = order + 2
        self.observed_recomb_grams: set[Tuple[str, ...]] = set()
        self.observed_sequences: set[Tuple[str, ...]] = set()
        self._train_sequences: List[List[str]] = []
        self._kn_cont_tables: Optional[
            List[Dict[Tuple[str, ...], collections.Counter]]
        ] = None

    def fit_sequences(self, sequences: Sequence[Sequence[str]]) -> "NGramModel":
        """Train counts across one or more token sequences."""
        self._kn_cont_tables = None
        for seq in sequences:
            if not seq:
                continue
            seq_list = list(seq)
            self._train_sequences.append(seq_list)
            self.observed_sequences.add(tuple(seq_list))
            self.num_sequences += 1
            self.total_tokens += len(seq_list)
            self.vocab.update(seq_list)
            padded = [BOS] * self.order + seq_list
            if self.by_line:
                padded.append(EOS)
                self.vocab.add(EOS)

            start_idx = self.order
            for idx in range(start_idx, len(padded)):
                nxt = padded[idx]
                for k in range(self.order + 1):
                    ctx = tuple(padded[idx - k : idx]) if k > 0 else ()
                    self.tables[k][ctx][nxt] += 1

            # Record (order+2)-grams across the sequence for recombination novelty
            span = self.novelty_span
            if len(seq_list) >= span:
                for i in range(len(seq_list) - span + 1):
                    self.observed_recomb_grams.add(tuple(seq_list[i : i + span]))
        return self

    def lookup(
        self, context: Sequence[str], backoff: bool = True
    ) -> Tuple[int, Tuple[str, ...], Dict[str, int]]:
        """Find next-token counts for context, backing off to shorter orders if needed.

        Returns (order_used, matched_context_tuple, counts_dict).
        """
        max_k = min(self.order, len(context))
        if backoff:
            for k in range(max_k, -1, -1):
                ctx = tuple(context[-k:]) if k > 0 else ()
                counts = self.tables[k].get(ctx)
                if counts:
                    return k, ctx, counts
            return 0, (), {}
        ctx = tuple(context[-max_k:]) if max_k > 0 else ()
        counts = self.tables[max_k].get(ctx, {})
        return max_k, ctx, counts

    def generate(
        self,
        length: int = 40,
        prompt_tokens: Sequence[str] = (),
        temperature: float = 1.0,
        top_k: int = 0,
        top_p: float = 1.0,
        rep_penalty: float = 1.0,
        rep_window: int = 32,
        backoff: bool = True,
        seed: Optional[int] = None,
        stop_on_eos: Optional[bool] = None,
    ) -> Tuple[List[str], List[SampleStep]]:
        """Generate tokens with full step-by-step trace records."""
        rng = random.Random(seed)
        if stop_on_eos is None:
            stop_on_eos = self.by_line

        history: List[str] = [BOS] * self.order + list(prompt_tokens)
        generated: List[str] = list(prompt_tokens)
        trace: List[SampleStep] = []

        for step_idx in range(1, length + 1):
            order_used, matched_ctx, counts = self.lookup(history, backoff=backoff)
            if not counts:
                break
            recent = (
                generated[-rep_window:] if (rep_window > 0 and generated) else None
            )
            candidates, h_raw, h_final = transform_distribution(
                counts,
                temperature=temperature,
                top_k=top_k,
                top_p=top_p,
                rep_penalty=rep_penalty,
                recent_tokens=recent,
            )
            chosen_cand = draw_from_candidates(candidates, rng)
            surprisal = (
                -math.log2(chosen_cand.p_final)
                if chosen_cand.p_final > 0.0
                else float("inf")
            )
            trace.append(
                SampleStep(
                    step=step_idx,
                    context=matched_ctx,
                    order_used=order_used,
                    requested_order=self.order,
                    chosen=chosen_cand.token,
                    chosen_prob=chosen_cand.p_final,
                    surprisal_bits=surprisal,
                    entropy_raw_bits=h_raw,
                    entropy_final_bits=h_final,
                    candidates=candidates,
                    support_raw=len(counts),
                    support_final=sum(1 for c in candidates if c.kept),
                )
            )
            if stop_on_eos and chosen_cand.token == EOS:
                break
            history.append(chosen_cand.token)
            generated.append(chosen_cand.token)

        return generated, trace

    def beam_search(
        self,
        beam_width: int = 4,
        length: int = 30,
        prompt_tokens: Sequence[str] = (),
        temperature: float = 1.0,
        top_k: int = 0,
        top_p: float = 1.0,
        rep_penalty: float = 1.0,
        rep_window: int = 32,
        length_penalty: float = 0.7,
        backoff: bool = True,
        stop_on_eos: Optional[bool] = None,
    ) -> List[BeamResult]:
        """Deterministic beam search maximizing length-normalized log2 probability.

        Contrasts directly with greedy (T=0) decoding: a locally second-best
        token can unlock a much higher-probability continuation downstream.
        """
        if beam_width < 1:
            raise ValueError("beam_width must be >= 1")
        if stop_on_eos is None:
            stop_on_eos = self.by_line

        init_hist = [BOS] * self.order + list(prompt_tokens)
        init_gen = list(prompt_tokens)
        # Each beam: (log2_prob, history, generated, trace, ended_eos)
        beams: List[Tuple[float, List[str], List[str], List[SampleStep], bool]] = [
            (0.0, init_hist, init_gen, [], False)
        ]

        def rank_key(
            item: Tuple[float, List[str], List[str], List[SampleStep], bool]
        ) -> Tuple[float, float, Tuple[str, ...]]:
            log2_p, _, gen, tr, _ = item
            steps = max(1, len(tr))
            norm_score = log2_p / (steps ** length_penalty) if length_penalty > 0.0 else log2_p
            return (-norm_score, -log2_p, tuple(gen))

        expand_limit = max(beam_width * 2, 8)
        for step_idx in range(1, length + 1):
            if all(b[4] for b in beams):
                break
            next_beams: List[
                Tuple[float, List[str], List[str], List[SampleStep], bool]
            ] = []
            for log2_p, hist, gen, tr, ended in beams:
                if ended:
                    next_beams.append((log2_p, hist, gen, tr, True))
                    continue
                order_used, matched_ctx, counts = self.lookup(hist, backoff=backoff)
                if not counts:
                    next_beams.append((log2_p, hist, gen, tr, True))
                    continue
                recent = gen[-rep_window:] if (rep_window > 0 and gen) else None
                candidates, h_raw, h_final = transform_distribution(
                    counts,
                    temperature=temperature,
                    top_k=top_k,
                    top_p=top_p,
                    rep_penalty=rep_penalty,
                    recent_tokens=recent,
                )
                kept = [c for c in candidates if c.kept and c.p_final > 0.0]
                if not kept:
                    next_beams.append((log2_p, hist, gen, tr, True))
                    continue
                support_final = len(kept)
                for cand in kept[:expand_limit]:
                    step_log2 = math.log2(cand.p_final)
                    new_log2 = log2_p + step_log2
                    step_rec = SampleStep(
                        step=step_idx,
                        context=matched_ctx,
                        order_used=order_used,
                        requested_order=self.order,
                        chosen=cand.token,
                        chosen_prob=cand.p_final,
                        surprisal_bits=-step_log2,
                        entropy_raw_bits=h_raw,
                        entropy_final_bits=h_final,
                        candidates=candidates,
                        support_raw=len(counts),
                        support_final=support_final,
                    )
                    if stop_on_eos and cand.token == EOS:
                        next_beams.append(
                            (new_log2, hist, gen, tr + [step_rec], True)
                        )
                    else:
                        next_beams.append(
                            (
                                new_log2,
                                hist + [cand.token],
                                gen + [cand.token],
                                tr + [step_rec],
                                False,
                            )
                        )
            next_beams.sort(key=rank_key)
            beams = next_beams[:beam_width]

        beams.sort(key=rank_key)
        results: List[BeamResult] = []
        for log2_p, _, gen, tr, ended in beams:
            steps = len(tr)
            mean_lp = (log2_p / steps) if steps > 0 else 0.0
            ppl = 2.0 ** min(-mean_lp, 100.0) if steps > 0 else 1.0
            results.append(
                BeamResult(
                    tokens=gen,
                    log2_prob=log2_p,
                    mean_log2_prob=mean_lp,
                    perplexity=ppl,
                    steps=steps,
                    ended_eos=ended,
                    trace=tr,
                )
            )
        return results

    def novelty_rate(
        self, tokens: Sequence[str], span: Optional[int] = None
    ) -> Tuple[int, int, float, int]:
        """Fraction of `span`-grams in generated tokens unseen in training.

        Defaults to `span = order + 2` — the shortest window where an order-k
        Markov chain can genuinely recombine separate corpus paths rather than
        merely replaying observed transitions.

        Returns (novel_count, total_grams, fraction, span_used).
        """
        use_span = self.novelty_span if span is None else max(1, span)
        clean = [t for t in tokens if t not in (BOS, EOS)]
        if len(clean) < use_span:
            return 0, 0, 0.0, use_span

        if use_span == self.novelty_span:
            ref = self.observed_recomb_grams
        else:
            ref = set()
            for seq in self._train_sequences:
                if len(seq) >= use_span:
                    for i in range(len(seq) - use_span + 1):
                        ref.add(tuple(seq[i : i + use_span]))

        total = len(clean) - use_span + 1
        novel = sum(
            1 for i in range(total) if tuple(clean[i : i + use_span]) not in ref
        )
        return novel, total, (novel / total) if total > 0 else 0.0, use_span

    def is_memorized(self, tokens: Sequence[str]) -> bool:
        """True if the generated token sequence matches a training sequence verbatim."""
        clean = tuple(t for t in tokens if t not in (BOS, EOS))
        return clean in self.observed_sequences

    def _ensure_kn_tables(self) -> List[Dict[Tuple[str, ...], collections.Counter]]:
        """Build Kneser-Ney continuation count tables for lower orders 0..order-1.

        For each lower order k < self.order and context u of length k:
          c_cont(u, w) = |{v : (v, *u) -> w was observed in tables[k + 1]}|

        This captures *versatility* rather than raw frequency (the classic
        'San Francisco' effect: 'Francisco' occurs often but after only one
        predecessor, so it gets low continuation probability in novel contexts).
        """
        if self._kn_cont_tables is not None:
            return self._kn_cont_tables
        cont: List[Dict[Tuple[str, ...], collections.Counter]] = [
            collections.defaultdict(collections.Counter)
            for _ in range(self.order)
        ]
        for k in range(self.order):
            higher = self.tables[k + 1]
            target = cont[k]
            for full_ctx, next_counts in higher.items():
                short_ctx = full_ctx[1:]  # drop leading predecessor token v
                bucket = target[short_ctx]
                for w, cnt in next_counts.items():
                    if cnt > 0:
                        bucket[w] += 1
        self._kn_cont_tables = cont
        return cont

    def prob_token(
        self,
        tok: str,
        raw_ctx: Sequence[str],
        smoothing: str = "lidstone",
        alpha: float = 0.1,
        lam: float = 0.7,
        discount: float = 0.75,
        backoff: bool = True,
    ) -> Tuple[float, int, Tuple[str, ...], float]:
        """Compute P(tok | raw_ctx) under strictly normalized smoothing.

        Supported smoothers (all guaranteed sum_{w in V U {<UNK>}} P(w|ctx) == 1.0):
          - 'lidstone': Add-alpha smoothing on the active backoff context.
          - 'interp':   Jelinek-Mercer linear interpolation across orders 0..order.
          - 'kn':       Interpolated Kneser-Ney with absolute discounting D and
                        lower-order continuation counts.

        Returns (prob, order_used, matched_ctx, context_entropy_bits).
        """
        if alpha < 0.0:
            raise ValueError("alpha must be >= 0.0")
        if not (0.0 <= lam <= 1.0):
            raise ValueError("lambda must be in [0.0, 1.0]")
        if not (0.0 <= discount <= 1.0):
            raise ValueError("discount must be in [0.0, 1.0]")

        v_eff = len(self.vocab) + 1  # +1 reserves explicit mass for <UNK>
        order_used, matched_ctx, active_counts = self.lookup(
            raw_ctx, backoff=(True if smoothing in ("interp", "kn") else backoff)
        )
        n_active = sum(active_counts.values())
        if n_active > 0:
            h_ctx = shannon_entropy(c / n_active for c in active_counts.values())
        else:
            h_ctx = math.log2(v_eff) if v_eff > 1 else 0.0

        if smoothing == "lidstone":
            tok_count = active_counts.get(tok, 0)
            denom = n_active + alpha * v_eff
            prob = ((tok_count + alpha) / denom) if denom > 0.0 else 0.0
            return prob, order_used, matched_ctx, h_ctx

        if smoothing == "interp":
            c0 = self.tables[0].get((), {})
            n0 = sum(c0.values())
            denom0 = n0 + alpha * v_eff
            p = ((c0.get(tok, 0) + alpha) / denom0) if denom0 > 0.0 else 0.0
            max_k = min(self.order, len(raw_ctx))
            for k in range(1, max_k + 1):
                ctx_k = tuple(raw_ctx[-k:])
                counts_k = self.tables[k].get(ctx_k)
                if counts_k:
                    n_k = sum(counts_k.values())
                    p_ml = counts_k.get(tok, 0) / n_k
                    p = lam * p_ml + (1.0 - lam) * p
            return p, order_used, matched_ctx, h_ctx

        if smoothing == "kn":
            if self.order == 0:
                c0 = self.tables[0].get((), {})
            else:
                cont_tables = self._ensure_kn_tables()
                c0 = cont_tables[0].get((), {})
            n0 = sum(c0.values())
            denom0 = n0 + alpha * v_eff
            p = ((c0.get(tok, 0) + alpha) / denom0) if denom0 > 0.0 else 0.0
            max_k = min(self.order, len(raw_ctx))
            for k in range(1, max_k + 1):
                ctx_k = tuple(raw_ctx[-k:])
                table_k = (
                    self.tables[k] if k == self.order else self._ensure_kn_tables()[k]
                )
                counts_k = table_k.get(ctx_k)
                if counts_k:
                    n_k = sum(counts_k.values())
                    n_types = len(counts_k)
                    c_tok = counts_k.get(tok, 0)
                    p_disc = max(c_tok - discount, 0.0) / n_k
                    lam_k = (discount * n_types) / n_k
                    p = p_disc + lam_k * p
            return p, order_used, matched_ctx, h_ctx

        raise ValueError(
            f"Unknown smoothing {smoothing!r} (expected 'lidstone', 'interp', or 'kn')"
        )

    def evaluate_sequences(
        self,
        sequences: Sequence[Sequence[str]],
        alpha: float = 0.1,
        backoff: bool = True,
        smoothing: str = "lidstone",
        lam: float = 0.7,
        discount: float = 0.75,
    ) -> EvalSummary:
        """Score cross-entropy, perplexity, and token-level surprisal on sequences.

        Supports 'lidstone' (Add-alpha), 'interp' (Jelinek-Mercer interpolation),
        and 'kn' (Interpolated Kneser-Ney) — all strictly normalized over
        vocab U {<UNK>}, guaranteeing sum_w P(w | ctx) == 1.0 and perplexity >= 1.0.
        """
        records: List[TokenEval] = []
        total_nll = 0.0
        zero_prob = 0
        oov_count = 0
        order_sum = 0
        exact_hits = 0
        step_counter = 0

        for seq in sequences:
            if not seq:
                continue
            padded = [BOS] * self.order + list(seq)
            if self.by_line:
                padded.append(EOS)

            for idx in range(self.order, len(padded)):
                step_counter += 1
                tok = padded[idx]
                raw_ctx = padded[idx - self.order : idx]
                prob, order_used, matched_ctx, h_ctx = self.prob_token(
                    tok,
                    raw_ctx,
                    smoothing=smoothing,
                    alpha=alpha,
                    lam=lam,
                    discount=discount,
                    backoff=backoff,
                )
                order_sum += order_used
                if order_used == self.order and self.tables[self.order].get(
                    tuple(raw_ctx) if self.order > 0 else ()
                ):
                    exact_hits += 1

                is_oov = tok not in self.vocab
                if is_oov:
                    oov_count += 1

                if prob > 0.0:
                    surprisal = -math.log2(prob)
                    total_nll += surprisal
                else:
                    surprisal = float("inf")
                    zero_prob += 1

                records.append(
                    TokenEval(
                        step=step_counter,
                        token=tok,
                        context=matched_ctx,
                        order_used=order_used,
                        prob=prob,
                        surprisal_bits=surprisal,
                        context_entropy_bits=h_ctx,
                        is_oov=is_oov,
                    )
                )

        n_tok = len(records)
        if n_tok == 0:
            return EvalSummary(0, 0.0, 1.0, 0.0, 0.0, 0, 0.0, 0, [])
        if zero_prob > 0:
            cross_entropy = float("inf")
            perplexity = float("inf")
        else:
            cross_entropy = total_nll / n_tok
            perplexity = 2.0 ** min(cross_entropy, 100.0)

        return EvalSummary(
            total_tokens=n_tok,
            cross_entropy_bits=cross_entropy,
            perplexity=perplexity,
            mean_order_used=order_sum / n_tok,
            exact_order_rate=exact_hits / n_tok,
            oov_count=oov_count,
            oov_rate=oov_count / n_tok,
            zero_prob_count=zero_prob,
            records=records,
        )

    def state_stats(self) -> Dict[str, object]:
        """Compute structural statistics for the model at its primary order."""
        table = self.tables[self.order]
        num_states = len(table)
        if num_states == 0:
            return {
                "num_states": 0,
                "mean_entropy_weighted": 0.0,
                "mean_branching": 0.0,
                "deterministic_pct": 0.0,
                "top_entropy_states": [],
            }

        weighted_h = 0.0
        total_obs = 0
        total_branch = 0
        det_states = 0
        scored_states: List[Tuple[float, int, int, Tuple[str, ...]]] = []

        for ctx, counts in table.items():
            n = sum(counts.values())
            branch = len(counts)
            h = shannon_entropy(c / n for c in counts.values())
            weighted_h += h * n
            total_obs += n
            total_branch += branch
            if branch == 1:
                det_states += 1
            scored_states.append((h, n, branch, ctx))

        scored_states.sort(key=lambda item: (-item[0], -item[1], item[3]))
        return {
            "num_states": num_states,
            "mean_entropy_weighted": (weighted_h / total_obs) if total_obs else 0.0,
            "mean_branching": total_branch / num_states,
            "deterministic_pct": 100.0 * det_states / num_states,
            "top_entropy_states": scored_states,
        }


def jensen_shannon_divergence(
    counts_a: Dict[str, int], counts_b: Dict[str, int]
) -> float:
    """Symmetric Jensen-Shannon Divergence JSD(A || B) in bits, bounded in [0, 1].

    JSD(P || Q) = 0.5 * KL(P || M) + 0.5 * KL(Q || M), where M = 0.5 * (P + Q).
    Equals 0.0 for identical distributions and 1.0 for disjoint supports.
    """
    na = sum(counts_a.values())
    nb = sum(counts_b.values())
    if na <= 0 or nb <= 0:
        return 0.0
    keys = set(counts_a.keys()) | set(counts_b.keys())
    jsd = 0.0
    for k in keys:
        pa = counts_a.get(k, 0) / na
        pb = counts_b.get(k, 0) / nb
        m = 0.5 * (pa + pb)
        if pa > 0.0:
            jsd += 0.5 * pa * math.log2(pa / m)
        if pb > 0.0:
            jsd += 0.5 * pb * math.log2(pb / m)
    return max(0.0, min(1.0, jsd))


def distinctive_tokens(
    counts_a: Dict[str, int],
    counts_b: Dict[str, int],
    alpha: float = 0.5,
    top_n: int = 8,
) -> Tuple[List[Tuple[str, float, int, int]], List[Tuple[str, float, int, int]]]:
    """Find tokens most enriched in A vs B using smoothed log2-odds ratio.

    Returns (top_for_a, top_for_b), where each entry is
    (token, abs_log2_ratio, count_a, count_b).
    """
    vocab = sorted(
        t for t in (set(counts_a.keys()) | set(counts_b.keys())) if t not in (BOS, EOS)
    )
    if not vocab:
        return [], []
    na = sum(counts_a.get(t, 0) for t in vocab)
    nb = sum(counts_b.get(t, 0) for t in vocab)
    v = len(vocab)
    denom_a = na + alpha * v
    denom_b = nb + alpha * v
    if denom_a <= 0.0 or denom_b <= 0.0:
        return [], []

    for_a: List[Tuple[str, float, int, int]] = []
    for_b: List[Tuple[str, float, int, int]] = []
    for tok in vocab:
        ca = counts_a.get(tok, 0)
        cb = counts_b.get(tok, 0)
        pa = (ca + alpha) / denom_a
        pb = (cb + alpha) / denom_b
        log_ratio = math.log2(pa / pb)
        if log_ratio > 0.0 and ca > 0:
            for_a.append((tok, log_ratio, ca, cb))
        elif log_ratio < 0.0 and cb > 0:
            for_b.append((tok, -log_ratio, ca, cb))

    for_a.sort(key=lambda x: (-x[1], -x[2], x[0]))
    for_b.sort(key=lambda x: (-x[1], -x[3], x[0]))
    return for_a[:top_n], for_b[:top_n]


# ---------------------------------------------------------------------------
# Input Loading
# ---------------------------------------------------------------------------


def load_corpus(
    inputs: Sequence[str],
    preset: Optional[str],
    mode: Optional[str],
    by_line: Optional[bool],
) -> Tuple[str, str, str, bool]:
    """Load text from files, stdin, or a built-in preset.

    Returns (text, source_label, resolved_mode, resolved_by_line).
    """
    if preset is not None:
        if preset not in PRESETS:
            available = ", ".join(sorted(PRESETS))
            raise SystemExit(f"Unknown preset {preset!r}. Available: {available}")
        meta = PRESETS[preset]
        resolved_mode = mode or str(meta["default_mode"])
        resolved_by_line = (
            bool(meta["default_by_line"]) if by_line is None else by_line
        )
        return str(meta["text"]), f"preset:{preset}", resolved_mode, resolved_by_line

    resolved_mode = mode or "word"
    resolved_by_line = False if by_line is None else by_line

    if not inputs:
        if not sys.stdin.isatty():
            return sys.stdin.read(), "stdin", resolved_mode, resolved_by_line
        # Friendly default when invoked with no file and no pipe: use 'nature'
        meta = PRESETS["nature"]
        return (
            str(meta["text"]),
            "preset:nature (default)",
            resolved_mode,
            resolved_by_line,
        )

    chunks: List[str] = []
    labels: List[str] = []
    for item in inputs:
        if item == "-":
            chunks.append(sys.stdin.read())
            labels.append("stdin")
        else:
            path = Path(item)
            if not path.is_file():
                raise SystemExit(f"Input file not found: {item}")
            chunks.append(path.read_text(encoding="utf-8", errors="replace"))
            labels.append(path.name)
    return "\n".join(chunks), " + ".join(labels), resolved_mode, resolved_by_line


def format_context(ctx: Tuple[str, ...], mode: str) -> str:
    if not ctx:
        return "∅ (unigram)"
    if mode == "char":
        return "".join(display_token(t) for t in ctx)
    return " ".join(display_token(t) for t in ctx)


# ---------------------------------------------------------------------------
# Subcommand Implementations
# ---------------------------------------------------------------------------


def cmd_inspect(args: argparse.Namespace, style: Style) -> int:
    text, label, mode, by_line = load_corpus(
        args.inputs, args.preset, args.mode, args.by_line
    )
    seqs = prepare_sequences(text, mode=mode, by_line=by_line, lowercase=args.lowercase)
    if not seqs:
        raise SystemExit("Corpus produced zero tokens.")

    model = NGramModel(order=args.order, mode=mode, by_line=by_line).fit_sequences(seqs)
    stats = model.state_stats()

    header = (
        f"MARKOV-LAB INSPECT [{label}]  "
        f"mode={mode}  order={args.order}  by_line={'yes' if by_line else 'no'}"
    )
    print(style.bold(style.cyan(header)))
    det_pct = float(stats["deterministic_pct"])
    print(
        f"  Tokens: {style.bold(str(model.total_tokens))}   "
        f"Vocab: {style.bold(str(len(model.vocab)))}   "
        f"States(n={args.order}): {style.bold(str(stats['num_states']))}   "
        f"Deterministic: {style.bold(f'{det_pct:.1f}%')}"
    )
    h_mean = float(stats["mean_entropy_weighted"])
    eff_branch = 2.0 ** h_mean
    print(
        f"  Mean context entropy: {style.bold(f'{h_mean:.2f} bits/tok')} "
        f"(effective branching {eff_branch:.2f}, mean support {stats['mean_branching']:.2f})"
    )

    # Top unigrams
    unigrams = model.tables[0][()].most_common(8)
    uni_str = "  ".join(
        f"{style.bold(display_token(tok))}({cnt})" for tok, cnt in unigrams
    )
    print(f"  Top tokens: {uni_str}")

    # Specific prefix inspection
    if args.prefix is not None:
        prefix_toks = tokenize(args.prefix, mode=mode, lowercase=args.lowercase)
        order_used, matched_ctx, counts = model.lookup(
            prefix_toks, backoff=not args.no_backoff
        )
        print()
        ctx_disp = format_context(matched_ctx, mode)
        backoff_note = (
            ""
            if order_used == min(args.order, len(prefix_toks))
            else style.yellow(f" (backed off to order {order_used})")
        )
        print(
            style.bold(f"Transitions after [{ctx_disp}]")
            + backoff_note
            + f"  (T={args.temperature:g}, top-k={args.top_k}, top-p={args.top_p:g})"
        )
        if not counts:
            print("  (no transitions observed)")
        else:
            candidates, h_raw, h_final = transform_distribution(
                counts,
                temperature=args.temperature,
                top_k=args.top_k,
                top_p=args.top_p,
                rep_penalty=args.rep_penalty,
                recent_tokens=prefix_toks,
            )
            print(
                f"  Entropy: raw {h_raw:.2f} bits -> filtered {h_final:.2f} bits  "
                f"(support {len(counts)} -> {sum(1 for c in candidates if c.kept)})"
            )
            limit = min(len(candidates), args.top_n)
            for cand in candidates[:limit]:
                tok_label = f"{display_token(cand.token):<16}"
                bar = style.bar(cand.p_final, width=22)
                if cand.kept:
                    bar_col = style.green(bar)
                    line = (
                        f"  {style.bold(tok_label)} {bar_col}  "
                        f"final={cand.p_final * 100:5.1f}%  "
                        f"raw={cand.p_raw * 100:5.1f}%  (n={cand.count})"
                    )
                else:
                    line = style.dim(
                        f"  {tok_label} {bar}  "
                        f"final=  0.0%  raw={cand.p_raw * 100:5.1f}%  "
                        f"(n={cand.count}, pruned)"
                    )
                print(line)

    # Top highest-entropy contexts (where the model actually branches!)
    top_states = stats["top_entropy_states"][: args.top_states]
    if top_states:
        print()
        print(
            style.bold(
                f"Highest-Entropy Contexts (order={args.order}, top {len(top_states)}):"
            )
        )
        for h_val, obs_n, branch, ctx in top_states:
            counts = model.tables[args.order][ctx]
            top_next = ", ".join(
                f"{display_token(t)}:{100 * c / obs_n:.0f}%"
                for t, c in counts.most_common(4)
            )
            ctx_str = f"{format_context(ctx, mode):<22}"
            print(
                f"  {style.cyan(ctx_str)}  H={h_val:4.2f}b  "
                f"(n={obs_n:<3} k={branch:<2}) -> {top_next}"
            )
    return 0


def _print_trace(
    trace: Sequence[SampleStep],
    mode: str,
    trace_limit: int,
    style: Style,
) -> None:
    """Render the glass-box token-by-token sampling trace table."""
    print()
    print(style.bold("Glass-Box Sampling Trace:"))
    print(
        style.dim(
            f"  {'#':>3}  {'ord':<3}  {'context':<18}  {'H(b)':>5}  "
            f"{'chosen':<14}  {'top candidates (p_final)'}"
        )
    )
    limit = trace_limit if trace_limit > 0 else len(trace)
    for s in trace[:limit]:
        ctx_s = format_context(s.context, mode)
        if len(ctx_s) > 18:
            ctx_s = "…" + ctx_s[-17:]
        ord_s = f"{s.order_used}/{s.requested_order}"
        ord_padded = f"{ord_s:<3}"
        ord_col = (
            style.green(ord_padded)
            if s.order_used == s.requested_order
            else style.yellow(ord_padded)
        )
        chosen_disp = display_token(s.chosen)
        if len(chosen_disp) > 14:
            chosen_disp = chosen_disp[:13] + "…"
        chosen_col = style.bold(f"{chosen_disp:<14}")
        top_cands = []
        for c in s.candidates[:4]:
            pen_mark = "!" if c.penalized else ""
            tag = f"{display_token(c.token)}:{c.p_final * 100:.0f}%{pen_mark}"
            if c.token == s.chosen:
                tag = style.bold(style.green("*" + tag))
            elif not c.kept:
                tag = style.dim(f"{display_token(c.token)}:x")
            elif c.penalized:
                tag = style.yellow(tag)
            top_cands.append(tag)
        print(
            f"  {s.step:>3}  {ord_col}  {ctx_s:<18}  "
            f"{s.entropy_final_bits:5.2f}  "
            f"{chosen_col}  "
            + "  ".join(top_cands)
        )
    if len(trace) > limit:
        print(
            style.dim(
                f"  ... ({len(trace) - limit} more steps; pass --trace-limit 0 for all)"
            )
        )


def _interactive_step_generate(
    model: NGramModel,
    args: argparse.Namespace,
    prompt_toks: Sequence[str],
    style: Style,
) -> Tuple[List[str], List[SampleStep]]:
    """Interactive glass-box stepping: inspect candidates and roll or override each token."""
    rng = random.Random(args.seed)
    history: List[str] = [BOS] * model.order + list(prompt_toks)
    generated: List[str] = list(prompt_toks)
    trace: List[SampleStep] = []
    auto_finish = False

    print(
        style.dim(
            "  Interactive step mode: [Enter]=sample  1-N=pick candidate  "
            "g=greedy  r=auto-finish  q=stop"
        )
    )

    for step_idx in range(1, args.length + 1):
        order_used, matched_ctx, counts = model.lookup(
            history, backoff=not args.no_backoff
        )
        if not counts:
            break
        recent = (
            generated[-args.rep_window :]
            if (args.rep_window > 0 and generated)
            else None
        )
        candidates, h_raw, h_final = transform_distribution(
            counts,
            temperature=args.temperature,
            top_k=args.top_k,
            top_p=args.top_p,
            rep_penalty=args.rep_penalty,
            recent_tokens=recent,
        )
        kept = [c for c in candidates if c.kept and c.p_final > 0.0]
        if not kept:
            break

        if auto_finish:
            chosen_cand = draw_from_candidates(candidates, rng)
        else:
            shown = candidates[:8]
            cur_text = detokenize(generated, mode=model.mode)
            ctx_disp = format_context(matched_ctx, model.mode)
            print()
            print(
                style.bold(f"  Step {step_idx}/{args.length}")
                + f"  ctx=[{style.cyan(ctx_disp)}]  "
                + f"ord={order_used}/{model.order}  "
                + f"H={h_raw:.2f}b->{h_final:.2f}b"
            )
            if cur_text:
                preview = cur_text if len(cur_text) <= 74 else "…" + cur_text[-73:]
                print(f"  So far: {style.bold(preview)}")
            for idx, cand in enumerate(shown, start=1):
                tok_lbl = f"{display_token(cand.token):<14}"
                bar = style.bar(cand.p_final, width=16)
                pen = " [rep]" if cand.penalized else ""
                if cand.kept:
                    print(
                        f"    [{idx}] {style.bold(tok_lbl)} {style.green(bar)}  "
                        f"{cand.p_final * 100:5.1f}% (n={cand.count}){pen}"
                    )
                else:
                    print(
                        style.dim(
                            f"    [{idx}] {tok_lbl} {bar}    0.0% "
                            f"(n={cand.count}, pruned){pen}"
                        )
                    )
            try:
                sys.stdout.write("  Choice [Enter/1-8/g/r/q] > ")
                sys.stdout.flush()
                raw_cmd = sys.stdin.readline()
            except KeyboardInterrupt:
                print()
                break
            if raw_cmd == "":
                # EOF reached
                if not sys.stdin.isatty():
                    print()
                break
            if not sys.stdin.isatty():
                print()
            cmd = raw_cmd.strip().lower()
            if cmd == "q":
                break
            if cmd == "r":
                auto_finish = True
                chosen_cand = draw_from_candidates(candidates, rng)
            elif cmd == "g":
                chosen_cand = kept[0]
            elif cmd == "":
                chosen_cand = draw_from_candidates(candidates, rng)
            elif cmd.isdigit() and 1 <= int(cmd) <= len(shown):
                chosen_cand = shown[int(cmd) - 1]
            else:
                print(style.yellow(f"  Unknown command {cmd!r}; sampling instead."))
                chosen_cand = draw_from_candidates(candidates, rng)
            print(
                f"  -> picked {style.bold(style.green(display_token(chosen_cand.token)))} "
                f"(p={chosen_cand.p_final * 100:.1f}%)"
            )

        prob_used = chosen_cand.p_final if chosen_cand.p_final > 0.0 else chosen_cand.p_raw
        surprisal = -math.log2(prob_used) if prob_used > 0.0 else float("inf")
        trace.append(
            SampleStep(
                step=step_idx,
                context=matched_ctx,
                order_used=order_used,
                requested_order=model.order,
                chosen=chosen_cand.token,
                chosen_prob=prob_used,
                surprisal_bits=surprisal,
                entropy_raw_bits=h_raw,
                entropy_final_bits=h_final,
                candidates=candidates,
                support_raw=len(counts),
                support_final=len(kept),
            )
        )
        if model.by_line and chosen_cand.token == EOS:
            break
        history.append(chosen_cand.token)
        generated.append(chosen_cand.token)

    return generated, trace


def cmd_generate(args: argparse.Namespace, style: Style) -> int:
    text, label, mode, by_line = load_corpus(
        args.inputs, args.preset, args.mode, args.by_line
    )
    seqs = prepare_sequences(text, mode=mode, by_line=by_line, lowercase=args.lowercase)
    if not seqs:
        raise SystemExit("Corpus produced zero tokens.")

    if args.rep_penalty <= 0.0:
        raise SystemExit("--rep-penalty must be > 0.0")
    if args.beams < 1:
        raise SystemExit("--beams must be >= 1")

    model = NGramModel(order=args.order, mode=mode, by_line=by_line).fit_sequences(seqs)
    prompt_toks = (
        tokenize(args.prompt, mode=mode, lowercase=args.lowercase)
        if args.prompt
        else []
    )

    header = (
        f"MARKOV-LAB GENERATE [{label}]  mode={mode}  order={args.order}  "
        f"T={args.temperature:g}  top-k={args.top_k}  top-p={args.top_p:g}"
    )
    if abs(args.rep_penalty - 1.0) > 1e-12:
        header += f"  rep={args.rep_penalty:g}"
    if args.beams > 1:
        header += f"  beams={args.beams}"
    elif args.step:
        header += "  interactive"
    if args.seed is not None and args.beams == 1:
        header += f"  seed={args.seed}"
    print(style.bold(style.cyan(header)))

    # Beam search mode
    if args.beams > 1:
        beams = model.beam_search(
            beam_width=args.beams,
            length=args.length,
            prompt_tokens=prompt_toks,
            temperature=args.temperature,
            top_k=args.top_k,
            top_p=args.top_p,
            rep_penalty=args.rep_penalty,
            rep_window=args.rep_window,
            backoff=not args.no_backoff,
        )
        print()
        print(style.bold(f"Top {len(beams)} Beam Hypotheses (ranked by length-normalized log2 P):"))
        for idx, b in enumerate(beams, start=1):
            out_text = detokenize(b.tokens, mode=mode)
            novel, total_grams, novel_frac, span = model.novelty_rate(b.tokens)
            memorized = model.is_memorized(b.tokens)
            mem_tag = ""
            if by_line:
                mem_tag = " | " + (style.dim("copied") if memorized else style.green("novel"))
            else:
                mem_tag = f" | nov-{span}g={novel_frac * 100:.0f}%"
            rank_lbl = style.bold(style.green(f"#{idx}")) if idx == 1 else style.dim(f"#{idx}")
            print(
                f"  {rank_lbl}  log2P={b.log2_prob:7.2f}  "
                f"avg={-b.mean_log2_prob:4.2f} b/tok (ppl={b.perplexity:5.2f}){mem_tag}"
            )
            for wrapped in textwrap.wrap(out_text, width=78) or [out_text]:
                print("      " + (style.bold(wrapped) if idx == 1 else wrapped))
        if args.trace and beams:
            _print_trace(beams[0].trace, mode, args.trace_limit, style)
        return 0

    # Interactive glass-box stepping mode
    if args.step:
        generated, trace = _interactive_step_generate(model, args, prompt_toks, style)
        out_text = detokenize(generated, mode=mode)
        novel, total_grams, novel_frac, span = model.novelty_rate(generated)
        mean_h = (
            sum(s.entropy_final_bits for s in trace) / len(trace) if trace else 0.0
        )
        print()
        print(style.bold("Final Interactive Output:"))
        for wrapped in textwrap.wrap(out_text, width=80) or [out_text]:
            print("  " + style.bold(wrapped))
        print(
            style.dim(
                f"  Stats: {len(trace)} steps | mean H={mean_h:.2f} bits | "
                f"novel {span}-grams: {novel}/{total_grams} ({novel_frac * 100:.1f}%)"
            )
        )
        if args.trace and trace:
            _print_trace(trace, mode, args.trace_limit, style)
        return 0

    num_samples = args.samples
    for sample_idx in range(num_samples):
        sample_seed = None if args.seed is None else (args.seed + sample_idx)
        generated, trace = model.generate(
            length=args.length,
            prompt_tokens=prompt_toks,
            temperature=args.temperature,
            top_k=args.top_k,
            top_p=args.top_p,
            rep_penalty=args.rep_penalty,
            rep_window=args.rep_window,
            backoff=not args.no_backoff,
            seed=sample_seed,
        )
        out_text = detokenize(generated, mode=mode)
        novel, total_grams, novel_frac, span = model.novelty_rate(generated)
        memorized = model.is_memorized(generated)
        mean_h = (
            sum(s.entropy_final_bits for s in trace) / len(trace) if trace else 0.0
        )
        backoffs = sum(1 for s in trace if s.order_used < s.requested_order)

        if num_samples > 1:
            if by_line:
                tag = style.dim("copied") if memorized else style.green("novel")
                meta_s = f"H={mean_h:.2f}b, {tag}"
            else:
                meta_s = f"H={mean_h:.2f}b, novel-{span}g={novel_frac * 100:.0f}%"
            print(
                f"  {style.dim(f'[{sample_idx + 1:>2}]')} {out_text}  "
                + style.dim("(")
                + meta_s
                + style.dim(")")
            )
        else:
            print()
            for wrapped in textwrap.wrap(out_text, width=80) or [out_text]:
                print("  " + style.bold(wrapped))
            print()
            mem_note = ""
            if by_line:
                mem_note = " | " + ("exact training copy" if memorized else "novel line")
            print(
                style.dim(
                    f"  Stats: {len(trace)} steps | mean H={mean_h:.2f} bits "
                    f"(eff k={2.0 ** mean_h:.2f}) | novel {span}-grams: "
                    f"{novel}/{total_grams} ({novel_frac * 100:.1f}%) | "
                    f"backoffs: {backoffs}{mem_note}"
                )
            )

        if args.trace and sample_idx == 0:
            _print_trace(trace, mode, args.trace_limit, style)
    return 0


def cmd_sweep(args: argparse.Namespace, style: Style) -> int:
    text, label, mode, by_line = load_corpus(
        args.inputs, args.preset, args.mode, args.by_line
    )
    seqs = prepare_sequences(text, mode=mode, by_line=by_line, lowercase=args.lowercase)
    if not seqs:
        raise SystemExit("Corpus produced zero tokens.")

    prompt_toks = (
        tokenize(args.prompt, mode=mode, lowercase=args.lowercase)
        if args.prompt
        else []
    )
    seed = args.seed if args.seed is not None else 42

    if args.orders:
        orders = [int(x.strip()) for x in args.orders.split(",") if x.strip()]
        regimes: List[Tuple[str, int, float]] = [
            (f"order={o}", o, args.temperature) for o in orders
        ]
        novel_span = max(3, max(orders) + 1)
        sweep_kind = f"orders={args.orders} (T={args.temperature:g})"
    else:
        temps = [float(x.strip()) for x in args.temps.split(",") if x.strip()]
        regimes = [(f"T={t:g}", args.order, t) for t in temps]
        novel_span = args.order + 2
        sweep_kind = f"temps={args.temps} (order={args.order})"

    print(
        style.bold(
            style.cyan(
                f"MARKOV-LAB SWEEP [{label}]  mode={mode}  {sweep_kind}  seed={seed}"
            )
        )
    )
    novel_col = f"nov-{novel_span}g"
    print(
        style.dim(
            f"  {'regime':<10}  {'H(bits)':>7}  {'eff_k':>6}  "
            f"{novel_col:>7}  {'backoff%':>8}  sample"
        )
    )

    model_cache: Dict[int, NGramModel] = {}
    for name, ord_val, temp_val in regimes:
        if ord_val not in model_cache:
            model_cache[ord_val] = NGramModel(
                order=ord_val, mode=mode, by_line=by_line
            ).fit_sequences(seqs)
        model = model_cache[ord_val]
        generated, trace = model.generate(
            length=args.length,
            prompt_tokens=prompt_toks,
            temperature=temp_val,
            top_k=args.top_k,
            top_p=args.top_p,
            rep_penalty=args.rep_penalty,
            rep_window=args.rep_window,
            backoff=not args.no_backoff,
            seed=seed,
        )
        mean_h = (
            sum(s.entropy_final_bits for s in trace) / len(trace) if trace else 0.0
        )
        eff_k = 2.0 ** mean_h
        _, _, novel_frac, _ = model.novelty_rate(generated, span=novel_span)
        backoff_frac = (
            sum(1 for s in trace if s.order_used < s.requested_order) / len(trace)
            if trace
            else 0.0
        )
        sample_str = detokenize(generated, mode=mode).replace("\n", " ")
        preview = sample_str if len(sample_str) <= 68 else sample_str[:65] + "..."
        print(
            f"  {style.bold(f'{name:<10}')}  {mean_h:7.2f}  {eff_k:6.2f}  "
            f"{novel_frac * 100:6.1f}%  {backoff_frac * 100:7.1f}%  {preview}"
        )
    return 0


def cmd_eval(args: argparse.Namespace, style: Style) -> int:
    text, label, mode, by_line = load_corpus(
        args.inputs, args.preset, args.mode, args.by_line
    )
    all_seqs = prepare_sequences(
        text, mode=mode, by_line=by_line, lowercase=args.lowercase
    )
    if not all_seqs:
        raise SystemExit("Training corpus produced zero tokens.")

    # Resolve evaluation target: explicit --target file, explicit --text, or train/test split
    if args.target:
        target_path = Path(args.target)
        if not target_path.is_file():
            raise SystemExit(f"Target file not found: {args.target}")
        target_text = target_path.read_text(encoding="utf-8", errors="replace")
        train_seqs = all_seqs
        eval_seqs = prepare_sequences(
            target_text, mode=mode, by_line=by_line, lowercase=args.lowercase
        )
        eval_label = target_path.name
    elif args.text is not None:
        train_seqs = all_seqs
        eval_seqs = prepare_sequences(
            args.text, mode=mode, by_line=by_line, lowercase=args.lowercase
        )
        eval_label = "inline --text"
    else:
        split = args.split
        if not (0.1 <= split <= 0.99):
            raise SystemExit("--split must be between 0.1 and 0.99")
        if by_line and len(all_seqs) >= 2:
            cut = max(1, min(len(all_seqs) - 1, int(len(all_seqs) * split)))
            train_seqs = all_seqs[:cut]
            eval_seqs = all_seqs[cut:]
        else:
            flat = [tok for seq in all_seqs for tok in seq]
            if len(flat) < 2:
                raise SystemExit("Need at least 2 tokens for train/test split.")
            cut = max(1, min(len(flat) - 1, int(len(flat) * split)))
            train_seqs = [flat[:cut]]
            eval_seqs = [flat[cut:]]
        eval_label = f"held-out {int(round((1.0 - split) * 100))}%"

    model = NGramModel(order=args.order, mode=mode, by_line=by_line).fit_sequences(
        train_seqs
    )

    if args.smoothing == "compare":
        if args.csv:
            raise SystemExit(
                "--csv requires a single --smoothing ('lidstone', 'interp', or 'kn')."
            )
        methods = [
            ("lidstone", f"Add-alpha (alpha={args.alpha:g})"),
            ("interp", f"Jelinek-Mercer (lam={args.lam:g}, alpha={args.alpha:g})"),
            ("kn", f"Kneser-Ney (D={args.discount:g}, alpha={args.alpha:g})"),
        ]
        results = [
            (
                key,
                desc,
                model.evaluate_sequences(
                    eval_seqs,
                    alpha=args.alpha,
                    backoff=not args.no_backoff,
                    smoothing=key,
                    lam=args.lam,
                    discount=args.discount,
                ),
            )
            for key, desc, in methods
        ]
        best_key, _, summary = min(
            results, key=lambda item: (item[2].cross_entropy_bits, item[0])
        )
        header = (
            f"MARKOV-LAB EVAL COMPARE [train:{label} -> eval:{eval_label}]  "
            f"mode={mode}  order={args.order}"
        )
        print(style.bold(style.cyan(header)))
        print(
            f"  Evaluated: {style.bold(str(summary.total_tokens))} tokens   "
            f"Exact order-{args.order} hit: {summary.exact_order_rate * 100:.1f}%   "
            f"OOV: {summary.oov_count} ({summary.oov_rate * 100:.1f}%)"
        )
        print()
        print(
            style.dim(
                f"  {'smoother':<10}  {'X-Ent(b)':>9}  {'Perplexity':>10}  {'details'}"
            )
        )
        star = "*" if style.use_ascii else "★"
        for key, desc, s_res in results:
            ce_s = (
                "inf"
                if math.isinf(s_res.cross_entropy_bits)
                else f"{s_res.cross_entropy_bits:9.3f}"
            )
            ppl_s = (
                "inf"
                if math.isinf(s_res.perplexity)
                else f"{s_res.perplexity:10.2f}"
            )
            tag = style.green(f" {star} best") if key == best_key else ""
            name_pad = f"{key:<10}"
            name_col = style.bold(style.green(name_pad)) if key == best_key else style.bold(name_pad)
            print(f"  {name_col}  {ce_s}  {ppl_s}  {style.dim(desc)}{tag}")
    else:
        summary = model.evaluate_sequences(
            eval_seqs,
            alpha=args.alpha,
            backoff=not args.no_backoff,
            smoothing=args.smoothing,
            lam=args.lam,
            discount=args.discount,
        )

        if args.csv:
            writer = csv.writer(sys.stdout)
            writer.writerow(
                [
                    "step",
                    "token",
                    "order_used",
                    "prob",
                    "surprisal_bits",
                    "context_entropy_bits",
                    "oov",
                ]
            )
            for rec in summary.records:
                writer.writerow(
                    [
                        rec.step,
                        display_token(rec.token),
                        rec.order_used,
                        f"{rec.prob:.6f}",
                        f"{rec.surprisal_bits:.4f}"
                        if not math.isinf(rec.surprisal_bits)
                        else "inf",
                        f"{rec.context_entropy_bits:.4f}",
                        1 if rec.is_oov else 0,
                    ]
                )
            return 0

        sm_note = f"smoothing={args.smoothing}"
        if args.smoothing == "lidstone":
            sm_note += f"(alpha={args.alpha:g})"
        elif args.smoothing == "interp":
            sm_note += f"(lam={args.lam:g}, alpha={args.alpha:g})"
        elif args.smoothing == "kn":
            sm_note += f"(D={args.discount:g}, alpha={args.alpha:g})"

        header = (
            f"MARKOV-LAB EVAL [train:{label} -> eval:{eval_label}]  "
            f"mode={mode}  order={args.order}  {sm_note}"
        )
        print(style.bold(style.cyan(header)))
        ppl_str = (
            "inf" if math.isinf(summary.perplexity) else f"{summary.perplexity:.2f}"
        )
        ce_str = (
            "inf"
            if math.isinf(summary.cross_entropy_bits)
            else f"{summary.cross_entropy_bits:.3f} bits/tok"
        )
        print(
            f"  Evaluated: {style.bold(str(summary.total_tokens))} tokens   "
            f"Cross-Entropy: {style.bold(ce_str)}   "
            f"Perplexity: {style.bold(ppl_str)}"
        )
        print(
            f"  Exact order-{args.order} hit: {summary.exact_order_rate * 100:.1f}%   "
            f"Mean order used: {summary.mean_order_used:.2f}   "
            f"OOV: {summary.oov_count} ({summary.oov_rate * 100:.1f}%)"
        )

    # Top-5 most surprising tokens
    top_shock = sorted(
        summary.records,
        key=lambda r: (-r.surprisal_bits, r.step),
    )[:5]
    if top_shock:
        print()
        print(style.bold("Most Surprising Tokens:"))
        for rec in top_shock:
            s_str = (
                "inf"
                if math.isinf(rec.surprisal_bits)
                else f"{rec.surprisal_bits:5.2f} bits"
            )
            oov_tag = style.red(" [OOV]") if rec.is_oov else ""
            ctx_s = format_context(rec.context, mode)
            tok_disp = display_token(rec.token)
            if len(tok_disp) > 16:
                tok_disp = tok_disp[:15] + "…"
            print(
                f"  step {rec.step:>4}: {style.bold(f'{tok_disp:<16}')} "
                f"{s_str}  (after [{ctx_s}], ord={rec.order_used}){oov_tag}"
            )

    # Inline Surprisal Heatmap
    if not args.no_heatmap and summary.records:
        print()
        legend = (
            style.wrap("low(<2.5b)", ANSI_DIM, ANSI_CYAN)
            + "  "
            + style.green("mid(2.5-5b)")
            + "  "
            + style.yellow("high(5-8b)")
            + "  "
            + style.wrap("shock(>8b)", ANSI_RED, ANSI_BOLD)
        )
        print(style.bold("Surprisal Heatmap: ") + legend)
        parts: List[str] = []
        shown = summary.records[: args.heatmap_limit]
        for rec in shown:
            tok_s = display_token(rec.token)
            col = style.surprisal_color(rec.surprisal_bits)
            if col:
                colored = col + tok_s + ANSI_RESET
            else:
                # Plain-text marker when --no-color is used
                if math.isinf(rec.surprisal_bits) or rec.surprisal_bits >= 8.0:
                    colored = f"!!{tok_s}!!"
                elif rec.surprisal_bits >= 5.0:
                    colored = f"*{tok_s}*"
                else:
                    colored = tok_s
            parts.append(colored)
        sep = "" if mode == "char" else " "
        print("  " + sep.join(parts))
        if len(summary.records) > len(shown):
            print(
                style.dim(
                    f"  ... ({len(summary.records) - len(shown)} more tokens omitted)"
                )
            )
    return 0


def cmd_graph(args: argparse.Namespace, style: Style) -> int:
    text, label, mode, by_line = load_corpus(
        args.inputs, args.preset, args.mode, args.by_line
    )
    seqs = prepare_sequences(text, mode=mode, by_line=by_line, lowercase=args.lowercase)
    if not seqs:
        raise SystemExit("Corpus produced zero tokens.")

    # Build at least a 1st-order transition table for token-to-token graph
    model = NGramModel(order=max(1, args.order), mode=mode, by_line=by_line).fit_sequences(
        seqs
    )
    bigram_table = model.tables[1]

    if args.dot:
        # Emit Graphviz DOT for top edges
        edges: List[Tuple[int, float, str, str]] = []
        for (src,), counts in bigram_table.items():
            total = sum(counts.values())
            for dst, cnt in counts.items():
                if cnt >= args.min_count:
                    edges.append((cnt, cnt / total, src, dst))
        edges.sort(key=lambda e: (-e[0], -e[1], e[2], e[3]))
        print("digraph markov_lab {")
        print('  rankdir=LR;')
        print('  node [shape=box, style="rounded,filled", fillcolor="#f4f7fb"];')
        for cnt, prob, src, dst in edges[: args.max_edges]:
            s_esc = display_token(src).replace('"', '\\"')
            d_esc = display_token(dst).replace('"', '\\"')
            print(
                f'  "{s_esc}" -> "{d_esc}" [label="{prob * 100:.0f}% ({cnt})"];'
            )
        print("}")
        return 0

    header = f"MARKOV-LAB GRAPH [{label}]  mode={mode}  1st-order transition map"
    print(style.bold(style.cyan(header)))

    arrow = "->" if style.use_ascii else "──▶"

    if args.focus is not None:
        focus = args.focus.lower() if args.lowercase else args.focus
        outgoing = bigram_table.get((focus,), collections.Counter())
        incoming: List[Tuple[int, float, str]] = []
        for (src,), counts in bigram_table.items():
            if focus in counts:
                total = sum(counts.values())
                incoming.append((counts[focus], counts[focus] / total, src))
        incoming.sort(key=lambda x: (-x[0], -x[1], x[2]))

        print()
        print(style.bold(f"Neighborhood of [{display_token(focus)}]:"))
        if not incoming and not outgoing:
            print("  (token not found in corpus)")
            return 0

        if incoming:
            print(style.dim("  Incoming (predecessors):"))
            for cnt, prob, src in incoming[: args.top_n]:
                bar = style.blue(style.bar(prob, width=14))
                print(
                    f"    {display_token(src):<16} {arrow} [{display_token(focus)}]  "
                    f"{bar}  P={prob * 100:5.1f}% (n={cnt})"
                )
        if outgoing:
            out_total = sum(outgoing.values())
            print(style.dim("  Outgoing (successors):"))
            for dst, cnt in outgoing.most_common(args.top_n):
                prob = cnt / out_total
                bar = style.green(style.bar(prob, width=14))
                print(
                    f"    [{display_token(focus)}] {arrow} {display_token(dst):<16}  "
                    f"{bar}  P={prob * 100:5.1f}% (n={cnt})"
                )
        return 0

    # No --focus: show top branching hub tokens and their strongest outgoing edges
    hubs: List[Tuple[int, float, str, collections.Counter]] = []
    for (src,), counts in bigram_table.items():
        if src in (BOS, EOS):
            continue
        total = sum(counts.values())
        h = shannon_entropy(c / total for c in counts.values())
        hubs.append((total, h, src, counts))
    hubs.sort(key=lambda x: (-x[0], -x[1], x[2]))

    print()
    print(style.bold(f"Top Transition Hubs (top {min(args.top_n, len(hubs))}):"))
    for total, h_val, src, counts in hubs[: args.top_n]:
        edges_str = "  |  ".join(
            f"{display_token(dst)} ({100 * cnt / total:.0f}%)"
            for dst, cnt in counts.most_common(4)
        )
        print(
            f"  {style.bold(style.cyan(f'{display_token(src):<14}'))} "
            f"{style.dim(f'(n={total:<3} H={h_val:.2f}b)')} {arrow}  {edges_str}"
        )
    return 0


def _resolve_compare_pair(
    args: argparse.Namespace,
) -> Tuple[str, str, str, str, str, bool]:
    """Resolve two corpora (A, B) for `compare`.

    Supported invocations:
      1. Two file paths:         compare fileA.txt fileB.txt
      2. Two presets:            compare --preset nature --preset-b poetry
      3. File + preset:          compare fileA.txt --preset poetry
      4. Single source + split:  compare file.txt --split 0.5
                                 compare --preset nature --split 0.5
      5. Default (no args):      preset:nature vs preset:poetry
    """
    inputs = list(args.inputs)

    # Case 4: explicit --split on a single corpus
    if args.split is not None:
        if not (0.1 <= args.split <= 0.9):
            raise SystemExit("--split must be between 0.1 and 0.9")
        text, label, mode, by_line = load_corpus(
            inputs, args.preset, args.mode, args.by_line
        )
        if by_line:
            lines = [ln for ln in text.splitlines() if ln.strip()]
            if len(lines) < 2:
                raise SystemExit("Need at least 2 non-empty lines to --split.")
            cut = max(1, min(len(lines) - 1, int(len(lines) * args.split)))
            text_a = "\n".join(lines[:cut])
            text_b = "\n".join(lines[cut:])
        else:
            cut = max(1, min(len(text) - 1, int(len(text) * args.split)))
            # Snap to whitespace boundary when in word mode to avoid slicing a token
            if mode == "word":
                space_idx = text.find(" ", cut)
                if 0 < space_idx < len(text) - 1:
                    cut = space_idx
            text_a = text[:cut]
            text_b = text[cut:]
        pct_a = int(round(args.split * 100))
        pct_b = 100 - pct_a
        return (
            text_a,
            f"{label}[first {pct_a}%]",
            text_b,
            f"{label}[last {pct_b}%]",
            mode,
            by_line,
        )

    # Case 1: two file paths
    if len(inputs) == 2 and args.preset is None and args.preset_b is None:
        text_a, label_a, mode, by_line = load_corpus(
            [inputs[0]], None, args.mode, args.by_line
        )
        text_b, label_b, _, _ = load_corpus([inputs[1]], None, mode, by_line)
        return text_a, label_a, text_b, label_b, mode, by_line

    # Case 2: two presets
    if args.preset is not None and args.preset_b is not None:
        text_a, label_a, mode, by_line = load_corpus(
            [], args.preset, args.mode, args.by_line
        )
        text_b, label_b, _, _ = load_corpus([], args.preset_b, mode, by_line)
        return text_a, label_a, text_b, label_b, mode, by_line

    # Case 3: one file + one preset
    if len(inputs) == 1 and (args.preset is not None or args.preset_b is not None):
        preset_name = args.preset_b if args.preset_b is not None else args.preset
        text_a, label_a, mode, by_line = load_corpus(
            [inputs[0]], None, args.mode, args.by_line
        )
        text_b, label_b, _, _ = load_corpus([], preset_name, mode, by_line)
        return text_a, label_a, text_b, label_b, mode, by_line

    # Case 5: single preset with no preset-b -> compare against default partner
    if len(inputs) == 0 and args.preset is not None:
        other = "poetry" if args.preset != "poetry" else "nature"
        text_a, label_a, mode, by_line = load_corpus(
            [], args.preset, args.mode, args.by_line
        )
        text_b, label_b, _, _ = load_corpus([], other, mode, by_line)
        return text_a, label_a, text_b, label_b, mode, by_line

    # Default with zero args: nature vs poetry
    if len(inputs) == 0 and args.preset is None and args.preset_b is None:
        text_a, label_a, mode, by_line = load_corpus(
            [], "nature", args.mode, args.by_line
        )
        text_b, label_b, _, _ = load_corpus([], "poetry", mode, by_line)
        return text_a, label_a, text_b, label_b, mode, by_line

    raise SystemExit(
        "Provide 2 files, --preset A --preset-b B, 1 file + --preset B, "
        "or 1 source + --split FRAC."
    )


def cmd_compare(args: argparse.Namespace, style: Style) -> int:
    text_a, label_a, text_b, label_b, mode, by_line = _resolve_compare_pair(args)
    seqs_a = prepare_sequences(
        text_a, mode=mode, by_line=by_line, lowercase=args.lowercase
    )
    seqs_b = prepare_sequences(
        text_b, mode=mode, by_line=by_line, lowercase=args.lowercase
    )
    if not seqs_a or not seqs_b:
        raise SystemExit("Both corpora must produce at least one token.")

    model_a = NGramModel(order=args.order, mode=mode, by_line=by_line).fit_sequences(
        seqs_a
    )
    model_b = NGramModel(order=args.order, mode=mode, by_line=by_line).fit_sequences(
        seqs_b
    )

    counts_a = {t: c for t, c in model_a.tables[0][()].items() if t not in (BOS, EOS)}
    counts_b = {t: c for t, c in model_b.tables[0][()].items() if t not in (BOS, EOS)}
    vocab_a = set(counts_a.keys())
    vocab_b = set(counts_b.keys())
    shared = vocab_a & vocab_b
    union = vocab_a | vocab_b
    jaccard = (len(shared) / len(union)) if union else 0.0
    jsd = jensen_shannon_divergence(counts_a, counts_b)

    eval_kwargs = dict(
        alpha=args.alpha,
        backoff=not args.no_backoff,
        smoothing=args.smoothing,
        lam=args.lam,
        discount=args.discount,
    )
    aa = model_a.evaluate_sequences(seqs_a, **eval_kwargs)
    ab = model_a.evaluate_sequences(seqs_b, **eval_kwargs)
    ba = model_b.evaluate_sequences(seqs_a, **eval_kwargs)
    bb = model_b.evaluate_sequences(seqs_b, **eval_kwargs)

    header = (
        f"MARKOV-LAB COMPARE [{label_a}  vs  {label_b}]  "
        f"mode={mode}  order={args.order}  smoothing={args.smoothing}"
    )
    print(style.bold(style.cyan(header)))
    print(
        f"  Corpus A ({style.bold(label_a)}): {model_a.total_tokens} tokens, "
        f"{len(vocab_a)} unique"
    )
    print(
        f"  Corpus B ({style.bold(label_b)}): {model_b.total_tokens} tokens, "
        f"{len(vocab_b)} unique"
    )
    print(
        f"  Shared vocab: {style.bold(str(len(shared)))}/{len(union)} "
        f"(Jaccard {jaccard * 100:.1f}%)   "
        f"Unigram JSD: {style.bold(f'{jsd:.3f} bits')} "
        f"(0=identical, 1=disjoint)"
    )

    # Cross-entropy & perplexity matrix
    arrow = "->" if style.use_ascii else "→"
    print()
    print(style.bold("Cross-Entropy & Perplexity Matrix:"))
    print(
        style.dim(
            f"  {'direction':<16}  {'X-Ent(b)':>9}  {'Perplexity':>10}  "
            f"{'OOV%':>6}  {'excess over self'}"
        )
    )
    rows = [
        (f"A {arrow} A (in)", aa, 0.0, True),
        (f"A {arrow} B (cross)", ab, ab.cross_entropy_bits - bb.cross_entropy_bits, False),
        (f"B {arrow} B (in)", bb, 0.0, True),
        (f"B {arrow} A (cross)", ba, ba.cross_entropy_bits - aa.cross_entropy_bits, False),
    ]
    for lbl, s_res, excess, is_self in rows:
        ce_s = (
            "inf"
            if math.isinf(s_res.cross_entropy_bits)
            else f"{s_res.cross_entropy_bits:9.3f}"
        )
        ppl_s = (
            "inf"
            if math.isinf(s_res.perplexity)
            else f"{s_res.perplexity:10.2f}"
        )
        exc_s = (
            style.dim("  (self baseline)")
            if is_self
            else (
                "  inf"
                if math.isinf(excess)
                else style.yellow(f"  {excess:+.3f} bits/tok")
            )
        )
        lbl_col = style.dim(f"{lbl:<16}") if is_self else style.bold(f"{lbl:<16}")
        print(f"  {lbl_col}  {ce_s}  {ppl_s}  {s_res.oov_rate * 100:5.1f}%{exc_s}")

    # Distinctive tokens (smoothed log2-odds)
    top_a, top_b = distinctive_tokens(
        counts_a, counts_b, alpha=0.5, top_n=args.top_n
    )
    max_lr = max(
        [lr for _, lr, _, _ in top_a] + [lr for _, lr, _, _ in top_b] + [1.0]
    )
    if top_a:
        print()
        print(style.bold(f"Signature Tokens Enriched in A ({label_a}):"))
        for tok, lr, ca, cb in top_a:
            bar = style.green(style.bar(lr / max_lr, width=16))
            tok_lbl = f"{display_token(tok):<16}"
            print(
                f"  {style.bold(tok_lbl)} {bar}  +{lr:4.2f}b  (A={ca}, B={cb})"
            )
    if top_b:
        print()
        print(style.bold(f"Signature Tokens Enriched in B ({label_b}):"))
        for tok, lr, ca, cb in top_b:
            bar = style.magenta(style.bar(lr / max_lr, width=16))
            tok_lbl = f"{display_token(tok):<16}"
            print(
                f"  {style.bold(tok_lbl)} {bar}  +{lr:4.2f}b  (A={ca}, B={cb})"
            )
    return 0


def cmd_presets(style: Style) -> int:
    print(style.bold(style.cyan("MARKOV-LAB BUILT-IN PRESETS")))
    for name in sorted(PRESETS):
        meta = PRESETS[name]
        print(
            f"  {style.bold(f'{name:<10}')}  "
            f"[default: mode={meta['default_mode']}, "
            f"by_line={'yes' if meta['default_by_line'] else 'no'}]  "
            f"{meta['description']}"
        )
    return 0


# ---------------------------------------------------------------------------
# CLI Argument Parser
# ---------------------------------------------------------------------------


def add_common_input_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "inputs",
        nargs="*",
        help="Input text file(s) or '-' for stdin (defaults to preset 'nature' if omitted on a TTY)",
    )
    p.add_argument(
        "--preset",
        choices=sorted(PRESETS.keys()),
        help="Use a built-in micro-corpus instead of files",
    )
    p.add_argument(
        "--mode",
        choices=["word", "char"],
        default=None,
        help="Tokenization unit: 'word' or 'char' (default: word, or preset default)",
    )
    p.add_argument(
        "--order",
        type=int,
        default=2,
        help="Context length n (e.g. 1=bigram, 2=trigram, 3=4-gram; default: 2)",
    )
    p.add_argument(
        "--by-line",
        action="store_true",
        default=None,
        help="Treat each non-empty line as an independent sequence with <BOS>/<EOS>",
    )
    p.add_argument(
        "--no-by-line",
        dest="by_line",
        action="store_false",
        help="Force continuous stream mode (overrides preset default)",
    )
    p.add_argument(
        "--lowercase",
        action="store_true",
        help="Fold input text to lowercase before tokenizing",
    )
    p.add_argument(
        "--no-backoff",
        action="store_true",
        help="Disable variable-order backoff on unseen contexts",
    )
    p.add_argument(
        "--no-color",
        action="store_true",
        help="Disable ANSI color escape sequences",
    )
    p.add_argument(
        "--ascii",
        action="store_true",
        help="Use pure ASCII bars and arrows instead of Unicode",
    )


def add_sampling_args(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "-T",
        "--temperature",
        type=float,
        default=1.0,
        help="Sampling temperature (0=greedy, <1 sharp, 1=empirical, >1 flat; default: 1.0)",
    )
    p.add_argument(
        "--top-k",
        type=int,
        default=0,
        help="Keep only top-k highest-probability candidates (0=disabled)",
    )
    p.add_argument(
        "--top-p",
        type=float,
        default=1.0,
        help="Nucleus sampling threshold in (0, 1] (default: 1.0=disabled)",
    )
    p.add_argument(
        "--rep-penalty",
        type=float,
        default=1.0,
        help="Repetition penalty >1.0 dampens recently generated tokens (default: 1.0=off)",
    )
    p.add_argument(
        "--rep-window",
        type=int,
        default=32,
        help="Recent-token window size for --rep-penalty (default: 32)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="markov_lab.py",
        description="Transparent zero-dependency N-gram & sampling workbench.",
    )
    parser.add_argument(
        "--version", action="version", version=f"markov-lab {__version__}"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # inspect
    p_ins = sub.add_parser(
        "inspect",
        help="Inspect corpus entropy, branching states, and exact prefix transitions",
    )
    add_common_input_args(p_ins)
    add_sampling_args(p_ins)
    p_ins.add_argument(
        "--prefix",
        type=str,
        default=None,
        help="Inspect next-token probability distribution after this context string",
    )
    p_ins.add_argument(
        "--top-n",
        type=int,
        default=12,
        help="Max candidate transitions to display for --prefix (default: 12)",
    )
    p_ins.add_argument(
        "--top-states",
        type=int,
        default=8,
        help="Number of highest-entropy contexts to list (default: 8)",
    )

    # generate
    p_gen = sub.add_parser(
        "generate",
        help="Sample text with temperature/top-k/top-p and optional glass-box --trace",
    )
    add_common_input_args(p_gen)
    add_sampling_args(p_gen)
    p_gen.add_argument(
        "-n",
        "--length",
        type=int,
        default=45,
        help="Maximum tokens to generate per sample (default: 45)",
    )
    p_gen.add_argument(
        "--samples",
        type=int,
        default=1,
        help="Number of independent samples to generate (default: 1)",
    )
    p_gen.add_argument(
        "--prompt",
        type=str,
        default=None,
        help="Optional seed prompt prefix to continue from",
    )
    p_gen.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Deterministic PRNG seed",
    )
    p_gen.add_argument(
        "--trace",
        action="store_true",
        help="Print token-by-token glass-box sampling probabilities & entropy",
    )
    p_gen.add_argument(
        "--trace-limit",
        type=int,
        default=30,
        help="Max steps shown in --trace (0=all; default: 30)",
    )
    p_gen.add_argument(
        "--beams",
        type=int,
        default=1,
        help="Beam search width (>1 runs deterministic beam search instead of sampling)",
    )
    p_gen.add_argument(
        "--step",
        action="store_true",
        help="Interactive glass-box stepping: inspect candidates and pick or roll each token",
    )

    # sweep
    p_swp = sub.add_parser(
        "sweep",
        help="Compare temperatures or N-gram orders side-by-side on the same seed",
    )
    add_common_input_args(p_swp)
    add_sampling_args(p_swp)
    p_swp.add_argument(
        "--temps",
        type=str,
        default="0.0,0.5,1.0,1.5,2.5",
        help="Comma-separated temperatures to sweep (default: 0.0,0.5,1.0,1.5,2.5)",
    )
    p_swp.add_argument(
        "--orders",
        type=str,
        default=None,
        help="Comma-separated orders to sweep instead of temperatures (e.g. 1,2,3,4)",
    )
    p_swp.add_argument(
        "-n",
        "--length",
        type=int,
        default=28,
        help="Tokens per sweep sample (default: 28)",
    )
    p_swp.add_argument(
        "--prompt",
        type=str,
        default=None,
        help="Optional seed prompt prefix",
    )
    p_swp.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Shared PRNG seed across all sweep rows (default: 42)",
    )

    # eval
    p_ev = sub.add_parser(
        "eval",
        help="Compute cross-entropy, perplexity, surprisal heatmap, or CSV stream",
    )
    add_common_input_args(p_ev)
    p_ev.add_argument(
        "--target",
        type=str,
        default=None,
        help="External file to evaluate against the trained model",
    )
    p_ev.add_argument(
        "--text",
        type=str,
        default=None,
        help="Inline text string to evaluate against the trained model",
    )
    p_ev.add_argument(
        "--split",
        type=float,
        default=0.8,
        help="Train fraction when no --target/--text is provided (default: 0.8)",
    )
    p_ev.add_argument(
        "--smoothing",
        choices=["lidstone", "interp", "kn", "compare"],
        default="lidstone",
        help="Smoothing method: lidstone, interp (Jelinek-Mercer), kn (Kneser-Ney), or compare (default: lidstone)",
    )
    p_ev.add_argument(
        "--alpha",
        type=float,
        default=0.1,
        help="Add-alpha (Lidstone / base unigram) smoothing constant (default: 0.1)",
    )
    p_ev.add_argument(
        "--lambda",
        dest="lam",
        type=float,
        default=0.7,
        help="Interpolation weight in [0, 1] for --smoothing interp (default: 0.7)",
    )
    p_ev.add_argument(
        "--discount",
        type=float,
        default=0.75,
        help="Absolute discount D in [0, 1] for --smoothing kn (default: 0.75)",
    )
    p_ev.add_argument(
        "--csv",
        action="store_true",
        help="Emit per-token surprisal & entropy as CSV (pipeable to braille-scope/sonify)",
    )
    p_ev.add_argument(
        "--no-heatmap",
        action="store_true",
        help="Skip inline surprisal heatmap",
    )
    p_ev.add_argument(
        "--heatmap-limit",
        type=int,
        default=140,
        help="Max tokens rendered in inline surprisal heatmap (default: 140)",
    )

    # compare
    p_cmp = sub.add_parser(
        "compare",
        help="Compare two corpora via JSD divergence, cross-entropy matrix, and distinctive tokens",
    )
    add_common_input_args(p_cmp)
    p_cmp.add_argument(
        "--preset-b",
        choices=sorted(PRESETS.keys()),
        default=None,
        help="Second built-in preset for corpus B",
    )
    p_cmp.add_argument(
        "--split",
        type=float,
        default=None,
        help="Split a single corpus at FRAC (e.g. 0.5) to compare early vs late text",
    )
    p_cmp.add_argument(
        "--smoothing",
        choices=["lidstone", "interp", "kn"],
        default="kn",
        help="Smoother for cross-entropy matrix (default: kn)",
    )
    p_cmp.add_argument(
        "--alpha",
        type=float,
        default=0.1,
        help="Base unigram/Lidstone smoothing alpha (default: 0.1)",
    )
    p_cmp.add_argument(
        "--lambda",
        dest="lam",
        type=float,
        default=0.7,
        help="Interpolation weight for --smoothing interp (default: 0.7)",
    )
    p_cmp.add_argument(
        "--discount",
        type=float,
        default=0.75,
        help="Absolute discount D for --smoothing kn (default: 0.75)",
    )
    p_cmp.add_argument(
        "--top-n",
        type=int,
        default=8,
        help="Number of signature tokens to display per corpus (default: 8)",
    )

    # graph
    p_gr = sub.add_parser(
        "graph",
        help="Visualize incoming/outgoing transitions around a token or export Graphviz DOT",
    )
    add_common_input_args(p_gr)
    p_gr.add_argument(
        "--focus",
        type=str,
        default=None,
        help="Center the transition map on a specific token",
    )
    p_gr.add_argument(
        "--top-n",
        type=int,
        default=10,
        help="Max hubs or neighbors to show (default: 10)",
    )
    p_gr.add_argument(
        "--dot",
        action="store_true",
        help="Output Graphviz DOT digraph instead of terminal view",
    )
    p_gr.add_argument(
        "--min-count",
        type=int,
        default=1,
        help="Minimum edge count for --dot export (default: 1)",
    )
    p_gr.add_argument(
        "--max-edges",
        type=int,
        default=40,
        help="Maximum edges for --dot export (default: 40)",
    )

    # presets
    p_pre = sub.add_parser("presets", help="List built-in micro-corpora")
    p_pre.add_argument("--no-color", action="store_true", help="Disable ANSI color")
    p_pre.add_argument("--ascii", action="store_true", help="Use pure ASCII output")

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    style = Style(
        use_color=not getattr(args, "no_color", False),
        use_ascii=getattr(args, "ascii", False),
    )

    if args.command == "presets":
        return cmd_presets(style)
    if args.order < 0:
        raise SystemExit("--order must be >= 0")

    if args.command == "inspect":
        return cmd_inspect(args, style)
    if args.command == "generate":
        return cmd_generate(args, style)
    if args.command == "sweep":
        return cmd_sweep(args, style)
    if args.command == "eval":
        return cmd_eval(args, style)
    if args.command == "compare":
        return cmd_compare(args, style)
    if args.command == "graph":
        return cmd_graph(args, style)
    raise SystemExit(f"Unknown command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
