"""Z 2.19.126.34: the log chopper. One class that cuts the last part of a log's text, counted back from the log's OWN last entry (never the clock).

Log lines start with a time (HH:MM:SS) or a date and time (YYYY-MM-DD HH:MM:SS); a run's header line carries the date between '=' signs. A line without a time stays with the entry
above it. The last entry's time is read from the text itself (never from a file's modified time). The cut falls on the earliest entry that is inside the window; everything from there
on is kept. Midnight is handled: a time that is later than the one below it means the day changed. No Qt here, so the tests run anywhere."""
import re

STAMP = re.compile(r'(?:(\d{4})-(\d{2})-(\d{2})[ T])?(\d{2}):(\d{2}):(\d{2})')
DAY = 86400
DEFAULT = {'hours': 0, 'minutes': 15, 'all': False}          # the first choice, until the person picks another (kept per project afterwards)
STATE_KEY = 'log_window'                                    # in the project's .zygote/user/zygote.json


class LogWindow:
    """One window: `hours`, `minutes`, or `all`."""

    def __init__(self, hours=1, minutes=0, everything=False):
        self.hours, self.minutes, self.everything = int(hours), int(minutes), bool(everything)

    @property
    def seconds(self):
        return self.hours * 3600 + self.minutes * 60

    def as_data(self):
        return {'hours': self.hours, 'minutes': self.minutes, 'all': self.everything}

    @classmethod
    def from_data(cls, data):
        """From what the state file holds; anything missing or wrong is the default (a first choice), never a guess at the person's meaning."""
        data = data if isinstance(data, dict) else {}
        try:
            return cls(int(data.get('hours', DEFAULT['hours'])), int(data.get('minutes', DEFAULT['minutes'])), bool(data.get('all', DEFAULT['all'])))
        except (TypeError, ValueError):
            return cls(**{'hours': DEFAULT['hours'], 'minutes': DEFAULT['minutes'], 'everything': False})

    def describe(self):
        return 'all of it' if self.everything else f'the last {self.hours} h {self.minutes} min'

    @staticmethod
    def stamp_of(line):
        """(seconds in the day, absolute seconds or None when the line has no date) of a line that starts with a time; a '=' header line may carry it inside. None when it has none."""
        match = STAMP.match(line) or (STAMP.search(line) if line.startswith('=') else None)
        if match is None:
            return None
        year, month, day, hour, minute, second = match.groups()
        of_day = int(hour) * 3600 + int(minute) * 60 + int(second)
        if of_day >= DAY:
            return None
        if year is None:
            return of_day, None
        import datetime
        try:
            return of_day, int(datetime.datetime(int(year), int(month), int(day), int(hour), int(minute), int(second)).timestamp())
        except ValueError:
            return of_day, None

    def cut(self, text):
        """The text kept: everything from the earliest entry inside the window to the end. All of it, or a log with no timed line at all, is returned whole (the caller says so)."""
        if self.everything:
            return text
        lines = text.splitlines(keepends=True)
        stamped = [(number, self.stamp_of(line)) for number, line in enumerate(lines)]
        stamped = [(number, stamp) for number, stamp in stamped if stamp is not None]
        if not stamped:
            return text
        first_kept, back, later = stamped[-1][0], 0, stamped[-1][1]
        for number, stamp in reversed(stamped[:-1]):
            if later[1] is not None and stamp[1] is not None:
                step = max(later[1] - stamp[1], 0)
            else:
                step = (later[0] - stamp[0]) % DAY                 # a time later than the one below it: the day changed
            back += step
            if back > self.seconds:
                break
            first_kept, later = number, stamp
        return ''.join(lines[first_kept:])

    def counts(self, text):
        """(lines kept, lines in all) for the one line the owner says after the cut."""
        kept = self.cut(text)
        return len(kept.splitlines()), len(text.splitlines())
