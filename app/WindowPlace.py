"""Where the flow window opens: the four numbers VFlow and the legacy tool read from the footer of a flow file (left, top, width, height in pixels).

With a screen the window is half the width and half the height of the main screen, starts near the top left corner and is moved a random number of 10 pixel steps to the right and, on its own, down, so many parsed files do not open on top of each other. With no screen (a console on a machine without a display, a test run) the size is a standard one and the same random move applies. The parser cannot see windows that are already open, so the move is random and nothing is kept between runs. Keeping a saved window on a screen that exists is VFlow's job."""

import random


class Display:
    """The size of the main screen, asked of Tk (the same on every system); None when there is no screen or no tkinter."""

    @staticmethod
    def size():
        try:
            import tkinter
        except ImportError:
            return None
        try:
            root = tkinter.Tk()
        except tkinter.TclError:
            return None
        root.withdraw()
        found = (root.winfo_screenwidth(), root.winfo_screenheight())
        root.destroy()
        return found


class Place:
    STANDARD = (799, 852)  #   width and height with no screen: the size the legacy tool already opens
    CORNER = 20  #   pixels from the top left corner where the first window would sit
    STEP = 10  #   the move is a whole number of these
    STEPS = 15  #   at most this many steps, so a move is at most 150 pixels
    SHARE = 2  #   a window is one half of the screen in each direction

    def __init__(self, screen, chance=None):
        """screen is (width, height) of the main screen or None; chance is a random.Random (a new one when not given)."""
        self.screen = screen
        self.chance = chance if chance is not None else random.Random()

    def numbers(self):
        """(left, top, width, height)."""
        left = self.CORNER + self.STEP * self.chance.randint(0, self.STEPS)
        top = self.CORNER + self.STEP * self.chance.randint(0, self.STEPS)
        if self.screen is None:
            width, height = self.STANDARD
            return left, top, width, height
        width = self.screen[0] // self.SHARE
        height = self.screen[1] // self.SHARE
        left = min(left, self.screen[0] - width)
        top = min(top, self.screen[1] - height)
        return left, top, width, height
