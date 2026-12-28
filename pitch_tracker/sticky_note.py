"""Choose which note name to show, without flickering between two neighbours."""

from .notes import note_name, note_number

# Halfway to the next note is 50 cents. Going past that before switching means
# a small wobble around the halfway line doesn't change the name.
SWITCH_CENTS = 65


class StickyNote:
    """Remembers the note being shown. Give it one pitch at a time, in order."""

    def __init__(self, switch_cents=SWITCH_CENTS):
        self.switch_cents = switch_cents
        self.current = None

    def update(self, pitch):
        """Return the note name to show for this pitch in Hz, or None for no note."""
        if pitch is None:
            self.current = None
            return None

        exact = note_number(pitch)
        if self.current is None or 100 * abs(exact - self.current) > self.switch_cents:
            self.current = round(exact)
        return note_name(self.current)
