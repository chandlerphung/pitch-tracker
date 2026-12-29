import random
import runpy
import subprocess
import sys
import types
from pathlib import Path

import numpy as np
import pytest

from pitch_tracker.melody import Note
from pitch_tracker.pitch_line import PitchLine, Result, axis_labels
from pitch_tracker.song_view import MicClock, SongView, countdown_text

SONG = [Note(0, 1, 60), Note(1, 3, 67), Note(8, 9, 62)]
PROJECT = Path(__file__).parent.parent
TWINKLE = str(PROJECT / "songs" / "twinkle.mid")


def started(voice_delay=0.0, first=0.05):
    """A view whose first result has arrived, at computer time 100."""
    view = SongView(SONG, voice_delay)
    view.clock.heard(first, 100.0)
    return view


def test_bars_have_the_right_place_width_and_height():
    view = started()
    assert view.bars(0) == [(0, 1, 60), (1, 3, 67)]
    assert view.bars(2) == [(-2, -1, 60), (-1, 1, 67)]


def test_only_bars_in_view_are_drawn():
    view = started()
    assert [number for _, _, number in view.bars(3.0)] == [60, 67]  # the third is 5 s away
    assert [number for _, _, number in view.bars(3.1)] == [60, 67, 62]
    assert [number for _, _, number in view.bars(6.1)] == [67, 62]
    # A note only partly in view keeps its real width.
    assert view.bars(7)[0] == (-6, -4, 67)


def test_song_starts_after_a_countdown():
    view = SongView(SONG)
    assert view.now(99.0) == -3  # nothing heard yet
    view.clock.heard(0.05, 100.0)
    assert view.now(100.0) == pytest.approx(-3)
    assert view.song_time(3.05) == pytest.approx(0)
    assert [countdown_text(now) for now in (-3, -2.1, -2, -1.5, -1, -0.01, 0, 5)] == [
        "3", "3", "2", "2", "1", "1", None, None,
    ]


def test_song_stops_one_second_after_the_last_note():
    view = started(voice_delay=0.2)
    view.clock.heard(60.0, 160.0)
    assert view.now(160.0) == pytest.approx(9 + 1 + 0.2)


def test_voice_lines_up_with_the_song():
    # Sung exactly as the second note starts, at song time 1, and seen half a second later.
    view = started()
    x, heights = view.voice(np.array([4.05]), np.array([67.0]), now=1.5)
    assert x == pytest.approx([-0.5])
    assert x[0] == pytest.approx(view.bars(1.5)[1][0])


def test_voice_delay_moves_only_the_voice():
    late, corrected = started(), started(voice_delay=0.2)
    times, heights = np.array([4.05]), np.array([67.0])
    assert late.voice(times, heights, 1.5)[0] - corrected.voice(times, heights, 1.5)[0] == (
        pytest.approx([0.2])
    )
    assert late.bars(1.5) == corrected.bars(1.5)


@pytest.mark.parametrize("voice_delay", [0, 0.15])
def test_voice_is_never_right_of_the_now_line(voice_delay):
    view = started(voice_delay)
    times = np.linspace(0, 10, 500)
    x, heights = view.voice(times, np.full(500, 60.0), now=1.0)
    assert 0 < len(x) == len(heights) < 500
    assert x.max() <= 0


def test_voice_keeps_its_gaps():
    line = PitchLine(0.02)
    for n, pitch in enumerate([220, None, 220]):
        line.add(Result(3 + n * 0.02, pitch, None))
    _, heights = started().voice(*line.timed_points(), now=1.0)
    assert np.isnan(heights).tolist() == [False, True, False]


def test_empty_voice():
    x, heights = started().voice(*PitchLine(0.02).timed_points(), now=0)
    assert len(x) == len(heights) == 0


