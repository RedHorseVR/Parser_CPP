"""Zygote entry point.

    .zygote\\env\\Scripts\\pythonw.exe app\\main.py [--project <folder>]

With --project (what a project's own shortcut passes) that folder is opened. Without it the window opens and asks for a
project folder: drop it, pick it, or press "Open in current folder" (the folder Zygote was started from), then confirm.
A folder Zygote already recorded a name for (the start folder first) opens without asking. Nothing else is chosen for the user.
"""
import argparse
import functools
import sys
from pathlib import Path

import crashlog
crashlog.install()                                            # first, so that even a failing import below is written to .zygote\logs\zygote_error.log

import bootstrap
import pathsetup
from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import QApplication, QMessageBox, QSplashScreen

from functional import core
from ui_ux.instance import InstanceGuard
from ui_ux.splash_hold import SplashHold
from ui_ux.main_window import MainWindow
from ui_ux.theme import Theme


SPLASH_CAP_MS = 30000                                         # the splash never stays longer than this


class Splash(QSplashScreen):
    """The start-up window: a click on it dismisses it (the window behind is already there)."""
    clicked = Signal()

    def __init__(self, pixmap, flags=Qt.WindowFlags()):
        super().__init__(pixmap, flags)
        self.hold = SplashHold(self)                           # its one protected timer: the hold and the fade

    def showEvent(self, event):
        super().showEvent(event)
        self.hold.begin()

    def show_notice(self, text):
        """Z 2.19.120: a yellow banner on the splash (what was updated), kept until a click: it does not fade."""
        from PySide6.QtGui import QColor, QFont, QPainter
        pixmap = self.pixmap().copy()
        painter = QPainter(pixmap)
        box = pixmap.rect().adjusted(30, 258, -30, -60)
        painter.fillRect(box, QColor('#ffd400'))
        painter.setPen(QColor('#000000'))
        painter.drawRect(box)
        font = QFont()
        font.setPointSize(12)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(box, Qt.AlignCenter, text)
        painter.end()
        self.setPixmap(pixmap)
        self.hold.keep()

    def release(self):
        """The working space is ready: the splash fades away once its hold is over."""
        self.hold.work_done()

    def mousePressEvent(self, event):
        self.clicked.emit()
        self.hold.end()


