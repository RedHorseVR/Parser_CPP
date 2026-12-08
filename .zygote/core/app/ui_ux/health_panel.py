"""Z 2.19.126.32: the health check's panel: one list of what the project needs (the ones the Python lacks are ticked), the Python named, the choices (use a Python that has it all, add the
missing pieces, make the project's own environment) and ONE Install button. Nothing starts until Install is pressed; pip runs once, waited for. Words: data/health.json."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QRadioButton, QVBoxLayout

from functional import health
from functional.core import ZygoteError


class HealthPanel(QDialog):
    """Accepted when the choice was carried out; rejected by Not now. A failure is shown in the panel (pip's own lines) and the panel stays open."""

    def __init__(self, project, report, parent=None):
        super().__init__(parent)
        self.project = project
        self.report = report
        self.words = health.data()['words']
        self.setWindowTitle(self.words['title'])
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        self.lead = QLabel(self.words['lead'])
        self.lead.setWordWrap(True)
        layout.addWidget(self.lead)
        self.python_line = QLabel(self.words['python'].format(python=report['python']))
        self.python_line.setWordWrap(True)
        layout.addWidget(self.python_line)
        self.rows = QListWidget()
        layout.addWidget(self.rows)
        for one in report['rows']:
            self.rows.addItem(self.item_for(one))
        self.notes = QLabel('\n'.join(report['notes']))
        self.notes.setWordWrap(True)
        self.notes.setVisible(bool(report['notes']))
        layout.addWidget(self.notes)
        self.radios = []
        for choice in report['choices']:
            radio = QRadioButton(choice['text'])
            radio.setProperty('choice', choice['key'])
            radio.setChecked(not self.radios)
            self.radios.append(radio)
            layout.addWidget(radio)
        self.status = QLabel('')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.install_button = QPushButton(self.words['install'])
        self.install_button.clicked.connect(self.install)
        self.not_now_button = QPushButton(self.words['not_now'])
        self.not_now_button.clicked.connect(self.reject)
        self.go_on_button = QPushButton(self.words['go_on'])                    # Z 2.19.126.36: shown only after a package could not be collected: the person goes on without it, or stops (Not now)
        self.go_on_button.clicked.connect(self.accept)
        self.go_on_button.setVisible(False)
        buttons.addWidget(self.install_button)
        buttons.addWidget(self.go_on_button)
        buttons.addWidget(self.not_now_button)
        layout.addLayout(buttons)

    def item_for(self, row):
        """One row of the list: ticked and changeable when something must be done for it, ticked and fixed when it is already fine."""
        state = row['state']
        text = f'{row["name"]}{row["pin"]}: ' + self.words[state].format(have=row['have'], pin=row['pin'] or 'any version') + (f'  [{row["why"]}]' if row['why'] else '')      # Z 2.19.126.36: where the line came from (file and project)
        item = QListWidgetItem(text)
        item.setData(Qt.UserRole, row['name'])
        item.setCheckState(Qt.Unchecked if state == 'skipped' else Qt.Checked)
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable if state not in ('ok', 'skipped') else (item.flags() & ~Qt.ItemIsEnabled) | Qt.ItemIsUserCheckable)
        return item

    def ticked(self):
        """The names of the rows left ticked that still need something."""
        found = []
        for index in range(self.rows.count()):
            item = self.rows.item(index)
            if item.checkState() == Qt.Checked and item.flags() & Qt.ItemIsEnabled:
                found.append(item.data(Qt.UserRole))
        return found

    def chosen(self):
        for radio in self.radios:
            if radio.isChecked():
                return radio.property('choice')
        return None

    def install(self):
        """The Install button: carry out the chosen way, once. The panel closes on success; a failure stays in the panel."""
        names = self.ticked()
        key = self.chosen()
        if key is None or (key != 'use' and not names):
            self.status.setText(self.words['nothing'])
            return
        self.install_button.setEnabled(False)
        self.status.setText(self.words['working'])
        QApplication.processEvents()
        try:
            line = health.apply(self.project, self.report, key, names)
        except ZygoteError as error:
            self.status.setText(str(error))
            self.install_button.setEnabled(True)
            return
        problems = self.problems()
        if problems:
            self.status.setText(problems)
            self.install_button.setEnabled(True)
            self.go_on_button.setVisible(True)
            return
        self.status.setText(self.words['done'].format(line=line))
        self.accept()

    def problems(self):
        """Z 2.19.126.36: what is left after Install, in words: each package that could not be collected (named, with pip's own last lines), and a package pip put where the check does not read (both folders)."""
        found = [self.words['not_collected'].format(name=name, lines=lines) for name, lines in self.report.get('failed') or []]
        unread = self.report.get('unread')
        if unread:
            found.append(self.words['unread'].format(names=', '.join(unread[0]), python=self.report['python'], pip=', '.join(unread[1]) or 'no folder', read=', '.join(unread[2]) or 'no folder'))
        return '\n\n'.join(found)
