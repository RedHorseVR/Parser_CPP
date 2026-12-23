"""Launch_Project.py: opens THIS project in Zygote. Double-click it, or run it from a terminal:

    Windows:        python Launch_Project.py
    Linux / macOS:  python3 Launch_Project.py

(Not pythonw: a message must be able to show. A double-click on Linux or macOS may open an editor instead of running the file: use the terminal line then. UNTESTED there.)
Python 3.11 or newer is the minimum (the number is set in app_tree/OS_setup/python_minimum.json, the one place; this file uses nothing but the standard library). Get it from https://www.python.org/downloads/ (Windows: tick "Add python.exe to PATH").
What it does, in order: it finds Zygote (Windows: the folder named by the ZYGOTE_LOCATION variable, which Zygote's Setup wrote, or the command you give with --zygote; elsewhere the `zygote` command on the PATH); on Windows it then runs the baseline path repair
(app_tree/OS_setup/Win11/Repair_Paths.py, which writes .zygote/logs/setup.log); then it starts the small launcher for THIS
computer's system from app_tree/OS_setup/ (Win11, MacOS or Linux) with that Zygote and this folder. It opens this folder only: nothing else is ever opened by default.
Zygote itself says "project already open" in its Log when this project is open already. A message says why when something cannot run, and what to do.
"""
import datetime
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
KEYWORDS = {'Win11': 'nt', 'MacOS': 'darwin', 'Linux': 'linux'}                # Z 2.20.25.89 (Luis): the ONE word the caller passes (its own OS bat/sh/command knows which system it is): no detection here
SYSTEM = None                                                                   # set by run() from the keyword: 'nt', 'darwin' or 'linux'
WINDOWS = False                                                                 # True when the keyword is Win11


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


def write_log(lines):
    """Z 2.20.25.49 (Luis): every step of the rocket is a line of the project's .zygote/logs/setup.log (with the time), made when it is not there. A log that cannot be written is said on the console, never silently."""
    stamp = datetime.datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S')
    try:
        path = HOME / '.zygote' / 'logs' / 'setup.log'
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, 'a', encoding='utf-8') as handle:
            for line in lines:
                handle.write(f'{stamp}  {line}\n')
    except OSError as error:
        print(f'The setup log could not be written ({error}).')


def shortcut_line():
    """The launch shortcut of this project (Windows): present, or said missing. This rocket does not write a shortcut (Zygote does: Project > Remake launchers); a missing one is named, never skipped silently."""
    if not WINDOWS:
        return 'Shortcut: written on Windows only for now.'
    found = sorted(path.name for path in HOME.glob('*_ZIDE.lnk'))
    if found:
        return f'Shortcut present: {", ".join(found)}.'
    return f'Shortcut MISSING: no *_ZIDE.lnk in {HOME}. This rocket does not write it: in Zygote use Project > Remake launchers.'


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


def set_system(keyword):
    """Z 2.20.25.89 (Luis): the keyword the OS script passed (Win11, MacOS or Linux) decides the system for this whole run. Returns True when the word is one of the three."""
    global SYSTEM, WINDOWS
    if keyword not in KEYWORDS:
        return False
    SYSTEM = KEYWORDS[keyword]
    WINDOWS = SYSTEM == 'nt'
    return True


def help_text():
    return ('Launch_Project.py needs ONE word first, the system it runs on: Win11, MacOS or Linux. It is passed by the setup script of that system (setup/Win11_setup.bat, setup/MacOS_setup.command, setup/Linux_setup.sh), '
            'so a double-click here does nothing. Nothing was run.\n\n' + __doc__)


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


