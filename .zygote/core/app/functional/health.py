"""Z 2.19.126.32: the HEALTH CHECK of a project. Before a project runs inside Zygote (Run and Run test) and before a deployed program starts, one read-only check asks: can the Python this
project would run with import everything the code imports? Silent when yes. When not, the person gets one panel (ui_ux/health_panel.py) and chooses: use a Python that already has everything,
add the missing pieces to the Python the project uses, or make the project's own environment (app_tree/env, bare to begin with: Zygote's own environment is never copied into it).
What is read: the imports of the project's .py files (a scan: it reads and writes no code), app_tree/dependencies.json (the living list: see `living_list`) and the packages installed in a Python
(its dist-info folders, read from disk: no process is started to look). What is started, only after the person presses Install: ONE pip process, waited for (and, for a new private environment,
the standard venv module first). Plain Python, no Qt, no function inside a function. Words, names and lists are data: data/health.json."""
import ast
import importlib.metadata as metadata
import json
import os
import re
import shutil
import subprocess
import sys
import venv
from pathlib import Path

from functional import core
from functional.core import ZygoteError
from functional.env_check import EnvError, SCAN_SOURCE, entry_package, hand_packages, installed, normal, satisfies, site_dirs, specs
from functional import env_check

OK_STATES = ('ok', 'skipped')                 # Z 2.19.126.36: a skipped (Windows-only, on another system) row needs nothing
DATA_FILE = Path(__file__).resolve().parents[1] / 'data' / 'health.json'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def data():
    """data/health.json: the folder of the environment, the folders the scan skips, the words of Python runners, the import-name -> package-name table (a record to extend, never a gate)."""
    return json.loads(DATA_FILE.read_text(encoding='utf-8'))


def env_folder(project):
    return Path(project) / data()['env_folder']


def is_python_word(word):
    return Path(str(word)).stem.lower() in data()['python_words']


# ---- the scan: what the code imports (reads only) -----------------------------------------------------------------------
def skipped_folder(project, folder):
    """True for a folder the scan never enters: the data's names, Zygote's never-zipped folders and the project environment itself."""
    rel = Path(folder).relative_to(project).as_posix()
    if rel == '.zygote' or rel.startswith('.zygote/'):
        return True                                      # Z 2.19.126.36: .zygote is Zygote's own (its core copy, bat, notes, user data): what a project imports is never read from it
    if Path(folder).name in data()['skip_folders'] or rel in core.NEVER_ZIPPED or rel == data()['env_folder']:
        return True
    return any(rel.startswith(one + '/') for one in core.NEVER_ZIPPED)


def python_files(project):
    """Every .py file of the project (relative posix paths, sorted), without the folders the scan skips."""
    project = Path(project)
    found = []
    for folder, names, files in os.walk(project):
        names[:] = [one for one in names if not skipped_folder(project, Path(folder) / one)]
        found.extend((Path(folder) / one).relative_to(project).as_posix() for one in files if one.endswith('.py'))
    return sorted(found)


def imports_of(path):
    """The top-level names one file imports (absolute imports only). A file that does not parse gives nothing: it is not this check's job to judge it."""
    try:
        tree = ast.parse(Path(path).read_text(encoding='utf-8', errors='replace'))
    except (SyntaxError, ValueError, OSError):
        return set()
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(one.name.split('.')[0] for one in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split('.')[0])
    return names


def local_names(files):
    """The names the project itself provides (every .py file and every folder that holds one): an import of these is the project's own code, not a package."""
    names = set()
    for rel in files:
        parts = Path(rel).parts
        names.add(Path(parts[-1]).stem)
        names.update(parts[:-1])
    return names


def package_of(import_name):
    """The pip name for an import name: the table in data/health.json first, then what the running Python knows (PIL -> Pillow), else the import name itself."""
    table = data()['import_packages']
    if import_name in table:
        return table[import_name]
    try:
        known = metadata.packages_distributions().get(import_name)
    except (OSError, ValueError):
        known = None
    return known[0] if known else import_name


