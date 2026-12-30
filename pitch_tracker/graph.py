"""Draw the voice line and target bars. Needs PySide6, but no microphone.

Only draws what it is given: heights are note numbers, and times are seconds from now.
"""

import math
from typing import NamedTuple

import numpy as np
from PySide6 import QtCore, QtGui, QtWidgets

from . import theme
from .bar_colors import EMPTY, UPCOMING, WAITING
from .pitch_line import axis_labels
from .score import HIT, HIT_CENTS, MISS

BAR_COLORS = {
    HIT: theme.HIT, MISS: theme.MISS, EMPTY: theme.PANEL,
    WAITING: theme.WAITING, UPCOMING: theme.UPCOMING,
}
SHARP_EDGE = 1e-6  # the smallest step between two colors, so that they don't blend


class Bar(NamedTuple):
    start: float
    end: float
    number: int
    parts: list  # (start, end, kind)


def make_font(size, weight=QtGui.QFont.Weight.Normal):
    font = QtGui.QFont(theme.FONT)
    font.setPixelSize(size)
    font.setWeight(weight)
    return font


def split_line(seconds, heights):
    """Split points into unbroken (seconds, heights) pieces. NaN heights are the gaps."""
    pieces, start = [], 0
    for end in [*np.flatnonzero(np.isnan(heights)), len(heights)]:
        if end > start:
            pieces.append((seconds[start:end], heights[start:end]))
        start = end + 1
    return pieces


