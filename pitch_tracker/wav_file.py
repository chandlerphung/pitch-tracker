"""Read sound samples from a WAV file."""

import wave

import numpy as np


def read_wav(path):
    """Return (samples from -1 to 1, sample rate) for a 16-bit mono or stereo WAV."""
    try:
        with wave.open(str(path), "rb") as file:
            channels = file.getnchannels()
            sample_bytes = file.getsampwidth()
            sample_rate = file.getframerate()
            data = file.readframes(file.getnframes())
    except (wave.Error, EOFError) as error:
        raise ValueError(f"Not a supported WAV file: {error or 'file is incomplete'}") from error

    if sample_bytes != 2:
        raise ValueError(f"Only 16-bit WAV files are supported, not {8 * sample_bytes}-bit")
    if channels not in (1, 2):
        raise ValueError(f"Only mono or stereo WAV files are supported, not {channels} channels")

    # WAV files store 16-bit samples with the low byte first ("<i2").
    # Dividing by 32768 matches the -1 to 1 scale the detector's silence level expects.
    samples = np.frombuffer(data, dtype="<i2") / 32768
    # Stereo samples alternate left, right, left, right.
    return samples.reshape(-1, channels).mean(axis=1), sample_rate
