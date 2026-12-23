"""Revert to the last good ZIP. A program of its own (Z 2.20.25.51, Luis): it calls nothing in Zygote's code and nothing calls it except the
Revert button of the error window. Standard library only, so a broken update cannot break it.

It finds its install folder from where it sits (two folders up), takes the newest ZIP in <install>/zip whose version is not the running one,
checks it, unpacks it into a temporary folder, deletes the code of the bad version (app, setup and app_tree except its env, user and temp),
puts the unpacked files in their place and starts Zygote again. Everything else (zip, downloads, .git, .zygote/user, .zygote/logs,
.zygote/env, .zygote/zip, .zygote/core_zips, .zygote/credentials, .zygote/models) is never touched.
Anything that goes wrong is said in a window and written to .zygote/logs/revert.log: it never ends silently.

    python Revert_Last_Good.py [the arguments the broken Zygote was started with]
    python Revert_Last_Good.py --chat          the LAST RESORT (Z 2.20.25.74): opens the project's chat in a plain browser, with the logs and what happened ready to paste. It changes nothing.
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import webbrowser
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOG = ROOT / '.zygote' / 'logs' / 'revert.log'
ZIP_DIR = ROOT / 'zip'
VERSION_MEMBER = '.zygote/VERSION.txt'
CODE_FOLDERS = ('app', 'setup', 'app_tree')
KEEP_IN_APP_TREE = ('env', 'user', 'temp')
UNTOUCHED = ('.git', 'zip', 'downloads', '.zygote/zip', '.zygote/core_zips', '.zygote/user', '.zygote/credentials', '.zygote/logs', '.zygote/env', '.zygote/models', 'app_tree/env', 'app_tree/user', 'app_tree/temp')
REASON_SWITCH = '--reason'
CHAT_SWITCH = '--chat'                                         # the last resort: only the chat is opened (the crash window's "Last resort" button starts this program with it)
RECOVERY_FILE = ROOT / '.zygote' / 'logs' / 'recovery_for_chat.txt'      # the message for the chat, kept as data (a text to read or drag into the chat); nothing acts because it exists
TAIL_ERROR, TAIL_REVERT, TAIL_CRASH = 3000, 1500, 1200                   # how many characters of the end of each log go into the message
CHAT_RECORD = ROOT / '.zygote' / 'user' / 'zygote.json'      # this computer's record of the project: its 'chatbots' list holds the chat addresses (read here, never written)


class RevertError(Exception):
    """Something that stops the revert; the text is said in a window and written to the log."""


def write_log(text):
    """One line in revert.log (the folder is made when it is not there)."""
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, 'a', encoding='utf-8') as out:
        out.write(f'{datetime.datetime.now().astimezone().isoformat(timespec="seconds")} {text}\n')


def chat_address():
    """The chat address this computer saved for the project (the ticked one, else the first); '' when there is none or the record cannot be read. Read only."""
    try:
        found = json.loads(CHAT_RECORD.read_text(encoding='utf-8')).get('chatbots') or []
    except (OSError, ValueError, AttributeError):
        return ''
    lines = [one for one in found if isinstance(one, dict) and str(one.get('url', '')).strip()]
    chosen = next((one for one in lines if one.get('on')), lines[0] if lines else None)
    return str(chosen['url']).strip() if chosen else ''


def log_tail(path, size):
    """The last `size` characters of a log ('(not there)' or '(cannot be read: ...)' said in words, never an empty answer)."""
    try:
        text = Path(path).read_text(encoding='utf-8', errors='replace')
    except FileNotFoundError:
        return '(not there)'
    except OSError as error:
        return f'(cannot be read: {error})'
    return text[-size:].strip() or '(empty)'


def recovery_prompt(problem=''):
    """The message the person pastes into the chat (Z 2.20.25.74, Luis: the last resort): what happened, where everything is, what is wanted, and the end of each log. Plain text, no Zygote code is used."""
    version = running_version() or '?'
    lines = [
        f'ZYGOTE LAST RESORT. I use Zygote {version} and it has crashed; I cannot get back into it. I am writing to you from a plain browser window because Zygote\'s own chat panel is not available.',
        '',
        'WHAT I NEED: find the cause from the logs below and give me a FIXED BUILD as a ZIP (the same Zygote with the version raised by one). I unzip it over my install folder and start Zygote again.',
        '',
        f'INSTALL FOLDER: {ROOT}',
        f'LOGS (in {ROOT / ".zygote" / "logs"}): zygote_error.log = the Python error of the crash; crash.log = every start and end, and a native crash; revert.log = the last revert. The ends of them are below. Ask me for more of a file if you need it.',
        f'UNZIPPING: a build ZIP keeps its files in one top folder (Zygote). Its contents go over the install folder, overwriting. The folders zip, downloads and .zygote/user (my settings and chat addresses) are never part of a build and stay as they are.',
        '',
    ]
    if problem:
        lines += ['WHAT THE WINDOW SAID:', problem, '']
    lines += ['--- zygote_error.log (end) ---', log_tail(LOG.with_name('zygote_error.log'), TAIL_ERROR), '',
              '--- revert.log (end) ---', log_tail(LOG, TAIL_REVERT), '',
              '--- crash.log (end) ---', log_tail(LOG.with_name('crash.log'), TAIL_CRASH)]
    return '\n'.join(lines) + '\n'


def copy_to_clipboard(text):
    """The text on the Windows clipboard (ctypes, no process). True when it is there. Any other system: False (the file holds the message there)."""
    if os.name != 'nt':
        return False
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    data = (text.replace('\r\n', '\n').replace('\n', '\r\n') + '\0').encode('utf-16-le')
    handle = kernel32.GlobalAlloc(0x0002, len(data))              # GMEM_MOVEABLE
    if not handle:
        return False
    pointer = kernel32.GlobalLock(handle)
    if not pointer:
        return False
    ctypes.memmove(pointer, data, len(data))
    kernel32.GlobalUnlock(handle)
    if not user32.OpenClipboard(None):
        return False
    try:
        user32.EmptyClipboard()
        return bool(user32.SetClipboardData(13, handle))          # CF_UNICODETEXT
    finally:
        user32.CloseClipboard()


def tell(text, title='Zygote last resort', flags=0x40):
    """A line on the console and, on Windows, in a window (the program has no other way to be seen)."""
    print(text, file=sys.stderr)
    if os.name == 'nt':
        import ctypes
        return ctypes.windll.user32.MessageBoxW(0, text, title, flags)
    return 0


def open_last_resort_chat(problem=''):
    """THE LAST RESORT, one path for the crash window's button and for a failed revert (Z 2.20.25.74, Luis): the message for the chat is written to recovery_for_chat.txt and put on the clipboard, then the project's chat
    opens in the browser (a web address cannot carry text or files, so the person pastes it). Nothing in Zygote is changed. With no saved chat address, or no clipboard, the window says so and where the message is."""
    text = recovery_prompt(problem)
    try:
        RECOVERY_FILE.parent.mkdir(parents=True, exist_ok=True)
        RECOVERY_FILE.write_text(text, encoding='utf-8')
    except OSError as error:
        write_log(f'the recovery message could not be written to {RECOVERY_FILE}: {error}')
        tell(f'The recovery message could not be written to\n{RECOVERY_FILE}\n({error}).', flags=0x10)
        return False
    copied = copy_to_clipboard(text)
    write_log(f'last resort: the recovery message is in {RECOVERY_FILE}' + (' and on the clipboard' if copied else '; it is NOT on the clipboard'))
    address = chat_address()
    if not address:
        write_log('no chat address is saved for this project, so no chat can be opened from here')
        tell(f'No chat address is saved for this project, so no chat can be opened from here.\n\nOpen your chat yourself and give it this file:\n{RECOVERY_FILE}', flags=0x10)
        return False
    webbrowser.open(address)
    write_log(f'the chat was opened: {address}')
    how = 'The message for the chat is on your clipboard: click in the chat box and press Ctrl+V.' if copied else 'The message could not be put on the clipboard. Open this file and paste its text into the chat:'
    tell(f'Your chat is opening in the browser.\n\n{how}\n\nThe same message is saved in\n{RECOVERY_FILE}')
    return True


def say_failure(text):
    """A failed revert, said in the log, on the console and (Windows) in a window with a second button (Z 2.20.25.73, Luis): Yes is the LAST RESORT (Z 2.20.25.74): the chat opens in the browser with the recovery message
    (what happened, the logs) ready to paste. The chat is opened only by that press. No saved chat address is said, and nothing is opened."""
    write_log(text)
    print(text, file=sys.stderr)
    address = chat_address()
    if not address:
        write_log('no chat address is saved for this project, so no chat can be opened from here')
    if os.name != 'nt':
        return
    import ctypes
    ask = f'{text}\n\nLast resort: Yes opens your chat in the browser, with what happened and the logs ready to paste. Ask it for a ZIP and unzip that over this folder. No closes this window.' if address else f'{text}\n\nNo chat address is saved for this project, so no chat can be opened from here. Open your chat yourself, ask it for a ZIP and unzip that over this folder.'
    flags = 0x04 | 0x10 if address else 0x40                                   # MB_YESNO + stop icon, or the plain information window
    if ctypes.windll.user32.MessageBoxW(0, ask, 'Zygote revert', flags) == 6 and address:      # 6 = Yes
        open_last_resort_chat(text)


def running_version():
    """The first line of .zygote/VERSION.txt of the install ('' when it cannot be read)."""
    try:
        return (ROOT / VERSION_MEMBER).read_text(encoding='utf-8').strip().splitlines()[0].strip()
    except (OSError, IndexError):
        return ''


def build_prefix(names):
    """Z 2.20.25.73: where a build ZIP keeps its files. '' when .zygote/VERSION.txt is at the top of the ZIP, 'Zygote/' (any one name) when everything sits in ONE top folder, as every delivered build does.
    None when the ZIP holds the version file in neither place. (Until 73 only the top was looked at, so every delivered ZIP was skipped and the revert never had anything to revert to.)"""
    if VERSION_MEMBER in names:
        return ''
    for name in names:
        head, _, rest = name.partition('/')
        if head and rest == VERSION_MEMBER:
            return head + '/'
    return None


def zip_version(path):
    """The first line of the VERSION.txt inside a ZIP ('' when the ZIP has none or cannot be opened)."""
    try:
        with zipfile.ZipFile(path) as zf:
            prefix = build_prefix(zf.namelist())
            if prefix is None:
                return ''
            return zf.read(prefix + VERSION_MEMBER).decode('utf-8').strip().splitlines()[0].strip()
    except (OSError, KeyError, IndexError, zipfile.BadZipFile):
        return ''


def choose_zip():
    """The newest loose ZIP in the zip folder that holds another version than the running one."""
    if not ZIP_DIR.is_dir():
        raise RevertError(f'There is no zip folder ({ZIP_DIR}): there is nothing to revert to.')
    found = sorted((p for p in ZIP_DIR.glob('*.zip') if p.is_file()), key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
    current = running_version()
    for path in found:
        version = zip_version(path)
        if not version:
            write_log(f'skipped {path.name}: it cannot be read or has no version')
        elif version != current:
            return path, version
    raise RevertError(f'The zip folder ({ZIP_DIR}) holds no ZIP of another version than {current or "the running one"}: there is nothing to revert to.')


def unpack(path, stage):
    """The ZIP unpacked into the stage folder; a damaged ZIP or a member that would land outside it stops everything before anything is deleted. Returns the folder that holds the build's files (the stage, or its one top folder)."""
    with zipfile.ZipFile(path) as zf:
        if zf.testzip() is not None:
            raise RevertError(f'{path.name} is damaged: nothing was changed.')
        names = zf.namelist()
        for name in names:
            target = (stage / name).resolve()
            if stage.resolve() not in target.parents and target != stage.resolve():
                raise RevertError(f'{path.name} holds {name}, which points outside the install: nothing was changed.')
        prefix = build_prefix(names)
        if prefix is None or prefix + 'app/main.py' not in names:
            raise RevertError(f'{path.name} is not a Zygote build (no app/main.py or {VERSION_MEMBER}): nothing was changed.')
        zf.extractall(stage)
    return stage / prefix if prefix else stage


