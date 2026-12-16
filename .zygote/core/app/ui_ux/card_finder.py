"""Z 2.19.126.9: the card finder's list, in Zygote. The finder (the script in the chat page) only READS, MARKS and TELLS: on every page event it tells what it sees. This class is the one place that list is kept: the ZIP
cards (their versions, whether one carries the send code), the chat's answer to a question, and which messages the page has drawn (a long chat draws only its newest turns). When the list changes it sends ONE signal
(`changed`); the buttons never read the page for this: they listen to that signal and read the list here. No timer, no page access, no buttons in this class."""
from PySide6.QtCore import QObject, Signal


class CardFinder(QObject):
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.versions = []                                      # the ZIP cards the page shows, top to bottom
        self.newest = None                                      # the version of the newest card, None when there is none
        self.coded = False                                      # a card carries the code Zygote sent
        self.reply = None                                       # the chat's answer to the Pull question: 'none', 'pull' or None
        self.own = False                                        # Z 2.20.25.29: the newest card carries the code of the ZIP Zygote sent
        self.commands = []                                      # Z 2.20.25.36: the command words the page shows, each with the file card of the same message: [{'words', 'kind' (zip or handoff), 'card', 'coded', 'names'}]
        self.offered = []                                       # Z 2.20.25.39 (Luis): the ZIP cards whose message carries the command that brings a ZIP (PULL REQUEST): only these can light Pull
        self.unoffered = []                                     # the ZIP cards whose message carries no such command: told in the Log, never taken
        self.rows = None                                        # {first, last, total, drawn} of the messages the page draws, None when the page does not number its messages
        self.at = None                                          # where the newest card sits (numbers only)
        self.told = 0                                           # how many times the page told (every scan that changed the list)

    def snapshot(self):
        rows = tuple(sorted(self.rows.items())) if self.rows else None
        return (tuple(self.versions), self.newest, self.coded, self.own, self.reply, rows, tuple(tuple(sorted(one.items())) for one in self.commands), tuple(self.offered), tuple(self.unoffered))

    def update(self, state):
        """The page told what it sees now. The list is replaced; ONE signal goes out when anything in it differs from before. Returns True when it did."""
        state = state or {}
        before = self.snapshot()
        self.versions = [str(one) for one in (state.get('versions') or [])]
        self.newest = state.get('version')
        self.coded = bool(state.get('coded'))
        self.own = bool(state.get('own'))                       # Z 2.20.25.29: the newest card is the ZIP Zygote sent
        self.reply = state.get('reply')
        self.commands = [dict(one) for one in (state.get('commands') or []) if isinstance(one, dict)]
        self.offered = [str(one) for one in (state.get('offered') or [])]
        self.unoffered = [str(one) for one in (state.get('unoffered') or [])]
        self.rows = dict(state['rows']) if isinstance(state.get('rows'), dict) else None
        self.at = state.get('at')
        self.told += 1
        if self.snapshot() == before:
            return False
        self.changed.emit()
        return True

    def count(self):
        return len(self.versions)

    def hidden(self):
        """How many messages the page has NOT drawn (placeholders): the ones before the first drawn and after the last. 0 when the page does not number its messages."""
        if not self.rows:
            return 0
        return max(0, self.rows['total'] - self.rows['drawn'])

    def describe(self):
        """One sentence for the Log and for a press that finds nothing: what the finder sees, and how much of the chat the page shows it."""
        cards = f'the finder sees {self.count()} ZIP card' + ('' if self.count() == 1 else 's') + (f' ({", ".join(self.versions)}, top to bottom)' if self.versions else '')
        if not self.rows:
            return cards + '.'
        return cards + f'; the page draws messages {self.rows["first"]} to {self.rows["last"]} of {self.rows["total"]} ({self.hidden()} not drawn).'
