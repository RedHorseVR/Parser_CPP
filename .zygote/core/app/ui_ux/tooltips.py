"""Hover tips for the whole application (Z 2.19.47, one path since 2.19.48).

Two faults seen on Windows (video, 2.19.46): a long one-line tip near the right edge was cut off in the middle of a word, and the Console's Stop button
(disabled while nothing runs) showed no tip. In 2.19.47 a second path (a timer for disabled widgets) fought with Qt's own: the Stop tip flashed, first as one long line, then wrapped.
ONE rule now: Qt's own hover-tip event of ANY widget (enabled or disabled) with a tip is taken here, the tip is shown wrapped, once, and Qt's own showing is stopped.
There is no timer and no second path."""
import html
import re

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QToolTip, QWidget, QWidgetAction

from ui_ux.callout import CalloutBubble


class TipFilter(QObject):
    WIDTH = 420                                             # wrapped tips are about this wide (pixels), never wider than the screen

    def __init__(self, app):
        super().__init__(app)
        app.installEventFilter(self)

    @classmethod
    def install(cls, app=None):
        app = app or QApplication.instance()
        if app.property('zygote_tip_filter') is None:
            app.setProperty('zygote_tip_filter', True)
            cls(app)

    @classmethod
    def wrapped(cls, text):
        """The tip as wrapped text: plain text is escaped and put in a block of a fixed width (a rich-text tip wraps by itself)."""
        if re.search(r'</?[a-zA-Z][^>]*>', text):
            return text
        return f'<div style="width:{cls.WIDTH}px; white-space:normal;">{html.escape(text)}</div>'

    def eventFilter(self, watched, event):
        if event.type() != QEvent.ToolTip or not isinstance(watched, QWidget):
            return False
        if CalloutBubble.is_up():                            # Z 2.19.111: while a bubble is up NO tip is shown, whatever the widget (the one base rule)
            QToolTip.hideText()
            return True
        text = watched.toolTip()
        if isinstance(watched, QMenu):                       # Z 2.19.51: a menu item's tip comes through the same path (the menu shows it only when it was told to: setToolTipsVisible)
            entry = watched.actionAt(event.pos())
            text = entry.toolTip() if entry is not None and watched.toolTipsVisible() else ''
        if text:
            QToolTip.showText(event.globalPos(), self.wrapped(text), watched)
            return True
        return False


class ToolsLabel(QWidgetAction):
    """A small grey line in a menu that does nothing when pressed (Tools > "Project tools": the items below it come from Tool settings). It is a label, not a disabled item,
    so it does not look broken and still shows its tip."""

    def __init__(self, menu, text, tip):
        super().__init__(menu)
        label = QLabel(text)
        label.setStyleSheet('color: grey; font-size: 11px; padding: 3px 8px;')
        label.setToolTip(tip)
        self.setDefaultWidget(label)
        self.label = label
        self.setText(text)
