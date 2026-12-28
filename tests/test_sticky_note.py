import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from pitch_tracker.notes import nearest_note
from pitch_tracker.sticky_note import StickyNote
from pitch_tracker.tone import make_tone
from test_wav_file import write_wav


def above_a3(cents):
    return 220 * 2 ** (cents / 1200)


def names_shown(cents_list, **options):
    sticky = StickyNote(**options)
    return [sticky.update(None if c is None else above_a3(c)) for c in cents_list]


def test_wobble_around_halfway_does_not_flip():
    wobble = [40, 55, 45, 60, 48, 52]
    # Without stickiness this wobble really does flip.
    assert {nearest_note(above_a3(c))[0] for c in wobble} == {"A3", "A#3"}
    assert names_shown(wobble) == ["A3"] * 6
    # Starting on the other side, it stays on the upper note instead.
    assert names_shown([60, 45, 55, 40]) == ["A#3"] * 4


def test_real_move_switches_up_and_down():
    assert names_shown([0, 100, 200, 0]) == ["A3", "A#3", "B3", "A3"]


def test_silence_starts_fresh():
    assert names_shown([0, 60, None, 60]) == ["A3", "A3", None, "A#3"]


@pytest.mark.parametrize("cents, expected", [(64, "A3"), (66, "A#3"), (-64, "A3"), (-66, "G#3")])
def test_switches_only_past_65_cents(cents, expected):
    assert names_shown([0, cents])[-1] == expected


def test_switch_point_can_be_changed():
    assert names_shown([0, 75], switch_cents=80) == ["A3", "A3"]
    assert names_shown([0, 75], switch_cents=70) == ["A3", "A#3"]


def test_file_output_holds_the_name_but_not_the_frequency(tmp_path):
    path = tmp_path / "wobble.wav"
    tones = [make_tone(220, 0.3), make_tone(above_a3(58), 0.3)]
    write_wav(path, np.concatenate(tones))
    result = subprocess.run(
        [sys.executable, "-m", "pitch_tracker", "--file", str(path)],
        cwd=Path(__file__).parent.parent, capture_output=True, text=True, check=True,
    )
    _, frequency, _, name = result.stdout.splitlines()[-1].split()
    assert float(frequency) == pytest.approx(above_a3(58), abs=0.1)
    assert nearest_note(float(frequency))[0] == "A#3"
    assert name == "A3"
