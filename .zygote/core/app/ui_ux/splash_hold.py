"""The start-up splash's one timer, kept in its own protected class (Z 2.19.65; an approved single-owner exception to "no timers": a screen that must stay up a few seconds to make
its impression has no event to wait for). It is owned by the splash only: started once when the splash is shown, never reset or extended by anything else, stopped when the splash
ends. The splash holds HOLD_MS, and after that (and once the working space is ready) fades away over FADE_MS. A click ends it at once."""
from PySide6.QtCore import QObject, QPropertyAnimation, QTimer

HOLD_MS = 3000                                               # at least this long on the screen
FADE_MS = 700


class SplashHold(QObject):
    def __init__(self, splash):
        super().__init__(splash)
        self.splash = splash
        self.held, self.ready, self.ended, self.begun, self.kept = False, False, False, False, False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hold_over)
        self.fade = QPropertyAnimation(splash, b'windowOpacity', self)
        self.fade.setDuration(FADE_MS)
        self.fade.setStartValue(1.0)
        self.fade.setEndValue(0.0)
        self.fade.finished.connect(self.end)

    def begin(self):
        """The splash is on the screen: the hold starts (once)."""
        if self.begun or self.ended:
            return
        self.begun = True
        self.timer.start(HOLD_MS)

    def hold_over(self):
        self.held = True
        self.fade_when_ready()

    def work_done(self):
        """The working space is in: the splash may go when its hold is over."""
        self.ready = True
        self.fade_when_ready()

    def keep(self):
        """Z 2.19.120: a notice is on the splash: it does not fade, a click closes it."""
        self.kept = True

    def fade_when_ready(self):
        if self.kept:
            return
        if self.held and self.ready and not self.ended and self.fade.state() != QPropertyAnimation.Running:
            self.fade.start()

    def end(self):
        """The splash goes now (a click, the cap, or the end of the fade)."""
        if self.ended:
            return
        self.ended = True
        self.timer.stop()
        self.fade.stop()
        self.splash.close()
