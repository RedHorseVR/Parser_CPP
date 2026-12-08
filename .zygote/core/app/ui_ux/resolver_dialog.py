"""Z 2.19.126: the conflict resolver of the push request, a window that stays open beside the rest of Zygote (not modal). Z 2.19.126.2: the layout of the first test round.
Top half, CONFLICTS (a big bold title, its sentence under it, and on the same line a three-position switch: left = all Main, right = all <helper>'s, the middle = mixed, looks disabled): a tree of the files both sides
changed, grouped by folder, under a header bar (Conflicted files | Main | <helper>'s branch). Every file has a Main and a Branch circle in the middle of its column; a folder row has the same two circles and sets every file inside it
(a folder whose files differ shows neither); a collapsed folder says how many conflicts it holds.
Bottom half, CONTRIBUTIONS (the same big title): the clean changes that come in on their own, two columns side by side (Main's contributions | <helper>'s contributions), each grouped by folder: read only.
A bar between the halves slides. Confirm waits until every conflict has a choice. Words come from data\\chatbot_texts.json, colours from data\\resolver_look.json. The merge itself is functional\\rebase.py: this window only asks."""
import functools

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QRadioButton, QSplitter, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from functional import core, rebase

SIDE_WIDTH = 170                                               # the width of the Main and the Branch column (the master buttons above them are the same)


def look_sheet(look):
    """One style sheet for the whole window: every line, ring and bar is light grey or white; the buttons and the header bars have a light fill with black text."""
    return (f"QDialog {{ color: {look['text']}; }} QLabel {{ color: {look['text']}; }} "
            f"QTreeWidget {{ color: {look['text']}; border: 1px solid {look['border']}; }} QTreeWidget::item {{ padding: 2px; }} "
            f"QHeaderView::section {{ background: {look['button_fill']}; color: {look['button_text']}; border: 1px solid {look['border']}; padding: 4px; font-weight: bold; }} "
            f"QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; border: 2px solid {look['ring']}; background: transparent; }} "
            f"QRadioButton::indicator:checked {{ background: {look['fill']}; }} "
            f"QPushButton {{ color: {look['button_text']}; background: {look['button_fill']}; border: 1px solid {look['border']}; border-radius: 3px; padding: 3px 8px; }} QPushButton:disabled {{ color: #555555; background: #9a9a9a; border-color: #6a6a6a; }} "
            f"QScrollBar:vertical {{ background: {look['scroll_track']}; width: 14px; }} QScrollBar::handle:vertical {{ background: {look['scroll_handle']}; min-height: 24px; border-radius: 5px; }} "
            f"QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }} "
            f"QSplitter::handle {{ background: {look['splitter']}; }} QSplitter::handle:vertical {{ height: 14px; }}")


class SideSwitch(QWidget):
    """The three-position switch: left = all Main, right = all of the helper's, the middle = mixed (the files differ: it looks disabled). A press on its left half picks Main, on its right half the helper's."""
    picked = Signal(str)

    def __init__(self, look):
        super().__init__()
        self.look = look
        self.state = 'mixed'
        self.setFixedSize(84, 26)
        self.setCursor(Qt.PointingHandCursor)

    def set_state(self, state):
        if state != self.state:
            self.state = state
            self.update()

    def mousePressEvent(self, event):
        self.picked.emit(rebase.MAIN if event.position().x() < self.width() / 2 else rebase.BRANCH)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor(self.look['border']), 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRectF(1, 1, self.width() - 2, self.height() - 2), 12, 12)
        size = self.height() - 8
        at = {'main': 4, 'mixed': (self.width() - size) / 2, 'branch': self.width() - size - 4}[self.state]
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor('#8a8a8a' if self.state == 'mixed' else self.look['fill']))      # mixed: grey, in the middle: looks disabled
        painter.drawEllipse(QRectF(at, 4, size, size))


def centred(radio):
    """A circle in the middle of its column."""
    box = QWidget()
    layout = QHBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(radio, 0, Qt.AlignCenter)
    return box


