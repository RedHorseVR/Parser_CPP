"""Settings > Developer settings…: Z 2.19.101 (it was User settings in 2.19.100; VFlow calls the same panel Developer settings). What belongs to the DEVELOPER, top to bottom:
the License block (it moved here from Zygote settings: developer and organization with a copyright tick each, the year, the license list with Browse…/Open, and the copyright line it
will write, shown live), the primary email, and "Chatbot login emails": a table of accounts, ONE row for each AI. The table does not have to match the chatbots the project uses.
The primary chatbot's AI always has its row (filled with the primary email, not removable). A row keeps what it holds until the right-click "Use primary email" puts the primary email
back: a changed primary email never overwrites a login email set on purpose. The emails are kept in this computer's Zygote settings (core.save_setting), never in a project's record,
so no ZIP carries them; the license record is the project's own (it travels with it). Cancel writes nothing. Not modal; never reused after it closes."""
from urllib.parse import urlparse

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QComboBox, QDialog, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget

from functional import core
from ui_ux.dialogs import LicenseSection, plus_icon

USE_PRIMARY_EMAIL = 'Use primary email'


class EmailRow(QWidget):
    """One AI's login email: [AI drop list] [email] [trash]. The email box has the right-click item "Use primary email"."""
    changed = Signal()
    remove_wanted = Signal()
    primary_wanted = Signal()

    def __init__(self, ais, site, email, removable=True, parent=None):
        super().__init__(parent)
        self.ais = ais
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.combo = QComboBox()
        self.set_choices(ais, site)
        self.combo.currentIndexChanged.connect(self.notify)
        self.edit = QLineEdit(email)
        self.edit.setPlaceholderText('the address for this AI (only the address: never a password or a code)')
        self.edit.textChanged.connect(self.notify)
        self.edit.setContextMenuPolicy(Qt.CustomContextMenu)
        self.edit.customContextMenuRequested.connect(self.edit_menu)
        self.trash = QPushButton()
        self.trash.setIcon(QIcon(str(core.ui_picture('console_clear.png'))))
        self.trash.setIconSize(QSize(18, 18))
        self.trash.setToolTip('Remove this AI\'s login email' if removable else 'The primary chatbot always has its row')
        self.trash.setEnabled(removable)
        self.trash.clicked.connect(self.remove_wanted)
        self.removable = removable
        self.combo.setEnabled(removable)                                      # the primary chatbot's row keeps its AI
        row.addWidget(self.combo)
        row.addWidget(self.edit, 1)
        row.addWidget(self.trash)

    def notify(self, *_):
        self.changed.emit()

    def set_choices(self, ais, site=None):
        """The AIs this row can show: its own and the ones no other row has (so no AI can be listed twice). Its own stays chosen."""
        site = site if site is not None else self.site()
        self.combo.blockSignals(True)
        self.combo.clear()
        for label, address in ais:
            self.combo.addItem(label, urlparse(address).netloc)
        at = self.combo.findData(site)
        if at < 0:
            self.combo.addItem(core.chatbot_name(f'https://{site}/'), site)
            at = self.combo.count() - 1
        self.combo.setCurrentIndex(at)
        self.combo.blockSignals(False)

    def site(self):
        return self.combo.currentData()

    def edit_menu(self, where):
        menu = self.edit.createStandardContextMenu()
        menu.addSeparator()
        menu.addAction(USE_PRIMARY_EMAIL, self.primary_wanted.emit)
        menu.exec(self.edit.mapToGlobal(where))

    def pair(self):
        return self.site(), self.edit.text().strip()


