"""Z 2.20.3 (Luis): ONE editable drop-list for every box that holds text you may type OR pick. The text is edited in place; the chevron opens a list; the last line of the list ("Other program…" in Command settings) opens a picker
and puts what it returns in the box; a file or a shortcut dropped on the box puts its path (a shortcut: the path it points to) in the box. `value()` is what the box means: nothing typed = `blank_value`, a typed line that is
one of the list = that line's data, else exactly what was typed."""
from PySide6.QtCore import QFileInfo, QUrl
from PySide6.QtWidgets import QComboBox, QLineEdit


def dropped_path(event):
    """The first local file of a drop; a shortcut (.lnk or a link) is followed to what it points to. '' when nothing local was dropped."""
    for url in event.mimeData().urls():
        if url.isLocalFile():
            info = QFileInfo(url.toLocalFile())
            return info.symLinkTarget() or info.absoluteFilePath()
    return ''


class EditableDropList(QComboBox):
    """Items are (text, data). The line with data None is the 'other' line: pressing it calls `picker()` (returns a path or ''), a refusal puts the old text back."""

    def __init__(self, blank_value='', other_text='', picker=None, parent=None):
        super().__init__(parent)
        self.setEditable(True)
        self.setInsertPolicy(QComboBox.NoInsert)
        self.setAcceptDrops(True)
        self.lineEdit().setAcceptDrops(False)             # the drop lands on this box, one path, not on its inner line
        self.blank_value = blank_value
        self.other_text = other_text
        self.picker = picker
        self.previous = ''
        self.activated.connect(self.pressed)

    def load(self, items, text):
        """Fill the list (a blank first line when `items` has none) and show `text`."""
        self.clear()
        for shown, data in items:
            self.addItem(shown, data)
        if self.other_text:
            self.addItem(self.other_text, None)
        self.set_text(text)

    def set_text(self, text):
        self.setEditText(text)
        self.previous = text

    def pressed(self, index):
        if self.itemData(index) is not None or not self.other_text or self.itemText(index) != self.other_text:
            self.previous = self.currentText()
            return
        found = self.picker() if self.picker else ''
        if not found:
            self.setEditText(self.previous)               # a cancelled picker changes nothing
            return
        self.take(found)

    def take(self, path):
        """Put a path in the box and in the list (once)."""
        if self.findText(path) < 0:
            self.insertItem(max(0, self.count() - 1), path, path)
        self.set_text(path)

    def value(self):
        text = self.currentText().strip()
        if not text:
            return self.blank_value
        at = self.findText(text)
        if at >= 0 and self.itemData(at) is not None:
            return self.itemData(at)
        return text

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        path = dropped_path(event)
        if path:
            self.take(path)
            event.acceptProposedAction()


class TypesLineEdit(QLineEdit):
    """The file types of an association row ('.md, .txt'): a file dropped on it adds the file's type (the same type is not added twice)."""

    def __init__(self, text='', parent=None):
        super().__init__(text, parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        added = []
        for url in event.mimeData().urls():
            if url.isLocalFile():
                suffix = QFileInfo(url.toLocalFile()).suffix().lower()
                if suffix:
                    added.append('.' + suffix)
        have = [word.strip() for word in self.text().split(',') if word.strip()]
        for one in added:
            if one not in have:
                have.append(one)
        self.setText(', '.join(have))
        event.acceptProposedAction()
