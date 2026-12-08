"""Z 2.19.126.26: the ONE place that opens things in the operating system: a folder in the file manager, a file in its program, a command window (PowerShell, Command Prompt), a setup script.
Every button and menu item of Zygote that hands something to the OS ("Open in OS" on the workbench, the folder button, the PowerShell and command prompt buttons, Deploy running setup) calls these
functions, so a new system (a Linux terminal, a Mac terminal) is added here and nowhere else.
FLAGGED EXCEPTION to "no platform-specific code" (Luis accepted it, 2026-12-05): the per-system branch. Opening a thing in the OS is the OS's own business, so it has ONE branch per system: `system_kind()`
(the only place that reads sys.platform) and the tables that name what each system uses. It could move into a config file later. One process per call, started by a button press; Zygote never waits for it."""
import ctypes
import os
import subprocess
import sys
from pathlib import Path

from functional.core import ZygoteError

FILE_MANAGERS = {'windows': 'explorer.exe', 'mac': 'open', 'linux': 'xdg-open'}             # the program that shows a folder, per system
CLI_PROGRAMS = {'cmd': 'cmd.exe', 'powershell': 'powershell.exe'}                           # command windows (Windows only for now; another system says so loudly)
ERROR_CANCELLED_CODE = 5                                                                    # what ShellExecute answers when the person presses No in the Windows permission window
SETUP_FILES = {'windows': 'setup.bat', 'mac': 'setup.command', 'linux': 'setup.sh'}              # the setup file of a deploy folder, per system
LABEL = 'Open in OS'                                                                        # the menu item of the workbench (files and folders)


def system_kind():
    """'windows', 'mac' or 'linux': the one place that reads sys.platform. An unknown system is loud."""
    if sys.platform == 'win32':
        return 'windows'
    if sys.platform == 'darwin':
        return 'mac'
    if sys.platform.startswith('linux'):
        return 'linux'
    raise ZygoteError(f'No file manager is known for the system {sys.platform}.')


def file_manager_program():
    """The program that shows a folder on this system."""
    return FILE_MANAGERS[system_kind()]


def file_manager_label():
    """The wording of the menu item that hands a file or folder to the operating system."""
    return LABEL


def setup_file_name():
    """The setup file of this system at the top of a deploy folder."""
    return SETUP_FILES[system_kind()]


def open_folder(folder):
    """Show a folder in the system's file manager. 1 process per call (the folder button, per press); Zygote does not wait for it."""
    if not folder or not Path(folder).is_dir():
        raise ZygoteError('No folder is shown yet. Click a folder first, then press the folder button.')
    subprocess.Popen([file_manager_program(), os.path.normpath(str(folder))])     # Explorer opens Documents when it is given C:/x/y (forward slashes)


def plain_os_error(error):
    """One short sentence for an operating-system error (the long Windows text is not repeated)."""
    code = getattr(error, 'winerror', None)
    if code == 225:
        return 'Windows security stopped it (it looked like a virus). Allow it in Windows Security, or give the project another entry point.'
    if code == 1155 or code == 1156:
        return 'Windows has no program for this file type. Give the entry point a runner in Settings > Project settings.'
    return str(error.strerror or error)


def open_path(path):
    """Hand a file or folder to the system (Windows: its own program or Explorer; elsewhere: xdg-open, the default program or file manager)."""
    if not hasattr(os, 'startfile'):
        try:
            subprocess.Popen(['xdg-open', str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as error:
            raise ZygoteError(f'{path} was not opened: xdg-open is not available here ({error}).') from error
        return
    try:
        os.startfile(str(path))
    except OSError as error:
        raise ZygoteError(f'{Path(path).name} could not be opened: {plain_os_error(error)}') from error


def quote_for_powershell(text):
    return "'" + text.replace("'", "''") + "'"


def cli_admin_parameters(kind, folder):
    """The parameters that make an elevated window start in `folder`."""
    if kind == 'cmd':
        return f'/k cd /d "{folder}"'
    return f'-NoExit -Command "Set-Location -LiteralPath {quote_for_powershell(str(folder))}"'


def open_cli(kind, folder, admin=False):
    """Open a Command Prompt or PowerShell window in `folder`. One process per call; Zygote does not wait for it.
    With admin=True Windows asks for permission first (the person can say no).
    Returns True when the window was started, False when the person said No to the permission window (nothing is wrong then)."""
    if kind not in CLI_PROGRAMS:
        raise ZygoteError(f'Unknown command window: {kind}')
    if not folder or not Path(folder).is_dir():
        raise ZygoteError('No folder is shown yet. Click a folder first, then open the command window.')
    if not hasattr(ctypes, 'windll'):
        raise ZygoteError('Opening a command window needs Windows.')
    program = CLI_PROGRAMS[kind]
    if admin:
        code = ctypes.windll.shell32.ShellExecuteW(None, 'runas', program, cli_admin_parameters(kind, folder), str(folder), 1)
        if code == ERROR_CANCELLED_CODE:
            return False
        if code <= 32:
            raise ZygoteError(f'{program} was not started as administrator (Windows code {code}).')
    else:
        subprocess.Popen([program], cwd=str(folder), creationflags=subprocess.CREATE_NEW_CONSOLE)
    return True


def run_script(script):
    """Start a setup script of a deployment in a window of its own (setup.bat on Windows, setup.command on a Mac), in the folder it sits in. One process per call, started by the Deploy button.
    Linux has no terminal chosen yet: said loudly, nothing is started. Zygote does not wait for it."""
    script = Path(script)
    if not script.is_file():
        raise ZygoteError(f'The setup file {script} is not there.')
    kind = system_kind()
    if kind == 'windows':
        if not hasattr(os, 'startfile'):
            raise ZygoteError('Starting setup needs Windows (os.startfile is missing on this system).')
        os.startfile(str(script), cwd=str(script.parent))
    elif kind == 'mac':
        subprocess.Popen(['open', str(script)])
    else:
        raise ZygoteError(f'Zygote cannot start {script.name} on this system yet (no terminal is chosen). Run it yourself from {script.parent}.')
