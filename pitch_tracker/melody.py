"""Turn a MIDI file into a melody: one note at a time, timed in seconds."""

from bisect import bisect_right
from typing import NamedTuple

import mido

from .notes import note_name

DEFAULT_TEMPO = 500_000  # microseconds per beat (120 BPM), used until a file sets its own
DRUM_CHANNEL = 9         # MIDI's channel 10; its note numbers mean drums, not pitches
SHORTEST_PIECE = 0.05    # seconds; a shorter leftover from cutting is too brief to sing

# The detector hears these correctly even half a semitone flat or sharp.
# C#6 is just in its range, but reads an octave too low when sung sharp.
LOWEST_HEARD = 38   # D2
HIGHEST_HEARD = 84  # C6


class Note(NamedTuple):
    start: float  # seconds
    end: float
    number: int


class Track(NamedTuple):
    number: int  # position in the file, counting from 1
    name: str
    notes: list


class Melody(NamedTuple):
    notes: list
    cut: int      # notes shortened, split or hidden by a higher one
    dropped: int  # leftover pieces too short to keep


class TempoMap:
    """Converts a position in ticks to seconds, following every tempo change."""

    def __init__(self, changes, ticks_per_beat):
        """changes is a list of (tick, microseconds per beat)."""
        self._ticks = [0]
        self._seconds = [0.0]
        self._rates = [DEFAULT_TEMPO / 1_000_000 / ticks_per_beat]  # seconds per tick
        for tick, tempo in sorted(changes, key=lambda change: change[0]):
            self._seconds.append(self.seconds(tick))
            self._ticks.append(tick)
            self._rates.append(tempo / 1_000_000 / ticks_per_beat)

    def seconds(self, tick):
        latest = bisect_right(self._ticks, tick) - 1
        return self._seconds[latest] + (tick - self._ticks[latest]) * self._rates[latest]


def read_midi(path):
    try:
        file = open(path, "rb")
    except FileNotFoundError:
        raise ValueError(f"File not found: {path}") from None
    with file:
        try:
            midi = mido.MidiFile(file=file)
        except Exception as error:
            # mido raises many kinds of error for damaged files, so catch them all here.
            raise ValueError(f"Not a readable MIDI file: {path} ({error or 'it ends early'})") from error
    if midi.type == 2:
        raise ValueError("This MIDI file holds separate songs (type 2), which is not supported")
    if midi.ticks_per_beat <= 0:
        raise ValueError("This MIDI file is timed in video frames, not beats, which is not supported")
    return midi


def find_notes(messages):
    """Return (start tick, end tick, note number) for each note in one track."""
    notes = []
    sounding = {}
    tick = 0

    def finish(key):
        start = sounding.pop(key, tick)
        if tick > start:
            notes.append((start, tick, key[1]))

    for message in messages:
        tick += message.time
        if message.type not in ("note_on", "note_off") or message.channel == DRUM_CHANNEL:
            continue
        key = (message.channel, message.note)
        # Either way this ends the note if it was already sounding.
        finish(key)
        # Many files write "note off" as a note on with no volume.
        if message.type == "note_on" and message.velocity > 0:
            sounding[key] = tick
    for key in list(sounding):
        finish(key)
    return sorted(notes)


def load_tracks(path):
    """Return the tracks that have notes, without changing overlaps."""
    midi = read_midi(path)

    # Tempo changes apply to every track but are often stored in only one.
    changes = []
    for messages in midi.tracks:
        tick = 0
        for message in messages:
            tick += message.time
            if message.type == "set_tempo":
                changes.append((tick, message.tempo))
    tempo_map = TempoMap(changes, midi.ticks_per_beat)

    tracks = []
    for number, messages in enumerate(midi.tracks, start=1):
        notes = [
            Note(tempo_map.seconds(start), tempo_map.seconds(end), note)
            for start, end, note in find_notes(messages)
        ]
        if notes:
            # Odd characters in a name could not be printed on some consoles.
            name = "".join(c if c.isprintable() else "?" for c in messages.name)
            tracks.append(Track(number, name.strip() or "(no name)", notes))
    if not tracks:
        raise ValueError(f"No notes found in {path} (drums are ignored)")
    return tracks


def choose_track(tracks, number=None):
    """Return the chosen track, or None if there are several and no choice was made."""
    if number is None:
        return tracks[0] if len(tracks) == 1 else None
    for track in tracks:
        if track.number == number:
            return track
    choices = ", ".join(str(track.number) for track in tracks)
    raise ValueError(f"Track {number} has no notes or does not exist. Tracks with notes: {choices}")


def keep_highest(notes):
    """Return a Melody with one note at a time, keeping the highest at each moment."""
    starting, ending = {}, {}
    for index, note in enumerate(notes):
        starting.setdefault(note.start, []).append(index)
        ending.setdefault(note.end, []).append(index)

    # Between two neighbouring times nothing starts or ends, so one note is highest throughout.
    pieces = []  # [note index, start, end]
    active = set()
    times = sorted({*starting, *ending})
    for time, next_time in zip(times, times[1:]):
        active.difference_update(ending.get(time, []))
        active.update(starting.get(time, []))
        if not active:
            continue
        # For two notes of the same pitch, the later one is the fresh attack.
        highest = max(active, key=lambda index: (notes[index].number, notes[index].start, index))
        if pieces and pieces[-1][0] == highest and pieces[-1][2] == time:
            pieces[-1][2] = next_time
        else:
            pieces.append([highest, time, next_time])

    whole = {
        index for index, start, end in pieces
        if start == notes[index].start and end == notes[index].end
    }
    kept = [
        Note(start, end, notes[index].number)
        for index, start, end in pieces
        # The tiny allowance stops rounding from dropping a piece of exactly 50 ms.
        if index in whole or end - start >= SHORTEST_PIECE - 1e-9
    ]
    return Melody(kept, cut=len(notes) - len(whole), dropped=len(pieces) - len(kept))


def range_problem(notes, steps=0):
    """Return a message if any note, once shifted, is one the detector can't hear, else None."""
    bad = next((n for n in notes if not LOWEST_HEARD <= n.number + steps <= HIGHEST_HEARD), None)
    if bad is None:
        return None

    change = f"would become {note_name(bad.number + steps)}," if steps else "is"
    problem = (
        f"{note_name(bad.number)} at {bad.start:.2f} s {change} outside the range the detector"
        f" can hear ({note_name(LOWEST_HEARD)} to {note_name(HIGHEST_HEARD)})."
    )
    numbers = [note.number for note in notes]
    lowest_shift = LOWEST_HEARD - min(numbers)
    highest_shift = HIGHEST_HEARD - max(numbers)
    if lowest_shift > highest_shift:
        return f"{problem} This melody covers too many notes to fit with any --transpose."
    if lowest_shift == highest_shift:
        return f"{problem} This melody only fits with --transpose {lowest_shift}."
    return f"{problem} This melody fits with --transpose from {lowest_shift} to {highest_shift}."


def transpose(notes, steps):
    """Shift every note by a number of semitones, leaving the timing alone."""
    problem = range_problem(notes, steps)
    if problem:
        raise ValueError(problem)
    return [note._replace(number=note.number + steps) for note in notes]
