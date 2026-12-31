#!/usr/bin/env python3
"""Unit and CLI integration tests for sonify."""

from __future__ import annotations

import io
import math
import os
import subprocess
import sys
import tempfile
import unittest
import wave

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import sonify


class TestMusicTheory(unittest.TestCase):
    def test_note_parsing_and_frequency(self) -> None:
        self.assertEqual(sonify.parse_note_to_midi("A4"), 69)
        self.assertEqual(sonify.parse_note_to_midi("C4"), 60)
        self.assertEqual(sonify.parse_note_to_midi("C#4"), 61)
        self.assertEqual(sonify.parse_note_to_midi("Db4"), 61)
        self.assertEqual(sonify.parse_note_to_midi("Bb2"), 46)
        self.assertEqual(sonify.parse_note_to_midi("60"), 60)
        self.assertAlmostEqual(sonify.midi_to_freq(69), 440.0, places=6)
        self.assertAlmostEqual(sonify.midi_to_freq(60), 261.625565, places=4)
        self.assertEqual(sonify.midi_to_name(69), "A4")
        self.assertEqual(sonify.midi_to_name(60), "C4")
        with self.assertRaises(ValueError):
            sonify.parse_note_to_midi("H4")
        with self.assertRaises(ValueError):
            sonify.parse_note_to_midi("200")

    def test_scales_and_value_mapping(self) -> None:
        pent = sonify.build_scale_midi(48, "pentatonic", octaves=2.0)
        self.assertEqual(pent[0], 48)
        self.assertEqual(pent[-1], 72)
        # Every note belongs to C major pentatonic pitch classes {0, 2, 4, 7, 9}
        for m in pent:
            self.assertIn((m - 48) % 12, {0, 2, 4, 7, 9})
        self.assertAlmostEqual(sonify.value_to_midi(0.5, 48, "continuous", 2.0), 60.0)
        self.assertEqual(sonify.value_to_midi(-5.0, 48, "pentatonic", 2.0), 48.0)
        self.assertEqual(sonify.value_to_midi(9.0, 48, "pentatonic", 2.0), 72.0)