def test_song_and_voice_do_not_drift_over_five_minutes():
    rng = random.Random(0)
    clock = MicClock()
    # The mic runs 0.1% fast, far worse than real hardware, and sends five blocks at once.
    mic_speed = 1.001
    burst = 5 * 256 / 44100
    hop = 1024 / 44100
    computer = 0.0
    errors, steps = [], []
    previous = None
    while computer < 300:
        computer += rng.uniform(0.025, 0.045)
        sound = int(computer * mic_speed / burst) * burst
        if sound >= 2 * hop:
            clock.heard(int(sound / hop) * hop, computer)
        shown = clock.now(computer)
        if shown is not None:
            errors.append(shown - computer * mic_speed)
            if previous is not None:
                steps.append((shown - previous[0]) / (computer - previous[1]))
            previous = (shown, computer)
    # Timed separately, the song and the voice would be 0.3 s apart by now.
    assert max(abs(error) for error in errors) < 0.08
    assert np.mean(errors[-500:]) == pytest.approx(np.mean(errors[100:600]), abs=0.01)
    # Scrolling stays close to an even speed, and never runs backwards.
    assert min(steps) >= 0
    assert np.percentile(steps, 1) > 0.8 and np.percentile(steps, 99) < 1.2


def test_song_waits_when_sound_stops():
    clock = MicClock()
    clock.heard(1.0, 10.0)
    clock.now(10.0)
    stopped = [clock.now(10 + n * 0.03) for n in range(1, 100)]
    assert stopped[-1] == stopped[-2] <= 1.25
    # Sound returns, with the sample count carrying on from where it was.
    clock.heard(1.02, 13.0)
    assert stopped[-1] <= clock.now(13.0) < 1.3


def test_song_jumps_forward_after_dropped_blocks():
    clock = MicClock()
    clock.heard(1.0, 10.0)
    clock.now(10.0)
    clock.heard(3.0, 10.03)
    assert clock.now(10.03) == pytest.approx(3.0)


def test_axis_is_zoomed_to_the_melody():
    assert started().note_range() == (55, 72)
    names = [name for _, name in axis_labels(55, 72)]
    assert names == ["G3", "A3", "B3", "C4", "D4", "E4", "F4", "G4", "A4", "B4", "C5"]


@pytest.fixture
def window_calls(monkeypatch):
    calls = []
    fake = types.ModuleType("pitch_tracker.window")
    fake.show_window = lambda *args, **options: calls.append((args, options))
    monkeypatch.setitem(sys.modules, "pitch_tracker.window", fake)

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["pitch_tracker", *args])
        runpy.run_module("pitch_tracker", run_name="__main__")
        return calls

    return run


def test_every_option_reaches_the_window(window_calls):
    ((args, options),) = window_calls(
        "--window", "--melody", TWINKLE, "--track", "1", "--transpose", "2",
        "--audio-system", "wasapi", "--voice-delay", "150", "--debug",
    )
    assert args == ("wasapi",)
    assert options["debug"] is True
    assert options["voice_delay"] == pytest.approx(0.15)
    assert options["melody"][0].number == 50
    assert len(options["melody"]) == 42


def test_voice_delay_defaults_to_zero(window_calls):
    ((_, options),) = window_calls("--window", "--melody", TWINKLE)
    assert options["voice_delay"] == 0


def test_plain_window_is_called_as_before(window_calls):
    assert window_calls("--window") == [((None,), {"debug": False})]


@pytest.mark.parametrize("options, message", [
    (["--window", "--voice-delay", "100"], "--voice-delay only works with --window and --melody"),
    (["--melody", TWINKLE, "--voice-delay", "100"], "--voice-delay only works with"),
    (["--window", "--melody", TWINKLE, "--voice-delay", "-1"], "between 0 and 1000"),
    (["--window", "--melody", TWINKLE, "--voice-delay", "1001"], "between 0 and 1000"),
    (["--window", "--melody", "missing.mid"], "File not found"),
])
def test_wrong_options_are_errors_before_the_window_opens(options, message):
    result = subprocess.run(
        [sys.executable, "-m", "pitch_tracker", *options],
        cwd=PROJECT, capture_output=True, text=True,
    )
    assert result.returncode == 2
    assert message in result.stderr
