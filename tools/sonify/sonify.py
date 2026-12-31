#!/usr/bin/env python3
"""sonify — Zero-dependency pure-Python .wav & MIDI synthesizer, FFT spectrogram & FM1 bridge.

Turns Standard MIDI Files (.mid), numeric CSV/stdin streams (like terrarium
ecosystem waves or sensor logs), sorting algorithms, cellular automata, and
chord progressions into listenable stereo polyphonic .wav audio (or live PCM
streams) — paired with a pure-Python Radix-2 FFT terminal spectrogram, Braille
waveform oscilloscope, piano-roll score viewer, and standalone FM1 WebAudio synth.

Zero external dependencies: pure Python 3 standard library only.
"""

from __future__ import annotations

import argparse
import array
import cmath
import csv
import io
import json
import math
import os
import random
import struct
import sys
import wave
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

__version__ = "2.0.0"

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


def encode_stereo_pcm16(buf_l: Sequence[float], buf_r: Sequence[float]) -> Tuple[bytes, int]:
    """Encode stereo float buffers [-1, 1] to interleaved 16-bit signed LE PCM bytes."""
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
    return pcm.tobytes(), n


def write_stereo_wav(
    path: str, buf_l: Sequence[float], buf_r: Sequence[float], sample_rate: int
) -> int:
    """Write 16-bit signed PCM stereo .wav file; returns number of frames written."""
    raw, n = encode_stereo_pcm16(buf_l, buf_r)
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.exists(parent):
        os.makedirs(parent, exist_ok=True)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(raw)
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
# 9B. MODE G: PURE-PYTHON STANDARD MIDI FILE (SMF TYPE 0/1) PARSER & WRITER
# =============================================================================

TIMBRE_TO_GM_PROGRAM: Dict[str, int] = {
    "rhodes": 4,     # Electric Piano 1
    "marimba": 12,   # Marimba
    "bell": 14,      # Tubular Bells
    "chime": 9,      # Glockenspiel
    "organ": 16,     # Drawbar Organ
    "pluck": 24,     # Acoustic Guitar (nylon)
    "bass": 32,      # Acoustic Bass
    "warm": 48,      # String Ensemble 1
    "synth": 81,     # Lead 2 (sawtooth)
    "triangle": 73,  # Flute
    "sine": 88,      # Pad 1 (new age)
}

# General MIDI Channel 10 (0-indexed ch=9) percussion -> (timbre, pitch_midi, dur_s, vel_scale)
_GM_DRUM_MAP: Dict[int, Tuple[str, float, float, float]] = {
    35: ("bass", 30.0, 0.11, 0.95),     # Acoustic Bass Drum
    36: ("bass", 32.0, 0.10, 1.00),     # Bass Drum 1
    37: ("marimba", 76.0, 0.04, 0.70),  # Side Stick
    38: ("pluck", 52.0, 0.07, 0.85),    # Acoustic Snare
    39: ("chime", 72.0, 0.05, 0.72),    # Hand Clap
    40: ("pluck", 55.0, 0.07, 0.85),    # Electric Snare
    41: ("bass", 38.0, 0.12, 0.80),     # Low Floor Tom
    42: ("chime", 96.0, 0.025, 0.45),   # Closed Hi-Hat
    43: ("bass", 41.0, 0.11, 0.80),     # High Floor Tom
    44: ("chime", 92.0, 0.035, 0.45),   # Pedal Hi-Hat
    45: ("marimba", 45.0, 0.10, 0.80),  # Low Tom
    46: ("chime", 94.0, 0.11, 0.50),    # Open Hi-Hat
    47: ("marimba", 49.0, 0.09, 0.78),  # Low-Mid Tom
    48: ("marimba", 53.0, 0.09, 0.78),  # Hi-Mid Tom
    49: ("bell", 86.0, 0.24, 0.55),     # Crash Cymbal 1
    50: ("marimba", 57.0, 0.08, 0.78),  # High Tom
    51: ("bell", 90.0, 0.16, 0.48),     # Ride Cymbal 1
    53: ("bell", 84.0, 0.14, 0.55),     # Ride Bell
    56: ("bell", 79.0, 0.07, 0.65),     # Cowbell
}


def gm_program_to_timbre(program: int) -> str:
    """Map a General MIDI 1 program number (0..127) to the closest sonify timbre."""
    p = max(0, min(127, int(program)))
    if p in (4, 5):
        return "rhodes"
    if p <= 7:
        return "rhodes"
    if p in (9, 10, 14):
        return "bell"
    if p <= 15:
        return "marimba"
    if p <= 23:
        return "organ"
    if p <= 31:
        return "pluck"
    if p <= 39:
        return "bass"
    if p <= 55:
        return "warm"
    if p <= 71:
        return "synth"
    if p <= 79:
        return "triangle"
    if p <= 87:
        return "synth"
    if p <= 95:
        return "warm"
    if p <= 103:
        return "chime"
    if p <= 111:
        return "pluck"
    return "marimba"


@dataclass
class MidiSong:
    """Parsed Standard MIDI File ready for synthesis and inspection."""
    smf_format: int
    tpqn: int
    track_count: int
    track_names: List[str]
    tempo_bpm_initial: float
    tempo_changes: int
    duration_s: float
    events: List[NoteEvent]
    channel_timbres: Dict[int, str]
    channel_note_counts: Dict[int, int]


def _read_vlq(data: bytes, pos: int, end: int) -> Tuple[int, int]:
    """Decode a MIDI Variable-Length Quantity (1..4 bytes)."""
    val = 0
    for _ in range(4):
        if pos >= end:
            raise ValueError("Truncated MIDI variable-length quantity")
        b = data[pos]
        pos += 1
        val = (val << 7) | (b & 0x7F)
        if not (b & 0x80):
            return val, pos
    raise ValueError("Malformed MIDI variable-length quantity (>4 bytes)")


def _encode_vlq(value: int) -> bytes:
    """Encode a non-negative integer as a MIDI Variable-Length Quantity."""
    if value < 0:
        raise ValueError(f"VLQ value must be non-negative (got {value})")
    buf = [value & 0x7F]
    value >>= 7
    while value:
        buf.append((value & 0x7F) | 0x80)
        value >>= 7
    buf.reverse()
    return bytes(buf)


def parse_channel_timbre_spec(spec: Optional[str]) -> Dict[int, str]:
    """Parse '0:rhodes,1:bass,9:marimba' overrides into {channel_0_15: timbre}."""
    mapping: Dict[int, str] = {}
    if not spec:
        return mapping
    for item in spec.split(","):
        part = item.strip()
        if not part:
            continue
        if ":" not in part:
            raise ValueError(
                f"Invalid --channel-timbres entry {part!r}; expected 'ch:timbre' (e.g. '0:rhodes,1:bass')"
            )
        ch_s, t_name = part.split(":", 1)
        try:
            ch = int(ch_s.strip())
        except ValueError as exc:
            raise ValueError(f"Invalid MIDI channel number {ch_s!r}") from exc
        if not 0 <= ch <= 15:
            raise ValueError(f"MIDI channel must be in 0..15 (got {ch})")
        t_clean = t_name.strip()
        if t_clean not in TIMBRES:
            raise ValueError(
                f"Unknown timbre {t_clean!r} in --channel-timbres. Choose from: {', '.join(sorted(TIMBRES))}"
            )
        mapping[ch] = t_clean
    return mapping


