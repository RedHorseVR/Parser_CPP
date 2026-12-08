"""Language editor (Z 2.19.126.24): the .lang files of .zygote\\languages as a tree, so a runner (or any other entry) is added in a window and not in a text editor.

A smaller cousin of VFlow's language key editor. Each block of the open file is a drawer (`[RUNNERS-WIN11]`, `[CHECKERS]`, a block nobody has thought of yet), its entries are the lines under it. The editor knows no block by name:
any block in any file is shown and kept, so a new block or entry needs no change in the code. The language drop list is the names of the files in the folder; Save writes the open file; Save As writes it under
another name (a new language: copy one and edit it), after a warning when that name is taken. Save is on only while there are changes. No colors of its own: the window takes the project's theme. NOT modal.
Z 2.19.126.25: the baseline blocks (app/data/language_blocks.json) are bold in the theme's bright color, always show a chevron, are never deleted, moved or renamed; a block of one system (RUNNERS-WIN11) is made by right-click on a heading
(Create OS-specific), is bold in the theme's teal, and is deleted after a question when it has lines. A block with no line carries one blank line (so it can be clicked into; it is not saved). Single lines are deleted without a question:
Save is the guard. A line is moved by dragging it (within its block or into another); a press on an unselected line and a drag selects lines instead (shift extends); a press and release on a selected line clears the selection.
Every change is an event of the tree (no timer, no watching of the folder): after a save the window says `saved`, and the open Project settings reloads its runner list."""
import functools
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QBrush, QColor, QFont, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QHBoxLayout, QInputDialog, QLabel, QMainWindow, QMenu, QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from functional import languages
from functional.core import ZygoteError
from ui_ux.theme import Theme


class LineTree(QTreeWidget):
    """The tree of the editor. Blocks are the top level, lines hang under them and only there. Mouse rules (Luis, 2026-12-05): press on an UNSELECTED line and drag = select lines (shift extends);
    press on an ALREADY SELECTED line and drag = move the selection; press and release on a selected line without moving = the selection is cleared. A line is dropped between lines (above or below one) or on a block
    heading (it goes to the end of that block); never on a line (no nesting) and never between blocks. Headings are not dragged."""
    dropping = Signal()                                                                  # a drop is about to change the tree
    dropped = Signal()                                                                   # ... and it has

    def __init__(self):
        super().__init__()
        self.press_pos = None
        self.pressed_selected = False
        self.moved = False

    def mousePressEvent(self, event):
        self.press_pos = event.position().toPoint()
        self.pressed_selected = False
        self.moved = False
        item = self.itemAt(self.press_pos)
        plain = event.button() == Qt.LeftButton and not (event.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier))
        if plain and item is not None and item.parent() is not None:
            if item.isSelected():
                self.pressed_selected = True                                             # the drag stays on: this press may start a move
            else:
                self.setDragEnabled(False)                                               # no drag: the drag selects
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.press_pos is not None and (event.position().toPoint() - self.press_pos).manhattanLength() > QApplication.startDragDistance():
            self.moved = True
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self.setDragEnabled(True)
        was_selected = self.pressed_selected
        self.pressed_selected = False
        super().mouseReleaseEvent(event)
        if was_selected and not self.moved and event.button() == Qt.LeftButton:
            self.clearSelection()

    def drop_allowed(self, target, position):
        """Only between lines or on a heading."""
        if target is None:
            return False
        if target.parent() is None:
            return position == QAbstractItemView.OnItem
        return position in (QAbstractItemView.AboveItem, QAbstractItemView.BelowItem)

    def dropEvent(self, event):
        if not self.drop_allowed(self.itemAt(event.position().toPoint()), self.dropIndicatorPosition()):
            event.ignore()
            return
        self.dropping.emit()
        super().dropEvent(event)
        self.dropped.emit()


