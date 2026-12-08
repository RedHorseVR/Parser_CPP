"""Settings > Chatbot settings…: Z 2.19.99, the panel as Luis specified it.

From the top: the PRIMARY chatbot (no name: its AI, its chat address, the microphone), the CHATBOT HELPERS box under it (each helper: its NAME, the AI it uses, its chat address, a trash can that asks
first; a plus adds a helper), then LOCAL MODELS (the two buttons: Settings, Models) and API KEYS (TBD).

Every chatbot entry remembers ONE chat address PER AI: choosing another AI in its drop list shows the address that entry last used there (a new chat when it has none), and choosing the first AI again
brings the first address back. An entry reads and writes only its own record. What changed is written at OK; a delete acts at once."""
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QSpinBox, QGridLayout, QCheckBox, QComboBox, QDialog, QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QPushButton, QVBoxLayout

from functional import core
from ui_ux.dialogs import PathLabel, UrlLine, plus_icon


class ChatbotEntry(QFrame):
    """One chatbot: [name], AI drop list, chat address, [trash]. `name` None = the primary (it has no name); `removable` gives it the trash can (helpers only)."""
    changed = Signal()
    allow_changed = Signal(str, bool)                                      # Z 2.19.109: (site, on): Allow sending ZIP was ticked or unticked; the dialog writes it AT ONCE (one stored value, no copy)
    auto_changed = Signal(bool)                                            # Z 2.19.126.20: Auto install (the primary's tick) was ticked or unticked; the dialog writes it AT ONCE
    remove_wanted = Signal()

    def __init__(self, ais, url, root, name=None, threads=None, removable=False, helper_id=None, fill_empty=False, color=None, history=None, primary_name=None, zip_state=None, auto_state=None, parent=None):
        super().__init__(parent)
        self.ais = ais                                                     # [(name, address of the AI's site)]
        self.helper_id = helper_id
        self.color = color                                                 # a helper's color (an index of core.TAB_COLORS); None for the primary
        self.colors_free = lambda entry: []                                # set by the panel: the colors no other helper entry has
        self.history = history or (lambda _site: [])                       # Z 2.19.107.1: site -> [(address, name)] the conversations Zygote saw there (primary and helpers read the same list)
        self.zip_state = zip_state if callable(zip_state) else (lambda: dict(zip_state or {}))      # Z 2.19.109: reads the ONE stored answer every time it is shown (a copy went stale)
        self.fill_empty = fill_empty                                       # the primary fills an AI's own address when it has none; a helper leaves it empty (a new chat opens)
        self.memory = dict(threads or {})                                  # site -> the chat address this entry last used there
        site = urlparse(url or root).netloc
        if url:
            self.memory[site] = url
        self.setFrameShape(QFrame.StyledPanel)
        column = QVBoxLayout(self)
        top = QHBoxLayout()
        self.name_edit = None
        if name is None and primary_name is not None:
            self.swatch = QPushButton()                                    # Z 2.19.107.1: the primary has the same row as a helper: a grey swatch (it has no color to choose) and its name ('Main' until it is renamed)
            self.swatch.setFixedSize(26, 26)
            self.swatch.setEnabled(False)
            self.swatch.setStyleSheet('QPushButton { background: #9e9e9e; border: 2px solid #888888; border-radius: 4px; }')
            self.swatch.setToolTip('The main chatbot keeps the grey of the main tab.')
            top.addWidget(self.swatch)
            self.name_edit = QLineEdit(primary_name)
            self.name_edit.setPlaceholderText('name of the main chatbot')
            self.name_edit.setToolTip('The name of the main chatbot (also on its tab).')
            self.name_edit.textChanged.connect(lambda _text: self.changed.emit())
            top.addWidget(self.name_edit, 1)
        if name is not None:
            self.swatch = QPushButton()                                    # the color this helper took; a click lists the colors still free
            self.swatch.setFixedSize(26, 26)
            self.swatch.setToolTip('The color of this helper (its tab and bar). Click to choose one of the colors not used by another helper.')
            self.swatch.clicked.connect(self.choose_color)
            top.addWidget(self.swatch)
            self.show_color()
            self.name_edit = QLineEdit(core.helper_short_name(name))
            self.name_edit.setPlaceholderText('name of this helper')
            self.name_edit.setToolTip('The name of this chatbot helper (also on its tab). Each helper has its own name.')
            self.name_edit.textChanged.connect(lambda _text: self.changed.emit())
            top.addWidget(self.name_edit, 1)
        self.combo = QComboBox()
        self.combo.setToolTip('Which AI this chatbot uses. Each AI keeps the chat this chatbot last used on it.')
        for label, address in ais:
            self.combo.addItem(label, address)
        if not any(urlparse(address).netloc == site for _label, address in ais) and site:
            self.combo.addItem(core.chatbot_name(root or url), root or url)
        self.at = max(0, next((at for at in range(self.combo.count()) if urlparse(self.combo.itemData(at)).netloc == site), 0))
        self.combo.setCurrentIndex(self.at)
        self.combo.currentIndexChanged.connect(self.ai_changed)
        top.addWidget(self.combo)
        self.trash = None
        if removable:
            self.trash = QPushButton()
            self.trash.setIcon(QIcon(str(core.ui_picture('console_clear.png'))))        # the same trash can as the Console's Clear
            self.trash.setIconSize(QSize(18, 18))
            self.trash.setToolTip('Delete this chatbot helper (asks first)')
            self.trash.clicked.connect(self.remove_wanted)
            top.addWidget(self.trash)
        column.addLayout(top)
        link = QHBoxLayout()
        link.addWidget(QLabel(core.ui_texts()['chat_link_label']))         # Z 2.19.100: says what the line is
        self.url_edit = UrlLine(url)
        self.url_edit.setPlaceholderText('drop a chat link here, or type the address (empty: a new chat opens)')
        self.url_edit.textChanged.connect(lambda _text: self.changed.emit())
        link.addWidget(self.url_edit, 1)
        self.history_box = QComboBox()                                     # Z 2.19.107.1: the conversations of the AI shown (name and address side by side); a pick fills the chat link
        self.history_box.setToolTip('The chats Zygote saw on this AI (any of this project\'s chatbots). Pick one to use its address.')
        self.history_box.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.history_box.setMinimumContentsLength(18)
        self.history_box.activated.connect(self.history_picked)
        link.addWidget(self.history_box)
        column.addLayout(link)
        self.auto_state = auto_state                                       # Z 2.19.126.20: the primary installs; its row has Auto install where a helper's has Allow sending ZIP (that tick is in the company list for every site)
        if name is None and auto_state is not None:
            self.auto_box = QCheckBox(core.chatbot_texts()['auto_install_label'])
            self.auto_box.setToolTip(core.chatbot_texts()['auto_install_tip'])
            self.auto_box.toggled.connect(self.auto_changed.emit)
            column.addWidget(self.auto_box)
        else:
            self.allow_box = QCheckBox(core.chatbot_texts()['allow_zip_label'])      # Z 2.19.108: Allow sending ZIP, per chatbot site, off until ticked (grey and off where the site takes no ZIP)
            self.allow_box.toggled.connect(self.allow_toggled)
            column.addWidget(self.allow_box)
        self.show_allow()
        self.fill_history()

    def fill_history(self):
        """The drop list of the conversations of the AI now shown: its first line says what it is; each other line is the conversation's name and its address."""
        self.history_box.blockSignals(True)
        self.history_box.clear()
        self.history_box.addItem('Recent chats\u2026', '')
        for address, title in self.history(self.site()):
            self.history_box.addItem(f'{title}    {address}' if title else address, address)
        self.history_box.blockSignals(False)

    def history_picked(self, index):
        address = self.history_box.itemData(index)
        if address:
            self.url_edit.setText(address)

    def show_allow(self):
        """The tick follows the chatbot site this entry shows: on when the person allowed it, grey (and off) when the site takes no ZIP."""
        if hasattr(self, 'auto_box'):                                      # the primary: Auto install as stored now
            self.auto_box.blockSignals(True)
            self.auto_box.setChecked(bool(self.auto_state()))
            self.auto_box.blockSignals(False)
            return
        takes = core.site_takes_zip(self.combo.currentData() or '')
        texts = core.chatbot_texts()
        self.allow_box.blockSignals(True)
        self.allow_box.setEnabled(takes is not False)
        self.allow_box.setChecked(takes is not False and bool(self.zip_state().get(self.site())))
        self.allow_box.setToolTip(texts['zip_not_taken_tip'] if takes is False else texts['allow_zip_tip'])
        self.allow_box.blockSignals(False)

    def allow_toggled(self, on):
        self.allow_changed.emit(self.site(), bool(on))

    def show_color(self):
        if self.color is None:
            return
        background, _text = core.TAB_COLORS[self.color]
        self.swatch.setStyleSheet(f'QPushButton {{ background: {background}; border: 2px solid #888888; border-radius: 4px; }}')

    def choose_color(self):
        """The colors still free (no other helper has them), each drawn in its own color with its name; the choice is this helper's color at Save."""
        menu = QMenu(self)
        for at in self.colors_free(self):
            pixmap = QPixmap(16, 16)
            pixmap.fill(QColor(core.TAB_COLORS[at][0]))
            menu.addAction(QIcon(pixmap), core.TAB_COLOR_NAMES[at]).setData(at)
        chosen = menu.exec(self.swatch.mapToGlobal(self.swatch.rect().bottomLeft()))
        if chosen is not None:
            self.set_color(chosen.data())

    def set_color(self, at):
        self.color = at
        self.show_color()
        self.changed.emit()
    def site(self, at=None):
        return urlparse(self.combo.itemData(self.combo.currentIndex() if at is None else at) or '').netloc

    def ai_changed(self, index):
        """The AI changed: this entry's address for the old AI is kept, the address it last used on the new AI is shown."""
        old = self.site(self.at)
        text = self.url_edit.text().strip()
        if text:
            self.memory[old] = text
        else:
            self.memory.pop(old, None)
        self.at = index
        site = self.site()
        self.url_edit.blockSignals(True)
        self.url_edit.setText(self.memory.get(site) or (self.combo.itemData(index) if self.fill_empty else ''))
        self.url_edit.blockSignals(False)
        self.fill_history()
        self.show_allow()
        self.changed.emit()

    def values(self):
        text = self.url_edit.text().strip()
        memory = dict(self.memory)
        memory[self.site()] = text
        return {'id': self.helper_id, 'name': core.helper_full_name(self.name_edit.text()) if self.name_edit is not None and self.name_edit.text().strip() else None,
                'color': self.color, 'ai': self.combo.currentData(), 'url': text,
                'memory': {site: url for site, url in memory.items() if url}}


