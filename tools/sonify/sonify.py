#!/usr/bin/env python3
"""sonify — Zero-dependency pure-Python .wav synthesizer & terminal spectrogram.

Turns numeric CSV/stdin streams (like terrarium ecosystem waves or sensor logs),
sorting algorithms, cellular automata, and chord progressions into listenable
stereo polyphonic .wav audio — paired with a pure-Python Radix-2 FFT terminal
spectrogram and piano-roll score viewer.

Zero external dependencies: pure Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import array
import cmath
import csv
import io
import math
import os
import random
import sys
import wave
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

__version__ = "1.0.0"

# =============================================================================
# 1. MUSICAL THEORY: NOTES, SCALES & CHORDS
# =============================================================================

NOTE_OFFSETS: Dict[str, int] = {
    "C": 0, "C#": 1, "DB": 1,
    "D": 2, "D#": 3, "EB": 3,
    "E": 4,
    "F": 5, "F#": 6, "GB": 6,
    "G": 7, "G#": 8, "AB": 8,
    "A": 9, "A#": 10, "BB": 10,
    "B": 11,
}
NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")

SCALES: Dict[str, Tuple[int, ...]] = {
    "pentatonic": (0, 2, 4, 7, 9),
    "minor_pentatonic": (0, 3, 5, 7, 10),
    "major": (0, 2, 4, 5, 7, 9, 11),
    "minor": (0, 2, 3, 5, 7, 8, 10),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
    "lydian": (0, 2, 4, 6, 7, 9, 11),
    "hirajoshi": (0, 2, 3, 7, 8),
    "whole_tone": (0, 2, 4, 6, 8, 10),
    "chromatic": tuple(range(12)),
}

CHORD_INTERVALS: Dict[str, Tuple[int, ...]] = {
    "maj": (0, 4, 7),
    "min": (0, 3, 7),
    "m": (0, 3, 7),
    "dim": (0, 3, 6),
    "aug": (0, 4, 8),
    "sus2": (0, 2, 7),
    "sus4": (0, 5, 7),
    "5": (0, 7, 12),
    "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11),
    "min7": (0, 3, 7, 10),
    "m7": (0, 3, 7, 10),
    "add9": (0, 4, 7, 14),
    "m9": (0, 3, 7, 10, 14),
}


def parse_note_to_midi(spec: str) -> int:
    """Parse a scientific pitch name (e.g., 'C3', 'F#4', 'Bb2') or int MIDI."""
    s = spec.strip()
    if s.lstrip("-").isdigit():
        midi = int(s)
        if not 0 <= midi <= 127:
            raise ValueError(f"MIDI note out of range (0..127): {midi}")
        return midi
    if len(s) < 2:
        raise ValueError(f"Invalid note name: {spec!r}")
    # Split pitch class from octave number (handles negative octaves like C-1)
    idx = 1
    if len(s) > 2 and s[1] in ("#", "b", "B"):
        idx = 2
    pitch = s[:idx].upper()
    try:
        octave = int(s[idx:])
    except ValueError as exc:
        raise ValueError(f"Invalid octave in note {spec!r}") from exc
    if pitch not in NOTE_OFFSETS:
        raise ValueError(f"Unknown pitch class in note {spec!r}")
    midi = (octave + 1) * 12 + NOTE_OFFSETS[pitch]
    if not 0 <= midi <= 127:
        raise ValueError(f"Note {spec!r} resolves to out-of-range MIDI {midi}")
    return midi


def midi_to_freq(midi: float) -> float:
    """Convert (possibly fractional) MIDI note number to frequency in Hz."""
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def midi_to_name(midi: float) -> str:
    """Convert MIDI note number to readable scientific pitch (e.g., 'A4')."""
    n = int(round(midi))
    octave = (n // 12) - 1
    return f"{NOTE_NAMES[n % 12]}{octave}"


def build_scale_midi(root_midi: int, scale_name: str, octaves: float = 2.5) -> List[int]:
    """Generate sorted MIDI notes for `scale_name` spanning `octaves` above root."""
    if scale_name not in SCALES:
        raise ValueError(
            f"Unknown scale {scale_name!r}. Choose from: {', '.join(sorted(SCALES))}, continuous"
        )
    intervals = SCALES[scale_name]
    max_midi = min(115, int(round(root_midi + octaves * 12.0)))
    notes: List[int] = []
    oct_idx = 0
    while True:
        base = root_midi + oct_idx * 12
        if base > max_midi:
            break
        for iv in intervals:
            m = base + iv
            if m <= max_midi:
                notes.append(m)
        oct_idx += 1
    return notes if notes else [root_midi]


def value_to_midi(
    norm: float,
    root_midi: int,
    scale_name: str,
    octaves: float = 2.5,
) -> float:
    """Map a normalized scalar in [0, 1] onto either a musical scale or continuous pitch."""
    clamped = max(0.0, min(1.0, norm))
    if scale_name == "continuous":
        return root_midi + clamped * octaves * 12.0
    notes = build_scale_midi(root_midi, scale_name, octaves)
    idx = int(round(clamped * (len(notes) - 1)))
    return float(notes[idx])


# =============================================================================
# 2. PURE-PYTHON WAVETABLE SYNTHESIZER & STEREO DSP ENGINE
# =============================================================================

TABLE_BITS = 11
TABLE_SIZE = 1 << TABLE_BITS  # 2048 samples per single waveform cycle
TABLE_MASK = TABLE_SIZE - 1


@dataclass(frozen=True)
class TimbreSpec:
    """Additive/FM wavetable + ADSR envelope + optional metallic overtone."""
    name: str
    harmonics: Tuple[Tuple[int, float], ...]  # (harmonic_number, amplitude)
    attack: float    # seconds
    decay: float     # seconds
    sustain: float   # 0.0..1.0 level
    release: float   # seconds
    inharmonic_ratio: float = 0.0  # optional secondary partial ratio (e.g. bell)
    inharmonic_amp: float = 0.0
    fm_ratio: float = 0.0          # optional 2-op FM modulator frequency ratio
    fm_index: float = 0.0          # initial FM modulation index (radians)
    fm_decay: float = 0.0          # exponential decay time constant (s) for FM index


TIMBRES: Dict[str, TimbreSpec] = {
    "pluck": TimbreSpec(
        name="pluck",
        harmonics=((1, 1.0), (2, 0.45), (3, 0.25), (4, 0.14), (5, 0.07)),
        attack=0.004, decay=0.18, sustain=0.15, release=0.16,
    ),
    "bell": TimbreSpec(
        name="bell",
        harmonics=((1, 1.0), (2, 0.38), (3, 0.18), (5, 0.08)),
        attack=0.003, decay=0.35, sustain=0.12, release=0.32,
        inharmonic_ratio=2.756, inharmonic_amp=0.28,
    ),
    "warm": TimbreSpec(
        name="warm",
        harmonics=((1, 1.0), (2, 0.34), (3, 0.12), (4, 0.05)),
        attack=0.035, decay=0.15, sustain=0.65, release=0.22,
    ),
    "sine": TimbreSpec(
        name="sine",
        harmonics=((1, 1.0),),
        attack=0.012, decay=0.10, sustain=0.70, release=0.14,
    ),
    "organ": TimbreSpec(
        name="organ",
        harmonics=((1, 1.0), (2, 0.50), (3, 0.33), (4, 0.22), (6, 0.12)),
        attack=0.015, decay=0.06, sustain=0.80, release=0.10,
    ),
    "triangle": TimbreSpec(
        name="triangle",
        harmonics=((1, 1.0), (3, -1.0 / 9.0), (5, 1.0 / 25.0), (7, -1.0 / 49.0)),
        attack=0.008, decay=0.12, sustain=0.55, release=0.14,
    ),
    "bass": TimbreSpec(
        name="bass",
        harmonics=((1, 1.0), (2, 0.52), (3, 0.20), (4, 0.08)),
        attack=0.010, decay=0.20, sustain=0.50, release=0.18,
    ),
    "chime": TimbreSpec(
        name="chime",
        harmonics=((1, 1.0), (2, 0.22), (4, 0.16)),
        attack=0.002, decay=0.26, sustain=0.08, release=0.28,
        inharmonic_ratio=3.99, inharmonic_amp=0.20,
    ),
    # 2-operator Chowning FM synthesis timbres (zero trig inside render loops!)
    "rhodes": TimbreSpec(
        name="rhodes",
        harmonics=((1, 1.0), (2, 0.18)),
        attack=0.004, decay=0.42, sustain=0.30, release=0.28,
        fm_ratio=1.0, fm_index=1.85, fm_decay=0.18,
    ),
    "marimba": TimbreSpec(
        name="marimba",
        harmonics=((1, 1.0),),
        attack=0.002, decay=0.14, sustain=0.04, release=0.12,
        fm_ratio=4.0, fm_index=2.40, fm_decay=0.045,
    ),
    "synth": TimbreSpec(
        name="synth",
        harmonics=((1, 1.0), (2, 0.25), (3, 0.10)),
        attack=0.025, decay=0.22, sustain=0.68, release=0.24,
        fm_ratio=2.0, fm_index=1.35, fm_decay=0.35,
    ),
}

DEFAULT_VOICE_TIMBRES = ("pluck", "rhodes", "warm", "marimba", "bell", "bass")


def _build_wavetable(harmonics: Sequence[Tuple[int, float]]) -> Tuple[float, ...]:
    """Precompute one normalized waveform cycle of TABLE_SIZE floats."""
    two_pi_over_n = (2.0 * math.pi) / TABLE_SIZE
    raw = [0.0] * TABLE_SIZE
    peak = 0.0
    for i in range(TABLE_SIZE):
        theta = i * two_pi_over_n
        val = 0.0
        for h_num, amp in harmonics:
            val += amp * math.sin(h_num * theta)
        raw[i] = val
        av = abs(val)
        if av > peak:
            peak = av
    if peak > 0.0:
        inv = 1.0 / peak
        return tuple(v * inv for v in raw)
    return tuple(raw)


_WAVETABLE_CACHE: Dict[str, Tuple[float, ...]] = {}
_SINE_TABLE: Optional[Tuple[float, ...]] = None


def get_wavetable(timbre_name: str) -> Tuple[float, ...]:
    """Return cached single-cycle wavetable for `timbre_name`."""
    if timbre_name not in TIMBRES:
        raise ValueError(
            f"Unknown timbre {timbre_name!r}. Choose from: {', '.join(sorted(TIMBRES))}"
        )
    if timbre_name not in _WAVETABLE_CACHE:
        _WAVETABLE_CACHE[timbre_name] = _build_wavetable(TIMBRES[timbre_name].harmonics)
    return _WAVETABLE_CACHE[timbre_name]


def get_sine_table() -> Tuple[float, ...]:
    global _SINE_TABLE
    if _SINE_TABLE is None:
        _SINE_TABLE = _build_wavetable(((1, 1.0),))
    return _SINE_TABLE


@dataclass
class NoteEvent:
    """A single polyphonic note event on the timeline."""
    start: float           # start time in seconds
    duration: float        # gate duration in seconds (release trails after)
    midi: float            # MIDI pitch (fractional allowed)
    velocity: float = 0.7  # 0.0..1.0
    timbre: str = "pluck"
    pan: float = 0.0       # -1.0 (left) .. +1.0 (right)
    voice: int = 0         # voice/track index for piano-roll coloring
    end_midi: Optional[float] = None  # optional linear pitch glide target


class StereoSynth:
    """Fast pure-Python stereo additive synthesizer with equal-power panning and echo."""

    def __init__(self, sample_rate: int = 22050) -> None:
        if sample_rate < 4000 or sample_rate > 96000:
            raise ValueError(f"Sample rate must be between 4000 and 96000 Hz (got {sample_rate})")
        self.sample_rate = sample_rate

    def render(
        self,
        events: Sequence[NoteEvent],
        reverb: float = 0.25,
        tail_pad: float = 0.35,
        lowpass_hz: Optional[float] = None,
        stereo_width: float = 1.0,
    ) -> Tuple[List[float], List[float]]:
        """Render note events into normalized stereo float buffers (left, right)."""
        sr = self.sample_rate
        if lowpass_hz is not None and lowpass_hz <= 0.0:
            raise ValueError(f"Lowpass cutoff must be positive (got {lowpass_hz})")
        if stereo_width < 0.0 or stereo_width > 2.0:
            raise ValueError(f"Stereo width must be between 0.0 and 2.0 (got {stereo_width})")
        if not events:
            n = max(1, int(sr * 0.5))
            return [0.0] * n, [0.0] * n

        # Determine full timeline including release tails and echo decay
        max_end = 0.0
        for ev in events:
            spec = TIMBRES.get(ev.timbre, TIMBRES["pluck"])
            ev_end = ev.start + max(0.01, ev.duration) + spec.release
            if ev_end > max_end:
                max_end = ev_end
        reverb_tail = 0.45 if reverb > 0.0 else 0.0
        total_samples = max(1, int(math.ceil((max_end + tail_pad + reverb_tail) * sr)))
        buf_l = [0.0] * total_samples
        buf_r = [0.0] * total_samples

        sine_tbl = get_sine_table()
        mask = TABLE_MASK
        t_size_over_sr = TABLE_SIZE / float(sr)
        # Convert FM modulation index from radians to wavetable samples
        rad_to_tbl = TABLE_SIZE / (2.0 * math.pi)
        # Positive phase bias (32 * TABLE_SIZE) keeps int(phase + mod) >= 0 with exact wrap
        fm_bias = float(TABLE_SIZE * 32)

        for ev in events:
            if ev.velocity <= 0.0 or ev.duration <= 0.0:
                continue
            spec = TIMBRES[ev.timbre]
            tbl = get_wavetable(ev.timbre)

            start_idx = max(0, int(ev.start * sr))
            gate_n = max(1, int(ev.duration * sr))
            rel_n = max(1, int(spec.release * sr))
            end_idx = min(total_samples, start_idx + gate_n + rel_n)
            if start_idx >= end_idx:
                continue

            # Equal-power stereo panning
            pan_clamped = max(-1.0, min(1.0, ev.pan))
            angle = (pan_clamped + 1.0) * (math.pi * 0.25)
            gain_l = math.cos(angle) * ev.velocity
            gain_r = math.sin(angle) * ev.velocity

            f0 = midi_to_freq(ev.midi)
            f1 = midi_to_freq(ev.end_midi) if ev.end_midi is not None else f0
            has_glide = abs(f1 - f0) > 1e-4

            phase = 0.0
            phase_step = f0 * t_size_over_sr
            glide_step = ((f1 - f0) * t_size_over_sr) / float(gate_n) if has_glide else 0.0

            has_inharm = spec.inharmonic_amp > 0.0 and spec.inharmonic_ratio > 0.0
            inharm_phase = 0.0
            inharm_step = phase_step * spec.inharmonic_ratio
            inharm_amp = spec.inharmonic_amp

            has_fm = spec.fm_index > 0.0 and spec.fm_ratio > 0.0
            fm_phase = 0.0
            fm_step = phase_step * spec.fm_ratio
            fm_amt = spec.fm_index * rad_to_tbl
            fm_mult = math.exp(-1.0 / (spec.fm_decay * sr)) if (has_fm and spec.fm_decay > 0.0) else 1.0

            # Split ADSR into branch-free sample segments for Python speed
            atk_n = min(gate_n, max(1, int(spec.attack * sr)))
            dec_n = min(gate_n - atk_n, max(0, int(spec.decay * sr)))
            sus_n = max(0, gate_n - atk_n - dec_n)
            sus_level = spec.sustain

            idx = start_idx

            # --- Segment 1: Attack (0 -> 1) ---
            seg_end = min(end_idx, idx + atk_n)
            if seg_end > idx:
                env = 0.0
                env_inc = 1.0 / float(atk_n)
                while idx < seg_end:
                    env += env_inc
                    if has_fm:
                        s = tbl[int(phase + fm_amt * sine_tbl[int(fm_phase) & mask] + fm_bias) & mask]
                        fm_phase += fm_step
                        fm_amt *= fm_mult
                    else:
                        s = tbl[int(phase) & mask]
                    if has_inharm:
                        s = (s + inharm_amp * sine_tbl[int(inharm_phase) & mask]) * 0.82
                        inharm_phase += inharm_step
                    val = s * env
                    buf_l[idx] += val * gain_l
                    buf_r[idx] += val * gain_r
                    phase += phase_step
                    if has_glide:
                        phase_step += glide_step
                        if has_inharm:
                            inharm_step = phase_step * spec.inharmonic_ratio
                        if has_fm:
                            fm_step = phase_step * spec.fm_ratio
                    idx += 1
            else:
                env = 1.0

            # --- Segment 2: Decay (1 -> sustain) ---
            seg_end = min(end_idx, idx + dec_n)
            if seg_end > idx and dec_n > 0:
                env_inc = (sus_level - env) / float(dec_n)
                while idx < seg_end:
                    env += env_inc
                    if has_fm:
                        s = tbl[int(phase + fm_amt * sine_tbl[int(fm_phase) & mask] + fm_bias) & mask]
                        fm_phase += fm_step
                        fm_amt *= fm_mult
                    else:
                        s = tbl[int(phase) & mask]
                    if has_inharm:
                        # Metallic partial decays faster than fundamental
                        s = (s + inharm_amp * env * sine_tbl[int(inharm_phase) & mask]) * 0.82
                        inharm_phase += inharm_step
                    val = s * env
                    buf_l[idx] += val * gain_l
                    buf_r[idx] += val * gain_r
                    phase += phase_step
                    if has_glide:
                        phase_step += glide_step
                        if has_inharm:
                            inharm_step = phase_step * spec.inharmonic_ratio
                        if has_fm:
                            fm_step = phase_step * spec.fm_ratio
                    idx += 1

            # --- Segment 3: Sustain ---
            seg_end = min(end_idx, idx + sus_n)
            if seg_end > idx:
                env = sus_level
                gl = gain_l * env
                gr = gain_r * env
                while idx < seg_end:
                    if has_fm:
                        s = tbl[int(phase + fm_amt * sine_tbl[int(fm_phase) & mask] + fm_bias) & mask]
                        fm_phase += fm_step
                        fm_amt *= fm_mult
                    else:
                        s = tbl[int(phase) & mask]
                    if has_inharm:
                        s = (s + inharm_amp * env * sine_tbl[int(inharm_phase) & mask]) * 0.82
                        inharm_phase += inharm_step
                    buf_l[idx] += s * gl
                    buf_r[idx] += s * gr
                    phase += phase_step
                    if has_glide:
                        phase_step += glide_step
                        if has_inharm:
                            inharm_step = phase_step * spec.inharmonic_ratio
                        if has_fm:
                            fm_step = phase_step * spec.fm_ratio
                    idx += 1

            # --- Segment 4: Release (env -> 0) ---
            if idx < end_idx:
                rem = end_idx - idx
                env_dec = env / float(rem)
                while idx < end_idx:
                    env -= env_dec
                    if env <= 0.0:
                        break
                    if has_fm:
                        s = tbl[int(phase + fm_amt * sine_tbl[int(fm_phase) & mask] + fm_bias) & mask]
                        fm_phase += fm_step
                        fm_amt *= fm_mult
                    else:
                        s = tbl[int(phase) & mask]
                    if has_inharm:
                        s = (s + inharm_amp * env * sine_tbl[int(inharm_phase) & mask]) * 0.82
                        inharm_phase += inharm_step
                    val = s * env
                    buf_l[idx] += val * gain_l
                    buf_r[idx] += val * gain_r
                    phase += phase_step
                    idx += 1

        # Optional lightweight stereo cross-delay ambience (2 prime-ratio taps)
        if reverb > 0.0:
            self._apply_stereo_ambience(buf_l, buf_r, max(0.0, min(1.0, reverb)))

        # Optional master one-pole low-pass warmth filter
        if lowpass_hz is not None:
            self._apply_lowpass(buf_l, buf_r, lowpass_hz)

        # Optional Mid/Side stereo width adjustment
        if abs(stereo_width - 1.0) > 1e-6:
            self._apply_stereo_width(buf_l, buf_r, stereo_width)

        # Soft-limiting + peak normalization to -1 dBFS (~0.89)
        self._normalize_stereo(buf_l, buf_r, target_peak=0.89)
        return buf_l, buf_r

    def _apply_lowpass(
        self, buf_l: List[float], buf_r: List[float], cutoff_hz: float
    ) -> None:
        """Apply a clean one-pole RC low-pass filter to tame upper harmonics."""
        rc = 1.0 / (2.0 * math.pi * cutoff_hz)
        dt = 1.0 / float(self.sample_rate)
        alpha = dt / (rc + dt)
        yl = 0.0
        yr = 0.0
        for i in range(len(buf_l)):
            yl += alpha * (buf_l[i] - yl)
            yr += alpha * (buf_r[i] - yr)
            buf_l[i] = yl
            buf_r[i] = yr

    @staticmethod
    def _apply_stereo_width(
        buf_l: List[float], buf_r: List[float], width: float
    ) -> None:
        """Adjust stereo image via Mid/Side encoding (0.0 = mono, 1.0 = natural, >1 = wide)."""
        for i in range(len(buf_l)):
            l = buf_l[i]
            r = buf_r[i]
            mid = 0.5 * (l + r)
            side = 0.5 * (l - r) * width
            buf_l[i] = mid + side
            buf_r[i] = mid - side

    def _apply_stereo_ambience(
        self, buf_l: List[float], buf_r: List[float], wet: float
    ) -> None:
        """Apply a subtle prime-spaced stereo cross-feedback delay for spatial depth."""
        sr = self.sample_rate
        n = len(buf_l)
        d1 = max(1, int(0.071 * sr))  # 71 ms left->right tap
        d2 = max(1, int(0.113 * sr))  # 113 ms right->left tap
        fb = 0.28 * wet
        mix = 0.42 * wet
        # Single-pass ping-pong accumulation using separate wet buffers
        wet_l = [0.0] * n
        wet_r = [0.0] * n
        for i in range(n):
            if i >= d1:
                wet_r[i] = buf_l[i - d1] * mix + wet_l[i - d1] * fb
            if i >= d2:
                wet_l[i] = buf_r[i - d2] * mix + wet_r[i - d2] * fb
        for i in range(n):
            buf_l[i] += wet_l[i]
            buf_r[i] += wet_r[i]

    @staticmethod
    def _normalize_stereo(
        buf_l: List[float], buf_r: List[float], target_peak: float = 0.89
    ) -> None:
        """Apply gentle soft saturation if hot, then normalize peak to `target_peak`."""
        n = len(buf_l)
        peak = 0.0
        for i in range(n):
            al = abs(buf_l[i])
            ar = abs(buf_r[i])
            if al > peak:
                peak = al
            if ar > peak:
                peak = ar
        if peak < 1e-9:
            return
        # If heavily layered polyphony exceeds 1.5, gently tanh-compress dynamics first
        if peak > 1.5:
            scale_in = 1.35 / peak
            new_peak = 0.0
            for i in range(n):
                vl = math.tanh(buf_l[i] * scale_in)
                vr = math.tanh(buf_r[i] * scale_in)
                buf_l[i] = vl
                buf_r[i] = vr
                al = abs(vl)
                ar = abs(vr)
                if al > new_peak:
                    new_peak = al
                if ar > new_peak:
                    new_peak = ar
            peak = new_peak
        if peak > 1e-9:
            gain = target_peak / peak
            for i in range(n):
                buf_l[i] *= gain
                buf_r[i] *= gain


def write_stereo_wav(
    path: str, buf_l: Sequence[float], buf_r: Sequence[float], sample_rate: int
) -> int:
    """Write 16-bit signed PCM stereo .wav file; returns number of frames written."""
    n = min(len(buf_l), len(buf_r))
    pcm = array.array("h")
    pcm.fromlist([0] * (n * 2))
    scale = 32767.0
    for i in range(n):
        vl = buf_l[i]
        vr = buf_r[i]
        if vl > 1.0:
            vl = 1.0
        elif vl < -1.0:
            vl = -1.0
        if vr > 1.0:
            vr = 1.0
        elif vr < -1.0:
            vr = -1.0
        pcm[2 * i] = int(vl * scale)
        pcm[2 * i + 1] = int(vr * scale)
    if sys.byteorder != "little":
        pcm.byteswap()
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.exists(parent):
        os.makedirs(parent, exist_ok=True)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return n


def read_wav_mono(path: str) -> Tuple[List[float], int, int, int]:
    """Read an 8-bit or 16-bit PCM WAV file into mono floats [-1, 1].

    Returns: (mono_samples, sample_rate, n_channels, sampwidth_bytes)
    """
    with wave.open(path, "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        sample_rate = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if sampwidth == 2:
        arr = array.array("h")
        arr.frombytes(raw)
        if sys.byteorder != "little":
            arr.byteswap()
        inv = 1.0 / 32768.0
        if n_channels == 1:
            mono = [v * inv for v in arr]
        else:
            mono = []
            inv_ch = inv / n_channels
            for i in range(0, len(arr), n_channels):
                total = 0
                for c in range(n_channels):
                    total += arr[i + c]
                mono.append(total * inv_ch)
        return mono, sample_rate, n_channels, sampwidth

    if sampwidth == 1:
        # 8-bit WAV is unsigned [0..255]
        inv = 1.0 / 128.0
        if n_channels == 1:
            mono = [(b - 128) * inv for b in raw]
        else:
            mono = []
            inv_ch = inv / n_channels
            for i in range(0, len(raw), n_channels):
                total = 0
                for c in range(n_channels):
                    total += raw[i + c] - 128
                mono.append(total * inv_ch)
        return mono, sample_rate, n_channels, sampwidth

    raise ValueError(f"Unsupported WAV sample width: {sampwidth * 8}-bit (supports 8 or 16-bit PCM)")


# =============================================================================
# 3. PURE-PYTHON RADIX-2 FFT & TERMINAL SPECTROGRAM / PIANO-ROLL
# =============================================================================

_FFT_BITREV_CACHE: Dict[int, List[int]] = {}
_HANN_CACHE: Dict[int, List[float]] = {}


def _get_bitrev(n: int) -> List[int]:
    if n not in _FFT_BITREV_CACHE:
        bits = n.bit_length() - 1
        rev = [0] * n
        for i in range(n):
            x = i
            r = 0
            for _ in range(bits):
                r = (r << 1) | (x & 1)
                x >>= 1
            rev[i] = r
        _FFT_BITREV_CACHE[n] = rev
    return _FFT_BITREV_CACHE[n]


def _get_hann(n: int) -> List[float]:
    if n not in _HANN_CACHE:
        factor = (2.0 * math.pi) / float(n - 1)
        _HANN_CACHE[n] = [0.5 * (1.0 - math.cos(factor * i)) for i in range(n)]
    return _HANN_CACHE[n]


def fft_radix2(samples: Sequence[float]) -> List[complex]:
    """Iterative Cooley-Tukey Radix-2 FFT on a power-of-2 real sequence."""
    n = len(samples)
    if n == 0 or (n & (n - 1)) != 0:
        raise ValueError(f"FFT size must be a power of 2 (got {n})")
    rev = _get_bitrev(n)
    a = [complex(samples[rev[i]], 0.0) for i in range(n)]

    length = 2
    while length <= n:
        half = length >> 1
        ang = -2.0 * math.pi / length
        w_len = complex(math.cos(ang), math.sin(ang))
        for start in range(0, n, length):
            w = 1.0 + 0.0j
            for j in range(half):
                u = a[start + j]
                v = a[start + j + half] * w
                a[start + j] = u + v
                a[start + j + half] = u - v
                w *= w_len
        length <<= 1
    return a


def compute_stft_grid(
    mono: Sequence[float],
    sample_rate: int,
    cols: int = 64,
    rows: int = 16,
    fft_size: int = 512,
    f_min: float = 75.0,
    f_max: float = 4200.0,
) -> Tuple[List[List[float]], List[float]]:
    """Compute log-frequency STFT power spectrogram in [0.0, 1.0] grid[row][col].

    Row 0 is highest frequency (top of terminal chart); row `rows-1` is `f_min`.
    Also returns the center frequency (Hz) for each row.
    """
    n = len(mono)
    cols = max(4, cols)
    rows = max(4, rows)
    nyquist = sample_rate * 0.5
    f_max = min(f_max, nyquist * 0.96)
    f_min = max(20.0, min(f_min, f_max * 0.5))

    hann = _get_hann(fft_size)
    half_bins = fft_size // 2
    bin_hz = sample_rate / float(fft_size)

    # Logarithmic frequency band edges from bottom (f_min) to top (f_max)
    log_min = math.log(f_min)
    log_max = math.log(f_max)
    row_bin_ranges: List[Tuple[int, int]] = []
    row_freqs: List[float] = []
    for r in range(rows):
        # r=0 is top (highest frequency)
        frac_hi = 1.0 - (r / float(rows))
        frac_lo = 1.0 - ((r + 1) / float(rows))
        lo_hz = math.exp(log_min + frac_lo * (log_max - log_min))
        hi_hz = math.exp(log_min + frac_hi * (log_max - log_min))
        center_hz = math.sqrt(lo_hz * hi_hz)
        row_freqs.append(center_hz)
        b_lo = max(1, min(half_bins - 1, int(math.floor(lo_hz / bin_hz))))
        b_hi = max(b_lo + 1, min(half_bins, int(math.ceil(hi_hz / bin_hz))))
        row_bin_ranges.append((b_lo, b_hi))

    raw_db: List[List[float]] = [[-120.0] * cols for _ in range(rows)]
    max_db = -120.0
    hop_span = max(0, n - fft_size)

    for c in range(cols):
        start = int((c / float(max(1, cols - 1))) * hop_span) if cols > 1 else 0
        frame = [0.0] * fft_size
        avail = min(fft_size, n - start)
        for i in range(avail):
            frame[i] = mono[start + i] * hann[i]
        spec = fft_radix2(frame)
        mags = [abs(spec[k]) for k in range(half_bins)]
        for r in range(rows):
            b_lo, b_hi = row_bin_ranges[r]
            peak_mag = 0.0
            for k in range(b_lo, b_hi):
                if mags[k] > peak_mag:
                    peak_mag = mags[k]
            db = 20.0 * math.log10(peak_mag / float(fft_size) + 1e-9)
            raw_db[r][c] = db
            if db > max_db:
                max_db = db

    # Normalize against a 52 dB visual dynamic range below peak
    floor_db = max_db - 52.0
    span_db = max(1e-6, max_db - floor_db)
    grid: List[List[float]] = []
    for r in range(rows):
        row_norm = [max(0.0, min(1.0, (v - floor_db) / span_db)) for v in raw_db[r]]
        grid.append(row_norm)
    return grid, row_freqs


# Magma-inspired ANSI 256-color palette (dark indigo -> magenta -> amber -> bright yellow)
SPECTRO_256 = (16, 17, 53, 89, 125, 161, 166, 202, 208, 214, 220, 226, 231)
VOICE_ANSI = (
    "\x1b[38;5;81m",   # sky cyan
    "\x1b[38;5;214m",  # warm amber
    "\x1b[38;5;114m",  # leaf green
    "\x1b[38;5;213m",  # orchid pink
    "\x1b[38;5;227m",  # bright yellow
    "\x1b[38;5;147m",  # lavender
)
ANSI_RESET = "\x1b[0m"
ANSI_DIM = "\x1b[2m"


def _fmt_hz(hz: float) -> str:
    if hz >= 1000.0:
        return f"{hz / 1000.0:3.1f}k"
    return f"{int(round(hz)):4d}"


def render_spectrogram(
    mono: Sequence[float],
    sample_rate: int,
    width: int = 64,
    height: int = 12,
    title: str = "SPECTROGRAM",
    use_color: bool = True,
    ascii_only: bool = False,
) -> str:
    """Render an STFT terminal spectrogram (2x vertical half-block resolution when Unicode)."""
    duration = len(mono) / float(sample_rate) if sample_rate > 0 else 0.0
    sub_rows = height * 2 if (use_color and not ascii_only) else height
    grid, row_freqs = compute_stft_grid(mono, sample_rate, cols=width, rows=sub_rows)

    lines: List[str] = []
    header = f"{title}  ({duration:.2f}s @ {sample_rate}Hz, log-Hz STFT)"
    lines.append(header)

    top_border = "      " + ("+" if ascii_only else "┌") + ("-" if ascii_only else "─") * width + ("+" if ascii_only else "┐")
    bot_border = "      " + ("+" if ascii_only else "└") + ("-" if ascii_only else "─") * width + ("+" if ascii_only else "┘")
    lines.append(top_border)

    palette_n = len(SPECTRO_256) - 1
    shade_chars = " .:-=+*#%@" if ascii_only else " ░▒▓█"
    shade_n = len(shade_chars) - 1

    if use_color and not ascii_only:
        # Half-block ▀ packs 2 vertical frequency bins per terminal row!
        for r in range(0, sub_rows, 2):
            top_row = grid[r]
            bot_row = grid[r + 1] if r + 1 < sub_rows else [0.0] * width
            hz_label = f"{_fmt_hz(row_freqs[r])}Hz" if (r % 4 == 0 or r == sub_rows - 2) else "      "
            chunks: List[str] = []
            prev_pair: Optional[Tuple[int, int]] = None
            for c in range(width):
                fg = SPECTRO_256[int(round(top_row[c] * palette_n))]
                bg = SPECTRO_256[int(round(bot_row[c] * palette_n))]
                pair = (fg, bg)
                if pair != prev_pair:
                    chunks.append(f"\x1b[38;5;{fg};48;5;{bg}m")
                    prev_pair = pair
                chunks.append("▀")
            lines.append(f"{hz_label}│{''.join(chunks)}{ANSI_RESET}│")
    else:
        for r in range(sub_rows):
            hz_label = f"{_fmt_hz(row_freqs[r])}Hz" if (r % 3 == 0 or r == sub_rows - 1) else "      "
            row_vals = grid[r]
            bar = "|" if ascii_only else "│"
            if use_color:
                chunks = []
                prev_c = -1
                for c in range(width):
                    v = row_vals[c]
                    ci = SPECTRO_256[int(round(v * palette_n))]
                    ch = shade_chars[int(round(v * shade_n))]
                    if ci != prev_c:
                        chunks.append(f"\x1b[38;5;{ci}m")
                        prev_c = ci
                    chunks.append(ch)
                lines.append(f"{hz_label}{bar}{''.join(chunks)}{ANSI_RESET}{bar}")
            else:
                chars = "".join(shade_chars[int(round(v * shade_n))] for v in row_vals)
                lines.append(f"{hz_label}{bar}{chars}{bar}")

    lines.append(bot_border)
    # Time axis footer
    t_mid = duration * 0.5
    t_left = "0.0s"
    t_center = f"{t_mid:.1f}s"
    t_right = f"{duration:.1f}s"
    inner_w = max(len(t_left) + len(t_center) + len(t_right) + 2, width)
    gap1 = max(1, (inner_w - len(t_left) - len(t_center) - len(t_right)) // 2)
    gap2 = max(1, inner_w - len(t_left) - len(t_center) - len(t_right) - gap1)
    lines.append(f"       {t_left}{' ' * gap1}{t_center}{' ' * gap2}{t_right}")
    return "\n".join(lines)


def render_piano_roll(
    events: Sequence[NoteEvent],
    width: int = 64,
    height: int = 12,
    voice_labels: Optional[Sequence[str]] = None,
    title: str = "PIANO ROLL",
    use_color: bool = True,
    ascii_only: bool = False,
) -> str:
    """Render a compact terminal piano-roll score of scheduled NoteEvents."""
    if not events:
        return f"{title} (no note events)"

    min_m = min(ev.midi for ev in events)
    max_m = max(ev.midi for ev in events)
    if max_m - min_m < 6.0:
        mid = 0.5 * (min_m + max_m)
        min_m = mid - 3.0
        max_m = mid + 3.0
    max_t = max(ev.start + ev.duration for ev in events)
    max_t = max(0.05, max_t)

    # Cell stores (voice_idx, char_kind): kind 2=onset, 1=sustain, 0=empty
    cells: List[List[Tuple[int, int]]] = [[(-1, 0) for _ in range(width)] for _ in range(height)]
    for ev in events:
        norm_y = (ev.midi - min_m) / max(1e-6, max_m - min_m)
        row = height - 1 - int(round(norm_y * (height - 1)))
        row = max(0, min(height - 1, row))
        c0 = int((ev.start / max_t) * (width - 1))
        c1 = int(((ev.start + ev.duration) / max_t) * (width - 1))
        c0 = max(0, min(width - 1, c0))
        c1 = max(c0, min(width - 1, c1))
        cells[row][c0] = (ev.voice, 2)
        for c in range(c0 + 1, c1 + 1):
            if cells[row][c][1] < 2:
                cells[row][c] = (ev.voice, 1)

    glyphs = ("@", "#", "*", "+", "o", "x") if ascii_only else ("●", "◆", "▲", "■", "★", "◇")
    sust_ch = "=" if ascii_only else "─"
    bar = "|" if ascii_only else "│"
    top_border = "     " + ("+" if ascii_only else "┌") + ("-" if ascii_only else "─") * width + ("+" if ascii_only else "┐")
    bot_border = "     " + ("+" if ascii_only else "└") + ("-" if ascii_only else "─") * width + ("+" if ascii_only else "┘")

    lines = [f"{title}  ({len(events)} notes, {midi_to_name(min_m)}..{midi_to_name(max_m)}, {max_t:.2f}s)"]
    lines.append(top_border)
    for r in range(height):
        m_val = max_m - (r / float(max(1, height - 1))) * (max_m - min_m)
        label = f"{midi_to_name(m_val):>4s}" if (r == 0 or r == height - 1 or r % 3 == 0) else "    "
        row_chunks: List[str] = []
        for c in range(width):
            v_idx, kind = cells[r][c]
            if kind == 0:
                row_chunks.append(" ")
            else:
                ch = glyphs[v_idx % len(glyphs)] if kind == 2 else sust_ch
                if use_color:
                    color = VOICE_ANSI[v_idx % len(VOICE_ANSI)]
                    row_chunks.append(f"{color}{ch}{ANSI_RESET}")
                else:
                    row_chunks.append(ch)
        lines.append(f"{label} {bar}{''.join(row_chunks)}{bar}")
    lines.append(bot_border)

    if voice_labels:
        legend_parts: List[str] = []
        for i, lbl in enumerate(voice_labels):
            g = glyphs[i % len(glyphs)]
            if use_color:
                col = VOICE_ANSI[i % len(VOICE_ANSI)]
                legend_parts.append(f"{col}{g}{ANSI_RESET} {lbl}")
            else:
                legend_parts.append(f"{g} {lbl}")
        lines.append("     " + "  ".join(legend_parts))
    return "\n".join(lines)


# Unicode Braille dot bitmasks indexed by (dx in 0..1, dy in 0..3)
_BRAILLE_DOTS = (
    (0x01, 0x02, 0x04, 0x40),
    (0x08, 0x10, 0x20, 0x80),
)


def render_waveform(
    mono: Sequence[float],
    sample_rate: int,
    width: int = 64,
    height: int = 6,
    title: str = "WAVEFORM",
    use_color: bool = True,
    ascii_only: bool = False,
) -> str:
    """Render a 2x4 Unicode Braille (or ASCII) peak-envelope waveform oscilloscope."""
    width = max(8, width)
    height = max(2, height)
    n = len(mono)
    duration = n / float(sample_rate) if sample_rate > 0 else 0.0
    peak = max((abs(x) for x in mono), default=0.0)
    scale = 1.0 / peak if peak > 1e-9 else 1.0

    bar = "|" if ascii_only else "│"
    top_border = "      " + ("+" if ascii_only else "┌") + ("-" if ascii_only else "─") * width + ("+" if ascii_only else "┐")
    bot_border = "      " + ("+" if ascii_only else "└") + ("-" if ascii_only else "─") * width + ("+" if ascii_only else "┘")

    lines = [f"{title}  ({duration:.2f}s, peak {20.0 * math.log10(peak + 1e-12):.1f} dBFS)"]
    lines.append(top_border)

    if ascii_only:
        mid_r = (height - 1) * 0.5
        grid = [[" "] * width for _ in range(height)]
        for c in range(width):
            a = int((c / float(width)) * n)
            b = max(a + 1, int(((c + 1) / float(width)) * n))
            if a < n:
                seg = mono[a:min(n, b)]
                lo = min(seg) * scale
                hi = max(seg) * scale
            else:
                lo = hi = 0.0
            r_top = max(0, min(height - 1, int(round(mid_r - hi * mid_r))))
            r_bot = max(0, min(height - 1, int(round(mid_r - lo * mid_r))))
            if r_top == r_bot:
                grid[r_top][c] = "-"
            else:
                for r in range(r_top, r_bot + 1):
                    grid[r][c] = "#" if (r == r_top or r == r_bot) else "|"
        for r in range(height):
            if r == 0:
                lbl = " +1.0 "
            elif r == height - 1:
                lbl = " -1.0 "
            elif r == height // 2:
                lbl = "  0.0 "
            else:
                lbl = "      "
            lines.append(f"{lbl}{bar}{''.join(grid[r])}{bar}")
    else:
        px_w = width * 2
        px_h = height * 4
        mid_y = (px_h - 1) * 0.5
        cells = [[0] * width for _ in range(height)]
        for px in range(px_w):
            a = int((px / float(px_w)) * n)
            b = max(a + 1, int(((px + 1) / float(px_w)) * n))
            if a < n:
                seg = mono[a:min(n, b)]
                lo = min(seg) * scale
                hi = max(seg) * scale
            else:
                lo = hi = 0.0
            y_top = max(0, min(px_h - 1, int(round(mid_y - hi * mid_y))))
            y_bot = max(0, min(px_h - 1, int(round(mid_y - lo * mid_y))))
            cell_x = px >> 1
            dx = px & 1
            for py in range(y_top, y_bot + 1):
                cells[py >> 2][cell_x] |= _BRAILLE_DOTS[dx][py & 3]

        row_colors = ("\x1b[38;5;214m", "\x1b[38;5;81m", "\x1b[38;5;45m")
        for r in range(height):
            if r == 0:
                lbl = " +1.0 "
            elif r == height - 1:
                lbl = " -1.0 "
            elif r == height // 2:
                lbl = "  0.0 "
            else:
                lbl = "      "
            row_str = "".join(chr(0x2800 | mask) for mask in cells[r])
            if use_color:
                dist = abs((r + 0.5) / float(height) - 0.5) * 2.0
                col = row_colors[0] if dist > 0.62 else (row_colors[1] if dist > 0.28 else row_colors[2])
                lines.append(f"{lbl}{bar}{col}{row_str}{ANSI_RESET}{bar}")
            else:
                lines.append(f"{lbl}{bar}{row_str}{bar}")

    lines.append(bot_border)
    return "\n".join(lines)


# =============================================================================
# 4. MODE A: CSV / NUMERIC STREAM SONIFIER
# =============================================================================

def _try_float(token: str) -> Optional[float]:
    try:
        v = float(token.strip())
        if math.isnan(v) or math.isinf(v):
            return None
        return v
    except ValueError:
        return None


def parse_numeric_table(
    lines: Iterable[str],
    col_spec: Optional[str] = None,
    max_auto_cols: int = 6,
    velocity_col: Optional[str] = None,
    stride: int = 1,
) -> Tuple[List[str], List[List[float]], Optional[Tuple[str, List[float]]]]:
    """Parse CSV/TSV/whitespace numeric streams with automatic header detection.

    Returns: (column_labels, columns_data, optional (vel_label, vel_series))
    """
    if stride < 1:
        raise ValueError(f"Stride must be >= 1 (got {stride})")
    raw_lines = [ln.strip() for ln in lines if ln.strip() and not ln.lstrip().startswith("#")]
    if not raw_lines:
        raise ValueError("No data rows found on input")

    # Detect delimiter (comma, tab, semicolon, or whitespace)
    sample = raw_lines[0]
    if "," in sample:
        rows = list(csv.reader(raw_lines))
    elif "\t" in sample:
        rows = list(csv.reader(raw_lines, delimiter="\t"))
    elif ";" in sample:
        rows = list(csv.reader(raw_lines, delimiter=";"))
    else:
        rows = [ln.split() for ln in raw_lines]

    first = rows[0]
    has_header = any(_try_float(tok) is None for tok in first)
    if has_header:
        headers = [tok.strip() for tok in first]
        data_rows = rows[1:]
    else:
        headers = [f"col{i}" for i in range(len(first))]
        data_rows = rows

    if not data_rows:
        raise ValueError("Header found, but no numeric data rows follow")

    if stride > 1:
        data_rows = data_rows[::stride]

    n_cols = max(len(headers), max(len(r) for r in data_rows))
    while len(headers) < n_cols:
        headers.append(f"col{len(headers)}")
    header_map = {h.lower(): idx for idx, h in enumerate(headers)}

    def _resolve_col(tok: str) -> int:
        if tok.lower() in header_map:
            return header_map[tok.lower()]
        if tok.isdigit():
            idx = int(tok)
            if idx < 0 or idx >= n_cols:
                raise ValueError(f"Column index {idx} out of range (0..{n_cols - 1})")
            return idx
        raise ValueError(f"Unknown column {tok!r}. Available headers: {', '.join(headers)}")

    vel_idx: Optional[int] = _resolve_col(velocity_col.strip()) if velocity_col else None

    # Resolve requested columns (names or 0-based indices)
    selected_indices: List[int] = []
    if col_spec:
        for part in col_spec.split(","):
            tok = part.strip()
            if tok:
                selected_indices.append(_resolve_col(tok))
    else:
        # Auto-pick numeric columns (skipping a leading monotonic index/tick column if >1 col)
        numeric_cols: List[int] = []
        for idx in range(n_cols):
            valid = sum(1 for r in data_rows if idx < len(r) and _try_float(r[idx]) is not None)
            if valid >= max(1, len(data_rows) // 2):
                numeric_cols.append(idx)
        if len(numeric_cols) > 1 and headers[numeric_cols[0]].lower() in (
            "t", "tick", "time", "step", "index", "idx", "x", "frame", "epoch"
        ):
            numeric_cols = numeric_cols[1:]
        if vel_idx is not None and len(numeric_cols) > 1 and vel_idx in numeric_cols:
            numeric_cols = [i for i in numeric_cols if i != vel_idx]
        selected_indices = numeric_cols[:max_auto_cols]

    if not selected_indices:
        raise ValueError("No numeric columns could be selected")

    labels = [headers[i] for i in selected_indices]
    series: List[List[float]] = [[] for _ in selected_indices]
    vel_vals: List[float] = []
    for row in data_rows:
        vals: List[Optional[float]] = [
            _try_float(row[i]) if i < len(row) else None for i in selected_indices
        ]
        if all(v is None for v in vals):
            continue
        for k, v in enumerate(vals):
            if v is None:
                # Forward-fill missing cell or default to 0.0
                v = series[k][-1] if series[k] else 0.0
            series[k].append(v)
        if vel_idx is not None:
            vv = _try_float(row[vel_idx]) if vel_idx < len(row) else None
            if vv is None:
                vv = vel_vals[-1] if vel_vals else 0.5
            vel_vals.append(vv)

    if not series[0]:
        raise ValueError("No valid numeric rows parsed")
    vel_pair = (headers[vel_idx], vel_vals) if vel_idx is not None else None
    return labels, series, vel_pair


def _resample_series(series: List[List[float]], max_steps: int) -> List[List[float]]:
    """Downsample long series cleanly by bucket averaging so audio stays musical."""
    n = len(series[0])
    if n <= max_steps:
        return series
    out: List[List[float]] = [[] for _ in series]
    step = n / float(max_steps)
    for i in range(max_steps):
        a = int(i * step)
        b = max(a + 1, int((i + 1) * step))
        for k, col in enumerate(series):
            chunk = col[a:b]
            out[k].append(sum(chunk) / float(len(chunk)))
    return out


def sonify_series(
    labels: Sequence[str],
    series: Sequence[Sequence[float]],
    scale: str = "pentatonic",
    root: str = "C3",
    octaves: float = 2.5,
    duration: Optional[float] = None,
    bpm: float = 150.0,
    mode: str = "notes",
    timbres: Optional[Sequence[str]] = None,
    normalize_mode: str = "per-series",
    max_steps: int = 160,
    velocity_series: Optional[Sequence[float]] = None,
) -> Tuple[List[NoteEvent], List[str]]:
    """Turn 1..N numeric series into stereo-panned polyphonic NoteEvents."""
    n_voices = len(series)
    root_midi = parse_note_to_midi(root)
    raw_cols = [list(col) for col in series]
    if velocity_series is not None:
        raw_cols.append(list(velocity_series))
    sampled_all = _resample_series(raw_cols, max_steps=max_steps)
    sampled = sampled_all[:n_voices]
    vel_mod: Optional[List[float]] = None
    if velocity_series is not None:
        v_raw = sampled_all[-1]
        v_lo, v_hi = min(v_raw), max(v_raw)
        v_span = v_hi - v_lo
        vel_mod = [
            0.22 + 0.78 * ((x - v_lo) / v_span if v_span > 1e-12 else 0.5)
            for x in v_raw
        ]
    n_steps = len(sampled[0])

    # Determine step duration
    if duration is not None and duration > 0.0:
        step_sec = duration / float(max(1, n_steps))
    else:
        # 2 steps per beat (eighth notes at `bpm`)
        step_sec = 30.0 / max(20.0, bpm)

    # Voice timbres & stereo panning spread
    chosen_timbres: List[str] = []
    for k in range(n_voices):
        if timbres and k < len(timbres):
            t_name = timbres[k]
        elif timbres:
            t_name = timbres[-1]
        else:
            t_name = DEFAULT_VOICE_TIMBRES[k % len(DEFAULT_VOICE_TIMBRES)]
        if t_name not in TIMBRES:
            raise ValueError(f"Unknown timbre {t_name!r}")
        chosen_timbres.append(t_name)

    pans = [0.0] if n_voices == 1 else [
        -0.75 + (1.5 * k) / float(n_voices - 1) for k in range(n_voices)
    ]

    # Compute normalization bounds (either independent per voice or global shared scale)
    if normalize_mode == "global":
        all_vals = [v for col in sampled for v in col]
        g_lo, g_hi = min(all_vals), max(all_vals)
        bounds = [(g_lo, g_hi)] * n_voices
    else:
        bounds = [(min(col), max(col)) for col in sampled]

    events: List[NoteEvent] = []
    voice_gain = 0.78 / math.sqrt(max(1, n_voices))

    octave_offsets = (0, 0, -12, 12, -12, 12)
    for k in range(n_voices):
        col = sampled[k]
        lo, hi = bounds[k]
        span = hi - lo
        # Shift 3rd+ voices by octaves (in per-series mode) to separate registers while keeping 100% scale purity
        reg_shift = 0 if (normalize_mode == "global" or n_voices <= 2) else octave_offsets[k % len(octave_offsets)]
        voice_root = max(24, min(72, root_midi + reg_shift))
        timbre = chosen_timbres[k]
        pan = pans[k]

        if mode == "drone":
            # Continuous gliding segments with dynamics proportional to value
            drone_timbre = timbre if timbre in ("warm", "sine", "organ", "triangle", "bass", "synth") else "warm"
            for i in range(n_steps):
                norm0 = (col[i] - lo) / span if span > 1e-12 else 0.5
                norm1 = (col[min(n_steps - 1, i + 1)] - lo) / span if span > 1e-12 else 0.5
                m0 = value_to_midi(norm0, voice_root, scale, octaves)
                m1 = value_to_midi(norm1, voice_root, scale, octaves)
                dyn = vel_mod[i] if vel_mod is not None else (0.35 + 0.65 * norm0)
                vel = voice_gain * dyn
                events.append(
                    NoteEvent(
                        start=i * step_sec,
                        duration=step_sec * 1.15,
                        midi=m0,
                        end_midi=m1,
                        velocity=vel,
                        timbre=drone_timbre,
                        pan=pan,
                        voice=k,
                    )
                )
        else:
            # Musical note triggers; merge identical consecutive pitches into longer sustains
            i = 0
            while i < n_steps:
                norm = (col[i] - lo) / span if span > 1e-12 else 0.5
                # If a series drops strictly to 0 while its max is positive, let it rest softly
                if lo == 0.0 and hi > 0.0 and col[i] == 0.0:
                    i += 1
                    continue
                midi = value_to_midi(norm, voice_root, scale, octaves)
                run = 1
                while i + run < n_steps and run < 6:
                    next_norm = (col[i + run] - lo) / span if span > 1e-12 else 0.5
                    if lo == 0.0 and hi > 0.0 and col[i + run] == 0.0:
                        break
                    next_midi = value_to_midi(next_norm, voice_root, scale, octaves)
                    if abs(next_midi - midi) < 1e-4:
                        run += 1
                    else:
                        break
                dyn = vel_mod[i] if vel_mod is not None else (0.45 + 0.55 * norm)
                vel = voice_gain * dyn
                events.append(
                    NoteEvent(
                        start=i * step_sec,
                        duration=step_sec * (0.85 * run + 0.15),
                        midi=midi,
                        velocity=vel,
                        timbre=timbre,
                        pan=pan,
                        voice=k,
                    )
                )
                i += run

    legend = [f"{lbl} ({t})" for lbl, t in zip(labels, chosen_timbres)]
    return events, legend


# =============================================================================
# 5. MODE B: SORTING ALGORITHM SONIFIER
# =============================================================================

@dataclass
class SortTrace:
    """Recorded sequence of operations from an instrumented sorting run."""
    algorithm: str
    size: int
    ops: List[Tuple[str, int, int]]  # (kind: 'cmp'|'swap'|'write'|'sweep', index, value)
    comparisons: int
    writes: int


def trace_sort(algorithm: str, size: int = 28, seed: int = 42, order: str = "random") -> SortTrace:
    """Run a sorting algorithm on 0..size-1 and record every comparison/write for audio."""
    size = max(4, min(128, size))
    rng = random.Random(seed)
    arr = list(range(size))
    if order == "random":
        rng.shuffle(arr)
    elif order == "reversed":
        arr.reverse()
    elif order == "nearly-sorted":
        swaps = max(2, size // 5)
        for _ in range(swaps):
            i, j = rng.randrange(size), rng.randrange(size)
            arr[i], arr[j] = arr[j], arr[i]
    elif order == "few-unique":
        buckets = max(3, min(6, size // 4))
        arr = [int((rng.randrange(buckets) / float(buckets - 1)) * (size - 1)) for _ in range(size)]
    else:
        raise ValueError(f"Unknown order {order!r}")

    ops: List[Tuple[str, int, int]] = []
    stats = {"cmp": 0, "writes": 0}

    def cmp_gt(i: int, j: int) -> bool:
        stats["cmp"] += 1
        ops.append(("cmp", j, arr[j]))
        return arr[i] > arr[j]

    def swap(i: int, j: int) -> None:
        arr[i], arr[j] = arr[j], arr[i]
        stats["writes"] += 2
        ops.append(("swap", i, arr[i]))
        ops.append(("swap", j, arr[j]))

    def write(i: int, val: int) -> None:
        arr[i] = val
        stats["writes"] += 1
        ops.append(("write", i, val))

    algo = algorithm.lower()
    if algo == "bubble":
        for end in range(size - 1, 0, -1):
            swapped = False
            for i in range(end):
                if cmp_gt(i, i + 1):
                    swap(i, i + 1)
                    swapped = True
            if not swapped:
                break
    elif algo == "cocktail":
        lo, hi = 0, size - 1
        while lo < hi:
            swapped = False
            for i in range(lo, hi):
                if cmp_gt(i, i + 1):
                    swap(i, i + 1)
                    swapped = True
            hi -= 1
            if not swapped:
                break
            for i in range(hi, lo, -1):
                if cmp_gt(i - 1, i):
                    swap(i - 1, i)
                    swapped = True
            lo += 1
    elif algo == "insertion":
        for i in range(1, size):
            j = i
            while j > 0 and cmp_gt(j - 1, j):
                swap(j - 1, j)
                j -= 1
    elif algo == "selection":
        for i in range(size - 1):
            min_idx = i
            for j in range(i + 1, size):
                if cmp_gt(min_idx, j):
                    min_idx = j
            if min_idx != i:
                swap(i, min_idx)
    elif algo == "shell":
        gap = size // 2
        while gap > 0:
            for i in range(gap, size):
                j = i
                while j >= gap and cmp_gt(j - gap, j):
                    swap(j - gap, j)
                    j -= gap
            gap //= 2
    elif algo == "quicksort":
        def qs(lo: int, hi: int) -> None:
            if lo >= hi:
                return
            pivot = arr[hi]
            p_idx = lo
            for j in range(lo, hi):
                stats["cmp"] += 1
                ops.append(("cmp", j, arr[j]))
                if arr[j] <= pivot:
                    if p_idx != j:
                        swap(p_idx, j)
                    p_idx += 1
            if p_idx != hi:
                swap(p_idx, hi)
            qs(lo, p_idx - 1)
            qs(p_idx + 1, hi)
        qs(0, size - 1)
    elif algo == "mergesort":
        def ms(lo: int, hi: int) -> None:
            if hi - lo <= 1:
                return
            mid = (lo + hi) // 2
            ms(lo, mid)
            ms(mid, hi)
            left = arr[lo:mid]
            right = arr[mid:hi]
            i = j = 0
            k = lo
            while i < len(left) and j < len(right):
                stats["cmp"] += 1
                ops.append(("cmp", k, left[i]))
                if left[i] <= right[j]:
                    write(k, left[i])
                    i += 1
                else:
                    write(k, right[j])
                    j += 1
                k += 1
            while i < len(left):
                write(k, left[i])
                i += 1
                k += 1
            while j < len(right):
                write(k, right[j])
                j += 1
                k += 1
        ms(0, size)
    elif algo == "heapsort":
        def sift_down(start: int, end: int) -> None:
            root_i = start
            while True:
                child = 2 * root_i + 1
                if child > end:
                    break
                if child + 1 <= end and cmp_gt(child + 1, child):
                    child += 1
                if cmp_gt(child, root_i):
                    swap(root_i, child)
                    root_i = child
                else:
                    break
        for start in range((size - 2) // 2, -1, -1):
            sift_down(start, size - 1)
        for end in range(size - 1, 0, -1):
            swap(end, 0)
            sift_down(0, end - 1)
    else:
        raise ValueError(
            f"Unknown sort algorithm {algorithm!r}. Choose from: "
            "quicksort, mergesort, heapsort, shell, insertion, selection, bubble, cocktail"
        )

    assert arr == sorted(arr), f"Sort bug in {algorithm}: result not sorted!"

    # Iconic ascending confirmation sweep
    for idx, val in enumerate(arr):
        ops.append(("sweep", idx, val))

    return SortTrace(
        algorithm=algo,
        size=size,
        ops=ops,
        comparisons=stats["cmp"],
        writes=stats["writes"],
    )


def sonify_sort(
    trace: SortTrace,
    scale: str = "pentatonic",
    root: str = "C3",
    octaves: float = 3.0,
    duration: float = 7.0,
    timbre: str = "pluck",
) -> Tuple[List[NoteEvent], List[str]]:
    """Convert a SortTrace into stereo-panned audio (index -> pan, value -> pitch)."""
    root_midi = parse_note_to_midi(root)
    main_ops = [op for op in trace.ops if op[0] != "sweep"]
    sweep_ops = [op for op in trace.ops if op[0] == "sweep"]

    # Subsample huge traces (e.g. O(n^2) bubble sort on large arrays) while keeping swaps!
    max_events = 260
    if len(main_ops) > max_events:
        stride = len(main_ops) / float(max_events)
        main_ops = [main_ops[int(i * stride)] for i in range(max_events)]

    sweep_dur = min(1.6, max(0.6, duration * 0.20))
    main_dur = max(0.5, duration - sweep_dur)
    step_main = main_dur / float(max(1, len(main_ops)))
    step_sweep = sweep_dur / float(max(1, len(sweep_ops)))

    events: List[NoteEvent] = []
    denom = float(max(1, trace.size - 1))
    t = 0.0
    for kind, idx, val in main_ops:
        norm_val = val / denom
        pan = -0.82 + 1.64 * (idx / denom)
        midi = value_to_midi(norm_val, root_midi, scale, octaves)
        if kind == "cmp":
            events.append(NoteEvent(
                start=t, duration=max(0.03, step_main * 0.9), midi=midi,
                velocity=0.45, timbre="triangle", pan=pan, voice=0,
            ))
        else:
            events.append(NoteEvent(
                start=t, duration=max(0.045, step_main * 1.4), midi=midi,
                velocity=0.78, timbre=timbre, pan=pan, voice=1,
            ))
        t += step_main

    # Brief breath before the celebratory ascending verification sweep
    t += 0.12
    for _, idx, val in sweep_ops:
        norm_val = val / denom
        pan = -0.85 + 1.70 * (idx / denom)
        midi = value_to_midi(norm_val, root_midi, scale, octaves)
        events.append(NoteEvent(
            start=t, duration=max(0.06, step_sweep * 2.2), midi=midi,
            velocity=0.82, timbre="bell", pan=pan, voice=2,
        ))
        t += step_sweep

    legend = ["compare (triangle)", f"swap/write ({timbre})", "verify sweep (bell)"]
    return events, legend


# =============================================================================
# 6. MODE C: CELLULAR AUTOMATA SONIFIER (1D WOLFRAM & 2D LIFE)
# =============================================================================

def run_wolfram_1d(
    rule: int = 110, width: int = 16, steps: int = 48, init: str = "center", seed: int = 42
) -> List[List[int]]:
    """Simulate a 1D Elementary Cellular Automaton on a ring of `width` cells."""
    if not 0 <= rule <= 255:
        raise ValueError(f"Wolfram rule must be 0..255 (got {rule})")
    width = max(4, min(64, width))
    steps = max(2, min(256, steps))
    rng = random.Random(seed)
    if init == "center":
        row = [0] * width
        row[width // 2] = 1
    elif init == "random":
        row = [rng.randint(0, 1) for _ in range(width)]
        if sum(row) == 0:
            row[width // 2] = 1
    else:
        raise ValueError(f"Unknown init mode {init!r} (use 'center' or 'random')")

    history = [row]
    for _ in range(steps - 1):
        prev = history[-1]
        nxt = [0] * width
        for i in range(width):
            pattern = (prev[(i - 1) % width] << 2) | (prev[i] << 1) | prev[(i + 1) % width]
            nxt[i] = (rule >> pattern) & 1
        history.append(nxt)
    return history


def run_game_of_life(
    grid_size: int = 12, steps: int = 48, pattern: str = "random", seed: int = 42
) -> List[List[List[int]]]:
    """Simulate toroidal 2D Conway's Game of Life."""
    n = max(6, min(32, grid_size))
    steps = max(2, min(160, steps))
    rng = random.Random(seed)
    grid = [[0] * n for _ in range(n)]
    c = n // 2

    if pattern == "random":
        for r in range(n):
            for col in range(n):
                grid[r][col] = 1 if rng.random() < 0.32 else 0
    elif pattern == "glider":
        for dr, dc in ((0, 1), (1, 2), (2, 0), (2, 1), (2, 2)):
            grid[(c - 1 + dr) % n][(c - 1 + dc) % n] = 1
    elif pattern == "r-pentomino":
        for dr, dc in ((0, 1), (0, 2), (1, 0), (1, 1), (2, 1)):
            grid[(c - 1 + dr) % n][(c - 1 + dc) % n] = 1
    elif pattern == "acorn":
        for dr, dc in ((0, 1), (1, 3), (2, 0), (2, 1), (2, 4), (2, 5), (2, 6)):
            grid[(c - 1 + dr) % n][(c - 3 + dc) % n] = 1
    else:
        raise ValueError(f"Unknown Life pattern {pattern!r}")

    frames = [grid]
    for _ in range(steps - 1):
        prev = frames[-1]
        nxt = [[0] * n for _ in range(n)]
        for r in range(n):
            for col in range(n):
                nbrs = 0
                for dr in (-1, 0, 1):
                    rr = (r + dr) % n
                    for dc in (-1, 0, 1):
                        if dr == 0 and dc == 0:
                            continue
                        nbrs += prev[rr][(col + dc) % n]
                if prev[r][col]:
                    nxt[r][col] = 1 if nbrs in (2, 3) else 0
                else:
                    nxt[r][col] = 1 if nbrs == 3 else 0
        frames.append(nxt)
    return frames


