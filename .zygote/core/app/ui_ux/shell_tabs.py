"""The pieces of the shell tabs in the bottom panel: the tab bar that paints a shell's color pair, the page a shell lives on, the box that
renames a tab in place, and the tab widget that holds them. No process is started here: a shell starts only when the window's code calls
`ShellPage.show_view(...)` from a button press (the plus tab, or the Start button of a tab brought back on opening a project)."""
import functools

from PySide6.QtCore import QEvent, QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QStackedWidget, QTabBar, QTabWidget, QToolButton, QVBoxLayout, QWidget

from functional import core
from ui_ux.tool_row import ToolRow

FRAME_WIDTH = 8                                                    # the border of a torn-off helper window (pixels): like the one around the main window, about 8-9 as seen (Z 2.19.94)



class RenameEdit(QLineEdit):
    """The box over a tab's name: Enter or leaving it keeps the new name, Escape cancels. Z 2.19.107: a click ANYWHERE outside the box (empty toolbar space too, which takes no focus) leaves it:
    while the box is shown the application hands it every mouse press (an event, no timer)."""
    accepted_text = Signal(str)
    cancelled = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.done = False

    def showEvent(self, event):
        super().showEvent(event)
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.MouseButtonPress and not self.done:
            point = event.globalPosition().toPoint() if hasattr(event, 'globalPosition') else None
            if point is not None and not self.rect().contains(self.mapFromGlobal(point)):
                self.finish(True)
        return False

    def finish(self, keep):
        if self.done:
            return
        self.done = True
        QApplication.instance().removeEventFilter(self)
        if keep and self.text().strip():
            self.accepted_text.emit(self.text().strip())
        else:
            self.cancelled.emit()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.finish(False)
        elif event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.finish(True)
        else:
            super().keyPressEvent(event)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.finish(True)


