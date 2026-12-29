"""Keep and save the last few seconds of live chunks, to find out why a pitch was wrong.

Knows nothing about windows or microphones.
"""

import csv
import threading
import time
from collections import deque
from pathlib import Path
from typing import NamedTuple

import numpy as np

from .detector import MIN_MATCH, SILENCE_LEVEL

SECONDS_KEPT = 10
FOLDER = Path(__file__).parent.parent / "recordings"  # ignored by Git, as it holds voices


class Chunk(NamedTuple):
    seconds: float  # when the chunk ended, counted in samples
    pitch: float | None
    note: str | None
    arrived: float  # when its last block reached the app, by the clock
    dropped_blocks: int  # total so far
    audio_problems: int  # total so far
    samples: np.ndarray


class DebugCapture:
    """Holds recent chunks. The analysis thread adds them and the window copies them."""

    def __init__(self, seconds_kept=SECONDS_KEPT):
        self.seconds_kept = seconds_kept
        self._chunks = deque()
        self._lock = threading.Lock()

    def add(self, chunk):
        with self._lock:
            self._chunks.append(chunk)
            while self._chunks[0].seconds < chunk.seconds - self.seconds_kept:
                self._chunks.popleft()

    def copy(self):
        with self._lock:
            return list(self._chunks)


class Explanation(NamedTuple):
    scores: np.ndarray  # one per delay
    chosen: int | None  # the delay behind the pitch, before fine-tuning
    best: int | None    # the peak with the highest score
    pitch: float | None


def explain(samples, sample_rate, min_hz=70, max_hz=1100):
    """Repeat detect_pitch's work, but keep the scores it throws away.

    This copies the detector so that debugging needs no change to it. save_capture()
    compares every result with the detector's own, in case the two drift apart.
    """
    samples = np.asarray(samples, dtype=float)
    longest = int(sample_rate / min_hz) + 1
    shortest = int(sample_rate / max_hz)
    samples = samples - samples.mean()
    loudness = np.sqrt(np.mean(samples**2))

    scores = np.zeros(longest + 2)
    for delay in range(shortest - 1, longest + 2):
        original, delayed = samples[:-delay], samples[delay:]
        energy = np.sqrt(np.sum(original**2) * np.sum(delayed**2))
        scores[delay] = np.sum(original * delayed) / energy if energy else 0

    peaks = [
        d for d in range(shortest, longest + 1)
        if scores[d] >= scores[d - 1] and scores[d] > scores[d + 1]
    ]
    best = max(peaks, key=lambda d: scores[d], default=None)
    if best is None or loudness < SILENCE_LEVEL or scores[best] < MIN_MATCH:
        return Explanation(scores, None, best, None)

    chosen = next(d for d in peaks if scores[d] >= 0.95 * scores[best])
    left, middle, right = scores[chosen - 1 : chosen + 2]
    shift = 0.5 * (left - right) / (left - 2 * middle + right)
    return Explanation(scores, chosen, best, sample_rate / (chosen + shift))


def same_pitch(a, b):
    if a is None or b is None:
        return a is b
    return bool(np.isclose(a, b))


def make_rows(chunks, explanations, hop_seconds):
    """Return one dictionary per chunk, for the CSV file."""
    rows = []
    first = previous = chunks[0]
    for chunk, why in zip(chunks, explanations):
        step = chunk.seconds - previous.seconds
        rows.append({
            "seconds": round(chunk.seconds, 4),
            "pitch_hz": "" if chunk.pitch is None else round(chunk.pitch, 2),
            "note": chunk.note or "",
            "chosen_delay": "" if why.chosen is None else why.chosen,
            "chosen_score": "" if why.chosen is None else round(why.scores[why.chosen], 4),
            "best_delay": "" if why.best is None else why.best,
            "best_score": "" if why.best is None else round(why.scores[why.best], 4),
            "gap_ms": round(1000 * (step - hop_seconds), 1) if step > 1.5 * hop_seconds else "",
            "new_dropped_blocks": chunk.dropped_blocks - previous.dropped_blocks,
            "new_audio_problems": chunk.audio_problems - previous.audio_problems,
            # Arrival is bursty, so this wobbles. If it climbs and stays up, sound
            # was lost without being reported.
            "clock_ahead_of_sound_ms": round(
                1000 * ((chunk.arrived - first.arrived) - (chunk.seconds - first.seconds)), 1
            ),
            "matches_detector": same_pitch(why.pitch, chunk.pitch),
        })
        previous = chunk
    return rows


def save_capture(chunks, sample_rate, audio_system, hop, folder=FOLDER):
    """Write a .npz file (exact samples and all scores) and a .csv summary. Return the CSV path."""
    explanations = [explain(chunk.samples, sample_rate) for chunk in chunks]
    rows = make_rows(chunks, explanations, hop / sample_rate)

    folder = Path(folder)
    folder.mkdir(exist_ok=True)
    path = folder / time.strftime("debug-%Y%m%d-%H%M%S.csv")
    # "x" refuses to overwrite an earlier save.
    with open(path, "x", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    with open(path.with_suffix(".npz"), "xb") as file:
        np.savez(
            file,
            sample_rate=sample_rate,
            audio_system=audio_system,
            samples=np.array([chunk.samples for chunk in chunks]),
            scores=np.array([why.scores for why in explanations]),
            seconds=np.array([chunk.seconds for chunk in chunks]),
            arrived=np.array([chunk.arrived for chunk in chunks]),
            pitch=np.array([np.nan if c.pitch is None else c.pitch for c in chunks]),
        )
    return path
