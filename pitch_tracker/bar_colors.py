"""Remember how each part of a target note was sung, for coloring its bar.

Every moment uses the scorer's own result, so the colors always agree with the score.
"""

from .score import HIT, MISS

EMPTY = "empty"        # passed, with no singing or no sound
WAITING = "waiting"    # passed, but its result has not arrived yet
UPCOMING = "upcoming"


class BarColors:
    def __init__(self, hop_seconds):
        self.hop_seconds = hop_seconds
        self._runs = {}  # note -> [start, end, result], in song time
        self._heard_until = float("-inf")

    def add(self, song_seconds, judged):
        """Note one result. judged is what Score.add() returned for it."""
        half = self.hop_seconds / 2
        start, end = song_seconds - half, song_seconds + half
        self._heard_until = end
        if judged is None or judged.result not in (HIT, MISS):
            return
        runs = self._runs.setdefault(judged.note, [])
        # The allowance is for rounding. A bigger gap means silence or lost sound.
        if runs and runs[-1][2] == judged.result and start - runs[-1][1] < half:
            runs[-1][1] = end
        else:
            runs.append([start, end, judged.result])

    def parts(self, note, now):
        """Return (start, end, kind) for each part of a note, in order and without gaps."""
        parts = []
        reached = note.start

        def fill(until, kind):
            nonlocal reached
            until = min(until, note.end)
            if until > reached:
                parts.append((reached, until, kind))
                reached = until

        for start, end, result in self._runs.get(note, []):
            fill(min(start, now), EMPTY)
            fill(min(end, now), result)
        fill(min(self._heard_until, now), EMPTY)
        fill(now, WAITING)
        fill(note.end, UPCOMING)
        return parts