class ShellTabBar(QTabBar):
    """A tab bar whose shell tabs show their color pair (background and text chosen together, so the name always reads). A tab's data is the
    index of its color pair (a whole number), nothing for Log and Console."""
    rename_wanted = Signal(int)                                    # a click on the name of the tab that was already the shown one
    menu_wanted = Signal(int, QPoint)                              # right-click on a shell tab (index, where on screen)
    tear_wanted = Signal(int, QPoint)                              # a shell tab was dragged off the bar (index, where on screen)
    tear_moved = Signal(QPoint)                                    # the torn tab is carried (the mouse is still down)
    tear_dropped = Signal(QPoint)                                  # the mouse was let go: the torn tab is put down here
    TEAR_DISTANCE = 40                                             # pixels outside the bar before a drag counts as tearing the tab away

    def __init__(self):
        super().__init__()
        self.press = None
        self.dragging = None                                       # the shell tab the left button went down on (the one that may be torn away)
        self.tearing = False                                       # a tab is being carried (the mouse is still down)
        self.drop_hint = False                                     # a shell window is over the bar: it will go back in when let go

    def is_shell(self, index):
        data = self.tabData(index)
        return isinstance(data, int) and not isinstance(data, bool)

    def is_renamable(self, index):
        return self.is_shell(index) or self.tabData(index) == core.PRIMARY_TAB          # Z 2.19.103: the main chatbot's tab keeps its colour but its name is edited in place

    def mousePressEvent(self, event):
        index = self.tabAt(event.position().toPoint())
        self.press = index if (event.button() == Qt.LeftButton and index == self.currentIndex() and self.is_renamable(index)) else None
        self.dragging = index if (event.button() == Qt.LeftButton and self.is_shell(index)) else None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.tearing:
            self.tear_moved.emit(event.globalPosition().toPoint())
            return
        if self.dragging is not None and event.buttons() & Qt.LeftButton:
            position = event.position().toPoint()
            if not self.rect().adjusted(0, -self.TEAR_DISTANCE, 0, self.TEAR_DISTANCE).contains(position):
                index, self.dragging, self.press = self.dragging, None, None
                self.tearing = True
                self.tear_wanted.emit(index, event.globalPosition().toPoint())
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self.dragging = None
        if self.tearing:
            self.tearing = False
            self.tear_dropped.emit(event.globalPosition().toPoint())
            return
        index = self.tabAt(event.position().toPoint())
        wanted = self.press is not None and index == self.press
        self.press = None
        super().mouseReleaseEvent(event)
        if wanted:
            self.rename_wanted.emit(index)

    def contextMenuEvent(self, event):
        index = self.tabAt(event.pos())
        if self.is_shell(index):
            self.menu_wanted.emit(index, event.globalPos())

    def is_helper(self, index):
        """A colored tab whose page is not a shell: a chatbot helper."""
        tabs = self.parent()
        return self.is_shell(index) and tabs is not None and hasattr(tabs, 'widget') and not isinstance(tabs.widget(index), ShellPage)

    TEXT_LEFT = 8                                                  # where a painted tab name starts, from the tab's left edge (see paintEvent)
    TEXT_RIGHT = 24                                                # the room kept at the right for the tab's X

    def painted(self, index):
        """A tab whose look is painted here (primary chatbot, shell, helper): its name is drawn bold."""
        return self.tabData(index) == core.PRIMARY_TAB or self.is_shell(index)

    def painted_font(self):
        font = self.font()
        font.setBold(True)
        return font

    def tabSizeHint(self, index):
        """Z 2.19.96: a painted tab is as wide as its BOLD name plus the two margins it is painted with. The style sheet sized it for plain text, so the first letter of the bold
        name ("Chatbot") was cut."""
        size = super().tabSizeHint(index)
        if self.painted(index):
            wanted = QFontMetrics(self.painted_font()).horizontalAdvance(self.tabText(index)) + self.TEXT_LEFT + self.TEXT_RIGHT + 2
            size.setWidth(max(size.width(), wanted))
        return size

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        for index in range(self.count()):
            if self.tabData(index) == core.PRIMARY_TAB:            # Z 2.19.95: the primary chatbot's tab: the grey of the chatbot bar, the same underline when selected
                back, text = core.CHATBAR_GREY, core.CHATBAR_TEXT
            elif self.is_shell(index):
                back, text = core.TAB_COLORS[self.tabData(index)]
            else:
                continue
            rect = self.tabRect(index).adjusted(1, 1, -1, 0)
            painter.fillRect(rect, QColor(back))
            painter.setPen(QColor(text))
            painter.setFont(self.painted_font())                   # bold everywhere: plain text was hard to read on some colors
            painter.drawText(rect.adjusted(self.TEXT_LEFT, 0, -self.TEXT_RIGHT, 0), int(Qt.AlignVCenter | Qt.AlignLeft | Qt.TextSingleLine), self.tabText(index))
            primary = self.tabData(index) == core.PRIMARY_TAB or self.is_helper(index)
            if primary and index != self.currentIndex():           # Z 2.19.97, 2.19.100: every chatbot tab (the primary and the helpers): no line while it is selected, a grey line while it is not (Z 2.19.101: black vanished on the dark theme)
                painter.fillRect(QRect(rect.left(), rect.bottom() - 2, rect.width(), 3), QColor(core.CHAT_TAB_LINE))
            elif not primary and index == self.currentIndex():
                painter.fillRect(QRect(rect.left(), rect.bottom() - 2, rect.width(), 3), QColor(text))
        if self.drop_hint:                                         # a shell window is over the bar: this is where it goes
            painter.setPen(QPen(QColor('#ffc94d'), 4))
            painter.drawRect(self.rect().adjusted(2, 2, -2, -2))
        painter.end()


class TabColored(QWidget):
    """Z 2.19.97: the base of every page that sits in a colored tab (a shell page, a chatbot helper): the tab's (background, text) pair is taken HERE, once; what each page paints
    with it is its own apply_look()."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.look = None                                           # (background, text) of the tab's color pair

    def set_look(self, background, text):
        self.look = (background, text)
        self.apply_look()

    def apply_look(self):
        raise NotImplementedError


class ShellPage(TabColored):
    """One shell's page: black like the terminal. Before its shell has started (a tab brought back on opening a project) it shows a Start button."""
    start_wanted = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName('consolepage')
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.view = None
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(0, 0, 0, 0)
        self.start_button = QPushButton('Start shell')
        self.start_button.setToolTip('Start a command prompt in this tab, in the project folder')
        self.start_button.clicked.connect(self.start_wanted)
        self.layout_box.addWidget(self.start_button, 0, Qt.AlignCenter)

    def apply_look(self):
        """The page and its terminal take the tab's colors, so the shell you are in is plain to see."""
        background, text = self.look
        self.setStyleSheet(f'#consolepage {{ background: {background}; }}')
        if self.view is not None:
            self.view.set_colors(background, text)

    def show_view(self, view):
        """The terminal takes the page; the Start button goes."""
        self.view = view
        if self.look is not None:
            view.set_colors(*self.look)
        self.start_button.hide()
        self.layout_box.addWidget(view)

    def drop_view(self):
        """The shell could not start: the terminal goes and the Start button is back."""
        self.view.setParent(None)
        self.view.deleteLater()
        self.view = None
        self.start_button.show()

    def is_running(self):
        return self.view is not None and self.view.is_running()


