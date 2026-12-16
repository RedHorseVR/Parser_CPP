"""Adapter: the `termqt` terminal widget (a Qt terminal emulator in Python) behind the TerminalView contract.
termqt draws the screen and turns keys into terminal input; the program side is OUR `pty_io` (termqt's own Windows process layer
uses the older winpty backend and has no working folder, so it is not used)."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QApplication, QMenu
from PySide6.QtGui import QColor, QImage, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QScrollBar

from functional.core import ZygoteError
from terminal.pty_io import make_pty
from terminal.view import TerminalView


def make_screen_class():
    """termqt's Terminal with one repair: after the window is dragged taller, the screen is taller than the lines termqt holds, and a
    program's "erase the screen" (IPython sends it at every prompt) then indexes lines that do not exist (IndexError, mutex left locked).
    Before every chunk of program output the buffer is topped up with blank lines to cover the whole screen and the cursor is kept on it."""
    from termqt import Terminal

    class Screen(Terminal):
        theme = None                                                       # (background, text) colors, or None = termqt's own
        reports_left = 0                                                   # cursor-position answers the shell may still get (see report_cursor_pos)
        dropped_reports = 0

        def report_cursor_pos(self):
            """The shell's console host asks "where is the cursor?" when it starts. termqt answers every time, and an answer to a question that
            was not waiting arrives in the shell as typed text (the stray characters after clicking into, or moving, a shell tab). Only the
            first few questions after a start are answered; the rest are counted and dropped."""
            if self.reports_left > 0:
                self.reports_left -= 1
                super().report_cursor_pos()
            else:
                self.dropped_reports += 1

        def refit(self):
            """After the screen moved (a tab shown, a window docked): take the size it has now and draw all of it again."""
            self.resize(self.width(), self.height())
            self._paint_buffer()
            self.update()

        def cover_screen(self):
            self._buffer_lock.lock()
            need = self._buffer_display_offset + self.col_len
            while len(self._buffer) < need:
                self._buffer.append([None for _ in range(self.row_len)])
                self._line_wrapped_flags.append(False)
            self._buffer_lock.unlock()

        def clear_all(self):
            """Clear: an empty screen and no scroll-back, drawn at once (termqt's own clear_buffer neither redraws nor resets the scroll position)."""
            self._buffer_lock.lock()
            self.clear_buffer()
            self._buffer_display_offset = 0
            self.update_scroll_position()
            self._buffer_lock.unlock()
            self.set_cursor_position(0, 0)
            self._paint_buffer()
            self.update()

        def set_theme(self, background, text):
            """Show the screen in a color pair. termqt paints white on black; at display time grey levels are mapped between the pair (black
            -> background, white -> text, anti-aliasing in between), so cursor, selection and old text follow too."""
            self.theme = (QColor(background), QColor(text))
            palette = self.palette()
            palette.setColor(QPalette.Window, self.theme[0])
            self.setPalette(palette)
            self.update()

        def themed_canvas(self):
            back, text = self.theme
            image = self._canvas.toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied)
            dark = QImage(image)
            dark.invertPixels()                                            # 1 - level: how much of the background shows
            for picture, color in ((image, text), (dark, back)):
                painter = QPainter(picture)
                painter.setCompositionMode(QPainter.CompositionMode_Multiply)
                painter.fillRect(picture.rect(), color)
                painter.end()
            painter = QPainter(image)
            painter.setCompositionMode(QPainter.CompositionMode_Plus)
            painter.drawImage(0, 0, dark)
            painter.end()
            pixmap = QPixmap.fromImage(image)
            pixmap.setDevicePixelRatio(self._canvas.devicePixelRatio())
            return pixmap

        def paintEvent(self, event):
            if self.theme is None:
                super().paintEvent(event)
                return
            self._painter_lock.lock()
            painter = QPainter(self)
            painter.drawPixmap(int(self._padding / 2), int(self._padding / 2), self.themed_canvas())
            painter.end()
            self._painter_lock.unlock()

        def selected_text(self):
            return self._get_selected_text_rstrip() if self.get_selection()[0] else ''

        def copy_selected(self):
            """Copy the selected text to the clipboard. False when nothing is selected."""
            text = self.selected_text()
            if text:
                QApplication.clipboard().setText(text)
            return bool(text)

        def paste_clipboard(self):
            """Type the clipboard's text into the program."""
            text = QApplication.clipboard().text()
            if text:
                self.input(text.replace('\r\n', '\n').replace('\n', '\r').encode('utf-8'))

        def keyPressEvent(self, event):
            """Ctrl+C with text selected copies it (without a selection it still interrupts the program); Ctrl+V pastes."""
            if event.modifiers() == Qt.ControlModifier and event.key() == Qt.Key_C and self.copy_selected():
                return
            if event.modifiers() == Qt.ControlModifier and event.key() == Qt.Key_V:
                self.paste_clipboard()
                return
            super().keyPressEvent(event)

        def build_menu(self):
            """The right-click menu: Copy (on while text is selected), Copy All, Paste, Send to Main (the selection, else the whole screen). Returns (menu, {name: action})."""
            menu = QMenu(self)
            actions = {}
            for name, enabled in (('Copy', bool(self.selected_text())), ('Copy All', True), ('Paste', bool(QApplication.clipboard().text())), ('Send to Main', True)):
                actions[name] = menu.addAction(name)
                actions[name].setEnabled(enabled)
            return menu, actions

        def _show_context_menu(self, position):
            """termqt calls this on a right-click release (it has its own menu with Copy and Copy All only: this replaces it)."""
            menu, actions = self.build_menu()
            chosen = menu.exec(self.mapToGlobal(position))
            if chosen is actions['Copy']:
                self.copy_selected()
            elif chosen is actions['Copy All']:
                self._copy_all()
            elif chosen is actions['Paste']:
                self.paste_clipboard()
            elif chosen is actions['Send to Main'] and self.send_callback is not None:
                self.send_callback(self.selected_text() or self._get_all_text_rstrip())

        send_callback = None

        def begin_below_text(self, gap=1):
            """A new program starts under what is printed: the cursor goes to the first column, `gap` blank lines below the last line that has
            text, whatever the window did in between (stop, resize). Without this the cursor stayed where the old program left it."""
            self.cover_screen()
            last = -1
            for at, row in enumerate(self._buffer):
                if any(cell is not None and cell.char.strip() for cell in row):
                    last = at
            self.set_cursor_position(0, last + 1 + gap if last >= 0 else 0)
            self._paint_buffer()
            self.update()

        FONT_SIZES = (6, 40)

        def zoom(self, steps):
            """Ctrl + wheel: the text gets bigger or smaller (the number of rows and columns follows the window)."""
            size = min(max(self.font_size + steps, self.FONT_SIZES[0]), self.FONT_SIZES[1])
            if size == self.font_size:
                return
            self.font_size = size
            self.set_font()
            self.resize(self.width(), self.height())
            self._paint_buffer()
            self.update()

        def wheelEvent(self, event):
            if event.modifiers() & Qt.ControlModifier:
                self.zoom(1 if event.angleDelta().y() > 0 else -1)
                event.accept()
                return
            super().wheelEvent(event)

        def _map_pixel_to_cell(self, pos):
            """termqt can map a mouse position to a cell that is not on the screen (dragging a selection past the last line or column) and then
            indexes it (IndexError). The cell is kept on the screen."""
            cell = super()._map_pixel_to_cell(pos)
            row = min(max(cell.y, 0), len(self._buffer) - 1)
            return type(cell)(min(max(cell.x, 0), self.row_len - 1), row)

        def _stdout(self, string):
            self.cover_screen()
            super()._stdout(string)

    return Screen