def scan(project):
    """{normal package name: {'name': pip name, 'file': the first file that imports it}} for everything the code imports that is neither standard library nor the project's own."""
    files = python_files(project)
    own = local_names(files)
    found = {}
    for rel in files:
        for one in sorted(imports_of(Path(project) / rel)):
            if one in sys.stdlib_module_names or one in own or one.startswith('_'):
                continue
            pip = package_of(one)
            found.setdefault(normal(pip), {'name': pip, 'file': rel, 'project': Path(project).name})
    return found


# ---- the living list (app_tree/dependencies.json) ---------------------------------------------------------------------------
def list_path(project):
    return Path(project) / core.DEPENDENCIES_REL


def read_entries(path):
    try:
        return list(json.loads(Path(path).read_text(encoding='utf-8')).get('dependencies') or [])
    except (OSError, ValueError, AttributeError):
        return []


def living_list(project, found):
    """Rewrite the scan's part of dependencies.json from `found` (the scan of now): every entry with "source": "scan" is thrown away and made again, a "pin" the old entry had is carried over,
    a package that is no longer imported drops out (so does its pin), and every other entry stays exactly as written. A package the project's own entries name by hand is not repeated.
    Nothing is written when the text would not change, and a project without the file gets none (Deploy reads it: it is the project's to make). Returns True when the file changed."""
    path = list_path(project)
    if not path.is_file():
        return False
    try:
        whole = json.loads(path.read_text(encoding='utf-8'))
    except ValueError as error:
        raise ZygoteError(f'{core.DEPENDENCIES_REL} is not valid JSON ({error}); the scan did not touch it.') from error
    entries = list(whole.get('dependencies') or [])
    old = {normal(one.get('pip', '')): one for one in entries if isinstance(one, dict) and one.get('source') == SCAN_SOURCE}
    hand = hand_packages(entries)
    kept = [one for one in entries if not (isinstance(one, dict) and one.get('source') == SCAN_SOURCE)]
    for key in sorted(found):
        if key in hand:
            continue
        entry = {'name': found[key]['name'], 'path': found[key]['name'], 'type': 'runtime', 'kind': 'required', 'pip': found[key]['name'], 'source': SCAN_SOURCE,
                 'why': f'imported by {found[key]["file"]}'}
        if old.get(key, {}).get('pin'):
            entry['pin'] = old[key]['pin']
        kept.append(entry)
    if kept == entries:
        return False
    whole['dependencies'] = kept
    core.write_json_whole(path, whole)
    return True


def component_lists(project):
    """The dependencies.json files of other programs inside this project (a component such as Libs/Parsers/Parser_Python carries its own): their package entries are part of this project's needs."""
    project = Path(project)
    found = []
    for folder, names, files in os.walk(project):
        names[:] = [one for one in names if not skipped_folder(project, Path(folder) / one)]
        if 'dependencies.json' in files and Path(folder) != project / 'app_tree':
            found.append(Path(folder) / 'dependencies.json')
    return sorted(found)


def needs(project, found=None):
    """Everything this project needs, as a list of {'name', 'key', 'pin', 'why'} sorted by name: the scan, the project's hand-written package entries and the package entries of its components.
    A pin of the project wins over a component's; two components that pin differently are said in 'notes'. Returns (needs, notes)."""
    found = scan(project) if found is None else found
    table = {}
    notes = []
    for key, one in found.items():
        table[key] = {'name': one['name'], 'key': key, 'pin': '', 'why': f'imported by {one["file"]} ({one.get("project", Path(project).name)})', 'origin': 'own'}
    own = read_entries(list_path(project))
    mine = Path(project).name
    sources = [(mine, core.DEPENDENCIES_REL, own, 'own')] + [(path.parent.name, path.relative_to(project).as_posix(), read_entries(path), 'pulled') for path in component_lists(project)]
    for source, where, entries, origin in sources:
        for one in entries:
            named = entry_package(one)
            if named is None:
                continue
            key = normal(named[0])
            row = table.setdefault(key, {'name': named[0], 'key': key, 'pin': '', 'why': f'named in {where} ({source})', 'origin': origin})
            if origin == 'own':
                row['origin'] = 'own'                                    # a package the project itself names or imports is the project's own need, whoever else names it
            if windows_only(row['name'], one):
                row['windows_only'] = True
            pin = named[1]
            if pin and row['pin'] and pin != row['pin'] and origin != 'own':
                notes.append(f'{row["name"]} is pinned {row["pin"]} by one side and {pin} by {source}: {row["pin"]} is kept.')
            elif pin and (not row['pin'] or origin == 'own'):
                row['pin'] = pin
    for row in table.values():
        if windows_only(row['name'], {}):
            row['windows_only'] = True
    return sorted(table.values(), key=lambda one: one['key']), notes


