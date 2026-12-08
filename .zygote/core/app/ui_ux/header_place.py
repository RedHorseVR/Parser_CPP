"""The header: where the title block (name, version, last change), the date and the program icon sit on the toolbar.

They are children of the toolbar, not toolbar entries, so the toolbar can never hide them. The icon stays at the top right with the date above it.
The title block sits in the middle of the free space; when the window is small it slides left, and when it would touch the Run buttons it goes
under them. The text is never cut with dots."""
from PySide6.QtCore import QEvent, QObject, QPoint
from PySide6.QtGui import QFontMetrics


class HeaderPlace(QObject):
    GAP = 10          # space between the block and its neighbours, in pixels
    DATE_GAP = 4      # Z 2.19.96: space between the date and the program icon under it
    EDGE = 12         # Z 2.19.95: the one side margin of the header: the Run button's left edge and the date's right edge are this far from the window edge

    def __init__(self, bar, title, date, icon, strip=None, caption=None, location=None, line=None):
        super().__init__(bar)
        self.location = location                        # Z 2.19.101: PROJECT LOCATION (caption and path): its first line is on the level of `line`, the last-change line of the title block
        self.line = line
        self.caption = caption                          # the words under the program icon (Run test)
        self.strip = strip                              # the message strip: under the toolbar buttons, left of the title block
        self.bar = bar
        self.title = title
        self.date = date
        self.icon = icon
        self.busy = False                               # place() moves things that send events back to it
        for widget in (title, date, icon) + tuple(w for w in (strip, caption, location) if w is not None):
            widget.setParent(bar)
            widget.show()
        bar.installEventFilter(self)
        title.installEventFilter(self)                  # the restart note appearing changes the block's height
        self.place()

    def eventFilter(self, watched, event):
        if self.busy:
            return False
        if watched is self.title and event.type() == QEvent.LayoutRequest:
            self.place()
        elif watched is self.bar and event.type() in (QEvent.Resize, QEvent.Show, QEvent.LayoutRequest, QEvent.ActionChanged):
            self.place()
        return False

    def buttons_right(self):
        """The right edge of the last visible button, and the height of the button row."""
        right, height = 0, 0
        for action in self.bar.actions():
            if action.isVisible():
                rect = self.bar.actionGeometry(action)
                right = max(right, rect.right())
                cell = self.bar.widgetForAction(action)
                height = max(height, cell.sizeHint().height() + rect.top() if cell is not None else 0)
        return right, height

    def place(self):
        self.busy = True
        try:
            self.place_all()
        finally:
            self.busy = False

    def place_all(self):
        bar = self.bar
        title_w, title_h = self.title.sizeHint().width(), self.title.sizeHint().height()
        self.title.resize(title_w, title_h)
        date_h = self.date.sizeHint().height()
        icon_w, icon_h = self.icon.width(), self.icon.height()
        label_w = self.caption.sizeHint().width() + 4 if self.caption is not None else 0       # the whole label, whatever the screen scaling
        date_w = self.date.sizeHint().width() + 4                       # the whole date, whatever the screen scaling
        group_w = max(icon_w, label_w, date_w)                          # Z 2.19.96: the widest of the three sets the group; its right edge is EDGE from the window edge (measured from the end of the label text, not the icon)
        icon_x = bar.width() - self.EDGE - group_w
        self.date.setGeometry(icon_x, 0, group_w, date_h)
        self.icon.move(icon_x + (group_w - icon_w) // 2, date_h + self.DATE_GAP)       # the icon's centre is the label's centre
        caption_h = 0
        if self.caption is not None:
            caption_h = self.caption.sizeHint().height()
            self.caption.setGeometry(icon_x, date_h + self.DATE_GAP + icon_h, group_w, caption_h)
        buttons_right, buttons_h = self.buttons_right()
        free_left = buttons_right + self.GAP
        free_right = icon_x - self.GAP
        wanted = max(title_h, date_h + self.DATE_GAP + icon_h + caption_h)
        x = free_left + (free_right - free_left - title_w) // 2
        y = 0
        if x < free_left:                                       # too small for the middle: slide left
            x = max(self.GAP // 2, free_right - title_w)
        if x < free_left:                                       # still touches the Run buttons: go under them
            y = buttons_h + 2
            wanted = max(wanted, y + title_h)
        self.title.move(x, y)
        self.title.raise_()
        self.place_strip(buttons_h, x, y)
        wanted = max(wanted, self.place_location(x, y, icon_x))
        if bar.minimumHeight() != wanted or bar.maximumHeight() != wanted:
            bar.setFixedHeight(wanted)

    def place_location(self, title_x, title_y, icon_x):
        """Z 2.19.101: PROJECT LOCATION sits at the left, its caption centered on the level of the last-change line (measured from that line, not a guessed space). It is under the title block
        in the z-order, so the title block keeps its mouse. Returns the bottom of the label (the bar is at least that tall)."""
        if self.location is None or self.line is None:
            return 0
        middle = title_y + self.line.mapTo(self.title, QPoint(0, 0)).y() + self.line.height() // 2
        top = max(0, middle - QFontMetrics(self.location.font()).height() // 2)
        height = self.location.sizeHint().height()
        self.location.setGeometry(self.EDGE, top, max(60, icon_x - self.GAP - self.EDGE), height)
        return top + height + 2

    def place_strip(self, buttons_h, title_x, title_y):
        """The strip sits under the buttons, from the left edge to the title block; it is hidden when the title block was slid under the buttons or the room is too small."""
        if self.strip is None:
            return
        top = buttons_h + self.GAP // 2
        room = title_x - self.GAP - self.GAP // 2
        height = self.strip.sizeHint().height()
        fits = title_y == 0 and room >= 60 and top + height <= self.bar.height()
        self.strip.setVisible(fits)
        if fits:
            self.strip.setGeometry(self.GAP // 2, top, room, height)
