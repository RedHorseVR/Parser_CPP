"""Z 2.20.5 (Luis): the Find window. One text box, name or contents, Recurse subfolders (off: one level), the Skip ticks (ticked, cannot be unticked), a Cylon eye while it scans, Cancel,
and the hits in a sortable list (name, type, folder) with the workbench's own icons. Not modal. The scan runs on ONE worker thread (no process); Cancel is a message to it."""
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from functional import core, finder
from ui_ux.cylon import Cylon


class FindWorker(QObject):
    hit = Signal(str)
    done = Signal(bool)

    def __init__(self, walker):
        super().__init__()
        self.walker = walker

    def run(self):
        self.done.emit(self.walker.run(self.report))

    def report(self, path):
        self.hit.emit(str(path))


class FindDialog(QDialog):
    def __init__(self, folder, icon_for, open_path, parent=None):
        super().__init__(parent)
        self.folder = Path(folder)
        self.icon_for, self.open_path = icon_for, open_path
        self.thread, self.worker, self.walker = None, None, None
        self.setWindowTitle(f'Zygote — Find in {self.folder.name}')
        self.setModal(False)
        layout = QVBoxLayout(self)
        self.text = QLineEdit()
        self.text.setPlaceholderText('Find')
        self.text.returnPressed.connect(self.start)
        layout.addWidget(self.text)
        row = QHBoxLayout()
        self.by_name, self.by_contents = QRadioButton('Name'), QRadioButton('Contents')
        self.by_name.setChecked(True)
        self.recurse = QCheckBox('Recurse subfolders')
        row.addWidget(self.by_name)
        row.addWidget(self.by_contents)
        row.addWidget(self.recurse)
        row.addStretch(1)
        layout.addLayout(row)
        skip_row = QHBoxLayout()
        skip_row.addWidget(QLabel('Skip:'))
        self.skips = []
        for name in finder.SKIP_NAMES:
            box = QCheckBox(name)
            box.setChecked(True)
            box.setAttribute(Qt.WA_TransparentForMouseEvents, True)        # ticked and not changeable
            box.setFocusPolicy(Qt.NoFocus)
            self.skips.append(box)
            skip_row.addWidget(box)
        skip_row.addStretch(1)
        layout.addLayout(skip_row)
        self.eye = Cylon()
        layout.addWidget(self.eye)
        self.list = QTreeWidget()
        self.list.setColumnCount(3)
        self.list.setHeaderLabels(['Name', 'Type', 'Folder'])
        self.list.setRootIsDecorated(False)
        self.list.setSortingEnabled(True)
        self.list.itemDoubleClicked.connect(self.open_item)
        layout.addWidget(self.list, 1)
        buttons = QHBoxLayout()
        self.status = QLabel('')
        self.find_button = QPushButton('Find')
        self.cancel_button = QPushButton('Cancel')
        self.find_button.clicked.connect(self.start)
        self.cancel_button.clicked.connect(self.cancel)
        buttons.addWidget(self.status, 1)
        buttons.addWidget(self.find_button)
        buttons.addWidget(self.cancel_button)
        layout.addLayout(buttons)
        self.resize(640, 460)

    def start(self):
        if self.thread is not None or not self.text.text():
            return
        self.list.clear()
        self.walker = finder.Finder(self.folder, self.text.text(), finder.CONTENTS if self.by_contents.isChecked() else finder.NAME, self.recurse.isChecked())
        self.thread, self.worker = QThread(self), FindWorker(self.walker)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.hit.connect(self.add_hit)
        self.worker.done.connect(self.scan_done)
        self.status.setText('Searching…')
        self.find_button.setEnabled(False)
        self.eye.set_running(True)
        self.thread.start()

    def add_hit(self, text):
        path = Path(text)
        kind = 'File folder' if path.is_dir() else (f'{path.suffix[1:].upper()} File' if path.suffix else 'File')
        item = QTreeWidgetItem([path.name, kind, str(path.parent.relative_to(self.folder)) if path.parent != self.folder else ''])
        item.setData(0, Qt.UserRole, text)
        icon = self.icon_for(path)
        item.setIcon(0, icon if isinstance(icon, QIcon) else QIcon())
        self.list.addTopLevelItem(item)

    def scan_done(self, completed):
        self.eye.set_running(False)
        self.status.setText(f'{self.list.topLevelItemCount()} found' + ('' if completed else ' (cancelled)'))
        self.find_button.setEnabled(True)
        self.thread.quit()
        self.thread.wait()
        self.thread, self.worker, self.walker = None, None, None

    def cancel(self):
        if self.walker is not None:
            self.walker.stop()
        else:
            self.close()

    def closeEvent(self, event):
        if self.walker is not None:
            self.walker.stop()
            self.thread.quit()
            self.thread.wait(3000)
        super().closeEvent(event)

    def open_item(self, item, column):
        self.open_path(item.data(0, Qt.UserRole))
