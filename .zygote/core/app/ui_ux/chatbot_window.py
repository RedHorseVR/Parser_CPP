"""The Chatbot window (Z 2.19.46, a prototype): the project's chat page in a web view, in a window of its own beside Zygote (not modal).

A fixed bar above the page (nothing is laid over the page): Drop ZIP, Install, "Auto install", and what Zygote just heard.
Zygote hands the Make ZIP file to the page's own upload box (the page asks for a file, Zygote answers with the path: no mouse drop).
A download is caught through the web view's own messages (never by watching a folder); the Install press (or the ticked box) uses the SAME path as a dropped ZIP.
Every message between the page and Zygote is said out loud (`heard`: a toast and a Log line) so the person can see what the page says and what Zygote hears.

Processes (approved 2026-11-26): one window per project window; the web engine starts its own helper processes (about three) only when the Chatbot button is pressed;
closing the window ends them. There is no idle shutdown any more (Z 2.19.52, Luis's flagged exception: this is a window he works in, not a server; it closes with Zygote)."""
import json
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QRect, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtWidgets import QApplication, QCheckBox, QHBoxLayout, QInputDialog, QLabel, QPushButton, QVBoxLayout, QWidget
from PySide6.QtWebEngineCore import QWebEngineDownloadRequest, QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView

from functional import core
from ui_ux.window_snap import WindowSnap

BUILD_MODE_LABEL = 'Build mode'                     # the label of the button (a placeholder name: it is changed here, in this one place)
BUILD_MODE_TEXT = 'text mode'                       # what the button types into the page's box
BUILD_MODE_STOP_NOT_FOUND = 'Could not find stop button'
# One page script does the whole job: press the voice conversation's stop control when there is one, then put the text into the page's box.
# It answers {stopped: bool, typed: bool}. The words a stop control may carry are listed here.
BUILD_MODE_SCRIPT = '''(function () {
  var words = /^(stop|end)( the)?( voice| conversation| session| call)?$/i, stopped = false;
  var buttons = document.querySelectorAll('button, [role="button"]');
  for (var i = 0; i < buttons.length; i++) {
    var name = (buttons[i].getAttribute('aria-label') || buttons[i].getAttribute('title') || buttons[i].textContent || '').trim();
    if (words.test(name)) { buttons[i].click(); stopped = true; break; }
  }
  var box = document.querySelector('[contenteditable="true"], textarea');
  var typed = false;
  if (box) { box.focus(); typed = document.execCommand('insertText', false, %s); }
  return {stopped: stopped, typed: typed};
})()'''


class ChatbotPage(QWebEnginePage):
    """The page: it answers the page's file-chooser with the armed file, and says what the page asks for."""
    heard = Signal(str)
    armed_changed = Signal(object)                    # the armed file (a Path) or None once the page took it

    def __init__(self, profile, parent=None):
        super().__init__(profile, parent)
        self.pick = None                                  # the file the next file chooser gets (set by Drop ZIP, used once)
        self.microphone_host = ''                         # the host of the ticked chat address when "Use microphone" is ticked; '' = the microphone is refused
        if hasattr(self, 'permissionRequested'):
            self.permissionRequested.connect(self.refuse_permission)

    def arm(self, path):
        self.pick = path
        self.armed_changed.emit(path)

    def chooseFiles(self, mode, old_files, accepted_types):
        if self.pick is not None:
            path, self.pick = self.pick, None
            self.armed_changed.emit(None)
            self.heard.emit(f'The page asked for a file: Zygote gave {Path(path).name}')
            return [str(path)]
        self.heard.emit('The page asked for a file (no ZIP is armed: press Drop ZIP first)')
        return super().chooseFiles(mode, old_files, accepted_types)

    def refuse_permission(self, permission):
        """Only the microphone, only for the ticked chat address and only while "Use microphone" is ticked, is granted (the page's own voice button then turns it on).
        Camera, location and everything else: never given."""
        kind = permission.permissionType()
        name = kind.name
        host = permission.origin().host()
        if kind == permission.PermissionType.MediaAudioCapture and self.microphone_host and host == self.microphone_host:
            self.heard.emit(f'The page asked for the microphone: given ({host})')
            permission.grant()
            return
        self.heard.emit(f'The page asked for permission ({name}, {host or "unknown page"}): not given')
        permission.deny()