def sonify_ca_1d(
    history: Sequence[Sequence[int]],
    scale: str = "hirajoshi",
    root: str = "C3",
    octaves: float = 2.5,
    bpm: float = 140.0,
    trigger: str = "birth",
    timbre: str = "pluck",
) -> Tuple[List[NoteEvent], List[str]]:
    """Map 1D cellular automaton evolution into stereo polyphonic patterns."""
    root_midi = parse_note_to_midi(root)
    step_sec = 30.0 / max(30.0, bpm)
    width = len(history[0])
    events: List[NoteEvent] = []
    denom = float(max(1, width - 1))

    for t_idx, row in enumerate(history):
        prev = history[t_idx - 1] if t_idx > 0 else [0] * width
        triggered: List[int] = []
        for col, cell in enumerate(row):
            if trigger == "birth":
                if cell == 1 and prev[col] == 0:
                    triggered.append(col)
            elif trigger == "change":
                if cell != prev[col]:
                    triggered.append(col)
            else:
                if cell == 1:
                    triggered.append(col)

        # Cap simultaneous chord density gracefully to keep polyphony crisp
        if len(triggered) > 5:
            stride = len(triggered) / 5.0
            triggered = [triggered[int(k * stride)] for k in range(5)]

        vel = 0.72 / math.sqrt(max(1, len(triggered)))
        for col in triggered:
            norm = col / denom
            midi = value_to_midi(norm, root_midi, scale, octaves)
            pan = -0.8 + 1.6 * norm
            events.append(NoteEvent(
                start=t_idx * step_sec,
                duration=step_sec * 1.15,
                midi=midi,
                velocity=vel,
                timbre=timbre,
                pan=pan,
                voice=0 if (row[col] == 1 or trigger != "change") else 1,
            ))

        # Subtle bass pulse every 4 steps reflecting live cell density
        if t_idx % 4 == 0:
            density = sum(row) / float(width)
            if density > 0.0:
                bass_midi = value_to_midi(density * 0.5, max(24, root_midi - 12), scale, 1.0)
                events.append(NoteEvent(
                    start=t_idx * step_sec,
                    duration=step_sec * 3.2,
                    midi=bass_midi,
                    velocity=0.38,
                    timbre="bass",
                    pan=0.0,
                    voice=2 if trigger == "change" else 1,
                ))

    if trigger == "change":
        legend = [f"cell birth ({timbre})", f"cell decay ({timbre})", "density bass (bass)"]
    else:
        legend = [f"cell {trigger} ({timbre})", "density bass (bass)"]
    return events, legend


