"""Z 2.19.126.30: the MERGE VIEW of the push request: a read-only window that stays beside the rest of Zygote (not modal). It shows what the merge brings in from each side, so the person SEES the helper's work before the review:
three trees (what the helper brings, what stays from Main, the conflicts as they were settled) and, under them, what changes in the file that was clicked (Main's copy against the branch's). Nothing here can be edited or answered:
the one button closes it, and closing it takes the push request on to the review. Words from data\\chatbot_texts.json, colours from data\\resolver_look.json."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QSplitter, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from functional import core, rebase
from ui_ux.resolver_dialog import ResolverDialog, look_sheet


class MergeView(QDialog):
    finished_viewing = Signal()                                # the window was closed (its button, the X or Esc): the review comes next

    def __init__(self, name, report, choices, parent=None, diff_of=None, note=''):
        super().__init__(parent)
        self.texts = core.chatbot_texts()
        self.look = core.resolver_look()
        self.name = core.helper_short_name(name)
        self.diff_of = diff_of or (lambda rel: '')
        self.setWindowTitle(self.texts['merge_view_title'].format(name=self.name))
        self.setModal(False)
        self.setStyleSheet(look_sheet(self.look))
        layout = QVBoxLayout(self)
        title = QLabel(self.texts['merge_view_title'].format(name=self.name))
        font = title.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 2 if font.pointSizeF() > 0 else 20)
        title.setFont(font)
        layout.addWidget(title)
        lead = QLabel(note or self.texts['merge_view_lead'])
        lead.setWordWrap(True)
        layout.addWidget(lead)
        self.splitter = QSplitter(Qt.Vertical)
        self.splitter.setChildrenCollapsible(False)
        sides = QWidget()
        row = QHBoxLayout(sides)
        row.setContentsMargins(0, 0, 0, 0)
        self.trees = {}
        for key, names in (('branch', list(report['taken'])), ('main', list(report['kept'])), ('conflicts', sorted(report['conflicts']))):
            tree = QTreeWidget()
            tree.setHeaderLabels([self.texts['merge_view_head_' + key].format(name=self.name, count=len(names))])
            tree.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
            ResolverDialog.fill_contributions(tree, sorted(names))
            tree.itemClicked.connect(self.show_diff)
            if key == 'conflicts':
                self.say_choices(tree, choices)
            self.trees[key] = tree
            row.addWidget(tree, 1)
        self.splitter.addWidget(sides)
        self.diff = QPlainTextEdit()
        self.diff.setReadOnly(True)
        self.diff.setPlaceholderText(self.texts['merge_view_pick'])
        self.splitter.addWidget(self.diff)
        self.splitter.setStretchFactor(0, 2)
        self.splitter.setStretchFactor(1, 3)
        layout.addWidget(self.splitter, 1)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.go_button = QPushButton(self.texts['merge_view_go'])
        self.go_button.clicked.connect(self.close)
        buttons.addWidget(self.go_button)
        layout.addLayout(buttons)
        width, height = core.resolver_size()
        self.resize(width, height)

    def say_choices(self, tree, choices):
        """Each settled conflict says which side won, after its name."""
        for item in tree.findItems('*', Qt.MatchWildcard | Qt.MatchRecursive):
            rel = self.path_of(item)
            if rel:
                item.setText(0, f"{item.text(0)}  ({self.texts['merge_view_chose_' + (choices.get(rel) or rebase.MAIN)]})")

    def path_of(self, item):
        """The file name of a clicked row ('' for a folder row)."""
        if item.childCount():
            return ''
        return item.toolTip(0)

    def show_diff(self, item, _column=0):
        rel = self.path_of(item)
        if not rel:
            return
        text = self.diff_of(rel)
        self.diff.setPlainText(text if text else self.texts['merge_view_binary'])

    def closeEvent(self, event):
        self.finished_viewing.emit()
        super().closeEvent(event)
