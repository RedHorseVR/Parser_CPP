"""Z 2.19.126.43: the LOCATION line of the header: where the folder view is now, in the workbench.

Its first row is the caption and the tick (Absolute / relative: the tick is sticky, kept by the owner); its second row is the place, in the room the header gives it, with the
middle cut by dots (the start and the end stay) when it does not fit. The words (caption, tick, its tip, the grey of the place) come from data (data/ui_texts.json). One class: the
owner tells it WHAT to show (`show_place`) and hears about the tick (`absolute_changed`); it reads nothing itself."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget


class ElidedLabel(QLabel):
    """One line that keeps its whole text and shows as much as fits: the start and the end, dots in the middle."""

    def __init__(self):
        super().__init__('')
        self.full = ''
        self.setMinimumWidth(40)

    def show_full(self, text):
        self.full = text
        self.refit()

    def refit(self):
        QLabel.setText(self, self.fontMetrics().elidedText(self.full, Qt.ElideMiddle, max(self.width(), 40)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refit()


class LocationLine(QWidget):
    absolute_changed = Signal(bool)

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
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(12)
        top.addWidget(self.caption)
        top.addWidget(self.tick)
        top.addStretch(1)
        rows = QVBoxLayout(self)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        rows.addLayout(top)
        rows.addWidget(self.place)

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
