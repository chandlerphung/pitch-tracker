"""Detect the note of a generated tone, or the notes in a WAV file.

Usage: python -m pitch_tracker 440
       python -m pitch_tracker --file recording.wav
"""

import argparse

from .detector import detect_pitch
from .notes import nearest_note
from .sticky_note import StickyNote
from .tone import make_tone
from .tracker import track_pitch
from .wav_file import read_wav


def show_tone(frequency):
    pitch = detect_pitch(make_tone(frequency))
    if pitch is None:
        print("No clear pitch found")
    else:
        note, cents = nearest_note(pitch)
        print(f"Played {frequency:.2f} Hz, detected {pitch:.2f} Hz: {note} ({cents:+.1f} cents)")


def show_file(path):
    results = track_pitch(*read_wav(path))
    if not results:
        print("Recording is too short to analyze")
    sticky = StickyNote()
    for seconds, pitch in results:
        note = sticky.update(pitch)
        if pitch is None:
            print(f"{seconds:7.2f}s  no note")
        else:
            print(f"{seconds:7.2f}s  {pitch:7.2f} Hz  {note}")


parser = argparse.ArgumentParser(prog="pitch_tracker")
parser.add_argument("frequency", type=float, nargs="?", help="tone to generate in Hz (default 440)")
parser.add_argument("--file", help="16-bit WAV file to analyze")
args = parser.parse_args()

if args.file is not None:
    if args.frequency is not None:
        parser.error("give a frequency or a file, not both")
    try:
        show_file(args.file)
    except (OSError, ValueError) as error:
        parser.error(str(error))
else:
    frequency = 440 if args.frequency is None else args.frequency
    if not 70 <= frequency <= 1100:
        parser.error("frequency must be between 70 and 1100 Hz")
    show_tone(frequency)