def windows_only(name, entry):
    """Z 2.19.126.36: True for a package that only exists for Windows: the names in data/health.json, or an entry that says "platform": "windows"."""
    return normal(name) in [normal(one) for one in data()['windows_only']] or str(entry.get('platform', '')).lower() == 'windows'


# ---- what a Python has (read from disk: no process) ---------------------------------------------------------------------------
def rows_for(python, wanted):
    """One row for each need against what `python` has installed (see env_check.rows_for)."""
    return env_check.rows_for(installed(python) if python else {}, wanted)


# ---- which Python ------------------------------------------------------------------------------------------------------------
def private_python(project):
    """The project's own environment's Python (app_tree/env), or None while there is none."""
    for rel in ('Scripts/python.exe', 'bin/python'):
        if (env_folder(project) / rel).is_file():
            return str(env_folder(project) / rel)
    return None


def chosen_python(project):
    """The Python this computer's person chose for this project in the panel (kept in the computer's own record, never in the project), when that file is still there."""
    path = core.load_state(project).get('env_python') or ''
    return path if path and Path(path).is_file() else None


def runner_python(project, word):
    """The Python a Python runner word runs with: the project's environment, else the Python chosen in the panel; None = nothing of the project's own (the old way: .zygote/env, then the PATH).
    The word keeps its name when the folder has one by that name (pythonw)."""
    mine = private_python(project) or chosen_python(project)
    if not mine:
        return None
    folder = Path(mine).parent
    for name in (word, word + '.exe'):
        if (folder / name).is_file():
            return str(folder / name)
    return mine


def zygotes_own(python):
    """True for a Python inside a Zygote environment (.zygote/env or the deployed .venv): packages are never added to it."""
    text = Path(python).as_posix().lower()
    return '/.zygote/env/' in text or '/.venv/' in text


def system_pythons():
    """The Pythons on this computer's PATH (the data names the words), without Zygote's own and without repeats."""
    found = []
    for word in data()['system_python_words']:
        path = shutil.which(word)
        if path and not zygotes_own(path) and str(Path(path).resolve()) not in [str(Path(one).resolve()) for one in found] and site_dirs(path):
            found.append(path)
    return found


# ---- the check -----------------------------------------------------------------------------------------------------------------
def check(project, word='python', refresh=True):
    """The health of this project for a run: {'healthy', 'python' (the one the run would use), 'rows', 'choices', 'notes'}. Reads only, except that `refresh` rewrites the scan's part of
    dependencies.json (see living_list). A choice is {'key': 'use'|'add'|'private', 'python', 'text'}: 'use' = another Python that already has everything, 'add' = put the missing pieces into
    the Python the run uses, 'private' = the project's own environment (made when it is missing, filled with all the needs)."""
    found = scan(project)
    if refresh:
        living_list(project, found)
    wanted, notes = needs(project, found)
    running = core.find_runner(project, word)
    rows = rows_for(running, wanted)
    report = {'python': running, 'word': word, 'rows': rows, 'notes': notes, 'choices': [], 'failed': []}
    report['healthy'] = all(one['state'] in OK_STATES for one in rows if one['origin'] == 'own')          # Z 2.19.126.36: the run is never blocked while its OWN declared needs are met
    report['pulled_missing'] = [one['name'] for one in rows if one['origin'] != 'own' and one['state'] not in OK_STATES]
    if report['healthy']:
        return report
    for other in system_pythons():
        if str(Path(other).resolve()) != str(Path(running).resolve()) and all(one['state'] in OK_STATES for one in rows_for(other, wanted) if one['origin'] == 'own'):
            report['choices'].append({'key': 'use', 'python': other, 'text': f'Use the Python already on this computer ({other}): it has everything.'})
    if not zygotes_own(running):
        names = ', '.join(one['name'] for one in rows if one['state'] not in OK_STATES)
        report['choices'].append({'key': 'add', 'python': running, 'text': f'Add {names} to {running}.'})
    where = 'Fill' if private_python(project) else 'Make'
    report['choices'].append({'key': 'private', 'python': private_python(project) or '', 'text': f'{where} this project\'s own environment ({data()["env_folder"]}) with everything the project needs.'})
    return report


