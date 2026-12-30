import importlib
import random
import runpy
import sys
import types

import numpy as np
import pytest

from pitch_tracker import synth
from pitch_tracker.latency import BlockTimes
from pitch_tracker.melody import Note
from pitch_tracker.music_sync import MusicSync
from pitch_tracker.song_view import SongView
from test_melody import note, save

RATE = 48000
OUTPUT = {"index": 7, "name": "headphones", "default_samplerate": float(RATE)}


class FakeStream:
    def __init__(self, **settings):
        self.settings = settings
        self.active = False
        self.closed = False

    def start(self):
        self.active = True

    def abort(self):
        self.active = False

    def close(self):
        self.active = False
        self.closed = True


@pytest.fixture
def player_module(monkeypatch):
    fake = types.ModuleType("sounddevice")
    fake.PortAudioError = type("PortAudioError", (Exception,), {})
    fake.OutputStream = FakeStream
    fake.systems = [
        {"name": "MME", "default_output_device": 3},
        {"name": "Windows WASAPI", "default_output_device": 7},
    ]
    fake.query_hostapis = lambda: fake.systems
    fake.query_devices = lambda number: {**OUTPUT, "index": number}
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    sys.modules.pop("pitch_tracker.player", None)
    # "from pitch_tracker import player" could return an old copy, loaded with another test's fake.
    player = importlib.import_module("pitch_tracker.player")

    yield player
    # Otherwise later tests would get the copy that imported the fake.
    sys.modules.pop("pitch_tracker.player", None)


def fill(player, frames, when=0.0, underflow=False):
    """Do what the audio system does: ask for one block."""
    out = np.full((frames, 2), 99, np.int16)  # old sound left in the driver's buffer
    player._fill(
        out, frames, types.SimpleNamespace(outputBufferDacTime=when),
        types.SimpleNamespace(output_underflow=underflow),
    )
    return out


def test_plays_every_sample_once_then_silence(player_module):
    sound = np.arange(1, 21, dtype=np.int16).reshape(10, 2)
    player = player_module.MusicPlayer(sound, OUTPUT)
    player.begin()
    played = np.concatenate([fill(player, 4) for _ in range(4)])
    assert played.tolist() == sound.tolist() + [[0, 0]] * 6
    assert player.stream.settings["device"] == 7


def test_plays_silence_until_told_to_begin(player_module):
    player = player_module.MusicPlayer(np.full((8, 2), 5, np.int16), OUTPUT)
    assert not fill(player, 4, when=1.0).any()
    assert not fill(player, 4, when=2.0).any()
    player.begin()
    assert fill(player, 4, when=3.0).all()
    assert player.began_at == 8
    assert player.timings == [(0, 1.0), (4, 2.0), (8, 3.0)]


def test_output_problems_are_counted(player_module):
    player = player_module.MusicPlayer(np.zeros((100, 2), np.int16), OUTPUT)
    for underflow in (False, True, False, True):
        fill(player, 10, underflow=underflow)
    assert player.problems == 2


def test_timestamps_are_kept_only_for_the_start(player_module):
    player = player_module.MusicPlayer(np.zeros((10, 2), np.int16), OUTPUT)
    player.begin()
    for block in range(300):
        fill(player, 480, when=5 + block / 100)
    assert player.timings[:2] == [(0, 5), (480, 5.01)]
    assert len(player.timings) == 100


def test_stopped_output_is_an_error_and_the_stream_is_always_closed(player_module):
    player = player_module.MusicPlayer(np.zeros((10, 2), np.int16), OUTPUT)
    with pytest.raises(OSError, match="music stopped"):
        with player.playing():
            player.check()
            player.stop()
            player.check()
    assert player.stream.closed


def test_uses_the_default_wasapi_output_or_explains_why_not(player_module):
    assert player_module.find_output()["index"] == 7
    player_module.sd.systems[1]["default_output_device"] = -1
    with pytest.raises(ValueError, match="no default headphones"):
        player_module.find_output()
    del player_module.sd.systems[1]
    with pytest.raises(ValueError, match="not available"):
        player_module.find_output()


def mic_times(sync, started=100.0, chunks=50, jitter=0.0, bad=False):
    """The microphone starts at the given clock time and sends one chunk per 1024 samples."""
    rng = random.Random(1)
    for chunk in range(chunks):
        end = (2048 + 1024 * chunk) / RATE
        captured = started + end - 256 / RATE + rng.uniform(-jitter, jitter)
        arrived = started + end + 0.01
        sync.heard(BlockTimes(0.0 if bad else captured, arrived), end)


def music_timings(started=100.7, late=()):
    return [
        (480 * n, started + n / 100 + (0.05 if n in late else 0)) for n in range(100)
    ]


def make_sync():
    return MusicSync(256 / RATE, RATE)


def test_finds_the_music_in_the_microphones_time():
    sync = make_sync()
    mic_times(sync)
    assert sync.music_start(music_timings()) == pytest.approx(0.7)


