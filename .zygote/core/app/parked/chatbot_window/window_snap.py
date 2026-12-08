"""The Chatbot window and the Zygote window stick together like a magnet (Z 2.19.51; drag and docking changed in 2.19.53).

DOCKED (the way the chat window opens): the two windows move as one. Dragging either title bar carries the other, resizing Zygote carries the chat window, and resizing
the chat window by an outer edge or corner resizes Zygote in the matching dimension (the height at a side, the width at the top or bottom). Only the Separate button on
the chat bar frees the pair (separate() below).
FREE: dragging the chat window (or Zygote) near the other one's outer edge (the window's EDGE counts, not the cursor, DISTANCE pixels) shows a thin outline (the ghost)
where the chat window would land; the window itself is not moved or resized during the drag. The release decides: edge in range = docked, else stays free.
No timer anywhere: the release is the mouse-button-up event (also the one of the title bar), or the first mouse event that comes with no button held, or a move that
happens with no button held at all."""
from PySide6.QtCore import QEvent, QObject, QRect, Qt
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget


class Ghost(QWidget):
    """A thin outline only (never a filled box, so the title bar underneath stays visible and clickable)."""
    WIDTH = 2

    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(QPen(QColor(60, 140, 255), self.WIDTH))
        half = self.WIDTH // 2
        painter.drawRect(self.rect().adjusted(half, half, -half - 1, -half - 1))


class ReleaseWatcher(QObject):
    """Sees the application's mouse events and tells the snap when the button is up (title-bar releases arrive as the NonClientArea kind)."""
    UP = (QEvent.MouseButtonRelease, QEvent.NonClientAreaMouseButtonRelease)
    MOVE = (QEvent.MouseMove, QEvent.NonClientAreaMouseMove, QEvent.HoverMove)

    def __init__(self, snap):
        super().__init__()
        self.snap = snap

    def eventFilter(self, watched, event):
        kind = event.type()
        if self.snap.pending and (kind in self.UP or (kind in self.MOVE and QGuiApplication.mouseButtons() == Qt.NoButton)):
            self.snap.release()
        return False


