"""The Project log tab (Z 2.19.57): every file of the project's .zygote\\logs folder, one after another, in one read-only view (black, like the Console).

Whatever files are in that folder are shown (no list of names in the code). The oldest file is at the top and the newest at the BOTTOM, where the eye is.
Each file starts with its name between break lines, and the files alternate between two colors, so it is plain where one ends and the next begins.
The files are read again when the tab is shown and when Refresh is pressed (no timer, no folder watching). A file that grows during a run simply shows more lines at the
next read. A very long file shows its last part and says so. Z 2.19.90: the folder reading and the buttons (Send log, Copy log, Refresh, Open logs, Delete logs) are the ones
of the Zygote log too (ui_ux/log_tools.py); Delete logs asks with the number of files and their names; a README.md of the folder is never deleted."""
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QPlainTextEdit, QVBoxLayout, QWidget

from ui_ux.log_tools import COLORS, LINE, MAX_BYTES, LogButtons, LogFolder, LogPicker
from ui_ux.tool_row import ToolRow

BACKGROUND = '#000000'


class ProjectLogPage(QWidget):
    said = Signal(str)
    attach_wanted = Signal(str, str)                 # Send log: (file name, text) for the chat
    open_wanted = Signal(str)                        # Open logs: the folder to show in the workbench

    def __init__(self):
        super().__init__()
        self.project = None
        self.bar = ToolRow().charcoal()                         # the owner puts the bar in the row under the tab names
        self.buttons = LogButtons(self.bar, self)
        self.copy_button, self.refresh_button = self.buttons.copy_button, self.buttons.refresh_button
        self.send_button, self.open_button, self.delete_button = self.buttons.send_button, self.buttons.open_button, self.buttons.delete_button
        self.bar.add_stretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.view.setFont(QFont('Consolas', 10))
        self.view.setStyleSheet(f'QPlainTextEdit {{ background: {BACKGROUND}; color: {COLORS[0]}; }}')
        layout.addWidget(self.view)
        self.following = True                        # at the end: new lines keep the view at the end; scrolling up stops it, scrolling to the end again starts it
        scrollbar = self.view.verticalScrollBar()
        scrollbar.rangeChanged.connect(self.range_changed)
        scrollbar.valueChanged.connect(self.value_changed)

    # ---- what the shared buttons ask the owner ----------------------------------------------------------------------------
    def log_text(self):
        return self.view.toPlainText()

    def log_folder(self):
        return self.logs_folder()

    def log_refresh(self):
        self.refresh()

    def log_file_name(self):
        return 'project.log.txt'

    def log_say(self, text):
        self.said.emit(text)

    def log_attach(self, name, text):
        self.attach_wanted.emit(name, text)

    def log_open(self, folder):
        self.open_wanted.emit(str(folder))

    def log_pick(self, what):
        """How much of the log (Z 2.19.126.34): the shared picker, kept per project. Tests replace this."""
        return LogPicker.ask(self, self.project, what)

    def log_ask_delete(self, count, names):
        """Delete these log files? Yes or No, the number and the names in the question. Tests replace this."""
        return LogButtons.ask_delete(self, count, names)

    # ---- the folder -------------------------------------------------------------------------------------------------------
    def logs_folder(self):
        return None if self.project is None else Path(self.project) / '.zygote' / 'logs'

    def show_project(self, project):
        self.project = Path(project)
        self.refresh()

    def files(self):
        """The files of the logs folder, the oldest first (the newest is the last, at the bottom). Their order is only for showing."""
        return LogFolder.files(self.logs_folder())

    def read_tail(self, path):
        return LogFolder.read_tail(path)

    def range_changed(self, low, high):
        if self.following:
            self.view.verticalScrollBar().setValue(high)

    def value_changed(self, value):
        self.following = value >= self.view.verticalScrollBar().maximum()

    def refresh(self):
        """Read the files again: the view is rebuilt, and it follows the end (the newest lines) like a terminal."""
        self.following = True
        folder = self.logs_folder()
        LogFolder.fill(self.view, folder, 'No project is open.' if folder is None else f'No log files in {folder}.')
        self.following = True
