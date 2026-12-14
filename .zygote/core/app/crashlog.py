"""Zygote starts without a console window (pythonw), so an error would vanish. This writes every uncaught error to
.zygote\\logs\\zygote_error.log (text: the date, then the traceback) and shows it in a message box when it can.
Standard library only, and imported first by main.py so that even a failing import is recorded."""
import datetime
import faulthandler
import sys
import traceback
from pathlib import Path

LOG = Path(__file__).resolve().parents[1] / '.zygote' / 'logs' / 'zygote_error.log'
CRASH = LOG.with_name('crash.log')
CRASH_LIMIT = 1_000_000                                   # Z 2.20.17: a crash.log longer than this is cut at the next start to its last KEEP bytes (a Windows COM report once filled it past 3.7 MB)
CRASH_KEEP = 200_000
CRASH_FILE = None                                         # kept open for the whole run: a native crash (the web engine) writes its Python stacks here


def version():
    """The running Zygote's version: first line of .zygote\\VERSION.txt (this file only reads it, so it works even when everything else failed)."""
    path = LOG.parents[1] / 'VERSION.txt'
    try:
        return path.read_text(encoding='utf-8').strip().splitlines()[0].strip()
    except (OSError, IndexError):
        return '?'


def error_title():
    """The title of every error pop-up: Zygote, its version and the date and time it happened."""
    return f'Zygote {version()} \u2014 {datetime.datetime.now():%Y-%m-%d %H:%M:%S}'


def write(text):
    """Append one report to the log. Returns the log path."""
    LOG.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().astimezone().isoformat(timespec='seconds')
    with open(LOG, 'a', encoding='utf-8') as out:
        out.write(f'--- {stamp} {version()}\n{text}\n')
    return LOG


def hook(kind, error, trace):
    """sys.excepthook: log the error, show it, and (when there is a console) print it as Python would."""
    text = ''.join(traceback.format_exception(kind, error, trace))
    path = write(text)
    sys.__excepthook__(kind, error, trace)
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
        if QApplication.instance() is not None:
            QMessageBox.critical(None, error_title(), f'Zygote hit an error. It is also written to\n{path}\n\n{text[-1500:]}')
    except Exception:                                         # nothing more can be done here; the log already has it
        pass


def trim_crash_log(path=None, limit=None, keep=None):
    """At start (no timer): a crash log past the limit keeps its last `keep` bytes, beginning at a whole line, under one line that says what was cut. Returns True when it was cut."""
    path = Path(path or CRASH)
    limit, keep = limit or CRASH_LIMIT, keep or CRASH_KEEP
    try:
        size = path.stat().st_size
        if size <= limit:
            return False
        with open(path, 'rb') as source:
            source.seek(size - keep)
            tail = source.read().decode('utf-8', errors='replace')
        tail = tail.split('\n', 1)[-1]
        path.write_text(f'--- cut at start: the log was {size} bytes, only the last {keep} are kept\n{tail}', encoding='utf-8')
    except OSError:
        return False
    return True


def install():
    """Uncaught Python errors go to zygote_error.log; a NATIVE crash (no Python error at all, the process just dies) is written by faulthandler to crash.log, so a dead run leaves a log (Z 2.19.94)."""
    global CRASH_FILE
    sys.excepthook = hook
    try:
        CRASH.parent.mkdir(parents=True, exist_ok=True)
        trim_crash_log()
        CRASH_FILE = open(CRASH, 'a', encoding='utf-8')
        CRASH_FILE.write(f'--- started {datetime.datetime.now().astimezone().isoformat(timespec="seconds")} {version()}\n')
        CRASH_FILE.flush()
        faulthandler.enable(file=CRASH_FILE, all_threads=True)
    except OSError:
        pass
