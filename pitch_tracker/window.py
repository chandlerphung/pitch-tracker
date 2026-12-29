"""Draw the pitch being sung as a moving line in a desktop window.

Import this only for window mode: it needs PySide6, pyqtgraph and a microphone.
"""

import signal

# pyqtgraph uses whichever Qt package is already imported, so PySide6 comes first.
from PySide6 import QtCore, QtWidgets
import pyqtgraph as pg

from .microphone import LiveSession
from .pitch_line import (
    HIGHEST_NOTE, LOWEST_NOTE, SECONDS_SHOWN, PitchLine, Result, ResultsQueue, axis_labels,
)
from .tracker import HOP

REDRAW_MS = 33  # about 30 times a second


class PitchWindow(QtWidgets.QWidget):
    def __init__(self, session, results):
        super().__init__()
        self.session = session
        self.results = results
        self.line = PitchLine(HOP / session.sample_rate)
        self.error = None

        self.setWindowTitle("Pitch Tracker")
        self.resize(1000, 700)

        self.note_label = QtWidgets.QLabel("-")
        self.note_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.note_label.setStyleSheet("font-size: 72px; font-weight: bold;")

        self.error_label = QtWidgets.QLabel()
        self.error_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.error_label.setStyleSheet("font-size: 18px; color: #d03030;")
        self.error_label.setWordWrap(True)
        self.error_label.hide()

        plot = pg.PlotWidget()
        plot.setMouseEnabled(x=False, y=False)
        plot.setMenuEnabled(False)
        plot.hideButtons()
        plot.setXRange(-SECONDS_SHOWN, 0, padding=0)
        # Without some room at each end, the C2 and C6 labels are not drawn.
        plot.setYRange(LOWEST_NOTE - 1, HIGHEST_NOTE + 1, padding=0)
        plot.getAxis("left").setTicks([axis_labels()])
        plot.setLabel("bottom", "Seconds")
        plot.showGrid(x=True, y=True, alpha=0.3)
        # "finite" breaks the line at NaN heights, which mark the gaps.
        self.curve = plot.plot(pen=pg.mkPen("#4fc3f7", width=3), connect="finite")

        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self.note_label)
        layout.addWidget(self.error_label)
        layout.addWidget(plot, stretch=1)

        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(REDRAW_MS)

    def refresh(self):
        # The timer keeps running after an error, because Python only notices
        # Ctrl+C when some Python code runs.
        if self.error is not None:
            return

        waiting = self.results.take_all()
        if waiting:
            for result in waiting:
                self.line.add(result)
            self.note_label.setText(waiting[-1].note or "-")
            self.curve.setData(*self.line.points())

        try:
            self.session.check()
        except Exception as error:
            self.error = error
            self.note_label.setText("-")
            self.error_label.setText(f"Stopped: {error}")
            self.error_label.show()

    def closeEvent(self, event):
        self.timer.stop()
        super().closeEvent(event)


def show_window(audio_system=None):
    """Show the pitch line until the window is closed."""
    results = ResultsQueue()

    def on_pitch(pitch, note):
        results.put(Result(session.tracker.chunk_time, pitch, note))

    session = LiveSession(audio_system, on_pitch)
    app = QtWidgets.QApplication([])
    window = PitchWindow(session, results)
    # Python's normal Ctrl+C error would get lost inside Qt, so close the window instead.
    previous_handler = signal.signal(signal.SIGINT, lambda *_: window.close())
    print(f"Listening at {session.sample_rate:.0f} Hz. Close the window to stop.")
    try:
        with session.listening():
            window.show()
            app.exec()
    finally:
        signal.signal(signal.SIGINT, previous_handler)
        session.print_counts()
        print(f"Dropped results: {results.dropped}")
    if window.error is not None:
        raise window.error