def pip_run(python, words):
    """ONE pip process, waited for (env_check.pip_run); its failure is Zygote's own error type."""
    try:
        return env_check.pip_run(python, words, int(data()['pip_seconds']))
    except EnvError as error:
        raise ZygoteError(str(error)) from error


def apply(project, report, key, ticked=None):
    """Do the choice the person made (called only by the panel's Install button). `ticked` = the names the person left ticked (None = all). Returns one plain line of what was done."""
    rows = [one for one in report['rows'] if ticked is None or one['name'] in ticked]
    choice = next((one for one in report['choices'] if one['key'] == key), None)
    if choice is None:
        raise ZygoteError('That choice is not among the ones offered.')
    if key == 'use':
        state = core.load_state(project)
        state['env_python'] = choice['python']
        core.save_state(project, state)
        return f'This project now runs with {choice["python"]}.'
    if key == 'add':
        return installed_line(project, report, choice['python'], rows, 'Added to {python}.')
    made = private_python(project) is None
    if made:
        venv.EnvBuilder(with_pip=True, clear=False).create(str(env_folder(project)))
    mine = private_python(project)
    if mine is None:
        raise ZygoteError(f'The environment {env_folder(project)} was made but has no Python in it.')
    again = rows_for(mine, [{'name': one['name'], 'key': normal(one['name']), 'pin': one['pin'], 'why': '', 'origin': one['origin'], 'windows_only': one.get('windows_only', False)} for one in rows])
    line = installed_line(project, report, mine, again, ('Made' if made else 'Filled') + ' ' + str(env_folder(project)) + '.')
    state = core.load_state(project)
    state.pop('env_python', None)
    core.save_state(project, state)
    return line


def installed_line(project, report, python, rows, done):
    """Z 2.19.126.36: put the rows' packages into `python` (the one the run uses): ONE pip process for all of them; when it fails, one pip process for each (only after the Install press), so a package that cannot be
    collected never stops the others: report['failed'] = [(package, pip's own lines)]. Then the check's own reading of the SAME Python is made again: a package pip put somewhere the check does not read is
    report['unread'] = (names, folders pip named, folders the check reads). Returns one plain line."""
    words = specs(rows, True)
    report['failed'], report['unread'] = [], None
    if words:
        try:
            report['pip_folders'] = env_check.pip_folders(pip_run(python, words))
        except ZygoteError as first:
            report['pip_folders'] = []
            for word in words:
                try:
                    report['pip_folders'] += env_check.pip_folders(pip_run(python, [word]))
                except ZygoteError as one:
                    report['failed'].append((word, str(one)))
            if not report['failed']:
                report['failed'].append((', '.join(words), str(first)))
    failed = {normal(re.split(r'[=<>!~]', one[0])[0]) for one in report['failed']}
    kept = [{'name': r['name'], 'key': normal(r['name']), 'pin': r['pin'], 'why': '', 'origin': r['origin'], 'windows_only': r.get('windows_only', False)} for r in rows]
    left = [one['name'] for one in rows_for(python, kept) if one['state'] not in OK_STATES and normal(one['name']) not in failed]
    parts = []
    if report['failed']:
        parts.append('Not collected: ' + ', '.join(one[0] for one in report['failed']) + '.')
    if left:
        report['unread'] = (left, report.get('pip_folders', []), [str(one) for one in site_dirs(python)])
        parts.append(f'pip finished but the check still does not find {", ".join(left)} in {python}. pip names {", ".join(report.get("pip_folders", [])) or "no folder"}; the check reads {", ".join(report["unread"][2]) or "no folder"}.')
    return ' '.join(parts) if parts else done.format(python=python)


def remove_env(project):
    """Delete the project's own environment (the deploy cleanup: the next run makes it again from the fresh list). True when there was one."""
    folder = env_folder(project)
    if not folder.is_dir():
        return False
    shutil.rmtree(folder)
    return True
