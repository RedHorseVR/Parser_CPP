"""PARKED (Z 2.19.55): the Chatbot in a window of its own. Nothing in Zygote uses this file. See README.md in this folder.

It is the window half of the old ChatbotWindow (Z 2.19.46 - 2.19.54), kept as it worked: the title, the place and size of the last time, the snap to Zygote (window_snap.py),
Separate, and the move of the chat into a tab and back. The chat itself (bar, page, downloads, Build mode) is the ChatbotPanel of ui_ux\\chatbot_panel.py, which this window holds.

What Zygote has to call for it (the owner is a "main" with these): dock_chatbot() and remove_chatbot_tab() (the tab that takes the panel), guarded() and install_downloaded()
(the panel's Get ZIP), and the main window has to call snap_to_main / main_activated / main_state_changed of this window when it moves, is activated or changes state."""
from pathlib import Path

from PySide6.QtCore import QEvent, QRect, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from functional import core
from ui_ux.chatbot_panel import ChatbotPanel
from window_snap import WindowSnap


class ChatbotWindow(QWidget):
    heard = Signal(str)
    closed = Signal()

    def __init__(self, main, project, url):
        super().__init__(None)
        self.main = main
        self.project = Path(project)
        self.setWindowTitle(f'Chatbot {core.project_name(self.project)}')
        self.resize(1000, 820)
        self.snap = WindowSnap(self, main)
        self.restore_place()
        self.panel = ChatbotPanel(main, project, url)
        self.view = self.panel.view
        self.panel.heard.connect(self.heard)
        self.in_tab = False
        self.tab_page = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        strip = QHBoxLayout()
        strip.setSpacing(4)
        self.separate_button = QPushButton('Separate')
        self.separate_button.setToolTip('The Chatbot window and Zygote are docked: moving or resizing one moves or resizes the other. Separate frees them from each other (dragging one near the other docks them again).')
        self.dock_button = QPushButton('Dock to Zygote')
        self.dock_button.setToolTip('Moves this chat into the Chatbot tab of the bottom area of Zygote (the page stays as it is, nothing reloads).')
        self.undock_button = QPushButton('Undock')
        self.undock_button.setToolTip('Takes this chat out of the Chatbot tab and back into its own window.')
        strip.addStretch(1)
        for button in (self.separate_button, self.dock_button, self.undock_button):
            strip.addWidget(button)
        self.undock_button.hide()                            # only while the chat is in the tab
        layout.addLayout(strip)
        layout.addWidget(self.panel, 1)
        self.snap.on_change = self.refresh_dock_buttons
        self.separate_button.clicked.connect(self.separate_pressed)
        self.dock_button.clicked.connect(self.dock_pressed)
        self.undock_button.clicked.connect(self.undock_pressed)

    where_note = ''
    zygote_closing = False

    def start(self):
        """Load the chat page (after the owner has connected `heard`)."""
        if self.where_note:
            self.heard.emit(self.where_note)
        self.snap.release()                                  # a place near Zygote docks
        if self.snap.side is None and core.chatbot_geometry(self.project) is None:
            self.snap.dock('right')                          # the first time: docked beside Zygote
        self.refresh_dock_buttons()
        self.panel.start()

    # ---- window or tab -----------------------------------------------------------------------------------------------------------
    def refresh_dock_buttons(self):
        self.separate_button.setVisible(not self.in_tab)         # in the tab there is nothing to separate
        self.dock_button.setVisible(not self.in_tab)
        self.undock_button.setVisible(self.in_tab)
        self.separate_button.setEnabled(self.snap.side is not None)

    def separate_pressed(self):
        self.snap.separate(pop=True)

    def dock_pressed(self):
        self.main.dock_chatbot()

    def undock_pressed(self):
        self.main.undock_chatbot()

    def enter_tab(self, page):
        """The panel (bar and page) moves into `page` (the tab's page); the window hides."""
        self.tab_page = page
        page.layout().addWidget(self.panel)
        self.in_tab = True
        self.snap.watch(False)
        self.snap.ghost.hide()
        self.hide()
        self.refresh_dock_buttons()

    def leave_tab(self):
        """The panel goes back into the window (the page is the same one, nothing reloads); the window shows."""
        self.layout().addWidget(self.panel)
        self.in_tab = False
        self.tab_page = None
        self.show()
        self.refresh_dock_buttons()

    # ---- place, snap, state ------------------------------------------------------------------------------------------------
    def restore_place(self):
        """The place and size of the last time (this computer). A place that is off every screen is brought back onto one (the Log says so once); then it snaps if near Zygote."""
        saved = core.chatbot_geometry(self.project)
        if saved is None:
            return
        x, y, width, height = saved
        spot = QRect(x, y, width, height)
        screens = [screen.availableGeometry() for screen in QGuiApplication.screens()]
        if screens and not any(area.intersects(spot) for area in screens):
            area = screens[0]
            spot = QRect(area.x() + 40, area.y() + 40, min(width, area.width() - 80), min(height, area.height() - 80))
            self.where_note = 'The saved place of this window was off every screen: it is back on the screen.'
        self.setGeometry(spot)

    def moveEvent(self, event):
        super().moveEvent(event)
        self.snap.chat_moved()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.snap.chat_resized()

    def changeEvent(self, event):
        if event.type() == QEvent.WindowStateChange:
            self.snap.state_changed(self, self.main)
        if event.type() == QEvent.ActivationChange:
            self.snap.activated(self, self.main)
        super().changeEvent(event)

    def snap_to_main(self):
        self.snap.main_moved()

    def main_activated(self):
        self.snap.activated(self.main, self)

    def main_state_changed(self):
        self.snap.state_changed(self.main, self)

    # ---- closing ----------------------------------------------------------------------------------------------------------
    def close_for_zygote(self):
        """Zygote (or another project) ends this window: the project's record keeps it "open", so a normal start opens it again."""
        self.zygote_closing = True
        self.close()

    def closeEvent(self, event):
        if self.in_tab:
            self.layout().addWidget(self.panel)                  # the panel goes back into the window first, the tab goes (the saved mode stays 'tab')
            self.in_tab = False
            self.main.remove_chatbot_tab()
        self.snap.close()
        frame = self.geometry()
        core.set_chatbot_geometry(self.project, (frame.x(), frame.y(), frame.width(), frame.height()))
        if self.zygote_closing:
            self.panel.close_for_zygote()
        else:
            self.panel.close_by_person()
        self.closed.emit()
        super().closeEvent(event)
