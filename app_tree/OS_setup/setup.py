"""Setup: what was done by hand on the first laptop, done by one double-click on Setup.bat (Linux: python3 app_tree/OS_setup/setup.py).

1. Python 3.10 or newer is needed (this very program is running on one; if it is older, it says so and stops).
2. The Python environment of this Zygote is built (app\\bootstrap.py: first run a few minutes; later runs only when requirements.txt changed).
3. START_HERE.md and .gitignore are put at the top when they are in app_tree\\OS_setup and not yet at the top. (Setup is the one place files are moved.)
4. The command `zygote` is put on the user's PATH (app\\pathsetup.py), so any terminal, anywhere, starts this Zygote with: zygote
4b. The tunnel program of the MCP button (cloudflared) is fetched once into the bin folder (app\\tunnelfetch.py), unless it is already there or on the PATH.
4c. Z 2.20.25.83 (Luis): the PROJECT's own environment, app_tree\\env, is built from app_tree\\requirements.txt (app\\projectenv.py; only when it is missing or the requirements changed; at most two child processes).
4d. Z 2.20.25.83 (Luis): the project's OS launcher is written (app\\OS_launcher\\<system>\\<project name>.bat; app\\functional\\os_launcher.py); every Save in Project settings writes it again.
5. A Zygote window (app\\welcome.py) says what was done and what is new, has a README button, and closing it starts the IDE. The user never sees Setup.bat again.
   When this Zygote is already open (app\\openwindows.py: the window titles on Windows, the running programs on Linux) the window says Zygote appears healthy, and
   closing it starts nothing; a button starts another one for the user who wants two.
   Moving Zygote later: move the folder, then start Zygote once from its new place; it repairs the command (the environment keeps working).
On Windows the console that Setup.bat opened is only the way in: this program starts itself again without a console (pythonw) and ends, so the console goes.
The user started this and every step is shown. Nothing here deletes anything, and nothing runs again by itself.
"""
import datetime
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'app'))

import bootstrap
from functional import core, os_launcher
import openwindows
import pathsetup
import projectenv
import win_repair
import tunnelfetch
import welcome

NEEDED = (3, 10)
SURFACE = ('START_HERE.md', '.gitignore')


class SetupError(RuntimeError):
    """A step that cannot go on; its words are what the person reads."""


