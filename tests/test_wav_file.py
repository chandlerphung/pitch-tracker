import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

from pitch_tracker.notes import nearest_note
from pitch_tracker.tone import make_tone
from pitch_tracker.tracker import split_into_chunks, track_pitch
from pitch_tracker.wav_file import read_wav

PROJECT = Path(__file__).parent.parent


def write_wav(path, samples, sample_rate=44100, channels=1, sample_bytes=2):
    with wave.open(str(path), "wb") as file:
        file.setnchannels(channels)
        file.setsampwidth(sample_bytes)
        file.setframerate(sample_rate)
        file.writeframes((np.asarray(samples) * 32767).astype("<i2").tobytes())


def run_app(*args):
    return subprocess.run(
        [sys.executable, "-m", "pitch_tracker", *map(str, args)],
        cwd=PROJECT, capture_output=True, text=True,
    )


@pytest.mark.parametrize("sample_rate", [44100, 48000])
def test_silence_then_a3_then_b3(tmp_path, sample_rate):
    path = tmp_path / "notes.wav"
    sections = [
        (None, np.zeros(sample_rate)),
        ("A3", make_tone(220, 1, sample_rate)),
        ("B3", make_tone(246.94, 1, sample_rate)),
    ]
    write_wav(path, np.concatenate([sound for _, sound in sections]), sample_rate)

    results = track_pitch(*read_wav(path))

    for second, (expected, _) in enumerate(sections):
        # Only chunks that fit entirely inside this one-second section.
        last_start = second + 1 - 2048 / sample_rate
        pitches = [pitch for time, pitch in results if second <= time <= last_start]
        assert len(pitches) > 20
        assert {pitch and nearest_note(pitch)[0] for pitch in pitches} == {expected}


def test_chunk_length_and_spacing():
    chunks = split_into_chunks(np.arange(10000))
    assert [start for start, _ in chunks] == [0, 1024, 2048, 3072, 4096, 5120, 6144, 7168]
    for start, chunk in chunks:
        assert len(chunk) == 2048
        assert chunk[0] == start


def test_chunk_size_and_hop_can_be_changed():
    chunks = split_into_chunks(np.arange(10), size=4, hop=3)
    assert [list(chunk) for _, chunk in chunks] == [[0, 1, 2, 3], [3, 4, 5, 6], [6, 7, 8, 9]]


@pytest.mark.parametrize("length", [0, 100, 2047])
def test_short_file_does_not_crash(tmp_path, length):
    path = tmp_path / "short.wav"
    write_wav(path, np.zeros(length))
    result = run_app("--file", path)
    assert result.returncode == 0
    assert "too short" in result.stdout


def test_stereo_is_averaged(tmp_path):
    path = tmp_path / "stereo.wav"
    write_wav(path, [0.5, 0.25, -0.5, 0], channels=2)
    samples, sample_rate = read_wav(path)
    assert sample_rate == 44100
    assert samples == pytest.approx([0.375, -0.25], abs=0.001)


@pytest.mark.parametrize("options, message", [
    ({"sample_bytes": 3}, "16-bit"),
    ({"channels": 3}, "mono or stereo"),
])
def test_unsupported_wav_is_a_clear_error(tmp_path, options, message):
    path = tmp_path / "unsupported.wav"
    write_wav(path, np.zeros(18), **options)
    with pytest.raises(ValueError, match=message):
        read_wav(path)


@pytest.mark.parametrize("content", [b"", b"this is not a sound file"])
def test_non_wav_file_is_a_clear_error(tmp_path, content):
    path = tmp_path / "fake.wav"
    path.write_bytes(content)
    with pytest.raises(ValueError, match="Not a supported WAV file"):
        read_wav(path)


def test_sample_rate_too_high_is_a_clear_error():
    with pytest.raises(ValueError, match="too short at 192000 Hz"):
        track_pitch(np.zeros(4096), 192000)


def test_file_command_prints_one_line_per_chunk(tmp_path):
    path = tmp_path / "a3.wav"
    write_wav(path, np.concatenate([np.zeros(4096), make_tone(220, 0.2)]))
    lines = run_app("--file", path).stdout.splitlines()
    assert len(lines) == 11
    assert lines[0].split() == ["0.00s", "no", "note"]
    assert lines[-1].split()[0] == "0.23s"
    assert lines[-1].split()[-1] == "A3"


def test_missing_file_is_reported_without_a_traceback(tmp_path):
    result = run_app("--file", tmp_path / "missing.wav")
    assert result.returncode == 2
    assert "No such file" in result.stderr
    assert "Traceback" not in result.stderr


def test_tone_command_still_works():
    assert "A4" in run_app(440).stdout


def test_frequency_and_file_together_is_an_error():
    assert "not both" in run_app(440, "--file", "a.wav").stderr