def sonify_game_of_life(
    frames: Sequence[Sequence[Sequence[int]]],
    scale: str = "pentatonic",
    root: str = "D3",
    octaves: float = 2.5,
    bpm: float = 130.0,
    timbre: str = "bell",
) -> Tuple[List[NoteEvent], List[str]]:
    """Map 2D Game of Life births (row -> pitch, col -> stereo pan) + population bass."""
    root_midi = parse_note_to_midi(root)
    step_sec = 30.0 / max(30.0, bpm)
    n = len(frames[0])
    events: List[NoteEvent] = []
    denom = float(max(1, n - 1))

    for t_idx, grid in enumerate(frames):
        prev = frames[t_idx - 1] if t_idx > 0 else [[0] * n for _ in range(n)]
        births: List[Tuple[int, int]] = []
        live_count = 0
        for r in range(n):
            for c in range(n):
                if grid[r][c]:
                    live_count += 1
                    if not prev[r][c]:
                        births.append((r, c))

        if len(births) > 5:
            stride = len(births) / 5.0
            births = [births[int(k * stride)] for k in range(5)]

        vel = 0.72 / math.sqrt(max(1, len(births)))
        for r, c in births:
            norm_pitch = 1.0 - (r / denom)
            pan = -0.8 + 1.6 * (c / denom)
            midi = value_to_midi(norm_pitch, root_midi, scale, octaves)
            events.append(NoteEvent(
                start=t_idx * step_sec,
                duration=step_sec * 1.4,
                midi=midi,
                velocity=vel,
                timbre=timbre,
                pan=pan,
                voice=0,
            ))

        if t_idx % 4 == 0 and live_count > 0:
            pop_norm = min(1.0, live_count / float(n * n * 0.45))
            bass_m = value_to_midi(pop_norm, max(24, root_midi - 12), scale, 1.0)
            events.append(NoteEvent(
                start=t_idx * step_sec,
                duration=step_sec * 3.5,
                midi=bass_m,
                velocity=0.40,
                timbre="warm",
                pan=0.0,
                voice=1,
            ))

    legend = [f"cell birth ({timbre})", "population pad (warm)"]
    return events, legend


