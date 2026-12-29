"""Build the MIDI file for the backing music: the song without its melody."""

import mido

from .melody import DRUM_CHANNEL, read_midi

NOTE_TYPES = ("note_on", "note_off", "polytouch")


def backing_midi(path, melody_track, steps=0, keep_melody=False):
    """Return the song as a MIDI file object, shifted by a number of semitones.

    melody_track counts from 1, and its notes are left out unless keep_melody is set.
    Drums are never shifted, because their note numbers choose a drum, not a pitch.
    """
    song = read_midi(path)
    backing = mido.MidiFile(type=song.type, ticks_per_beat=song.ticks_per_beat)
    has_notes = False
    for number, messages in enumerate(song.tracks, start=1):
        silent = number == melody_track and not keep_melody
        track = mido.MidiTrack()
        waiting = 0  # each time counts from the message before, so skipped time is passed on
        for message in messages:
            waiting += message.time
            # Titles and lyrics make no sound, and odd ones can't always be written back.
            if message.is_meta and message.type != "set_tempo":
                continue
            # Only the notes go. The melody's track can also hold tempo changes, or
            # settings for a channel that another track shares.
            if message.type in NOTE_TYPES:
                if silent:
                    continue
                message = shift(message, steps)
                if message.type == "note_on" and message.velocity > 0:
                    has_notes = True
            track.append(message.copy(time=waiting))
            waiting = 0
        backing.tracks.append(track)
    if not has_notes:
        raise ValueError(
            "There is no backing music to play: every note is in the melody's track."
            " Add --keep-melody to hear that track."
        )
    return backing


def shift(message, steps):
    if message.channel == DRUM_CHANNEL:
        return message
    note = message.note + steps
    if not 0 <= note <= 127:
        raise ValueError(f"--transpose {steps} moves some backing notes outside what MIDI allows")
    return message.copy(note=note)
