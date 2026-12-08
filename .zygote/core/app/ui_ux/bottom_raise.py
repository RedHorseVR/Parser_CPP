"""The raise button of the grey bars (Z 2.19.58): one press sends the drag bar between the workbench and the bottom area as far up as it goes, a second press puts it back.

One object holds the drag bar and every bar's raise button, so all five tabs always show the same state: an up chevron (press = raise) or a down chevron (press = back).
Dragging the bar by hand overrides: the old place is forgotten, the buttons go back to the up chevron, and the place the person chose is the normal one.
setSizes() does not report a drag, so only the person's own drag (splitterMoved) forgets the old place."""


class BottomRaise:
    def __init__(self, splitter):
        self.splitter = splitter
        self.bars = []
        self.before = None                                     # the sizes the drag bar had before it was raised (None: not raised)
        splitter.splitterMoved.connect(self.dragged)

    def add(self, bar):
        """A bar of the tab strip: its raise button joins (it shows the state at once)."""
        if bar in self.bars:
            return                                             # one connection per bar, never two
        self.bars.append(bar)
        bar.raise_button.clicked.connect(self.pressed)
        bar.set_raised(self.before is not None)

    def remove(self, bar):
        """A bar leaves the strip (a helper torn off into a window): its button stops raising the drag bar. Before Z 2.19.95 the connection stayed, so pressing Dock in the
        window also toggled the main window's drag bar (it jumped to the raised place), and every tear-off and dock back added one more connection."""
        if bar in self.bars:
            self.bars.remove(bar)
            bar.raise_button.clicked.disconnect(self.pressed)

    def show_state(self):
        for bar in self.bars:
            bar.set_raised(self.before is not None)

    def pressed(self):
        if self.before is None:
            self.before = list(self.splitter.sizes())
            self.splitter.setSizes([0, max(1, sum(self.before))])      # the top part keeps only what it cannot go below
        else:
            self.splitter.setSizes(self.before)
            self.before = None
        self.show_state()

    def dragged(self, position=0, index=0):
        """The person moved the drag bar: whatever it is now is the normal place."""
        if self.before is not None:
            self.before = None
            self.show_state()

    def sizes_to_keep(self):
        """What the project keeps for this drag bar: the place before the raise (a restart while raised comes back at the old place)."""
        return list(self.before) if self.before is not None else self.splitter.sizes()
