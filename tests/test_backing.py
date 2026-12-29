import mido
import pytest

from pitch_tracker.backing import backing_midi
from pitch_tracker.melody import load_tracks
from test_melody import BEAT, note, save, tempo


def velocity_on(message):
    return message.type == "note_on" and message.velocity > 0


def notes_on(midi, track):
    """Return (tick, note number) for each note that starts in one track, counted from 1."""
    tick, found = 0, []
    for message in midi.tracks[track - 1]:
        tick += message.time
        if velocity_on(message):
            found.append((tick, message.note))
    return found


@pytest.fixture
def song(tmp_path):
    """Track 1 is the melody, 2 is a bass line and 3 is drums."""
    return save(
        tmp_path / "song.mid",
        note(60, 0, 1) + tempo(1, 60) + note(62, 2, 3),
        note(36, 0, 4, channel=1),
        note(38, 1, 2, channel=9),
    )


def test_melody_is_left_out_and_the_rest_is_kept(song):
    backing = backing_midi(song, 1)
    assert [notes_on(backing, track) for track in (1, 2, 3)] == [[], [(0, 36)], [(BEAT, 38)]]


def test_keep_melody_keeps_every_track(song):
    backing = backing_midi(song, 1, keep_melody=True)
    assert notes_on(backing, 1) == [(0, 60), (2 * BEAT, 62)]
    assert notes_on(backing, 2) == [(0, 36)]


def test_transpose_shifts_everything_except_drums(song):
    backing = backing_midi(song, 1, steps=-5, keep_melody=True)
    assert notes_on(backing, 1) == [(0, 55), (2 * BEAT, 57)]
    assert notes_on(backing, 2) == [(0, 31)]
    assert notes_on(backing, 3) == [(BEAT, 38)]


def test_note_endings_are_shifted_too(song):
    offs = [m.note for m in backing_midi(song, 1, steps=2).tracks[1] if m.type == "note_off"]
    assert offs == [38]


def test_tempo_change_in_the_melody_track_survives(song):
    (change,) = [m for m in backing_midi(song, 1).tracks[0] if m.type == "set_tempo"]
    assert (change.tempo, change.time) == (mido.bpm2tempo(60), BEAT)


def test_other_messages_and_timing_survive_when_text_and_notes_go(tmp_path):
    path = save(
        tmp_path / "song.mid",
        note(60, 0, 1) + [
            (0.5, mido.MetaMessage("lyrics", text="la")),
            (2, mido.Message("program_change", program=5)),
        ],
        note(40, 0, 1, channel=1),
    )
    (message,) = backing_midi(path, 1).tracks[0]
    assert (message.type, message.time) == ("program_change", 2 * BEAT)


def test_result_can_be_saved_and_has_the_same_timing(song, tmp_path):
    backing_midi(song, 1).save(tmp_path / "backing.mid")
    (before,) = [t for t in load_tracks(song) if t.number == 2]
    (after,) = load_tracks(tmp_path / "backing.mid")
    assert after.notes == before.notes


def test_nothing_left_to_play_is_a_clear_error(tmp_path):
    path = save(tmp_path / "song.mid", note(60, 0, 1))
    with pytest.raises(ValueError, match="--keep-melody"):
        backing_midi(path, 1)
    assert notes_on(backing_midi(path, 1, keep_melody=True), 1) == [(0, 60)]


def test_transpose_too_far_for_midi_is_a_clear_error(song):
    with pytest.raises(ValueError, match="outside what MIDI allows"):
        backing_midi(song, 1, steps=-37)
