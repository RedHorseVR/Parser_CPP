"""The Zygote log as the owner of its buttons (Z 2.19.90): it answers what ui_ux/log_tools.py LogButtons asks, the way the Project log page does.

The live view is the main window's text box (lines are added as things happen, errors red, warnings yellow). Every line is also kept in the file zygote.log of Zygote's own
logs folder, so a restart does not lose it. Refresh rebuilds the view from ALL the files of that folder (the files alternate between two colors, each starting with its name),
the same as the Project log. Nothing is kept anywhere else."""
from pathlib import Path

from functional import core

from PySide6.QtCore import QObject, Signal

from ui_ux.log_tools import LogButtons, LogFolder, LogPicker, ZygoteLogFile


class ZygoteLog(QObject):
    said = Signal(str)                               # a message for the person (a toast that is also a log line)
    attach_wanted = Signal(str, str)                 # Send log: (file name, text) for the chat
    open_wanted = Signal(str)                        # Open logs: the folder to show in the workbench

    def __init__(self, view, folder):
        super().__init__(view)
        self.view = view
        self.folder = Path(folder)
        self.file = ZygoteLogFile(self.folder)
        self.project = None                          # Z 2.19.126.34: the open project (the main window sets it): where the log picker keeps its last choice

    def begin(self):
        """A run starts: its first line goes into the file, and the view shows what the folder holds (the earlier runs too)."""
        self.file.trim(int(core.chatbot_texts()['log_runs_kept']))                 # Z 2.19.126.31: the last two earlier runs stay (the number is data), older ones go, before this run's first line
        self.file.start()
        self.log_refresh()

    def keep(self, line):
        """A line of this run goes into the file. The text of an error the disk gave (once) is returned for the view."""
        return self.file.add(line)

    # ---- what the shared buttons ask the owner ----------------------------------------------------------------------------
    def log_text(self):
        return self.view.toPlainText()

    def log_folder(self):
        return self.folder

    def log_refresh(self):
        LogFolder.fill(self.view, self.folder, f'No log files in {self.folder}.')

    def log_file_name(self):
        return 'zygote.log.txt'

    def log_say(self, text):
        self.said.emit(text)

    def log_attach(self, name, text):
        self.attach_wanted.emit(name, text)

    def log_open(self, folder):
        self.open_wanted.emit(str(folder))

    def log_pick(self, what):
        """How much of the log (Z 2.19.126.34): the shared picker, kept per project. Tests replace this."""
        return LogPicker.ask(self.view.window(), self.project, what)

    def log_ask_delete(self, count, names):
        """Delete these log files? Yes or No, the number and the names in the question. Tests replace this."""
        return LogButtons.ask_delete(self.view.window(), count, names)
