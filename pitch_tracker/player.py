"""Play sound that is already made through the default headphones or speakers.

Import this only when playing music: it needs sounddevice and an audio system.
"""

from contextlib import contextmanager

import sounddevice as sd

AUDIO_SYSTEM = "Windows WASAPI"
TIMED_SECONDS = 1  # how much of the start to keep timestamps for


def find_output():
    """Return the details of WASAPI's default output."""
    system = next((s for s in sd.query_hostapis() if s["name"] == AUDIO_SYSTEM), None)
    if system is None:
        raise ValueError(f"{AUDIO_SYSTEM} is not available on this computer")
    # sounddevice uses a negative number to mean no device.
    if system["default_output_device"] < 0:
        raise ValueError(f"{AUDIO_SYSTEM} has no default headphones or speakers")
    return sd.query_devices(system["default_output_device"])


class MusicPlayer:
    """Plays 16-bit stereo sound once, then silence until stopped."""

    def __init__(self, sound, device):
        self.sound = sound
        self.sample_rate = device["default_samplerate"]
        self.position = 0
        self.problems = 0
        self.timings = []  # (position, when it reaches the output) for the first few blocks
        self._timed_until = TIMED_SECONDS * self.sample_rate
        try:
            self.stream = sd.OutputStream(
                device=device["index"], samplerate=self.sample_rate,
                channels=2, dtype="int16", callback=self._fill,
            )
        except sd.PortAudioError as error:
            raise OSError(f"Could not open the headphones: {error}") from error

    def _fill(self, outdata, frames, time_info, status):
        """Copy the next block. A slow callback makes gaps in the music, so do nothing else."""
        if status.output_underflow:
            self.problems += 1
        if self.position < self._timed_until:
            self.timings.append((self.position, time_info.outputBufferDacTime))
        block = self.sound[self.position : self.position + frames]
        outdata[: len(block)] = block
        outdata[len(block) :] = 0
        self.position += frames

    @contextmanager
    def playing(self):
        """Play for the length of a with block."""
        try:
            self.stream.start()
        except sd.PortAudioError as error:
            self.stream.close()
            raise OSError(f"Could not start the music: {error}") from error
        try:
            yield
        finally:
            self.stream.close()

    def stop(self):
        self.stream.abort()

    def check(self):
        """Raise an error if the output has stopped, for example because it was unplugged."""
        if not self.stream.active:
            raise OSError("The music stopped playing")
