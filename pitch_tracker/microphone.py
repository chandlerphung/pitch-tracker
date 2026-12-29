"""Listen to the microphone, and show the note being sung.

Import this only for modes that use the microphone: it needs sounddevice and an audio system.
"""

import time
from contextlib import contextmanager

import sounddevice as sd

from .latency import BlockTimes, Measurement, make_report
from .live import BLOCK_SIZE, LiveTracker
from .tracker import CHUNK_SIZE

AUDIO_SYSTEMS = {"mme": "MME", "wasapi": "Windows WASAPI"}  # sounddevice's names for them


def find_microphone(audio_system=None):
    """Return the default microphone's details, for one audio system if given."""
    if audio_system is None:
        return sd.query_devices(kind="input")

    name = AUDIO_SYSTEMS[audio_system]
    system = next((s for s in sd.query_hostapis() if s["name"] == name), None)
    if system is None:
        raise ValueError(f"{name} is not available on this computer")
    # sounddevice uses a negative number to mean no device.
    if system["default_input_device"] < 0:
        raise ValueError(f"{name} has no default microphone")
    return sd.query_devices(system["default_input_device"])


class LiveSession:
    """The microphone and the analysis thread, set up to work together."""

    def __init__(self, audio_system, on_pitch, on_shown=None):
        self.run_seconds = 0.0  # set when listening() ends
        try:
            device = find_microphone(audio_system)
            self.sample_rate = device["default_samplerate"]
            self.audio_system = sd.query_hostapis(device["hostapi"])["name"]
            self.tracker = LiveTracker(self.sample_rate, on_pitch, on_shown=on_shown)
            self.stream = sd.InputStream(
                device=device["index"], samplerate=self.sample_rate, blocksize=BLOCK_SIZE,
                channels=1, callback=self._receive,
            )
        except sd.PortAudioError as error:
            raise OSError(f"Could not open the microphone: {error}") from error

    def _receive(self, indata, frames, time_info, status):
        times = BlockTimes(time_info.inputBufferAdcTime, self.stream.time)
        self.tracker.add_block(indata[:, 0], problem=bool(status), times=times)

    @contextmanager
    def listening(self):
        """Run the microphone and analysis thread for the length of a with block."""
        started = time.perf_counter()
        self.tracker.start()
        try:
            with self.stream:
                try:
                    yield
                finally:
                    # The analysis thread reads the stream's clock, which is only
                    # valid until the stream closes, so it has to finish first.
                    try:
                        self.stream.stop()
                    finally:
                        self.tracker.stop()
        except sd.PortAudioError as error:
            raise OSError(f"Microphone problem: {error}") from error
        finally:
            self.tracker.stop()
            self.run_seconds = time.perf_counter() - started

    def check(self):
        """Raise an error if the analysis thread or the microphone has stopped."""
        if self.tracker.error is not None:
            raise self.tracker.error
        if not self.stream.active:
            raise OSError("The microphone stopped sending sound")

    def print_counts(self):
        print(f"Dropped blocks: {self.tracker.dropped_blocks}")
        print(f"Audio problems: {self.tracker.audio_problems}")


def show_pitch(pitch, note):
    text = "no note" if pitch is None else f"{note:<4}{pitch:8.2f} Hz"
    # The padding covers up whatever is left of a longer previous line.
    print(f"\r{text:<20}", end="", flush=True)


def show_live(audio_system=None):
    """Show notes from the default microphone until Ctrl+C.

    audio_system can be a key of AUDIO_SYSTEMS, to use that system's default instead.
    """
    measurements = []

    def record_shown(times, pitch):
        measurements.append(Measurement(times, session.stream.time, pitch is not None))

    session = LiveSession(audio_system, show_pitch, on_shown=record_shown)
    print(f"Listening at {session.sample_rate:.0f} Hz. Press Ctrl+C to stop.")
    try:
        with session.listening():
            while True:
                session.check()
                time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        print("\n")
        print(make_report(
            measurements, session.run_seconds, session.sample_rate, session.audio_system,
            BLOCK_SIZE, CHUNK_SIZE,
        ))
        print()
        session.print_counts()
    if session.tracker.error is not None:
        raise session.tracker.error
