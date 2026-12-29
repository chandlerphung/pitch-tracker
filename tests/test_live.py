import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

from pitch_tracker import live
from pitch_tracker.live import BLOCK_SIZE, ChunkBuilder, LiveTracker
from pitch_tracker.tone import make_tone


def numbered_block(number):
    """A block whose samples count upward, so a chunk shows which sound it holds."""
    return np.arange(number * BLOCK_SIZE, (number + 1) * BLOCK_SIZE, dtype=float)


def wait_until(condition):
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


@pytest.fixture
def make_tracker():
    trackers = []

    def make(on_pitch=lambda pitch, note: None, **options):
        tracker = LiveTracker(48000, on_pitch, **options)
        trackers.append(tracker)
        return tracker

    yield make
    for tracker in trackers:
        if tracker.running:
            tracker.stop()


@pytest.fixture
def chunks(monkeypatch):
    """Collect the chunks sent to the detector instead of detecting pitch."""
    seen = []
    monkeypatch.setattr(live, "detect_pitch", lambda chunk, sample_rate: seen.append(chunk))
    return seen


def assert_unbroken(chunk, first_sample):
    np.testing.assert_array_equal(chunk, np.arange(first_sample, first_sample + 2048))


def test_chunks_overlap_by_half():
    builder = ChunkBuilder()
    found = [chunk for n in range(16) for chunk in builder.add(numbered_block(n))]
    assert len(found) == 3
    for chunk, start in zip(found, [0, 1024, 2048]):
        assert_unbroken(chunk, start)


def test_audio_problem_restarts_the_chunk(make_tracker, chunks):
    tracker = make_tracker()
    for n in range(7):
        tracker.add_block(numbered_block(n))
    # One block short of a full chunk, the driver reports lost sound.
    for n in range(20, 28):
        tracker.add_block(numbered_block(n), problem=(n == 20))
    tracker.start()
    wait_until(lambda: chunks)
    tracker.stop()

    assert len(chunks) == 1
    assert_unbroken(chunks[0], 20 * BLOCK_SIZE)
    assert tracker.audio_problems == 1
    assert tracker.dropped_blocks == 0


def test_falling_behind_drops_old_blocks_and_restarts(make_tracker, chunks):
    tracker = make_tracker(queue_size=32)
    # Nothing is analyzed until start(), so this overfills the queue every time.
    for n in range(40):
        tracker.add_block(numbered_block(n))
    assert tracker.dropped_blocks == 8

    tracker.start()
    wait_until(lambda: tracker.dropped_blocks == 39)
    for n in range(40, 47):
        tracker.add_block(numbered_block(n))
    wait_until(lambda: chunks)
    tracker.stop()

    # Only the newest waiting block, number 39, was kept.
    assert len(chunks) == 1
    assert_unbroken(chunks[0], 39 * BLOCK_SIZE)
    assert tracker.dropped_blocks == 39


def test_falling_behind_partway_through_a_chunk(make_tracker, monkeypatch):
    seen = []

    def slow_detector(chunk, sample_rate):
        seen.append(chunk)
        if len(seen) == 1:
            # Sound keeps arriving while the first chunk is being analyzed.
            for n in range(8, 48):
                tracker.add_block(numbered_block(n))

    monkeypatch.setattr(live, "detect_pitch", slow_detector)
    tracker = make_tracker(queue_size=32)
    for n in range(8):
        tracker.add_block(numbered_block(n))
    tracker.start()
    wait_until(lambda: tracker.dropped_blocks == 39)
    for n in range(48, 55):
        tracker.add_block(numbered_block(n))
    wait_until(lambda: len(seen) == 2)
    tracker.stop()

    assert_unbroken(seen[0], 0)
    assert_unbroken(seen[1], 47 * BLOCK_SIZE)


