import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from pitch_tracker.pitch_line import PitchLine, Result, ResultsQueue, axis_labels

HOP = 0.02


def line_of(pitches, start=0.0, line=None):
    line = line or PitchLine(HOP, seconds_shown=10)
    for n, pitch in enumerate(pitches):
        line.add(Result(start + n * HOP, pitch, None))
    return line


def height(pitch):
    return line_of([pitch]).points()[1][0]


def test_no_note_leaves_a_gap():
    seconds, heights = line_of([220, 220, None, None, 220]).points()
    assert np.isnan(heights).tolist() == [False, False, True, True, False]
    assert seconds == pytest.approx([-0.08, -0.06, -0.04, -0.02, 0])


def test_lost_sound_leaves_a_gap():
    line = line_of([220, 220])
    line_of([220, 220], start=0.5, line=line)
    seconds, heights = line.points()
    assert np.isnan(heights).tolist() == [False, False, True, False, False]
    assert np.all(np.diff(seconds) > 0)


def test_steady_results_have_no_gap():
    assert not np.isnan(line_of([220] * 400).points()[1]).any()


def test_old_points_drop_off():
    line = line_of([220] * 1000)  # 20 seconds
    seconds, heights = line.points()
    assert seconds[-1] == 0
    assert seconds[0] == pytest.approx(-10, abs=HOP)
    assert len(seconds) == len(heights) == pytest.approx(501, abs=1)

    # Silence keeps the line moving, until the last note has gone too.
    line_of([None] * 502, start=20.0, line=line)
    assert np.isnan(line.points()[1]).all()


@pytest.mark.parametrize("pitch", [82.41, 110, 233.7, 440, 523.25])
def test_an_octave_is_the_same_height_anywhere(pitch):
    assert height(2 * pitch) - height(pitch) == pytest.approx(12)


def test_line_shows_the_exact_pitch():
    # 30 cents above A3, which is note number 57.
    assert height(220 * 2 ** (30 / 1200)) == pytest.approx(57.3)


def test_empty_line():
    seconds, heights = PitchLine(HOP).points()
    assert len(seconds) == len(heights) == 0


def test_axis_runs_from_c2_to_c6_in_natural_notes():
    labels = axis_labels()
    assert labels[0] == (36, "C2")
    assert labels[-1] == (84, "C6")
    assert [name for _, name in labels[:8]] == ["C2", "D2", "E2", "F2", "G2", "A2", "B2", "C3"]


def test_full_results_queue_drops_the_oldest():
    results = ResultsQueue(size=3)
    for n in range(5):
        results.put(Result(n, 220, "A3"))
    assert [result.seconds for result in results.take_all()] == [2, 3, 4]
    assert results.dropped == 2
    assert results.take_all() == []


def test_results_queue_holds_512():
    results = ResultsQueue()
    for n in range(512):
        results.put(Result(n, 220, "A3"))
    assert results.dropped == 0
    results.put(Result(512, 220, "A3"))
    assert results.dropped == 1
    assert [result.seconds for result in results.take_all()] == list(range(1, 513))


def test_longest_wait_and_when_it_began():
    now = 100.0
    results = ResultsQueue(clock=lambda: now)
    results.start()
    for now in (100.05, 100.10, 102.00, 102.05, 102.95):
        results.take_all()
    assert results.longest_wait == pytest.approx(1.9)
    assert results.longest_wait_at == pytest.approx(0.1)


def test_longest_wait_includes_the_start_and_the_end():
    now = 100.0
    results = ResultsQueue(clock=lambda: now)
    results.start()
    now = 100.5
    results.take_all()
    assert (results.longest_wait, results.longest_wait_at) == (0.5, 0)
    now = 103.5
    results.note_collection()
    assert (results.longest_wait, results.longest_wait_at) == (3, 0.5)


def test_collecting_works_without_timing():
    results = ResultsQueue()
    results.take_all()
    assert (results.longest_wait, results.longest_wait_at) == (0, 0)


def run_python(*args):
    return subprocess.run(
        [sys.executable, *args], cwd=Path(__file__).parent.parent, capture_output=True, text=True,
    )


def test_other_modes_do_not_import_the_window_packages():
    result = run_python("-c", (
        "import runpy, sys; import pitch_tracker.pitch_line; sys.argv = ['pitch_tracker', '440'];"
        "runpy.run_module('pitch_tracker', run_name='__main__');"
        "sys.exit(any(name in sys.modules for name in ['PySide6', 'pyqtgraph', 'sounddevice']))"
    ))
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("extra", [["440"], ["--file", "voice.wav"], ["--live"]])
def test_window_cannot_be_combined(extra):
    result = run_python("-m", "pitch_tracker", "--window", *extra)
    assert result.returncode == 2
    assert "--window cannot be combined" in result.stderr
