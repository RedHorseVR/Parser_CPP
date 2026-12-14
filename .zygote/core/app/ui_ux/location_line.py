"""Z 2.19.126.43: the LOCATION line of the header: where the folder view is now, in the workbench.

Z 2.20.20: TWO lines: the caption and the tick (Absolute / relative: the tick is sticky, kept by the owner) on the first, the place alone on the second, over the whole width, with the
middle cut by dots (the start and the end stay) when it does not fit. The words (caption, tick, its tip, the grey of the place) come from data (data/ui_texts.json). One class: the
owner tells it WHAT to show (`show_place`) and hears about the tick (`absolute_changed`); it reads nothing itself."""
import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget


class ElidedLabel(QLabel):
    """One line that keeps its whole text and shows as much as fits: the start and the end, dots in the middle. Z 2.20.10: it can also show CRUMBS (active words): the root and the names from
    the root down are links (each says its folder through `link_clicked`); only the plain prefix above the root is cut when the room is short."""
    link_clicked = Signal(str)

    def __init__(self):
        super().__init__('')
        self.full = ''
        self.crumbs = None                                  # [(text, folder or None, kind)] while the line shows active words, else None
        self.colors = ('', '')                              # (root, names) colors of the active words
        self.setMinimumWidth(40)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)     # Z 2.20.17: the line takes the room the row gives it; its text never asks for more
        self.setTextFormat(Qt.AutoText)
        self.linkActivated.connect(self.pressed)

    def show_full(self, text):
        self.full = text
        self.crumbs = None
        self.setTextFormat(Qt.PlainText)
        self.refit()

    def show_crumbs(self, crumbs, root_color, name_color):
        self.crumbs = list(crumbs)
        self.colors = (root_color, name_color)
        self.full = ''.join(one[0] for one in self.crumbs)
        self.setTextFormat(Qt.RichText)
        self.refit()

    def pressed(self, link):
        """A link of the line was pressed: its crumb's folder is said, never the text."""
        self.link_clicked.emit(str(self.crumbs[int(link)][1]))

    def crumb_html(self, prefix):
        """The active line as rich text, one nowrap run; `prefix` is the (maybe cut) text above the root."""
        parts = []
        for at, (text, folder, kind) in enumerate(self.crumbs):
            shown = html.escape(prefix if kind == 'prefix' else text).replace(' ', '&nbsp;')
            if kind == 'root':
                parts.append(f'<a href="{at}" style="color:{self.colors[0]}; font-weight:bold; text-decoration:none">{shown}</a>')
            elif kind == 'name':
                parts.append(f'<a href="{at}" style="color:{self.colors[1]}; text-decoration:none">{shown}</a>')
            else:
                parts.append(shown)
        return '<span style="white-space:nowrap">' + ''.join(parts) + '</span>'

    def resizeEvent(self, event):
        """Z 2.20.17: the line is one row over the whole window width: a new width draws the place again (an event, no timer)."""
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.refit()

    def refit(self):
        room = max(self.width(), 40)
        if self.crumbs is None:
            QLabel.setText(self, self.fontMetrics().elidedText(self.full, Qt.ElideMiddle, room))
            return
        metrics = self.fontMetrics()
        prefix = next((one[0] for one in self.crumbs if one[2] == 'prefix'), '')
        rest = metrics.horizontalAdvance(''.join(one[0] for one in self.crumbs if one[2] != 'prefix'))
        left = room - rest
        shown = '' if not prefix else (metrics.elidedText(prefix, Qt.ElideLeft, left) if left >= 30 else '\u2026')
        QLabel.setText(self, self.crumb_html(shown))


class LocationLine(QWidget):
    absolute_changed = Signal(bool)
    folder_clicked = Signal(str)                            # Z 2.20.10: a name of the place was pressed: the folder it stands for

    def __init__(self, caption, tick_words, tick_tip, grey):
        super().__init__()
        self.caption = QLabel(f'<b>{caption}</b>')
        self.caption.setObjectName('headertext')
        self.caption.setTextFormat(Qt.RichText)
        self.tick = QCheckBox(tick_words)
        self.tick.setObjectName('headertext')
        self.tick.setToolTip(tick_tip)
        self.tick.toggled.connect(self.absolute_changed)
        self.place = ElidedLabel()
        self.place.setObjectName('headertext')
        self.place.setStyleSheet(f'color: {grey};')
        self.place.link_clicked.connect(self.folder_clicked)
        self.head = QWidget()                               # Z 2.20.21: the caption and the tick are ONE small row that can stand apart (the header lifts it into the free band beside the title block)
        first = QHBoxLayout(self.head)
        first.setContentsMargins(0, 0, 0, 0)
        first.setSpacing(12)
        first.addWidget(self.caption)
        first.addWidget(self.tick)
        first.addStretch(1)
        self.column = QVBoxLayout(self)                     # Z 2.20.20 (Luis, after testing 19): TWO lines: the caption and the Absolute tick on the first, the place alone on the line below, over the whole width
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(0)
        self.column.addWidget(self.head)
        self.column.addWidget(self.place)
        self.lifted = False

    def lift_head(self, bar):
        """Z 2.20.21 (Luis): the first row leaves this widget and stands on `bar` (the header), so the place keeps the whole width and the band beside the title block is used. Returns the row."""
        if not self.lifted:
            self.column.removeWidget(self.head)
            self.head.setParent(bar)
            self.head.show()
            self.lifted = True
        return self.head

    def drop_head(self):
        """The first row goes back over the place (the header had no room for it beside the title block)."""
        if self.lifted:
            self.head.setParent(self)
            self.column.insertWidget(0, self.head)
            self.head.show()
            self.lifted = False

    def setFont(self, font):
        """The size of the whole line: every part gets it (a child that has its own style would not follow the parent's font)."""
        super().setFont(font)
        for part in (self.caption, self.tick, self.place):
            part.setFont(font)
        self.place.refit()

    def is_absolute(self):
        return self.tick.isChecked()

    def set_absolute(self, on):
        """The saved choice, put on the tick without telling the owner back (it is the owner's own value)."""
        self.tick.blockSignals(True)
        self.tick.setChecked(bool(on))
        self.tick.blockSignals(False)

    def show_place(self, words, tip=''):
        self.place.show_full(words)
        self.setToolTip(tip or words)

    def show_crumbs(self, crumbs, tip, root_color, name_color):
        """Z 2.20.10: the place as active words (core.location_crumbs): the root bold in `root_color`, the names from the root down in `name_color`, each one clickable."""
        self.place.show_crumbs(crumbs, root_color, name_color)
        self.setToolTip(tip)
