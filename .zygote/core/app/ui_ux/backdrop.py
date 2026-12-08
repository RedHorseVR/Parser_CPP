"""The picture behind the About screen and the start-up splash (Z 2.19.64; later also other places, such as updates): assets\\splash.png, filled to the size asked for (the middle
is kept, the sides are cropped), under a light veil so BLACK words with no background of their own read on it. assets\\splash_original.png is the picture as it was sent
(its robot said LLM; splash.png says AI-LLM: AI may not stay LLM only)."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from functional import core

PICTURE = 'splash.png'
VEIL = 120                                                   # how white the veil over the picture is (0 to 255): the picture shows, black words read


def backdrop_pixmap(width, height, veil=VEIL):
    """The picture filling width x height (aspect kept, the middle shown), under the veil (0 = full color: the splash; the About box keeps the muted look)."""
    picture = QPixmap(str(core.SYSTEM_ASSETS / PICTURE))
    if picture.isNull():
        raise core.ZygoteError(f'The picture {PICTURE} is missing from {core.SYSTEM_ASSETS}. Unpack the build ZIP again.')
    scaled = picture.scaled(width, height, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    shown = scaled.copy((scaled.width() - width) // 2, (scaled.height() - height) // 2, width, height)
    if veil:
        painter = QPainter(shown)
        painter.fillRect(shown.rect(), QColor(255, 255, 255, veil))
        painter.end()
    return shown


class BackdropPanel(QWidget):
    """A panel that paints the backdrop picture over its whole area; what is put on it floats over the picture (labels with no background, black words)."""

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, backdrop_pixmap(self.width(), self.height()))
        painter.end()
