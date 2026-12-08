"""Settings > User settings…: Z 2.19.100. What belongs to the PERSON, not to a project. At the top the PRIMARY email; under it "Chatbot login emails": one email for each AI that has its own.
An AI with no email of its own uses the primary one, read at the moment it is used (never a copy). Everything is kept in this computer's Zygote settings (core.save_setting), never in a project's
record, so no ZIP carries it. Cancel writes nothing. Not modal; never reused after it closes."""
from PySide6.QtCore import QSize, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QComboBox, QDialog, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget
from urllib.parse import urlparse

from functional import core
from ui_ux.dialogs import plus_icon


class EmailRow(QWidget):
    """One AI's own email: [AI drop list] [email] [trash]."""
    changed = Signal()
    remove_wanted = Signal()

    def __init__(self, ais, site, email, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.combo = QComboBox()
        for label, address in ais:
            self.combo.addItem(label, urlparse(address).netloc)
        at = self.combo.findData(site)
        if at < 0:
            self.combo.addItem(core.chatbot_name(f'https://{site}/'), site)
            at = self.combo.count() - 1
        self.combo.setCurrentIndex(at)
        self.combo.currentIndexChanged.connect(lambda _at: self.changed.emit())
        self.edit = QLineEdit(email)
        self.edit.setPlaceholderText('the address for this AI (only the address: never a password or a code)')
        self.edit.textChanged.connect(lambda _text: self.changed.emit())
        self.trash = QPushButton()
        self.trash.setIcon(QIcon(str(core.ui_picture('console_clear.png'))))
        self.trash.setIconSize(QSize(18, 18))
        self.trash.setToolTip('Remove this AI\'s own email (it then uses the primary email)')
        self.trash.clicked.connect(self.remove_wanted)
        row.addWidget(self.combo)
        row.addWidget(self.edit, 1)
        row.addWidget(self.trash)

    def pair(self):
        return self.combo.currentData(), self.edit.text().strip()


class UserSettingsDialog(QDialog):
    saved = Signal()

    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.project = project
        self.setWindowTitle('Zygote — user settings')
        self.setModal(False)
        self.setMinimumWidth(560)
        self.resize(620, 360)
        self.ais = [(one['name'], one['url']) for one in core.free_chatbots()[0]]
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addStretch(1)
        self.cancel_button = QPushButton('Cancel')
        self.save_button = QPushButton('Save')
        top.addWidget(self.cancel_button)
        top.addWidget(self.save_button)
        layout.addLayout(top)
        self.error = QLabel('')
        self.error.setObjectName('error')
        layout.addWidget(self.error)
        primary_row = QHBoxLayout()
        primary_row.addWidget(QLabel('Primary email'))
        self.primary_edit = QLineEdit(core.chatbot_email(project))
        self.primary_edit.setPlaceholderText('your address (only the address: never a password or a code)')
        self.primary_edit.setToolTip('Kept on this computer only (not in a ZIP). Used for every AI that has no email of its own below.')
        self.primary_edit.textChanged.connect(lambda _text: self.update_save_button())
        primary_row.addWidget(self.primary_edit, 1)
        layout.addLayout(primary_row)
        self.box = QGroupBox('Chatbot login emails')
        self.column = QVBoxLayout(self.box)
        self.note = QLabel('One email for each AI that needs its own. An AI that is not listed uses the primary email.')
        self.column.addWidget(self.note)
        self.rows = []
        for site, email in core.chatbot_emails().items():
            self.add_row(site, email)
        self.plus = QPushButton()
        self.plus.setIcon(plus_icon())
        self.plus.setIconSize(QSize(18, 18))
        self.plus.setFixedWidth(44)
        self.plus.setToolTip('Add an email for another AI')
        self.plus.clicked.connect(self.add_new)
        self.column.addWidget(self.plus)
        layout.addWidget(self.box)
        layout.addStretch(1)
        self.save_button.clicked.connect(self.check_and_save)
        self.cancel_button.clicked.connect(self.reject)
        self.saved_snapshot = self.snapshot()
        self.save_button.setEnabled(False)

    def add_row(self, site, email):
        row = EmailRow(self.ais, site, email)
        row.changed.connect(self.update_save_button)
        row.remove_wanted.connect(lambda row=row: self.remove_row(row))
        self.rows.append(row)
        self.column.insertWidget(len(self.rows), row)                         # after the note, before the plus

    def add_new(self):
        used = {row.combo.currentData() for row in self.rows}
        free = next((urlparse(address).netloc for _name, address in self.ais if urlparse(address).netloc not in used), urlparse(self.ais[0][1]).netloc)
        self.add_row(free, '')
        self.update_save_button()

    def remove_row(self, row):
        self.rows.remove(row)
        self.column.removeWidget(row)
        row.deleteLater()
        self.update_save_button()

    def settings(self):
        """{'primary': email, 'emails': {site: email}}: an AI with an empty email has none of its own."""
        return {'primary': self.primary_edit.text().strip(), 'emails': {site: email for site, email in (row.pair() for row in self.rows) if email}}

    def snapshot(self):
        return repr(sorted(self.settings()['emails'].items())) + self.settings()['primary']

    def update_save_button(self):
        self.save_button.setEnabled(self.snapshot() != self.saved_snapshot)

    def check(self):
        answer = self.settings()
        try:
            for email in [answer['primary']] + list(answer['emails'].values()):
                if email and not core.EMAIL_PATTERN.match(email):
                    raise core.ZygoteError(f'"{email}" is not an email address.')
            sites = [row.combo.currentData() for row in self.rows]
            if len(sites) != len(set(sites)):
                raise core.ZygoteError('An AI is listed twice: each AI has one email.')
        except core.ZygoteError as error:
            self.error.setText(str(error))
            return False
        self.error.setText('')
        return True

    def check_and_save(self):
        if not self.check():
            return
        answer = self.settings()
        core.set_chatbot_email(self.project, answer['primary'])
        core.set_chatbot_emails(answer['emails'])
        self.saved_snapshot = self.snapshot()
        self.save_button.setEnabled(False)
        self.saved.emit()
