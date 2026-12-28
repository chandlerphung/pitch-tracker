"""Convert a frequency to the nearest musical note."""

import math

NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def nearest_note(frequency):
    """Return (note name, cents off). 100 cents = 1 semitone; positive = sharp."""
    # MIDI numbers count semitones, with A4 (440 Hz) as number 69.
    exact = 69 + 12 * math.log2(frequency / 440)
    number = round(exact)
    return f"{NAMES[number % 12]}{number // 12 - 1}", 100 * (exact - number)
