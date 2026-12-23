"""Win11 file association setup, the STOCK one every project gets (Z 2.20.25.89, Luis, Dec 22). Run by setup.bat beside it, which Launch_Project.py runs first on every Setup press.

It makes the file types the project declares in Project settings (File extensions, e.g. .abc;.txt) open with the project and show the project's file icon. Everything is READ from the project, nothing is typed here:
  - the extensions: .zygote/config/project.json, key "file_extensions". Empty or missing: this part is LEFT OUT (it says so and ends well, no registry key is touched).
  - the name shown in Open with: line two of .zygote/VERSION.txt.
  - the program that opens a file: the entry of run.runtime in project.json, started with the pythonw next to the Python that runs this.
  - the icons: "file_icon" (the picture of the files) and "icon" (the picture of the program) in project.json (or this computer's record of an older project), both inside the project. No file icon: the files wear the program icon. A missing icon is skipped and said.
Windows only, current user only (HKEY_CURRENT_USER, Software, Classes), in this process: no child process, no file written. Windows keeps a choice the person made through Open with as THEIR own: when one that is
not ours is found, the words say so (use Open with once); it is never overwritten. This setup does not rebuild the icon cache (that stops Explorer; it would be a program of its own, which needs Luis's yes first): it tells Explorer the associations changed (SHChangeNotify, flushed). When icons still look wrong, sign out and in.
The registry is a stand-in object (Registry below) so a test runs it anywhere.
"""
import json
import sys
from pathlib import Path

CLASSES = 'Software\\Classes\\'
CHOICE = 'Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\FileExts\\%s\\UserChoice'
VERSION_FILE = Path('.zygote') / 'VERSION.txt'
PROJECT_FILE = Path('.zygote') / 'config' / 'project.json'
USER_FILE = Path('.zygote') / 'user' / 'zygote.json'          # this computer's record: an older project still keeps its project keys there until its next save moves them (Zygote reads both, the project's file wins)


class Registry:
    """The current user's registry (Windows). Values are text; the default value of a key has the name ''."""

    def write(self, key, name, value):
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_SET_VALUE) as opened:
            winreg.SetValueEx(opened, name, 0, winreg.REG_SZ, value)

    def read(self, key, name):
        """The text of a value, or None when the key or the value is not there."""
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as opened:
                return winreg.QueryValueEx(opened, name)[0]
        except FileNotFoundError:
            return None

    def changed(self):
        """Tell Explorer the associations changed (SHCNE_ASSOCCHANGED), so icons are read again without a restart."""
        import ctypes
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0x1000, None, None)                    # SHCNE_ASSOCCHANGED with SHCNF_FLUSH: Explorer reads the icons again now (a library call, no process)


def project_record(home):
    """project.json of the project (data, read, never written here). Missing or unreadable: said loudly."""
    path = Path(home) / PROJECT_FILE
    if not path.is_file():
        raise RuntimeError('%s is not there, so the file types of this project are not known.' % path)
    record = {}
    older = Path(home) / USER_FILE
    for place in (older, path):                                           # Z 2.20.25.91 (Luis): the project's file is read over this computer's, as Zygote does
        if not place.is_file():
            continue
        try:
            record.update(json.loads(place.read_text(encoding='utf-8')))
        except ValueError as problem:
            raise RuntimeError('%s cannot be read (%s).' % (place, problem))
    return record


def extensions(record):
    """The dot extensions of the project, as a list (comma, semicolon or space between them). [] when none are declared."""
    text = str(record.get('file_extensions') or '')
    return [word for word in text.replace(',', ' ').replace(';', ' ').split() if word]


def project_name(home):
    """The program's name in Open with: line two of .zygote/VERSION.txt."""
    path = Path(home) / VERSION_FILE
    lines = path.read_text(encoding='utf-8').splitlines() if path.is_file() else []
    if len(lines) < 2 or not lines[1].strip():
        raise RuntimeError('%s has no project name on its second line, so the program cannot be named in Open with.' % path)
    return lines[1].strip()


