"""Progress - how far into the file the parse is, printed as lines a calling program can read (VFlow fills a bar left to right from them).
One line for each step of five percent: `PROGRESS 45%`. The percent is lines of the source (as clang-format writes it): the line of the statement being written, over the number of lines. A step is printed once and never goes back, so a long file prints at most 21 lines. Each line is flushed at once, so a program that reads the pipe sees it while the parse is still running."""

STEP = 5
WORD = "PROGRESS"


class Progress:
    def __init__(self, total_lines, out):
        self.total = max(total_lines, 1)
        self.out = out
        self.shown = None  #   the last step printed

    def say(self, percent):
        """Print this step, when it is a step not printed yet."""
        if self.shown is None or percent > self.shown:
            self.shown = percent
            self.out("%s %d%%" % (WORD, percent))

    def start(self):
        self.say(0)

    def reach(self, line):
        """The parse is at this line (1 is the first)."""
        percent = min(line, self.total) * 100 // self.total
        self.say(min(percent // STEP * STEP, 100))

    def finish(self):
        """The walk is done: the bar is full."""
        self.say(100)
