"""Follow the pitch of live sound, one small block at a time.

Knows nothing about microphones: anything that calls add_block() can drive it.
"""

import queue
import threading
from typing import NamedTuple

import numpy as np

from .detector import detect_pitch
from .sticky_note import StickyNote
from .tracker import CHUNK_SIZE, HOP, track_pitch

BLOCK_SIZE = 256
QUEUE_SIZE = 32  # blocks; at 48,000 Hz the display can lag by about 0.17 s before sound is dropped


class Block(NamedTuple):
    number: int
    samples: np.ndarray
    problem: bool
    times: object


class ChunkBuilder:
    """Joins blocks into overlapping chunks."""

    def __init__(self, size=CHUNK_SIZE, hop=HOP):
        self.size = size
        self.hop = hop
        self.restart()

    def restart(self):
        self.samples = np.empty(0)

    def add(self, samples):
        """Return the list of chunks this block completes, often none."""
        self.samples = np.concatenate([self.samples, samples])
        chunks = []
        while len(self.samples) >= self.size:
            chunks.append(self.samples[: self.size])
            self.samples = self.samples[self.hop :]
        return chunks


class LiveTracker:
    """Detects pitch on its own thread and calls on_pitch(pitch, note) for each chunk.

    If given, on_shown(times, pitch) runs straight after on_pitch, with the times
    passed to add_block() for the block that completed the chunk.
    """

    def __init__(self, sample_rate, on_pitch, queue_size=QUEUE_SIZE, on_shown=None):
        # Trying one silent chunk makes an unsupported sample rate fail here,
        # with a clear message, rather than later on the analysis thread.
        track_pitch(np.zeros(CHUNK_SIZE), sample_rate)

        self.sample_rate = sample_rate
        self.on_pitch = on_pitch
        self.on_shown = on_shown
        self.audio_problems = 0
        self.chunk_time = 0.0  # when the latest chunk ended, in seconds of sound since the start
        self.latest_chunk = None
        self.error = None
        self._queue = queue.Queue(maxsize=queue_size)
        self._next_number = 0
        # Each thread has its own counter, so neither needs a lock.
        self._dropped_when_full = 0
        self._dropped_to_catch_up = 0
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, name="pitch analysis", daemon=True)

    @property
    def dropped_blocks(self):
        return self._dropped_when_full + self._dropped_to_catch_up

    @property
    def running(self):
        return self._thread.is_alive()

    def start(self):
        self._thread.start()

    def stop(self):
        self._stopping.set()
        self._thread.join()

    def add_block(self, samples, problem=False, times=None):
        """Queue one block. Runs in the audio callback, so it must stay quick."""
        if problem:
            self.audio_problems += 1
        # The audio driver reuses its buffer after the callback returns, hence the copy.
        block = Block(self._next_number, samples.copy(), problem, times)
        self._next_number += 1
        try:
            self._queue.put_nowait(block)
        except queue.Full:
            try:
                self._queue.get_nowait()
                self._dropped_when_full += 1
            except queue.Empty:
                pass  # the analysis thread made room first
            # Only this method adds blocks, so the space just made is still free.
            self._queue.put_nowait(block)

    def _run(self):
        try:
            self._analyze()
        except Exception as error:
            # Kept so the main thread can report it; otherwise the display would just freeze.
            self.error = error

    def _analyze(self):
        builder = ChunkBuilder()
        sticky = StickyNote()
        expected = 0
        while not self._stopping.is_set():
            try:
                # The timeout lets the thread notice a stop even if no sound arrives.
                block = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue

            if block.number != expected:
                block = self._skip_to_newest(block)
                builder.restart()
            elif block.problem:
                # The driver lost sound just before this block.
                builder.restart()
            expected = block.number + 1

            # Counted in samples because blocks can arrive in bursts, which would
            # make arrival times uneven. Dropped blocks have numbers, so they count too.
            self.chunk_time = expected * len(block.samples) / self.sample_rate
            for chunk in builder.add(block.samples):
                self.latest_chunk = chunk
                pitch = detect_pitch(chunk, self.sample_rate)
                self.on_pitch(pitch, sticky.update(pitch))
                if self.on_shown is not None:
                    self.on_shown(block.times, pitch)

    def _skip_to_newest(self, block):
        while True:
            try:
                newer = self._queue.get_nowait()
            except queue.Empty:
                return block
            self._dropped_to_catch_up += 1
            block = newer