class ChatZoom(QObject):
    """Ctrl + wheel over the chat page zooms the chat page and nothing else; the size is kept per project (core zoom 'chat'; a page factor)."""
    SMALLEST = 0.25
    LARGEST = 5.0

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        QApplication.instance().installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Wheel and event.modifiers() & Qt.ControlModifier and isinstance(watched, QWidget) and self.view.isAncestorOf(watched):
            self.step(1 if event.angleDelta().y() > 0 else -1)
            return True
        return False

    def step(self, direction):
        self.view.setZoomFactor(min(self.LARGEST, max(self.SMALLEST, round(self.view.zoomFactor() + 0.1 * direction, 2))))

    def close(self):
        QApplication.instance().removeEventFilter(self)


class ChatbotWindow(QWidget):
    heard = Signal(str)
    closed = Signal()

    def __init__(self, main, project, url):
        super().__init__(None)
        self.main = main
        self.project = Path(project)
        self.url = url
        self.waiting = None                                # the downloaded ZIP that waits for the Install press
        self.setWindowTitle(f'Chatbot {core.project_name(self.project)}')       # Z 2.19.51: not "Zygote — Chatbot": two windows both starting with Zygote were confusing
        self.resize(1000, 820)
        self.snap = WindowSnap(self, main)
        self.restore_place()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        self.body = QWidget()                              # the bar, the ready line and the page: the one thing that moves between the window and the tab
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.body)
        self.in_tab = False
        self.tab_page = None
        bar = QHBoxLayout()
        self.drop_button = QPushButton('Drop ZIP')
        self.drop_button.setToolTip("Gets the ZIP Make ZIP made last ready: then press the page's own attach / upload button and Zygote picks the file for it.")
        self.install_button = QPushButton('Install')
        self.install_button.setToolTip('Installs the ZIP that was just downloaded, with the same checks as a ZIP dropped on Zygote.')
        self.install_button.setEnabled(False)
        self.auto_box = QCheckBox('Auto install')
        self.auto_box.setToolTip('Off (the usual): a finished download waits for the Install press. On: the update starts when the download ends (the same checks run).')
        self.auto_box.setChecked(core.chatbot_auto_install(self.project))
        self.new_button = QPushButton('New chat')
        self.new_button.setToolTip("Opens a fresh chat (the site's start page) and gets the latest ZIP ready for it. The saved chat address stays as it is.")
        self.email_button = QPushButton('Paste email')
        self.email_button.setToolTip('Types your sign-in email (Project settings > AI settings) into the box the page has in front. Asks for it once when there is none. Ctrl+V still pastes text and pictures.')
        self.build_button = QPushButton(BUILD_MODE_LABEL)
        self.build_button.setToolTip(f'Stops the voice conversation (when the page has a stop control), types "{BUILD_MODE_TEXT}" into the page\'s box and presses Enter.')
        self.separate_button = QPushButton('Separate')
        self.separate_button.setToolTip('The Chatbot window and Zygote are docked: moving or resizing one moves or resizes the other. Separate frees them from each other (dragging one near the other docks them again).')
        self.dock_button = QPushButton('Dock to Zygote')
        self.dock_button.setToolTip('Moves this chat into the Chatbot tab of the bottom area of Zygote (the page stays as it is, nothing reloads).')
        self.undock_button = QPushButton('Undock')
        self.undock_button.setToolTip('Takes this chat out of the Chatbot tab and back into its own window.')
        self.ready = QLabel('')
        self.ready.setStyleSheet('font-weight: bold;')
        self.status = QLabel('')
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        for widget in (self.drop_button, self.install_button, self.auto_box, self.new_button, self.email_button):
            bar.addWidget(widget)
        bar.addWidget(self.status, 1)
        for widget in (self.build_button, self.separate_button, self.dock_button, self.undock_button):
            bar.addWidget(widget)                            # far right
        for button in (self.drop_button, self.install_button, self.new_button, self.email_button, self.build_button, self.separate_button, self.dock_button, self.undock_button):
            button.setObjectName('toolbutton')
            button.setFixedHeight(22)                        # half height, like the buttons of the Console bar
        self.undock_button.hide()                            # only while the chat is in the tab
        self.body_layout.addLayout(bar)
        self.body_layout.addWidget(self.ready)                        # "Ready: <zip>" stays here while a ZIP is armed (the toast is only a moment)
        self.ready.hide()
        self.storage = core.chatbot_folder(self.project)
        (self.storage / 'downloads').mkdir(parents=True, exist_ok=True)
        self.profile = QWebEngineProfile(f'zygote-chatbot-{abs(hash(str(self.project)))}')      # no parent: it is deleted after the page, in closeEvent
        self.profile.setPersistentStoragePath(str(self.storage / 'profile'))
        self.profile.setCachePath(str(self.storage / 'cache'))
        self.profile.setDownloadPath(str(self.storage / 'downloads'))
        self.page = ChatbotPage(self.profile, self)
        if core.chatbot_microphone(self.project):
            self.page.microphone_host = QUrl(url).host()
        self.view = QWebEngineView(self)
        self.view.setPage(self.page)
        self.body_layout.addWidget(self.view, 1)
        self.chat_zoom = ChatZoom(self.view)
        self.snap.on_change = self.refresh_dock_buttons
        self.separate_button.clicked.connect(self.snap.separate)
        self.dock_button.clicked.connect(self.dock_pressed)
        self.undock_button.clicked.connect(self.undock_pressed)
        self.build_button.clicked.connect(self.build_mode)
        self.drop_button.clicked.connect(self.drop_zip)
        self.install_button.clicked.connect(lambda: self.install_pressed(False))
        self.new_button.clicked.connect(self.new_chat)
        self.email_button.clicked.connect(self.paste_email)
        self.auto_box.toggled.connect(self.auto_changed)
        self.page.heard.connect(self.say)
        self.page.armed_changed.connect(self.show_ready)
        self.page.loadStarted.connect(lambda: self.say('Page: loading ...', 'Loading'))
        self.page.loadFinished.connect(lambda ok: self.say('Page: loaded' if ok else 'Page: did not load', 'Loaded' if ok else 'Did not load'))
        self.page.loadFinished.connect(self.page_loaded)
        self.page.titleChanged.connect(lambda title: self.say(f'Page title: {title}', None))
        self.profile.downloadRequested.connect(self.download_requested)
        self.page.urlChanged.connect(self.url_changed)
        self.fell_back = False

    def start(self):
        """Load the chat page (after the owner has connected `heard`, so the first messages are heard)."""
        self.say(f'Opened {self.url}')
        if self.where_note:
            self.say(self.where_note)
        self.snap.release()                                  # a place near Zygote docks
        if self.snap.side is None and core.chatbot_geometry(self.project) is None:
            self.snap.dock('right')                          # the first time: docked beside Zygote
        self.refresh_dock_buttons()
        self.view.setZoomFactor(self.saved_zoom)
        self.view.load(QUrl(self.url))

    # ---- what Zygote hears and says ---------------------------------------------------------------------------------
    STATUS_MAX = 40                                           # the status line holds short states only; a longer message is a toast and a Log line (heard)

    def say(self, text, status=''):
        """Tell the owner (toast and Log). The status line shows `status` (a short state such as "Downloading"); with no `status` given it shows the text itself when that is
        short, else it stays as it is; status=None leaves it as it is."""
        if status == '':
            status = text if len(text) <= self.STATUS_MAX else None
        if status is not None:
            self.status.setText(status)
        self.heard.emit(text)

    # ---- Drop ZIP -------------------------------------------------------------------------------------------------------
    def drop_zip(self):
        path = core.last_zip(self.project)
        if path is None:
            self.say('No ZIP to hand over yet: press Make ZIP in Zygote first.')
            return
        self.page.arm(path)
        self.say(f"{path.name} is ready: press the page's attach / upload button and Zygote picks it.")

    def show_ready(self, path):
        """The line under the bar: which ZIP is armed, until the page takes it."""
        self.ready.setVisible(path is not None)
        self.ready.setText(f'Ready: {Path(path).name}  (press the page\'s upload button)' if path is not None else '')

    # ---- Paste, New chat, Copy email -------------------------------------------------------------------------------------
    def new_chat(self):
        """A fresh chat: the start page of the site of the saved address (the saved address itself is not changed), with the latest ZIP armed for the page's upload."""
        url = QUrl(self.url)
        start = url.resolved(QUrl('/'))                         # the site's start page (the same host and port)
        self.view.load(start)
        self.say(f'New chat: {start.toString()}')
        if core.last_zip(self.project) is not None:
            self.drop_zip()

    def ask_email(self):
        """The one-time box when this computer has no email yet. The text typed, or '' when it was cancelled. Tests replace this."""
        text, ok = QInputDialog.getText(self, 'Chatbot: email', 'There is no email in Settings.\nType your email here.\nTo change it later, go to Project settings > AI settings.')
        return text.strip() if ok else ''

    def paste_email(self):
        """Paste email: the email of this computer's settings, read now, typed into the box the page has in front. None saved: the box asks, saves it, then types it."""
        email = core.chatbot_email(self.project)
        if not email:
            email = self.ask_email()
            if not email:
                self.say('No email typed: nothing pasted.')
                return
            try:
                core.set_chatbot_email(self.project, email)
            except core.ZygoteError as error:
                self.say(str(error))
                return
        self.view.setFocus()
        self.page.runJavaScript(f'document.execCommand("insertText", false, {json.dumps(email)});')
        self.say('Email pasted', 'Email pasted')            # Z 2.20.25.23 (Luis): the Log names the action, never the address

    # ---- Build mode ----------------------------------------------------------------------------------------------------------
    def build_mode(self):
        """Build mode: one press stops the voice conversation (when the page's stop control is found), types the words into the page's box and presses Enter."""
        self.view.setFocus()
        self.page.runJavaScript(BUILD_MODE_SCRIPT % json.dumps(BUILD_MODE_TEXT), self.build_mode_done)

    def build_mode_done(self, found):
        found = found or {}
        if not found.get('stopped'):
            self.say(BUILD_MODE_STOP_NOT_FOUND)
        if not found.get('typed'):
            self.say("Could not type into the page's box: nothing was sent.")
            return
        self.press_enter()
        self.say(f'{BUILD_MODE_LABEL}: "{BUILD_MODE_TEXT}" sent', f'{BUILD_MODE_LABEL} sent')

    def press_enter(self):
        """A real Enter key press for the page (key down, key up), sent to the widget that has the keyboard."""
        target = self.view.focusProxy() or self.view
        for kind in (QEvent.KeyPress, QEvent.KeyRelease):
            QApplication.sendEvent(target, QKeyEvent(kind, Qt.Key_Return, Qt.NoModifier, '\r'))

    # ---- window or tab -----------------------------------------------------------------------------------------------------------
    def refresh_dock_buttons(self):
        self.separate_button.setVisible(not self.in_tab)         # in the tab there is nothing to separate
        self.dock_button.setVisible(not self.in_tab)
        self.undock_button.setVisible(self.in_tab)
        self.separate_button.setEnabled(self.snap.side is not None)

    def dock_pressed(self):
        self.main.dock_chatbot()

    def undock_pressed(self):
        self.main.undock_chatbot()

    def enter_tab(self, page):
        """The body (bar and page) moves into `page` (the tab's page); the window hides."""
        self.tab_page = page
        page.layout().addWidget(self.body)
        self.in_tab = True
        self.snap.watch(False)
        self.snap.ghost.hide()
        self.hide()
        self.refresh_dock_buttons()

    def leave_tab(self):
        """The body goes back into the window (the page is the same one, nothing reloads); the window shows."""
        self.layout().addWidget(self.body)
        self.in_tab = False
        self.tab_page = None
        self.show()
        self.refresh_dock_buttons()

    # ---- downloads --------------------------------------------------------------------------------------------------------
    def download_requested(self, request):
        """The page offers a download: it goes to the chatbot folder (the old file of the same name is replaced), and the web view's own messages tell when it is done."""
        name = request.downloadFileName() or 'download'
        folder = self.storage / 'downloads'
        (folder / name).unlink(missing_ok=True)
        request.setDownloadDirectory(str(folder))
        request.setDownloadFileName(name)
        request.isFinishedChanged.connect(lambda request=request: self.download_finished(request))
        self.say(f'Download started: {name}', 'Downloading')
        request.accept()

    def download_finished(self, request):
        if not request.isFinished():
            return
        name = request.downloadFileName()
        path = Path(request.downloadDirectory()) / name
        if request.state() != QWebEngineDownloadRequest.DownloadCompleted:
            self.say(f'Download did not finish: {name}')
            return
        self.say(f'Download finished: {name}', 'Download ready' if path.suffix.lower() == '.zip' else 'Downloaded')
        if path.suffix.lower() != '.zip':
            self.say(f'{name} is not a ZIP: it is kept in the chatbot folder and is not installed.')
            return
        self.waiting = path
        self.install_button.setEnabled(True)
        if self.auto_box.isChecked():
            self.install_pressed(True)
        else:
            self.say(f'{name} arrived: press Install.', 'Download ready')

    def install_pressed(self, automatic=False):
        path = self.waiting
        if path is None or not path.is_file():
            self.say('No downloaded ZIP is waiting.')
            return
        self.main.guarded(lambda: self.main.install_downloaded(path, automatic))
        if not path.is_file():                                   # taken in: the file was used up
            self.waiting = None
            self.install_button.setEnabled(False)

    def auto_changed(self, on):
        core.set_chatbot_auto_install(self.project, on)
        self.say('Auto install: ' + ('ON' if on else 'off'))

    # ---- place, snap, state ------------------------------------------------------------------------------------------------
    saved_zoom = 1.0                                          # set by the owner (MainWindow.open_chatbot) from the project's kept zoom before start()
    where_note = ''
    zygote_closing = False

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
        super().changeEvent(event)

    def snap_to_main(self):
        self.snap.main_moved()

    def main_state_changed(self):
        self.snap.state_changed(self.main, self)

    def url_changed(self, url):
        """The page moved to another address: a chat page of the same site becomes the saved address of this project (sign-in and other pages never do)."""
        address = url.toString()
        if core.chat_address_ok(self.url, address) and core.set_chosen_chatbot_url(self.project, address):
            self.url = address
            self.heard.emit(f'Saved chat address: {address}')

    def page_loaded(self, ok):
        """The saved address did not load: the front page of the same site opens instead, once, and the Log says so."""
        if ok or self.fell_back:
            return
        start = QUrl(self.url).resolved(QUrl('/'))
        if start == QUrl(self.url):
            return
        self.fell_back = True
        self.say(f'The saved chat address did not load: the front page {start.toString()} opens instead.')
        self.view.load(start)

    # ---- closing ----------------------------------------------------------------------------------------------------------
    def close_for_zygote(self):
        """Zygote (or another project) ends this window: the project's record keeps it "open", so a normal start opens it again."""
        self.zygote_closing = True
        self.close()

    def closeEvent(self, event):
        if self.in_tab:
            self.layout().addWidget(self.body)                  # the page goes back into the window first, the tab goes (the saved mode stays 'tab')
            self.in_tab = False
            self.main.remove_chatbot_tab()
        self.snap.close()
        self.chat_zoom.close()
        frame = self.geometry()
        core.set_chatbot_geometry(self.project, (frame.x(), frame.y(), frame.width(), frame.height()))
        if not self.zygote_closing:
            core.set_chatbot_open(self.project, False)           # the person closed it: it stays closed at the next start
        self.view.setPage(None)                                  # the page first, then the profile: the web engine's helper processes end with them
        self.page.destroyed.connect(self.profile.deleteLater)
        self.page.deleteLater()
        self.closed.emit()
        super().closeEvent(event)
