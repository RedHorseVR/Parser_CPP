"""The Cylon eye: a busy light (moved here from agents_window.py in Z 2.19.126.75 so the AI agents window and the chat pages' loading eye are ONE class)."""
from PySide6.QtCore import QRectF, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget


class Cylon(QWidget):
    """A busy light: a red spot that sweeps back and forth with a fading tail while the agent works. It moves only while running (its timer is stopped otherwise)."""

    def __init__(self, parent=None, height=10):
        super().__init__(parent)
        self.setFixedHeight(height)                          # Z 2.19.126.76: the loading cover asks for a thick eye; the AI agents window keeps 10
        self.position, self.step = 0.0, 0.025
        self.timer = QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self.advance)

    def set_running(self, running):
        if running:
            self.timer.start()
        else:
            self.timer.stop()
        self.update()

    def advance(self):
        self.position += self.step
        if self.position >= 1.0 or self.position <= 0.0:
            self.position = max(0.0, min(1.0, self.position))
            self.step = -self.step
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#1b1b1b'))
        if not self.timer.isActive():
            return
        width, height = self.width(), self.height()
        centre = self.position * (width - 1)
        direction = 1 if self.step > 0 else -1
        for tail in range(14):                              # the head is the brightest; the tail fades behind it
            x = centre - direction * tail * height
            if 0 <= x < width:
                painter.fillRect(QRectF(x - height // 2, 1, height - 1, height - 2), QColor(220, 30, 30, max(0, 255 - tail * 19)))
