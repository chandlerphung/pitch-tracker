"""Convert a frequency to the nearest musical note."""

import math

NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def note_number(frequency):
    """Return the MIDI note number, with a fraction when between notes."""
    # MIDI numbers count semitones, with A4 (440 Hz) as number 69.
    return 69 + 12 * math.log2(frequency / 440)


def note_name(number):
    """Return the name of a whole MIDI note number, such as 69 -> A4."""
    return f"{NAMES[number % 12]}{number // 12 - 1}"


def nearest_note(frequency):
    """Return (note name, cents off). 100 cents = 1 semitone; positive = sharp."""
    exact = note_number(frequency)
    number = round(exact)
    return note_name(number), 100 * (exact - number)


def note_frequency(number):
    """Return a MIDI note number's frequency in Hz."""
    return 440 * 2 ** ((number - 69) / 12)