class Graph(QtWidgets.QWidget):
    def __init__(self, lowest, highest, past, future=0):
        super().__init__()
        self.lowest, self.highest = lowest, highest
        self.past, self.future = past, future
        self.pieces = []
        self.dot = None  # (seconds, height) of the newest point, while singing
        self.bars = []
        self.countdown = None
        self.message = None
        self._backdrop = None
        self._area = self.area()

    def show_picture(self, seconds, heights, bars=(), countdown=None, message=None):
        self.pieces = split_line(seconds, heights)
        # A gap at the end means nothing is being sung now.
        singing = len(heights) > 0 and not math.isnan(heights[-1])
        self.dot = (seconds[-1], heights[-1]) if singing else None
        self.bars = bars
        self.countdown = countdown
        self.message = message
        self.update()

    def area(self):
        """Return the part of the panel that the grid covers."""
        pad = theme.GRAPH_PADDING
        return QtCore.QRectF(self.rect()).adjusted(pad + theme.AXIS_WIDTH, pad, -pad, -pad)

    def x(self, seconds):
        area = self._area
        return area.left() + area.width() * (seconds + self.past) / (self.past + self.future)

    def y(self, height):
        area = self._area
        return area.top() + area.height() * (self.highest - height) / (self.highest - self.lowest)

    def paintEvent(self, event):
        self._area = self.area()
        painter = QtGui.QPainter(self)
        painter.drawPixmap(0, 0, self.backdrop())
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        area = self._area
        painter.setClipRect(area)
        for bar in self.bars:
            self.draw_bar(painter, bar)
        if self.future:
            painter.setPen(QtGui.QPen(QtGui.QColor(theme.NOW_LINE), 2))
            painter.drawLine(QtCore.QLineF(self.x(0), area.top(), self.x(0), area.bottom()))
        # The extra room keeps the dot whole at the right edge.
        painter.setClipRect(area.adjusted(0, 0, theme.GRAPH_PADDING, 0))
        self.draw_voice(painter)
        if self.countdown is not None:
            self.draw_countdown(painter)
        if self.message is not None:
            self.draw_message(painter)

    def backdrop(self):
        """Return the panel, grid and note names, redrawn only when the size changes."""
        ratio = self.devicePixelRatio()
        size = self.size() * ratio
        if self._backdrop is not None and self._backdrop.size() == size:
            return self._backdrop
        self._backdrop = QtGui.QPixmap(size)
        self._backdrop.setDevicePixelRatio(ratio)
        self._backdrop.fill(QtGui.QColor(theme.BACKGROUND))

        painter = QtGui.QPainter(self._backdrop)
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(QtGui.QColor(theme.PANEL))
        painter.drawRoundedRect(self.rect(), theme.PANEL_RADIUS, theme.PANEL_RADIUS)
        painter.setFont(make_font(theme.SMALL_TEXT))
        area = self._area
        crowded = area.height() / (self.highest - self.lowest) < theme.LABEL_SPACE
        for number, name in axis_labels(self.lowest, self.highest):
            if crowded and name[0] not in "CEG":
                continue
            y = self.y(number)
            painter.setPen(QtGui.QColor(theme.GRID))
            painter.drawLine(QtCore.QLineF(area.left(), y, area.right(), y))
            painter.setPen(QtGui.QColor(theme.QUIET_TEXT))
            painter.drawText(
                QtCore.QRectF(0, y - 10, area.left() - theme.GAP, 20),
                QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter, name,
            )
        painter.end()
        return self._backdrop

    def draw_bar(self, painter, bar):
        left, right = self.x(bar.start), self.x(bar.end)
        # Bars are as tall as the hit range, so a line inside its bar is a hit.
        reach = HIT_CENTS / 100
        top, bottom = self.y(bar.number + reach), self.y(bar.number - reach)
        # The small inset keeps repeated notes from looking like one long note.
        shape = QtCore.QRectF(left + 1, top, max(1, right - left - 2), bottom - top)
        radius = min(shape.height() / 2.4, shape.width() / 2)

        if len(bar.parts) == 1:
            brush = QtGui.QBrush(QtGui.QColor(BAR_COLORS[bar.parts[0][2]]))
        else:
            # One fill with sharp color changes keeps the rounded corners smooth.
            fade = QtGui.QLinearGradient(left, 0, right, 0)
            stops = []
            for start, end, kind in bar.parts:
                color = QtGui.QColor(BAR_COLORS[kind])
                begin = (start - bar.start) / (bar.end - bar.start)
                finish = (end - bar.start) / (bar.end - bar.start)
                stops += [(min(1, begin + SHARP_EDGE), color), (min(1, finish), color)]
            fade.setStops(stops)
            brush = QtGui.QBrush(fade)
        painter.setBrush(brush)
        if bar.start > 0:
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
        else:
            sounding = bar.end > 0
            painter.setPen(QtGui.QPen(
                QtGui.QColor(theme.WAITING if sounding else theme.UPCOMING), 1.4
            ))
        painter.drawRoundedRect(shape, radius, radius)

    def draw_voice(self, painter):
        lines = []
        for seconds, heights in self.pieces:
            points = list(map(QtCore.QPointF, self.x(seconds).tolist(), self.y(heights).tolist()))
            if len(points) == 1:
                # A line needs some length to be drawn at all.
                points.append(points[0] + QtCore.QPointF(0.01, 0))
            lines.append(QtGui.QPolygonF(points))
        glow = QtGui.QColor(theme.VOICE)
        glow.setAlpha(theme.GLOW_STRENGTH)
        painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
        for color, width in (
            (glow, theme.VOICE_GLOW_WIDTH),
            (QtGui.QColor(theme.BACKGROUND), theme.VOICE_EDGE_WIDTH),
            (QtGui.QColor(theme.VOICE), theme.VOICE_WIDTH),
        ):
            painter.setPen(QtGui.QPen(
                color, width, QtCore.Qt.PenStyle.SolidLine,
                QtCore.Qt.PenCapStyle.RoundCap,
                # Round joins look the same on pieces this short, but take much longer.
                QtCore.Qt.PenJoinStyle.BevelJoin,
            ))
            for line in lines:
                painter.drawPolyline(line)
        if self.dot is not None:
            center = QtCore.QPointF(self.x(self.dot[0]), self.y(self.dot[1]))
            painter.setPen(QtCore.Qt.PenStyle.NoPen)
            painter.setBrush(glow)
            painter.drawEllipse(center, theme.DOT_GLOW_RADIUS, theme.DOT_GLOW_RADIUS)
            painter.setBrush(QtGui.QColor(theme.TEXT))
            painter.drawEllipse(center, theme.DOT_RADIUS, theme.DOT_RADIUS)

    def draw_message(self, painter):
        painter.setFont(make_font(theme.CARD_NUMBER, QtGui.QFont.Weight.DemiBold))
        text = painter.fontMetrics().boundingRect(self.message)
        box = QtCore.QRectF(0, 0, text.width() + 4 * theme.MARGIN, text.height() + 2 * theme.MARGIN)
        box.moveCenter(QtCore.QPointF(self.x(0), self._area.center().y()))
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.ACCENT), 2))
        painter.setBrush(QtGui.QColor(theme.BACKGROUND))
        painter.drawRoundedRect(box, theme.CARD_RADIUS, theme.CARD_RADIUS)
        painter.setPen(QtGui.QColor(theme.TEXT))
        painter.drawText(box, QtCore.Qt.AlignmentFlag.AlignCenter, self.message)

    def draw_countdown(self, painter):
        center, radius = QtCore.QPointF(self.x(0), self._area.center().y()), theme.COUNTDOWN_RADIUS
        painter.setPen(QtGui.QPen(QtGui.QColor(theme.ACCENT), 4))
        painter.setBrush(QtGui.QColor(theme.BACKGROUND))
        painter.drawEllipse(center, radius, radius)
        painter.setPen(QtGui.QColor(theme.TEXT))
        painter.setFont(make_font(theme.COUNTDOWN_TEXT, QtGui.QFont.Weight.DemiBold))
        circle = QtCore.QRectF(center.x() - radius, center.y() - radius, 2 * radius, 2 * radius)
        painter.drawText(circle, QtCore.Qt.AlignmentFlag.AlignCenter, self.countdown)