class View(TerminalView):
    _ended = Signal(int)                                            # the read thread reports here; Qt delivers it in the window's thread

    def __init__(self, parent=None):
        super().__init__(parent)
        self.screen = make_screen_class()(200, 80, font_size=11)
        self.screen.stdin_callback = self.to_program
        self.screen.send_callback = self.send_wanted.emit
        self.setFocusProxy(self.screen)                              # focusing the view (the window does) puts the cursor in the shell
        self.screen.resize_callback = self.resized
        self.scroll_bar = QScrollBar(Qt.Vertical)                   # termqt keeps it in step with the screen (scroll-back, wheel, drag)
        self.screen.connect_scroll_bar(self.scroll_bar)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.screen, 1)
        layout.addWidget(self.scroll_bar)
        self.io = None
        self.copies = []                                              # Z 2.20.25.40: the programs started while another one ran
        self._ended.connect(self.program_ended)

    def text_size(self):
        return self.screen.font_size

    def set_text_size(self, size):
        """Put the text at this size (the same as Ctrl + wheel steps)."""
        self.screen.zoom(int(size) - self.screen.font_size)

    def line_height(self):
        """The height of one text line now (pixels): the bottom area never goes smaller than its strip plus one such line."""
        return int(self.screen.line_height)

    def size(self):
        """(rows, columns) the screen shows now. termqt calls the length of a row `row_len` (= columns) and of a column `col_len` (= rows)."""
        return max(self.screen.col_len, 1), max(self.screen.row_len, 1)

    def start(self, command, cwd):
        """Z 2.20.25.40 (Luis, the biggest blocker, authority for the processes granted): a program started while another runs is a COPY: it never asks and never stops the other.
        Every copy is its own pty (one reader thread each, ended with its program; the pty helper of Windows is the one already authorized per program) and prints to
        this one screen. The first program holds `io`; later ones live in `copies`. A copy ends by its own end, by Stop (ends every copy) or by closing Zygote."""
        self.copies = [one for one in self.copies if one.is_alive()]           # an ended copy is forgotten here, nowhere else (no cache, no later fix-up)
        rows, cols = self.size()
        io = make_pty(command, cwd, rows, cols)
        io.stdout_callback = self.got_output
        io.terminated_callback = self._ended.emit
        if self.io is not None and self.io.is_alive():
            self.screen.reports_left += 2                                    # a copy's console host asks where the cursor is, like the first one did
            io.spawn()                                                       # raises, loudly, when the program cannot start
            self.copies.append(io)
            self.started.emit()
            return
        self.screen.reports_left = 2
        self.screen.begin_below_text()                               # what the earlier runs printed stays (scroll back, or press Clear); a blank line sets this run apart
        io.spawn()                                                   # raises, loudly, when the program cannot start
        self.io = io
        self.screen.setFocus()
        self.started.emit()

    def got_output(self, data):
        """From the read thread: draw it, and tell whoever listens (the signal reaches them in the window's thread)."""
        self.screen.stdout(data)
        self.output.emit(data.decode('utf-8', 'replace') if isinstance(data, bytes) else data)

    def to_program(self, data):
        """Typed keys go to the first program (the copies print here; they take no typing). A key pressed after the program ended (or in the moment it ends) has nowhere to go: it is dropped. The end itself is already said
        (a line in the Console and one in the Log); a key must never raise an error window (Ctrl+C pressed fast, Z 2.19.49 test)."""
        if self.io is None or not self.io.is_alive():
            return
        try:
            self.io.write(data)
        except (EOFError, OSError):
            pass

    def resized(self, rows, cols):
        if self.io is not None and self.io.is_alive():              # an ended program has no screen size to tell (its pty is closed)
            self.io.resize(rows, cols)

    def send_text(self, text):
        self.to_program(text.encode('utf-8'))

    def programs(self):
        """Every program of this console that lives: the first one and its copies."""
        return [one for one in [self.io] + self.copies if one is not None and one.is_alive()]

    def running_count(self):
        return len(self.programs())

    def stop(self, force=False):
        for one in self.programs():
            one.terminate(force)

    ENDED_LINE = '\r\n[The program ended (exit code {code}).]\r\n'

    def program_ended(self, code):
        self.screen.stdout((self.ENDED_LINE.format(code=code if code >= 0 else 'unknown')).encode('utf-8'))      # a blinking cursor never looks alive when the program is gone
        self.finished.emit(code)

    def is_running(self):
        return bool(self.programs())

    def is_busy(self):
        """A program of its own runs in the shell (it is asked about before the tab closes). When that cannot be told, it counts as busy."""
        if not self.is_running():
            return False
        try:
            return self.io.has_children()
        except (ZygoteError, AttributeError, OSError):
            return True

    def refit(self):
        self.screen.refit()

    def set_colors(self, background, text):
        self.screen.set_theme(background, text)

    def clear_view(self):
        self.screen.clear_all()

    def screen_text(self):
        """The text of the screen, one line per row, trailing blanks cut. Reads termqt's buffer (this adapter is the only place that knows it)."""
        lines = []
        for row in list(self.screen._buffer):
            lines.append(''.join((cell.char if cell is not None else ' ') for cell in row).rstrip())
        while lines and not lines[-1]:
            lines.pop()
        return '\n'.join(lines)
