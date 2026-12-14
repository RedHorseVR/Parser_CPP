"""What the Chatbot tab shows before a chat address is chosen, or when Select chatbot is chosen (Z 2.19.62): black where the chat page goes, with ONE button floating
in the middle, "Click here to set up your chatbot". The click opens the picker over the same black.

The picker lists first the chatbots this project already has (yellow, with a star, in the order of Chatbot settings: choosing one opens the chat address the project saved
for it), then the other chatbots of data\\chatbots.json (Claude first) with the address each opens, and "Other..." (a typed address). Connect keeps the choice in the
project's chat addresses (ticked, first) and tells the panel; whether the chatbot is new to the project says whether the hello is typed. Cancel (only when a chat page is
behind this one) goes back to it. Nothing here talks to a chatbot."""
from urllib.parse import urlparse

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget

from functional import core
from ui_ux.theme import Theme

OTHER = 'Other…'
SETUP_MESSAGE = 'Click here to set up your chatbot'
PICK_LINE = 'Select a chatbot…'                           # Z 2.20.2: the list's first line while the project has no chatbot (nothing is preselected)
OTHER_HINT = "Paste the address of your chatbot's chat page"
MARK = '\u2605 '                                          # the star of a chatbot the project already has (the color is never the only sign)
HAVE_TEXT = {'dark': QColor('#f2d000'), 'light': QColor('#8a6d00')}   # yellow TEXT (no yellow background) for the project's own chatbots; the light theme gets a dark gold, yellow would not read on white
ADD_QUESTION = 'Add this chatbot to your project?'
SHARE_TICK = 'Also share this login with Zygote, so other projects open it signed in'      # Z 2.20.17 (Luis): on by default; unticked keeps the login tied to this one project
HAVE_TIP = 'A chat this project already has. It opens where you left it.'                    # Z 2.20.17: the hover texts of the picker
NEW_TIP = 'This opens a login to this chatbot.'


