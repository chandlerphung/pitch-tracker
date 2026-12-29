"""Create twinkle.mid. The tune is a French folk melody from the 1700s, in the public domain.

Run from the project folder: python songs/make_twinkle.py
"""

from pathlib import Path

import mido

NOTES = {"C": 48, "D": 50, "E": 52, "F": 53, "G": 55, "A": 57}  # C3 up to A3
FIRST = "CCGGAAG FFEEDDC"
MIDDLE = "GGFFEED GGFFEED"
TICKS_PER_BEAT = 480

track = mido.MidiTrack()
track.append(mido.MetaMessage("track_name", name="Melody"))
track.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(100)))
for phrase in f"{FIRST} {MIDDLE} {FIRST}".split():
    for position, letter in enumerate(phrase, start=1):
        beats = 2 if position == len(phrase) else 1  # each phrase ends on a long note
        track.append(mido.Message("note_on", note=NOTES[letter], velocity=80))
        track.append(mido.Message("note_off", note=NOTES[letter], time=beats * TICKS_PER_BEAT))

song = mido.MidiFile(type=0, ticks_per_beat=TICKS_PER_BEAT)
song.tracks.append(track)
song.save(Path(__file__).with_name("twinkle.mid"))
