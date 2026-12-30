"""Detect the note of a generated tone, the notes in a WAV file, or live singing.

Can also list the melody in a MIDI file.

Usage: python -m pitch_tracker 440
       python -m pitch_tracker --file recording.wav
       python -m pitch_tracker --live [--audio-system mme|wasapi]
       python -m pitch_tracker --window [--audio-system mme|wasapi] [--debug]
       python -m pitch_tracker --window --melody song.mid [--voice-delay 100]
       python -m pitch_tracker --window --melody song.mid --play --audio-system wasapi
       python -m pitch_tracker --melody song.mid [--track 2] [--transpose -5]
"""

import argparse

from .detector import detect_pitch
from .notes import nearest_note, note_name
from .sticky_note import StickyNote
from .tone import make_tone
from .tracker import track_pitch
from .wav_file import read_wav


def show_tone(frequency):
    pitch = detect_pitch(make_tone(frequency))
    if pitch is None:
        print("No clear pitch found")
    else:
        note, cents = nearest_note(pitch)
        print(f"Played {frequency:.2f} Hz, detected {pitch:.2f} Hz: {note} ({cents:+.1f} cents)")


def show_file(path):
    results = track_pitch(*read_wav(path))
    if not results:
        print("Recording is too short to analyze")
    sticky = StickyNote()
    for seconds, pitch in results:
        note = sticky.update(pitch)
        if pitch is None:
            print(f"{seconds:7.2f}s  no note")
        else:
            print(f"{seconds:7.2f}s  {pitch:7.2f} Hz  {note}")


def pick_melody(path, track_number, steps):
    """Describe the melody and return its notes, or list the tracks and return None."""
    # Imported here so the other modes work without mido.
    from .melody import choose_track, keep_highest, load_tracks, range_problem, transpose

    tracks = load_tracks(path)
    track = choose_track(tracks, track_number)
    if track is None:
        print("Several tracks have notes. Choose one with --track:")
        for number, name, notes in tracks:
            pitches = [note.number for note in notes]
            lowest, highest = note_name(min(pitches)), note_name(max(pitches))
            print(f"{number:4}  {name}: {len(notes)} notes, {lowest} to {highest}")
        return None

    melody = keep_highest(track.notes)
    notes = melody.notes if steps is None else transpose(melody.notes, steps)
    print(f"Track {track.number}: {track.name}, {len(notes)} notes")
    if melody.cut:
        print(f"Notes cut to keep the highest: {melody.cut}")
        print(f"Leftover pieces under 50 ms dropped: {melody.dropped}")
    if steps is not None:
        print(f"Transposed by {steps:+d}")
    else:
        problem = range_problem(notes)
        if problem:
            print(f"Warning: {problem}")
    return notes


def show_melody(path, track_number, steps):
    notes = pick_melody(path, track_number, steps)
    if notes is None:
        return
    print("Start (s)  Length (s)  Note")
    for start, end, number in notes:
        print(f"{start:9.2f}  {end - start:10.2f}  {note_name(number)}")


def open_window(args):
    options = {"debug": args.debug}
    if args.melody is not None:
        # Before the window's imports, so a wrong file or track shows up straight away.
        options["melody"] = pick_melody(args.melody, args.track, args.transpose)
        options["voice_delay"] = (args.voice_delay or 0) / 1000
        if options["melody"] is None:
            return
        from .song_view import song_title

        options["title"] = song_title(args.melody)
    if args.play:
        from .backing import backing_midi
        from .melody import choose_track, load_tracks
        from .synth import find_synth

        find_synth()  # so that a missing program shows up before the window opens
        track = choose_track(load_tracks(args.melody), args.track)
        options["backing"] = backing_midi(
            args.melody, track.number, args.transpose or 0, args.keep_melody
        )
    from .window import show_window

    show_window(args.audio_system, **options)


parser = argparse.ArgumentParser(prog="pitch_tracker")
parser.add_argument("frequency", type=float, nargs="?", help="tone to generate in Hz (default 440)")
parser.add_argument("--file", help="16-bit WAV file to analyze")
parser.add_argument("--live", action="store_true", help="show notes from the microphone")
parser.add_argument("--window", action="store_true", help="draw live pitch in a window")
parser.add_argument(
    "--audio-system", choices=["mme", "wasapi"],
    help="Windows audio system for --live or --window (default: the computer's default microphone)",
)
parser.add_argument(
    "--debug", action="store_true", help="with --window, press S to save the last 10 seconds"
)
parser.add_argument("--melody", help="MIDI file whose notes to list, or to scroll with --window")
parser.add_argument("--track", type=int, help="track number to use with --melody")
parser.add_argument(
    "--transpose", type=int, metavar="N",
    help="with --melody, shift every note except drums by N semitones (can be negative)",
)
parser.add_argument(
    "--voice-delay", type=float, metavar="MS",
    help="with --window and --melody, draw the voice this much earlier (0 to 1000 ms, default 0)",
)
parser.add_argument(
    "--play", action="store_true",
    help="with --window and --melody, play the rest of the song (needs --audio-system wasapi)",
)
parser.add_argument(
    "--keep-melody", action="store_true", help="with --play, play the melody's track too"
)
args = parser.parse_args()

if args.live and (args.frequency is not None or args.file is not None):
    parser.error("--live cannot be combined with a frequency or a file")
if args.window and (args.live or args.frequency is not None or args.file is not None):
    parser.error("--window cannot be combined with --live, a frequency or a file")
if args.audio_system is not None and not (args.live or args.window):
    parser.error("--audio-system only works with --live or --window")
if args.debug and not args.window:
    parser.error("--debug only works with --window")
if args.melody is not None and (
    args.live or args.frequency is not None or args.file is not None
):
    parser.error("--melody cannot be combined with other modes, except --window")
if args.voice_delay is not None:
    if not (args.window and args.melody is not None):
        parser.error("--voice-delay only works with --window and --melody")
    if not 0 <= args.voice_delay <= 1000:
        parser.error("--voice-delay must be between 0 and 1000 ms")
if args.play and not (args.window and args.melody is not None):
    parser.error("--play only works with --window and --melody")
if args.play and args.audio_system != "wasapi":
    # With MME, microphone timestamps can be wrong, so the bars might not match the music.
    parser.error("--play needs --audio-system wasapi")
if args.keep_melody and not args.play:
    parser.error("--keep-melody only works with --play")
if args.track is not None and args.melody is None:
    parser.error("--track only works with --melody")
if args.transpose is not None and args.melody is None:
    parser.error("--transpose only works with --melody")
if args.frequency is not None and args.file is not None:
    parser.error("give a frequency or a file, not both")

if args.live:
    try:
        # Imported here so the other modes work without sounddevice or a microphone.
        from .microphone import show_live
        show_live(args.audio_system)
    except (OSError, ValueError) as error:
        parser.error(str(error))
elif args.window:
    try:
        open_window(args)
    except (OSError, ValueError) as error:
        parser.error(str(error))
elif args.melody is not None:
    try:
        show_melody(args.melody, args.track, args.transpose)
    except (OSError, ValueError) as error:
        parser.error(str(error))
elif args.file is not None:
    try:
        show_file(args.file)
    except (OSError, ValueError) as error:
        parser.error(str(error))
else:
    frequency = 440 if args.frequency is None else args.frequency
    if not 70 <= frequency <= 1100:
        parser.error("frequency must be between 70 and 1100 Hz")
    show_tone(frequency)
