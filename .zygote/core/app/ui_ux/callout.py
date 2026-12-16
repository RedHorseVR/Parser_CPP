"""A callout: a rounded bubble with a small pointer, shown ABOVE a lit (yellow) button while the mouse is over it, to say why it is lit. It takes no click and no focus, shows only on hover
(never stays), and goes when the mouse leaves, the button is pressed or the button hides. No timer: the button's own enter/leave/press events show and hide it. (Z 2.19.83)"""
from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget
from shiboken6 import isValid


class CalloutBubble(QWidget):
    """The picture: a rounded rectangle with the words and a pointer at the bottom, towards the button. Its own colors (dark words on a light yellow), not the theme's light-on-dark."""
    FILL = '#fff3b0'
    EDGE = '#8a6d00'
    WORDS = '#1a1a1a'
    PAD = 10
    POINTER = 9
    LONGEST = 320                                   # the words wrap at this width
    SHOWN = set()                                   # Z 2.19.111: the bubbles on screen now (the one place that knows whether a bubble is up: tooltips ask here and stay quiet)

    @classmethod
    def is_up(cls):
        return any(isValid(bubble) and bubble.isVisible() for bubble in cls.SHOWN)

    def showEvent(self, event):
        CalloutBubble.SHOWN.add(self)
        super().showEvent(event)

    def hideEvent(self, event):
        CalloutBubble.SHOWN.discard(self)
        super().hideEvent(event)

    def __init__(self, window, outside=False, blue=False):
        if outside:                                     # Z 2.19.96: a torn-off window's buttons are at its very top: the bubble is a small window of its own (owned by that window, so it goes with it) that can stand above it
            super().__init__(window, Qt.ToolTip | Qt.FramelessWindowHint)
            self.setAttribute(Qt.WA_TranslucentBackground, True)
            self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        else:
            super().__init__(window)
        self.outside = outside
        if blue:                                        # Z 2.20.25.29 (Luis): a blue bubble for a button that explains itself (Build ZIP), lit or grey
            self.FILL, self.EDGE = '#cfe6ff', '#1f5fa8'
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setObjectName('callout')
        self.words = ''
        self.pointer_at = None                          # where along the bubble the pointer is (None = the middle): it stays over the button when the bubble is held inside the window
        self.below = False                              # True: the pointer is at the TOP (the bubble is under its button: there was no room above it, as on a torn-off window's bar)
        self.hide()

    def set_words(self, words, widest=None):
        """The words, wrapped at `widest` (a quarter of the window, Z 2.19.90) or at LONGEST."""
        self.words = words
        font = QFont(self.font())
        font.setBold(True)
        self.setFont(font)
        box = self.fontMetrics().boundingRect(0, 0, widest or self.LONGEST, 1000, Qt.TextWordWrap, words)
        self.resize(box.width() + 2 * self.PAD + 2, box.height() + 2 * self.PAD + self.POINTER + 2)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        top = self.POINTER + 1 if self.below else 1
        body = QRectF(1, top, self.width() - 2, self.height() - self.POINTER - 2)
        shape = QPainterPath()
        shape.addRoundedRect(body, 10, 10)
        middle = self.pointer_at if self.pointer_at is not None else self.width() / 2
        edge = body.top() if self.below else body.bottom()
        tip = edge - self.POINTER if self.below else edge + self.POINTER
        shape.moveTo(QPointF(middle - self.POINTER, edge))
        shape.lineTo(QPointF(middle, tip))
        shape.lineTo(QPointF(middle + self.POINTER, edge))
        painter.setPen(QPen(QColor(self.EDGE), 1.5))
        painter.setBrush(QColor(self.FILL))
        painter.drawPath(shape.simplified())
        painter.setPen(QColor(self.WORDS))
        painter.drawText(body.adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD), Qt.TextWordWrap | Qt.AlignVCenter | Qt.AlignLeft, self.words)


