"""Demo: generate a tone and detect it. Usage: python -m pitch_tracker 440"""

import argparse

from .detector import detect_pitch
from .notes import nearest_note
from .tone import make_tone

parser = argparse.ArgumentParser(prog="pitch_tracker")
parser.add_argument("frequency", type=float, nargs="?", default=440)
args = parser.parse_args()
if not 70 <= args.frequency <= 1100:
    parser.error("frequency must be between 70 and 1100 Hz")

pitch = detect_pitch(make_tone(args.frequency))
if pitch is None:
    print("No clear pitch found")
else:
    note, cents = nearest_note(pitch)
    print(f"Played {args.frequency:.2f} Hz, detected {pitch:.2f} Hz: {note} ({cents:+.1f} cents)")
