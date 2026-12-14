"""The MCP controls panel (Z 2.19.126.65, was the setup panel): a small window that stays open (it does not block the main window) until MCP is pressed off; its X does not end it.
It opens beside the connectors page of the chatbot's website and holds what the person pastes there: the e-mail (to log in), the server address the tunnel gave, and the
project's name (the connector's name). Each row SHOWS the text it copies. A last button opens the connectors page again if the browser was closed.
It ends with the bridge (the MCP button out, the red X, the window closing). It starts nothing and keeps nothing."""
from functools import partial

from PySide6.QtCore import QByteArray, QPoint, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QCheckBox, QGridLayout, QLabel, QPushButton, QWidget

from functional import core
from ui_ux.cylon import Cylon

WAITING = 'waiting for the tunnel to give its address…'
NO_EMAIL = 'no e-mail is set (Settings)'


class McpPanel(QWidget):
    allow_changed = Signal(bool)
    close_requested = Signal()

    LOGO = 40                                                  # the two logos of the header, in pixels

    def __init__(self, project_name, email, connectors_page, steps, parent=None, company=''):
        super().__init__(parent, Qt.Tool | Qt.WindowStaysOnTopHint)      # Z 2.19.126.93 (Luis): on top of every window at first, because the browser it opens would hide it; the first press of a button in it lets it go (
        self.on_top = True
        self.setWindowTitle(f'MCP controls: {project_name}')
        self.ending = False                                       # only MCP off ends the panel (mcp_off sets it)
        self.connectors_page = connectors_page
        self.texts = {'email': email or '', 'address': '', 'name': project_name}
        grid = QGridLayout(self)
        self.shown = {}
        self.buttons = {}
        # Z 2.20.23 (Luis): the header: the MCP logo at the left, the Zygote logo at the right, "MCP portal" between them
        self.mcp_logo, self.zygote_logo = QLabel(), QLabel()
        for logo in (self.mcp_logo, self.zygote_logo):
            logo.setFixedSize(self.LOGO, self.LOGO)
        self.mcp_logo.setPixmap(self.mcp_pixmap(self.LOGO))
        self.zygote_logo.setPixmap(QIcon(str(core.ICON_FILE)).pixmap(self.LOGO, self.LOGO))
        self.title = QLabel('MCP portal')
        self.title.setAlignment(Qt.AlignCenter)
        self.title.setStyleSheet('font-size: 18px; font-weight: bold;')
        grid.addWidget(self.mcp_logo, 0, 0)
        grid.addWidget(self.title, 0, 1, 1, 4)
        grid.addWidget(self.zygote_logo, 0, 5, Qt.AlignRight)
        # row 1: the three copy buttons in a row
        for column, (key, title) in enumerate((('email', 'E-mail'), ('address', 'Server address'), ('name', 'Name'))):
            button = QPushButton(f'Copy {title.lower()}')
            button.clicked.connect(partial(self.copy, key))
            self.buttons[key] = button
            grid.addWidget(button, 1, column * 2, 1, 2)
        # row 2: the server address, the whole width (the eye under it while the tunnel has no address)
        address = QLabel()
        address.setTextInteractionFlags(Qt.TextSelectableByMouse)
        address.setWordWrap(True)
        self.shown['address'] = address
        grid.addWidget(address, 2, 0, 1, 6)
        self.eye = Cylon(self, height=8)                          # Z 2.19.126.92 (Luis, authorized): the Cylon eye moves while the tunnel has not given its address (the same class as the loading cover)
        grid.addWidget(self.eye, 3, 0, 1, 6)
        # row 4: the e-mail and the name to paste, and at the far right Always allow (unticked: it is little tested)
        for column, key in ((0, 'email'), (2, 'name')):
            label = QLabel()
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.shown[key] = label
            grid.addWidget(label, 4, column, 1, 2)
        self.allow_box = QCheckBox('Always allow')
        self.allow_box.setToolTip('Zygote presses the chat page\'s Allow button on a card of this connector, for this MCP session only.')
        self.allow_box.toggled.connect(self.allow_changed)         # off at the start of every session
        grid.addWidget(self.allow_box, 4, 4, 1, 2, Qt.AlignRight)
        # row 5: the button on the left half, the company's name (larger) on the right half
        self.open_button = QPushButton('Open connection page')
        self.open_button.clicked.connect(self.open_clicked)
        grid.addWidget(self.open_button, 5, 0, 1, 3)
        self.company = QLabel(company)
        self.company.setAlignment(Qt.AlignCenter)
        self.company.setStyleSheet('font-size: 20px; font-weight: bold;')
        grid.addWidget(self.company, 5, 3, 1, 3)
        steps_label = QLabel(steps)                                  # the steps of the chatbot in use stand under the button
        steps_label.setWordWrap(True)
        grid.addWidget(steps_label, 6, 0, 1, 6)
        self.refresh()

    @staticmethod
    def mcp_pixmap(size):
        """The MCP logo (app_tree/assets/ui/mcp.svg) in the text colour of the window, `size` pixels square."""
        color = QApplication.palette().windowText().color().name()
        text = core.ui_picture('mcp.svg').read_text(encoding='utf-8').replace('currentColor', color)
        pix = QPixmap(size, size)
        pix.fill(Qt.transparent)
        painter = QPainter(pix)
        QSvgRenderer(QByteArray(text.encode('utf-8'))).render(painter)
        painter.end()
        return pix

    def refresh(self):
        """Every row shows what its button copies; a row with nothing yet says so and its button waits."""
        empty = {'email': NO_EMAIL, 'address': WAITING, 'name': ''}
        for key, label in self.shown.items():
            text = self.texts[key]
            label.setText(text or empty[key])
            self.buttons[key].setEnabled(bool(text))
        waiting = not self.texts['address']
        self.eye.setVisible(waiting)
        self.eye.set_running(waiting)                              # stopped the moment the address arrives

    def set_address(self, url):
        self.texts['address'] = url
        self.refresh()

    def drop_on_top(self):
        """The first press of a button in the panel: it stops staying on top of every window (it was only so the browser would not hide it at first)."""
        if self.on_top:
            self.on_top = False
            self.setWindowFlag(Qt.WindowStaysOnTopHint, False)
            self.show()

    def copy(self, key):
        self.drop_on_top()
        QApplication.clipboard().setText(self.texts[key])

    def open_clicked(self):
        self.drop_on_top()
        self.open_page()

    def open_page(self):
        QDesktopServices.openUrl(QUrl(self.connectors_page))

    def place(self, button, saved):
        """Z 2.19.126.71: open where it was left ((x, y) of its top left corner); never moved: with its top RIGHT corner at the bottom right of `button` (the Commit button), so Run, Commit, Deploy, MCP and
        the Back and Root buttons stay uncovered and the workbench is never covered. A saved place that is on no screen is the same as never moved."""
        self.adjustSize()
        if saved is not None and QGuiApplication.screenAt(QPoint(saved[0] + 20, saved[1] + 20)) is not None:
            self.move(saved[0], saved[1])
            return
        corner = button.mapToGlobal(QPoint(button.width(), button.height()))
        self.move(corner.x() - self.width(), corner.y())

    def place_now(self):
        """The top left corner as it is now, for the window to keep."""
        return self.x(), self.y()

    def closeEvent(self, event):
        """Z 2.19.126.68: the red X is the one way to end MCP. The panel does not close by itself: it asks the window (close_requested), which ends the bridge (after a question when
        a real address is up) and then closes the panel (`ending` is set by mcp_off)."""
        if self.ending:
            self.eye.set_running(False)
            super().closeEvent(event)
        else:
            event.ignore()
            self.close_requested.emit()
