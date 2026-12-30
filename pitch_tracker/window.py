"""Draw the pitch being sung as a moving line in a desktop window.

Import this only for window mode: it needs PySide6 and a microphone.
"""

import signal
import threading
import time
from contextlib import nullcontext

from PySide6 import QtCore, QtGui, QtWidgets

from . import theme
from .bar_colors import BarColors
from .debug_capture import SECONDS_KEPT, Chunk, DebugCapture, save_capture
from .graph import Bar, Graph
from .live import BLOCK_SIZE
from .microphone import LiveSession
from .music_sync import MusicSync
from .pitch_line import (
    HIGHEST_NOTE, LOWEST_NOTE, SECONDS_SHOWN, PitchLine, Result, ResultsQueue,
)
from .score import Score, summary
from .song_view import (
    COUNTDOWN, FUTURE_SHOWN, PAST_SHOWN, SongView, clock_text, countdown_text,
)
from .tracker import HOP

REDRAW_MS = 33  # about 30 times a second
SYNC_SECONDS = 1  # of the countdown, spent lining the bars up with the music
LONGEST_WARM_UP = 10  # seconds for the headphones to start playing steadily
NOTHING = "\u2013"  # shown where there is no note or score


def label(text, name, align=QtCore.Qt.AlignmentFlag.AlignCenter):
    """Return a label. name picks its look from the theme's style sheet."""
    made = QtWidgets.QLabel(text)
    made.setObjectName(name)
    made.setAlignment(align)
    return made


class Card(QtWidgets.QFrame):
    """A rounded box with a heading and one number."""

    def __init__(self, heading, size, number_name, align):
        super().__init__()
        self.setObjectName("card")
        self.setFixedSize(*size)
        self.number = label(NOTHING, number_name, align)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(0)
        layout.addWidget(label(heading, "small", align))
        layout.addWidget(self.number, stretch=1)

    def show_number(self, text):
        self.number.setText(text or NOTHING)


