import math

import numpy as np
import pytest

from pitch_tracker.detector import detect_pitch
from pitch_tracker.notes import nearest_note
from pitch_tracker.tone import make_tone


def cents_apart(a, b):
    return abs(1200 * math.log2(a / b))


@pytest.mark.parametrize("frequency", [82.41, 110, 220, 261.63, 440, 660, 880, 1046.5])
def test_pure_tones(frequency):
    assert cents_apart(detect_pitch(make_tone(frequency)), frequency) < 5


@pytest.mark.parametrize("frequency", [110, 220, 440])
def test_voice_like_tone_is_not_an_octave_off(frequency):
    # Voices contain overtones, which can be louder than the note itself.
    sound = 0.3 * make_tone(frequency) + make_tone(2 * frequency) + 0.5 * make_tone(3 * frequency)
    assert cents_apart(detect_pitch(sound), frequency) < 5


def test_silence_has_no_pitch():
    assert detect_pitch(np.zeros(4410)) is None


def test_noise_has_no_pitch():
    noise = np.random.default_rng(0).normal(0, 0.2, 4410)
    assert detect_pitch(noise) is None


def test_too_little_sound_is_an_error():
    with pytest.raises(ValueError):
        detect_pitch(np.zeros(100))


@pytest.mark.parametrize("frequency, note", [(440, "A4"), (261.63, "C4"), (82.41, "E2")])
def test_note_names(frequency, note):
    name, cents = nearest_note(frequency)
    assert name == note
    assert abs(cents) < 1


def test_sharp_and_flat():
    assert nearest_note(445)[1] > 0
    assert nearest_note(435)[1] < 0
