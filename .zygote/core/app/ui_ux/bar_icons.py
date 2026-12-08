"""Z 2.19.126.7: the two small pictures of the Run and Stop buttons, drawn once: the green triangle of Run (the main bar and the run bar use this one) and the red square of Stop."""
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QPolygonF

RUN_GREEN = '#2e9e44'
STOP_RED = '#d32f2f'


def painted(draw):
    """A 32 x 32 picture the caller's `draw(painter)` paints on, as an icon."""
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    draw(painter)
    painter.end()
    return QIcon(pixmap)


def triangle_shape(painter):
    painter.setBrush(QColor(RUN_GREEN))
    painter.drawPolygon(QPolygonF([QPointF(7, 3), QPointF(7, 29), QPointF(28, 16)]))


def square_shape(painter):
    painter.setBrush(QColor(STOP_RED))
    painter.drawRect(6, 6, 20, 20)


def green_triangle():
    return painted(triangle_shape)


def red_square():
    return painted(square_shape)