class ResolverDialog(QDialog):
    answered = Signal(dict)                                    # Confirm: {name: 'main' | 'branch'}
    left = Signal()                                            # Not now (or the window closed): nothing is chosen, the push request stays saved

    def __init__(self, name, conflicts, parent=None, choices=None, contributions=None):
        super().__init__(parent)
        self.texts = core.chatbot_texts()
        self.look = core.resolver_look()
        self.name = core.helper_short_name(name)
        self.setWindowTitle(self.texts['rebase_resolver_title'].format(name=name))
        self.setModal(False)                                   # Z 2.19.126: the person can look at files, open another chat and ask questions while this is open
        self.setStyleSheet(look_sheet(self.look))
        self.groups, self.mains, self.branches = {}, {}, {}
        self.folders = {}                                      # folder path -> {'item', 'main', 'branch', 'name'}
        self.conflicts = list(conflicts)
        self.cluster = list((contributions or {}).get('cluster') or [])        # Z 2.19.126.3: the release cluster files that differ; one line says they are rebuilt, not chosen
        self.tints, self.tree_expanded = core.resolver_tree_look()                    # Z 2.19.126.13: two alternating tints per top-level folder, opens collapsed (data/resolver_layout.json)
        names = {rel.split('/')[0] for rel in self.conflicts} | {rel.split('/')[0] for side in (rebase.MAIN, rebase.BRANCH) for rel in ((contributions or {}).get(side) or [])}
        self.tint_order = {name: place for place, name in enumerate(sorted(names))}     # the same folder has the same tint in all three trees
        layout = QVBoxLayout(self)
        self.splitter = QSplitter(Qt.Vertical)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.conflicts_half(choices or {}))
        self.splitter.addWidget(self.contributions_half(contributions or {}))
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        layout.addWidget(self.splitter, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.confirm_button = QPushButton(self.texts['rebase_resolver_confirm'])
        self.confirm_button.clicked.connect(self.confirmed)
        cancel = QPushButton(self.texts['rebase_resolver_cancel'])
        cancel.clicked.connect(self.close)
        row.addWidget(self.confirm_button)
        row.addWidget(cancel)
        layout.addLayout(row)
        width, height = core.resolver_size()
        room = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        self.resize(min(width, room.width()), min(height, room.height()))                  # Z 2.19.126.11: tall enough for both halves, never taller than the screen
        self.splitter.setSizes([round(1000 * core.resolver_layout()), 1000])        # Z 2.19.126.7: opens with the conflicts half at one third of the contributions half (data/resolver_layout.json); the bar still slides
        self.refresh()

    # ---- titles ----------------------------------------------------------------------------------------------------------
    def title_label(self, key):
        """The big bold title of a half: twice the size of the other text."""
        label = QLabel(self.texts[key])
        font = label.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() * 2 if font.pointSizeF() > 0 else 20)
        label.setFont(font)
        return label

    def tree_with_header(self, labels):
        """A tree with a real header bar (light fill, black words, one title per column)."""
        tree = QTreeWidget()
        tree.setColumnCount(len(labels))
        tree.setHeaderLabels(labels)
        tree.setHeaderHidden(False)
        tree.setRootIsDecorated(True)
        tree.setSelectionMode(QAbstractItemView.NoSelection)
        tree.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)      # a bar the person can see
        tree.setFrameShape(QFrame.StyledPanel)
        return tree

    # ---- the top half ----------------------------------------------------------------------------------------------------
    def conflicts_half(self, choices):
        half = QWidget()
        layout = QVBoxLayout(half)
        layout.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        words = QVBoxLayout()
        words.setSpacing(2)
        words.addWidget(self.title_label('rebase_resolver_conflicts'))
        lead = QLabel(self.texts['rebase_resolver_lead'])
        lead.setWordWrap(True)
        words.addWidget(lead)
        top.addLayout(words, 1)
        top.addWidget(QLabel(self.texts['rebase_resolver_use_main']), 0, Qt.AlignVCenter)
        self.switch = SideSwitch(self.look)
        self.switch.picked.connect(self.choose_all)
        top.addWidget(self.switch, 0, Qt.AlignVCenter)
        top.addWidget(QLabel(self.texts['rebase_resolver_use_branch'].format(name=self.name)), 0, Qt.AlignVCenter)
        layout.addLayout(top)
        self.tree = self.tree_with_header([self.texts['rebase_resolver_file'], self.texts['rebase_resolver_main'], self.texts['rebase_resolver_branch'].format(name=self.name)])
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, header.ResizeMode.Stretch)
        for column in (1, 2):
            header.setSectionResizeMode(column, header.ResizeMode.Fixed)
            self.tree.setColumnWidth(column, SIDE_WIDTH)
            self.tree.headerItem().setTextAlignment(column, Qt.AlignCenter)
        self.tree.itemCollapsed.connect(self.folder_text)
        self.tree.itemExpanded.connect(self.folder_text)
        for rel in self.conflicts:
            self.add_conflict(rel, choices.get(rel))
        self.look_of_trees()
        layout.addWidget(self.tree, 1)
        return half

    def look_of_trees(self):
        """Z 2.19.126.13: the conflicts tree opens as the data says (collapsed) and its top-level folders alternate two tints."""
        self.tree.expandAll() if self.tree_expanded else self.tree.collapseAll()
        self.tint_tree(self.tree)
        self.folder_text()

    def tint_tree(self, tree):
        """Every row under a top-level folder takes that folder's tint (the same folder has the same tint in all three trees)."""
        root = tree.invisibleRootItem()
        for index in range(root.childCount()):
            top = root.child(index)
            self.tint_rows(top, QBrush(QColor(*self.tints[self.tint_order[top.text(0).split('  (')[0]] % 2])))

    def tint_rows(self, item, brush):
        for column in range(item.columnCount()):
            item.setBackground(column, brush)
        for index in range(item.childCount()):
            self.tint_rows(item.child(index), brush)

    def folder_item(self, path):
        """The tree row of a folder (made with its parents the first time it is needed)."""
        if path in self.folders:
            return self.folders[path]['item']
        parent_path, _slash, last = path.rpartition('/')
        parent = self.folder_item(parent_path) if parent_path else self.tree.invisibleRootItem()
        item = QTreeWidgetItem(parent, [last])
        main, branch = QRadioButton(), QRadioButton()
        for one in (main, branch):
            one.setAutoExclusive(False)
        main.clicked.connect(functools.partial(self.folder_pick, path, rebase.MAIN))
        branch.clicked.connect(functools.partial(self.folder_pick, path, rebase.BRANCH))
        self.tree.setItemWidget(item, 1, centred(main))
        self.tree.setItemWidget(item, 2, centred(branch))
        self.folders[path] = {'item': item, 'main': main, 'branch': branch, 'name': last}
        return item

    def add_conflict(self, rel, before):
        folder, _slash, last = rel.rpartition('/')
        parent = self.folder_item(folder) if folder else self.tree.invisibleRootItem()
        item = QTreeWidgetItem(parent, [last])
        item.setToolTip(0, rel)
        main, branch = QRadioButton(), QRadioButton()
        group = QButtonGroup(self)
        group.addButton(main)
        group.addButton(branch)
        group.buttonClicked.connect(self.refresh)
        self.tree.setItemWidget(item, 1, centred(main))
        self.tree.setItemWidget(item, 2, centred(branch))
        self.groups[rel], self.mains[rel], self.branches[rel] = group, main, branch
        main.setChecked(before == rebase.MAIN)
        branch.setChecked(before == rebase.BRANCH)

    def files_under(self, path):
        return [rel for rel in self.conflicts if rel.startswith(path + '/')]

    def folder_pick(self, path, side, _checked=False):
        """A press on a folder's circle: every conflict inside takes this side (a later press on one file still changes that file)."""
        for rel in self.files_under(path):
            (self.mains if side == rebase.MAIN else self.branches)[rel].setChecked(True)
        self.refresh()

    def folder_text(self, *_):
        """A collapsed folder says how many conflicts it holds; an open one shows its files."""
        for path, one in self.folders.items():
            count = len(self.files_under(path))
            one['item'].setText(0, one['name'] if one['item'].isExpanded() else f"{one['name']}  ({count})")

    # ---- the bottom half -------------------------------------------------------------------------------------------------
    def contributions_half(self, contributions):
        """The same big title, its sentence, and two columns side by side: what Main brings and what the helper brings (each under its own header bar, grouped by folder)."""
        half = QWidget()
        layout = QVBoxLayout(half)
        layout.setContentsMargins(0, 14, 0, 0)                 # a clear gap under the sliding bar
        layout.addWidget(self.title_label('rebase_resolver_contributions'))
        layout.addWidget(QLabel(self.texts['rebase_resolver_contrib_lead']))
        sides = QHBoxLayout()
        self.contrib_trees = {}
        for side, key in ((rebase.MAIN, 'rebase_resolver_contrib_main'), (rebase.BRANCH, 'rebase_resolver_contrib_branch')):
            tree = self.tree_with_header([self.texts[key].format(name=self.name)])
            tree.header().setStretchLastSection(True)
            self.fill_contributions(tree, sorted(contributions.get(side) or []))
            tree.expandAll() if self.tree_expanded else tree.collapseAll()
            self.tint_tree(tree)
            self.contrib_trees[side] = tree
            sides.addWidget(tree, 1)
        layout.addLayout(sides, 1)
        return half

    @staticmethod
    def fill_contributions(tree, names):
        made = {}
        for rel in names:
            folder, _slash, last = rel.rpartition('/')
            parent = tree.invisibleRootItem()
            path = ''
            for part in [one for one in folder.split('/') if one]:
                path = f'{path}/{part}'
                if path not in made:
                    made[path] = QTreeWidgetItem(parent, [part])
                parent = made[path]
            QTreeWidgetItem(parent, [last]).setToolTip(0, rel)
        tree.expandAll()

    # ---- choices ---------------------------------------------------------------------------------------------------------
    def choose_all(self, side, _checked=False):
        """The switch (or a test): every conflict gets this side (a later click on one row still changes that row)."""
        for rel in self.groups:
            (self.mains if side == rebase.MAIN else self.branches)[rel].setChecked(True)
        self.refresh()

    def choices(self):
        """{name: 'main' | 'branch'} for the files that have a choice."""
        found = {}
        for rel in self.groups:
            if self.mains[rel].isChecked():
                found[rel] = rebase.MAIN
            elif self.branches[rel].isChecked():
                found[rel] = rebase.BRANCH
        return found

    def refresh(self, *_):
        """Confirm is dark until every file has a choice; a folder's circles and the switch show what the files say (nothing / the middle when they differ)."""
        chosen = self.choices()
        self.confirm_button.setEnabled(len(chosen) == len(self.groups))
        for path, one in self.folders.items():
            sides = {chosen.get(rel) for rel in self.files_under(path)}
            one['main'].setChecked(sides == {rebase.MAIN})
            one['branch'].setChecked(sides == {rebase.BRANCH})
        every = set(chosen.values()) if len(chosen) == len(self.groups) and self.groups else set()
        self.switch.set_state(rebase.MAIN if every == {rebase.MAIN} else (rebase.BRANCH if every == {rebase.BRANCH} else 'mixed'))
        self.folder_text()

    def confirmed(self):
        self.answered.emit(self.choices())
        self.accept()

    def closeEvent(self, event):
        """Not now, or the window's own close: nothing is chosen (Confirm has its own way out)."""
        if self.result() != QDialog.Accepted:
            self.left.emit()
        super().closeEvent(event)