class LanguageEditor(QMainWindow):
    saved = Signal(str)                                                        # a file was written: the language's name

    def __init__(self, project, language='', parent=None):
        super().__init__(parent)
        self.project = Path(project)
        self.setWindowTitle('Zygote — language editor')
        self.resize(560, 720)
        self.language = ''                                                     # the file open now ('' = none)
        self.saved_blocks = {}                                                 # what the file holds on disk: dirty = the tree differs from it
        self.shown = {}                                                        # the tree as it was after the last change (the undo history keeps the one before)
        self.undo_stack = []
        self.redo_stack = []
        self.loading = False                                                   # True while the tree is being filled: no change is noted
        center = QWidget()
        column = QVBoxLayout(center)
        top = QHBoxLayout()
        top.addWidget(QLabel('Language:'))
        self.language_box = QComboBox()
        self.language_box.setToolTip('The languages: the .lang files in .zygote\\languages. Pick one to edit it; Save As makes a new one.')
        top.addWidget(self.language_box, 1)
        self.save_button = QPushButton('Save')
        self.save_as_button = QPushButton('Save As…')
        top.addWidget(self.save_button)
        top.addWidget(self.save_as_button)
        column.addLayout(top)
        self.tree = LineTree()
        self.tree.setHeaderHidden(True)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setDragEnabled(True)
        self.tree.setAcceptDrops(True)
        self.tree.setDragDropMode(QAbstractItemView.InternalMove)
        self.tree.setDefaultDropAction(Qt.MoveAction)
        self.tree.setDropIndicatorShown(True)
        self.before_drop = None
        self.tree.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        column.addWidget(self.tree, 1)
        self.status = QLabel('')
        self.status.setObjectName('error')
        self.status.setWordWrap(True)
        column.addWidget(self.status)
        self.setCentralWidget(center)
        self.actions = {}
        self.build_menus()
        self.language_box.currentIndexChanged.connect(self.language_picked)
        self.save_button.clicked.connect(self.save_pressed)
        self.save_as_button.clicked.connect(self.save_as)
        self.tree.itemChanged.connect(self.item_changed)
        self.tree.itemSelectionChanged.connect(self.update_actions)
        self.tree.customContextMenuRequested.connect(self.show_menu)
        self.tree.dropping.connect(self.drop_starts)
        self.tree.dropped.connect(self.drop_done)
        self.fill_languages(language)
        self.update_state()

    # ---- menus ---------------------------------------------------------------------------------------------------------------
    def make_action(self, key, text, call, shortcut=None):
        action = QAction(text, self)
        if shortcut:
            action.setShortcut(shortcut)
        action.triggered.connect(call)
        self.actions[key] = action
        return action

    def build_menus(self):
        bar = self.menuBar()
        file_menu = bar.addMenu('File')
        file_menu.addAction(self.make_action('save', 'Save', self.save_pressed, QKeySequence.Save))
        file_menu.addAction(self.make_action('save_as', 'Save As…', self.save_as))
        file_menu.addSeparator()
        file_menu.addAction(self.make_action('close', 'Close', self.close))
        edit_menu = bar.addMenu('Edit')
        self.edit_menu = edit_menu
        for key, text, call, shortcut in self.edit_items():
            if key is None:
                edit_menu.addSeparator()
            else:
                edit_menu.addAction(self.make_action(key, text, call, shortcut))
        view_menu = bar.addMenu('View')
        view_menu.addAction(self.make_action('collapse', 'Collapse all', functools.partial(self.fold_all, False)))
        view_menu.addAction(self.make_action('expand', 'Expand all', functools.partial(self.fold_all, True)))

    def edit_items(self):
        """(key, text, call, shortcut) of the Edit menu, which is also the right-click menu; key None is a divider."""
        return [('undo', 'Undo', self.undo, QKeySequence.Undo), ('redo', 'Redo', self.redo, QKeySequence.Redo), (None, '', None, None),
                ('cut', 'Cut', self.cut_lines, QKeySequence.Cut), ('copy', 'Copy', self.copy_lines, QKeySequence.Copy), ('paste', 'Paste', self.paste_lines, QKeySequence.Paste),
                (None, '', None, None),
                ('insert', 'Insert line', self.insert_line, None), ('add_block', 'Add block…', self.add_block, None), ('delete', 'Delete', self.delete_items, QKeySequence.Delete),
                (None, '', None, None),
                ('up', 'Move up', functools.partial(self.move, -1), None), ('down', 'Move down', functools.partial(self.move, 1), None)]

    def show_menu(self, where):
        """The right-click menu: the Edit menu, and on a heading Create OS-specific (Win 11 / Mac OS / Linux), which makes <BASE>-<SYSTEM WORD>."""
        self.update_actions()
        menu = QMenu(self)
        menu.addActions(self.edit_menu.actions())
        item = self.tree.itemAt(where)
        if item is not None and item.parent() is None:
            base = self.base_of(item.text(0))
            if base:
                menu.addSeparator()
                sub = menu.addMenu('Create OS-specific')
                for one in languages.systems():
                    sub.addAction(one['label'], functools.partial(self.create_os_block, base, one['suffix']))
        menu.exec(self.tree.viewport().mapToGlobal(where))

    @staticmethod
    def base_of(name):
        """The baseline block a heading belongs to (RUNNERS for RUNNERS and RUNNERS-WIN11); '' for a block of no baseline."""
        name = name.strip().upper()
        kind = languages.block_kind(name)
        if kind == 'baseline':
            return name
        return name.rpartition('-')[0] if kind == 'system' else ''

    def update_actions(self):
        picked = self.tree.selectedItems()
        has = bool(picked)
        lines = [one for one in picked if one.parent() is not None]
        self.actions['undo'].setEnabled(bool(self.undo_stack))
        self.actions['redo'].setEnabled(bool(self.redo_stack))
        for key in ('cut', 'copy', 'delete'):
            self.actions[key].setEnabled(has)
        for key in ('up', 'down'):
            self.actions[key].setEnabled(len(picked) == 1 and len(lines) == 1)
        self.actions['insert'].setEnabled(has)
        self.actions['paste'].setEnabled(has)

    # ---- the languages -------------------------------------------------------------------------------------------------------
    def fill_languages(self, wanted=''):
        """The drop list = the names of the .lang files; the wanted one (else the first) is opened. No file at all: an empty tree (Save As makes the first)."""
        was = self.language_box.blockSignals(True)
        self.language_box.clear()
        found = languages.names(self.project)
        for one in found:
            self.language_box.addItem(one, one)
        self.language_box.blockSignals(was)
        pick = next((one for one in found if one.lower() == (wanted or '').lower()), found[0] if found else '')
        if pick:
            self.open_language(pick)
        else:
            self.fill_tree({})
            self.language = ''

    def open_language(self, name):
        """Show a file: its blocks in the tree; undo history starts clean."""
        blocks = languages.read(name, self.project)
        self.language = languages.path_of(name, self.project).stem
        was = self.language_box.blockSignals(True)
        self.language_box.setCurrentIndex(self.language_box.findData(self.language))
        self.language_box.blockSignals(was)
        self.saved_blocks = blocks
        self.undo_stack = []
        self.redo_stack = []
        self.fill_tree(blocks)
        self.status.setText('')

    def language_picked(self):
        """Another language chosen in the drop list: unsaved changes are asked about first; No / Cancel puts the list back."""
        name = self.language_box.currentData() or ''
        if name == self.language:
            return
        if self.dirty() and not self.confirm_discard():
            was = self.language_box.blockSignals(True)
            self.language_box.setCurrentIndex(self.language_box.findData(self.language))
            self.language_box.blockSignals(was)
            return
        try:
            self.open_language(name)
        except ZygoteError as error:
            self.status.setText(str(error))
        self.update_state()

    def reload_languages(self):
        """The folder changed (a file saved elsewhere): the drop list shows its names again, the open file stays as it is."""
        was = self.language_box.blockSignals(True)
        self.language_box.clear()
        for one in languages.names(self.project):
            self.language_box.addItem(one, one)
        self.language_box.setCurrentIndex(self.language_box.findData(self.language))
        self.language_box.blockSignals(was)

    # ---- the tree ------------------------------------------------------------------------------------------------------------
    def fill_tree(self, blocks):
        self.loading = True
        self.tree.clear()
        for block, entries in blocks.items():
            top = self.block_item(block)
            self.tree.addTopLevelItem(top)
            for entry in entries:
                top.addChild(self.entry_item(entry))
            self.ensure_blank(top)
        self.loading = False
        self.shown = self.read_blocks()
        self.update_state()

    @staticmethod
    def block_item(name):
        """A heading: not edited, not dragged, a chevron always; bold in the theme's bright color (baseline) or teal (a system's block); a block a person added is plain."""
        name = name.strip().upper()
        item = QTreeWidgetItem([name])
        item.setFlags((item.flags() | Qt.ItemIsDropEnabled) & ~Qt.ItemIsEditable & ~Qt.ItemIsDragEnabled)
        item.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
        kind = languages.block_kind(name)
        if kind != 'other':
            font = QFont()
            font.setBold(True)
            item.setFont(0, font)
            item.setForeground(0, QBrush(QColor(Theme.colors()['bright' if kind == 'baseline' else 'rebuild'])))
        return item

    @staticmethod
    def entry_item(text):
        item = QTreeWidgetItem([text])
        item.setFlags((item.flags() | Qt.ItemIsEditable | Qt.ItemIsDragEnabled) & ~Qt.ItemIsDropEnabled)
        return item

    def ensure_blank(self, top):
        """A block with no line carries one blank line, so there is something to click into (it is not saved)."""
        if top.childCount() == 0:
            top.addChild(self.entry_item(''))

    @staticmethod
    def only_blank(top):
        """True when the block holds nothing but its blank line."""
        return top.childCount() > 0 and all(not top.child(number).text(0).strip() for number in range(top.childCount())) and top.childCount() == 1

    def read_blocks(self):
        """{BLOCK: [entries]} of the tree as it is now: block names upper case, blank entries left out, a block named twice joined. A block with no name is loud."""
        blocks = {}
        for number in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(number)
            name = top.text(0).strip().upper()
            if not name:
                raise ZygoteError('A block has no name. Give it one, or delete it.')
            entries = blocks.setdefault(name, [])
            for child in range(top.childCount()):
                text = top.child(child).text(0).strip()
                if text:
                    entries.append(text)
        return blocks

    def dirty(self):
        try:
            return self.read_blocks() != self.saved_blocks
        except ZygoteError:
            return True

    def item_changed(self, item, column):
        """A line was edited: the tree before it goes on the undo stack."""
        if self.loading:
            return
        self.note_change(self.shown)

    def note_change(self, before):
        self.undo_stack.append(before)
        self.redo_stack = []
        try:
            self.shown = self.read_blocks()
            self.status.setText('')
        except ZygoteError as error:
            self.status.setText(str(error))
        self.update_state()

    def finish_edit(self, before):
        """After a change of the tree made with `loading` on: it counts (undo, Save) only when the saved text differs (a blank line that came or went is not a change)."""
        self.loading = False
        try:
            changed = self.read_blocks() != before
        except ZygoteError:
            changed = True
        if changed:
            self.note_change(before)
        else:
            self.update_state()

    def update_state(self):
        changed = self.dirty()
        self.save_button.setEnabled(changed)
        self.actions['save'].setEnabled(changed)
        self.setWindowTitle('Zygote \u2014 language editor' + (f' \u2014 {self.language}' if self.language else '') + (' *' if changed else ''))
        self.update_actions()

    def fold_all(self, opened):
        for number in range(self.tree.topLevelItemCount()):
            self.tree.topLevelItem(number).setExpanded(opened)

    def find_block(self, name):
        name = (name or '').strip().upper()
        for number in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(number)
            if top.text(0).strip().upper() == name:
                return top
        return None

    def show_block(self, name):
        """Open the editor at a block (the runners of this system): the block is selected and opened; a block the file does not have yet is added empty (a change, so Save lights)."""
        top = self.find_block(name)
        if top is None and languages.block_kind(name) == 'system':
            top = self.find_block(self.base_of(name))                                    # the file has no block for this system yet: open its baseline block
        if top is None:
            before = self.shown
            self.loading = True
            top = self.block_item(name)
            self.tree.addTopLevelItem(top)
            self.ensure_blank(top)
            self.finish_edit(before)
        self.tree.clearSelection()
        top.setExpanded(True)
        top.setSelected(True)
        self.tree.setCurrentItem(top)
        self.tree.scrollToItem(top)

    # ---- editing -------------------------------------------------------------------------------------------------------------
    def current(self):
        """The item the person is on: the current one when it is selected, else the last selected. None with nothing selected."""
        picked = self.tree.selectedItems()
        if not picked:
            return None
        now = self.tree.currentItem()
        return now if now in picked else picked[-1]

    def target(self):
        """(block item, row to insert at): directly under a heading (row 0) or directly below a line. (None, 0) with nothing selected."""
        item = self.current()
        if item is None:
            return None, 0
        if item.parent() is None:
            return item, 0
        return item.parent(), item.parent().indexOfChild(item) + 1

    def insert_line(self):
        """Insert line: a blank line directly under the heading, or directly below the line, opened for typing. A block that only has its blank line uses that one."""
        block, row = self.target()
        if block is None:
            return
        if self.only_blank(block):
            item = block.child(0)
        else:
            before = self.shown
            self.loading = True
            item = self.entry_item('')
            block.insertChild(row, item)
            self.loading = False
        block.setExpanded(True)
        self.tree.clearSelection()
        item.setSelected(True)
        self.tree.setCurrentItem(item)
        self.tree.editItem(item, 0)

    def add_block(self):
        name = self.ask_block_name()
        if not name or not name.strip():
            return
        if self.find_block(name) is not None:
            self.show_block(name)
            return
        before = self.shown
        self.loading = True
        top = self.block_item(name)
        self.tree.addTopLevelItem(top)
        self.ensure_blank(top)
        self.finish_edit(before)
        self.show_block(top.text(0))

    def create_os_block(self, base, suffix):
        """Right-click on a heading, Create OS-specific: <BASE>-<SUFFIX> after the last block of that base (an existing one is just shown)."""
        name = f'{base}-{suffix}'
        if self.find_block(name) is not None:
            self.show_block(name)
            return
        before = self.shown
        last = self.tree.indexOfTopLevelItem(self.find_block(base)) if self.find_block(base) is not None else self.tree.topLevelItemCount() - 1
        while last + 1 < self.tree.topLevelItemCount() and self.tree.topLevelItem(last + 1).text(0).upper().startswith(base + '-'):
            last += 1
        self.loading = True
        top = self.block_item(name)
        self.tree.insertTopLevelItem(last + 1, top)
        self.ensure_blank(top)
        self.finish_edit(before)
        self.show_block(name)

    def ask_block_name(self):
        """The name of a new block. Tests replace this."""
        text, ok = QInputDialog.getText(self, 'Zygote \u2014 add block', 'Name of the new block (for example LINT):')
        return text if ok else ''

    def confirm_delete_block(self, name):
        """True when the person agrees to delete a block that has lines in it. Tests replace this."""
        box = QMessageBox(QMessageBox.Question, 'Zygote \u2014 language editor', f'{name} has lines in it.\n\nDelete the block with its lines?', QMessageBox.Yes | QMessageBox.No, self)
        box.setDefaultButton(QMessageBox.No)
        return box.exec() == QMessageBox.Yes

    def delete_items(self):
        """Delete: lines go without a question (Save is the guard). A baseline heading stays. A block of a system (or one a person added) goes; with lines in it the person is asked first."""
        picked = self.tree.selectedItems()
        if not picked:
            return
        before = self.shown
        self.loading = True
        touched = []
        for item in picked:
            parent = item.parent()
            if parent is None:
                if languages.block_kind(item.text(0)) == 'baseline':
                    continue
                if any(item.child(number).text(0).strip() for number in range(item.childCount())) and not self.confirm_delete_block(item.text(0)):
                    continue
                self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(item))
            elif parent not in picked:
                parent.removeChild(item)
                touched.append(parent)
        for top in touched:
            if self.tree.indexOfTopLevelItem(top) >= 0:
                self.ensure_blank(top)                                                    # the last line of a block cannot go: its blank line stays
        self.finish_edit(before)

    def lines_of(self, items):
        lines = []
        for item in items:
            if item.parent() is None:
                lines.extend(item.child(number).text(0) for number in range(item.childCount()) if item.child(number).text(0).strip())
            elif item.parent() not in items:
                lines.append(item.text(0))
        return lines

    def copy_lines(self):
        QGuiApplication.clipboard().setText('\n'.join(self.lines_of(self.tree.selectedItems())))

    def cut_lines(self):
        self.copy_lines()
        self.delete_items()

    def paste_lines(self):
        block, row = self.target()
        text = QGuiApplication.clipboard().text()
        if block is None or not text.strip():
            return
        before = self.shown
        self.loading = True
        if self.only_blank(block):
            block.takeChild(0)
            row = 0
        for line in [one.strip() for one in text.replace('\r\n', '\n').split('\n') if one.strip()]:
            block.insertChild(row, self.entry_item(line))
            row += 1
        block.setExpanded(True)
        self.finish_edit(before)

    def move(self, step):
        """The selected line one place up or down inside its block (a heading does not move): the order of the runners decides the first one."""
        picked = self.tree.selectedItems()
        if len(picked) != 1 or picked[0].parent() is None:
            return
        item = picked[0]
        parent = item.parent()
        row = parent.indexOfChild(item)
        if not 0 <= row + step < parent.childCount():
            return
        before = self.shown
        self.loading = True
        parent.takeChild(row)
        parent.insertChild(row + step, item)
        self.loading = False
        self.tree.clearSelection()
        item.setSelected(True)
        self.tree.setCurrentItem(item)
        self.finish_edit(before)

    def drop_starts(self):
        self.before_drop = self.shown
        self.loading = True

    def drop_done(self):
        """A drop happened: a blank line that now has company goes, a block left empty gets its blank line back."""
        for number in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(number)
            for child in reversed(range(top.childCount())):
                if top.childCount() > 1 and not top.child(child).text(0).strip():
                    top.takeChild(child)
            self.ensure_blank(top)
        self.finish_edit(self.before_drop)

    def apply_snapshot(self, blocks):
        self.fill_tree(blocks)

    def undo(self):
        if not self.undo_stack:
            return
        self.redo_stack.append(self.shown)
        self.apply_snapshot(self.undo_stack.pop())

    def redo(self):
        if not self.redo_stack:
            return
        self.undo_stack.append(self.shown)
        self.apply_snapshot(self.redo_stack.pop())

    # ---- saving --------------------------------------------------------------------------------------------------------------
    def save_pressed(self):
        """Save: write the open file. With no file open it is Save As."""
        if not self.language:
            self.save_as()
            return
        self.write_as(self.language)

    def save_as(self):
        """Save As: ask for a name (a new language, or another file's name); a name that is taken is warned about before the file is replaced."""
        name = self.ask_save_name()
        if not name:
            return
        try:
            name = languages.valid_name(name)
        except ZygoteError as error:
            self.status.setText(str(error))
            return
        if languages.exists(name, self.project) and name.lower() != self.language.lower() and not self.confirm_replace(name):
            return
        self.write_as(name)

    def ask_save_name(self):
        """The name for Save As: typed, or one of the languages (a drop list that takes new names). Tests replace this."""
        found = languages.names(self.project)
        text, ok = QInputDialog.getItem(self, 'Zygote — save language as', 'Language name (the .lang ending is added):', found, max(0, found.index(self.language)) if self.language in found else 0, True)
        return text if ok else ''

    def confirm_replace(self, name):
        """True when the person agrees to replace the language file that is there. Tests replace this."""
        box = QMessageBox(QMessageBox.Warning, 'Zygote — language editor', f'A language called {name} already exists.\n\nReplace it with this one?', QMessageBox.Yes | QMessageBox.No, self)
        box.setDefaultButton(QMessageBox.No)
        return box.exec() == QMessageBox.Yes

    def confirm_discard(self):
        """True when the person agrees to drop the changes not saved. Tests replace this."""
        box = QMessageBox(QMessageBox.Question, 'Zygote — language editor', f'{self.language or "This language"} has changes that are not saved.\n\nDrop them?', QMessageBox.Yes | QMessageBox.No, self)
        box.setDefaultButton(QMessageBox.No)
        return box.exec() == QMessageBox.Yes

    def write_as(self, name):
        try:
            blocks = self.read_blocks()
            target = languages.write(name, blocks, self.project)
        except (ZygoteError, OSError) as error:
            self.status.setText(str(error))
            return
        self.saved_blocks = blocks
        self.language = target.stem
        self.reload_languages()
        self.status.setText('')
        self.update_state()
        self.saved.emit(self.language)

    def closeEvent(self, event):
        if self.dirty() and not self.confirm_discard():
            event.ignore()
            return
        super().closeEvent(event)