def program_command(home, record, python):
    """'"<pythonw>" "<entry>" "%1"': the project's own entry started with the pythonw of this Python."""
    try:
        entry = record['run']['runtime']['entry']
    except (KeyError, TypeError):
        entry = ''
    if not entry:
        raise RuntimeError('The project has no entry point (Project settings > Run settings), so the program that opens its files is not known.')
    program = Path(home) / Path(*entry.split('/'))
    if not program.is_file():
        raise RuntimeError('%s is not there, so the program that opens the files is not known.' % program)
    window = python.with_name('pythonw.exe') if python.name.lower() == 'python.exe' else python
    if 'windowsapps' in str(window).lower():
        raise RuntimeError('The Python that runs this setup is the Microsoft Store one (%s); the project does not use it. Run the project Setup so it repairs the environment, then try again.' % window)
    if not window.is_file():
        raise RuntimeError('%s is not there, so the files cannot be opened with the project.' % window)
    return '"%s" "%s" "%%1"' % (window, program)


def icon_of(home, record, key):
    """The .ico saved under `key` ('file_icon' or 'icon'), or None when none is set or the file is gone (the words say which)."""
    rel = record.get(key)
    path = Path(home) / Path(*rel.split('/')) if rel else None
    return path if path is not None and path.is_file() else None


class Associations:
    """What is written for each declared extension."""

    def __init__(self, home, registry=None, python=None):
        self.home = Path(home)
        self.registry = Registry() if registry is None else registry
        self.python = Path(sys.executable) if python is None else Path(python)

    def one(self, extension, name, command, file_icon, program_icon):
        """The keys of one extension. Returns the sentence."""
        progid = '%s%s' % (name.replace(' ', ''), extension)
        write = self.registry.write
        said = []
        now = self.registry.read(CLASSES + extension, '')
        if now in (None, '', progid):
            write(CLASSES + extension, '', progid)
        else:
            said.append('the default of %s is %s and was left as it is (use Open with once, and pick %s)' % (extension, now, name))
        write(CLASSES + extension + '\\OpenWithProgids', progid, '')
        write(CLASSES + progid, '', '%s file' % name)
        write(CLASSES + progid + '\\shell\\open', 'FriendlyAppName', name)
        write(CLASSES + progid + '\\shell\\open\\command', '', command)
        if program_icon is not None:
            write(CLASSES + progid + '\\shell\\open', 'Icon', str(program_icon))
        if file_icon is not None:
            write(CLASSES + progid + '\\DefaultIcon', '', str(file_icon))
        other = self.registry.read(CHOICE % extension, 'ProgId')
        if other and other != progid:
            said.append('Windows keeps your own choice for %s (%s): use Open with once, and pick %s, to change it' % (extension, other, name))
        return '%s opens with %s%s.' % (extension, name, ('; ' + '; '.join(said)) if said else '')

    def make(self):
        """Every declared extension. Returns the lines to print. No extension declared: one line, nothing touched."""
        record = project_record(self.home)
        found = extensions(record)
        if not found:
            return ['No file extensions are declared in Project settings: the file association part is left out.']
        name = project_name(self.home)
        command = program_command(self.home, record, self.python)
        program_icon = icon_of(self.home, record, 'icon')
        file_icon = icon_of(self.home, record, 'file_icon')
        used_program = file_icon is None and program_icon is not None
        if used_program:
            file_icon = program_icon                                       # Z 2.20.25.91 (Luis): no file icon of its own: the files wear the project's icon (without one Windows draws the icon of the opening program: pythonw, the Python icon)
        lines = [self.one(extension, name, command, file_icon, program_icon) for extension in found]
        if used_program:
            lines.append('No file icon is set in Project settings (Assets): the files wear the project icon.')
        elif file_icon is None:
            lines.append('No icon is set in Project settings (Assets): the files keep the default icon.')
        self.registry.changed()
        return lines


def main(home=None):
    """setup.bat calls this. Windows only. Returns the exit code (0 well, 1 stopped with the reason printed)."""
    if sys.platform != 'win32':
        print('This setup writes the Windows registry: nothing was done on this system.')
        return 0
    home = Path(home) if home else Path(__file__).resolve().parents[3]
    try:
        for line in Associations(home).make():
            print(line)
    except RuntimeError as problem:
        print('The file association setup stopped: %s' % problem)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