def test_times_come_from_the_block_that_completed_the_chunk(make_tracker, monkeypatch):
    monkeypatch.setattr(live, "detect_pitch", lambda chunk, sample_rate: 220)
    events = []
    tracker = make_tracker(
        lambda pitch, note: events.append("shown"),
        on_shown=lambda times, pitch: events.append((times, pitch)),
    )
    # 40 blocks overfill the queue, so only the newest, number 39, is kept.
    for n in range(40):
        tracker.add_block(numbered_block(n), times=n)
    tracker.start()
    wait_until(lambda: tracker.dropped_blocks == 39)
    for n in range(40, 51):
        tracker.add_block(numbered_block(n), times=n)
    wait_until(lambda: len(events) == 4)
    tracker.stop()

    # Blocks 39-46 fill the first chunk; the next needs four more.
    assert events == ["shown", (46, 220), "shown", (50, 220)]


def test_chunk_time_counts_samples_including_dropped_ones(make_tracker, monkeypatch):
    monkeypatch.setattr(live, "detect_pitch", lambda chunk, sample_rate: 220)
    times = []
    tracker = make_tracker(lambda pitch, note: times.append(tracker.chunk_time))
    # 40 blocks overfill the queue, so only the newest, number 39, is kept.
    for n in range(40):
        tracker.add_block(numbered_block(n))
    tracker.start()
    wait_until(lambda: tracker.dropped_blocks == 39)
    for n in range(40, 51):
        tracker.add_block(numbered_block(n))
    wait_until(lambda: len(times) == 2)
    tracker.stop()

    # The chunks end with blocks 46 and 50, counted from the very first block.
    assert times == pytest.approx([47 * 256 / 48000, 51 * 256 / 48000])


def test_stopping_ends_the_thread(make_tracker):
    tracker = make_tracker()
    tracker.start()
    assert tracker.running
    tracker.stop()
    assert not tracker.running
    assert tracker.error is None


def test_analysis_error_is_kept_and_ends_the_thread(make_tracker, monkeypatch):
    def broken(chunk, sample_rate):
        raise RuntimeError("broken detector")

    monkeypatch.setattr(live, "detect_pitch", broken)
    tracker = make_tracker()
    for n in range(8):
        tracker.add_block(numbered_block(n))
    tracker.start()
    wait_until(lambda: not tracker.running)
    assert str(tracker.error) == "broken detector"


def test_blocks_are_copied(make_tracker, chunks):
    tracker = make_tracker()
    buffer = np.empty(BLOCK_SIZE)
    for n in range(8):
        # The audio driver reuses one buffer like this.
        buffer[:] = numbered_block(n)
        tracker.add_block(buffer)
    tracker.start()
    wait_until(lambda: chunks)
    assert_unbroken(chunks[0], 0)


def test_tone_then_silence(make_tracker):
    results = []
    tracker = make_tracker(lambda pitch, note: results.append((pitch, note)))
    sound = np.concatenate([make_tone(220, 1, 48000)[:4096], np.zeros(4096)])
    for block in sound.reshape(-1, BLOCK_SIZE):
        tracker.add_block(block)
    tracker.start()
    wait_until(lambda: len(results) == 7)

    for pitch, note in results[:3]:
        assert pitch == pytest.approx(220, abs=0.5)
        assert note == "A3"
    assert results[-1] == (None, None)


def test_sample_rate_too_high_for_the_chunk_is_an_error():
    with pytest.raises(ValueError, match="too short at 96000 Hz"):
        LiveTracker(96000, lambda pitch, note: None)


def test_other_modes_do_not_import_sounddevice():
    code = (
        "import runpy, sys; sys.argv = ['pitch_tracker', '440'];"
        "runpy.run_module('pitch_tracker', run_name='__main__');"
        "sys.exit('sounddevice' in sys.modules)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).parent.parent, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "A4" in result.stdout


@pytest.mark.parametrize("extra", [["440"], ["--file", "voice.wav"]])
def test_live_cannot_be_combined(extra):
    result = subprocess.run(
        [sys.executable, "-m", "pitch_tracker", "--live", *extra],
        cwd=Path(__file__).parent.parent, capture_output=True, text=True,
    )
    assert result.returncode == 2
    assert "cannot be combined" in result.stderr
