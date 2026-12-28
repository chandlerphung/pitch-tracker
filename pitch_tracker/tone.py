"""Generate test tones whose correct pitch we already know."""

import numpy as np


def make_tone(frequency, seconds=0.1, sample_rate=44100):
    """Return a pure sine wave at the given frequency in Hz."""
    times = np.arange(int(seconds * sample_rate)) / sample_rate
    return 0.5 * np.sin(2 * np.pi * frequency * times)
