"""Turn a MIDI file into sound with FluidSynth, a separate program."""

import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

from .notes import note_frequency
from .song_view import COUNTDOWN
from .tone import make_tone

SOUNDFONT = Path(__file__).parent.parent / "soundfonts" / "GeneralUser-GS.sf2"
LONGEST_RENDER = 300  # seconds before giving up on FluidSynth

LOUDEST = 0.5       # share of full volume; songs are scaled so their loudest moment is this
CUE_VOLUME = 0.2
CUE_START = 0.5     # seconds into the countdown; some headphones miss the very start of a sound
CUE_LENGTH = 1.0
CUE_FADE = 0.02     # a tone that starts or stops suddenly clicks


def find_synth():
    """Return the paths of FluidSynth and the SoundFont, or explain what is missing."""
    program = shutil.which("fluidsynth")
    if program is None:
        raise ValueError(
            "--play needs FluidSynth, which was not found. See the README for how to install it."
            " If you just installed it, restart your terminal and VS Code."
        )
    if not SOUNDFONT.is_file():
        raise ValueError(f"--play needs a SoundFont at {SOUNDFONT}. See the README.")
    return program, SOUNDFONT


def render(midi, sample_rate):
    """Return the whole song as 16-bit stereo sound: one row per sample."""
    program, soundfont = find_synth()
    # The folder is deleted straight away, so no copy of the song is left behind.
    with tempfile.TemporaryDirectory() as folder:
        song, sound = Path(folder, "song.mid"), Path(folder, "song.wav")
        midi.save(song)
        command = [
            program, "-n", "-i", "-q", "-r", str(int(sample_rate)),
            "-T", "wav", "-O", "s16", "-F", str(sound), str(soundfont), str(song),
        ]
        try:
            result = subprocess.run(
                command, capture_output=True, text=True, errors="replace", timeout=LONGEST_RENDER
            )
        except subprocess.TimeoutExpired:
            raise OSError(f"FluidSynth did not finish within {LONGEST_RENDER} s") from None
        if result.returncode != 0 or not sound.is_file():
            details = (result.stderr or result.stdout).strip() or "it gave no reason"
            raise OSError(f"FluidSynth could not make the music: {details}")
        with wave.open(str(sound)) as file:
            samples = np.frombuffer(file.readframes(file.getnframes()), dtype=np.int16)
    samples = samples.reshape(-1, 2)
    if not samples.any():
        raise OSError("FluidSynth made only silence. The SoundFont may be damaged.")
    return samples


def add_countdown(song, first_note, sample_rate):
    """Return the song after a countdown that plays first_note once, at a set volume."""
    countdown = np.zeros((round(COUNTDOWN * sample_rate), 2), dtype=np.int16)
    cue = make_tone(note_frequency(first_note), CUE_LENGTH, sample_rate)
    cue *= CUE_VOLUME / np.abs(cue).max()
    times = np.arange(len(cue)) / sample_rate
    cue *= np.clip(np.minimum(times, times[::-1]) / CUE_FADE, 0, 1)
    start = round(CUE_START * sample_rate)
    countdown[start : start + len(cue)] = np.round(32767 * cue)[:, np.newaxis]

    loudest = max(abs(int(song.max())), abs(int(song.min())))
    scaled = np.round(song * np.float32(LOUDEST * 32767 / loudest)).astype(np.int16)
    return np.concatenate([countdown, scaled])
