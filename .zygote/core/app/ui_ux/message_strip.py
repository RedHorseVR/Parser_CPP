"""The message strip: one short line of what is going on now ("Running main.py"), in the empty place of the header under the toolbar buttons.

It is shown while something is true and cleared when it stops being true (the Console program ends): no clock, no timer. (Z 2.19.68: the 60-second fail-safe timer of Z 2.19.50
is gone. It cleared the line of a program that was still running and printing nothing.)"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel


class MessageStrip(QLabel):
    def __init__(self, parent=None):
        super().__init__('', parent)
        self.setObjectName('bright')                         # the theme's bright color: readable on any bar color
        font = self.font()
        font.setPointSize(11)
        self.setFont(font)
        self.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.setTextInteractionFlags(Qt.NoTextInteraction)
        self.rest = ''                                       # Z 2.20.25.10 (Luis): what the strip says when nothing is going on: the Git branch
        self.showing = False                                 # a message (Running main.py) is on the strip now

    def show_message(self, text):
        self.showing = True
        self.setText(text)
        self.setToolTip(text)

    def clear(self):
        self.showing = False
        self.setText(self.rest)
        self.setToolTip(self.rest)

    def set_rest(self, text):
        """The resting words (the branch name): shown at once unless a message is on the strip, and back after it is cleared."""
        self.rest = text
        if not self.showing:
            self.clear()
