"""Show the note being sung into the microphone.

Import this only for live mode: it needs sounddevice and an audio system.
"""

import time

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
        measurements.append(Measurement(times, stream.time, pitch is not None))

    try:
        device = find_microphone(audio_system)
        sample_rate = device["default_samplerate"]
        audio_system = sd.query_hostapis(device["hostapi"])["name"]
        tracker = LiveTracker(sample_rate, show_pitch, on_shown=record_shown)

        def callback(indata, frames, time_info, status):
            times = BlockTimes(time_info.inputBufferAdcTime, stream.time)
            tracker.add_block(indata[:, 0], problem=bool(status), times=times)

        stream = sd.InputStream(
            device=device["index"], samplerate=sample_rate, blocksize=BLOCK_SIZE,
            channels=1, callback=callback,
        )
    except sd.PortAudioError as error:
        raise OSError(f"Could not open the microphone: {error}") from error

    print(f"Listening at {sample_rate:.0f} Hz. Press Ctrl+C to stop.")
    tracker.start()
    started = time.perf_counter()
    try:
        with stream:
            try:
                while stream.active and tracker.running:
                    time.sleep(0.1)
            finally:
                # The analysis thread reads the stream's clock, which is only
                # valid until the stream closes, so it has to finish first.
                try:
                    stream.stop()
                finally:
                    tracker.stop()
        if tracker.error is None:
            raise OSError("The microphone stopped sending sound")
    except KeyboardInterrupt:
        pass
    except sd.PortAudioError as error:
        raise OSError(f"Microphone problem: {error}") from error
    finally:
        run_seconds = time.perf_counter() - started
        tracker.stop()
        print("\n")
        print(make_report(
            measurements, run_seconds, sample_rate, audio_system, BLOCK_SIZE, CHUNK_SIZE
        ))
        print(f"\nDropped blocks: {tracker.dropped_blocks}")
        print(f"Audio problems: {tracker.audio_problems}")
    if tracker.error is not None:
        raise tracker.error