class WindowSnap:
    DISTANCE = 20
    POP = 60                                                 # Separate: how far the chat window jumps away from Zygote (more than DISTANCE, so it does not snap back)
    SIDES = ('right', 'left', 'below', 'above')              # where the chat window sits, seen from Zygote

    def __init__(self, chat, main):
        self.chat = chat
        self.main = main
        self.side = None                                     # None = free, else the docked side
        self.pending = False                                 # a drag is going on and the release has not come yet
        self.fitting = False                                 # True while this class moves or resizes a window itself (those events are not the person's)
        self.mirroring = False                               # True while a minimize / restore is passed on to the other window
        self.on_change = None                                # called (no arguments) when the docked / free state changes
        self.known_size = chat.frameGeometry().size()        # the chat window's outer size the last time it was looked at (a change of it = a resize, else a move)
        self.ghost = Ghost()
        self.watcher = ReleaseWatcher(self)

    def watch(self, on):
        """A drag is going on (on) or it ended (off). The application's events are watched for the button-up only while a drag is going on."""
        if on and not self.pending:
            QApplication.instance().installEventFilter(self.watcher)
        elif not on and self.pending:
            QApplication.instance().removeEventFilter(self.watcher)
        self.pending = on

    def close(self):
        """The chat window is closing: nothing of the snap stays behind."""
        self.watch(False)
        self.ghost.hide()
        self.ghost.deleteLater()

    # ---- where the windows lie --------------------------------------------------------------------------------------------
    def usable(self):
        """Snapping only means something while both windows are in a normal state."""
        blocked = Qt.WindowMinimized | Qt.WindowMaximized | Qt.WindowFullScreen
        return not (self.main.windowState() & blocked) and not (self.chat.windowState() & blocked) and self.chat.isVisible()

    def gaps(self, main_frame, chat_frame):
        """{side: distance} for the sides where the two frames lie close enough and face each other."""
        overlap_y = chat_frame.top() <= main_frame.bottom() and chat_frame.bottom() >= main_frame.top()
        overlap_x = chat_frame.left() <= main_frame.right() and chat_frame.right() >= main_frame.left()
        found = {}
        if overlap_y:
            found['right'] = abs(chat_frame.left() - (main_frame.right() + 1))
            found['left'] = abs(chat_frame.right() - (main_frame.left() - 1))
        if overlap_x:
            found['below'] = abs(chat_frame.top() - (main_frame.bottom() + 1))
            found['above'] = abs(chat_frame.bottom() - (main_frame.top() - 1))
        return {side: gap for side, gap in found.items() if gap <= self.DISTANCE}

    def nearest(self):
        close = self.gaps(self.main.frameGeometry(), self.chat.frameGeometry())
        return min(close, key=close.get) if close else None

    def target(self, side):
        """The frame the chat window takes against that side of Zygote, as a QRect (frame, with the matching height or width)."""
        main = self.main.frameGeometry()
        chat = self.chat.frameGeometry()
        if side in ('right', 'left'):
            x = main.right() + 1 if side == 'right' else main.left() - chat.width()
            return QRect(x, main.top(), chat.width(), main.height())
        y = main.bottom() + 1 if side == 'below' else main.top() - chat.height()
        return QRect(main.left(), y, main.width(), chat.height())

    @staticmethod
    def put(window, frame):
        """Give `window` that frame (outer size, title bar and borders included)."""
        now = window.frameGeometry()
        window.resize(frame.width() - (now.width() - window.width()), frame.height() - (now.height() - window.height()))
        window.move(frame.topLeft())

    def fit(self, side):
        """Put the chat window against that side of Zygote, with the matching height or width."""
        self.fitting = True
        try:
            self.put(self.chat, self.target(side))
        finally:
            self.fitting = False
            self.known_size = self.chat.frameGeometry().size()

    def carry_main(self):
        """Docked and the chat window moved or was resized: Zygote takes the matching size and the place against the chat window."""
        main = self.main.frameGeometry()
        chat = self.chat.frameGeometry()
        side = self.side
        if side in ('right', 'left'):
            x = chat.left() - main.width() if side == 'right' else chat.right() + 1
            wanted = QRect(x, chat.top(), main.width(), chat.height())
        else:
            y = chat.top() - main.height() if side == 'below' else chat.bottom() + 1
            wanted = QRect(chat.left(), y, chat.width(), main.height())
        self.fitting = True
        try:
            self.put(self.main, wanted)
        finally:
            self.fitting = False
        self.fit(side)                                       # the chat window lies exactly against the edge again

    # ---- the drag: ghost while moving, the release decides ----------------------------------------------------------------------
    def show_ghost(self, side):
        if side is None:
            self.ghost.hide()
            return
        self.ghost.setGeometry(self.target(side))
        self.ghost.show()

    def dragging(self):
        """A move arrived while free: the outline shows when in range. A move with no button held is no drag, it is a place that was set: it decides at once."""
        self.watch(True)
        self.show_ghost(self.nearest())
        if QGuiApplication.mouseButtons() == Qt.NoButton:
            self.release()

    def shared_edge_moved(self):
        """Docked: is the edge of the chat window that faces Zygote no longer against Zygote's edge?"""
        main = self.main.frameGeometry()
        chat = self.chat.frameGeometry()
        if self.side == 'right':
            return chat.left() != main.right() + 1
        if self.side == 'left':
            return chat.right() != main.left() - 1
        if self.side == 'below':
            return chat.top() != main.bottom() + 1
        return chat.bottom() != main.top() - 1

    def chat_changed(self):
        """The chat window moved or was resized (both arrive here). Free: a move is a drag (ghost, the release decides). Docked: a move or an outer-edge resize carries Zygote;
        the shared edge dragged is the person's way to pull the two apart: the release decides (in range = docked again, else free)."""
        if self.fitting or not self.usable():
            return
        size = self.chat.frameGeometry().size()
        resized = size != self.known_size
        self.known_size = size
        if self.side and self.pending:
            return                                           # the shared edge is being dragged: nothing moves until the release
        if self.side is None:
            if not resized:
                self.dragging()
            return
        if resized and self.shared_edge_moved():
            self.watch(True)
            if QGuiApplication.mouseButtons() == Qt.NoButton:
                self.release()
            return
        self.carry_main()

    def chat_moved(self):
        self.chat_changed()

    def chat_resized(self):
        self.chat_changed()

    def main_moved(self):
        """Zygote moved or was resized. Docked: the chat window goes along at once. Free: ghost when Zygote comes near, the release decides."""
        if self.fitting or not self.usable():
            return
        if self.side:
            self.fit(self.side)
        else:
            self.dragging()

    def release(self):
        """The button went up (or the place was set without one): in range the chat window docks, out of range it stays where it was put."""
        self.watch(False)
        self.ghost.hide()
        if not self.usable():
            return
        side = self.nearest()
        if side:
            self.dock(side)
        elif self.side:
            self.separate()                                  # the shared edge was pulled out of range

    def dock(self, side):
        """Docked against that side of Zygote."""
        self.side = side
        self.fit(side)
        self.changed()

    def changed(self):
        if self.on_change is not None:
            self.on_change()

    def separate(self, pop=False):
        """Free from each other (dragging one near the other docks them again). `pop`: the Separate button: the chat window also jumps away from Zygote, to the
        side it was docked on, out of the snap range."""
        side = self.side
        self.side = None
        self.watch(False)
        self.ghost.hide()
        if pop and side:
            dx, dy = {'right': (self.POP, 0), 'left': (-self.POP, 0), 'below': (0, self.POP), 'above': (0, -self.POP)}[side]
            self.fitting = True
            try:
                self.chat.move(self.chat.x() + dx, self.chat.y() + dy)
            finally:
                self.fitting = False
        self.changed()

    # ---- raised together -----------------------------------------------------------------------------------------------------
    def activated(self, source, other):
        """`source` (one of the two windows) became the active window. Docked: the other one is raised right under it, so the pair stays together in the stack of windows
        (another pair, or another program, never ends up between them)."""
        if self.mirroring or self.side is None or not source.isActiveWindow() or not self.usable():
            return
        self.mirroring = True
        try:
            other.raise_()
            source.raise_()
        finally:
            self.mirroring = False

    # ---- minimize / restore / maximize together ----------------------------------------------------------------------------------
    def state_changed(self, source, other):
        """`source` (one of the two windows) changed its state. Docked: minimize and restore go to the other window too; maximizing brings the other to the front once."""
        if self.mirroring or self.side is None:
            return
        self.mirroring = True
        try:
            state = source.windowState()
            if state & Qt.WindowMinimized:
                other.showMinimized()
            elif state & Qt.WindowMaximized:
                other.raise_()
            elif other.windowState() & Qt.WindowMinimized:
                other.showNormal()
                source.raise_()
        finally:
            self.mirroring = False
