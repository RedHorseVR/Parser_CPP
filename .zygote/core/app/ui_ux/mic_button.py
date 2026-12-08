"""The mic button (Z 2.19.65): two states. Out: dark microphone on the ordinary button. In: a red recording light that glows (bright, dim, bright ...). The glow is the ONE state timer
of this button (an approved exception to "no timers", reason: the glow is a picture that must move while the voice is on, and no event says when to change it). It belongs to this
button only and is used for nothing else: started when the button is pushed in, stopped when it is pushed out and when the project closes (shut_down)."""
from PySide6.QtCore import QSize, QTimer
from PySide6.QtWidgets import QPushButton

from ui_ux.voice import mic_icon

PULSE_MS = 700


class MicButton(QPushButton):
    def __init__(self):
        super().__init__('')
        self.setCheckable(True)
        self.setIconSize(QSize(22, 22))
        self.setFixedWidth(46)
        self.bright = False
        self.pulse = QTimer(self)
        self.pulse.timeout.connect(self.glow_step)
        self.toggled.connect(self.state_changed)
        self.paint_state()

    def state_changed(self, on):
        self.bright = on
        if on:
            self.pulse.start(PULSE_MS)
        else:
            self.pulse.stop()
        self.paint_state()

    def glow_step(self):
        self.bright = not self.bright
        self.paint_state()

    def paint_state(self):
        """The look follows the state: the microphone is dark on the grey button (it shows on every theme) and white on the red light."""
        self.setProperty('voice', ('bright' if self.bright else 'dim') if self.isChecked() else 'off')
        self.setIcon(mic_icon('#ffffff' if self.isChecked() else '#1a1a1a'))
        self.style().unpolish(self)
        self.style().polish(self)

    def shut_down(self):
        """The project closes: the glow stops."""
        self.pulse.stop()