def render_ca_preview(history: Sequence[Sequence[int]], max_rows: int = 16, ascii_only: bool = False) -> str:
    """Compact ASCII/Unicode preview of a 1D CA spacetime diagram."""
    on_ch = "#" if ascii_only else "█"
    off_ch = "." if ascii_only else "·"
    rows = history[:max_rows]
    lines = ["CA SPACETIME PREVIEW (first rows)"]
    for r_idx, row in enumerate(rows):
        lines.append(f"  {r_idx:02d} | " + "".join(on_ch if c else off_ch for c in row))
    if len(history) > max_rows:
        lines.append(f"  ... ({len(history) - max_rows} more steps)")
    return "\n".join(lines)


# =============================================================================
# 7. MODE D: CHORD PROGRESSION SKETCHPAD
# =============================================================================

def parse_chord_progression(
    expr: str,
    bpm: float = 110.0,
    beats_per_chord: float = 2.0,
    arpeggio: bool = False,
    timbre: str = "warm",
) -> Tuple[List[NoteEvent], List[str]]:
    """Parse space-separated chords like 'C3:maj7 A2:min7 F2:maj7 G2:7'."""
    tokens = [tok.strip() for tok in expr.split() if tok.strip()]
    if not tokens:
        raise ValueError("Chord expression is empty")
    if timbre not in TIMBRES:
        raise ValueError(f"Unknown timbre {timbre!r}")

    beat_sec = 60.0 / max(30.0, bpm)
    chord_sec = beat_sec * beats_per_chord
    events: List[NoteEvent] = []

    for idx, tok in enumerate(tokens):
        if ":" in tok:
            root_str, qual = tok.split(":", 1)
        else:
            root_str, qual = tok, "maj"
        root_midi = parse_note_to_midi(root_str)
        qual_key = qual.lower()
        if qual_key not in CHORD_INTERVALS:
            raise ValueError(
                f"Unknown chord quality {qual!r}. Choose from: {', '.join(sorted(CHORD_INTERVALS))}"
            )
        intervals = CHORD_INTERVALS[qual_key]
        t0 = idx * chord_sec
        vel = 0.72 / math.sqrt(len(intervals))

        if arpeggio:
            step = chord_sec / float(len(intervals))
            for k, iv in enumerate(intervals):
                pan = -0.6 + (1.2 * k) / float(max(1, len(intervals) - 1))
                events.append(NoteEvent(
                    start=t0 + k * step,
                    duration=step * 1.4,
                    midi=float(root_midi + iv),
                    velocity=0.72,
                    timbre=timbre,
                    pan=pan,
                    voice=0,
                ))
        else:
            for k, iv in enumerate(intervals):
                pan = -0.55 + (1.1 * k) / float(max(1, len(intervals) - 1))
                events.append(NoteEvent(
                    start=t0 + k * 0.018,  # subtle human strum offset
                    duration=chord_sec * 0.92,
                    midi=float(root_midi + iv),
                    velocity=vel,
                    timbre=timbre,
                    pan=pan,
                    voice=0,
                ))

        # Grounding octave bass root
        events.append(NoteEvent(
            start=t0,
            duration=chord_sec * 0.95,
            midi=float(max(24, root_midi - 12)),
            velocity=0.45,
            timbre="bass",
            pan=0.0,
            voice=1,
        ))

    legend = [f"chord tones ({timbre})", "bass root (bass)"]
    return events, legend


