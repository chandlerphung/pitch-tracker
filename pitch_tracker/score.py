"""Score singing against a melody. Knows nothing about windows or microphones."""

import math
from bisect import bisect_right
from typing import NamedTuple

from .notes import note_number

HIT_CENTS = 40  # how far from the exact note still counts as a hit

HIT = "hit"
MISS = "miss"
SILENT = "silent"


class Judged(NamedTuple):
    """How one result was scored, so the bars can be colored to match."""
    note: object
    result: str


class Score:
    """Counts pitch results that fall during a target note.

    Lost sound needs no special case: it never produces a result, so nothing is counted.
    """

    def __init__(self, notes):
        """notes must not overlap, which keep_highest() makes sure of."""
        self.notes = sorted(notes)
        self._starts = [note.start for note in self.notes]
        self.results = 0  # results during target notes
        self.sung = 0     # those with a pitch
        self.hits = 0     # those with the right pitch

    def add(self, song_seconds, pitch):
        """Score one result. pitch is in Hz, or None for no note.

        Returns how it was judged, or None if there was no target note.
        """
        index = bisect_right(self._starts, song_seconds) - 1
        if index < 0 or song_seconds >= self.notes[index].end:
            return None  # a rest, or outside the song
        self.results += 1
        note = self.notes[index]
        if pitch is None:
            return Judged(note, SILENT)
        self.sung += 1
        cents_off = 100 * abs(note_number(pitch) - note.number)
        # The tiny allowance stops rounding from turning exactly 40 cents into a miss.
        if cents_off <= HIT_CENTS + 1e-6:
            self.hits += 1
            return Judged(note, HIT)
        return Judged(note, MISS)

    def percentages(self):
        """Return accuracy and coverage as text, each None if there is nothing to go on."""
        # Rounded down, so 100% only appears when every result counted.
        accuracy = f"{100 * self.hits // self.sung}%" if self.sung else None
        coverage = f"{100 * self.sung // self.results}%" if self.results else None
        return accuracy, coverage

    def text(self):
        accuracy, coverage = self.percentages()
        return (
            f"Accuracy: {accuracy or 'no singing heard'}"
            f"   Coverage: {coverage or 'nothing to score'}"
        )


def summary(score, voice_delay, stopped_at=None, song_length=None):
    """Return the final score as one line. Times are in seconds.

    Give stopped_at only if the song did not finish.
    """
    text = f"{score.text()}   (voice delay {1000 * voice_delay:.0f} ms)"
    if stopped_at is not None:
        played = math.floor(max(0, min(stopped_at, song_length)))
        text += f" (stopped early at {played} of {math.ceil(song_length)} s)"
    return text
