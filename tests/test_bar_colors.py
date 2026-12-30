import pytest

from pitch_tracker import theme
from pitch_tracker.bar_colors import EMPTY, UPCOMING, WAITING, BarColors
from pitch_tracker.melody import Note
from pitch_tracker.score import HIT, MISS, SILENT, Judged, Score

HOP = 0.02
NOTE = Note(0, 1, 57)
A3 = 220


def sing(pitches, notes=(NOTE,), skip=()):
    """Score one pitch per hop, starting at time 0, and color the bars from the results."""
    score, colors = Score(notes), BarColors(HOP)
    for number, pitch in enumerate(pitches):
        if number not in skip:
            colors.add(number * HOP, score.add(number * HOP, pitch))
    return score, colors


def rounded(parts):
    return [(pytest.approx(start), pytest.approx(end), kind) for start, end, kind in parts]


def test_scorer_says_how_each_result_was_judged():
    score = Score([NOTE])
    assert score.add(0.1, A3) == Judged(NOTE, HIT)
    assert score.add(0.2, 2 * A3) == Judged(NOTE, MISS)
    assert score.add(0.3, None) == Judged(NOTE, SILENT)
    assert score.add(1.5, A3) is None


def test_bar_shows_hits_misses_silence_and_what_is_still_to_come():
    _, colors = sing([A3] * 10 + [300] * 10 + [None] * 10)
    assert rounded(colors.parts(NOTE, 0.65)) == [
        (0, 0.19, HIT), (0.19, 0.39, MISS), (0.39, 0.59, EMPTY),
        (0.59, 0.65, WAITING), (0.65, 1, UPCOMING),
    ]


def test_note_not_reached_yet_is_all_upcoming():
    _, colors = sing([])
    assert colors.parts(NOTE, -2) == [(0, 1, UPCOMING)]


def test_lost_sound_leaves_an_empty_part():
    _, colors = sing([A3] * 60, skip=range(20, 30))
    # The result at exactly 1 s is after the note, so the last half hop has no result.
    assert rounded(colors.parts(NOTE, 5)) == [
        (0, 0.39, HIT), (0.39, 0.59, EMPTY), (0.59, 0.99, HIT), (0.99, 1, EMPTY),
    ]


def test_colors_agree_with_the_score():
    pitches = [A3 if number % 7 else 300 for number in range(50)]
    score, colors = sing(pitches)
    parts = colors.parts(NOTE, 5)
    green = sum(end - start for start, end, kind in parts if kind == HIT)
    red = sum(end - start for start, end, kind in parts if kind == MISS)
    # The first result is centered on the note's start, so half of it is outside the bar.
    assert green / HOP == pytest.approx(score.hits)
    assert red / HOP == pytest.approx(score.sung - score.hits - 0.5)


def test_result_colors_only_the_note_it_was_scored_on():
    after = Note(1, 2, 60)
    _, colors = sing([A3] * 100, notes=(NOTE, after))
    assert {kind for *_, kind in colors.parts(NOTE, 5)} == {HIT, EMPTY}
    # Only the sliver before the first result of the note, less than one hop, is uncolored.
    assert sum(end - start for start, end, kind in colors.parts(NOTE, 5) if kind == EMPTY) < HOP
    assert MISS in {kind for *_, kind in colors.parts(after, 5)}


def brightness(color):
    """Relative luminance, as defined for web accessibility."""
    parts = [int(color[place : place + 2], 16) / 255 for place in (1, 3, 5)]
    red, green, blue = [
        part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in parts
    ]
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one, two):
    dark, light = sorted([brightness(one), brightness(two)])
    return (light + 0.05) / (dark + 0.05)


def test_green_and_red_differ_in_brightness_too():
    assert contrast(theme.HIT, theme.MISS) >= 3


@pytest.mark.parametrize("color", [theme.TEXT, theme.QUIET_TEXT, theme.HIT, theme.MISS])
def test_colors_stand_out_from_the_panel(color):
    assert contrast(color, theme.PANEL) >= 3