def repair_first():
    """Z 2.20.25.45 (Luis): Windows only, before Zygote opens the project: the baseline repair of app_tree/OS_setup/Win11 (Repair_Paths.py) removes what Windows left in the project and writes .zygote/logs/setup.log. A missing
    baseline file or a repair that stops is said and ends the launch (nothing is skipped). Returns None when it ran, else the sentence."""
    path = setup_folder() / 'Win11' / 'Repair_Paths.py'
    if not path.is_file():
        return f'This project has no {path}. Update the project\'s core in Zygote (it puts the baseline back).'
    import importlib.util
    spec = importlib.util.spec_from_file_location('repair_paths', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    try:
        for line in module.run(HOME):
            print(line)
    except (OSError, RuntimeError) as error:
        return f'The path repair stopped: {error}'
    return None


SETUP_FILES = {'nt': 'setup.bat'}                                              # the project's own OS setup file, per system (Mac and Linux are added when they are built)


def os_setup_step():
    """Z 2.20.25.86 (Luis, Dec 22): the project's OWN setup of this operating system (app_tree/OS_setup/Win11/setup.bat: file icons, file associations, whatever the OS needs) runs as the FIRST step of this press. One child process
    (cmd /c setup.bat, started by this press), that finishes before the next step. A project without the file: said, and the steps go on. A failure (exit code) is said loudly and the steps go on. Returns the line.
    FLAGGED EXCEPTION (Luis asked for it): a child process; the setup.bat may stop Explorer (the icon cache step) when its own steps say so."""
    name = SETUP_FILES.get(SYSTEM)
    if name is None:
        return 'The OS setup of this system is not built yet: nothing run.'
    folder = HOME / 'app_tree' / 'OS_setup' / LAUNCHERS[SYSTEM][0]
    path = folder / name
    if not path.is_file():
        return f'This project has no {path.relative_to(HOME).as_posix()}: no OS setup to run (file icons and associations are not set up).'
    print(f'Running the OS setup of this project: {path.relative_to(HOME).as_posix()}')
    done = subprocess.run(['cmd', '/c', str(path)], cwd=str(folder))
    if done.returncode != 0:
        return f'The OS setup {path.relative_to(HOME).as_posix()} ended with code {done.returncode}: it did not finish. Read its words above.'
    return f'The OS setup {path.relative_to(HOME).as_posix()} ran.'


def project_steps():
    """Z 2.20.25.83.1 (Luis, Dec 22: Setup built no environment): the press of this setup builds the PROJECT's own environment (app_tree/env, from app_tree/requirements.txt; only when missing or stale; at most two child
    processes) and writes the project's OS launcher (app/OS_launcher/<system>/<project>.bat). Zygote's own code does both (app/projectenv.py, app/functional/os_launcher.py), read from the Zygote named by ZYGOTE_LOCATION.
    Every outcome is a console line and a line of the log; a failure is said loudly and the launch goes on (the project must still open). Windows only for now. Returns the lines."""
    lines = []
    location = os.environ.get('ZYGOTE_LOCATION')
    if not WINDOWS:
        return ['Project environment and OS launcher: written on Windows only for now.']
    lines.append(os_setup_step())                                                   # first, and it does not need Zygote's code: it is the project's own file
    if not location or not (Path(location) / 'app' / 'projectenv.py').is_file():
        return lines + [f'Project environment and OS launcher NOT done: ZYGOTE_LOCATION ({location}) has no app/projectenv.py. Update Zygote, run its Setup, then run this again.']
    sys.path.insert(0, str(Path(location) / 'app'))
    try:
        import projectenv
        from functional import core, os_launcher
    except ImportError as error:
        return lines + [f'Project environment and OS launcher NOT done: Zygote\'s code could not be read ({error}). Run this with Zygote\'s own Python (ZYGOTE_PYTHON).']
    one = projectenv.ProjectEnv(HOME)
    if not one.has_requirements():
        lines.append(f'There is no {projectenv.REQUIREMENTS_REL}: no project environment to build.')
    else:
        reason = one.stale_reason()
        if reason is None:
            lines.append('The project environment is up to date.')
        else:
            print(f'Building the project environment ({reason}) This can take a few minutes.')
            build = projectenv.ProjectEnvBuild(one)
            build.run()
            for line in build.output:
                print(line)
            if build.error is not None:
                lines.append(f'The project environment was NOT built: {build.error}')
            else:
                lines.append('The project environment is built.')
    try:
        lines.append(os_launcher.write_launchers(HOME))
    except core.ZygoteError as error:
        lines.append(f'The OS launcher was not written: {error}')
    return lines


def main(argv):
    code = run(argv)
    write_log([f'Setup rocket ended with code {code}.'])
    if '--stay' in argv and WINDOWS:                                            # Z 2.20.25.49 (Luis): the window of a setup press stays until Enter, so the result can be read
        print(f'Setup ended with code {code}. The steps are in {HOME / ".zygote" / "logs" / "setup.log"}.')
        input('Press Enter to close this window.')
    return code


def run(argv):
    write_log([f'Setup rocket started for {HOME.name}.'])
    given = argv[argv.index('--zygote') + 1] if '--zygote' in argv and argv.index('--zygote') + 1 < len(argv) else None
    if '--help' in argv or '-h' in argv:
        print(help_text())
        return 0
    if not argv or not set_system(argv[0]):
        print(help_text() if not argv else f'"{argv[0]}" is not a system word. Use Win11, MacOS or Linux.\n\n' + help_text())
        return 0 if not argv else 1                                              # no word (a bare double-click): help and stop; a wrong word: said, code 1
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
    write_log([f'Zygote command: {zygote}'])
    if WINDOWS:
        stopped = repair_first()
        if stopped:
            say(stopped)
            return 1
    steps = project_steps()
    for line in steps:
        print(line)
    write_log(steps)
    launcher = launcher_for(SYSTEM)
    if not launcher.is_file():
        say(f'This project has no launcher for this system: {launcher} is not there.')
        return 1
    if not WINDOWS:
        os.chmod(launcher, launcher.stat().st_mode | 0o111)
    line = shortcut_line()
    print(line)
    if WINDOWS:                                                                 # Z 2.20.25.50 (Luis): the Windows launcher takes NO inputs: it finds the project from its own folder and Zygote from ZYGOTE_LOCATION / ZYGOTE_PYTHONW and echoes each value
        write_log([line, f'Launching: {launcher} (no inputs; Zygote from ZYGOTE_LOCATION, the project three folders above it)'])
        print(f'Launching: {launcher} (no inputs)')
        subprocess.Popen([str(launcher)], creationflags=0x08000000)             # the ONE process of a launch, let go of: this console closes when Zygote opens. 0x08000000 = CREATE_NO_WINDOW. No exit code is read: Zygote says why itself in its Log
        return 0
    write_log([line, f'Launching: {launcher} {zygote} {HOME}'])
    print(f'Launching: {launcher} {zygote} {HOME}')                                 # Z 2.20.25.45 (Luis): the launch says what it launches
    result = subprocess.run([str(launcher), zygote, str(HOME)])                 # the ONE process of a launch
    if result.returncode:
        say(f'The launcher stopped with an error (code {result.returncode}). The line above it says why.')
    return result.returncode


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