class Setup:
    """The steps, in order. `lines` is what the person is told."""

    def __init__(self, root=ROOT):
        self.root = Path(root)
        self.lines = []

    def check_python(self, version=None):
        version = tuple(version or sys.version_info[:2])
        if version < NEEDED:
            raise SetupError(f'Python {NEEDED[0]}.{NEEDED[1]} or newer is needed; this is {version[0]}.{version[1]}. '
                               'Install a newer one from https://www.python.org/downloads/ and run Setup again.')
        self.lines.append(f'Python {version[0]}.{version[1]} is enough.')

    def in_env(self):
        """True when this program runs with the Python of Zygote's own environment (the one that holds PySide6). Setup starts with the computer's Python, which holds only the standard library."""
        return Path(sys.prefix).resolve() == bootstrap.ENV.resolve()

    def check_window_library(self):
        """Z 2.20.25.3 (Luis): the steps after the environment (the shortcut picture) need PySide6. Missing is said with the way to fix it; never a bare import error and never skipped."""
        try:
            import PySide6  # noqa: F401
        except ImportError as error:
            raise SetupError(f'PySide6 is missing from the environment ({bootstrap.ENV}). Install it with:  "{bootstrap.env_python()}" -m pip install -r "{bootstrap.REQUIREMENTS}"  then run Setup again. '
                             f'(If pip says no PySide6 matches this Python, install a newer Python from https://www.python.org/downloads/ and run Setup again.)') from error
        self.lines.append('PySide6 is there.')

    def surface_files(self):
        folder = self.root / 'app_tree' / 'OS_setup'
        for name in SURFACE:
            source, target = folder / name, self.root / name
            if source.is_file() and not target.exists():
                shutil.copyfile(source, target)
                self.lines.append(f'{name} put at the top.')

    def put_command_on_path(self):
        try:
            self.lines.append(pathsetup.add(self.root))
        except RuntimeError as error:
            raise SetupError(str(error)) from error

    def put_variables(self):
        """Z 2.20.17 (Luis): the variables every project shortcut and setup rocket name (ZYGOTE_LOCATION, ZYGOTE_PYTHON, ZYGOTE_PYTHONW), written in this process: the press of Setup is the authorization."""
        try:
            self.lines.append(pathsetup.set_variables(self.root))
        except RuntimeError as error:
            raise SetupError(str(error)) from error

    def stamp_shortcuts(self):
        """Z 2.20.22 (Luis): Setup writes this project's own launcher and shortcut again (a project copied from another computer holds that computer's hidden data), the same way a start by the shortcut inside the
        project does. Only the shortcut INSIDE the project; no scan for copies. Where shortcuts are not made (not Windows) it says so; a failure is said and Setup goes on."""
        if not core.LAUNCHER_IS_SHORTCUT:
            self.lines.append('Shortcuts are written on Windows only for now: nothing to stamp here.')
            return
        try:
            wrong = core.shortcuts_wrong(self.root)
            core.make_launcher(self.root)
            made = core.create_shortcut(self.root, core.project_name(self.root))
        except core.ZygoteError as error:
            self.lines.append(f'The shortcut was not written: {error}')
            return
        self.lines.append(f'Shortcut written: {", ".join(Path(one).name for one in made)}' + (' (the old one held another place).' if wrong else '.'))

    def fetch_tunnel_program(self):
        """The MCP button's tunnel program, once. A fetch that cannot be made is said plainly and Setup goes on (the bridge then works on this computer only)."""
        try:
            self.lines.append(tunnelfetch.fetch())
        except RuntimeError as error:
            self.lines.append(str(error))

    def build_project_env(self, window=None):
        """Z 2.20.25.83 (Luis): app_tree/env is built from app_tree/requirements.txt (the press of Setup is the authorization). Nothing to build from, or already current: said in a line. A failure is said loudly (the
        line, the log and a message window) and Setup goes on: the shortcut and the command are not held back by a project's requirements. `window(build)` shows the build (a test gives a stand-in)."""
        one = projectenv.ProjectEnv(self.root)
        if not one.has_requirements():
            self.lines.append(f'There is no {projectenv.REQUIREMENTS_REL}: no project environment to build.')
            return False
        reason = one.stale_reason()
        if reason is None:
            self.lines.append('The project environment is up to date.')
            return True
        build = projectenv.ProjectEnvBuild(one)
        try:
            if window is not None:
                window(build)
            else:
                self.show_build(build)
        except Exception as error:                     # the build's own error (already shown in a window) or a window that could not open: said, then Setup goes on
            self.lines.append(f'The project environment was NOT built: {error}')
            write_log(f'project environment not built: {error}')
            return False
        self.lines.append(f'The project environment is built ({reason[:-1] if reason.endswith(".") else reason}).')
        return True

    @staticmethod
    def show_build(build):
        """The same small window as Zygote's own environment build (bootstrap.StatusWindow); with no window system the build runs here and its error is raised."""
        try:
            import tkinter  # noqa: F401
        except ImportError:
            build.run()
            if build.error is not None:
                raise build.error
            return
        bootstrap.StatusWindow(build).show()

    def write_launcher(self):
        """Z 2.20.25.83 (Luis): the launcher of this system, from the Runtime settings. A launcher that cannot be written (no entry point yet, another language, Linux or Mac) is said in a line; Setup goes on."""
        try:
            self.lines.append(os_launcher.write_launchers(self.root))
        except core.ZygoteError as error:
            self.lines.append(f'The launcher was not written: {error}')

    def repair_paths(self):
        """Z 2.20.25.44 (Luis): the Windows repair scan before anything is built: a dead environment (a Python that is not here, the Store alias, a stray quote) is removed so the next step builds it again, and
        absolute paths in the launchers are named. Every finding is a line. Setup (the person's press) is the authorization; it never runs by itself."""
        self.lines.extend(win_repair.repair(self.root))

    def goodbye(self):
        self.lines.append('Type  zygote  in a new terminal, or double-click Launch Zygote.exe in a project.')
        self.lines.append('To move Zygote: move the folder, then start Zygote once from its new place.')

    def open_folder(self, opener=None):
        """Z 2.20.25.15 (Luis, 2026-12-14, authorized for this case: part of Setup): when every step worked, the folder of this project is opened in the file manager, so the new launch icon is there to copy to
        the desktop. ONE open call, made only after Setup ran without an error (a failed Setup opens nothing). A folder that cannot be opened is said in the lines; Setup is done anyway."""
        try:
            (opener or core.open_path)(self.root)
        except core.ZygoteError as error:
            self.lines.append(f'The folder was not opened: {error}')
            return False
        self.lines.append('The project folder is open: the launch icon is in it.')
        return True

    def look_for_open_zygote(self, check=None):
        """True when this Zygote is already open, so no second one is started. A check that cannot be made says so and counts as not open."""
        try:
            return (check or openwindows.open_check()).is_open(self.root)
        except OSError as error:
            self.lines.append(f'Could not look for an open Zygote ({error}).')
            return False

    def run(self):
        self.check_python()
        self.repair_paths()
        bootstrap.main()
        self.lines.append('The Python environment is ready.')
        self.check_window_library()
        self.surface_files()
        self.put_command_on_path()
        self.put_variables()
        self.stamp_shortcuts()
        self.fetch_tunnel_program()
        self.build_project_env()
        self.write_launcher()
        self.goodbye()
        return self.lines


