"""The one code for the two logs (Z 2.19.90): the Zygote log and the Project log read the files of a logs folder the same way, and have the same buttons.

LogFolder reads a folder: every file in it, the oldest first, each starting with its name between break lines, the files alternating between two colors (no list of names in the
code: a file with another name that appears later is shown too). Zygote's own log lines are kept in that folder as well (ZygoteLogFile), so a restart does not lose them.
LogButtons is the row: [Send log]  [Copy log] [Refresh] [Open logs]  [Delete logs]. Send log puts the text the window shows into one temporary text file and gives it to the chat;
Copy log puts the same text on the clipboard; Open logs shows the folder in the workbench; Delete logs asks first, with the number of files and their names.
The owner of a log (the Project log page, the main window for the Zygote log) answers: log_text(), log_folder(), log_refresh(), log_file_name(), and the signals/methods named below."""
import datetime
from pathlib import Path

from PySide6.QtCore import QObject
from PySide6.QtGui import QColor, QGuiApplication, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QFormLayout, QMessageBox, QPushButton, QSpinBox

from functional import core
from functional.log_window import STATE_KEY, LogWindow

COLORS = ('#ffd34d', '#5fe05f')                      # yellow, green: alternate from file to file (on black)
MAX_BYTES = 200_000                                  # of one file: its last part is shown when it is longer
LINE = '-' * 60
README = 'README.md'                                 # a folder's own note: shown, never deleted


class LogFolder:
    """Reading a logs folder. Nothing is kept: every call reads the disk."""

    @staticmethod
    def files(folder):
        """The files of the folder, the oldest first (the newest is the last, at the bottom). Their order is only for showing."""
        if folder is None or not Path(folder).is_dir():
            return []
        found = [path for path in Path(folder).iterdir() if path.is_file()]
        return sorted(found, key=lambda path: (path.stat().st_mtime, path.name))

    @staticmethod
    def read_tail(path):
        """The text of a file, its last MAX_BYTES when it is longer (and then the first line says how much is not shown)."""
        size = path.stat().st_size
        with open(path, 'rb') as handle:
            if size > MAX_BYTES:
                handle.seek(size - MAX_BYTES)
            data = handle.read()
        text = data.decode('utf-8', errors='replace')
        if size > MAX_BYTES:
            text = f'(the first {size - MAX_BYTES} bytes are not shown)\n' + text
        return text

    @classmethod
    def deletable(cls, folder):
        """The files Delete logs would delete: the files of the folder, except its README.md."""
        return [path for path in cls.files(folder) if path.name != README]

    @classmethod
    def fill(cls, view, folder, nothing):
        """Rebuild a read-only text view from the folder: each file's name between break lines, then its text, the colors alternating. `nothing` says why the view is empty."""
        view.clear()
        cursor = QTextCursor(view.document())
        found = cls.files(folder)
        if not found:
            cursor.insertText(nothing)
            return 0
        for number, path in enumerate(found):
            fmt = QTextCharFormat()
            fmt.setForeground(QColor(COLORS[number % 2]))
            try:
                text = cls.read_tail(path)
            except OSError as error:
                text = f'(cannot be read: {error})'
            cursor.insertText(f'{LINE}\n{path.name}   (saved {datetime.datetime.fromtimestamp(path.stat().st_mtime):%Y-%m-%d %H:%M})\n{LINE}\n{text.rstrip()}\n\n', fmt)
        view.moveCursor(QTextCursor.End)
        view.ensureCursorVisible()
        return len(found)


