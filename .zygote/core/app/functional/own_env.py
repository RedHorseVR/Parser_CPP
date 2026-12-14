"""Z 2.20.10 (Luis, top priority): Zygote's OWN environment check. What .zygote/config/requirements.txt lists against what the Python Zygote runs on has installed (read from the dist-info folders on
disk: no process). A missing module is never a bare "No module named ..." again: the window asks "Install it?" (ui_ux/missing_module.py), and only the press of that button starts ONE pip process
(authorized by Luis, count one, only on the press). When pip finds nothing for this Python (the module does not run on this Python's version) the words say so and point to updating Python.
This is NOT the project health panel Luis retired in Z 2.19.126.39: it reads Zygote's own list, for Zygote's own Python, and shows no project scan. Standard library only; no function inside a function;
the words and the import-name table are data (data/own_env.json)."""
import importlib
import importlib.metadata as metadata
import json
import re
import subprocess
import sys
from pathlib import Path

import bootstrap
from functional import core
from functional.core import ZygoteError

DATA_FILE = Path(__file__).resolve().parents[1] / 'data' / 'own_env.json'
VERSION_PROBLEM = re.compile(r'Requires-Python|requires a different Python|No matching distribution found|Could not find a version that satisfies|from versions: none', re.I)
LACKING = ('missing', 'old')
WINDOWS = sys.platform == 'win32'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class InstallError(ZygoteError):
    """pip could not finish. `.version_problem` is True when its lines say the module has nothing for this Python's version."""

    def __init__(self, text, version_problem):
        super().__init__(text)
        self.version_problem = version_problem


def data():
    return json.loads(DATA_FILE.read_text(encoding='utf-8'))


def words():
    return data()['words']


def normal(name):
    """The one spelling of a package name (pip treats '-', '_' and '.' alike, and ignores case)."""
    return re.sub(r'[-_.]+', '-', str(name)).strip().lower()


def parse_requirements(text):
    """The lines of a requirements file as {'name', 'pin', 'why', 'windows_only'}: 'termqt>=1.1    # the Console tab' -> termqt, '>=1.1', 'the Console tab'. A marker after ';' that names win32 sets
    windows_only (the row is left alone on another system). Blank lines, comments and '-' lines are skipped."""
    found = []
    for line in str(text).splitlines():
        body, _, why = line.partition('#')
        body = body.strip()
        if not body or body.startswith('-'):
            continue
        spec, _, marker = body.partition(';')
        said = re.match(r'^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(.*)$', spec.strip())
        if not said:
            raise ZygoteError(f'requirements.txt: the line "{line.strip()}" is not a package line.')
        found.append({'name': said.group(1), 'pin': said.group(2).strip(), 'why': why.strip(), 'windows_only': 'win32' in marker})
    return found


def wanted():
    """What Zygote's requirements file lists. A requirements file that is not there is an error, loud (a Zygote without it cannot have built its environment)."""
    path = Path(bootstrap.REQUIREMENTS)
    if not path.is_file():
        raise ZygoteError(f'Zygote\'s own requirements file is missing ({path}).')
    return parse_requirements(path.read_text(encoding='utf-8'))


def installed():
    """{normal name: version} of what the Python Zygote runs on has installed (its dist-info folders, read from disk)."""
    return {normal(one.metadata['Name']): one.version for one in metadata.distributions() if one.metadata['Name']}


def satisfies(version, pin):
    """True when `version` fits the pin text ('>=1.1', '==2.0'). No pin, or a pin this Python cannot read: it does not block."""
    if not pin:
        return True
    try:
        from packaging.specifiers import SpecifierSet
    except ImportError:
        try:
            from pip._vendor.packaging.specifiers import SpecifierSet
        except ImportError:
            return True
    try:
        return SpecifierSet(pin).contains(version, prereleases=True)
    except ValueError:
        return True