def relaunch_windowless(argv):
    """Windows: the console of Setup.bat is only the way in. Start this same file again with pythonw (no console) and say so; the caller ends.
    Returns True when it was started. Anything else (Linux, already windowless, no pythonw next to this Python) returns False and Setup goes on here."""
    if os.name != 'nt' or 'windowless' in argv:
        return False
    pythonw = Path(sys.executable).with_name('pythonw.exe')
    if not pythonw.is_file():
        return False
    subprocess.Popen([str(pythonw), str(Path(__file__).resolve()), 'windowless'], cwd=str(ROOT))
    return True


def hand_to_env(argv):
    """Z 2.20.25.3 (Luis): the environment is built, so the rest of Setup runs with ITS Python (it holds PySide6; the computer's Python does not). Windows: started without a console and this one ends.
    Elsewhere: run here and wait. Returns the exit code. A Python that is not there is a loud error, never a skip."""
    python = bootstrap.env_python()
    if os.name == 'nt':
        python = python.with_name('pythonw.exe')
    if not python.is_file():
        raise SetupError(f'The environment has no {python.name} ({python}). Delete the folder {bootstrap.ENV} and run Setup again.')
    command = [str(python), str(Path(__file__).resolve()), 'windowless']
    if os.name == 'nt':
        subprocess.Popen(command, cwd=str(ROOT))
        return 0
    return subprocess.call(command, cwd=str(ROOT))


def write_log(text, prefix='Setup stopped: '):
    """A line (or lines) in .zygote/logs/setup.log, because a windowless run has no console to read it from. Z 2.20.25.44: every step goes here, not only a failure."""
    try:
        folder = ROOT / '.zygote' / 'logs'
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / 'setup.log', 'a', encoding='utf-8') as handle:
            for line in str(text).splitlines() or ['']:
                handle.write(f'{datetime.datetime.now().isoformat(timespec="seconds")} {prefix}{line}\n')
    except OSError:
        pass                                                   # the words are still on the console and in the message


def say_failure(error):
    """Show why Setup stopped: in the console, in the log, and (when there is a window system) in a Zygote message so a windowless run is not silent."""
    print(f'Setup stopped: {error}', file=sys.stderr)
    write_log(error)
    if getattr(error, 'shown', False):
        return
    try:
        import tkinter
        from tkinter import messagebox
        window = tkinter.Tk()
        window.withdraw()
        bootstrap.set_icon(window)
        messagebox.showerror('Zygote Setup', str(error))
        window.destroy()
    except ImportError:
        pass


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if relaunch_windowless(argv):
        return 0
    try:
        setup = Setup()
        if not setup.in_env():
            setup.check_python()
            setup.repair_paths()
            write_log('\n'.join(setup.lines), 'Setup (first part, the computer\'s Python): ')
            bootstrap.main()
            write_log(f'handing over to the environment ({bootstrap.env_python()})', 'Setup: ')
            return hand_to_env(argv)
        lines = setup.run()
        write_log('\n'.join(lines), 'Setup finished: ')              # Z 2.20.25.44: every step is in the log, not only a failure
        setup.open_folder()                         # only here: every step worked
        running = setup.look_for_open_zygote()
    except Exception as error:                      # the top of the program: every failure is said, never silent
        say_failure(error)
        return 1
    try:
        import tkinter
    except ImportError:
        print('\n'.join(lines))                    # no window system here (a plain Linux console): the same words, and Zygote starts with: zygote
        return 0
    welcome.Welcome(ROOT, lines, tk=tkinter, running=running).show()
    return 0


if __name__ == '__main__':
    sys.exit(main())