class TestSynthAndDSP(unittest.TestCase):
    def test_panning_and_pure_pitch_fft(self) -> None:
        synth = sonify.StereoSynth(sample_rate=16000)
        # Hard left A4 pure sine, dry
        ev_l = [sonify.NoteEvent(start=0.0, duration=0.4, midi=69.0, velocity=0.9, timbre="sine", pan=-1.0)]
        bl, br = synth.render(ev_l, reverb=0.0)
        peak_l = max(abs(x) for x in bl)
        peak_r = max(abs(x) for x in br)
        self.assertGreater(peak_l, 0.8)
        self.assertLess(peak_r, 1e-6)

        # Verify synthesized frequency via our own Radix-2 FFT analyzer
        stats = sonify.analyze_audio_stats(bl, 16000)
        self.assertTrue(stats["top_freqs"])
        dom_hz, dom_name = stats["top_freqs"][0]
        self.assertAlmostEqual(dom_hz, 440.0, delta=16.0)
        self.assertEqual(dom_name, "A4")

        # Hard right
        ev_r = [sonify.NoteEvent(start=0.0, duration=0.2, midi=60.0, velocity=0.9, timbre="sine", pan=1.0)]
        bl2, br2 = synth.render(ev_r, reverb=0.0)
        self.assertLess(max(abs(x) for x in bl2), 1e-6)
        self.assertGreater(max(abs(x) for x in br2), 0.8)

    def test_reverb_cross_channel_and_all_timbres(self) -> None:
        synth = sonify.StereoSynth(sample_rate=16000)
        # Dry left signal with reverb should produce cross-channel echo on right!
        ev = [sonify.NoteEvent(start=0.0, duration=0.15, midi=60.0, velocity=0.9, timbre="pluck", pan=-1.0)]
        _, br = synth.render(ev, reverb=0.5)
        self.assertGreater(max(abs(x) for x in br), 0.05)

        # Render heavy polyphonic stack across all timbres (additive + FM) + pitch glide; never clip
        stack = []
        for idx, t_name in enumerate(sorted(sonify.TIMBRES)):
            stack.append(sonify.NoteEvent(
                start=idx * 0.03, duration=0.25, midi=48 + idx * 3,
                end_midi=50 + idx * 3, velocity=0.9, timbre=t_name,
                pan=-0.8 + 0.15 * idx, voice=idx,
            ))
        bl, br = synth.render(stack, reverb=0.3)
        self.assertLessEqual(max(abs(x) for x in bl), 1.0)
        self.assertLessEqual(max(abs(x) for x in br), 1.0)
        self.assertGreater(max(abs(x) for x in bl), 0.5)

    def test_fm_timbres_generate_sidebands(self) -> None:
        synth = sonify.StereoSynth(sample_rate=16000)
        hann = sonify._get_hann(1024)
        ev_sine = [sonify.NoteEvent(start=0.0, duration=0.3, midi=60.0, velocity=0.9, timbre="sine")]
        bl_s, _ = synth.render(ev_sine, reverb=0.0)
        spec_s = sonify.fft_radix2([bl_s[i] * hann[i] for i in range(1024)])
        # Bins 26..256 cover >406 Hz (strictly above C4=261.6 Hz fundamental)
        hi_s = sum(abs(spec_s[k]) for k in range(26, 256))

        for fm_name in ("rhodes", "marimba", "synth"):
            ev_fm = [sonify.NoteEvent(start=0.0, duration=0.3, midi=60.0, velocity=0.9, timbre=fm_name)]
            bl_f, br_f = synth.render(ev_fm, reverb=0.0)
            self.assertLessEqual(max(abs(x) for x in bl_f), 1.0)
            self.assertGreater(max(abs(x) for x in br_f), 0.5)
            spec_f = sonify.fft_radix2([bl_f[i] * hann[i] for i in range(1024)])
            hi_f = sum(abs(spec_f[k]) for k in range(26, 256))
            # FM sidebands produce substantially richer upper-partial energy than pure sine
            self.assertGreater(hi_f, hi_s * 5.0, msg=f"{fm_name} lacked expected FM sidebands")

    def test_lowpass_filter_and_stereo_width(self) -> None:
        synth = sonify.StereoSynth(sample_rate=16000)
        hann = sonify._get_hann(1024)
        # Bright organ chord panned left
        ev = [sonify.NoteEvent(start=0.0, duration=0.35, midi=64.0, velocity=0.9, timbre="organ", pan=-0.9)]
        bl_raw, br_raw = synth.render(ev, reverb=0.0)
        bl_lp, _ = synth.render(ev, reverb=0.0, lowpass_hz=500.0)

        # Measure Hann-windowed ratio of high-band (>1400 Hz) to low-band (250..600 Hz) energy via FFT
        def hi_to_lo_ratio(buf):
            sp = sonify.fft_radix2([buf[256 + i] * hann[i] for i in range(1024)])
            bin_hz = 16000.0 / 1024.0
            lo = sum(abs(sp[k]) for k in range(int(250 / bin_hz), int(600 / bin_hz)))
            hi = sum(abs(sp[k]) for k in range(int(1400 / bin_hz), 400))
            return hi / max(1e-9, lo)

        self.assertLess(hi_to_lo_ratio(bl_lp), hi_to_lo_ratio(bl_raw) * 0.40)

        # Stereo width 0.0 collapses hard-panned signal to exact mono (L == R)
        bl_mono, br_mono = synth.render(ev, reverb=0.0, stereo_width=0.0)
        max_diff = max(abs(a - b) for a, b in zip(bl_mono, br_mono))
        self.assertLess(max_diff, 1e-9)

        # Stereo width > 1.0 preserves or increases channel separation cleanly without clipping
        bl_wide, br_wide = synth.render(ev, reverb=0.0, stereo_width=1.4)
        self.assertLessEqual(max(abs(x) for x in bl_wide), 1.0)
        self.assertGreater(max(abs(a - b) for a, b in zip(bl_wide, br_wide)), 0.5)

        with self.assertRaises(ValueError):
            synth.render(ev, lowpass_hz=-100.0)
        with self.assertRaises(ValueError):
            synth.render(ev, stereo_width=3.0)

    def test_empty_and_zero_velocity_events(self) -> None:
        synth = sonify.StereoSynth(sample_rate=8000)
        bl_e, br_e = synth.render([], reverb=0.2)
        self.assertGreater(len(bl_e), 0)
        self.assertEqual(max(abs(x) for x in bl_e), 0.0)
        self.assertEqual(max(abs(x) for x in br_e), 0.0)

        # Zero-velocity and zero-duration notes are safely skipped
        evs = [
            sonify.NoteEvent(start=0.0, duration=0.2, midi=60.0, velocity=0.0),
            sonify.NoteEvent(start=0.1, duration=0.0, midi=64.0, velocity=0.8),
        ]
        bl_z, br_z = synth.render(evs, reverb=0.0)
        self.assertEqual(max(abs(x) for x in bl_z), 0.0)
        self.assertEqual(max(abs(x) for x in br_z), 0.0)

    def test_wav_roundtrip_16bit_and_8bit(self) -> None:
        synth = sonify.StereoSynth(sample_rate=16000)
        ev = [sonify.NoteEvent(start=0.0, duration=0.25, midi=69.0, velocity=0.8, timbre="bell")]
        bl, br = synth.render(ev, reverb=0.1)
        with tempfile.TemporaryDirectory() as tmp:
            p16 = os.path.join(tmp, "out16.wav")
            n_frames = sonify.write_stereo_wav(p16, bl, br, 16000)
            self.assertEqual(n_frames, len(bl))
            mono, sr, nch, sw = sonify.read_wav_mono(p16)
            self.assertEqual((sr, nch, sw), (16000, 2, 2))
            self.assertEqual(len(mono), len(bl))
            self.assertGreater(max(abs(x) for x in mono), 0.5)

            # Synthetic 8-bit unsigned mono WAV
            p8 = os.path.join(tmp, "out8.wav")
            with wave.open(p8, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(1)
                wf.setframerate(8000)
                samples8 = bytes(
                    int(128 + 100 * math.sin(2.0 * math.pi * 440.0 * i / 8000.0))
                    for i in range(1024)
                )
                wf.writeframes(samples8)
            mono8, sr8, nch8, sw8 = sonify.read_wav_mono(p8)
            self.assertEqual((sr8, nch8, sw8), (8000, 1, 1))
            self.assertEqual(len(mono8), 1024)
            stats8 = sonify.analyze_audio_stats(mono8, sr8)
            self.assertAlmostEqual(stats8["top_freqs"][0][0], 440.0, delta=12.0)


class TestFFTAndVisuals(unittest.TestCase):
    def test_fft_parseval_and_validation(self) -> None:
        n = 256
        sig = [math.sin(2.0 * math.pi * 10 * i / n) + 0.5 * math.cos(2.0 * math.pi * 27 * i / n) for i in range(n)]
        spec = sonify.fft_radix2(sig)
        time_energy = sum(x * x for x in sig)
        freq_energy = sum((abs(c) ** 2) for c in spec) / n
        self.assertAlmostEqual(time_energy, freq_energy, places=6)
        mags = [abs(spec[k]) for k in range(n // 2)]
        peak_bin = max(range(len(mags)), key=lambda k: mags[k])
        self.assertEqual(peak_bin, 10)
        with self.assertRaises(ValueError):
            sonify.fft_radix2([0.0] * 100)

    def test_spectrogram_and_piano_roll_render(self) -> None:
        synth = sonify.StereoSynth(sample_rate=16000)
        events = [
            sonify.NoteEvent(start=0.0, duration=0.25, midi=48, timbre="pluck", voice=0),
            sonify.NoteEvent(start=0.2, duration=0.25, midi=60, timbre="bell", voice=1),
            sonify.NoteEvent(start=0.4, duration=0.25, midi=72, timbre="warm", voice=2),
        ]
        bl, br = synth.render(events, reverb=0.1)
        mono = [(l + r) * 0.5 for l, r in zip(bl, br)]

        # Color half-block mode
        sp_color = sonify.render_spectrogram(mono, 16000, width=32, height=8, use_color=True, ascii_only=False)
        self.assertIn("▀", sp_color)
        self.assertNotIn("    Hz│", sp_color)

        # Monochrome ASCII mode
        sp_ascii = sonify.render_spectrogram(mono, 16000, width=32, height=8, use_color=False, ascii_only=True)
        self.assertNotIn("\x1b[", sp_ascii)
        self.assertNotIn("    Hz|", sp_ascii)

        # Piano roll uses distinct glyphs per voice
        pr_mono = sonify.render_piano_roll(
            events, width=32, height=8, voice_labels=["v0", "v1", "v2"],
            use_color=False, ascii_only=False,
        )
        self.assertIn("● v0", pr_mono)
        self.assertIn("◆ v1", pr_mono)
        self.assertIn("▲ v2", pr_mono)

    def test_braille_and_ascii_waveform_and_silence(self) -> None:
        sr = 8000
        tone = [math.sin(2.0 * math.pi * 220.0 * i / sr) * (i / 1000.0) for i in range(1000)]
        wf_braille = sonify.render_waveform(tone, sr, width=32, height=4, use_color=True, ascii_only=False)
        self.assertTrue(any(0x2800 <= ord(ch) <= 0x28FF for ch in wf_braille))
        self.assertIn("+1.0", wf_braille)
        self.assertIn("-1.0", wf_braille)

        wf_ascii = sonify.render_waveform(tone, sr, width=32, height=4, use_color=False, ascii_only=True)
        self.assertNotIn("\x1b[", wf_ascii)
        self.assertIn("#", wf_ascii)

        # Silent and empty signals must render cleanly without division-by-zero
        for silent in ([0.0] * 512, []):
            wf_s = sonify.render_waveform(silent, sr, width=20, height=4, use_color=False)
            self.assertIn("WAVEFORM", wf_s)
            stats_s = sonify.analyze_audio_stats(silent, sr)
            self.assertLessEqual(stats_s["peak_db"], -100.0)
            self.assertEqual(stats_s["top_freqs"], [])
            sp_s = sonify.render_spectrogram(silent, sr, width=16, height=6, use_color=False, ascii_only=True)
            self.assertIn("SPECTROGRAM", sp_s)
            env_s = sonify.render_envelope_bar(silent, width=16, ascii_only=True)
            self.assertIsInstance(env_s, str)


class TestModes(unittest.TestCase):
    def test_csv_parser_and_series_scale_purity(self) -> None:
        csv_text = [
            "# comment line\n",
            "tick,nomad,hunter,flora\n",
            "0,10,2,30.5\n",
            "10,25,5,28.0\n",
            "20,60,18,22.0\n",
            "30,15,40,12.0\n",
            "40,5,10,20.0\n",
        ]
        labels, series, vel_pair = sonify.parse_numeric_table(csv_text)
        # Should skip leading 'tick' automatically
        self.assertEqual(labels, ["nomad", "hunter", "flora"])
        self.assertEqual(len(series[0]), 5)
        self.assertIsNone(vel_pair)

        # Explicit column selection by name & index
        labels2, _, _ = sonify.parse_numeric_table(csv_text, col_spec="flora,1")
        self.assertEqual(labels2, ["flora", "nomad"])

        # Verify 100% hirajoshi scale purity across 3 voices
        events, legend = sonify.sonify_series(
            labels, series, scale="hirajoshi", root="C3", octaves=2.0, duration=3.0
        )
        self.assertEqual(len(legend), 3)
        self.assertGreater(len(events), 5)
        hirajoshi_pcs = set(sonify.SCALES["hirajoshi"])
        for ev in events:
            self.assertIn(int(round(ev.midi)) % 12, hirajoshi_pcs)

        # Drone mode generates gliding notes
        drone_evs, _ = sonify.sonify_series(labels[:2], series[:2], mode="drone", duration=2.0)
        self.assertTrue(any(ev.end_midi is not None for ev in drone_evs))

    def test_csv_velocity_col_stride_and_edge_cases(self) -> None:
        csv_text = [
            "t,pitch,energy\n",
            "0,10,0\n",
            "1,20,10\n",
            "2,30,50\n",
            "3,40,100\n",
            "4,50,10\n",
            "5,60,90\n",
        ]
        # Auto-selected columns should omit 't' AND exclude velocity_col 'energy'
        labels, series, vel_pair = sonify.parse_numeric_table(csv_text, velocity_col="energy")
        self.assertEqual(labels, ["pitch"])
        self.assertIsNotNone(vel_pair)
        assert vel_pair is not None
        self.assertEqual(vel_pair[0], "energy")
        evs, _ = sonify.sonify_series(
            labels, series, scale="chromatic", root="C3", duration=3.0, velocity_series=vel_pair[1]
        )
        self.assertEqual(len(evs), 6)
        # Note at t=3 (energy=100) must be much louder than note at t=0 (energy=0)
        self.assertGreater(evs[3].velocity, evs[0].velocity * 3.0)

        # Stride=2 takes rows 0, 2, 4 -> 3 rows
        labels_s, series_s, _ = sonify.parse_numeric_table(csv_text, col_spec="pitch", stride=2)
        self.assertEqual(labels_s, ["pitch"])
        self.assertEqual(series_s[0], [10.0, 30.0, 50.0])

        # Constant series & negative values & missing/NaN cell forward-fill
        edge_csv = [
            "const,neg\n",
            "5.0,-10.0\n",
            "5.0,-2.5\n",
            "5.0,NaN\n",
            "5.0,-20.0\n",
        ]
        lbl_e, ser_e, _ = sonify.parse_numeric_table(edge_csv)
        self.assertEqual(ser_e[1], [-10.0, -2.5, -2.5, -20.0])
        evs_e, _ = sonify.sonify_series(lbl_e, ser_e, duration=2.0)
        self.assertGreater(len(evs_e), 0)

        # Empty input and invalid stride raise ValueError
        with self.assertRaises(ValueError):
            sonify.parse_numeric_table(["# only comment\n"])
        with self.assertRaises(ValueError):
            sonify.parse_numeric_table(csv_text, stride=0)

    def test_demo_generative_presets(self) -> None:
        for preset in ("pendulum", "lorenz", "timbres"):
            evs, legend, summary = sonify.generate_demo(
                preset=preset, scale="pentatonic", root="C3", duration=3.0
            )
            self.assertGreater(len(evs), 8)
            self.assertGreater(len(legend), 0)
            self.assertIn("Demo", summary)
            if preset in ("pendulum", "lorenz"):
                pent_pcs = set(sonify.SCALES["pentatonic"])
                for ev in evs:
                    self.assertIn(int(round(ev.midi)) % 12, pent_pcs)
        with self.assertRaises(ValueError):
            sonify.generate_demo(preset="nonexistent")

    def test_all_sorting_algorithms(self) -> None:
        algos = ("quicksort", "mergesort", "heapsort", "shell", "insertion", "selection", "bubble", "cocktail")
        orders = ("random", "reversed", "nearly-sorted", "few-unique")
        for algo in algos:
            for order in orders:
                trace = sonify.trace_sort(algo, size=14, seed=7, order=order)
                self.assertEqual(trace.size, 14)
                sweep = [op for op in trace.ops if op[0] == "sweep"]
                self.assertEqual(len(sweep), 14)
                # Sweep values must be monotonically non-decreasing
                vals = [op[2] for op in sweep]
                self.assertEqual(vals, sorted(vals))
            evs, legend = sonify.sonify_sort(sonify.trace_sort(algo, size=12, seed=1), duration=2.5)
            self.assertGreater(len(evs), 12)
            self.assertEqual(len(legend), 3)

    def test_cellular_automata_1d_and_life(self) -> None:
        # Rule 90 from single center bit: step 1 has two 1s flanking center
        hist = sonify.run_wolfram_1d(rule=90, width=9, steps=5, init="center")
        self.assertEqual(hist[0], [0, 0, 0, 0, 1, 0, 0, 0, 0])
        self.assertEqual(hist[1], [0, 0, 0, 1, 0, 1, 0, 0, 0])
        for trig in ("birth", "active", "change"):
            evs, legend = sonify.sonify_ca_1d(hist, trigger=trig)
            self.assertGreater(len(evs), 0)
            self.assertGreaterEqual(len(legend), 2)
        preview = sonify.render_ca_preview(hist, ascii_only=True)
        self.assertIn("00 | ....#....", preview)

        # Conway's Game of Life glider preserves population (5 cells) every generation
        frames = sonify.run_game_of_life(grid_size=10, steps=12, pattern="glider")
        for grid in frames:
            self.assertEqual(sum(sum(r) for r in grid), 5)
        evs_life, _ = sonify.sonify_game_of_life(frames)
        self.assertGreater(len(evs_life), 10)

    def test_chord_progression(self) -> None:
        evs_block, legend = sonify.parse_chord_progression("C3:maj7 A2:min7 F2:maj7 G2:7")
        self.assertEqual(len(evs_block), 20)  # 4 chords * (4 tones + 1 bass root)
        self.assertEqual(len(legend), 2)
        evs_arp, _ = sonify.parse_chord_progression("C3:maj D3:min", arpeggio=True)
        self.assertEqual(len(evs_arp), 8)  # 2 chords * (3 tones + 1 bass root)
        with self.assertRaises(ValueError):
            sonify.parse_chord_progression("C3:bogus")


class TestCLI(unittest.TestCase):
    def test_cli_end_to_end_pipeline(self) -> None:
        script = os.path.join(SCRIPT_DIR, "sonify.py")
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = os.path.join(tmp, "pipe.wav")
            csv_in = "t,a,b\n0,1,10\n1,4,7\n2,9,3\n3,5,6\n4,2,8\n"
            proc = subprocess.run(
                [sys.executable, "-B", script, "csv", "--duration", "1.5",
                 "--rate", "16000", "--view", "both", "--no-color", "-o", wav_path],
                input=csv_in, text=True, capture_output=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertTrue(os.path.exists(wav_path))
            self.assertIn("PIANO ROLL", proc.stdout)
            self.assertIn("SPECTROGRAM", proc.stdout)

            # Inspect the generated WAV (includes waveform & spectrogram)
            proc_in = subprocess.run(
                [sys.executable, "-B", script, "inspect", wav_path, "--ascii", "--no-color"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(proc_in.returncode, 0, msg=proc_in.stderr)
            self.assertIn("16000Hz, stereo, 16-bit PCM", proc_in.stdout)
            self.assertIn("WAVEFORM [pipe.wav]", proc_in.stdout)
            self.assertIn("INSPECT [pipe.wav]", proc_in.stdout)

            # Inspect with --no-waveform hides waveform strip
            proc_in2 = subprocess.run(
                [sys.executable, "-B", script, "inspect", wav_path, "--no-waveform", "--no-color"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(proc_in2.returncode, 0, msg=proc_in2.stderr)
            self.assertNotIn("WAVEFORM [pipe.wav]", proc_in2.stdout)

            # Bad scale exits cleanly with status 2
            proc_err = subprocess.run(
                [sys.executable, "-B", script, "sort", "bubble", "--size", "8",
                 "--scale", "not_a_scale", "--no-wav"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(proc_err.returncode, 2)
            self.assertIn("error:", proc_err.stderr)

    def test_cli_v1_features_demo_velocity_filter(self) -> None:
        script = os.path.join(SCRIPT_DIR, "sonify.py")
        # Demo lorenz with --view all, --lowpass, --stereo-width, --no-wav
        proc_demo = subprocess.run(
            [sys.executable, "-B", script, "demo", "lorenz", "--duration", "2.0",
             "--rate", "16000", "--lowpass", "2200", "--stereo-width", "1.2",
             "--view", "all", "--no-color", "--no-wav"],
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(proc_demo.returncode, 0, msg=proc_demo.stderr)
        self.assertIn("PIANO ROLL", proc_demo.stdout)
        self.assertIn("WAVEFORM", proc_demo.stdout)
        self.assertIn("SPECTROGRAM", proc_demo.stdout)

        # CSV with --velocity-col and --stride
        csv_in = "t,a,b,vel\n0,1,9,10\n1,2,8,20\n2,5,5,90\n3,8,2,100\n4,3,7,40\n5,6,4,80\n"
        proc_csv = subprocess.run(
            [sys.executable, "-B", script, "csv", "--col", "a,b", "--velocity-col", "vel",
             "--stride", "2", "--timbres", "rhodes,marimba", "--duration", "1.2",
             "--rate", "16000", "--view", "waveform", "--no-wav"],
            input=csv_in, text=True, capture_output=True, check=False,
        )
        self.assertEqual(proc_csv.returncode, 0, msg=proc_csv.stderr)
        self.assertIn("dynamics<-vel", proc_csv.stdout)
        self.assertIn("WAVEFORM", proc_csv.stdout)

        # Invalid --lowpass exits cleanly with status 2
        proc_bad = subprocess.run(
            [sys.executable, "-B", script, "demo", "pendulum", "--duration", "1.5",
             "--lowpass", "-50", "--no-wav"],
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(proc_bad.returncode, 2)
        self.assertIn("error:", proc_bad.stderr)

    def test_cli_inspect_silent_wav(self) -> None:
        script = os.path.join(SCRIPT_DIR, "sonify.py")
        with tempfile.TemporaryDirectory() as tmp:
            p_sil = os.path.join(tmp, "silent.wav")
            sonify.write_stereo_wav(p_sil, [0.0] * 1024, [0.0] * 1024, 8000)
            proc = subprocess.run(
                [sys.executable, "-B", script, "inspect", p_sil, "--no-color"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertIn("Peaks   none", proc.stdout)
            self.assertIn("WAVEFORM [silent.wav]", proc.stdout)


class TestMidiAndFM1(unittest.TestCase):
    def test_vlq_roundtrip_and_errors(self) -> None:
        for val in (0, 1, 127, 128, 255, 16383, 16384, 2097151, 268435455):
            enc = sonify._encode_vlq(val)
            dec, pos = sonify._read_vlq(enc, 0, len(enc))
            self.assertEqual(dec, val)
            self.assertEqual(pos, len(enc))
        with self.assertRaises(ValueError):
            sonify._read_vlq(b"\x80", 0, 1)

    def test_midi_write_parse_roundtrip(self) -> None:
        orig = [
            sonify.NoteEvent(start=0.0, duration=0.5, midi=60.0, velocity=0.8, timbre="rhodes", pan=-0.5, voice=0),
            sonify.NoteEvent(start=0.5, duration=0.5, midi=64.0, velocity=0.7, timbre="rhodes", pan=-0.5, voice=0),
            sonify.NoteEvent(start=0.25, duration=0.75, midi=48.0, velocity=0.9, timbre="bass", pan=0.4, voice=1),
        ]
        raw = sonify.write_midi_bytes(orig, bpm=120.0, title="roundtrip")
        self.assertTrue(raw.startswith(b"MThd"))
        song = sonify.parse_midi_bytes(raw)
        self.assertEqual(song.smf_format, 1)
        self.assertEqual(len(song.events), 3)
        self.assertAlmostEqual(song.tempo_bpm_initial, 120.0, places=1)
        pitches = sorted(int(round(e.midi)) for e in song.events)
        self.assertEqual(pitches, [48, 60, 64])
        timbres = {e.timbre for e in song.events}
        self.assertIn("rhodes", timbres)
        self.assertIn("bass", timbres)

    def test_midi_running_status_tempo_sustain_pitchbend_drums(self) -> None:
        import struct
        tpqn = 480
        body = bytearray()
        # Tempo 120 BPM (500000 us) at tick 0 -> 1 beat = 0.5s
        body += b"\x00\xFF\x51\x03" + struct.pack(">I", 500_000)[1:4]
        # Program change ch0 -> 12 (marimba)
        body += b"\x00\xC0\x0C"
        # Sustain pedal DOWN (CC64 = 127) at tick 0
        body += b"\x00\xB0\x40\x7F"
        # Note On ch0 C4 (60) vel 100 at tick 0
        body += b"\x00\x90\x3C\x64"
        # Running status Note On ch0 E4 (64) vel 90 at tick 240 (0.25s)
        body += sonify._encode_vlq(240) + b"\x40\x5A"
        # Pitch bend UP +1 semitone (msb=0x60, lsb=0x00) at tick 240
        body += b"\x00\xE0\x00\x60"
        # Note Off C4 via Note-On vel=0 at tick 480 (0.5s) — held by sustain!
        body += sonify._encode_vlq(240) + b"\x90\x3C\x00"
        # Tempo slows to 60 BPM (1_000_000 us) at tick 480 -> next 480 ticks = 1.0s!
        body += b"\x00\xFF\x51\x03" + struct.pack(">I", 1_000_000)[1:4]
        # Channel 10 kick drum (note 36) at tick 480
        body += b"\x00\x99\x24\x64"
        # Sustain pedal UP at tick 960 (t = 0.5 + 1.0 = 1.5s)
        body += sonify._encode_vlq(480) + b"\xB0\x40\x00"
        # Note Off E4 at tick 960
        body += b"\x00\x80\x40\x00"
        body += b"\x00\xFF\x2F\x00"

        smf = (
            b"MThd" + struct.pack(">IHHH", 6, 0, 1, tpqn)
            + b"MTrk" + struct.pack(">I", len(body)) + bytes(body)
        )
        song = sonify.parse_midi_bytes(smf)
        self.assertEqual(song.smf_format, 0)
        self.assertEqual(song.tempo_changes, 1)
        self.assertEqual(len(song.events), 3)
        c4 = [e for e in song.events if abs(e.midi - 60.0) < 0.1][0]
        # Held by sustain pedal across the tempo change until t=1.5s
        self.assertAlmostEqual(c4.duration, 1.5, places=2)
        self.assertIsNotNone(c4.end_midi)
        self.assertGreater(c4.end_midi, 60.8)
        self.assertEqual(c4.timbre, "marimba")
        # Channel 10 kick mapped to bass at t=0.5s
        kick = [e for e in song.events if e.timbre == "bass"][0]
        self.assertAlmostEqual(kick.start, 0.5, places=2)

    def test_midi_demos_and_cli_options_and_pcm_stream(self) -> None:
        script = os.path.join(SCRIPT_DIR, "sonify.py")
        for preset in ("bach", "lofi", "fm_etude"):
            raw = sonify.build_demo_midi_bytes(preset)
            song = sonify.parse_midi_bytes(raw, tempo_scale=1.25, transpose=2, max_duration=3.0)
            self.assertGreater(len(song.events), 5)
            self.assertLessEqual(song.duration_s, 3.05)

        with tempfile.TemporaryDirectory() as tmp:
            mid_path = os.path.join(tmp, "demo.mid")
            wav_path = os.path.join(tmp, "demo.wav")
            # Save demo midi & render with per-channel timbre override
            proc = subprocess.run(
                [sys.executable, "-B", script, "midi", "--demo", "bach",
                 "--save-demo-midi", mid_path, "--channel-timbres", "0:marimba,1:bass",
                 "--max-duration", "2.0", "--rate", "8000", "--view", "none", "-o", wav_path],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertTrue(os.path.exists(mid_path))
            self.assertTrue(os.path.exists(wav_path))
            self.assertIn("ch0(marimba:", proc.stdout)

            # Parse saved .mid file back and stream raw PCM16 to stdout
            proc_pcm = subprocess.run(
                [sys.executable, "-B", script, "midi", mid_path,
                 "--max-duration", "0.8", "--rate", "8000", "--stdout-pcm"],
                capture_output=True, check=False,
            )
            self.assertEqual(proc_pcm.returncode, 0, msg=proc_pcm.stderr.decode("utf-8", "replace"))
            # 4 bytes per stereo 16-bit frame, > 0.8s * 8000 * 4 = 25600 bytes
            self.assertEqual(len(proc_pcm.stdout) % 4, 0)
            self.assertGreater(len(proc_pcm.stdout), 20000)
            self.assertIn(b"Streamed", proc_pcm.stderr)

            # Export .mid from chord subcommand via --midi-out
            chord_mid = os.path.join(tmp, "chords.mid")
            proc_ch = subprocess.run(
                [sys.executable, "-B", script, "chord", "C3:maj7 A2:min7",
                 "--midi-out", chord_mid, "--no-wav", "--view", "none", "--rate", "8000"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(proc_ch.returncode, 0, msg=proc_ch.stderr)
            self.assertTrue(os.path.exists(chord_mid))
            re_parsed = sonify.parse_midi_file(chord_mid)
            self.assertEqual(len(re_parsed.events), 10)  # 2 chords x (4 voices + bass root)

            # Test fm1 subcommand (--html and --spec)
            html_path = os.path.join(tmp, "fm1_live.html")
            proc_fm1 = subprocess.run(
                [sys.executable, "-B", script, "fm1", "--html", html_path, "--spec"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(proc_fm1.returncode, 0, msg=proc_fm1.stderr)
            self.assertTrue(os.path.exists(html_path))
            self.assertIn('typedef struct', proc_fm1.stdout)
            self.assertIn('"rhodes",', proc_fm1.stdout)
            with open(html_path, "r", encoding="utf-8") as fh:
                html_txt = fh.read()
            self.assertIn("requestMIDIAccess", html_txt)
            self.assertIn("FM1 LIVE SYNTH", html_txt)

            # Reject invalid MIDI file cleanly with exit status 2
            bad_mid = os.path.join(tmp, "bad.mid")
            with open(bad_mid, "wb") as fh:
                fh.write(b"NOT_A_MIDI_FILE_AT_ALL")
            proc_bad = subprocess.run(
                [sys.executable, "-B", script, "midi", bad_mid, "--no-wav"],
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(proc_bad.returncode, 2)
            self.assertIn("error:", proc_bad.stderr)


if __name__ == "__main__":
    unittest.main()
