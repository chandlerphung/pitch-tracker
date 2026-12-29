import subprocess
import types
import wave

import mido
import numpy as np
import pytest

from pitch_tracker import synth
from pitch_tracker.detector import detect_pitch

RATE = 48000


@pytest.fixture
def fluidsynth(monkeypatch, tmp_path):
    """Stands in for FluidSynth: writes the sound it is given, and notes how it was run."""
    soundfont = tmp_path / "test.sf2"
    soundfont.touch()
    fake = types.SimpleNamespace(
        command=None, code=0, error="", sound=np.array([[1, 2], [3, 4]], np.int16)
    )

    def run(command, **options):
        fake.command = command
        if fake.sound is not None:
            with wave.open(command[command.index("-F") + 1], "wb") as file:
                file.setnchannels(2)
                file.setsampwidth(2)
                file.setframerate(RATE)
                file.writeframes(fake.sound.tobytes())
        assert mido.MidiFile(command[-1]).ticks_per_beat == 480
        return subprocess.CompletedProcess(command, fake.code, "", fake.error)

    monkeypatch.setattr(synth, "SOUNDFONT", soundfont)
    monkeypatch.setattr(synth.shutil, "which", lambda name: "fluidsynth.exe")
    monkeypatch.setattr(synth.subprocess, "run", run)
    return fake


def test_render_returns_the_sound_and_leaves_no_files(fluidsynth):
    sound = synth.render(mido.MidiFile(), 48000.0)
    assert sound.tolist() == [[1, 2], [3, 4]]
    command = fluidsynth.command
    assert command[command.index("-r") + 1] == "48000"
    assert not synth.Path(command[-1]).parent.exists()


@pytest.mark.parametrize("code, error, sound, message", [
    (1, "bad soundfont", None, "bad soundfont"),
    (0, "", None, "gave no reason"),
    (0, "", np.zeros((9, 2), np.int16), "only silence"),
])
def test_failed_render_is_a_clear_error(fluidsynth, code, error, sound, message):
    fluidsynth.code, fluidsynth.error, fluidsynth.sound = code, error, sound
    with pytest.raises(OSError, match=message):
        synth.render(mido.MidiFile(), RATE)


def test_fluidsynth_taking_too_long_is_a_clear_error(fluidsynth, monkeypatch):
    def run(command, **options):
        raise subprocess.TimeoutExpired(command, options["timeout"])

    monkeypatch.setattr(synth.subprocess, "run", run)
    with pytest.raises(OSError, match="did not finish"):
        synth.render(mido.MidiFile(), RATE)


def test_missing_program_or_soundfont_is_a_clear_error(fluidsynth, monkeypatch, tmp_path):
    monkeypatch.setattr(synth, "SOUNDFONT", tmp_path / "missing.sf2")
    with pytest.raises(ValueError, match="needs a SoundFont"):
        synth.find_synth()
    monkeypatch.setattr(synth.shutil, "which", lambda name: None)
    with pytest.raises(ValueError, match="needs FluidSynth"):
        synth.find_synth()


def test_countdown_plays_the_first_note_once_then_the_song():
    song = np.full((RATE, 2), 100, np.int16)
    sound = synth.add_countdown(song, 57, RATE)
    assert len(sound) == 4 * RATE
    cue = sound[RATE // 2 : 3 * RATE // 2]
    assert detect_pitch(cue[10_000:12_048, 0], RATE) == pytest.approx(220, rel=0.005)
    assert np.abs(cue).max() == pytest.approx(0.2 * 32767, abs=2)
    assert not sound[: RATE // 2].any()
    assert not sound[3 * RATE // 2 : 3 * RATE].any()
    assert sound[3 * RATE :].all()


@pytest.mark.parametrize("loudest", [50, 32767, -32768])
def test_every_song_is_scaled_to_the_same_volume(loudest):
    song = np.array([[loudest, 0], [loudest // 2, 0]], np.int16)
    scaled = synth.add_countdown(song, 60, RATE)[3 * RATE :]
    assert abs(int(scaled[0, 0])) == pytest.approx(16384, abs=1)
    assert scaled[1, 0] / scaled[0, 0] == pytest.approx(0.5, abs=0.001)