class ProgressBar(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.share = 0.0
        self.setFixedHeight(theme.PROGRESS_HEIGHT)

    def show_share(self, share):
        self.share = min(1, max(0, share))
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        radius = self.height() / 2
        painter.setBrush(QtGui.QColor(theme.PANEL))
        painter.drawRoundedRect(self.rect(), radius, radius)
        done = QtCore.QRectF(0, 0, self.width() * self.share, self.height())
        painter.setBrush(QtGui.QColor(theme.ACCENT))
        painter.drawRoundedRect(done, radius, radius)


class PitchWindow(QtWidgets.QWidget):
    def __init__(
        self, session, results, capture=None, song=None, player=None, sync=None, title=""
    ):
        super().__init__()
        self.session = session
        self.results = results
        self.capture = capture
        self.song = song
        self.player = player
        self.sync = sync
        self.waiting_since = None  # when the wait for the headphones began
        self.line = PitchLine(HOP / session.sample_rate)
        self.error = None

        self.setWindowTitle("Pitch Tracker")
        self.setStyleSheet(theme.STYLE_SHEET)
        self.resize(*theme.WINDOW)

        self.note_label = label(NOTHING, "note")
        # A set height keeps the graph from moving when the note changes.
        self.note_label.setFixedHeight(theme.NOTE_HEIGHT)
        self.note_caption = label("", "quiet")
        self.show_note(None)
        self.error_label = label("", "error")
        self.error_label.setWordWrap(True)
        self.error_label.hide()

        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(*[theme.MARGIN] * 4)
        outer.setSpacing(theme.GAP)
        outer.addWidget(self.error_label)
        # What is under the graph: the note, then the final scores. Swapping only this
        # leaves the end of the song on the graph to look at.
        self.pages = QtWidgets.QStackedWidget()
        self.pages.setFixedHeight(theme.FOOTER_HEIGHT)
        self.pages.addWidget(self.make_note_page())
        if song is None:
            # The extra step at each end leaves room for the C2 and C6 labels.
            self.graph = Graph(LOWEST_NOTE - 1, HIGHEST_NOTE + 1, SECONDS_SHOWN)
        else:
            self.score = Score(song.notes)
            self.bar_colors = BarColors(HOP / session.sample_rate)
            self.song_now = song.now(0)
            self.graph = Graph(*song.note_range(), PAST_SHOWN, FUTURE_SHOWN)
            outer.addLayout(self.make_header(title))
            self.pages.addWidget(self.make_end_page())
        outer.addWidget(self.graph, stretch=1)
        outer.addWidget(self.pages)

        if capture is not None:
            self.save_message = f"Debug: press S to save the last {SECONDS_KEPT} seconds"
            self.save_thread = None
            self.save_label = label(self.save_message, "small")
            outer.addWidget(self.save_label)
            QtGui.QShortcut(QtGui.QKeySequence("S"), self, activated=self.start_save)

        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(REDRAW_MS)

    def make_header(self, title):
        left = QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignVCenter
        self.time_label = label("", "small", left)
        self.progress = ProgressBar()
        self.cards = [
            Card(heading, theme.CARD, "cardNumber", left) for heading in ("Accuracy", "Coverage")
        ]
        timing = QtWidgets.QHBoxLayout()
        timing.setSpacing(theme.GAP)
        timing.addWidget(self.time_label)
        timing.addWidget(self.progress, stretch=1)
        names = QtWidgets.QVBoxLayout()
        names.setSpacing(0)
        title_label = label(title, "title", left)
        # Otherwise a long title would set the least width of the whole window.
        title_label.setMinimumWidth(1)
        names.addWidget(title_label)
        names.addLayout(timing)
        header = QtWidgets.QHBoxLayout()
        header.setSpacing(theme.GAP)
        header.addStrut(theme.CARD[1])  # so the graph stays put when the cards are hidden
        header.addLayout(names, stretch=1)
        header.addSpacing(theme.GAP)
        for card in self.cards:
            header.addWidget(card)
        return header

    def make_note_page(self):
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.GAP)
        layout.addWidget(self.note_label)
        layout.addWidget(self.note_caption)
        return page

    def make_end_page(self):
        self.end_cards = [
            Card(heading, theme.END_CARD, "endNumber", QtCore.Qt.AlignmentFlag.AlignCenter)
            for heading in ("Accuracy", "Coverage")
        ]
        self.end_caption = label("", "quiet")
        page = QtWidgets.QWidget()
        layout = QtWidgets.QGridLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.GAP)
        # The empty columns either side keep the cards together in the middle.
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(3, 1)
        for column, card in enumerate(self.end_cards, start=1):
            layout.addWidget(card, 0, column)
        layout.addWidget(self.end_caption, 1, 0, 1, 4)
        return page

    def show_note(self, note):
        self.note_label.setText(note or NOTHING)
        self.note_caption.setText("You are singing" if note else "No clear note")

    def start_save(self):
        chunks = self.capture.copy()
        if not chunks or (self.save_thread is not None and self.save_thread.is_alive()):
            return
        self.save_message = "Saving..."
        # Working out the scores takes a while, so the window must not wait for it.
        self.save_thread = threading.Thread(target=self.save, args=[chunks], name="debug save")
        self.save_thread.start()

    def save(self, chunks):
        """Runs on its own thread, so it leaves a message for refresh() to show."""
        try:
            path = save_capture(chunks, self.session.sample_rate, self.session.audio_system, HOP)
            self.save_message = f"Saved {path.parent.name}/{path.name} and .npz"
        except Exception as error:
            self.save_message = f"Could not save: {error}"

    def refresh(self):
        if self.capture is not None:
            self.save_label.setText(self.save_message)

        # The timer keeps running after an error, because Python only notices
        # Ctrl+C when some Python code runs.
        if self.error is not None:
            return

        waiting = self.results.take_all()
        if self.song is not None:
            self.draw_song(waiting)
        elif waiting:
            for result in waiting:
                self.line.add(result)
            self.show_note(waiting[-1].note)
            self.graph.show_picture(*self.line.points())

        try:
            self.session.check()
            if self.player is not None:
                self.player.check()
                self.follow_music()
        except Exception as error:
            self.error = error
            if self.player is not None:
                self.player.stop()
            self.show_note(None)
            self.error_label.setText(f"Stopped: {error}")
            self.error_label.show()

    def follow_music(self):
        """Start the music once the headphones play steadily, then line the bars up with it.

        This stops early in the countdown, so the bars never shift during the song.
        """
        if self.player.began_at is None:
            now = time.perf_counter()
            if self.waiting_since is None:
                self.waiting_since = now
            if self.sync.is_steady(self.player.timings):
                self.player.begin()
            elif now - self.waiting_since > LONGEST_WARM_UP:
                raise OSError(
                    f"The headphones did not play steadily within {LONGEST_WARM_UP} s."
                    " Try again, or use wired ones."
                )
            return
        if self.song_now < SYNC_SECONDS - COUNTDOWN:
            self.song.music_start = self.sync.music_start(
                self.player.timings, self.player.began_at
            )

    def draw_song(self, waiting):
        clock = time.perf_counter()
        # Once the song is over the picture stays still, so new sound is ignored.
        if waiting and self.song.now(clock) < self.song.stop_at:
            self.song.clock.heard(waiting[-1].seconds, clock)
            for result in waiting:
                self.line.add(result)
                voice_time = self.song.voice_time(result.seconds)
                self.bar_colors.add(voice_time, self.score.add(voice_time, result.pitch))
            self.show_note(waiting[-1].note)
        now = self.song_now = self.song.now(clock)
        for card, percentage in zip(self.cards, self.score.percentages()):
            card.show_number(percentage)
        self.time_label.setText(
            f"{clock_text(min(now, self.song.length))} / {clock_text(self.song.length)}"
        )
        self.progress.show_share(now / self.song.length)

        bars = [
            Bar(note.start - now, note.end - now, note.number, [
                (start - now, end - now, kind)
                for start, end, kind in self.bar_colors.parts(note, now)
            ])
            for note in self.song.visible_notes(now)
        ]
        line = self.song.voice(*self.line.timed_points(), now)
        if self.song.waits_for_music and self.song.music_start is None:
            self.graph.show_picture(*line, bars, message="Getting your headphones ready...")
        else:
            self.graph.show_picture(*line, bars, countdown_text(now))
        if now >= self.song.stop_at:
            self.show_end()

    def show_end(self):
        accuracy, coverage = self.score.percentages()
        for card, percentage in zip(self.end_cards, (accuracy, coverage)):
            card.show_number(percentage)
        # Scores with different delays can't be compared, so always say which was used.
        caption = f"Final score, with a voice delay of {1000 * self.song.voice_delay:.0f} ms"
        self.end_caption.setText(caption if accuracy else f"No singing heard. {caption}")
        for card in self.cards:
            card.hide()  # the same numbers are now below the graph
        self.pages.setCurrentIndex(1)

    def score_summary(self):
        stopped_at = None if self.song.finished(self.song_now) else self.song_now
        return summary(self.score, self.song.voice_delay, stopped_at, self.song.length)

    def closeEvent(self, event):
        self.timer.stop()
        super().closeEvent(event)


