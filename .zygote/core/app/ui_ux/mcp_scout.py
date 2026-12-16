"""Asks this computer's MCP bridge port whether a Zygote bridge answers (core.mcp_bridge_payload) on ONE background thread, so a window that takes focus never waits on the connection
(Windows holds a closed port for about half a second: 0.50 s on every focus). Z 2.20.25.20 (Luis authorised one thread for the focus work: the click that gives the window focus starts it).
One asking at a time: a new ask while one runs is remembered and done after it. It starts only when the window asks: no timer, no loop, no process. The thread ends when its answer is given."""
import threading

from PySide6.QtCore import QObject, Signal

from functional import core


class McpScout(QObject):
    ready = Signal(object)                                     # the bridge's payload, or None when nothing that is a Zygote bridge answers

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lock = threading.Lock()
        self.running = False
        self.again = False

    def ask(self):
        """Look now, or right after the look that is running."""
        with self.lock:
            if self.running:
                self.again = True
                return
            self.running = True
        threading.Thread(target=self.work, daemon=True).start()

    def work(self):
        while True:
            self.ready.emit(core.mcp_bridge_payload())
            with self.lock:
                if not self.again:
                    self.running = False
                    return
                self.again = False

    def busy(self):
        """True while a look is running or waits (the window waits for this before it ends)."""
        with self.lock:
            return self.running
