import subprocess
import sys
from pathlib import Path

import mido
import pytest

from pitch_tracker.detector import detect_pitch
from pitch_tracker.melody import (
    HIGHEST_HEARD, LOWEST_HEARD, Note, choose_track, keep_highest, load_tracks, range_problem, transpose,
)
from pitch_tracker.notes import note_number
from pitch_tracker.tone import make_tone

PROJECT = Path(__file__).parent.parent
BEAT = 480


def note(number, start, end, channel=0):
    """Two events, timed in beats from the start of the song."""
    return [
        (start, mido.Message("note_on", note=number, channel=channel)),
        (end, mido.Message("note_off", note=number, channel=channel)),
    ]


def tempo(beat, bpm):
    return [(beat, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(bpm)))]


def save(path, *tracks, type=1):
    """Write a MIDI file. Each track is a list of (beat, message)."""
    song = mido.MidiFile(type=type, ticks_per_beat=BEAT)
    for events in tracks:
        track = mido.MidiTrack()
        now = 0
        for beat, message in sorted(events, key=lambda event: event[0]):
            tick = round(beat * BEAT)
            track.append(message.copy(time=tick - now))
            now = tick
        song.tracks.append(track)
    song.save(path)
    return path


@pytest.fixture
def path(tmp_path):
    return tmp_path / "song.mid"


def only_notes(path):
    (track,) = load_tracks(path)
    return [(pytest.approx(n.start), pytest.approx(n.end), n.number) for n in track.notes]


def run_app(*args):
    return subprocess.run(
        [sys.executable, "-m", "pitch_tracker", *map(str, args)],
        cwd=PROJECT, capture_output=True, text=True,
    )


def test_beat_4_for_2_beats_at_120_bpm(path):
    save(path, tempo(0, 120) + note(60, 4, 6))
    assert only_notes(path) == [(2.0, 3.0, 60)]


def test_120_bpm_is_used_when_the_file_sets_no_tempo(path):
    save(path, note(60, 4, 6))
    assert only_notes(path) == [(2.0, 3.0, 60)]


def test_tempo_change_partway_through(path):
    # Four beats at 120 BPM take 2 s, then beats take 1 s each, so beat 6 is at 4.0 s.
    save(path, tempo(0, 120) + tempo(4, 60) + note(60, 6, 7) + note(62, 2, 5))
    # The second note is held across the change: 1 s before it and 1 s after.
    assert only_notes(path) == [(1.0, 3.0, 62), (4.0, 5.0, 60)]


def test_tempo_in_another_track_and_several_changes(path):
    save(path, tempo(0, 60) + tempo(2, 120) + tempo(4, 240), note(60, 1, 8))
    # 1 s left at 60 BPM, 1 s for two beats at 120, 1 s for four beats at 240.
    assert only_notes(path) == [(1.0, 4.0, 60)]


def test_unusual_note_endings(path):
    save(path, [
        (0, mido.Message("note_on", note=60)),
        (2, mido.Message("note_on", note=60, velocity=0)),  # means note off
        (4, mido.Message("note_on", note=62)),
        (6, mido.Message("note_on", note=62)),  # played again without ending
        (8, mido.Message("note_off", note=62)),
        (8, mido.Message("note_on", note=64)),  # never ends
        (10, mido.MetaMessage("marker", text="end")),
    ])
    assert only_notes(path) == [(0, 1, 60), (2, 3, 62), (3, 4, 62), (4, 5, 64)]


def test_drums_are_ignored(path):
    save(path, note(60, 0, 1) + note(38, 0, 4, channel=9))
    assert only_notes(path) == [(0, 0.5, 60)]


def test_higher_note_cuts_the_lower_one():
    low, high = Note(0, 4, 60), Note(1, 2, 64)
    melody = keep_highest([low, high])
    assert melody.notes == [Note(0, 1, 60), high, Note(2, 4, 60)]
    assert (melody.cut, melody.dropped) == (1, 0)


