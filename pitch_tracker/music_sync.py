"""Work out where in the microphone's sound the music started.

The microphone and the headphones each count their own samples. The audio system also gives
times for both on one shared clock, which is what links the two counts.
"""

import statistics

from .latency import MAX_WAIT
from .song_view import COUNTDOWN

CHUNKS_TIMED = 50  # about 1 s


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

    def music_start(self, timings):
        """Return the mic sample time, in seconds, when the music starts, or None if unknown.

        It can be just below 0, because a mic takes a moment to send its first sound.
        timings are (samples played before a block, when that block reaches the output).
        """
        # Copied because the audio threads may still be adding to them.
        mic_starts, timings = list(self._mic_starts), list(timings)
        if not mic_starts or not timings:
            return None
        # Every block gives its own estimate. The median ignores the odd late one.
        started = statistics.median(
            when - position / self._music_sample_rate for position, when in timings
        )
        start = started - statistics.median(mic_starts)
        # The song can't have begun before the mic did, so these times can't be right.
        if start < -COUNTDOWN:
            raise OSError("The headphones did not report when the music started")
        return start
