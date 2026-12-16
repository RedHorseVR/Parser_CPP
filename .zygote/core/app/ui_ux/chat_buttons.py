"""Z 2.19.125: ChatButtons - the ONE owner of a chat window's push and pull buttons.

It reads the state (the page, the ZIP cards it shows, the chat's event log, the send records, whether this company's data set is in use), sets the colour, the word and the bubble of both buttons,
handles their PRESS and routes it to the existing paths (Introduce, Ask ZIP, Push ZIP, Push request, Pull), and owns the push toast (shown over the window the chat is in).
One entry fires on the browser's events: page_moved (the address changed, the title changed, the page finished loading). There is no timer. Nothing else sets these buttons: a test fails if it does.
"""
from PySide6.QtGui import QIcon, QPixmap
from functional import core, rebase


class ChatButtons:
    def __init__(self, panel):
        from ui_ux import chatbot_panel                          # the words of the buttons live there, in one place; imported when the owner is made (the panel module is loaded by then)
        self.panel = panel
        self.words = chatbot_panel
        self.address = None                                     # the address the evidence below belongs to
        self.locked = False                                     # Z 2.19.126: the conflict resolver is open: Pull, Build and Push are off until it closes
        self.held_off = set()                                   # Z 2.19.126.16: the buttons THIS owner switched off by the Pull/Push rule (it switches back only those)

    # ---- the one entry: the browser's events ------------------------------------------------------------------------------
    def page_moved(self, reason):
        """The page's address, title or load changed (reason: 'url', 'title' or 'loaded'). A new address is a new conversation: what the old one showed is forgotten first, then the page is read and both buttons follow."""
        panel = self.panel
        address = panel.page_address()
        if address != self.address:
            self.address = address
            self.forget_evidence(address)
        if reason == 'url':
            core.adopt_pending_record(panel.project, panel.helper, address)         # a new chat got its address: what was sent to it is kept under it
        panel.page.runJavaScript(self.words.CARDS_REDRAW_SCRIPT)                    # Z 2.19.125.1: the outlines are drawn again on every page move (the page may have cleared them)
        panel.read_page(self.page_read)
        self.show()

    def forget_evidence(self, address):
        """Everything the buttons knew of the last address goes: the cards, the card events told, the answer read, and the script's own memory of what it told. The event log speaks again only for THIS conversation."""
        panel = self.panel
        panel.page_cards = []
        panel.card_version = None
        panel.event_told = None
        panel.rects_told = None
        panel.card_overlay.clear()
        panel.reply_told = None
        panel.journal_versions = core.chat_event_cards(panel.project, panel.helper, address)
        panel.page.runJavaScript(self.words.CARDS_RESET_SCRIPT)

    def page_read(self, summary):
        """The page's state is read on every page move (an event, no timer): a signed-out page lights Push with PLEASE LOG IN and brings the sign-in box into view."""
        panel = self.panel
        signed_out = bool(summary['signed_out'])
        if signed_out and not panel.page_signed_out:
            panel.page.runJavaScript(self.words.sign_in_script())
        state = summary.get('state')
        if panel.page_signed_out and not signed_out and panel.url and summary.get('readable') and core.ZYGOTE_ROOT != core.clean_path(panel.project):
            core.request_share(panel.project, panel.url)             # Z 2.20.25.15 (Luis): the person just SIGNED IN (the page went from signed out to signed in): this login is stored in Zygote at the project's next open (newest sign-in wins); no copy happens now
            panel.say(f'{core.chatbot_name(panel.url)}: signed in. Its login will be stored in Zygote the next time this project opens; other projects then open it signed in.')
        if signed_out != panel.page_signed_out or state != panel.page_state:
            panel.page_signed_out = signed_out
            panel.page_state = state
            self.show()

    def lock(self, on):
        """Z 2.19.126: while the conflict resolver is open Pull, Build and Push are off (a second press could start another cycle in the middle of a merge); each says why. Closing it gives them back."""
        panel = self.panel
        self.locked = bool(on)
        buttons = (panel.get_button, panel.build_button, panel.send_button)
        if on:
            tip = core.chatbot_texts()['resolver_open_tip']
            for button in buttons:
                button.setEnabled(False)
                button.setToolTip(tip)
            return
        for button in buttons:
            button.setEnabled(True)
        panel.build_button.setToolTip(self.words.BUILD_MODE_TIP)
        self.show()
        self.show_limits()

    # ---- what the buttons show -------------------------------------------------------------------------------------------
    def apply_exclusion(self):
        """Z 2.19.126.16, a HELPER's two buttons exclude each other so Main never pushes over work it has not pulled: Pull lit = plain Push off ('pull first'); plain Push lit and Pull not lit = Pull off.
        A lit Push REQUEST overrides both (whatever Pull shows it is the one to press), and neither lit leaves both on. Each switched-off button says why. Reset (right-click) is never off: Pull lit keeps its menu,
        and Push, switched off only while Pull is lit, is never the only way out. Called at the end of show_push and show_pull; no timer."""
        panel = self.panel
        if self.locked or panel.shut:
            return
        texts = core.chatbot_texts()
        if not panel.helper:
            self.apply_main_exclusion(texts)
            return
        name = core.helper_short_name(panel.name_label.text())
        pull_lit = panel.get_button.property('ready') == 'true'
        push_lit = panel.send_button.property('ready') == 'true'
        request = self.request_due()
        core_only = self.core_only()                         # Z 2.19.126.35: Push CORE is its own state: Pull lit never switches it off, and it never switches Pull off
        rules = ((panel.send_button, pull_lit and not request and not core_only, texts['push_blocked_tip'].format(name=name)),
                 (panel.get_button, request and not core_only, texts['pull_blocked_request_tip']),                  # Z 2.19.126.57: a Push request waiting (even with a pull waiting too): the pending work goes out first, so Pull is DISABLED
                 (panel.get_button, push_lit and not pull_lit and not request and not core_only, texts['pull_blocked_tip']))
        off_now = {one for one, off, _ in rules if off}
        for button, off, tip in rules:
            if not off and button in off_now:
                continue                                          # another rule keeps this button off
            if off:
                button.setEnabled(False)
                button.setToolTip(tip)
                self.held_off.add(button)
            elif button in self.held_off:
                self.held_off.discard(button)
                if button is not panel.send_button or core.site_takes_zip(panel.url) is not False:
                    button.setEnabled(True)

    def apply_main_exclusion(self, texts):
        """Z 2.19.126.26, the MAIN chat's Push ZIP is off while its Pull is lit (a newer ZIP card waits): nothing is sent over work that was not pulled. The tip and the bubble say pull first, and that
        only the core changes. When the pull is done (or cancelled) Push is on again. Right-click on Pull keeps Reset and Cancel."""
        panel = self.panel
        send = panel.send_button
        if panel.get_button.property('ready') == 'true' and not self.core_only():                  # Z 2.19.126.35: Push CORE works while Pull is lit
            send.setEnabled(False)
            missing = self.base_missing()                             # Z 2.19.126.37: a missing saved copy has its own words (never 'a newer ZIP is waiting', never 'changes only the core')
            send.setToolTip(texts['base_missing_tip'].format(name=panel.bubble_name()) if missing else texts['push_blocked_main_tip'])
            panel.send_hint.set_reason(self.missing_callout() if missing else texts['push_blocked_main_bubble'])
            self.held_off.add(send)
        elif send in self.held_off:
            self.held_off.discard(send)
            if core.site_takes_zip(panel.url) is not False:
                send.setEnabled(True)
            self.show_push()

    def pending_words(self):
        """Z 2.19.126.57: what is waiting between the project and this chat, in words ('' when nothing): a Push request, a Push ZIP of real project changes, or a Pull ZIP. A core update alone is never pending work."""
        panel = self.panel
        texts = core.chatbot_texts()
        if self.core_only():
            return ''
        if panel.helper and self.request_due():
            return texts['pending_what_request']
        if panel.send_button.property('ready') == 'true' and core.anything_changed(self.behind()):
            return texts['pending_what_push']
        if panel.get_button.property('ready') == 'true':
            return texts['pending_what_pull']
        return ''

    def project_changes_unpushed(self):
        """True when files of the project are new, changed or deleted since the chat was last sent (a core update alone does not count)."""
        found = self.behind()
        return not found['cold'] and core.anything_changed(found)

    def main_blocked(self):
        """True while the main chat's Pull is lit: show_push then leaves the bubble to the exclusion."""
        panel = self.panel
        return not panel.helper and panel.get_button.property('ready') == 'true' and not self.core_only()

    def show(self):
        self.show_push()
        self.show_pull()

    @staticmethod
    def restyle(button, ready):
        """The colour of a button is its 'ready' property: the style sheet does the rest."""
        button.setProperty('ready', 'true' if ready else 'false')
        button.style().unpolish(button)
        button.style().polish(button)
        button.updateGeometry()                                  # bold when lit: wider

    STAGE_COLOURS = {'resolve': 'red', 'merge': 'green', 'test': 'green'}      # Z 2.19.126.30: the push button while a request runs: red = conflicts to settle, green = merging and reviewing; every other stage stays yellow

    def stage_colour(self):
        """'red', 'green' or '' for the push button, from the request's phase (the panel's push_phase). Only a helper's request has one."""
        panel = self.panel
        if self.core_only():
            return 'core'                                           # Z 2.19.126.35: blue with white letters
        return self.STAGE_COLOURS.get(panel.push_phase(), '') if panel.helper else ''

    @staticmethod
    def paint_stage(button, colour):
        """The 'stage' property is the red or green of a request in progress (the style sheet does the rest); '' = the plain yellow or grey."""
        if button.property('stage') != (colour or 'none'):
            button.setProperty('stage', colour or 'none')
            button.style().unpolish(button)
            button.style().polish(button)

    def behind(self):
        """How far behind the chat is, for the push button. The send record decides first. With NO record, this project's own ZIP cards on the page (found by name and dotted version) say the chat has had a ZIP:
        it is then not cold, and the newest card's version against the project's decides grey or yellow. No record and no card: cold. The event log speaks only when the page shows no card."""
        if self.pass_found is not None:
            return self.pass_found                                    # Z 2.20.25.20: inside ONE show_push the answer is read from the disk once (it was read about eight times: 1.2 s on a big project)
        panel = self.panel
        found = core.chat_behind(panel.project, panel.helper, panel.page_address())
        if found['cold'] and (panel.page_cards or panel.journal_versions):
            return core.behind_from_cards(panel.project, panel.page_cards or panel.journal_versions)
        return found

    def base_missing(self):
        """Z 2.19.126.34: the chat was given a ZIP but Zygote has no LAST_SENT.zip for it (a new build, a removed file): Pull lights and the push request waits, until the chat was pulled and a send makes the copy.
        Read from the files each time (the copy), never from a note; the pulled part is memory of this session only."""
        panel = self.panel
        return core.base_missing(panel.project, panel.helper, panel.page_address()) and not panel.base_pulled

    def request_due(self):
        """True while a push request is in progress, or the helper is behind Main (the button then reads Push request)."""
        panel = self.panel
        if rebase.state(panel.project, panel.helper) is not None:
            return True
        if core.base_missing(panel.project, panel.helper, panel.page_address()):                                    # Z 2.19.126.34: nothing to merge against: no push request (the plain Push ZIP makes the copy)
            return False
        if core.request_declined(panel.project, panel.helper, panel.page_cards or panel.journal_versions):          # Z 2.19.126.11: aborted at exactly this pair of versions: grey until Main or the chat moves
            return False
        found = self.behind()
        if core.core_only_due(found):                                                                                # Z 2.19.126.35: the core alone is Push CORE, never a push request
            return False
        return not found['cold'] and (bool(found['core']) or core.anything_changed(found))

    def core_only(self):
        """Z 2.19.126.35: True while the chat is behind in its CORE ONLY (the project's core is newer than the one in its LAST_SENT.zip, no project file is new, changed or deleted) and no push request is saved:
        the push button is then Push CORE. Read from the files each time. Independent of the pull state; a signed-out page or a site that takes no ZIP never has it."""
        panel = self.panel
        if panel.page_signed_out or panel.shut or self.locked or (panel.url and core.site_takes_zip(panel.url) is False):
            return False
        if rebase.state(panel.project, panel.helper) is not None:
            return False
        return core.core_only_due(self.behind())

    def is_repeat(self):
        """True when the chat is in step: it was sent this project before and nothing has changed since (the button is grey)."""
        found = self.behind()
        return not found['cold'] and not found['core'] and not core.anything_changed(found)

    def label(self, behind, no_zip=False):
        """The word of the push button, from ONE gate: a signed-out page or a site that takes no ZIP keeps the plain word; a helper behind Main says Push request; a chat with no record says Ask ZIP (the page is a
        conversation with an ID: it may know the project) or Introduce (a new chat); otherwise Push ZIP."""
        panel = self.panel
        texts = core.chatbot_texts()
        if panel.page_signed_out:
            return texts['sign_in_first_label']                # Z 2.19.126.83 (Luis): the lit button of a signed-out page says what to do
        if no_zip:
            return self.words.SEND_ZIP_LABEL
        if self.core_only():
            return texts['core_push_label']
        if panel.helper and self.request_due():
            return self.stage_word() or self.words.PUSH_REQUEST_LABEL
        flavor = core.send_flavor(behind, panel.page_address(), panel.page_state)
        if flavor in ('ask', 'introduce'):
            return texts['flavor_' + flavor + '_label']
        if flavor != 'quiet' and core.send_reason(behind, panel.bubble_name()):                              # Z 2.19.126.75 (Luis, 2026-12-09): a LIT (yellow) push button always says Push request; the plain Push ZIP is the grey one
            return self.words.PUSH_REQUEST_LABEL
        return self.words.SEND_ZIP_LABEL

    def stage_word(self):
        """Z 2.19.126.5: while a push request is saved, the button names the stage (Pulling..., Merging..., Conflicts..., Testing..., Pushing...). '' when none is saved."""
        phase = self.panel.push_phase()
        return core.chatbot_texts()['rebase_word_' + phase] if phase else ''

    def stage_words(self):
        texts = core.chatbot_texts()
        return [texts['rebase_word_' + one] for one in rebase.STAGES]

    pass_found = None                                          # Z 2.20.25.20: the answer of behind() for the show_push that is running (None outside one: nothing is ever kept between two passes)

    def show_push(self):
        """The ONE reading of how far behind the chat is is made for the whole pass and dropped when it ends (never kept: the next pass reads the disk again)."""
        if self.pass_found is not None:
            return self.push_shown()
        self.pass_found = self.behind()
        try:
            return self.push_shown()
        finally:
            self.pass_found = None

    def push_shown(self):
        """Push is lit (yellow) while the chat is behind: nothing was ever sent, the core is newer than the chat's, or files changed since the last send. The hover says why, and a toast says it when the reason is new."""
        panel = self.panel
        if panel.shut or self.locked:
            return
        behind = self.behind()
        texts = core.chatbot_texts()
        reason = core.send_reason(behind, panel.bubble_name())
        if panel.page_signed_out:
            reason = texts['please_log_in']
        no_zip = bool(panel.url) and core.site_takes_zip(panel.url) is False          # a site that takes no ZIP: the button is grey, never lit, and says why
        if no_zip:
            reason = ''
        quiet = behind['cold'] and not panel.page_signed_out and not no_zip and core.send_flavor(behind, panel.page_address(), panel.page_state) == 'quiet'
        if quiet:                                                          # a page that cannot be classified is never called new: no light, and the log says so once
            reason = ''
        if quiet != panel.quiet_told:
            panel.quiet_told = quiet
            if quiet:
                panel.say(texts['quiet_note'])
        stage = panel.rebase_bubble() if panel.helper else ''                # a push request in progress: the button is lit and its bubble says the stage
        core_only = self.core_only()
        self.restyle(panel.send_button, bool(reason) or bool(stage))
        self.paint_stage(panel.send_button, self.stage_colour())
        self.show_icon(core_only)
        permission = texts['allow_state_on'] if core.zip_allowed(panel.project, panel.url) else texts['allow_state_off']
        base = texts['helper_send_tip'] if panel.helper else self.words.SEND_ZIP_TIP
        tip = texts['zip_not_taken_tip'] if no_zip else base + (f'\n{reason}' if reason else '') + (f'\n{permission}' if panel.url else '')
        if core_only:
            tip = texts['core_push_tip'].format(name=panel.bubble_name())
        panel.word_hold.show(self.label(behind, no_zip))                    # Z 2.19.126.5: a stage word is held for the display pause, then the next word shows
        if panel.send_button in panel.kept_tips:                           # before the pick the tooltip says so; the real one waits for the pick
            panel.kept_tips[panel.send_button] = tip
        else:
            panel.send_button.setToolTip(tip)
        self.apply_exclusion()
        panel.send_hint.set_reason(self.core_bubble(behind) if core_only else texts['push_blocked_main_bubble'] if self.main_blocked() else stage or (texts['please_log_in'] if panel.page_signed_out else core.send_callout(behind, panel.bubble_name(), bool(panel.helper), panel.page_address(), panel.page_state, core.read_version(panel.project) or '', core.helper_branch_version(panel.project, panel.helper, panel.page_address()) if panel.helper else None) if reason else ''))
        panel.show_version_strip()                                            # Z 2.19.126.17: the helper's version bar follows the same record
        if reason and panel.send_reason_told is not None and reason != panel.send_reason_told:
            panel.say(reason)
        panel.send_reason_told = reason or ''
        panel.guide_note()                                                    # Z 2.19.126.98: the first-run guide reads the panel again (signed in, lit)

    def core_bubble(self, behind):
        """Z 2.19.126.70: the bubble of Push CORE (from data): your chatbot's name, the core that goes, and that no project file changes. No old number."""
        texts = core.chatbot_texts()
        name = self.panel.bubble_name()
        new = behind['core'][1]
        return texts['core_push_bubble'].format(name=name, new=new)

    plain_icon = None                                        # Z 2.19.126.35: the push button's own picture (the bar gives it one), kept while Push CORE shows its picture, and put back after
    plain_size = None
    core_icon_shown = False

    def show_icon(self, on):
        """Z 2.19.126.35: the arrow up to a C on Push CORE (the assets ui folder, white, with its Disabled picture). Every other state of the button has the picture the bar gave it, put back as it was."""
        button = self.panel.send_button
        if on and not self.core_icon_shown:
            self.plain_icon, self.plain_size = button.icon(), button.iconSize()
            icon = QIcon()
            icon.addPixmap(QPixmap(str(core.ui_picture('push_core.png'))), QIcon.Normal)
            icon.addPixmap(QPixmap(str(core.ui_picture('push_core_off.png'))), QIcon.Disabled)
            button.setIcon(icon)
            self.core_icon_shown = True
        elif not on and self.core_icon_shown:
            button.setIcon(self.plain_icon)
            button.setIconSize(self.plain_size)
            self.core_icon_shown = False

    def show_limits(self):
        """What the chatbot's site takes: a site that takes no ZIP greys the push button and says why; it is lit again when the site takes one."""
        panel = self.panel
        texts = core.chatbot_texts()
        takes = core.site_takes_zip(panel.url)
        if takes is False and panel.send_button in panel.kept_tips:
            panel.kept_tips[panel.send_button] = texts['zip_not_taken_tip']
        if takes is False:
            panel.send_button.setEnabled(False)
            panel.send_button.setToolTip(texts['zip_not_taken_tip'])
        elif panel.send_button.isEnabled() is False and panel.send_button not in panel.kept_tips and panel.stack.currentWidget() is panel.view:
            panel.send_button.setEnabled(True)
            self.show_push()

    def show_pull(self, say=False):
        """Pull is lit (yellow) while the newest ZIP card on the page is newer than the project; the card is outlined in yellow to match, and the tip names the version it will get."""
        panel = self.panel
        if self.locked:
            return
        missing = False                                           # Z 2.19.126.37: a missing LAST_SENT.zip never lights Pull: Push ZIP repairs it (sends the whole project, saves the copy)
        ready = panel.card_is_newer()
        self.set_pull(ready)
        panel.get_button.setToolTip(core.chatbot_texts()['base_missing_tip'].format(name=panel.bubble_name()) if missing else f'{panel.card_version} is ready to install. The project has {core.read_version(panel.project)}.' if ready else (core.chatbot_texts()['helper_get_tip'] if panel.helper else self.words.GET_ZIP_TIP))
        panel.page.runJavaScript(self.words.CARDS_WANT_SCRIPT.replace('__HOW__', 'yellow' if ready else ('green' if panel.pulled_ok else 'none')))      # Z 2.19.126.27: after a successful pull the card is green
        if ready:
            panel.pulled_ok = False
        line = (self.pull_line() if not missing else core.chatbot_texts()['base_missing_tip'].format(name=panel.bubble_name())) if ready else None
        if line is not None and line != panel.pull_told:                      # Z 2.19.126.30: told once per change; it names the copy the card was compared with
            panel.say(line)
        panel.pull_told = line
        self.apply_exclusion()

    def missing_callout(self):
        panel = self.panel
        name = panel.bubble_name()
        return core.chatbot_texts()['base_missing_callout'].format(name=name, name_caps=name.upper())

    def pull_line(self):
        """The one log line of a lit Pull: the card's version, the version it was compared with and which copy that was (the project, or a helper's own saved copy)."""
        panel = self.panel
        mine = panel.held_version()
        return core.chatbot_texts()['pull_request_line'].format(card=panel.card_version, held='.'.join(str(n) for n in mine) if mine else 'nothing', source=panel.held_source, button=self.words.PULL_REQUEST_LABEL)

    def set_pull(self, ready):
        panel = self.panel
        self.restyle(panel.get_button, ready)
        panel.get_button.setText(self.words.PULL_REQUEST_LABEL if ready else self.words.GET_ZIP_LABEL)       # Z 2.19.126.30: yellow = the chatbot is asking for a pull; grey = the plain Pull ZIP
        panel.get_hint.set_reason(self.missing_callout() if ready and self.base_missing() else (core.pull_callout(panel.bubble_name(), core.helper_branch_version(panel.project, panel.helper, panel.page_address()), core.read_version(panel.project)) if panel.helper else self.words.GET_CALLOUT.format(version=panel.zip_name(panel.card_version), name=panel.bubble_name())) if ready else '')      # a helper's bubble never says install (a helper only downloads)

    # ---- the presses -----------------------------------------------------------------------------------------------------
    def press_push(self):
        """The push button: a second press while a send is in progress does nothing; a helper behind Main starts or continues the push request; every other press sends (Introduce, Ask ZIP and Push ZIP are one
        path: the words follow the state). A grey button sends another copy, and says so in a toast over the window the chat is in."""
        panel = self.panel
        if panel.sending is not None and not panel.zip_given and panel.core_toast:      # Z 2.19.126.48: a press while Push CORE is not over only shows the toast again (no second send)
            panel.show_core_toast()
            return
        if panel.sending is not None and not panel.zip_given:
            panel.log_line.emit(f'Send ZIP pressed again while {panel.sending.name} is being sent: ignored.')
            panel.say(core.chatbot_texts()['push_ignored_sending'].format(name=panel.sending.name))      # Z 2.19.126.37: no silent refusal: the reason is shown
            return
        if self.core_only():                                      # Z 2.19.126.35: Push CORE: recomputed at the press; the pull and push request states are not read or changed
            if panel.zip_permitted():
                panel.push_core()
            return
        plain = False
        if panel.helper and rebase.state(panel.project, panel.helper) is None and panel.cancelled_unpulled():      # Z 2.19.126.16: Pull was cancelled and the chat's ZIP is still unpulled: ask once, nothing silent
            answer = panel.ask_cancelled_push()
            if answer == 'rebase':
                panel.push_request_pressed()
                return
            if answer != 'push':
                return
            words = core.chatbot_texts()['cancelled_push_warning'].format(name=core.helper_short_name(panel.name_label.text()))
            panel.say(words)
            panel.main.show_click_toast(words, panel.window())
            plain = True
        if panel.helper and not plain and self.request_due():
            panel.push_request_pressed()
            return
        panel.zip_given = False
        panel.rebase_sending = False
        again = self.is_repeat()
        if not panel.zip_permitted():
            return
        if again:
            if not panel.ask_grey('push'):                      # Z 2.19.125.1: a grey press asks once; a yellow press has no guard
                return
            self.push_toast()
        panel.push_zip(again)

    def press_pull(self, automatic=False):
        """The pull button: routed to the one pull path (install a finished ZIP, or find the newest download on the page)."""
        panel = self.panel
        if not automatic and panel.passed is not None and panel.passed['kind'] == 'cancel':          # Z 2.19.126.16: a press of Pull finds a CANCELLED posting again (a Reset's stays passed: only a newer posting counts)
            panel.passed = None
            self.show_pull()
        if not automatic and panel.waiting is None and not panel.card_is_newer() and not self.base_missing() and not panel.ask_grey('pull'):          # Z 2.19.125.1: a grey press asks once; a yellow press has no guard
            return
        panel.pull_zip(automatic)

    def push_toast(self):
        """The friendly words of a repeated send, in the log and in a toast over the window the chat is in (a helper in a window of its own gets it there, not behind it)."""
        panel = self.panel
        words = core.chatbot_texts()['push_again_toast']
        panel.log_line.emit(words)                                # the log line; the toast below is the one the person sees (say() would toast it a second time, on the main window)
        panel.main.show_toast(words, over=panel.window())