class DeveloperSettingsDialog(QDialog):
    saved = Signal()

    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.project = project
        self.setWindowTitle('Developer settings')
        self.setModal(False)
        self.setMinimumWidth(600)
        self.resize(660, 640)
        self.ais = [(one['name'], one['url']) for one in core.free_chatbots()[0]]
        outer = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addStretch(1)
        self.cancel_button = QPushButton('Cancel')
        self.save_button = QPushButton('Save')
        top.addWidget(self.cancel_button)
        top.addWidget(self.save_button)
        outer.addLayout(top)
        self.error = QLabel('')
        self.error.setObjectName('error')
        outer.addWidget(self.error)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body_widget = QWidget()
        layout = QVBoxLayout(body_widget)
        scroll.setWidget(body_widget)
        outer.addWidget(scroll, 1)
        self.license_section = LicenseSection(project)                       # first: the license of the developer's own project (Zygote's own copyright is fixed in the core)
        self.license_section.changed.connect(self.update_save_button)
        layout.addWidget(self.license_section)
        primary_row = QHBoxLayout()
        primary_row.addWidget(QLabel('Primary email'))
        self.primary_edit = QLineEdit(core.chatbot_email(project))
        self.primary_edit.setPlaceholderText('your address (only the address: never a password or a code)')
        self.primary_edit.setToolTip('The project\'s contact address. Kept on this computer only (not in a ZIP).')
        self.primary_edit.textChanged.connect(lambda _text: self.update_save_button())
        primary_row.addWidget(self.primary_edit, 1)
        layout.addLayout(primary_row)
        self.box = QGroupBox('Chatbot login emails')
        self.column = QVBoxLayout(self.box)
        self.note = QLabel('The email you sign in with, one for each AI. Each starts as the primary email; type over it, or right-click and pick "Use primary email" to put it back.')
        self.note.setWordWrap(True)
        self.column.addWidget(self.note)
        self.rows = []
        self.primary_site = self.site_of_primary()
        stored = core.chatbot_emails()
        if self.primary_site and self.primary_site not in stored:
            self.add_row(self.primary_site, self.primary_edit.text().strip(), removable=False)         # the primary chatbot's AI always has its row
        for site, email in stored.items():
            self.add_row(site, email, removable=site != self.primary_site)
        self.plus = QPushButton()
        self.plus.setIcon(plus_icon())
        self.plus.setIconSize(QSize(18, 18))
        self.plus.setFixedWidth(44)
        self.plus.setToolTip('Add an email for another AI')
        self.plus.clicked.connect(self.add_new)
        self.column.addWidget(self.plus)
        layout.addWidget(self.box)
        layout.addStretch(1)
        self.refresh_choices()
        self.save_button.clicked.connect(self.check_and_save)
        self.cancel_button.clicked.connect(self.reject)
        self.saved_snapshot = self.snapshot()
        self.save_button.setEnabled(False)

    def site_of_primary(self):
        """The site of the project's primary chatbot ('' when the project has none)."""
        line = next((one for one in core.chatbots(self.project) if one['on']), None)
        return urlparse(line['url']).netloc if line else ''

    def add_row(self, site, email, removable=True):
        row = EmailRow(self.ais, site, email, removable=removable)
        row.changed.connect(self.update_save_button)
        row.remove_wanted.connect(lambda row=row: self.remove_row(row))
        row.primary_wanted.connect(lambda row=row: self.use_primary(row))
        self.rows.append(row)
        self.column.insertWidget(len(self.rows), row)                         # after the note, before the plus

    def use_primary(self, row):
        """The right-click item: this row holds the primary email again."""
        row.edit.setText(self.primary_edit.text().strip())

    def free_ais(self):
        used = {row.site() for row in self.rows}
        return [(label, address) for label, address in self.ais if urlparse(address).netloc not in used]

    def refresh_choices(self):
        """Each row's drop list: its own AI and the AIs no other row has. The plus is off when every AI has a row."""
        used = {row.site() for row in self.rows}
        for row in self.rows:
            row.set_choices([(label, address) for label, address in self.ais if urlparse(address).netloc not in used or urlparse(address).netloc == row.site()], row.site())
        self.plus.setEnabled(bool(self.free_ais()))

    def add_new(self):
        free = self.free_ais()
        if not free:
            return
        self.add_row(urlparse(free[0][1]).netloc, self.primary_edit.text().strip())      # a new row starts as the primary email
        self.refresh_choices()
        self.update_save_button()

    def remove_row(self, row):
        self.rows.remove(row)
        self.column.removeWidget(row)
        row.deleteLater()
        self.refresh_choices()
        self.update_save_button()

    def settings(self):
        """{'primary': email, 'emails': {site: email}}: an AI with an empty email has none of its own (it uses the primary at the moment of use)."""
        return {'primary': self.primary_edit.text().strip(), 'emails': {site: email for site, email in (row.pair() for row in self.rows) if email}}

    def snapshot(self):
        answer = self.settings()
        return repr(sorted(answer['emails'].items())) + answer['primary'] + repr(sorted(self.license_section.record().items())) + self.license_section.fields.pending

    def update_save_button(self):
        self.save_button.setEnabled(self.snapshot() != self.saved_snapshot)

    def check(self):
        answer = self.settings()
        try:
            for email in [answer['primary']] + list(answer['emails'].values()):
                if email and not core.EMAIL_PATTERN.match(email):
                    raise core.ZygoteError(f'"{email}" is not an email address.')
            sites = [row.site() for row in self.rows]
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
        try:
            said = self.license_section.save()                                  # '' = the license was not touched; None = the person said No to replacing LICENSE
        except core.ZygoteError as error:
            self.error.setText(str(error))
            return
        core.set_chatbot_email(self.project, answer['primary'])
        core.set_chatbot_emails(answer['emails'])
        self.license_said = said or ''
        self.saved_snapshot = self.snapshot()
        self.save_button.setEnabled(False)
        self.saved.emit()
