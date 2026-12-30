"""Draws the real window off screen, with a fake microphone."""

import importlib
import sys
import types

import numpy as np
import pytest

from pitch_tracker import theme
from pitch_tracker.melody import Note
from pitch_tracker.pitch_line import Result, ResultsQueue
from pitch_tracker.song_view import SongView, clock_text, song_title

HOP = 1024 / 48000
A3 = 220.0


@pytest.fixture
def make_window(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setitem(sys.modules, "sounddevice", types.ModuleType("sounddevice"))
    for name in ("microphone", "window"):
        monkeypatch.delitem(sys.modules, f"pitch_tracker.{name}", raising=False)
    # "from pitch_tracker import window" could return an old copy, loaded with another test's fake.
    window = importlib.import_module("pitch_tracker.window")

    app = window.QtWidgets.QApplication.instance() or window.QtWidgets.QApplication([])
    clock = types.SimpleNamespace(now=100.0)
    monkeypatch.setattr(window.time, "perf_counter", lambda: clock.now)
    session = types.SimpleNamespace(sample_rate=48000.0, audio_system="fake", check=lambda: None)
    made = []

    def make(notes=None, **options):
        song = SongView(notes, options.pop("voice_delay", 0.0)) if notes else None
        shown = window.PitchWindow(session, ResultsQueue(), song=song, **options)
        shown.timer.stop()
        shown.resize(1000, 700)
        shown.sample_time = 0.0
        made.append(shown)

        def sing(seconds, pitch):
            for _ in range(round(seconds / HOP)):
                shown.sample_time += HOP
                clock.now += HOP
                shown.results.put(Result(shown.sample_time, pitch, pitch and "A3"))
                shown.refresh()

        shown.sing = sing
        return shown

    yield make
    for shown in made:
        shown.close()
        shown.deleteLater()
    app.processEvents()
    for name in ("microphone", "window"):
        sys.modules.pop(f"pitch_tracker.{name}", None)


def color_at(window, seconds, height):
    graph = window.graph
    image = window.grab().toImage()
    place = graph.mapTo(window, graph.rect().topLeft())
    return image.pixelColor(
        round(place.x() + graph.x(seconds)), round(place.y() + graph.y(height))
    ).name()


def test_hit_and_missed_parts_of_a_bar_get_their_colors(make_window):
    window = make_window([Note(0, 4, 57), Note(4.5, 8, 57)])
    window.sing(3 + 2 * HOP, None)
    window.sing(1, A3)
    window.sing(1, 2 * A3)
    window.sing(1, None)
    # Near the bar's top edge, clear of the voice line through its middle.
    assert color_at(window, -2.5, 57.3) == theme.HIT
    assert color_at(window, -1.5, 57.3) == theme.MISS
    assert color_at(window, -0.5, 57.3) == theme.PANEL
    assert color_at(window, 2.5, 57.3) == theme.UPCOMING


@pytest.mark.parametrize("voice_delay", [0.0, 0.16])
def test_dot_is_at_the_newest_measured_point_and_hides_in_silence(make_window, voice_delay):
    window = make_window([Note(0, 4, 57)], voice_delay=voice_delay)
    window.sing(4, A3)
    seconds, height = window.graph.dot
    assert seconds == pytest.approx(-voice_delay, abs=0.03)
    assert height == pytest.approx(57)
    assert color_at(window, seconds, height) == theme.TEXT
    # Nothing is drawn after the newest point.
    assert max(piece[0][-1] for piece in window.graph.pieces) == seconds
    window.sing(0.1, None)
    assert window.graph.dot is None
    window.sing(0.1, A3)
    assert window.graph.dot is not None


def test_countdown_then_song_then_end_screen(make_window):
    window = make_window([Note(0, 1, 57)], title="Demo", voice_delay=0.1)
    window.sing(0.5, None)
    assert window.graph.countdown == "3"
    window.sing(2, None)
    assert window.graph.countdown == "1"
    window.sing(1, A3)
    assert window.graph.countdown is None
    assert window.pages.currentIndex() == 0
    window.sing(3, A3)
    assert window.pages.currentIndex() == 1
    assert all(card.isHidden() for card in window.cards)
    assert [card.number.text() for card in window.end_cards] == ["100%", "100%"]
    assert "voice delay of 100 ms" in window.end_caption.text()
    assert window.progress.share == 1


def test_graph_stays_in_place_and_reviewable_after_the_song(make_window):
    window = make_window([Note(0, 3, 57)])
    window.grab()  # lays the window out
    before = window.graph.geometry()
    window.sing(5, None)
    window.sing(5, A3)
    window.grab()
    assert window.pages.currentIndex() == 1
    assert window.graph.geometry() == before
    # The song stops 1 s after its last note, so that note ends 1 s left of the now line.
    assert color_at(window, -1.5, 57.3) == theme.HIT
    assert color_at(window, -3.5, 57.3) == theme.PANEL
    picture = window.graph.grab().toImage()
    window.sing(2, 2 * A3)
    assert window.graph.grab().toImage() == picture


def test_end_screen_when_nothing_was_sung(make_window):
    window = make_window([Note(0, 1, 57)])
    window.sing(6, None)
    assert [card.number.text() for card in window.end_cards] == ["\u2013", "0%"]
    assert window.end_caption.text().startswith("No singing heard")


def test_plain_window_has_no_song_parts(make_window):
    window = make_window()
    window.sing(2, A3)
    assert window.note_label.text() == "A3"
    assert window.graph.dot == (0, pytest.approx(57))
    assert color_at(window, 0, 57) == theme.TEXT
    assert not hasattr(window, "cards")
    window.sing(0.1, None)
    assert window.graph.dot is None


def test_line_breaks_at_gaps_and_keeps_every_measured_point():
    from pitch_tracker.graph import split_line

    heights = np.array([np.nan, 1, 2, np.nan, np.nan, 3, np.nan])
    pieces = split_line(np.arange(7.0), heights)
    assert [(list(x), list(y)) for x, y in pieces] == [([1, 2], [1, 2]), ([5], [3])]
    assert split_line(np.empty(0), np.empty(0)) == []


def test_an_error_is_shown_and_stops_the_picture(make_window):
    window = make_window([Note(0, 1, 57)])
    window.sing(1, A3)

    def fail():
        raise OSError("mic unplugged")

    window.session = types.SimpleNamespace(check=fail)
    window.refresh()
    assert window.error_label.text() == "Stopped: mic unplugged"
    assert not window.error_label.isHidden()


@pytest.mark.parametrize("path, title", [
    ("songs/jingle-bells.mid", "Jingle Bells"),
    ("songs/private/careless.mid", "Careless"),
    ("DON'T_stop.mid", "Don't Stop"),
])
def test_title_comes_from_the_file_name(path, title):
    assert song_title(path) == title


@pytest.mark.parametrize("seconds, text", [(-2, "0:00"), (59.9, "0:59"), (65, "1:05")])
def test_clock_text(seconds, text):
    assert clock_text(seconds) == text