class ChatbotSetup(QWidget):
    heard = Signal(str)
    connected = Signal(str, bool)                          # the address that was chosen and kept, and whether the project had no chatbot of that site before
    cancelled = Signal()

    def __init__(self, project, helper=None):
        super().__init__(None)
        self.project = project
        self.share_login = False                           # Z 2.20.17: what the tick of the add question said (the last time it was asked)
        self.helper = helper                               # None = the primary chat; else a helper's id: it reads the project's chatbots but keeps its choice in its own record
        self.setObjectName('chatsetup')
        self.setAttribute(Qt.WA_StyledBackground, True)
        outer = QVBoxLayout(self)
        outer.addStretch(1)
        self.message = QPushButton(SETUP_MESSAGE)
        self.message.setToolTip('Choose the chatbot this project talks to. Zygote opens its page here, in this tab.')
        self.message.clicked.connect(self.show_picker)
        outer.addWidget(self.message, 0, Qt.AlignHCenter)
        self.picker = QWidget()
        column = QVBoxLayout(self.picker)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(QLabel('Chatbot:'))
        self.combo = QComboBox()
        self.combo.currentIndexChanged.connect(self.choice_changed)
        row.addWidget(self.combo)
        self.connect_button = QPushButton('Connect')
        self.connect_button.setToolTip('Keep this chatbot for the project (Project settings > Chatbot settings shows it) and open its page.')
        self.connect_button.clicked.connect(self.connect_pressed)
        row.addWidget(self.connect_button)
        self.cancel_button = QPushButton('Cancel')
        self.cancel_button.setToolTip('Back to the chat page you came from.')
        self.cancel_button.clicked.connect(self.cancelled)
        self.cancel_button.hide()
        row.addWidget(self.cancel_button)
        row.addStretch(1)
        column.addLayout(row)
        self.other = QLineEdit()
        self.other.setPlaceholderText(OTHER_HINT)
        self.other.setMinimumWidth(320)
        self.other.hide()
        column.addWidget(self.other, 0, Qt.AlignHCenter)
        self.picker.hide()
        outer.addWidget(self.picker)
        outer.addStretch(1)
        self.fill()

    def fill(self):
        """The list again from the project's own addresses (they change when a chatbot is connected) and the free chatbots."""
        found, first = core.free_chatbots()
        self.combo.blockSignals(True)
        self.combo.clear()
        have = core.chatbots(self.project)
        sites = {urlparse(one['url']).netloc for one in have}
        for one in have:
            title = core.chat_title(self.project, one['url'])           # Z 2.19.104: a saved conversation shows its name, not its address
            self.combo.addItem(f'{MARK}{core.chatbot_name(one["url"])}: {core.short_title(title)}' if title else f'{MARK}{core.chatbot_name(one["url"])}   {one["url"]}', one['url'])
            at = self.combo.count() - 1
            self.combo.setItemData(at, QBrush(HAVE_TEXT[Theme.mode]), Qt.ForegroundRole)
            self.combo.setItemData(at, HAVE_TIP, Qt.ToolTipRole)
        for one in found:                                               # Z 2.19.104: every chatbot is also offered as a plain new chat, even when the project has a saved conversation on it
            self.combo.addItem(f'{one["name"]}   {one["url"]}', one['url'])
            self.combo.setItemData(self.combo.count() - 1, NEW_TIP, Qt.ToolTipRole)
        self.combo.addItem(OTHER, '')
        if have:
            self.combo.setCurrentIndex(0)
        else:                                                           # Z 2.20.2 (Luis): no chatbot is preselected for a project that has none: the first line is a request to pick one
            self.combo.insertItem(0, PICK_LINE, None)
            self.combo.setCurrentIndex(0)
        self.combo.blockSignals(False)
        self.other.setVisible(self.combo.currentText() == OTHER)

    def preselect(self, url):
        """The picker opens on the chatbot this panel is using now (the same site), when the list has it."""
        site = urlparse(url or '').netloc
        for at in range(self.combo.count()):
            if site and urlparse(self.combo.itemData(at) or '').netloc == site:
                self.combo.setCurrentIndex(at)
                return

    def show_picker(self):
        self.picker.show()
        self.message.hide()

    def reset(self, picker, can_cancel=False):
        """Shown again (the panel had no address, or Select chatbot was chosen): the message, or straight the picker."""
        self.fill()
        self.cancel_button.setVisible(can_cancel)
        self.message.setVisible(not picker)
        self.picker.setVisible(picker)

    def choice_changed(self, _index):
        self.other.setVisible(self.combo.currentText() == OTHER)

    def chosen_address(self):
        if self.combo.currentText() == PICK_LINE:
            raise core.ZygoteError('Select a chatbot in the list first (Claude, ChatGPT, Gemini or Grok), then press Connect.')
        return self.other.text() if self.combo.currentText() == OTHER else self.combo.currentData()

    def ask_add(self, url):
        """The question before a new chatbot enters the project's list. A chatbot the project already has just opens (no question, no new line). Tests replace this.
        Z 2.20.17: when Zygote holds no stored login of this chatbot yet, the question carries the tick "Also share this login with Zygote" (on); `self.share_login` says what it was."""
        box = QMessageBox(QMessageBox.Question, 'Zygote — chatbot', f'{ADD_QUESTION}\n\n{core.chatbot_name(url)}   {url}', QMessageBox.Yes | QMessageBox.No, self)
        tick = None
        if core.stored_profile(url) is None and not self.helper:
            tick = QCheckBox(SHARE_TICK)
            tick.setChecked(True)
            tick.setToolTip('The login is copied into Zygote the next time this project opens (the copy needs the chat closed). Other projects then open this chatbot signed in. Untick to keep it with this project only.')
            box.setCheckBox(tick)
        answered = box.exec() == QMessageBox.Yes
        self.share_login = bool(tick is not None and tick.isChecked())
        return answered

    def connect_pressed(self):
        """Keep the address and tell the panel. A wrong address is said, nothing is kept."""
        try:
            url = core.clean_chatbot_url(self.chosen_address())
            if not url:
                raise core.ZygoteError('Type the chat address first (it starts with https://).')
            if self.helper:                                # Z 2.19.96: a helper never writes the project's chatbots (the primary); its choice is its own record
                before = str((core.helper_record(self.project, self.helper) or {}).get('url', ''))
                known = bool(before) and urlparse(url).netloc == urlparse(before).netloc
                core.update_helper(self.project, self.helper, url=url)
            else:
                known = urlparse(url).netloc in {urlparse(one['url']).netloc for one in core.chatbots(self.project)}
                if not known and not self.ask_add(url):
                    return                                 # Cancel: nothing is saved, the picker stays as it was
                core.add_chosen_chatbot(self.project, url)
                if not known and self.share_login:
                    core.request_share(self.project, url)       # Z 2.20.17: stored in Zygote at the project's next open, once the chat has been logged in to
                    self.heard.emit(f'{core.chatbot_name(url)}: its login will be stored in Zygote the next time this project opens.')
        except core.ZygoteError as error:
            self.heard.emit(str(error))
            return
        try:                                               # Z 2.20.17 (Luis): Zygote's stored login is picked up silently, before the page loads; a copy that cannot be made is said and the chat still opens (log in by hand)
            said = core.carry_in_profile(self.project, url)
        except core.ZygoteError as error:
            said = f'ERROR: {error}'
        if said:
            self.heard.emit(said)
        self.connected.emit(url, not known)