class ZygoteLogFile:
    """Zygote's own log lines kept on disk (one file, one stable name, lines added at the end), so the log is still there after a restart and Delete logs / Refresh treat it like any
    other file of the folder. A line that cannot be written is told once (never silently dropped, never repeated for every line)."""
    NAME = 'zygote.log'

    def __init__(self, folder):
        self.path = Path(folder) / self.NAME
        self.told = False

    MARK = ' Zygote started '

    def trim(self, keep):
        """Z 2.19.126.31: before a run begins, the file keeps only the last `keep` earlier runs (a run begins at its 'Zygote started' line), so what is sent holds this run and a pattern over the last few, never days of old lines.
        The file is rewritten only when there is more than that. Returns how many runs were dropped (0 when nothing was done or the disk refused: told by the next add)."""
        try:
            text = self.path.read_text(encoding='utf-8', errors='replace')
        except OSError:
            return 0
        lines = text.splitlines(True)
        starts = [index for index, line in enumerate(lines) if self.MARK in line and line.startswith('=')]
        if len(starts) <= keep:
            return 0
        cut = starts[len(starts) - keep]
        try:
            self.path.write_text(''.join(lines[cut:]), encoding='utf-8')
        except OSError:
            return 0
        return len(starts) - keep

    def start(self):
        """The line that begins a run, so one run is told from the next inside the file."""
        return self.add(f'{"=" * 20} Zygote started {datetime.datetime.now():%Y-%m-%d %H:%M:%S} {"=" * 20}')

    def add(self, line):
        """Add one line. Returns an error text the first time the disk refuses (the owner puts it in the view), else ''."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, 'a', encoding='utf-8') as handle:
                handle.write(line.rstrip('\n') + '\n')
            return ''
        except OSError as error:
            if self.told:
                return ''
            self.told = True
            return f'ERROR: the Zygote log lines cannot be written to {self.path} ({error}); this run is shown here only.'


class LogPicker(QDialog):
    """Z 2.19.126.34: how much of the log: an hours box and a minutes box (counted back from the log's own last entry), or all of it. The last choice is kept per project
    (.zygote\\user\\zygote.json, key log_window); the first time it is 0 hours 15 minutes. One dialog for Copy log and Send log, for both logs."""

    def __init__(self, parent, first, what):
        super().__init__(parent)
        self.setWindowTitle(f'{what}: how much?')
        self.hours = QSpinBox()
        self.hours.setRange(0, 999)
        self.hours.setSuffix(' h')
        self.minutes = QSpinBox()
        self.minutes.setRange(0, 59)
        self.minutes.setSuffix(' min')
        self.everything = QCheckBox('All of it')
        self.hours.setValue(first.hours)
        self.minutes.setValue(first.minutes)
        self.everything.setChecked(first.everything)
        form = QFormLayout(self)
        form.addRow('Last (counted back from the log\'s last entry):', None)
        form.addRow('Hours', self.hours)
        form.addRow('Minutes', self.minutes)
        form.addRow(self.everything)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        form.addRow(self.buttons)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.everything.toggled.connect(self.changed)
        self.hours.valueChanged.connect(self.box_edited)
        self.minutes.valueChanged.connect(self.box_edited)
        self.changed()

    def box_edited(self):
        """Z 2.20.25.6 (Luis): the boxes are never frozen; setting a time is the person choosing a time, so All of it unticks itself (an event, no timer)."""
        self.everything.setChecked(False)
        self.changed()

    def changed(self):
        """0 h 0 min is nothing to keep, so OK waits (unless All of it is ticked)."""
        self.buttons.button(QDialogButtonBox.Ok).setEnabled(self.everything.isChecked() or self.hours.value() + self.minutes.value() > 0)

    def chosen(self):
        return LogWindow(self.hours.value(), self.minutes.value(), self.everything.isChecked())

    @staticmethod
    def ask(parent, project, what):
        """The window the person chose (and kept for this project), or None when the dialog was cancelled."""
        first = LogWindow.from_data(core.load_state(project).get(STATE_KEY)) if project else LogWindow.from_data(None)
        dialog = LogPicker(parent, first, what)
        if dialog.exec() != QDialog.Accepted:
            return None
        window = dialog.chosen()
        if project:
            state = core.load_state(project)
            state[STATE_KEY] = window.as_data()
            core.save_state(project, state)
        return window


class LogButtons(QObject):
    """The buttons of a log's bar, one set for both logs. `owner` answers log_text(), log_folder(), log_refresh(), log_file_name(), log_say(text), log_attach(name, text),
    log_open(folder) and log_ask_delete(count, names)."""

    def __init__(self, row, owner):
        super().__init__(row)
        self.owner = owner
        self.send_button = QPushButton('Send log')
        self.send_button.setToolTip('Sends the log to your chatbot as an attached file (the same text Copy log copies).')
        self.copy_button = QPushButton('Copy log')
        self.copy_button.setToolTip('Copy everything shown here to the clipboard. To copy a part: select it and right-click.')
        self.refresh_button = QPushButton('Refresh')
        self.refresh_button.setToolTip('Clear the window and read the log files again (they are also read when this tab is shown).')
        self.open_button = QPushButton('Open logs')
        self.open_button.setToolTip('Show the logs folder in the workbench, to pick the files you do not need and delete just those.')
        self.delete_button = QPushButton('Delete logs')
        self.delete_button.setToolTip('Delete ALL the log files of this folder (asks first, with the number of files). A README.md in the folder stays.')
        row.add_button(self.send_button)
        row.add_gap()
        for button in (self.copy_button, self.refresh_button, self.open_button):
            row.add_button(button)
        row.add_gap()
        row.add_button(self.delete_button)
        self.send_button.clicked.connect(self.send_log)
        self.copy_button.clicked.connect(self.copy_log)
        self.refresh_button.clicked.connect(self.refresh_logs)
        self.open_button.clicked.connect(self.open_logs)
        self.delete_button.clicked.connect(self.delete_logs)

    def refresh_logs(self):
        """Refresh pressed: the files are read again and one line says how many files and lines are shown now (Z 2.19.91; the same for both logs)."""
        self.owner.log_refresh()
        files = len(LogFolder.files(self.owner.log_folder()))
        lines = len(self.owner.log_text().splitlines())
        self.owner.log_say(f'Logs refreshed: {files} file{"" if files == 1 else "s"}, {lines} lines.')

    def chosen_text(self, what):
        """Z 2.19.126.34: the ONE way both buttons get their text: the picker asks how much, the text is cut back from the log's own last entry. (text, window, kept lines, all lines);
        None when the picker was cancelled (nothing is done, and it says so)."""
        text = self.owner.log_text()
        if not text.strip():
            return ('', None, 0, 0)
        window = self.owner.log_pick(what)
        if window is None:
            self.owner.log_say(f'{what} cancelled: nothing was done.')
            return None
        kept, total = window.counts(text)
        return (window.cut(text), window, kept, total)

    def copy_log(self):
        found = self.chosen_text('Copy log')
        if found is None:
            return
        text, window, kept, total = found
        if not text.strip():
            self.owner.log_say('There is no log text to copy.')
            return
        QGuiApplication.clipboard().setText(text)
        self.owner.log_say(f'{self.owner.log_file_name()} copied: {window.describe()} ({kept} of {total} lines).')

    def send_log(self):
        """The chosen part of the text goes to the chat as ONE attached file (its name is the owner's: zygote.log.txt or project.log.txt)."""
        found = self.chosen_text('Send log')
        if found is None:
            return
        text, window, kept, total = found
        if not text.strip():
            self.owner.log_say('There is no log text to send.')
            return
        self.owner.log_say(f'Sending {window.describe()} of {self.owner.log_file_name()} ({kept} of {total} lines).')
        self.owner.log_attach(self.owner.log_file_name(), text)

    def open_logs(self):
        folder = self.owner.log_folder()
        if folder is None or not Path(folder).is_dir():
            self.owner.log_say('There is no logs folder to show yet.')
            return
        self.owner.log_open(Path(folder))

    def delete_logs(self):
        """Delete logs: after a Yes every file of the folder (but its README.md) is deleted; one that cannot be deleted is said loud and the others are still tried."""
        found = LogFolder.deletable(self.owner.log_folder())
        if not found:
            self.owner.log_say('There are no log files to delete.')
            return
        if not self.owner.log_ask_delete(len(found), [path.name for path in found]):
            self.owner.log_say('Delete logs cancelled: nothing was deleted.')
            return
        failed = []
        for path in found:
            try:
                path.unlink()
            except OSError as error:
                failed.append(f'{path.name} ({error})')
        self.owner.log_refresh()
        if failed:
            self.owner.log_say('ERROR: these log files could not be deleted: ' + ', '.join(failed))
        self.owner.log_say(f'Deleted {len(found) - len(failed)} log file(s).')

    @staticmethod
    def ask_delete(parent, count, names):
        """The question: the number of files and their names. Yes or No (No is the default)."""
        words = f"Delete {count} log file{'' if count == 1 else 's'}?\n\n" + '\n'.join(names)
        return QMessageBox.question(parent, 'Delete logs', words, QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes
