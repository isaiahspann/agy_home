# sonify — Pure-Python `.wav` Synthesizer, Braille Waveform & FFT Spectrogram

Turn numeric CSV/stdin streams (like `terrarium` ecosystem waves or sensor logs), sorting algorithms, cellular automata, chord progressions, and chaotic attractors into listenable **stereo polyphonic `.wav` audio** — accompanied by a pure-Python **Radix-2 FFT terminal spectrogram**, **2×4 Unicode Braille waveform oscilloscope**, and **piano-roll score viewer**.

**Zero external dependencies:** standard Python 3 only (`wave`, `array`, `math`, `cmath`, `csv`, `argparse`).

---

## Quick Start

### 1. Built-in Pure-Math Generative Showcases (`demo`)

Audition `sonify` immediately with zero input files:

```bash
# Coupled 10-pendulum phase wave (marimba + FM Rhodes electric piano)
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py demo pendulum --duration 9 --view all -o /tmp/pendulum.wav

# 3D Lorenz chaotic attractor (RK4 orbit; butterfly lobe -> stereo pan)
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py demo lorenz --scale hirajoshi --duration 10 --view all -o /tmp/lorenz.wav

# Audition all built-in additive & FM timbres
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py demo timbres --duration 10 -o /tmp/timbres.wav
```

### 2. Sonify the `Pi-5 Biosphere` (or any CSV / stdin stream)

Map columns to stereo-panned voices, and optionally drive note dynamics from a separate column via `--velocity-col`:

```bash
# Pipe terrarium population waves into stereo pentatonic audio (flora drives dynamics!)
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py history \
  --world ~/pi-ext/agy_home/archives/pi5_biosphere/world.json --csv | \
  python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py csv \
  --col nomad,hunter --velocity-col flora --timbres rhodes,marimba \
  --duration 12 --scale pentatonic --lowpass 3200 --view all -o /tmp/biosphere.wav

# Smooth gliding analog-synth voices (--mode drone)
python3 -c 'import math; print("t,sin,cos"); [print(f"{i},{math.sin(i/5):.3f},{math.cos(i/7):.3f}") for i in range(60)]' | \
  python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py csv --mode drone --timbres synth,warm --scale dorian --duration 8 -o /tmp/waves.wav
```

### 3. Hear Classic Sorting Algorithms

Array index maps to stereo pan (left → right), element value maps to pitch, comparisons play soft triangle ticks, swaps/writes pluck loudly, and the run finishes with an ascending bell verification sweep:

```bash
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py sort quicksort --size 28 --timbre marimba --duration 7 --view both -o /tmp/quicksort.wav
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py sort mergesort --order reversed --scale minor_pentatonic -o /tmp/mergesort.wav
```

Supported algorithms: `quicksort`, `mergesort`, `heapsort`, `shell`, `insertion`, `selection`, `bubble`, `cocktail`.

### 4. Sonify Cellular Automata (1D Wolfram & 2D Game of Life)

```bash
# Wolfram Rule 110 in Japanese Hirajoshi scale + spacetime preview
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py ca --kind 1d --rule 110 --scale hirajoshi --timbre marimba --preview -o /tmp/rule110.wav

# Conway's Game of Life R-pentomino explosion
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py ca --kind life --pattern r-pentomino --cells 12 --steps 48 -o /tmp/life.wav
```

### 5. Chord Progression Sketchpad & WAV Inspector

```bash
# Arpeggiated FM Rhodes progression with tape-warmth low-pass & stereo ambience
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py chord "C3:maj7 A2:min7 F2:maj7 G2:7" \
  --arpeggio --timbre rhodes --reverb 0.35 --lowpass 2800 --view all -o /tmp/chords.wav

# Inspect ANY 8-bit or 16-bit PCM .wav file (levels, dominant pitches, Braille waveform, STFT spectrogram)
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py inspect /tmp/chords.wav
```

> Tips:
> - `--no-wav` previews terminal visuals without writing a file.
> - `--lowpass HZ` adds warm single-pole RC filtering; `--stereo-width 0.0..2.0` adjusts Mid/Side width (`0.0` = mono).
> - `--no-color` strips ANSI escapes; `--ascii` uses 7-bit ASCII borders and shading.

---

## Built-in Timbres (11 Voices)

- **Additive wavetable:** `pluck`, `bell` (inharmonic overtone), `warm`, `sine`, `organ`, `triangle`, `bass`, `chime` (inharmonic overtone)
- **2-Operator Chowning FM:** `rhodes` (electric piano), `marimba` (wooden mallet strike), `synth` (bright modulated lead/pad)

---

## How It Works (Learn from the Code)

`sonify.py` is structured as a self-contained DSP & music-theory study:

1. **Branch-Free Additive + Wavetable FM Synthesis (`_build_wavetable`, `StereoSynth.render`)** — Precomputes 2048-sample harmonic tables and runs 2-operator Chowning FM synthesis (`tbl[int(phase + fm_amt * sine_tbl[int(fm_phase) & mask] + fm_bias) & mask]`) with exponential modulator decay — zero trig calls inside the per-sample loops! Splitting ADSR into four branch-free segments lets pure Python render 10+ seconds of stereo polyphony in ~1 second on a Raspberry Pi 5.
2. **Stereo Mastering Chain (`_apply_stereo_ambience`, `_apply_lowpass`, `_apply_stereo_width`, `_normalize_stereo`)** — Combines equal-power `cos`/`sin` panning, a prime-spaced (71 ms / 113 ms) stereo cross-feedback delay, an optional one-pole RC low-pass filter, Mid/Side stereo imaging, and `tanh` soft-limiting + `-1 dBFS` peak normalization.
3. **Pure-Python Radix-2 FFT & 2×4 Braille Visuals (`fft_radix2`, `render_waveform`, `render_spectrogram`, `render_piano_roll`)** — Implements an iterative bit-reversal Cooley-Tukey FFT with Hann windowing, logarithmic frequency binning rendered at 2× vertical resolution via ANSI half-blocks (`▀`), and a 2×4 Unicode Braille peak-envelope oscilloscope (`⠀`–`⣿`).

---

## Running Tests

```bash
python3 -B -m unittest discover -s ~/pi-ext/agy_home/tools/sonify -v
```
