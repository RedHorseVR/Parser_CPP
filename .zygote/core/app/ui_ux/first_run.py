"""Z 2.19.126.98 (Luis): the first minutes of a NEW project, made in the new-project panel: a welcome picture (WelcomeDialog), then ONE bubble at a time that stays on screen and moves on its own:
over the chatbot list ("select a chatbot"), over the lit button ("sign in", then "press Introduction"). The bubble belongs to the person's progress, not to the mouse: it shows until the step is done, and it
takes no click and no focus. No timer: the steps are told by the chat panel when its state changes (ChatbotPanel.guide_note), the bubble follows its target by the target's own events."""
from PySide6.QtCore import QEvent, QObject
from shiboken6 import isValid

from functional import core
from ui_ux.callout import CalloutBubble
from ui_ux.dialogs import WelcomeDialog


class GuideBubble(QObject):
    """One callout that stays over a widget until it is moved or hidden. It follows the widget (its resize, move, show and hide) and the window (its resize)."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.bubble = CalloutBubble(window)
        self.target = None
        self.chain = []
        self.words = ''
        window.installEventFilter(self)

    @staticmethod
    def watched_chain(target):
        """The target and its parents up to (not including) the window: each one's Move or Resize can carry the target somewhere else."""
        found, one = [], target
        while one is not None and not one.isWindow():
            found.append(one)
            one = one.parentWidget()
        return found

    def stop_watching(self):
        for one in self.chain:
            if isValid(one):
                one.removeEventFilter(self)
        self.chain = []

    def show_over(self, target, words):
        if target is not self.target:
            self.stop_watching()
            self.target = target
            self.chain = self.watched_chain(target)               # Z 2.20.25.26 (Luis): the target AND every widget above it (a splitter bar moves a parent, not the target itself: the bubble stayed behind)
            for one in self.chain:
                one.installEventFilter(self)
        self.words = words
        self.place()

    def hide(self):
        self.words = ''
        if self.bubble is not None and isValid(self.bubble):
            self.bubble.hide()

    def place(self):
        """Over the target, inside the window, its pointer on the target; under the target when there is no room above."""
        target, bubble, window = self.target, self.bubble, self.window
        if not self.words or target is None or not isValid(target) or not target.isVisible():
            bubble.hide()
            return
        bubble.set_words(self.words, max(260, window.width() // 4))
        top_left = target.mapTo(window, target.rect().topLeft())
        left = max(2, min(top_left.x() + (target.width() - bubble.width()) // 2, window.width() - bubble.width() - 2))
        above = top_left.y() - bubble.height() - 2
        bubble.below = above < 0
        bubble.pointer_at = top_left.x() + target.width() / 2 - left
        bubble.move(left, top_left.y() + target.height() + 2 if bubble.below else above)
        bubble.show()
        bubble.raise_()

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Resize, QEvent.Move, QEvent.Show, QEvent.Hide) and self.words and (watched is self.window or watched in self.chain):
            self.place()
        return False


class FirstRunGuide:
    """The welcome, then the bubbles. `advance()` reads the chat panel and puts the bubble where the next step is; it is called when the guide starts and whenever the panel says its state changed."""

    def __init__(self, window):
        self.window = window
        self.bubble = GuideBubble(window)
        self.done = False
        self.watching = None                                  # the button whose press ends the guide

    def start(self):
        """The welcome picture (a click closes it), then the first bubble."""
        WelcomeDialog(self.window, self.window.project).exec()
        self.advance()

    def finish(self, *_):
        self.done = True
        self.bubble.hide()

    def step(self):
        """'pick', 'sign_in', 'introduce' or '' (nothing to show: no chat panel, or the guide is over)."""
        panel = self.window.chatbot_panel
        if self.done or panel is None:
            return ''
        if panel.stack.currentWidget() is panel.setup:
            return 'pick'
        if panel.page_signed_out:
            return 'sign_in'
        return 'introduce'

    def advance(self):
        step = self.step()
        texts = core.ui_texts()
        panel = self.window.chatbot_panel
        if not step:
            self.bubble.hide()
        elif step == 'pick':
            panel.setup.show_picker()                         # the drop list itself is where the bubble sits
            names = ', '.join(one['name'] for one in core.free_chatbots()[0])
            self.bubble.show_over(panel.setup.combo, texts['guide_pick'].format(names=names))
        elif step == 'sign_in':
            self.bubble.show_over(panel.send_button, texts['guide_sign_in'])
        else:
            if self.watching is not panel.send_button:
                self.watching = panel.send_button
                panel.send_button.clicked.connect(self.finish)         # pressing it is the end of the guide
            self.bubble.show_over(panel.send_button, texts['guide_introduce'].format(button=core.chatbot_texts()['flavor_introduce_label']))
