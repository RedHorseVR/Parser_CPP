"""A toast: a small message that appears over the window, stays about two seconds and goes away by itself. It takes no click and no focus.

DOCTRINE Part 4, written exception (Z 2.14.9): the one-shot timer that closes it. It starts and stops nothing but the message itself."""
import html
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QTimer, Qt
from PySide6.QtWidgets import QApplication, QLabel


class Toast(QLabel):
    SECONDS = 3.5          # the one time every toast stays (a result must be readable)
    WARNING_SECONDS = 5.0  # the red toast (something the person must act on) stays longer
    MARGIN = 24            # free space kept at both sides of the window
    LETTERS_PER_SECOND = 15   # reading speed that decides how long a long toast stays
    LONGEST = 12.0            # no toast stays longer than this
    MINIMUM_HELD = 1.0     # a held toast (Updating) is seen at least this long before the next toast replaces it

    ICON_SIZE = 28         # the little picture before the words (the hard hat of "Under construction")

    def __init__(self, window, text, hold=False, warning=False, icon=None, seconds=None, anchor=None):
        """hold = True: it stays until closed (the "Updating" toast of a ZIP drop: the next toast, or the end of the work, replaces it). The one-shot timer is the only timer."""
        super().__init__(self.with_icon(text, icon), window)
        if icon:
            self.setTextFormat(Qt.RichText)
        self.closed = False
        self.held = hold
        self.born = time.monotonic()
        self.setObjectName('toast')                                  # its look is in ui_ux\theme.py
        self.setProperty('kind', 'warning' if warning else 'plain')  # the red kind: the theme's error color
        self.seconds = seconds or self.seconds_for(text, warning)        # seconds: a short text that must stay long ("press Enter")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(True)                                       # a long text wraps; the toast never grows wider than the window
        self.setMaximumWidth(max(60, window.width() - self.MARGIN))
        self.adjustSize()
        width = min(max(self.width(), self.sizeHint().width()), self.maximumWidth())
        self.resize(width, max(self.height(), self.sizeHint().height(), self.heightForWidth(width)))      # a long text wraps and the toast grows taller: no line is cut off
        spot = self.spot_beside(anchor, self.width(), self.height(), window.width())
        self.move(*(spot if spot else ((window.width() - self.width()) // 2, max(0, window.height() // 4 - self.height() // 2))))      # no Chatbot tab: a quarter of the way down, centred across
        self.show()
        self.raise_()
        if hold:
            return
        self.timer = QTimer(self)                                    # owned by the toast: it goes with the window, never fires into a deleted object
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.close_toast)
        self.timer.start(int(self.seconds * 1000))

    @staticmethod
    def spot_beside(anchor, width, height, window_width):
        """Z 2.19.84: anchor = the point (window coordinates) where the toast's top-left corner goes: the left edge of the Chatbot tab, just below the chat bar, so it lies in the chat area and
        never over a button or its callout. None when there is no Chatbot tab. It stays inside the window."""
        if anchor is None:
            return None
        return max(0, min(anchor.x(), window_width - width - 4)), max(0, anchor.y())

    @classmethod
    def seconds_for(cls, text, warning=False):
        """How long a toast stays: the usual time, or longer for a long text (about 15 letters a second to read, and a moment to see it), never more than LONGEST."""
        usual = cls.WARNING_SECONDS if warning else cls.SECONDS
        return min(cls.LONGEST, max(usual, 1.5 + len(text) / cls.LETTERS_PER_SECOND))

    @classmethod
    def with_icon(cls, text, icon):
        """The toast's words; with an icon file, the picture first and then the words (the text is escaped: it is shown as typed)."""
        if not icon:
            return text
        return f'<img src="{Path(icon).as_posix()}" width="{cls.ICON_SIZE}" height="{cls.ICON_SIZE}" style="vertical-align:middle"> &nbsp;{html.escape(text)}'

    def seen_for(self):
        """Seconds since it appeared."""
        return time.monotonic() - self.born

    def timer_started(self):
        """True for a toast that closes by itself (the end toast), False for one that is held."""
        return hasattr(self, 'timer')

    def close_toast(self):
        if self.closed:
            return
        self.closed = True
        self.hide()
        self.deleteLater()


class ClickCloser(QObject):
    """Z 2.19.123.3: a toast that stays until the person's NEXT click or key press anywhere in the program (no timer: the person decides how long to read). It removes itself when it fires."""

    def __init__(self, close):
        super().__init__(QApplication.instance())
        self.close = close
        self.done = False
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, watched, event):
        if not self.done and event.type() in (QEvent.MouseButtonPress, QEvent.KeyPress):
            self.release()
            self.close()
        return False

    def release(self):
        """Stop listening (the toast went by another way, or the click came)."""
        if self.done:
            return
        self.done = True
        QApplication.instance().removeEventFilter(self)
        self.deleteLater()
