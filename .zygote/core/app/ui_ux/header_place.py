"""The header: where the title block (name, version, last change), the program icon, the core mark and the location line sit on the toolbar.

Z 2.20.17 (Luis's mock-up): the date is gone (the last change says it); the core mark (Core Z_x) sits on the level of the menus, above the title block; the title block sits in the middle of the
free space on the buttons' row; the location line is ONE row under all of it, over the whole window width. They are children of the toolbar (the core mark of the menu bar), not toolbar
entries, so the toolbar can never hide them. The icon stays at the top right with its caption under it. When the window is small the title block slides left, and when it would touch the
Run buttons it goes under them. The text is never cut with dots (the location's place is the one line that is: the middle of a long path)."""
from PySide6.QtCore import QEvent, QObject, QPoint


class HeaderPlace(QObject):
    GAP = 10          # space between the block and its neighbours, in pixels
    EDGE = 12         # Z 2.19.95: the one side margin of the header: the Run button's left edge and the icon group's right edge are this far from the window edge
    ROW_GAP = 2       # Z 2.20.17: space between the title block and the location row under it

    def __init__(self, bar, title, icon, strip=None, caption=None, location=None, core=None, menubar=None):
        super().__init__(bar)
        self.location = location                        # PROJECT LOCATION (caption, tick and path): ONE row under the title block, over the whole width
        self.core = core                                # the core mark row: a child of the menu bar, on the level of the menus
        self.menubar = menubar
        self.caption = caption                          # the words under the program icon (Run test)
        self.strip = strip                              # the message strip: under the toolbar buttons, left of the title block
        self.bar = bar
        self.title = title
        self.icon = icon
        self.report = None                              # Z 2.20.22: a callable that takes one sentence (the window's Log); told when the location row cannot stand up a row, and why
        self.note = ''
        self.busy = False                               # place() moves things that send events back to it
        for widget in (title, icon) + tuple(w for w in (strip, caption, location) if w is not None):
            widget.setParent(bar)
            widget.show()
        if core is not None and menubar is not None:
            core.setParent(menubar)
            core.show()
            menubar.installEventFilter(self)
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
        elif watched is self.menubar and event.type() in (QEvent.Resize, QEvent.Show, QEvent.ActionChanged):
            self.place_core()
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
        icon_w, icon_h = self.icon.width(), self.icon.height()
        label_w = self.caption.sizeHint().width() + 4 if self.caption is not None else 0       # the whole label, whatever the screen scaling
        group_w = max(icon_w, label_w)                                  # the wider of the two sets the group; its right edge is EDGE from the window edge (measured from the end of the label text, not the icon)
        icon_x = bar.width() - self.EDGE - group_w
        self.icon.move(icon_x + (group_w - icon_w) // 2, 0)             # Z 2.20.17: the icon is at the top (no date over it); its centre is the label's centre
        caption_h = 0
        if self.caption is not None:
            caption_h = self.caption.sizeHint().height()
            self.caption.setGeometry(icon_x, icon_h, group_w, caption_h)
        buttons_right, buttons_h = self.buttons_right()
        free_left = buttons_right + self.GAP
        free_right = icon_x - self.GAP
        x = free_left + (free_right - free_left - title_w) // 2
        y = 0
        if x < free_left:                                       # too small for the middle: slide left
            x = max(self.GAP // 2, free_right - title_w)
        if x < free_left:                                       # still touches the Run buttons: go under them
            y = buttons_h + 2
        self.title.move(x, y)
        self.title.raise_()
        row_top = max(y + title_h, icon_h + caption_h, buttons_h) + self.ROW_GAP      # the location row starts under the title block, the icon group and the buttons
        head_top, row_top, why = self.head_slot(buttons_h, row_top, x, y)
        self.place_strip(buttons_h, x, y, row_top if head_top is None else head_top)
        self.place_core(x, title_w)
        wanted = self.place_location(row_top, head_top, why)
        if bar.minimumHeight() != wanted or bar.maximumHeight() != wanted:
            bar.setFixedHeight(wanted)

    def place_core(self, title_x=None, title_w=None):
        """The core mark row sits on the level of the menus, centred over the title block, a distance from the menus (it is not a menu). It never covers the last menu."""
        if self.core is None or self.menubar is None:
            return
        if title_x is None:
            title_x, title_w = self.title.x(), self.title.width()
        width, height = self.core.sizeHint().width(), self.core.sizeHint().height()
        menus_right = 0
        for action in self.menubar.actions():
            if action.isVisible():
                menus_right = max(menus_right, self.menubar.actionGeometry(action).right())
        window = self.bar.window()                       # the title block and the menu bar share no parent: both are measured in the window
        middle = self.title.mapTo(window, QPoint(0, 0)).x() - self.menubar.mapTo(window, QPoint(0, 0)).x() + (title_w - width) // 2
        x = max(menus_right + 3 * self.GAP, middle)
        self.core.setGeometry(x, max(0, (self.menubar.height() - height) // 2), width, height)

    def head_slot(self, buttons_h, row_top, title_x, title_y):
        """Z 2.20.25.1 (Luis): where the location's first row (caption and tick) stands. It stands on the LAST row of the band the title block and the icon group already need (the level of the last
        change and the Run test caption), left of the title block, and never above the Run buttons. The band grows only when the buttons are taller than the rest, so the row costs no height of its own.
        Returns (its top, the top of the place row under it, the reason it cannot stand there: '' when it can; the top is None when it cannot)."""
        if self.location is None:
            return None, row_top, ''
        head_w, head_h = self.location.head.sizeHint().width(), self.location.head.sizeHint().height()
        room = title_x - self.GAP - self.EDGE
        if title_y != 0:
            return None, row_top, 'the title block sits under the Run buttons'
        if head_w > room:
            return None, row_top, f'the row is {head_w}px wide and the room left of the title block is {room}px'
        head_top = max(row_top - self.ROW_GAP - head_h, buttons_h)
        return head_top, max(row_top, head_top + head_h + self.ROW_GAP), ''

    def place_location(self, top, head_top=None, why=''):
        """The location: from the left margin to the right margin, under the title block. With a `head_top` its first row (caption and tick) stands there, beside the title block (see head_slot); the place
        then has the whole row under it. Without one the two rows sit one over the other and `why` is said once in the Log. Returns the bottom."""
        if self.location is None:
            return top
        width = max(60, self.bar.width() - 2 * self.EDGE)
        if head_top is not None:
            head = self.location.head
            row = self.location.lift_head(self.bar)
            row.setGeometry(self.EDGE, head_top, head.sizeHint().width(), head.sizeHint().height())
            row.raise_()
            self.location.setGeometry(self.EDGE, top, width, self.location.place.sizeHint().height())
            self.tell('')
            return top + self.location.place.sizeHint().height() + 2
        self.tell(why)
        self.location.drop_head()
        height = self.location.sizeHint().height()
        self.location.setGeometry(self.EDGE, top, width, height)
        return top + height + 2

    def tell(self, why):
        """Z 2.20.22: the reason the location row stays on two stacked rows is said once in the Log (it changes only when the reason changes), so a header that does not lift can be read, not guessed."""
        if why != self.note:
            self.note = why
            if why and self.report is not None:
                self.report(f'Header: the location row stays under the title block because {why}.')

    def place_strip(self, buttons_h, title_x, title_y, row_top):
        """The strip sits under the buttons, from the left edge to the title block; it is hidden when the title block was slid under the buttons or the room is too small. `row_top` is where the first row under it begins."""
        if self.strip is None:
            return
        top = buttons_h + self.GAP // 2
        room = title_x - self.GAP - self.GAP // 2
        height = self.strip.sizeHint().height()
        fits = title_y == 0 and room >= 60 and top + height <= row_top
        self.strip.setVisible(fits)
        if fits:
            self.strip.setGeometry(self.GAP // 2, top, room, height)
