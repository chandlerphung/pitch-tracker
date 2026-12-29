"""Score singing against a melody. Knows nothing about windows or microphones."""

import math
from bisect import bisect_right

from .notes import note_number

HIT_CENTS = 40  # how far from the exact note still counts as a hit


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
        """Score one result. pitch is in Hz, or None for no note."""
        index = bisect_right(self._starts, song_seconds) - 1
        if index < 0 or song_seconds >= self.notes[index].end:
            return  # a rest, or outside the song
        self.results += 1
        if pitch is None:
            return
        self.sung += 1
        cents_off = 100 * abs(note_number(pitch) - self.notes[index].number)
        # The tiny allowance stops rounding from turning exactly 40 cents into a miss.
        if cents_off <= HIT_CENTS + 1e-6:
            self.hits += 1

    def text(self):
        # Rounded down, so 100% only appears when every result counted.
        accuracy = f"{100 * self.hits // self.sung}%" if self.sung else "no singing heard"
        coverage = f"{100 * self.sung // self.results}%" if self.results else "nothing to score"
        return f"Accuracy: {accuracy}   Coverage: {coverage}"


def summary(score, voice_delay, stopped_at=None, song_length=None):
    """Return the final score as one line. Times are in seconds.

    Give stopped_at only if the song did not finish.
    """
    text = f"{score.text()}   (voice delay {1000 * voice_delay:.0f} ms)"
    if stopped_at is not None:
        played = math.floor(max(0, min(stopped_at, song_length)))
        text += f" (stopped early at {played} of {math.ceil(song_length)} s)"
    return text
