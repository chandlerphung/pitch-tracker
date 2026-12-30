"""Work out where a song's notes and the singer's voice go on screen.

Knows nothing about windows. Song times are in seconds, with 0 at the start of the song.
"""

import math
from pathlib import Path
from string import capwords

import numpy as np

PAST_SHOWN = 5     # seconds left of the now line
FUTURE_SHOWN = 5   # seconds right of it
COUNTDOWN = 3
AFTER_LAST_NOTE = 1  # seconds to keep scrolling, so the end of the last note can be seen
NOTE_MARGIN = 5    # note steps shown above and below the melody

LONGEST_WAIT = 0.25  # seconds without sound before the song waits too
CATCH_UP_RATE = 3    # share of any error corrected per second


class MicClock:
    """The microphone's sample count, smoothed so that scrolling isn't jerky.

    Results come in bursts. The computer's clock fills in the time between them, but is
    always pulled back to the sample count, so the two can't drift apart.
    """

    def __init__(self):
        self.first = None  # sample time of the first result
        self._newest = self._newest_at = None
        self._shown = self._shown_at = None

    def heard(self, sample_seconds, computer_seconds):
        """Note the newest result's sample time, and when it was collected."""
        if self.first is None:
            self.first = sample_seconds
        self._newest = sample_seconds
        self._newest_at = computer_seconds

    def now(self, computer_seconds):
        """Return the current sample time, or None before any result. Never goes backwards."""
        if self._newest is None:
            return None
        waited = computer_seconds - self._newest_at
        target = self._newest + min(waited, LONGEST_WAIT)
        if self._shown is None:
            self._shown = target
        elif waited < LONGEST_WAIT:
            passed = computer_seconds - self._shown_at
            guess = self._shown + passed
            error = target - guess
            # A big jump forward means blocks were dropped, so there is nothing to smooth.
            pull = 1 if error > LONGEST_WAIT else min(1, CATCH_UP_RATE * passed)
            self._shown = max(self._shown, guess + pull * error)
        self._shown_at = computer_seconds
        return self._shown


class SongView:
    """Places a melody and a voice around the now line, both timed by the microphone."""

    def __init__(self, notes, voice_delay=0.0, waits_for_music=False):
        self.notes = notes
        self.voice_delay = voice_delay
        self.clock = MicClock()
        self.waits_for_music = waits_for_music
        self.music_start = None  # mic sample time when the music's countdown started
        # The voice arrives late by voice_delay, so wait for the end of it too.
        self.length = max(note.end for note in notes)
        self.stop_at = self.length + AFTER_LAST_NOTE + voice_delay

    def song_time(self, sample_seconds):
        """Convert sample time to song time. The song starts after the countdown."""
        start = self.clock.first if self.music_start is None else self.music_start
        return sample_seconds - start - COUNTDOWN

    def voice_time(self, sample_seconds):
        """Return the song time a sound was meant for. Both drawing and scoring use this."""
        return self.song_time(sample_seconds) - self.voice_delay

    def finished(self, now):
        """Return whether the voice for the whole song has arrived."""
        return now - self.voice_delay >= self.length

    def now(self, computer_seconds):
        """Return the song time at the now line. It stops moving once the song is over."""
        sample_seconds = self.clock.now(computer_seconds)
        if sample_seconds is None or (self.waits_for_music and self.music_start is None):
            return -COUNTDOWN
        # Music that is on its way to the headphones hasn't started yet.
        return max(-COUNTDOWN, min(self.song_time(sample_seconds), self.stop_at))

    def bars(self, now):
        """Return (left edge, right edge, note number) for each note in view.

        Edges are in seconds from the now line.
        """
        return [
            (note.start - now, note.end - now, note.number) for note in self.visible_notes(now)
        ]

    def visible_notes(self, now):
        return [
            note for note in self.notes
            if note.end - now > -PAST_SHOWN and note.start - now < FUTURE_SHOWN
        ]

    def voice(self, sample_seconds, heights, now):
        """Return the voice line's points, in seconds from the now line and never right of it."""
        if len(sample_seconds) == 0:
            return sample_seconds, heights
        x = self.voice_time(np.asarray(sample_seconds)) - now
        visible = x <= 0
        return x[visible], np.asarray(heights)[visible]

    def note_range(self):
        """Return the lowest and highest note numbers to show."""
        numbers = [note.number for note in self.notes]
        return min(numbers) - NOTE_MARGIN, max(numbers) + NOTE_MARGIN


def song_title(path):
    """Turn a file name into a title, such as jingle-bells.mid -> Jingle Bells."""
    return capwords(Path(path).stem.replace("-", " ").replace("_", " "))


def clock_text(seconds):
    """Return minutes and seconds, such as 1:05."""
    minutes, seconds = divmod(int(max(0, seconds)), 60)
    return f"{minutes}:{seconds:02d}"


def countdown_text(now):
    """Return "3", "2" or "1" before the song starts, then None."""
    return str(math.ceil(-now)) if now < 0 else None