def delete_bad_code():
    """The code of the running version goes: app, setup and app_tree (except env, user and temp)."""
    for name in CODE_FOLDERS:
        folder = ROOT / name
        if not folder.is_dir():
            continue
        if name != 'app_tree':
            shutil.rmtree(folder)
            continue
        for child in folder.iterdir():
            if child.name in KEEP_IN_APP_TREE:
                continue
            shutil.rmtree(child) if child.is_dir() else child.unlink()


def put_back(root):
    """Every unpacked file goes to its place in the install, except what is never touched. `root` is the folder that holds the build's files."""
    for source in sorted(p for p in root.rglob('*') if p.is_file()):
        rel = source.relative_to(root).as_posix()
        if any(rel == kept or rel.startswith(kept + '/') for kept in UNTOUCHED):
            continue
        target = ROOT / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def restart(arguments):
    """Zygote starts again with the arguments the broken one had, and the reason of the start."""
    kept = []
    skip = False
    for one in arguments:
        if skip:
            skip = False
        elif one == REASON_SWITCH:
            skip = True
        else:
            kept.append(one)
    command = [sys.executable, str(ROOT / 'app' / 'main.py')] + kept + [REASON_SWITCH, 'reverted to the last good ZIP']
    if os.name == 'nt':
        subprocess.Popen(command, cwd=str(ROOT), creationflags=0x00000008 | 0x00000200)
    else:
        subprocess.Popen(command, cwd=str(ROOT), start_new_session=True)


def main(arguments):
    """Choose, check, unpack, delete the bad code, put the good code back, start Zygote. Returns 0, or 1 after saying why not."""
    try:
        path, version = choose_zip()
        write_log(f'reverting {running_version() or "?"} to {version} from {path.name}')
        stage = Path(tempfile.mkdtemp(prefix='zygote_revert_'))
        try:
            root = unpack(path, stage)
            delete_bad_code()
            put_back(root)
        finally:
            shutil.rmtree(stage, ignore_errors=True)
        write_log(f'reverted to {version}; starting Zygote')
        restart(arguments)
    except (RevertError, OSError, zipfile.BadZipFile) as error:
        say_failure(f'Zygote could not revert: {error}')
        return 1
    return 0


if __name__ == '__main__':
    if sys.argv[1:2] == [CHAT_SWITCH]:
        sys.exit(0 if open_last_resort_chat() else 1)
    sys.exit(main(sys.argv[1:]))
