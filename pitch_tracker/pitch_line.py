"""Prepare the moving pitch line. Knows nothing about windows or microphones."""

import math
import queue
import time
from collections import deque
from typing import NamedTuple

import numpy as np

from .notes import note_name, note_number

SECONDS_SHOWN = 10
RESULTS_WAITING = 512  # about 11 s of results, so a busy window can catch up without losing any
LOWEST_NOTE = 36      # C2
HIGHEST_NOTE = 84     # C6


class Result(NamedTuple):
    seconds: float
    pitch: float | None
    note: str | None


class ResultsQueue:
    """Passes results from the analysis thread to the window. Neither side ever waits."""

    def __init__(self, size=RESULTS_WAITING, clock=time.perf_counter):
        self.dropped = 0
        self.longest_wait = 0.0     # seconds between two collections
        self.longest_wait_at = 0.0  # when that wait began, in seconds since start()
        self._queue = queue.Queue(maxsize=size)
        self._clock = clock
        self._started = self._last_taken = None

    def start(self):
        """Start timing how long results go uncollected."""
        self._started = self._last_taken = self._clock()

    def note_collection(self):
        """Time the wait since the last collection. Also call this when collecting ends."""
        if self._started is None:
            return
        now = self._clock()
        if now - self._last_taken > self.longest_wait:
            self.longest_wait = now - self._last_taken
            self.longest_wait_at = self._last_taken - self._started
        self._last_taken = now

    def put(self, result):
        """Add a result, dropping the oldest if full. Call from one thread only."""
        try:
            self._queue.put_nowait(result)
        except queue.Full:
            try:
                self._queue.get_nowait()
                self.dropped += 1
            except queue.Empty:
                pass  # the window made room first
            self._queue.put_nowait(result)

    def take_all(self):
        self.note_collection()
        results = []
        while True:
            try:
                results.append(self._queue.get_nowait())
            except queue.Empty:
                return results


class PitchLine:
    """Remembers the last few seconds of pitch as points to draw."""

    def __init__(self, hop_seconds, seconds_shown=SECONDS_SHOWN):
        self.hop_seconds = hop_seconds
        self.seconds_shown = seconds_shown
        self._points = deque()

    def add(self, result):
        if self._points:
            previous = self._points[-1][0]
            # Results are normally one hop apart. Any further means sound or
            # results were lost, so break the line instead of joining across.
            if result.seconds - previous > 1.5 * self.hop_seconds:
                self._points.append((previous + self.hop_seconds, math.nan))

        # Note numbers rise by 12 per octave at any pitch, unlike Hz.
        height = math.nan if result.pitch is None else note_number(result.pitch)
        self._points.append((result.seconds, height))
        while self._points[0][0] < result.seconds - self.seconds_shown:
            self._points.popleft()

    def timed_points(self):
        """Return (seconds, note heights). NaN heights are gaps."""
        if not self._points:
            return np.empty(0), np.empty(0)
        seconds, heights = np.array(self._points).T
        return seconds, heights

    def points(self):
        """Like timed_points, but with seconds counted back from the newest result."""
        seconds, heights = self.timed_points()
        return seconds - seconds[-1:], heights


def axis_labels(lowest=LOWEST_NOTE, highest=HIGHEST_NOTE):
    """Return (height, name) for each natural note; naming every note would be cramped."""
    names = [(number, note_name(number)) for number in range(lowest, highest + 1)]
    return [(number, name) for number, name in names if "#" not in name]
