"""Zygote window: a focused toolbar (Run, Run tests, Commit) with the version stack on the right, a File menu for the rest,
folder tree left and icon view right (both zoomable on their own), and a log below, all separated by splitters.

Look rules (DOCTRINE): only things that can be pressed look like buttons; information is plain text; active text, if it
ever exists, is colored and underlined like a link. The look itself lives in theme.py.

The whole window takes drops: a build ZIP is unpacked over the project, a folder becomes the project (after a
confirmation). Nothing here watches files: the labels and views are read again when the window is shown, when it
becomes the active window and after each action.
"""
import datetime
import time
import functools
import zipfile
import html
import re
import shutil
from pathlib import Path

import shiboken6

from PySide6.QtCore import QCoreApplication, QDir, QEvent, QMimeData, QModelIndex, QPoint, QPointF, QRect, QSize, QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QAction, QColor, QFont, QFontMetrics, QGuiApplication, QIcon, QKeySequence, QPainter, QPixmap, QPixmapCache, QPolygonF, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QLabel, QListView, QMainWindow, QMenu,
                               QHBoxLayout, QInputDialog, QMessageBox, QPlainTextEdit, QPushButton, QSizePolicy, QSplitter, QStackedWidget, QTabBar, QToolBar, QToolButton,
                               QTreeView, QVBoxLayout, QWidget)

import crashlog
from functional import core
from functional import cleanup, languages, own_env, restructure, git_tools, renaming, old_setup
from functional.rebuild import Rebuild
from functional.chat_places import ChatPlaces
import terminal
from ui_ux.busy_create import create_with_splash, run_busy
from ui_ux.commit_runner import CommitRunner
from ui_ux.agents_window import AgentsWindow
from ui_ux.ai_window import AIWindow
from ui_ux.panel_renderer import PanelWindow
from ui_ux.cli import CliButton, FolderButton
from ui_ux.find_dialog import FindDialog      # Z 2.20.22: open_find named it without importing it ("name FindDialog is not defined")
from functional.mcp_server import McpError, McpServer
from functional.mcp_session import McpSession
import tunnelfetch
from ui_ux.mcp_tunnel import McpTunnel
from ui_ux.mcp_bridge import ZygoteBridge
from ui_ux.mcp_attached import AttachedBridge
from ui_ux.mcp_allow import START_SCRIPT, STOP_SCRIPT
from ui_ux.mcp_button import McpButton
from ui_ux.mcp_panel import McpPanel
from ui_ux.help_window import HelpWindow
from ui_ux.folder_scout import FolderScout
from ui_ux.marks_scout import MarksScout
from ui_ux.mcp_scout import McpScout
from ui_ux.debug_control import DebugControl
from ui_ux.code_window import DropToCode
from ui_ux.instance import InstanceGuard, bring_to_front, flash
from ui_ux.chatbot_settings import ChatbotSettingsDialog
from ui_ux.developer_settings import DeveloperSettingsDialog
from ui_ux.language_editor import LanguageEditor
from ui_ux.dialogs import serious_question
from ui_ux.dialogs import SkippedNamesDialog, NameCardDialog, AboutDialog, ConfirmProjectDialog, DeployDialog, GitSettingsDialog, HeldFilesDialog, HistoryWindow, IconsDialog, LayoutDialog, StartDialog, NewProjectDialog, MakeZipDialog, OpenProjectDialog, PreferencesDialog, ProjectSettingsDialog, IconsPanel, RebuildDialog, RevertDialog, TestsDialog, ToolsDialog, CleanupDialog, ZipPreviewDialog
from ui_ux.lazy_model import LazyModel
from ui_ux.models import FolderTint, ProjectModel, ProjectOnlyProxy
from ui_ux.header_place import HeaderPlace
from ui_ux.location_line import LocationLine
from ui_ux.missing_module import MissingModuleDialog
from ui_ux.toast import ClickCloser, Toast
from ui_ux.message_strip import MessageStrip
from ui_ux import construction
from ui_ux.tooltips import TipFilter, ToolsLabel
from ui_ux.panels import PictureButton, TitledPanel
from ui_ux.project_log import ProjectLogPage
from ui_ux.log_tools import LogButtons
from shiboken6 import isValid
from ui_ux.callout import CalloutBubble, LitHint, MenuCallouts
from ui_ux.first_run import FirstRunGuide
from ui_ux.red_x import red_x_icon
from ui_ux.zygote_log import ZygoteLog
from ui_ux.shell_tabs import BottomTabs, ShellPage, ShellWindow, TabGhost, close_button
from ui_ux.bottom_raise import BottomRaise
from ui_ux.tool_row import ToolRow
from ui_ux.bar_icons import green_triangle
from ui_ux.theme import Theme
from ui_ux.folder_views import FolderDetails, FolderIcons, HeldDelegate, PathBar, UpButton, ViewToggle
from ui_ux.recycle import TrashWindow, bin_icon
from ui_ux.zoom import IconZoomFilter, TreeZoomFilter, ZoomFilter

ICON_FILE = core.ICON_FILE
ZYGOTE_LOGS = core.ZYGOTE_ROOT / '.zygote' / 'logs'          # where Zygote keeps its own log (Z 2.19.90); tests point it elsewhere


def label(point_size, bold=False, dim=False, bright=False):
    text = QLabel('')
    font = QFont()
    font.setPointSize(point_size)
    font.setBold(bold)
    text.setFont(font)
    text.setAlignment(Qt.AlignRight)
    if dim:
        text.setObjectName('dim')                                  # the theme gives it the quieter color
    if bright:
        text.setObjectName('bright')                               # and this one the bright color
    return text


MCP_TIP = 'MCP toggle'


class MainWindow(QMainWindow):
    opening = None                                                # Z 2.20.12: a Zygote project chosen to open from the new-project panel (set by ask_new_project; None otherwise)
    MIN_WIDTH = 800                                               # one smallest window size for every project
    MIN_HEIGHT = 560
    CRUMB_SCALE = 1.4                                             # the breadcrumb over the workbench: its size against the other panel titles
    CRUMB_PAD = 10                                                # and the extra height of its bar, in pixels
    HEADER_ICON = 64                                              # the program icon at the right of the header, in pixels

    working_space_ready = Signal()                                 # the project's folder is in the folder view and in the tree

    deploy_zip = False                                          # Z 2.19.126.30: this Deploy also makes the hand-off ZIP (set by the Deploy window from its sticky tick; the tick itself is kept per project, Z 2.19.126.35)

    def __init__(self, launch_folder=None):
        super().__init__()
        self.restarting = False                                   # Z 2.19.123: a restart is under way: the window ends without a question and lets its name go first
        self.restart_box = None                                   # Z 2.19.124.3: the one 'Restart required' box of this window (not modal), None when it is not showing
        self.stale_open = False                                   # Z 2.19.119: the Restart / Close question of a window whose files changed under it has been asked
        TipFilter.install()                                        # every tip wrapped and on screen; a disabled button still shows its tip
        self.project = None
        self.core_notice = None                                    # Z 2.19.120: set when the project's core copy was refreshed at open; the splash shows it
        self.drop_row = ''                                         # Z 2.19.126.17: the folder row a drop from the desktop landed on (the view tells it just before the drop is handled)
        self.layout_heading = ('', '')                             # the two top lines of the standard layout panel (set by update_core)
        self.layout_continued = False                              # the person pressed Continue on that panel (the new Zygote may start)
        self.instance = None                                      # the InstanceGuard of this window (one window per project)
        self.launch_panel = False                                 # Z 2.20.7 (Luis): True when the icon or a launcher of Zygote itself started this window with the start panel (main.py sets it)
        self.core_update_failed = ''                              # Z 2.20.16: the sentence of a core refresh that failed at the start of this window (shown once the window is up)
        self.open_failed = False                                  # Z 2.20.16: the project of --project could not be opened: this process ends after the error is shown
        self.start_ended = False                                  # True when the start panel decided this window has nothing to do (the project it chose runs in another window)
        self.new_description = ''                                 # Z 2.20.25: the brief description typed in the last new-project panel (saved after the project is made)
        self.new_readme = False                                   # Z 2.20.8: the Create README box of the last new-project panel (read after the project is made)
        self.new_panel_first = False                              # Z 2.20.8 (Luis): True for a window started by Project > New: the new-project panel comes first
        self.icon_drops = []                                      # Z 2.20.8 (Luis): the items dropped on the Zygote icon (command line); empty for any other start
        self.scratch = None                                       # Z 2.19.126.50: the temp folder of a blank session that has not become a project yet (None otherwise)
        self.dropped_code = None
        self.dropped_keep_out = []
        self.first_run = None                                        # Z 2.19.126.98 (Luis): the guide of a new project's first minutes (welcome, then the bubbles); None when there is none
        self.new_project_chat = False                             # Z 2.19.126.50: the chat to open is the start of a brand new project (a blank session)
        self.ready_sent = False
        self.launch_folder = Path(launch_folder) if launch_folder else Path.cwd()   # where Zygote was started from
        self.setWindowTitle(core.running_title())                   # Z 2.19.126.8: a review's merged copy names itself from the first moment (the title was blank until a project opened)
        if ICON_FILE.is_file():
            self.setWindowIcon(QIcon(str(ICON_FILE)))
        self.setAcceptDrops(True)
        self.setMinimumSize(self.MIN_WIDTH, self.MIN_HEIGHT)
        self.resize(1000, 660)

        texts = core.ui_texts()
        self.path_label = LocationLine(texts['project_location'], texts['location_tick'], texts['location_tick_tip'], texts['location_grey'])      # Z 2.19.126.43: the LOCATION line (caption, the Absolute tick, the place in the workbench)
        self.path_label.set_absolute(core.location_absolute())      # the tick is sticky: this computer's own setting
        self.path_label.absolute_changed.connect(lambda on: self.guarded(functools.partial(self.location_tick_changed, on)))
        self.path_label.folder_clicked.connect(lambda folder: self.guarded(functools.partial(self.location_clicked, folder)))      # Z 2.20.10
        self.location_folder = None                                # the folder the Location line names (the one the folder view shows)
        big = self.path_label.font()
        big.setPointSizeF(big.pointSizeF() * 2 if big.pointSizeF() > 0 else 18)            # the location, twice the size
        self.path_label.setFont(big)
        # Z 2.19.101: the location sits IN the header (HeaderPlace puts its caption on the level of the last-change line); no margins, no row of its own over the workbench

        self.computer_tree = self.make_tree()
        self.computer_tree.clicked.connect(self.show_computer_folder)
        self.tree = self.make_tree()                              # the project's own tree
        self.tree.clicked.connect(self.show_folder)
        self.icons = FolderIcons()
        self.icons.setViewMode(QListView.IconMode)
        self.icons.setResizeMode(QListView.Adjust)
        self.icons.setUniformItemSizes(True)
        self.icons.setStyleSheet('QListView { padding-top: 10px; }')   # the first row (the recycle bin) does not touch the title bar
        self.details = FolderDetails()                            # the same folder as a list with columns (View: Details)
        self.details.setRootIsDecorated(False)
        self.details.setUniformRowHeights(True)
        self.details.setSortingEnabled(True)
        for view in (self.icons, self.details):
            view.setDefaultDropAction(Qt.CopyAction)              # dragging out only copies (the model says so too): the original stays in the project
            view.setDragDropMode(QAbstractItemView.DragDrop)      # a file can be dragged OUT (Project settings drop box, the recycle bin); only Zygote's own drags come IN
            view.setSelectionMode(QAbstractItemView.ExtendedSelection)      # Shift = a range, Ctrl = add or remove, a box dragged from empty space
            view.setAcceptDrops(True)
            view.viewport().setAcceptDrops(True)
            view.refused.connect(self.say)
            view.dragFinished.connect(self.handoff_drag_finished)    # Z 2.19.90: a drag out of the window ends the handoff reminder
            view.restoreDropped.connect(lambda slots: self.guarded(functools.partial(self.restore_dropped, slots)))
            view.doubleClicked.connect(self.open_item)
            view.setEditTriggers(QAbstractItemView.SelectedClicked)     # the way of Windows: a second click on a selected item's name edits it; a double-click opens, and Qt cancels the edit for it
            QShortcut(QKeySequence('F2'), view, functools.partial(self.guarded, self.rename_current), context=Qt.WidgetShortcut)      # F2 = Rename in the menu: one path (begin_rename)
            for keys, action in (('Ctrl+X', self.key_cut), ('Ctrl+C', self.key_copy), ('Ctrl+V', self.key_paste), ('Delete', self.key_delete)):      # Z 2.20.5 (Luis): the keys of the menu items, on the same actions (one path each)
                QShortcut(QKeySequence(keys), view, functools.partial(self.guarded, action), context=Qt.WidgetShortcut)
            view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.icons.customContextMenuRequested.connect(self.show_icons_menu)
        self.details.customContextMenuRequested.connect(self.show_details_menu)
        self.computer_zoom = TreeZoomFilter(self.computer_tree)  # Ctrl + wheel, each panel on its own
        self.tree_zoom = TreeZoomFilter(self.tree)
        self.icons_zoom = IconZoomFilter(self.icons)
        self.details_zoom = TreeZoomFilter(self.details)
        self.zoom_filters = {'computer': self.computer_zoom, 'tree': self.tree_zoom, 'icons': self.icons_zoom, 'details': self.details_zoom}

        self.computer_panel = TitledPanel('Computer', self.computer_tree)
        self.project_panel = TitledPanel('Project workspace', self.tree)
        self.root_button = QPushButton('Root')                    # jumps to the project's working folder from anywhere inside it
        self.root_button.setToolTip('Show the project\'s root folder')
        self.root_button.setObjectName('toolbutton')              # the same look as Stop and Clear
        self.root_button.setFixedHeight(22)                       # fits the bar: the panel title bars keep their height
        self.root_button.clicked.connect(lambda: self.guarded(self.go_root))
        self.back_button = QPushButton('\u25c0 Back')                    # Z 2.19.91: the folder shown before this one; dark (disabled), never hidden, when there is none
        self.back_button.setToolTip('Show the folder you were in before')
        self.back_button.setObjectName('toolbutton')
        self.back_button.setFixedHeight(22)
        self.back_button.setMinimumWidth(0)
        self.back_button.setStyleSheet('padding: 0 4px;')
        self.back_button.setEnabled(False)
        self.back_button.clicked.connect(lambda: self.guarded(self.go_back))
        self.going_back = False
        self.open_problems = []                                   # Z 2.20.25.19: the failed steps of an opening (see guarded_step)
        self.folder_history = []                                  # the folders shown before the one on screen (memory only, newest last)
        self.project_panel.title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)       # at the smallest window the title is clipped before the bar asks for more width
        self.project_panel.add_right_widget(self.back_button)
        self.project_panel.add_right_widget(self.root_button)
        self.project_panel.row.setAlignment(self.root_button, Qt.AlignVCenter)       # the color of the bar all around it
        self.tree_proxy = None
        self.icon_stack = QStackedWidget()
        self.icon_stack.addWidget(self.icons)
        self.icon_stack.addWidget(self.details)
        self.icon_panel = TitledPanel('', self.icon_stack)       # its title names the folder shown
        self.folder_title = PathBar()                             # the clickable path; the folder in view is plain text
        self.folder_title.chosen.connect(lambda path: self.guarded(functools.partial(self.open_inside, path)))
        crumb = self.folder_title.font()                           # Z 2.19.95: the breadcrumb is bigger and taller than the other panel titles
        crumb.setPointSizeF(crumb.pointSizeF() * self.CRUMB_SCALE if crumb.pointSizeF() > 0 else 14)
        self.folder_title.setFont(crumb)
        self.folder_title.setMinimumHeight(self.folder_title.fontMetrics().height() + self.CRUMB_PAD)
        self.icon_panel.set_title_widget(self.folder_title)
        self.up_button = UpButton()                            # one level up (the picture app_tree\\assets\\ui\\up_folder.png); grey at the project's root
        up_picture = QIcon(str(core.ui_picture('up_folder.png')))                  # at the project's root (button off): a blank grey folder
        up_picture.addPixmap(QPixmap(str(core.ui_picture('up_folder_root.png'))), QIcon.Disabled)
        self.up_button.setIcon(up_picture)
        self.up_button.setObjectName('picturebutton')             # no button face: the folder sits on the grey of the bar
        self.up_button.setIconSize(QSize(24, 22))
        self.up_button.setToolTip('Up one folder')
        self.up_button.setFixedSize(28, 24)
        self.up_button.clicked.connect(lambda: self.guarded(self.go_up))
        self.up_button.setToolTip('Up one folder (drop green items here to move them up)')
        self.up_button.movedOut.connect(lambda paths: self.guarded(functools.partial(self.move_up, paths)))
        self.icon_panel.add_left_widget(self.up_button)
        self.before_zip = None                                    # the sort and view to go back to after the zip folder
        self.sort_box = QComboBox()
        self.sort_box.setToolTip('Sort the items of this folder')
        for text, column, descending in (('Sort: Name (A to Z)', 0, False), ('Sort: Name (Z to A)', 0, True),
                                         ('Sort: Date modified (oldest first)', 3, False), ('Sort: Date modified (newest first)', 3, True),
                                         ('Sort: Type (A to Z)', 2, False), ('Sort: Type (Z to A)', 2, True),
                                         ('Sort: Size (smallest first)', 1, False), ('Sort: Size (largest first)', 1, True)):
            self.sort_box.addItem(text, (column, descending))
        self.sort_box.currentIndexChanged.connect(self.sort_changed)
        self.view_box = ViewToggle()                              # Z 2.20.5 (Luis): ONE button that flips between the two views
        self.view_box.setToolTip('Show the items as icons or as a list with details (press to flip)')
        self.view_box.currentIndexChanged.connect(self.view_changed)
        self.icon_panel.add_right_widget(self.sort_box)           # Sort and View sit at the right end, beside the cmd, PowerShell and folder buttons
        self.icon_panel.add_right_widget(self.view_box)
        self.folder_button = FolderButton('Show the folder in view in the file manager')
        self.folder_button.clicked.connect(lambda: self.guarded(self.open_folder))
        self.icon_panel.add_right_widget(self.folder_button)
        self.cmd_button = CliButton('cmd', 'Open CLI here (Command Prompt). Right-click: as administrator.')
        self.powershell_button = CliButton('powershell', 'Open CLI here (PowerShell). Right-click: as administrator.')
        for button in (self.cmd_button, self.powershell_button):
            button.clicked.connect(functools.partial(self.press_cli, button.kind, False))
            button.admin_requested.connect(functools.partial(self.press_cli, button.kind, True))
            self.icon_panel.add_right_widget(button)
        self.left = QSplitter(Qt.Vertical)                       # drag the bar between the two trees
        self.left.addWidget(self.computer_panel)
        self.left.addWidget(self.project_panel)
        self.left.setSizes([220, 300])
        self.panes = QSplitter(Qt.Horizontal)
        self.panes.addWidget(self.left)
        self.panes.addWidget(self.icon_panel)
        self.panes.setSizes([300, 700])
        self.marks_scout = MarksScout(self)                      # the Git state of the files (the marks on the icons), read on one background thread
        self.marks_scout.ready.connect(self.marks_ready)
        self.marks_scout.failed.connect(self.say)
        self.mcp_scout = McpScout(self)                          # Z 2.20.25.20: the look at the bridge port is made on one background thread (0.5 s on every focus before)
        self.mcp_scout.ready.connect(self.mcp_looked)
        self.scout = FolderScout()                               # the one background reader of folder lists (starts when the first folder is opened)
        self.waiting = set()                                     # what the start-up still waits for: the splash stays until it is empty
        self.trash_window = None                                 # the recycle bin window (made when first opened, non-modal)
        self.build_models()                                      # after the panels exist: they show the folder names

        self.log = QPlainTextEdit()                              # its own Ctrl + wheel zoom comes with Qt
        self.log.setReadOnly(True)
        self.log_zoom = ZoomFilter(self.log)                     # Z 2.19.53: Ctrl + wheel over the Log zooms the Log only, and the size is kept per project
        self.zoom_filters['log'] = self.log_zoom
        self.zygote_log = ZygoteLog(self.log, ZYGOTE_LOGS)       # Z 2.19.90: the Zygote log keeps its lines in a file of Zygote's own logs folder, and has the buttons of the Project log
        self.zygote_log.said.connect(self.say)
        self.zygote_log.attach_wanted.connect(self.attach_log)
        self.zygote_log.open_wanted.connect(self.show_folder_in_workbench)
        self.zygote_log.begin()

        self.terminal_factory = terminal.make_terminal            # tests replace this; the terminal itself is made when the first program runs
        self.ai_window = None                                     # the AI panel, made when first asked for
        self.layout_ai_window = None                              # the AI panel described as data (data/ai_panel.json), made when first asked for
        self.agents_window = None                                 # the AI agents panel, made when first asked for
        self.place_restored = False                               # the window goes back to its saved place once per run
        self.console = None                                       # the terminal view, made on the first run (nothing starts by itself)
        self.handoff_bubble = None                                # Z 2.19.90: the bubble over the waiting handoff file in the workbench (made when first shown)
        self.handoff_wanted = None                                # the handoff file the workbench should select as soon as its folder is loaded
        self.parked_helpers = []                                  # helper chats whose tab was removed: blank pages kept until the main chat ends (a web page is never ended while the others live)
        self.helper_panels = {}                                   # Z 2.19.92: helper id -> its panel (a helper chat is a tab of its own; none opens by itself)
        self.chatbot_panel = None                                 # Z 2.19.55: the chat page, in the Chatbot tab (made by the Chatbot button; one per project window)
        self.committer = None                                     # the CommitRunner, made on the first Commit
        self.console_page = QWidget()
        self.console_layout = QVBoxLayout(self.console_page)
        self.console_layout.setContentsMargins(0, 0, 0, 0)
        self.console_split = QSplitter(Qt.Horizontal)             # the Console on the left; the code window on the right while debugging (drag the bar)
        self.console_split.setChildrenCollapsible(False)
        self.console_layout.addWidget(self.console_split)
        self.debugger = DebugControl(self)
        self.console_page.setObjectName('consolepage')            # black from the start, like the terminal that fills it
        self.console_page.setAttribute(Qt.WA_StyledBackground, True)
        self.bottom_tabs = BottomTabs()                           # the Zygote log, the Project log, the console, one tab per shell, and a "+" that makes the next shell
        self.bottom_tabs.tab_bar.setSelectionBehaviorOnRemove(QTabBar.SelectLeftTab)      # closing a shell never lands on the "+" tab
        self.bottom_tabs.addTab(self.log, 'Zygote log')           # Z 2.19.72: the Log is the Zygote log; the Project log is next to it, then the Console
        self.project_log = ProjectLogPage()                       # Z 2.19.57: every file of the project's .zygote\\logs folder, one after another
        self.project_log.said.connect(self.project_log_heard)
        self.project_log.attach_wanted.connect(self.attach_log)
        self.project_log.open_wanted.connect(self.show_folder_in_workbench)
        self.bottom_tabs.addTab(self.project_log, 'Project log')
        self.bottom_tabs.setTabToolTip(1, 'The log files of this project (its .zygote\\logs folder), the newest at the bottom. Refresh reads them again.')
        self.bottom_tabs.addTab(self.console_page, 'Console')
        self.bottom_tabs.setTabToolTip(2, 'With "Show console output" ticked (Settings > Project settings…), Run and Commit show the program here.')
        self.bottom_tabs.add_plus()
        self.bottom_tabs.plus_pressed.connect(lambda: self.guarded(self.new_shell))      # Z 2.19.107.1: the "+" is a button at the far right of the row, not a tab
        self.bottom_tabs.setCurrentWidget(self.console_page)      # opens on the Console (debug or regular), not the Log
        self.zygote_log_row = ToolRow().charcoal()                          # Z 2.19.90: the same buttons as the Project log: Send log, Copy log, Refresh, Open logs, Delete logs
        self.zygote_log_buttons = LogButtons(self.zygote_log_row, self.zygote_log)
        self.zygote_log_row.add_stretch()
        self.log_copy_button, self.log_clear_button = self.zygote_log_buttons.copy_button, self.zygote_log_buttons.delete_button
        self.stop_button = QPushButton('End program')             # Z 2.19.81: words instead of the red stop sign
        self.stop_button.setToolTip('End the program that runs in the Console (press again to force it)')
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(lambda: self.guarded(self.stop_console))
        self.console_clear_button = QPushButton('Clear console')  # Z 2.19.81: words instead of the trash can
        self.console_clear_button.setToolTip('Empty the Console (the next run starts on a clean screen); asks first')
        self.console_clear_button.clicked.connect(self.clear_console)
        self.code_button = QPushButton('Code')                    # shows or hides the code window (any project, debug mode or not)
        self.code_button.setToolTip('Show or hide the code window (it opens the debug entry point)')
        self.code_button.clicked.connect(lambda: self.guarded(self.debugger.toggle_window))
        self.shell_stop_button = self.tool_button('console_stop.png', 'Stop (red stop sign): end the shell of this tab')   # the two buttons of a shell tab act on the shell tab that is shown
        self.shell_stop_button.setEnabled(False)
        self.shell_stop_button.clicked.connect(lambda: self.guarded(self.stop_shell))
        self.shell_clear_button = self.tool_button('console_clear.png', 'Clear (trash can): empty this shell tab; asks first')
        self.shell_clear_button.clicked.connect(self.clear_shell)
        self.console_copy_button = QPushButton('Copy')
        self.console_copy_button.setToolTip('Copy all the text of the Console (its whole scroll-back) to the clipboard')
        self.console_copy_button.clicked.connect(self.copy_console)
        self.shell_copy_button = QPushButton('Copy')
        self.shell_copy_button.setToolTip('Copy all the text of this shell tab (its whole scroll-back) to the clipboard')
        self.shell_copy_button.clicked.connect(self.copy_shell)
        self.tab_tools = QStackedWidget()                         # the grey bars under the tab names: 0 = Log, 1 = Console (Code, a gap, Copy, Stop, Clear), 2 = a shell tab, 3 = the Project log, then the Chatbot's (added with its tab)
        self.tab_tools.addWidget(self.zygote_log_row)
        for buttons in ((self.code_button, None, self.console_copy_button, self.stop_button, self.console_clear_button),
                        (self.shell_copy_button, self.shell_stop_button, self.shell_clear_button)):
            tools = ToolRow().charcoal()                            # Z 2.19.126.7: the Console and shell bars are charcoal too
            for button in buttons:
                if button is None:
                    tools.add_gap()                                # the gap between Code and Copy / Stop / Clear
                    continue
                tools.add_button(button)
            tools.add_stretch()
            self.tab_tools.addWidget(tools)
        self.tab_tools.addWidget(self.project_log.bar)
        self.last_tab = self.bottom_tabs.currentIndex()           # the tab shown before the "+" was pressed
        self.tab_tools.setCurrentIndex(min(self.last_tab, 1))     # the buttons of the tab it opens on (the Console)
        self.bottom_tabs.currentChanged.connect(self.bottom_tab_changed)
        self.bottom_tabs.tab_bar.rename_wanted.connect(self.bottom_tabs.rename_in_place)
        self.bottom_tabs.tab_bar.menu_wanted.connect(self.shell_menu)
        self.bottom_tabs.renamed.connect(self.helper_renamed)
        self.bottom_tabs.tab_bar.tear_wanted.connect(self.begin_tear)
        self.bottom_tabs.tab_bar.tear_moved.connect(self.move_tear)
        self.bottom_tabs.tab_bar.tear_dropped.connect(self.end_tear)
        self.tear_hold = None                                          # (page, name, color, ghost) while a tab is carried
        self.torn = []                                                 # ShellWindow: shells dragged off the tabs
        self.bottom_tabs.set_tools(self.tab_tools)
        self.rows = QSplitter(Qt.Vertical)                       # drag the bar to give the bottom panel more or less room
        self.rows.addWidget(self.panes)
        self.rows.addWidget(self.bottom_tabs)
        self.rows.setStretchFactor(0, 1)
        self.rows.setSizes([300, 300])                           # Z 2.19.55: the first time (nothing saved) the icons and the bottom tabs share the height about equally
        self.rows.setChildrenCollapsible(False)                  # Z 2.19.53: the bottom area never disappears
        self.refresh_bottom_minimum()                            # Z 2.19.55: at least the strip with the tab names, the tab's own bar (Chatbot) and one text line
        self.log_zoom.changed.connect(self.refresh_bottom_minimum)
        self.bottom_raise = BottomRaise(self.rows)                # Z 2.19.58: the raise button at the far right of every grey bar
        for index in range(self.tab_tools.count()):
            self.bottom_raise.add(self.tab_tools.widget(index))

        self.today_label = label(10)
        self.today_label.setObjectName('headertext')                              # Z 2.20.17: the date is no longer shown (the last change says it); the label is kept, never placed
        self.since_label = label(10, dim=True)                   # Z 2.20.25.13 (Luis): the last change left the header (it is the title bar's words now); the label keeps the text, never placed
        self.since_label.setAlignment(Qt.AlignCenter)
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addWidget(self.rows, 1)
        self.setCentralWidget(central)

        self.build_menu()
        self.build_toolbar()
        self.refresh()
        self.say('Drop a project folder to open it, or a build ZIP to unpack it over the open project.')

    # ---- building the window ---------------------------------------------------------------------------------
    def make_tree(self):
        tree = QTreeView()
        tree.setHeaderHidden(True)
        tree.setDragEnabled(False)                              # dragging out of a tree would open a project by accident
        tree.setDragDropMode(QAbstractItemView.NoDragDrop)
        tree.setItemDelegate(HeldDelegate(tree))
        return tree

    def build_models(self):
        """Fresh file models. Called at start and when the project's folder must be let go (renaming it)."""
        self.computer_model = ProjectModel(self)                 # folders only: the drives
        self.computer_model.setFilter(QDir.AllDirs | QDir.Hidden | QDir.NoDotAndDotDot)
        self.tree_model = LazyModel(self.scout, self)            # folders only: the project (read by the scout, never on this thread)
        self.tree_model.setFilter(QDir.AllDirs | QDir.Hidden | QDir.NoDotAndDotDot)       # hidden too: .git must show
        self.icon_model = LazyModel(self.scout, self)            # folders and files
        self.icon_model.system_first = True                      # the workbench: the system block (blue folders, launcher, .zygote) comes first at the top
        self.icon_model.setFilter(QDir.AllEntries | QDir.Hidden | QDir.NoDotAndDotDot)
        for model in (self.tree_model, self.icon_model):
            model.directoryLoaded.connect(self.folder_loaded)
        self.icon_model.moveDropped.connect(lambda paths, folder: self.guarded(functools.partial(self.move_paths, paths, folder)))     # green items dropped on a folder
        self.icon_model.binDropped.connect(lambda paths: self.guarded(functools.partial(self.trash_paths, paths)))     # a green item dropped on the bin row
        self.icon_model.renameWanted.connect(lambda path, name: self.guarded(functools.partial(self.rename_item, path, name)))      # a name typed in the view
        self.icon_model.directoryLoaded.connect(self.start_pending_rename)
        self.icon_model.directoryLoaded.connect(self.handoff_folder_loaded)      # Z 2.19.90: the handoff file is selected as soon as its folder lists it
        self.clipboard_paths = []                                                       # Copy: what Paste will copy (memory only, nothing is written anywhere)
        self.clipboard_cut = False                                                      # Z 2.20.1: True when Cut put them there: Paste then MOVES them (memory only)
        self.pending_rename = None                                                      # a new item waits here until its folder has been read; then its name opens for editing
        self.computer_tree.setModel(self.computer_model)
        for column in (1, 2, 3):
            self.computer_tree.hideColumn(column)
        self.icons.setModel(self.icon_model)
        self.details.setModel(self.icon_model)
        self.details.setColumnWidth(0, 260)
        self.sort_changed()
        self.show_computer()

    def show_computer(self):
        """No project: the top tree browses the drives, the project tree is empty and the icon view shows the drives."""
        self.computer_model.project_root = self.tree_model.project_root = self.icon_model.project_root = None
        self.computer_model.setRootPath('')
        self.computer_tree.setRootIndex(QModelIndex())
        self.tree.setModel(None)
        self.tree_proxy = None
        self.icon_model.setRootPath('')
        self.show_in_views(QModelIndex())
        self.icon_model.with_bin = False
        self.show_title(None)
        self.up_button.setEnabled(False)

    def release_folder(self):
        """Let go of the project's folder so Windows can rename it (Qt's file models hold folders open)."""
        old = (self.computer_model, self.tree_model, self.icon_model)
        self.computer_tree.setModel(None)
        self.tree.setModel(None)
        self.tree_proxy = None
        self.icons.setModel(None)
        self.details.setModel(None)
        for model in old:
            model.setParent(None)
            model.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def add_action(self, menu, text, action, shortcut=None, checkable=False, tip=''):
        entry = QAction(text, menu)
        entry.setCheckable(checkable)
        if tip:
            entry.setToolTip(tip)                                # Z 2.19.51: a short line on the menu item (the menus show tips: see build_menu)
        if shortcut:
            entry.setShortcut(shortcut)
        if action is not None:
            entry.triggered.connect(lambda: self.guarded(action))
        menu.addAction(entry)
        return entry

    def build_menu(self):
        menu = self.menuBar().addMenu('&File')
        self.save_action = self.add_action(menu, '&Save layout', self.save_clicked, QKeySequence.Save)
        menu.removeAction(self.save_action)                      # Z 2.19.49: no longer in the menu (the layout is kept when the window closes or another project opens); the action and its code stay
        menu.setToolTipsVisible(True)
        self.reload_action = self.add_action(menu, '&Reload', self.reload_menu, QKeySequence('F5'),
                                             tip="Reads the project's files from the disk again. It offers a restart when Zygote's own files changed.")
        self.restart_action = self.add_action(menu, 'Rest&art Zygote…', self.restart_menu,
                                              tip='Shuts down the current session and starts it again.')       # Z 2.19.51: Reload and Restart together, a line, then Exit
        menu.addSeparator()
        self.clean_files_action = self.add_action(menu, 'Clean workbench &files', self.clean_workbench_files, tip='Tidies what an earlier Zygote left: the old layout, the old setup folder, retired files. It asks before it does anything.')      # Z 2.20.25.11 (Luis)
        self.find_file_action = self.add_action(menu, '&Find\u2026', self.find_menu, QKeySequence.Find, tip='Finds files by name or text in the folder the workbench shows.')      # Z 2.20.22 (Luis): Find is in the File menu too
        menu.addSeparator()
        quit_action = QAction('E&xit', self)
        quit_action.triggered.connect(self.close)
        menu.addAction(quit_action)
        settings_menu = self.menuBar().addMenu('&Configuration')     # Z 2.19.126.14 (was the Settings menu): what belongs to Zygote, the chatbots, the LLM and the developer
        settings_menu.setToolTipsVisible(True)
        settings_menu.aboutToShow.connect(self.name_ide_action)       # Z 2.20.8 (Luis): the entry carries the name of what is open, as the panel's title does
        self.zygote_configuration_action = self.add_action(settings_menu, '&Zygote IDE settings…', self.zygote_configuration, tip="The standard layout of a Zygote project: the required, optional and in-use components and the standard folders. Tick what the project should have.")
        settings_menu.addSeparator()                             # Z 2.20.7 (Luis): a line under Zygote IDE
        self.clear_cache_action = self.add_action(settings_menu, 'Clear chatbot cache on exit', self.clear_cache_choice, checkable=True, tip='Ticked: the chatbot cache (never the sign-in) is cleared every time Zygote closes, with no question. Unticked: Zygote asks at close.')       # Z 2.20.20 (Luis): right above Chatbot settings
        self.clear_cache_action.setChecked(bool(core.load_settings().get(core.CLEAR_CACHE_KEY)))
        self.chatbot_settings_action = self.add_action(settings_menu, '&Chatbot settings…', self.chatbot_settings, tip='The primary chatbot (its chat link, microphone, local LLM) and the chatbot helpers.')
        self.agents_action = self.add_action(settings_menu, '&LLM and API settings…', self.show_agents, tip='Opens the panel of AI agents (it was Zygote Agents, under Project).')       # Z 2.19.126.14: moved here from the Project menu
        settings_menu.addSeparator()                             # Z 2.19.101: Developer configuration stands alone at the bottom
        self.developer_settings_action = self.add_action(settings_menu, '&Developer settings…', self.developer_settings, tip='Your license (developer, organization, copyright), the primary email and one login email for each AI.')
        project = self.menuBar().addMenu('&Project')
        project.setToolTipsVisible(True)
        self.new_project_action = self.add_action(project, '&New…', self.new_project, tip='Creates a new, separate project. The open project stays as it is.')              # Z 2.19.19: first in the menu, above Settings
        self.open_recent_action = self.add_action(project, 'Open &recent…', self.open_recent, tip='The recent projects, to open one in a window of its own, or browse for one that is not on the list.')      # Z 2.20.7 (Luis): the start panel, without the workbench choice
        project.addSeparator()
        self.clone_action = self.add_action(project, '&Clone project…', self.clone_project, tip='Makes a copy of this project, with a name of its own, beside it, and opens it in its own window.')      # Z 2.19.126.60
        self.rename_action = self.add_action(project, '&Rename project…', self.rename_project, tip='Changes the name of this project (and, when you tick it, the names of its files).')
        project.addSeparator()                                    # Z 2.20.7 (Luis): a line after Clone and Rename
        self.open_action = self.add_action(project, '&Open project…', self.choose_project, QKeySequence.Open)
        self.undo_action = self.add_action(project, '&Revert project…', self.revert_project, QKeySequence.Undo)
        project.removeAction(self.undo_action)
        for unused in (self.open_action,):      # no longer in the menu (Luis, Z 2.15.1): dropping a folder opens a project; Revert was dangerous and unused.
            project.removeAction(unused)                          # The actions and their code stay; with no menu they have no shortcut either.
        self.settings_action = self.add_action(project, 'Project &settings…', self.project_settings, tip='Project name, theme, run settings, icons (program icon and file icon) and assets.')       # Z 2.19.126.14: was Zygote settings, under New
        self.icons_action = self.add_action(project, '&Icons…', self.icons_panel, tip="The project's icon library (icons, drawings, pictures): drag an icon onto the program icon line in Project settings, drop files in to add them.")       # Z 2.20.25 (Luis)
        project.addSeparator()                                    # Z 2.19.49: New and the project settings at the top, a line under them
        self.update_core_action = self.add_action(project, "&Update project's core", self.update_core, tip="Updates the project's Zygote core modules.")       # Z 2.19.126.14: no longer in the menu (the Zygote configuration panel is its panel); the action and its code stay
        project.removeAction(self.update_core_action)
        self.make_zip_action = self.add_action(project, 'Make project &ZIP', self.make_zip, tip='Make a ZIP of the open project in its zip folder (asks what to include). A new ZIP is made every time, stamped with the date and time.')       # Z 2.19.79: was a button on the bar
        self.rebuild_action = self.add_action(project, 'Re&make launchers…', self.rebuild_project)         # part of the update group, for now
        project.removeAction(self.rebuild_action)                  # Z 2.19.18: no longer in the menu; Update project's core and opening a project remake the shortcuts
        project.addSeparator()
        self.tests_action = self.add_action(project, 'Run project &unit tests…', self.show_tests, tip="Runs the open project's own tests and shows the result (in Zygote: Zygote's tests).")       # Z 2.19.126.74: was Run test suite… in the Tools menu; it runs the OPEN project's tests, so it belongs under Project, above Project history
        self.history_action = self.add_action(project, 'Project h&istory', self.show_history, tip='Shows what happened in this project, and lets you put it back to how it was before an earlier ZIP drop (Revert…).')       # Z 2.19.50: the Revert… button is in this window; Run test suite moved to Tools
        self.revert_action = QAction('&Revert project…', self)                                      # not in a menu: the history window's Revert… button runs it (the action stays for the code)
        self.revert_action.triggered.connect(lambda: self.guarded(self.revert_project))
        git_menu = self.menuBar().addMenu('&Git')                  # Z 2.19.19: between Project and Debug
        git_menu.setToolTipsVisible(True)                           # a greyed item says why
        self.commit_action = self.add_action(git_menu, '&Commit', self.commit)
        self.push_action = self.add_action(git_menu, '&Push', self.git_push)                       # Z 2.19.45: command line git, whatever program Commit uses
        self.pull_action = self.add_action(git_menu, 'P&ull', self.git_pull)                       # Z 2.19.126.80: command line git, like Push
        self.resolve_action = self.add_action(git_menu, 'R&esolve conflicts…', self.git_resolve)     # Z 2.19.126.91 (Luis): opens TortoiseGit's Resolve window (resolve using HEAD / theirs, all files at once)
        git_menu.addSeparator()
        self.create_repo_action = self.add_action(git_menu, 'Create &repo', self.create_repo)       # greyed when the project has a .git folder
        self.install_git_action = self.add_action(git_menu, 'Install temp/git.zip?', self.install_git_zip)       # Z 2.20.25.29 (Luis): grey unless a git.zip waits in temp; pressing it asks, installs, then asks Delete or Keep
        git_menu.addSeparator()
        self.branch_action = self.add_action(git_menu, 'New &branch…', self.new_branch)
        self.switch_action = self.add_action(git_menu, '&Switch branch…', self.switch_branch)       # Z 2.20.25.10 (Luis): TortoiseGit's Create Branch does not switch
        self.git_undo_action = self.add_action(git_menu, 'Undo &last Git step…', self.undo_git_step)
        git_menu.addSeparator()
        self.git_settings_action = self.add_action(git_menu, 'Git &settings…', self.git_settings)
        self.debug_menu = self.menuBar().addMenu('&Debug')
        self.debug_menu.setToolTipsVisible(True)           # always there (grayed out when it does not apply); "Debug mode" below is the one switch
        control = self.debugger
        self.external_console_action = self.add_action(self.debug_menu, 'External console output', self.choose_external_console, checkable=True,
                                                       tip='On: a run opens in a console window of its own. Off: a run shows in the Console tab.')   # Z 2.19.49: was a check box in Project settings (same saved state, this computer)
        self.debug_menu.addSeparator()
        self.debug_mode_action = self.add_action(self.debug_menu, 'Debug &mode', self.choose_debug_mode, checkable=True,
                                                  tip='Turns on the debug toolbar and the stepping items of this menu.')    # the same state as Project settings > Run uses
        self.debug_menu.addSeparator()
        self.debug_actions = [                                       # only while Debug mode is on; "Under construction" shows when one is pressed
            self.add_action(self.debug_menu, 'Step &over', functools.partial(self.run_marked, 'debug', control.press, 'step_over'), QKeySequence('F10'), tip='Runs the current line and stops on the next one.'),
            self.add_action(self.debug_menu, 'Step &into', functools.partial(self.run_marked, 'debug', control.press, 'step_into'), QKeySequence('F11'), tip='Steps into the function called on the current line.'),
            self.add_action(self.debug_menu, '&Continue', functools.partial(self.run_marked, 'debug', control.press, 'continue'), QKeySequence('F5'), tip='Runs on to the next breakpoint.'),
            self.add_action(self.debug_menu, '&Stop debug', functools.partial(self.run_marked, 'debug', control.stop), QKeySequence('Shift+F5'), tip='Ends the debug run.'),
            self.add_action(self.debug_menu, 'Clear &breakpoints', functools.partial(self.run_marked, 'debug', control.clear_all), tip='Removes every breakpoint.'),
            self.add_action(self.debug_menu, 'Breakpoints &list', functools.partial(self.run_marked, 'debug', control.list_breakpoints), tip='Lists the breakpoints that are set.')]
        self.debug_menu.addSeparator()
        self.always_actions = [                                      # with any project, debug mode or not (Show code window left the menu in 2.19.49: the Code button does it)
            self.add_action(self.debug_menu, '&Language bundle…', control.language_bundle,
                            tip='This allows inspecting and changing the language support.')]
        self.tools_menu = self.menuBar().addMenu('Co&mmands')          # Z 2.19.19 (was the Settings menu): Settings…, a line, then the command line tools
        self.tools_menu.setToolTipsVisible(True)
        self.tools_callouts = MenuCallouts(self.tools_menu)          # Z 2.19.126.93 (Luis): one callout bubble for every command item
        self.tools_action = self.add_action(self.tools_menu, 'Command &settings…', self.tools_settings, tip='This will let you set and adjust your tools: commands, command tokens and which program opens which file.')
        self.tools_menu.addSeparator()
        self.tools_section = ToolsLabel(self.tools_menu, 'Project commands', 'Items below come from the commands folder.')      # Z 2.19.51: a small grey label that does nothing (no thick bar)
        self.tools_menu.addAction(self.tools_section)
        self.tools_menu.aboutToShow.connect(self.rebuild_tools_menu)
        self.tool_actions = []
        self.rebuild_tools_menu()
        self.ai_action = QAction('LLM settings…', self)                # these two are buttons in Project settings > Chatbot settings now (no longer menu items)
        self.ai_action.triggered.connect(lambda: self.guarded(self.show_ai))
        self.layout_ai_action = QAction('LLM models (panel layout)…', self)
        self.layout_ai_action.triggered.connect(lambda: self.guarded(self.show_layout_ai))
        self.zygote_menu = QMenu('Zygote', self)                      # only while Zygote itself is open (see show_zygote_menu); at the far left, before File, in the header's yellow
        self.allow_adding_action = self.add_action(self.zygote_menu, 'Allow &adding files to Zygote', self.toggle_allow_adding)
        self.allow_adding_action.setCheckable(True)
        self.allow_adding_action.setToolTip('Off: a folder dropped on Zygote opens (or starts) its own project window and nothing is copied into Zygote')
        self.auto_install_action = self.add_action(self.zygote_menu, core.chatbot_texts()['auto_install_label'], self.toggle_auto_install)      # Z 2.19.125: Auto install left the chat bar: it is Zygote's own (the core), so it lives in Zygote's own menu
        self.auto_install_action.setCheckable(True)
        self.auto_install_action.setToolTip('On: a new Zygote ZIP from your chatbot is installed as soon as it is downloaded. Off: it waits for Pull ZIP.')
        self.always_workbench_action = self.add_action(self.zygote_menu, 'Always open workbench', self.toggle_always_workbench)      # Z 2.20.6 (Luis): the tick of the start panel; unticked, the start question comes back
        self.always_workbench_action.setCheckable(True)
        self.always_workbench_action.setToolTip('On: a start with no project opens Zygote in the workbench without asking. Off: the start panel asks.')
        self.zygote_button = QToolButton()                             # a menu bar cannot color one title: this button in its left corner is the Zygote menu
        self.zygote_button.setObjectName('zygotemenu')
        self.zygote_button.setText('Zygote')
        self.zygote_button.setMenu(self.zygote_menu)
        self.zygote_button.setPopupMode(QToolButton.InstantPopup)
        self.zygote_button.setAutoRaise(True)
        self.zygote_button.setVisible(False)
        self.menuBar().setCornerWidget(self.zygote_button, Qt.TopLeftCorner)
        help_menu = self.menuBar().addMenu('&Help')
        self.zygote_help_action = self.add_action(help_menu, 'Zygote &help', self.show_zygote_help)
        self.project_help_action = self.add_action(help_menu, '&Project help', self.show_project_help)
        help_menu.addSeparator()
        self.about_action = self.add_action(help_menu, '&About Zygote…', self.show_about)

    def apply_look(self, light, outer):
        """Show the theme and the outer color now (the live preview of Preferences, and the final choice)."""
        Theme.outer = Theme.check_outer(outer) if outer else None
        Theme.apply(QApplication.instance(), 'light' if light else 'dark')
        if getattr(self, 'settings_dialog', None) is not None:
            self.settings_dialog.follow_theme(light)                 # Z 2.19.89: the Theme box of Project settings shows the same theme

    def apply_texts(self, colors):
        """Show the three text colors now (menu and title text, title text, dialog text): the live preview of Preferences, and the final choice."""
        Theme.texts = core.check_text_colors(colors)
        Theme.apply(QApplication.instance(), Theme.mode)

    def theme_toggled(self, light):
        """The Theme box of Project settings: the theme is shown and saved in the project at once (the same as OK in Preferences)."""
        project = self.need_project()
        self.apply_look(light, Theme.outer)
        core.save_look(project, light, Theme.outer)
        self.say(f'Project preferences: {Theme.mode} theme (saved in this project)')

    def ask_preferences(self):
        """Show Preferences (one panel, changes shown live). Returns (light, outer color or None) when OK, None when cancelled (the look is
        put back). Tests replace this."""
        dialog = PreferencesDialog(Theme.mode == 'light', Theme.outer, Theme.colors()['window'], self, self.apply_look, texts=Theme.texts, defaults=Theme.text_defaults(), preview_texts=self.apply_texts)
        return dialog.values() if dialog.exec() == QDialog.Accepted else None

    def preferences(self):
        """Project > Settings… > Theme and outer color…: theme and outer color of THIS project; saved in the project, applied whenever it is opened."""
        project = self.need_project()
        answer = self.ask_preferences()
        if answer is None:
            self.apply_project_look()                            # cancelled: the saved look comes back
            return
        light, outer = answer
        self.apply_look(light, outer)
        core.save_look(project, light, Theme.outer)
        core.save_text_colors(project, Theme.texts)                  # the text colors were shown live while the panel was open: what is shown is what is kept
        self.say(f'Project preferences: {Theme.mode} theme; outer color {Theme.outer or "of the theme"}; menu and title text {Theme.texts["menu_text"] or "of the theme"}; title text {Theme.texts["title_text"] or "of the theme"}; dialog text {Theme.texts["dialog_text"] or "of the theme"} (saved in this project)')

    def apply_project_look(self):
        """Show the look saved in the open project (dark and the theme's own color when it has none)."""
        light, outer = core.look(self.project)
        self.apply_texts(core.text_colors(self.project))
        try:
            self.apply_look(light, outer)
        except ValueError as error:
            self.apply_look(light, None)
            raise core.ZygoteError(f'The outer color saved in this project is wrong ({error}). Open Project > Settings… > Theme and outer color… and choose it again.') from error

    def reload_views(self):
        """File > Reload: read the folders, the icons and the version again (something outside Zygote may have changed them)."""
        shown = self.shown_folder()
        QPixmapCache.clear()                                     # Qt keeps drawn icons (with their TortoiseGit marks) between reloads
        FolderTint.cache.clear()
        self.release_folder()
        self.build_models()
        if self.project is not None:
            self.attach(self.project)
            if shown and Path(shown).is_dir():
                self.browse(shown)
        if self.project is not None:
            core.notify_shell(self.project)                      # Windows asks the icon overlays again
        self.refresh()
        self.say('Reloaded: the views read the disk again')

    def reload_menu(self):
        """File > Reload (F5): the views read the disk again. When Zygote's own files on disk are another version than the program running, say so and offer Restart."""
        self.reload_views()
        if core.restart_pending():
            self.offer_restart(f'The disk has {core.tool_version()}, this window runs {core.RUNNING_VERSION}')

    def ask_restart_now(self):
        """File > Restart Zygote: True when the person confirms. Tests replace this."""
        box = QMessageBox(QMessageBox.Question, 'Restart Zygote', 'Close Zygote and start it again on this project?\n\nThe whole program is loaded again from the files on disk.',
                          QMessageBox.Yes | QMessageBox.No, self)
        box.setDefaultButton(QMessageBox.No)
        return box.exec() == QMessageBox.Yes

    def restart_from_note(self):
        """The Restart now button of the header note: pressing it is the person's yes (nothing is asked again)."""
        self.need_project()
        self.restart(updated=True)

    def restart_menu(self):
        self.need_project()                                      # the new Zygote opens the same project
        if self.ask_restart_now():
            self.restart()

    def show_about(self):
        AboutDialog(self, self.project).exec()

    def add_button(self, bar, text, tip, action, icon=None, box=None, widget=None):
        """A real button on the toolbar whose press runs `action` through guarded(); an optional check box sits under it."""
        widget = widget or QPushButton()
        widget.setText(text)
        if icon:
            widget.setIcon(icon)
        widget.setToolTip(tip)
        widget.clicked.connect(lambda: self.guarded(action))
        cell = QWidget()
        column = QVBoxLayout(cell)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        column.addWidget(widget)
        if box is not None:
            column.addWidget(box)
        column.addStretch(1)
        self.toolbar_cells[widget] = bar.addWidget(cell)
        return widget

    def tool_button(self, picture, tip):
        """A small picture button of the bottom panel's bar (the stop sign, the clear can). It has its own picture for the off state
        (<name>_off.png): Qt would otherwise grey the picture itself, mixing in the project's window color, and the buttons would change
        color from project to project. They belong to Zygote, so both states are Zygote's own files."""
        icon = QIcon(str(core.ui_picture(picture)))
        icon.addPixmap(QPixmap(str(core.ui_picture(picture.replace('.png', '_off.png')))), QIcon.Disabled)
        button = QPushButton()
        button.setIcon(icon)
        button.setIconSize(QSize(18, 18))
        button.setFixedWidth(30)
        button.setToolTip(tip)
        return button

    def debugger_buttons(self):
        """(key, picture file, tooltip, action) of the debug toolbar buttons, in order: icons only, the tooltip says what each does and its key."""
        control = self.debugger
        return [('over', 'debug_step_over.png', 'Step over: run the next line, not going into calls (F10). Lit only while the debugger is stopped.', functools.partial(self.run_marked, 'debug', control.press, 'step_over')),
                ('into', 'debug_step_into.png', 'Step into: run the next line, going into calls (F11). Lit only while the debugger is stopped.', functools.partial(self.run_marked, 'debug', control.press, 'step_into')),
                ('restart', 'debug_restart.png', 'Restart the debugger from the top: asks first, ends the run that goes and starts the debug run again, stopped at its first line. Lit while a debug run exists.', functools.partial(self.run_marked, 'debug', control.restart)),
                ('stop', 'debug_stop.png', 'Stop debugging: end the program that runs in the Console, like the Stop button there (Shift+F5). Lit only while something runs.', functools.partial(self.run_marked, 'debug', control.stop)),
                ('clear', 'debug_clear.png', 'Clear all breakpoints of the project (the red X). Lit only when there is at least one.', functools.partial(self.run_marked, 'debug', control.clear_all))]

    def set_debug_states(self, running, stopped, breakpoints):
        """The debug buttons are lit only when they can do something: Run (green) when nothing runs or the debugger is stopped (then it is Continue), the
        steps only while stopped, Restart while a debug run exists, Stop while something runs, the red X when a breakpoint exists."""
        debug = core.current_mode(self.project) == 'debug' if self.project is not None else False
        self.run_button.setEnabled(not debug or not running or stopped)
        self.debug_buttons['over'].setEnabled(stopped)
        self.debug_buttons['into'].setEnabled(stopped)
        self.debug_buttons['restart'].setEnabled(running or stopped)
        self.debug_buttons['stop'].setEnabled(running)
        self.debug_buttons['clear'].setEnabled(breakpoints > 0)

    def show_debug_tools(self, debug):
        """Debug mode (one saved state, per project) decides what is active. The toolbar's debug buttons exist only in debug mode. The Debug menu is always
        there: its stepping entries are grayed out outside debug mode; the Code button and Language bundle work whenever a project is open.
        F5 is Continue in debug mode, so File > Reload gives it up then."""
        for widget in self.debug_buttons.values():
            self.toolbar_cells[widget].setVisible(debug)
        has_project = self.project is not None
        self.debug_mode_action.setEnabled(has_project)
        self.external_console_action.setEnabled(has_project)
        self.external_console_action.blockSignals(True)
        self.external_console_action.setChecked(has_project and core.external_console(self.project))
        self.external_console_action.blockSignals(False)
        self.debug_mode_action.blockSignals(True)
        self.debug_mode_action.setChecked(debug)
        self.debug_mode_action.blockSignals(False)
        for entry in self.debug_actions:
            entry.setEnabled(debug)
        for entry in self.always_actions:
            entry.setEnabled(has_project)
        self.code_button.setEnabled(has_project)
        self.bottom_tabs.setTabText(self.bottom_tabs.indexOf(self.console_page), 'Debug console' if debug else 'Console')
        self.reload_action.setShortcut(QKeySequence() if debug else QKeySequence('F5'))
        self.debugger.sync()

    def choose_external_console(self):
        """The Debug > External console output check box: the same saved state the check box of Project settings had (this computer's record)."""
        project = self.need_project()
        core.set_external_console(project, self.external_console_action.isChecked())
        self.say(f'External console output is {"ON" if self.external_console_action.isChecked() else "off"}.')

    def choose_debug_mode(self):
        """The Debug > Debug mode check box: the same saved state as the Debug / Runtime buttons of Project settings."""
        self.set_debug_mode(self.debug_mode_action.isChecked())

    def set_debug_mode(self, debug):
        project = self.need_project()
        core.set_run_mode(project, 'debug' if debug else 'runtime')
        if getattr(self, 'settings_dialog', None) is not None:
            self.settings_dialog.follow_mode('debug' if debug else 'runtime')
        self.refresh()
        self.say(f'Debug mode is {"ON" if debug else "off"}.')
        if debug:
            self.under_construction('debug')

    def build_toolbar(self):
        bar = QToolBar('Main')
        bar.setMovable(False)
        self.addToolBar(bar)
        self.toolbar_cells = {}                                  # button -> the toolbar entry that holds it (to show or hide it)
        edge = QWidget()                                         # Z 2.19.95: the header's one side margin, at the left: the Run button's left edge is as far from the window edge as the date's right edge
        edge.setFixedWidth(HeaderPlace.EDGE)
        edge.setFixedWidth(max(0, HeaderPlace.EDGE - bar.layout().contentsMargins().left() - bar.layout().spacing()))      # (the toolbar's own margin and spacing count)
        bar.addWidget(edge)
        self.run_button = self.add_button(bar, 'Run', 'Run it in the console: everything the program prints appears in the Console tab (Debug mode: the debugger runs to the next breakpoint)', self.run_project, green_triangle())
        self.debug_buttons = {}                                  # to the right of Run: only while the project is in debug mode
        for key, picture, tip, action in self.debugger_buttons():
            button = self.add_button(bar, '', tip, action, QIcon(str(core.ui_picture(picture))))
            button.setIconSize(QSize(22, 22))
            button.setFixedWidth(38)
            self.debug_buttons[key] = button
        self.debug_gap = QLabel('»')                              # a gap and a mark between the debug buttons and Commit / Make ZIP (debug mode only)
        gap_font = self.debug_gap.font()
        gap_font.setPointSize(16)
        gap_font.setBold(True)
        self.debug_gap.setFont(gap_font)
        self.debug_gap.setAlignment(Qt.AlignCenter)
        self.debug_gap.setFixedHeight(self.run_button.sizeHint().height())          # level with the buttons, not with the check box row under them
        self.debug_gap.setContentsMargins(14, 0, 14, 0)
        self.debug_gap.setToolTip('Left of this: the debug buttons. Right of it: Commit and Make ZIP.')
        gap_cell = QWidget()
        gap_column = QVBoxLayout(gap_cell)
        gap_column.setContentsMargins(0, 0, 0, 0)
        gap_column.addWidget(self.debug_gap)
        gap_column.addStretch(1)
        self.toolbar_cells[self.debug_gap] = bar.addWidget(gap_cell)
        self.commit_button = self.add_button(bar, 'Commit', 'Commit the open project with the program chosen in Settings > Git settings… (TortoiseGit: app_tree\\bat\\COMMIT.bat)', self.commit)
        self.deploy_button = self.add_button(bar, 'Deploy', 'Make a package of the open project that runs on another computer: a folder with start files (Windows, Linux, Mac), or one exe', self.deploy)
        self.mcp_gap = QLabel('')                                    # Z 2.19.126.61: the same gap as before, then the MCP button (it took the mic button's place)
        self.mcp_gap.setFixedWidth(self.debug_gap.sizeHint().width())
        self.toolbar_cells[self.mcp_gap] = bar.addWidget(self.mcp_gap)
        self.mcp_button = self.add_button(bar, '', MCP_TIP, self.mcp_clicked, widget=McpButton())          # two states: out = nothing can call Zygote; in (green) = the bridge answers on this computer only
        self.mcp_hint = LitHint(self.mcp_button)                     # Z 2.19.126.69: the yellow callout over the green MCP button (who started the bridge); empty = out, nothing shows
        self.mcp_seen = False                                        # Z 2.19.126.68: another Zygote's bridge answers on this computer's port (checked when this window is entered)
        self.mcp = None                                              # the bridge and its server exist only while the MCP button is in: {'bridge', 'server'}
        self.mcp_attached = None                                     # Z 2.19.126.72: this window's attachment to another window's bridge (route by name); it lives while that bridge answers
        self.name_label = label(22, bold=True, bright=True)      # the project name: bigger, in the middle of the bar
        self.name_label.setAlignment(Qt.AlignCenter)
        self.version_label = label(20, bold=True)                # the version: twice the old size (easy to read on a large screen), centered under the name
        self.version_label.setAlignment(Qt.AlignCenter)
        self.version_label.setObjectName('headertext')
        title = QWidget()                                        # the name over the version, in the middle of the bar
        column = QVBoxLayout(title)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.name_label)
        column.addWidget(self.version_label)
        self.core_label = label(10, dim=True)                    # Z 2.19.112: under the last change: the Zygote core this project runs (Core Z_2.19.111) and, only while it is behind, the yellow Update to button
        self.core_label.setAlignment(Qt.AlignCenter)
        core_row = QWidget()
        core_layout = QHBoxLayout(core_row)
        core_layout.setContentsMargins(0, 0, 0, 0)
        core_layout.addStretch(1)
        core_layout.addWidget(self.core_label)
        core_layout.addStretch(1)
        # Z 2.20.17 (Luis's mock-up): the core mark leaves the title block: HeaderPlace puts it on the level of the menus
        self.icon_label = PictureButton()                       # the program icon, large, at the far right of the bar: pressing it is Run
        self.icon_label.clicked.connect(lambda: self.guarded(self.run_as_product))      # (a press: the saved arguments)
        self.icon_label.setFixedSize(self.HEADER_ICON + 12, self.HEADER_ICON)
        self.icon_label.setAlignment(Qt.AlignCenter)            # the picture in the middle of the dotted drop target
        self.icon_label.accept_files(12)                        # files dropped on it run the program as product with them as the arguments (dotted line round the picture)
        self.icon_label.filesDropped.connect(lambda paths: self.guarded(functools.partial(self.run_as_product_with, paths)))
        self.message_strip = MessageStrip()                     # "Running main.py": under the buttons, left of the title block (placed by HeaderPlace)
        self.run_test_label = PictureButton()                    # Z 2.20.25.13 (Luis): the caption is part of the target: it sits on the top row (the menus' level) above the icon, and clicking or dropping on it does what the icon does
        self.run_test_label.setText(core.ui_texts()['run_test_label'])
        self.run_test_label.setObjectName('headertext')
        self.run_test_label.setFont(self.path_label.font())
        self.run_test_label.setAlignment(Qt.AlignCenter)
        self.run_test_label.clicked.connect(lambda: self.guarded(self.run_as_product))
        self.run_test_label.accept_files()
        self.run_test_label.filesDropped.connect(lambda paths: self.guarded(functools.partial(self.run_as_product_with, paths)))
        self.header_place = HeaderPlace(bar, title, self.icon_label, self.message_strip, self.run_test_label, self.path_label, core_row, self.menuBar())      # title block, icon, location row and the core mark: placed by it, never hidden by the toolbar (Z 2.20.17: the date is gone, the last change says it)
        self.header_place.report = lambda sentence: self.say(sentence)
        self.header_place.match = (self.mcp_button, self.deploy_button)           # Z 2.20.25.13 (Luis): the MCP button is as high as Deploy (Run and Commit)

    # ---- state -----------------------------------------------------------------------------------------------
    ERROR_WORDS = re.compile(r'\b(error|errors|failed|failure|could not|cannot|can not|refused|not found)\b', re.IGNORECASE)

    WARNING_WORDS = re.compile(r'\b(warning|warnings|not changed|kept|skipped|cancelled|canceled|stale)\b', re.IGNORECASE)

    def say(self, text):
        """One line in the Log. A line that tells of an error is red, one that warns is yellow (one color each in the theme), the rest keeps the ordinary text color."""
        self.last_logged = text
        line = f'{datetime.datetime.now():%H:%M:%S}  {text}'
        if self.ERROR_WORDS.search(text):
            self.log.appendHtml(f'<span style="color:{Theme.colors()["error"]};">{html.escape(line)}</span>')
        elif self.WARNING_WORDS.search(text):
            self.log.appendHtml(f'<span style="color:{Theme.colors()["warning"]};">{html.escape(line)}</span>')
        else:
            self.log.appendPlainText(line)
        self.keep_line(line)

    def keep_line(self, line):
        """The line goes into the Zygote log file too (Z 2.19.90); a disk that refuses is told once, in red."""
        refused = self.zygote_log.keep(line)
        if refused:
            self.log.appendHtml(f'<span style="color:{Theme.colors()["error"]};">{html.escape(refused)}</span>')

    def say_protected(self, text, names):
        """A log line whose list of protected folders is drawn in the same blue as those folders in the views."""
        self.log.appendHtml(f'{datetime.datetime.now():%H:%M:%S}  {html.escape(text)} '
                            f'<span style="color:{Theme.SACRED_TEXT};">{html.escape(", ".join(names))}</span>')
        self.keep_line(f'{datetime.datetime.now():%H:%M:%S}  {text} {", ".join(names)}')

    def say_rebuild(self, text):
        """A log line of the Rebuild output: teal, so it stands apart from the other messages in the Zygote log tab."""
        self.log.appendHtml(f'<span style="color:{Theme.colors()["rebuild"]};">{datetime.datetime.now():%H:%M:%S}  {html.escape(text)}</span>')
        self.keep_line(f'{datetime.datetime.now():%H:%M:%S}  {text}')

    def window_in_use(self):
        """Z 2.19.125: the window the person works in now (a helper's own window, a dialog) or this one: an error box belongs in front of THAT one, never behind it."""
        return QApplication.activeWindow() or self

    ERROR_WINDOW_LIMIT = 2                                        # Z 2.20.25.31 (Luis: an error window that came back again and again, a loop nobody could close): the SAME text is a window this many times per run, then only the Log says it

    def show_error(self, text):
        """The error window. The same text never opens more than ERROR_WINDOW_LIMIT windows in one run: further copies are one Log line each (loud, never a window loop that locks the program)."""
        counts = self.__dict__.setdefault('error_counts', {})
        counts[text] = counts.get(text, 0) + 1
        if counts[text] > self.ERROR_WINDOW_LIMIT:
            self.say(f'ERROR (the same error again, no window, {counts[text]} times): {text}')
            return
        QMessageBox.critical(self.window_in_use(), crashlog.error_title(), text)

    def guarded(self, action):
        """Run a button's action; any failure is shown in full and logged, never swallowed. Z 2.20.10: a module Zygote needs that is not installed is answered by the "Install it?" dialog, not a bare error."""
        try:
            action()
        except Exception as error:                                  # the message is the whole point
            self.say(f'ERROR: {error}')
            if not self.offer_missing_module(error):
                self.show_error(str(error))

    def offer_missing_module(self, error):
        """Z 2.20.10: True when `error` is a missing module of Zygote's own environment and the "Install it?" dialog answered it. Anything else is False (the caller shows the error as before)."""
        if not (isinstance(error, ImportError) or hasattr(error, 'module')):
            return False
        try:
            chosen = own_env.missing_for(error, own_env.rows())
        except core.ZygoteError:
            return False                                            # Zygote's own list cannot be read: the original error is shown as it was (the bootstrap already said so at the start)
        if not chosen:
            return False
        self.offer_install(chosen)
        return True

    def offer_install(self, chosen):
        """The "Install it?" dialog for these rows; the log says what the person decided. True when they were installed."""
        dialog = MissingModuleDialog(chosen, self.window_in_use())
        done = dialog.exec() == QDialog.Accepted
        self.say(('Installed in Zygote\'s environment: ' if done else 'Not installed (Zygote\'s environment still lacks): ') + ', '.join(one['name'] for one in chosen))
        return done

    def check_own_modules(self):
        """Z 2.20.10 (Luis): every start reads what Zygote's requirements list against what its Python has (no process). A missing module is said in the Log AND offered in the dialog."""
        line, below = own_env.python_status()                         # Z 2.20.13 (Luis): the Python Zygote runs on is named in the Log at every start; below the minimum it is said plainly (Log and toast), nothing is blocked
        self.say(line)
        if below:
            self.show_toast(line, seconds=15)
        chosen = own_env.lacking(own_env.rows())
        if chosen:
            self.say(own_env.words()['log_lack'].format(names=', '.join(one['name'] for one in chosen), version=own_env.python_text()))
            self.offer_install(chosen)

    def show_program_icon(self):
        """The project's program icon (Zygote's own when it has none) in the title bar, the taskbar and, large, at the right of the header.
        When the saved icon file is gone, Zygote's own icon is shown and the error is raised (shown, never replaced silently)."""
        zygote = QIcon(str(ICON_FILE))
        self.icon_label.setToolTip(core.ui_texts()['run_test_tip'])
        self.run_test_label.setToolTip(core.ui_texts()['run_test_tip'])                # Z 2.20.25.13: the balloon on plain mouse hover over the whole target
        if self.project is None:
            self.icon_label.clear()
            self.setWindowIcon(zygote)
            return
        try:
            icon = QIcon(str(core.program_icon_file(self.project)))
        except core.ZygoteError:
            self.icon_label.setPixmap(zygote.pixmap(self.HEADER_ICON, self.HEADER_ICON))
            self.setWindowIcon(zygote)
            raise
        self.icon_label.setPixmap(icon.pixmap(self.HEADER_ICON, self.HEADER_ICON))
        try:
            ringed = core.ringed_icon_image(self.project)             # Z 2.19.95: the title bar and the taskbar show the ringed project icon, not the plain product icon
        except core.ZygoteError as error:
            self.say(f'ERROR: the ringed window icon could not be made ({error}). The plain program icon is shown.')       # said loudly in the Log; the project still opens
            ringed = None
        self.setWindowIcon(icon if ringed is None else QIcon(QPixmap.fromImage(ringed)))

    def need_project(self):
        if self.project is None:
            raise core.ZygoteError('No project is open. Drop a project folder on this window, or use Project > Open project….')
        return self.project

    def refresh(self):
        today = core.now()
        self.today_label.setText(f'{today:%a %Y-%m-%d}')
        self.update_git_actions()
        if self.project is None:
            self.name_label.setText('')
            self.version_label.setText('no project')
            self.since_label.setText('')
            self.path_label.show_place('none open')
            self.setWindowTitle(core.running_title())
            self.run_button.setText('Run')
            self.show_debug_tools(False)
            return
        version, since = core.track_version(self.project)
        name = core.project_name(self.project)
        self.name_label.setText(name)
        restart_for = core.restart_needed_for(self.project)                                          # Z 2.20.3 (Luis): newer files on disk than the code that runs: the header says what the restart brings
        self.version_label.setText(f'RESTART NEEDED FOR {restart_for}' if restart_for else f'{version or "?"}{core.HEAD_FLAG if core.version_in_conflict(self.project) else ""}')      # Z 2.19.126.91: a merge conflict in the version file shows the HEAD version and << HEAD
        last = f'last change {datetime.datetime.fromisoformat(since):%Y-%m-%d %H:%M}' if since else 'last change ?'
        self.since_label.setText(last)
        inside = self.location_folder is not None and core.project_relative(self.project, self.location_folder) is not None
        self.show_location(self.location_folder if inside else self.project)       # Z 2.19.126.43: where the folder view is (the project's top folder until it shows another), not the project's absolute path
        debug = core.run_mode(self.project) == 'debug'
        self.run_button.setText('Run debug' if debug else 'Run')       # the Debug / Runtime buttons of Project settings
        self.show_debug_tools(debug)
        self.setWindowTitle(core.header_title(name, last))                # Z 2.20.25.13 (Luis): the project's name, a dash, the last change
        self.refresh_core_header()

    def refresh_core_header(self):
        """Z 2.19.112: the Core label shows the core this project runs. Z 2.20.19 (Luis: "redundant, throw it out"): the yellow Update to button is gone from the header; the core update comes through the Chatbot Main, and Project > Update project's core stays."""
        if self.project is None:
            self.core_label.setText('')
            return
        have = core.core_number(self.project)
        running = core.RUNNING_VERSION
        behind = self.project != core.ZYGOTE_ROOT and have != running
        texts = core.ui_texts()
        if behind:                                               # Z 2.19.120: the window runs the installed Zygote, the copy is only a record: both are said, and the next restart refreshes the copy
            self.core_label.setText(texts['core_copy_label'].format(running=running, copy=have or 'none'))
            self.core_label.setToolTip(texts['core_copy_tip'].format(running=running, copy=have or 'none'))
        else:
            self.core_label.setText(texts['core_label'].format(version=have or '?'))
            self.core_label.setToolTip('')
        if core.restart_pending():                               # Z 2.19.124.3: the moment this window sees the disk hold another Zygote than it runs (a pull landed in another window), it says so
            self.show_restart_required()

    # ---- opening a project -----------------------------------------------------------------------------------
    def attach(self, folder):
        """Point the views at the project (the tree is now centered on it)."""
        folder = core.clean_path(folder)
        if not folder.is_dir():
            raise core.ZygoteError(f'Not a folder: {folder}. If the project was moved, a shortcut made before still points at the old place: '
                                   'open the project from where it is now and press OK in Settings > Project settings… to make its shortcut again.')
        self.leave_shells()                                      # shells of the project being left end (after asking), their tabs go
        self.save_all()                                          # the project being left keeps its bars, window place, colors and shell tabs
        self.clear_shell_pages()
        self.project = folder
        self.zygote_log.project = folder                         # Z 2.19.126.34: the log picker keeps its last choice in this project
        places = ChatPlaces(folder)                              # Z 2.19.126.47: the chat tree: old places moved to chatbot_<code>, every missing folder made (the Log says what)
        made, moved_places = places.ensure()
        for old, new in moved_places:
            self.say(f'Moved {old.relative_to(folder).as_posix()} to {new.relative_to(folder).as_posix()}.')
        if made:
            self.say(f'Made {len(made)} folder(s) of the chat tree: ' + ', '.join(one.relative_to(folder).as_posix() for one in made[:6]) + (' and more.' if len(made) > 6 else '.'))
        for moved in core.last_sent(folder).migrate_old(folder):  # Z 2.19.126.34: SENT.zip (the old name) becomes LAST_SENT.zip, once, in every chat folder that holds one
            self.say(core.chatbot_texts()['last_sent_moved'].format(old=f'{moved.parent.name}\\SENT.zip'))
        self.project_log.show_project(folder)
        self.waiting = {'folder view', 'project tree'}           # the splash waits for these two and for nothing else
        self.ready_sent = False
        self.say('Loading the working space…')
        self.computer_model.project_root = self.tree_model.project_root = self.icon_model.project_root = folder
        self.tree_model.held = self.icon_model.held = tuple(core.held_list(folder))      # the locks of this computer (the first drawing already shows them)
        self.icon_model.bin_pictures = (bin_icon(False), bin_icon(True))
        self.refresh_bin()
        self.icon_model.with_bin = True                          # the recycle bin is the first item of every folder of the project
        self.show_project_tree(folder)
        self.icon_model.setRootPath(str(folder))
        self.show_in_views(self.icon_model.index(str(folder)))
        self.show_title(folder)
        self.apply_project_look()                                 # the look belongs to the project
        missing = core.run_settings_missing(folder)
        if missing:
            self.say(missing)                                     # a project rebuilt from a copy that lost its run settings says so, instead of letting the program print its own help
        self.apply_zoom()                                         # so does the size of the text and icons in each panel
        self.show_zygote_menu()
        self.show_program_icon()                                  # so does the program icon
        filled = languages.fill_when_empty(folder)                # Z 2.19.126.97 (Luis): no language chosen yet: the one found in the code is put in, with its runner, and said
        if filled:
            self.say(f'Language detected: {filled[0]}' + (f' (runner: {filled[1]})' if filled[1] else '') + '. Change it in Project settings.')
            self.show_toast(f'Detected {filled[0]} in this project. Is that the right language? Project settings can change it.')
        if self.ai_window is not None:
            self.ai_window.use_project(self.project)              # the open AI panel follows the project
        if self.layout_ai_window is not None:
            self.layout_ai_window.use_project(self.project)
        self.guarded_step('the window place', self.restore_window)     # and where its window was left (once per run: later projects stay where the window is)
        self.guarded_step('the drag bar places', self.restore_layout)  # and the place of the drag bars
        self.guarded_step('the workbench folder', self.restore_workbench_place)    # Z 2.20.25.19 (Luis): and the folder it showed, and the raised bar
        self.guarded_step('the shell tabs', self.restore_shells)       # and its shell tabs (not running: each has a Start button)
        self.refresh()
        self.marks_scout.ask(folder)                              # the check and exclamation marks: read again with every opening, Refresh and the end of a commit

    def marks_ready(self, answer):
        """The Git state of the project has been read: both views draw their marks (an answer for a project that is not open any more is dropped)."""
        project, marks = answer
        if self.project is None or str(self.project) != project or marks is None:
            return
        self.tree_model.set_marks(marks)
        self.icon_model.set_marks(marks)

    def window_place(self):
        """Where the window is now: position and size when it is not maximized (the window's normal place), and whether it is maximized."""
        place = self.normalGeometry() if self.isMaximized() else self.geometry()
        return {'x': place.x(), 'y': place.y(), 'w': place.width(), 'h': place.height(), 'maximized': self.isMaximized()}

    @staticmethod
    def on_a_screen(place):
        """True when the saved place still lands on a screen that is connected now (its title bar is inside a screen's usable area)."""
        title_bar = QRect(place['x'], place['y'], min(place['w'], 200), 40)
        return any(screen.availableGeometry().contains(title_bar) for screen in QGuiApplication.screens())

    def center_on_main_screen(self):
        area = QGuiApplication.primaryScreen().availableGeometry()
        frame = self.frameGeometry()
        frame.moveCenter(area.center())
        self.move(frame.topLeft())

    def restore_window(self):
        """First project of this run: put the window where this project left it. A saved place that is not on any screen now (another
        monitor, another PC) is not used: the window goes to the middle of the main screen. Never saved: it stays where it opened."""
        if self.place_restored:
            return
        self.place_restored = True
        place = core.window_place(self.project)
        if place is None:
            return
        if not self.on_a_screen(place):
            self.say('This project was last on a screen that is not here now: the window is in the middle of the main screen.')
            self.center_on_main_screen()
            return
        self.setGeometry(place['x'], place['y'], place['w'], place['h'])
        if place['maximized']:
            self.setWindowState(self.windowState() | Qt.WindowMaximized)      # no show() here: at start-up the window is shown once it is ready

    def save_all(self):
        """Keep how this project's window looks: its place and size, the drag bars and the colors. Nothing to keep without a project."""
        if self.project is not None:
            core.set_window_place(self.project, self.window_place())
            self.save_layout()
            self.save_workbench_place()
            core.set_shell_tabs(self.project, self.shell_records())
            core.save_look(self.project, Theme.mode == 'light', Theme.outer)
            core.save_text_colors(self.project, Theme.texts)
            levels = dict(core.zoom_levels(self.project))        # a Console or chat page that was never made keeps the size it had
            levels.update({name: round(one.current_size(), 1) for name, one in self.zoom_filters.items()})
            if self.console is not None:
                levels['console'] = self.console.text_size()
            if self.chatbot_panel is not None:
                levels['chat'] = round(self.chatbot_panel.view.zoomFactor(), 2)
            core.set_zoom_levels(self.project, levels)

    def apply_zoom(self):
        """Put each panel at the text size this project left it at (a panel with nothing kept stays as it is)."""
        for name, size in core.zoom_levels(self.project).items():
            if name in self.zoom_filters:                        # the Console and the chat page take theirs when they are made
                self.zoom_filters[name].set_size(size)
        self.refresh_bottom_minimum()

    def save_clicked(self):
        """File > Save: keep the layout now (the same keeping also happens by itself when the window closes)."""
        self.need_project()
        self.save_all()
        self.say('Saved: window place and size, drag bars and colors of this project.')

    def drag_bars(self):
        """The three drag bars by the names the project's record uses."""
        return {'left': self.left, 'panes': self.panes, 'rows': self.rows}

    def save_layout(self):
        """Keep where the drag bars are, in the open project (sticky: the next run of Zygote shows them the same). No project: nothing to keep."""
        if self.project is not None:
            layout = {name: bar.sizes() for name, bar in self.drag_bars().items()}
            layout['rows'] = self.bottom_raise.sizes_to_keep()          # raised: the old place is kept, not the raised one
            core.set_window_layout(self.project, layout)

    def save_workbench_place(self):
        """Z 2.20.25.19 (Luis): the workbench folder on screen and the raised state of the bottom bar are kept with the drag bars (a close or a restart brings them back). A folder outside the project (the drives) is kept as the root."""
        shown = self.shown_folder()
        inside = core.project_relative(self.project, shown) if shown else None
        core.set_workbench_place(self.project, inside or '', self.bottom_raise.before is not None)

    def restore_workbench_place(self):
        """Z 2.20.25.19 (Luis): the folder and the raised bar this project was left with. A folder that is gone is said in the Log (never silent) and the root stays."""
        place = core.workbench_place(self.project)
        if place['folder']:
            folder = Path(self.project) / place['folder']
            if folder.is_dir():
                self.browse(folder)
            else:
                self.say(f'The workbench folder this project was left in is gone ({place["folder"]}): the root is shown.')
        if place['raised'] and self.bottom_raise.before is None:
            self.bottom_raise.pressed()

    def restore_layout(self):
        """Put the drag bars where this project had them (a project with none saved keeps the standard places)."""
        for name, sizes in core.window_layout(self.project).items():
            bar = self.drag_bars()[name]
            if len(sizes) != bar.count():
                raise core.ZygoteError(f'The saved position of the {name} bar has {len(sizes)} parts but the window has {bar.count()}.')
            bar.setSizes(sizes)

    def show_project_tree(self, folder):
        """The Project location tree: the working folder is its top item (nothing outside it shows). A drive root has nothing above it, so
        its folders are the top items."""
        old = self.tree_proxy
        self.tree_proxy = None
        if old is not None:
            old.deleteLater()
        if folder.parent == folder:
            self.tree.setModel(self.tree_model)
            self.tree_model.setRootPath(str(folder))
            self.tree.setRootIndex(self.tree_model.index(str(folder)))
        else:
            self.tree_proxy = ProjectOnlyProxy(folder, self)
            self.tree_proxy.setSourceModel(self.tree_model)
            self.tree.setModel(self.tree_proxy)
            self.tree_model.setRootPath(str(folder.parent))
            self.tree.setRootIndex(self.tree_proxy.mapFromSource(self.tree_model.index(str(folder.parent))))
            self.tree.expand(self.tree_proxy.mapFromSource(self.tree_model.index(str(folder))))
        for column in (1, 2, 3):
            self.tree.hideColumn(column)

    def attach_log(self, name, text):
        """Send log (Zygote log or Project log): the text goes to the chat as one attached file. No chat open: said plainly, nothing is made."""
        if self.chatbot_panel is None:
            self.say('Open your chatbot first (the Chatbot tab), then press Send log.')
            return
        self.chatbot_panel.attach_text(name, text)

    def show_folder_in_workbench(self, folder):
        """Open logs / the Handoff button: the folder is shown in the workbench (Zygote's own file view), not in the system's file manager, and selected in the tree."""
        self.browse(folder)
        if self.tree_proxy is not None:
            index = self.tree_proxy.mapFromSource(self.tree_model.index(str(folder)))
            if index.isValid():
                self.tree.setCurrentIndex(index)
                self.tree.scrollTo(index)

    # ---- the handoff in the workbench (Z 2.19.90) --------------------------------------------------------------------------
    def show_handoff(self, path):
        """The Handoff button: the handoffs folder is shown in the workbench with the handoff file selected and a bubble over it (the file is NOT opened). The file may not be in the
        folder's list yet (it was just downloaded): the list is read again, and the selection is made when the folder says it is loaded."""
        wanted = Path(path)
        self.browse(wanted.parent)                              # (showing a folder ends an old bubble and wish: the new wish is set after it)
        self.handoff_wanted = wanted
        self.icon_model.reload(str(wanted.parent))              # the folder says when it is loaded (directoryLoaded -> handoff_folder_loaded): the file is selected then, never before its row exists

    def select_handoff(self):
        """Select the wanted handoff file in the views and show the bubble over it, once its row exists."""
        wanted = getattr(self, 'handoff_wanted', None)
        if wanted is None or not wanted.is_file():
            return False
        selected = self.select_in_views(wanted)
        if selected is None:
            return False
        view, index = selected
        self.show_handoff_bubble(view, index)
        self.handoff_wanted = None                             # done: a later load of this folder does not pick the file again
        return True

    def select_in_views(self, path):
        """Select a file in the folder view once its row exists (the folder shown, its row read). Returns (view, index), or None while the row is not there yet. One path for the handoff and for MCP."""
        path = Path(path)
        if not path.is_file():
            return None
        index = self.icon_model.index(str(path))
        if not index.isValid() or self.shown_folder() == '' or core.clean_path(self.shown_folder()) != core.clean_path(path.parent):
            return None
        node = self.icon_model.node(index)
        if node is None or node.kind != 'item' or node.parent is None or not node.parent.loaded:
            return None
        view = self.details if self.view_box.currentIndex() == 1 else self.icons
        view.setCurrentIndex(index)
        view.scrollTo(index)
        return view, index

    def waiting_handoff_panel(self):
        """The panel (the main chat, else a helper) whose handoff is gray (taken, waiting to be dragged out), with the file; (None, None) when none waits."""
        if self.project is None:
            return None, None
        panels = ([self.chatbot_panel] if self.chatbot_panel is not None else []) + list(self.helper_panels.values())
        for panel in panels:
            waiting = core.handoff_pending(self.project, panel.helper)
            if waiting is not None and core.handoff_state(self.project, panel.handoff_name, panel.helper) == 'gray':
                return panel, waiting
        return None, None

    def handoff_folder_loaded(self, folder):
        """A folder was read: the handoff bubble is looked at only for the handoffs folder (the one place a handoff file lives), not for every folder the scout reads."""
        if 'handoffs' in str(folder).replace('\\', '/').split('/'):
            self.follow_handoff()

    def follow_handoff(self):
        """The bubble follows the waiting handoff file (Z 2.19.94): shown over it whenever the workbench shows its folder (the Handoff button is gray), hidden when it does not."""
        if not hasattr(self, 'helper_panels'):
            return False                                        # (the window is still being built)
        if getattr(self, 'handoff_wanted', None) is not None:
            return self.select_handoff()                        # a file was asked for by name (the Handoff button): select it as soon as its row exists
        panel, waiting = self.waiting_handoff_panel()
        if waiting is None or panel.helper:
            self.hide_handoff_bubble()                          # (a helper's file goes with Send handoff: no bubble in the workbench)
            return False
        self.handoff_wanted = waiting
        return self.select_handoff()

    def handoffs_changed(self):
        """A file went (thrown away or dragged out) or a record changed: every panel looks at its handoff again (a file that is gone clears it), and the bubble follows."""
        for panel in ([self.chatbot_panel] if self.chatbot_panel is not None else []) + list(self.helper_panels.values()):
            panel.handoff_refresh()
        self.follow_handoff()

    def show_handoff_bubble(self, view, index):
        """The bubble over the file: it tells where the file goes (and, when the file carries a stamp, from which chat for which project). Hidden by hide_handoff_bubble (the handoff was given,
        cleared or dismissed, a newer one came, or another folder is shown)."""
        if self.handoff_bubble is None or not isValid(self.handoff_bubble):
            self.handoff_bubble = CalloutBubble(self)
        from ui_ux.chatbot_panel import HANDOFF_FILE_BUBBLE, HANDOFF_FROM, HANDOFF_FROM_UNSTAMPED
        panel, waiting = self.waiting_handoff_panel()
        stamp = core.handoff_envelope(waiting) if waiting is not None else None
        if stamp:
            envelope = HANDOFF_FROM.format(origin=stamp[0], target=stamp[1])
        else:
            envelope = HANDOFF_FROM_UNSTAMPED.format(main=core.helper_short_name(core.primary_name(self.project)))
        title = core.handoff_title(waiting) if waiting is not None else None
        words = HANDOFF_FILE_BUBBLE.format(envelope=(f'{title}\n' if title else '') + envelope)           # Z 2.19.126.40: the title (first heading line) comes first (pin 1624)
        self.handoff_bubble.set_words(words, max(LitHint.QUARTER_LEAST, self.width() // 4))
        rect = view.visualRect(index)
        top = view.viewport().mapTo(self, rect.topLeft())
        left = top.x() + (rect.width() - self.handoff_bubble.width()) // 2
        left = max(2, min(left, self.width() - self.handoff_bubble.width() - 2))
        self.handoff_bubble.move(left, max(0, top.y() - self.handoff_bubble.height() - 2))
        self.handoff_bubble.raise_()
        self.handoff_bubble.show()
        for panel in ([self.chatbot_panel] if self.chatbot_panel is not None else []) + list(self.helper_panels.values()):
            panel.handoff_hint.hide()                          # Z 2.19.107: one bubble at a time: the file's bubble is up, the button's bubble is not shown

    def hide_handoff_bubble(self):
        self.handoff_wanted = None
        bubble = getattr(self, 'handoff_bubble', None)
        if bubble is not None and isValid(bubble):
            bubble.hide()

    def handoff_drag_finished(self, paths, point):
        """A drag from the folder view ended. The waiting handoff dragged and let go OUTSIDE this window is given (or dropped off the window: cleared): the reminder ends. A drop inside the window changes nothing."""
        self.hide_handoff_bubble()
        panel = self.chatbot_panel
        if panel is None or self.frameGeometry().contains(point):
            return
        panel.handoff_given(paths)
        self.handoffs_changed()

    def clear_handoff_of(self, panel):
        panel.clear_handoff()
        self.handoffs_changed()

    def go_root(self):
        """The Root button: show the project's working folder in the icon view and select it in the tree."""
        project = self.need_project()
        self.browse(project)
        if self.tree_proxy is not None:
            index = self.tree_proxy.mapFromSource(self.tree_model.index(str(project)))
            self.tree.setCurrentIndex(index)
            self.tree.scrollTo(index)

    def project_runs_elsewhere(self, folder):
        """True (said in the Log) when another window already holds this project: that window was told to come forward and nothing is opened here."""
        if self.instance is not None and self.instance.key == core.clean_path(folder):
            return False
        if InstanceGuard.ask_running(core.clean_path(folder)):
            self.say(f'{core.clean_path(folder).name} is already open in another window: it was brought to the front.')
            return True
        return False

    def hold_instance(self, key):
        """This window is the one for this project (or the bare Zygote): listen for a second start. The earlier name is let go."""
        if self.instance is not None and self.instance.key == key:
            return
        guard = InstanceGuard(key, self)
        if not guard.claim():
            self.say('This window could not take its single-instance name: a second window for the same project may open.')
            guard.deleteLater()
            return
        guard.raised.connect(self.come_forward)
        guard.ai_requested.connect(self.ai_requested)
        if self.instance is not None:
            self.instance.release()
            self.instance.deleteLater()
        self.instance = guard

    def come_forward(self):
        """A second start found this window: it comes to the front and flashes once, so it is clear that something happened."""
        bring_to_front(self)
        flash(self)

    def guarded_step(self, what, step, *arguments):
        """Z 2.20.25.19 (Luis: a file that is missing or locked never stops the program or the project from opening): one step of opening runs; a failure is said in the Log with the reason, kept for the one window that
        names every failed step when the project is open, and None comes back. Only file and Zygote errors are caught: a bug in the code still shows as a bug."""
        try:
            return step(*arguments)
        except (OSError, core.ZygoteError) as error:
            line = f'ERROR: {what}: {error}'
            self.say(line)
            self.open_problems.append(line)
            return None

    def show_open_problems(self):
        """Every step of the opening that failed, in one window, once the project is open."""
        if self.open_problems:
            lines, self.open_problems = self.open_problems, []
            self.show_notice('The project opened, but some files could not be read or changed:\n\n' + '\n'.join(lines) + '\n\nThe same lines are in the Log.')

    def open_project(self, folder, before_questions=None):
        """Open a folder that was already confirmed once (the --project flag of a shortcut). before_questions: called once the project is
        attached and the window is in its place, before anything is asked (start-up shows the window there)."""
        if self.project_runs_elsewhere(folder):
            if before_questions is not None:
                before_questions()
            return
        self.core_notice = self.refresh_core_on_open(folder)
        self.open_problems = []                                   # Z 2.20.25.19 (Luis): every step below is guarded: a file that cannot be read or changed is said, never a stop
        renamed = self.guarded_step('the old tools folder', core.rename_old_commands_folder, folder)         # Z 2.19.126.73: an old `tools` folder becomes `commands`, said below
        made = self.guarded_step('the commands folder', core.heal_commands_folder, folder)                  # Z 2.19.126.91: the root commands folder is required (empty by default)
        for line in self.guarded_step('app_tree/user', core.ensure_app_user, folder) or []:                 # Z 2.20.6 (Luis): app_tree/user and its README, the git rule for it
            self.say(line)
        dropped = self.guarded_step('the old send records', self.old_records_dropped, folder) or 0
        self.say(core.chatbot_texts()['login_not_copied_line'])                                  # Z 2.20.25.29 (Luis): no login is copied into a project, ever: the chat opens at its sign-in page
        self.attach(folder)
        self.guarded_step('the Open recent list', core.remember_project, folder)                             # Z 2.20.6: the start panel's Open recent list
        self.hold_instance(core.clean_path(folder))
        self.say(f'Opened {self.project}')
        note = self.guarded_step('the zip folder copy check', core.kept_copy_note, folder)         # Z 2.20.25.38 (Luis): the Log says when the running version has no kept copy
        if note:
            self.say(note)
        if renamed:
            self.say(renamed)
            self.rebuild_tools_menu()
        if made:
            self.say(made)
        if dropped:
            self.say(f'{dropped} old send record(s) dropped: a send record belongs to a chat address now, so every chat shows as never sent until it is sent the project.')
        if before_questions is not None:
            before_questions()
        self.note_open()
        self.show_open_problems()
        if core.LAUNCHER_IS_SHORTCUT:
            self.stamp_shortcut()                                 # the launcher and the shortcut are made again each time (quick): nothing to remember to do
        else:
            self.hint_shortcut()
        self.offer_adoption()

    @staticmethod
    def old_records_dropped(folder):
        """The number of old send records dropped (0 when the project has no chatbot)."""
        return core.drop_old_chat_records(folder) if core.chatbots(folder) else 0

    def refresh_core_on_open(self, folder):
        """Z 2.19.120: the project's core copy is refreshed when it opens (and on a restart, which is an open). The words for the splash screen come back, or None when nothing was done."""
        try:
            done = core.refresh_core_at_start(folder)
        except core.ZygoteError as error:                         # Z 2.20.16 (Luis): a copy that cannot be refreshed is said loudly (the Log and a toast) but never stops the project from opening: the program that runs is the installed one
            self.say(f'ERROR: {core.clean_path(folder).name}: the core copy could not be updated. {error}')
            self.core_update_failed = str(error)
            return None
        if done is None:
            return None
        old, new, count = done
        self.say(f'{core.clean_path(folder).name}: core copy updated from {old} to {new} at start ({count} files); the old copy is kept in the core history.')
        return core.ui_texts()['core_updated_splash'].format(old=old, new=new, project=core.clean_path(folder).name)

    def hint_shortcut(self):
        """Information only (nothing is made): where the way to start Zygote on this project comes from."""
        if not core.find_launchers(self.project):
            self.say(f'There is no "{core.launcher_name(self.project)}" here. Project > Remake launchers… makes it (a project does not need one).')

    def ask_update_core(self, project, old, new):
        """One short question. True for yes. Tests replace this. `new` is the Zygote on the disk; a Yes that brings in another version than the
        one running also restarts Zygote on this project (said in the second line)."""
        text = f'Update {project.name} from {old or "no copy"} to {new}?'
        last = core.last_update_text(project)
        if last:
            text += f'\nThe last update here: {last}'
        if new != core.RUNNING_VERSION:
            text += '\nZygote restarts to run it. If it does not come back by itself, start Zygote again by hand.'
        return serious_question(self, "Zygote - CORE UPDATE - update the project's core", 'CORE UPDATE', text)

    def ask_icons(self, names):
        """The panel of the project's icons that differ from Zygote's set. The names ticked (replaced), or None for Cancel. Tests replace this."""
        dialog = IconsDialog(names, self)
        return dialog.chosen if dialog.exec() == QDialog.Accepted else None

    def refresh_core_icons(self):
        """The icons the project has that differ (by contents) from Zygote's set are asked about in one panel, all unticked. Missing icons are NOT added here: the layout panel's
        icon lines add them when ticked. Returns the number of icons replaced."""
        missing, differing = core.icon_changes(self.project)
        chosen = (self.ask_icons(differing) or []) if differing else []
        _added, replaced = core.refresh_icons(self.project, chosen, add_missing=False)
        if replaced:
            self.say(f'{self.project.name}: {replaced} icon{"s" if replaced != 1 else ""} replaced by the ones in the core set.')
            self.note(f'Core update: {replaced} icon{"s" if replaced != 1 else ""} replaced')
            self.refresh()
        return replaced

    def ask_layout(self, items):
        """The standard layout panel (every item, with its picture; what the project has is ticked). (keys to add, keys to remove), or None for Cancel. Tests replace this."""
        dialog = LayoutDialog(items, self, headline=self.layout_heading, restart=(core.RUNNING_VERSION, core.tool_version()) if core.restart_pending() else None)
        dialog.exec()
        return None if dialog.cancelled else (dialog.add, dialog.remove)

    def name_ide_action(self):
        """Z 2.20.8 (Luis): Configuration > "<name> IDE settings…": the name of the open project (Zygote itself when it is the workbench). Set when the menu opens, so it is never stale."""
        name = 'Zygote' if self.project is None or core.clean_path(self.project) == core.ZYGOTE_ROOT else self.project.name
        self.zygote_configuration_action.setText(f'{name} &IDE settings\u2026')

    def zygote_configuration(self):
        """Configuration > Zygote IDE…: the standard layout panel of the project (ticks for the required, optional and in-use components) on its own: no core copy and no restart. Cancel changes nothing."""
        self.need_project()
        if core.clean_path(self.project) == core.ZYGOTE_ROOT:                     # Z 2.20.7 (Luis): Zygote's own folder shows the same panel, read only: what Zygote passes on
            self.show_layout_read_only(core.layout_state(self.project, read_only=True))
            return 0
        if not core.layout_state(self.project):                                  # Z 2.19.126.93: the panel would have nothing to show: say why instead of doing nothing (it did, silently)
            reason = core.layout_none_reason(self.project)
            self.say(f'IDE settings: {reason}')
            self.show_notice(reason)
            return 0
        self.layout_heading = (f'{self.project.name}: IDE settings', 'Standard features of a Zygote project')
        changes = self.offer_layout()
        if self.layout_continued:
            self.show_toast(self.with_layout('Configuration saved', changes))
        return changes

    def show_layout_read_only(self, items):
        """The standard layout panel of Zygote's own folder: every section and tick as a project sees them, nothing can be changed. Tests replace this."""
        LayoutDialog(items, self, headline=('Zygote: IDE settings (read-only view of standard components)', 'What Zygote passes on'), read_only=True).exec()

    def offer_layout(self):
        """Part of EVERY core update (also when the project is already current): the standard layout panel. It tells the update is running and reviews what the project has;
        Continue adds the ticked and removes the unticked empty ones (the required ones that are missing are always added), Cancel changes nothing. Returns the number of changes."""
        items = core.layout_state(self.project)
        count = 0
        self.layout_continued = True
        if items:
            self.close_toast()
            answer = self.ask_layout(items)
            if answer is None:
                self.layout_continued = False
                self.say('Standard layout: cancelled; nothing in the layout was changed.')
                return 0
            result = core.apply_layout(self.project, *answer)
            done = result['done']
            for line in done:
                self.say(f'Standard layout: {line}')
            for line in result['refused']:
                self.say(f'Standard layout: {line}')
                self.show_notice(line)
            if done:
                self.note('Standard layout: ' + ', '.join(done))
                self.refresh()
            count = len(done)
        return count

    def show_notice(self, text):
        """A plain message the person dismisses (something was not done and why). Tests replace this."""
        QMessageBox.information(self, 'Zygote', text)

    @staticmethod
    def with_layout(text, count):
        return text + (f', {count} layout change{"s" if count != 1 else ""}' if count else '')

    @staticmethod
    def core_toast(text, version):
        """An update toast always names the core the project is on (read from the one version source by the caller)."""
        return f'{text} (core {version or "none"})'

    def ask_running_program(self):
        """A program still runs in the Console as the core is to be updated. True = stop it for the person. False = the person stops it themself first. Tests replace this."""
        box = QMessageBox(QMessageBox.Question, 'Zygote', 'A program is still running in the Console.\nStop it for you, or stop it yourself first (to save your work)?', parent=self)
        stop = box.addButton('Stop it for me', QMessageBox.AcceptRole)
        box.addButton("I'll stop it myself", QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is stop

    def settle_running_program(self):
        """Before anything is copied: a program running in the Console must end. Nothing is stopped unless the person presses Stop it for me. True = free to go on."""
        if self.console is None or not self.console.is_running():
            return True
        self.close_toast()
        if self.ask_running_program():
            self.stop_console()
        if self.console.is_running():
            self.say('Update not started: a program is still running in the Console. Stop it, then update again.')
            return False
        return True

    def update_core(self):
        """Project > Update project's core: an "Updating" toast at once, then a program running in the Console is dealt with before anything is copied. When the project's
        copy, the disk and the running Zygote are all the same version nothing is asked and the toast repeats the last real update. Otherwise one question; Yes copies
        into .zygote\\core and, when the disk has another version than the one running, starts the new Zygote with --updated (it says "Update complete")."""
        self.need_project()
        old, new = core.core_version(self.project), core.installed_version()
        if self.project == core.ZYGOTE_ROOT:                      # the core itself: nothing to copy, but the launcher and the tidying are still its update
            self.say('This is the installed Zygote itself: nothing is copied. Its launcher is made again and what an earlier Zygote left is tidied.')
            self.refresh_structure()
            self.refresh()
            self.show_toast(self.core_toast('Already up to date: nothing to copy', new))      # Z 2.19.91: nothing was updated, so 'Update complete' was false
            return True
        self.show_toast('Updating \u2026', hold=True)
        if not self.settle_running_program():
            self.close_toast()
            return False
        if core.core_is_current(self.project):
            fixed = core.LAUNCHER_IS_SHORTCUT and self.stamp_shortcut(toast=False)           # the shortcut check rides along: only what was wrong is said
            replaced = self.refresh_core_icons()
            self.layout_heading = (f'Checking {self.project.name}: its Zygote is {old}', 'Standard features of a Zygote project')
            laid = self.offer_layout()
            if replaced or laid:
                core.remember_update(self.project, ', '.join(([f'{replaced} icon{"s" if replaced != 1 else ""} replaced'] if replaced else []) + ([f'{laid} layout change{"s" if laid != 1 else ""}'] if laid else [])))
            last = core.last_update_text(self.project)
            if replaced or laid:
                self.show_toast(self.core_toast(self.with_layout('Update complete', laid), old))
            else:
                self.show_toast(self.core_toast('Shortcuts updated' if fixed else f'Already updated. {last}' if last else 'Already updated', old))
            if core.restart_pending() and self.layout_continued:           # Continue was pressed: the new Zygote starts, the last step
                self.say(f'Restarting Zygote to run {core.tool_version()}.')
                self.restart(updated=True)
            return False
        self.close_toast()                                          # the question is asked over a clear window
        if not self.ask_update_core(self.project, old, new):
            self.say('Cancelled: the project\'s Zygote was not changed')
            self.show_toast(f"Update cancelled. This project's core stays on {old or 'none'}.", seconds=6)
            return False
        self.show_toast('Updating \u2026', hold=True)
        external = core.external_console(self.project)
        count = core.update_core(self.project)
        if core.core_version(self.project) != new:                  # no success word unless the version, read again, is the new one
            raise core.ZygoteError(f'The update did not take: the core reads {core.core_version(self.project) or "none"}, not {new}.')
        after = core.external_console(self.project)
        self.say(f'Console setting "Show external console output": {"on" if external else "off"} before the update, {"on" if after else "off"} after.')
        self.say(f'{self.project.name}: Zygote {new} copied into .zygote\\core ({count} files; it was {old or "not there"}).')
        renamed = core.rename_launcher(self.project)             # the launcher carries the project's name (VFlow_Zide.lnk); only a rename
        if renamed:
            self.say(renamed)
        self.layout_heading = (f'Updating {self.project.name} from {old or "no Zygote"} to {new}', 'Standard features of a Zygote project')
        replaced, laid = 0, 0
        try:                                                        # every step before the restart may fail loudly, but the restart is the last step and still comes (the core is replaced)
            replaced = self.refresh_core_icons()
            self.refresh_structure()
            laid = self.offer_layout()
        except Exception as error:                                  # the message is the whole point
            self.say(f'ERROR: {error}')
            self.show_error(str(error))
        core.remember_update(self.project, self.with_layout(f'Zygote {new} copied', laid) + (f', {replaced} icon{"s" if replaced != 1 else ""} replaced' if replaced else ''))
        self.refresh()
        self.update_history_window()
        self.refresh_core_light()
        if core.restart_pending():                                 # the Yes (and Continue) also covered this (the question said so): one restart
            self.say(f'Restarting Zygote to run {new} ({"in a visible console that stays open" if after else "minimized, closing itself"}).')
            self.restart(updated=True)
        else:
            self.show_toast(self.core_toast(self.with_layout('Update complete', laid), new))
        return True

    def ask_cleanup(self, items):
        """The files an earlier Zygote left (ticked). Returns the ones to throw away; [] for Cancel. Tests replace this."""
        dialog = CleanupDialog(items, self)
        return dialog.chosen() if dialog.exec() == QDialog.Accepted else []

    def ask_restructure(self, moves):
        """The older layout: one question that names the folders that move into the app tree. True for yes. Tests replace this."""
        names = ', '.join(Path(source).name for source, target in moves)
        text = (f'Z 2.15 keeps {names} in the app tree (app_tree), next to app, and leaves .zygote to the machine.\n\nMove them now? Nothing is deleted or replaced. '
                'Git will show the moves as renames: commit them afterwards.')
        return QMessageBox.question(self, 'Zygote \u2014 the app tree', text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def restructure(self):
        """The one-time move of an older project into the app tree (see functional/restructure.py), after one question. The views let go of the folders first
        (Windows cannot rename a folder that is being watched) and read the project again afterwards."""
        moves = restructure.plan(self.project)
        if not moves:
            return
        if not self.ask_restructure(moves):
            self.say('The folders stay where they are: this project keeps the older layout until it is updated (Commit, Help and Tests look in the app tree).')
            return
        self.release_folder()
        try:
            lines = restructure.run(self.project)
        finally:
            self.build_models()
            self.attach(self.project)
        for line in lines:
            self.say(line)

    def refresh_structure(self):
        """The rest of an update of the core, with no menu to pick from: the older layout moves into the app tree (asked once), the launcher and the shortcut
        are made again (the project's icon in the rings), what an earlier Zygote left is tidied (the system's own silently; anything the person could use is
        asked about once, all ticked)."""
        self.restructure()
        asked = self.clean_old_setup()
        if core.LAUNCHER_IS_SHORTCUT:
            self.stamp_shortcut()
        found = cleanup.find(self.project)
        for line in cleanup.remove_system([one for one in found if one.owner == 'system']):
            self.say(line)
        for line in cleanup.skipped(self.project):
            self.say(line)
        mine = [one for one in found if one.owner == 'user']
        if mine:
            for line in cleanup.remove_user(self.project, self.ask_cleanup(mine)):
                self.say(line)
        return bool(asked or found)

    def ask_old_setup(self, lines):
        """The old setup folder (Z 2.20.25.11): one question that says what is there and what will be done. True for yes. Tests replace this."""
        text = '\n\n'.join(lines) + '\n\nDo it now? Git will show the moves as renames and the changes: commit them afterwards.'
        return QMessageBox.question(self, 'Zygote \u2014 the old setup folder', text, QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def clean_old_setup(self):
        """Z 2.20.25.11 (VFlow handoff, Luis: the cleaner): the project's setup files still in app_tree/setup move to app_tree/OS_setup and dependencies.json follows (see functional/old_setup.py).
        Said in the Log AND asked once; No leaves everything as it is (it is asked again at the next update or Clean workbench files). Returns True when something was found."""
        found = old_setup.plan(self.project)
        if found.empty():
            return False
        lines = old_setup.words(self.project, found)
        for line in lines:
            self.say(line)
        if not self.ask_old_setup(lines):
            self.say('The old setup folder stays as it is. Deploy and the package setup look in app_tree/OS_setup, so the project\'s own setup steps will not be found until it is moved.')
            return True
        self.release_folder()
        try:
            done = old_setup.run(self.project, found)
        finally:
            self.build_models()
            self.attach(self.project)
        for line in done:
            self.say(line)
        return True

    def clean_workbench_files(self):
        """File > Clean workbench files: the tidying of a core update, on demand (the old layout, the old setup folder, what an earlier Zygote left). Nothing found says so."""
        self.need_project()
        if not self.refresh_structure():
            self.say('Clean workbench files: nothing to clean.')
            self.show_toast('Nothing to clean.', seconds=4)

    def drop_project(self, path):
        """A folder dropped on Zygote: it is opened as before, and when its own copy of Zygote is not this version the update is offered."""
        self.begin_project(path)
        folder = core.clean_path(path)
        if self.project == folder and folder != core.ZYGOTE_ROOT and core.core_version(folder) != core.installed_version():
            self.update_core()

    def ask_adopt(self, project, missing):
        """Offer to add the .zygote tree to a folder. True for yes. Tests replace this."""
        text = (f'{project.name} has no complete .zygote folder yet.\n\nAdd it? {len(missing)} files will be added '
                f'(READMEs, placeholder launchers, a starting version). Nothing that is already in the folder is changed or replaced.')
        return QMessageBox.question(self, 'Zygote \u2014 add the Zygote folder', text) == QMessageBox.Yes

    def offer_adoption(self):
        """Once per folder: offer to add the baseline. Yes adds only what is missing; No is remembered on this computer."""
        project = self.project
        if not core.should_offer_adoption(project):
            return
        if not self.ask_adopt(project, core.missing_baseline(project)):
            core.decline_adoption(project)
            self.say('The .zygote folder was not added (Zygote will not ask again for this folder).')
            return
        report = core.adopt_project(project, core.project_name(project))
        self.note(f'Added the .zygote folder ({len(report["added"])} files); version {report["version"]}')
        if report['outer']:
            self.apply_project_look()                            # the new project's own color
            self.say(f'{project.name} got its own color {report["outer"]} (Project > Settings… > Theme and outer color… changes it).')
        self.refresh()
        self.say(f'Added {len(report["added"])} files to {project.name}\\.zygote; version {report["version"]}'
                 + ('' if report['version_written'] else ' (kept)') + f'; START_HERE.md {report["start_here"]}')

    def choose_project(self):
        dialog = OpenProjectDialog(self, self.launch_folder)
        if dialog.exec() == QDialog.Accepted:
            self.begin_project(dialog.folder)

    def first_run_changed(self):
        """The chat panel says its state changed (a chatbot picked, signed in, the button lit): the guide puts its bubble at the next step. Nothing when there is no guide."""
        if self.first_run is not None:
            self.first_run.advance()

    def blank_start(self, show=None):
        """Z 2.19.126.50: Zygote started with no project: a blank session (many may run; a project still opens in one window only).
        Z 2.20.8 (Luis): FOUR ways in, each with one path. Project > New passes --new-project: the new-project panel comes first. A drop on the Zygote icon: a folder that is a project opens; anything
        else asks "Use this to create a new Zygote project?" and Yes fills the new-project panel with it (Create project makes it). Anything else shows the open launcher: it stays open and every pick
        opens in a window of its own, so this window never shows and ends with the launcher. Cancelling the new-project panel makes nothing and ends this window. Only a launcher closed with no
        pick (and no workbench open) leaves a blank scratch session with the chat open (promote_blank_session); its chat is the company used last, on a new conversation."""
        answer = None
        if self.new_panel_first or self.icon_drops:
            if self.icon_drops:
                project = core.dropped_zygote_project(self.icon_drops)
                if project is not None:
                    return self.start_with_existing(StartDialog.RECENT, str(project), show)
            answer = self.ask_new_project(self.icon_drops)
            if answer is None and self.opening:
                return self.start_with_existing(StartDialog.RECENT, str(self.opening), show)       # Z 2.20.12: the panel's drop was a Zygote project: it opens, nothing is made
            if answer is None:
                self.say('Cancelled: no project made.')
                return self.leave_start()
        else:
            if self.run_launcher():
                return self.leave_start()
            if self.launch_panel and InstanceGuard.ask_running(core.ZYGOTE_ROOT):      # Z 2.20.7 (Luis): the panel of a launch, closed, while the workbench runs: the same as choosing the workbench
                self.say('Cancelled: the workbench that is open was brought to the front.')
                return self.leave_start()
        if show is not None and answer is None:
            show()                                                    # Z 2.19.126.98 (Luis): the panel was alone on the screen; the window shows now
        if answer is not None:
            parent, name, record = answer
            folder = create_with_splash(parent, name, record, self.dropped_code, self.dropped_keep_out)       # Z 2.20.25.26 (Luis): a splash with a busy bar while the one thread makes it
            if show is not None:
                show()                                                # Z 2.20.25.27 (Luis): the splash is the FIRST thing after Create; the window shows only when the project is made (no blank no-project window before it)
            self.keep_new_choices(folder)
            self.say(f'Made the project {name}: {folder}')
            self.say_held_git(folder)
            self.begin_project(folder)
            made = True
        else:
            made = False
            self.scratch = core.make_scratch_project()
            self.say('No project made yet: this window waits. The first ZIP the chat gives becomes the project.')
            self.open_project(self.scratch)
        self.new_project_chat = not made                              # Z 2.19.126.54: a project made in the panel exists: its chat introduces THAT project (with the dropped code when there is some)
        front = core.last_chatbot()
        if front and not made and not core.chosen_chatbot(self.project):       # Z 2.20.2 (Luis): a project made in the panel starts with NO chatbot: the pick bubble asks. Only the scratch session of a dismissed panel takes the last chat
            core.add_chosen_chatbot(self.project, front)
        self.open_chatbot()
        if made:                                                      # Z 2.19.126.98 (Luis): a project made in the panel starts with the welcome and the bubbles that lead to the chatbot
            self.start_first_run()

    def run_launcher(self, from_menu=False):
        """The Zygote open launcher (Z 2.20.8): shown until it is closed; every pick opens through launcher_pick. A workbench Zygote with "Always open workbench" ticked opens the workbench at
        once and shows nothing. Returns True when at least one pick was made. Tests replace this."""
        workbench = core.is_workbench_zygote() and not from_menu
        if workbench and core.always_open_workbench():
            self.launcher_pick(StartDialog.WORKBENCH, '')
            return True
        dialog = StartDialog(core.recent_entries(), workbench, self, core.always_open_workbench(), core.stem_entries())
        dialog.picked.connect(self.launcher_pick)
        dialog.dropped.connect(self.launcher_drop)                        # Z 2.20.21 (Luis): the icon of the launcher takes drops
        dialog.always.toggled.connect(core.set_always_open_workbench)      # the tick is the same switch as the item in the Zygote menu, saved at once
        dialog.exec()
        return dialog.picks > 0

    def launcher_pick(self, choice, path):
        """ONE pick of the launcher: the workbench, a recent project, or a new project. Each opens in a window of its own (one process per pick); a project that is open already comes forward."""
        if choice == StartDialog.CREATE:
            self.make_from_panel(True)
            return
        if choice == StartDialog.STEM:                                         # Z 2.20.14: the same panel, filled with the stem cell (as a drop on the icon fills it)
            self.make_from_panel(True, [path])
            return
        folder = core.ZYGOTE_ROOT if choice == StartDialog.WORKBENCH else core.clean_path(path)
        if self.instance is not None and self.instance.key == folder:
            self.say(f'{folder.name} is this window.')
            self.bring_forward()
            return
        if not self.open_in_own_window(folder):
            self.say(f'{folder.name} is open already: its window was brought to the front.')

    def launcher_drop(self, paths):
        """Z 2.20.21 (Luis): a drop on the launcher's icon. A folder that is a Zygote project opens like a pick of Open recent; anything else is what the desktop icon does with it: the new-project panel,
        filled with the drop, so the person can back out."""
        project = core.dropped_zygote_project(paths)
        if project is not None:
            self.launcher_pick(StartDialog.RECENT, str(project))
        else:
            self.make_from_panel(True, list(paths))

    def open_recent(self):
        """Project > Open recent…: the same launcher, without the workbench choice and its tick."""
        self.run_launcher(from_menu=True)

    def leave_start(self):
        """The start panel found its answer in a window that is already open: this window never shows and ends. The ONE way a start ends without a project."""
        self.start_ended = True
        QApplication.quit()

    def start_with_existing(self, choice, picked, show):
        """The start panel chose a project that exists: the workbench (Zygote itself), a folder, or a recent one. It opens here, then the chat opens as it does for any project start."""
        folder = core.ZYGOTE_ROOT if choice == StartDialog.WORKBENCH else Path(picked)
        if folder is not None and self.project_runs_elsewhere(folder):       # Z 2.20.7 (Luis): that project is open already: its window comes forward and flashes, this one has nothing to do
            return self.leave_start()
        if show is not None:
            show()
        if folder is None:
            self.say('Cancelled: no project opened.')
            self.scratch = core.make_scratch_project()
            self.open_project(self.scratch)
            self.open_chatbot()
            return
        self.begin_project(folder)
        if self.project is not None and (core.chatbot_open(self.project) or not core.chosen_chatbot(self.project)):
            self.open_chatbot()

    def start_first_run(self):
        """The welcome picture (modal until it is clicked away), then the bubbles. Tests replace this."""
        self.first_run = FirstRunGuide(self)
        self.first_run.start()

    def is_blank_session(self):
        """True while this window works in the scratch folder of a blank session."""
        return self.scratch is not None and self.project is not None and core.clean_path(self.project) == core.clean_path(self.scratch)

    def promote_blank_session(self, zip_path):
        """The chat of a blank session gave its first ZIP: it becomes a project (the person picks where; cancelling leaves the ZIP in the chat's downloads). The project opens in a window of its own."""
        self.bring_forward()
        self.open_zip_as_new_project(zip_path)

    def start_here(self):
        """At startup without --project: a folder Zygote already knows opens by itself; any other asks once."""
        if core.is_known_project(self.launch_folder):
            self.open_project(self.launch_folder)
        else:
            self.choose_project()

    def ask_project(self, folder, name, title):
        """Show the confirmation. Returns (name, rename_folder) or None. Tests replace this."""
        dialog = ConfirmProjectDialog(folder, name, self, title)
        return dialog.values() if dialog.exec() == QDialog.Accepted else None

    def begin_project(self, folder):
        """Confirm a chosen folder as the project (git note, name, optional folder rename), then open it."""
        folder = core.clean_path(folder)
        if not folder.is_dir():
            raise core.ZygoteError(f'Not a folder: {folder}')
        if core.is_known_project(folder):                       # Zygote recorded its confirmed name here before: nothing to ask
            self.open_project(folder)
            return
        if self.project_runs_elsewhere(folder):
            return
        answer = self.ask_project(folder, folder.name, 'Zygote — confirm the project folder')
        if answer is None:
            self.say('Cancelled: no project opened')
            return
        name, rename = answer
        if rename and name != folder.name:
            folder = core.rename_folder(folder, name)            # nothing holds the folder yet: the views point elsewhere
            self.say(f'Renamed the folder to {folder}')
        self.attach(folder)
        self.hold_instance(core.clean_path(folder))
        core.set_project_name(folder, name)
        self.refresh()
        self.say(f'Project "{name}" opened: {folder}' + ('' if core.has_git(folder) else '  (no .git here)'))
        self.stamp_shortcut()
        self.note_open()
        self.offer_adoption()

    def project_settings(self):
        """Settings > Project settings…: opens the panel. It is not modal (a file can be dragged into it from the icon view).
        An older panel is closed and dropped first: a panel is never reused after it closed (a reused closed panel was the 'already deleted' error)."""
        project = self.need_project()
        old = getattr(self, 'settings_dialog', None)
        self.settings_dialog = None
        if old is not None:
            old.close()
            old.deleteLater()
        panel = ProjectSettingsDialog(project, core.project_name(project), core.run_all(project), core.run_mode(project), self,
                                       icon=core.load_state(project).get('icon', ''), light=Theme.mode == 'light',
                                       file_icon=core.load_state(project).get('file_icon', ''))
        panel.mode_changed.connect(lambda mode: self.guarded(functools.partial(self.set_debug_mode, mode == 'debug')))
        panel.look_requested.connect(lambda: self.guarded(self.preferences))
        panel.language_editor_requested.connect(lambda language, block: self.guarded(functools.partial(self.language_editor, language, block)))
        panel.theme_toggled.connect(lambda light: self.guarded(functools.partial(self.theme_toggled, light)))
        panel.saved.connect(lambda: self.guarded(self.settings_saved))
        panel.revise_requested.connect(lambda text: self.guarded(functools.partial(self.revise_description, text)))
        panel.answer_requested.connect(lambda: self.guarded(self.take_revised_description))
        self.settings_dialog = panel
        panel.show()

    def icons_panel(self):
        """Project > Icons…: the window onto the icon library. Not modal; an older one is closed and dropped first (a closed panel is never reused)."""
        project = self.need_project()
        old = getattr(self, 'icons_window', None)
        self.icons_window = None
        if old is not None:
            old.close()
            old.deleteLater()
        panel = IconsPanel(project, self)
        panel.add_requested.connect(lambda paths: self.guarded(functools.partial(self.icons_added, paths)))
        self.icons_window = panel
        panel.show()

    def icons_added(self, paths):
        """Files dropped on the Icons panel: each goes to its own folder by type (the ONE drop path, which asks before replacing one); the panel shows the folder again."""
        for path in paths:
            self.drop_asset(path)
        if getattr(self, 'icons_window', None) is not None:
            self.icons_window.show_folder()

    def revise_description(self, text):
        """Z 2.20.25 (Luis): Revise using AI: on the press, the description goes to the chatbot (typed into its box and sent). The answer comes back only when the person presses Take the answer."""
        if self.chatbot_panel is None:
            self.say('Revise using AI: the chatbot has no tab open. Open the Chatbot tab, then press the button again.')
            self.show_toast('Open the Chatbot tab first.')
            return
        auto = bool(getattr(self.settings_dialog, 'description_auto', False))
        self.chatbot_panel.type_and_send(core.revise_words(text, auto, core.project_name(self.project)))             # Z 2.20.25.1 (Luis): a thin or scanned description starts a short talk about the project; a written one gets its spelling fixed
        self.chatbot_panel.watch_revised()                                           # Z 2.20.25.2: the page tells when the answer block is there
        self.settings_dialog.revise_sent()
        self.say('Revise using AI: ' + ('the chatbot will talk with you about the project first. ' if auto or len(text) < core.REVISE_THIN else 'the description was sent to the chatbot. ') + 'Press Take the answer when it has given the final text.')

    def revised_is_waiting(self, _result):
        """Z 2.20.25.2 (Luis): the chat page holds a revised block: the Take the answer button turns yellow."""
        if getattr(self, 'settings_dialog', None) is not None and shiboken6.isValid(self.settings_dialog):
            self.settings_dialog.show_answer_waiting()

    def take_revised_description(self):
        """Take the answer: the chat page is read once now (no waiting, no timer) and the newest revised text is shown for the person to accept."""
        if self.chatbot_panel is None:
            self.say('Revise using AI: the chatbot has no tab open.')
            return
        self.chatbot_panel.page.runJavaScript('document.body ? document.body.innerText : ""', self.revised_read)

    def revised_read(self, page_text):
        revised = core.revised_from_page(page_text)
        if not revised:
            self.say('Revise using AI: no revised text was found in the chat yet (the chatbot writes it between BEGIN REVISED and END REVISED). Press Take the answer again when it has answered.')
            self.show_toast('No answer in the chat yet.')
            return
        if getattr(self, 'settings_dialog', None) is not None and self.settings_dialog.show_revised(revised):
            self.use_revised_description(revised)

    def use_revised_description(self, revised):
        """Z 2.20.25.2 (Luis): Use it: the revised text is the project's description now and the README is rewritten right then, with or without Git (the old README goes to the recycle bin)."""
        said = core.use_description(self.project, revised)
        self.say(f'Revise using AI: {said}')
        self.show_toast(said)
        self.note('Project description used; ' + said)
        self.refresh()

    def chatbot_settings(self):
        """Settings > Chatbot settings…: the panel of the primary chatbot and the helpers. Not modal; an older one is closed and dropped first."""
        project = self.need_project()
        old = getattr(self, 'chatbot_settings_dialog', None)
        self.chatbot_settings_dialog = None
        if old is not None:
            old.close()
            old.deleteLater()
        panel = ChatbotSettingsDialog(project, self)
        panel.llm_settings_requested.connect(self.ai_action.trigger)
        panel.llm_models_requested.connect(self.layout_ai_action.trigger)
        panel.saved.connect(lambda: self.guarded(self.chatbot_settings_saved))
        panel.permission_changed.connect(self.zip_permission_changed)
        panel.helper_removed.connect(lambda helper_id: self.guarded(functools.partial(self.forget_helper, helper_id)))
        self.chatbot_settings_dialog = panel
        panel.show()

    def developer_settings(self):
        """Settings > Developer settings…: the license, the primary email and the login emails (the emails are this computer's settings, never a project's). Not modal; an older one is closed first."""
        project = self.need_project()
        old = getattr(self, 'developer_settings_dialog', None)
        self.developer_settings_dialog = None
        if old is not None:
            old.close()
            old.deleteLater()
        panel = DeveloperSettingsDialog(project, self)
        panel.saved.connect(self.developer_settings_saved)
        self.developer_settings_dialog = panel
        panel.show()

    def developer_settings_saved(self):
        """Save in Developer settings: a license sentence (when the license was written) is told like Zygote settings told it."""
        said = self.developer_settings_dialog.license_said
        if said:
            self.say(said)
            self.show_toast(said)
            self.note('License settings saved')
        self.say('Developer settings saved.')

    def chatbot_settings_saved(self):
        """Save in the Chatbot settings panel: the chat addresses, the microphone and the sign-in email are written now; the drop list of the Chatbot shows them."""
        project = self.need_project()
        dialog = self.chatbot_settings_dialog
        if core.clean_path(dialog.folder) != project:
            raise core.ZygoteError('The project changed while the chatbot settings were open. Open Settings > Chatbot settings… again.')
        values = dialog.settings()
        core.set_chatbots(project, values['chatbots'])
        core.set_chatbot_microphone(project, values['microphone'])
        core.set_send_page_lines(project, values['send_page_lines'])
        self.save_primary_name(project, values['primary_name'])
        self.save_helper_entries(project, values)
        if self.chatbot_panel is not None:
            self.chatbot_panel.refresh_chatbot_list()
        dialog.refresh_helpers()
        self.say('Chatbot settings saved.')

    def zip_permission_changed(self):
        """Z 2.19.109: Allow sending ZIP is ONE stored answer (this computer). When a tick of the Chatbot settings or the Always of a chat bar changed it, every chat bar and the open settings show it now."""
        for panel in ([self.chatbot_panel] if self.chatbot_panel is not None else []) + list(self.helper_panels.values()):
            panel.show_zip_state()
        self.auto_install_action.setChecked(core.chatbot_auto_install(self.project))          # Z 2.19.126.20: Auto install is one stored answer: the Zygote menu's tick follows the settings' tick
        dialog = getattr(self, 'chatbot_settings_dialog', None)
        if dialog is not None:
            dialog.refresh_allow_boxes()

    def save_primary_name(self, project, text):
        """Z 2.19.107.1: the name field of the primary in the Chatbot settings: the same path as renaming its tab in place (an empty field changes nothing)."""
        if not text or core.helper_full_name(text) == core.primary_name(project):
            return
        if self.chatbot_panel is not None:
            self.helper_renamed(self.chatbot_panel, text)
        else:
            core.set_primary_name(project, text)

    def forget_helper(self, helper_id):
        """A trash can of the Chatbot settings, confirmed: the helper's tab or window ends, its record goes (acts at once, no Save)."""
        project = self.need_project()
        panel = self.helper_panels.get(helper_id)
        self.end_chat(helper_id, panel)
        if self.chatbot_panel is not None:
            self.chatbot_panel.refresh_chatbot_list()
        self.say('Chatbot helper deleted.')

    def save_helper_entries(self, project, values):
        """Z 2.19.99: the helper entries of the Chatbot settings panel are written, each into its own record only: its name, its AI's site, its chat address and the address it last used on each AI.
        A new entry becomes a saved helper; a deleted one is removed (its tab or window ends first). An open helper keeps the page it shows until it is opened again."""
        for one in values['helpers']:
            fields = {'url': one['url'], 'chatbot': one['ai'], 'threads': one['memory'], 'color': one['color']}
            if one['id'] is None:
                made = core.add_helper(project, one['ai'], color=one['color'], name=one['name'])
                core.update_helper(project, made['id'], **fields)
                if self.chatbot_panel is not None and self.chatbot_panel.url:
                    self.open_helper(made['id'], True)               # Z 2.19.123: a helper made in the Chatbot settings shows its tab at OK
                    if made['id'] in self.helper_panels:
                        self.show_helper(self.helper_panels[made['id']])      # Z 2.19.123.3: and comes to the front with focus
                else:
                    self.say(f'Helper {one["name"]} is saved. Its tab shows when the main chatbot is open.')
                continue
            record = core.helper_record(project, one['id'])
            if record is None:
                continue
            core.update_helper(project, one['id'], **fields)
            panel = self.helper_panels.get(one['id'])
            if panel is not None and record['color'] != one['color']:
                self.bottom_tabs.set_color(panel, one['color'])                # an open helper takes its new color at once
            if core.helper_full_name(record['name']) != one['name']:
                panel = self.helper_panels.get(one['id'])
                if panel is not None:
                    self.helper_renamed(panel, one['name'])
                else:
                    core.update_helper(project, one['id'], name=one['name'])

    def settings_values(self):
        dialog = self.settings_dialog
        if core.clean_path(dialog.folder) != self.project:
            raise core.ZygoteError('The project changed while the settings panel was open. Open Settings > Project settings… again.')
        return dialog.settings()

    def show_info(self, text):
        """A plain information box (nothing failed; something cannot be done and why). Tests replace this."""
        QMessageBox.information(self, 'Zygote', text)

    def ask_rename(self, project, name, problem):
        """The question before a project gets a new name: the new name, with ONE box 'Change folder name' (ticked; not ticked and not usable when the folder cannot take the
        name). Returns whether the folder is renamed too, or None for Cancel. Tests replace this."""
        box = QMessageBox(self)
        box.setWindowTitle('Zygote')
        box.setIcon(QMessageBox.Question)
        box.setText(f'Change the project name to "{name}"?\n\nWith the box ticked the project\'s folder is renamed to match and its shortcut is made again; the project stays open under the new name.'
                    + (f'\n\nThe folder keeps its name: {problem[1]}' if problem else ''))
        folder_box = QCheckBox('Change folder name')
        folder_box.setChecked(problem is None)
        folder_box.setEnabled(problem is None)
        box.setCheckBox(folder_box)
        box.setStandardButtons(QMessageBox.Ok | QMessageBox.Cancel)
        return folder_box.isChecked() if box.exec() == QMessageBox.Ok else None

    def settings_saved(self):
        """Save button: write the values now; the panel stays open. A NEW project name is asked about first: a name already used by a folder beside the project is told (nothing changes),
        else one question with the box 'Change folder name' (ticked), and Cancel changes nothing."""
        values = self.settings_values()
        project = self.need_project()
        if values['name'] != core.project_name(project):
            problem = core.folder_rename_problem(project, values['name']) if values['name'] != project.name else None
            if problem and problem[0] == 'used':
                self.settings_dialog.error.setText(problem[1])
                self.show_info(problem[1])
                return
            rename = self.ask_rename(project, values['name'], problem)
            if rename is None:
                self.say('Cancelled: the project name is not changed.')
                return
            values['rename'] = rename and values['name'] != project.name
        self.apply_settings(values)
        self.settings_dialog.say_saved('Saved.')

    def move_to_renamed_folder(self, project, name):
        """The open project's folder gets a new name (the ONE path: Project settings and Project > Rename project): the folder is released, renamed, and the window follows it. Returns the new folder."""
        self.release_folder()
        try:
            new = core.rename_folder(project, name)
        finally:
            self.build_models()
        self.say(f'Renamed the folder to {new}')
        self.project = new                                    # the same project under its new folder name: what attach keeps of the project being left goes to the new place, never back into the old folder name
        self.attach(new)
        self.hold_instance(core.clean_path(new))              # the folder has a new name: so does the single-instance name
        if getattr(self, 'settings_dialog', None) is not None:
            self.settings_dialog.folder = new
        return new

    def apply_settings(self, answer):
        """Change the open project's name (and optionally its folder name), its debug box and the runner, entry point and arguments of both modes."""
        project = self.need_project()
        name = answer['name']
        beside = project.parent / core.launcher_name(project)            # the copy of the launcher beside the folder, by the name the project has now
        renamed = False
        if answer['rename'] and name != project.name:
            renamed = True
            project = self.move_to_renamed_folder(project, name)
        core.set_project_name(project, name)
        for mode in core.RUN_MODES:
            run = answer['runs'][mode]
            core.set_run_settings(project, mode, run['runner'], run['entry'], run['args'])
        languages.set_language(project, answer['language'])                  # Z 2.19.126.23: the language, the output file runner and the history of entry points / arguments
        core.set_output_settings(project, answer['output']['runner'], answer['output']['open_by_association'])
        core.remember_run(project, answer['runs']['runtime']['entry'], {mode: answer['runs'][mode]['args'] for mode in core.RUN_MODES})
        core.set_program_icon(project, answer['icon'])
        core.set_file_icon(project, answer['file_icon'])
        core.set_project_description(project, answer['description'], answer['description_auto'])      # Z 2.20.25
        QPixmapCache.clear()                                      # a replaced icon file must be read again
        self.show_program_icon()
        core.set_run_mode(project, answer['mode'])
        self.refresh()
        shown = '; '.join(f'{mode}: {core.command_text(**core.run_settings(project, mode))}' for mode in core.RUN_MODES)
        self.say(f'Project name is now "{name}"; Run uses the {answer["mode"]} settings; {shown}')
        self.stamp_shortcut()
        if renamed:
            line = core.refresh_beside_shortcut(beside, project)             # the folder has a new name: a launcher copy beside it is made again
            if line:
                self.say(line)
                self.show_toast(line)

    def run_project(self, normal=False):
        """Run: the entry point, else a real RUN.bat. With nothing to run yet the same Project settings panel opens.
        Every run goes through the Console tab inside Zygote (Zygote is the harness), unless "External console output" is ticked in
        the Debug menu: then it opens a console window that stays open after the program ends. normal=True (the header icon): always the
        Runtime settings, always in the Console tab."""
        project = self.need_project()
        mode = 'runtime' if normal else core.current_mode(project)
        external = False                                                                    # Run is always the Console tab, whatever "Show external console output" says
        kind, what = core.run_choice(project, mode)
        if kind == 'panel':
            self.say(f'Nothing to run yet: {what}. Set the entry point in this panel, then press Run again.')
            self.project_settings()
            return
        if kind == 'entry' and mode == 'debug' and not normal and not external and self.debugger.can_debug():
            self.guarded(functools.partial(self.run_marked, 'debug', self.debugger.press, 'continue'))                  # Run debug and Continue are ONE path: the debugger of the language bundle
            return
        if kind == 'entry':
            self.offer_other_mode(project, mode)
            saved = core.run_settings(project, mode)
            if saved['runner']:
                command, why = core.entry_command_why(project, mode)
                self.say(f'Run command ({mode}), one word each: ' + ' | '.join(repr(word) for word in command))        # Z 2.20.25.41 (Luis): the exact words, so a stray quote shows at once
                self.say(f'Runner {Path(command[0]).name} chosen from {why}: {command[0]}')
                self.start_program(command, f'{mode}: {" ".join(command)}', external, f'Running {Path(saved["entry"]).name}. Any console output is on the Console tab.')
                return
            if self.ask_set_runner():                                                         # Z 2.19.126.24: no runner: nothing runs; the person is asked to set one, and the button opens Project settings
                self.project_settings()
            return
        self.launch(what, external)                                                       # a .bat in the Console tab; any other file goes to Windows

    def ask_set_runner(self):
        """Run with no runner: the short question (words in data/ui_texts.json). True when the person pressed the button that opens Project settings. Tests replace this."""
        texts = core.ui_texts()
        box = QMessageBox(QMessageBox.Information, 'Zygote \u2014 run', texts['no_runner_text'], QMessageBox.NoButton, self)
        settings = box.addButton(texts['no_runner_button'], QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        return box.clickedButton() is settings

    def language_editor(self, language='', block=''):
        """The language editor (the Language… button of Project settings): not modal. One at a time: an open one is raised and shown the language asked for (it asks about unsaved changes
        itself); after a closed one, a new one is made. A save reloads the runner list of an open Project settings."""
        project = self.need_project()
        old = getattr(self, 'language_editor_window', None)
        if old is not None and old.isVisible():
            if language:
                old.language_box.setCurrentIndex(max(0, old.language_box.findData(language)))
            editor = old
        else:
            editor = LanguageEditor(project, language, self)
            editor.saved.connect(self.language_saved)
            self.language_editor_window = editor
            editor.show()
        if block:
            editor.show_block(block)
        editor.raise_()
        editor.activateWindow()
        return editor

    def language_saved(self, name):
        """A language file was saved in the editor: an open Project settings shows its new list at once (an event of the save: no timer, no folder watching)."""
        panel = getattr(self, 'settings_dialog', None)
        if panel is not None and panel.isVisible():
            panel.reload_languages()
        self.say(f'Language {name} saved.')

    def offer_other_mode(self, project, mode):
        """This mode's runner (or arguments) is empty while the other mode's is filled in: ask once whether to use the other mode's. Yes copies them into this mode's saved settings (they are
        this mode's from then on; to change them the person opens the settings). No: this run goes ahead as it is and nothing is saved. Returns the values copied ({} when none)."""
        values = core.other_mode_values(project, mode)
        if not values:
            return {}
        if not self.ask_use_other_mode(mode, core.other_mode(mode), values):
            return {}
        core.use_other_mode(project, mode, values)
        self.say(f'The {mode} settings now use the {core.other_mode(mode)} ones: ' + ', '.join(f'{field}: {text}' for field, text in values.items()))
        return values

    def ask_use_other_mode(self, mode, other, values):
        """The question of offer_other_mode. Tests replace this."""
        names = {'runner': 'runner', 'args': 'command line arguments'}
        what = ' and '.join(names[field] for field in values)
        shown = '\n'.join(f'{names[field]}: {text}' for field, text in values.items())
        box = QMessageBox(QMessageBox.Question, 'Zygote \u2014 run', f'Your {mode.capitalize()} {what} {"is" if len(values) == 1 else "are"} empty.\n\nUse the {other.capitalize()} ones?\n\n{shown}',
                          QMessageBox.Yes | QMessageBox.No, self)
        box.setDefaultButton(QMessageBox.Yes)
        return box.exec() == QMessageBox.Yes

    def run_as_product_with(self, paths):
        """Files dropped on the icon: the same run, with these files as the arguments instead of the saved ones (this run only; nothing is saved)."""
        project = self.need_project()
        kind, what = core.run_choice(project, 'runtime')
        if kind != 'entry':
            raise core.ZygoteError('Dropping files on the icon needs an entry point: set it in Settings > Project settings…')
        self.run_as_product(core.arguments_for(project, paths))

    def run_as_product(self, args=None):
        """The icon at the right of the bar: run the project the way its finished program would run, outside Zygote's Console, with the Runtime settings'
        runner (a command line window opens only when that runner is one). "Show external console output" ticked: the console that stays open.
        One process per press, started by this button. args: arguments for this run only, instead of the saved ones (files dropped on the icon)."""
        project = self.need_project()
        kind, what = core.run_choice(project, 'runtime')
        if kind == 'panel':
            self.say(f'Nothing to run yet: {what}. Set the entry point in this panel, then press Run again.')
            self.project_settings()
            return
        command = core.entry_command(project, 'runtime', args) if kind == 'entry' else None
        if core.external_console(project):
            words = command or [str(project / (core.run_settings(project, 'runtime')['entry'] if kind == 'entry' else what).replace('\\', '/'))] + (core.split_words(args) if args else [])
            if core.open_external_console(words, project) is None:
                self.say('External console: this system has no terminal Zygote knows (x-terminal-emulator, gnome-terminal, konsole, xterm); nothing was started.')
                return
            self.say(f'Started as a product, in an external console that stays open ({" ".join(words)})')
        elif kind == 'entry':
            self.say(f'Started as a product ({core.run_entry_command(project, "runtime", args)})' + (' with the dropped files' if args is not None else ''))
        else:
            core.launch(project, what.replace('/', '\\'), debug=False)
            self.say(f'Started as a product: {what}')
    def start_program(self, command, label, external, shown=None):
        """One program: in a kept-open external console when asked and one exists, else in the Console tab."""
        if external:
            shown = core.open_external_console(command, self.need_project())
            if shown is not None:
                self.say(f'Started in an external console ({label})')
                return
            self.say('External console: this system has no terminal Zygote knows (x-terminal-emulator, gnome-terminal, konsole, xterm); running in the Console tab instead.')
        if Path(command[0]).stem.lower().startswith('pythonw'):
            self.say('Console: this runner (pythonw) has no output, so there is nothing to capture.')
        self.run_in_console(command, label, shown)

    def note(self, what, drop=None):
        """One line in the project's history (app_tree\\notes); `drop` = what a dropped ZIP did, kept with it for the history window. A problem is shown and logged; the work goes on."""
        try:
            core.record_event(self.project, what, drop)
        except core.ZygoteError as error:
            self.say(f'History not written: {error}')
            self.show_error(f'History not written:\n{error}')

    def note_open(self):
        try:
            line = core.note_tool_version(self.project)
        except core.ZygoteError as error:
            self.say(f'History not written: {error}')
            self.show_error(f'History not written:\n{error}')
            return
        if line:
            self.say(f'History: {line}')

    def show_history(self):
        project = self.need_project()
        history = core.load_history(project)
        if not history and not core.list_snapshots(project) and not core.load_core_history(project):
            raise core.ZygoteError('This project has no history yet. It starts when the project is opened with a .zygote folder in it.')
        self.help_window = HistoryWindow(f'{core.project_name(project)} — project history', history or {}, project, self)
        self.help_window.revert_requested.connect(self.revert_pressed)
        self.help_window.core_revert_requested.connect(self.revert_core_pressed)
        self.help_window.delete_requested.connect(self.delete_snapshots_pressed)
        self.help_window.archived.connect(self.archive_done)
        self.help_window.show()

    def show_tests(self):
        project = self.need_project()
        self.tests_dialog = TestsDialog(project, self)
        self.tests_dialog.show()


    def notice(self, text):
        """A short message with an OK. Tests replace this."""
        QMessageBox.information(self, 'Zygote', text)

    def ask_rebuild(self, items):
        """The Rebuild panel. Returns the ticked keys, or None when it was cancelled. Tests replace this."""
        dialog = RebuildDialog(items, self)
        return dialog.keys() if dialog.exec() == QDialog.Accepted else None

    def rebuild_project(self):
        """Project > Remake launchers…: the health check first (nothing is changed), then exactly what the person ticked. A compile can take minutes the first time."""
        project = self.need_project()
        rebuild = Rebuild(project)
        keys = self.ask_rebuild(rebuild.health())
        if keys is None:
            self.say('Remake cancelled.')
            return
        self.say('Remaking: ' + (', '.join(keys) if keys else 'nothing ticked') + '…')
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            lines = rebuild.run(keys)
        finally:
            QApplication.restoreOverrideCursor()
        for line in lines:
            self.say_rebuild(line)
        self.reload_views()                                       # the Workbench draws the new launcher icon at once

    def stamp_shortcut(self, toast=True):
        """Put this project's launcher at its root (<project>_Zide.lnk) and its Zygote shortcut in .zygote\\user. A failure is shown; the project stays open.
        True when a shortcut was missing or held another place (the project was moved, renamed or came from a ZIP): it is made again and a toast says
        "Shortcuts updated" (a healthy shortcut says nothing)."""
        try:
            wrong = core.shortcuts_wrong(self.project)
            self.say(f'Launcher ready: {core.make_launcher(self.project)}')
            for link in core.create_shortcut(self.project, core.project_name(self.project)):
                self.say(f'Shortcut stamped: {link}')
        except core.ZygoteError as error:
            self.say(f'Launcher or shortcut not made: {error}')
            self.show_error(f'The project is open, but the launcher or shortcut was not made:\n{error}')
            return False
        if wrong:
            self.say(f'Shortcuts updated (were missing or held another place): {", ".join(wrong)}')
            if toast:
                self.show_toast('Shortcuts updated')
        return bool(wrong)

    # ---- actions ---------------------------------------------------------------------------------------------
    def browse(self, path):
        """Show a folder in the icon view and name it in the title bar above it. A folder not read yet shows the busy cursor until it is in;
        the scout reads the person's own folders ahead (never .zygote unless the person is already inside it)."""
        self.hide_handoff_bubble()                              # the handoff bubble belongs to the folder it was shown in
        self.remember_folder(path)
        self.read_ahead(path)
        self.show_in_views(self.icon_model.setRootPath(str(path)))
        self.show_title(path)
        self.show_location(path)
        self.follow_in_tree(path)
        self.zip_view_settings(path)
        self.follow_handoff()                                   # Z 2.19.94: a waiting handoff's bubble goes with its file, wherever the view shows it

    def show_location(self, path):
        """The LOCATION line names the folder the folder view shows: the place in the workbench, or (tick) the whole path. Its tip is always the whole path."""
        self.location_folder = path
        crumbs = core.location_crumbs(self.project, path, self.path_label.is_absolute())
        if crumbs is None:
            self.path_label.show_place(core.location_words(self.project, path, self.path_label.is_absolute()), str(path))
            return
        self.path_label.show_crumbs(crumbs, str(path), Theme.text_color('title_text'), Theme.colors()['warning'])      # Z 2.20.10: root in the title's colour, the names yellowish: each one takes the folder view there

    def location_clicked(self, folder):
        """A name of the Location line was pressed: the folder view goes there (the same browse the tree and the breadcrumb use)."""
        self.browse(Path(folder))

    def location_tick_changed(self, on):
        core.set_location_absolute(on)
        self.show_location(self.location_folder if self.location_folder is not None else self.project)

    def follow_in_tree(self, path):
        """The workbench tree follows the folder view: the folder shown is the one selected (Z 2.19.126.43)."""
        if self.project is not None and self.tree_proxy is not None and core.project_relative(self.project, path) is not None:
            self.select_in_tree(path)

    def remember_folder(self, path):
        """The folder on screen goes into the Back history when another one is shown (the same folder twice is one step)."""
        shown = self.shown_folder()
        if shown and core.clean_path(shown) != core.clean_path(path) and not self.going_back:
            self.folder_history.append(shown)
            del self.folder_history[:-50]
        self.back_button.setEnabled(bool(self.folder_history))

    def go_back(self):
        """The Back button: the folder shown before this one."""
        while self.folder_history:
            folder = self.folder_history.pop()
            if Path(folder).is_dir() and (self.project is None or core.project_relative(self.project, folder) is not None):
                self.going_back = True
                try:
                    self.browse(folder)
                finally:
                    self.going_back = False
                break
        self.back_button.setEnabled(bool(self.folder_history))

    def zip_view_settings(self, path):
        """The zip folder (snapshots, undo files, ZIPs) opens as a list with the newest first, so the old ones sit at the bottom and can be selected and thrown away
        together. Leaving it puts the sort and the view back the way they were."""
        in_zip = self.project is not None and core.clean_path(path) == core.clean_path(self.project) / 'zip'
        if in_zip and self.before_zip is None:
            self.before_zip = (self.sort_box.currentIndex(), self.view_box.currentIndex())
        if in_zip:
            self.sort_box.setCurrentIndex(self.sort_box.findText('Sort: Date modified (newest first)'))
            self.view_box.setCurrentIndex(1)
        elif self.before_zip is not None:
            self.sort_box.setCurrentIndex(self.before_zip[0])
            self.view_box.setCurrentIndex(self.before_zip[1])
            self.before_zip = None

    def show_folder(self, index):
        if self.tree_proxy is not None and index.model() is self.tree_proxy:
            index = self.tree_proxy.mapToSource(index)
        self.browse(self.tree_model.filePath(index))

    def show_computer_folder(self, index):
        self.browse(self.computer_model.filePath(index))

    def shown_folder(self):
        """The folder the folder view shows now ('' when it shows the drives)."""
        return self.icon_model.filePath(self.icons.rootIndex()) if self.icons.rootIndex().isValid() else ''

    def open_folder(self):
        folder = self.shown_folder()
        core.open_folder(folder)
        self.say(f'Showed {folder} in the file manager')

    def press_cli(self, kind, admin):
        self.guarded(functools.partial(self.open_cli, kind, admin))

    def open_cli(self, kind, admin):
        folder = self.shown_folder()
        if not core.open_cli(kind, folder, admin):             # the person pressed No in the Windows permission window: silent, unless the external console box is ticked
            if core.external_console(self.project):
                self.say('External console is on: the administrator permission window was cancelled; nothing was started')
            return
        self.say(f'Opened {"PowerShell" if kind == "powershell" else "Command Prompt"}{" as administrator" if admin else ""} in {folder}')

    def show_zygote_help(self):
        self.help_window = HelpWindow.html_page('Zygote help', core.read_help(core.zygote_help_path()), self)
        self.help_window.show()

    def show_project_help(self):
        if self.project is None:
            raise core.ZygoteError('No project is open. Open a project first (Project > Open project…).')
        name = core.project_name(self.project)
        path = core.project_help_path(self.project)
        self.help_window = HelpWindow.markdown_page(f'{name} — project help', core.read_help(path), self, editable=(self.project, path))
        self.help_window.show()

    def show_in_views(self, index):
        self.icons.setRootIndex(index)
        self.details.setRootIndex(index)

    def sort_changed(self):
        column, descending = self.sort_box.currentData()
        order = Qt.DescendingOrder if descending else Qt.AscendingOrder
        self.icon_model.sort(column, order)
        self.details.header().setSortIndicator(column, order)

    def view_changed(self):
        self.icon_stack.setCurrentWidget(self.details if self.view_box.currentIndex() == 1 else self.icons)

    def open_item(self, index):
        if self.icon_model.is_bin(index):
            self.guarded(self.show_trash)
            return
        path = self.icon_model.filePath(index)
        self.guarded(lambda: self.open_inside(path) if Path(path).is_dir() else core.open_path(path))      # a folder opens inside Zygote; a file opens in the operating system's program (Z 2.20.9, Luis)

    def open_inside(self, path):
        """A folder opens inside Zygote: the folder view shows it and, when it is in the project, the tree selects it."""
        self.browse(path)
        if self.project is not None and self.tree_proxy is not None and core.project_relative(self.project, path) is not None:
            self.select_in_tree(path)

    def tree_index(self, path):
        """The tree's (proxy) index of a path, made fresh every time: an index kept across a folder being read goes stale and crashed Qt."""
        return self.tree_proxy.mapFromSource(self.tree_model.index(str(path)))

    def select_in_tree(self, path):
        """Select a folder in the project tree. Every folder above it is opened FIRST, one at a time, each index taken fresh: opening a folder
        can read it and change the rows at once, and selecting with an index taken before that crashed Qt (opening app_tree\\assets)."""
        path = Path(path)
        self.open_tree_above(path)
        index = self.tree_index(path)
        if index.isValid():
            self.tree.setCurrentIndex(index)
            self.tree.scrollTo(index)

    def open_tree_above(self, path):
        """Open every folder above a path in the project tree, one at a time, each index taken fresh (shared by select_in_tree and MCP)."""
        for folder in reversed([parent for parent in Path(path).parents if core.project_relative(self.project, parent) is not None]):
            above = self.tree_index(folder)
            if above.isValid():
                self.tree.expand(above)

    def set_tree_folder_open(self, folder, opened):
        """Open or close one folder of the project tree (MCP expand / collapse). Folders above it are opened first. Returns False when the tree has no such row."""
        folder = Path(folder)
        if opened:
            self.open_tree_above(folder)
        index = self.tree_index(folder)
        if not index.isValid():
            return False
        if opened:
            self.tree.expand(index)
        else:
            self.tree.collapse(index)
        return True

    def read_ahead(self, path):
        """The folder is about to be shown: the scout reads the person's own folders ahead (never .zygote unless the person is already in it)."""
        if self.project is not None and core.project_relative(self.project, path) is not None:
            self.scout.plan(core.read_ahead_plan(self.project, path))

    def folder_loaded(self, path):
        """A folder of the tree or the folder view was read. The start-up is done when the working space (the project's folder, in the folder
        view and in the tree) is in."""
        if self.project is None or Path(path) != Path(self.project):
            return
        for name, model in (('folder view', self.icon_model), ('project tree', self.tree_model)):
            if name in self.waiting and model.is_loaded(path):
                self.waiting.discard(name)
                self.say(f'Loaded: {name}.')
        if not self.waiting and not self.ready_sent:
            self.ready_sent = True
            self.working_space_ready.emit()

    def still_loading(self):
        """What the start-up still waits for (the Log says it when the splash is dismissed or gives up)."""
        return sorted(self.waiting)

    def trash_paths(self, paths):
        """Throw items away (to .zygote\\user\\trash). The ones that may not be thrown away are named and left where they are."""
        project = self.need_project()
        moved = 0
        full = [(path, core.folder_preview(path)) for path in paths if core.can_trash(project, path) and Path(path).is_dir()]
        full = [one for one in full if one[1][0]]
        if full and not self.ask_trash_full(full):                  # Z 2.19.126.75: the ONE path of every throw-away (drop, menu, bin window): a folder with files in it asks first
            self.say('Nothing was thrown away: the folder with files in it was kept.')
            return 0
        for path in paths:
            if core.can_trash(project, path):
                core.trash_path(project, path)
                moved += 1
            else:
                self.say(f'Not thrown away: {Path(path).name} (the project, .zygote, .git, zip and the launcher stay).')
        if moved:
            self.say(f'{moved} item(s) are in the trash. Open the recycle bin (first item of the folder view) to put them back.')
        for name in self.debugger.close_files([path for path in paths if not Path(path).exists()]):
            self.say(f'Closed the tab of {Path(name).name}: the file was thrown away.')
        self.keep_view(paths)
        self.bin_changed()
        self.handoffs_changed()                                 # Z 2.19.94: a handoff thrown away is cleared: its button hides, its bubble ends
        return moved

    def ask_trash_full(self, full):
        """The guard of a throw-away that holds files: each folder's first five files, then an ellipsis when there are more. No is the default. Tests replace this."""
        lines = []
        for path, (names, more) in full:
            lines.append(f'{Path(path).name}  has files:')
            lines.extend(f'    {name}' for name in names)
            if more:
                lines.append('    \u2026')
        box = QMessageBox(QMessageBox.Warning, 'Throw away a folder with files', 'This folder has files. Do you still want to throw it away?\n\n' + '\n'.join(lines),
                          QMessageBox.Yes | QMessageBox.No, self)
        box.setDefaultButton(QMessageBox.No)
        return box.exec() == QMessageBox.Yes

    def keep_view(self, thrown):
        """The folder in view was thrown away (or one above it): show the nearest folder that is still there, inside the project."""
        if not self.icons.rootIndex().isValid() or self.project is None:
            return
        target = core.fallback_folder(self.icon_model.filePath(self.icons.rootIndex()), [p for p in thrown if core.can_trash(self.project, p)])
        if target is not None:
            self.say(f'The folder in view was thrown away: showing {target.name} instead.')
            self.open_inside(target)

    def bin_changed(self):
        """The trash changed (thrown away, put back, emptied): the views, the bin picture and the open bin window follow at once."""
        if self.trash_window is not None:
            self.trash_window.reload()
        self.refresh_bin()
        self.refresh()

    def refresh_bin(self):
        """The bin row shows paper when the trash holds something, else it looks empty."""
        if self.project is not None:
            self.icon_model.set_bin_full(bool(core.trash_items(self.project)))

    def show_title(self, path):
        """The path above the folder view: the project's name, then each level down to the folder in view; the up arrow follows."""
        if path is None or self.project is None:
            self.folder_title.show_path([('Computer', '')] if path is None else [(Path(path).name or str(path), str(path))])
            self.up_button.setEnabled(path is not None and Path(path).parent != Path(path))
            return
        path = Path(path)
        relative = core.project_relative(self.project, path)
        if relative is None:
            self.folder_title.show_path([(path.name or str(path), str(path))])
            self.up_button.setEnabled(path.parent != path)
            return
        segments = [(self.project.name + ' workbench', str(self.project))]           # the folder you work in is the project's workbench
        for part in Path(relative).parts if str(relative) not in ('', '.') else ():
            segments.append((part, str(Path(segments[-1][1]) / part)))
        self.folder_title.show_path(segments)
        self.up_button.setEnabled(len(segments) > 1)

    def go_up(self):
        current = Path(self.icon_model.filePath(self.icons.rootIndex())) if self.icons.rootIndex().isValid() else None
        if current is not None and current.parent != current:
            self.open_inside(current.parent)

    def show_trash(self):
        """The recycle bin window: not modal, above the main window, one at a time. The folder view's bin row opens it."""
        project = self.need_project()
        if self.trash_window is None or self.trash_window.project != project:
            self.trash_window = TrashWindow(project, self)
            self.trash_window.refused.connect(self.say)
            self.trash_window.changed.connect(self.bin_changed)
            self.trash_window.thrown.connect(lambda paths: self.guarded(functools.partial(self.trash_paths, paths)))
        else:
            self.trash_window.reload()
        self.trash_window.show()
        self.trash_window.raise_()

    def restore_dropped(self, slots):
        """Items dragged out of the bin onto the folder view: they go into the folder in view."""
        project = self.need_project()
        folder = Path(self.icon_model.filePath(self.icons.rootIndex())) if self.icons.rootIndex().isValid() else project
        for slot in slots:
            try:
                self.say(f'Put back in {folder.name}: {core.restore_item(project, slot, folder).name}')
            except core.ZygoteError as error:
                self.say(str(error))
        self.bin_changed()

    def file_menu(self, path):
        """The right-click menu of one item of the folder view: a small operating system. What does not apply is not there (a blue folder has no Copy,
        Rename or Delete; a program has Open and nothing to open it with)."""
        menu = QMenu(self)
        self.find_action(menu, path)
        if Path(path).is_dir():
            self.add_action(menu, 'Open', functools.partial(self.open_inside, path))
            self.add_action(menu, core.file_manager_label(), functools.partial(core.open_path, path))
            self.paste_action(menu, path)
            self.edit_actions(menu, path)
            self.hold_action(menu, path)
            self.zignore_action(menu, path)
            self.trash_action(menu, path)
            return menu
        self.add_action(menu, 'Open', functools.partial(core.open_path, path))      # Z 2.20.9 (Luis): Open = double-click = the program the operating system has for the file ("Open in OS" and "View contents" are retired from files)
        if core.file_extension(path) == '.exe':
            self.trash_action(menu, path)                       # a program is opened, nothing else (no View, no Open with)
            self.cancel_handoff_action(menu, path)
            return menu
        if core.is_text_file(path):
            self.add_action(menu, 'Open as text', functools.partial(self.view_contents, path))
        self.edit_actions(menu, path)
        self.hold_action(menu, path)
        self.trash_action(menu, path)
        self.cancel_handoff_action(menu, path)
        return menu

    def zignore_action(self, menu, folder):
        """Z 2.20.25.13 (Luis): between its own separators, on a folder of the project: 'Keep out of chatbot pushes' puts the .zignore label in it; where it is already there the item says 'Allow in chatbot pushes'."""
        rel = None if self.project is None else core.project_relative(self.project, folder)
        if not rel or core.under(rel, core.DOT) or core.under(rel, '.git'):          # not the project itself, not Zygote's own folder, not Git's
            return
        menu.addSeparator()
        on = core.is_zignored(folder)
        self.add_action(menu, 'Allow in chatbot pushes' if on else 'Keep out of chatbot pushes', functools.partial(self.change_zignore, folder, not on))
        menu.addSeparator()

    def change_zignore(self, folder, on):
        try:
            core.set_zignore(self.need_project(), folder, on)
        except core.ZygoteError as error:
            self.say(str(error))
            return
        self.say(f'{Path(folder).name} is {"kept out of" if on else "allowed in"} chatbot pushes.')
        for model in (self.icon_model, self.tree_model):
            model.forget_icon(str(folder))                      # Z 2.20.25.14: the decoration comes (or goes) at once
            model.reload(str(Path(folder).parent))
        for panel in ([self.chatbot_panel] if self.chatbot_panel is not None else []) + list(self.helper_panels.values()):
            watcher = getattr(panel, 'project_watcher', None)
            if watcher is not None:
                watcher.heard()                                  # Z 2.20.25.14: the push check runs again now (what a ZIP carries has changed)

    def hold_action(self, menu, path):
        """Lock / Unlock, only for what the person works on. A locked item is not replaced by a dropped ZIP (its copy in the ZIP is left out); a locked code file will not get a fix from a ZIP."""
        if self.project is None or not core.can_hold(self.project, path):
            return
        rel = core.project_relative(self.project, path)
        held = core.held_list(self.project)
        if rel in held:
            self.add_action(menu, 'Unlock', functools.partial(self.change_hold, path, False))
        elif core.held_covering(held, rel):
            above = core.held_covering(held, rel)
            self.add_action(menu, f'Locked by the folder {above}', None).setEnabled(False)
        else:
            self.add_action(menu, 'Lock (a dropped ZIP will not replace it)', functools.partial(self.change_hold, path, True))

    def change_hold(self, path, locked):
        project = self.need_project()
        rel = core.hold(project, path) if locked else core.release(project, path)
        held = tuple(core.held_list(project))
        for model in (self.tree_model, self.icon_model):
            model.set_held(held)
        self.say(f'{"Locked" if locked else "Unlocked"}: {rel}' + ('  (a dropped ZIP will not replace it, a fix to it included; Unlock is in the right-click menu)' if locked else ''))

    def menu_paths(self, path):
        """Z 2.20.25.16 (Luis: Cut and Copy on a multiple selection): right-click on an item that is part of a selection of several acts on the whole selection (the same list the keys use), else on that item alone."""
        chosen = [str(one) for one in self.selected_paths(self.current_view())]
        return chosen if len(chosen) > 1 and str(path) in chosen else [path]

    def edit_actions(self, menu, path):
        """Copy and Rename: only for what the person works on."""
        if self.project is not None and core.can_copy(self.project, path):
            menu.addSeparator()
            self.add_action(menu, 'Cut', functools.partial(self.cut_paths, self.menu_paths(path)), 'Ctrl+X').setEnabled(core.can_move(self.project, path))      # Z 2.20.1 (Luis): Cut beside Copy and Paste; grey where the item may not be moved; Z 2.20.5: the keys are shown
            self.add_action(menu, 'Copy', functools.partial(self.copy_paths, self.menu_paths(path)), 'Ctrl+C')
            if core.can_trash(self.project, path):                  # Z 2.19.113: Copy is for every item; Rename only for what the person works on
                self.add_action(menu, 'Rename', functools.partial(self.begin_rename, path))
            self.revert_actions(menu, path)

    def find_action(self, menu, path):
        """Find on a file, a folder or empty space (Z 2.20.5, Luis): a file searches the folder it is in."""
        self.add_action(menu, 'Find\u2026', functools.partial(self.open_find, path))      # Z 2.20.21 (Luis): Find is there in every workbench (Zygote's own too): it needs a folder, not a project
        menu.addSeparator()

    def find_menu(self):
        """File > Find: in the folder the workbench shows; with the drives showing (no folder) it says so."""
        folder = self.shown_folder()
        if not folder:
            self.say('Open a folder first: Find looks inside the folder the workbench shows.')
            return
        self.open_find(folder)

    def open_find(self, path):
        folder = Path(path) if Path(path).is_dir() else Path(path).parent
        window = FindDialog(folder, self.icon_model.file_icon, core.open_path, self)
        window.setAttribute(Qt.WA_DeleteOnClose)
        self.find_windows = [one for one in getattr(self, 'find_windows', []) if one.isVisible()] + [window]
        window.show()
        return window

    def revert_actions(self, menu, path):
        """Z 2.20.5 (Luis): Revert for ONE file of a project under Git (never a folder, never several); Undo revert while the undo folder holds a revert. Reading files only: Git is asked when Revert is pressed."""
        if not Path(path).is_file() or not core.has_git(self.project):
            return
        menu.addSeparator()
        self.add_action(menu, 'Revert (back to the last commit)', functools.partial(self.revert_file_now, path))
        if core.newest_revert_snapshot(self.project):
            self.add_action(menu, 'Undo revert', self.undo_revert)

    def ask_revert(self, path):
        """The guard before a Git revert. True = revert. Tests replace this."""
        self.bring_forward()
        text = f'Revert {Path(path).name}?\n\nIts changes since the last commit are lost. A copy is kept first: Undo revert in the right-click menu brings it back.'
        return QMessageBox.question(self, 'Zygote \u2014 revert this file?', text, QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel) == QMessageBox.Yes

    def revert_file_now(self, path):
        project = self.need_project()
        if not self.ask_revert(path):
            self.say(f'Cancelled: {Path(path).name} was not reverted.')
            return None
        name = git_tools.revert_file(project, path)
        self.say(f'Reverted {Path(path).name} to the last commit (its old content is kept in zip/undo as {name}: right-click > Undo revert).')
        self.show_toast(f'Reverted {Path(path).name}')
        self.reload_views()
        return name

    def undo_revert(self):
        project = self.need_project()
        name = core.newest_revert_snapshot(project)
        if not name:
            raise core.ZygoteError('There is no revert to undo.')
        report = core.revert_project(project, name)
        self.say(f'Undid the revert: {report["restored"]} file restored.')
        self.show_toast('Revert undone')
        self.reload_views()

    def paste_action(self, menu, folder):
        """Paste into a folder: there only when something was copied and the folder is one the person may make things in."""
        if self.can_paste() and self.project is not None and (core.can_create_in(self.project, folder) or (self.clipboard_cut and core.can_move_into(self.project, folder))):
            menu.addSeparator()
            self.add_action(menu, 'Paste', functools.partial(self.paste_into, folder), 'Ctrl+V')

    def folder_menu(self, folder):
        """The right-click menu of empty space in the folder view: New > Folder / Text document / Bitmap image, Paste (grey where the folder is Zygote's own)."""
        menu = QMenu(self)
        self.find_action(menu, folder)
        allowed = self.project is not None and core.can_create_in(self.project, folder)
        pasteable = allowed or (self.project is not None and self.clipboard_cut and core.can_move_into(self.project, folder))
        new_menu = menu.addMenu('New')                           # Z 2.20.9 (Luis): ONE item with a sub-menu (grey where the folder is Zygote's own)
        for kind, label in (('folder', 'Folder'), ('text', 'Text document'), ('bitmap', 'Bitmap image')):
            self.add_action(new_menu, label, functools.partial(self.new_item, folder, kind))
        new_menu.setEnabled(allowed)
        menu.addSeparator()
        self.add_action(menu, 'Paste', functools.partial(self.paste_into, folder), 'Ctrl+V').setEnabled(pasteable and self.can_paste())
        menu.addSeparator()
        self.add_action(menu, 'Refresh', self.reload_views)       # the same as File > Reload: folders, icons and marks are read again
        return menu

    def view_contents(self, path):
        """Open as text (Z 2.20.9, Luis; was View contents): the file opens as a tab in the workbench's own text viewer beside the Console (the same path as dragging it onto the Console), whatever program the OS has for it."""
        self.debugger.open_dropped([path])

    # ---- the workbench as a small operating system: new, copy, paste, rename -------------------------------------
    def new_item(self, folder, kind):
        path = core.new_item(self.need_project(), folder, kind)
        self.say(f'Made {path.name} in {Path(folder).name}. Type its name and press Enter.')
        self.begin_rename(path)

    def cut_paths(self, paths):
        """Z 2.20.1 (Luis): Cut: the green items wait on the clipboard and the next Paste MOVES them (nothing moves until then)."""
        movable = [str(path) for path in paths if self.project is not None and core.can_move(self.project, path)]
        if not movable:
            self.say('Nothing cut: only the green files and folders you work on can be moved.')
            return
        self.copy_paths(movable)
        self.clipboard_cut = True
        self.say(f'Cut {len(movable)} item(s): ' + ', '.join(Path(path).name for path in movable) + '. Right-click a folder or empty space > Paste moves them there.')

    def copy_paths(self, paths):
        copyable = [str(path) for path in paths if self.project is not None and core.can_copy(self.project, path)]
        self.clipboard_cut = False
        self.clipboard_paths = copyable
        self.put_on_system_clipboard(copyable)
        self.say(f'Copied {len(copyable)} item(s): ' + ', '.join(Path(path).name for path in copyable) + '. Right-click a folder or empty space > Paste.' if copyable
                 else 'Nothing copied: the project folder itself cannot be copied.')

    def system_clipboard_paths(self):
        """Z 2.19.126.56 (pin 1698): the files and folders the system clipboard holds (copied in Explorer or in Zygote's own Copy): the paths that exist, in order."""
        mime = QApplication.clipboard().mimeData()
        if mime is None or not mime.hasUrls():
            return []
        return [Path(url.toLocalFile()) for url in mime.urls() if url.isLocalFile() and Path(url.toLocalFile()).exists()]

    def put_on_system_clipboard(self, paths):
        """Copy in the workbench also puts the items on the system clipboard, so Explorer can paste them (files go back and forth in both directions)."""
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
        QApplication.clipboard().setMimeData(mime)

    def can_paste(self):
        return bool(self.clipboard_paths) or bool(self.system_clipboard_paths())

    def paste_into(self, folder):
        outside = self.system_clipboard_paths()
        if outside and not (self.clipboard_paths and [str(path) for path in outside] == list(self.clipboard_paths)):
            self.drop_copy_in(outside, str(folder))                  # copied outside Zygote: the same one question as a drop (names taken: overwrite or make a copy)
            return
        if self.clipboard_cut:                                       # Z 2.20.1: the items were cut: Paste moves them (one path, the one a drop on a folder uses), then the clipboard is empty
            paths = list(self.clipboard_paths)
            if self.move_paths(paths, folder):
                self.clipboard_paths, self.clipboard_cut = [], False
                QApplication.clipboard().clear()
            return
        made = core.copy_into(self.need_project(), self.clipboard_paths, folder)
        self.say(f'Pasted {len(made)} item(s) into {Path(folder).name}: ' + ', '.join(path.name for path in made))
        self.icon_model.reload(str(folder))

    def begin_rename(self, path):
        """Put the name of an item in an editor in the folder view. The item may not be in the rows yet (just made): it waits for its folder to be read."""
        node = self.icon_model.find(path)
        if node is not None and node.kind == 'item' and node.parent is not None and node.parent.loaded:
            QTimer.singleShot(0, self, functools.partial(self.edit_name, str(path)))        # the item is in the rows already (the menu, F2): no reading to wait for
            return
        self.pending_rename = str(path)
        self.icon_model.reload(str(Path(path).parent))

    def current_view(self):
        return self.details if self.view_box.currentIndex() == 1 else self.icons

    def key_cut(self):
        self.cut_paths(self.selected_paths(self.current_view()))

    def key_copy(self):
        self.copy_paths(self.selected_paths(self.current_view()))

    def key_paste(self):
        folder = self.shown_folder()
        if folder:
            self.paste_into(folder)

    def key_delete(self):
        paths = [path for path in self.selected_paths(self.current_view()) if self.project is not None and core.can_trash(self.project, path)]
        if paths:
            self.trash_paths(paths)

    def rename_current(self):
        """F2: rename the one item that is selected in the folder view (the same path as Rename in the menu). Nothing selected, or several: nothing happens."""
        view = self.details if self.view_box.currentIndex() == 1 else self.icons
        rows = {index.row() for index in view.selectionModel().selectedIndexes()}
        indexes = [index for index in view.selectionModel().selectedIndexes() if index.column() == 0]
        if len(rows) == 1 and indexes and self.project is not None and core.can_trash(self.project, self.icon_model.filePath(indexes[0])):
            self.begin_rename(self.icon_model.filePath(indexes[0]))

    def start_pending_rename(self, folder):
        """The folder was read: when it holds the item that waits for its name, select it and open the editor on it."""
        wanted = self.pending_rename
        if wanted is None or Path(wanted).parent != Path(folder):
            return
        node = self.icon_model.find(wanted)
        if node is None or node.kind != 'item':
            return
        self.pending_rename = None
        QTimer.singleShot(0, self, functools.partial(self.edit_name, wanted))        # NOT now: the folder is being rebuilt under this call

    def edit_name(self, path):
        node = self.icon_model.find(path)
        if node is None:
            return
        view = self.details if self.view_box.currentIndex() == 1 else self.icons
        index = self.icon_model.index_of(node)
        view.setCurrentIndex(index)
        view.edit(index)

    def rename_item(self, path, new_name):
        """A name typed in the folder view: the file is renamed (a name that is taken or that Windows refuses is said, nothing changes)."""
        project = self.need_project()
        try:
            target = core.rename_item(project, path, new_name)
        except core.ZygoteError as error:
            self.say(str(error))
            return
        if target != Path(path):
            for name in self.debugger.close_files([path]):
                self.say(f'Closed the tab of {Path(name).name}: the file was renamed. View it again.')
            self.say(f'Renamed {Path(path).name} to {target.name}.')
        self.icon_model.reload(str(Path(path).parent))

    def move_paths(self, paths, folder):
        """Green files and folders dropped on a folder are moved into it. Nothing is replaced; a refusal names the item and nothing moves."""
        project = self.need_project()
        try:
            made = core.move_into(project, paths, folder)
        except core.ZygoteError as error:
            self.say(str(error))
            return []
        if made:
            for name in self.debugger.close_files(paths):
                self.say(f'Closed the tab of {Path(name).name}: the file was moved. View it again.')
            self.say(f'Moved {len(made)} item(s) into {Path(folder).name}.')
        for place in {str(Path(path).parent) for path in paths} | {str(folder)}:
            self.icon_model.reload(place)
        return made

    def move_up(self, paths):
        """Green items dropped on the up button: moved into the folder above the one in view."""
        current = Path(self.icon_model.filePath(self.icons.rootIndex())) if self.icons.rootIndex().isValid() else None
        if current is None or current.parent == current:
            return []
        return self.move_paths(paths, str(current.parent))

    def cancel_handoff_action(self, menu, path):
        """Z 2.19.107: under 'Delete (to the trash)' on the waiting handoff file: 'Cancel handoff' (the person does not want to give it; the bubble goes). The file stays in the handoffs folder."""
        for panel in (([self.chatbot_panel] if self.chatbot_panel is not None else []) + list(self.helper_panels.values())) if self.project is not None else []:
            waiting = core.handoff_pending(self.project, panel.helper)
            if waiting is not None and core.clean_path(path) == core.clean_path(waiting):          # (the same file, however the path is written)
                self.add_action(menu, core.chatbot_texts()['cancel_handoff'], functools.partial(self.clear_handoff_of, panel))

    def trash_action(self, menu, path):
        """Delete (to the trash) for the items that may be thrown away: never the sacred or system ones."""
        if self.project is not None and core.can_trash(self.project, path):
            menu.addSeparator()
            self.add_action(menu, 'Delete (to the trash)', functools.partial(self.trash_paths, [path]), 'Del')

    def bin_menu(self):
        """The right-click menu of the recycle bin row: it opens the bin; nothing in it throws anything away."""
        menu = QMenu(self)
        self.add_action(menu, 'Open', self.show_trash)
        self.add_action(menu, core.file_manager_label(), self.open_trash_folder)
        menu.addSeparator()
        count = len(core.trash_items(self.project)) if self.project is not None else 0
        self.add_action(menu, 'Empty trash…', self.empty_trash_all).setEnabled(count > 0)
        return menu

    def ask_empty_trash(self, count):
        """The guard of Empty trash: how many go for good, that it cannot be undone, and No is the default. Tests replace this."""
        box = QMessageBox(QMessageBox.Warning, 'Empty the trash',
                          f'Are you sure you want to empty the trash?\n\n{count} item(s) will be deleted for good. This cannot be undone.',
                          QMessageBox.Yes | QMessageBox.No, self)
        box.setDefaultButton(QMessageBox.No)
        return box.exec() == QMessageBox.Yes

    def empty_trash_all(self):
        """Right-click on the recycle bin > Empty trash: everything in the bin, after the guard."""
        project = self.need_project()
        count = len(core.trash_items(project))
        if not count:
            self.say('The trash is empty already.')
            return
        if not self.ask_empty_trash(count):
            self.say('Empty trash: cancelled, nothing was deleted.')
            return
        gone = core.empty_trash(project)
        self.say(f'Empty trash: {gone} item(s) deleted for good.')
        self.bin_changed()

    def open_trash_folder(self):
        folder = core.trash_folder(self.need_project())
        if not folder.is_dir():
            self.say('The trash folder does not exist yet: nothing was thrown away.')
            return
        core.open_path(folder)

    def selection_menu(self, paths):
        """The right-click menu when several items are selected: what can be done to all of them at once."""
        menu = QMenu(self)
        throwable = [path for path in paths if self.project is not None and core.can_trash(self.project, path)]
        copyable = [path for path in paths if self.project is not None and core.can_copy(self.project, path)]      # Z 2.19.113: Copy is for every item
        if copyable:
            self.add_action(menu, f'Copy {len(copyable)} items', functools.partial(self.copy_paths, copyable))
        if throwable:
            menu.addSeparator()
            self.add_action(menu, f'Delete {len(throwable)} items (to the trash)', functools.partial(self.trash_paths, throwable))
        elif not copyable:
            self.add_action(menu, 'These items cannot be thrown away').setEnabled(False)
        return menu

    def selected_paths(self, view):
        """The items selected in a folder view (the recycle bin and the loading row are not items)."""
        model = self.icon_model
        return sorted({model.filePath(index) for index in view.selectionModel().selectedIndexes() if model.node(index).kind == 'item'})

    def menu_for(self, view, position):
        """The right-click menu of the row under the cursor (of the whole selection when that row is part of it), never of the folder in view.
        Empty space has the menu of the folder in view (New, Paste); the loading row and the drives list have none."""
        index = view.indexAt(position)
        if not index.isValid():
            folder = self.shown_folder()
            return self.folder_menu(folder) if folder else None
        model = self.icon_model
        if model.is_bin(index):
            return self.bin_menu()
        if model.node(index).kind != 'item':
            return None
        paths = self.selected_paths(view)
        if len(paths) > 1 and model.filePath(index) in paths:
            return self.selection_menu(paths)
        return self.file_menu(model.filePath(index))

    def show_file_menu(self, view, position):
        menu = self.menu_for(view, position)
        if menu is not None:
            menu.exec(view.viewport().mapToGlobal(position))

    def show_icons_menu(self, position):
        self.guarded(lambda: self.show_file_menu(self.icons, position))

    def show_details_menu(self, position):
        self.guarded(lambda: self.show_file_menu(self.details, position))

    def tools_settings(self):
        """Z 2.19.126.94 (Luis): Command settings is NOT modal: one window beside Zygote; pressed again, the open one comes forward. Save (and Save and close) reads the Commands menu again."""
        old = getattr(self, 'tools_dialog', None)
        if old is not None and old.isVisible():
            old.raise_()
            old.activateWindow()
            return
        dialog = ToolsDialog(core.associations(), self, project=getattr(self, 'project', None))
        dialog.saved.connect(lambda: self.tools_saved(dialog))
        self.tools_dialog = dialog
        dialog.show()

    def tools_saved(self, dialog):
        self.rebuild_tools_menu()
        self.say(f'Tools saved: {len(dialog.values())} file types, {len(dialog.command_values())} command line tools')
        for name in dialog.dropped:
            self.say(f'Tool row "{name}" had no command and was dropped.')
        if dialog.named_from_command:
            self.show_toast('No menu name given: the command is the menu name')

    def rebuild_tools_menu(self):
        """Z 2.19.126.76: the Tools menu, top to bottom: Settings…, a line, the Zygote commands (the files of .zygote/commands, named 'Zygote …'), a line, the project's own commands (the commands folder).
        Read fresh at each open (no timer). A command whose token is empty or points to a wrong place is greyed, and its hover says why (core.command_problem: the same words a press would say)."""
        for action in self.tool_actions:
            self.tools_menu.removeAction(action)
            action.deleteLater()
        self.tool_actions = []
        project = getattr(self, 'project', None)
        zygote = core.zygote_tools(project) if project is not None else []
        lines = [('', tool, '') for tool in core.command_tools()]                 # Z 2.20.2: the command lines of Command settings (tree, cmd...) are in the menu again; they were left out when the JSON commands came
        own = core.folder_tools(project) if project is not None else []
        self.tools_section.setVisible(bool(zygote or lines or own))              # no commands at all: no title either
        groups = [(zygote, core.ZYGOTE_COMMANDS_FOLDER), (lines, 'command line'), (own, 'commands')]
        shown = False
        for entries, folder_word in groups:                                      # ONE path for every command: the same item, the same grey, the same hover words
            if not entries:
                continue
            if shown:
                self.tool_actions.append(self.tools_menu.addSeparator())
            self.add_tool_actions(entries, folder_word)
            shown = True

    def add_tool_actions(self, entries, folder_word):
        """One menu item for each command file: [(file name, tool or None, problem)]. A broken file is listed greyed with its problem; a command whose token is not good is greyed with the reason."""
        for file_name, tool, problem in entries:
            name = tool['name'] if tool is not None else file_name
            action = QAction(name.replace('&', '&&'), self)
            if tool is None:
                action.setEnabled(False)
                action.setToolTip(f'{folder_word}/{file_name}: {problem}')
            else:
                why = core.command_problem(self.project, tool)
                action.setEnabled(not why)
                copy = '' if why else core.command_copy(self.project, tool['command'])['note']
                action.setToolTip(why or (tool['command'] + (f'\n{copy}' if copy else '')))      # Z 2.20.25.40 (Luis): the hover says which copy it starts
                if not why:
                    action.triggered.connect(lambda _checked=False, one=tool: self.guarded(functools.partial(self.run_command_tool, one)))
            self.tools_menu.addAction(action)
            self.tool_actions.append(action)

    def show_warning(self, text):
        """A warning with one OK button; tests replace this."""
        QMessageBox.warning(self.window_in_use(), 'Zygote \u2014 stopped', text)

    def selected_file(self):
        """The one selected file of the folder views ('' when nothing, or only a folder, is selected)."""
        for view in (self.icons, self.details):
            for path in self.selected_paths(view):
                if Path(path).is_file():
                    return path
        return ''

    def run_command_tool(self, tool, file=None):
        """A press on one command line tool: fill in <file> and <folder>, refuse a delete/move/rename of a protected item, then start ONE process (in the Console tab,
        or in an external console window). The folder it starts in is the project root."""
        project = self.need_project()
        file = self.selected_file() if file is None else file          # MCP may name the file; a press uses the selected one
        self.last_copy_sentence = self.tell_copy(tool)                  # Z 2.20.25.40: which copy this starts (the bridge reads it)
        line = core.command_tool_line(project, tool['command'], file, self.shown_folder() or str(project), optional=tool.get('optional', False))
        danger = core.command_danger(project, line)
        if danger:
            self.say(f'Tool {tool["name"]}: {danger}')
            self.show_warning(danger)
            return False
        if not tool['console']:
            shown = core.open_external_tool(line, project, tool['keep_open'])
            if shown is not None:
                self.say(f'Tool {tool["name"]} started in an external console: {line}')
                return True
            self.say('External console: this system has no terminal Zygote knows; running in the Console tab instead.')
        return self.run_in_console(core.command_shell_words(line), tool['name'])

    def tell_copy(self, tool):
        """Z 2.20.25.40 (Luis): before a command starts, the Log says WHICH copy it starts and its version; a deployed copy that is not the project's version is said in a toast too
        (never silently the old copy). Returns the sentence ('' when the command names no copy). Nothing here stops the command."""
        copy = core.command_copy(self.need_project(), tool['command'])
        if not copy['note']:
            return ''
        sentence = f'Command {tool["name"]} {copy["note"]}.'
        self.say(sentence)
        if copy['older']:
            self.show_toast(f'{tool["name"]}: the deployed copy is {copy["version"] or "without a version"}, the project is {copy["project_version"]}. Press Deploy to update it.')
        return sentence

    # ---- Project > Clone project, Project > Rename project (Z 2.19.126.60) -----------------------------------------------------------------
    def ask_clone(self, project):
        """The clone card: (name, change the file names too) or None. Tests replace this."""
        dialog = NameCardDialog('Zygote — clone project', f'Clone {core.project_name(project)}? It is made beside it, with the name:', renaming.default_clone_name(project), self)
        return dialog.values() if dialog.exec() == QDialog.Accepted else None

    def ask_rename_card(self, project):
        """The rename card: (name, change the file names too) or None. Tests replace this."""
        dialog = NameCardDialog('Zygote — rename project', 'The project\'s new name:', core.project_name(project), self)
        return dialog.values() if dialog.exec() == QDialog.Accepted else None

    def ask_name_changes(self, plan):
        """The list of what the name change would do, shown BEFORE anything is written: True = go on. Tests replace this."""
        box = QMessageBox(self)
        box.setWindowTitle('Zygote — names that will change')
        box.setText(f'{len(plan.renames)} file or folder name(s) and {len(plan.edits)} file(s) with references will change. Nothing else inside any file changes.')
        box.setDetailedText('\n'.join(plan.lines()))
        go = box.addButton('Change them', QMessageBox.AcceptRole)
        box.addButton('Cancel', QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is go

    def clone_project(self):
        """Project > Clone project: a copy beside the parent with its own name (and, when ticked, its file names), opened in its own window. Returns the folder, or None."""
        project = self.need_project()
        answer = self.ask_clone(project)
        if answer is None:
            self.say('Cancelled: no clone made')
            return None
        name, files = answer
        folder = renaming.clone_project(project, name)
        if files:
            plan = renaming.make_plan(folder, core.project_name(project), name)
            if not plan.is_empty():
                if not self.ask_name_changes(plan):
                    shutil.rmtree(folder, ignore_errors=True)
                    self.say('Cancelled: no clone made')
                    return None
                renaming.apply_plan(folder, plan)
        self.say(f'Cloned {core.project_name(project)} as {name}: {folder}')
        self.open_in_own_window(folder)
        return folder

    def rename_project(self):
        """Project > Rename project: the same name-change path as the clone, on the open project: the name, its version's prefix, its folder and (when ticked) the names of its files."""
        project = self.need_project()
        old = core.project_name(project)
        answer = self.ask_rename_card(project)
        if answer is None:
            self.say('Cancelled: the project is not renamed')
            return False
        name, files = answer
        plan = renaming.make_plan(project, old, name) if files else renaming.NamePlan()
        if not plan.is_empty() and not self.ask_name_changes(plan):
            self.say('Cancelled: the project is not renamed')
            return False
        if plan.renames:
            self.release_folder()                                  # nothing holds a file that is renamed
        try:
            renaming.apply_plan(project, plan)
        finally:
            self.build_models()
        core.set_project_name(project, name)
        renaming.rename_version(project, name)
        if name != project.name:
            problem = core.folder_rename_problem(project, name)
            if problem:
                self.say(f'The folder keeps its name: {problem[1]}')
            else:
                project = self.move_to_renamed_folder(project, name)
        self.refresh()
        self.say(f'The project is now called {name}.')
        self.stamp_shortcut()
        return True

    def ask_new_project(self, prefill=None):
        """The Project > New dialog: (parent folder, name, license record) or None. prefill = items dropped on the Zygote icon (they fill the panel; nothing is made until Create project). Tests replace this."""
        inside = self.project is not None and not self.is_blank_session()
        base = core.new_project_base(self.project if inside else self.launch_folder)               # Z 2.20.2 (Luis): next to the open project, or next to the project Zygote was started in; never inside it
        dialog = NewProjectDialog(base, self)
        if prefill:
            dialog.prefill(prefill)
        accepted = dialog.exec() == QDialog.Accepted
        self.new_description = dialog.description.toPlainText().strip() if accepted else ''       # Z 2.20.25 (Luis): the brief description box
        self.new_readme = accepted and dialog.readme.isChecked()                  # Z 2.20.5: the Create README box (read after the project is made)
        self.opening = dialog.open_instead                                # Z 2.20.12: a dropped Zygote project the panel was closed to open
        self.dropped_code = dialog.dropped if accepted else None          # Z 2.19.126.54: the folder dropped on the panel (None when nothing was dropped)
        self.dropped_keep_out = dialog.keep_out() if accepted and isinstance(self.dropped_code, str) else []        # Z 2.20.25.24: root folders ticked to stay out of the chat
        return dialog.values() if accepted else None

    def keep_new_choices(self, folder):
        """The ONE place that keeps what the new-project panel asked for once the project is made: the README box (each commit keeps the README up) and the brief description."""
        if self.new_description:
            core.set_project_description(folder, self.new_description)             # Z 2.20.25 (Luis): the description the person typed is the source of the README's human part
        if self.new_readme:
            core.apply_readme(folder, core.readme_new_text(folder))                # Z 2.20.25.2: the README is made now (nothing waits for a commit), from the description just saved
        else:
            core.set_readme_declined(folder, True)                                 # Z 2.20.25.8: the person unticked Create README: the default does not make one later

    def open_dropped_project(self, folder, own_window):
        """Z 2.20.12 (Luis): the project the person chose to open from the new-project panel opens the way any project does (a window of its own, or this one)."""
        self.say(f'Opening the project you dropped: {folder}')
        if own_window:
            self.open_in_own_window(folder)
        else:
            self.begin_project(folder)
        return folder

    def make_from_panel(self, own_window, prefill=None):
        """The ONE way the new-project panel makes a project (Project > New and the launcher's Create new project): the panel is asked; Cancel makes nothing and changes nothing. Create project
        makes the folder, the license and the README setting, then opens it in a window of its own (own_window) or in this one. Returns the folder or None."""
        answer = self.ask_new_project(prefill)
        if answer is None and self.opening:
            return self.open_dropped_project(self.opening, own_window)
        if answer is None:
            self.say('Cancelled: no project made')
            return None
        parent, name, record = answer
        folder = create_with_splash(parent, name, record, self.dropped_code, self.dropped_keep_out)       # Z 2.20.25.26 (Luis): a splash with a busy bar while the one thread makes it
        self.keep_new_choices(folder)
        self.say(f'Made the project {name}: {folder}')
        self.say_held_git(folder)
        if own_window:
            self.open_in_own_window(folder)
        else:
            self.begin_project(folder)
        return folder

    def new_project(self):
        """Project > New…: with a project open it starts a whole NEW, empty Zygote and returns at once (Z 2.19.126.53; that window asks for the new-project panel FIRST, Z 2.20.8: not the launcher; one
        process per press, no timer). With no project open (a blank window) the panel is asked here and the project opens in this window."""
        if self.project is not None and not self.is_blank_session():
            core.start_blank_zygote()
            self.say('A new Zygote window is opening. Fill in its panel, or close it.')
            return None
        return self.make_from_panel(self.project is not None)

    RELOAD_WAIT_MS = 4000                                      # an external console tells nothing when it ends: Reload waits this long after the press
    FINISHED_WAIT_MS = 1500                                    # in the Console tab: Reload follows the end of the commit by this long (TortoiseGit writes its marks first)

    NO_REPO_TIP = 'This project has no .git folder yet: Git > Create repo makes one.'
    NO_REMOTE_TIP = 'Set a remote in Git > Git settings….'

    def update_git_actions(self):
        """The Git menu follows the project (Z 2.19.45): no .git folder greys out Commit, Push, New branch and Undo (only Create repo and Git settings stay); a repository
        with no remote address greys out Push only; Create repo is greyed when the folder already has a .git. Reads files only, starts no program."""
        project = getattr(self, 'project', None)
        has = project is not None and core.has_git(project)
        remote = has and bool(git_tools.remote_url(project))
        for action, tip in ((self.commit_action, 'Records the changes of the project in Git.'), (self.push_action, 'Sends the recorded changes to the remote.'), (self.pull_action, 'Brings the changes of the remote in.'),
                            (self.resolve_action, 'Opens the Resolve window for the files a merge left in conflict.'), (self.branch_action, 'Makes a new branch and switches to it.'), (self.switch_action, 'Switches the project to another branch.'), (self.git_undo_action, 'Takes back the last Git step.')):
            action.setEnabled(has)
            action.setToolTip(tip if has else self.NO_REPO_TIP)
        if has and not remote:
            self.push_action.setEnabled(False)
            self.push_action.setToolTip(self.NO_REMOTE_TIP)
            self.pull_action.setEnabled(False)
            self.pull_action.setToolTip(self.NO_REMOTE_TIP)
        if hasattr(self, 'message_strip'):
            self.message_strip.set_rest(f'Branch: {core.git_branch(project)}' if has and core.git_branch(project) else '')      # Z 2.20.25.10 (Luis): the branch name under the buttons
        self.create_repo_action.setEnabled(project is not None and not has)
        self.create_repo_action.setToolTip('This project already has a Git folder.' if has else 'Makes a Git repository here (git init).')
        waiting = core.waiting_git_zip(project) if project is not None else None
        self.install_git_action.setEnabled(waiting is not None and not has)
        self.install_git_action.setToolTip(core.chatbot_texts()['git_zip_grey_tip'] if waiting is None else ('This project already has a Git folder.' if has else core.chatbot_texts()['git_zip_tip'].format(name=waiting.name)))
        self.git_settings_action.setEnabled(project is not None)
        self.git_settings_action.setToolTip('The remote address and the program Commit uses.')
        if hasattr(self, 'commit_button'):
            self.commit_button.setEnabled(has)                       # the bar's Commit follows the menu's

    def install_git_zip(self):
        """Git > Install temp/git.zip?: inflate the Git ZIP that waits in temp as the project's .git (loud when it cannot), then ask Delete or Keep. One press, one path (the offer after a pull is the same inflate)."""
        project = self.need_project()
        path = core.waiting_git_zip(project)
        if path is None:
            raise core.ZygoteError(core.chatbot_texts()['git_zip_grey_tip'])
        count = core.restore_git_zip(project, path)
        texts = core.chatbot_texts()
        self.say(texts['git_installed'].format(count=count, name=path.name))
        if self.ask_git_delete(texts['git_keep_ask'].format(place=str(path))):
            path.unlink()
            core.forget_held_git(project)
            self.say(texts['git_deleted'])
        else:
            self.say(texts['git_kept'].format(place=str(path)))
        self.refresh()

    def create_repo(self):
        """Git > Create repo: git init in the project folder (one press, one command). Nothing of the project changes; the first Commit records it."""
        project = self.need_project()
        git_tools.init_repo(project)
        self.say('Repository made here (.git). The first Commit records the project. To push it somewhere, set the remote in Git > Git settings….')
        self.show_toast('Repository made. You now have a .git folder.')
        self.update_git_actions()
        self.schedule_reload(self.FINISHED_WAIT_MS)

    def git_push(self):
        """Git > Push: one git push of the current branch to the remote set in Git settings."""
        project = self.need_project()
        if git_tools.tortoise_available():                           # Z 2.19.126.89 (Luis): Tortoise is preferred, its own window shows everything
            git_tools.start_tortoise(project, 'push')
            self.say(f'Push: TortoiseGit window opened (project: {project}).')
            return
        self.say(f'Pushing … (TortoiseGit not found, command line git: {git_tools.git_path()}, project: {project})')
        QApplication.processEvents()
        self.say_git('push', lambda: git_tools.push(project), 'Pushed.')

    def say_git(self, what, action, done_word):
        """Z 2.19.126.89 (Luis): a git press is never silent. The Log gets git's own words (or that it said nothing) and a toast says it worked or why it did not; a failure is raised after it is said."""
        try:
            text = action()
        except core.ZygoteError as error:
            self.say(f'ERROR: git {what} failed: {error}')
            self.show_toast(f'git {what} failed: {error}', seconds=10)
            raise
        self.say(text or f'git {what} said nothing (exit 0).')
        self.say(done_word)
        self.show_toast(f'git {what}: {done_word}', seconds=5)

    def git_pull(self):
        """Git > Pull: one git pull from the remote set in Git settings; the views are read again after it."""
        project = self.need_project()
        if git_tools.tortoise_available():
            git_tools.start_tortoise(project, 'pull')
            self.say(f'Pull: TortoiseGit window opened (project: {project}).')
            self.schedule_reload(self.FINISHED_WAIT_MS)
            return
        self.say(f'Pulling … (TortoiseGit not found, command line git: {git_tools.git_path()}, project: {project})')
        QApplication.processEvents()
        self.say_git('pull', lambda: git_tools.pull(project), 'Pulled.')
        self.schedule_reload(self.FINISHED_WAIT_MS)

    def git_settings(self):
        """Git > Git settings…: TortoiseGit or the command line git (this computer's choice), and the address the project pushes to (this project's repository)."""
        project = getattr(self, 'project', None)
        has = project is not None and core.has_git(project)
        dialog = GitSettingsDialog(git_tools.program(), self, git_tools.remote_url(project) if has else None)
        if dialog.exec() == QDialog.Accepted:
            git_tools.set_program(dialog.program())
            self.say(f'Git program: {"TortoiseGit" if dialog.program() == "tortoise" else "command line git"}')
            if has and dialog.remote_text() != git_tools.remote_url(project):
                git_tools.set_remote(project, dialog.remote_text())
                self.say(f'Remote address: {dialog.remote_text() or "none"}')
            self.update_git_actions()

    def ask_text(self, title, label):
        """A line of text from the person ('' when cancelled). Tests replace this."""
        text, ok = QInputDialog.getText(self, title, label)
        return text.strip() if ok else ''

    def ask_yes(self, title, text):
        """A yes/no question; tests replace this."""
        return QMessageBox.question(self, title, text) == QMessageBox.Yes

    def git_resolve(self):
        """Git > Resolve conflicts…: one TortoiseGit Resolve window on the project (right-click there: Resolve conflict using HEAD for all files at once). Needs TortoiseGit; nothing starts by itself."""
        project = self.need_project()
        if not core.has_git(project):
            raise core.ZygoteError('There is no .git folder in this project.')
        git_tools.start_tortoise(project, 'resolve')
        self.say('TortoiseGit: Resolve opened. Select all the files, right-click, Resolve conflict using "HEAD" keeps this computer\'s side.')
        self.show_toast('Resolve opened.', seconds=4)

    def new_branch(self):
        """Project > New branch…: TortoiseGit opens its own Create Branch window; the command line asks for a name and switches to the new branch."""
        project = self.need_project()
        if not core.has_git(project):
            raise core.ZygoteError('There is no .git folder in this project.')
        if git_tools.program() == 'tortoise':
            git_tools.start_tortoise(project, 'branch')
            self.say('TortoiseGit: Create Branch opened.')
            return
        name = self.ask_text('New branch', 'Name of the new branch (made from where the project is now, and switched to):')
        if not name:
            return
        git_tools.new_branch(project, name)
        self.say(f'New branch "{name}" made and switched to.')
        self.schedule_reload(self.FINISHED_WAIT_MS)

    def switch_branch(self):
        """Git > Switch branch…: TortoiseGit opens its own Switch/Checkout window; the command line lists the branches and switches to the one picked."""
        project = self.need_project()
        if not core.has_git(project):
            raise core.ZygoteError('There is no .git folder in this project.')
        if git_tools.program() == 'tortoise':
            git_tools.start_tortoise(project, 'switch')
            self.say('TortoiseGit: Switch/Checkout opened.')
            return
        names = git_tools.branches(project)
        current = core.git_branch(project)
        picked, ok = QInputDialog.getItem(self, 'Switch branch', f'Switch to which branch? (now on {current}):', names, max(0, names.index(current)) if current in names else 0, False)
        if not ok or not picked or picked == current:
            return
        git_tools.switch_branch(project, picked)
        self.say(f'Switched to branch "{picked}".')
        self.update_git_actions()
        self.schedule_reload(self.FINISHED_WAIT_MS)

    def undo_git_step(self):
        """Project > Undo last Git step…: says in words what will happen, asks, then goes back one step (command line git; TortoiseGit opens its Reflog window)."""
        project = self.need_project()
        if not core.has_git(project):
            raise core.ZygoteError('There is no .git folder in this project.')
        if git_tools.program() == 'tortoise':
            git_tools.start_tortoise(project, 'reflog')
            self.say('TortoiseGit: Reflog opened (right-click the step to go back to).')
            return
        step = git_tools.last_step(project)
        if not self.ask_yes('Undo last Git step', git_tools.undo_words(step) + '\n\nGo ahead?'):
            return
        git_tools.undo_step(project, step)
        self.say(f'Undone: {step["what"]}')
        self.schedule_reload(self.FINISHED_WAIT_MS)

    def commit_command_line(self, project):
        message = self.ask_text('Commit', 'Commit message (everything in the project folder is committed):')
        if not message:
            self.say('Commit cancelled.')
            return
        self.say(git_tools.commit_all(project, message))
        self.schedule_reload(self.FINISHED_WAIT_MS)

    def commit(self):
        """Commit: COMMIT.bat runs TortoiseGit and waits for it, in a process of its own (never the Console tab: a program running under test is not stopped
        and not touched). Its output goes to the Log, its end is a signal, and the views are read again then (the red marks). With "Show external console
        output" ticked the batch file opens its own console, as before, and the reload waits a few seconds after the press."""
        project = self.need_project()
        self.say(f'Commit pressed in {project.name}.')            # Z 2.19.126.80: the first line of every Commit, so a press is never silent
        if not core.has_git(project):
            raise core.ZygoteError('This project has no .git folder. Use Git > Create repo first.')
        if core.ensure_temp_ignored(project):
            self.say('Commit: the rule /temp/ was added to the project .gitignore (the temp folder is never committed).')
        if git_tools.program() == 'commandline':
            self.commit_command_line(project)
            return
        if core.external_console(project):
            self.launch(core.zrel('bat', 'COMMIT.bat'))
            self.schedule_reload(self.RELOAD_WAIT_MS)
            return
        bat = core.zpath(project, 'bat', 'COMMIT.bat')
        if not bat.exists():
            raise core.ZygoteError(f'{core.zrel("bat", "COMMIT.bat")} not found in {project}. If this project has the older layout, use File > Update project\'s Zygote…')
        if bat.stat().st_size == 0:                                   # Z 2.19.126.81: an empty COMMIT.bat ran and did nothing (76 to 80 shipped it empty): say so, loudly
            raise core.ZygoteError(f'{core.zrel("bat", "COMMIT.bat")} is empty, so Commit has nothing to run. Pull the latest Zygote core (File > Update project\'s Zygote…) to get it back.')
        if self.committer is None:
            self.committer = CommitRunner(self)
            self.committer.line.connect(self.say)
            self.committer.finished.connect(self.commit_finished)
        if not self.committer.start(self.commit_command(bat), project):
            self.say('A commit is still running: finish it first.')
            return
        self.say('Commit started (separate from the Console).')

    @staticmethod
    def commit_command(bat):
        return ['cmd.exe', '/c', str(bat)]

    def commit_finished(self, code):
        self.say(f'Commit program ended (exit code {code if code >= 0 else "unknown"}).')
        self.schedule_reload(self.FINISHED_WAIT_MS)

    def schedule_reload(self, wait=None):
        """After a commit: do what File > Reload does, a few seconds later (a second commit restarts the wait)."""
        wait = self.RELOAD_WAIT_MS if wait is None else wait
        timer = getattr(self, 'reload_timer', None)
        if timer is None:
            timer = self.reload_timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda: self.guarded(self.reload_after_commit))
        timer.start(wait)
        self.say(f'Reload follows in {wait / 1000:g} seconds')

    def reload_after_commit(self):
        if self.project is not None:
            self.reload_views()

    def launch(self, name, external=None):
        """Start a file of the project. A .bat or .cmd runs in the Console tab, or in an external console that stays open when
        "Show external console output" is ticked (external: ask for one or the other). Anything else goes to Windows."""
        project = self.need_project()
        path = project / name.replace('\\', '/')
        if path.suffix.lower() in ('.bat', '.cmd'):
            if not path.exists():
                raise core.ZygoteError(f'{name} not found in {project}')
            external = core.external_console(project) if external is None else external
            self.start_program([str(path)] if external else ['cmd.exe', '/c', str(path)], name, external)      # an external console runs `cmd /k <bat>`
            return
        core.launch(project, name.replace('/', '\\'), debug=False)
        self.say(f'Started {name}')

    # ---- the Console tab (a real terminal; DOCTRINE Part 4: one program per press, held by Zygote, ended by Stop or by closing the window) --------------
    def console_view(self):
        """The terminal view, made on first use. Raises (loudly) when the terminal package is missing."""
        if self.console is None:
            self.console = self.terminal_factory(parent=self.console_page)
            kept = core.zoom_levels(self.project).get('console') if self.project is not None else None
            if kept:
                self.console.set_text_size(kept)
            self.console.finished.connect(self.console_finished)
            self.console.send_wanted.connect(functools.partial(self.send_terminal_to_main, 'Console'))
            self.console_split.insertWidget(0, self.console)
            self.console.setAcceptDrops(True)
            self.console_drop = DropToCode(self.console)           # a text file dragged from the folder view onto the console opens the code window
            self.console_drop.dropped.connect(lambda paths: self.guarded(functools.partial(self.debugger.open_dropped, paths)))
            self.console.installEventFilter(self.console_drop)
            self.refresh_bottom_minimum()                          # (the Console's real line is known now)
        return self.console

    def run_in_console(self, command, label, shown=None):
        """Start one program in the Console tab, in the project folder. Nothing starts without this call (a button). `shown` is the line of the message strip
        (default: Running <label> in console); it stays while the program runs and goes when it ends (no timer).
        Z 2.20.25.40 (Luis, the biggest blocker): a program started while another runs is a COPY. It never asks to stop the one that runs and never stops it; every copy
        prints to the one Console and ends by its own end, by Stop (every copy) or when Zygote closes. Said in the Log with the number now running."""
        view = self.console_view()
        already = view.running_count() if hasattr(view, 'running_count') else (1 if view.is_running() else 0)
        view.start(command, self.need_project())                  # Z 2.19.57: the tabs stay where they are until the person moves them
        self.stop_button.setEnabled(True)
        self.debugger.sync()
        view.setFocus()                                           # typing goes straight into the first program
        self.say(f'Started in the Console ({label})' + (f': {already + 1} programs now run in the Console, each ends by itself or by Stop' if already else ''))
        self.message_strip.show_message(shown or f'Running {label} in console')
        return True

    CONSOLE_STOP_WAIT_MS = 2000                                   # how long a Stop waits for the program to end before it says so

    def wait_until_ended(self, view):
        """After a stop was asked: wait up to CONSOLE_STOP_WAIT_MS for the program to end (the end arrives from the reader thread through Qt's event loop)."""
        waited = 0
        while view.is_running() and waited < self.CONSOLE_STOP_WAIT_MS:
            QApplication.processEvents()
            QThread.msleep(25)
            waited += 25

    def stop_console(self):
        """Console Stop button: the first press asks the program to end, a second one forces it."""
        if self.console is None or not self.console.is_running():
            return
        self.console.stop()
        self.wait_until_ended(self.console)
        if self.console.is_running():
            self.say('The program did not end yet. Press Stop again to force it.')

    def console_finished(self, code):
        if not self.console.is_running():                          # the end of an old program can arrive after a new one started: Stop stays lit for the new one
            self.stop_button.setEnabled(False)
            self.message_strip.clear()
        self.debugger.sync()
        self.say(f'The program in the Console ended (exit code {code if code >= 0 else "unknown"}).')

    def show_agents(self):
        """AI > AI agents: the agents panel, a window of its own that stays open as long as it is wanted (not modal)."""
        self.need_project()
        if self.agents_window is None:
            self.agents_window = AgentsWindow(self)
        self.agents_window.show()
        self.agents_window.raise_()
        self.agents_window.activateWindow()

    def ai_requested(self):
        """A program of this project (ai.interface.set_model) asked for the AI panel: it opens, in front, with a short note on what to do there."""
        self.show_ai()
        self.show_toast('Load or choose a model here (set the parameters), close the panel, then ask again.')

    def show_layout_ai(self):
        """AI > AI panel (layout): the same panel read from its layout file by the Qt renderer (the first of the panels that a project can carry)."""
        project = self.need_project()
        if self.layout_ai_window is None:
            self.layout_ai_window = PanelWindow(self, project)
        self.layout_ai_window.show()
        self.layout_ai_window.raise_()
        self.layout_ai_window.activateWindow()

    def show_ai(self):
        """File bar > AI: the AI panel, in a window of its own that stays open as long as it is wanted (not modal)."""
        project = self.need_project()
        if self.ai_window is None:
            self.ai_window = AIWindow(self, project)
        self.ai_window.show()
        self.ai_window.raise_()
        self.ai_window.activateWindow()

    # ---- shell tabs (each tab holds one shell; nothing starts except from the "+" tab or a Start button) --------------------------------
    def ask_clear(self, what):
        """Clear was pressed: True = go ahead. Tests replace this."""
        return QMessageBox.question(self, 'Zygote', f'Clear the {what}?') == QMessageBox.Yes

    def copy_text(self, text, what):
        """Put text on the clipboard and say so in a toast. The clipboard is the one place the text is written to."""
        if not text.strip():
            self.show_toast(f'The {what} is empty: nothing to copy')
            return False
        QApplication.clipboard().setText(text)
        self.show_toast(f'{what.capitalize()} copied: {len(text.splitlines())} lines')
        return True

    def copy_console(self):
        """Console tab, Copy: the whole terminal buffer (the scroll-back too) as text."""
        return self.copy_text('' if self.console is None else self.console.screen_text(), 'Console')

    def copy_shell(self):
        """Shell tab, Copy: the whole terminal buffer of the tab that is shown."""
        page = self.current_shell_page()
        return self.copy_text('' if page is None or page.view is None else page.view.screen_text(), 'shell tab')

    def clear_console(self):
        """Console tab, Clear: empties the terminal screen and its scroll-back (after asking). Nothing to clear before the first run."""
        if self.console is not None and self.ask_clear('Console'):
            self.console.clear_view()

    def text_line_height(self, page):
        """The height of one text line of what this tab shows (the real font of the Log, the real line of a terminal: it grows and shrinks with the zoom)."""
        if page is self.log:
            return self.log.fontMetrics().lineSpacing()
        view = self.console if page is self.console_page else getattr(page, 'view', None)
        if view is not None and hasattr(view, 'line_height'):
            return view.line_height()
        return page.fontMetrics().lineSpacing()

    def refresh_bottom_minimum(self):
        """The bottom area never gets smaller than the strip with the tab names, the grey bar of the tab (every tab has one) and one line of text."""
        page = self.bottom_tabs.currentWidget()
        line = self.text_line_height(page) + 4 if page is not None else 0
        self.bottom_tabs.setMinimumHeight(self.bottom_tabs.tab_bar.sizeHint().height() + 8 + ToolRow.bar_height() + line)

    def bottom_tab_changed(self, index):
        page = self.bottom_tabs.widget(index)
        self.last_tab = index
        self.refresh_bottom_minimum()
        self.tab_tools.setCurrentIndex(self.tools_page(page))
        self.refresh_shell_tools()
        if page is self.project_log:
            page.refresh()                                        # the files are read again when the tab is shown (no timer, no folder watching)
        if isinstance(page, ShellPage) and page.view is not None:
            page.view.refit()
            page.view.setFocus()                                      # typing goes straight into the shell

    def tools_page(self, page):
        """Which page of the corner buttons goes with this tab's page."""
        if isinstance(page, ShellPage):
            return 2
        if page is self.chatbot_panel or page in self.helper_panels.values():
            return self.tab_tools.indexOf(page.bar)
        if page is self.project_log:
            return self.tab_tools.indexOf(page.bar)
        return 0 if page is self.log else 1

    def current_shell_page(self):
        page = self.bottom_tabs.currentWidget()
        return page if isinstance(page, ShellPage) else None

    def refresh_shell_tools(self):
        page = self.current_shell_page()
        self.shell_stop_button.setEnabled(page is not None and page.is_running())
        self.shell_clear_button.setEnabled(page is not None and page.view is not None)

    def next_shell_name(self):
        names = [self.bottom_tabs.tabText(self.bottom_tabs.indexOf(page)) for page in self.bottom_tabs.shell_pages()]
        number = 1
        while f'Shell {number}' in names:
            number += 1
        return f'Shell {number}'

    def add_shell_page(self, name, color):
        """A shell tab before the "+" tab, not started."""
        page = ShellPage()
        page.start_wanted.connect(lambda: self.guarded(functools.partial(self.start_shell_page, page)))
        self.dock_page(page, name, color)
        return page

    def dock_page(self, page, name, color):
        """Put a shell page among the tabs (new, or back from its own window), with its close button."""
        button = close_button()
        button.clicked.connect(lambda: self.guarded(functools.partial(self.close_shell_page, page)))
        self.bottom_tabs.add_shell_page(page, name, color, button)

    def begin_tear(self, index, where):
        """A shell tab was dragged off the bar: the tab leaves the bar and follows the mouse (the shell goes on running)."""
        page = self.bottom_tabs.widget(index)
        if not isinstance(page, ShellPage) and page not in self.helper_panels.values():
            return                                                 # a shell or a helper chat can be torn off; the main chat and the logs cannot
        if not isinstance(page, ShellPage):
            self.tab_tools.removeWidget(page.bar)                  # the helper's grey bar goes with it
            self.bottom_raise.remove(page.bar)
        name, color = self.bottom_tabs.take_shell_page(page)
        ghost = TabGhost(name, core.TAB_COLORS[color])
        ghost.carry_to(where)
        ghost.show()
        self.tear_hold = (page, name, color, ghost)

    def move_tear(self, where):
        if self.tear_hold is not None:
            self.tear_hold[3].carry_to(where)

    def end_tear(self, where):
        """The mouse was let go: the carried tab becomes a window where it was put down."""
        if self.tear_hold is None:
            return None
        page, name, color, ghost = self.tear_hold
        self.tear_hold = None
        ghost.hide()
        ghost.deleteLater()
        window = self.shell_window(page, name, color, where)
        self.remember_helper_window(window)                          # Z 2.19.107.1: a helper tab dropped as a window: that is its place
        return window

    def tear_away(self, index, where):
        """Tear a shell tab off and put it down at once (begin and end in one step)."""
        self.begin_tear(index, where)
        return self.end_tear(where)

    def shell_window(self, page, name, color, where):
        page.set_look(*core.TAB_COLORS[color])                               # Z 2.19.109: the SAME colour setup as a tab's (bottom_tabs.set_color): a helper opened straight into its window (from the Helpers list) had no look: grey bar, name in a colour on grey
        window = ShellWindow(page, name, core.TAB_COLORS[color], None if isinstance(page, ShellPage) else page.bar, Theme.colors()['window'], self.windowIcon())
        window.color = color
        window.name = name
        window.dock_wanted.connect(lambda: self.guarded(functools.partial(self.dock_from_window, window)))
        window.close_wanted.connect(lambda: self.guarded(functools.partial(self.close_torn, window)))
        window.released.connect(lambda at: self.guarded(functools.partial(self.shell_window_released, window, at)))
        window.carried.connect(self.shell_window_carried)
        window.move(where - QPoint(80, 12))
        self.torn.append(window)
        window.show()
        self.say(f'"{name}" is in a window of its own. Minimize it to put it back among the tabs; its X ends the shell.')
        return window

    def over_tab_bar(self, where):
        bar = self.bottom_tabs.tab_bar
        return bar.rect().contains(bar.mapFromGlobal(where))

    def shell_window_carried(self, where):
        """A shell window is being moved: the tab bar is lit while the pointer is over it (letting go there puts the shell back)."""
        bar = self.bottom_tabs.tab_bar
        over = self.over_tab_bar(where)
        if bar.drop_hint != over:
            bar.drop_hint = over
            bar.update()

    def shell_window_released(self, window, where):
        bar = self.bottom_tabs.tab_bar
        bar.drop_hint = False
        bar.update()
        if self.over_tab_bar(where):
            self.dock_back(window)
        else:
            self.remember_helper_window(window)                          # Z 2.19.107.1: let go of anywhere else: that is its place now

    def bring_forward(self):
        """The one way Zygote's main window comes to the front: restored when minimized, raised, activated."""
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def dock_from_window(self, window):
        """A torn window's own minimize or dock button: it goes back among the tabs, and Zygote comes forward (restored if it was minimized) so the person sees where it went."""
        if self.dock_back(window) is not None:
            self.bring_forward()

    def dock_back(self, window, keep=False, select=True):
        """A shell window goes back among the tabs, as the shown tab (Z 2.19.125.1: select=False puts a helper in the tab list BEHIND, the tab that was shown stays shown). A helper's window put back on purpose is forgotten (keep=False); closing a window or Zygote keeps where it was (keep=True)."""
        if window not in self.torn:
            return None
        if keep:
            self.remember_helper_window(window)
        else:
            self.forget_helper_window(window.page)
        self.torn.remove(window)
        page = window.page
        window.layout().removeWidget(page)
        if isinstance(page, ShellPage):
            self.dock_page(page, window.name, window.color)
        else:
            window.layout().removeWidget(window.bar)
            window.bar.raise_button.clicked.disconnect(window.dock_wanted)
            window.bar.set_docking(False)
            self.dock_helper(page, {'name': window.name, 'color': window.color}, stay=not select)
        if select:
            self.bottom_tabs.setCurrentWidget(page)
        window.hide()
        window.deleteLater()
        bar = self.bottom_tabs.tab_bar
        bar.drop_hint = False
        bar.update()
        if isinstance(page, ShellPage) and page.view is not None:
            page.view.refit()                                           # the screen has its new size: draw all of it again
            page.view.setFocus()
        self.say(f'"{window.name}" is back in the tabs.')
        return page

    def close_torn(self, window):
        """The X of a torn shell window does what the X of its tab does: the shell ends (after asking when a program runs in it) and it is gone."""
        if not isinstance(window.page, ShellPage):
            self.dock_back(window, select=False)                   # Z 2.19.125.1: a helper's window X docks it as a tab BEHIND (the minimize/dock button docks it as the shown tab); a helper is never lost to a click
            return
        page = self.dock_back(window, keep=True)
        if page is None:
            return
        self.close_shell_page(page)

    def torn_shells(self):
        """Torn-off windows that hold a shell. Torn helper chats are not shells and do not count toward core.SHELL_LIMIT (Z 2.19.96)."""
        return [one for one in self.torn if isinstance(one.page, ShellPage)]

    def dock_all_torn(self):
        for window in list(self.torn):
            self.dock_back(window, keep=True)

    def new_shell(self):
        """The "+" tab: a new shell tab with its own shell, started in the project folder. One shell per press; at most core.SHELL_LIMIT open."""
        self.need_project()
        pages = self.bottom_tabs.shell_pages()
        if len(pages) + len(self.torn_shells()) >= core.SHELL_LIMIT:
            self.say(f'Not started: {core.SHELL_LIMIT} shell tabs are open. Close one first.')
            return None
        used = [self.bottom_tabs.tab_bar.tabData(self.bottom_tabs.indexOf(page)) for page in pages]
        page = self.add_shell_page(self.next_shell_name(), core.next_tab_color(used))
        self.bottom_tabs.setCurrentWidget(page)
        self.start_shell_page(page)
        return page

    def start_shell_page(self, page):
        """Start this tab's shell (its Start button, or the "+" that just made the tab). A tab holds one shell."""
        if page.is_running():
            return
        project = self.need_project()
        view = self.terminal_factory(parent=page)
        view.finished.connect(functools.partial(self.shell_finished, page))
        view.send_wanted.connect(functools.partial(self.send_terminal_to_main, self.bottom_tabs.tabText(self.bottom_tabs.indexOf(page))))
        page.show_view(view)
        try:
            view.start(core.shell_command(), project)
        except Exception:
            page.drop_view()                                      # the tab goes back to its Start button, and the error is shown in full
            raise
        view.setFocus()
        self.say(f'Started a shell in "{self.bottom_tabs.tabText(self.bottom_tabs.indexOf(page))}"')
        self.refresh_shell_tools()

    def shell_finished(self, page, code):
        index = self.bottom_tabs.indexOf(page)
        if index >= 0:
            self.say(f'The shell "{self.bottom_tabs.tabText(index)}" ended (exit code {code if code >= 0 else "unknown"}).')
        self.refresh_shell_tools()

    def stop_shell(self):
        """A shell tab's Stop: ends that shell at once (a shell has nothing to save, so it is not asked politely first)."""
        page = self.current_shell_page()
        if page is None or not page.is_running():
            return
        page.view.stop(force=True)
        self.wait_until_ended(page.view)
        if page.is_running():
            self.say('The shell did not end yet. Press Stop again.')
        self.refresh_shell_tools()

    def clear_shell(self):
        page = self.current_shell_page()
        if page is not None and page.view is not None and self.ask_clear('shell tab'):
            page.view.clear_view()

    def ask_close_shell(self, name):
        """The X of a tab whose shell still runs: True = end it and close the tab. Tests replace this."""
        return QMessageBox.question(self, 'Zygote', f'A program is still running in the shell "{name}".\nEnd it and close the tab?') == QMessageBox.Yes

    def close_shell_page(self, page):
        """The X (or Close in the tab's menu): a running shell is ended first, after asking. Nothing else changes."""
        index = self.bottom_tabs.indexOf(page)
        if index < 0:
            return False
        name = self.bottom_tabs.tabText(index)
        if page.is_running():
            if page.view.is_busy() and not self.ask_close_shell(name):      # an idle shell (nothing running in it) closes without a question
                self.say(f'Left open: a program is still running in "{name}".')
                return False
            page.view.stop(force=True)
            self.wait_until_ended(page.view)
            if page.is_running():
                self.say(f'The shell in "{name}" did not end yet. Press Stop, then close the tab.')
                return False
        self.remove_shell_page(page)
        return True

    def remove_shell_page(self, page):
        """Take a tab away (its shell has ended): no signal of the dead shell may reach the window afterwards."""
        if page.view is not None:
            page.view.finished.disconnect()
        index = self.bottom_tabs.indexOf(page)
        if self.bottom_tabs.currentWidget() is page:
            self.bottom_tabs.setCurrentIndex(index - 1)
        self.bottom_tabs.remove_shell_page(page)
        self.refresh_shell_tools()

    def shell_menu(self, index, where):
        """Right-click on a shell tab: Rename, one of the eight color pairs, Close."""
        page = self.bottom_tabs.widget(index)
        if not isinstance(page, ShellPage) and page not in self.helper_panels.values():
            return                                                 # only shells and helper chats have this menu
        menu = QMenu(self)
        menu.addAction('Rename').setData('rename')
        colors = menu.addMenu('Color')
        for at in self.free_colors_of(page):                       # Z 2.19.101: the same rule and palette as the Chatbot settings swatch
            pixmap = QPixmap(14, 14)
            pixmap.fill(QColor(core.TAB_COLORS[at][0]))
            colors.addAction(QIcon(pixmap), core.TAB_COLOR_NAMES[at]).setData(f'color:{at}')
        menu.addAction('Close' if isinstance(page, ShellPage) else 'Hide this helper').setData('close')
        if not isinstance(page, ShellPage):
            menu.addSeparator()
            menu.addAction(red_x_icon(), 'Delete chatbot').setData('delete')               # Z 2.19.95: apart from the rest, behind the guard
        chosen = menu.exec(where)
        if chosen is not None:
            self.guarded(functools.partial(self.run_shell_menu, page, chosen.data()))

    def free_colors_of(self, page):
        """Z 2.19.101: the colors the tab's right-click Color lists: a shell: every color no OTHER shell has; a helper: the dark helper colors no OTHER helper has. Its own color stays on its list."""
        if isinstance(page, ShellPage):
            bar = self.bottom_tabs.tab_bar
            taken = [bar.tabData(self.bottom_tabs.indexOf(other)) for other in self.bottom_tabs.shell_pages() if other is not page]
            return core.free_tab_colors(range(len(core.TAB_COLORS)), taken, bar.tabData(self.bottom_tabs.indexOf(page)))
        taken = [one['color'] for one in core.helpers(self.project) if one['id'] != page.helper]
        return core.free_tab_colors(core.HELPER_COLORS, taken, (core.helper_record(self.project, page.helper) or {}).get('color'))

    def run_shell_menu(self, page, choice):
        if choice == 'rename':
            self.bottom_tabs.rename_in_place(self.bottom_tabs.indexOf(page))
        elif choice == 'close':
            if isinstance(page, ShellPage):
                self.close_shell_page(page)
            else:
                self.hide_helper_by_person(page)
        elif choice == 'delete':
            self.remove_helper(page)
        elif choice.startswith('color:'):
            at = int(choice.split(':')[1])
            self.bottom_tabs.set_color(page, at)
            if not isinstance(page, ShellPage):
                core.update_helper(self.project, page.helper, color=at)
                self.refresh_chat_looks()                         # Z 2.19.126.51: the folder takes the new colour at once
        else:
            raise core.ZygoteError(f'Unknown tab menu choice: {choice!r}')

    def shell_records(self):
        """The shell tabs as they are kept per project: name and color pair, in tab order (the shells themselves are never kept)."""
        return [{'name': self.bottom_tabs.tabText(self.bottom_tabs.indexOf(page)),
                 'color': self.bottom_tabs.tab_bar.tabData(self.bottom_tabs.indexOf(page))} for page in self.bottom_tabs.shell_pages()]

    def restore_shells(self):
        """Opening a project: its shell tabs come back with their names and colors, not running. Each shows a Start button."""
        records = core.shell_tabs(self.project)
        for record in records[:core.SHELL_LIMIT]:
            self.add_shell_page(record['name'], record['color'])
        if len(records) > core.SHELL_LIMIT:
            self.say(f'Opened {core.SHELL_LIMIT} of the {len(records)} saved shell tabs: {core.SHELL_LIMIT} is the most. The others were not opened.')

    def ask_stop_shells(self, count):
        """Another project is being opened while shells run: True = end them. Tests replace this."""
        return QMessageBox.question(self, 'Zygote', f'{count} shell(s) are still running.\nEnd them and open the other project?') == QMessageBox.Yes

    def leave_shells(self):
        """Before another project is opened: running shells end (after asking); declining stops the opening, nothing changes."""
        self.dock_all_torn()
        running = [page for page in self.bottom_tabs.shell_pages() if page.is_running()]
        if not running:
            return
        if not self.ask_stop_shells(len(running)):
            raise core.ZygoteError('Not opened: a shell is still running. Stop it, or close its tab, then open the project again.')
        for page in running:
            page.view.stop(force=True)
            self.wait_until_ended(page.view)

    def clear_shell_pages(self):
        for page in self.bottom_tabs.shell_pages():
            self.remove_shell_page(page)

    def clear_cache_choice(self):
        """The Configuration tick: kept in Zygote's own settings (one value for every project)."""
        core.save_setting(core.CLEAR_CACHE_KEY, self.clear_cache_action.isChecked())

    def ask_clear_cache(self):
        """At close, when the chatbot cache holds files and the tick is off: (clear now, always). Tests replace this."""
        box = QMessageBox(QMessageBox.Question, 'Zygote', 'Clear the chatbot cache?\nYour sign-in stays.', QMessageBox.Yes | QMessageBox.No, self)
        always = QCheckBox('Always clear it when Zygote closes')
        box.setCheckBox(always)
        return box.exec() == QMessageBox.Yes, always.isChecked()

    def clear_cache_at_close(self):
        """Z 2.20.20 (Luis): after the chat page has ended, the chatbot cache is cleared when the tick says so, or when the person answers Yes at close. Nothing is asked when there is no cache."""
        if self.project is None or self.restarting or not core.chatbot_cache_folders(self.project):
            return                                                # Z 2.20.25.5 (Luis): a restart never asks and never clears: the old window must end at once (a question kept it open beside the new one and held the sign-in)
        always = bool(core.load_settings().get(core.CLEAR_CACHE_KEY))
        if not always:
            clear, tick = self.ask_clear_cache()
            if tick:
                core.save_setting(core.CLEAR_CACHE_KEY, True)
            if not clear and not tick:
                return
        try:
            core.clear_chatbot_cache(self.project)
        except core.ZygoteError as error:
            QMessageBox.warning(self, 'Zygote', str(error))

    def closeEvent(self, event):
        """Closing with a program still running in the Console or a shell tab asks first; yes ends it (nothing is left running after Zygote
        closes). The drag bars are kept where they are."""
        self.dock_all_torn()
        self.scout.stop()
        self.mcp_off(quiet=True)                                  # the bridge goes with the window: nothing answers after Zygote closes
        self.mcp_detach()                                         # Z 2.19.126.72: so does this window's attachment to another window's bridge
        shells = [page for page in self.bottom_tabs.shell_pages() if page.is_running()]
        console = self.console is not None and self.console.is_running()
        if (console or shells) and not self.restarting:
            where = 'in the Console' if console and not shells else ('in a shell tab' if shells and not console else 'in the Console and a shell tab')
            if QMessageBox.question(self, 'Zygote', f'A program is still running {where}.\nStop it and close Zygote?') != QMessageBox.Yes:
                event.ignore()
                return
        if console or shells:
            for view in ([self.console] if console else []) + [page.view for page in shells]:
                view.stop()
                if view.is_running():
                    view.stop()                                   # the person said stop: the second call forces it
        self.save_all()                                           # (the chat page's zoom is read before the page ends)
        if self.chatbot_panel is not None:
            self.chatbot_panel.close_for_zygote()                # the web engine's helper processes end with it; the project keeps "open" for the next start
        self.clear_cache_at_close()                               # Z 2.20.20: only the cache, after the engine has ended
        if self.instance is not None:
            self.instance.release()                           # a second start must not find a window that is closing
        if self.scratch is not None:
            folder, self.scratch = self.scratch, None
            try:
                core.remove_scratch_project(folder)           # Z 2.19.126.50: the folder of a blank session goes with its window
            except (OSError, core.ZygoteError) as error:
                self.say(f'The folder of this blank session could not be removed ({folder}): {error}. It is in the temp folder: delete it by hand.')
        super().closeEvent(event)

    def ask_overwrite(self, dest):
        """A ZIP with this version name is already in the zip folder. Tests replace this."""
        return QMessageBox.question(self, 'Zygote', f'{dest.name} is already in the zip folder.\nReplace it?') == QMessageBox.Yes

    def ask_zip(self, project):
        """Make ZIP was pressed: one short dialog (ZIP, EXE or both; user info and credentials, both off). None = cancelled.
        Tests replace this."""
        dialog = MakeZipDialog(project, self)
        return (dialog.include_user, dialog.include_credentials, dialog.kind) if dialog.exec() == QDialog.Accepted else None

    def make_zip(self):
        project = self.need_project()
        choice = self.ask_zip(project)
        if choice is None:
            self.say('Cancelled: nothing made')
            return
        user, credentials, kind = choice
        dest = core.made_zip_path(project, include_user=user, include_credentials=credentials)
        for path in core.package_paths(dest, kind):
            if path.exists() and not self.ask_overwrite(path):
                self.say(f'Cancelled: {path.name} left alone')
                return
        if kind != 'zip':
            self.say('Making the setup program (one compiler run, a few seconds)…')
        count, written = core.make_package(project, dest, kind, include_user=user, include_credentials=credentials)
        self.refresh()
        included = [name for name, on in (('user info', user), ('credentials', credentials)) if on]
        for path in written:
            if path.suffix == '.exe':
                self.show_toast(f'Wrote zip\\{path.name}: the setup program, with {count} files inside ({path.stat().st_size // 1024} KB)')
            else:
                self.show_toast(f'Wrote zip\\{path.name}: {count} files' + (f' (with {" and ".join(included)})' if included else ''))
        core.set_last_zip(project, written[0])                # the Chatbot window's Drop ZIP hands over this one
        core.show_in_explorer(written[0])                     # the press must show a result: the zip folder opens with the new file selected

    # ---- the MCP button (Z 2.19.126.61) ------------------------------------------------------------------------------------
    def mcp_clicked(self):
        """Z 2.19.126.68: the button only turns MCP ON. Green (this window's bridge, or another Zygote's seen answering) it never turns MCP off: a press gives the chatbot a fresh token.
        MCP ends only through the red X of the MCP controls of the Zygote that started it."""
        if self.mcp is not None:
            self.mcp_button.setChecked(True)
            self.mcp_refresh_token()
        elif self.mcp_seen:
            self.mcp_button.setChecked(True)
            self.mcp_token_from_bridge()
        elif self.mcp_button.isChecked():
            self.mcp_on()

    def mcp_token_from_bridge(self):
        """Z 2.19.126.69: a window that did not start the bridge asks it (on this computer only) for a fresh token and types it into its own chat. The red X of the owner ends MCP."""
        name = Path(self.project).name
        token = core.mcp_bridge_token(name)
        if token is None:
            self.say('MCP: the bridge did not answer, so no token was made.')
            self.mcp_look()
            return
        self.mcp_paste(core.mcp_texts()['texts']['next'].format(project=name, token=token))

    def mcp_bubble(self, payload):
        """The words of the yellow bubble over the green button (empty = the button is out). The tooltip stays only while the button is out."""
        words = core.mcp_texts()['texts']['bubble'].format(project=payload['project'], started=payload['started']) if payload else ''
        self.mcp_hint.set_reason(words)
        self.mcp_button.setToolTip('' if payload else MCP_TIP)

    def mcp_refresh_token(self):
        """The green button of the window that owns the bridge: the project name and its token (the same every time) are typed into the chat."""
        name = Path(self.project).name
        self.mcp_paste(self.mcp['texts']['next'].format(project=name, token=self.mcp['session'].token_for(name)))

    def mcp_panel_x(self):
        """The red X of the MCP controls: with a real (tunnel) address up a server may be running, so it asks first; with no valid address it closes at once. Yes ends MCP."""
        if self.mcp is None:
            return
        address = self.mcp['panel'].texts['address'] if 'panel' in self.mcp else ''
        if address.startswith('https://'):
            asked = self.ask_mcp_close(self.mcp['panel'], self.mcp['texts']['close_question'])
            if asked != QMessageBox.Yes:
                return
        self.mcp_off()

    @staticmethod
    def ask_mcp_close(panel, question):
        """Z 2.20.3 (Luis): the question opened UNDER the panel (which stays on top of every window at first), so the window looked frozen and every click beeped. The panel lets go of the top first and the question is
        itself on top and in front. Tests replace this."""
        panel.drop_on_top()
        box = QMessageBox(QMessageBox.Question, 'MCP controls', question, QMessageBox.Yes | QMessageBox.No, panel)
        box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        box.show()
        box.raise_()
        box.activateWindow()
        return box.exec()

    def mcp_look(self):
        """Z 2.19.126.68: when this window is entered and it has no bridge of its own, one plain connection to this computer's bridge port: it answers = the button glows green and
        shows the bubble; nothing answers = it stays out. A library call (no process, no timer, no file).
        Z 2.19.126.72, route by focus: entering the window that owns the bridge sends the calls back to it; entering another window attaches it to the bridge (once) and sends the calls there."""
        if self.mcp is not None:
            return                                                                   # Z 2.19.126.77: entering a window decides nothing: the calls are routed by project name
        self.mcp_scout.ask()                                                         # Z 2.20.25.20: the answer comes back to mcp_looked (one path: every look is made this way)

    def mcp_looked(self, payload):
        """The answer of the look at the bridge port (see mcp_look): the button, the bubble and the attachment follow it. An answer for a window that has its own bridge now, or has closed, is dropped."""
        if self.mcp is not None or self.restarting:
            return
        self.mcp_seen = payload is not None
        if self.mcp_button.isChecked() != self.mcp_seen:
            self.mcp_button.setChecked(self.mcp_seen)
        self.mcp_bubble(payload)
        if payload is None:
            self.mcp_detach()
        elif self.project is not None:
            if self.mcp_attached is None or not self.mcp_attached.is_attached():
                self.mcp_detach()
                self.mcp_attached = AttachedBridge(self, Path(self.project).name)
                self.mcp_attached.start()

    def mcp_detach(self):
        """Z 2.19.126.72: this window lets go of another window's bridge (it closes, or the bridge answers no more)."""
        attached, self.mcp_attached = self.mcp_attached, None
        if attached is not None:
            attached.detach()
            attached.deleteLater()

    def mcp_on(self):
        """Start the bridge: the server, a fresh one-use token, and (when the program is installed) the one tunnel process. A port held by another window says so plainly and
        nothing is started (the button goes back out). The words for the chat are made when the tunnel says its address (or at once when there is no tunnel)."""
        project = self.need_project()
        try:
            settings = core.mcp_settings()
            words = core.mcp_texts()
            session = McpSession()
            bridge = ZygoteBridge(self, session, Path(project).name)
            server = McpServer(settings['host'], settings['port'], bridge)
            server.start()
        except McpError as error:
            self.mcp_button.setChecked(False)
            self.say(f'MCP: {error}')
            self.show_toast(str(error), seconds=8)
            return
        except core.ZygoteError:
            self.mcp_button.setChecked(False)
            raise
        tunnel = McpTunnel(words['tunnel']['program'], words['tunnel']['address_pattern'], self)
        self.mcp = {'bridge': bridge, 'server': server, 'session': session, 'tunnel': tunnel, 'texts': words['texts'], 'announced': False}
        tunnel.address.connect(self.mcp_tunnel_address)
        tunnel.problem.connect(self.mcp_tunnel_problem)
        self.mcp_bubble(bridge.payload())
        self.say(f'MCP bridge is on: {server.url()} (this computer). Tools: {", ".join(one["name"] for one in bridge.tools())}.')
        self.show_toast(f'MCP on, port {server.port}', seconds=6)
        if tunnel.found() is None:
            self.mcp_offer_tunnel(words)                             # Z 2.19.126.84 (Luis): the question comes BEFORE the panel
        self.mcp_open_panel(project, words)
        if not tunnel.start(settings['port']):
            return                                                   # the problem was said through mcp_tunnel_problem, which also announced the local address
        self.say('MCP: the tunnel is starting; the address and the token go into the chat box when it has its address.')

    def mcp_offer_tunnel(self, words):
        """Z 2.19.126.83 (Luis): the tunnel program is missing, so the chat cannot reach this computer: ask, and on Yes fetch it into the bin folder (the same fetch Setup runs: one file from the program's own
        releases page, no process). No: the bridge works on this computer only, as before."""
        program = words['tunnel']['program']
        if not self.ask_yes('MCP needs the tunnel program', f'{program} is not installed on this computer, so the chat cannot reach the MCP bridge (it would work on this computer only).\n\n'
                            f'Download it now? One file from the {program} releases page goes into the bin folder of Zygote. Nothing else is installed.'):
            self.say(f'MCP: {program} was not downloaded; the bridge works on this computer only.')
            return
        self.say(f'MCP: downloading {program} …')
        QApplication.processEvents()
        try:
            self.say('MCP: ' + tunnelfetch.fetch())
        except RuntimeError as error:
            self.say(f'MCP: {error}')
            self.show_toast(str(error), seconds=8)

    def mcp_open_panel(self, project, words):
        """The controls panel (stays open until MCP goes off, does not block) and the connectors page in the browser: the person's one manual step is written in the panel."""
        one = core.mcp_connector(project, words)                # Z 2.20.23: the page and the steps of the chatbot in use
        panel = McpPanel(Path(project).name, core.chatbot_email(project), one['page'], one['steps'], self, one['company'])
        self.mcp['panel'] = panel
        panel.allow_changed.connect(self.mcp_allow)
        panel.close_requested.connect(self.mcp_panel_x)
        panel.place(self.commit_button, core.mcp_panel_place(project))
        panel.show()
        panel.open_page()

    def mcp_allow(self, on):
        """The Always allow box (a person ticked or unticked it): the chat page's Allow button is pressed for the Zygote connector while it is ticked. Needs the Chatbot tab open."""
        panel = self.mcp['panel'] if self.mcp is not None and 'panel' in self.mcp else None
        if on and self.chatbot_panel is None:
            self.say('MCP: Always allow needs the Chatbot tab open (the page lives there). Open it, then tick the box again.')
            if panel is not None:
                panel.allow_box.blockSignals(True)
                panel.allow_box.setChecked(False)
                panel.allow_box.blockSignals(False)
            return
        if self.chatbot_panel is not None:
            self.chatbot_panel.page.runJavaScript(START_SCRIPT if on else STOP_SCRIPT, lambda answer: self.say(f'MCP Always allow: {answer}.'))

    def mcp_announce(self, url, key):
        """The first words of the session (text `key` of data/mcp.json) are typed into the chat box and sent, with the current token and the steps of the chatbot in use (Z 2.20.25)."""
        mcp = self.mcp
        if mcp is None or mcp['announced']:
            return
        mcp['announced'] = True
        name = Path(self.project).name
        first = mcp['texts'][key].format(url=url, project=name, token=mcp['session'].token_for(name))
        self.mcp_paste(first + '\n' + core.mcp_help_words(self.project))          # Z 2.20.25 (Luis): the steps of this chatbot go in the same message, so it offers help at once

    def mcp_tunnel_address(self, url):
        if self.mcp is not None and 'panel' in self.mcp:
            self.mcp['panel'].set_address(url + '/mcp')
        self.mcp_announce(url + '/mcp', 'first')

    def mcp_tunnel_problem(self, text):
        """The tunnel could not start or ended: said loudly, once. Before the first words were made, the local address is announced instead; nothing is restarted."""
        self.say(f'MCP: {text}')
        self.show_toast(text, seconds=8)
        if self.mcp is not None:
            self.mcp_announce(self.mcp['server'].url(), 'local_only')

    def mcp_paste(self, text):
        """Z 2.19.126.67: the words are TYPED into the chat box of the Main chatbot and Enter follows; the clipboard is never touched (VClip owns it)."""
        if self.chatbot_panel is None:
            self.say('MCP: the chatbot has no tab open. Open the Chatbot tab, then press Get token on the MCP controls.')
            return
        self.chatbot_panel.type_and_send(text)

    def mcp_chat_panel(self):
        """The chat page a bridge call works on: the chat tab that is shown (Main or a helper), else the Main chat. None when no chat page is open. (Z 2.19.126.71; the call still acts on the window that owns
        the bridge; Z 2.19.126.77: the window that answers is the one whose project name the call carries, see functional/mcp_router.py.)"""
        shown = self.bottom_tabs.currentWidget()
        return shown if hasattr(shown, 'fetch_file') else self.chatbot_panel

    def mcp_off(self, quiet=False):
        """End the bridge: the tunnel process ends, the server stops and lets the port go, the token is gone; a call still waiting is told."""
        if self.mcp is None:
            return
        mcp, self.mcp = self.mcp, None
        if 'panel' in mcp:
            if self.chatbot_panel is not None:
                self.chatbot_panel.page.runJavaScript(STOP_SCRIPT)           # the box ends with the session
            if self.project is not None:
                core.set_mcp_panel_place(self.project, *mcp['panel'].place_now())     # Z 2.19.126.71: the place it was left is the place it opens at next time
            mcp['panel'].ending = True
            mcp['panel'].hide()                                              # Z 2.19.126.69: hide, not close: the red X is itself a close, and a close inside a close does not hide
            mcp['panel'].deleteLater()
        mcp['tunnel'].stop()
        mcp['tunnel'].deleteLater()
        mcp['server'].stop()
        mcp['bridge'].shut_down()
        mcp['bridge'].deleteLater()
        if self.mcp_button.isChecked():
            self.mcp_button.setChecked(False)
        self.mcp_bubble(None)
        if not quiet:
            self.say('MCP bridge is off. The token is gone.')

    def make_zip_quiet(self):
        """The ZIP of the Chatbot's Update core: no question. The plain ZIP with the usual defaults of Make Zygote ZIP (user info OFF, credentials OFF, ZIP not EXE); a ZIP of the
        same name (same minute) is replaced. Returns the ZIP's path and remembers it as the last ZIP."""
        project = self.need_project()
        dest = core.made_zip_path(project, include_user=False, include_credentials=False)
        count, written = run_busy(core.ui_texts()['sending_busy'], lambda: core.make_package(project, dest, 'zip', include_user=False, include_credentials=False))       # Z 2.20.25.27 (Luis): the ZIP is made on the busy splash's thread
        self.refresh()
        self.say(f'Wrote zip\\{written[0].name}: {count} files')
        core.set_last_zip(project, written[0])
        return written[0]

    def ask_replace_deploy(self, exe_name, home_name, backup, already):
        """The deploy folder holds an earlier program. The exe is COPIED into the backup folder first and then deleted; the home folder is deleted with everything in it
        (it is not backed up). True = go on, False = cancel. Tests replace this."""
        lines = [f'The deploy folder already holds {exe_name}.']
        lines.append(f'It is already backed up in {backup}; it will just be deleted.' if already else f'It is copied to {backup} first, then deleted.')
        if home_name:
            lines.append(f'WARNING: the folder {home_name} (made when the program was run there) is DELETED with everything in it. It is not backed up. Copy out anything you want to keep first.')
        return QMessageBox.question(self, 'Zygote — deploy', '\n\n'.join(lines)) == QMessageBox.Yes

    def ask_exe_busy(self, name, reason):
        """The earlier program could not be deleted (usually it is running). Its backup is made. True = it was shut down: try again; False = stop here. Tests replace this."""
        box = QMessageBox(QMessageBox.Warning, 'Zygote — deploy', f'{name} could not be deleted: {reason}\n\nIt is backed up already. Shut the program down, then press Try again '
                          '(or Cancel and press Deploy later: the backup will be noticed and the old program just deleted).', QMessageBox.NoButton, self)
        again = box.addButton('Try again', QMessageBox.AcceptRole)
        box.addButton('Cancel', QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is again

    def say_clean_removal(self, project):
        """Z 2.19.126.21: the person said yes to clearing the earlier deployment: what its setup wrote outside its folder (registry entries, shortcuts, the PATH) goes first, while its files
        are still there. A removal that fails is said and the delete goes on."""
        from functional import deploy as deploying
        for program in deploying.old_programs(project):
            for sentence in deploying.clean_removal(program):
                self.say(sentence)

    def clear_old_deploy(self, project):
        """Backup (copy) of the exe, then delete the exe, then delete the home folder. False when the person cancelled or left the program running."""
        from functional import deploy as deploying
        exe, home = deploying.old_exe(project), deploying.old_home(project)
        if exe is None and home is None:
            return True
        backup = deploying.backup_folder(project)
        if not self.ask_replace_deploy(exe.name if exe else '', home.name if home else '', backup, exe is not None and deploying.is_backed_up(project)):
            self.say('Cancelled: the earlier deploy is left alone')
            return False
        self.say_clean_removal(project)
        if exe is not None:
            folder, already = deploying.backup_exe(project)
            self.say(f'{exe.name} {"was already backed up in" if already else "copied to"} {folder}')
            while deploying.old_exe(project) is not None:
                try:
                    deploying.remove_exe(project)
                except core.ZygoteError as error:
                    if not self.ask_exe_busy(exe.name, str(error)):
                        self.say(f'{exe.name} is backed up in {folder} and still in the deploy folder. Shut it down and press Deploy again: the backup is noticed and it is just deleted.')
                        return False
        while deploying.old_home(project) is not None:
            try:
                deploying.remove_home(project)
            except core.ZygoteError as error:
                if not self.ask_exe_busy(home.name, str(error)):
                    self.say(f'{home.name} could not be deleted; nothing was built.')
                    return False
        self.say('Earlier deploy cleared.')
        return True

    def ask_deploy(self, project, plan):
        """Deploy was pressed: the requirements file and the window choice. (requirements, window, args, ticked), or None when cancelled. Tests replace this."""
        from functional import deploy as deploying
        opened = deploying.settings(project)
        self.say(f'Deploy window: the ZIP tick is {"on" if opened["zip"] else "off"} (read from {core.state_path(project)}).')      # Z 2.19.126.40 (pin 1626): the Log shows what the window was given and what was saved
        dialog = DeployDialog(project, plan, opened, self)
        if dialog.exec() != QDialog.Accepted:
            return None
        deploying.save_target(project, dialog.target)             # folder or exe: kept beside the other Deploy choices
        deploying.save_run_setup(project, dialog.run_setup)        # Z 2.19.126.26: the sticky tick
        deploying.save_zip_wanted(project, dialog.make_zip)       # Z 2.19.126.35: the tick is kept per project (.zygote/user/zygote.json) until it is unticked
        self.say(f'Deploy window: the ZIP tick was saved as {"on" if dialog.make_zip else "off"}.')
        self.deploy_zip = dialog.make_zip
        return (dialog.requirements, dialog.window, dialog.args, dialog.ticked)

    def deploy(self):
        """Deploy: one program of the project, in the deploy folder at the top, named like the project. Its own button next to Make ZIP (Make ZIP stays the snapshot)."""
        from functional import deploy as deploying
        project = self.need_project()
        self.settle_entry(project)                             # an empty entry point: Zygote's own folder says app/main.py; another project picks from a list
        plan = deploying.plan(project)                         # refuses loudly (no entry point, not Python) before anything is asked
        choice = self.ask_deploy(project, plan)
        if choice is None:
            self.say('Cancelled: nothing deployed')
            return
        deploying.save_settings(project, *choice)
        if deploying.settings(project)['target'] == 'folder':
            return self.deploy_folder(project, plan)
        if not self.clear_old_deploy(project):
            return
        self.say('Making the program (one compiler run, a few seconds)…')
        path, count = run_busy(core.ui_texts()['deploying_busy'], lambda: deploying.build(project))       # Z 2.20.25.40 (Luis): the Cylon eye is up for the whole deployment (the one busy splash and its one authorized thread; the work touches no widget)
        self.refresh()
        self.say(f'Wrote deploy\\{path.name}: {count} project files inside ({path.stat().st_size // 1024} KB). On another computer it unpacks {deploying.home_name(project)} beside itself and starts {plan["entry"]}.')
        self.show_deployed(path)

    def ask_entry(self, candidates):
        """A list of the files that may start the program; the one picked (OK) or None (Cancel). With one candidate it is shown selected: the person presses OK. Tests replace this."""
        picked, ok = QInputDialog.getItem(self, 'Zygote \u2014 deploy', 'No entry point is set. Which file starts the program?', candidates, 0, False)
        return picked if ok else None

    def settle_entry(self, project):
        """Deploy needs an entry point. Zygote's own folder: app/main.py for this deploy, said in a toast and the Log, nothing saved. Another project with none saved: the
        candidates are listed and the pick is saved as its entry point; none found: said plainly (Deploy then refuses); Cancel: Deploy stops."""
        if core.run_settings(project, 'runtime')['entry']:
            return
        own = core.own_entry(project)
        if own:
            self.say(f'Deploy: entry point {own} (Zygote itself; nothing saved in Runtime).')
            self.show_toast(f'Entry point set to {own}')
            return
        found = core.entry_candidates(project)
        if not found:
            self.say('Deploy: no entry point is set and no main.py, __main__.py, app.py or run.py was found. Set it in Project settings > Runtime.')
            return
        picked = self.ask_entry(found)
        if picked is None:
            raise core.ZygoteError('Deploy needs the program to start: no entry point was picked.')
        current = core.run_settings(project, 'runtime')
        core.set_run_settings(project, 'runtime', current['runner'] or languages.runner_hint(project), picked, current['args'])
        self.say(f'Entry point saved in Runtime: {picked}.')

    def ask_replace_folder(self, folder):
        """The deploy folder of an earlier Deploy is there. Three answers: 'delete' (it is deleted with everything in it and made again), 'overwrite' (everything inside is removed and the new package is made in the
        same folder: for a folder Windows will not let go of, even an empty one, until a reboot) or '' (Cancel: nothing is touched, the default). Tests replace this."""
        box = QMessageBox(QMessageBox.Question, 'Zygote \u2014 deploy', f'{folder} is there from an earlier Deploy.\n\nDelete it and make it again, or overwrite what is in it?\n'
                          f'(Overwrite keeps the folder itself and replaces what is inside: use it when Windows will not let the folder go.)', QMessageBox.NoButton, self)
        delete = box.addButton('Delete and make again', QMessageBox.AcceptRole)
        overwrite = box.addButton('Overwrite what is there', QMessageBox.AcceptRole)
        cancel = box.addButton('Cancel', QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        return {delete: 'delete', overwrite: 'overwrite'}.get(box.clickedButton(), '')

    def deploy_folder(self, project, plan):
        """The folder target: one folder (setup.bat, setup.sh, setup.command and program\\) in the deploy folder; no exe. With the sticky tick "Run setup in the deployment folder" (Z 2.19.126.26) there is no question: what is
        inside an earlier folder is removed (the folder itself stays), the latest version is built into it and its setup is started. A folder that cannot be emptied or built into names what holds it (Windows) and stops loud."""
        from functional import deploy as deploying
        automatic = deploying.settings(project)['run_setup']
        answer = ''
        if deploying.old_folder(project) is not None:
            answer = 'overwrite' if automatic else self.ask_replace_folder(deploying.old_folder(project))
            if answer not in ('delete', 'overwrite'):
                self.say('Cancelled: the earlier deploy folder is left alone')
                return
            self.say_clean_removal(project)
            try:
                if answer == 'overwrite':
                    deploying.clear_folder(project)
                else:
                    deploying.remove_folder(project)
            except core.ZygoteError as error:
                raise self.with_holders(error, deploying.old_folder(project)) from error
        self.say('Making the deploy folder\u2026')
        try:
            folder, count = run_busy(core.ui_texts()['deploying_busy'], lambda: deploying.build_folder(project, into=answer == 'overwrite'))       # Z 2.20.25.40 (Luis): the Cylon eye for the whole deployment
        except core.ZygoteError as error:
            raise self.with_holders(error, deploying.folder_path(project)) from error
        self.refresh()
        if self.deploy_zip:                                    # Z 2.19.126.30: zipped BEFORE the setup starts (setup fills the folder with the environment)
            zipped, zipped_count = deploying.zip_folder(project)
            self.say(f'Wrote deploy\\{zipped.name}: {zipped_count} files of {folder.name}, to hand to someone else.')
        zipped_path = deploying.zip_path(project) if self.deploy_zip else None
        self.deploy_zip = False
        self.say(f'Wrote deploy\\{folder.name}: {count} project files in program\\, and setup.bat / setup.sh / setup.command at the top. On the computer that will run it: run the setup file for the system once, then the launcher in program\\ (named for the program, in capitals, for example VFLOW.bat, VFLOW.sh, VFLOW.command). Zip the folder to share it.')
        self.show_deployed(folder, zipped_path)                  # Z 2.19.126.35: after EVERY Deploy the result shows in Zygote's own folder view (not the system's file manager)
        if automatic:
            self.start_setup(folder)

    def show_deployed(self, path, zipped=None):
        """Z 2.19.126.35: the result of a Deploy is shown in the folder view of this window (the one a double-click on a folder uses): the deploy folder is open with the ZIP selected when it was made, else with the
        built folder (or exe) selected. The system's file manager is not opened (Open in Explorer stays in the right-click menu)."""
        shown = Path(zipped) if zipped is not None and Path(zipped).exists() else Path(path)
        self.open_inside(shown.parent)
        index = self.icon_model.index(str(shown))
        if index.isValid():
            self.icons.setCurrentIndex(index)
            self.details.setCurrentIndex(index)
            self.icons.scrollTo(index)

    def with_holders(self, error, folder):
        """The error of a folder that would not be emptied or built into, with what the system says holds it (Windows). Each line is also in the Log. Nothing is closed."""
        from functional import deploy as deploying
        lines = deploying.holders(folder) if folder is not None else []
        for line in lines:
            self.say(line)
        return core.ZygoteError(str(error) + ('\n\n' + '\n'.join(lines) if lines else ''))

    def start_setup(self, folder):
        """Run setup in the deployment folder: the setup file of this system is started in a window of its own (one process, started by the Deploy press); it is the panel the person of the program sees."""
        from functional import os_open
        script = Path(folder) / os_open.setup_file_name()
        core.run_script(script)
        self.say(f'Started {script.name} in {folder}: its setup panel is open. Clear it when you have read it; the program is then ready.')

    def ask_drop(self, judged):
        """A dropped build that goes back to an older version (or has no version to compare): ask, and No is the default. Tests replace this."""
        box = QMessageBox(QMessageBox.Warning, 'Zygote', judged['text'], QMessageBox.Yes | QMessageBox.No, self)
        box.setDefaultButton(QMessageBox.No)                    # the safe answer is the default
        return box.exec() == QMessageBox.Yes

    def refuse_drop(self, judged):
        """A dropped build that is not an update of this project: said loudly, not unpacked, and it only talks. When the project it belongs to is found beside this one
        the box says where it is (and OK brings its window forward when it is open). There is no button that makes a new project here: recovery is a ZIP dropped on the
        Zygote icon or on a Zygote window with no project open. Tests replace this."""
        words = judged['text']
        right = judged.get('right')
        running = False
        if judged.get('wrong_name') is None:
            pass
        elif right is None:
            words += ('\n\nZygote did not find that project next to this one.\nIf you are trying to RECOVER it, drop the ZIP on the Zygote icon, or on a Zygote window '
                      'with no project open.')
        elif InstanceGuard.is_running(core.clean_path(right)):
            running = True
            words += f'\n\nYou have {right.name} open in another window. Press OK and it comes forward; drop the ZIP there.'
        else:
            words += f'\n\n{right.name} is here: {right}\nIt is not open. Open it the way you always do, then drop the ZIP on it.'
        box = QMessageBox(QMessageBox.Critical, 'Zygote - wrong project', '', QMessageBox.NoButton, self)
        box.setTextFormat(Qt.RichText)
        box.setText(f'<b>{html.escape(words).replace(chr(10), "<br>")}</b>')      # no color of its own: the dialog's words follow the brightness of the person's color (theme)
        ok = box.addButton('OK', QMessageBox.RejectRole)
        box.setDefaultButton(ok)
        box.exec()
        if running:
            InstanceGuard.ask_running(core.clean_path(right))
        return False

    def ask_new_project_place(self, zip_path, name):
        """Where the new project's folder goes: the person picks the folder it is made in (the folder NAME is made inside it). None = cancelled. Tests replace this."""
        desktop = Path.home() / 'Desktop'
        start = str(desktop if desktop.is_dir() else Path(zip_path).parent)
        chosen = QFileDialog.getExistingDirectory(self, f'Where should the new project {name} go? A folder called {name} is made inside the one you pick '
                                                  f'(one that is there already is moved aside, never deleted).', start)
        return Path(chosen) if chosen else None

    def open_zip_as_new_project(self, zip_path):
        """A build ZIP becomes a project of its own: asks where, unpacks there (an old folder of that name is moved aside, never deleted), opens it. With no project open it
        opens in this window; otherwise in a window of its own. This window's project is never written to."""
        zip_path = Path(zip_path)
        plan = core.inspect_zip(zip_path)
        name = core.new_project_name(plan)
        parent = self.ask_new_project_place(zip_path, name)
        if parent is None:
            self.say(f'Cancelled: {zip_path.name} was not opened as a project.')
            return None
        if self.project is not None and (parent / name).resolve() == Path(self.project).resolve():
            raise core.ZygoteError(f'{name} here is the project that is open now. Pick another folder for the new project.')
        if (parent / name).exists():                              # Z 2.20.7 (Luis): like git clone, a folder of that name there is refused; a second copy needs a name chosen on purpose
            text = f'{parent / name} is already there. Pick another folder, or make a new folder for this copy.'
            self.say(f'Refused: {text}')
            self.show_notice(text)
            return None
        dest, old = core.unpack_new_project(zip_path, parent)
        if old is not None:
            self.say(f'The folder {name} was already there: moved to {old.name} beside it (delete it when you no longer need it).')
        self.say(f'{zip_path.name} unpacked as the new project {dest}.')
        if self.project is None:
            self.drop_project(dest)
        else:
            self.open_in_own_window(dest)
        return dest

    def ask_stop_and_retry(self, files):
        """An update is blocked by files in use while a program started from the Console tab runs. True = stop THAT program and try again. Tests replace this."""
        shown = '\n  '.join(files[:8]) + (f'\n  … and {len(files) - 8} more' if len(files) > 8 else '')
        return QMessageBox.question(self, 'Zygote - update blocked', f'These files are in use:\n  {shown}\n\nThe program you started in the Console is still running. '
                                    'Stop it and try the update again?') == QMessageBox.Yes

    def install_zip(self, zip_path):
        """Take in one build ZIP. The guard judges it first (another project's build is refused, an older version is asked about); raises on any problem."""
        if self.project is None:                                # nothing to update: the ZIP can only become a project of its own
            return self.open_zip_as_new_project(zip_path)
        project = self.project
        self.show_toast(f'Updating from {Path(zip_path).name} …', hold=True)       # at the instant of the drop: a heavy project takes a while before "Updated"
        try:
            return self.install_checked(zip_path, project)
        finally:
            if getattr(self, 'toast', None) is not None and not self.toast.timer_started():
                self.close_toast()                              # no end toast came (cancelled, refused or failed): the "Updating" toast does not stay

    def install_checked(self, zip_path, project):
        plan = core.inspect_zip(zip_path)
        judged = core.check_drop(project, plan)
        if judged['verdict'] == 'refuse':
            self.close_toast()
            self.say(f'Refused: {Path(zip_path).name} is not an update of this project. Nothing was unpacked.')
            self.refuse_drop(judged)
            return None
        if judged['verdict'] != 'ok':
            self.close_toast()                                  # a question is on the screen: the toast would sit on top of it
            if not self.ask_drop(judged):
                self.say(f'Cancelled: {Path(zip_path).name} left alone')
                return None
            self.show_toast(f'Updating from {Path(zip_path).name} …', hold=True)
        try:
            report = self.install_asking(zip_path, project)
        except core.LockedFiles as error:
            if self.console is None or not self.console.is_running():
                raise
            self.close_toast()                                  # a question is coming
            if not self.ask_stop_and_retry(error.files):
                raise
            self.show_toast(f'Updating from {Path(zip_path).name} …', hold=True)
            self.console.stop(force=True)                        # one press, one program: the one this window started in its Console tab
            self.wait_until_ended(self.console)
            if self.console.is_running():
                raise core.ZygoteError('The program in the Console did not end. Nothing was changed.') from error
            self.say('The program in the Console was stopped; the update is tried again.')
            report = self.install_asking(zip_path, project)
        if report is None:
            self.say(f'Cancelled: {Path(zip_path).name} left alone (the locked files asked about were not decided)')
            return None
        self.update_revert_window()
        self.note(f'Installed {Path(zip_path).name}: {report["before"] or "?"} -> {report["after"] or "?"}' +
                  (f' ({len(report.get("kept", []))} locked kept)' if report.get('kept') else ''),
                  {'zip': Path(zip_path).name, 'before': report['before'], 'after': report['after'], 'changed': report.get('files', []),
                   'kept': report.get('kept', []), 'overridden': report.get('overridden', [])})
        self.refresh()
        core.record_landed(project, report)                         # Z 2.19.80: the chat holds what it made (its core is the one in that ZIP)
        self.pulled_settings(project, report.get('settings', {}))     # Z 2.19.126.89 (Luis): empty settings filled with a toast; changes of a setting that has a value are asked
        if getattr(self, 'chatbot_panel', None) is not None:
            self.chatbot_panel.refresh_send_light()
        direction = core.version_direction(report['before'], report['after'])
        headline = f'Updated {report["before"] or "?"} -> {report["after"] or "?"} ({direction})'
        self.say(f'{Path(zip_path).name}: {headline}, {report["written"]} files replaced  (Project > Revert project… puts them back)')
        if report.get('copy_error'):
            self.say('ERROR: ' + report['copy_error'])                  # Z 2.20.25.32: loud, the pull itself stands
        elif report.get('copy_kept'):
            self.say(f'A copy of this ZIP is kept in the zip folder as {report["copy_kept"]}' + (f'; deleted the oldest: {", ".join(report["copy_pruned"])}' if report.get('copy_pruned') else '') + '.')
        self.tell_copy_notes(report.get('copy_notes') or [])
        if report.get('core_kept'):
            sentence = core.core_guard_sentence(report['core_kept'])
            self.say(sentence)
            self.note(sentence)
            self.show_toast(sentence, seconds=8)                  # Z 2.19.80: nothing failed, so it is a calm toast; Send ZIP lights up (the chat's core is the old one)
        else:
            self.show_toast(f'Updated to {report["after"] or "?"}' + (f'  (older than {report["before"]})' if direction == 'back' else ''))
        names = core.protected_folders(report['skipped'])
        if names:
            self.say_protected('Not overwritten:', names)
        if report.get('odd'):
            self.show_skipped_names(project, report['odd'])
        reminder = [name for name, _icon in self.still_locked()]
        if reminder:
            self.say('Still locked (they stay locked): ' + ', '.join(reminder))
        if report.get('kept'):
            self.say(f'Locked, not replaced ({len(report["kept"])}): ' + ', '.join(report['kept'][:12]) + (' …' if len(report['kept']) > 12 else ''))
        if report.get('overridden'):
            self.say(f'Locked, replaced because you allowed it ({len(report["overridden"])}): ' + ', '.join(report['overridden'][:12]))
        if report['restart_needed']:
            self.offer_restart(headline)
        return report

    def show_skipped_names(self, project, odd):
        """Z 2.20.8 (Luis): names the pull did not write (letters outside plain ASCII): the Log names each one, then the panel lists them with Delete for the copies already on the disk. Tests replace this."""
        on_disk = core.odd_names_on_disk(project, odd)
        for rel in odd:
            self.say('Pull skipped a file whose name has letters outside plain ASCII: ' + rel.encode('ascii', 'backslashreplace').decode('ascii'))
        dialog = SkippedNamesDialog(project, odd, on_disk, self)
        dialog.exec()
        if dialog.removed:
            self.say(f'Deleted {len(dialog.removed)} copy(ies) of skipped names from the project.')
            self.refresh()

    def pulled_settings(self, project, settings):
        """Z 2.19.126.89 (Luis): what a pull did to Project settings. Filled (the setting was empty): said in the Log and one toast. Conflicts (the setting has a value and the ZIP's differs): nothing is changed
        until the person presses Agree in the dialog that lists each one and its panel; Disagree keeps this project's values."""
        filled, conflicts = settings.get('filled', []), settings.get('conflicts', [])
        if filled:
            lines = [core.settings_line(path, value) for path, value in filled]
            for line in lines:
                self.say(f'Pull filled in an empty setting: {line}')
            self.show_toast('The chatbot added: ' + '; '.join(f'{"/".join(path)} ({core.settings_panel(path)})' for path, _value in filled), seconds=8)
        if conflicts and self.ask_settings_changes([(core.settings_panel(path), '/'.join(path), mine, theirs) for path, mine, theirs in conflicts]):
            core.apply_settings_conflicts(project, conflicts)
            self.say('Pull: the chatbot\'s settings were taken: ' + '; '.join('/'.join(path) for path, _mine, _theirs in conflicts))
        elif conflicts:
            self.say('Pull: the chatbot\'s settings were NOT taken (Disagree): ' + '; '.join('/'.join(path) for path, _mine, _theirs in conflicts))

    def ask_settings_changes(self, rows):
        """The dialog of the settings the chatbot's ZIP would change: one line each (panel, setting, yours, the chatbot's). True = Agree. Tests replace this."""
        lines = '\n'.join(f'{panel}: {name}\n    yours: {mine!r}\n    chatbot: {theirs!r}' for panel, name, mine, theirs in rows)
        box = QMessageBox(QMessageBox.Question, 'Zygote - the chatbot changed settings', f'The pulled ZIP would change these Project settings (they already have a value):\n\n{lines}', QMessageBox.NoButton, self)
        agree = box.addButton('Agree', QMessageBox.AcceptRole)
        disagree = box.addButton('Disagree', QMessageBox.RejectRole)
        box.setDefaultButton(disagree)
        box.exec()
        return box.clickedButton() is agree

    def install_asking(self, zip_path, project):
        """core.install_zip, and when locked files in the ZIP need a decision, the panel asks. None = the person cancelled the panel (nothing was changed)."""
        try:
            return core.install_zip(zip_path, project)
        except core.HeldFiles as asked:
            self.close_toast()
            chosen = self.ask_held(asked.files)
            if chosen is None:
                return None
            self.show_toast(f'Updating from {Path(zip_path).name} …', hold=True)
            return core.install_zip(zip_path, project, set(chosen))

    def drag_in_progress(self):
        """Z 2.20.25.28 (Luis, SERIOUS): True while a mouse button is held anywhere Qt can tell (a file being dragged). No window of Zygote's opens then: a window opened under an OS drag leaves the drag ghost stuck on the
        cursor over Zygote, and the whole program had to be killed. Tests replace this."""
        return QApplication.mouseButtons() != Qt.MouseButton.NoButton

    def tell_copy_notes(self, notes):
        """Z 2.20.25.39 (Luis): what the zip folder check found (two copies of one version, same bytes or not): every sentence is in the Log; one that says the contents DIFFER is also in a window (a difference may be damage)."""
        for note in notes:
            self.say(note)
        warnings = [note for note in notes if note.startswith('WARNING')]
        if warnings:
            self.warn_copies('\n\n'.join(warnings))

    def warn_copies(self, words):
        """The window of a copy warning (tests replace this). Not modal: the person reads it and goes on."""
        box = QMessageBox(QMessageBox.Warning, 'Zygote - zip folder', words, QMessageBox.Ok, self)
        box.setWindowModality(Qt.NonModal)
        self.copy_warning = box
        box.show()

    def install_downloaded(self, zip_path, automatic=False):
        """A ZIP the Chatbot tab downloaded: the SAME path as a dropped ZIP (core guard, locked files, layout panel). After a successful install the downloaded file is deleted;
        cancelled or refused, it stays (the window keeps it waiting)."""
        self.auto_chain = automatic
        try:
            report = self.install_zip(zip_path)
        finally:
            self.auto_chain = False
        if report is not None:
            Path(zip_path).unlink(missing_ok=True)
            if not self.drag_in_progress():                                    # Z 2.20.25.28: no offer window under a drag; the Git offer follows its record (asked at the next pull), the unplaced offer too
                self.guarded_step('the Git ZIP offer', self.offer_held_git, self.project)         # Z 2.20.25.23 (Luis): the first pull of a project made from dropped code offers its kept .git
            if not self.drag_in_progress():                                    # Z 2.20.25.28: no offer window under a drag; the Git offer follows its record (asked at the next pull), the unplaced offer too
                self.guarded_step('the unplaced files offer', self.offer_unplaced, self.project)         # Z 2.20.25.27 (Luis): loose old-root files nothing placed may go into 'unplaced files'
            if not self.drag_in_progress():                                    # Z 2.20.25.28 (handoff item 5): a placeholder entry point that blocks a real RUN.bat is offered cleared, once
                self.guarded_step('the entry point offer', self.offer_clear_entry, self.project)
        return report

    def say_held_git(self, folder):
        """Z 2.20.25.23: a project made from a dropped folder that had a .git: the Log says it was kept apart (nothing of it goes to the chat)."""
        held = core.held_git(folder)
        if held is not None:
            self.say(core.chatbot_texts()['git_held_line'].format(count=held['count'], place=held['path']))

    def offer_held_git(self, project):
        """Z 2.20.25.23 (Luis): a pull landed; when the RECORD says a dropped folder's .git waits zipped in temp, ask once: set up Git (inflate it, the ZIP is deleted) or Not now (then ask whether to delete the ZIP or
        keep it, and say where it sits). Asked once either way: the record is forgotten after the answer. Nothing is decided by a ZIP merely lying in temp."""
        held = core.held_git(project)
        if held is None:
            return
        texts = core.chatbot_texts()
        place = str(held['path'])
        if self.ask_git_setup(texts['git_offer_ask'].format(place=place)):
            count = core.restore_held_git(project)
            self.say(texts['git_restored'].format(count=count))
            self.refresh()
            return
        if self.ask_git_delete(texts['git_keep_ask'].format(place=place)):
            core.delete_held_git(project)
            self.say(texts['git_deleted'])
        else:
            core.forget_held_git(project)
            self.say(texts['git_kept'].format(place=place))

    def offer_clear_entry(self, project):
        """Z 2.20.25.28: after a pull, once: the starter main.py still is the entry point and a real RUN.bat exists: ask to clear the entry (Yes), or leave it (No). Asked once either way. Tests replace ask_clear_entry."""
        bat = core.placeholder_entry_blocks_run_bat(project)
        if not bat:
            return
        texts = core.chatbot_texts()
        clear = self.ask_clear_entry(texts['entry_clear_title'], texts['entry_clear_ask'].format(bat=bat))
        core.clear_placeholder_entry(project, clear)
        if clear:
            self.say(texts['entry_cleared'].format(bat=bat))
            self.refresh()

    def ask_clear_entry(self, title, words):
        return QMessageBox.question(self, title, words) == QMessageBox.StandardButton.Yes

    def offer_unplaced(self, project):
        """Z 2.20.25.27: once, after the first pull of a project made from dropped code: the loose old-root files are listed, ticked; Continue moves the ticked ones into 'unplaced files' (kept out of ZIPs), Cancel moves
        nothing (and the offer is not made again). Nothing moves without that press."""
        names = core.unplaced_candidates(project)
        if not names:
            return
        texts = core.chatbot_texts()
        chosen = self.ask_unplaced(texts['unplaced_title'], texts['unplaced_ask'], names)
        count = core.move_unplaced(project, chosen or [])
        if count:
            self.say(texts['unplaced_done'].format(count=count))
            self.refresh()

    def ask_unplaced(self, title, ask, names):
        """The ticked names (all ticked at first), or None. Tests replace this."""
        from ui_ux.dialogs import TickListDialog
        dialog = TickListDialog(title, ask, [(n, n) for n in names], self, ticked=names)
        return dialog.chosen if dialog.exec() else None

    def ask_git_setup(self, words):
        """True = set up Git now. Tests replace this."""
        texts = core.chatbot_texts()
        box = QMessageBox(self)
        box.setWindowTitle(texts['git_offer_title'])
        box.setText(words)
        yes = box.addButton(texts['git_offer_yes'], QMessageBox.AcceptRole)
        box.addButton(texts['git_offer_no'], QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is yes

    def ask_git_delete(self, words):
        """True = delete the Git ZIP; False = keep it (the default). Tests replace this."""
        texts = core.chatbot_texts()
        box = QMessageBox(self)
        box.setWindowTitle(texts['git_keep_title'])
        box.setText(words)
        keep = box.addButton(texts['git_keep_keep'], QMessageBox.AcceptRole)
        delete = box.addButton(texts['git_keep_delete'], QMessageBox.DestructiveRole)
        box.setDefaultButton(keep)
        box.exec()
        return box.clickedButton() is delete

    def open_chatbot(self):
        """Chatbot button: the project's chat page (Project settings > Chatbot settings) in the Chatbot tab of the bottom area. One per project window; when it is open the button shows its tab."""
        project = self.need_project()
        panel = self.chatbot_panel
        if panel is not None and core.clean_path(panel.project) == core.clean_path(project):
            self.bottom_tabs.setCurrentWidget(panel)
            return
        chosen = core.chosen_chatbot(project)                 # '' : the panel shows its black page with the one button (Z 2.19.61)
        try:
            from ui_ux.chatbot_panel import ChatbotPanel
        except ImportError as error:
            raise core.ZygoteError(f'The web engine (PySide6 WebEngine) is not installed here, so the Chatbot cannot open. ({error})') from error
        if panel is not None:
            panel.close_for_zygote()                             # the panel of another project: it ends first (its project still counts it as open)
        panel = ChatbotPanel(self, project, chosen)
        panel.new_project = self.new_project_chat                     # Z 2.19.126.50: a blank session's chat introduces a brand new project
        panel.hello_due = panel.new_project and bool(chosen)
        panel.heard.connect(self.chatbot_heard)
        panel.log_line.connect(self.say)
        panel.changed_files.connect(lambda rows, shown=project: self.guarded(lambda: self.debugger.show_changed(shown, rows)))
        panel.working.connect(self.chatbot_working)
        panel.handoff_show.connect(self.show_handoff)
        panel.handoff_forget.connect(self.hide_handoff_bubble)
        panel.closed.connect(self.chatbot_closed)
        self.wire_helpers_list(panel)                                    # Z 2.19.107: the Helpers list of Main and of every helper is wired by this one method
        panel.closing.connect(self.close_helpers)
        panel.handoff_to_primary.connect(self.helper_handoff_to_primary)
        panel.permission_changed.connect(self.zip_permission_changed)
        panel.revised_waiting.connect(self.revised_is_waiting)         # Z 2.20.25.2: a revised block is in the chat: Take the answer turns yellow
        self.chatbot_panel = panel
        core.set_chatbot_open(project, True)                     # Z 2.19.52: a normal start opens it again until the person closes the tab
        panel.saved_zoom = core.zoom_levels(project).get('chat', 1.0)
        self.add_chatbot_tab(panel)
        panel.start()
        self.restore_helpers()                                   # Z 2.19.123: the helpers come back as they were (shown ones; hidden ones stay hidden)

    def add_chatbot_tab(self, panel):
        """The Chatbot tab goes in before the "+" tab and shows. It has no close button: like the Log and the Console it stays (it ends with the project or Zygote)."""
        index = self.bottom_tabs.addTab(panel, core.primary_name(self.project))      # Z 2.19.103: 'Chatbot Main'
        self.bottom_tabs.tab_bar.setTabData(index, core.PRIMARY_TAB)       # Z 2.19.95: its own color (the grey of its bar)
        self.tab_tools.addWidget(panel.bar)                      # its grey bar goes in the row under the tab names, like every tab's
        self.bottom_raise.add(panel.bar)
        self.bottom_tabs.setCurrentIndex(index)

    def remove_chatbot_tab(self):
        """The Chatbot tab goes away (the chat page has ended)."""
        panel = self.chatbot_panel
        if panel is None:
            return
        self.bottom_tabs.removeTab(self.bottom_tabs.indexOf(panel))
        self.bottom_raise.remove(panel.bar)
        self.tab_tools.removeWidget(panel.bar)
        panel.bar.setParent(panel)                               # the bar ends with its panel
        panel.setParent(None)
        self.chatbot_panel = None

    def chatbot_heard(self, text):
        """Everything the page and the Chatbot say: a toast and a Log line (kept as a part of the system: it shows what the web page says and what Zygote hears)."""
        self.say(f'Chatbot: {text}')
        if not self.is_page_chatter(text):                  # Z 2.19.111: the page's own loading chatter ("Page title: ...") is a Log line only, for Main as for a helper
            self.show_toast(f'Chatbot: {text}')

    @staticmethod
    def is_page_chatter(text):
        return text.startswith('Page')

    def helper_heard(self, panel, text):
        """What a helper says: always a Log line; a toast only while its tab is in front and never for the page's loading chatter (a helper in the back is quiet)."""
        self.say(f'Chatbot: (helper) {text}')
        if self.bottom_tabs.currentWidget() is panel and not self.is_page_chatter(text):
            self.show_toast(f'Chatbot: {text}')

    def project_log_heard(self, text):
        """What the Project log tab says: a Log line and a toast (red when it tells of an error)."""
        self.say(text)
        if text.startswith('ERROR'):
            self.show_warning_toast(text)
        else:
            self.show_toast(text)

    def chatbot_working(self, text):
        """Build ZIP started: a toast (a held one would wait for the next toast with an event loop inside it, and the page's own messages come in meanwhile). The result's toast replaces it."""
        self.say(f'Chatbot: {text}')
        self.show_toast(f'Chatbot: {text}')

    # ---- chatbot helpers (Z 2.19.92) -------------------------------------------------------------------------------------
    def go_to_primary(self):
        """A helper's right-click Go to primary chatbot: the primary's tab is shown."""
        if self.chatbot_panel is None:
            raise core.ZygoteError('The primary chatbot is not open.')
        self.bring_forward()
        self.bottom_tabs.setCurrentWidget(self.chatbot_panel)

    def wire_helpers_list(self, panel):
        """Z 2.19.107: the one place where a bar's Helpers list is connected (Main's bar and every helper's bar): a pick of a closed helper, New helper, Main."""
        panel.helper_wanted.connect(self.open_helper)
        panel.helper_stay.connect(lambda: self.guarded(functools.partial(self.open_helper, '', True)))
        panel.helper_quiet.connect(lambda helper_id: self.guarded(functools.partial(self.open_helper, helper_id, True)))
        panel.primary_wanted.connect(self.go_to_primary)

    def open_helper(self, helper_id='', stay=False):
        """Chatbot helpers menu: '' = a NEW helper chat (a new tab, a new conversation that knows nothing), else a saved helper opens again. It shares the main chat's sign-in."""
        primary = self.chatbot_panel
        if primary is None or not primary.url:
            raise core.ZygoteError('Choose and open the main chatbot first: a helper uses its sign-in.')
        project = self.need_project()
        new = not helper_id
        if new:
            core.check_helper_room(len(core.helpers(project)))               # Z 2.19.106: the one check of the limit counts the helpers that exist
            record = core.add_helper(project, primary.url, color=core.next_helper_color([one['color'] for one in core.helpers(project)]))      # Z 2.19.98: from the SAVED helpers (hidden ones too; a deleted one frees its color): no two helpers share a color
        else:
            record = core.helper_record(project, helper_id)
            if record is None:
                raise core.ZygoteError('That helper is not saved any more.')
            if helper_id in self.helper_panels:
                self.show_helper(self.helper_panels[helper_id])
                return
            if record.get('hidden'):
                core.update_helper(project, helper_id, hidden=False)           # Z 2.19.123: opened again by the person (the Helpers button): it is shown from now on
        from ui_ux.chatbot_panel import ChatbotPanel, HELPER_BUBBLE
        address = record['url']                                              # Z 2.19.101.1: a NEW helper has no address: its picker shows first and nothing loads before the pick (it never starts on the primary's chatbot)
        panel = ChatbotPanel(self, project, address, helper=record['id'])
        panel.bubble_due = new                                               # Z 2.19.102: the welcome bubble shows when the pick is made
        panel.heard.connect(functools.partial(self.helper_heard, panel))      # Z 2.19.103: a helper in the back is quiet
        panel.log_line.connect(self.say)
        panel.changed_files.connect(lambda rows, shown=project: self.guarded(lambda: self.debugger.show_changed(shown, rows)))      # Z 2.19.123.2: a helper's right click on Push ZIP lists its changed files (nothing was connected: it showed nothing)
        panel.working.connect(self.chatbot_working)
        panel.handoff_to_primary.connect(self.helper_handoff_to_primary)
        panel.permission_changed.connect(self.zip_permission_changed)
        self.wire_helpers_list(panel)                                      # Z 2.19.107: the same wiring as Main's (a helper's bar never reopened a closed helper: its quiet and New helper signals were not connected)
        panel.rename_wanted.connect(self.helper_rename_wanted)
        panel.delete_wanted.connect(lambda: self.guarded(functools.partial(self.remove_helper, panel)))
        panel.closed.connect(functools.partial(self.helper_closed, record['id']))
        self.helper_panels[record['id']] = panel
        place = record.get('window')
        if place and self.on_a_screen({'x': place[0], 'y': place[1], 'w': place[2], 'h': place[3]}):
            self.open_helper_window(panel, record, place)                   # Z 2.19.107.1: it was in a window of its own: it comes back there, where it was and as big
        else:
            self.dock_helper(panel, record, stay=stay)
        if address:
            panel.start()                                                     # a saved helper opens its own chat; a new one waits for the picker (connect_address starts it)
        if new:
            self.show_helper(panel)                                           # Z 2.19.123.3: a helper made now comes to the front with focus (the chatbot drop list is right there); the ones that come back with the main chat do not

    def show_helper(self, panel):
        """Z 2.19.123.2: a helper that is open comes to the front: its tab is shown, or its own window is raised above the others (it stayed buried behind them)."""
        for window in [one for one in self.torn if one.page is panel]:
            bring_to_front(window)
            return
        self.bottom_tabs.setCurrentWidget(panel)

    def open_helper_window(self, panel, record, place):
        """A saved helper that was in a window of its own opens in one again, at its saved place and size (the same window as a tear: `shell_window`)."""
        window = self.shell_window(panel, core.helper_full_name(record['name']), record['color'], QPoint(place[0] + 80, place[1] + 12))
        window.setGeometry(*place)
        return window

    def remember_helper_window(self, window):
        """Z 2.19.107.1: where a helper's own window is (x, y, width, height) is kept in the helper's record (this computer only): when the window is let go of, closed, or Zygote closes."""
        if isinstance(window.page, ShellPage) or not getattr(window.page, 'helper', None) or self.project is None:
            return
        place = window.geometry()
        core.update_helper(self.project, window.page.helper, window=[place.x(), place.y(), place.width(), place.height()])

    def forget_helper_window(self, page):
        """A helper that was put back among the tabs on purpose opens among the tabs next time."""
        if not isinstance(page, ShellPage) and getattr(page, 'helper', None) and self.project is not None:
            core.update_helper(self.project, page.helper, window=None)

    def dock_helper(self, panel, record, stay=False):
        """The helper's tab before the "+" tab, in its color pair, its grey bar in the row under the tab names."""
        self.tab_tools.addWidget(panel.bar)
        self.bottom_raise.add(panel.bar)
        index = self.bottom_tabs.add_shell_page(panel, core.helper_full_name(record['name']), record['color'], None)      # Z 2.19.123: a helper's tab has no X: the only way to hide a helper is its right-click Hide this helper (the Helpers button brings it back)      # Z 2.19.100: the tab says Chatbot in front, once
        if not stay:
            self.bottom_tabs.setCurrentIndex(index)                         # Z 2.19.102: the Helpers button's New helper only sets the tab up (stay); the right-click item moves in

    def helper_renamed(self, page, text):
        """A helper's tab was renamed: its record keeps the name (every helper has its own: a used name is refused loudly and the old name stays), and its bar and window say it too."""
        if page is self.chatbot_panel and not getattr(page, 'helper', None):
            core.set_primary_name(self.project, text)                    # Z 2.19.103: the main chatbot keeps its name too (the same path as a helper)
            self.bottom_tabs.setTabText(self.bottom_tabs.indexOf(page), core.primary_name(self.project))
            return
        if not getattr(page, 'helper', None):
            return
        text = core.helper_full_name(text) if text.strip() else ''
        try:
            core.update_helper(self.project, page.helper, name=text)
            self.refresh_chat_looks()                             # Z 2.19.126.51: the folder shows the new name at once
        except core.ZygoteError as error:
            kept = core.helper_full_name((core.helper_record(self.project, page.helper) or {}).get('name', core.HELPER_DEFAULT_NAME))
            at = self.bottom_tabs.indexOf(page)
            if at >= 0:
                self.bottom_tabs.setTabText(at, kept)
            self.say(str(error))
            return
        at = self.bottom_tabs.indexOf(page)
        if at >= 0:
            self.bottom_tabs.setTabText(at, text)
        page.set_helper_name(text)
        for window in [one for one in self.torn if one.page is page]:
            window.name = text
            window.setWindowTitle(f'{text} - Zygote Chatbot Helper')

    def helper_rename_wanted(self, panel):
        """The name on the helper's bar was clicked: docked, the box opens over its tab; in a window of its own, a small box asks."""
        at = self.bottom_tabs.indexOf(panel)
        if at >= 0:
            self.bottom_tabs.rename_in_place(at)
            return
        for window in [one for one in self.torn if one.page is panel]:
            name = self.ask_helper_name(window.name)
            if name:
                self.helper_renamed(panel, name)

    def ask_helper_name(self, current):
        """The new name of a helper in a window of its own ('' = cancelled). Tests replace this."""
        text, ok = QInputDialog.getText(self, 'Zygote', 'Name of this helper:', text=current)
        return text.strip() if ok else ''

    def name_of_helper(self, panel):
        at = self.bottom_tabs.indexOf(panel)
        if at >= 0:
            return self.bottom_tabs.tabText(at)
        return core.helper_full_name((core.helper_record(self.project, panel.helper) or {}).get('name', core.HELPER_DEFAULT_NAME))

    def hide_helper(self, panel):
        """Z 2.19.95: the tab's X, the window's X, "Hide this helper": the helper's tab or window ends and its record stays saved; it opens again from the primary's Chatbot helpers list."""
        helper_id = panel.helper
        panel.view.load(QUrl('about:blank'))                       # the chat is let go of at once; the page itself ends with the main chat (ending one web page while another lives crashes the web engine)
        self.helper_panels.pop(helper_id, None)
        self.take_helper_tab(panel)
        self.parked_helpers.append(panel)

    def hide_helper_by_person(self, panel):
        """Z 2.19.123: "Hide this helper" (the tab's right-click): the helper ends AND its record says hidden, so it stays hidden after a restart. The Helpers button opens it again."""
        core.update_helper(self.project, panel.helper, hidden=True)
        self.hide_helper(panel)

    def restore_helpers(self):
        """Z 2.19.123: every saved helper that was not hidden comes back with the main chat (tab, or its own window where it was). A helper that cannot open says so in the Log."""
        primary = self.chatbot_panel
        if primary is None or not primary.url:
            return
        for record in core.shown_helpers(self.project):
            if record['id'] in self.helper_panels:
                continue                                                    # Z 2.19.123.3: one that is already open stays as it is (a pick, not this, brings it forward)
            try:
                self.open_helper(record['id'], True)
            except core.ZygoteError as error:
                self.say(f'Helper {record["name"]} did not come back: {error}')

    def remove_helper(self, panel):
        """Delete chatbot (a helper's right-click): the helper's tab ends and Zygote's record of it is deleted (the chat stays on the chatbot's site). Asks first."""
        if not self.ask_remove_helper(self.name_of_helper(panel)):
            return
        self.end_chat(panel.helper, panel)
        dialog = getattr(self, 'chatbot_settings_dialog', None)
        if dialog is not None:
            dialog.refresh_helpers()                               # Z 2.19.98: an open Chatbot settings panel shows the helpers that are left

    def end_chat(self, helper_id, panel):
        """The ONE end of a chat (Delete chatbot in the tab menu and the trash can of the Chatbot settings): its tab ends, its record goes, its folder leaves all four places (functional/chat_places.py), and
        the second guard asks about its downloads. The friendly name is read before the record goes."""
        label = core.chat_label(self.project, helper_id)
        keep = not self.ask_delete_downloads(label)
        if panel is not None:
            self.hide_helper(panel)
        core.remove_helper(self.project, helper_id)
        from functional.chat_places import ChatPlaces
        for line in ChatPlaces(self.project).remove(helper_id, 'keep' if keep else 'delete', label):
            self.say(f'Chat {label} deleted: {line}')
        self.refresh_chat_looks()

    def ask_delete_downloads(self, label):
        """The second guard of Delete chatbot: True = delete the chat's downloads too; No keeps them (the folder is renamed with the chat's name and the date and time, and is no longer Zygote's). Tests replace this."""
        return QMessageBox.question(self, 'Zygote', f'Delete the downloads of "{label}" too?\n\nNo keeps them: the folder is renamed {label}_<date and time> and you delete it by hand when you like.') == QMessageBox.Yes

    def refresh_chat_looks(self):
        """Z 2.19.126.51: a chat's folder name and colour change at once (a rename, a new colour, a deleted chat): the workbench draws its names again."""
        if self.project is None:
            return
        for model in (self.tree_model, self.icon_model):
            model.set_held(model.held)

    def ask_remove_helper(self, name):
        """True = remove it. Tests replace this."""
        return QMessageBox.question(self, 'Zygote', f'Delete the chatbot "{name}"?\n\nZygote forgets it for good. The chat itself stays on the chatbot site.') == QMessageBox.Yes

    def take_helper_tab(self, panel):
        """The helper's tab and grey bar leave the window (the panel itself goes on, hidden). A helper in a window of its own: the window ends."""
        for window in [one for one in self.torn if one.page is panel]:
            self.torn.remove(window)
            window.layout().removeWidget(panel)
            window.layout().removeWidget(window.bar)
            window.bar.raise_button.clicked.disconnect(window.dock_wanted)
            window.bar.set_docking(False)
            window.hide()
            window.deleteLater()
            panel.bar.setParent(panel)
            panel.hide()
            return
        self.bottom_tabs.removeTab(self.bottom_tabs.indexOf(panel))
        self.bottom_raise.remove(panel.bar)
        self.tab_tools.removeWidget(panel.bar)
        panel.bar.setParent(panel)
        panel.hide()

    def helper_closed(self, helper_id):
        panel = self.helper_panels.pop(helper_id, None)
        if panel is None:
            return
        self.take_helper_tab(panel)
        panel.setParent(None)

    def helper_handoff_to_primary(self, helper_panel, path):
        """Send handoff on a helper: the file is attached to the MAIN chat with one short line. Without the main chat there is nowhere to send it."""
        primary = self.chatbot_panel
        if primary is None:
            raise core.ZygoteError('The main chatbot is not open: open it first, then press Send handoff again.')
        primary.attach_file(Path(path), f'{core.helper_short_name(helper_panel.helper_name())} sending to {core.helper_short_name(core.primary_name(self.project))}: HANDOFF attached', True)      # Z 2.19.104: the envelope's words
        helper_panel.handoff_sent(Path(path))

    def send_terminal_to_main(self, name, text):
        """Z 2.19.126.56: right-click > Send to Main in the Console or a shell: the text (the selection, else the whole screen) is attached to the MAIN chat with one short line."""
        if not text.strip():
            self.say(f'{name}: nothing to send (the screen is empty).')
            return
        primary = self.chatbot_panel
        if primary is None:
            raise core.ZygoteError('The main chatbot is not open: open it first, then use Send to Main again.')
        folder = core.downloads_folder(self.project)
        folder.mkdir(parents=True, exist_ok=True)
        carrier = folder / 'terminal_text.txt'
        carrier.write_text(text + '\n', encoding='utf-8')
        primary.attach_file(carrier, f'Text from the {name} tab attached', False)

    def send_page_to_primary(self, panel, path, line):
        """Z 2.19.107: Send page: the scrubbed capture is attached to the MAIN chat with one short line (the file stays: it is the kept copy)."""
        primary = self.chatbot_panel
        if primary is None:
            raise core.ZygoteError('The main chatbot is not open: the page was kept, but there is nowhere to send it.')
        primary.attach_file(Path(path), line, True)

    def close_helpers(self):
        for panel in list(self.helper_panels.values()) + self.parked_helpers:
            panel.close_for_zygote()
        self.parked_helpers = []                               # a helper cannot live without the main chat's sign-in: it ends first

    def chatbot_closed(self):
        self.remove_chatbot_tab()
        self.say('Chatbot: tab closed.')

    def still_locked(self):
        """The locked items at the top of the project, as [(name, icon)] with the icons the workbench shows (a folder counts when anything in it is locked): the reminder strip."""
        project = self.project
        if project is None:
            return []
        names = sorted({entry.split('/')[0] for entry in core.held_list(project)}, key=str.casefold)
        found = []
        for name in names:
            path = Path(project) / name
            if not path.exists():
                continue
            node = self.icon_model.find(path)
            icon = self.icon_model.data(self.icon_model.index_of(node), Qt.DecorationRole) if node is not None else self.icon_model.file_icon(path)
            found.append((name, icon))
        return found

    def ask_held(self, files):
        """The panel of the locked files a ZIP carries that Zygote cannot call stale. The files ticked (replaced this once; they stay locked), or None for Cancel. Tests replace this."""
        dialog = HeldFilesDialog(files, self, self.still_locked())
        return dialog.chosen if dialog.exec() == QDialog.Accepted else None

    def show_toast(self, text, hold=False, seconds=None, over=None):
        """A message over the window that goes away by itself after about two seconds (the person sees at once which version was taken). The one before it is closed first.
        hold = True keeps it until the next toast or close_toast (work that takes a while). seconds = how long a short text stays (otherwise it scales with the text)."""
        self.put_toast(text, hold, False, seconds=seconds, over=over)      # Z 2.19.125: over = the window the person works in

    def show_click_toast(self, text, over=None):
        """Z 2.19.123.3: a toast that stays until the person's next click or key press (never a clock). A newer toast, or close_toast, ends it too.
        Z 2.19.123.4: over = the window the person is looking at (a helper in a window of its own): the toast sits on IT, not behind it."""
        self.close_toast()
        self.put_toast(text, True, False, over=over)
        if getattr(self, 'toast', None) is not None:
            self.click_closer = ClickCloser(self.close_toast)

    def show_warning_toast(self, text):
        """The red toast: something the person must act on (a ZIP carrying an old core). Five seconds, the theme's error color. Same machinery as show_toast."""
        self.put_toast(text, False, True)

    def under_construction(self, key):
        """The convention of ui_ux\\construction.py: a marked part shows "Under construction" with the hard hat. Only the toast: the caller goes on with the action."""
        if construction.is_marked(key):
            self.put_toast(construction.TEXT, False, False, core.CONSTRUCTION_ICON)

    def run_marked(self, key, action, *arguments):
        """Press of something marked: the toast, then the action itself (nothing is blocked)."""
        self.under_construction(key)
        return action(*arguments)

    def put_toast(self, text, hold, warning, icon=None, seconds=None, over=None):
        if hasattr(self, 'log') and text != getattr(self, 'last_logged', None):
            self.say(text)                                         # Z 2.19.79: every toast is also a line in the Zygote log (not twice when the same words were just logged)
        if not any(text.startswith(one) for one in core.toasts_shown()):   # Z 2.19.118: toasts are off unless the person named one (data/toasts_shown.json): the Log line above (and the voice) are all there is
            return
        self.let_held_toast_be_seen()
        self.close_toast()
        history = over if over is not None else self.question_parent()      # Z 2.19.84: with the Project history window open the toast shows on IT (it would be hidden behind that window); Z 2.19.123.4: a window asked for (a torn helper) the same
        self.toast = Toast(history, text, hold, warning, icon, seconds, self.chatbot_tab_anchor() if history is self else None)
        if hold:
            QApplication.processEvents()                       # painted now, before the work that blocks this thread starts

    def chatbot_tab_anchor(self):
        """Z 2.19.84: where a toast's top-left corner goes (a QPoint in window coordinates): the left edge of the Chatbot tab, below the tab strip and the chat bar under it (inside the chat
        area, it follows the splitter). None while the chat is not open: the toast then sits a quarter of the way down."""
        panel = self.chatbot_panel
        index = self.bottom_tabs.indexOf(panel) if panel is not None else -1
        if index < 0 or not self.bottom_tabs.tab_bar.isVisible():
            return None
        tab_bar = self.bottom_tabs.tab_bar
        rect = tab_bar.tabRect(index)
        return tab_bar.mapTo(self, QPoint(rect.left(), rect.bottom())) + QPoint(0, ToolRow.bar_height() + 4)

    def let_held_toast_be_seen(self):
        """A held toast (Updating) that the next toast would replace within a blink is left on screen until it has been seen for Toast.MINIMUM_HELD seconds."""
        toast = getattr(self, 'toast', None)
        if toast is None or toast.closed or not toast.held:
            return
        while toast.seen_for() < Toast.MINIMUM_HELD:
            QApplication.processEvents()
            QThread.msleep(25)

    def close_toast(self):
        closer = getattr(self, 'click_closer', None)
        if closer is not None:
            self.click_closer = None
            closer.release()
        toast = getattr(self, 'toast', None)
        if toast is not None:
            toast.close_toast()
            self.toast = None

    def ask_replace_asset(self, dest):
        """A dropped asset has the name of one that is already there. True = replace it. Tests replace this."""
        return QMessageBox.question(self, 'Zygote', f'{dest.name} is already in {dest.parent.name}.\nReplace it?') == QMessageBox.Yes

    def drop_asset(self, path):
        """A file that is not a ZIP was dropped: a known asset type is copied into its folder under app_tree\\assets (it asks before replacing a file).
        Any other type raises, loudly, with the types that are taken."""
        project = self.need_project()
        dest = core.asset_destination(project, path)
        if dest.exists() and not self.ask_replace_asset(dest):
            self.say(f'Cancelled: {dest.name} left as it is')
            return None
        core.add_asset(project, path)
        self.say(f'{dest.name} copied into app_tree\\assets\\{dest.parent.name}')
        self.show_toast(f'Added {dest.name} to assets\\{dest.parent.name}')
        self.refresh()
        return dest

    def choose_snapshot(self, snapshots):
        """Show the revert window (it stays open beside Zygote; its Revert press calls revert_chosen). Returns None: the pick comes later, from the window. Tests replace this."""
        window = getattr(self, 'revert_window', None)
        if window is None:
            window = RevertDialog(snapshots, self)
            window.revert_requested.connect(self.revert_pressed)
            self.revert_window = window
        else:
            window.set_snapshots(snapshots)
        window.show()
        window.raise_()
        return None

    def update_revert_window(self):
        """A ZIP was dropped (or a revert used snapshots up): an open revert window and the open history window show what is on the disk now."""
        window = getattr(self, 'revert_window', None)
        if window is not None and window.isVisible() and self.project is not None:
            window.set_snapshots(core.list_snapshots(self.project))
        self.update_history_window()

    def refresh_core_light(self):
        """The Chatbot bar's Update core button follows the core's version (it is there only while the core is behind)."""
        self.refresh_core_header()
        if self.chatbot_panel is not None:
            self.chatbot_panel.refresh_core_state()

    def update_history_window(self):
        """The open Project history window lists what is on the disk now (the drop snapshots, the kept cores and the core's history)."""
        window = getattr(self, 'help_window', None)
        if isinstance(window, HistoryWindow) and shiboken6.isValid(window) and window.isVisible() and self.project is not None:
            window.set_snapshots(core.list_snapshots(self.project))
            window.set_core(core.list_core_snapshots(self.project), core.load_core_history(self.project))

    def question_parent(self):
        """The window a question is centered on: the open Project history window when it asked, else this window."""
        window = getattr(self, 'help_window', None)
        return window if isinstance(window, HistoryWindow) and shiboken6.isValid(window) and window.isVisible() else self

    def archive_done(self, where):
        self.say(where)
        self.show_toast(where)

    def ask_delete_snapshots(self, count):
        """Delete asks first. No is the default. Tests replace this."""
        return QMessageBox.question(self.question_parent(), 'Zygote — delete snapshots', f'Delete {count} snapshot{"s" if count != 1 else ""} of dropped ZIPs?\n'
                                    'The project itself is not changed. Going back to a drop older than a deleted one will not undo what the deleted drop changed.',
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def ask_revert_project(self, plan):
        """Revert asks first: how many drops it undoes, which ZIPs, and the versions. No is the default. Tests replace this."""
        drops = plan['drops']
        return QMessageBox.question(self.question_parent(), 'Zygote — revert project',
                                    f'Put the project back to {plan["version_before"] or "?"} (now {plan["version_after"] or "?"})?\n\n'
                                    f'This undoes {drops} drop{"s" if drops != 1 else ""}: {", ".join(plan["zips"])}.\n'
                                    'The files those drops changed go back to how they were; files they added are removed. Zygote may need to restart.',
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes

    def delete_snapshots_pressed(self, names):
        self.guarded(functools.partial(self.delete_snapshots_chosen, names))

    def delete_snapshots_chosen(self, names):
        project = self.need_project()
        if not self.ask_delete_snapshots(len(names)):
            return
        count = core.delete_snapshots(project, names)
        self.update_revert_window()
        self.say(f'{count} snapshot{"s" if count != 1 else ""} of dropped ZIPs deleted ({", ".join(names)}).')
        self.show_toast(f'{count} snapshot{"s" if count != 1 else ""} deleted')

    def revert_core_pressed(self, name):
        self.guarded(functools.partial(self.revert_core_chosen, name))

    def revert_core_chosen(self, name):
        """Put an old core back (the same files an Update core would have copied, from the snapshot). The core now there is kept, so this can be undone."""
        project = self.need_project()
        if project == core.ZYGOTE_ROOT:
            raise core.ZygoteError('This is the installed Zygote itself: it has no project core to put back.')
        report = core.revert_core(project, name)
        self.update_history_window()
        self.refresh_core_light()
        self.refresh()
        self.say(f'Core put back: {report["from"] or "none"} -> {report["to"]}. The core that was there is kept.')
        self.show_toast(self.core_toast('Core reverted', report['to']))

    def revert_project(self):
        project = self.need_project()
        chosen = self.choose_snapshot(core.list_snapshots(project))
        if chosen is None:
            return
        self.revert_chosen(chosen)

    def revert_pressed(self, chosen):
        self.guarded(functools.partial(self.revert_chosen, chosen))

    def revert_chosen(self, chosen):
        project = self.need_project()
        if not self.ask_revert_project(core.revert_plan(project, chosen)):
            return
        report = core.revert_project(project, chosen)
        self.update_revert_window()
        self.note(f'Reverted {report["drops"]} drop(s): {report["version_after"]} -> {report["version_before"] or "?"}')
        self.refresh()
        self.say(f'Reverted {report["drops"]} drop(s) ({", ".join(report["zips"])}): {report["restored"]} files restored, '
                 f'{report["removed"]} new files removed ({report["version_after"]} -> {report["version_before"] or "?"})')
        if report['restart_needed']:
            direction = core.version_direction(report['version_after'], report['version_before'])
            self.offer_restart(f'Rolled back {report["version_after"]} -> {report["version_before"] or "?"} ({direction})')

    def ask_restart(self, headline):
        """Zygote's own files changed. True when the person presses Restart now."""
        box = QMessageBox(self)
        box.setWindowTitle('Zygote')
        text = f'{headline}\n\nZygote\'s own files changed. Restart to run this version. You can restart later: this window keeps running the old code until then.'
        if self.chatbot_panel is not None:
            text += '\n\nThe voice connection in the Chatbot tab will be cut off while Zygote restarts, and the tab opens again after.'
        box.setText(text)
        restart = box.addButton('Restart now', QMessageBox.AcceptRole)
        box.addButton('Later', QMessageBox.RejectRole)
        box.exec()
        return box.clickedButton() is restart

    def offer_restart(self, headline):
        """Z 2.19.124.3: one simple box, never a self-restart (two windows used to restart on their own and left two Zygotes): Restart required, save your work, a single Restart button."""
        self.say(f'{headline}: Zygote runs the old code until it restarts.')
        self.show_restart_required()

    def show_restart_required(self):
        """The 'Restart required. Save your work, please.' box: not modal (the person finishes what they are doing), one button; pressing it is the only thing that restarts this window."""
        if self.restarting:                                       # Z 2.19.125.1: Restart was pressed: no second box while the window is going away
            return
        if self.restart_box is not None:
            self.restart_box.raise_()
            return
        texts = core.chatbot_texts()
        box = QMessageBox(self)
        box.setWindowTitle(texts['restart_title'])
        box.setText(texts['restart_required'])
        button = box.addButton(texts['restart_button'], QMessageBox.AcceptRole)
        button.clicked.connect(functools.partial(self.restart, updated=True))
        box.finished.connect(self.restart_box_closed)
        box.setWindowModality(Qt.NonModal)
        self.restart_box = box
        box.show()

    def restart_box_closed(self, _result=0):
        self.restart_box = None
        self.stale_open = False                                       # closed with the X: it comes back at the next activation, because the restart is still required

    def restart(self, updated=False):
        """Start the new Zygote and close this one. When the Chatbot tab is open it comes back after the restart (the new Zygote gets the message --chatbot)."""
        self.restarting = True                                 # Z 2.19.125.1: set FIRST: the window's activation while the new Zygote starts must not put up another box
        self.say('Zygote is restarting. If it does not come back by itself, start Zygote again by hand.')          # in the Log: the window closes at once, a toast would go with it
        if self.chatbot_panel is not None:
            self.chatbot_panel.close_for_zygote()              # Z 2.20.25.5 (Luis): the chat page and its profile end BEFORE the new Zygote starts, so the sign-in is released for it (the "open" record stays for the next start)
            core.restart_zygote(self.project, updated, chatbot=True)
        else:
            core.restart_zygote(self.project, updated)      # one process, started by a button
        self.restarting = True                                 # Z 2.19.123: close, then open: the name is let go and the close never waits on a question
        if self.instance is not None:
            self.instance.release()
        self.close()

    # ---- events ----------------------------------------------------------------------------------------------
    def dragged_paths(self, event):
        """The files of a drag from OUTSIDE this window (Explorer, the desktop, another Zygote window: its source is not here). Empty for a drag that began in this window."""
        if event.source() is not None or not event.mimeData().hasUrls():
            return []
        return [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]

    def drop_refusal(self, paths, target=''):
        """Z 2.20.4 (Luis): the ONE decision about a drop on the workbench: '' = it may be copied, else the reason in words. The cursor shows it while dragging, and the release acts on the same answer (nothing is decided twice)."""
        if self.project is None:
            return ''
        if self.is_zygote_itself():
            if any(not path.is_dir() for path in paths) and not core.allow_adding(self.project):
                return 'Zygote is protected: nothing was added. Zygote > Allow adding files to Zygote turns adding on.'
            return ''
        folder = target if target and Path(target).is_dir() else (self.shown_folder() or str(self.project))
        return '' if core.can_create_in(self.project, folder) else core.refusal_reason(self.project, folder)

    def workbench_drag(self, event, target=''):
        """The workbench's cursor: copy when the drop may be copied, the no-drop sign when not. Any file from anywhere (the desktop, another Zygote window) is a copy."""
        paths = self.dragged_paths(event)
        reason = self.drop_refusal(paths, target) if paths else ''
        if paths and not reason:
            self.told_for = None
            event.acceptProposedAction()
        else:
            event.ignore()
            if reason and getattr(self, 'told_for', None) != reason:                # Z 2.20.5 (Luis): the refusal is told once while the pointer is over (a toast), never silently
                self.told_for = reason
                self.show_toast(reason)

    def header_zip(self, event):
        """The one Zygote project ZIP over the title bar (or None): remembered for the whole drag, because reading a ZIP at every mouse move would be slow."""
        paths = self.dragged_paths(event)
        key = tuple(str(path) for path in paths)
        if getattr(self, 'drag_key', None) != key:
            self.drag_key, self.drag_zip = key, None
            if len(paths) == 1 and paths[0].suffix.lower() == '.zip' and paths[0].is_file():
                try:
                    plan = core.inspect_zip(paths[0])
                    self.drag_zip = None if core.is_zygote_build(plan) else paths[0]
                except core.ZygoteError:
                    self.drag_zip = None                              # not a build ZIP: the no-drop sign says so
        return self.drag_zip

    def dragEnterEvent(self, event):
        """The title bar and everything that is not the workbench. With no project open it takes what it always took; with one open only a real Zygote project ZIP may be dropped here."""
        self.drag_key = None
        if self.project is None:
            if self.dragged_paths(event):
                event.acceptProposedAction()
            return
        if self.header_zip(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event) if self.project is None else (event.acceptProposedAction() if self.header_zip(event) else event.ignore())

    def dragLeaveEvent(self, event):
        self.drag_key = None
        self.told_for = None
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        """A drop on the title bar: a real Zygote project ZIP opens the preview (nothing is written until Open). With no project open the old behavior stays."""
        if self.project is None:
            self.workbench_drop(event)
            return
        path = self.header_zip(event)
        self.drag_key = None
        if path is None:
            event.ignore()
            return
        event.acceptProposedAction()
        self.guarded(functools.partial(self.preview_zip, path))

    def zip_summary(self, zip_path):
        """What the preview shows about a Zygote project ZIP, read from the ZIP only: name, version, core version, files, and whether it is the open project."""
        plan = core.inspect_zip(zip_path)
        core_text = ''
        with zipfile.ZipFile(zip_path) as archive:
            member = plan['strip'] + '.zygote/core/VERSION.txt'
            if member in archive.namelist():
                core_text = archive.read(member).decode('utf-8').strip()
        same = self.project is not None and core.version_name(plan['version']) in core.project_names(self.project)
        return {'name': core.new_project_name(plan), 'version': plan['version'], 'core': core_text or '?', 'files': len(plan['write']), 'same': same}

    def ask_zip_preview(self, summary):
        """The small window of a ZIP dropped on the title bar: its header facts, Open as project or Cancel. True = open. Tests replace this."""
        return ZipPreviewDialog(summary, self).exec() == QDialog.Accepted

    def preview_zip(self, zip_path):
        summary = self.zip_summary(zip_path)
        self.bring_forward()
        if not self.ask_zip_preview(summary):
            self.say(f'Cancelled: {Path(zip_path).name} was not opened.')
            return None
        return self.open_zip_as_new_project(zip_path)

    def workbench_drop(self, event):
        """Things dropped on the workbench (or, with no project, on the window). ONE path: the decision first, then the copy; the overwrite question comes only when a name is already there."""
        target, self.drop_row = self.drop_row, ''                               # the folder row the view saw under the pointer, read once
        paths = self.dragged_paths(event)
        if not paths:
            return
        reason = self.drop_refusal(paths, target)
        if reason:
            self.say(reason)
            self.show_toast(reason)
            event.ignore()
            return
        folders, files = [], []
        for path in paths:
            if path.is_dir():
                folders.append(path)
            elif path.suffix.lower() == '.zip' and self.project is None:
                self.guarded(functools.partial(self.install_zip, path))         # no project: a ZIP can only become a project of its own
            else:
                files.append(path)                                              # a ZIP on the workbench is a file like any other: copied
        if self.is_zygote_itself():
            if folders or files:
                self.guarded(functools.partial(self.drop_on_zygote, folders, files, target))
        elif self.project is not None:
            if folders or files:
                self.guarded(functools.partial(self.drop_copy_in, folders + files, target))
        else:
            for path in folders:
                self.guarded(functools.partial(self.drop_project, path))
            for path in files:
                self.guarded(functools.partial(self.drop_asset, path))
        event.acceptProposedAction()

    # ---- Zygote itself: protected -------------------------------------------------------------------------------
    def is_zygote_itself(self):
        return self.project is not None and self.project == core.ZYGOTE_ROOT

    def show_zygote_menu(self):
        """The Zygote menu is there while Zygote itself is open, and its switch shows what is kept."""
        itself = self.is_zygote_itself()
        self.zygote_button.setVisible(itself)
        if itself:
            self.allow_adding_action.setChecked(core.allow_adding(self.project))
            self.auto_install_action.setChecked(core.chatbot_auto_install(self.project))
            self.always_workbench_action.setChecked(core.always_open_workbench())

    def toggle_always_workbench(self):
        core.set_always_open_workbench(self.always_workbench_action.isChecked())

    def toggle_auto_install(self):
        self.set_auto_install(self.auto_install_action.isChecked())

    def set_auto_install(self, on):
        """The one place Auto install is changed (the Zygote menu's tick, or 'Always install automatically' in the install question): saved, shown, said."""
        core.set_chatbot_auto_install(self.project, on)
        self.auto_install_action.setChecked(on)
        self.say('Auto install: ' + ('ON' if on else 'OFF'))

    def toggle_allow_adding(self):
        on = self.allow_adding_action.isChecked()
        core.set_allow_adding(self.project, on)
        self.say(f'Adding files to Zygote by dropping them: {"allowed" if on else "not allowed (a dropped folder opens as its own project)"}.')

    def ask_drop_choice(self, names, can_add):
        """A folder was dropped on Zygote itself. Returns 'project' (open or start it as a project in its own window), 'add' (copy it into the workbench; only offered when
        the switch is on) or None. Tests replace this."""
        self.bring_forward()
        box = QMessageBox(QMessageBox.Question, 'Zygote \u2014 dropped folder', f'{", ".join(names)} was dropped on Zygote.\n\nOpen it as a project in its own window?', parent=self)
        project = box.addButton('Open as a project', QMessageBox.AcceptRole)
        add = box.addButton('Add to the workbench', QMessageBox.ActionRole) if can_add else None
        box.addButton('Cancel', QMessageBox.RejectRole)
        box.setDefaultButton(project)
        box.exec()
        return 'project' if box.clickedButton() is project else ('add' if box.clickedButton() is add and add is not None else None)

    def drop_on_zygote(self, folders, files, target=''):
        """Things dropped on Zygote itself. A folder opens as a project in its own window (this Zygote stays); with the switch on it may also be added to the
        workbench. A file is only added when the switch is on; otherwise it is said, plainly, that Zygote is protected and nothing is copied."""
        can_add = core.allow_adding(self.project)
        added = []
        for folder in folders:
            choice = self.ask_drop_choice([folder.name], can_add)
            if choice == 'project':
                self.open_in_own_window(folder)
            elif choice == 'add':
                added.append(folder)
            else:
                self.say(f'Cancelled: {folder.name} was not opened.')
        if files and not can_add:
            self.say(f'Zygote is protected: {", ".join(path.name for path in files)} was not copied. Zygote > Allow adding files to Zygote turns adding on.')
            self.show_toast('Zygote is protected: nothing was added')
            files = []
        if added or files:
            self.drop_copy_in(added + files, target)

    def open_in_own_window(self, folder):
        """The folder opens as a project in a Zygote window of its own, as if its launcher was double-clicked: one process, started by this drop. When that project
        is already open its window comes forward instead. Its window asks for the update when its Zygote is older (see offer_core_update)."""
        folder = core.clean_path(folder)
        if self.project_runs_elsewhere(folder):
            return False
        core.start_zygote(folder)
        old = core.core_version(folder)
        self.say(f'Opening {folder.name} in its own window' + (f' (its Zygote is {old}; this one is {core.installed_version()}).' if old else ' (it has no Zygote core copy yet).'))
        self.show_toast(f'Opening {folder.name}…')
        return True

    def offer_core_update(self):
        """A project (not Zygote itself) whose own copy of Zygote is older than the installed one: the update is offered, once per start. No leaves it as it is."""
        if self.project is None or self.is_zygote_itself() or core.core_version(self.project) == core.installed_version():
            return False
        self.show_toast(f"Core update available: {core.core_version(self.project) or 'none'} to {core.installed_version()}. Press Update to in the header.", seconds=8)
        return False

    def bring_forward(self):
        """Z 2.19.126.17: this window comes to the surface before a question that belongs to it (a drop may find it behind other windows)."""
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def ask_copy_in(self, names, folder, clashes=(), can_overwrite=False):
        """Things were dropped on an open project: ONE dialog (Z 2.19.126.17) asks to copy them in and, when a name is already there, whether to overwrite it (the old one goes to the recycle bin) or make a copy.
        Returns 'add' (a free name where taken), 'overwrite' or None (Cancel, the default). Tests replace this."""
        self.bring_forward()
        text = f'Copy {", ".join(names)} into {folder}?\n\nThe originals stay where they are.'
        if clashes:
            text += f'\n\n{", ".join(clashes)} {"is" if len(clashes) == 1 else "are"} already there: overwrite {"it" if len(clashes) == 1 else "them"} (the old ones go to the recycle bin) or make a copy?'
        box = QMessageBox(QMessageBox.Question, 'Zygote \u2014 copy these in?', text, parent=self)
        overwrite = box.addButton('Overwrite', QMessageBox.AcceptRole) if clashes and can_overwrite else None
        add = box.addButton('Make a copy' if clashes else 'Copy in', QMessageBox.AcceptRole)
        cancel = box.addButton('Cancel', QMessageBox.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        return {add: 'add', overwrite: 'overwrite'}.get(box.clickedButton()) if box.clickedButton() is not cancel else None

    def drop_copy_in(self, folders, target=''):
        """Dropped things are copied into the folder row they were dropped on (target), else into the folder in view. ONE question covers adding and a name that is already there."""
        project = self.need_project()
        folder = target if target and Path(target).is_dir() else (self.shown_folder() or str(project))
        if not core.can_create_in(project, folder):                 # Z 2.20.1 (Luis): a refused drop says WHY, before any question (it never stays silent)
            reason = core.refusal_reason(project, folder)
            self.say(reason)
            self.show_toast(reason)
            return []
        clashes = core.copy_clashes(folders, folder)
        can_overwrite = all(core.can_trash(project, Path(folder) / name) for name in clashes)
        answer = self.ask_copy_in([path.name for path in folders], Path(folder).name or folder, clashes, can_overwrite) if clashes else 'add'      # Z 2.20.4: no question unless a name is already there
        if not answer:
            self.say('Cancelled: nothing was copied.')
            return []
        made = core.copy_in_from_outside(project, folders, folder, overwrite=answer == 'overwrite')
        self.say(f'Copied {len(made)} item(s) into {Path(folder).name}: ' + ', '.join(path.name for path in made))
        self.icon_model.reload(str(folder))
        return made

    def stale_code_found(self):
        """Z 2.19.123: a window that was asleep (or just left open) while Zygote's files on disk changed wakes with old code against new files, and the first read of a data file crashes.
        The restart is inevitable, so nothing is asked: this window starts the new Zygote and ends (a restart never waits on a question). True = this window is over."""
        if not core.restart_pending():
            return False
        if self.restarting:                                       # Z 2.19.125.1: already restarting: nothing more to show
            return True
        if not self.stale_open:
            self.stale_open = True
            self.say(f'The disk has {core.tool_version()}, this window runs {core.RUNNING_VERSION}: a restart is required.')
        self.show_restart_required()                                  # Z 2.19.124.3: nothing restarts by itself: this window says so, and restarts when the person presses Restart
        return True

    def changeEvent(self, event):
        if event.type() == QEvent.ActivationChange and self.isActiveWindow():
            if self.time_focus_step('stale check', self.stale_code_found):
                super().changeEvent(event)
                return
            self.time_focus_step('refresh', self.refresh)
            self.time_focus_step('mcp_look', self.mcp_look)
            if self.chatbot_panel is not None:
                self.time_focus_step('core state', self.chatbot_panel.refresh_core_state)                  # the Update core light follows the disk each time the window is entered (a file read, no process)
        super().changeEvent(event)

    def time_focus_step(self, name, step):
        """Z 2.20.25.19 (Luis: a window takes 3-4 s to answer when another Zygote window gives it focus): each step of getting focus is timed; one that takes over 0.25 s is named in the Log with its project and time,
        so the slow step is known, not guessed (no timer: the clock is only read before and after)."""
        started = time.perf_counter()
        result = step()
        took = time.perf_counter() - started
        if took > 0.25:
            self.say(f'FOCUS: {name} took {took:.2f} s in {self.project.name if self.project else "no project"} (getting focus waits for it).')
        return result