def parse_midi_bytes(
    data: bytes,
    timbre_override: Optional[str] = None,
    channel_timbres: Optional[Dict[int, str]] = None,
    tempo_scale: float = 1.0,
    transpose: int = 0,
    channels_filter: Optional[Sequence[int]] = None,
    max_duration: Optional[float] = None,
) -> MidiSong:
    """Parse a Standard MIDI File (SMF Type 0/1) from raw bytes into NoteEvents."""
    if len(data) < 14 or data[0:4] != b"MThd":
        raise ValueError("Not a Standard MIDI File (missing MThd header)")
    if tempo_scale <= 0.0:
        raise ValueError(f"tempo_scale must be positive (got {tempo_scale})")
    if timbre_override is not None and timbre_override not in TIMBRES:
        raise ValueError(
            f"Unknown timbre {timbre_override!r}. Choose from: {', '.join(sorted(TIMBRES))}"
        )

    hdr_len = struct.unpack(">I", data[4:8])[0]
    if hdr_len < 6 or 8 + hdr_len > len(data):
        raise ValueError(f"Invalid MIDI header length: {hdr_len}")
    smf_format, n_tracks, division = struct.unpack(">HHH", data[8:14])
    if smf_format not in (0, 1, 2):
        raise ValueError(f"Unsupported MIDI format: {smf_format}")

    # Division: positive = ticks per quarter note; negative (MSB=1) = SMPTE
    smpte_tps: Optional[float] = None
    if division & 0x8000:
        fps_raw = -(struct.unpack(">b", bytes([division >> 8]))[0])
        fps = 29.97 if fps_raw == 29 else float(fps_raw)
        sub_ticks = division & 0xFF
        smpte_tps = max(1.0, fps * max(1, sub_ticks))
        tpqn = 480
    else:
        if division == 0:
            raise ValueError("MIDI header has zero ticks-per-quarter-note")
        tpqn = division

    pos = 8 + hdr_len
    tempo_events: List[Tuple[int, int, int]] = []  # (tick, order, us_per_qn)
    raw_ch_events: List[Tuple[int, int, int, str, Tuple[int, ...]]] = []
    track_names: List[str] = []
    parsed_tracks = 0
    seq_order = 0

    while pos + 8 <= len(data):
        chunk_id = data[pos:pos + 4]
        chunk_len = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        pos += 8
        chunk_end = min(len(data), pos + chunk_len)
        if chunk_id != b"MTrk":
            pos = chunk_end
            continue

        parsed_tracks += 1
        abs_tick = 0
        running_status = 0
        trk_name = ""

        while pos < chunk_end:
            delta, pos = _read_vlq(data, pos, chunk_end)
            abs_tick += delta
            if pos >= chunk_end:
                break

            byte = data[pos]
            if byte == 0xFF:
                # Meta-event clears running status per SMF spec
                running_status = 0
                pos += 1
                if pos >= chunk_end:
                    break
                meta_type = data[pos]
                pos += 1
                meta_len, pos = _read_vlq(data, pos, chunk_end)
                payload = data[pos:min(chunk_end, pos + meta_len)]
                pos = min(chunk_end, pos + meta_len)
                if meta_type == 0x51 and len(payload) == 3:
                    us_per_qn = (payload[0] << 16) | (payload[1] << 8) | payload[2]
                    if us_per_qn > 0:
                        seq_order += 1
                        tempo_events.append((abs_tick, seq_order, us_per_qn))
                elif meta_type == 0x03 and not trk_name:
                    trk_name = payload.decode("utf-8", errors="replace").strip()
                elif meta_type == 0x2F:
                    break
                continue

            if byte in (0xF0, 0xF7):
                running_status = 0
                pos += 1
                syx_len, pos = _read_vlq(data, pos, chunk_end)
                pos = min(chunk_end, pos + syx_len)
                continue

            if byte & 0x80:
                status = byte
                running_status = status
                pos += 1
            else:
                if running_status < 0x80:
                    raise ValueError(f"MIDI data byte 0x{byte:02X} without running status")
                status = running_status

            msg_type = status & 0xF0
            ch = status & 0x0F

            if msg_type in (0xC0, 0xD0):
                if pos >= chunk_end:
                    break
                d1 = data[pos] & 0x7F
                pos += 1
                if msg_type == 0xC0:
                    seq_order += 1
                    raw_ch_events.append((abs_tick, seq_order, ch, "prog", (d1,)))
            elif msg_type in (0x80, 0x90, 0xA0, 0xB0, 0xE0):
                if pos + 1 >= chunk_end:
                    break
                d1 = data[pos] & 0x7F
                d2 = data[pos + 1] & 0x7F
                pos += 2
                if msg_type == 0x90:
                    seq_order += 1
                    kind = "on" if d2 > 0 else "off"
                    raw_ch_events.append((abs_tick, seq_order, ch, kind, (d1, d2)))
                elif msg_type == 0x80:
                    seq_order += 1
                    raw_ch_events.append((abs_tick, seq_order, ch, "off", (d1, d2)))
                elif msg_type == 0xB0 and d1 in (7, 10, 64, 120, 123):
                    seq_order += 1
                    raw_ch_events.append((abs_tick, seq_order, ch, "cc", (d1, d2)))
                elif msg_type == 0xE0:
                    seq_order += 1
                    bend_val = ((d2 << 7) | d1) - 8192
                    raw_ch_events.append((abs_tick, seq_order, ch, "bend", (bend_val,)))
            else:
                # System common/realtime byte
                running_status = 0

        if trk_name:
            track_names.append(trk_name)
        pos = chunk_end

    if parsed_tracks == 0:
        raise ValueError("MIDI file contains no MTrk track chunks")

    # Build global piecewise-linear tempo map: list of (start_tick, start_sec, us_per_qn)
    default_us = 500_000  # 120 BPM
    tempo_events.sort(key=lambda t: (t[0], t[1]))
    # Deduplicate same-tick tempo events keeping the last one
    dedup_tempo: List[Tuple[int, int]] = []
    for tick, _, us_val in tempo_events:
        if dedup_tempo and dedup_tempo[-1][0] == tick:
            dedup_tempo[-1] = (tick, us_val)
        else:
            dedup_tempo.append((tick, us_val))

    if not dedup_tempo or dedup_tempo[0][0] > 0:
        dedup_tempo.insert(0, (0, default_us))

    tempo_segments: List[Tuple[int, float, int]] = []
    acc_sec = 0.0
    prev_tick, prev_us = dedup_tempo[0]
    tempo_segments.append((prev_tick, 0.0, prev_us))
    for tick, us_val in dedup_tempo[1:]:
        dt_ticks = tick - prev_tick
        acc_sec += (dt_ticks * prev_us) / (tpqn * 1_000_000.0)
        tempo_segments.append((tick, acc_sec, us_val))
        prev_tick, prev_us = tick, us_val

    def ticks_to_sec(tick: int) -> float:
        if smpte_tps is not None:
            return (tick / smpte_tps) / tempo_scale
        # Binary search tempo_segments for largest start_tick <= tick
        lo, hi = 0, len(tempo_segments) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if tempo_segments[mid][0] <= tick:
                lo = mid
            else:
                hi = mid - 1
        seg_tick, seg_sec, seg_us = tempo_segments[lo]
        sec = seg_sec + ((tick - seg_tick) * seg_us) / (tpqn * 1_000_000.0)
        return sec / tempo_scale

    # Sort all channel events globally by time & sequence order
    raw_ch_events.sort(key=lambda e: (e[0], e[1]))
    allowed_channels = set(channels_filter) if channels_filter is not None else None
    ch_override = dict(channel_timbres or {})

    # Per-channel playback state
    ch_program = [0] * 16
    ch_vol = [0.85] * 16
    ch_pan = [0.0] * 16
    ch_sustain = [False] * 16
    ch_bend_semis = [0.0] * 16  # standard +/- 2 semitones

    # active_notes[(ch, key)] -> list of dicts
    active_notes: Dict[Tuple[int, int], List[Dict[str, object]]] = {}
    sustained_notes: Dict[int, List[Dict[str, object]]] = {c: [] for c in range(16)}
    completed: List[Dict[str, object]] = []

    def _resolve_timbre(ch: int) -> str:
        if ch in ch_override:
            return ch_override[ch]
        if timbre_override is not None and ch != 9:
            return timbre_override
        if ch == 9:
            return "marimba"
        return gm_program_to_timbre(ch_program[ch])

    def _finalize_note(nd: Dict[str, object], end_tick: int) -> None:
        t0 = ticks_to_sec(int(nd["start_tick"]))
        t1 = ticks_to_sec(end_tick)
        dur = max(0.03, min(12.0, t1 - t0))
        nd["start_s"] = t0
        nd["dur_s"] = dur
        completed.append(nd)

    last_tick = 0
    for tick, _, ch, kind, payload in raw_ch_events:
        if tick > last_tick:
            last_tick = tick
        if kind == "prog":
            ch_program[ch] = payload[0]
        elif kind == "cc":
            cc_num, cc_val = payload
            if cc_num == 7:
                ch_vol[ch] = max(0.05, cc_val / 127.0)
            elif cc_num == 10:
                ch_pan[ch] = (cc_val - 64.0) / 63.0
            elif cc_num == 64:
                is_down = cc_val >= 64
                if ch_sustain[ch] and not is_down:
                    for nd in sustained_notes[ch]:
                        _finalize_note(nd, tick)
                    sustained_notes[ch].clear()
                ch_sustain[ch] = is_down
            elif cc_num in (120, 123):
                # All Sound Off / All Notes Off
                for key_pair in list(active_notes.keys()):
                    if key_pair[0] == ch:
                        for nd in active_notes.pop(key_pair):
                            _finalize_note(nd, tick)
                for nd in sustained_notes[ch]:
                    _finalize_note(nd, tick)
                sustained_notes[ch].clear()
        elif kind == "bend":
            semis = (payload[0] / 8192.0) * 2.0
            ch_bend_semis[ch] = semis
            # Track pitch bend glide on currently sounding notes in this channel
            for key_pair, nlist in active_notes.items():
                if key_pair[0] == ch:
                    for nd in nlist:
                        nd["end_bend"] = semis
        elif kind == "on":
            key, vel = payload
            if allowed_channels is not None and ch not in allowed_channels:
                continue
            if ch == 9 and ch not in ch_override:
                # Percussion channel: immediate percussive hit
                drum_t, drum_midi, drum_dur, drum_v = _GM_DRUM_MAP.get(
                    key, ("marimba", float(max(36, min(96, key))), 0.06, 0.65)
                )
                t0 = ticks_to_sec(tick)
                completed.append({
                    "ch": ch,
                    "start_s": t0,
                    "dur_s": drum_dur / tempo_scale,
                    "midi": drum_midi,
                    "end_midi": None,
                    "vel": min(1.0, (vel / 127.0) * ch_vol[ch] * drum_v),
                    "timbre": drum_t,
                    "pan": ch_pan[ch],
                })
                continue

            nd = {
                "ch": ch,
                "start_tick": tick,
                "midi": float(max(12, min(115, key + transpose))) + ch_bend_semis[ch],
                "base_midi": float(max(12, min(115, key + transpose))),
                "end_bend": ch_bend_semis[ch],
                "vel": min(1.0, max(0.08, (vel / 127.0) * ch_vol[ch])),
                "timbre": _resolve_timbre(ch),
                "pan": ch_pan[ch],
            }
            active_notes.setdefault((ch, key), []).append(nd)
        elif kind == "off":
            key = payload[0]
            nlist = active_notes.get((ch, key))
            if nlist:
                nd = nlist.pop(0)
                if not nlist:
                    active_notes.pop((ch, key), None)
                if ch_sustain[ch]:
                    sustained_notes[ch].append(nd)
                else:
                    _finalize_note(nd, tick)

    # Flush any notes still held at end of track
    flush_tick = last_tick + max(1, tpqn // 4)
    for nlist in active_notes.values():
        for nd in nlist:
            _finalize_note(nd, flush_tick)
    for ch_list in sustained_notes.values():
        for nd in ch_list:
            _finalize_note(nd, flush_tick)

    # Assign compact voice indices 0..K-1 to active channels and distribute pan if center-only
    used_channels = sorted({int(nd["ch"]) for nd in completed})
    ch_to_voice = {c: idx for idx, c in enumerate(used_channels)}
    all_center = all(abs(float(nd["pan"])) < 1e-4 for nd in completed)
    n_used = len(used_channels)

    events: List[NoteEvent] = []
    used_ch_timbres: Dict[int, str] = {}
    ch_counts: Dict[int, int] = {}

    completed.sort(key=lambda d: (float(d["start_s"]), int(d["ch"])))
    for nd in completed:
        start_s = float(nd["start_s"])
        dur_s = float(nd["dur_s"])
        if max_duration is not None:
            if start_s >= max_duration:
                continue
            dur_s = min(dur_s, max(0.03, max_duration - start_s))
        ch = int(nd["ch"])
        v_idx = ch_to_voice[ch]
        pan = float(nd["pan"])
        if all_center and n_used > 1:
            pan = -0.55 + 1.10 * (v_idx / float(n_used - 1))
        end_midi: Optional[float] = None
        if "base_midi" in nd:
            target_m = float(nd["base_midi"]) + float(nd["end_bend"])
            if abs(target_m - float(nd["midi"])) > 0.02:
                end_midi = target_m
        t_name = str(nd["timbre"])
        used_ch_timbres.setdefault(ch, t_name)
        ch_counts[ch] = ch_counts.get(ch, 0) + 1
        events.append(NoteEvent(
            start=start_s,
            duration=dur_s,
            midi=float(nd["midi"]),
            velocity=float(nd["vel"]),
            timbre=t_name,
            pan=max(-1.0, min(1.0, pan)),
            voice=v_idx,
            end_midi=end_midi,
        ))

    dur_total = max((ev.start + ev.duration for ev in events), default=0.0)
    init_bpm = (60_000_000.0 / float(dedup_tempo[0][1])) * tempo_scale
    return MidiSong(
        smf_format=smf_format,
        tpqn=tpqn,
        track_count=parsed_tracks,
        track_names=track_names,
        tempo_bpm_initial=init_bpm,
        tempo_changes=max(0, len(dedup_tempo) - 1),
        duration_s=dur_total,
        events=events,
        channel_timbres=used_ch_timbres,
        channel_note_counts=ch_counts,
    )


def parse_midi_file(
    path: str,
    timbre_override: Optional[str] = None,
    channel_timbres: Optional[Dict[int, str]] = None,
    tempo_scale: float = 1.0,
    transpose: int = 0,
    channels_filter: Optional[Sequence[int]] = None,
    max_duration: Optional[float] = None,
) -> MidiSong:
    """Read and parse a .mid file from disk."""
    with open(path, "rb") as fh:
        raw = fh.read()
    return parse_midi_bytes(
        raw,
        timbre_override=timbre_override,
        channel_timbres=channel_timbres,
        tempo_scale=tempo_scale,
        transpose=transpose,
        channels_filter=channels_filter,
        max_duration=max_duration,
    )


def _pack_midi_chunk(chunk_id: bytes, body: bytes) -> bytes:
    return chunk_id + struct.pack(">I", len(body)) + body


def write_midi_bytes(
    events: Sequence[NoteEvent],
    bpm: float = 120.0,
    tpqn: int = 480,
    title: str = "sonify",
) -> bytes:
    """Encode NoteEvents into a Standard MIDI File (Format 1, multi-track) in memory."""
    if bpm <= 0.0:
        raise ValueError(f"MIDI BPM must be positive (got {bpm})")
    us_per_qn = max(1, int(round(60_000_000.0 / bpm)))
    sec_to_ticks = (bpm / 60.0) * tpqn

    # Track 0: tempo & metadata
    meta_buf = bytearray()
    name_bytes = title.encode("ascii", errors="replace")[:64]
    meta_buf += b"\x00\xFF\x03" + _encode_vlq(len(name_bytes)) + name_bytes
    meta_buf += b"\x00\xFF\x51\x03" + struct.pack(">I", us_per_qn)[1:4]
    meta_buf += b"\x00\xFF\x58\x04\x04\x02\x18\x08"  # 4/4 time
    meta_buf += b"\x00\xFF\x2F\x00"
    tracks: List[bytes] = [_pack_midi_chunk(b"MTrk", bytes(meta_buf))]

    # Group events by (voice, timbre) onto melodic MIDI channels (skipping ch 9 percussion)
    melodic_channels = [0, 1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15]
    grouped: Dict[Tuple[int, str], List[NoteEvent]] = {}
    for ev in events:
        grouped.setdefault((ev.voice, ev.timbre), []).append(ev)

    for idx, ((voice_id, t_name), ev_list) in enumerate(sorted(grouped.items())):
        ch = melodic_channels[idx % len(melodic_channels)]
        prog = TIMBRE_TO_GM_PROGRAM.get(t_name, 0)
        avg_pan = sum(ev.pan for ev in ev_list) / float(max(1, len(ev_list)))
        pan_cc = max(0, min(127, int(round(64 + avg_pan * 63))))

        trk_events: List[Tuple[int, int, bytes]] = []
        t_label = f"v{voice_id}_{t_name}".encode("ascii", errors="replace")
        trk_events.append((0, 0, b"\xFF\x03" + _encode_vlq(len(t_label)) + t_label))
        trk_events.append((0, 1, bytes([0xC0 | ch, prog & 0x7F])))
        trk_events.append((0, 2, bytes([0xB0 | ch, 10, pan_cc])))

        for ev in ev_list:
            note = max(0, min(127, int(round(ev.midi))))
            vel = max(1, min(127, int(round(ev.velocity * 127.0))))
            t_on = max(0, int(round(ev.start * sec_to_ticks)))
            t_off = max(t_on + 1, int(round((ev.start + ev.duration) * sec_to_ticks)))
            # Note Off sorts before Note On at identical tick so repeated notes re-trigger cleanly
            trk_events.append((t_on, 4, bytes([0x90 | ch, note, vel])))
            trk_events.append((t_off, 3, bytes([0x80 | ch, note, 0])))

        trk_events.sort(key=lambda item: (item[0], item[1]))
        body = bytearray()
        prev_tick = 0
        for tick, _, msg in trk_events:
            body += _encode_vlq(max(0, tick - prev_tick))
            body += msg
            prev_tick = tick
        body += b"\x00\xFF\x2F\x00"
        tracks.append(_pack_midi_chunk(b"MTrk", bytes(body)))

    header = _pack_midi_chunk(b"MThd", struct.pack(">HHH", 1, len(tracks), tpqn))
    return header + b"".join(tracks)


def write_midi_file(
    path: str,
    events: Sequence[NoteEvent],
    bpm: float = 120.0,
    tpqn: int = 480,
    title: str = "sonify",
) -> int:
    """Write NoteEvents to a Standard MIDI File (.mid); returns bytes written."""
    raw = write_midi_bytes(events, bpm=bpm, tpqn=tpqn, title=title)
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.exists(parent):
        os.makedirs(parent, exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(raw)
    return len(raw)


def build_demo_midi_bytes(preset: str = "bach") -> bytes:
    """Build a multi-track SMF Type-1 .mid in memory for zero-setup MIDI auditioning."""
    tpqn = 480

    def _build_track(name: str, items: Sequence[Tuple[int, bytes]]) -> bytes:
        ordered = sorted(items, key=lambda x: x[0])
        body = bytearray()
        nb = name.encode("ascii", errors="replace")
        body += b"\x00\xFF\x03" + _encode_vlq(len(nb)) + nb
        prev = 0
        for tick, msg in ordered:
            body += _encode_vlq(max(0, tick - prev))
            body += msg
            prev = tick
        body += b"\x00\xFF\x2F\x00"
        return _pack_midi_chunk(b"MTrk", bytes(body))

    if preset == "bach":
        # Two-voice C-major Baroque arpeggio study with a gentle final ritardando
        tempo_items: List[Tuple[int, bytes]] = [
            (0, b"\xFF\x51\x03" + struct.pack(">I", 545_455)[1:4]),          # 110 BPM
            (tpqn * 12, b"\xFF\x51\x03" + struct.pack(">I", 650_000)[1:4]),  # ~92 BPM rit.
        ]
        chords = [
            (48, 52, 55, 60, 64),  # C
            (48, 50, 57, 62, 65),  # Dm7/C
            (47, 50, 55, 62, 65),  # G7/B
            (48, 52, 55, 60, 64),  # C
        ]
        rh: List[Tuple[int, bytes]] = [(0, bytes([0xC0, 4])), (0, bytes([0xB0, 10, 82]))]
        lh: List[Tuple[int, bytes]] = [(0, bytes([0xC1, 24])), (0, bytes([0xB1, 10, 46]))]
        for bar, (b0, b1, m0, m1, m2) in enumerate(chords):
            base_t = bar * tpqn * 4
            # Sustained bass counterpoint on ch1
            lh.append((base_t, bytes([0x91, b0, 86])))
            lh.append((base_t + tpqn * 4 - 20, bytes([0x81, b0, 0])))
            lh.append((base_t + tpqn // 4, bytes([0x91, b1, 76])))
            lh.append((base_t + tpqn * 4 - 20, bytes([0x81, b1, 0])))
            # Flowing 16th-note arpeggios on ch0 (Rhodes)
            pattern = (m0, m1, m2, m1, m2, m1, m0, m1, m0, m1, m2, m1, m2, m1, m0, m1)
            step = tpqn // 4
            for i, note in enumerate(pattern):
                t = base_t + i * step
                vel = 92 if i % 4 == 0 else 72
                rh.append((t, bytes([0x90, note, vel])))
                rh.append((t + step - 15, bytes([0x80, note, 0])))
        # Final tonic chord
        end_t = len(chords) * tpqn * 4
        for n in (48, 60, 64, 67):
            rh.append((end_t, bytes([0x90, n, 88])))
            rh.append((end_t + tpqn * 2, bytes([0x80, n, 0])))
        tracks = [
            _build_track("TempoMap", tempo_items),
            _build_track("RhodesArp", rh),
            _build_track("PluckBass", lh),
        ]
        return _pack_midi_chunk(b"MThd", struct.pack(">HHH", 1, len(tracks), tpqn)) + b"".join(tracks)

    if preset == "lofi":
        # Warm Rhodes jazz-hop progression + bass + subtle ch10 kick/snare/hat groove
        tempo_items = [(0, b"\xFF\x51\x03" + struct.pack(">I", 731_707)[1:4])]  # 82 BPM
        keys: List[Tuple[int, bytes]] = [(0, bytes([0xC0, 4])), (0, bytes([0xB0, 10, 74]))]
        bass: List[Tuple[int, bytes]] = [(0, bytes([0xC1, 32])), (0, bytes([0xB1, 10, 56]))]
        drums: List[Tuple[int, bytes]] = [(0, bytes([0xB9, 10, 64]))]
        prog = [
            (53, (60, 64, 67, 71)),  # Fmaj9
            (52, (59, 62, 67, 71)),  # Em7
            (50, (57, 60, 64, 69)),  # Dm9
            (48, (55, 59, 62, 67)),  # Cmaj9
        ]
        for bar, (root, notes) in enumerate(prog):
            bt = bar * tpqn * 4
            # Sustain pedal down for warm Rhodes wash
            keys.append((bt, bytes([0xB0, 64, 127])))
            for idx, n in enumerate(notes):
                t = bt + idx * 35  # gentle strum
                keys.append((t, bytes([0x90, n, 78 + idx * 3])))
                keys.append((bt + tpqn * 3, bytes([0x80, n, 0])))
            keys.append((bt + tpqn * 4 - 30, bytes([0xB0, 64, 0])))
            # Syncopated bass
            for off, n, dur in ((0, root, tpqn * 2), (tpqn * 2 + tpqn // 2, root + 7, tpqn)):
                bass.append((bt + off, bytes([0x91, n, 92])))
                bass.append((bt + off + dur, bytes([0x81, n, 0])))
            # Soft boom-bap groove on ch10 (ch=9)
            for beat in range(4):
                t_b = bt + beat * tpqn
                drums.append((t_b, bytes([0x99, 42, 62])))                  # closed hat
                drums.append((t_b + tpqn // 2, bytes([0x99, 42, 48])))      # offbeat hat
                if beat in (0, 2):
                    drums.append((t_b, bytes([0x99, 36, 98])))              # kick
                if beat in (1, 3):
                    drums.append((t_b, bytes([0x99, 38, 84])))              # snare
        tracks = [
            _build_track("TempoMap", tempo_items),
            _build_track("RhodesChords", keys),
            _build_track("UprightBass", bass),
            _build_track("LoFiDrums", drums),
        ]
        return _pack_midi_chunk(b"MThd", struct.pack(">HHH", 1, len(tracks), tpqn)) + b"".join(tracks)

    if preset == "fm_etude":
        # Polyrhythmic Marimba + expressive Pitch-Bent FM Synth Lead + Bass
        tempo_items = [(0, b"\xFF\x51\x03" + struct.pack(">I", 480_000)[1:4])]  # 125 BPM
        marimba: List[Tuple[int, bytes]] = [(0, bytes([0xC0, 12])), (0, bytes([0xB0, 10, 32]))]
        lead: List[Tuple[int, bytes]] = [(0, bytes([0xC2, 81])), (0, bytes([0xB2, 10, 96]))]
        bass: List[Tuple[int, bytes]] = [(0, bytes([0xC1, 32])), (0, bytes([0xB1, 10, 64]))]
        scale = (62, 64, 65, 69, 71, 74, 76, 81)  # D Dorian
        step = tpqn // 2
        for i in range(24):
            t = i * step
            note = scale[(i * 3) % len(scale)]
            marimba.append((t, bytes([0x90, note, 88 if i % 3 == 0 else 68])))
            marimba.append((t + step - 20, bytes([0x80, note, 0])))
        # Expressive pitch-bent FM synth melody
        melody = [(0, 74, tpqn * 3, True), (tpqn * 3, 76, tpqn * 2, False),
                  (tpqn * 5, 72, tpqn * 3, True), (tpqn * 8, 69, tpqn * 4, False)]
        for t, note, dur, do_bend in melody:
            lead.append((t, bytes([0xE2, 0x00, 0x40])))  # center pitch bend
            lead.append((t, bytes([0x92, note, 86])))
            if do_bend:
                # Bend up +1 semitone mid-note
                lead.append((t + dur // 2, bytes([0xE2, 0x00, 0x60])))
            lead.append((t + dur - 20, bytes([0x82, note, 0])))
            lead.append((t + dur, bytes([0xE2, 0x00, 0x40])))
        for i, bn in enumerate((38, 45, 43, 38)):
            t = i * tpqn * 3
            bass.append((t, bytes([0x91, bn, 96])))
            bass.append((t + tpqn * 3 - 30, bytes([0x81, bn, 0])))
        tracks = [
            _build_track("TempoMap", tempo_items),
            _build_track("MarimbaOstinato", marimba),
            _build_track("FMLead", lead),
            _build_track("SubBass", bass),
        ]
        return _pack_midi_chunk(b"MThd", struct.pack(">HHH", 1, len(tracks), tpqn)) + b"".join(tracks)

    raise ValueError(f"Unknown MIDI demo preset {preset!r}. Choose from: bach, lofi, fm_etude")


# =============================================================================
# 9C. MODE H: FM1 LIVE WEBAUDIO SYNTH & C99 FIRMWARE DSP SPEC
# =============================================================================

def render_fm1_c_spec() -> str:
    """Return a clean C99 DSP specification & patch table for porting sonify to FM1/iOS."""
    lines = [
        "/* ==========================================================================",
        " * FM1 2-Operator Chowning FM Voice Specification (generated by sonify v2.0)",
        " * Exact DSP parity with sonify.py StereoSynth for iOS AudioUnit / firmware.",
        " *",
        " * Per-sample phase-modulation equation (sample rate Fs):",
        " *   phi_c += f0 / Fs;                       // carrier phase in [0, 1)",
        " *   phi_m += (f0 * fm_ratio) / Fs;          // modulator phase in [0, 1)",
        " *   I     *= expf(-1.0f / (fm_decay * Fs)); // exponential index decay",
        " *   out    = env_adsr * carrier_tbl(phi_c + (I / (2*PI)) * sinf(2*PI*phi_m));",
        " *",
        " * Master Bus:",
        " *   - Equal-power pan:  gainL = cos((pan+1)*PI/4), gainR = sin((pan+1)*PI/4)",
        " *   - Stereo ping-pong: dL->R = 71 ms, dR->L = 113 ms (prime-spaced taps)",
        " *   - 1-pole RC warmth: y[n] += alpha * (x[n] - y[n]), alpha = dt / (RC + dt)",
        " * ========================================================================== */",
        "",
        "typedef struct {",
        "    const char *name;",
        "    float attack_s, decay_s, sustain, release_s;",
        "    float fm_ratio, fm_index_rad, fm_decay_s;",
        "    float inharm_ratio, inharm_amp;",
        "} FM1_Patch;",
        "",
        f"static const FM1_Patch FM1_PATCHES[{len(TIMBRES)}] = {{",
    ]
    for name in ("rhodes", "marimba", "synth", "pluck", "bell", "chime", "warm", "organ", "bass", "triangle", "sine"):
        sp = TIMBRES[name]
        quoted = f'"{sp.name}",'
        lines.append(
            f"    {{ {quoted:<11s} {sp.attack:.3f}f, {sp.decay:.3f}f, {sp.sustain:.2f}f, {sp.release:.3f}f, "
            f"{sp.fm_ratio:.2f}f, {sp.fm_index:.2f}f, {sp.fm_decay:.3f}f, "
            f"{sp.inharmonic_ratio:.3f}f, {sp.inharmonic_amp:.2f}f }},"
        )
    lines.append("};")
    return "\n".join(lines)


def generate_fm1_html() -> str:
    """Generate a self-contained offline WebAudio FM1 live synth (iPad + MIDI + pedal-board ready)."""
    presets_payload: Dict[str, Dict[str, object]] = {}
    for name, sp in TIMBRES.items():
        presets_payload[name] = {
            "name": sp.name,
            "harmonics": [[h, a] for h, a in sp.harmonics],
            "attack": sp.attack,
            "decay": sp.decay,
            "sustain": sp.sustain,
            "release": sp.release,
            "fmRatio": sp.fm_ratio,
            "fmIndex": sp.fm_index,
            "fmDecay": sp.fm_decay,
            "inharmRatio": sp.inharmonic_ratio,
            "inharmAmp": sp.inharmonic_amp,
        }
    presets_json = json.dumps(presets_payload, indent=2)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
<title>FM1 Live — sonify v2.0 WebAudio Synth</title>
<style>
  :root {{
    --bg: #121417; --panel: #1b1f25; --border: #2c333d;
    --ink: #e8edf2; --muted: #8b95a5; --amber: #f5a623; --cyan: #4cd4c0;
    --white-key: #eceae4; --black-key: #1b1e23;
  }}
  * {{ box-sizing: border-box; -webkit-tap-highlight-color: transparent; }}
  body {{
    margin: 0; padding: 14px; background: var(--bg); color: var(--ink);
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    user-select: none; -webkit-user-select: none;
  }}
  .wrap {{ max-width: 980px; margin: 0 auto; display: flex; flex-direction: column; gap: 12px; }}
  header {{
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 10px; background: var(--panel); border: 1px solid var(--border);
    border-radius: 10px; padding: 12px 16px;
  }}
  .brand {{ display: flex; align-items: center; gap: 10px; }}
  .led {{ width: 10px; height: 10px; border-radius: 50%; background: var(--amber); box-shadow: 0 0 8px var(--amber); }}
  .title {{ font-size: 16px; font-weight: 700; letter-spacing: 0.08em; }}
  .sub {{ font-size: 11px; color: var(--muted); }}
  .status {{ font-size: 11px; color: var(--cyan); }}
  .presets {{ display: flex; flex-wrap: wrap; gap: 6px; }}
  button {{
    background: #242a33; color: var(--ink); border: 1px solid var(--border);
    border-radius: 6px; padding: 7px 11px; font: inherit; font-size: 12px; cursor: pointer;
  }}
  button.active {{ background: var(--amber); color: #121417; border-color: var(--amber); font-weight: 700; }}
  button.toggle-on {{ background: var(--cyan); color: #121417; border-color: var(--cyan); font-weight: 700; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 10px; }}
  .card {{
    background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 12px;
  }}
  .card h3 {{ margin: 0 0 10px; font-size: 11px; color: var(--amber); letter-spacing: 0.12em; text-transform: uppercase; }}
  .ctrl {{ display: flex; flex-direction: column; gap: 3px; margin-bottom: 8px; }}
  .ctrl label {{ display: flex; justify-content: space-between; font-size: 11px; color: var(--muted); }}
  .ctrl label span {{ color: var(--ink); }}
  input[type=range] {{ width: 100%; accent-color: var(--amber); }}
  canvas#scope {{
    width: 100%; height: 92px; background: #0c0e11; border: 1px solid var(--border);
    border-radius: 8px; display: block;
  }}
  .kbd-bar {{
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px;
    margin-bottom: 8px;
  }}
  .keyboard {{
    position: relative; height: 158px; display: flex; touch-action: none;
    border-radius: 8px; overflow: hidden; border: 1px solid var(--border);
  }}
  .wkey {{
    flex: 1; background: var(--white-key); border-right: 1px solid #bbb;
    position: relative; display: flex; align-items: flex-end; justify-content: center;
    padding-bottom: 8px; color: #555; font-size: 11px; cursor: pointer;
  }}
  .wkey.down {{ background: #ffd384; color: #121417; }}
  .bkey {{
    position: absolute; top: 0; width: 4.4%; height: 60%; background: var(--black-key);
    border: 1px solid #090a0c; border-radius: 0 0 5px 5px; z-index: 3;
    color: #888; font-size: 9px; display: flex; align-items: flex-end; justify-content: center;
    padding-bottom: 6px; cursor: pointer;
  }}
  .bkey.down {{ background: var(--amber); color: #121417; }}
  pre#exportBox {{
    display: none; background: #0c0e11; border: 1px solid var(--border); border-radius: 8px;
    padding: 10px; font-size: 11px; overflow-x: auto; color: var(--cyan); margin: 0;
  }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="brand">
      <div class="led" id="led"></div>
      <div>
        <div class="title">FM1 LIVE SYNTH</div>
        <div class="sub">sonify v2.0 &bull; 2-op Chowning FM &bull; iPad + Web MIDI + Pedal-Board Ready</div>
      </div>
    </div>
    <div class="status" id="midiStatus">Audio idle (tap any key) &bull; MIDI: checking...</div>
  </header>

  <div class="card">
    <h3>Presets (sonify.py TimbreSpec parity)</h3>
    <div class="presets" id="presetBar"></div>
  </div>

  <canvas id="scope" width="900" height="140"></canvas>

  <div class="grid">
    <div class="card">
      <h3>2-Op FM Engine</h3>
      <div class="ctrl"><label>FM Ratio <span id="v_fmRatio">1.00</span></label><input id="fmRatio" type="range" min="0" max="8" step="0.25" value="1"></div>
      <div class="ctrl"><label>FM Index (rad) <span id="v_fmIndex">1.85</span></label><input id="fmIndex" type="range" min="0" max="6" step="0.05" value="1.85"></div>
      <div class="ctrl"><label>FM Decay (s) <span id="v_fmDecay">0.18</span></label><input id="fmDecay" type="range" min="0.01" max="2.0" step="0.01" value="0.18"></div>
    </div>
    <div class="card">
      <h3>ADSR Envelope</h3>
      <div class="ctrl"><label>Attack (s) <span id="v_attack">0.004</span></label><input id="attack" type="range" min="0.002" max="0.5" step="0.002" value="0.004"></div>
      <div class="ctrl"><label>Decay (s) <span id="v_decay">0.42</span></label><input id="decay" type="range" min="0.02" max="1.5" step="0.01" value="0.42"></div>
      <div class="ctrl"><label>Sustain <span id="v_sustain">0.30</span></label><input id="sustain" type="range" min="0.01" max="1.0" step="0.01" value="0.30"></div>
      <div class="ctrl"><label>Release (s) <span id="v_release">0.28</span></label><input id="release" type="range" min="0.02" max="2.5" step="0.02" value="0.28"></div>
    </div>
    <div class="card">
      <h3>Warmth &amp; Stereo Space</h3>
      <div class="ctrl"><label>Low-Pass Hz <span id="v_lowpass">4800</span></label><input id="lowpass" type="range" min="300" max="12000" step="50" value="4800"></div>
      <div class="ctrl"><label>Stereo Delay <span id="v_reverb">0.28</span></label><input id="reverb" type="range" min="0" max="0.85" step="0.02" value="0.28"></div>
      <div class="ctrl"><label>Master Gain <span id="v_gain">0.65</span></label><input id="gain" type="range" min="0.05" max="1.0" step="0.01" value="0.65"></div>
    </div>
  </div>

  <div class="card">
    <div class="kbd-bar">
      <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
        <button id="octDown">Oct -</button>
        <span id="octLabel" style="font-size:12px; color:var(--amber);">Base: C3</span>
        <button id="octUp">Oct +</button>
        <button id="holdBtn">Hold / Drone: OFF</button>
        <button id="panicBtn">Panic (All Off)</button>
      </div>
      <div style="display:flex; gap:6px;">
        <button id="exportBtn">Export C99 / JSON Patch</button>
      </div>
    </div>
    <div class="keyboard" id="keyboard"></div>
    <div class="sub" style="margin-top:8px;">Keys: A W S E D F T G Y H U J K O L P ; &bull; Touch multi-key supported &bull; Plug in USB/BT MIDI anytime.</div>
  </div>

  <pre id="exportBox"></pre>
</div>

<script>
const PRESETS = {presets_json};
const state = {{
  preset: "rhodes", octaveBase: 48, hold: false, sustainPedal: false,
  pitchBendSemis: 0, modWheel: 0,
  fmRatio: 1.0, fmIndex: 1.85, fmDecay: 0.18,
  attack: 0.004, decay: 0.42, sustain: 0.30, release: 0.28,
  lowpass: 4800, reverb: 0.28, gain: 0.65,
  harmonics: [[1, 1.0], [2, 0.18]], inharmRatio: 0, inharmAmp: 0
}};

let ctx = null, masterGain = null, lpFilter = null, delayWet = null, analyser = null;
const activeVoices = new Map();
const sustainedNotes = new Set();

function ensureAudio() {{
  if (ctx) {{ if (ctx.state === "suspended") ctx.resume(); return; }}
  const AC = window.AudioContext || window.webkitAudioContext;
  ctx = new AC();
  lpFilter = ctx.createBiquadFilter();
  lpFilter.type = "lowpass";
  lpFilter.frequency.value = state.lowpass;

  // Prime-spaced 71ms / 113ms stereo ping-pong delay matching sonify.py
  const dL = ctx.createDelay(0.5); dL.delayTime.value = 0.071;
  const dR = ctx.createDelay(0.5); dR.delayTime.value = 0.113;
  const fbL = ctx.createGain(); fbL.gain.value = 0.26;
  const fbR = ctx.createGain(); fbR.gain.value = 0.26;
  delayWet = ctx.createGain(); delayWet.gain.value = state.reverb * 0.45;
  const merger = ctx.createChannelMerger(2);

  lpFilter.connect(dL);
  dL.connect(fbL); fbL.connect(dR);
  dR.connect(fbR); fbR.connect(dL);
  dL.connect(merger, 0, 0);
  dR.connect(merger, 0, 1);
  merger.connect(delayWet);

  const comp = ctx.createDynamicsCompressor();
  masterGain = ctx.createGain();
  masterGain.gain.value = state.gain;
  analyser = ctx.createAnalyser();
  analyser.fftSize = 1024;

  lpFilter.connect(comp);
  delayWet.connect(comp);
  comp.connect(masterGain);
  masterGain.connect(analyser);
  analyser.connect(ctx.destination);

  updateStatus();
  drawScope();
}}

function midiToFreq(m) {{ return 440.0 * Math.pow(2.0, (m - 69.0) / 12.0); }}

function buildPeriodicWave(harmonics) {{
  const maxH = Math.max(1, ...harmonics.map(h => h[0]));
  const real = new Float32Array(maxH + 1);
  const imag = new Float32Array(maxH + 1);
  for (const [h, a] of harmonics) imag[h] = a;
  return ctx.createPeriodicWave(real, imag, {{ disableNormalization: false }});
}}

function noteOn(midi, vel = 0.8) {{
  ensureAudio();
  if (state.hold && activeVoices.has(midi)) {{
    noteOff(midi, true);
    return;
  }}
  if (activeVoices.has(midi)) noteOff(midi, true);

  const now = ctx.currentTime;
  const f0 = midiToFreq(midi + state.pitchBendSemis);
  const env = ctx.createGain();
  const peak = Math.max(0.05, vel) * 0.38;
  env.gain.setValueAtTime(0.0001, now);
  env.gain.linearRampToValueAtTime(peak, now + Math.max(0.002, state.attack));
  env.gain.exponentialRampToValueAtTime(Math.max(0.0005, peak * state.sustain), now + state.attack + Math.max(0.01, state.decay));

  const car = ctx.createOscillator();
  car.setPeriodicWave(buildPeriodicWave(state.harmonics));
  car.frequency.setValueAtTime(f0, now);

  let mod = null, modGain = null;
  const idx = state.fmIndex + state.modWheel * 2.5;
  if (idx > 0.001 && state.fmRatio > 0.001) {{
    mod = ctx.createOscillator();
    mod.type = "sine";
    mod.frequency.setValueAtTime(f0 * state.fmRatio, now);
    modGain = ctx.createGain();
    const devHz = idx * f0 * state.fmRatio;
    modGain.gain.setValueAtTime(Math.max(0.01, devHz), now);
    modGain.gain.exponentialRampToValueAtTime(0.01, now + Math.max(0.02, state.fmDecay * 4.5));
    mod.connect(modGain);
    modGain.connect(car.frequency);
    mod.start(now);
  }}

  let inh = null;
  if (state.inharmAmp > 0.001 && state.inharmRatio > 0.001) {{
    inh = ctx.createOscillator();
    inh.type = "sine";
    inh.frequency.setValueAtTime(f0 * state.inharmRatio, now);
    const ig = ctx.createGain();
    ig.gain.setValueAtTime(state.inharmAmp * 0.6, now);
    inh.connect(ig);
    ig.connect(env);
    inh.start(now);
  }}

  car.connect(env);
  env.connect(lpFilter);
  car.start(now);

  activeVoices.set(midi, {{ car, mod, inh, env, baseMidi: midi }});
  sustainedNotes.delete(midi);
  highlightKey(midi, true);
}}

function noteOff(midi, force = false) {{
  if (!force && (state.hold || state.sustainPedal)) {{
    if (activeVoices.has(midi)) sustainedNotes.add(midi);
    return;
  }}
  const v = activeVoices.get(midi);
  if (!v || !ctx) return;
  activeVoices.delete(midi);
  sustainedNotes.delete(midi);
  const now = ctx.currentTime;
  const rel = Math.max(0.02, state.release);
  v.env.gain.cancelScheduledValues(now);
  v.env.gain.setValueAtTime(Math.max(0.0001, v.env.gain.value), now);
  v.env.gain.exponentialRampToValueAtTime(0.0001, now + rel);
  const stopAt = now + rel + 0.04;
  try {{ v.car.stop(stopAt); }} catch (_) {{}}
  if (v.mod) try {{ v.mod.stop(stopAt); }} catch (_) {{}}
  if (v.inh) try {{ v.inh.stop(stopAt); }} catch (_) {{}}
  highlightKey(midi, false);
}}

function allNotesOff() {{
  for (const m of Array.from(activeVoices.keys())) noteOff(m, true);
}}

function applyPreset(name) {{
  const p = PRESETS[name];
  if (!p) return;
  state.preset = name;
  state.harmonics = p.harmonics;
  state.inharmRatio = p.inharmRatio;
  state.inharmAmp = p.inharmAmp;
  for (const k of ["fmRatio", "fmIndex", "fmDecay", "attack", "decay", "sustain", "release"]) {{
    state[k] = p[k];
    const el = document.getElementById(k);
    if (el) el.value = p[k];
    const lbl = document.getElementById("v_" + k);
    if (lbl) lbl.textContent = Number(p[k]).toFixed(k === "attack" ? 3 : 2);
  }}
  document.querySelectorAll("#presetBar button").forEach(b => b.classList.toggle("active", b.dataset.preset === name));
}}

// Build preset bar
const pBar = document.getElementById("presetBar");
["rhodes","marimba","synth","pluck","bell","chime","warm","organ","bass","triangle","sine"].forEach(name => {{
  const b = document.createElement("button");
  b.textContent = name;
  b.dataset.preset = name;
  b.onclick = () => applyPreset(name);
  pBar.appendChild(b);
}});
applyPreset("rhodes");

// Wire sliders
["fmRatio","fmIndex","fmDecay","attack","decay","sustain","release","lowpass","reverb","gain"].forEach(k => {{
  const el = document.getElementById(k);
  el.oninput = () => {{
    state[k] = parseFloat(el.value);
    const lbl = document.getElementById("v_" + k);
    lbl.textContent = k === "lowpass" ? Math.round(state[k]) : state[k].toFixed(k === "attack" ? 3 : 2);
    if (ctx) {{
      if (k === "lowpass") lpFilter.frequency.setTargetAtTime(state.lowpass, ctx.currentTime, 0.02);
      if (k === "reverb") delayWet.gain.setTargetAtTime(state.reverb * 0.45, ctx.currentTime, 0.02);
      if (k === "gain") masterGain.gain.setTargetAtTime(state.gain, ctx.currentTime, 0.02);
    }}
  }};
}});

// Build 2-octave keyboard (C..C+24)
const WHITE_OFFS = [0,2,4,5,7,9,11,12,14,16,17,19,21,23,24];
const BLACK_DEFS = [[1,0],[3,1],[6,3],[8,4],[10,5],[13,7],[15,8],[18,10],[20,11],[22,12]];
const NAMES = ["C","C#","D","D#","E","F","F#","G","G#","A","A#","B"];
const kbd = document.getElementById("keyboard");
const keyEls = new Map();

function renderKeyboard() {{
  kbd.innerHTML = "";
  keyEls.clear();
  const base = state.octaveBase;
  document.getElementById("octLabel").textContent = "Base: " + NAMES[base % 12] + (Math.floor(base / 12) - 1);
  WHITE_OFFS.forEach(off => {{
    const m = base + off;
    const d = document.createElement("div");
    d.className = "wkey";
    d.textContent = NAMES[m % 12] + (m % 12 === 0 ? (Math.floor(m / 12) - 1) : "");
    bindKeyPointer(d, m);
    kbd.appendChild(d);
    keyEls.set(m, d);
  }});
  BLACK_DEFS.forEach(([off, wIdx]) => {{
    const m = base + off;
    const d = document.createElement("div");
    d.className = "bkey";
    d.style.left = (((wIdx + 1) / WHITE_OFFS.length) * 100 - 2.2) + "%";
    d.textContent = NAMES[m % 12];
    bindKeyPointer(d, m);
    kbd.appendChild(d);
    keyEls.set(m, d);
  }});
}}

function bindKeyPointer(el, midi) {{
  el.addEventListener("pointerdown", e => {{ e.preventDefault(); el.setPointerCapture(e.pointerId); noteOn(midi, 0.85); }});
  el.addEventListener("pointerup", e => {{ e.preventDefault(); noteOff(midi); }});
  el.addEventListener("pointercancel", () => noteOff(midi));
}}
function highlightKey(midi, on) {{
  const el = keyEls.get(midi);
  if (el) el.classList.toggle("down", on);
}}
renderKeyboard();

document.getElementById("octDown").onclick = () => {{ allNotesOff(); state.octaveBase = Math.max(24, state.octaveBase - 12); renderKeyboard(); }};
document.getElementById("octUp").onclick = () => {{ allNotesOff(); state.octaveBase = Math.min(72, state.octaveBase + 12); renderKeyboard(); }};
document.getElementById("holdBtn").onclick = (e) => {{
  state.hold = !state.hold;
  e.target.textContent = "Hold / Drone: " + (state.hold ? "ON" : "OFF");
  e.target.classList.toggle("toggle-on", state.hold);
  if (!state.hold) allNotesOff();
}};
document.getElementById("panicBtn").onclick = allNotesOff;
document.getElementById("exportBtn").onclick = () => {{
  const box = document.getElementById("exportBox");
  const show = box.style.display !== "block";
  box.style.display = show ? "block" : "none";
  if (show) {{
    const cLine = `{{ "${{state.preset}}", ${{state.attack.toFixed(3)}}f, ${{state.decay.toFixed(3)}}f, ${{state.sustain.toFixed(2)}}f, ${{state.release.toFixed(3)}}f, ${{state.fmRatio.toFixed(2)}}f, ${{state.fmIndex.toFixed(2)}}f, ${{state.fmDecay.toFixed(3)}}f, ${{state.inharmRatio.toFixed(3)}}f, ${{state.inharmAmp.toFixed(2)}}f }}`;
    box.textContent = "// C99 FM1_Patch struct:\\n" + cLine + "\\n\\n// JSON Patch:\\n" + JSON.stringify({{
      preset: state.preset, fmRatio: state.fmRatio, fmIndex: state.fmIndex, fmDecay: state.fmDecay,
      attack: state.attack, decay: state.decay, sustain: state.sustain, release: state.release,
      lowpass: state.lowpass, reverb: state.reverb
    }}, null, 2);
  }}
}};

// QWERTY keyboard mapping
const QWERTY = {{ a:0, w:1, s:2, e:3, d:4, f:5, t:6, g:7, y:8, h:9, u:10, j:11, k:12, o:13, l:14, p:15, ";":16 }};
const heldKeys = new Set();
window.addEventListener("keydown", e => {{
  if (e.repeat || e.metaKey || e.ctrlKey) return;
  const off = QWERTY[e.key.toLowerCase()];
  if (off !== undefined && !heldKeys.has(e.key)) {{
    heldKeys.add(e.key);
    noteOn(state.octaveBase + off, 0.85);
  }}
}});
window.addEventListener("keyup", e => {{
  const off = QWERTY[e.key.toLowerCase()];
  if (off !== undefined) {{
    heldKeys.delete(e.key);
    noteOff(state.octaveBase + off);
  }}
}});

// Web MIDI API support
let midiInfo = "unavailable";
function updateStatus() {{
  const audioTxt = ctx ? `Audio ${{ctx.sampleRate}}Hz` : "Audio idle (tap any key)";
  document.getElementById("midiStatus").textContent = `${{audioTxt}} \\u2022 MIDI: ${{midiInfo}}`;
}}
if (navigator.requestMIDIAccess) {{
  navigator.requestMIDIAccess().then(access => {{
    const bindInputs = () => {{
      const names = [];
      for (const inp of access.inputs.values()) {{
        names.push(inp.name || "MIDI");
        inp.onmidimessage = (msg) => {{
          const [st, d1, d2] = msg.data;
          const cmd = st & 0xF0;
          if (cmd === 0x90 && d2 > 0) noteOn(d1, d2 / 127.0);
          else if (cmd === 0x80 || (cmd === 0x90 && d2 === 0)) noteOff(d1);
          else if (cmd === 0xB0 && d1 === 64) {{
            state.sustainPedal = d2 >= 64;
            if (!state.sustainPedal) {{
              for (const m of Array.from(sustainedNotes)) noteOff(m, true);
            }}
          }} else if (cmd === 0xB0 && d1 === 1) {{
            state.modWheel = d2 / 127.0;
          }} else if (cmd === 0xE0) {{
            state.pitchBendSemis = ((((d2 << 7) | d1) - 8192) / 8192.0) * 2.0;
            if (ctx) {{
              for (const v of activeVoices.values()) {{
                const f = midiToFreq(v.baseMidi + state.pitchBendSemis);
                v.car.frequency.setTargetAtTime(f, ctx.currentTime, 0.01);
                if (v.mod) v.mod.frequency.setTargetAtTime(f * state.fmRatio, ctx.currentTime, 0.01);
              }}
            }}
          }}
        }};
      }}
      midiInfo = names.length ? names.join(", ") : "ready (0 devices)";
      updateStatus();
    }};
    bindInputs();
    access.onstatechange = bindInputs;
  }}).catch(() => {{ midiInfo = "denied"; updateStatus(); }});
}} else {{
  updateStatus();
}}

// Real-time oscilloscope
const scopeCanvas = document.getElementById("scope");
const sctx = scopeCanvas.getContext("2d");
function drawScope() {{
  requestAnimationFrame(drawScope);
  if (!analyser) return;
  const buf = new Uint8Array(analyser.fftSize);
  analyser.getByteTimeDomainData(buf);
  const w = scopeCanvas.width, h = scopeCanvas.height;
  sctx.fillStyle = "#0c0e11";
  sctx.fillRect(0, 0, w, h);
  sctx.strokeStyle = "#1f2630";
  sctx.beginPath(); sctx.moveTo(0, h / 2); sctx.lineTo(w, h / 2); sctx.stroke();
  sctx.strokeStyle = "#4cd4c0";
  sctx.lineWidth = 2;
  sctx.beginPath();
  for (let i = 0; i < buf.length; i++) {{
    const x = (i / (buf.length - 1)) * w;
    const y = (buf[i] / 255.0) * h;
    if (i === 0) sctx.moveTo(x, y); else sctx.lineTo(x, y);
  }}
  sctx.stroke();
}}
</script>
</body>
</html>
"""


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
    p.add_argument("--midi-out", default=None, help="Also export the generated score as a Standard MIDI (.mid) file")
    p.add_argument("--stdout-pcm", action="store_true",
                   help="Stream raw 16-bit LE stereo PCM to stdout (e.g. pipe to aplay -f cd -t raw)")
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
    log_stream = sys.stderr if getattr(args, "stdout_pcm", False) else sys.stdout

    if getattr(args, "midi_out", None):
        midi_bytes = write_midi_file(args.midi_out, events, title=title)
        print(f"Wrote MIDI {args.midi_out} ({midi_bytes / 1024.0:.1f} KiB, {len(events)} notes)", file=log_stream)

    if getattr(args, "stdout_pcm", False):
        raw_pcm, n_frames = encode_stereo_pcm16(buf_l, buf_r)
        sys.stdout.buffer.write(raw_pcm)
        sys.stdout.buffer.flush()
        print(
            f"Streamed {n_frames / args.rate:.2f}s raw PCM16 stereo ({args.rate}Hz, {len(events)} notes) to stdout",
            file=sys.stderr,
        )
        return 0

    if not args.no_wav:
        n_frames = write_stereo_wav(args.out, buf_l, buf_r, args.rate)
        size_kb = os.path.getsize(args.out) / 1024.0
        print(
            f"Wrote {args.out} ({size_kb:.1f} KiB, {n_frames / args.rate:.2f}s, "
            f"{args.rate}Hz stereo 16-bit, {len(events)} notes)",
            file=log_stream,
        )
    else:
        print(f"Synthesized {stats['duration']:.2f}s ({len(events)} notes, dry run --no-wav)", file=log_stream)

    if extra_header:
        print(extra_header, file=log_stream)

    top_f = stats["top_freqs"]
    if top_f:
        pitch_str = ", ".join(f"{name} ({hz:.0f}Hz)" for hz, name in top_f[:4])
        print(f"Levels  peak {stats['peak_db']:.1f} dBFS | RMS {stats['rms_db']:.1f} dBFS | dominant: {pitch_str}", file=log_stream)

    if args.view in ("pianoroll", "both", "all"):
        print(file=log_stream)
        print(render_piano_roll(
            events, width=args.width, height=args.height,
            voice_labels=legend, title=f"{title} — PIANO ROLL",
            use_color=use_color, ascii_only=args.ascii,
        ), file=log_stream)
    if args.view in ("waveform", "all"):
        print(file=log_stream)
        print(render_waveform(
            mono, args.rate, width=args.width, height=max(4, args.height // 2),
            title=f"{title} — WAVEFORM",
            use_color=use_color, ascii_only=args.ascii,
        ), file=log_stream)
    if args.view in ("spectrogram", "both", "all"):
        print(file=log_stream)
        print(render_spectrogram(
            mono, args.rate, width=args.width, height=args.height,
            title=f"{title} — SPECTROGRAM",
            use_color=use_color, ascii_only=args.ascii,
        ), file=log_stream)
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


def cmd_midi(args: argparse.Namespace) -> int:
    if not args.file and not args.demo:
        raise ValueError("Provide a .mid file path or use --demo {bach,lofi,fm_etude}")
    ch_timbres = parse_channel_timbre_spec(args.channel_timbres)
    ch_filter: Optional[List[int]] = None
    if args.channels:
        ch_filter = []
        for tok in args.channels.split(","):
            s = tok.strip()
            if not s:
                continue
            c = int(s)
            if not 0 <= c <= 15:
                raise ValueError(f"MIDI channel must be in 0..15 (got {c})")
            ch_filter.append(c)

    if args.demo:
        raw_bytes = build_demo_midi_bytes(args.demo)
        if args.save_demo_midi:
            parent = os.path.dirname(os.path.abspath(args.save_demo_midi))
            if parent and not os.path.exists(parent):
                os.makedirs(parent, exist_ok=True)
            with open(args.save_demo_midi, "wb") as fh:
                fh.write(raw_bytes)
        song = parse_midi_bytes(
            raw_bytes,
            timbre_override=args.timbre,
            channel_timbres=ch_timbres,
            tempo_scale=args.tempo_scale,
            transpose=args.transpose,
            channels_filter=ch_filter,
            max_duration=args.max_duration,
        )
        src_label = f"demo:{args.demo}"
    else:
        song = parse_midi_file(
            args.file,
            timbre_override=args.timbre,
            channel_timbres=ch_timbres,
            tempo_scale=args.tempo_scale,
            transpose=args.transpose,
            channels_filter=ch_filter,
            max_duration=args.max_duration,
        )
        src_label = os.path.basename(args.file)

    legend = [
        f"ch{ch}({'drums' if ch == 9 else song.channel_timbres[ch]}:{song.channel_note_counts[ch]})"
        for ch in sorted(song.channel_timbres)
    ]
    tracks_str = ", ".join(song.track_names[:4]) if song.track_names else f"{song.track_count} tracks"
    extra = (
        f"MIDI    SMF-{song.smf_format} | {song.track_count} tracks ({tracks_str}) | "
        f"{song.tempo_bpm_initial:.1f} BPM"
        + (f" (+{song.tempo_changes} tempo chg)" if song.tempo_changes else "")
        + f" | {', '.join(legend)}"
    )
    return _emit_audio_and_visuals(song.events, legend, f"MIDI [{src_label}]", args, extra_header=extra)


def cmd_fm1(args: argparse.Namespace) -> int:
    did_action = False
    if args.html:
        html = generate_fm1_html()
        parent = os.path.dirname(os.path.abspath(args.html))
        if parent and not os.path.exists(parent):
            os.makedirs(parent, exist_ok=True)
        with open(args.html, "w", encoding="utf-8") as fh:
            fh.write(html)
        print(f"Wrote standalone FM1 Live WebAudio synth to {args.html} ({len(html) / 1024.0:.1f} KiB)")
        print("Open in Safari (iPad), Chrome, or Chromium to play live via touch, QWERTY, or USB/BT MIDI.")
        did_action = True
    if args.spec or not did_action:
        print(render_fm1_c_spec())
    return 0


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

    # 6. midi
    p_midi = sub.add_parser("midi", help="Render a Standard MIDI File (.mid) or built-in multi-track MIDI demo")
    p_midi.add_argument("file", nargs="?", help="Path to Standard MIDI File (.mid)")
    p_midi.add_argument("--demo", choices=("bach", "lofi", "fm_etude"),
                        help="Generate & render a built-in multi-track SMF Type-1 .mid demo")
    p_midi.add_argument("--save-demo-midi", default=None,
                        help="When using --demo, also save the generated .mid file to this path")
    p_midi.add_argument("--timbre", default=None, choices=tuple(sorted(TIMBRES)),
                        help="Override timbre for all melodic MIDI channels")
    p_midi.add_argument("--channel-timbres", default=None,
                        help="Per-channel timbre map, e.g. '0:rhodes,1:bass,2:marimba'")
    p_midi.add_argument("--tempo-scale", type=float, default=1.0,
                        help="Playback speed multiplier (e.g. 1.25 faster, 0.8 slower)")
    p_midi.add_argument("--transpose", type=int, default=0,
                        help="Transpose melodic channels by N semitones")
    p_midi.add_argument("--channels", default=None,
                        help="Comma-separated 0..15 MIDI channels to include")
    p_midi.add_argument("--max-duration", type=float, default=None,
                        help="Trim MIDI rendering after N seconds")
    _add_common_synth_args(p_midi)
    p_midi.set_defaults(func=cmd_midi)

    # 7. fm1
    p_fm1 = sub.add_parser("fm1", help="Export standalone FM1 Live WebAudio synth (iPad/MIDI) & C99 DSP spec")
    p_fm1.add_argument("--html", default=None, help="Write self-contained fm1_live.html WebAudio synthesizer")
    p_fm1.add_argument("--spec", action="store_true", help="Print C99 FM1_Patch DSP specification & equations")
    p_fm1.set_defaults(func=cmd_fm1)

    # 8. inspect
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
