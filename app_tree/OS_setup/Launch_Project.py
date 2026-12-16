"""Launch_Project.py: opens THIS project in Zygote. Double-click it, or run it from a terminal:

    Windows:        python Launch_Project.py
    Linux / macOS:  python3 Launch_Project.py

(Not pythonw: a message must be able to show. A double-click on Linux or macOS may open an editor instead of running the file: use the terminal line then. UNTESTED there.)
Python 3.11 or newer is the minimum (the number is set in app_tree/OS_setup/python_minimum.json, the one place; this file uses nothing but the standard library). Get it from https://www.python.org/downloads/ (Windows: tick "Add python.exe to PATH").
What it does, in order: it finds Zygote (Windows: the folder named by the ZYGOTE_LOCATION variable, which Zygote's Setup wrote, or the command you give with --zygote; elsewhere the `zygote` command on the PATH), then starts the small launcher for THIS
computer's system from app_tree/OS_setup/ (Win11, MacOS or Linux) with that Zygote and this folder. It opens this folder only: nothing else is ever opened by default.
Zygote itself says "project already open" in its Log when this project is open already. A message says why when something cannot run, and what to do.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path(__file__).resolve().parent
if HOME.name in ('setup', 'OS_setup') and HOME.parent.name == 'app_tree':
    HOME = HOME.parent.parent                                                   # the master copy kept in app_tree/OS_setup: its project is two folders up
LAUNCHERS = {'nt': ('Win11', 'Project_Launch.bat'), 'darwin': ('MacOS', 'Project_Launch.command'), 'linux': ('Linux', 'Project_Launch.sh')}
DOWNLOAD = 'https://github.com/RedHorseVR'
WINDOWS = os.name == 'nt'


def say(text):
    """The words reach the person: a small window when this Python has one, always the console."""
    print(text)
    try:
        import tkinter
        from tkinter import messagebox
        root = tkinter.Tk()
        root.withdraw()
        messagebox.showinfo('Launch project', text)
        root.destroy()
    except Exception:
        pass


def find_zygote(given):
    """Z 2.20.25.6 (Luis): nothing absolute is written here. The Zygote command: the one named with --zygote, else (Windows) <ZYGOTE_LOCATION>\\.zygote\\bin\\zygote.cmd, the variable Zygote's Setup wrote;
    elsewhere the `zygote` command on the PATH (Setup writes no variable there yet). Returns (command or None, the sentence that says what was looked for)."""
    if given:
        path = Path(given)
        return (str(path) if path.is_file() else None), f'the command {given}'
    if WINDOWS:
        place = os.environ.get('ZYGOTE_LOCATION', '')
        if not place:
            return None, 'the variable ZYGOTE_LOCATION (it is not set: Zygote\'s Setup writes it)'
        path = Path(place) / '.zygote' / 'bin' / 'zygote.cmd'
        return (str(path) if path.is_file() else None), f'{path} (from ZYGOTE_LOCATION)'
    found = shutil.which('zygote')
    return found, 'the command zygote on the PATH'


def broken_install(command):
    """The sentence naming what is missing from the Zygote this command starts (None when all is there): the command's own folder is <zygote>\\.zygote\\bin, and it runs <zygote>\\.zygote\\env's Python and <zygote>\\app\\main.py."""
    folder = Path(command).resolve().parent
    if folder.name != 'bin' or folder.parent.name != '.zygote':
        return None                                                            # not the layout this file knows: the command is trusted as it is
    root = folder.parent.parent
    python = folder.parent / 'env' / ('Scripts' if WINDOWS else 'bin') / ('pythonw.exe' if WINDOWS else 'python')
    for path, what in ((python, 'the Python of its environment'), (root / 'app' / 'main.py', 'its main.py')):
        if not path.is_file():
            return f'The Zygote at {root} is incomplete: {what} is missing ({path}). Run that Zygote\'s Setup again.'
    return None


def setup_folder():
    """Z 2.20.23: the project's setup folder is app_tree/OS_setup; a project from before the rename still has it as app_tree/setup, and that one is used while OS_setup is not there (nothing breaks)."""
    new = HOME / 'app_tree' / 'OS_setup'
    return new if new.is_dir() else HOME / 'app_tree' / 'setup'


def launcher_for(system):
    folder, name = LAUNCHERS[system]
    return setup_folder() / folder / name


def system_key():
    if os.name == 'nt':
        return 'nt'
    return 'darwin' if sys.platform == 'darwin' else 'linux'


def minimum():
    """(the minimum Python, its end-of-life months, the download page) from app_tree/OS_setup/python_minimum.json. A missing or wrong file is said and ends the launch: no number is typed here."""
    record = json.loads((setup_folder() / 'python_minimum.json').read_text(encoding='utf-8'))
    return tuple(record['minimum']), record['end_of_life'], record['download']


def python_warning(version, wanted, ends, download):
    """The sentence when THIS Python is below the minimum (None when it is enough). The launch goes on: the launch file needs only the standard library."""
    if tuple(version[:2]) >= tuple(wanted):
        return None
    short = f'{version[0]}.{version[1]}'
    after = f' Python {short} gets no security fixes since {ends[short]}.' if short in ends else ''
    return f'This Python is {short}; the minimum is {wanted[0]}.{wanted[1]}.{after} Install a newer one from {download}. Zygote starts anyway.'


def not_found(looked):
    """Z 2.20.25.6 (Luis): Zygote is not installed (or not where it says): the words say what was looked for, and the install page opens in the browser (for now the RedHorseVR page on GitHub)."""
    print(f'Zygote is needed first and was not found. Looked for: {looked}. Install Zygote (Zide) from {DOWNLOAD} and run its Setup, then run this again.')
    try:
        import webbrowser
        webbrowser.open(DOWNLOAD)
    except Exception:
        pass                                                                    # no browser here: the words above carry the address
    return 1


def main(argv):
    given = argv[argv.index('--zygote') + 1] if '--zygote' in argv and argv.index('--zygote') + 1 < len(argv) else None
    if '--help' in argv or '-h' in argv:
        print(__doc__)
        return 0
    try:
        wanted, ends, download = minimum()
    except (OSError, ValueError, KeyError) as error:
        say(f'This project is missing app_tree/OS_setup/python_minimum.json ({error}). Update the project\'s core in Zygote (it puts the file back).')
        return 1
    warning = python_warning(sys.version_info[:2], wanted, ends, download)
    if warning:
        print(warning)                                                          # the console only: a box on top of a failure hid the failure
    zygote, looked = find_zygote(given)
    if not zygote:
        return not_found(looked)
    broken = broken_install(zygote)
    if broken:
        say(broken)
        return 1
    print(f'Zygote command: {zygote}')
    launcher = launcher_for(system_key())
    if not launcher.is_file():
        say(f'This project has no launcher for this system: {launcher} is not there.')
        return 1
    if os.name != 'nt':
        os.chmod(launcher, launcher.stat().st_mode | 0o111)
    if WINDOWS:
        subprocess.Popen([str(launcher), zygote, str(HOME)], creationflags=0x08000000)   # Z 2.20.25.10 (Luis): the ONE process of a launch, let go of: this console closes when Zygote opens (a .bat waits for a window program, so run() kept it open). 0x08000000 = CREATE_NO_WINDOW. No exit code is read: Zygote says why itself in its Log
        return 0
    result = subprocess.run([str(launcher), zygote, str(HOME)])                 # the ONE process of a launch
    if result.returncode:
        say(f'The launcher stopped with an error (code {result.returncode}). The line above it says why.')
    return result.returncode


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