# =============================================================================
# 8. MODE E: GENERATIVE MATH SHOWCASES (LORENZ, PENDULUM, TIMBRES)
# =============================================================================

def generate_demo(
    preset: str = "pendulum",
    scale: str = "pentatonic",
    root: str = "C3",
    octaves: float = 2.5,
    duration: float = 9.0,
) -> Tuple[List[NoteEvent], List[str], str]:
    """Generate a self-contained pure-math sonic showcase with zero input files."""
    root_midi = parse_note_to_midi(root)
    duration = max(1.5, min(60.0, duration))

    if preset == "pendulum":
        # Classic mechanical pendulum wave: 10 oscillators whose periods drift in/out of phase
        n_osc = 10
        notes = build_scale_midi(root_midi, scale, octaves) if scale != "continuous" else [
            root_midi + i * (octaves * 12.0 / max(1, n_osc - 1)) for i in range(n_osc)
        ]
        events: List[NoteEvent] = []
        base_cycles = max(4, int(round(duration * 0.85)))
        for k in range(n_osc):
            # Each pendulum completes (base_cycles + k) strikes across `duration`
            n_hits = base_cycles + k
            period = duration / float(n_hits)
            norm = k / float(max(1, n_osc - 1))
            midi = float(notes[int(round(norm * (len(notes) - 1)))])
            pan = -0.82 + 1.64 * norm
            timbre = "marimba" if k % 2 == 0 else "rhodes"
            vel = 0.62 / math.sqrt(max(1.0, n_osc * 0.45))
            for h in range(n_hits):
                events.append(NoteEvent(
                    start=h * period,
                    duration=min(0.45, period * 0.65),
                    midi=midi,
                    velocity=vel,
                    timbre=timbre,
                    pan=pan,
                    voice=k % 2,
                ))
        legend = ["even pendulums (marimba)", "odd pendulums (rhodes)"]
        summary = f"Demo    pendulum wave ({n_osc} coupled oscillators over {duration:.1f}s)"
        return events, legend, summary

    if preset == "lorenz":
        # RK4 integration of the 3D Lorenz chaotic attractor (sigma=10, rho=28, beta=8/3)
        sigma, rho, beta = 10.0, 28.0, 8.0 / 3.0
        dt = 0.015
        steps = max(48, min(140, int(duration * 11)))
        x, y, z = 0.1, 0.0, 0.0
        xs: List[float] = []
        ys: List[float] = []
        zs: List[float] = []

        def deriv(px: float, py: float, pz: float) -> Tuple[float, float, float]:
            return (sigma * (py - px), px * (rho - pz) - py, px * py - beta * pz)

        # Warm-up onto the butterfly attractor
        for _ in range(180):
            k1 = deriv(x, y, z)
            k2 = deriv(x + 0.5 * dt * k1[0], y + 0.5 * dt * k1[1], z + 0.5 * dt * k1[2])
            k3 = deriv(x + 0.5 * dt * k2[0], y + 0.5 * dt * k2[1], z + 0.5 * dt * k2[2])
            k4 = deriv(x + dt * k3[0], y + dt * k3[1], z + dt * k3[2])
            x += (dt / 6.0) * (k1[0] + 2 * k2[0] + 2 * k3[0] + k4[0])
            y += (dt / 6.0) * (k1[1] + 2 * k2[1] + 2 * k3[1] + k4[1])
            z += (dt / 6.0) * (k1[2] + 2 * k2[2] + 2 * k3[2] + k4[2])

        for _ in range(steps):
            for _ in range(3):
                k1 = deriv(x, y, z)
                k2 = deriv(x + 0.5 * dt * k1[0], y + 0.5 * dt * k1[1], z + 0.5 * dt * k1[2])
                k3 = deriv(x + 0.5 * dt * k2[0], y + 0.5 * dt * k2[1], z + 0.5 * dt * k2[2])
                k4 = deriv(x + dt * k3[0], y + dt * k3[1], z + dt * k3[2])
                x += (dt / 6.0) * (k1[0] + 2 * k2[0] + 2 * k3[0] + k4[0])
                y += (dt / 6.0) * (k1[1] + 2 * k2[1] + 2 * k3[1] + k4[1])
                z += (dt / 6.0) * (k1[2] + 2 * k2[2] + 2 * k3[2] + k4[2])
            xs.append(x)
            ys.append(y)
            zs.append(z)

        x_lo, x_hi = min(xs), max(xs)
        y_lo, y_hi = min(ys), max(ys)
        z_lo, z_hi = min(zs), max(zs)
        step_sec = duration / float(steps)
        events = []
        for i in range(steps):
            nx = (xs[i] - x_lo) / max(1e-9, x_hi - x_lo)
            ny = (ys[i] - y_lo) / max(1e-9, y_hi - y_lo)
            nz = (zs[i] - z_lo) / max(1e-9, z_hi - z_lo)
            # Wing position x drives stereo pan (-0.85..+0.85) as orbit hops lobes!
            pan = -0.85 + 1.70 * nx
            events.append(NoteEvent(
                start=i * step_sec, duration=step_sec * 1.4,
                midi=value_to_midi(nz, root_midi, scale, octaves),
                velocity=0.48 + 0.25 * ny, timbre="rhodes", pan=pan, voice=0,
            ))
            if i % 2 == 0:
                events.append(NoteEvent(
                    start=i * step_sec, duration=step_sec * 2.1,
                    midi=value_to_midi(ny, root_midi, scale, octaves),
                    velocity=0.42, timbre="pluck", pan=-pan * 0.6, voice=1,
                ))
            if i % 4 == 0:
                events.append(NoteEvent(
                    start=i * step_sec, duration=step_sec * 3.8,
                    midi=value_to_midi(nx * 0.5, max(24, root_midi - 12), scale, 1.0),
                    velocity=0.45, timbre="synth", pan=0.0, voice=2,
                ))
        legend = ["z altitude (rhodes)", "y wing (pluck)", "x lobe bass (synth)"]
        summary = f"Demo    Lorenz chaotic attractor (RK4, {steps} orbital steps, lobe->pan)"
        return events, legend, summary

    if preset == "timbres":
        # Audition every built-in timbre on a quick 3-note motif
        showcase = ("pluck", "rhodes", "marimba", "bell", "synth", "warm", "organ", "chime", "bass")
        slot = duration / float(len(showcase))
        events = []
        motif = (0, 4, 7)
        for idx, t_name in enumerate(showcase):
            t0 = idx * slot
            pan = -0.65 + (1.30 * idx) / float(max(1, len(showcase) - 1))
            base = root_midi - 12 if t_name == "bass" else root_midi
            for k, iv in enumerate(motif):
                events.append(NoteEvent(
                    start=t0 + k * (slot * 0.22),
                    duration=slot * 0.55,
                    midi=float(max(24, base + iv)),
                    velocity=0.72,
                    timbre=t_name,
                    pan=pan,
                    voice=idx % 6,
                ))
        legend = list(showcase[:6])
        summary = f"Demo    timbre audition ({', '.join(showcase)})"
        return events, legend, summary

    raise ValueError(f"Unknown demo preset {preset!r}. Choose from: pendulum, lorenz, timbres")