def test_music_can_start_just_before_the_microphones_first_sound():
    # Seen on a real computer: the mic took about 40 ms to send anything.
    sync = make_sync()
    mic_times(sync)
    assert sync.music_start(music_timings(started=99.96)) == pytest.approx(-0.04)


def test_uneven_timestamps_barely_matter():
    sync = make_sync()
    mic_times(sync, jitter=0.004)
    assert sync.music_start(music_timings(late={0, 5, 6, 40})) == pytest.approx(0.7, abs=0.002)


def test_wrong_capture_times_fall_back_to_arrival_times():
    sync = make_sync()
    mic_times(sync, bad=True)
    assert sync.music_start(music_timings()) == pytest.approx(0.69)


@pytest.mark.parametrize("late, steady", [((), True), (range(50, 200), False)])
def test_steady_means_a_full_second_without_a_pause(late, steady):
    sync = make_sync()
    timings = [(480 * n, 5 + n / 100 + (0.65 if n in late else 0)) for n in range(120)]
    assert not sync.is_steady([])
    assert not sync.is_steady(timings[:50])
    assert sync.is_steady(timings) is steady


def test_block_after_a_long_pause_is_not_steady_on_its_own():
    before = [(480 * n, n / 100) for n in range(90)]
    after = [(480 * n, n / 100 + 1.5) for n in range(90, 200)]
    assert not make_sync().is_steady(before + after[:20])
    assert make_sync().is_steady(before + after)


def test_unknown_until_both_sides_have_reported():
    sync = make_sync()
    assert sync.music_start(music_timings()) is None
    mic_times(sync)
    assert sync.music_start([]) is None


def test_missing_output_times_are_a_clear_error():
    sync = make_sync()
    mic_times(sync)
    with pytest.raises(OSError, match="did not report"):
        sync.music_start([(480 * n, 0.0) for n in range(100)])


def test_countdown_waits_for_the_music_then_bars_line_up_with_it():
    view = SongView([Note(0, 1, 60)], waits_for_music=True)
    view.clock.heard(0.05, 100.0)
    assert view.now(100.0) == -3
    view.clock.heard(1.0, 101.0)
    assert view.now(101.0) == -3
    view.music_start = 0.7
    # The song itself starts 3 s after the music's countdown does.
    assert view.song_time(3.7) == pytest.approx(0)
    assert view.voice_time(4.2) == pytest.approx(0.5)
    view.music_start = 1.5  # still on its way to the headphones
    assert view.now(101.0) == -3


@pytest.fixture
def song(tmp_path):
    return str(save(tmp_path / "song.mid", note(60, 0, 1), note(48, 0, 2, channel=1)))


@pytest.fixture
def app(monkeypatch):
    """Runs the command line with a fake window, and returns the options the window got."""
    calls = []
    fake = types.ModuleType("pitch_tracker.window")
    fake.show_window = lambda *args, **options: calls.append(options)
    monkeypatch.setitem(sys.modules, "pitch_tracker.window", fake)

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["pitch_tracker", *args])
        runpy.run_module("pitch_tracker", run_name="__main__")
        return calls[-1]

    return run


def heard_notes(midi):
    return [[m.note for m in t if m.type == "note_on" and m.velocity] for t in midi.tracks]


def test_play_gives_the_window_the_backing_music(app, song, monkeypatch):
    monkeypatch.setattr(synth, "find_synth", lambda: None)
    play = ["--window", "--melody", song, "--track", "1", "--transpose", "-2",
            "--audio-system", "wasapi", "--play"]
    assert heard_notes(app(*play)["backing"]) == [[], [46]]
    assert heard_notes(app(*play, "--keep-melody")["backing"]) == [[58], [46]]


def test_without_play_the_window_is_called_as_before(app, song):
    options = app("--window", "--melody", song, "--track", "1")
    assert set(options) == {"debug", "melody", "voice_delay", "title"}


@pytest.mark.parametrize("options, message", [
    (["--play"], "--play only works with --window and --melody"),
    (["--window", "--play"], "--play only works with --window and --melody"),
    (["--melody", "SONG", "--play"], "--play only works with --window and --melody"),
    (["--window", "--melody", "SONG", "--play"], "--play needs --audio-system wasapi"),
    (["--window", "--melody", "SONG", "--play", "--audio-system", "mme"], "--play needs"),
    (["--window", "--melody", "SONG", "--keep-melody"], "--keep-melody only works with --play"),
])
def test_wrong_options_are_errors(app, song, capsys, options, message):
    with pytest.raises(SystemExit):
        app(*[song if option == "SONG" else option for option in options])
    assert message in capsys.readouterr().err


def test_missing_fluidsynth_is_reported_before_the_window_opens(app, song, monkeypatch, capsys):
    monkeypatch.setattr(synth.shutil, "which", lambda name: None)
    with pytest.raises(SystemExit):
        app("--window", "--melody", song, "--track", "1", "--audio-system", "wasapi", "--play")
    assert "needs FluidSynth" in capsys.readouterr().err
