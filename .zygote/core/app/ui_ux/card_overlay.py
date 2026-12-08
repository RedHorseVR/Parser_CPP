"""Z 2.19.126.1: Zygote's own outline of the ZIP cards, drawn in Zygote's window over the chat page (not in the page). The page tells each card's rectangle (numbers only); a redraw by the page cannot erase this.
A temporary comparison with the outline drawn inside the page (yellow / green): this one is orange (data\\chat_clues.json 'outline' > 'overlay'). Mouse clicks pass through it."""
from PySide6.QtCore import QEvent, QObject, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from functional import core


class CardOverlay(QWidget):
    def __init__(self, view):
        super().__init__(view)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.rects = []                                        # [(x, y, w, h)] in this widget's pixels
        self.color = QColor(core.chat_clues()['outline'].get('overlay', '#ff8c00'))
        self.watcher = _Resize(self)
        view.installEventFilter(self.watcher)
        self.setGeometry(view.rect())

    def show_rects(self, rects, page_width, page_height):
        """The cards' rectangles in the page's pixels (what the page told) become this widget's pixels (the view's size over the page's size: the zoom is in it)."""
        self.setGeometry(self.parentWidget().rect())
        scale_x = self.width() / max(page_width, 1)
        scale_y = self.height() / max(page_height, 1)
        self.rects = [(one['x'] * scale_x, one['y'] * scale_y, one['w'] * scale_x, one['h'] * scale_y) for one in rects if one.get('w', 0) > 0 and one.get('h', 0) > 0]
        self.setVisible(bool(self.rects))
        if self.rects:
            self.raise_()
        self.update()

    def clear(self):
        self.rects = []
        self.hide()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setPen(QPen(self.color, 3))
        painter.setBrush(Qt.NoBrush)
        for x, y, w, h in self.rects:
            painter.drawRect(QRectF(x - 1.5, y - 1.5, w + 3, h + 3))


class _Resize(QObject):
    """The view changed size: the overlay follows it (the next rectangles from the page redraw it exactly)."""
    def __init__(self, overlay):
        super().__init__(overlay)
        self.overlay = overlay

    def eventFilter(self, _watched, event):
        if event.type() == QEvent.Resize:
            self.overlay.setGeometry(self.overlay.parentWidget().rect())
        return False
