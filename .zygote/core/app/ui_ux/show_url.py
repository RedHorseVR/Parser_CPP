"""Z 2.20.10 (Luis): "Show URL" of a chatbot browser window's right-click menu (right under Reload). A NON-MODAL panel with a long box holding the address the page is on: copy it, or edit it or paste a new
one and press Go. The panel has its own Back and Forward buttons (the same history as the page: you can come back to where you started) and "Open in outside browser" (the person's own browser, for an
address they want outside Zygote; one press, one hand-over to the system). ONE class for every chatbot window (main and helpers share the view). The box follows the page by the page's own signal: no timer."""
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget


class ShowUrlPanel(QWidget):
    """The panel of ONE chatbot view. Closing it hides it; the view shows the same panel again."""

    def __init__(self, view):
        super().__init__(view.window(), Qt.Window)
        self.view = view
        self.setWindowTitle('Show URL')
        self.setMinimumWidth(640)
        layout = QVBoxLayout(self)
        self.box = QLineEdit()
        self.box.setClearButtonEnabled(True)
        self.box.returnPressed.connect(self.go)
        layout.addWidget(self.box)
        self.status = QLabel('')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        self.back_button = QPushButton('Back')
        self.back_button.clicked.connect(self.view.back)
        self.forward_button = QPushButton('Forward')
        self.forward_button.clicked.connect(self.view.forward)
        self.copy_button = QPushButton('Copy')
        self.copy_button.clicked.connect(self.copy)
        self.go_button = QPushButton('Go')
        self.go_button.clicked.connect(self.go)
        self.outside_button = QPushButton('Open in outside browser')
        self.outside_button.clicked.connect(self.open_outside)
        for button in (self.back_button, self.forward_button, self.copy_button, self.go_button):
            row.addWidget(button)
        row.addStretch(1)
        row.addWidget(self.outside_button)
        layout.addLayout(row)
        self.view.urlChanged.connect(self.follow)
        self.view.loadFinished.connect(self.refresh_history)
        self.follow(self.view.url())

    def follow(self, url):
        """The page moved (its own signal): the box shows where it is now, and the history buttons say whether there is somewhere to go."""
        self.box.setText(url.toString())
        self.status.setText('')
        self.refresh_history()

    def refresh_history(self, *_):
        history = self.view.history()
        self.back_button.setEnabled(history.canGoBack())
        self.forward_button.setEnabled(history.canGoForward())

    def typed(self):
        """The address in the box as a URL (Qt's own reading of what a person types: example.org becomes http://example.org, which a site redirects to https); an empty box is no address."""
        return QUrl.fromUserInput(self.box.text().strip()) if self.box.text().strip() else QUrl()

    def go(self):
        """Go: the page loads the address in the box. Said loudly when the box holds none."""
        url = self.typed()
        if not url.isValid() or url.isEmpty():
            self.status.setText('That is not an address the browser can open.')
            return
        self.view.setUrl(url)

    def copy(self):
        QGuiApplication.clipboard().setText(self.box.text())
        self.status.setText('Copied.')

    def open_outside(self):
        """The address in the box goes to the person's own browser (Chrome, Edge, Safari ...). Said loudly when the system could not take it."""
        url = self.typed()
        if not url.isValid() or url.isEmpty() or not QDesktopServices.openUrl(url):
            self.status.setText('The outside browser could not be opened with that address.')