def show_window(audio_system=None, debug=False, melody=None, voice_delay=0.0, backing=None, title=""):
    """Show the pitch line until the window is closed.

    melody is a list of notes to scroll past. voice_delay is in seconds.
    backing is a MIDI file object to play along with the melody.
    title is the name of the song.
    """
    results = ResultsQueue()
    capture = DebugCapture() if debug else None
    latest_note = None
    player = sync = None
    if backing is not None:
        # Imported here so that everything else works without them.
        from .player import MusicPlayer, find_output
        from .synth import add_countdown, render

        output = find_output()
        print("Preparing the music...")
        sound = render(backing, output["default_samplerate"])
        sound = add_countdown(sound, melody[0].number, output["default_samplerate"])
        player = MusicPlayer(sound, output)

    def on_pitch(pitch, note):
        nonlocal latest_note
        latest_note = note
        results.put(Result(session.tracker.chunk_time, pitch, note))

    def keep_chunk(times, pitch):
        tracker = session.tracker
        capture.add(Chunk(
            tracker.chunk_time, pitch, latest_note, times.arrived,
            tracker.dropped_blocks, tracker.audio_problems, tracker.latest_chunk,
        ))

    def on_shown(times, pitch):
        if sync is not None:
            sync.heard(times, session.tracker.chunk_time)
        if debug:
            keep_chunk(times, pitch)

    session = LiveSession(audio_system, on_pitch, on_shown=on_shown if debug or player else None)
    if player is not None:
        sync = MusicSync(BLOCK_SIZE / session.sample_rate, player.sample_rate)
    app = QtWidgets.QApplication([])
    app.styleHints().setColorScheme(QtCore.Qt.ColorScheme.Dark)  # for the title bar
    song = SongView(melody, voice_delay, waits_for_music=player is not None) if melody else None
    window = PitchWindow(session, results, capture, song, player, sync, title)
    # Python's normal Ctrl+C error would get lost inside Qt, so close the window instead.
    previous_handler = signal.signal(signal.SIGINT, lambda *_: window.close())
    print(f"Listening at {session.sample_rate:.0f} Hz. Close the window to stop.")
    if player is not None:
        print(f"Playing through {output['name']}.")
        print("Wear headphones, or the microphone will hear the music and score it as your voice.")
    results.start()
    try:
        with session.listening(), player.playing() if player is not None else nullcontext():
            window.show()
            app.exec()
            # Count a wait that was still going when the window closed. After an error
            # the window stops collecting on purpose, so that is not a wait.
            if window.error is None:
                results.note_collection()
    finally:
        signal.signal(signal.SIGINT, previous_handler)
        print(f"Run length: {session.run_seconds:.1f} s")
        session.print_counts()
        if player is not None:
            print(f"Music output problems: {player.problems}")
        print(f"Dropped results: {results.dropped}")
        print(
            f"Longest wait to collect results: {1000 * results.longest_wait:.0f} ms,"
            f" starting {results.longest_wait_at:.1f} s into the run"
        )
        if song is not None:
            print(window.score_summary())
    if window.error is not None:
        raise window.error
