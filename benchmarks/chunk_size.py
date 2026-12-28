"""Compare chunk sizes on one recording. Usage: python -m benchmarks.chunk_size"""

import math
import time
from pathlib import Path

import numpy as np

from pitch_tracker.detector import detect_pitch
from pitch_tracker.notes import nearest_note
from pitch_tracker.tracker import split_into_chunks
from pitch_tracker.wav_file import read_wav

RECORDING = Path(__file__).parent.parent / "recordings" / "voice1.wav"
SIZES = [2048, 4096, 8192]
SECTIONS = [(0.0, 3.1, "G#2"), (3.4, 5.3, None), (5.8, 8.6, "E3")]
TIMING_PASSES = 5  # repeat the timing so one busy moment matters less


def chunks_inside(samples, sample_rate, size, start, end):
    return [
        chunk for position, chunk in split_into_chunks(samples, size, hop=size // 2)
        if position >= start * sample_rate and position + size <= end * sample_rate
    ]


def time_chunks(chunks, sample_rate):
    """Return the time in ms for each detector call."""
    times = []
    for _ in range(TIMING_PASSES):
        for chunk in chunks:
            began = time.perf_counter()
            detect_pitch(chunk, sample_rate)
            times.append(1000 * (time.perf_counter() - began))
    return times


samples, sample_rate = read_wav(RECORDING)
print(f"{RECORDING.name}, {sample_rate} Hz")

for size in SIZES:
    print(f"\nChunk size {size}, hop {size // 2}")
    sung_chunks = []
    for start, end, expected in SECTIONS:
        chunks = chunks_inside(samples, sample_rate, size, start, end)
        pitches = [detect_pitch(chunk, sample_rate) for chunk in chunks]
        notes = [None if pitch is None else nearest_note(pitch)[0] for pitch in pitches]
        correct = notes.count(expected)
        line = (f"  {start}-{end} s, {expected or 'no note':7}: "
                f"{100 * correct / len(chunks):5.1f}% correct ({correct}/{len(chunks)})")
        if expected:
            sung_chunks += chunks
            # Wrong notes stay in, so mistakes show up as extra variation.
            cents = [1200 * math.log2(pitch / 440) for pitch in pitches if pitch is not None]
            line += f", varies {np.std(cents):.1f} cents"
        print(line)

    # Silent chunks return early, so including them would make the average look too fast.
    times = time_chunks(sung_chunks, sample_rate)
    print(f"  time per sung chunk: average {np.mean(times):.2f} ms, slowest {max(times):.2f} ms")
