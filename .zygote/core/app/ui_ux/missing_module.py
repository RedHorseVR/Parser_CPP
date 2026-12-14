"""Z 2.20.10 (Luis, top priority): the dialog that answers "a module Zygote needs is missing": it names the module and asks "Install it?". Nothing starts until Install it is pressed; then ONE pip process runs,
waited for (functional/own_env.py). When pip has nothing for this Python's version the dialog says so and points to updating Python. The words are data (data/own_env.json)."""
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from functional import own_env
from functional.core import ZygoteError


class MissingModuleDialog(QDialog):
    """Accepted when the modules are installed; rejected by Not now. A failure is written in the dialog (pip's own lines) and it stays open."""

    def __init__(self, chosen, parent=None):
        super().__init__(parent)
        self.chosen = list(chosen)
        self.words = own_env.words()
        self.setWindowTitle(self.words['title'])
        self.setMinimumWidth(520)
        names = ', '.join(one['name'] for one in self.chosen)
        layout = QVBoxLayout(self)
        self.lead = QLabel(self.words['lead_one' if len(self.chosen) == 1 else 'lead_many'].format(names=names))
        self.lead.setWordWrap(True)
        layout.addWidget(self.lead)
        self.why = QLabel('\n'.join(self.words['row'].format(name=one['name'], pin=one['pin'], why=one['why']) for one in self.chosen))
        self.why.setWordWrap(True)
        layout.addWidget(self.why)
        self.python_line = QLabel(self.words['python'].format(version=own_env.python_text(), path=own_env.console_python()))
        self.python_line.setWordWrap(True)
        layout.addWidget(self.python_line)
        self.status = QLabel('')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.install_button = QPushButton(self.words['install'])
        self.install_button.clicked.connect(self.install)
        self.not_now_button = QPushButton(self.words['not_now'])
        self.not_now_button.clicked.connect(self.reject)
        buttons.addWidget(self.install_button)
        buttons.addWidget(self.not_now_button)
        layout.addLayout(buttons)

    def install(self):
        """The Install it button: ONE pip process. The dialog closes on success; a failure stays in the dialog, in words."""
        self.install_button.setEnabled(False)
        self.status.setText(self.words['working'])
        QApplication.processEvents()
        try:
            left = own_env.install(self.chosen)
        except own_env.InstallError as error:
            lines = '\n'.join(str(error).splitlines()[-8:])
            key = 'version' if error.version_problem else 'failed'
            self.status.setText(self.words[key].format(names=', '.join(one['name'] for one in self.chosen), version=own_env.python_text(), lines=lines))
            self.install_button.setEnabled(True)
            return
        except ZygoteError as error:
            self.status.setText(str(error))
            self.install_button.setEnabled(True)
            return
        if left:
            self.status.setText(self.words['still'].format(names=', '.join(one['name'] for one in left)))
            self.install_button.setEnabled(True)
            return
        self.status.setText(self.words['done'].format(names=', '.join(one['name'] for one in self.chosen)))
        self.accept()
