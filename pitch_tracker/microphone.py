"""Show the note being sung into the microphone.

Import this only for live mode: it needs sounddevice and an audio system.
"""

import time

import sounddevice as sd

from .live import BLOCK_SIZE, LiveTracker


def show_pitch(pitch, note):
    text = "no note" if pitch is None else f"{note:<4}{pitch:8.2f} Hz"
    # The padding covers up whatever is left of a longer previous line.
    print(f"\r{text:<20}", end="", flush=True)


def show_live():
    """Show notes from the default microphone until Ctrl+C."""
    try:
        sample_rate = sd.query_devices(kind="input")["default_samplerate"]
        tracker = LiveTracker(sample_rate, show_pitch)

        def callback(indata, frames, time_info, status):
            tracker.add_block(indata[:, 0], problem=bool(status))

        stream = sd.InputStream(
            samplerate=sample_rate, blocksize=BLOCK_SIZE, channels=1, callback=callback
        )
    except sd.PortAudioError as error:
        raise OSError(f"Could not open the microphone: {error}") from error

    print(f"Listening at {sample_rate:.0f} Hz. Press Ctrl+C to stop.")
    tracker.start()
    try:
        with stream:
            while stream.active and tracker.running:
                time.sleep(0.1)
        if tracker.error is None:
            raise OSError("The microphone stopped sending sound")
    except KeyboardInterrupt:
        pass
    except sd.PortAudioError as error:
        raise OSError(f"Microphone problem: {error}") from error
    finally:
        tracker.stop()
        print(f"\nDropped blocks: {tracker.dropped_blocks}")
        print(f"Audio problems: {tracker.audio_problems}")
    if tracker.error is not None:
        raise tracker.error
