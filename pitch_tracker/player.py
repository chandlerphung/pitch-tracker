"""Play sound that is already made through the default headphones or speakers.

Import this only when playing music: it needs sounddevice and an audio system.
"""

from contextlib import contextmanager

import sounddevice as sd

AUDIO_SYSTEM = "Windows WASAPI"
TIMED_SECONDS = 1  # how much of the music to keep timestamps for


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
    """Plays silence until begin(), then 16-bit stereo sound once, then silence until stopped.

    The first silence gives headphones time to wake up. Some pause while they do.
    """

    def __init__(self, sound, device):
        self.sound = sound
        self.sample_rate = device["default_samplerate"]
        self.position = 0     # in the sound
        self.played = 0       # samples sent to the output, silence included
        self.began_at = None  # value of played when the sound began
        self._begin = False
        self.problems = 0
        self.timings = []  # (played, when that reaches the output) until just after the start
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
            self.timings.append((self.played, time_info.outputBufferDacTime))
        if self._begin and self.began_at is None:
            self.began_at = self.played
        self.played += frames
        if self.began_at is None:
            outdata[:] = 0
            return
        block = self.sound[self.position : self.position + frames]
        outdata[: len(block)] = block
        outdata[len(block) :] = 0
        self.position += frames

    def begin(self):
        """Start the sound at the next block."""
        self._begin = True

    @contextmanager
    def playing(self):
        """Run the output for the length of a with block."""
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
