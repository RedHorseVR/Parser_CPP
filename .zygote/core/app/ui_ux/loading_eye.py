"""Z 2.19.126.75 (Luis, 2026-12-09): while a chat page loads it is a big white block that does nothing, and the window may freeze. The loading eye is a small dark panel over the page with the words and the Cylon eye
(the same Cylon class as the AI agents window). It is shown BEFORE the load starts (a frozen window cannot paint it later) and hidden when the page says it has loaded. Z 2.19.126.76 (Luis): it is a COVER: opaque, thick eye at the top, clicks do NOT pass through, and it is on from the first moment of the panel until the page has loaded (or failed, loudly).
Its Cylon runs its own 30 ms timer only while the eye is shown (the same busy light the AI agents window already uses)."""
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ui_ux.cylon import Cylon


EYE_HEIGHT = 28


class LoadingEye(QWidget):
    def __init__(self, view, words='Loading the chatbot \u2026'):
        super().__init__(view)
        self.setAutoFillBackground(True)
        self.setStyleSheet('LoadingEye { background: #1b1b1b; } QLabel { color: #d8d8d8; }')
        layout = QVBoxLayout(self)
        self.eye = Cylon(self, height=EYE_HEIGHT)             # just under the window bar, across the whole cover
        layout.addWidget(self.eye)
        self.label = QLabel(words)
        self.label.setAlignment(Qt.AlignCenter)
        layout.addStretch(1)
        layout.addWidget(self.label)
        layout.addStretch(1)
        layout.setContentsMargins(0, 0, 0, 0)
        self.follow = _Follow(self)
        view.installEventFilter(self.follow)
        self.setGeometry(view.rect())
        self.begin()                                          # on from the first moment: the panel is built, the cover is up

    def begin(self, words=None):
        """Show the eye and the words (call it before the load starts)."""
        if words:
            self.label.setText(words)
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.eye.set_running(True)
        self.show()
        self.repaint()

    def end(self):
        self.eye.set_running(False)
        self.hide()


class _Follow(QObject):
    """The page's view changed size: the eye follows it."""
    def __init__(self, eye):
        super().__init__(eye)
        self.eye = eye

    def eventFilter(self, _watched, event):
        if event.type() == QEvent.Resize:
            self.eye.setGeometry(self.eye.parentWidget().rect())
        return False
