"""Work out where in the microphone's sound the music started.

The microphone and the headphones each count their own samples. The audio system also gives
times for both on one shared clock, which is what links the two counts.
"""

import statistics

from .latency import MAX_WAIT
from .song_view import COUNTDOWN

CHUNKS_TIMED = 50  # about 1 s
STEADY_SECONDS = 1     # how long the headphones must play without a pause
STEADY_SPREAD = 0.02   # seconds; normal blocks differ by about 0.005


class MusicSync:
    def __init__(self, mic_block_seconds, music_sample_rate):
        self._mic_block_seconds = mic_block_seconds
        self._music_sample_rate = music_sample_rate
        self._mic_starts = []

    def heard(self, times, chunk_time):
        """Note when a chunk was captured. chunk_time is its end, in seconds of mic sound."""
        if len(self._mic_starts) >= CHUNKS_TIMED:
            return
        captured = times.captured + self._mic_block_seconds
        if not 0 <= times.arrived - captured <= MAX_WAIT:
            captured = times.arrived  # the timestamp is wrong, so use the next best thing
        self._mic_starts.append(captured - chunk_time)

    def _output_starts(self, timings):
        """Return each recent block's estimate of when the output started.

        A pause makes every later estimate later. Recent is counted in samples, because
        counting in time would leave out the blocks from before a long pause.
        """
        recent = timings[-1][0] - STEADY_SECONDS * self._music_sample_rate
        return [
            when - played / self._music_sample_rate for played, when in timings if played >= recent
        ]

    def is_steady(self, timings):
        """Return whether the headphones have played for long enough without a pause."""
        timings = list(timings)
        if not timings or timings[-1][0] < STEADY_SECONDS * self._music_sample_rate:
            return False
        starts = self._output_starts(timings)
        return max(starts) - min(starts) <= STEADY_SPREAD

    def music_start(self, timings, began_at=0):
        """Return the mic sample time, in seconds, when the music starts, or None if unknown.

        It can be just below 0, because a mic takes a moment to send its first sound.
        timings are (samples played before a block, when that block reaches the output).
        began_at is how many samples of silence were played before the music.
        """
        # Copied because the audio threads may still be adding to them.
        mic_starts, timings = list(self._mic_starts), list(timings)
        if not mic_starts or not timings:
            return None
        # Every block gives its own estimate. The median ignores the odd late one.
        started = statistics.median(self._output_starts(timings))
        start = started + began_at / self._music_sample_rate - statistics.median(mic_starts)
        # The song can't have begun before the mic did, so these times can't be right.
        if start < -COUNTDOWN:
            raise OSError("The headphones did not report when the music started")
        return start