class ChatbotSettingsDialog(QDialog):
    """Z 2.19.99. NOT modal. Save: `saved` signal (the window writes the values, the panel stays open). Never reused after it closes."""
    saved = Signal()
    permission_changed = Signal()                                          # Z 2.19.109: a tick of Allow sending ZIP was stored: the chat bars show it
    helper_removed = Signal(str)                                               # Z 2.19.106: a helper's trash can was confirmed: the window forgets it now
    llm_settings_requested = Signal()                                          # the LLM settings button (the window opens the AI panel)
    llm_models_requested = Signal()                                            # the LLM models button (the window opens the panel read from its layout file)

    def __init__(self, folder, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Chatbot settings')
        self.setModal(False)
        self.folder = Path(folder)
        self.setMinimumWidth(600)
        self.resize(660, 640)
        self.ais = [(one['name'], one['url']) for one in core.free_chatbots()[0]]
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        where = PathLabel(str(self.folder))
        bold = where.font()
        bold.setBold(True)
        where.setFont(bold)
        top.addWidget(where, 1)
        self.save_button = QPushButton('OK')                                   # Z 2.19.106: one OK (it writes what changed and closes); no Save, no Cancel
        top.addWidget(self.save_button)
        layout.addLayout(top)
        self.error = QLabel('')
        self.error.setObjectName('error')
        layout.addWidget(self.error)
        texts = core.chatbot_texts()
        self.general_box = QGroupBox(texts['general_title'])                   # Z 2.19.109: the settings that apply to EVERY chatbot (the microphone moved here from the primary's row)
        general = QVBoxLayout(self.general_box)
        self.microphone_box = QCheckBox('Use microphone')
        self.microphone_box.setToolTip('Ticked: the chat page may use the microphone (its own voice button turns it on). Only the primary chat address gets it; any other page is refused.')
        self.microphone_box.setChecked(core.chatbot_microphone(self.folder))
        general.addWidget(self.microphone_box)
        lines_row = QHBoxLayout()
        lines_row.addWidget(QLabel(texts['page_lines_label']))
        self.lines_box = QSpinBox()
        self.lines_box.setRange(50, 20000)
        self.lines_box.setValue(core.send_page_lines(self.folder))
        self.lines_box.setToolTip(texts['page_lines_tip'])
        lines_row.addWidget(self.lines_box)
        self.smart_box = QCheckBox(texts['smart_label'])                       # the smart cut by page structure is built later: the tick is grey and says so (never a button that does nothing)
        self.smart_box.setEnabled(False)
        self.smart_box.setToolTip(texts['smart_tip'])
        lines_row.addWidget(self.smart_box)
        lines_row.addStretch(1)
        general.addLayout(lines_row)
        general.addWidget(QLabel(texts['helper_limit_note'].format(count=core.HELPER_LIMIT)))
        layout.addWidget(self.general_box)
        self.companies_box = QGroupBox(texts['companies_title'])               # Z 2.19.124.4: one line per chatbot company: Allow sending ZIP (off until ticked) and Use microphone (on until unticked); each tick acts at once
        grid = QGridLayout(self.companies_box)
        note = QLabel(texts['companies_note'])
        note.setWordWrap(True)
        grid.addWidget(note, 0, 0, 1, 4)
        self.company_zip = {}
        self.company_mic = {}
        self.company_send = {}
        for row, one in enumerate(core.companies(self.folder), start=1):
            grid.addWidget(QLabel(one['name']), row, 0)
            zip_box = QCheckBox(texts['company_zip_label'])
            if not one['takes_zip']:
                zip_box.setEnabled(False)
                zip_box.setToolTip(texts['company_zip_none_tip'])
            zip_box.toggled.connect(lambda on, site=one['site']: self.allow_wanted(site, on))
            mic_box = QCheckBox(texts['company_mic_label'])
            mic_box.toggled.connect(lambda on, site=one['site']: core.set_microphone_site(self.folder, site, on))
            send_box = QCheckBox(texts['company_send_label'])
            send_box.setToolTip(texts['company_send_tip'])
            send_box.toggled.connect(lambda on, site=one['site']: core.set_auto_send_site(self.folder, site, on))
            grid.addWidget(zip_box, row, 1)
            grid.addWidget(mic_box, row, 2)
            grid.addWidget(send_box, row, 3)
            self.company_zip[one['site']] = zip_box
            self.company_mic[one['site']] = mic_box
            self.company_send[one['site']] = send_box
        self.show_companies()
        self.microphone_box.toggled.connect(lambda on: self.show_companies())      # the general tick is the default of a company with no tick of its own
        layout.addWidget(self.companies_box)
        self.primary_box = QGroupBox('Primary chatbot')
        column = QVBoxLayout(self.primary_box)
        lines = core.chatbots(self.folder)
        first = next((one for one in lines if one['on']), None)
        self.primary_memory = {urlparse(one['url']).netloc: one['url'] for one in lines}
        self.primary_site_at_open = urlparse(first['url']).netloc if first else ''
        self.primary = ChatbotEntry(self.ais, first['url'] if first else '', self.ais[0][1] if not first else first['url'], threads=self.primary_memory, fill_empty=True,
                                    history=self.history_of, primary_name=core.helper_short_name(core.primary_name(self.folder)), zip_state=self.saved_zip, auto_state=lambda: core.chatbot_auto_install(self.folder))
        column.addWidget(self.primary)
        self.primary.auto_changed.connect(self.auto_wanted)
        layout.addWidget(self.primary_box)
        self.helpers_box = QGroupBox('Chatbot helpers')
        self.helpers_column = QVBoxLayout(self.helpers_box)
        self.entries = []                                                      # the helper entries, in order
        self.helper_rows = []                                                  # (name, chatbot) of each helper as shown
        self.empty_note = QLabel('No helpers yet. The plus adds one.')
        self.helpers_column.addWidget(self.empty_note)
        self.plus = QPushButton()
        self.plus.setIcon(plus_icon())
        self.plus.setIconSize(QSize(18, 18))
        self.plus.setFixedWidth(44)
        self.plus.setToolTip('Add a chatbot helper')
        self.plus.clicked.connect(self.add_helper)
        self.helpers_column.addWidget(self.plus, 0, Qt.AlignLeft)
        layout.addWidget(self.helpers_box)
        self.load_helpers()
        self.local_box = QGroupBox('Local models')                             # Z 2.19.106: under the chatbot helpers; the two buttons were under a bar
        llm_row = QHBoxLayout(self.local_box)
        self.llm_settings_button = QPushButton('Settings…')
        self.llm_settings_button.setToolTip('The panel of the local language models: load, unload and choose (was AI > AI settings)')
        self.llm_models_button = QPushButton('Models…')
        self.llm_models_button.setToolTip('The models panel read from its layout file (was AI > AI panel layout)')
        llm_row.addWidget(self.llm_settings_button)
        llm_row.addWidget(self.llm_models_button)
        llm_row.addStretch(1)
        layout.addWidget(self.local_box)
        self.api_box = QGroupBox('API keys')                                   # a placeholder for the panel walk-through
        api_row = QVBoxLayout(self.api_box)
        api_row.addWidget(QLabel('TBD'))
        layout.addWidget(self.api_box)
        layout.addStretch(1)
        self.say_label = QLabel('')
        layout.addWidget(self.say_label)
        self.llm_settings_button.clicked.connect(self.llm_settings_requested.emit)
        self.llm_models_button.clicked.connect(self.llm_models_requested.emit)
        self.save_button.clicked.connect(self.ok_pressed)
        self.saved_snapshot = self.snapshot()

    # ---- the helpers ---------------------------------------------------------------------------------------------------
    def make_entry(self, one):
        site = one.get('url') or one.get('chatbot') or ''
        threads = dict(one.get('threads') or {})
        entry = ChatbotEntry(self.ais, one.get('url') or '', one.get('chatbot') or site, name=one['name'], threads=threads, removable=True, helper_id=one.get('id'), color=one.get('color', 0), history=self.history_of, zip_state=self.saved_zip)
        entry.colors_free = self.colors_free
        entry.allow_changed.connect(self.allow_wanted)
        entry.remove_wanted.connect(lambda entry=entry: self.remove_entry(entry))
        return entry

    def load_helpers(self):
        """The helper entries again from the project's own record (at opening, and after Save: a helper added here then has its id)."""
        for entry in self.entries:
            self.helpers_column.removeWidget(entry)
            entry.deleteLater()
        self.entries = []
        for one in core.helpers(self.folder):
            self.add_entry(self.make_entry(one))
        self.show_empty_note()

    def history_of(self, site):
        return core.chat_history(self.folder, site)

    def saved_zip(self):
        """Z 2.19.109: the ONE stored answer (this computer): what every Allow sending ZIP tick shows."""
        return core.zip_allowed_sites(self.folder)

    def auto_wanted(self, on):
        """Z 2.19.126.20: a tick of Auto install acts AT ONCE: stored for this project, and the Zygote menu's tick and the chat bars follow (permission_changed)."""
        core.set_chatbot_auto_install(self.folder, on)
        self.permission_changed.emit()

    def allow_wanted(self, site, on):
        """Z 2.19.109: a tick of Allow sending ZIP acts AT ONCE (no OK needed): it is stored, every entry shows it, and the chat bars follow (permission_changed)."""
        core.set_zip_allowed(self.folder, site, on)
        self.refresh_allow_boxes()
        self.permission_changed.emit()

    def show_companies(self):
        """The ticks of the company list as stored now (the stored answers are the only truth: a tick changed elsewhere shows here)."""
        zips, mics = core.zip_allowed_sites(self.folder), core.microphone_sites(self.folder)
        for site, box in self.company_zip.items():
            box.blockSignals(True)
            box.setChecked(bool(zips.get(site, False)))
            box.blockSignals(False)
        for site, box in self.company_mic.items():
            box.blockSignals(True)
            box.setChecked(mics[site] if site in mics else self.microphone_box.isChecked())
            box.blockSignals(False)
        sends = core.auto_send_sites(self.folder)
        for site, box in self.company_send.items():
            box.blockSignals(True)
            box.setChecked(bool(sends.get(site, False)))
            box.blockSignals(False)

    def refresh_allow_boxes(self):
        """Z 2.19.108: the Allow sending ZIP tick is one per chatbot SITE: when one entry changes it, every other entry showing that site shows it too. Also called when a chat bar changed it (Always)."""
        for entry in [self.primary] + self.entries:
            entry.show_allow()
        self.show_companies()

    def add_entry(self, entry):
        self.entries.append(entry)
        self.helpers_column.insertWidget(len(self.entries) - 1 + 1, entry)     # after the "no helpers" note, before the plus
        self.helper_rows = [(one.name_edit.text(), one.combo.currentText()) for one in self.entries]

    def show_empty_note(self):
        self.empty_note.setVisible(not self.entries)

    def refresh_helpers(self):
        """The window deleted or changed a helper: the entries are read from the record again (nothing else is touched)."""
        self.load_helpers()
        self.saved_snapshot = self.snapshot()

    def colors_free(self, entry):
        """The colors a helper entry can take: the helper colors no OTHER helper entry has (its own stays on the list)."""
        if entry.color is None:
            return []
        return core.free_tab_colors(core.HELPER_COLORS, {one.color for one in self.entries if one is not entry}, entry.color)       # Z 2.19.101: one rule, one palette, shared with the tab's right-click Color

    def add_helper(self):
        try:
            core.check_helper_room(len(self.entries))                      # Z 2.19.101: the plus obeys the one limit (it made nine helpers in 100)
        except core.ZygoteError as error:
            self.error.setText(str(error))
            return
        number = 1
        used = {core.helper_full_name(one.name_edit.text()).casefold() for one in self.entries} | {one['name'].casefold() for one in core.helpers(self.folder)}
        while f'{core.HELPER_DEFAULT_NAME} {number}'.casefold() in used:
            number += 1
        ai = self.primary.combo.currentData()
        taken = [one.color for one in self.entries]
        color = core.next_helper_color(taken + [saved['color'] for saved in core.helpers(self.folder)])
        self.add_entry(self.make_entry({'name': f'{core.HELPER_DEFAULT_NAME} {number}', 'url': '', 'chatbot': ai, 'threads': {}, 'color': color}))
        self.show_empty_note()

    def ask_remove(self, name):
        """True = delete the helper. Tests replace this."""
        return QMessageBox.question(self, 'Zygote — chatbot helper', f'Delete the chatbot helper "{name}"?\n\nZygote forgets it when you press Save. The chat itself stays on the chatbot site.') == QMessageBox.Yes

    def remove_entry(self, entry):
        if not self.ask_remove(entry.name_edit.text().strip()):
            return
        if entry.helper_id:
            self.helper_removed.emit(entry.helper_id)                          # Z 2.19.106: a delete acts at once (the trash can already asked)
        self.entries.remove(entry)
        self.helpers_column.removeWidget(entry)
        entry.deleteLater()
        self.helper_rows = [(one.name_edit.text(), one.combo.currentText()) for one in self.entries]
        self.show_empty_note()

    # ---- the values ----------------------------------------------------------------------------------------------------
    def settings(self):
        """What Save writes: the primary's address and the other AIs' addresses it remembers; the helpers (with ids, or None for a new one); the microphone."""
        primary = self.primary.values()
        chatbots = [{'url': primary['url'], 'on': True}] if primary['url'] else []
        site = urlparse(primary['url']).netloc
        chatbots += [{'url': url, 'on': False} for other, url in primary['memory'].items() if other != site and url != primary['url']]
        return {'chatbots': chatbots, 'microphone': self.microphone_box.isChecked(), 'primary_name': self.primary.name_edit.text().strip(), 'send_page_lines': self.lines_box.value(),
                'helpers': [one.values() for one in self.entries]}

    def snapshot(self):
        return json.dumps(self.settings(), sort_keys=True)

    def check(self):
        answer = self.settings()
        try:
            for one in answer['chatbots']:
                core.clean_chatbot_url(one['url'])
            names = set()
            for one in answer['helpers']:
                core.clean_chatbot_url(one['url'])
                if not one['name']:
                    raise core.ZygoteError('A chatbot helper needs a name.')
                if one['name'].casefold() in names:
                    raise core.ZygoteError(f'Two chatbot helpers are called "{one["name"]}": each helper has its own name.')
                names.add(one['name'].casefold())
        except core.ZygoteError as error:
            self.error.setText(str(error))
            return False
        self.error.setText('')
        return True

    def ask_change_primary(self, new):
        """True = change the main chatbot. Tests replace this."""
        return QMessageBox.question(self, 'Zygote \u2014 main chatbot', core.chatbot_texts()['primary_guard'].format(new=new)) == QMessageBox.Yes

    def ok_pressed(self):
        """The one OK: what changed is written, then the box closes (a delete was already done at its trash can)."""
        if not self.check():
            return
        if self.primary_site_at_open and self.primary.site() != self.primary_site_at_open and not self.ask_change_primary(self.primary.combo.currentText()):
            return                                                         # Z 2.19.107.1: the primary guard: No keeps the panel open and writes nothing
        self.primary_site_at_open = self.primary.site()
        if self.snapshot() != self.saved_snapshot:
            self.saved.emit()
            self.saved_snapshot = self.snapshot()
        self.accept()
