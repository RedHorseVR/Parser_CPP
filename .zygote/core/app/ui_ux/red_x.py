"""The small red X in front of a destructive menu item (Delete chatbot, Z 2.19.96). One picture, one color (core.RED_X), drawn here, no file."""
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

from functional import core

SIZE = 14


def red_x_icon():
    pixmap = QPixmap(SIZE, SIZE)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor(core.RED_X), 2.2, Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(QPointF(3, 3), QPointF(SIZE - 3, SIZE - 3))
    painter.drawLine(QPointF(SIZE - 3, 3), QPointF(3, SIZE - 3))
    painter.end()
    return QIcon(pixmap)


def open_dot_icon():
    """Z 2.19.101: a green dot in front of a helper that is open in the right-click Chatbot helpers list (the closed ones have none)."""
    pixmap = QPixmap(SIZE, SIZE)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(core.OPEN_DOT))
    painter.drawEllipse(QPointF(SIZE / 2, SIZE / 2), SIZE / 4, SIZE / 4)
    painter.end()
    return QIcon(pixmap)
