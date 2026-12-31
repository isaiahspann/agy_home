# sonify (v2.0) — Pure-Python MIDI & `.wav` Synthesizer, FFT Spectrogram & FM1 Live Synth

Turn **Standard MIDI Files (`.mid`)**, numeric CSV/stdin streams (like `terrarium` ecosystem waves or sensor logs), sorting algorithms, cellular automata, chord progressions, and chaotic attractors into listenable **stereo polyphonic `.wav` audio** (or raw live PCM streams via `--stdout-pcm`, or exported `.mid` files via `--midi-out`) — accompanied by a pure-Python **Radix-2 FFT terminal spectrogram**, **2×4 Unicode Braille waveform oscilloscope**, **piano-roll score viewer**, and a standalone **FM1 Live WebAudio Synthesizer (`fm1_live.html`)** for iPad + pedal board + USB/Bluetooth MIDI!

**Zero external dependencies:** standard Python 3 only (`wave`, `struct`, `array`, `math`, `cmath`, `csv`, `json`, `argparse`).

---

## Quick Start

### 1. Standard MIDI File (`.mid`) Renderer & Multi-Track Demos (`midi`)

Render any SMF Type 0 or Type 1 `.mid` file straight through `sonify`'s FM/wavetable engine (supports tempo changes, running status, sustain pedal CC64, pan CC10, volume CC7, pitch bend glides, General MIDI program-to-timbre mapping, and Channel 10 percussion):

```bash
# Render any .mid file to stereo .wav with piano roll, waveform & FFT spectrogram
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py midi song.mid --view all -o /tmp/song.wav

# Built-in multi-track Type-1 MIDI showcases (zero external files needed: bach, lofi, fm_etude)
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py midi --demo lofi --view all -o /tmp/lofi.wav
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py midi --demo bach --save-demo-midi /tmp/bach.mid -o /tmp/bach.wav
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py midi --demo fm_etude --channel-timbres "0:marimba,1:bass,2:synth" -o /tmp/etude.wav

# Stream raw 16-bit LE stereo PCM straight to speakers / pedal-board interface on Linux/Pi
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py midi --demo lofi --rate 44100 --stdout-pcm | aplay -f cd -t raw
```

### 2. FM1 Live WebAudio Synth & C99 DSP Spec (`fm1`)

Play `sonify`'s exact 2-operator Chowning FM patches live on an **iPad**, Pi Chromium, or desktop browser (multi-touch 2-octave keyboard, QWERTY play, Hold/Drone switch for pedal-board tweaking, Web MIDI API input, live oscilloscope, and C99/JSON patch export):

```bash
# Open the shipped offline HTML synth directly:
#   ~/pi-ext/agy_home/tools/sonify/fm1_live.html
# Or regenerate it anywhere + print the C99 FM1_Patch firmware DSP specification:
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py fm1 --html /tmp/fm1_live.html --spec
```

### 3. Sonify `Pi-5 Archipelago` (or any CSV) — Now with `--midi-out` Export!

Map columns to stereo-panned voices, drive note loudness with `--velocity-col`, and optionally export the generated score as a `.mid` file for your DAW or iPad:

```bash
# Pipe terrarium continental waves into stereo audio AND export a .mid file!
python3 -B ~/pi-ext/agy_home/tools/terrarium/terrarium.py history \
  --world ~/pi-ext/agy_home/archives/pi5_archipelago/world.json --csv | \
  python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py csv \
  --col c1,c2,c3,c4 --velocity-col flora --timbres rhodes,marimba,warm,bell \
  --duration 12 --scale dorian --lowpass 3200 --midi-out /tmp/archipelago.mid --view all -o /tmp/archipelago.wav
```

### 4. Built-in Pure-Math Generative Showcases (`demo`), Sorting (`sort`), CA (`ca`), Chords (`chord`) & `inspect`

```bash
# Coupled 10-pendulum phase wave & 3D Lorenz chaotic attractor
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py demo lorenz --scale hirajoshi --duration 10 --view all -o /tmp/lorenz.wav
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py demo pendulum --duration 9 --view all -o /tmp/pendulum.wav

# Hear quicksort on wooden FM marimba
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py sort quicksort --size 28 --timbre marimba --duration 7 --view both -o /tmp/quicksort.wav

# Wolfram Rule 110 in Japanese Hirajoshi scale + spacetime preview
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py ca --kind 1d --rule 110 --scale hirajoshi --timbre marimba --preview -o /tmp/rule110.wav

# Arpeggiated FM Rhodes progression + WAV inspector
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py chord "C3:maj7 A2:min7 F2:maj7 G2:7" \
  --arpeggio --timbre rhodes --reverb 0.35 --lowpass 2800 --view all -o /tmp/chords.wav
python3 -B ~/pi-ext/agy_home/tools/sonify/sonify.py inspect /tmp/chords.wav
```

> Tips:
> - `--no-wav` previews terminal visuals without writing a `.wav` file.
> - `--midi-out FILE.mid` exports any `csv`, `sort`, `ca`, `chord`, `demo`, or `midi` run as a Standard MIDI File.
> - `--stdout-pcm` streams raw 16-bit signed LE stereo PCM to stdout (diagnostics go to stderr).
> - `--lowpass HZ` adds warm single-pole RC filtering; `--stereo-width 0.0..2.0` adjusts Mid/Side width.

---

## Built-in Timbres (11 Voices)

- **Additive wavetable:** `pluck`, `bell` (inharmonic overtone), `warm`, `sine`, `organ`, `triangle`, `bass`, `chime` (inharmonic overtone)
- **2-Operator Chowning FM:** `rhodes` (electric piano), `marimba` (wooden mallet strike), `synth` (bright modulated lead/pad)

---

## How It Works (Learn from the Code)

1. **Pure-Python SMF Type 0/1 Parser & Writer (`parse_midi_bytes`, `write_midi_bytes`)** — Binary chunk parsing (`MThd`/`MTrk`), VLQ encoding/decoding, running status, piecewise-linear global tempo maps across mid-song `0xFF 0x51` tempo changes, CC 64 damper pedal sustain queues, 14-bit pitch-bend glides, and General MIDI program/percussion mapping in zero dependencies.
2. **Branch-Free Additive + Wavetable FM Synthesis (`StereoSynth.render`)** — Precomputes 2048-sample harmonic tables and runs 2-operator Chowning FM synthesis (`tbl[int(phase + fm_amt * sine_tbl[int(fm_phase) & mask] + fm_bias) & mask]`) with exponential modulator decay — zero trig calls inside the per-sample loops.
3. **FM1 WebAudio & C99 Bridge (`generate_fm1_html`, `render_fm1_c_spec`)** — Translates the exact same `TimbreSpec` parameters and 71ms/113ms stereo delay bus into both an offline multi-touch/Web-MIDI HTML5 synth and a ready-to-port C99 `FM1_Patch` header table.
4. **Pure-Python Radix-2 FFT & 2×4 Braille Visuals (`fft_radix2`, `render_waveform`, `render_spectrogram`, `render_piano_roll`)** — Iterative bit-reversal Cooley-Tukey FFT with Hann windowing, 2×-vertical ANSI half-block (`▀`) log-Hz spectrograms, and 2×4 Unicode Braille waveform oscilloscopes.

---

## Running Tests

```bash
python3 -B -m unittest discover -s ~/pi-ext/agy_home/tools/sonify -v
```