class TabGhost(QLabel):
    """The tab as it is carried while the mouse is down: a small colored label that follows the pointer."""

    def __init__(self, name, look):
        super().__init__(name, None, Qt.ToolTip | Qt.FramelessWindowHint)
        self.setStyleSheet(f'QLabel {{ background: {look[0]}; color: {look[1]}; font-weight: bold; padding: 4px 14px; border: 2px solid #ffffff; }}')
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.adjustSize()

    def carry_to(self, where):
        self.move(where - QPoint(self.width() // 2, self.height() // 2))


class ShellWindow(QWidget):
    """A shell page torn away from the tabs: a window of its own with the same colors. The shell inside keeps running. Dropping the window
    back on the tab bar (let go of the title bar over it) or minimizing it puts the page back among the tabs; closing it ends the shell."""
    dock_wanted = Signal()
    close_wanted = Signal()
    released = Signal(QPoint)                                      # the title bar was let go of (where the cursor is on screen)
    carried = Signal(QPoint)                                       # the window is being moved (where the cursor is on screen)

    def __init__(self, page, name, look, bar=None, frame=None, icon=None):
        super().__init__(None, Qt.Window)
        self.page = page
        self.bubbles_outside = True                                # Z 2.19.96: the yellow buttons' bubbles of a page in this window stand above the window's top edge (see callout.LitHint)
        if icon is not None:
            self.setWindowIcon(icon)                               # Z 2.19.95: the base class carries the main window's icon, so a torn shell and a torn helper both show it
        self.bar = bar                                             # Z 2.19.92: a helper chat brings its own grey bar of buttons (a shell has none here)
        self.setWindowTitle(f'{name} - Zygote Chatbot Helper' if bar is not None else name)      # Z 2.19.94: a helper's window says what it is
        self.setStyleSheet(f'ShellWindow {{ background: {frame or look[0]}; }}')
        layout = QVBoxLayout(self)
        margin = FRAME_WIDTH                                       # Z 2.19.95: every torn window (a shell as much as a helper chat) has the main window's frame around it, in Zygote's background color
        layout.setContentsMargins(margin, margin, margin, margin)
        layout.setSpacing(0)
        if bar is not None:
            layout.addWidget(bar)
            bar.show()
            bar.set_docking(True)
            bar.raise_button.clicked.connect(self.dock_wanted)
        layout.addWidget(page)
        page.show()
        self.resize(760, 420)

    def event(self, event):
        if event.type() == QEvent.NonClientAreaMouseButtonRelease:
            self.released.emit(QCursor.pos())
        elif event.type() == QEvent.WindowStateChange and self.isMinimized():
            self.setWindowState(Qt.WindowNoState)                  # minimizing puts the shell back among the tabs, like dropping it there
            self.dock_wanted.emit()
        return super().event(event)

    def moveEvent(self, event):
        super().moveEvent(event)
        self.carried.emit(QCursor.pos())

    def closeEvent(self, event):
        event.ignore()                                             # the window goes through the main window: it ends the shell like the tab's X
        self.close_wanted.emit()


class BottomTabs(QTabWidget):
    """Log, Console, the shells, and a small "+" button at the far right of the tab row (Z 2.19.107.1: no longer a tab among the others) that makes the next shell."""
    renamed = Signal(object, str)
    plus_pressed = Signal()

    def __init__(self):
        super().__init__()
        self.tab_bar = ShellTabBar()
        self.setTabBar(self.tab_bar)
        self.plus_button = None
        self.rename_box = None
        self.pages_stack = self.findChild(QStackedWidget)          # the stack of the pages (the tab widget's own); the row of bars goes above it
        self.tools = None                                          # the stack of the bars (one ToolRow per tab), full width under the tab names
        self.placed = None                                         # where the pages' stack was put last (a layout of Qt puts it back: then the rows are made again)
        # Z 2.19.109: the tabs sit at the LEFT again (the 108 right-justify moved Log, Console and every tab). Only the shell tabs on the right needs its own bar: pinned for 110.

    def set_tools(self, tools):
        """The stack of grey bars goes under the tab names, over the full width. The page of the tab starts under it."""
        self.tools = tools
        tools.setParent(self)
        tools.show()
        self.place_tools()

    def place_tools(self):
        """The tab widget lays out its pages by itself: right after that, the bar row is cut out of the top of the pages' area."""
        if self.tools is None or self.pages_stack is None:
            return
        area = self.pages_stack.geometry()
        if self.placed is not None and area == self.placed:
            return                                                 # already cut: Qt did not lay out again
        height = ToolRow.bar_height()
        self.tools.setGeometry(area.x(), area.y(), area.width(), height)
        self.pages_stack.setGeometry(area.x(), area.y() + height, area.width(), max(0, area.height() - height))
        self.placed = self.pages_stack.geometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.place_tools()

    def showEvent(self, event):
        super().showEvent(event)
        self.place_tools()

    def tabInserted(self, index):
        super().tabInserted(index)
        self.place_tools()

    def tabRemoved(self, index):
        super().tabRemoved(index)
        self.place_tools()

    def event(self, event):
        handled = super().event(event)
        if event.type() in (QEvent.LayoutRequest, QEvent.StyleChange, QEvent.PolishRequest):
            self.place_tools()
        return handled

    def add_plus(self):
        """The grey "+" at the far right of the same row as the tab names (the tab widget's corner): a click makes the next shell. It can never be taken for a tab and never moves."""
        self.plus_button = QToolButton()
        self.plus_button.setText('+')
        self.plus_button.setAutoRaise(False)                       # Z 2.19.108: always drawn (a raise-on-hover button looked missing until the pointer was over it), and bigger
        self.plus_button.setFixedSize(34, 26)
        self.plus_button.setStyleSheet('QToolButton { font-size: 20px; font-weight: bold; border: 1px solid #8a8a8a; border-radius: 4px; margin: 1px 4px; } QToolButton:hover { background: #d8e8ff; }')
        self.plus_button.setCursor(Qt.ArrowCursor)
        self.plus_button.setToolTip(f'New shell: a command prompt in its own tab (up to {core.SHELL_LIMIT})')
        self.plus_button.clicked.connect(self.plus_pressed)
        self.setCornerWidget(self.plus_button, Qt.TopRightCorner)

    def shell_pages(self):
        return [self.widget(at) for at in range(self.count()) if isinstance(self.widget(at), ShellPage)]

    def add_shell_page(self, page, name, color, close_button):
        """Put a shell page at the end of the tabs, in its color pair, with its close button."""
        index = self.addTab(page, name)
        self.set_color(page, color)
        self.tab_bar.setTabButton(index, QTabBar.RightSide, close_button)
        return index

    def set_color(self, page, color):
        index = self.indexOf(page)
        self.tab_bar.setTabData(index, color)
        page.set_look(*core.TAB_COLORS[color])
        button = self.tab_bar.tabButton(index, QTabBar.RightSide)
        if button is not None:
            button.setStyleSheet(f'QToolButton {{ color: {core.TAB_COLORS[color][1]}; background: transparent; border: none; font-weight: bold; }}')
        self.tab_bar.update()

    def take_shell_page(self, page):
        """Take a shell page out of the tabs without ending it (it goes to a window of its own). Returns (name, color)."""
        index = self.indexOf(page)
        name, color = self.tabText(index), self.tab_bar.tabData(index)
        self.removeTab(index)
        return name, color

    def remove_shell_page(self, page):
        self.removeTab(self.indexOf(page))
        page.deleteLater()

    def rename_in_place(self, index):
        """A box over the tab's name. Enter keeps the new name, Escape cancels."""
        self.cancel_rename()
        box = RenameEdit(self.tab_bar)
        box.setText(self.tabText(index))
        box.setGeometry(self.tab_bar.tabRect(index).adjusted(2, 2, -26, -2))
        box.accepted_text.connect(functools.partial(self.set_name, self.widget(index)))
        box.accepted_text.connect(box.deleteLater)
        box.cancelled.connect(box.deleteLater)
        box.selectAll()
        box.show()
        box.setFocus()
        self.rename_box = box

    def cancel_rename(self):
        if self.rename_box is not None:
            try:
                self.rename_box.finish(False)
            except RuntimeError:
                pass                                               # the box was already gone
            self.rename_box = None

    def set_name(self, page, text):
        try:
            index = self.indexOf(page)
        except RuntimeError:
            return                                                 # the page was deleted (its tab closed) while a name was on its way
        if index >= 0:
            self.setTabText(index, text)
            self.tab_bar.update()
            self.renamed.emit(page, text)                          # Z 2.19.92: a helper chat's tab keeps its name in its record


def close_button():
    """The small X of a shell tab (its look comes with the tab's colors)."""
    button = QToolButton()
    button.setText('✕')
    button.setAutoRaise(True)
    button.setToolTip('Close this shell tab (asks first when a shell is still running in it)')
    button.setCursor(Qt.ArrowCursor)
    return button
