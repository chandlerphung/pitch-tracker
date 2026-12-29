import csv
import runpy
import subprocess
import sys
import types
from pathlib import Path

import numpy as np
import pytest

from pitch_tracker.debug_capture import Chunk, DebugCapture, explain, save_capture
from pitch_tracker.detector import detect_pitch
from pitch_tracker.live import BLOCK_SIZE, LiveTracker
from pitch_tracker.tone import make_tone
from test_live import wait_until

RATE = 48000
HOP = 1024


def chunk(seconds, pitch=220.0, dropped=0, problems=0, arrived=None, samples=None):
    samples = make_tone(220, 0.1, RATE)[:2048] if samples is None else samples
    arrived = 500 + seconds if arrived is None else arrived
    return Chunk(seconds, pitch, "A3", arrived, dropped, problems, samples)


def save(chunks, folder):
    path = save_capture(chunks, RATE, "Test API", HOP, folder)
    with open(path, newline="", encoding="utf-8") as file:
        return path, list(csv.DictReader(file))


def test_old_chunks_are_removed():
    capture = DebugCapture(seconds_kept=10)
    for second in range(30):
        capture.add(chunk(second))
    assert [c.seconds for c in capture.copy()] == list(range(19, 30))


def test_saved_samples_are_exactly_what_the_detector_received(tmp_path, monkeypatch):
    received = []

    def spy(samples, sample_rate):
        received.append(np.array(samples))
        return detect_pitch(samples, sample_rate)

    monkeypatch.setattr("pitch_tracker.live.detect_pitch", spy)
    capture = DebugCapture()

    def on_shown(times, pitch):
        capture.add(chunk(tracker.chunk_time, pitch, samples=tracker.latest_chunk))

    tracker = LiveTracker(RATE, lambda pitch, note: None, on_shown=on_shown)
    # The microphone sends 32-bit samples.
    sound = make_tone(220, 1, RATE)[: 20 * BLOCK_SIZE].astype("float32")
    for block in sound.reshape(-1, BLOCK_SIZE):
        tracker.add_block(block)
    tracker.start()
    wait_until(lambda: len(capture.copy()) == 4)
    tracker.stop()

    path, rows = save(capture.copy(), tmp_path)
    saved = np.load(path.with_suffix(".npz"))
    np.testing.assert_array_equal(saved["samples"], received)
    assert saved["sample_rate"] == RATE
    assert {row["matches_detector"] for row in rows} == {"True"}


def test_gaps_and_lost_sound_are_in_the_right_rows(tmp_path):
    hop = HOP / RATE
    chunks = [
        chunk(1.0),
        chunk(1.0 + hop),
        chunk(1.5, dropped=8),
        chunk(1.5 + hop, dropped=8, problems=1),
        # The clock moved on 100 ms more than the sound did, and nothing was reported.
        chunk(1.5 + 2 * hop, dropped=8, problems=1, arrived=500 + 1.6 + 2 * hop),
    ]
    _, rows = save(chunks, tmp_path)
    assert [row["gap_ms"] for row in rows] == ["", "", "457.3", "", ""]
    assert [row["new_dropped_blocks"] for row in rows] == ["0", "0", "8", "0", "0"]
    assert [row["new_audio_problems"] for row in rows] == ["0", "0", "0", "1", "0"]
    assert [float(row["clock_ahead_of_sound_ms"]) for row in rows] == [0, 0, 0, 0, 100]


def test_a_pitch_the_scores_do_not_explain_is_marked(tmp_path):
    _, rows = save([chunk(1.0, pitch=220.0), chunk(1.02, pitch=110.0)], tmp_path)
    assert [row["matches_detector"] for row in rows] == ["True", "False"]


def test_explanation_agrees_with_the_detector():
    rng = np.random.default_rng(0)
    sounds = [np.zeros(2048), rng.normal(0, 0.2, 2048), 0.001 * make_tone(220)[:2048]]
    for pitch in [75, 110, 233.7, 440, 1046.5]:
        voice = make_tone(pitch) + 2 * make_tone(2 * pitch) + make_tone(3 * pitch)
        sounds += [voice[:2048], voice[:2048] + rng.normal(0, 0.3, 2048)]
    for sound in sounds:
        assert explain(sound, 44100).pitch == detect_pitch(sound, 44100)

    why = explain(make_tone(441)[:2048], 44100)
    assert why.chosen == 100
    assert why.scores[100] == pytest.approx(1, abs=1e-6)


@pytest.mark.parametrize("options, debug", [([], False), (["--debug"], True)])
def test_debug_is_off_unless_asked_for(monkeypatch, options, debug):
    calls = []
    fake = types.ModuleType("pitch_tracker.window")
    fake.show_window = lambda audio_system, debug: calls.append(debug)
    monkeypatch.setitem(sys.modules, "pitch_tracker.window", fake)
    monkeypatch.setattr(sys, "argv", ["pitch_tracker", "--window", *options])
    runpy.run_module("pitch_tracker", run_name="__main__")
    assert calls == [debug]


def test_debug_without_window_is_an_error():
    result = subprocess.run(
        [sys.executable, "-m", "pitch_tracker", "--live", "--debug"],
        cwd=Path(__file__).parent.parent, capture_output=True, text=True,
    )
    assert result.returncode == 2
    assert "--debug only works with --window" in result.stderr