def make_splash(project_name=None):
    """The window that shows at once while Zygote builds and finds its place: the picture in full color, the symbol in the middle, "Zygote" in bold with "integrated development
    environment" and ZIDE under it, the version, and the copyright on the bottom edge (black words floating over the picture, no background of their own)."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QFont, QIcon, QPainter
    from ui_ux.backdrop import backdrop_pixmap
    pixmap = backdrop_pixmap(560, 380, veil=0)
    painter = QPainter(pixmap)
    painter.setPen(QColor('#000000'))
    painter.drawRect(0, 0, pixmap.width() - 1, pixmap.height() - 1)
    icon = QIcon(str(core.ICON_FILE)).pixmap(96, 96)
    if not icon.isNull():
        painter.drawPixmap((pixmap.width() - 96) // 2, 24, icon)
    lines = ((26, True, 130, 'Zygote'), (11, True, 170, 'integrated development environment'), (16, True, 190, 'ZIDE'), (11, True, 222, core.tool_version()),
             (9, True, 356, '\u00a9 Luis R. Lopez (RedHorseVR). All rights reserved.'))
    if project_name:
        lines += ((13, True, 240, f'Project: {project_name}'),)                      # Z 2.19.126.79: the splash says which project this window opens
    for size, bold, top, text in lines:
        font = QFont()
        font.setPointSize(size)
        font.setBold(bold)
        painter.setFont(font)
        painter.drawText(pixmap.rect().adjusted(0, top, 0, 0), Qt.AlignHCenter | Qt.AlignTop, text)
    painter.end()
    return Splash(pixmap, Qt.WindowStaysOnTopHint)


def end_splash(window, splash, why):
    """The splash goes (once). When it goes before the working space is in, the Log says what was still loading."""
    if not splash.isVisible():
        return
    splash.hold.end()
    pending = window.still_loading()
    if pending:
        window.say(f'Start-up screen closed ({why}); still loading: {", ".join(pending)}.')


def show_window(window, splash):
    """The window shows at once, behind the splash. The splash waits for the working space only (the project folder in the folder view and
    the project tree); a click on it or 30 seconds end it sooner."""
    window.show()
    notice = getattr(window, 'core_notice', None)
    if notice:
        splash.show_notice(notice)                                # what was updated: the splash stays until it is clicked
    splash.raise_()
    splash.clicked.connect(functools.partial(end_splash, window, splash, 'clicked'))
    if not window.still_loading():
        splash.release()
        return
    window.working_space_ready.connect(splash.release)
    if notice:
        return                                                    # the notice is read, then clicked away: no cap
    QTimer.singleShot(SPLASH_CAP_MS, functools.partial(end_splash, window, splash, f'{SPLASH_CAP_MS // 1000} s passed'))


def start_blank(window, splash):
    """Z 2.19.126.98 (Luis): a start with no project shows the new-project panel alone, in the middle of the screen: the splash goes first and the window stays hidden; the window shows when the panel is answered."""
    splash.hold.end()
    try:
        window.blank_start(functools.partial(show_window, window, splash))
    finally:
        if not window.isVisible() and not window.start_ended:
            show_window(window, splash)                               # an error in the panel still gives the window, with the error on it


def open_then_show(window, splash, folder):
    """Open the project while the window is still hidden (its saved place and bars are put back first), then show it, before any question."""
    try:
        window.open_project(folder, functools.partial(show_window, window, splash))
    except Exception:
        window.open_failed = True                                 # Z 2.20.16 (Luis): a project that cannot be opened leaves NO window floating: the error is shown, then this process ends
        splash.close()
        raise
    if not window.isVisible():
        show_window(window, splash)
    if window.core_update_failed:
        window.show_toast('Core update failed: see the Log.', seconds=8)


def reopen_chatbot(folder):
    """Does the Chatbot tab open at the start of this project? (Z 2.19.60) Always when no chat address is ticked yet (the set-up page, in front); otherwise when it was open when it was left (Z 2.19.52: written when it changes, on this computer)."""
    project = core.clean_path(folder)
    return core.chatbot_open(project) or not core.chosen_chatbot(project)


def heal_command():
    """The move check: when the `zygote` command on the PATH points at a Zygote folder that is gone, point it here. The sentence for the Log, or None.
    A failure is shown in the Log too; Zygote itself starts from where it sits and does not need the command."""
    import pathsetup
    try:
        return pathsetup.heal(core.ZYGOTE_ROOT)
    except OSError as error:
        return f'The command "zygote" could not be repaired: {error}'


def start_panel_wanted(args):
    """Z 2.20.7 (Luis): the icon, RUN.bat and Run test of Zygote itself pass --project <the Zygote folder>. That launch shows the start panel, the same one a start with no project shows
    (a window already open is asked for in the panel, not flashed behind the person's back). Not so for a restart (a switch of a restart or of a test copy) and not when the workbench is
    ticked "Always open workbench": that one opens the workbench, or brings the open one forward."""
    if not args.project or args.updated or args.chatbot or args.use_env or args.open:
        return False
    if core.clean_path(args.project) != core.ZYGOTE_ROOT:
        return False
    if args.drops:
        return True                                               # Z 2.20.8 (Luis): items dropped on the Zygote icon are answered by the blank start, whatever the workbench tick says
    return not (core.is_workbench_zygote() and core.always_open_workbench())


def main(argv):
    parser = argparse.ArgumentParser(prog='Zygote', description='Floating project window: version, run, commit, drop a build ZIP.')
    parser.add_argument('--project', help='folder of the project to open')
    parser.add_argument(core.OPEN_SWITCH, action='store_true', help='Z 2.20.8: open --project at once, never the launcher panel (Zygote\'s own folder included)')
    parser.add_argument(core.NEW_PROJECT_SWITCH, action='store_true', help='Z 2.20.8: a blank window that asks the new-project panel first (Project > New)')
    parser.add_argument('drops', nargs='*', help='Z 2.20.8: the files or folders dropped on the Zygote icon')
    parser.add_argument(core.USE_ENV_SWITCH, help='Z 2.19.126.7: run with the environment of this folder (a merged test copy has none of its own); the requirements are still checked')
    parser.add_argument(core.COLOR_SWITCH, help='Z 2.19.126.7: the outer color of this window for this run only (nothing is saved)')
    parser.add_argument(core.TITLE_SWITCH, help='Z 2.19.126.7: the name in the title of this window for this run only (nothing is saved)')
    parser.add_argument(core.VERSION_SWITCH, help='Z 2.19.126.7: the version in the title of this window for this run only (nothing is saved)')
    parser.add_argument(core.UPDATED_SWITCH, action='store_true', help='this start follows an update (the old Zygote passes it on; nothing is written to disk)')
    parser.add_argument(core.CHATBOT_SWITCH, action='store_true', help='the Chatbot window was open before the restart: it opens again (nothing is written to disk)')
    args = parser.parse_args(argv)
    if args.use_env:
        bootstrap.borrow(args.use_env)
    problem = bootstrap.stale_reason()
    if problem:
        raise RuntimeError(problem)                               # fail loud (crash log + message box): a shortcut skips the bootstrap
    core.LAUNCH['title'] = args.title or ''
    core.LAUNCH['version'] = args.version or ''
    app = QApplication([sys.argv[0]])
    located = ''
    if args.project and not core.clean_path(args.project).is_dir():      # Z 2.20.17 (Luis): a shortcut whose folder is not there looks for the project by its name, or asks
        from ui_ux.locate_project import locate
        folder, located = locate(args.project)
        if folder is None:
            QMessageBox.warning(None, 'Zygote', located)
            return 1
        args.project = str(folder)
    panel = start_panel_wanted(args)
    if args.project and not panel and InstanceGuard.ask_running(core.clean_path(args.project)):      # one window per project: the one that runs is brought to the front (Z 2.19.126.50: a start with no project is a blank session: as many as the person opens)
        return 0
    if args.color:
        Theme.outer = Theme.check_outer(args.color)            # Z 2.19.126.7: this run only, in memory
    Theme.apply(app)                                          # the look belongs to the project: it is applied when a project is opened
    splash = make_splash(Path(args.project).name if args.project else None)
    splash.show()
    app.processEvents()                                       # the splash is on the screen before the window is built
    window = MainWindow(Path.cwd())
    window.launch_panel = panel
    window.new_panel_first = args.new_project
    window.icon_drops = list(args.drops) if panel or not args.project else []
    if args.drops and not window.icon_drops:
        sentence = core.ui_texts()['project_icon_drop'].format(count=len(args.drops))      # Z 2.20.20 (Luis): a drop on a project icon says so, loudly, in one sentence
        window.say(sentence)                                  # Z 2.20.21 (Luis): in the Log, and as a toast once the window is up; never a box before the window (it hid behind the splash and froze the start)
        QTimer.singleShot(0, window, functools.partial(window.show_toast, sentence, seconds=12))
    if located:
        window.say(located)
    if args.project and not panel:
        window.hold_instance(core.clean_path(args.project))
    healed = heal_command()
    if healed:
        window.say(healed)                                    # a moved Zygote repaired the `zygote` command: said loudly, in the Log
    copy = pathsetup.separate_copy_notice(core.ZYGOTE_ROOT)
    if copy:
        window.say(copy)                                      # a test copy next to the real Zygote: said once, in the Log
    if args.project and not panel:
        window.guarded(functools.partial(open_then_show, window, splash, args.project))
        if window.open_failed:
            return 1                                          # the error was shown by guarded: nothing is left on the screen
        if not core.is_review_run():
            QTimer.singleShot(0, window, functools.partial(window.guarded, window.offer_core_update))      # a project behind the installed Zygote is offered the update, once per start
    else:
        QTimer.singleShot(0, lambda: window.guarded(functools.partial(start_blank, window, splash)))      # Z 2.19.126.50: a start with no project is a blank session (the new-project panel first); Z 2.19.126.98: BY ITSELF, the window shows after it
    if not core.is_review_run():
        QTimer.singleShot(0, window, functools.partial(window.guarded, window.check_own_modules))      # Z 2.20.10 (Luis): Zygote's own modules are checked at every start; a missing one is logged and offered for install
    if args.project and not panel and not core.is_review_run() and (args.chatbot or reopen_chatbot(args.project)):
        QTimer.singleShot(0, window, functools.partial(window.guarded, window.open_chatbot))      # a restart that came from a press, or a window that was open when Zygote closed: the chat window comes back
    if args.updated:
        QTimer.singleShot(0, window, functools.partial(window.show_toast, 'Update complete'))      # once, when the window is up
    return app.exec()


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
