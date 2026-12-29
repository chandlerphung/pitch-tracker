"""Draw the pitch being sung as a moving line in a desktop window.

Import this only for window mode: it needs PySide6, pyqtgraph and a microphone.
"""

import signal
import threading
import time
from contextlib import nullcontext

# pyqtgraph uses whichever Qt package is already imported, so PySide6 comes first.
from PySide6 import QtCore, QtGui, QtWidgets
import pyqtgraph as pg

from .debug_capture import SECONDS_KEPT, Chunk, DebugCapture, save_capture
from .live import BLOCK_SIZE
from .microphone import LiveSession
from .music_sync import MusicSync
from .pitch_line import (
    HIGHEST_NOTE, LOWEST_NOTE, SECONDS_SHOWN, PitchLine, Result, ResultsQueue, axis_labels,
)
from .score import HIT_CENTS, Score, summary
from .song_view import COUNTDOWN, FUTURE_SHOWN, PAST_SHOWN, SongView, countdown_text
from .tracker import HOP

REDRAW_MS = 33  # about 30 times a second
SYNC_SECONDS = 1  # of the countdown, spent lining the bars up with the music


class PitchWindow(QtWidgets.QWidget):
    def __init__(self, session, results, capture=None, song=None, player=None, sync=None):
        super().__init__()
        self.session = session
        self.results = results
        self.capture = capture
        self.song = song
        self.player = player
        self.sync = sync
        self.line = PitchLine(HOP / session.sample_rate)
        self.error = None

        self.setWindowTitle("Pitch Tracker")
        self.resize(1000, 700)

        self.note_label = QtWidgets.QLabel("-")
        self.note_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.note_label.setStyleSheet("font-size: 72px; font-weight: bold;")

        if song is not None:
            self.score = Score(song.notes)
            self.song_now = song.now(0)
            # The space keeps the layout from jumping when the first score appears.
            self.score_label = QtWidgets.QLabel(" ")
            self.score_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            self.score_label.setStyleSheet("font-size: 22px;")

        self.error_label = QtWidgets.QLabel()
        self.error_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.error_label.setStyleSheet("font-size: 18px; color: #d03030;")
        self.error_label.setWordWrap(True)
        self.error_label.hide()

        plot = pg.PlotWidget()
        plot.setMouseEnabled(x=False, y=False)
        plot.setMenuEnabled(False)
        plot.hideButtons()
        if song is None:
            plot.setXRange(-SECONDS_SHOWN, 0, padding=0)
            # Without some room at each end, the C2 and C6 labels are not drawn.
            plot.setYRange(LOWEST_NOTE - 1, HIGHEST_NOTE + 1, padding=0)
            plot.getAxis("left").setTicks([axis_labels()])
        else:
            lowest, highest = song.note_range()
            plot.setXRange(-PAST_SHOWN, FUTURE_SHOWN, padding=0)
            plot.setYRange(lowest, highest, padding=0)
            plot.getAxis("left").setTicks([axis_labels(lowest, highest)])
            # The outline keeps repeated notes from looking like one long note.
            self.bars = pg.BarGraphItem(
                x0=[], x1=[], y0=[], y1=[], brush="#c98a1b", pen=pg.mkPen("#000000", width=2)
            )
            plot.addItem(self.bars)
            plot.addItem(pg.InfiniteLine(pos=0, angle=90, pen=pg.mkPen("#ffffff", width=2)))
        plot.setLabel("bottom", "Seconds")
        plot.showGrid(x=True, y=True, alpha=0.3)
        # "finite" breaks the line at NaN heights, which mark the gaps.
        self.curve = plot.plot(pen=pg.mkPen("#4fc3f7", width=3), connect="finite")

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self.note_label)
        if song is not None:
            layout.addWidget(self.score_label)
        layout.addWidget(self.error_label)
        layout.addWidget(plot, stretch=1)

        if capture is not None:
            self.save_message = f"Debug: press S to save the last {SECONDS_KEPT} seconds"
            self.save_thread = None
            self.save_label = QtWidgets.QLabel(self.save_message)
            layout.addWidget(self.save_label)
            QtGui.QShortcut(QtGui.QKeySequence("S"), self, activated=self.start_save)

        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(REDRAW_MS)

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
            self.note_label.setText(waiting[-1].note or "-")
            self.curve.setData(*self.line.points())

        try:
            self.session.check()
            if self.player is not None:
                self.player.check()
                self.follow_music()
        except Exception as error:
            self.error = error
            if self.player is not None:
                self.player.stop()
            self.note_label.setText("-")
            self.error_label.setText(f"Stopped: {error}")
            self.error_label.show()

    def follow_music(self):
        """Move the bars to where the music really started.

        This stops early in the countdown, so the bars never shift during the song.
        """
        if self.song_now < SYNC_SECONDS - COUNTDOWN:
            self.song.music_start = self.sync.music_start(self.player.timings)

    def draw_song(self, waiting):
        clock = time.perf_counter()
        # Once the song is over the picture stays still, so new sound is ignored.
        if waiting and self.song.now(clock) < self.song.stop_at:
            self.song.clock.heard(waiting[-1].seconds, clock)
            for result in waiting:
                self.line.add(result)
                self.score.add(self.song.voice_time(result.seconds), result.pitch)
            if self.score.results:
                self.score_label.setText(self.score.text())
            self.note_label.setText(waiting[-1].note or "-")
        now = self.song_now = self.song.now(clock)
        if now < 0:
            self.note_label.setText(countdown_text(now))
        elif now >= self.song.stop_at:
            self.note_label.setText("Done")
            self.score_label.setText(self.score_summary())

        bars = self.song.bars(now)
        # Bars are as tall as the hit range, so a line inside its bar is a hit.
        reach = HIT_CENTS / 100
        self.bars.setOpts(
            x0=[left for left, _, _ in bars], x1=[right for _, right, _ in bars],
            y0=[number - reach for _, _, number in bars],
            y1=[number + reach for _, _, number in bars],
        )
        self.curve.setData(*self.song.voice(*self.line.timed_points(), now))

    def score_summary(self):
        stopped_at = None if self.song.finished(self.song_now) else self.song_now
        return summary(self.score, self.song.voice_delay, stopped_at, self.song.length)

    def closeEvent(self, event):
        self.timer.stop()
        super().closeEvent(event)


def show_window(audio_system=None, debug=False, melody=None, voice_delay=0.0, backing=None):
    """Show the pitch line until the window is closed.

    melody is a list of notes to scroll past. voice_delay is in seconds.
    backing is a MIDI file object to play along with the melody.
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
    song = SongView(melody, voice_delay, waits_for_music=player is not None) if melody else None
    window = PitchWindow(session, results, capture, song, player, sync)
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
