"""Runs the real player, sync and window against simulated headphones that pause at the start."""

import random
import sys
import time
import types

import numpy as np
import pytest

from pitch_tracker.latency import BlockTimes
from pitch_tracker.melody import Note
from pitch_tracker.music_sync import MusicSync
from pitch_tracker.pitch_line import Result
from test_window import make_window  # noqa: F401 (a fixture)

RATE = 48000
BLOCK = 480       # samples the headphones ask for at a time
MIC_CHUNK = 1024
MIC_STARTED = 100.0


class Simulation:
    """Steps through time 10 ms at a time. The music is numbered, so its position can be read."""

    def __init__(self, window, player, sync, clock, pauses):
        self.window, self.player, self.sync, self.clock = window, player, sync, clock
        self.pauses = pauses        # (start, end) in seconds since the headphones started
        self.random = random.Random(1)
        self.mic_chunks = 0
        self.steps = 0
        self.first_heard_at = None  # when the first block of the song was asked for
        self.song_began = None      # when the song started, worked out from its newest block
        self.shown = []             # (time, song time on screen)

    def run(self, seconds):
        for _ in range(round(seconds * 100)):
            self.steps += 1
            passed = self.steps / 100
            self.clock.now = MIC_STARTED + passed
            if not any(start <= passed < end for start, end in self.pauses):
                self.ask_for_music()
            while (self.mic_chunks + 2) * MIC_CHUNK / RATE <= passed:
                self.mic_chunks += 1
                end = (self.mic_chunks + 1) * MIC_CHUNK / RATE
                self.sync.heard(BlockTimes(0.0, MIC_STARTED + end), end)
                self.window.results.put(Result(end, None, None))
            if self.steps % 3 == 0:
                self.window.refresh()
                self.shown.append((self.clock.now, self.window.song_now))

    def ask_for_music(self):
        plays_at = self.clock.now + 0.01
        # Reported times are uneven by a few milliseconds on real headphones.
        reported = plays_at + self.random.uniform(-0.002, 0.002)
        out = np.zeros((BLOCK, 2), np.int16)
        self.player._fill(
            out, BLOCK, types.SimpleNamespace(outputBufferDacTime=reported),
            types.SimpleNamespace(output_underflow=False),
        )
        if out[0, 0]:
            if self.first_heard_at is None:
                self.first_heard_at = self.clock.now
            self.song_began = plays_at - (int(out[0, 0]) - 1) * BLOCK / RATE

    def error_ms(self):
        """How far the bars are from the music."""
        return 1000 * (self.window.song.music_start - (self.song_began - MIC_STARTED))


@pytest.fixture
def simulate(make_window, monkeypatch):  # noqa: F811
    def make(*pauses):
        stream = types.SimpleNamespace(active=True, abort=lambda: None)
        fake = sys.modules["sounddevice"]
        fake.PortAudioError = OSError
        fake.OutputStream = lambda **settings: stream
        monkeypatch.delitem(sys.modules, "pitch_tracker.player", raising=False)
        from pitch_tracker.player import MusicPlayer

        numbers = np.repeat(np.arange(1, 1001, dtype=np.int16), BLOCK)
        player = MusicPlayer(
            np.stack([numbers, numbers], axis=1), {"index": 0, "default_samplerate": float(RATE)}
        )
        sync = MusicSync(256 / RATE, RATE)
        window = make_window([Note(0, 30, 57)], player=player, sync=sync)
        window.song.waits_for_music = True
        clock = types.SimpleNamespace(now=MIC_STARTED)
        monkeypatch.setattr(time, "perf_counter", lambda: clock.now)
        return Simulation(window, player, sync, clock, pauses)

    yield make
    sys.modules.pop("pitch_tracker.player", None)


@pytest.mark.parametrize("pause", [0, 0.65, 1.5])
def test_bars_line_up_with_the_music_after_a_pause_at_the_start(simulate, pause):
    simulation = simulate((0.03, 0.03 + pause))
    simulation.run(6)
    assert simulation.window.error is None
    assert abs(simulation.error_ms()) < 2


@pytest.mark.parametrize("pause", [0, 0.65, 1.5])
def test_countdown_waits_for_the_pause_to_end(simulate, pause):
    simulation = simulate((0.03, 0.03 + pause))
    simulation.run(6)
    moved = [when for when, song_now in simulation.shown if song_now > -3]
    assert moved[0] >= MIC_STARTED + 0.03 + pause
    # Once it starts, the countdown never jumps back.
    times = [song_now for _, song_now in simulation.shown]
    assert times == sorted(times)


def test_headphones_without_a_pause_start_after_about_a_second(simulate):
    simulation = simulate()
    simulation.run(0.9)
    assert simulation.window.graph.message == "Getting your headphones ready..."
    assert simulation.window.graph.countdown is None
    simulation.run(2)
    assert 1 <= simulation.first_heard_at - MIC_STARTED < 1.1
    assert simulation.window.graph.message is None
    assert simulation.window.graph.countdown == "2"


def test_pause_late_in_the_first_second_restarts_the_wait(simulate):
    simulation = simulate((0.8, 1.45))
    simulation.run(6)
    assert simulation.first_heard_at >= MIC_STARTED + 1.45 + 0.99
    assert abs(simulation.error_ms()) < 2


def test_headphones_that_never_settle_are_a_clear_error(simulate):
    simulation = simulate(*[(n / 2, n / 2 + 0.1) for n in range(40)])
    simulation.run(9.9)
    assert simulation.window.error is None
    simulation.run(1)
    assert "did not play steadily within 10 s" in str(simulation.window.error)
    assert simulation.first_heard_at is None
