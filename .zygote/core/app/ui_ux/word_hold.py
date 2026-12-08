"""Z 2.19.126.5: WordHold - the ONE display pause. A button's word that is a stage word (Pulling..., Merging...) stays on the screen for the declared time (data/display_pause.json) before the next word replaces it,
so a fast stage can be read. DISPLAY ONLY: nothing waits for it, no work runs on it; it is one single-shot Qt timer owned by the button's panel (doctrine exception: a blanket display-only pause, one shared helper).
Words that arrive while one is held queue in order (a repeat of the last queued word is dropped); the last one stays. A word that is not a stage word shows at once when nothing is held."""
from PySide6.QtCore import QTimer

from functional import core


class WordHold:
    def __init__(self, button, stage_words):
        self.button = button
        self.stage_words = set(stage_words)              # the words that are held
        self.queue = []
        self.timer = QTimer(button)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.next_word)

    def show(self, word):
        """Put `word` on the button now, or queue it behind the held stage word."""
        if self.timer.isActive():
            if (self.queue[-1] if self.queue else self.button.text()) != word:
                self.queue.append(word)
            return
        self.apply(word)

    def apply(self, word):
        self.button.setText(word)
        milliseconds = core.display_pause_ms()
        if word in self.stage_words and milliseconds > 0:
            self.timer.start(milliseconds)

    def next_word(self):
        """The hold ended: the next queued word shows (and is held in turn when it is a stage word)."""
        if self.queue:
            self.apply(self.queue.pop(0))
