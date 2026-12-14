"""LOCATING PROJECT FILES: a shortcut names a project folder that is not there (the folder was moved, or copied to another computer). This panel looks for a folder of that exact NAME in the
fixed list of standard places (core.locate_places), with a Cylon eye while it looks. Browse is there at any moment: pressing it STOPS the search at once and opens a folder dialog. One
match is taken (said in the Log); several are listed for the person to pick (never the newest); none says so and waits for Browse. The caller opens the project that comes back, which
stamps the shortcut again for this computer. The search is ONE thread of this program (the search object, a stop event), no process; it ends with the search or with the stop.
Z 2.20.19 (Luis: the Cylon eye and the Browse stop; Z 2.20.17 had the search without the panel)."""
import threading
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget, QPushButton, QVBoxLayout

from functional import core
from ui_ux.cylon import Cylon


class LocatingDialog(QDialog):
    searched = Signal()                                    # the search thread has ended (delivered on the window's thread)

    def __init__(self, name, path, parent=None):
        super().__init__(parent)
        self.name, self.path = name, str(path)
        self.chosen, self.sentence = None, ''
        self.search = core.ProjectSearch(name)
        self.thread = None
        self.setWindowTitle('Zygote — locating project files')
        self.setMinimumWidth(460)
        column = QVBoxLayout(self)
        self.words = QLabel(f'Looking for {name}…')
        self.words.setWordWrap(True)
        column.addWidget(self.words)
        self.eye = Cylon(self, height=12)
        column.addWidget(self.eye)
        self.matches = QListWidget()
        self.matches.hide()
        self.matches.itemDoubleClicked.connect(self.use_match)
        column.addWidget(self.matches)
        row = QHBoxLayout()
        row.addStretch(1)
        self.use_button = QPushButton('Use this one')
        self.use_button.setToolTip('Open the folder selected in the list.')
        self.use_button.clicked.connect(self.use_match)
        self.use_button.hide()
        row.addWidget(self.use_button)
        self.browse_button = QPushButton('Browse…')
        self.browse_button.setToolTip('Stop looking and choose the folder yourself.')
        self.browse_button.clicked.connect(self.browse)
        row.addWidget(self.browse_button)
        self.cancel_button = QPushButton('Cancel')
        self.cancel_button.setToolTip('Open nothing.')
        self.cancel_button.clicked.connect(self.reject)
        row.addWidget(self.cancel_button)
        column.addLayout(row)
        self.searched.connect(self.search_ended)

    def start(self):
        """The search begins (one thread) and the eye moves. Called once, when the panel opens."""
        self.eye.set_running(True)
        self.thread = threading.Thread(target=self.work, name='locate-project', daemon=True)
        self.thread.start()

    def work(self):
        try:
            self.search.run()
        finally:
            self.searched.emit()

    def exec(self):
        self.start()
        return super().exec()

    def search_ended(self):
        """The search is over (found all it could, or stopped): the eye stops; one match is taken, several are listed, none is said."""
        self.eye.set_running(False)
        if self.search.stop.is_set():
            return                                         # Browse stopped it: the person is choosing by hand
        found = self.search.found
        if len(found) == 1:
            self.take(found[0], f'It was found at {found[0]}')
        elif found:
            self.words.setText(f'More than one folder is called {self.name}. Which one is the project?')
            for one in found:
                self.matches.addItem(str(one))
            self.matches.setCurrentRow(0)
            self.matches.show()
            self.use_button.show()
        else:
            self.words.setText(f'Could not find {self.name} in the usual places (beside Zygote, Desktop, Documents, Downloads, your user folder). Press Browse and choose the folder where it is.')

    def take(self, folder, how):
        self.chosen = Path(folder)
        self.sentence = f'{self.name} was not at {self.path}. {how}; the shortcut is stamped again for this computer.'
        self.accept()

    def use_match(self, *_):
        item = self.matches.currentItem()
        if item is not None:
            self.take(item.text(), f'You chose {item.text()}')

    def browse(self):
        """Stops the search at once (the event), then asks where the folder is."""
        self.search.stop.set()
        self.eye.set_running(False)
        folder = self.ask_where()
        if folder:
            self.take(folder, f'You chose {folder}')

    def ask_where(self):
        return QFileDialog.getExistingDirectory(self, f'Where is {self.name}?') or None

    def reject(self):
        self.search.stop.set()                             # Cancel (or Esc) also ends the search
        super().reject()


def locate(path, parent=None):
    """(the folder to open, the sentence for the Log) for a --project path that is not a folder; (None, the sentence) when the person chose none."""
    name = Path(str(path).replace('\\', '/').rstrip('/')).name
    dialog = LocatingDialog(name, path, parent)
    dialog.exec()
    if dialog.chosen is None:
        return None, f'{name} was not at {path} and no folder was chosen: nothing was opened.'
    return dialog.chosen, dialog.sentence
