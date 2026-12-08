"""Z 2.19.126.33: the part of the health check that Zygote AND a deployed program share (deploy copies this file beside deploy_run.py): which package an entry of dependencies.json names, what a
Python has installed (read from its dist-info folders on disk: no process), whether a version fits a pin, and the one pip run. Standard library only, no Zygote import, no function inside a function."""
import importlib.metadata as metadata
import re
import subprocess
import sys
from pathlib import Path

NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
WINDOWS = sys.platform == 'win32'
SCAN_SOURCE = 'scan'                                    # entries the scan writes carry "source": "scan"


class EnvError(RuntimeError):
    """A step that cannot go on; its words are what the person reads."""


def normal(name):
    """The one spelling of a package name (pip treats '-', '_' and '.' alike, and ignores case)."""
    return re.sub(r'[-_.]+', '-', str(name)).strip().lower()


def entry_package(entry):
    """(pip name, pin text) when this entry of dependencies.json names a pip package, else None. Three ways to say it: "pip": "<name>" (the scan writes this), a runtime entry with an "imports" list
    ("path": "pip package black" names it, else the first import is the name), and nothing else (folders, files, Python with Tk are not packages)."""
    if not isinstance(entry, dict):
        return None
    if entry.get('pip'):
        return str(entry['pip']), str(entry.get('pin', ''))
    if entry.get('type') == 'runtime' and isinstance(entry.get('imports'), list) and entry['imports']:
        said = re.match(r'^\s*pip package\s+(\S+)', str(entry.get('path', '')))
        return (said.group(1) if said else str(entry['imports'][0])), str(entry.get('pin', ''))
    return None


def hand_packages(entries):
    """The packages the project's own (not scanned) entries name: {normal name: pin text}."""
    found = {}
    for one in entries:
        named = entry_package(one)
        if named and one.get('source') != SCAN_SOURCE:
            found[normal(named[0])] = named[1]
    return found


def site_dirs(python):
    """The folders where packages of this Python are kept (Windows: Lib/site-packages; others: lib/pythonX.Y/site-packages), found from the interpreter's own place."""
    found = []
    for where in (Path(python).absolute().parent, Path(python).resolve().parent):         # Z 2.19.126.36: the interpreter's OWN place first (a virtual environment's python may be a link: following it leads to the base Python's folders, never the environment's)
        prefix = where.parent if where.name.lower() in ('scripts', 'bin') else where
        found += [prefix / 'Lib' / 'site-packages'] + sorted(prefix.glob('lib/python*/site-packages'))
        if any(one.is_dir() for one in found):
            break
    return [one for one in dict.fromkeys(found) if one.is_dir()]


def installed(python):
    """{normal name: version} of what this Python has installed."""
    dirs = [str(one) for one in site_dirs(python)]
    return {normal(one.metadata['Name']): one.version for one in metadata.distributions(path=dirs) if one.metadata['Name']} if dirs else {}


def satisfies(version, pin):
    """True when `version` fits the pin text ('==25.1.0', '>=2,<3'). No pin: any version. A pin this module cannot read does not block anything."""
    if not pin:
        return True
    try:
        from packaging.specifiers import SpecifierSet
    except ImportError:
        try:
            from pip._vendor.packaging.specifiers import SpecifierSet
        except ImportError:
            return version == pin.lstrip('=') if pin.startswith('==') else True
    try:
        return SpecifierSet(pin).contains(version, prereleases=True)
    except ValueError:
        return True


def rows_for(have, wanted):
    """One row for each need ({'name', 'key', 'pin', 'why'}) against `have` ({normal name: version}): {'name', 'pin', 'have', 'state', 'why'}; state ok, missing or old."""
    rows = []
    for one in wanted:
        version = have.get(one['key'])
        state = 'missing' if version is None else ('ok' if satisfies(version, one['pin']) else 'old')
        if one.get('windows_only') and not WINDOWS:
            state = 'skipped'                                   # Z 2.19.126.36: a Windows-only package is marked and left alone on every other system
        rows.append({'name': one['name'], 'pin': one['pin'], 'have': version or '', 'state': state, 'why': one.get('why', ''), 'origin': one.get('origin', 'own')})
    return rows


def specs(rows, only_missing):
    """The pip words for the rows: 'name' or 'name==1.2' (the pin as written)."""
    return [one['name'] + one['pin'] for one in rows if one['state'] != 'skipped' and (one['state'] != 'ok' or not only_missing)]


def pip_run(python, words, seconds=900):
    """ONE pip process, waited for; its own lines are returned. A failure raises with pip's last lines (nothing is retried and nothing is hidden)."""
    done = subprocess.run([python, '-m', 'pip', 'install', *words], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=seconds, creationflags=NO_WINDOW)
    if done.returncode != 0:
        lines = (done.stdout + done.stderr).strip().splitlines()[-12:]
        raise EnvError('pip could not finish:\n' + '\n'.join(lines))
    return done.stdout


def pip_folders(text):
    """Z 2.19.126.36: the folders pip itself says it looked in or wrote to ("Requirement already satisfied: black in c:\\...\\site-packages (25.1.0)"), so a check that reads another folder can be told apart."""
    found = []
    for line in str(text).splitlines():
        said = re.match(r'^Requirement already satisfied: \S+ in (.+?) \(', line)
        if said and said.group(1) not in found:
            found.append(said.group(1))
    return found
