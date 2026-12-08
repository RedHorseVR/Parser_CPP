"""Z 2.19.126.46: the spinner of Push CORE (pin 1652): the system's own wait cursor, shown the moment the button is pressed (painted before any other work starts) and put back when the send is over.
One object per chat panel, one flag: hold() twice is one hold, release() without a hold does nothing, so the cursor can never be left stuck by a double press or a second release."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication


class WaitCursor:
    def __init__(self):
        self.held = False

    def hold(self):
        """Show the wait cursor now: the event loop runs once so it is on the screen before the work (the core ZIP) starts."""
        if self.held:
            return
        self.held = True
        QApplication.setOverrideCursor(Qt.WaitCursor)
        QApplication.processEvents()

    def release(self):
        if not self.held:
            return
        self.held = False
        QApplication.restoreOverrideCursor()