def test_lower_note_waits_for_the_higher_one_to_end():
    melody = keep_highest([Note(0, 2, 64), Note(1, 3, 60)])
    assert melody.notes == [Note(0, 2, 64), Note(2, 3, 60)]
    assert melody.cut == 1


def test_hidden_note_counts_as_cut():
    melody = keep_highest([Note(0, 3, 64), Note(1, 2, 60)])
    assert melody.notes == [Note(0, 3, 64)]
    assert (melody.cut, melody.dropped) == (1, 0)


def test_notes_that_only_touch_are_not_cut():
    notes = [Note(0, 1, 60), Note(1, 2, 64), Note(2, 3, 60), Note(3, 4, 60)]
    assert keep_highest(notes) == (notes, 0, 0)


def test_only_short_leftovers_are_dropped():
    melody = keep_highest([
        Note(0.00, 0.03, 72),  # short, but never cut
        Note(1.00, 2.03, 60),  # 30 ms sticks out after the higher note
        Note(1.50, 2.00, 64),
        Note(3.00, 4.05, 60),  # exactly 50 ms sticks out
        Note(3.50, 4.00, 64),
    ])
    assert melody.notes == [
        Note(0.00, 0.03, 72),
        Note(1.00, 1.50, 60), Note(1.50, 2.00, 64),
        Note(3.00, 3.50, 60), Note(3.50, 4.00, 64), Note(4.00, 4.05, 60),
    ]
    assert (melody.cut, melody.dropped) == (2, 1)


def test_choosing_a_track(path):
    names = [[(0, mido.MetaMessage("track_name", name=name))] for name in ("Voice", "Bass")]
    save(path, tempo(0, 120), names[0] + note(60, 0, 2), names[1] + note(40, 0, 4))
    tracks = load_tracks(path)
    assert [(t.number, t.name) for t in tracks] == [(2, "Voice"), (3, "Bass")]
    assert choose_track(tracks) is None
    assert choose_track(tracks, 3).name == "Bass"
    with pytest.raises(ValueError, match="Tracks with notes: 2, 3"):
        choose_track(tracks, 1)

    listing = run_app("--melody", path)
    assert listing.returncode == 0
    assert "Voice" in listing.stdout and "Bass" in listing.stdout
    assert "--track" in listing.stdout

    chosen = run_app("--melody", path, "--track", 3)
    assert chosen.stdout.splitlines()[-1].split() == ["0.00", "2.00", "E2"]


def test_printed_message_counts_cuts_and_dropped_pieces(path):
    # At 120 BPM, 0.06 of a beat is 30 ms.
    save(path, note(60, 0, 2.06) + note(64, 1, 2))
    output = run_app("--melody", path).stdout
    assert "Notes cut to keep the highest: 1" in output
    assert "Leftover pieces under 50 ms dropped: 1" in output
    assert [line.split() for line in output.splitlines()[-2:]] == [
        ["0.00", "0.50", "C4"], ["0.50", "0.50", "E4"],
    ]


def test_missing_file_is_a_clear_error(tmp_path):
    result = run_app("--melody", tmp_path / "missing.mid")
    assert result.returncode == 2
    assert "File not found" in result.stderr


@pytest.mark.parametrize("damage", [lambda data: b"not a midi file", lambda data: data[:-10], lambda data: b""])
def test_bad_file_is_a_clear_error(path, damage):
    save(path, note(60, 0, 1))
    path.write_bytes(damage(path.read_bytes()))
    result = run_app("--melody", path)
    assert result.returncode == 2
    assert "Not a readable MIDI file" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize("events", [tempo(0, 120), note(38, 0, 1, channel=9)])
def test_no_notes_is_a_clear_error(path, events):
    save(path, events)
    result = run_app("--melody", path)
    assert result.returncode == 2
    assert "No notes found" in result.stderr


