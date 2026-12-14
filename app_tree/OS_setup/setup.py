"""Setup: what was done by hand on the first laptop, done by one double-click on Setup.bat (Linux: python3 app_tree/OS_setup/setup.py).

1. Python 3.10 or newer is needed (this very program is running on one; if it is older, it says so and stops).
2. The Python environment of this Zygote is built (app\\bootstrap.py: first run a few minutes; later runs only when requirements.txt changed).
3. START_HERE.md and .gitignore are put at the top when they are in app_tree\\OS_setup and not yet at the top. (Setup is the one place files are moved.)
4. The command `zygote` is put on the user's PATH (app\\pathsetup.py), so any terminal, anywhere, starts this Zygote with: zygote
4b. The tunnel program of the MCP button (cloudflared) is fetched once into the bin folder (app\\tunnelfetch.py), unless it is already there or on the PATH.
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
from functional import core
import openwindows
import pathsetup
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
        """Z 2.20.17 (Luis): the two variables every project shortcut names (ZYGOTE_LOCATION, ZYGOTE_PYTHON), written in this process: the press of Setup is the authorization."""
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

    def goodbye(self):
        self.lines.append('Type  zygote  in a new terminal, or double-click Launch Zygote.exe in a project.')
        self.lines.append('To move Zygote: move the folder, then start Zygote once from its new place.')

    def look_for_open_zygote(self, check=None):
        """True when this Zygote is already open, so no second one is started. A check that cannot be made says so and counts as not open."""
        try:
            return (check or openwindows.open_check()).is_open(self.root)
        except OSError as error:
            self.lines.append(f'Could not look for an open Zygote ({error}).')
            return False

    def run(self):
        self.check_python()
        bootstrap.main()
        self.lines.append('The Python environment is ready.')
        self.check_window_library()
        self.surface_files()
        self.put_command_on_path()
        self.put_variables()
        self.stamp_shortcuts()
        self.fetch_tunnel_program()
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


def write_log(error):
    """A failure leaves a line in .zygote/logs/setup.log, because a windowless run has no console to read it from."""
    try:
        folder = ROOT / '.zygote' / 'logs'
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / 'setup.log', 'a', encoding='utf-8') as handle:
            handle.write(f'{datetime.datetime.now().isoformat(timespec="seconds")} Setup stopped: {error}\n')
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
            bootstrap.main()
            return hand_to_env(argv)
        lines = setup.run()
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