class LitHint(QObject):
    QUARTER_LEAST = 260                                 # the bubble is a quarter of the window wide, but never narrower than this
    """Owns one bubble for one button. set_reason(text): the words (empty = the button is not lit, nothing shows). The button's events do the rest."""

    def __init__(self, button, reason='', blue=False):
        super().__init__(button)
        self.blue = blue
        self.button = button
        self.reason = reason
        self.bubble = None
        button.installEventFilter(self)

    def live(self):
        """The bubble if it still exists, else None. The bubble is a child of the window the button is in; when that window closes (a torn-off helper docking back) Qt deletes it,
        so every use asks here first and nothing keeps a dead object (Z 2.19.94)."""
        if self.bubble is not None and not isValid(self.bubble):
            self.bubble = None
        return self.bubble

    def set_reason(self, reason):
        self.reason = reason or ''
        if not self.reason:
            self.hide()
        elif self.live() is not None and self.bubble.isVisible():
            self.show()                                  # the reason changed while the mouse is over it

    def show(self):
        window = self.button.window()
        old = self.live()
        if old is not None and old.parent() is not window:
            old.hide()                                   # the button moved to another window (tear off / dock back): that window's bubble is left behind
            old.deleteLater()
            self.bubble = None
        outside = bool(getattr(window, 'bubbles_outside', False))
        if self.bubble is None:
            self.bubble = CalloutBubble(window, outside, self.blue)
        self.bubble.set_words(self.reason, max(self.QUARTER_LEAST, window.width() // 4))
        if outside:
            self.show_outside(window)
            return
        top_left = self.button.mapTo(window, self.button.rect().topLeft())
        left = top_left.x() + (self.button.width() - self.bubble.width()) // 2
        left = max(2, min(left, window.width() - self.bubble.width() - 2))
        above = top_left.y() - self.bubble.height() - 2
        self.bubble.below = above < 0                    # no room above the button (a bar at the very top of a window): the bubble goes UNDER it, its pointer up at the button
        self.bubble.pointer_at = top_left.x() + self.button.width() / 2 - left
        self.bubble.move(left, top_left.y() + self.button.height() + 2 if self.bubble.below else above)
        self.bubble.update()
        self.bubble.raise_()
        self.bubble.show()

    def show_outside(self, window):
        """The bubble stands ABOVE the button in screen coordinates, even over the edge of the window (a torn-off window). Only where the screen has no room above does it go under."""
        bubble = self.bubble
        top_left = self.button.mapToGlobal(self.button.rect().topLeft())
        screen = self.button.screen().availableGeometry()
        left = top_left.x() + (self.button.width() - bubble.width()) // 2
        left = max(screen.left() + 2, min(left, screen.right() - bubble.width() - 2))
        above = top_left.y() - bubble.height() - 2
        bubble.below = above < screen.top()
        bubble.pointer_at = top_left.x() + self.button.width() / 2 - left
        bubble.move(left, top_left.y() + self.button.height() + 2 if bubble.below else above)
        bubble.update()
        bubble.show()

    def hide(self):
        if self.live() is not None:
            self.bubble.hide()

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind == QEvent.ToolTip and self.reason:
            return True                                  # Z 2.19.103: a lit button shows its bubble; the tooltip waits (it is back when the button is not lit)
        if kind == QEvent.Enter and self.reason:
            self.show()
        elif kind in (QEvent.Leave, QEvent.MouseButtonPress, QEvent.Hide):
            self.hide()
        return False


class MenuCallouts(QObject):
    """Z 2.19.126.93 (Luis): ONE callout bubble for EVERY item of a menu, in place of the plain tooltip (which looked like a small moving button). The menu's own hovered(action) shows it, the menu
    hiding or an item with no words hides it, and the menu's plain tooltip is held back. It stands at the right edge of the menu, above the item, in screen coordinates (a small window of its own,
    so it can stand outside the menu). No timer: only the menu's own events."""

    def __init__(self, menu):
        super().__init__(menu)
        self.menu = menu
        self.bubble = None
        menu.hovered.connect(self.show_for)
        menu.aboutToHide.connect(self.hide)
        menu.installEventFilter(self)

    def live(self):
        if self.bubble is not None and not isValid(self.bubble):
            self.bubble = None
        return self.bubble

    def words_of(self, action):
        words = action.toolTip().strip()
        return '' if not words or words == action.text().replace('&', '') or action.isSeparator() else words

    def show_for(self, action):
        words = self.words_of(action)
        if not words:
            self.hide()
            return
        if self.bubble is None:
            self.bubble = CalloutBubble(self.menu, True)
        bubble = self.bubble
        bubble.set_words(words, 320)
        box = self.menu.actionGeometry(action)
        top_left = self.menu.mapToGlobal(box.topLeft())
        screen = self.menu.screen().availableGeometry()
        left = min(self.menu.mapToGlobal(self.menu.rect().topRight()).x() - 24, screen.right() - bubble.width() - 2)
        above = max(screen.top() + 2, top_left.y() - bubble.height() + 2)
        bubble.below = False
        bubble.pointer_at = 34
        bubble.move(left, above)
        bubble.update()
        bubble.show()

    def hide(self):
        if self.live() is not None:
            self.bubble.hide()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.ToolTip:
            return True                                  # the plain tooltip never shows: the bubble is the one way
        return False