def rows():
    """One row {'name', 'pin', 'have', 'state', 'why'} for each line of the requirements file; state: ok, missing, old, or skipped (a Windows-only package on another system)."""
    have = installed()
    found = []
    for one in wanted():
        version = have.get(normal(one['name']))
        state = 'missing' if version is None else ('ok' if satisfies(version, one['pin']) else 'old')
        if one['windows_only'] and not WINDOWS:
            state = 'skipped'
        found.append({'name': one['name'], 'pin': one['pin'], 'have': version or '', 'state': state, 'why': one['why']})
    return found


def lacking(found):
    return [one for one in found if one['state'] in LACKING]


def console_python():
    """The Python Zygote runs on, as a program pip can run in with its lines captured: pythonw.exe has no output of its own, the python.exe beside it does."""
    mine = Path(sys.executable)
    plain = mine.parent / (mine.stem[:-1] + mine.suffix)
    return str(plain) if mine.stem.lower() == 'pythonw' and plain.is_file() else str(mine)


def python_text():
    return f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}'


def missing_for(error, found):
    """The rows an error is about: an ImportError (or Zygote's MissingModule) names the module it could not import; its package is looked up (import name -> pip name) among the lacking rows.
    [] when the error is not about one of Zygote's own packages."""
    named = getattr(error, 'module', None) or getattr(error, 'name', None)
    if not named:
        return []
    if not (isinstance(error, ImportError) or hasattr(error, 'module')):
        return []
    top = str(named).split('.')[0]
    keys = (normal(data()['import_packages'].get(top, top)), normal(top))
    return [one for one in lacking(found) if normal(one['name']) in keys]


def install(chosen):
    """The Install it press: ONE pip process for the packages of `chosen` (rows), waited for. Returns the rows still lacking afterwards (read again from disk). A pip failure is raised as InstallError
    (its last lines, and whether they say the module has nothing for this Python); nothing is retried."""
    given = [one['name'] + one['pin'] for one in chosen if one['state'] in LACKING]
    if not given:
        raise ZygoteError(words()['nothing'])
    done = subprocess.run([console_python(), '-m', 'pip', 'install', *given], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=int(data()['pip_seconds']), creationflags=NO_WINDOW)
    if done.returncode != 0:
        lines = (done.stdout + done.stderr).strip().splitlines()[-12:]
        text = 'pip could not finish:\n' + '\n'.join(lines)
        raise InstallError(text, bool(VERSION_PROBLEM.search(text)))
    importlib.invalidate_caches()
    return lacking(rows())


PYTHON_MINIMUM_FILE = core.ZYGOTE_ROOT / core.TREE / 'OS_setup' / 'python_minimum.json'      # Z 2.20.13: ONE setting, also read by Launch_Project.py


def python_minimum():
    """Z 2.20.13 (Luis): {'minimum': (3, 11), 'end_of_life': {'3.10': '2026-10', ...}, 'download': url} from app_tree/OS_setup/python_minimum.json. Loud when it is missing or wrong."""
    try:
        record = json.loads(PYTHON_MINIMUM_FILE.read_text(encoding='utf-8'))
        return {'minimum': tuple(int(one) for one in record['minimum']), 'end_of_life': dict(record['end_of_life']), 'download': str(record['download'])}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The Python minimum cannot be read ({PYTHON_MINIMUM_FILE}): {error}') from error


def python_status(version=None):
    """(the sentence for the Log, True when this Python is below the minimum). Names the version Zygote runs on; below the minimum it says so plainly and gives the end-of-life month when it is known."""
    version = tuple(version or sys.version_info[:3])
    record = python_minimum()
    short = '.'.join(str(one) for one in version[:2])
    text = f'Python {".".join(str(one) for one in version)} (minimum {".".join(str(one) for one in record["minimum"])}).'
    if version[:2] >= record['minimum']:
        return text, False
    ended = record['end_of_life'].get(short)
    reason = f' Python {short} gets no security fixes since {ended}.' if ended else ''
    return f'{text} THIS PYTHON IS BELOW THE MINIMUM.{reason} Install a newer Python ({record["download"]}); Zygote\'s environment must be rebuilt on it.', True