@pytest.mark.parametrize("options, message", [
    (["--track", "1"], "--track only works with --melody"),
    (["--transpose", "2"], "--transpose only works with --melody"),
    (["--melody", "a.mid", "--live"], "--melody cannot be combined"),
    (["--melody", "a.mid", "440"], "--melody cannot be combined"),
])
def test_wrong_options_are_errors(options, message):
    result = run_app(*options)
    assert result.returncode == 2
    assert message in result.stderr


def test_twinkle():
    (track,) = load_tracks(PROJECT / "songs" / "twinkle.mid")
    melody = keep_highest(track.notes)
    assert (melody.cut, melody.dropped) == (0, 0)
    assert [n.number for n in melody.notes[:7]] == [48, 48, 55, 55, 57, 57, 55]
    assert len(melody.notes) == 42
    assert max(n.number for n in melody.notes) == 57
    # 48 beats at 100 BPM.
    assert melody.notes[-1].end == pytest.approx(28.8)


@pytest.mark.parametrize("steps", [-7, 0, 5])
def test_transpose_shifts_notes_but_not_timing(steps):
    notes = [Note(0, 1, 60), Note(1.5, 2, 67)]
    assert transpose(notes, steps) == [Note(0, 1, 60 + steps), Note(1.5, 2, 67 + steps)]


def test_transpose_allows_exactly_the_range_the_detector_hears():
    notes = [Note(0, 1, 60), Note(1, 2, 72)]
    assert min(n.number for n in transpose(notes, -22)) == LOWEST_HEARD
    assert max(n.number for n in transpose(notes, 12)) == HIGHEST_HEARD

    with pytest.raises(ValueError) as low:
        transpose(notes, -23)
    assert str(low.value) == (
        "C4 at 0.00 s would become C#2, outside the range the detector can hear (D2 to C6)."
        " This melody fits with --transpose from -22 to 12."
    )
    with pytest.raises(ValueError, match="C5 at 1.00 s would become C#6, outside"):
        transpose(notes, 13)


def test_range_advice_when_little_or_nothing_fits():
    widest = [Note(0, 1, 30), Note(1, 2, 76)]
    assert "only fits with --transpose 8" in range_problem(widest)
    assert range_problem(transpose(widest, 8)) is None
    assert "too many notes to fit" in range_problem([Note(0, 1, 30), Note(1, 2, 77)])


@pytest.mark.parametrize("sample_rate", [44100, 48000])
@pytest.mark.parametrize("number", [LOWEST_HEARD, HIGHEST_HEARD])
@pytest.mark.parametrize("cents", [-50, 0, 50])
def test_detector_really_hears_the_ends_of_the_range(sample_rate, number, cents):
    sung = number + cents / 100
    tone = make_tone(440 * 2 ** ((sung - 69) / 12), 0.1, sample_rate)[:2048]
    assert note_number(detect_pitch(tone, sample_rate)) == pytest.approx(sung, abs=0.05)


def test_transpose_from_the_command_line(path):
    save(path, note(60, 0, 2))
    shifted = run_app("--melody", path, "--transpose", "-5").stdout
    assert "Transposed by -5" in shifted
    assert shifted.splitlines()[-1].split() == ["0.00", "1.00", "G3"]

    too_high = run_app("--melody", path, "--transpose", "30")
    assert too_high.returncode == 2
    assert "C4 at 0.00 s would become F#6" in too_high.stderr


def test_file_already_out_of_range_is_listed_with_a_warning(path):
    save(path, note(36, 0, 2))
    listed = run_app("--melody", path)
    assert listed.returncode == 0
    assert "Warning: C2 at 0.00 s is outside" in listed.stdout
    assert "--transpose from 2 to 48" in listed.stdout
    assert listed.stdout.splitlines()[-1].split() == ["0.00", "1.00", "C2"]

    # Asking for a shift makes it an error, even a shift of nothing.
    assert run_app("--melody", path, "--transpose", "0").returncode == 2
