"""Z 2.19.126.7: the run bar of a push request's review stage. A small window that stays beside the rest of Zygote (not modal) while a helper's merge is reviewed. It copies the main panel's layout: Run (the green
triangle), Stop (the red square), the launch parameters box (Z 2.19.126.8: drop a folder, the last few entries per chatbot), a gap, then Send log to <helper> and Approve. Run builds what it needs every time and starts the merged copy (one process, only by this press); Stop is the kill switch;
Send log turns yellow when a run failed, until it is pressed; Approve ends the review and asks whether to remove the review files. The window takes its helper's color. This window only asks: the review folder
and the process are functional\\merge_test.py, the stage is functional\\rebase.py, the chat is the panel."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QVBoxLayout, QWidget

from functional import core
from ui_ux.bar_icons import green_triangle, red_square


class ParamsLine(QLineEdit):
    """Z 2.19.126.8: the text of the launch parameters. A dropped file or folder writes its words here (nothing runs from the drop). Its right click is its own menu: edit, pick an earlier one, clear."""
    menu_asked = Signal(object)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if not paths:
            super().dropEvent(event)
            return
        self.setText(core.drop_words(paths[0]))
        event.acceptProposedAction()

    def contextMenuEvent(self, event):
        self.menu_asked.emit(event.globalPos())


class ParamsBox(QComboBox):
    """The launch parameters box of the run bar: an editable list of this chatbot's last few entries (the number is data). An entry whose path is not on this computer shows grey, never hidden."""

    def __init__(self, texts, parent=None):
        super().__init__(parent)
        self.texts = texts
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.line = ParamsLine(self)
        self.setLineEdit(self.line)
        self.line.setPlaceholderText(texts['run_bar_params_hint'])
        self.setToolTip(texts['run_bar_params_tip'])
        self.setMinimumWidth(260)
        self.setAcceptDrops(True)
        self.line.menu_asked.connect(self.show_menu)
        self.forgotten = []                                     # entries the person deleted this time (read by the panel)

    def set_entries(self, entries):
        """The saved entries, newest first (the text in the box stays)."""
        text = self.line.text()
        self.clear()
        for number, entry in enumerate(entries):
            self.addItem(entry)
            if core.launch_missing(entry):
                self.setItemData(number, QBrush(QColor('#8a8a8a')), Qt.ForegroundRole)
                self.setItemData(number, self.texts['run_bar_params_gone'], Qt.ToolTipRole)
        self.line.setText(text)

    def show_menu(self, where):
        menu = QMenu(self)
        edit = menu.addAction(self.texts['run_bar_params_edit'])
        pick = menu.addMenu(self.texts['run_bar_params_pick'])
        picks = [pick.addAction(self.itemText(number)) for number in range(self.count())]
        pick.setEnabled(bool(picks))
        clear = menu.addAction(self.texts['run_bar_params_clear'])
        chosen = menu.exec(where)
        if chosen is edit:
            self.line.setFocus()
            self.line.selectAll()
        elif chosen is clear:
            self.line.clear()
        elif chosen in picks:
            self.line.setText(chosen.text())

    def words(self):
        return self.line.text().strip()


class RunBar(QWidget):
    run_pressed = Signal()
    stop_pressed = Signal()
    log_pressed = Signal()
    approve_pressed = Signal()
    merge_pressed = Signal()                                   # Z 2.19.126.30: Review merge: the read-only merge window opens again
    closed = Signal()                                          # the window was closed (the request stays saved at the review stage)

    def __init__(self, name, color, parent=None):
        super().__init__(parent, Qt.Window)
        self.texts = core.chatbot_texts()
        self.color = color or core.CHATBAR_GREY
        self.setWindowTitle(self.texts['run_bar_title'].format(name=name))
        self.setStyleSheet(f'RunBar {{ background: {self.color}; }} QLabel {{ color: #ffffff; }}')
        layout = QVBoxLayout(self)
        self.status = QLabel(self.texts['run_bar_ready'].format(name=name))
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.run_button = QPushButton(self.texts['run_bar_run'])
        self.run_button.setIcon(green_triangle())
        self.run_button.setToolTip(self.texts['run_bar_run_tip'])
        self.stop_button = QPushButton(self.texts['run_bar_stop'])
        self.stop_button.setIcon(red_square())
        self.stop_button.setToolTip(self.texts['run_bar_stop_tip'])
        self.params = ParamsBox(self.texts)
        self.log_button = QPushButton(self.texts['run_bar_log'].format(name=name))
        self.approve_button = QPushButton(self.texts['run_bar_approve'])
        self.merge_button = QPushButton(self.texts['run_bar_review_merge'])
        self.merge_button.setToolTip(self.texts['run_bar_review_merge_tip'])
        for button, signal in ((self.run_button, self.run_pressed), (self.stop_button, self.stop_pressed), (self.log_button, self.log_pressed), (self.approve_button, self.approve_pressed), (self.merge_button, self.merge_pressed)):
            button.clicked.connect(signal)
        for widget in (self.run_button, self.stop_button, self.params):
            row.addWidget(widget)
        row.addSpacing(core.run_bar_look()['gap'])                 # the one standard gap (data/run_bar_look.json) before Send log
        for widget in (self.merge_button, self.log_button, self.approve_button):
            row.addWidget(widget)
        layout.addLayout(row)
        self.set_log_ready(False)

    def set_log_ready(self, ready):
        """Send log is yellow while a failed run's log has not been sent; grey otherwise. It stays until the button is pressed (nothing is sent by itself)."""
        self.log_button.setProperty('ready', 'true' if ready else 'false')
        self.log_button.style().unpolish(self.log_button)
        self.log_button.style().polish(self.log_button)

    def launch_text(self):
        """What the box holds now (empty = the merged copy opens the review project)."""
        return self.params.words()

    def set_history(self, entries):
        self.params.set_entries(entries)

    def say(self, text):
        self.status.setText(text)

    def closeEvent(self, event):
        super().closeEvent(event)
        self.closed.emit()