# =============================================================================
# 9. MODE F: WAV INSPECTOR & DOMINANT FREQUENCY ANALYZER
# =============================================================================

def analyze_audio_stats(mono: Sequence[float], sample_rate: int) -> Dict[str, object]:
    """Compute peak dB, RMS dB, and top dominant frequencies via averaged FFT."""
    n = len(mono)
    if n == 0:
        return {"duration": 0.0, "peak_db": -120.0, "rms_db": -120.0, "top_freqs": []}
    peak = max(abs(x) for x in mono)
    rms = math.sqrt(sum(x * x for x in mono) / float(n))
    peak_db = 20.0 * math.log10(peak + 1e-12)
    rms_db = 20.0 * math.log10(rms + 1e-12)

    # Average up to 16 evenly spaced 1024-pt FFT frames to find dominant pitches
    fft_n = 1024
    hann = _get_hann(fft_n)
    half = fft_n // 2
    accum = [0.0] * half
    n_frames = min(16, max(1, n // fft_n))
    span = max(0, n - fft_n)
    for f_idx in range(n_frames):
        start = int((f_idx / float(max(1, n_frames - 1))) * span) if n_frames > 1 else 0
        frame = [0.0] * fft_n
        avail = min(fft_n, n - start)
        for i in range(avail):
            frame[i] = mono[start + i] * hann[i]
        spec = fft_radix2(frame)
        for k in range(1, half):
            accum[k] += abs(spec[k])

    # Local spectral peaks
    bin_hz = sample_rate / float(fft_n)
    peaks: List[Tuple[float, float]] = []
    for k in range(2, half - 1):
        if accum[k] > accum[k - 1] and accum[k] >= accum[k + 1] and accum[k] > 0.0:
            hz = k * bin_hz
            if 40.0 <= hz <= 6000.0:
                peaks.append((accum[k], hz))
    peaks.sort(reverse=True)
    top_freqs: List[Tuple[float, str]] = []
    for _, hz in peaks:
        # Avoid clustering adjacent bins within 6%
        if all(abs(hz - prev_hz) / prev_hz > 0.06 for prev_hz, _ in top_freqs):
            midi_est = 69.0 + 12.0 * math.log2(hz / 440.0)
            top_freqs.append((hz, midi_to_name(midi_est)))
            if len(top_freqs) >= 5:
                break

    return {
        "duration": n / float(sample_rate),
        "peak_db": peak_db,
        "rms_db": rms_db,
        "top_freqs": top_freqs,
    }


def render_envelope_bar(mono: Sequence[float], width: int = 64, ascii_only: bool = False) -> str:
    """Compact 1-line RMS amplitude envelope sparkline."""
    blocks = " .:-=+*#" if ascii_only else " ▁▂▃▄▅▆▇█"
    n = len(mono)
    if n == 0:
        return ""
    chunk = max(1, n // width)
    vals: List[float] = []
    for i in range(width):
        a = i * chunk
        b = min(n, a + chunk)
        if a >= b:
            vals.append(0.0)
        else:
            rms = math.sqrt(sum(x * x for x in mono[a:b]) / float(b - a))
            vals.append(rms)
    peak = max(vals) if vals else 1.0
    if peak < 1e-9:
        return blocks[0] * width
    hi = len(blocks) - 1
    return "".join(blocks[int(round((v / peak) * hi))] for v in vals)


# =============================================================================
# 9. CLI DISPATCH & OUTPUT FORMATTING
# =============================================================================

def _should_use_color(no_color: bool) -> bool:
    if no_color or os.environ.get("NO_COLOR"):
        return False
    return True


def _add_common_synth_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--scale", default="pentatonic",
                   help=f"Musical scale ({', '.join(sorted(SCALES))}, continuous)")
    p.add_argument("--root", default="C3", help="Root note (e.g. C3, D3, F#3, A2)")
    p.add_argument("--octaves", type=float, default=2.5, help="Pitch range in octaves")
    p.add_argument("--rate", type=int, default=22050, help="Sample rate in Hz (default 22050)")
    p.add_argument("--reverb", type=float, default=0.25, help="Stereo ambience 0.0..1.0")
    p.add_argument("--lowpass", type=float, default=None,
                   help="Optional master low-pass warmth cutoff in Hz (e.g. 2400)")
    p.add_argument("--stereo-width", type=float, default=1.0,
                   help="Mid/Side stereo width 0.0 (mono) .. 1.0 (natural) .. 2.0 (wide)")
    p.add_argument("-o", "--out", default="sonify_out.wav", help="Output .wav path")
    p.add_argument("--no-wav", action="store_true", help="Skip writing .wav (terminal visual only)")
    p.add_argument("--view", choices=("spectrogram", "pianoroll", "waveform", "both", "all", "none"),
                   default="spectrogram", help="Terminal visualization mode")
    p.add_argument("--width", type=int, default=64, help="Chart width in columns")
    p.add_argument("--height", type=int, default=12, help="Chart height in rows")
    p.add_argument("--no-color", action="store_true", help="Disable ANSI color escapes")
    p.add_argument("--ascii", action="store_true", help="Use pure ASCII borders and shading")


def _emit_audio_and_visuals(
    events: Sequence[NoteEvent],
    legend: Sequence[str],
    title: str,
    args: argparse.Namespace,
    extra_header: Optional[str] = None,
) -> int:
    synth = StereoSynth(sample_rate=args.rate)
    buf_l, buf_r = synth.render(
        events, reverb=args.reverb,
        lowpass_hz=args.lowpass,
        stereo_width=args.stereo_width,
    )
    mono = [(l + r) * 0.5 for l, r in zip(buf_l, buf_r)]
    stats = analyze_audio_stats(mono, args.rate)
    use_color = _should_use_color(args.no_color)

    if not args.no_wav:
        n_frames = write_stereo_wav(args.out, buf_l, buf_r, args.rate)
        size_kb = os.path.getsize(args.out) / 1024.0
        print(
            f"Wrote {args.out} ({size_kb:.1f} KiB, {n_frames / args.rate:.2f}s, "
            f"{args.rate}Hz stereo 16-bit, {len(events)} notes)"
        )
    else:
        print(f"Synthesized {stats['duration']:.2f}s ({len(events)} notes, dry run --no-wav)")

    if extra_header:
        print(extra_header)

    top_f = stats["top_freqs"]
    if top_f:
        pitch_str = ", ".join(f"{name} ({hz:.0f}Hz)" for hz, name in top_f[:4])
        print(f"Levels  peak {stats['peak_db']:.1f} dBFS | RMS {stats['rms_db']:.1f} dBFS | dominant: {pitch_str}")

    if args.view in ("pianoroll", "both", "all"):
        print()
        print(render_piano_roll(
            events, width=args.width, height=args.height,
            voice_labels=legend, title=f"{title} — PIANO ROLL",
            use_color=use_color, ascii_only=args.ascii,
        ))
    if args.view in ("waveform", "all"):
        print()
        print(render_waveform(
            mono, args.rate, width=args.width, height=max(4, args.height // 2),
            title=f"{title} — WAVEFORM",
            use_color=use_color, ascii_only=args.ascii,
        ))
    if args.view in ("spectrogram", "both", "all"):
        print()
        print(render_spectrogram(
            mono, args.rate, width=args.width, height=args.height,
            title=f"{title} — SPECTROGRAM",
            use_color=use_color, ascii_only=args.ascii,
        ))
    return 0


def cmd_csv(args: argparse.Namespace) -> int:
    if args.file:
        with open(args.file, "r", encoding="utf-8") as fh:
            lines = fh.readlines()
        src_name = os.path.basename(args.file)
    else:
        if sys.stdin.isatty():
            raise ValueError("No input file given and stdin is a TTY. Pipe CSV data or pass a file.")
        lines = sys.stdin.readlines()
        src_name = "stdin"

    labels, series, vel_pair = parse_numeric_table(
        lines, col_spec=args.col, velocity_col=args.velocity_col, stride=args.stride,
    )
    timbres = [t.strip() for t in args.timbres.split(",") if t.strip()] if args.timbres else None
    vel_series = vel_pair[1] if vel_pair is not None else None
    events, legend = sonify_series(
        labels, series,
        scale=args.scale, root=args.root, octaves=args.octaves,
        duration=args.duration, bpm=args.bpm, mode=args.mode,
        timbres=timbres, normalize_mode=args.normalize,
        max_steps=args.max_steps, velocity_series=vel_series,
    )
    title = args.title or f"CSV [{src_name}]"
    vel_note = f" | dynamics<-{vel_pair[0]}" if vel_pair is not None else ""
    extra = f"Series  {len(series[0])} rows -> voices: {', '.join(legend)}{vel_note}"
    return _emit_audio_and_visuals(events, legend, title, args, extra_header=extra)


def cmd_sort(args: argparse.Namespace) -> int:
    trace = trace_sort(args.algorithm, size=args.size, seed=args.seed, order=args.order)
    events, legend = sonify_sort(
        trace, scale=args.scale, root=args.root, octaves=args.octaves,
        duration=args.duration, timbre=args.timbre,
    )
    title = f"SORT [{trace.algorithm}, n={trace.size}]"
    extra = (
        f"Trace   order={args.order} | comparisons={trace.comparisons} | "
        f"writes={trace.writes} | seed={args.seed}"
    )
    return _emit_audio_and_visuals(events, legend, title, args, extra_header=extra)


def cmd_ca(args: argparse.Namespace) -> int:
    if args.kind == "1d":
        history = run_wolfram_1d(
            rule=args.rule, width=args.cells, steps=args.steps,
            init=args.init, seed=args.seed,
        )
        events, legend = sonify_ca_1d(
            history, scale=args.scale, root=args.root, octaves=args.octaves,
            bpm=args.bpm, trigger=args.trigger, timbre=args.timbre,
        )
        title = f"WOLFRAM RULE {args.rule}"
        extra = f"CA 1D   width={args.cells} | steps={args.steps} | trigger={args.trigger}"
        rc = _emit_audio_and_visuals(events, legend, title, args, extra_header=extra)
        if args.preview:
            print()
            print(render_ca_preview(history, ascii_only=args.ascii))
        return rc
    else:
        frames = run_game_of_life(
            grid_size=args.cells, steps=args.steps,
            pattern=args.pattern, seed=args.seed,
        )
        events, legend = sonify_game_of_life(
            frames, scale=args.scale, root=args.root, octaves=args.octaves,
            bpm=args.bpm, timbre=args.timbre,
        )
        title = f"GAME OF LIFE [{args.pattern}]"
        extra = f"CA 2D   grid={args.cells}x{args.cells} | steps={args.steps} | pattern={args.pattern}"
        return _emit_audio_and_visuals(events, legend, title, args, extra_header=extra)


def cmd_chord(args: argparse.Namespace) -> int:
    events, legend = parse_chord_progression(
        args.progression, bpm=args.bpm, beats_per_chord=args.beats,
        arpeggio=args.arpeggio, timbre=args.timbre,
    )
    title = f"CHORDS [{args.progression}]"
    extra = f"Style   bpm={args.bpm:.0f} | beats/chord={args.beats} | {'arpeggio' if args.arpeggio else 'block'}"
    return _emit_audio_and_visuals(events, legend, title, args, extra_header=extra)


def cmd_demo(args: argparse.Namespace) -> int:
    events, legend, summary = generate_demo(
        preset=args.preset, scale=args.scale, root=args.root,
        octaves=args.octaves, duration=args.duration,
    )
    title = f"DEMO [{args.preset}]"
    return _emit_audio_and_visuals(events, legend, title, args, extra_header=summary)


def cmd_inspect(args: argparse.Namespace) -> int:
    mono, sr, n_ch, sw = read_wav_mono(args.file)
    stats = analyze_audio_stats(mono, sr)
    use_color = _should_use_color(args.no_color)
    ch_label = "stereo" if n_ch == 2 else ("mono" if n_ch == 1 else f"{n_ch}ch")
    print(f"File    {args.file} ({stats['duration']:.2f}s, {sr}Hz, {ch_label}, {sw * 8}-bit PCM)")
    top_f = stats["top_freqs"]
    pitch_str = ", ".join(f"{name} ({hz:.0f}Hz)" for hz, name in top_f) if top_f else "none"
    print(f"Levels  peak {stats['peak_db']:.1f} dBFS | RMS {stats['rms_db']:.1f} dBFS")
    print(f"Peaks   {pitch_str}")
    print(f"Env     [{render_envelope_bar(mono, width=args.width, ascii_only=args.ascii)}]")
    if not args.no_waveform:
        print()
        print(render_waveform(
            mono, sr, width=args.width, height=max(4, args.height // 2),
            title=f"WAVEFORM [{os.path.basename(args.file)}]",
            use_color=use_color, ascii_only=args.ascii,
        ))
    print()
    print(render_spectrogram(
        mono, sr, width=args.width, height=args.height,
        title=f"INSPECT [{os.path.basename(args.file)}]",
        use_color=use_color, ascii_only=args.ascii,
    ))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sonify",
        description="Zero-dependency pure-Python .wav data/algorithm synthesizer & terminal spectrogram.",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    # 1. csv
    p_csv = sub.add_parser("csv", help="Sonify numeric CSV/TSV/whitespace streams (file or stdin)")
    p_csv.add_argument("file", nargs="?", help="Input CSV/text file (omit to read stdin)")
    p_csv.add_argument("--col", help="Comma-separated column names or 0-based indices")
    p_csv.add_argument("--velocity-col", help="Optional column name/index modulating note dynamics")
    p_csv.add_argument("--stride", type=int, default=1, help="Take every Nth input row (default 1)")
    p_csv.add_argument("--timbres", help=f"Comma-separated voice timbres ({', '.join(sorted(TIMBRES))})")
    p_csv.add_argument("--mode", choices=("notes", "drone"), default="notes", help="Synthesis style")
    p_csv.add_argument("--normalize", choices=("per-series", "global"), default="per-series",
                       help="Scale each voice independently or share global min/max")
    p_csv.add_argument("--duration", type=float, default=None, help="Target clip duration in seconds")
    p_csv.add_argument("--bpm", type=float, default=150.0, help="Tempo when --duration is omitted")
    p_csv.add_argument("--max-steps", type=int, default=160, help="Downsample series longer than N rows")
    p_csv.add_argument("--title", help="Custom chart title")
    _add_common_synth_args(p_csv)
    p_csv.set_defaults(func=cmd_csv)

    # 2. sort
    p_sort = sub.add_parser("sort", help="Sonify a classic sorting algorithm")
    p_sort.add_argument(
        "algorithm", nargs="?", default="quicksort",
        choices=("quicksort", "mergesort", "heapsort", "shell", "insertion", "selection", "bubble", "cocktail"),
        help="Sorting algorithm to sonify (default: quicksort)",
    )
    p_sort.add_argument("--size", type=int, default=28, help="Array length (4..128)")
    p_sort.add_argument("--order", choices=("random", "reversed", "nearly-sorted", "few-unique"),
                        default="random", help="Initial array distribution")
    p_sort.add_argument("--seed", type=int, default=42, help="Random seed")
    p_sort.add_argument("--duration", type=float, default=7.0, help="Target duration in seconds")
    p_sort.add_argument("--timbre", default="pluck", choices=tuple(sorted(TIMBRES)), help="Primary swap timbre")
    _add_common_synth_args(p_sort)
    p_sort.set_defaults(func=cmd_sort)

    # 3. ca
    p_ca = sub.add_parser("ca", help="Sonify 1D Wolfram cellular automata or 2D Game of Life")
    p_ca.add_argument("--kind", choices=("1d", "life"), default="1d", help="Automaton type")
    p_ca.add_argument("--rule", type=int, default=110, help="Wolfram rule 0..255 (1d)")
    p_ca.add_argument("--cells", type=int, default=16, help="Width (1d) or grid size NxN (life)")
    p_ca.add_argument("--steps", type=int, default=48, help="Number of generations")
    p_ca.add_argument("--init", choices=("center", "random"), default="center", help="1D initial row")
    p_ca.add_argument("--trigger", choices=("birth", "active", "change"), default="birth",
                      help="1D note trigger rule")
    p_ca.add_argument("--pattern", choices=("random", "glider", "r-pentomino", "acorn"),
                      default="r-pentomino", help="2D Game of Life starting pattern")
    p_ca.add_argument("--seed", type=int, default=42, help="Random seed")
    p_ca.add_argument("--bpm", type=float, default=140.0, help="Tempo in BPM")
    p_ca.add_argument("--timbre", default="pluck", choices=tuple(sorted(TIMBRES)), help="Cell voice timbre")
    p_ca.add_argument("--preview", action="store_true", help="Also print 1D CA spacetime preview")
    _add_common_synth_args(p_ca)
    p_ca.set_defaults(func=cmd_ca)

    # 4. chord
    p_ch = sub.add_parser("chord", help="Synthesize a chord progression or arpeggio sketch")
    p_ch.add_argument("progression", help="Space-separated chords, e.g. 'C3:maj7 A2:min7 F2:maj7 G2:7'")
    p_ch.add_argument("--bpm", type=float, default=110.0, help="Tempo in BPM")
    p_ch.add_argument("--beats", type=float, default=2.0, help="Beats per chord")
    p_ch.add_argument("--arpeggio", action="store_true", help="Arpeggiate chord tones sequentially")
    p_ch.add_argument("--timbre", default="warm", choices=tuple(sorted(TIMBRES)), help="Chord timbre")
    _add_common_synth_args(p_ch)
    p_ch.set_defaults(func=cmd_chord)

    # 5. demo
    p_demo = sub.add_parser("demo", help="Built-in pure-math generative audio showcases")
    p_demo.add_argument(
        "preset", nargs="?", default="pendulum",
        choices=("pendulum", "lorenz", "timbres"),
        help="Generative showcase preset (default: pendulum)",
    )
    p_demo.add_argument("--duration", type=float, default=9.0, help="Target clip duration in seconds")
    _add_common_synth_args(p_demo)
    p_demo.set_defaults(func=cmd_demo)

    # 6. inspect
    p_in = sub.add_parser("inspect", help="Inspect any 8/16-bit PCM .wav file with waveform & spectrogram")
    p_in.add_argument("file", help="Path to .wav file")
    p_in.add_argument("--width", type=int, default=64, help="Chart width in columns")
    p_in.add_argument("--height", type=int, default=12, help="Chart height in rows")
    p_in.add_argument("--no-waveform", action="store_true", help="Hide the Braille waveform oscilloscope")
    p_in.add_argument("--no-color", action="store_true", help="Disable ANSI color escapes")
    p_in.add_argument("--ascii", action="store_true", help="Use pure ASCII borders and shading")
    p_in.set_defaults(func=cmd_inspect)

    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, OSError, wave.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
