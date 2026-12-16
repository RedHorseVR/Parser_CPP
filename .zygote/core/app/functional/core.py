"""Zygote core: everything the window does that is not drawing. Standard library only (the shortcut needs pywin32), so it
is fully testable.

Jobs: read a project's version and remember when it changed; take in a dropped build ZIP (with an undo snapshot);
make a ZIP of the project; keep the project's name; rename its folder; stamp a shortcut; hand a file to Windows.
Every failure raises ZygoteError with a plain message; nothing is recovered silently.
"""
import colorsys
import datetime
import json
import os
import random
import ctypes
import re
import filecmp
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid
import zipfile
from pathlib import Path, PurePosixPath

import pathsetup
from functional.changed_files import ChangedFiles

# Z 2.0: a project is its own code (app\), its made ZIPs (zip\), START_HERE.md, and a hidden .zygote\ folder that holds
# everything else Zygote keeps for it. .zygote is to Zygote what .git is to Git: the structure is fixed, the content is the project's.
DOT = '.zygote'
# Z 2.15: what is NOT machine state lives in the app tree, next to app: architecture, assets, bat, help, language, notes, setup, tests, tools, utils. It changes
# slower than the code and belongs to the project. .zygote keeps only the machine's side (bin, config, core, credentials, env, logs, user and the version).
TREE = 'app_tree'
TREE_FOLDERS = ('architecture', 'assets', 'bat', 'help', 'language', 'notes', 'OS_setup', 'setup', 'tests', 'tools', 'utils')


def zpath(root, *parts):
    """The ONE place that knows where a Zygote folder lives: <root>/app_tree/<name> for the app-tree folders, else <root>/.zygote/<name> .
    `root` is a project or Zygote's own folder; `parts` begin with the folder's name (a '/' inside a part is fine)."""
    names = [name for part in parts for name in str(part).replace('\\', '/').split('/') if name]
    base = TREE if names and names[0] in TREE_FOLDERS else DOT
    return Path(root) / base / Path(*names) if names else Path(root) / base


def zrel(*parts):
    """The same place as a path relative to the project, with forward slashes ('app_tree/bat/COMMIT.bat')."""
    return zpath('', *parts).as_posix().lstrip('/')
# These paths (relative to the project, with forward slashes) belong to the machine, not to a build. A build ZIP never writes
# into them and a project ZIP leaves them out (the user and credentials folders only on request).
SACRED = ('.git', 'zip', 'downloads', '.zygote/zip', '.zygote/core_zips', '.zygote/user', '.zygote/credentials', '.zygote/logs', '.zygote/env', '.zygote/models', 'app_tree/env')
PRIVATE = ('.zygote/user', '.zygote/credentials')       # the ones a person may deliberately carry to another machine
NEVER_ZIPPED = ('.git', '.pytest_cache', 'zip', 'downloads', '.zygote/zip', '.zygote/core_zips', 'deploy', '.zygote/logs', '.zygote/env', 'app_tree/env', 'app_tree/user', '.zygote/models', '.zygote/chatbots', '.zygote/chatbot_clues', '.zygote/user/core_undo', 'app_tree/tools/c/build', 'bin', 'temp', 'app_tree/temp')     # (the chatbot window's sign-in never travels, whatever is ticked: every .zygote/user/<company>_profile folder is left out by package_files)    # (__pycache__ is left out wherever it is)
ZYGOTE_ROOT = Path(__file__).resolve().parents[2]
ICON_FILE = zpath(ZYGOTE_ROOT, 'assets', 'icons', 'zygote.ico')
ICON_SET = zpath(ZYGOTE_ROOT, 'assets', 'icons')                  # Z 2.20.25: Zygote's icons: the .ico files (Z 2.20.25.1: the assorted box; one for every picture Zygote has; a project pulls only what it uses)
PNG_FOLDER = zpath(ZYGOTE_ROOT, 'assets', 'PNG')                   # Z 2.20.25 (Luis): every picture of Zygote's own that is a PNG (the folder pictures, the splash, the rings)
SVG_FOLDER = zpath(ZYGOTE_ROOT, 'assets', 'SVG')                   # Z 2.20.25: every drawing of Zygote's own, and the drawings of the icon set (NAME.svg beside NAME.ico by name)


def system_picture(name):
    """The ONE place that knows where Zygote's own picture of this file name is (Z 2.20.25): an .svg is in app_tree/assets/SVG, anything else in app_tree/assets/PNG. The file name is
    all a caller gives; nothing reads app/assets any more (it is gone)."""
    return (SVG_FOLDER if str(name).lower().endswith('.svg') else PNG_FOLDER) / name

CREDITS_FILE = zpath(ZYGOTE_ROOT, 'assets', 'CREDITS.txt')                                # where each icon of the set comes from and its license; travels with the icons (Make ZIP, Deploy)
CONSTRUCTION_ICON = system_picture('under_construction.png')   # the hard hat of the "Under construction" toast (Flaticon, credited in CREDITS.txt); data: replace the file to change it
SOURCE_ICON = system_picture('source.png')            # the picture of the app folder (the main code); data: replace the file to change it
BRICKS_ICON = system_picture('bricks.png')            # the picture of the Libs folder (colored bricks: the core modules a program is built from)
TOOLS_ICON = system_picture('tools.png')              # Z 2.19.126.69: the picture of the tools folder (a gear)
EXTRAS_ICON = system_picture('extras.png')            # the picture of the extras folder (the falling blocks)
START_HERE_ICON = system_picture('start_here.png')    # the picture of START_HERE.md (a brain over a book, blue, see-through)
ZIPPER_ICON = system_picture('zip_file.svg')                  # Z 2.20.5 (Luis): the picture of a .zip file (drawn for Zygote, from his prototype)
ZIP_FOLDER_ICON = system_picture('zip_folder.svg')           # Z 2.20.6 (Luis): the zip folder: a folder with the small zipper in the middle
GIT_FOLDER_ICON = system_picture('git_folder.svg')           # the .git folder: a folder stamped with our own drawn branch (not the Git logo)
ZIGNORE_FOLDER_ICON = system_picture('zignore_folder.svg')      # Z 2.20.25.13 (Luis): a folder that holds .zignore: a black Z under an orange do-not-enter ring
GIT_FILE_ICON = system_picture('git_file.svg')               # .gitignore: the same branch by itself
ZYGOTE_FOLDER_ICON = system_picture('zygote_folder.png')     # the .zygote folder: a folder stamped with the Zygote logo
ICONS_PNG_ICON = system_picture('icons_png.png')                          # Z 2.20.25.1 (Luis): the PNG folder wears a round white disc that says PNG, like the ICO and SVG ones
ICONS_SVG_ICON = system_picture('icons_svg.png')
ICONS_FOLDER_ICON = system_picture('icons_ico.png')                       # Z 2.20.7 (Luis): the icon library folder (app_tree/assets/icons) wears its own picture
THERMOMETER_ICON = system_picture('temp_folder.svg')        # Z 2.20.5 (Luis): the picture of the temp folder
DOWNLOADS_ICON = system_picture('downloads.png')    # the picture of the downloads folder and of the Open Downloads folder item (a ring, a green inside, a down arrow on a line; drawn by Luis)
SETUP_ICON = system_picture('setup_rocket.svg')        # Z 2.20.24 (Luis): the root setup folder's picture: a rocket pointing straight up with its plume underneath (drawn for Zygote)
STEMS_ICON = system_picture('stems_folder.svg')      # Z 2.20.25 (Luis): the stems folder: a folder with a green sprout (drawn for Zygote)
TEST_ICON = system_picture('test_files.svg')         # Z 2.20.25 (Luis): the test files folder: a test sheet with check boxes and a pencil (drawn for Zygote, modeled on his prototype)
DEPLOY_ICON = system_picture('deploy.png')            # the picture of the deploy folder (the rocket; see functional/deploy.py)
APP_TREE_ICON = system_picture('app_tree.png')      # the picture of the app_tree folder in the Workbench (data: replace the file to change it)
UI_PICTURES = zpath(ZYGOTE_ROOT, 'assets', 'ui')            # the pictures of Zygote's own buttons and rows (recycle_bin.png, up_folder.png): swap the file, no rebuild
NOTEPAD = 'notepad.exe'                      # "Open as text" always uses Notepad
VERSION_PLACES = ('.zygote/VERSION.txt', 'VERSION.txt')   # a folder from before Z 2.0 (or a foreign one) keeps it at the root; both are read


class ZygoteError(Exception):
    pass


class MissingModule(ZygoteError):
    """Z 2.20.10: a Python module Zygote itself needs is not installed in its environment; `.module` is the import name. The window answers it with the "Install it?" dialog (never a bare error)."""

    def __init__(self, module, text):
        super().__init__(text)
        self.module = module


class LockedFiles(ZygoteError):
    """An update could not start because files it replaces are in use or read-only; `.files` names them (the message says what to do)."""

    def __init__(self, message, files):
        super().__init__(message)
        self.files = list(files)


def under(rel, folder):
    """True when the relative path `rel` is `folder` itself or lies inside it (case-insensitive, like Windows)."""
    rel, folder = rel.lower(), folder.lower()
    return rel == folder or rel.startswith(folder + '/')


def never_zipped(rel):
    """Z 2.19.126.44: True for a path no ZIP ever carries (NEVER_ZIPPED, incl. the old .zygote/chatbot_clues): it can never count as changed, new or deleted."""
    return any(under(rel, name) for name in NEVER_ZIPPED)


def is_sacred(rel):
    return any(under(rel, name) for name in SACRED)


def is_nested_git(rel):
    """True for a .git at any depth below the top (a nested repo or a submodule's pointer file): repo machinery of this computer, never written by a drop."""
    parts = rel.split('/')
    return '.git' in parts[:-1] or (len(parts) > 1 and parts[-1] == '.git')


# The project's own copy of Zygote and its settings: blue like the sacred folders (shown first, never copied, renamed or thrown away), but a build ZIP may still
# write into them (only Update writes the core; nothing else is blocked).
FROZEN = ('.zygote/core', '.zygote/config', '.zygote/bin', '.zygote/languages', '.zygote/chatbots', '.zygote/commands', '.zygote/stems')      # Z 2.19.126.29: the language files and the chatbot clues are core too: blue


def is_protected_file(rel):
    """True for a blue FILE at the project's top (START_HERE.md): shown with the blue folders, cannot be thrown away, but a build ZIP may replace it."""
    return bool(rel) and rel.lower() in [name.lower() for name in PROTECTED_FILES]


CHAT_PREFIX = 'chatbot_'                         # Z 2.19.126.47: on disk a chat is always chatbot_<fixed code> (see functional/chat_places.py)
BLUE_FOLDERS = ('app_tree/chatbots', 'app_tree/notes', 'app_tree/tests', 'app_tree/architecture')      # Z 2.19.126.47: development-only, never deployed; the FOLDER itself is protected (what is inside is the person's, with care)


def is_structure_folder(rel):
    """True for a folder of Zygote's chat tree that is never deleted in the workbench: the four blue app_tree folders themselves, a chat's own folder under app_tree/chatbots (chatbot_<code>, and its mailbox),
    and a chat's folder in downloads (downloads/chatbot_<code>). Z 2.19.126.48: no company level anywhere. A chat's folders go only with the chat. Files inside are not covered."""
    if not rel:
        return False
    parts = rel.lower().split('/')
    if rel.lower() in BLUE_FOLDERS:
        return True
    if parts[:2] == ['app_tree', 'chatbots'] and len(parts) in (3, 4):
        return parts[2].startswith(CHAT_PREFIX) and (len(parts) == 3 or parts[3] == 'mailbox')
    return len(parts) == 2 and parts[0] == 'downloads' and parts[1].startswith(CHAT_PREFIX)


def is_blue(rel):
    """True for a path shown in blue: the sacred ones, the frozen ones, the .zygote folder itself (it holds only blue things and Zygote's two version files), and the chat tree's structure folders."""
    return rel == DOT or is_sacred(rel) or any(under(rel, name) for name in FROZEN) or (is_structure_folder(rel) and not rel.lower().startswith('downloads/'))


def now():
    return datetime.datetime.now().astimezone()


# ---- the project's own record: TWO files. What belongs to the PROJECT travels with it (.zygote\config\project.json: name, icon, run settings, entry point, look, deploy settings,
# the agents' saved prompts). What belongs to THIS COMPUTER stays out of every ZIP (.zygote\user\zygote.json: window place, zoom, layout, shells, console choice, git program...).
# One rule: files in user never travel, files in config always do.
PROJECT_KEYS = ('description', 'description_auto', 'name', 'icon', 'run', 'entry', 'theme', 'outer_color', 'deploy', 'ai_prompts', 'license', 'language', 'output', 'readme_declined')
PERSONAL_KEYS = ('chatbots', 'chatbot_microphone', 'env_python')               # Z 2.19.49: the chat addresses belong to the person, never to the project: this computer's record wins over a project.json that arrives in a ZIP


def state_path(project):
    """The computer's own record of the project (never in a ZIP)."""
    return Path(project) / DOT / 'user' / 'zygote.json'


def project_state_path(project):
    """The record that travels with the project (in every ZIP)."""
    return Path(project) / DOT / 'config' / 'project.json'


def read_record(path):
    if not path.is_file():
        return {}
    try:
        found = json.loads(path.read_text(encoding='utf-8'))
    except ValueError as error:
        raise ZygoteError(f'{path} is not readable ({error}). Fix or remove it.') from error
    if not isinstance(found, dict):
        raise ZygoteError(f'{path} must hold one JSON object.')
    return found


def load_state(project):
    """Both records as one. An older project still keeps its project keys in the computer's file: they are read from there until the next save moves them (the project's own file wins)."""
    ours = read_record(state_path(project))
    state = dict(ours)
    state.update(read_record(project_state_path(project)))
    for key in PERSONAL_KEYS:                                # an older project.json may still hold them (builds 2.19.46 to 2.19.48): used when this computer has none, and the next save moves them
        if key in ours:
            state[key] = ours[key]
    return state


def write_json_whole(path, data):
    """Z 2.19.125: ONE way to write a state or history JSON: the whole text goes to a file beside it, then os.replace puts it in place at once. Two Zygotes writing at the same moment (or a crash in the
    middle) can no longer leave a half-written file. A write that cannot finish removes its own piece and the error is loud (nothing is swallowed)."""
    path = Path(path)
    beside = path.with_name(f'{path.name}.{os.getpid()}.part')
    try:
        with beside.open('w', encoding='utf-8') as handle:
            handle.write(json.dumps(data, indent=2) + '\n')
            handle.flush()
            os.fsync(handle.fileno())
        replace_with_retry(beside, path)
    except OSError:
        beside.unlink(missing_ok=True)
        raise


REPLACE_TRIES = 3          # Z 2.19.125.1: FLAGGED DOCTRINE EXCEPTION (written reason): on Windows another Zygote holding the file for a moment makes os.replace raise PermissionError.
REPLACE_PAUSE = 0.5        # The ONLY authorized pause: between those tries, on PermissionError only. Not a general timer. After the last try the error is raised, loud.


def replace_with_retry(beside, path):
    """os.replace, tried up to REPLACE_TRIES times with REPLACE_PAUSE between tries, for PermissionError only; any other error, or the last failure, is raised."""
    import time
    for attempt in range(1, REPLACE_TRIES + 1):
        try:
            os.replace(beside, path)
            return
        except PermissionError:
            if attempt == REPLACE_TRIES:
                raise
            time.sleep(REPLACE_PAUSE)


def save_state(project, state):
    """The project's keys go to the file that travels, the rest to the computer's file; a project key left over in the computer's file is removed (moved, not copied)."""
    mine = {key: value for key, value in state.items() if key in PROJECT_KEYS}
    ours = {key: value for key, value in state.items() if key not in PROJECT_KEYS}
    path, travelling = state_path(project), project_state_path(project)
    if mine or travelling.is_file():
        travelling.parent.mkdir(parents=True, exist_ok=True)
        write_json_whole(travelling, mine)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json_whole(path, ours)


def run_settings_missing(project):
    """The sentence to say when a project has code in app\\ and no run settings saved at all (a project rebuilt from a copy that lost them), else ''. Zygote itself is exempt."""
    project = Path(project)
    state = load_state(project)
    if clean_path(project) == ZYGOTE_ROOT or state.get('run') or state.get('entry') or not any(project.glob('app/*.py')):
        return ''
    return ('Run settings missing: this project has code in app\\ but no runner or entry point is saved. Open Project > Settings… > Run and choose them '
            '(they are kept in .zygote\\config\\project.json and travel with the project).')


def settings_path():
    return ZYGOTE_ROOT / DOT / 'user' / 'settings.json'


def load_settings():
    """This computer's own settings for Zygote (kept in Zygote's .zygote\\user\\ folder, which no build ZIP touches)."""
    path = settings_path()
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except ValueError as error:
        raise ZygoteError(f'{path} is damaged ({error}). Fix or delete it.') from error


RECENT_KEY = 'recent_projects'                           # Z 2.20.6: this computer's settings: the project folders opened last, newest first
RECENT_LIMIT = 10
ALWAYS_WORKBENCH_KEY = 'always_open_workbench'           # Z 2.20.6 (Luis): the tick that stops the start question of a workbench Zygote (default off)
LAST_CHATBOT_KEY = 'last_chatbot'                         # Z 2.19.126.50: in this computer's settings: the front address of the company used last (a blank session opens on it)
SCRATCH_PREFIX = 'zygote_new_'                            # Z 2.19.126.50: a blank session's working folder in the computer's temp folder: it ends with the window


def company_front(url):
    """The front address of the company of any chat address: the address data/chatbots.json lists for that site, else the site's own front page."""
    from urllib.parse import urlparse
    parts = urlparse(url or '')
    if not parts.netloc:
        return ''
    listed = next((one['url'] for one in known_chatbots() if urlparse(one['url']).netloc == parts.netloc), '')
    return listed or f'{parts.scheme}://{parts.netloc}/'


def remember_last_chatbot(url):
    """The company the person used last is kept for a blank session (one setting; nothing else changes)."""
    front = company_front(url)
    if front and load_settings().get(LAST_CHATBOT_KEY) != front:
        save_setting(LAST_CHATBOT_KEY, front)


def last_chatbot():
    """The front address of the company used last on this computer, '' on a fresh install (the chat must be set up first)."""
    return str(load_settings().get(LAST_CHATBOT_KEY) or '')


def make_scratch_project():
    """Z 2.19.126.50: a blank session's folder: made in the temp folder with the Zygote structure so the chat has a place for what it sends and gets. Not a project of the person: when the chat
    gives its first ZIP that ZIP becomes the project; the folder is removed when the window closes (remove_scratch_project)."""
    import tempfile
    folder = clean_path(tempfile.mkdtemp(prefix=SCRATCH_PREFIX))
    adopt_project(folder, 'New project')
    set_project_name(folder, 'New project')
    return folder


def remove_scratch_project(folder):
    """The folder of a blank session goes with its window. Only a folder made by make_scratch_project (in the temp folder, by its name) is ever removed; anything else raises."""
    import tempfile
    folder = clean_path(folder)
    if folder.parent != clean_path(tempfile.gettempdir()) or not folder.name.startswith(SCRATCH_PREFIX):
        raise ZygoteError(f'{folder} is not a blank session folder: nothing was removed.')
    shutil.rmtree(folder)


def save_setting(key, value):
    settings = load_settings()
    settings[key] = value
    settings_path().parent.mkdir(parents=True, exist_ok=True)
    write_json_whole(settings_path(), settings)


def is_known_project(folder):
    """True when Zygote has already recorded a confirmed name for this folder (its record holds a name)."""
    return bool(load_state(folder).get('name'))


def project_name(project):
    return load_state(project).get('name') or Path(project).name


def set_project_name(project, name):
    name = name.strip()
    if not name:
        raise ZygoteError('The project name is empty.')
    state = load_state(project)
    state['name'] = name
    save_state(project, state)


def version_lines(project):
    """Z 2.20.25.35 (Luis): the lines of VERSION.txt (conflict markers skipped): line one is the version (Z_2.20.25.35), line two is the FULL project name (Zygote, VFlow). [] when the project has none."""
    path = next((Path(project) / rel for rel in VERSION_PLACES if (Path(project) / rel).is_file()), None)
    if path is None:
        return []
    lines = path.read_text(encoding='utf-8').strip().splitlines()
    if lines and lines[0].startswith(CONFLICT_HEAD):                   # Z 2.19.126.91 (Luis): a merge left git's markers here: the HEAD (this computer's) side is the version
        lines = lines[1:]
    return [line.strip() for line in lines]


def read_version(project):
    """First line of VERSION.txt, or None when the project has none (the window then shows "?")."""
    lines = version_lines(project)
    return lines[0] if lines else None


def project_name_line(project):
    """Z 2.20.25.35 (Luis): the full project name on line two of VERSION.txt, or '' when the project has no such line yet."""
    lines = version_lines(project)
    return lines[1] if len(lines) > 1 else ''


def version_text(version, name):
    """The text of a VERSION.txt: the version, then the full project name (the pull check reads both lines). ONE place that writes it."""
    return f'{version}\n{name}\n' if (name or '').strip() else f'{version}\n'


CONFLICT_HEAD = '<<<<<<<'                                     # the first marker git writes in a file that has a merge conflict
HEAD_FLAG = ' << HEAD'                                        # what the header adds after the version while the version file holds a conflict


def version_in_conflict(project):
    """True while the version file holds git's conflict markers (the project is under merge resolution)."""
    path = next((Path(project) / rel for rel in VERSION_PLACES if (Path(project) / rel).is_file()), None)
    return path is not None and path.read_text(encoding='utf-8').lstrip().startswith(CONFLICT_HEAD)


def heal_commands_folder(project):
    """Z 2.19.126.91 (Luis): the commands folder at the project root is REQUIRED, empty by default (the user's own commands go in it). Made when it is missing. Returns the line to say, or ''."""
    folder = clean_path(project) / COMMANDS_FOLDER
    if folder.exists():
        return ''
    folder.mkdir()
    return f'The folder {COMMANDS_FOLDER} was missing and has been made (empty: your own commands go in it).'


APP_USER = 'app_tree/user'
APP_USER_README = zpath(ZYGOTE_ROOT, 'assets', 'app_user_README.md')
APP_USER_IGNORE = ('/app_tree/user/*', '!/app_tree/user/README.md')


def ensure_app_user(project):
    """Z 2.20.6 (Luis, the app tree shape): app_tree/user is the one home of what a program keeps for a person. Made with its README when missing, and the top .gitignore keeps the README only (written
    only where a .gitignore already exists; adopt writes the whole file). Nothing that is there is replaced. Returns the sentences for the Log (empty when nothing was needed)."""
    project = clean_path(project)
    said = []
    folder = project.joinpath(*APP_USER.split('/'))
    if not (project / '.zygote').is_dir():
        return said
    if not (folder / 'README.md').is_file():
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'README.md').write_text(APP_USER_README.read_text(encoding='utf-8'), encoding='utf-8')
        said.append(f'{APP_USER}/README.md was missing and has been made.')
    top = project / '.gitignore'
    if top.is_file():
        lines = top.read_text(encoding='utf-8').splitlines()
        missing = [one for one in APP_USER_IGNORE if one not in [line.strip() for line in lines]]
        if missing:
            top.write_text('\n'.join(lines) + ('\n' if lines else '') + '\n# What the program keeps for a person: this computer only, the README is tracked.\n' + '\n'.join(missing) + '\n', encoding='utf-8')
            said.append(f'.gitignore now keeps only the README of {APP_USER}.')
    return said


LAUNCHER_IGNORE = ('*.lnk', '*_zide')


def ensure_launcher_ignored(project):
    """Z 2.20.25.10 (Luis: keep the project clean for git): the icon Setup makes (the launcher: <project>_ZIDE.lnk on Windows, <project>_zide elsewhere) holds this computer's paths and is never committed.
    Added to the top .gitignore where a line is missing (only where a .gitignore exists; adopt writes the whole file). Nothing there is changed. Returns True when lines were added."""
    top = clean_path(project) / '.gitignore'
    if not top.is_file():
        return False
    lines = top.read_text(encoding='utf-8').splitlines()
    missing = [one for one in LAUNCHER_IGNORE if one not in [line.strip() for line in lines]]
    if not missing:
        return False
    top.write_text('\n'.join(lines) + ('\n' if lines else '') + '\n# The launcher icon Setup makes holds this computer\'s paths: never committed or shipped.\n' + '\n'.join(missing) + '\n', encoding='utf-8')
    return True


def track_version(project):
    """The current version and the moment Zygote first saw it. The moment is recorded inside the record when the
    version differs from the one recorded last time (never read from a file's modified time). (None, None) if no version."""
    version = read_version(project)
    state = load_state(project)
    if version is not None and state.get('version') != version:
        state['version'] = version
        state['version_since'] = now().isoformat(timespec='seconds')
        save_state(project, state)
    return version, state.get('version_since') if version is not None else None


def version_direction(before, after):
    """'forward', 'back' or 'changed' for two versions like Z_1.1.3 and Z_1.1.4 (compared by their numbers)."""
    one, two = (tuple(int(n) for n in re.findall(r'\d+', v or '')) for v in (before, after))
    if not one or not two or one == two:
        return 'changed'
    return 'forward' if two > one else 'back'


# ---- assets: a dropped file of a known type goes to its own folder under .zygote\assets ---------------------------------------------------
ASSET_FOLDERS = {'.ico': 'icons', '.icns': 'icons', '.png': 'PNG', '.svg': 'SVG'}       # file type -> its folder in app_tree\\assets (Z 2.20.25: icons hold the .ico files, the pictures and drawings have their own folders)


def asset_folder(path):
    """The folder name under .zygote\assets for a dropped file, or None when its type is not an asset type Zygote knows."""
    return ASSET_FOLDERS.get(Path(path).suffix.lower())


def asset_destination(project, path):
    """Where a dropped asset would be copied: <project>\\app_tree\\assets\\<its folder>\\<its name>. Raises for a type that has no folder."""
    folder = asset_folder(path)
    if folder is None:
        raise ZygoteError(f'{Path(path).name}: Zygote takes a ZIP (a build) or an asset of these types: {", ".join(sorted(ASSET_FOLDERS))}.')
    return zpath(clean_path(project), 'assets', folder, Path(path).name)


def add_asset(project, path):
    """Copy a dropped file into its asset folder. The caller has already asked about an existing file of that name. Returns the new path."""
    path = Path(path)
    if not path.is_file():
        raise ZygoteError(f'{path} is not a file.')
    dest = asset_destination(project, path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, dest)
    return dest


def own_code_changed(project, rels):
    """True when the project is this very Zygote and any of the files touched lives under app\\ (Zygote runs old code until restarted)."""
    return Path(project).resolve() == ZYGOTE_ROOT and any(rel.startswith('app/') for rel in rels)


def version_name(version):
    """The part before the last underscore: Z_1.0.0 -> Z."""
    return version.rsplit('_', 1)[0] if version and '_' in version else version


def has_git(folder):
    return (Path(folder) / '.git').exists()


def git_branch(folder):
    """Z 2.20.25.10 (Luis): the name of the branch the project is on, read from .git/HEAD (a file read, no program). A detached HEAD gives its short hash in words; no repository or an unreadable file gives ''."""
    head = Path(folder) / '.git' / 'HEAD'
    try:
        text = head.read_text(encoding='utf-8').strip()
    except OSError:
        return ''
    if text.startswith('ref: refs/heads/'):
        return text[len('ref: refs/heads/'):]
    return f'detached at {text[:7]}' if text else ''


def clean_path(path):
    """The absolute path with every '.' and '..' folded away (RUN.bat hands over ...\\app_tree\\bat\\..\\.., which must read as the project folder).
    Symbolic links and mapped drives are left as they are (Path.resolve would turn R: into a network name)."""
    return Path(os.path.normpath(os.path.abspath(str(path))))


# ---- renaming a project folder ---------------------------------------------------------------------------------
def check_folder_name(name):
    if not name or name != name.strip() or name.endswith('.') or re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
        raise ZygoteError(f'"{name}" cannot be a folder name on Windows (no < > : " / \\ | ? *, no dot or space at the end).')


def check_project_name(name, rename):
    """The one check of a project name (and, when the folder is renamed too, of the folder name). Raises ZygoteError."""
    if not name:
        raise ZygoteError('Give the project a name.')
    if rename:
        check_folder_name(name)


def folder_rename_problem(project, new_name):
    """Why the project's folder cannot take `new_name`: ('used', sentence) when a folder or file of that name is already next to it, ('name', sentence) when it is
    not a folder name; None when it can. Nothing is changed."""
    project = Path(project)
    try:
        check_folder_name(new_name)
    except ZygoteError as error:
        return 'name', str(error)
    target = project.with_name(new_name)
    if target != project and target.exists():
        return 'used', f'The name "{new_name}" is already used by a folder or file next to {project.name}. Nothing was renamed: choose another name.'
    return None


def refresh_beside_shortcut(old_beside, project):
    """After the project's folder was renamed: the launcher copy that sat BESIDE the old folder (dragged out of the workbench; named from the project's own record,
    never by a pattern) still holds the old place. It is deleted and the new launcher from inside the project is copied up in its place. Windows launchers
    are shortcuts; elsewhere nothing is done. Returns the sentence for the Log, or None when there was no copy beside the folder."""
    if not LAUNCHER_IS_SHORTCUT:
        return None
    old_beside, project = Path(old_beside), clean_path(project)
    inside = project / launcher_name(project)
    if not old_beside.is_file() or not inside.is_file():
        return None
    target = project.parent / inside.name
    if target.exists() and target != old_beside:
        return f'{inside.name} beside the folder was left as it is (that name is taken); the old {old_beside.name} still holds the old place.'
    old_beside.unlink()
    shutil.copy2(inside, target)
    return f'The shortcut beside the folder is now {target.name}: it points at the renamed project.'


SHCNF_PATHW = 0x0005                                           # Z 2.20.14: SHChangeNotify flags
SHCNF_FLUSHNOWAIT = 0x3000                                     # return at once: do not wait until every shell window has handled the notice (a busy window froze the desktop)


def notify_shell(folder):
    """Tell Windows that a folder changed, so icon marks (TortoiseGit) are asked for again. An API call in this process, not a new process.
    Returns False where there is no Windows shell (nothing to tell)."""
    if not hasattr(ctypes, 'windll'):
        return False
    ctypes.windll.shell32.SHChangeNotify(0x00001000, SHCNF_PATHW | SHCNF_FLUSHNOWAIT, os.path.normpath(str(folder)), None)       # SHCNE_UPDATEDIR; Z 2.20.14: the call returns at once (no wait for every shell window)
    return True


def rename_folder(project, new_name):
    """Rename the project's folder (same parent). Returns the new path. The caller releases anything holding the folder."""
    project = Path(project)
    check_folder_name(new_name)
    target = project.with_name(new_name)
    if target == project:
        return project
    if target.exists():
        raise ZygoteError(f'A folder named "{new_name}" already exists next to {project.name}.')
    try:
        project.rename(target)
    except OSError as error:
        raise ZygoteError(f'Windows would not rename {project} to "{new_name}": {error}') from error
    return target


# ---- build ZIPs ------------------------------------------------------------------------------------------------
def inspect_zip(zip_path):
    """Check a dropped ZIP and say what it would do. Writes nothing.

    Returns {'version', 'strip', 'write': [(member, relative path)], 'skipped': [relative path]}.
    A build ZIP carries VERSION.txt at its root, or inside one single top folder (which is then stripped).
    """
    zip_path = Path(zip_path)
    if not zipfile.is_zipfile(zip_path):
        raise ZygoteError(f'Not a ZIP file: {zip_path.name}')
    with zipfile.ZipFile(zip_path) as zf:
        bad = zf.testzip()
        if bad:
            raise ZygoteError(f'{zip_path.name} is damaged (first bad entry: {bad})')
        members = [i for i in zf.infolist() if not i.is_dir()]
        for info in members:
            parts = PurePosixPath(info.filename.replace('\\', '/')).parts
            if info.filename.startswith(('/', '\\')) or '..' in parts or (parts and ':' in parts[0]):
                raise ZygoteError(f'{zip_path.name} holds an unsafe path: {info.filename}')
        names = [i.filename.replace('\\', '/') for i in members]
        if any(place in names for place in VERSION_PLACES):
            strip = ''
        else:
            tops = {n.split('/', 1)[0] for n in names if '/' in n}
            if len(tops) != 1 or any('/' not in n for n in names) or not any(f'{next(iter(tops))}/{place}' in names for place in VERSION_PLACES):
                raise ZygoteError(f'{zip_path.name} is not a build ZIP: it has no VERSION.txt at its root (or in .zygote\\).')
            strip = next(iter(tops)) + '/'
        member = next(strip + place for place in VERSION_PLACES if strip + place in names)
        version = zf.read(member).decode('utf-8').strip().splitlines()
        if not version:
            raise ZygoteError(f'{zip_path.name}: VERSION.txt is empty')
        write, skipped, odd = [], [], []
        for info in members:
            rel = info.filename.replace('\\', '/')[len(strip):]
            if is_sacred(rel) or is_nested_git(rel):
                skipped.append(rel)
            elif odd_name(rel):
                odd.append(rel)                                               # Z 2.20.8 (Luis): a name with letters outside plain ASCII is never written (the cause of the VFlow pull failure); it is listed for the person
            else:
                write.append((info.filename, rel))
    return {'version': version[0].strip(), 'name': version[1].strip() if len(version) > 1 else '', 'strip': strip, 'write': write, 'skipped': skipped, 'odd': odd, 'names': [rel for _member, rel in write] + skipped}


def odd_name(rel):
    """Z 2.20.8 (Luis, after the VFlow pull failed on re-encoded GitHub link names): True when a path holds a character outside plain ASCII. The ONE gate for names a ZIP brings in: such a name is
    skipped (never written) and listed, so a name Windows cannot write can never block a pull. A real file with an accent is skipped too, and listed; the person decides."""
    return any(ord(letter) > 127 for letter in rel)


def odd_names_on_disk(project, rels):
    """The listed names that exist as files in the project (a copy an earlier pull left). Nothing is written."""
    project = clean_path(project)
    found = []
    for rel in rels:
        target = project.joinpath(*rel.split('/'))
        try:
            inside = target.resolve().is_relative_to(project.resolve())
        except OSError:
            inside = False
        if inside and target.is_file():
            found.append(rel)
    return found


def delete_odd_names(project, rels):
    """The Delete of the skipped-names panel: removes those files from the project (files only, only inside the project). Returns the names removed."""
    project, removed = clean_path(project), []
    for rel in odd_names_on_disk(project, rels):
        project.joinpath(*rel.split('/')).unlink()
        removed.append(rel)
    return removed


# ---- the drop guard: a dropped build must be an update of THIS project (no mixing of projects) ----------------------------------------
ZYGOTE_SHAPE = ('app/ui_ux/main_window.py', 'app/bootstrap.py')           # files only Zygote's own program has (its build ZIPs carry them)


def plain_name(name):
    """A project name with case and punctuation taken away (VFLOW_ and VFlow both give vflow)."""
    return re.sub(r'[^a-z0-9]', '', (name or '').casefold())


def same_name(one, two):
    """True when two project names are the same name: case and punctuation do not count (VFLOW_ and VFlow are the same project)."""
    return bool(plain_name(one)) and plain_name(one) == plain_name(two)


def is_zygote_build(plan):
    """True when a ZIP's files are Zygote's own program (a build of Zygote), whatever its version says."""
    return any(shape in plan['names'] for shape in ZYGOTE_SHAPE)


def is_zygote_project(project):
    """True when the project folder is Zygote's own program (the installed one, or a copy of it)."""
    return any((Path(project) / shape).is_file() for shape in ZYGOTE_SHAPE)


def project_names(project):
    """The names this project goes by: the part before the number of its current version, the name in its record and its folder name."""
    version = read_version(project)
    return [name for name in (version_name(version) if version else None, load_state(project).get('name'), Path(project).name) if name]


def check_drop(project, plan):
    """Judge a dropped build before anything is unpacked. Returns {'verdict': 'refuse' | 'back' | 'unknown' | 'ok', 'text': words for the person}.
    refuse  = it is not an update of this project (another project's build, or Zygote's own program dropped on a project): never unpacked
    back    = the same project but an older version: asked first (the answer is No unless the person says Yes)
    unknown = the project has no version yet and the ZIP does not carry its name: asked first
    ok      = the same project, a newer (or the same) version."""
    new, old = plan['version'], read_version(project)
    mine = project_names(project)
    heading = "This project does not look like an update to what you're working on."
    if is_zygote_build(plan) and not is_zygote_project(project):
        return {'verdict': 'refuse', 'text': "This is Zygote itself, not an update of this project: start the new Zygote, then use File > Update project's Zygote…"}
    ours, theirs = project_name_line(project), plan.get('name') or ''                 # Z 2.20.25.35 (Luis): the ZIP is read before anything is applied: its project name (line two of its VERSION.txt) must be this project's name
    if ours and not theirs:
        return {'verdict': 'unknown', 'text': f'This ZIP ({new}) has no project name line in its VERSION.txt (line two), and this project is {ours}. Unpack it over the project anyway?'}
    if ours and not same_name(theirs, ours):
        return {'verdict': 'refuse', 'wrong_name': theirs, 'right': find_right_project(project, plan),
                'text': f'This is the wrong project.\n\nThe ZIP is {new} of the project {theirs}; the project open here is {old or Path(project).name} of {ours}. Nothing was unpacked and nothing was changed.'}
    name = version_name(new)
    if any(same_name(name, known) for known in mine):
        if old and version_direction(old, new) == 'back':
            return {'verdict': 'back', 'text': f'This ZIP is OLDER.\n\nZIP: {new}\nPROJECT NOW: {old}\n\nUnpacking it goes BACK to the older version. Unpack it over the project anyway? '
                                                   '(Project > Revert project… can undo it afterwards.)'}
        return {'verdict': 'ok', 'text': ''}
    if old is None and not any(known for known in mine if known != Path(project).name):
        return {'verdict': 'unknown', 'text': f'This project has no version yet, and {new} does not carry its name. Unpack it over the project anyway?'}
    return {'verdict': 'refuse', 'wrong_name': name, 'right': find_right_project(project, plan),
            'text': f'This is the wrong project.\n\nThe ZIP is {new}; the project open here is {old or Path(project).name} (it goes by: {", ".join(sorted(set(mine)))}). '
                    'Nothing was unpacked and nothing was changed.'}


def find_right_project(project, plan):
    """The folder of the project a refused ZIP belongs to, looked for BESIDE the open project (in the same parent folder): a folder named like the ZIP's project, or one
    with a .zygote folder whose project goes by that name. None when there is none. Nothing outside that one folder is searched."""
    name = version_name(plan['version'])
    here = clean_path(project)
    if not name or not here.parent.is_dir():
        return None
    for folder in sorted(here.parent.iterdir(), key=lambda one: one.name.lower()):
        if folder == here or not folder.is_dir() or not (folder / DOT).is_dir():
            continue
        if same_name(folder.name, name) or any(same_name(known, name) for known in project_names(folder)):
            return folder
    return None


def new_project_name(plan):
    """The folder name for a build ZIP opened as a new project: the project's name from its version (PARSER_PYTHON_0.1.5 gives PARSER_PYTHON). Raises for Zygote's own build."""
    if is_zygote_build(plan):
        raise ZygoteError("This is Zygote itself, not a project: start the new Zygote, then use File > Update project's Zygote…")
    name = version_name(plan['version'])
    check_item_name(name)
    return name


def unpack_new_project(zip_path, parent):
    """Open a build ZIP as a NEW project: a folder named after the project is made inside `parent` and the ZIP is unpacked there (the same files an update would write; the
    .git and sacred folders of the ZIP are left out, as in an update). A folder of that name that is already there is never deleted: it is moved beside it to
    NAME_old_<date>_<time>. Returns (new folder, moved old folder or None). When the unpacking fails the old folder is put back and the error says so."""
    parent = Path(parent)
    if not parent.is_dir():
        raise ZygoteError(f'The folder {parent} is not there.')
    plan = inspect_zip(zip_path)
    name = new_project_name(plan)
    dest = parent / name
    old = None
    if dest.exists():
        stamp = datetime.datetime.now().strftime('%Y-%m-%d_%H%M%S')
        old = parent / f'{name}_old_{stamp}'
        if old.exists():
            raise ZygoteError(f'{old.name} is there already. Try again in a moment.')
        try:
            shutil.move(str(dest), str(old))
        except OSError as error:
            raise ZygoteError(f'The old {name} folder could not be moved aside ({error}). Close whatever uses it (a window, a program), then try again. Nothing was unpacked.') from error
    try:
        with zipfile.ZipFile(zip_path) as zf:
            for member, rel in plan['write']:
                target = dest.joinpath(*rel.split('/'))
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member) as src, open(target, 'wb') as dst:
                    dst.write(src.read())
    except OSError as error:
        shutil.rmtree(dest, ignore_errors=True)
        if old is not None:
            shutil.move(str(old), str(dest))
        raise ZygoteError(f'Windows refused to write {error.filename or "a file"} ({error.strerror or error}). The new folder was removed'
                          + (' and the old one is back where it was.' if old is not None else '.')) from error
    return dest, old


def protected_folders(skipped):
    """The sacred folders that a drop did not overwrite, in SACRED order (.git first)."""
    return [name for name in SACRED if any(under(rel, name) for rel in skipped)]


def locked_files(project, plan):
    """Existing files of the project that the ZIP wants to replace but cannot be opened for writing right now."""
    found = []
    for _member, rel in plan['write']:
        target = Path(project).joinpath(*rel.split('/'))
        if target.is_file():
            try:
                with open(target, 'r+b'):
                    pass
            except OSError:
                found.append(rel)
    return found


def zip_folder(project):
    """The project's zip folder: made ZIPs sit loose in it, drop snapshots in zip\\undo\\. Sacred: a drop never writes here."""
    return Path(project) / 'zip'


def snapshot_dir(project):
    return zip_folder(project) / 'undo'


SNAPSHOT_NAME = re.compile(r'^undo_(\d{4,})\.zip$')


def next_snapshot_name(project):
    folder = snapshot_dir(project)
    numbers = [int(m.group(1)) for m in (SNAPSHOT_NAME.match(p.name) for p in folder.glob('*.zip')) if m] if folder.is_dir() else []
    return f'undo_{max(numbers, default=0) + 1:04d}.zip'


def write_snapshot(project, plan, zip_path, before):
    """Save every file the drop is about to replace into zip\\undo\\undo_NNNN.zip, with manifest.json (what was replaced,
    what is new, the versions, when). Written before the first project file is touched. Returns the snapshot file name."""
    project = Path(project)
    replaced, created = [], []
    name = next_snapshot_name(project)
    snapshot_dir(project).mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(snapshot_dir(project) / name, 'w', zipfile.ZIP_DEFLATED) as zf:
        for _member, rel in plan['write']:
            target = project.joinpath(*rel.split('/'))
            if target.is_file():
                zf.write(target, 'files/' + rel)
                replaced.append(rel)
            else:
                created.append(rel)
        zf.writestr('manifest.json', json.dumps({
            'zip': Path(zip_path).name, 'version_before': before, 'version_after': plan['version'],
            'saved': now().isoformat(timespec='seconds'), 'replaced': replaced, 'created': created}, indent=2) + '\n')
    prune_snapshots(project)
    return name


SNAPSHOT_KEEP = 5                                               # Z 2.20.5 (Luis): the undo folder keeps the newest snapshots, nothing more (Z 2.20.24, Luis: five, the same as the zip folder)


def prune_snapshots(project, keep=SNAPSHOT_KEEP):
    """The undo folder keeps only the newest `keep` snapshots (the oldest are deleted, so Revert can reach back ten steps). Returns the names removed."""
    folder = snapshot_dir(project)
    found = sorted((p for p in folder.glob('*.zip') if SNAPSHOT_NAME.match(p.name)), key=lambda p: p.name, reverse=True) if folder.is_dir() else []
    gone = found[keep:]
    for old in gone:
        old.unlink()
    return [old.name for old in gone]


ZIP_KEEP = 3                                                   # Z 2.20.25.32 (Luis, TOP PRIORITY: the last good copies): the zip folder keeps the newest THREE ZIPs (every pull lands a copy of its ZIP there; the oldest goes only when a fourth is pulled); the revert history keeps the newest five snapshots (Z 2.20.24, an approved exception: Zygote deletes these by itself)


def prune_zips(project, keep=ZIP_KEEP):
    """The ZIPs that sit loose in the zip folder (not its undo, edits or deploy_old folders) are kept newest five; the older ones are deleted. The age is the time the file was written (a ZIP carries no
    other date that is the same for every kind of ZIP). Returns the names removed."""
    folder = zip_folder(project)
    found = sorted((p for p in folder.glob('*.zip') if p.is_file()), key=lambda p: (p.stat().st_mtime, p.name), reverse=True) if folder.is_dir() else []
    gone = found[keep:]
    for old in gone:
        old.unlink()
    return [old.name for old in gone]


REVERT_LABEL = 'git revert of '


def write_file_snapshot(project, rel):
    """Z 2.20.5 (Luis): ONE file saved into the undo folder before a Git revert, in the same shape as a drop snapshot, so Revert and Undo revert restore it with the one restore path. Returns the name."""
    project = Path(project)
    target = project.joinpath(*rel.split('/'))
    if not target.is_file():
        raise ZygoteError(f'{rel} is not a file in the project: nothing to save before the revert.')
    name = next_snapshot_name(project)
    snapshot_dir(project).mkdir(parents=True, exist_ok=True)
    version = read_version(project)
    with zipfile.ZipFile(snapshot_dir(project) / name, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.write(target, 'files/' + rel)
        zf.writestr('manifest.json', json.dumps({'zip': REVERT_LABEL + rel, 'version_before': version, 'version_after': version,
                                                 'saved': now().isoformat(timespec='seconds'), 'replaced': [rel], 'created': []}, indent=2) + '\n')
    prune_snapshots(project)
    return name


def newest_revert_snapshot(project):
    """The name of the newest snapshot a Git revert made (the one Undo revert restores), or ''."""
    for manifest in list_snapshots(project):
        if manifest['zip'].startswith(REVERT_LABEL):
            return manifest['name']
    return ''


def read_snapshot(path):
    with zipfile.ZipFile(path) as zf:
        manifest = json.loads(zf.read('manifest.json').decode('utf-8'))
    manifest['name'] = Path(path).name
    return manifest


def list_snapshots(project):
    """The drop snapshots in the zip folder, newest first. A snapshot that cannot be read raises: nothing is skipped quietly."""
    folder = snapshot_dir(project)
    if not folder.is_dir():
        return []
    found = sorted((p for p in folder.glob('*.zip') if SNAPSHOT_NAME.match(p.name)), key=lambda p: p.name, reverse=True)
    return [read_snapshot(p) for p in found]


class HeldFiles(ZygoteError):
    """A ZIP carries files the person locked, and Zygote cannot tell by itself that the copy is a stale one. `files` = [{'rel', 'tracked'}]: tracked False = no fingerprint of the last received copy."""

    def __init__(self, text, files, kept=()):
        super().__init__(text)
        self.files = files
        self.kept = list(kept)                        # locked files the ZIP also carries, as the old copy: not replaced, listed so the person sees them


# ---- Locks: files and folders the person works on can be locked so a dropped ZIP does not replace them. The lock list and the fingerprints of what the drops delivered are
# kept in THIS computer's record (.zygote\user\zygote.json: `holds`, `received`), never in a ZIP.
HOLDS_KEY, RECEIVED_KEY = 'holds', 'received'


def held_list(project):
    return list(load_state(project).get(HOLDS_KEY, []))


def held_covering(held, rel):
    """The locked entry (a file, or a folder above it) that covers this project-relative path, else ''."""
    for entry in held:
        if rel == entry or rel.startswith(entry + '/'):
            return entry
    return ''


def can_hold(project, path):
    """Only what the person works on can be locked (green files and folders); never the project, app_tree itself, or anything of Zygote's own structure (yellow ones included)."""
    return bool(project_relative(project, path)) and is_working(project, path) and not is_yellow(project, path) and not is_app_tree(project, path)


def hold(project, path):
    """Lock a file or folder. Returns its project-relative path."""
    if not can_hold(project, path):
        raise ZygoteError(f'{Path(path).name} cannot be locked: only the files and folders you work on can (not Zygote\'s own, nor the project or app_tree themselves).')
    rel = project_relative(project, path)
    state = load_state(project)
    held = list(state.get(HOLDS_KEY, []))
    if rel not in held:
        held.append(rel)
    state[HOLDS_KEY] = sorted(held)
    save_state(project, state)
    return rel


def release(project, path):
    """Unlock what was locked itself. An item that is only inside a locked folder is unlocked by unlocking that folder (the error says which)."""
    rel = project_relative(project, path)
    state = load_state(project)
    held = list(state.get(HOLDS_KEY, []))
    if rel not in held:
        above = held_covering(held, rel)
        raise ZygoteError(f'{Path(path).name} is locked by the folder {above}: unlock that folder.' if above else f'{Path(path).name} is not locked.')
    held.remove(rel)
    state[HOLDS_KEY] = held
    save_state(project, state)
    return rel


def zip_fingerprints(zip_path, plan):
    """{relative path: 'crc-size'} of the files of a ZIP, read from its directory (no file is read). It only has to tell two copies of one file apart."""
    members = dict(plan['write'])
    with zipfile.ZipFile(zip_path) as zf:
        return {members[info.filename]: f'{info.CRC:08x}-{info.file_size}' for info in zf.infolist() if info.filename in members}


def forget_received(project, rels):
    state = load_state(project)
    got = dict(state.get(RECEIVED_KEY, {}))
    for rel in rels:
        got.pop(rel, None)
    state[RECEIVED_KEY] = got
    save_state(project, state)


def judge_holds(project, plan, zip_path):
    """What the drop may do with the files the person locked. Returns (kept, asked, writable):
    kept = locked files the ZIP carries as the stale copy it delivered before (not copied, nothing asked); asked = [{'rel', 'tracked'}] a locked file whose copy differs
    from the last one received, or with no fingerprint yet; writable = the plan's write list without the kept and the asked ones. A file that is not there yet,
    or whose bytes already match, is not touched by the lock."""
    state = load_state(project)
    held, got = state.get(HOLDS_KEY, []), state.get(RECEIVED_KEY, {})
    if not held:
        return [], [], list(plan['write'])
    fingerprints = zip_fingerprints(zip_path, plan)
    kept, asked, writable = [], [], []
    with zipfile.ZipFile(zip_path) as zf:
        for member, rel in plan['write']:
            target = Path(project).joinpath(*rel.split('/'))
            if not held_covering(held, rel) or not target.is_file():
                writable.append((member, rel))
            elif zf.read(member) == target.read_bytes():
                continue                                            # the same bytes: nothing to protect, nothing to write
            elif got.get(rel) == fingerprints[rel]:
                kept.append(rel)
            else:
                asked.append({'rel': rel, 'tracked': rel in got})
    return kept, asked, writable


CORE_REL = '.zygote/core'


HELPER_TAG_PATTERN = re.compile(r'_[A-Za-z][A-Za-z0-9]*(?=\.\d)')          # Z 2.19.126.6: a helper's own tag inside a version (Z_2.19.126.5_Dude.2): the compare reads the numbers, never the tag


def helper_tag(project, helper):
    """The tag a helper's versions carry (Z_<Main's version>_<tag>.<n>): its short name with only letters and digits. A helper whose name has none raises: nothing is guessed."""
    tag = re.sub(r'[^A-Za-z0-9]', '', helper_short_name((helper_record(project, helper) or {}).get('name', '')))
    if not tag or not tag[0].isalpha():
        raise ZygoteError('This helper has no name made of letters, so its versions cannot be tagged. Give it a name in the settings.')
    return tag


def helper_tags(project):
    """Z 2.19.126.28: the tags of every saved helper (letters and digits only, from the data: never a list in code). A helper without a usable name has none and is left out; the page then reads its card by the numbers alone."""
    found = []
    for one in helpers(project):
        try:
            found.append(helper_tag(project, one['id']))
        except ZygoteError:
            continue
    return sorted(set(found))


def version_key(text):
    """The numbers of a version text as a tuple (Z_2.19.33 -> (2, 19, 33)), or None when it has none."""
    numbers = re.findall(r'\d+', HELPER_TAG_PATTERN.sub('', text or ''))
    return tuple(int(number) for number in numbers) if numbers else None


SENT_CODE_KEY = 'sent_code'                                 # Z 2.19.117: the code of the ZIP last sent to a chat (this computer's record, never the project's)


def new_send_code():
    """A random code for one send: letters the chat's own hex prefix never uses (G to Z, the data says which and how many), so it cannot be mistaken for that prefix."""
    import secrets
    texts = chatbot_texts()
    return ''.join(secrets.choice(texts['send_code_letters']) for _ in range(int(texts['send_code_length'])))


def coded_name(name, code):
    """The name a ZIP is sent under: the code between underscore and the dot (Z_test_0.0.1.zip -> Z_test_0.0.1_QKMV.zip). Pages turn the underscore into a space, so the code stands alone as a word."""
    path = Path(name)
    return f'{path.stem}_{code}{path.suffix}'


def strip_code(name, code):
    """The name without the code Zygote put in (only that one, only as a whole word): a hex prefix the chatbot added is left alone. A name without the code is returned as it is."""
    if not code:
        return name
    return re.sub(r'[_\s\-]?(?<![A-Za-z])' + re.escape(code) + r'(?![A-Za-z])', '', name, count=1, flags=re.IGNORECASE)


def sent_code(project, helper=None):
    """The code of the last ZIP sent to this chat, or '' (none sent, or already consumed by the ZIP that came back)."""
    if helper:
        return (helper_record(project, helper) or {}).get(SENT_CODE_KEY, '') or ''
    return load_state(project).get(SENT_CODE_KEY, '') or ''


def set_sent_code(project, code, helper=None):
    if helper:
        update_helper(project, helper, **{SENT_CODE_KEY: code})
        return
    state = load_state(project)
    state[SENT_CODE_KEY] = code
    save_state(project, state)


def card_name_of(text):
    """The name in front of the numbers of a version text (VFlow_2.0.243 -> VFlow, Z_2.19.33 -> Z, 2.0.1 -> ''): what a chat card must carry beside the numbers."""
    found = re.match(r'^(.*?)[\s_\-]*\d+(?:\.\d+)+\s*$', text or '')
    return found.group(1) if found else ''


def guard_core(project, plan, zip_path):
    """A dropped ZIP never rolls the project's core back. Both versions come from the VERSION.txt inside each core (.zygote\\core). A ZIP core that is the same or newer goes in as
    before; one that is older, or whose version is missing or unreadable, is NOT written: the project keeps its own core. Returns (plan without those core files, note) where note is
    None (nothing to say) or {'zip': text or None, 'project': text, 'reason': 'older' | 'unreadable'}."""
    members = [(member, rel) for member, rel in plan['write'] if under(rel, CORE_REL)]
    mine = core_version(project)
    if not members or mine is None:
        return plan, None                                                    # no core in the ZIP, or the project has none yet: nothing to guard
    theirs = None
    for member, rel in members:
        if rel == CORE_REL + '/VERSION.txt':
            with zipfile.ZipFile(zip_path) as zf:
                theirs = zf.read(member).decode('utf-8', 'replace').strip()
    ours, other = version_key(mine), version_key(theirs)
    if other is not None and ours is not None and other >= ours:
        return plan, None
    reason = 'older' if other is not None and ours is not None else 'unreadable'
    kept = [(member, rel) for member, rel in plan['write'] if not under(rel, CORE_REL)]
    return dict(plan, write=kept, skipped=plan['skipped'] + [rel for _member, rel in members]), {'zip': theirs, 'project': mine, 'reason': reason}


def core_guard_sentence(note):
    """The one sentence the toast, the Log and the history all say when a drop's core was not taken. Z 2.19.80: nothing failed, so it says the project is fine and what to press."""
    if note['reason'] == 'older':
        return (f'This ZIP carries an old core ({note["zip"]}). Your project\'s core ({note["project"]}) was kept. Your project is fine. '
                'Send ZIP to update the chat\'s core.')
    return (f'This ZIP carries a core whose version could not be read ({note["zip"] or "no VERSION.txt"}). Your project\'s core ({note["project"]}) was kept. Your project is fine. '
            'Send ZIP to update the chat\'s core.')


def stamp_in_name(stem, version):
    """Z 2.20.25.39 (Luis): the stamp (the send code: letters the data names, as many as it says) that stands after the version in a pulled ZIP's name (Z_2.20.25.38_NQWG -> NQWG), or ''. Only the shape of the data decides: no letters are written here."""
    texts = chatbot_texts()
    shape = re.compile(r'[\s_\-]+([' + re.escape(texts['send_code_letters']) + r']{' + str(int(texts['send_code_length'])) + r'})$', re.IGNORECASE)
    base = re.sub(r'[^A-Za-z0-9._ -]', '_', version or '')
    if not base or not str(stem).startswith(base):
        return ''
    found = shape.fullmatch(str(stem)[len(base):]) if str(stem)[len(base):] else None
    return found.group(1) if found else ''


def kept_zip_name(project, fallback_stem, stamp=''):
    """The file name a pulled ZIP's kept copy has: the version the project reads now, then the stamp the pulled ZIP carried in its name (Z_2.20.25.38_NQWG.zip), or the ZIP's own name when the project has no version."""
    version = read_version(project)
    base = re.sub(r'[^A-Za-z0-9._ -]', '_', version) if version else fallback_stem
    return f'{base}_{stamp}.zip' if stamp and version else f'{base}.zip'


def kept_copy_note(project):
    """Z 2.20.25.38 (Luis): a start line when the zip folder holds no copy of the version this project runs (the version came in by hand, or by a core older than 32 that kept no copies): the way back for it does not exist,
    and the Log says so instead of staying quiet. A copy counts under any stamp. '' when the copy is there or the project has no version."""
    version = read_version(project)
    if not version:
        return ''
    if kept_copies_of(project, version):
        return ''
    name = kept_zip_name(project, '')
    return f'The zip folder holds no copy of {name[:-4]}: it was put in by hand or by an older core that kept no copies. A ZIP pulled from now on is kept; a hand-made copy of this version has to be placed in the zip folder by hand.'


def kept_copies_of(project, version):
    """The loose ZIPs of the zip folder that carry `version` INSIDE (their own VERSION.txt, never the file name): [(path, None)] for each; a ZIP that cannot be read is skipped here (said by kept_zip_problems)."""
    folder = zip_folder(project)
    found = []
    for path in sorted(folder.glob('*.zip')) if folder.is_dir() else []:
        try:
            if inspect_zip(path)['version'] == version:
                found.append(path)
        except ZygoteError:
            continue
    return found


def same_bytes(first, second):
    """True when two files hold the very same bytes (compared to the end, never by size or date)."""
    import filecmp
    return filecmp.cmp(first, second, shallow=False)


def keep_pulled_zip(project, zip_path):
    """Z 2.20.25.32 (Luis, TOP PRIORITY: a build that locks Zygote must leave a way back): every pull lands a copy of its ZIP in the zip folder (next to undo), named as the version it brought plus the stamp the pulled ZIP
    carried (Z_2.20.25.31_NQWG.zip: Z 2.20.25.39, Luis), and the folder keeps the newest ZIP_KEEP (three). The oldest is deleted only HERE, when a new one lands: pressing Build ZIP deletes nothing.
    Z 2.20.25.39 (Luis): a ZIP of the SAME version already in the folder (the version INSIDE it, whatever its name) is compared byte for byte: the same bytes keep ONE copy (the stamped name wins, nothing is said but the Log line);
    different bytes (a sign of damage) keep BOTH, under two names, and say so. A failed copy is said, never silent, and never undoes the pull.
    Returns (name kept or '', names deleted, error text or '', notes: sentences to say loudly)."""
    notes = []
    try:
        version = read_version(project)
        folder = zip_folder(project)
        folder.mkdir(parents=True, exist_ok=True)
        stamp = stamp_in_name(Path(zip_path).stem, version)
        target = folder / kept_zip_name(project, Path(zip_path).stem, stamp)
        for other in kept_copies_of(project, version) if version else []:
            if other.resolve() == Path(zip_path).resolve():
                continue
            here = other.resolve() == target.resolve()
            if same_bytes(other, zip_path):
                if here:
                    notes.append(f'{other.name} already held the very same bytes as the pulled ZIP: one copy is kept.')
                elif stamp and not stamp_in_name(other.stem, version):
                    other.unlink()                                  # the same bytes under an unstamped name: the stamped copy replaces it
                    notes.append(f'{other.name} held the very same bytes as the pulled ZIP: one copy is kept, as {target.name}.')
                else:
                    notes.append(f'{other.name} held the very same bytes as the pulled ZIP: one copy is kept ({other.name}).')
                    return other.name, prune_zips(project), '', notes
            elif not here:
                notes.append(f'WARNING: {other.name} and the pulled ZIP are both version {version} but their contents DIFFER (the same version does not mean the same file; a difference can mean damage). Both are kept; delete the one you do not trust.')
        if target.exists() and Path(zip_path).resolve() != target.resolve() and not same_bytes(target, zip_path):
            number = 2
            while (folder / f'{target.stem}_{number}.zip').exists():
                number += 1
            kept = folder / f'{target.stem}_{number}.zip'
            notes.append(f'WARNING: {target.name} is already in the zip folder and its contents DIFFER from the pulled ZIP (same version {version}; a difference can mean damage). The pulled ZIP is kept as {kept.name}; both stay.')
            target = kept
        if Path(zip_path).resolve() != target.resolve():
            shutil.copyfile(zip_path, target)
        else:
            os.utime(target, None)                             # the pulled file already is the kept copy: it is the newest
        return target.name, prune_zips(project), '', notes
    except OSError as error:
        return '', [], f'The pulled ZIP could not be kept in the zip folder: {error}', notes


def install_zip(zip_path, project, allow=None):
    """Unpack a build ZIP over the project, replacing files in place. Sacred folders are never touched.

    Before the first file is written, every file about to be replaced is saved in a new snapshot in zip\\undo\\ (every drop
    keeps its own; none is deleted). revert_project() reads them back.

    Locked files are not replaced. `allow` = the locked files the person ticked to be replaced this once (None = nobody was asked yet: a locked file the ZIP
    really changes, or one with no fingerprint, raises HeldFiles so the caller can ask)."""
    project = Path(project)
    if not project.is_dir():
        raise ZygoteError(f'Project folder not found: {project}')
    plan = inspect_zip(zip_path)                       # everything is checked before anything is touched
    judged = check_drop(project, plan)
    if judged['verdict'] == 'refuse':
        raise ZygoteError(judged['text'])                # the guard sits here too, so no caller can unpack another project's build
    plan, core_note = guard_core(project, plan, zip_path)          # the core only moves forward: an older one in the ZIP is not written
    kept, asked, writable = judge_holds(project, plan, zip_path)
    if asked and allow is None:
        raise HeldFiles('These locked files are in the ZIP with a copy that is not the stale one (or Zygote has no fingerprint of the last copy):\n  ' +
                        '\n  '.join(one['rel'] for one in asked), asked, kept)
    allowed = set(allow or ())
    overridden = [one['rel'] for one in asked if one['rel'] in allowed]
    kept = kept + [one['rel'] for one in asked if one['rel'] not in allowed]
    fingerprints = zip_fingerprints(zip_path, plan)
    everything = plan['write']
    settings_member = next((m for m, r in everything if r == SETTINGS_REL), None)             # Z 2.19.126.89: the settings file is MERGED, never written over
    plan = dict(plan, write=[(m, r) for m, r in writable + [(m, r) for m, r in everything if r in overridden] if r != SETTINGS_REL])
    locked = locked_files(project, plan)
    if locked:
        raise LockedFiles('These files are in use (or read-only) and cannot be replaced:\n  ' + '\n  '.join(locked) +
                          '\nClose whatever is using them (if it is Zygote itself, close Zygote and start it again), then drop the ZIP again.'
                          '\nNothing was changed.', locked)
    before = read_version(project)
    snapshot = write_snapshot(project, plan, zip_path, before)
    changed = []                                       # the files whose CONTENT really differs from what was there (a same-version ZIP rewrites the same bytes: no restart)
    try:
        with zipfile.ZipFile(zip_path) as zf:
            for member, rel in plan['write']:
                target = project.joinpath(*rel.split('/'))
                target.parent.mkdir(parents=True, exist_ok=True)
                data = zf.read(member)
                if not target.is_file() or target.read_bytes() != data:
                    changed.append(rel)
                with open(target, 'wb') as dst:
                    dst.write(data)
    except OSError as error:                           # the pre-check missed one: put everything back, then say so
        revert_project(project, snapshot)
        raise ZygoteError(f'Windows refused to write {error.filename or "a file"} ({error.strerror or error}). '
                          'Everything was put back as it was. Close whatever uses that file, then drop the ZIP again.') from error
    pulled_settings = {'filled': [], 'conflicts': []}
    if settings_member is not None:
        with zipfile.ZipFile(zip_path) as zf:
            try:
                incoming = json.loads(zf.read(settings_member).decode('utf-8'))
            except ValueError as error:
                raise ZygoteError(f'{SETTINGS_REL} in the ZIP is not readable ({error}). The settings were not touched.') from error
        if isinstance(incoming, dict):
            pulled_settings = merge_pulled_settings(project, incoming)
    state = load_state(project)                          # what this drop delivered, for the next one (all files: a file locked later already has its fingerprint)
    state[RECEIVED_KEY] = dict(state.get(RECEIVED_KEY, {}), **fingerprints)
    save_state(project, state)
    own_code = own_code_changed(project, changed)
    copy_kept, copy_pruned, copy_error, copy_notes = keep_pulled_zip(project, zip_path)
    return {'copy_kept': copy_kept, 'copy_pruned': copy_pruned, 'copy_error': copy_error, 'copy_notes': copy_notes, 'settings': pulled_settings, 'before': before, 'after': read_version(project), 'written': len(plan['write']), 'skipped': plan['skipped'],
            'restart_needed': own_code, 'snapshot': snapshot, 'files': [rel for _member, rel in plan['write']], 'kept': kept, 'overridden': overridden,
            'core_kept': core_note, 'odd': plan.get('odd', [])}


SETTINGS_REL = '.zygote/config/project.json'
SETTINGS_SEEN = 'settings_seen'                                  # this computer's record of the settings the last pulled ZIP held (not travelling)


def settings_leaves(data, path=()):
    """{path tuple: value} of every leaf of a settings dict (lists and scalars are leaves)."""
    found = {}
    for key, value in data.items():
        if isinstance(value, dict) and value:
            found.update(settings_leaves(value, path + (key,)))
        else:
            found[path + (key,)] = value
    return found


def settings_put(data, path, value):
    node = data
    for key in path[:-1]:
        node = node.setdefault(key, {})
        if not isinstance(node, dict):
            raise ZygoteError(f'The project settings hold a value where a group of settings is expected: {"/".join(path)}.')
    node[path[-1]] = value


def settings_panel(path):
    """The panel a setting is shown in, from app/data/pull_settings.json (data, not code); an unknown group says Project settings."""
    try:
        panels = json.loads((Path(__file__).resolve().parents[1] / 'data' / 'pull_settings.json').read_text(encoding='utf-8'))['panels']
    except (OSError, ValueError, KeyError) as error:
        raise ZygoteError(f'app/data/pull_settings.json is missing or wrong ({error}). It names the panel of each project setting.') from error
    top = path[0]
    if top == 'run' and len(path) > 1:
        return panels['run'].format(mode=path[1].capitalize())
    return panels.get(top, 'Project settings')


def merge_pulled_settings(project, incoming):
    """Z 2.19.126.89 (Luis): a pulled ZIP never overwrites Project settings. For every setting the project keeps (PROJECT_KEYS), leaf by leaf:
    the ZIP's value is empty or the same -> nothing; THIS project's value is empty -> filled in at once (a toast says so); this project has a value and the ZIP's differs ->
    NOT changed: it is a conflict the person is asked about (Agree / Disagree), unless the ZIP's value is the one the last pull already held (the chatbot did not change it).
    Returns {'filled': [(path, value)], 'conflicts': [(path, mine, theirs)]}."""
    state = load_state(project)
    seen = settings_leaves(state.get(SETTINGS_SEEN, {}))
    mine = settings_leaves({key: state[key] for key in PROJECT_KEYS if key in state})
    filled, conflicts = [], []
    for path, theirs in settings_leaves({key: incoming[key] for key in PROJECT_KEYS if key in incoming}).items():
        if theirs in ('', None, [], {}) or mine.get(path) == theirs:
            continue
        if mine.get(path) in ('', None, [], {}):
            settings_put(state, path, theirs)
            filled.append((path, theirs))
        elif seen.get(path) != theirs:
            conflicts.append((path, mine[path], theirs))
    state[SETTINGS_SEEN] = {key: incoming[key] for key in PROJECT_KEYS if key in incoming}
    save_state(project, state)
    return {'filled': filled, 'conflicts': conflicts}


def apply_settings_conflicts(project, conflicts):
    """The person agreed: the ZIP's values replace this project's for the conflicts listed."""
    state = load_state(project)
    for path, _mine, theirs in conflicts:
        settings_put(state, path, theirs)
    save_state(project, state)


def settings_line(path, value):
    return f'{"/".join(path)} = {value!r}  ({settings_panel(path)})'


def remove_empty_parents(project, target):
    """After a file the drop made was removed: the folders above it that are now empty go too (only empty ones, never the project folder).
    A folder with anything in it, even one file, stays."""
    folder = Path(target).parent
    root = Path(project)
    while folder != root and root in folder.parents and folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()
        folder = folder.parent


def snapshots_to_undo(project, snapshot_name):
    """The snapshots a revert to `snapshot_name` would undo, newest first: the chosen one and every newer one. Fails loud when the name is wrong or not there."""
    chosen = SNAPSHOT_NAME.match(snapshot_name)
    if not chosen:
        raise ZygoteError(f'Not a snapshot name: {snapshot_name}')
    wanted = [m for m in list_snapshots(project) if int(SNAPSHOT_NAME.match(m['name']).group(1)) >= int(chosen.group(1))]
    if not wanted or wanted[-1]['name'] != snapshot_name:
        raise ZygoteError(f'Snapshot {snapshot_name} was not found in {snapshot_dir(project)}. Nothing was changed.')
    return wanted


def revert_plan(project, snapshot_name):
    """What a revert would do, for the question asked before it: how many drops are undone, which ZIPs, and the versions (after the newest, before the chosen)."""
    wanted = snapshots_to_undo(Path(project), snapshot_name)
    return {'drops': len(wanted), 'zips': [m['zip'] for m in wanted], 'version_before': wanted[-1]['version_before'], 'version_after': wanted[0]['version_after']}


def revert_project(project, snapshot_name):
    """Put the project back as it was before the chosen drop. That undoes the chosen drop and every drop after it
    (newest first); their snapshots are used up. Older snapshots stay. Everything is checked before the first file changes."""
    project = Path(project)
    wanted = snapshots_to_undo(project, snapshot_name)
    for manifest in wanted:                            # newest first; check that every file is really in its snapshot
        with zipfile.ZipFile(snapshot_dir(project) / manifest['name']) as zf:
            have = set(zf.namelist())
        for rel in manifest['replaced']:
            if 'files/' + rel not in have:
                raise ZygoteError(f'Snapshot {manifest["name"]} is missing {rel}; nothing was changed.')
    restored, removed, touched = 0, 0, []
    for manifest in wanted:
        with zipfile.ZipFile(snapshot_dir(project) / manifest['name']) as zf:
            for rel in manifest['replaced']:
                target = project.joinpath(*rel.split('/'))
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read('files/' + rel))
                restored += 1
        for rel in manifest['created']:
            target = project.joinpath(*rel.split('/'))
            if target.is_file():
                target.unlink()
                removed += 1
            remove_empty_parents(project, target)
        touched += manifest['replaced'] + manifest['created']
    forget_received(project, touched)                  # what those drops delivered is no longer what the project holds: a locked copy is asked about again
    for manifest in wanted:
        (snapshot_dir(project) / manifest['name']).unlink()
    if snapshot_dir(project).is_dir() and not any(snapshot_dir(project).iterdir()):
        snapshot_dir(project).rmdir()                  # the undo folder the drops made, empty now (the zip folder itself stays)
    return {'zips': [m['zip'] for m in wanted], 'drops': len(wanted), 'restored': restored, 'removed': removed,
            'version_before': wanted[-1]['version_before'], 'version_after': wanted[0]['version_after'],
            'restart_needed': own_code_changed(project, touched)}


def made_zip_path(project, include_private=False, include_user=None, include_credentials=None, now=None):
    """Where Make ZIP writes: zip\\<VERSION>.zip, named exactly as VERSION.txt (plus _WITH_PRIVATE when .zygote\\user or .zygote\\credentials goes in).
    Z 2.20.25.28 (Luis, DOCTRINE: a ZIP is named exactly as VERSION.txt): EVERY project, Zygote's own too, writes <VERSION>.zip, no project name and no date added (a ZIP named <project>_<date>_<VERSION> came back from the chat
    as a doubled, dated name no Pull light could read). The version itself says whose it is (R_0.0.1). `now` is kept so callers need no change; it is not used."""
    include_user, include_credentials = private_choice(include_private, include_user, include_credentials)
    version = read_version(project)
    if not version:
        raise ZygoteError('This project has no version (VERSION.txt is missing or empty), so the ZIP cannot be named.')
    return zip_folder(project) / (f'{version}_WITH_PRIVATE.zip' if include_user or include_credentials else f'{version}.zip')


# ---- Z 2.19.46: the chatbot (Chatbot settings in Project settings; the Chatbot window) ----------------------------------------------------------------
DOWNLOADS_NAME = 'downloads'


def downloads_folder(project):
    """The project's visible downloads folder, next to zip: the files the chatbot gave that are not Zygote ZIPs wait here for the person to hand over. Blue (Zygote's own), never in a ZIP."""
    return Path(project) / 'downloads'


# ---- Z 2.19.90: the handoff (a file your chatbot made for ANOTHER Zygote project) ----------------------------------------------------------------------
HANDOFF_PREFIX = 'HANDOFF'                       # the naming contract (DOCTRINE.md): a handoff file's name always starts with these capital letters, e.g. HANDOFF_Zygote_core_update.md
HANDOFF_KEY = 'handoff'                          # in the computer's own record: {'taken': the card name last pressed, 'file': the file waiting to be handed over}
HANDOFF_STATES = ('none', 'yellow', 'gray')


def folder_word(name):
    """A name as a folder name: the characters Windows does not allow become '_'."""
    return re.sub(r'[\\/:*?"<>|]', '_', str(name).strip()) or '_'


def handoffs_folder(project, helper=None):
    """Where the handoff files land: the chat's own folder (Z 2.19.115: downloads\\<company>\\<chat id>, see chat_folder). Downloads is blue, Zygote's own, and never in a ZIP, so a
    handoff never reaches Push ZIP."""
    return chat_folder(project, helper)


def is_handoff_name(name):
    """A file the chat gives is a handoff when its name starts with HANDOFF and it is not a ZIP (a ZIP is always a build for Get ZIP)."""
    return str(name).startswith(HANDOFF_PREFIX) and Path(str(name)).suffix.lower() not in ('', '.zip')


def handoff_record(project, helper=None):
    """The handoff record of the primary chat, or of the helper with this id (Z 2.19.92: each helper keeps its own)."""
    if helper:
        found = (helper_record(project, helper) or {}).get(HANDOFF_KEY)
    else:
        found = load_state(project).get(HANDOFF_KEY)
    return dict(found) if isinstance(found, dict) else {}


def set_handoff_record(project, taken, file, helper=None, dismissed=None):
    """Keep which card was taken, which file waits (None for none) and which card was dismissed (Z 2.19.94; kept when not given). Only the computer's record changes."""
    kept = handoff_record(project, helper)
    record = {'taken': taken, 'file': file, 'dismissed': kept.get('dismissed') if dismissed is None else dismissed}
    if helper:
        update_helper(project, helper, **{HANDOFF_KEY: record})
        return
    state = load_state(project)
    state[HANDOFF_KEY] = record
    save_state(project, state)


def dismiss_handoff_card(project, card_name, helper=None):
    """The person does not want the card the chat offers: that card never lights the button again (a NEWER card does)."""
    kept = handoff_record(project, helper)
    set_handoff_record(project, kept.get('taken'), kept.get('file'), helper, dismissed=card_name)


ENVELOPE_RE = re.compile(r'^\s*FROM\s+(.+?)\s+FOR\s+(.+?)\s*$')


def handoff_envelope(path):
    """The stamp on the first line inside a handoff file, 'FROM <chat> FOR <project>': (from, for), or None when the file has none (Z 2.19.94)."""
    try:
        with open(path, encoding='utf-8', errors='replace') as source:
            first = source.readline()
    except OSError:
        return None
    found = ENVELOPE_RE.match(first.lstrip('#*> \t'))
    return (found.group(1), found.group(2)) if found else None


TITLE_SCAN_LINES = 200            # Z 2.19.126.40: how far into a handoff file the title is looked for (a handoff starts with its heading; a file with none in the first 200 lines has no title)


def handoff_title(path):
    """Z 2.19.126.40 (pins 1624, 1625): the TITLE of a handoff is its first heading line: the first line that starts with # (the envelope line is not it, the file name is not it). The text without the #
    marks, or None when the file has no heading or cannot be read. Read from the file every time."""
    try:
        with open(path, encoding='utf-8', errors='replace') as source:
            for number, line in enumerate(source):
                if number >= TITLE_SCAN_LINES:
                    return None
                text = line.strip()
                if text.startswith('#'):
                    return text.lstrip('#').strip() or None
    except OSError:
        return None
    return None


def handoff_tooltip(path):
    """Z 2.19.126.40 (pin 1625): the hover words of a handoff file: its name, its title (first heading line) and its envelope ('From <chat> for <project>'), so old handoffs can be looked at and thrown away.
    A line is left out when the file has none of it (no heading: no title line; no stamp: it says so)."""
    lines = [Path(path).name]
    title = handoff_title(path)
    if title:
        lines.append(f'Title: {title}')
    stamp = handoff_envelope(path)
    lines.append(f'From {stamp[0]} for {stamp[1]}' if stamp else 'No FROM ... FOR ... line in this file')
    return '\n'.join(lines)


def handoff_pending(project, helper=None):
    """The handoff file that waits to be dragged out of the workbench, or None (none was taken, it was given, cleared, or the file is gone)."""
    name = handoff_record(project, helper).get('file')
    path = handoffs_folder(project, helper) / name if name else None
    return path if path is not None and path.is_file() else None


def handoff_key(name):
    """One handoff in one shape: the chat card shows a title ("HANDOFF Zygote core update"), its side panel the file name ("HANDOFF_Zygote_core_update.md"); both give the same key."""
    text = str(name or '').strip()
    if Path(text).suffix.lower() in ('.md', '.txt', '.json', '.html', '.py', '.csv'):
        text = text[:-len(Path(text).suffix)]
    return ' '.join(re.sub(r'[_\-.\s]+', ' ', text).lower().split())


def handoff_state(project, card_name, helper=None):
    """What the Handoff button shows: 'yellow' = the chat has a handoff card that was not taken yet (a newer one overrides a waiting one), 'gray' = a taken handoff waits to be
    dragged out of the workbench, 'none' = nothing to do."""
    record = handoff_record(project, helper)
    if card_name and handoff_key(card_name) not in (handoff_key(record.get('taken')), handoff_key(record.get('dismissed'))):
        return 'yellow'
    return 'gray' if handoff_pending(project, helper) is not None else 'none'


MAIN_CHAT_ID = 'Main'                            # the main chat's fixed id in a downloads folder (a helper has its own id); Main is one chat among the company's chats
OLD_PROFILE = 'chatbot_profile'                  # Z 2.19.109 to 2.19.114: the one profile every chat shared; it is renamed to the company Main is on (Z 2.19.115)


def company_key(url):
    """One company, one folder word: 'grok', 'chatgpt', 'claude', 'gemini' (the chatbot's name in data\\chatbots.json by its site), or the site itself when it is not in that list. '' gives 'chatbot'."""
    from urllib.parse import urlparse
    name = chatbot_name(url) if urlparse(url).netloc else 'chatbot'
    return re.sub(r'[^a-z0-9]+', '_', name.lower()).strip('_') or 'chatbot'


UNSUPPORTED_FOLDER = 'unsupported'              # Z 2.19.126.49: under .zygote/user: the profiles of the one-way chatbots (Copilot, Mistral, DeepSeek...) sit apart from the four that take a ZIP


def company_supported(url):
    """True when the address is a site of a chatbot that takes a ZIP (data/chatbots.json 'zip'); a one-way chatbot or a site Zygote does not list is not."""
    from urllib.parse import urlparse
    site = urlparse(url or '').netloc
    return any(urlparse(one['url']).netloc == site and one.get('zip') for one in known_chatbots())


def profile_folder(project, url):
    """The company's own storage on this computer (its sign-in and cache), shared by every chat of that company, the main chat too (Z 2.19.115). Never in a ZIP (package_files). No downloads here.
    Z 2.19.126.49: a one-way chatbot's is in .zygote/user/unsupported/."""
    home = Path(project) / DOT / 'user'
    return (home if company_supported(url) else home / UNSUPPORTED_FOLDER) / f'{company_key(url)}_profile'


def is_profile_folder(relative):
    """True for .zygote/user/<anything>_profile (and .zygote/user/unsupported/<anything>_profile): a sign-in folder, never in a ZIP."""
    parts = Path(relative).as_posix().split('/')
    if len(parts) == 4 and parts[:3] == [DOT, 'user', UNSUPPORTED_FOLDER]:
        return parts[3].endswith('_profile')
    return len(parts) == 3 and parts[0] == DOT and parts[1] == 'user' and parts[2].endswith('_profile')


def adopt_old_profile(project, url):
    """The main chat opens: the one shared profile of the builds before 115 becomes the profile of the company Main is on (a plain rename: nothing is copied, so the sign-in stays).
    Returns True when it was renamed. A company folder that already exists is never touched."""
    old = Path(project) / DOT / 'user' / OLD_PROFILE
    new = profile_folder(project, url)
    if old.is_dir() and not new.exists():
        old.rename(new)
        return True
    return False


PROFILE_PART = 'profile'                        # Z 2.20.17: the part of a company's folder that holds the sign-in (cookies); the cache next to it is never copied
SHARE_KEY = 'share_logins'                      # Z 2.20.17: the computer's own record (never in the project that travels): the chat addresses whose login waits to be stored in Zygote


CLEAR_CACHE_KEY = 'clear_chatbot_cache_on_exit'


def chatbot_cache_folders(project):
    """Z 2.20.20 (Luis): every chatbot CACHE folder of a project: `cache` next to the `profile` of each .zygote/user/<company>_profile (and .zygote/user/unsupported/...) that holds files. The
    sign-in (Cookies, local storage: the `profile` folder) is never listed here."""
    home = Path(project) / DOT / 'user'
    found = []
    for base in (home, home / UNSUPPORTED_FOLDER):
        if base.is_dir():
            found += [one / 'cache' for one in sorted(base.glob('*_profile')) if (one / 'cache').is_dir() and any((one / 'cache').iterdir())]
    return found


def clear_chatbot_cache(project):
    """Delete the cache folders of chatbot_cache_folders (only the cache, never the sign-in). Returns the number of folders cleared. A file that is held open stops it LOUDLY with one sentence
    that names it; what was already cleared stays cleared (a cache refills by itself)."""
    cleared = 0
    for folder in chatbot_cache_folders(project):
        try:
            shutil.rmtree(folder)
        except OSError as error:
            raise ZygoteError(f'The chatbot cache could not be cleared: {error.filename or folder} ({error.strerror or error}). A window that is open holds it: close it and clear again.') from error
        cleared += 1
    return cleared


def stored_profile(url):
    """Zygote's own stored sign-in of this company (the installed Zygote's .zygote/user/<company>_profile/profile) when it holds files, else None. Z 2.20.17 (Luis): a project picks it up silently."""
    folder = profile_folder(ZYGOTE_ROOT, url) / PROFILE_PART
    return folder if folder.is_dir() and any(folder.iterdir()) else None


def copy_profile(source, destination):
    """Copy a whole sign-in folder, Cookies included, or nothing: it is copied into a staging folder beside the target and renamed into place, so a failure (a file a running
    window holds open) leaves NO partial copy and says so in ONE sentence. `destination` must not exist yet. Z 2.20.17 (Luis: a partial copy looks right and does not work)."""
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f'{destination.name}.new.', dir=destination.parent))
    try:
        shutil.copytree(source, staging, dirs_exist_ok=True)
        staging.rename(destination)
    except (shutil.Error, OSError) as error:
        shutil.rmtree(staging, ignore_errors=True)
        failures = error.args[0] if isinstance(error, shutil.Error) and error.args and isinstance(error.args[0], list) else []
        first = f'{failures[0][0]} ({failures[0][2]})' if failures else str(error)
        raise ZygoteError(f'The login could not be copied, nothing was copied: {first}. A window that is open holds that file: close the Zygote window that uses it and try again.') from error
    shutil.rmtree(staging, ignore_errors=True)


def carry_in_profile(project, url):
    """A chatbot is picked in a project that has no sign-in of that company yet: Zygote's stored sign-in is copied in whole (the cache never), so the chat opens signed in. A project that
    already has files there is never touched. Returns the sentence for the Log, or '' when nothing was copied. Z 2.20.17 (Luis: "this does it automatically")."""
    project = clean_path(project)
    if project == ZYGOTE_ROOT:
        return ''
    source = stored_profile(url)
    destination = profile_folder(project, url) / PROFILE_PART
    if source is None or (destination.is_dir() and any(destination.iterdir())):
        return ''
    if destination.is_dir():
        destination.rmdir()
    copy_profile(source, destination)
    return f'{chatbot_name(url)}: the login stored in Zygote was copied into this project (no cache).'


def carry_in_logins(project):
    """Z 2.20.25.15 (Luis: every project, on opening, finds its chatbot login ready): for each chatbot line of the project that has no sign-in yet, Zygote's stored login of that company is copied in
    (carry_in_profile: nothing that is there is ever touched; the cache never). Returns the lines for the Log; a copy that cannot be made is a line that says why, and the project opens anyway."""
    lines = []
    seen = set()
    for one in chatbots(project):
        key = company_key(one['url'])
        if key in seen:
            continue
        seen.add(key)
        try:
            said = carry_in_profile(project, one['url'])
        except ZygoteError as error:
            said = f'ERROR: {error}'
        if said:
            lines.append(said)
    return lines


def share_requests(project):
    """The chat addresses of this project whose login is to be stored in Zygote (this computer's record)."""
    found = load_state(project).get(SHARE_KEY, [])
    return [str(one) for one in found] if isinstance(found, list) else []


def request_share(project, url, on=True):
    """Remember (or forget) that the login of this chatbot is to be stored in Zygote the next time the project opens. One entry per company."""
    state = load_state(project)
    key = company_key(url)
    kept = [one for one in share_requests(project) if company_key(one) != key]
    state[SHARE_KEY] = kept + [clean_chatbot_url(url)] if on else kept
    save_state(project, state)


def share_login(project, url):
    """Copy this project's sign-in of the company into Zygote's own store, whole. Z 2.20.25.15 (Luis: one profile per chatbot per computer user account, the NEWEST sign-in wins): an asked share
    REPLACES what Zygote holds (the old copy is kept beside until the new one is in place, so a failed copy loses nothing). Returns 'stored', or 'none' (the project has no sign-in files yet, so there is
    nothing to store). A request exists only because the person signed in (see request_share): nothing is copied by itself."""
    source = profile_folder(project, url) / PROFILE_PART
    destination = profile_folder(ZYGOTE_ROOT, url) / PROFILE_PART
    if not (source.is_dir() and any(source.iterdir())):
        return 'none'
    if destination.is_dir() and not any(destination.iterdir()):
        destination.rmdir()
    if not destination.exists():
        copy_profile(source, destination)
        return 'stored'
    old = destination.with_name(destination.name + '.old')
    shutil.rmtree(old, ignore_errors=True)
    try:
        destination.rename(old)
    except OSError as error:                                           # Z 2.20.25.18 (Luis): Windows refused the rename (a chat page may hold the folder open): said in the Log, never an error box; the login stays asked
        raise ZygoteError(f'the stored login of {chatbot_name(url)} could not be replaced yet ({error}); it stays asked and is tried again when a project opens') from error
    try:
        copy_profile(source, destination)
    except ZygoteError:
        if not destination.exists():
            old.rename(destination)                                    # the copy failed: what was there stays
        raise
    shutil.rmtree(old, ignore_errors=True)
    return 'stored'


def share_pending_logins(project):
    """The project opens, before any chat page holds its files: every login that was asked to be stored in Zygote is stored now. Returns the lines for the Log. A login that cannot be
    copied stays asked (and says why); one with no sign-in yet stays asked, silently (it was never logged in to). Z 2.20.17 (Luis: the question is the tick, the copy needs nothing open)."""
    lines = []
    project = clean_path(project)
    if project == ZYGOTE_ROOT:
        return lines
    for url in share_requests(project):
        try:
            result = share_login(project, url)
        except ZygoteError as error:
            lines.append(f'ERROR: {chatbot_name(url)}: {error}')
            continue
        if result == 'stored':
            lines.append(f'{chatbot_name(url)}: the login was stored in Zygote; other projects open it signed in.')
        if result != 'none':
            request_share(project, url, on=False)
    return lines


def chat_address(project, helper=None):
    """The address of one chat: the main chat's ticked address, or the helper's chat (its own, else the site it was made on)."""
    if helper:
        record = helper_record(project, helper) or {}
        return record.get('url') or record.get('chatbot') or ''
    return chosen_chatbot(project)


def chat_folder(project, helper=None):
    """Z 2.19.115: everything one chat is given lives in ONE folder, downloads\\chatbot_<code> (Z 2.19.126.48: no company level): its branch ZIP and its handoffs. The id never changes (a rename moves nothing), the company
    is the chat's chatbot. Zygote's workbench shows it with the chat's name and color."""
    return downloads_folder(project) / (CHAT_PREFIX + (helper or MAIN_CHAT_ID))      # Z 2.19.126.48: downloads/chatbot_<code>, no company level (only the code is on disk)


RECORDS_REL = '.zygote/chatbots'                       # Z 2.19.126.42: what Zygote KEEPS about a chat (its LAST_SENT.zip), protected, never zipped, one folder per chat by its fixed id (a rename moves nothing)
CORE_ZIPS_REL = '.zygote/core_zips'               # Z 2.19.126.42: the CORE.zip Push CORE makes


def record_folder(project, helper=None):
    """Z 2.19.126.42: the ONE protected folder of a chat's kept copy: .zygote/zip/<chat id>. Never under downloads (that folder is disposable: anything there may be deleted at any time and is recreated
    when a chatbot downloads something). The same for Main and every helper."""
    return Path(project) / '.zygote' / 'chatbots' / (CHAT_PREFIX + (helper or MAIN_CHAT_ID))      # Z 2.19.126.47: .zygote/chatbots/chatbot_<code> (was .zygote/zip/<code>)


def fix_folder_case(folder):
    """Z 2.19.126.44: a folder made earlier under another capitalization (main, before Main) is renamed to the right one, so the name the person sees is the name Zygote keeps. Windows and Linux alike:
    the old name is found by a case-blind match among the parent's folders and renamed in two steps (a one-step rename of only the case is refused on Windows). Returns True when it renamed."""
    folder = Path(folder)
    if not folder.parent.is_dir():
        return False
    for one in folder.parent.iterdir():
        if one.name.lower() == folder.name.lower() and one.name != folder.name and one.is_dir():
            middle = one.with_name(one.name + '.renaming')
            os.replace(one, middle)
            os.replace(middle, folder)
            return True
    return False


def chat_label(project, chat_id):
    """What the workbench writes on a chat's folder (Z 2.19.115): the chat's CURRENT name ('Main' for the main chat), never its id. A folder of a chat Zygote has no record of keeps its id."""
    if chat_id == MAIN_CHAT_ID:
        return 'Main'
    record = helper_record(project, chat_id)
    return helper_short_name(record['name']) if record and record.get('name') else chat_id


def chat_color(project, chat_id):
    """The color of a chat's folder in the workbench: the helper's own color (read live from its record, so a new color shows at once), the main bar's grey for Main, None when unknown."""
    if chat_id == MAIN_CHAT_ID:
        return CHATBAR_GREY
    record = helper_record(project, chat_id) or {}
    at = record.get('color')
    return TAB_COLORS[at][0] if isinstance(at, int) and not isinstance(at, bool) and 0 <= at < len(TAB_COLORS) else None


BRANCH_ZIP = 'BRANCH.zip'                        # the one live copy of what a helper's chatbot gave (a new pull replaces it)


def branch_zip(project, helper):
    return chat_folder(project, helper) / BRANCH_ZIP


def last_sent(project, helper=None):
    """Z 2.19.126.34: the ONE kept copy of what a chat was last given (Main and every helper): see functional/last_sent.py."""
    from functional.last_sent import LastSent
    return LastSent(project, helper)


CORE_BLUE = '#1e88e5'                              # Z 2.19.126.35: the Push CORE button (white letters): not Dude's navy, not the protected-folder blue
CORE_ZIP_NAME = 'CORE.zip'                       # Z 2.19.126.35: the ZIP Push CORE gives a chat (one name, made again at every press; Z 2.19.126.42: in .zygote/core_zips)


def core_zip_path(project):
    return Path(project) / '.zygote' / 'core_zips' / CORE_ZIP_NAME


def make_core_zip(project, dest=None):
    """Z 2.19.126.35: the ZIP Push CORE gives a chat: the project's copy of Zygote's core (.zygote/core) and NOTHING else. The walk starts INSIDE the core folder, and every name is checked to be under it,
    so no project file can get in; nothing is written but the ZIP itself (made beside its name first, then put in place). Returns the names it carries. Raises (loud) when the project has no core copy."""
    project = Path(project)
    top = project / DOT / 'core'
    if not top.is_dir():
        raise ZygoteError(f'{project} has no core copy ({top}), so there is no core to push.')
    dest = Path(dest) if dest is not None else core_zip_path(project)
    dest.parent.mkdir(parents=True, exist_ok=True)
    beside = dest.with_name(dest.name + '.part')
    names = []
    try:
        with zipfile.ZipFile(beside, 'w', zipfile.ZIP_DEFLATED) as target:
            for folder, dirs, files in os.walk(top):
                dirs[:] = sorted(one for one in dirs if one != '__pycache__')
                for name in sorted(files):
                    path = Path(folder) / name
                    rel = path.relative_to(project).as_posix()
                    if not under(rel, CORE_REL):
                        raise ZygoteError(f'{rel} is not in the core folder: the core ZIP stops.')
                    target.write(path, rel)
                    names.append(rel)
        if not names:
            raise ZygoteError(f'The core copy {top} holds no file: there is no core to push.')
        replace_with_retry(beside, dest)
    except (OSError, ZygoteError):
        beside.unlink(missing_ok=True)
        raise
    return names


def core_only_due(behind):
    """Z 2.19.126.35: True when the chat is behind in its core ONLY: the project's core is newer than the one in the chat's LAST_SENT.zip, and no project file is new, changed or deleted. Then (and only
    then) the push is Push CORE."""
    return bool(behind.get('core')) and not anything_changed(behind) and not behind.get('cold') and not behind.get('base_missing') and not behind.get('card')


def keep_branch_zip(project, helper, path):
    """A helper's ZIP has arrived: it becomes that helper's ONE live branch copy in its chat folder (a copy: the arrived file goes on to the install). Returns (the version the branch held
    before, or None when it held none; the version it holds now, or None when the ZIP carries none). Nothing is thrown away quietly: the caller says when a copy was replaced."""
    target = branch_zip(project, helper)
    before = None
    if target.is_file():
        try:
            before = inspect_zip(target)['version']
        except ZygoteError:
            before = '?'
    target.parent.mkdir(parents=True, exist_ok=True)
    if Path(path).resolve() != target.resolve():
        shutil.copy2(path, target)
    try:
        now = inspect_zip(target)['version']
    except ZygoteError:
        now = None
    return before, now


def clean_chatbot_url(text):
    """One chat address as typed or dropped: spaces cut, http(s) only. '' stays ''. Raises with a plain sentence for anything else."""
    text = (text or '').strip()
    if not text:
        return ''
    if not re.match(r'^https?://\S+$', text, re.IGNORECASE):
        raise ZygoteError(f'"{text}" is not a web address: it must start with http:// or https:// and have no spaces.')
    return text


def chatbots(project):
    """The project's chat addresses: [{'url': ..., 'on': bool}], at most one 'on'. Empty until the person adds one in Project settings (there is no default)."""
    found = []
    for one in load_state(project).get('chatbots', []) or []:
        if isinstance(one, dict) and str(one.get('url', '')).strip():
            found.append({'url': str(one['url']).strip(), 'on': bool(one.get('on'))})
    found = one_per_site(found)
    first = next((index for index, one in enumerate(found) if one['on']), None)
    for index, one in enumerate(found):
        one['on'] = index == first
    return found


def chatbot_lines(project, helper=None):
    """The chat addresses a chat bar's drop list shows, first = the one this window is on. The primary: the project's chatbots (the ticked one first). A helper (Z 2.19.96):
    its OWN address first (its record), then the project's chatbots of other sites; the project's list is only read, never written."""
    from urllib.parse import urlparse
    lines = chatbots(project)
    if not helper:
        return lines
    record = helper_record(project, helper) or {}
    own = str(record.get('url') or record.get('chatbot') or '').strip()        # a new helper has no chat address yet: its chatbot is the site it was made on
    if not own:
        return lines
    site = urlparse(own).netloc
    return [{'url': own, 'on': True}] + [one for one in lines if urlparse(one['url']).netloc != site]


def is_office_lock(name):
    """Z 2.20.25.17 (Luis): True for the temporary lock file Word, Excel and PowerPoint make beside an open document (~$name.docx): the workbench does not show it."""
    return str(name).startswith('~$')


def is_sign_in_title(title):
    """Z 2.20.25.15 (Luis): True when a page title is a sign-in page's ("Sign in or create an account | Claude.ai"): it is the page's, never the name of a conversation. The words are the ones that say a page is signed out
    (data/page_words.json 'sign_in')."""
    from functional import page_parser
    return any(page_parser.has_word(str(title), word) for word in page_parser.sign_in_words())


def chat_title(project, url):
    """The name of the conversation saved at this chat address (the page's title, read when the chat was open), or '' when none is known (a sign-in page's title saved by an earlier build is none)."""
    title = str((load_state(project).get('chat_titles') or {}).get(str(url), ''))
    return '' if is_sign_in_title(title) else title


def set_chat_title(project, url, title):
    """Keep a conversation's name next to its address (Z 2.19.104): the page title without the chatbot's name after it ('... - Claude'). A title that is only the chatbot's name is no name."""
    name = chatbot_name(url)
    text = str(title).strip()
    if text.casefold().endswith(' - ' + name.casefold()):
        text = text[:-(len(name) + 3)].strip()
    if not text or text.casefold() in (name.casefold(), str(url).casefold()) or is_sign_in_title(text):
        return False                                                   # Z 2.20.25.15 (Luis): a sign-in page is not a conversation: its title never becomes the chat's name or earns a star
    state = load_state(project)
    titles = dict(state.get('chat_titles') or {})
    if titles.get(str(url)) == text:
        return False
    titles[str(url)] = text
    state['chat_titles'] = titles
    save_state(project, state)
    return True


def short_title(text, limit=40):
    text = str(text).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '\u2026'


def helper_menu_label(project, one):
    """A helper's line in the Helpers list (Z 2.19.104): its name, the chatbot it is on, then the short name of its conversation when one is known:
    'Chatbot helper 2: Claude: Zygote tests'. A fresh helper has just 'Chatbot helper 2: Claude'."""
    url = one.get('url') or one.get('chatbot') or ''
    label = f"{helper_short_name(one['name'])}: {chatbot_name(url)}"
    title = chat_title(project, url)
    return f'{label}: {short_title(title)}' if title else label


def one_per_site(lines):
    """One entry per chatbot site (Z 2.19.63). A site's chat address changes with every chat (claude.ai/login, /new, /chat/<id>), so the same chatbot used to pile up
    as several lines. The first line of a site stays (the ticked line wins over unticked ones of its site); the order of the rest is kept."""
    from urllib.parse import urlparse
    kept = []
    for one in lines:
        site = urlparse(one['url']).netloc
        at = next((index for index, other in enumerate(kept) if urlparse(other['url']).netloc == site), None)
        if at is None:
            kept.append(dict(one))
        elif one['on'] and not kept[at]['on']:
            kept[at] = dict(one)
    return kept


def set_chatbots(project, lines):
    """Keep the list. Empty addresses are dropped, every address is checked, only the first ticked line stays ticked."""
    clean = []
    for one in lines:
        url = clean_chatbot_url(one.get('url', ''))
        if url:
            clean.append({'url': url, 'on': bool(one.get('on'))})
    clean = one_per_site(clean)
    first = next((index for index, one in enumerate(clean) if one['on']), None)
    for index, one in enumerate(clean):
        one['on'] = index == first
    state = load_state(project)
    state['chatbots'] = clean
    save_state(project, state)


def chosen_chatbot(project):
    """The address of the ticked line, '' when none is ticked."""
    return next((one['url'] for one in chatbots(project) if one['on']), '')


def send_page_lines(project):
    """Z 2.19.109: how many lines of the page Send page keeps (General settings): the person's number for this project, else the data file's (1000)."""
    from functional import page_scrub
    wanted = load_state(project).get('send_page_lines')
    return int(wanted) if isinstance(wanted, int) and wanted > 0 else page_scrub.settings()['last_lines']


def set_send_page_lines(project, count):
    state = load_state(project)
    state['send_page_lines'] = max(1, int(count))
    save_state(project, state)


def chatbot_microphone(project):
    """'Use microphone' (Chatbot settings, one per project, ON by default): the Chatbot window grants the page's microphone request to the ticked chat address only."""
    return bool(load_state(project).get('chatbot_microphone', True))


def set_chatbot_microphone(project, on):
    state = load_state(project)
    state['chatbot_microphone'] = bool(on)
    save_state(project, state)


def chatbot_email(project):
    """'Email for sign-in' (Chatbot settings): ONE for this computer (Zygote's own settings, never in a ZIP), read from there every time it is used. The address only: never a
    password or a code. An email an older Zygote kept inside one project is taken over once (moved to the computer's settings) when the computer has none yet."""
    email = str(load_settings().get('chatbot_email', '') or '')
    if email:
        return email
    old = str(load_state(project).get('chatbot_email', '') or '')
    if old:
        save_setting('chatbot_email', old)
        state = load_state(project)
        state.pop('chatbot_email', None)
        save_state(project, state)
    return old


def set_chatbot_email(project, text):
    text = (text or '').strip()
    if text and not re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', text):
        raise ZygoteError(f'"{text}" is not an email address.')
    save_setting('chatbot_email', text)


EMAIL_PATTERN = re.compile(r'^[^\s@]+@[^\s@]+\.[^\s@]+$')


def chatbot_emails():
    """Z 2.19.100, Developer settings (User settings until 2.19.101): the sign-in email of each AI that has its own, {site: email}. Kept with this computer's settings (never in the project's record, so never in a ZIP, whatever is ticked)."""
    found = load_settings().get('chatbot_emails', {})
    return {str(site): str(email) for site, email in found.items() if str(email).strip()} if isinstance(found, dict) else {}


def set_chatbot_emails(emails):
    """Keep the per-AI emails ({site: email}); an empty one is dropped, every one is checked."""
    clean = {}
    for site, email in emails.items():
        email = (email or '').strip()
        if not email:
            continue
        if not EMAIL_PATTERN.match(email):
            raise ZygoteError(f'"{email}" is not an email address.')
        clean[str(site)] = email
    save_setting('chatbot_emails', clean)


def email_for_chat(project, url):
    """The email to use for the AI whose page is `url`: its own when Developer settings has one for it, else the primary email, read at the moment of use (never a copy)."""
    from urllib.parse import urlparse
    return chatbot_emails().get(urlparse(url or '').netloc) or chatbot_email(project)


def helper_full_name(text):
    """A helper's name as its tab shows it: 'Chatbot' in front when it is missing, left alone when it is there (never doubled)."""
    text = str(text).strip()
    return text if text.casefold().startswith(HELPER_DEFAULT_NAME.split()[0].casefold()) else f'{HELPER_DEFAULT_NAME.split()[0]} {text}'


def primary_name(project):
    """The main chatbot's name as its tab shows it ('Chatbot Main' until the person renames it in place)."""
    return helper_full_name(load_state(project).get('primary_name') or PRIMARY_DEFAULT_TAB)


def set_primary_name(project, text):
    state = load_state(project)
    state['primary_name'] = helper_full_name(text) if str(text).strip() else ''
    save_state(project, state)


def helper_short_name(text):
    """A helper's name without 'Chatbot' in front: what the settings panel and the right-click list show."""
    text = str(text).strip()
    word = HELPER_DEFAULT_NAME.split()[0]
    rest = text[len(word):].strip() if text.casefold().startswith(word.casefold()) else text
    return rest or text


def chatbot_open(project):
    """Was the project's Chatbot window open when the person last left it (this computer)? A normal start opens it again."""
    return bool(load_state(project).get('chatbot_open', False))


def set_chatbot_open(project, on):
    state = load_state(project)
    if bool(state.get('chatbot_open', False)) != bool(on):
        state['chatbot_open'] = bool(on)
        save_state(project, state)


CHATBOT_MODES = ('window', 'tab')


def chatbot_mode(project):
    """Where the Chatbot was left when it is open: in its own 'window' (the usual) or docked in the 'tab' of the bottom area (this computer)."""
    mode = load_state(project).get('chatbot_mode', 'window')
    if mode not in CHATBOT_MODES:
        raise ZygoteError(f'The chatbot mode in {state_path(project)} must be one of: {", ".join(CHATBOT_MODES)}.')
    return mode


def set_chatbot_mode(project, mode):
    if mode not in CHATBOT_MODES:
        raise ZygoteError(f'The chatbot mode must be one of: {", ".join(CHATBOT_MODES)}.')
    state = load_state(project)
    if state.get('chatbot_mode', 'window') != mode:
        state['chatbot_mode'] = mode
        save_state(project, state)


def thread_paths(url):
    """The address paths that are a conversation on this chatbot's site (data/chatbots.json 'threads'); '/chat/' and '/project/' always are (Claude's)."""
    from urllib.parse import urlparse
    site = urlparse(url).netloc
    found = ['/chat/', '/project/']
    for one in known_chatbots():
        if urlparse(one['url']).netloc == site:
            found += one['threads']
    return found


def chat_address_ok(saved, new):
    """May `new` become the saved chat address? Only a chat page of the same site as the saved address (never a sign-in or other page). A conversation of the site
    (Z 2.19.107.1: ChatGPT's /c/..., Gemini's /app/... too, from data/chatbots.json) is one."""
    from urllib.parse import urlparse
    old, now = urlparse(saved), urlparse(new)
    if now.scheme not in ('http', 'https') or now.netloc != old.netloc:
        return False
    path = now.path
    return any(path.startswith(one) for one in thread_paths(saved)) or (path == old.path and path not in ('', '/'))


HISTORY_KEY = 'chat_history'                     # in the computer's own record: site -> [{'url', 'title'}], the newest first; one history per chatbot SITE, shared by the primary and every helper


def chat_history_limit():
    """How many conversations a site's history keeps (data/chatbots.json 'history_limit')."""
    try:
        return int(json.loads(CHATBOTS_FILE.read_text(encoding='utf-8'))['history_limit'])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The list of chatbots cannot be read ({CHATBOTS_FILE}): {error}') from error


def chat_history(project, site):
    """The conversations Zygote saw on this chatbot's site, newest first: [(address, name or '')]. Primary and helpers read the same list."""
    found = (load_state(project).get(HISTORY_KEY) or {}).get(site) or []
    return [(str(one['url']), str(one.get('title') or '')) for one in found if isinstance(one, dict) and one.get('url')]


def remember_chat(project, url):
    """A conversation address is put at the top of its site's history (no double; the oldest fall off at the limit). A page that is not a conversation is not kept. True when it changed."""
    from urllib.parse import urlparse
    site = urlparse(url).netloc
    if not any(urlparse(url).path.startswith(one) for one in thread_paths(url)):
        return False
    state = load_state(project)
    history = dict(state.get(HISTORY_KEY) or {})
    found = [one for one in history.get(site) or [] if isinstance(one, dict) and one.get('url') != url]
    kept = next((one for one in history.get(site) or [] if isinstance(one, dict) and one.get('url') == url), {})
    found.insert(0, {'url': url, 'title': kept.get('title') or chat_title(project, url)})
    history[site] = found[:chat_history_limit()]
    if history == (state.get(HISTORY_KEY) or {}):
        return False
    state[HISTORY_KEY] = history
    save_state(project, state)
    return True


def remember_chat_title(project, url, title):
    """The conversation's name next to its entry of the history (set when the page title is known)."""
    from urllib.parse import urlparse
    state = load_state(project)
    history = dict(state.get(HISTORY_KEY) or {})
    found = [dict(one) for one in history.get(urlparse(url).netloc) or [] if isinstance(one, dict)]
    for one in found:
        if one.get('url') == url and one.get('title') != title:
            one['title'] = title
            history[urlparse(url).netloc] = found
            state[HISTORY_KEY] = history
            save_state(project, state)
            return True
    return False


def set_chosen_chatbot_url(project, url):
    """The ticked chat address becomes `url` (the page moved to another chat)."""
    lines = chatbots(project)
    for one in lines:
        if one['on']:
            if one['url'] == url:
                return False
            one['url'] = url
            set_chatbots(project, lines)
            return True
    return False


def chatbot_auto_install(project):
    """'Install downloads automatically' (sticky, this computer, off by default)."""
    return bool(load_state(project).get('chatbot_auto_install', False))


def set_chatbot_auto_install(project, on):
    state = load_state(project)
    state['chatbot_auto_install'] = bool(on)
    save_state(project, state)


def chatbot_auto_send(project):
    """'Auto send' (sticky, this computer, off by default): Zygote presses a control of the chat page itself when the match is sure."""
    return bool(load_state(project).get('chatbot_auto_send', False))


def set_chatbot_auto_send(project, on):
    state = load_state(project)
    state['chatbot_auto_send'] = bool(on)
    save_state(project, state)


AUTO_SEND_SITES_KEY = 'auto_send_sites'          # Z 2.19.125: in the computer's own record: site -> True. Auto send is off for every company until the person ticks it (Chatbot settings, one tick per company)


def auto_send_sites(project):
    """{site: True} the companies the person ticked Auto send for on this computer."""
    return {str(site): bool(on) for site, on in dict(load_state(project).get(AUTO_SEND_SITES_KEY, {})).items()}


def auto_send_allowed(project, url):
    """Does Zygote press Enter after it types the line for a chat at this address? The company's tick (off until ticked); a helper follows the company of its own chat."""
    from urllib.parse import urlparse
    return bool(auto_send_sites(project).get(urlparse(url or '').netloc, False))


def set_auto_send_site(project, site, on):
    state = load_state(project)
    sites = dict(state.get(AUTO_SEND_SITES_KEY, {}))
    if bool(on):
        sites[site] = True
    else:
        sites.pop(site, None)
    state[AUTO_SEND_SITES_KEY] = sites
    save_state(project, state)


def set_auto_send_for(project, url, on):
    """The same, for the company of a chat address."""
    from urllib.parse import urlparse
    set_auto_send_site(project, urlparse(url).netloc, on)


MIC_SITES_KEY = 'microphone_sites'               # in the computer's own record: site -> True/False. A site not in it follows the general 'Use microphone' (ON by default)


def microphone_sites(project):
    """{site: True/False} the person decided on this computer for the microphone."""
    return {str(site): bool(on) for site, on in dict(load_state(project).get(MIC_SITES_KEY, {})).items()}


def microphone_allowed(project, url):
    """May the page at this address use the microphone? The site's own tick (Chatbot settings, per company) when it has one, else the general 'Use microphone' (ON by default)."""
    from urllib.parse import urlparse
    mine = microphone_sites(project)
    site = urlparse(url).netloc
    return mine[site] if site in mine else chatbot_microphone(project)


def set_microphone_site(project, site, on):
    state = load_state(project)
    sites = dict(state.get(MIC_SITES_KEY, {}))
    sites[site] = bool(on)
    state[MIC_SITES_KEY] = sites
    save_state(project, state)


def companies(project=None):
    """Z 2.19.124.4: the chatbot companies Zygote offers (data/chatbots.json), one line each: {'name', 'site', 'takes_zip'}. The list the per-company settings show."""
    from urllib.parse import urlparse
    return [{'name': one['name'], 'site': urlparse(one['url']).netloc, 'takes_zip': site_takes_zip(one['url']) is not False} for one in free_chatbots()[0]]


def chat_events_path(project, helper=None):
    """Z 2.19.124.4: the event log of ONE chat (a stable name: the company and the chat's id, never a date or a version). It lives in the logs folder (never in a ZIP)."""
    return Path(project) / DOT / 'logs' / f'chat_events_{company_key(chat_address(project, helper))}_{(helper or MAIN_CHAT_ID).lower()}.log'


def log_chat_event(project, helper, event, **details):
    """One line per EVENT of the chat's dealings with Zygote: the date inside the line, the event, and what and where (card name/version, scroll offset, total height, turn number).
    NEVER the chat's text. The file is a record people read: nothing ever happens because it exists. Returns the line."""
    from datetime import datetime
    parts = [datetime.now().astimezone().isoformat(timespec='seconds'), event] + [f'{key}={str(value).replace(chr(10), " ")}' for key, value in details.items() if value is not None]
    line = '  '.join(parts)
    path = chat_events_path(project, helper)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as handle:
        handle.write(line + '\n')
    return line


def chat_event_key(address):
    """Z 2.19.125: the part of a chat's address its event lines are kept under (the site and the path, no query): one conversation's lines never speak for another."""
    from urllib.parse import urlparse
    found = urlparse(str(address or ''))
    return (found.netloc + found.path).rstrip('/')


def chat_event_cards(project, helper, address=None):
    """The versions of this project's ZIP cards the event log says this chat showed ('card_seen' lines), oldest first: what a fresh open knows of the conversation. [] with no log.
    Z 2.19.125: with an address only the lines written under THAT conversation count (a line without one belongs to no known conversation)."""
    path = chat_events_path(project, helper)
    if not path.is_file():
        return []
    wanted = chat_event_key(address) if address is not None else None
    found = []
    for line in path.read_text(encoding='utf-8').splitlines():
        words = line.split('  ')
        if len(words) > 1 and words[1] == 'card_seen':
            if wanted is not None and f'chat={wanted}' not in words[2:]:
                continue
            for word in words[2:]:
                if word.startswith('versions='):
                    found = [one for one in word[len('versions='):].split(',') if one]
    return found


ZIP_ALLOWED_KEY = 'zip_allowed'                  # in the computer's own record: site -> True. Off for every site until the person allows it (the first Send ZIP asks, or the Chatbot settings tick)


def zip_allowed_sites(project):
    """{site: True/False} the person decided on this computer (a site not in it is off)."""
    return {str(site): bool(on) for site, on in dict(load_state(project).get(ZIP_ALLOWED_KEY, {})).items()}


def zip_allowed(project, url):
    """May Send ZIP send this project's ZIP to the chatbot at this address? Never for a site that does not take a ZIP (data/chatbots.json 'zip'); else only when the person allowed that site."""
    from urllib.parse import urlparse
    if site_takes_zip(url) is False:
        return False
    return bool(zip_allowed_sites(project).get(urlparse(url).netloc, False))


def set_zip_allowed(project, site, on):
    """Allow (or stop allowing) Send ZIP for a chatbot SITE (its host name), on this computer."""
    state = load_state(project)
    sites = dict(state.get(ZIP_ALLOWED_KEY, {}))
    if bool(on):
        sites[site] = True
    else:
        sites.pop(site, None)
    state[ZIP_ALLOWED_KEY] = sites
    save_state(project, state)


CHAT_CLUES_FILE = Path(__file__).resolve().parents[1] / 'data' / 'chat_clues.json'


CHATBOTS_FILE = Path(__file__).resolve().parents[1] / 'data' / 'chatbots.json'


def chatbot_entry(one):
    """One line of data/chatbots.json as the program uses it. 'zip' and 'find_chat' are True or False (a line that does not say is False: nothing is assumed)."""
    return {'name': str(one['name']), 'url': clean_chatbot_url(one['url']), 'free': str(one.get('free', '')), 'threads': [str(path) for path in one.get('threads', [])],
            'zip': bool(one.get('zip', False)), 'find_chat': bool(one.get('find_chat', False))}


def known_chatbots():
    """Every site Zygote knows: the chatbots the first-run page offers, then the 'others' (not offered; a chatbot added by hand may be one of them)."""
    try:
        data = json.loads(CHATBOTS_FILE.read_text(encoding='utf-8'))
        return free_chatbots()[0] + [chatbot_entry(one) for one in data.get('others', [])]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The list of chatbots cannot be read ({CHATBOTS_FILE}): {error}') from error


def site_record(url):
    """The data/chatbots.json line of the site an address belongs to, or None (a chatbot Zygote does not know)."""
    from urllib.parse import urlparse
    site = urlparse(url).netloc
    return next((one for one in known_chatbots() if urlparse(one['url']).netloc == site), None)


def site_takes_zip(url):
    """True or False when the site is known (data/chatbots.json 'zip'); None when it is not (the person decides)."""
    record = site_record(url)
    return None if record is None else record['zip']


def site_finds_chat(url):
    """True when Ctrl+K opens the site's chat finder (data/chatbots.json 'find_chat'); False for a site that does not (or is not known)."""
    record = site_record(url)
    return bool(record and record['find_chat'])


def free_chatbots():
    """The chatbots the first-run page offers (data/chatbots.json): ([{'name', 'url', 'free', 'threads'}], the name chosen at the start, how many conversations a site's history keeps). Unreadable or malformed: it says so, nothing is guessed."""
    try:
        data = json.loads(CHATBOTS_FILE.read_text(encoding='utf-8'))
        found = [chatbot_entry(one) for one in data['chatbots']]
        first = str(data['first'])
        if not found or first not in [one['name'] for one in found]:
            raise ValueError('the list is empty or "first" is not in it')
        return found, first
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The list of chatbots cannot be read ({CHATBOTS_FILE}): {error}') from error


CHATBOT_TEXTS_FILE = Path(__file__).resolve().parents[1] / 'data' / 'chatbot_texts.json'
PAGE_WORDS_FILE = Path(__file__).resolve().parents[1] / 'data' / 'page_words.json'      # Z 2.19.97: the words the page parser looks for (functional/page_parser.py)


def paste_file_lines():
    """Z 2.19.112: a paste of this many lines or more goes into the chat as a text file held in memory, not typed (data/chatbot_texts.json, 'paste_file_lines'). Unreadable: it says so."""
    try:
        return int(json.loads(CHATBOT_TEXTS_FILE.read_text(encoding='utf-8'))['paste_file_lines'])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The paste limit cannot be read ({CHATBOT_TEXTS_FILE}): {error}') from error


TOASTS_SHOWN_FILE = Path(__file__).resolve().parents[1] / 'data' / 'toasts_shown.json'


def toasts_shown():
    """Z 2.19.118: the beginnings of the toasts that are shown (data/toasts_shown.json). Empty = no toast at all: every message is a Log line only. Unreadable: it says so."""
    try:
        return [str(one) for one in json.loads(TOASTS_SHOWN_FILE.read_text(encoding='utf-8'))['shown']]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The list of shown toasts cannot be read ({TOASTS_SHOWN_FILE}): {error}') from error


COMMANDS_FILE = Path(__file__).resolve().parents[1] / 'data' / 'zygote_commands.json'
COMMAND_CARDS = ('zip', 'handoff')                             # Z 2.20.25.39 (Luis): the kinds of file card a command may bring along: a ZIP card (PULL REQUEST) or a handoff file card (HANDOFF); the finder reads both in ONE script


def zygote_commands():
    """Z 2.20.25.35 (Luis): the complement of Zygote's command words, one JSON file (data/zygote_commands.json): {'intro', 'commands': [{'words', 'does', 'card' (zip or handoff), 'needs_zip', 'opens_dialog'}]}. A command that starts or stops anything
    has opens_dialog true: Zygote opens a dialog and waits for the person's press. Raises with the plain reason when the file is missing or damaged."""
    try:
        data = json.loads(COMMANDS_FILE.read_text(encoding='utf-8'))
        data['intro'], [(one['words'], one['does'], one['needs_zip'], one['opens_dialog'], one['card']) for one in data['commands']]
        for one in data['commands']:
            if one['card'] not in COMMAND_CARDS:
                raise ValueError(f'the command {one["words"]} names the card kind "{one["card"]}" (only {", ".join(COMMAND_CARDS)})')
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'{COMMANDS_FILE} is missing or damaged ({error}). Drop the whole ZIP again.') from error
    return data


def commands_words():
    """The sentence of the intro that gives a chat the command words (read from the JSON list, never written here)."""
    data = zygote_commands()
    return data['intro'].replace('{list}', '; '.join(f'{one["words"]} ({one["does"]})' for one in data['commands']))


def chatbot_texts():
    """The words typed into the chat page's box (data/chatbot_texts.json). Unreadable or malformed: it says so, nothing is guessed.
    hello / introduction / bootstrap as before; Z 2.19.80: cold / core / files / same / closing are the parts of the Send ZIP line (see send_words)."""
    try:
        data = json.loads(CHATBOT_TEXTS_FILE.read_text(encoding='utf-8'))
        return {name: str(data[name]).strip() for name in ('hello', 'introduction', 'bootstrap', 'naming', 'naming_helper', 'envelope', 'cold', 'core', 'files', 'gone', 'pins', 'same', 'closing', 'play_word', 'no_box', 'not_signed_in', 'muted_label', 'muted_toast', 'unmuted_toast', 'never_sent', 'updated_ready', 'mute_unavailable', 'mute_failed', 'mic_muted_label', 'mic_muted_toast', 'mic_unmuted_toast', 'mic_mute_unavailable', 'mic_mute_failed', 'send_page_ask', 'send_page_empty', 'send_page_saved', 'send_page_line', 'send_page_label', 'box_busy', 'zip_not_project', 'helper_zip_kept', 'box_waiting', 'handoff_request_main', 'handoff_request_helper', 'handoff_guard_main', 'handoff_guard_helper', 'cancel_handoff', 'primary_guard', 'find_chat_label', 'allow_zip_label', 'allow_zip_tip', 'zip_not_taken_tip', 'zip_off_tip', 'zip_send_title', 'zip_send_ask', 'zip_send_once', 'zip_send_always', 'zip_send_cancel', 'zip_send_cancelled', 'zip_auto_title', 'zip_auto_ask', 'zip_auto_label', 'zip_get_title', 'zip_get_ask', 'zip_get_once', 'zip_get_always', 'zip_get_keep', 'zip_get_cancel', 'zip_get_kept', 'zip_auto_footer', 'zip_auto_install_label', 'entry_clear_title', 'entry_clear_ask', 'entry_cleared', 'auto_install_waits', 'incoming_line', 'unplaced_title', 'unplaced_ask', 'unplaced_done', 'general_title', 'page_lines_label', 'page_lines_tip', 'smart_label', 'smart_tip', 'helper_limit_note', 'send_page_go', 'send_page_download', 'send_page_cancel', 'send_page_downloaded', 'changed_files_lead', 'changed_files_total', 'core_needs_lead', 'core_held_line', 'core_mine_line', 'up_to_date', 'branch_kept', 'branch_replaced', 'push_request_line', 'helper_lead', 'return_rule_helper', 'send_code_letters', 'send_code_length', 'rebase_title', 'rebase_ask', 'rebase_start', 'rebase_cancel', 'rebase_cancelled', 'rebase_no_branch', 'rebase_pulling', 'rebase_merged', 'rebase_waiting_resolve', 'rebase_resolver_title', 'rebase_resolver_lead', 'rebase_resolver_file', 'rebase_resolver_main', 'rebase_resolver_branch', 'rebase_resolver_confirm', 'rebase_resolver_cancel', 'rebase_done', 'rebase_line', 'rebase_continue', 'rebase_resolve', 'rebase_abort', 'rebase_abort_ask', 'rebase_aborted', 'rebase_bubble_lead', 'rebase_bubble_stage', 'rebase_bubble_conflicts', 'rebase_bubble_hint', 'rebase_view_files', 'rebase_word_pull', 'rebase_word_merge', 'rebase_word_resolve', 'rebase_word_test', 'rebase_word_push', 'rebase_stage_pull', 'rebase_stage_merge', 'rebase_stage_resolve', 'rebase_stage_push', 'rebase_busy', 'rebase_resolver_all_main', 'rebase_resolver_conflicts', 'rebase_resolver_use_main', 'rebase_resolver_use_branch', 'rebase_resolver_contrib_main', 'rebase_resolver_contrib_branch', 'rebase_resolver_contributions', 'rebase_resolver_contrib_lead', 'rebase_resolver_from_main', 'rebase_resolver_from_branch', 'resolver_open_tip', 'rebase_resolver_all_branch', 'rebase_resolver_cluster', 'run_bar_title', 'run_bar_ready', 'run_bar_run', 'run_bar_stop', 'run_bar_log', 'run_bar_delete', 'run_bar_approve', 'run_bar_cleanup', 'run_bar_running', 'run_bar_ended', 'run_bar_stopped', 'run_bar_no_log', 'run_bar_log_line', 'run_bar_delete_ask', 'run_bar_deleted', 'run_bar_cleanup_ask', 'run_bar_cleanup_done', 'run_bar_started', 'rebase_stage_test', 'rebase_waiting_test', 'merge_release_line', 'merge_notes_title', 'merge_notes_branch_head', 'please_log_in', 'allow_state_on', 'allow_state_off', 'pull_nothing_toast', 'pull_nothing_base_toast', 'repair_note', 'push_ignored_sending', 'rebase_branch_unreadable', 'new_project_introduction', 'languages_offered_line', 'existing_code_line', 'existing_code_left_out', 'core_wait_toast', 'send_cancelled', 'cancel_send_menu', 'pull_click_toast', 'resend_title', 'resend_ask', 'resend_yes', 'resend_no', 'again', 'return_rule', 'helper_get_tip', 'helper_send_tip', 'grey_push_title', 'grey_push_ask_helper', 'grey_push_ask_main', 'grey_pull_title', 'grey_pull_ask_helper', 'grey_pull_ask_main', 'grey_ok', 'grey_cancel', 'flavor_ask_label', 'flavor_introduce_label', 'sign_in_first_label', 'ask_callout', 'ask_line', 'pull_ask_line', 'quiet_note', 'push_note', 'push_again_note', 'push_again_toast', 'push_card_reason', 'restart_title', 'restart_required', 'restart_button', 'reply_marker', 'reply_none_phrase', 'reply_pull_phrase', 'reply_none_toast', 'reply_pull_line', 'companies_title', 'companies_note', 'company_zip_label', 'company_mic_label', 'company_send_label', 'company_send_tip', 'auto_install_label', 'auto_install_tip', 'company_zip_none_tip', 'rebase_recorded', 'rebase_nothing_changed', 'reset_menu', 'reset_title', 'reset_ask', 'reset_item_request', 'reset_item_files', 'reset_item_record', 'reset_nothing', 'reset_done', 'reset_cancel', 'run_bar_view', 'run_bar_open', 'run_bar_run_tip', 'run_bar_stop_tip', 'run_bar_divider', 'run_bar_approve_ask', 'run_bar_approve_yes', 'run_bar_approve_no', 'run_bar_clear_ask', 'run_bar_clear_yes', 'run_bar_clear_no', 'run_bar_clear_stopped', 'run_failed_title', 'run_failed_text', 'run_bar_view_none', 'title_of_test', 'abort_quiet_label', 'run_bar_params_hint', 'run_bar_params_tip', 'run_bar_params_edit', 'run_bar_params_pick', 'run_bar_params_clear', 'run_bar_params_gone', 'run_bar_log_head_run', 'run_bar_log_head_crash', 'run_bar_log_head_zygote', 'run_bar_log_empty', 'run_bar_opened', 'changed_cluster_line', 'changed_cluster_words', 'rebase_resolver_file_cluster', 'rebase_declined', 'rebase_base_line', 'rebase_versions_line', 'rebase_branch_older', 'sent_copy_kept', 'last_sent_name', 'last_sent_moved', 'core_push_label', 'core_push_tip', 'core_push_bubble', 'core_push_line', 'core_push_note', 'core_push_sent_line', 'core_rides_line', 'base_missing_callout', 'base_missing_tip', 'base_missing_reason', 'push_request_started', 'pull_looking', 'base_missing_push_callout', 'rebase_branch_stale', 'rebase_no_record', 'reset_helper_ask', 'reset_helper_done', 'pull_reset_line', 'pull_reset_line_plain', 'pull_reset_done', 'pull_reset_not_asked', 'pull_cancel_menu', 'pull_cancel_done', 'pull_reset_menu', 'push_blocked_tip', 'push_blocked_main_tip', 'push_blocked_main_bubble', 'pull_blocked_tip', 'cancelled_push_title', 'cancelled_push_ask', 'cancelled_push_yes', 'cancelled_push_no', 'cancelled_push_warning', 'pull_menu_reset_title', 'reset_item_declined', 'helper_branch_line', 'helper_main_line', 'helper_get_lead', 'helper_get_line', 'helper_changed_files_lead', 'helper_get_files_note', 'push_core_only_line', 'pull_grey_line', 'pull_grey_why_same', 'pull_grey_why_passed', 'pull_grey_why_nokey', 'log_runs_kept', 'merge_view_nothing', 'pull_request_line', 'merge_view_opened', 'run_bar_review_merge_tip', 'run_bar_review_merge', 'merge_view_go', 'merge_view_binary', 'merge_view_pick', 'merge_view_chose_branch', 'merge_view_chose_main', 'merge_view_head_conflicts', 'merge_view_head_main', 'merge_view_head_branch', 'merge_view_lead', 'merge_view_title', 'run_bar_approve_said_no', 'run_bar_approve_said_yes', 'pull_blocked_request_tip', 'pending_title', 'pending_build_ask', 'pending_pull_ask', 'pending_continue', 'pending_cancel', 'pending_what_push', 'pending_what_request', 'pending_what_pull', 'pull_received_line', 'pull_received_no_box', 'login_not_copied_line', 'login_copy_failed_title', 'login_copy_failed', 'git_zip_grey_tip', 'git_zip_tip', 'git_installed', 'mute_held_line', 'mute_held_tip', 'git_offer_title', 'git_offer_ask', 'git_offer_yes', 'git_offer_no', 'git_keep_title', 'git_keep_ask', 'git_keep_delete', 'git_keep_keep', 'git_restored', 'git_kept', 'git_deleted', 'git_held_line')}
    except KeyError as error:                                    # Z 2.19.118: a word this program needs is not in the file: the program and its data are from different versions (a half-finished install)
        raise ZygoteError(f'The chatbot texts ({CHATBOT_TEXTS_FILE}) have no {error}: this program and its data file are from different versions. Drop the whole ZIP again.') from error
    except (OSError, ValueError, TypeError) as error:
        raise ZygoteError(f'The chatbot texts cannot be read ({CHATBOT_TEXTS_FILE}): {error}') from error


DISPLAY_PAUSE_FILE = Path(__file__).resolve().parents[1] / 'data' / 'display_pause.json'


def display_pause_ms():
    """Z 2.19.126.5: how long a stage word stays on a button before the next word may replace it (data/display_pause.json, key ms). Display only. Unreadable: it says so."""
    try:
        return int(json.loads(DISPLAY_PAUSE_FILE.read_text(encoding='utf-8'))['ms'])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The display pause cannot be read ({DISPLAY_PAUSE_FILE}): {error}') from error


LOG_BAR_LOOK_FILE = Path(__file__).resolve().parents[1] / 'data' / 'log_bar_look.json'


def log_bar_fill():
    """Z 2.19.126.7: the charcoal (very dark, not black) of the bars under the Zygote log, the Project log and the Console (data/log_bar_look.json, key fill). Unreadable or not a color: it says so."""
    try:
        fill = str(json.loads(LOG_BAR_LOOK_FILE.read_text(encoding='utf-8'))['fill'])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The log bar look cannot be read ({LOG_BAR_LOOK_FILE}): {error}') from error
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', fill):
        raise ZygoteError(f'The log bar fill {fill!r} in {LOG_BAR_LOOK_FILE} is not a color like #2b2e33.')
    return fill


RUN_BAR_LOOK_FILE = Path(__file__).resolve().parents[1] / 'data' / 'run_bar_look.json'
PROJECT_SWITCH = '--project'


def run_bar_look():
    """Z 2.19.126.8: the numbers of the review's run bar (data/run_bar_look.json): gap (pixels before Send log) and remember (how many launch parameters are kept per chatbot). Unreadable or wrong: it says so."""
    try:
        data = json.loads(RUN_BAR_LOOK_FILE.read_text(encoding='utf-8'))
        gap, remember = data['gap'], data['remember']
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The run bar look cannot be read ({RUN_BAR_LOOK_FILE}): {error}') from error
    for name, number in (('gap', gap), ('remember', remember)):
        if not isinstance(number, int) or isinstance(number, bool) or number < 0:
            raise ZygoteError(f'The run bar look has a wrong {name}: {number!r} in {RUN_BAR_LOOK_FILE}.')
    return {'gap': gap, 'remember': remember}


def is_review_run():
    """True in a merged copy that a review started (it was given a title for this run): it opens the review project and nothing else (no chat window, no update offer)."""
    return bool(LAUNCH['title'])


def split_launch_words(text):
    """The launch parameters of the box as the words of one command line: spaces separate, a double quote keeps spaces inside one word (a path). Nothing else is read into them."""
    words, word, quoted, started = [], '', False, False
    for letter in str(text):
        if letter == '"':
            quoted, started = not quoted, True
        elif letter.isspace() and not quoted:
            if started:
                words.append(word)
            word, started = '', False
        else:
            word, started = word + letter, True
    if quoted:
        raise ZygoteError(f'The launch parameters have a quote that is never closed: {text}')
    if started:
        words.append(word)
    return words


def drop_words(path):
    """What a dropped file or folder writes into the box: a folder is a project to open ("--project <path>"), a file is just its path. Nothing runs from the drop."""
    one = Path(path)
    return f'{PROJECT_SWITCH} "{one}"' if one.is_dir() else f'"{one}"'


def launch_missing(text):
    """True when a word of these launch parameters is a path (it holds a slash) that is not on this computer (the box shows such an entry grey, never hides it)."""
    for word in split_launch_words(text):
        if not word.startswith('--') and ('/' in word or '\\' in word) and not Path(word).exists():
            return True
    return False


def launch_params(project, helper):
    """The launch parameters this chatbot ran with last, newest first (this computer's record, kept across builds, restarts and push requests)."""
    saved = load_state(project).get('launch_params', {})
    found = saved.get(helper, []) if isinstance(saved, dict) else []
    return [str(one) for one in found] if isinstance(found, list) else []


def remember_launch_param(project, helper, text):
    """Keep one launch parameter text for this chatbot: newest first, the same text only once, only `remember` of them (data). Empty text is not kept."""
    text = str(text).strip()
    if not text:
        return launch_params(project, helper)
    kept = [text] + [one for one in launch_params(project, helper) if one != text]
    kept = kept[:run_bar_look()['remember']]
    state = load_state(project)
    saved = state.get('launch_params')
    saved = dict(saved) if isinstance(saved, dict) else {}
    saved[helper] = kept
    state['launch_params'] = saved
    save_state(project, state)
    return kept


def forget_launch_param(project, helper, text):
    """The person deletes one entry of the list: the only way an entry goes."""
    kept = [one for one in launch_params(project, helper) if one != text]
    state = load_state(project)
    saved = state.get('launch_params')
    saved = dict(saved) if isinstance(saved, dict) else {}
    saved[helper] = kept
    state['launch_params'] = saved
    save_state(project, state)
    return kept


def release_cluster():
    """The files a merge rebuilds from the merged result instead of asking (data/release_cluster.json): the version files, START_HERE, the commit text and the release notes (one folder and one name start, both declared there).
    Unreadable or missing a key: it says so, nothing is guessed."""
    try:
        data = json.loads(RELEASE_CLUSTER_FILE.read_text(encoding='utf-8'))
        return {'files': [str(one) for one in data['files']], **{name: str(data[name]) for name in ('notes_folder', 'notes_prefix', 'commit_file', 'start_file', 'version_file', 'build_file')}}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The release cluster list cannot be read ({RELEASE_CLUSTER_FILE}): {error}') from error


def in_release_cluster(rel):
    """True when this name inside the project belongs to the release cluster (a declared file, or a release notes file in the declared folder)."""
    cluster = release_cluster()
    rel = str(rel)
    if rel in cluster['files']:
        return True
    folder, _slash, name = rel.rpartition('/')
    return folder == cluster['notes_folder'] and name.startswith(cluster['notes_prefix'])


UI_TEXTS_FILE = Path(__file__).resolve().parents[1] / 'data' / 'ui_texts.json'


def ui_texts():
    """The words of the main window's header (data/ui_texts.json). Unreadable or malformed: it says so, nothing is guessed."""
    try:
        data = json.loads(UI_TEXTS_FILE.read_text(encoding='utf-8'))
        return {name: str(data[name]).strip() for name in ('run_test_label', 'run_test_tip', 'project_location', 'location_tick', 'location_tick_tip', 'location_grey', 'chat_link_label', 'core_label', 'core_copy_label', 'core_copy_tip', 'core_updated_splash', 'project_icon_drop', 'no_runner_text', 'no_runner_button', 'new_project_header', 'new_project_drop_box', 'new_project_review_files', 'new_project_review_one', 'new_project_review_stem', 'new_project_stem_question', 'new_project_no_git', 'new_project_keep_out_tip', 'new_project_keep_out_file_tip', 'creating_busy', 'sending_busy', 'deploying_busy', 'guide_welcome', 'guide_instruction', 'guide_pick', 'guide_sign_in', 'guide_introduce')}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The window texts cannot be read ({UI_TEXTS_FILE}): {error}') from error


LOCATION_ABSOLUTE_KEY = 'location_absolute'          # Z 2.19.126.43: this computer's own choice of the Location line (the tick: absolute path or the place in the workbench)
LOCATION_ROOT = 'root'
LOCATION_ARROW = '  \u2192  '                           # the same arrow as the breadcrumb over the folder view


def location_absolute():
    """The sticky tick of the Location line (kept in this computer's settings, so it stays between restarts). Off until the person ticks it."""
    return bool(load_settings().get(LOCATION_ABSOLUTE_KEY, False))


def set_location_absolute(on):
    save_setting(LOCATION_ABSOLUTE_KEY, bool(on))


def chat_folder_code(parts):
    """Z 2.19.126.51: the ONE place that says whether project-relative path parts name a chat's folder (the workbench's tree, icons and Location line all ask here): downloads/chatbot_<code>,
    .zygote/chatbots/chatbot_<code>, .zygote/user/chatbots/chatbot_<code>, app_tree/chatbots/chatbot_<code>. The code, else None."""
    low = [one.lower() for one in parts]
    shaped = (len(parts) == 2 and low[0] == 'downloads') or (len(parts) == 3 and low[:2] == [DOT, 'chatbots']) or (len(parts) == 4 and low[:3] == [DOT, 'user', 'chatbots']) \
        or (len(parts) == 3 and low[:2] == ['app_tree', 'chatbots'])
    if not shaped or not parts[-1].startswith(CHAT_PREFIX):
        return None
    return parts[-1][len(CHAT_PREFIX):]


def location_words(project, folder, absolute):
    """What the Location line says for the folder the view shows. absolute: the whole path. Not absolute: where the folder is in the workbench: `root` for the project's top folder, else
    `root -> sub -> sub`. A folder outside the project (or no project open) has no place in a workbench: its whole path is shown. No folder at all (the drives): `Computer`."""
    if folder in (None, ''):
        return 'Computer'
    if absolute or project is None:
        return str(folder)
    relative = project_relative(project, folder)
    if relative is None:
        return str(folder)
    parts = Path(relative).parts if str(relative) not in ('', '.') else ()
    shown = tuple(chat_label(project, chat_folder_code(parts[:at + 1])) if chat_folder_code(parts[:at + 1]) is not None else one for at, one in enumerate(parts))      # Z 2.19.126.51: a chat's folder reads as the chat's friendly name (no prefix, no code)
    return LOCATION_ARROW.join((LOCATION_ROOT,) + shown)


def location_crumbs(project, folder, absolute):
    """Z 2.20.10 (Luis): the Location line as ACTIVE words: a list of (text, folder or None, kind). kind: 'prefix' (what lies above the root, absolute only: plain), 'root' (the project's top folder, bold,
    the title's colour, clickable), 'name' (a folder on the way down from root: clickable), 'arrow' (the separator). None = the line has no workbench place (the drives, a folder outside the project, no
    project): the owner shows `location_words` as plain text."""
    if folder in (None, '') or project is None:
        return None
    relative = project_relative(project, folder)
    if relative is None:
        return None
    parts = Path(relative).parts if str(relative) not in ('', '.') else ()
    crumbs = []
    if absolute:
        above = str(Path(project).parent)
        crumbs.append((above if above.endswith(os.sep) else above + os.sep, None, 'prefix'))
    crumbs.append((Path(project).name if absolute else LOCATION_ROOT, Path(project), 'root'))
    for at, one in enumerate(parts):
        code = chat_folder_code(parts[:at + 1])
        shown = one if absolute or code is None else chat_label(project, code)
        crumbs.append((os.sep if absolute else LOCATION_ARROW, None, 'arrow'))                  # absolute: the real path's own separators, so the words read as the whole path
        crumbs.append((shown, Path(project).joinpath(*parts[:at + 1]), 'name'))
    return crumbs


def chatbot_follow(project):
    """'Auto-scroll' (right-click menu of the chat page): follow the newest text. ON by default, kept for the project."""
    return bool(load_state(project).get('chatbot_follow', True))


def set_chatbot_follow(project, on):
    state = load_state(project)
    if bool(state.get('chatbot_follow', True)) != bool(on):
        state['chatbot_follow'] = bool(on)
        save_state(project, state)


def merge_cleanup(project):
    """'Clean up test files every time' (the run bar's tick box): when ON, approving a merge removes its test folder without asking. OFF by default, kept for the project."""
    return bool(load_state(project).get('merge_cleanup', False))


def set_merge_cleanup(project, on):
    state = load_state(project)
    if bool(state.get('merge_cleanup', False)) != bool(on):
        state['merge_cleanup'] = bool(on)
        save_state(project, state)


def play_word(url):
    """The word Play types (Z 2.19.96): "Hello, <the chatbot of this window>", the words in data/chatbot_texts.json. One function, so the word and the tooltips never disagree."""
    return chatbot_texts()['play_word'].format(chatbot=chatbot_name(url))


def chatbot_captures_folder(project, chatbot):
    """Z 2.19.107: where the scrubbed pages of one chatbot type are kept (.zygote/user/chatbot_captures/<chatbot>/captures): under user, so a core update never touches them. Made when asked."""
    safe = ''.join(letter if (letter.isalnum() or letter in ' -_') else '_' for letter in str(chatbot)).strip() or 'chatbot'
    return clean_path(project) / DOT / 'user' / 'chatbot_captures' / safe / 'captures'


def chatbot_name(url):
    """The name of the chatbot an address belongs to (from data/chatbots.json by its site), or the site itself when it is not in that list."""
    from urllib.parse import urlparse
    site = urlparse(url).netloc
    for one in known_chatbots():
        if urlparse(one['url']).netloc == site:
            return one['name']
    return site


def add_chosen_chatbot(project, url):
    """Put this address first in the project's list, ticked (the others stay, unticked; one line per chatbot site, so the same site is never kept twice)."""
    from urllib.parse import urlparse
    url = clean_chatbot_url(url)
    others = [{'url': one['url'], 'on': False} for one in chatbots(project) if urlparse(one['url']).netloc != urlparse(url).netloc]
    set_chatbots(project, [{'url': url, 'on': True}] + others)
    remember_last_chatbot(url)                                         # Z 2.19.126.50: the company used last, for a blank session


def chat_clues():
    """The clue catalog for finding controls on a chat page (data/chat_clues.json). Unreadable or malformed: it says so, nothing is guessed."""
    try:
        data = json.loads(CHAT_CLUES_FILE.read_text(encoding='utf-8'))
        press_at = float(data['press_at'])
        press_at_with_guard = float(data['press_at_with_guard'])
        guard_word = str(data['guard_word']).lower()
        kinds = data['kinds']
        for name in ('stop', 'send', 'download'):
            spec = kinds[name]
            float(spec['min']), float(spec['exact']), float(spec['near_box'])
            for clue in spec['clues']:
                str(clue['text']), float(clue['weight'])
        outline = {str(k): str(v) for k, v in dict(data['outline']).items()}
        boxes = {str(host): [str(one) for one in list(found)] for host, found in dict(data.get('card_boxes') or {}).items()}      # Z 2.19.126.1: per site, the boxes a ZIP card lives in
        rows = {str(host): {'selector': str(one['selector']), 'label': str(one['label'])} for host, one in dict(data.get('page_rows') or {}).items()}      # Z 2.19.126.9: per site, how the page numbers its messages ("Message 29 of 34"): a page that draws only the newest turns says so
        return {'press_at': press_at, 'press_at_with_guard': press_at_with_guard, 'guard_word': guard_word, 'kinds': kinds, 'outline': outline, 'card_boxes': boxes, 'page_rows': rows}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The chat clues cannot be read ({CHAT_CLUES_FILE}): {error}') from error


def chatbot_geometry(project):
    """Where the Chatbot window was last (x, y, width, height), this computer only; None when it never was placed."""
    value = load_state(project).get('chatbot_geometry')
    if isinstance(value, list) and len(value) == 4 and all(isinstance(number, int) for number in value):
        return tuple(value)
    return None


def set_chatbot_geometry(project, geometry):
    state = load_state(project)
    state['chatbot_geometry'] = [int(number) for number in geometry]
    save_state(project, state)


def last_zip(project):
    """The ZIP Make ZIP made last (this computer's record); None when there is none or the file is gone."""
    name = load_state(project).get('last_zip', '')
    path = Path(project) / name if name else None
    return path if path is not None and path.is_file() else None


def zip_is_stale(project):
    """True when the project has no last ZIP, or any file a ZIP would carry is newer than that ZIP: it would send old work. A file date comparison on this computer, made only
    when asked (Send ZIP); no watching, no process. Files a ZIP leaves out (zip folder, .git, logs, .zygote\\user ...) never count."""
    path = last_zip(project)
    if path is None:
        return True
    stamp = path.stat().st_mtime
    return any(one.stat().st_mtime > stamp for one, _name in package_files(project, False, False, path.resolve()))


def set_last_zip(project, path):
    state = load_state(project)
    state['last_zip'] = Path(path).relative_to(project).as_posix()
    save_state(project, state)
    os.utime(path)                                              # the record itself was just written into the project: the ZIP counts as made after it (else it is stale at once)


# ---- Z 2.19.80: what the chat holds (this computer's record) and how far behind it is ------------------------------------------------------------------
CHAT_KEY = 'chat'
CORE_OWNED = (".zygote/core", ".zygote/commands")      # Z 2.20.9 (Luis): what a CORE update writes is the core's, never a change of the project's files (update_core rewrites .zygote/commands with the core): it can never light a push request
CHAT_LEAVES_OUT = ("app_tree/notes/PROJECT_HISTORY.json", ".zygote/config/project.json")      # Zygote writes these itself (history line, project settings): not a change the person made
FILES_LISTED = 12


def core_owned(rel):
    """Z 2.20.9: True for a path the core owns (.zygote/core and what a core update writes beside it): compared by the core's version, never as a project file."""
    return any(under(rel, one) for one in CORE_OWNED)


def stat_fingerprints(project, with_hash=False):
    """{name inside the ZIP: [size, modified ns]} of the files a ZIP carries, the core left out (the core is compared by its version). A cheap fingerprint: no file is read.
    with_hash (when a ZIP is recorded as sent: the files are read for the ZIP anyway): a third number, the file's checksum, so a file that only got a new date (unzipped again, copied)
    is not called changed (Z 2.19.91: the README that was identical)."""
    found = {}
    for path, name in package_files(project, False, False):
        if core_owned(name) or name in CHAT_LEAVES_OUT:
            continue
        try:
            info = path.stat()
        except OSError:
            continue                                             # gone while looking; the watcher names a file or folder it cannot reach
        found[name] = [info.st_size, info.st_mtime_ns] + ([file_checksum(path)] if with_hash else [])
    return found


def file_checksum(path):
    """The checksum of a file's bytes (zlib.crc32), or None when it cannot be read."""
    import zlib
    try:
        return zlib.crc32(Path(path).read_bytes())
    except OSError:
        return None


def same_file(held, now, path):
    """True when the file is as the record says: the same size and date, or (same size, new date) the same checksum when the record has one."""
    if held is None or now is None:
        return held == now
    if held[:2] == now[:2]:
        return True
    return len(held) > 2 and held[0] == now[0] and held[2] is not None and file_checksum(path) == held[2]


BY_ADDRESS_KEY = 'chat_by_address'              # Z 2.19.121: in the computer's own record: chat ADDRESS -> {'core', 'files'}: what that conversation was last given. One record per conversation (company and address), never per project
PENDING_SENT = {}                               # memory only (never a file): a ZIP sent to a new chat whose address has no ID yet, held until the page gets its address: (project, helper) -> record


def is_chat_address(url):
    """True when the address is one conversation of its site (its path starts with a thread path: /c/, /app/, /chat/...). A bare address, a login page or a new chat is not."""
    from urllib.parse import urlparse
    path = urlparse(url or '').path
    return bool(path) and any(path.startswith(one) for one in thread_paths(url))


def address_key(url):
    """The address a record is kept under: the conversation, without any ?query or #part."""
    return str(url).split('#')[0].split('?')[0]


def current_chat_address(project, helper=None):
    """The saved chat address of the primary (the ticked chatbot) or of one helper; '' when there is none."""
    if helper:
        return str((helper_record(project, helper) or {}).get('url') or '')
    return next((one['url'] for one in chatbots(project) if one['on']), '')


def drop_old_chat_records(project):
    """Z 2.19.121: the records of the builds before (one per project, one per helper) are dropped: a record belongs to a chat address now, so every chat starts fresh as 'never sent'.
    Returns how many were dropped."""
    dropped = 0
    state = load_state(project)
    if state.pop(CHAT_KEY, None) is not None:
        dropped += 1
        save_state(project, state)
    for one in helpers(project):
        if one.get(CHAT_KEY) is not None:                 # Z 2.19.124.2: only a slot that holds a record counts (an emptied slot counted again at every start)
            update_helper(project, one['id'], **{CHAT_KEY: None})
            dropped += 1
    return dropped


def chat_record(project, helper=None, address=None):
    """What the conversation at `address` was last given: {'core': version text or None, 'files': fingerprints}; None = this address was never sent anything ('never sent': a new chat, a
    login page, any page that is not a conversation). `address` is the page's address; it is the saved chat address when not given. A project with no chat address at all keeps the one
    old slot (it has no page to follow)."""
    where = address if address is not None else current_chat_address(project, helper)
    if not where:
        return (helper_record(project, helper) or {}).get(CHAT_KEY) if helper else load_state(project).get(CHAT_KEY)
    if not is_chat_address(where):
        return None
    return (load_state(project).get(BY_ADDRESS_KEY) or {}).get(address_key(where))


CHAT_HISTORY = 4                                                           # Z 2.19.126.13: how many earlier sent records a chat's record keeps (the common base of a branch ZIP is one of them)


def with_history(before, record):
    """Z 2.19.126.13: `record` (what the chat was just given) carries the records it replaces, newest first, so the ZIP the chat's own work grew from is still known after a later send."""
    if not before or not before.get('files'):
        return record
    earlier = [{'core': before.get('core'), 'files': before['files']}] + list(before.get('history') or [])
    record['history'] = earlier[:CHAT_HISTORY]
    return record


INCOMING_SENT_KEY = 'incoming_sent'                              # the record (this computer's file) that INCOMING_SOURCE.zip was given to a chat once: it is not sent again


def incoming_pending(project):
    """Z 2.20.25.27 (Luis: two bundles, sent separately): True while INCOMING_SOURCE.zip waits in temp and was not given to a chat yet. A project ZIP never carries it (temp is never zipped): it goes as its OWN
    attachment right after the first project ZIP is in the chat."""
    return (clean_path(project) / PREEXISTING_REL).is_file() and not load_state(project).get(INCOMING_SENT_KEY, False)


UNPLACED_FOLDER = 'unplaced files'
UNPLACED_DONE_KEY = 'unplaced_offered'
UNPLACED_KEEP = ('readme', 'start_here', 'license', 'doctrine', '.gitignore', 'run.')      # root names Zygote's layout or the entry point use: never offered


def unplaced_candidates(project):
    """Z 2.20.25.27 (Luis): after the first pull of a project made from dropped code, the loose root files of the old folder that were ticked to stay out of the first ZIP (they sit at the root as they came) and still are there
    are offered for the folder 'unplaced files'. Offered once (the record), never moved by themselves, never the entry point (run.*) or Zygote's own root files. [] = nothing to offer."""
    project = clean_path(project)
    state = load_state(project)
    if not state.get(INCOMING_SENT_KEY, False) or state.get(UNPLACED_DONE_KEY, False):
        return []
    names = sorted(str(one) for one in state.get(HELD_OUT_KEY, []))                  # the loose root files ticked to stay out of the first ZIP were copied to the root as they are
    return [n for n in names if (project / n).is_file() and not n.lower().startswith(UNPLACED_KEEP)]


def move_unplaced(project, names):
    """The ticked names go into the folder 'unplaced files' (made, with the .zignore label, at the root); the offer is recorded as made. Returns how many moved."""
    project = clean_path(project)
    folder = project / UNPLACED_FOLDER
    moved = 0
    if names:
        folder.mkdir(exist_ok=True)
        (folder / ZIGNORE_NAME).write_text('# Files from the old folder that nothing placed: kept out of every ZIP and push.\n', encoding='utf-8')
        for name in names:
            if (project / name).is_file() and not (folder / name).exists():
                (project / name).replace(folder / name)
                moved += 1
    state = load_state(project)
    state[UNPLACED_DONE_KEY] = True
    save_state(project, state)
    return moved


def mark_incoming_sent(project):
    state = load_state(project)
    state[INCOMING_SENT_KEY] = True
    save_state(project, state)


def set_chat_record(project, chat_core, files, helper=None, address=None):
    where = address if address is not None else current_chat_address(project, helper)
    before = chat_record(project, helper, where) if (not where or is_chat_address(where)) else None
    record = with_history(before, {'core': chat_core, 'files': files})
    if not where:
        if helper:
            update_helper(project, helper, **{CHAT_KEY: record})
        else:
            state = load_state(project)
            state[CHAT_KEY] = record
            save_state(project, state)
        return
    if not is_chat_address(where):
        PENDING_SENT[(str(project), helper)] = record                       # a new chat: the record is written when its address gets an ID
        return
    state = load_state(project)
    found = dict(state.get(BY_ADDRESS_KEY) or {})
    found[address_key(where)] = record
    state[BY_ADDRESS_KEY] = found
    save_state(project, state)


def clear_chat_record(project, helper=None, address=None):
    """Z 2.19.126.7 (Reset): forget what the chat at `address` was given: it counts as never sent again. True when a record was removed."""
    where = address if address is not None else current_chat_address(project, helper)
    removed = PENDING_SENT.pop((str(project), helper), None) is not None
    if not where:
        if helper:
            removed = removed or (helper_record(project, helper) or {}).get(CHAT_KEY) is not None
            update_helper(project, helper, **{CHAT_KEY: None})
        else:
            state = load_state(project)
            removed = removed or state.pop(CHAT_KEY, None) is not None
            save_state(project, state)
        return removed
    if not is_chat_address(where):
        return removed
    state = load_state(project)
    found = dict(state.get(BY_ADDRESS_KEY) or {})
    removed = found.pop(address_key(where), None) is not None or removed
    state[BY_ADDRESS_KEY] = found
    save_state(project, state)
    return removed


def adopt_pending_record(project, helper, address):
    """The page of a new chat got its address: what was sent to it is kept under that address. True when a record was written."""
    record = PENDING_SENT.get((str(project), helper))
    if record is None or not is_chat_address(address):
        return False
    del PENDING_SENT[(str(project), helper)]
    set_chat_record(project, record['core'], record['files'], helper, address)
    return True


def record_sent(project, helper=None, address=None):
    """A ZIP of the project as it is now was given to the chat (of the primary, or of one helper) at the page's address."""
    set_chat_record(project, core_version(project), stat_fingerprints(project, True), helper, address)


def record_landed(project, report):
    """A ZIP from the chat was installed: the chat holds what it made. Its core is the one in that ZIP (the old one when the guard kept the project's); a file kept because it is locked
    is left out of the record, so it still shows as a difference."""
    note = report.get('core_kept')
    had_core = any(under(rel, CORE_REL) for rel in report.get('files', []))
    before = chat_record(project)
    if note:
        chat_core = note['zip']
    elif had_core or before is None:
        chat_core = core_version(project)
    else:
        chat_core = before.get('core')
    files = stat_fingerprints(project, True)
    for rel in report.get('kept', []):
        files.pop(rel, None)
    set_chat_record(project, chat_core, files)


def chat_behind(project, helper=None, address=None):
    """How far behind the chat is: {'cold': True when nothing was ever sent, 'core': (what the chat holds, the project's) or None, 'files': names new or changed since the record,
    'gone': names the chat holds that are deleted now (Z 2.19.90: a deleted file is named on its own, never as changed), 'base_missing': True when the chat was sent something but its LAST_SENT.zip is not there}.
    Z 2.19.126.34: what the chat holds comes from the real file (LAST_SENT.zip), never from the note of the send; with no copy the core is NOT guessed from the record: 'core' is None and 'base_missing' says why."""
    record = chat_record(project, helper, address)
    if record is None:
        return {'cold': True, 'core': None, 'files': [], 'gone': [], 'base_missing': False}
    mine = core_version(project)
    held = {name: one for name, one in record.get('files', {}).items() if not never_zipped(name) and not core_owned(name)}      # Z 2.20.25.26: the incoming source is not 'deleted' once it stopped travelling      # Z 2.19.126.44: a file a ZIP never carries (the chatbot clues, old or new) is never 'deleted' because an older record listed it
    now = stat_fingerprints(project)
    changed = sorted(name for name in now if not same_file(held.get(name), now.get(name), Path(project) / name))
    gone = sorted(name for name in held if name not in now)
    copy = last_sent(project, helper)
    if not copy.present():
        return {'cold': False, 'core': None, 'files': changed, 'gone': gone, 'base_missing': True, 'added': [name for name in changed if name not in held]}
    chat_core = copy.core_version()
    return {'cold': False, 'core': (chat_core, mine) if is_newer_core(chat_core, mine) else None, 'files': changed, 'gone': gone, 'base_missing': False, 'added': [name for name in changed if name not in held]}      # Z 2.20.5 (Luis): 'added' = the part of 'files' the chat never held (the bubble names changed, added and deleted apart)


def base_missing(project, helper=None, address=None):
    """Z 2.19.126.34: True when the chat was given a ZIP (there is a record of a send) but its LAST_SENT.zip is not there. Cheap: it reads no project file."""
    return chat_record(project, helper, address) is not None and not last_sent(project, helper).present()


def is_newer_core(held, mine):
    """Z 2.19.126.34: True only when the project's core is NEWER than the one the chat holds (never an offer to go back to an older or the same one). A chat that holds no core, or one that cannot be read
    as a version, is behind when the project has one. Both unreadable: not newer (nothing is offered on a guess)."""
    if not mine:
        return False
    mine_key = version_key(mine)
    if not held:
        return True
    held_key = version_key(held)
    if mine_key is None or held_key is None:
        return held != mine and mine_key is not None
    return mine_key > held_key


def changed_rows(project, helper=None, address=None):
    """Every file the chat is behind in, from the SAME comparison as the Send ZIP count: [(name inside the ZIP, 'changed' | 'new' | 'deleted')], changed and new first, deleted last."""
    record = chat_record(project, helper, address)
    if record is None:
        return []
    held = record.get('files', {})
    behind = chat_behind(project, helper, address)
    changed, gone = ChangedFiles(behind['files'], in_release_cluster, not helper), ChangedFiles(behind['gone'], in_release_cluster, not helper)      # Z 2.19.126.30: a helper's list never names the release cluster
    rows = [(name, 'changed' if name in held else 'new') for name in changed.real] + [(name, 'deleted') for name in gone.real]
    if changed.cluster or gone.cluster:                                            # Z 2.19.126.17: the release cluster is ONE line in View files, never file by file (the bubble says it the same way)
        rows.append((chatbot_texts()['changed_cluster_line'], 'cluster'))
    return rows


def files_phrase(names):
    """The names of the changed files for a sentence: the first ones, then how many more."""
    shown = ', '.join(names[:FILES_LISTED])
    return shown + (f' and {len(names) - FILES_LISTED} more' if len(names) > FILES_LISTED else '')


HELPERS_KEY = 'helpers'                          # in the computer's own record: the helper chats of this project, in the order they were made
HELPER_DEFAULT_NAME = 'Chatbot helper'
PRIMARY_DEFAULT_TAB = 'Main'                     # Z 2.19.103: the main chatbot's own name (its tab reads 'Chatbot Main'); renamed in place like a helper
PRIMARY_CHAT_NAME = 'Primary'                    # Z 2.19.94: the main chat's fixed name in stamps and chat names (never renamable, never the project's name: it is the same in every project)
MUTED_FILL = '#c62828'                                  # the fill of the MUTED word beside Pause/Play while Pause has muted the sound (white words on it; Z 2.19.97)
OPEN_DOT = '#43a047'                                    # the dot in front of an open helper in the right-click Chatbot helpers list (Z 2.19.101)
RED_X = '#d32f2f'                                       # the one red of the small X in front of a destructive menu item (Delete chatbot, Z 2.19.96)
HELPER_LIMIT = 8                                       # helper chats at most (each is a web page): two of each of the four chatbots, and the main makes nine (Luis, Z 2.19.108)


def helpers(project):
    """The saved helper chats of the project: [{'id', 'name', 'url', 'color', 'chat': what it holds, 'handoff': its handoff record}], in creation order. Zygote keeps no conversation."""
    found = load_state(project).get(HELPERS_KEY)
    return [dict(one) for one in found if isinstance(one, dict) and one.get('id')] if isinstance(found, list) else []


def shown_helpers(project):
    """Z 2.19.123: the saved helpers the person has not hidden: they come back at every start (docked, or in their own window)."""
    return [one for one in helpers(project) if not one.get('hidden')]


def helper_record(project, helper_id):
    return next((one for one in helpers(project) if one['id'] == helper_id), None)


def save_helpers(project, items):
    state = load_state(project)
    state[HELPERS_KEY] = items
    save_state(project, state)


def next_helper_name(project):
    """'Chatbot helper 1', 'Chatbot helper 2', ...: the lowest number no saved helper uses (names are unique, Z 2.19.94)."""
    used = {one.get('name') for one in helpers(project)}
    number = 1
    while f'{HELPER_DEFAULT_NAME} {number}' in used:
        number += 1
    return f'{HELPER_DEFAULT_NAME} {number}'


def helper_name_taken(project, name, helper_id=None):
    """True when another saved helper already has this name (case ignored)."""
    wanted = str(name).strip().casefold()
    return any(one.get('name', '').strip().casefold() == wanted for one in helpers(project) if one['id'] != helper_id)


def add_helper(project, url, color=0, name=None):
    """A new helper (its own record, no chat address yet: it opens the chatbot's new-chat page). Returns the record. No name given: the next free 'Chatbot helper N'."""
    one = {'id': uuid.uuid4().hex[:8], 'name': name or next_helper_name(project), 'url': '', 'chatbot': url, 'color': color}
    save_helpers(project, helpers(project) + [one])
    from functional.chat_places import ChatPlaces
    ChatPlaces(project).ensure()                     # Z 2.19.126.47: the new chat's folders are made when the chat is created
    return one


def update_helper(project, helper_id, **changes):
    """Change fields of one helper's record (name, url, color, chat, handoff). A helper that is gone changes nothing."""
    items = helpers(project)
    for one in items:
        if one['id'] == helper_id:
            if 'name' in changes:
                text = str(changes['name']).strip()
                if not text:
                    raise ZygoteError('A helper needs a name.')
                if helper_name_taken(project, text, helper_id):
                    raise ZygoteError(f'Not renamed: another helper is already called "{text}". Each helper has its own name.')
                changes['name'] = text
            one.update(changes)
            save_helpers(project, items)
            return one
    return None


def remove_helper(project, helper_id):
    """Delete only Zygote's record of the helper (the chat stays on the chatbot's site)."""
    save_helpers(project, [one for one in helpers(project) if one['id'] != helper_id])


def new_chat_address(url):
    """The address that opens a NEW chat on the chatbot's site (never the current thread): claude.ai/new, chatgpt.com, gemini's app page; any other site opens at its top page."""
    from urllib.parse import urlparse
    parts = urlparse(url)
    root = f'{parts.scheme}://{parts.netloc}'
    paths = {'claude.ai': '/new', 'gemini.google.com': '/app'}
    return root + paths.get(parts.netloc, '/')


def helper_line(project, helper_id, again=False, behind=None):
    """What a helper is told when its new chat opens: the Send line, and that this is a full send of the project as it is now, local changes included."""
    behind = behind if behind is not None else chat_behind(project, helper_id)
    words = send_words(project, behind, helper_id, again)
    if behind['cold']:
        words = words.replace(chatbot_texts()['cold'], chatbot_texts()['cold'] + ' This is the project as it is NOW on this computer (' + (core_version(project) or 'no core') + '), local changes included: not a clean build.')
    return words


def send_flavor(behind, address, state=None):
    """Z 2.19.124.2: the ONE gate for the word on the push button. A chat with a record is 'push'. A chat with no record is never assumed new on the record alone: the PAGE must say so too
    (`state` from the page parser: 'new_chat' = a fresh page; 'chat' = a page with messages). 'introduce' = no record and the page is fresh; 'ask' = no record, the page holds a conversation and
    its address carries an ID (the chat may already know the project: it is asked); 'quiet' = no record and the page cannot be classified, or holds messages with no ID: nothing is guessed."""
    if not behind['cold']:
        return 'push'
    if state == 'new_chat':
        return 'introduce'
    if state == 'chat' and is_chat_address(address):
        return 'ask'
    return 'quiet'


def card_evidence(versions, project_version):
    """Z 2.19.124.3: what the ZIP cards on the page (this project's own, by name; every version as dotted numbers, read by the page script with separators and case ignored) say about a chat that
    has no send record. None = no card (nothing is known); 'current' = the newest card is the version the project has (or newer); 'behind' = the newest card is older."""
    mine = version_key(project_version)
    keys = [key for key in (version_key(one) for one in (versions or [])) if key is not None]
    if not keys:
        return None
    return 'behind' if mine is not None and max(keys) < mine else 'current'


def behind_from_cards(project, versions):
    """The chat's state when there is no send record but the page shows this project's ZIP cards: the chat has had a ZIP, so it is not cold. {'cold': False, ..., 'card': (newest card, project) or None}."""
    mine = read_version(project)
    kind = card_evidence(versions, mine)
    newest = max(versions, key=lambda one: version_key(one) or ()) if versions else None
    return {'cold': False, 'core': None, 'files': [], 'gone': [], 'card': (newest, mine) if kind == 'behind' else None}


def ask_words(project, helper=None):
    """The line the Ask ZIP press types: the send line for a cold chat with its introduction part replaced by the question (a chat that knows the project answers with its latest ZIP, one that
    does not takes this ZIP as a fresh copy)."""
    texts = chatbot_texts()
    cold = {'cold': True, 'core': None, 'files': [], 'gone': []}                 # the question is always asked as for a chat with no record
    return send_words(project, cold, helper).replace(texts['cold'], texts['ask_line'])


def anything_changed(behind):
    """True when the chat is behind in files (new, changed or deleted)."""
    return bool(behind['files'] or behind.get('gone'))


def send_reason(behind, name='this chat'):
    """Why Send ZIP is lit (the hover's extra line and the toast), or None when the chat is in step."""
    if behind['cold']:
        return 'This chat has not been sent this project yet. Press to send it.'
    if behind.get('card'):
        return chatbot_texts()['push_card_reason'].format(theirs=behind['card'][0], mine=behind['card'][1])      # Z 2.19.124.3: the page's own ZIP cards say the chat is behind
    if behind.get('base_missing'):
        return chatbot_texts()['base_missing_reason'].format(name=name)                                           # Z 2.19.126.34: the chat was sent something but there is no LAST_SENT.zip
    if behind['core'] and anything_changed(behind):
        return "Press to update the chat's core and send it your file changes."
    if behind['core']:
        return "Press to update the chat's core."
    if anything_changed(behind):
        return 'Press to send the chat your file changes.'
    return None


BUBBLE_NAMES = 10                                   # the Send ZIP bubble names at most this many files in each group
NAME_CUT = 36                                       # a longer file name is cut with an ellipsis


def short_name(name):
    """The file's name for the bubble, with its immediate parent folder and a hyphen in front ("notes - OPEN_PINS.md"; a file at the root has nothing in front), so two files of one name can be told apart
    (Z 2.20.25.22, Luis). Cut with an ellipsis when long."""
    parts = str(name).replace('\\', '/').split('/')
    base = parts[-1] if len(parts) < 2 else f'{parts[-2]} - {parts[-1]}'
    return base if len(base) <= NAME_CUT else base[:NAME_CUT - 1] + '\u2026'


def names_lines(names):
    """Up to BUBBLE_NAMES file names as lines, each indented; a line with an ellipsis when there are more."""
    lines = ['  ' + short_name(one) for one in names[:BUBBLE_NAMES]]
    if len(names) > BUBBLE_NAMES:
        lines.append('  \u2026')
    return lines


SEND_FIRST = 'This sends your chatbot a ZIP of the working project.'
SEND_CORE_FIRST = 'Push ZIP gives it the current project.'
SEND_SEE_FILES = 'Right click for options.'
SEND_LEAD = 'PROJECT AND CHATBOT OUT OF SYNC'                  # Z 2.19.95: the first line of the yellow Send ZIP bubble, in capitals


RESOLVER_LOOK_FILE = Path(__file__).resolve().parents[1] / 'data' / 'resolver_look.json'
RELEASE_CLUSTER_FILE = Path(__file__).resolve().parents[1] / 'data' / 'release_cluster.json'


def resolver_look():
    """Z 2.19.126: the colours of the conflict resolver (light grey and white on the dark window), from data\\resolver_look.json. A missing or damaged file is loud."""
    try:
        data = json.loads(RESOLVER_LOOK_FILE.read_text(encoding='utf-8'))
        return {key: str(data[key]) for key in ('text', 'border', 'ring', 'fill', 'scroll_handle', 'scroll_track', 'splitter', 'button_text', 'button_fill')}
    except (OSError, ValueError, KeyError) as error:
        raise ZygoteError(f'The resolver look file {RESOLVER_LOOK_FILE} cannot be read: {error}') from error


RESOLVER_LAYOUT_FILE = Path(__file__).resolve().parents[1] / 'data' / 'resolver_layout.json'


def resolver_layout():
    """Z 2.19.126.7: how the resolver opens: the height of the conflicts half as a part of the contributions half (data/resolver_layout.json, key conflicts_to_contributions; one third = 0.3333). Loud when unreadable."""
    try:
        ratio = float(json.loads(RESOLVER_LAYOUT_FILE.read_text(encoding='utf-8'))['conflicts_to_contributions'])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The resolver layout file {RESOLVER_LAYOUT_FILE} cannot be read: {error}') from error
    if not 0.05 <= ratio <= 20:
        raise ZygoteError(f'The resolver layout ratio {ratio} in {RESOLVER_LAYOUT_FILE} is outside 0.05 to 20.')
    return ratio


def resolver_size():
    """Z 2.19.126.11: the size the resolver opens at (data/resolver_layout.json: open_width, open_height). The dialog keeps it inside the screen. Loud when unreadable."""
    try:
        data = json.loads(RESOLVER_LAYOUT_FILE.read_text(encoding='utf-8'))
        return int(data['open_width']), int(data['open_height'])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The resolver size cannot be read ({RESOLVER_LAYOUT_FILE}): {error}') from error


def resolver_tree_look():
    """Z 2.19.126.13: how the resolver's trees look (data/resolver_layout.json): `tints` = two [r, g, b, alpha] colours that alternate by top-level folder, `expanded` = whether the trees open open. Loud when unreadable."""
    try:
        data = json.loads(RESOLVER_LAYOUT_FILE.read_text(encoding='utf-8'))
        tints = [tuple(int(part) for part in one) for one in data['tints']]
        expanded = data['expanded']
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The resolver tree look cannot be read ({RESOLVER_LAYOUT_FILE}): {error}') from error
    if len(tints) != 2 or any(len(one) != 4 or any(not 0 <= part <= 255 for part in one) for one in tints) or not isinstance(expanded, bool):
        raise ZygoteError(f'{RESOLVER_LAYOUT_FILE}: tints must be two [r, g, b, alpha] lists (0 to 255) and expanded true or false.')
    return tints, expanded


DECLINED_KEY = 'declined'


def request_signature(project, versions):
    """What a declined push request was about: Main's version now and the ZIP versions the chat showed (a different one means Main or the helper moved)."""
    return {'main': read_version(project) or '', 'chat': sorted(str(one) for one in versions or [])}


def decline_request(project, helper, versions):
    """Abort: remember that THIS pair (Main's version, what the chat shows) was declined, so the request does not come back by itself."""
    update_helper(project, helper, **{DECLINED_KEY: request_signature(project, versions)})


def request_declined(project, helper, versions):
    """True while Main and the chat are still exactly where they were when the person aborted."""
    saved = (helper_record(project, helper) or {}).get(DECLINED_KEY)
    return isinstance(saved, dict) and saved == request_signature(project, versions)


def forget_declined(project, helper):
    update_helper(project, helper, **{DECLINED_KEY: None})


def helper_branch_version(project, helper, address=None):
    """Z 2.19.126.17, changed Z 2.19.126.34: the version a helper's branch works from = the version INSIDE its LAST_SENT.zip (the real file, never a note). None when there is no copy."""
    return last_sent(project, helper).version()


def helper_version_lines(name, branch_from, main_on):
    """The two version lines of the bubbles (push and pull) and of the helper's version bar: ONE text source. Data wording."""
    texts = chatbot_texts()
    return [texts['helper_branch_line'].format(name=name, version=branch_from or 'none'), texts['helper_main_line'].format(version=main_on or '?')]


def pull_callout(name, branch_from, main_on):
    """The Pull bubble of a helper (Z 2.19.126.17), laid out like the push bubble: title in capitals, one blank line, both versions, what pressing does, then the helper's changed files.
    The chat's card names no files, so the list cannot be known before the ZIP is pulled: the label stands and a line says so."""
    texts = chatbot_texts()
    return '\n'.join([texts['helper_get_lead'], ''] + helper_version_lines(name, branch_from, main_on) + [texts['helper_get_line'].format(name=name), texts['helper_changed_files_lead'].format(name=name), texts['helper_get_files_note']])


def send_callout(behind, chatbot='this chatbot', helper=False, address=None, state=None, version='', branch_from=None):
    """The words of the Send ZIP bubble while it is yellow (Z 2.19.90): a cold chat gets the INTRODUCE title (Z 2.19.109, the chatbot's name filled in); else the core first when the chat is behind in it
    (CORE NEEDS UPDATING, what the chatbot holds and what the project has), what the button does, then the changed files (the number and up to ten names) and the deleted files the same way, and
    how to see them all. '' when the chat is in step. A helper's bubble (Z 2.19.115) names the push request, which starts the rebase."""
    texts = chatbot_texts()
    if behind['cold']:
        flavor = send_flavor(behind, address, state)
        if flavor == 'quiet':
            return ''                                         # Z 2.19.124.2: the page cannot be classified: no light, no bubble (the log line says why)
        if flavor == 'ask':
            return texts['ask_callout']                       # Z 2.19.124.1: no record, but the page is a conversation with an ID: the chat may know the project, so it is asked
        return texts['never_sent'].format(chatbot=chatbot, chatbot_caps=chatbot.upper())      # a chat that was never sent the project is not "out of sync": it has not got it yet
    gone = behind.get('gone') or []
    lead = texts['helper_lead'].format(name=chatbot.upper()) if helper else SEND_LEAD          # Z 2.19.126.6: a helper's bubble names the helper
    if behind.get('card'):
        return lead + '\n' + chatbot_texts()['push_card_reason'].format(theirs=behind['card'][0], mine=behind['card'][1])
    if behind.get('base_missing'):
        return lead + '\n' + texts['base_missing_push_callout'].format(name=chatbot)                              # Z 2.19.126.34
    if not (behind['core'] or behind['files'] or gone):
        return ''
    lines = [lead, SEND_FIRST]
    if helper:                                                 # the helper's lines: who is out of sync, the versions (what Zygote found), then what pressing does
        branch_line, main_line = helper_version_lines(chatbot, branch_from or (behind['core'][0] if behind['core'] else version), behind['core'][1] if behind['core'] else version)      # Z 2.19.126.17: title, one blank line, both versions
        main_is = behind['core'][1] if behind['core'] else version
        branch_is = branch_from or (behind['core'][0] if behind['core'] else version)
        lines = [lead, '', branch_line, main_line] + ([] if branch_is == main_is else [texts['push_request_line'].format(name=chatbot)])      # Z 2.19.126.27: both on the same version, nothing to merge in words: the sentence is dropped
    if behind['core'] and not helper:
        old, new = behind['core']
        lines = [texts['core_needs_lead'], '  ' + texts['core_held_line'].format(chatbot=chatbot, old=old or 'none'), '  ' + texts['core_mine_line'].format(new=new), SEND_CORE_FIRST if (behind['files'] or gone) else texts['push_core_only_line']]      # Z 2.19.126.28: core only (no project file changed) says so
    added_names = set(behind.get('added') or [])
    shown = ChangedFiles([one for one in behind['files'] if one not in added_names], in_release_cluster, not helper)            # Z 2.19.126.30: a helper's Push request names real files only: the release cluster is rebuilt by the merge
    fresh = ChangedFiles([one for one in behind['files'] if one in added_names], in_release_cluster, not helper)                # Z 2.20.5 (Luis): changed, added and deleted files are listed apart, each with its label
    if shown.any():
        lines.append(texts['changed_files_lead'])
        lines.extend(shown.bubble_lines(names_lines, texts['changed_cluster_line']))
        lines.append(texts['changed_files_total'].format(count=shown.total()))
    if fresh.any():
        lines.append(f"{fresh.total()} file{'' if fresh.total() == 1 else 's'} added:")
        lines.extend(fresh.bubble_lines(names_lines, texts['changed_cluster_line']))
    if gone:
        count = len(gone)
        lines.append(f"{count} file{'' if count == 1 else 's'} deleted:")
        lines.extend(names_lines(gone))
    if behind['files'] or gone:
        lines.append(SEND_SEE_FILES)
        if behind['core']:
            lines.append(texts['core_rides_line'])                               # Z 2.19.126.35: the core rides in the normal push: ONE line at the bottom of the files list says so
    return '\n'.join(lines)


def pins_count(project):
    """How many open items (pins) OPEN_PINS.md holds: the lines that START a pin ('- ' at the left edge). The indented and continuation lines inside a pin are not counted, and neither
    are headings and empty lines (Z 2.19.95: before, every non-empty line counted, 798 lines for 514 pins). None when the project has no such file. The count the Send line tells the chat."""
    path = zpath(project, 'notes', 'OPEN_PINS.md')
    try:
        lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return None
    return sum(1 for line in lines if line.startswith('- '))


def chat_name_words(project, helper=None):
    """The sentences that ask a chatbot to name its chat '<project> --- <one sentence>' (a helper: '<helper name> --- <project> --- <one sentence>') and to stamp the handoffs it writes."""
    texts = chatbot_texts()
    project_name = Path(project).name
    if helper:
        mine = (helper_record(project, helper) or {}).get('name', HELPER_DEFAULT_NAME)
        naming = texts['naming_helper'].replace('{helper}', mine).replace('{project}', project_name)
        stamp = texts['envelope'].replace('{from}', f'{mine} ({project_name})').replace('{for}', f'{PRIMARY_CHAT_NAME} ({project_name})')
    else:
        naming = texts['naming'].replace('{project}', project_name)
        stamp = texts['envelope'].replace('{from}', f'{PRIMARY_CHAT_NAME} ({project_name})').replace('{for}', '<the project that gets it>')
    return f'{naming} {stamp}'


def bootstrap_words(project):
    """The first sentences of every line Send ZIP types: the project's own name, never the word Zygote (a chat takes the first name it reads for its own title)."""
    return chatbot_texts()['bootstrap'].replace('{project}', Path(project).name)


def send_words(project, behind, helper=None, again=False):
    """The line Send ZIP types: the bootstrap, then what is new for the chat (a cold start, the core, the changed files, the deleted files, or nothing), the count of open items in
    OPEN_PINS.md, then the closing sentence."""
    texts = chatbot_texts()
    parts = [bootstrap_words(project), chat_name_words(project, helper)]
    gone = behind.get('gone') or []
    if behind['cold']:
        parts.append(texts['cold'])
        parts.append(existing_code_words(project))               # Z 2.19.126.54: a project made from dropped code says so (nothing when it was not)
    else:
        if behind['core']:
            parts.append(texts['core'].replace('{core}', behind['core'][1] or '?'))
        phrase = ChangedFiles(behind['files'], in_release_cluster, not helper).phrase(files_phrase, texts['changed_cluster_words']) if behind['files'] else ''
        if phrase:
            parts.append(texts['files'].replace('{files}', phrase))
        if gone:
            parts.append(texts['gone'].replace('{gone}', files_phrase(gone)))
        if not behind['core'] and not behind['files'] and not gone:
            parts.append(texts['same'])
    if again:
        parts.append(texts['again'])                      # Z 2.19.123.3: a send the person asked for again says so, so the chat is not confused by a duplicate
    parts.append(texts['return_rule_helper'].format(tag=helper_tag(project, helper)) if helper else texts['return_rule'])                   # Z 2.19.123.3: how the ZIP must come back (its name, the raised version, PULL REQUEST)
    parts.append(commands_words())                                # Z 2.20.25.35: the command words, read from data/zygote_commands.json
    count = pins_count(project)
    if count is not None:
        parts.append(texts['pins'].replace('{count}', str(count)))
    parts.append(texts['closing'])
    return ' '.join(parts)


def private_choice(include_private, include_user, include_credentials):
    """(user goes in, credentials go in): each box on its own, or both together by the older include_private."""
    return (include_private if include_user is None else include_user), (include_private if include_credentials is None else include_credentials)


def dead_chat_folders(project):
    """Z 2.19.126.69: the folders under app_tree/chatbots of a chat that is not alive (not Main, not a saved helper). They never ride in a ZIP: a chat's folder travels only while the chat is attached."""
    top = Path(project) / 'app_tree' / 'chatbots'
    if not top.is_dir():
        return []
    alive = {CHAT_PREFIX + MAIN_CHAT_ID} | {CHAT_PREFIX + one['id'] for one in helpers(project)}
    return [f'app_tree/chatbots/{one.name}' for one in sorted(top.iterdir()) if one.is_dir() and one.name not in alive]


ZIGNORE_NAME = '.zignore'
ZIGNORE_TEXT = ("This file is a label, not a program.\n"
                "A folder that holds a file named .zignore is left out when Zygote sends the project to a chatbot (a push): the folder and everything inside it.\n"
                "It is read only while the ZIP is made; nothing happens because it exists, and Git, Deploy and the workbench are not changed by it.\n"
                "To let the folder go with the project again, delete this file (or use the right-click item 'Allow in chatbot pushes').\n")


def is_zignored(folder):
    """True when the folder holds the .zignore label (Z 2.20.25.13)."""
    return (Path(folder) / ZIGNORE_NAME).is_file()


def set_zignore(project, folder, on):
    """Z 2.20.25.13 (Luis): put the .zignore label in a folder (on) or take it out (off). The project's top folder takes none (it is the project). Returns True when something changed."""
    project, folder = clean_path(project), Path(folder)
    if not folder.is_dir() or folder.resolve() == project.resolve() or project_relative(project, folder) is None:
        raise ZygoteError('The .zignore label goes into a folder inside the project, not the project\'s top folder.')
    label = folder / ZIGNORE_NAME
    if on == label.is_file():
        return False
    if on:
        label.write_text(ZIGNORE_TEXT, encoding='utf-8')
    else:
        label.unlink()
    return True


def package_files(project, include_user, include_credentials, dest=None):
    """The files a ZIP of the project carries, as (path, name inside the ZIP): ONE selection for Make ZIP and for the check whether the last ZIP is stale. Skipped folders are
    never entered (env\\ alone holds thousands of files); the ZIP being written (dest), shortcuts and launchers at the root are left out."""
    project = Path(project)
    skip = list(NEVER_ZIPPED) + dead_chat_folders(project) + ([] if include_user else ['.zygote/user']) + ([] if include_credentials else ['.zygote/credentials'])
    for folder, dirs, files in os.walk(project):
        here = Path(folder).relative_to(project).as_posix()
        prefix = '' if here == '.' else here + '/'
        if here != '.' and ZIGNORE_NAME in files:                    # Z 2.20.25.13 (Luis): a folder that holds .zignore, and all that is inside it, is left out (read only here, while the ZIP is made)
            dirs[:] = []
            continue
        dirs[:] = sorted(d for d in dirs if d != '__pycache__' and not is_profile_folder(prefix + d) and not any(under(prefix + d, name) for name in skip))
        for name in sorted(f for f in files if not is_office_lock(f)):      # Z 2.20.25.18 (Luis): the ~$ lock files Word makes are in no ZIP and no push check (this is the ONE selection)
            path = Path(folder) / name
            if (dest is not None and path.resolve() == dest) or (not prefix and (name.lower().endswith('.lnk') or is_launcher_name(name))):
                continue
            yield path, prefix + name


def make_zip(project, dest, include_private=False, include_user=None, include_credentials=None, top=''):
    """ZIP the project's current state. The repo history, logs, environment and the zip folder are never included;
    .zygote\\user only when include_user (or include_private) is True, .zygote\\credentials only when include_credentials (or include_private) is True;
    shortcuts (.lnk) and the launcher (<project>_Zide.exe, and the older Launch Zygote.exe and Run project.exe) at the root are never included (they hold this computer's paths). `top` puts everything inside ONE
    folder of that name, so that extracting gives a single folder to drag out (a dropped ZIP strips it again). Returns the number of files."""
    include_user, include_credentials = private_choice(include_private, include_user, include_credentials)
    project, dest = Path(project), Path(dest).resolve()
    if not project.is_dir():
        raise ZygoteError(f'Project folder not found: {project}')
    dest.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(dest, 'w', zipfile.ZIP_DEFLATED) as zf:
        for path, rel in package_files(project, include_user, include_credentials, dest):
            zf.write(path, (top + '/' if top else '') + rel)
            count += 1
        carried = (top + '/' if top else '') + ASSETS_CREDITS_REL      # Z 2.20.25.1 (Luis): the ONE credits file sits at the top of app_tree/assets and goes with any picture (an older project may lack it)
        if project.resolve() != ZYGOTE_ROOT and any(one.is_dir() and any(one.glob('*')) for one in (icons_dir(project), png_dir(project), svg_dir(project))) and carried not in zf.namelist() and CREDITS_FILE.is_file():
            zf.write(CREDITS_FILE, carried)
            count += 1
    if Path(dest).parent.resolve() == zip_folder(project).resolve():
        prune_zips(project)                                    # Z 2.20.24 (Luis): the zip folder keeps the last five ZIPs
    return count


# ---- Windows handoffs ------------------------------------------------------------------------------------------
RUN_PLACES = ('app_tree/bat/RUN.bat', '.zygote/bat/RUN.bat', 'bat/RUN.bat', 'RUN.bat')     # Z 2.0 keeps it in .zygote\bat\; older folders have it in bat\ or at the root


def run_bat_in(folder):
    """The RUN.bat of a project folder, as a path relative to it (app_tree\\bat\\RUN.bat first)."""
    for rel in RUN_PLACES:
        if (Path(folder) / rel).is_file():
            return rel
    raise ZygoteError(f'No RUN.bat was found in {folder} (looked in app_tree\\bat\\, bat\\ and the root)')


def run_bat_path():
    """Zygote's own RUN.bat."""
    return ZYGOTE_ROOT / run_bat_in(ZYGOTE_ROOT)


def minimized_window():
    """Start-up information that opens a console minimized, so the batch file's window stays out of the way."""
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = 7                                    # SW_SHOWMINNOACTIVE
    return info


CHATBOT_SWITCH = '--chatbot'                       # the command line message "the Chatbot window was open: open it again" (nothing is written to disk)
USE_ENV_SWITCH = '--use-env'                        # Z 2.19.126.7: the environment of another Zygote (a merged test copy borrows the running one's)
COLOR_SWITCH = '--color'                            # Z 2.19.126.7: the outer color of one run (a test copy takes its helper's color); runtime only, never saved
TITLE_SWITCH = '--title'                            # Z 2.19.126.7: the name in the title of one run ("Dude's Zygote"); runtime only
VERSION_SWITCH = '--version'                        # Z 2.19.126.7: the version in the title of one run (the helper-tagged one); runtime only
LAUNCH = {'title': '', 'version': ''}               # what the command line said for this run (in memory; set by main.py)
OPEN_SWITCH = '--open'                              # Z 2.20.8: open this project at once (never the launcher panel, even for Zygote's own folder)
NEW_PROJECT_SWITCH = '--new-project'                # Z 2.20.8: a blank window whose first thing is the new-project panel (Project > New), never the launcher
UPDATED_SWITCH = '--updated'                        # the command line message "this start follows an update"


def is_legacy_layout(project):
    """True when the project still keeps the app-tree folders (assets, bat, notes ...) inside .zygote, the way Z 2.0 - 2.14 did. Zygote's own folder never is."""
    project = clean_path(project)
    return project != ZYGOTE_ROOT and any((project / DOT / name).is_dir() for name in TREE_FOLDERS)


def core_is_current(project):
    """True when the project's copy of Zygote, the Zygote on the disk and the Zygote running are all the same version, and the folders are where this Zygote
    keeps them: nothing to update."""
    return core_version(project) == installed_version() == RUNNING_VERSION and not is_legacy_layout(project)


def start_zygote(project, updated=False, chatbot=False):
    """Start a Zygote window on a project through RUN.bat (so a changed requirements.txt is honored). One process per call, always from something the person did
    (Restart, a Yes to the update question, a project dropped on Zygote). The caller decides whether this Zygote closes after it.
    updated: adds the switch --updated, a message to the new Zygote (read once at its start, nothing is written to disk) so it says "Update complete".
    With the external console box ticked: `cmd.exe /k` in a visible console that stays open. Otherwise the batch file's window starts minimized and closes itself."""
    if not hasattr(subprocess, 'CREATE_NEW_CONSOLE'):
        raise ZygoteError('Starting a Zygote window needs Windows.')
    bat = str(run_bat_path())
    switch = [OPEN_SWITCH] + ([UPDATED_SWITCH] if updated else []) + ([CHATBOT_SWITCH] if chatbot else [])
    if external_console(project):
        subprocess.Popen(['cmd.exe', '/k', bat, '--project', str(project)] + switch, creationflags=subprocess.CREATE_NEW_CONSOLE)
    else:
        subprocess.Popen([bat, '--project', str(project)] + switch, creationflags=subprocess.CREATE_NEW_CONSOLE, startupinfo=minimized_window())


def start_blank_zygote():
    """Z 2.19.126.53 (pin 1681, approved by Luis 2026-12-07): Project > New starts a whole NEW, empty Zygote (a blank session: its new-project panel opens first) and returns at once. One process per press,
    started only by that button, never by a timer or a retry; it ends by its own red X. It runs on the Python this Zygote runs on (no batch file), from the installed Zygote's own folder, so the panel's
    default place is that folder. No project is passed: a project still opens in one window only."""
    exe = Path(sys.executable)
    windowed = exe.with_name('pythonw.exe')
    program = windowed if windowed.is_file() else exe
    main = ZYGOTE_ROOT / 'app' / 'main.py'
    if not main.is_file():
        raise ZygoteError(f'Zygote cannot start another window: {main} is not there.')
    flags = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    subprocess.Popen([str(program), str(main), NEW_PROJECT_SWITCH], cwd=str(ZYGOTE_ROOT), creationflags=flags, close_fds=True)


ZIDE_SUFFIX = '_ZIDE'                   # Z 2.20.9 (Luis): capital Z I D E, so Parser_MATLAB_ZIDE


def new_project_place(origin):
    """Z 2.20.11 (Luis): where a new project made from dropped items is offered. THE RULE: where the dropped item came from (`origin`, the folder it sits in), UNLESS that place is inside a Zygote project (the one
    hosting the panel, or any other: a project is never made inside a project): then NEXT TO that project. The person can always change it in the panel. One rule for a drop on the panel, a drop on the
    Zygote icon and a stem cell dragged out of a project's downloads."""
    return new_project_base(origin)


def in_use_words(target):
    """Z 2.20.25.25 (Luis): the one sentence for a project folder that cannot be made because the name is in use there."""
    return f'Cannot create the project. The target folder is already in use: {target}'


def folder_peek(folder):
    """Z 2.20.25.25 (Luis): one level of a folder as [(name, bytes, is_folder)], folders first (a folder's size is its whole content), for the Look inside window of the new-project list."""
    rows = []
    for one in sorted(Path(folder).iterdir(), key=lambda path: (not path.is_dir(), path.name.lower())):
        if one.is_dir():
            total = 0
            for base, _dirs, files in os.walk(one):
                for name in files:
                    try:
                        total += (Path(base) / name).stat().st_size
                    except OSError:
                        continue
            rows.append((one.name, total, True))
        else:
            rows.append((one.name, one.stat().st_size, False))
    return rows


def dropped_project_place(folder):
    """A folder dropped on the new-project panel or the Zygote icon. Returns (where the project is made = new_project_place of the folder it sits in, the project's name). The name is the folder's own; when
    that name is taken there (the folder itself, when it sits where the project goes) the project gets `_Zide` added, the pattern the launcher already uses (Parser CPP -> Parser CPP_Zide), so it can never land
    on the dropped folder. Raises when the name with `_Zide` is taken too (the panel shows it and stays open). A file is refused."""
    folder = Path(folder)
    if not folder.is_dir():
        raise ZygoteError(f'{folder} is not a folder: drop a folder here.')
    parent, name = new_project_place(folder.parent), folder.name
    if not (parent / name).exists():
        return parent, name
    name = name + ZIDE_SUFFIX
    if (parent / name).exists():
        raise ZygoteError(in_use_words(parent / name))
    return parent, name


STEMS_FOLDER = 'stems'


def stem_entries():
    """Z 2.20.14 (Luis): the stem cell ZIPs the launcher offers: [(absolute path, own)]. Zygote's own first (the `stems` folder at the top of this Zygote: own=True), then the ones in the `app_tree/stems` folder of
    each recent project. Only files named *_STEM_CELL.zip; a folder that is not there is skipped (nothing is guessed)."""
    found, seen = [], set()
    folders = [(ZYGOTE_ROOT / STEMS_FOLDER, True)] + [(Path(one) / TREE / STEMS_FOLDER, False) for one in recent_projects()]
    for folder, own in folders:
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob('*' + STEM_CELL_MARK + '.zip'), key=lambda one: one.name.lower()):
            key = os.path.normcase(str(path))
            if key not in seen and stem_cell_prefix(path) is not None:
                seen.add(key)
                found.append((str(path), own))
    return found


STEM_CELL_MARK = '_STEM_CELL'                                  # Z 2.20.11 (Luis): the postfix of a stem cell's name, in capitals: Parser_STEM_CELL.zip


def stem_cell_prefix(path):
    """Z 2.20.11 (Luis): a ZIP whose name ends in _STEM_CELL (capitals) is a STEM CELL, undifferentiated: returns what stands in front of it (Parser_STEM_CELL.zip -> "Parser_"), else None. The prefix is only a
    suggestion for the project's name; the person completes or changes it."""
    path = Path(path)
    if path.suffix.lower() != '.zip' or not path.stem.endswith(STEM_CELL_MARK):
        return None
    return path.stem[:-len(STEM_CELL_MARK)] + '_' if path.stem[:-len(STEM_CELL_MARK)] else ''


REVIEW_LIST_MAX = 1000                                          # how many dropped names the review list shows (the count says all of them)


def dropped_listing(paths):
    """Z 2.20.11 (Luis): what a drop holds as (the total file count, the names to show): a file is itself; a folder is every file under it (.git and __pycache__ left out, as hold_existing_code does), shown as
    its path relative to the folder's parent. Only the first REVIEW_LIST_MAX names are kept."""
    names, count = [], 0
    for one in paths:
        one = Path(one)
        if one.is_file():
            count += 1
            if len(names) < REVIEW_LIST_MAX:
                names.append(one.name)
            continue
        for base, dirs, files in os.walk(one):
            dirs[:] = sorted(x for x in dirs if x not in ('.git', '__pycache__'))
            for name in sorted(files):
                count += 1
                if len(names) < REVIEW_LIST_MAX:
                    names.append((Path(base) / name).relative_to(one.parent).as_posix())
    return count, names


# ---- Z 2.19.126.54: setup folder and env folder for every project; the dropped code held as a ZIP -------------------------------------------
PREEXISTING_REL = 'app_tree/temp/INCOMING_SOURCE.zip'          # Z 2.20.25.25 (Luis): the files a project started with, zipped, named INCOMING_SOURCE.zip, in temp beside PREEXISTING_GIT.zip. It is the ONE file of temp a ZIP carries (package_files); he deletes it by hand once the project works
ENV_README = ('# env\n\nThis project\'s OWN Python environment goes here (built by the project\'s setup, on this computer, never committed and never zipped).\n'
              'A project never installs into the environment of the computer it runs on: whatever it needs is installed in this folder.\n')


LAUNCH_FILE = 'Launch_Project.py'                           # Z 2.20.12: the root launch file of a project (blue, never thrown away)


def give_setup(project):
    """The project gets the setup folder of this Zygote (app_tree/OS_setup: setup.py and the per-system folders) where it has none; a file the project has is never replaced. Loud when this Zygote has none. Returns the count of files added."""
    source = ZYGOTE_ROOT / TREE / 'OS_setup'
    if not source.is_dir():
        raise ZygoteError(f'This Zygote has no {source}: the setup folder is a required part of it. Deploy it again with Setup ticked in dependencies.json.')
    target = clean_path(project) / TREE / 'OS_setup'
    added = 0
    master = source / LAUNCH_FILE                              # Z 2.20.12 (Luis): the project's one launch file sits at its ROOT (never replaced where it is), the per-system launchers in app_tree/OS_setup
    if master.is_file() and not (clean_path(project) / LAUNCH_FILE).exists():
        shutil.copyfile(master, clean_path(project) / LAUNCH_FILE)
        added += 1
    for item in sorted(source.rglob('*')):
        if not item.is_file() or '__pycache__' in item.parts or item.suffix.lower() == '.pyc' or item.name == LAUNCH_FILE:
            continue
        out = target / item.relative_to(source)
        if out.exists():
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(item, out)
        added += 1
    if master.is_file():                                       # Z 2.20.25.6 (Luis): the setup/ scripts run THIS stock copy, so it is Zygote's and follows every core update (the root launch file stays the person's, never replaced)
        stock = target / LAUNCH_FILE
        if not stock.is_file() or stock.read_bytes() != master.read_bytes():
            stock.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(master, stock)
            added += 1
    return added + give_setup_scripts(project)


PROJECT_SETUP_SOURCE = zpath(ZYGOTE_ROOT, 'assets', 'project_setup')      # Z 2.20.25.4: the three scripts every project carries at its root, in setup/ (they run the project's Launch_Project.py)


def give_setup_scripts(project):
    """Z 2.20.25.4 (Luis: every project MUST have a way to set itself up): the project's root setup/ folder gets Win11_setup.bat, Linux_setup.sh and MacOS_setup.command; Z 2.20.25.6: a copy that differs from
    Zygote's is written again (they are Zygote's stock scripts, they run app_tree/OS_setup/Launch_Project.py). Loud when this Zygote has no scripts to give. Returns the count of files added."""
    names = ('Win11_setup.bat', 'Linux_setup.sh', 'MacOS_setup.command')      # Z 2.20.25.6: stock files of Zygote, written again when they differ (they hold no choice of the person's)
    missing = [name for name in names if not (PROJECT_SETUP_SOURCE / name).is_file()]
    if missing:
        raise ZygoteError(f'This Zygote cannot give a project its setup scripts: {", ".join(missing)} missing from {PROJECT_SETUP_SOURCE}.')
    target = clean_path(project) / 'setup'
    added = 0
    for name in names:
        if (target / name).is_file() and (target / name).read_bytes() == (PROJECT_SETUP_SOURCE / name).read_bytes():
            continue
        target.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PROJECT_SETUP_SOURCE / name, target / name)
        if os.name != 'nt' and not name.endswith('.bat'):
            (target / name).chmod(0o755)
        added += 1
    return added


def give_project_env(project):
    """The project's own environment folder (app_tree/env), made with a README when it is not there. Its contents are never touched. Returns True when made."""
    folder = clean_path(project) / TREE / 'env'
    if folder.is_dir():
        return False
    folder.mkdir(parents=True)
    (folder / 'README.md').write_text(ENV_README, encoding='utf-8')
    return True


def hold_existing_code(project, folder, keep_out=()):
    """A folder dropped on the new-project panel: its files are zipped into the project (INCOMING_SOURCE.zip, in temp) to be sent with the first ZIP. .git and __pycache__ are left out. Loud when the folder is not one or is empty. Returns the file count."""
    if isinstance(folder, (list, tuple)):                      # Z 2.19.126.87: loose files dropped on the panel
        return hold_loose_files(project, folder)
    folder = Path(folder)
    if not folder.is_dir():
        raise ZygoteError(f'{folder} is not a folder: the code to hold is a folder.')
    out = clean_path(project) / PREEXISTING_REL
    out.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    left_out = set(keep_out)                                   # Z 2.20.25.24 (Luis): root folders ticked as too big for the chat: not in this ZIP (keep_out_folders brings them into the project whole)
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
        for base, dirs, names in os.walk(folder):
            skipped = ('.git', '__pycache__') + (tuple(left_out) if Path(base) == folder else ())
            dirs[:] = sorted(one for one in dirs if one not in skipped)
            for name in sorted(one for one in names if not (Path(base) == folder and one in left_out)):     # Z 2.20.25.25 (Luis): a ticked loose root file is out of this ZIP too
                path = Path(base) / name
                zf.write(path, path.relative_to(folder).as_posix())
                count += 1
    if not count:
        out.unlink()
        raise ZygoteError(f'{folder} has no files: there is no code to hold.')
    hold_git_folder(project, folder)                           # Z 2.20.25.23 (Luis): its .git is zipped by itself into temp, never sent to the chat
    return count


BIG_FOLDER_BYTES = 300 * 1024 * 1024                           # Z 2.20.25.24 (Luis): a root folder of a dropped project this big or bigger is pre-ticked as "keep out of the chat"


def size_words(size):
    """A size for a person: 7.2 GB, 310 MB, 12 KB, 0 B."""
    size = float(size)
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if size < 1024 or unit == 'TB':
            return f'{int(size)} B' if unit == 'B' else f'{size:.1f} {unit}'
        size /= 1024


def root_folder_sizes(folder):
    """Z 2.20.25.24 (Luis): the folders at the top of a dropped folder with their total size in bytes, the biggest first, as [(name, bytes)]. .git and __pycache__ are not listed (the .git is kept apart). A file
    that cannot be read counts nothing (the person is told the size is a floor by the caller only when it matters)."""
    folder = Path(folder)
    found = []
    for one in sorted(folder.iterdir()):
        if not one.is_dir() or one.name in ('.git', '__pycache__'):
            continue
        total = 0
        for base, dirs, files in os.walk(one):
            dirs[:] = [x for x in dirs if x != '__pycache__']
            for name in files:
                try:
                    total += (Path(base) / name).stat().st_size
                except OSError:
                    continue
        found.append((one.name, total))
    return sorted(found, key=lambda row: (-row[1], row[0].lower()))


def root_loose_files(folder):
    """Z 2.20.25.25 (Luis): the loose files at the top of a dropped folder with their size in bytes, by name, as [(name, bytes)]. Nothing deeper is listed (the folders above carry their sizes). A file that cannot be read counts 0."""
    found = []
    for one in sorted(Path(folder).iterdir(), key=lambda path: path.name.lower()):
        if one.is_file():
            try:
                found.append((one.name, one.stat().st_size))
            except OSError:
                found.append((one.name, 0))
    return found


def keep_out_folders(project, folder, names):
    """Z 2.20.25.24 (Luis): root folders of a dropped project ticked as too big for the chat. Each is COPIED whole into the project under its own name (the code still needs its data, and the workbench shows it), gets the
    .zignore label at its top (so no chatbot push carries it) and a line `/<name>/` in the project's .gitignore when that line is missing (so Git and Zygote skip the same files, whether a repo is hooked up now or later).
    A name that is not a folder at the top of the dropped one is refused loudly. Returns the names done."""
    project, folder = clean_path(project), Path(folder)
    done = []
    for name in names:
        source = folder / name
        if Path(name).name != name or name in ('.git', '__pycache__', '') or not (source.is_dir() or source.is_file()):
            raise ZygoteError(f'{name} is not a folder or a file at the top of {folder}: it cannot be kept out of the chat.')
        target = project / name
        if target.exists():
            raise ZygoteError(f'{target} is there already: {name} cannot be copied into the project.')
        if source.is_file():                                   # Z 2.20.25.25 (Luis): a ticked loose root file: out of INCOMING_SOURCE.zip, copied into the project root as it is (a file has no .zignore label)
            shutil.copy2(source, target)
            continue
        shutil.copytree(source, target, ignore=shutil.ignore_patterns('__pycache__'))
        set_zignore(project, target, True)
        done.append(name)
    ignore = project / '.gitignore'
    if done and ignore.is_file():
        have = [line.strip() for line in ignore.read_text(encoding='utf-8').splitlines()]
        missing = [f'/{name}/' for name in done if f'/{name}/' not in have and f'{name}/' not in have and f'/{name}' not in have and name not in have]
        if missing:
            text = ignore.read_text(encoding='utf-8')
            ignore.write_text(text + ('' if text.endswith('\n') or not text else '\n') + '# Too big for the chat: kept in the project, never sent (each folder also holds .zignore).\n' + '\n'.join(missing) + '\n', encoding='utf-8')
    return done


HELD_OUT_KEY = 'held_out'                                      # Z 2.20.25.25: the names ticked to stay out of the first ZIP (folders and loose files), told to the chat in the intro
GIT_ZIP_NAME = 'git.zip'                                        # Z 2.20.25.29 (Luis): named git.zip so it can be found by hand in temp; a project made before keeps PREEXISTING_GIT.zip and both are found
OLD_GIT_ZIP_NAME = 'PREEXISTING_GIT.zip'
HELD_GIT_KEY = 'held_git'                                      # the record (this computer's file) that a dropped folder's .git waits zipped in temp: the offer follows the RECORD, never the mere presence of a file


def hold_git_folder(project, folder):
    """Z 2.20.25.23 (Luis): a dropped folder that holds a .git folder: it is zipped by itself into the project's temp (PREEXISTING_GIT.zip, names start with `.git/`), checked by reading the ZIP back against the
    disk (file count, bad member), recorded, and NEVER sent to the chat. The dropped original is only read. Returns the file count (0 = the folder had no .git)."""
    git = Path(folder) / '.git'
    if not git.is_dir():
        return 0
    out = clean_path(project) / temp_rel(project) / GIT_ZIP_NAME
    out.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_STORED) as zf:      # stored: a git folder is already packed, and a 140 MB folder is not recompressed
        for base, dirs, names in os.walk(git):
            dirs.sort()
            for name in sorted(names):
                path = Path(base) / name
                zf.write(path, path.relative_to(folder).as_posix())
                count += 1
    with zipfile.ZipFile(out) as zf:
        bad = zf.testzip()
        if bad is not None or len(zf.namelist()) != count:
            out.unlink()
            raise ZygoteError(f'The .git folder of {folder} could not be kept: its ZIP did not read back right ({bad or "member count differs"}). Nothing was kept.')
    state = load_state(project)
    state[HELD_GIT_KEY] = {'rel': out.relative_to(clean_path(project)).as_posix(), 'count': count}
    save_state(project, state)
    return count


def held_git(project):
    """The record of a waiting Git ZIP as {'path': Path, 'count': n}, or None. A record whose ZIP is gone is forgotten and LOUD (a ZygoteError the caller says), never silently ignored."""
    record = load_state(project).get(HELD_GIT_KEY)
    if not isinstance(record, dict) or not record.get('rel'):
        return None
    path = clean_path(project) / str(record['rel'])
    if not path.is_file():
        forget_held_git(project)
        raise ZygoteError(f'The Git ZIP of the dropped project is gone from {path}: there is nothing to set up Git with.')
    return {'path': path, 'count': int(record.get('count', 0))}


def forget_held_git(project):
    state = load_state(project)
    if HELD_GIT_KEY in state:
        del state[HELD_GIT_KEY]
        save_state(project, state)


def waiting_git_zip(project):
    """The Git ZIP that waits in the project's temp (git.zip, or the older PREEXISTING_GIT.zip), or None. It only lights the Git menu item: nothing happens until the item is pressed."""
    folder = clean_path(project) / temp_rel(project)
    return next((folder / name for name in (GIT_ZIP_NAME, OLD_GIT_ZIP_NAME) if (folder / name).is_file()), None)


def restore_git_zip(project, path, expected=None):
    """Inflate a Git ZIP (names start with `.git/`) into the project as `.git`: only into a project that has no .git yet (otherwise loud, nothing changed). Inflated beside it first, the member count checked
    (against `expected` when known, else only that the ZIP gave files), then renamed into place. Names that leave the .git folder are refused. The ZIP itself is NOT deleted here. Returns the file count."""
    path = Path(path)
    target = clean_path(project) / '.git'
    if target.exists():
        raise ZygoteError(f'This project has a .git folder already: nothing was changed. The Git ZIP stays in temp at {path}.')
    staging = clean_path(project) / '.git.new'
    shutil.rmtree(staging, ignore_errors=True)
    count = 0
    try:
        with zipfile.ZipFile(path) as zf:
            for info in zf.infolist():
                parts = Path(info.filename).parts
                if not parts or parts[0] != '.git' or '..' in parts or Path(info.filename).is_absolute():
                    raise ZygoteError(f'The Git ZIP holds a name outside .git ({info.filename}): nothing was set up.')
                if info.is_dir():
                    continue
                destination = staging.joinpath(*parts[1:])
                destination.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as source, open(destination, 'wb') as written:
                    shutil.copyfileobj(source, written)
                count += 1
        if count == 0 or (expected is not None and count != expected):
            raise ZygoteError(f'The Git ZIP gave {count} files{"" if expected is None else f", {expected} were kept"}: nothing was set up.')
        staging.rename(target)
    except (OSError, zipfile.BadZipFile) as error:
        shutil.rmtree(staging, ignore_errors=True)
        raise ZygoteError(f'Git could not be set up: {error}. The Git ZIP stays in temp at {path}.') from error
    except ZygoteError:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return count


def restore_held_git(project):
    """Inflate the recorded Git ZIP into the project as `.git` (see restore_git_zip); only then the ZIP is deleted and the record forgotten. Returns the file count."""
    held = held_git(project)
    if held is None:
        raise ZygoteError('No Git ZIP is waiting.')
    count = restore_git_zip(project, held['path'], held['count'])
    held['path'].unlink()
    forget_held_git(project)
    return count


def delete_held_git(project):
    """The person said delete: the Git ZIP and its record go."""
    held = held_git(project)
    if held is not None:
        held['path'].unlink()
    forget_held_git(project)


def hold_loose_files(project, files):
    """Z 2.19.126.87: files dropped one by one are zipped as INCOMING_SOURCE.zip like a folder (names only, no folders). Loud when one is not a file."""
    out = clean_path(project) / PREEXISTING_REL
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zf:
        for one in files:
            path = Path(one)
            if not path.is_file():
                raise ZygoteError(f'{path} is not a file.')
            zf.write(path, path.name)
    return len(files)


def dropped_files_place(files):
    """Z 2.19.126.87 (Luis): loose files dropped on the new-project panel. Returns (where the project is made = new_project_place of the folder the first file sits in, a name from the FIRST file's own name
    without its ending; a stem cell ZIP gives its prefix instead, Z 2.20.11); `_Zide` is added when that name is taken there). The person sees the name and may change it."""
    first = Path(files[0])
    if not first.is_file():
        raise ZygoteError(f'{first} is not a file.')
    parent = new_project_place(first.parent)
    prefix = stem_cell_prefix(first)
    if prefix is not None:
        return parent, prefix                                   # undifferentiated: the panel asks for the rest of the name (it may be taken only once it is complete)
    name = first.stem or first.name
    if (parent / name).exists():
        name += ZIDE_SUFFIX
    if (parent / name).exists():
        raise ZygoteError(f'{name} is taken too, next to the file you dropped. Type another project name.')
    return parent, name


def existing_code_words(project):
    """The words that go with the first ZIP of a project made from dropped code (empty when it was not)."""
    if not (clean_path(project) / PREEXISTING_REL).is_file():
        return ''
    texts = chatbot_texts()
    left_out = [str(one) for one in load_state(project).get(HELD_OUT_KEY, [])]
    return texts['existing_code_line'] + (' ' + texts['existing_code_left_out'].format(names=', '.join(left_out)) if left_out else '')


def restart_zygote(project, updated=False, chatbot=False):
    """Start a new Zygote on the same project; the caller closes this Zygote right after. Only ever called from a button (Restart, or Yes in the update question)."""
    start_zygote(project, updated, chatbot)


def external_console(project):
    """Show external console output (sticky: kept on this computer in the project's .zygote\\user\\zygote.json). Off by default: every run goes to the
    Console tab inside Zygote. On: a run opens its own console window that stays open after the program ends. False when no project is open."""
    return bool(project) and bool(load_state(project).get('external_console', False))


def set_external_console(project, on):
    state = load_state(project)
    state['external_console'] = bool(on)
    save_state(project, state)


def ui_picture(name):
    """The path of one of Zygote's own pictures. Raises (loudly) when the file is missing."""
    path = UI_PICTURES / name
    if not path.is_file():
        raise ZygoteError(f'The picture {name} is missing from {UI_PICTURES}. Unpack the build ZIP again.')
    return path


EXTERNAL_TERMINALS = (('x-terminal-emulator', ['-e']), ('gnome-terminal', ['--']), ('konsole', ['-e']), ('xterm', ['-e']))     # Linux: the first one found


def external_console_command(words):
    """The words that open a console window for a program and keep it open after it ends: Windows `cmd.exe /k <program>`; Linux the system's
    terminal with a shell that waits for Enter. None when this system has no terminal Zygote knows."""
    if hasattr(subprocess, 'CREATE_NEW_CONSOLE'):
        return ['cmd.exe', '/k'] + [str(word) for word in words]
    import shlex
    for name, flag in EXTERNAL_TERMINALS:
        found = shutil.which(name)
        if found:
            wait = shlex.join(str(word) for word in words) + '; printf "\\nPress Enter to close "; read _'
            return [found] + flag + ['sh', '-c', wait]
    return None


def open_external_console(words, folder):
    """Start a program in an external console window that stays open (one process, from a button). Returns the command text, or None when
    there is no terminal to use (the caller then runs it in the Console tab)."""
    command = external_console_command(words)
    if command is None:
        return None
    flags = subprocess.CREATE_NEW_CONSOLE if hasattr(subprocess, 'CREATE_NEW_CONSOLE') else 0
    subprocess.Popen(command, cwd=str(folder), creationflags=flags)
    return ' '.join(command)


def default_entry(project):
    """What Run starts when no entry point is typed: the project's own RUN.bat (path relative to the project), or '' when there is none or it is the placeholder."""
    try:
        rel = run_bat_in(project)
    except ZygoteError:
        return ''
    return '' if (Path(project) / rel).read_bytes() == (BASELINE / 'bat' / 'RUN.bat').read_bytes() else rel


LAYOUT_BARS = ('left', 'panes', 'rows')                 # the three drag bars of the window: between the trees, between trees and icons, above the bottom panel


def check_layout(layout):
    """The saved bar positions: {bar name: [two or more whole numbers, 0 or more]}. Raises ZygoteError for anything else (no silent default)."""
    if not isinstance(layout, dict):
        raise ZygoteError('The saved window layout is not a table of bar positions.')
    for name, sizes in layout.items():
        if name not in LAYOUT_BARS:
            raise ZygoteError(f'The saved window layout has an unknown bar: {name!r}.')
        if not (isinstance(sizes, list) and len(sizes) >= 2 and all(isinstance(n, int) and not isinstance(n, bool) and n >= 0 for n in sizes)):
            raise ZygoteError(f'The saved position of the {name} bar is wrong: {sizes!r}.')
    return layout


def window_layout(project):
    """Where this project's drag bars were left (kept in the project's .zygote\\user\\zygote.json). {} when none were saved yet."""
    return check_layout(load_state(project).get('layout', {})) if project else {}


def set_window_layout(project, layout):
    """Remember the bar positions for this project. A project folder that is gone has nowhere to keep them: nothing is written."""
    check_layout(layout)
    if not Path(project).is_dir() or load_state(project).get('layout') == layout:
        return False
    state = load_state(project)
    state['layout'] = layout
    save_state(project, state)
    return True


WINDOW_KEYS = ('x', 'y', 'w', 'h')


def check_window(window):
    """The saved place of the window: {x, y, w, h: whole numbers (w, h > 0), maximized: true/false}. Raises ZygoteError for anything else."""
    if not (isinstance(window, dict) and set(window) == set(WINDOW_KEYS) | {'maximized'}):
        raise ZygoteError(f'The saved window place is wrong: {window!r}.')
    for key in WINDOW_KEYS:
        value = window[key]
        if not isinstance(value, int) or isinstance(value, bool) or (key in ('w', 'h') and value <= 0):
            raise ZygoteError(f'The saved window place has a wrong {key}: {value!r}.')
    if not isinstance(window['maximized'], bool):
        raise ZygoteError(f'The saved window place has a wrong maximized: {window["maximized"]!r}.')
    return window


def window_place(project):
    """Where this project's window was left (position, size, maximized), or None when it was never saved."""
    saved = load_state(project).get('window') if project else None
    return None if saved is None else check_window(saved)


ZOOM_PANELS = ('computer', 'tree', 'icons', 'details', 'log', 'console', 'chat')


def zoom_levels(project):
    """The text size of each zoomable panel, as it was left ({} when none was kept). Raises when the record is not a size per panel."""
    found = load_state(project).get('zoom', {})
    if not isinstance(found, dict) or not all(key in ZOOM_PANELS and isinstance(size, (int, float)) and not isinstance(size, bool) and size > 0 for key, size in found.items()):
        raise ZygoteError(f'The zoom record in {state_path(project)} is not a text size for each of: {", ".join(ZOOM_PANELS)}.')
    return found


def workbench_place(project):
    """Z 2.20.25.19 (Luis): where the window was left besides the drag bars: {'folder': the workbench folder shown, as a path inside the project ('' = the root), 'raised': the bottom drag bar was raised}. Raises ZygoteError for a wrong record."""
    found = load_state(project).get('workbench_place', {'folder': '', 'raised': False})
    if not (isinstance(found, dict) and set(found) == {'folder', 'raised'} and isinstance(found['folder'], str) and isinstance(found['raised'], bool)):
        raise ZygoteError(f'The saved workbench place in {state_path(project)} is wrong: {found!r}.')
    return found


def set_workbench_place(project, folder, raised):
    """Keep the workbench folder (a path inside the project, '' for the root) and whether the bottom bar is raised. A project folder that is gone has nowhere to keep it: nothing is written."""
    if not Path(project).is_dir():
        return False
    place = {'folder': folder, 'raised': bool(raised)}
    state = load_state(project)
    if state.get('workbench_place') == place:
        return False
    state['workbench_place'] = place
    save_state(project, state)
    return True


def set_zoom_levels(project, levels):
    """Keep the text size of each zoomable panel for this project. A project folder that is gone has nowhere to keep it: nothing is written."""
    if not Path(project).is_dir():
        return False
    state = load_state(project)
    if state.get('zoom') == levels:
        return False
    state['zoom'] = dict(levels)
    save_state(project, state)
    return True


def allow_adding(project):
    """Zygote's own switch: files may be added to Zygote itself by dropping them (off by default; kept on this computer)."""
    return bool(load_state(project).get('allow_adding', False))


def set_allow_adding(project, on):
    state = load_state(project)
    state['allow_adding'] = bool(on)
    save_state(project, state)


def set_window_place(project, window):
    """Remember the window place for this project. A project folder that is gone has nowhere to keep it: nothing is written."""
    check_window(window)
    if not Path(project).is_dir() or load_state(project).get('window') == window:
        return False
    state = load_state(project)
    state['window'] = window
    save_state(project, state)
    return True


# ---- Shell tabs (the Console panel: one tab per shell; names and colors are kept per project, the shells themselves never are) ------------
SHELL_LIMIT = 5                                        # shell tabs open at most; five for now, to be tuned by use (Luis, Z 2.19.94)
TAB_COLOR_COUNT = 8                                    # the colors chosen in turn (a ninth, black, only by hand); a project saved with more shells than SHELL_LIMIT still opens
TAB_COLORS = (                                         # (background, text): a pair for each possible shell and one more (black), each readable (contrast >= 4.5)
    ('#1b5e20', '#ffffff'), ('#0d2a5c', '#ffffff'), ('#6d1a2e', '#ffffff'), ('#6a1b9a', '#ffffff'),
    ('#00695c', '#ffffff'), ('#f9a825', '#000000'), ('#c62828', '#ffffff'), ('#cfd8dc', '#000000'), ('#000000', '#ffffff'),
    ('#bf360c', '#ffffff'), ('#4a148c', '#ffffff'), ('#37474f', '#ffffff'))      # Z 2.19.101: dark orange, dark purple, charcoal after black: the first nine keep their numbers (saved tabs hold numbers)
BAR_BUTTON_MARGIN = 6                                  # Z 2.19.110: the space left and right of the words of a bar button: about one letter's width at most (theme.py, tool_row.py)
CHATBAR_GREY = '#d0d0d0'                               # the grey of the chatbot's bar (theme.py) and of the primary chatbot's tab
CHATBAR_TEXT = '#000000'
PRIMARY_TAB = 'primary'                                # the tab data of the primary chatbot's tab (shells and helpers carry a color number)
TAB_COLOR_NAMES = ('Forest green', 'Navy', 'Burgundy', 'Purple', 'Teal', 'Amber', 'Red', 'Grey', 'Black', 'Dark orange', 'Dark purple', 'Charcoal')
HELPER_COLORS = (0, 1, 2, 3, 4, 9, 10, 8, 11)           # Z 2.19.101: the colors a chatbot helper can have, in the order they are given out: only dark ones (nothing bright), numbers of TAB_COLORS
CHAT_TAB_LINE = '#9e9e9e'                               # Z 2.19.101: the line under a chatbot tab that is not selected (the theme is dark: a black line vanished)


def relative_light(color):
    """How light a '#rrggbb' color is, 0 (black) to 1 (white), by the WCAG formula."""
    parts = []
    for at in (1, 3, 5):
        value = int(color[at:at + 2], 16) / 255
        parts.append(value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4)
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast_ratio(first, second):
    """WCAG contrast of two '#rrggbb' colors: 1 (none) to 21 (black on white)."""
    high, low = sorted((relative_light(first), relative_light(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def next_tab_color(used):
    """The index of the first color pair no open shell uses (the least used one when all eight are taken; black is only chosen by hand)."""
    counts = [list(used).count(at) for at in range(TAB_COLOR_COUNT)]
    return counts.index(min(counts))


def free_tab_colors(palette, taken, own=None):
    """Z 2.19.101: ONE rule for every color menu (the tab's right-click Color, the Chatbot settings swatch): the colors of `palette` that no OTHER tab of the same kind has, in the palette's order.
    A color taken by another is not listed (the list is shorter); the tab's own color stays on its list."""
    return [at for at in palette if at not in taken or at == own]


def next_helper_color(used):
    """The first helper color nobody uses (HELPER_COLORS order); when all are used the least used one. Never a bright color."""
    counts = [list(used).count(at) for at in HELPER_COLORS]
    return HELPER_COLORS[counts.index(min(counts))]


def check_helper_room(count):
    """Z 2.19.101: the ONE check of the helper limit, used by every way a helper is made (the primary's New helper chatbot, the plus of Chatbot settings). `count` = helpers there are now."""
    if count >= HELPER_LIMIT:
        raise ZygoteError(f'{HELPER_LIMIT} helper chats is the most: hide or delete one first.')


def check_shell_tabs(shells):
    """The saved shell tabs: a list of up to TAB_COLOR_COUNT of {name: text, color: index of a color pair}. Raises ZygoteError for anything else."""
    if not isinstance(shells, list) or len(shells) > TAB_COLOR_COUNT:
        raise ZygoteError(f'The saved shell tabs are wrong: {shells!r}.')
    for shell in shells:
        if not (isinstance(shell, dict) and set(shell) == {'name', 'color'} and isinstance(shell['name'], str) and shell['name'].strip()
                and isinstance(shell['color'], int) and not isinstance(shell['color'], bool) and 0 <= shell['color'] < len(TAB_COLORS)):
            raise ZygoteError(f'A saved shell tab is wrong: {shell!r}.')
    return shells


def shell_tabs(project):
    """The shell tabs this project had when it was left (names and colors, in order). [] when there were none."""
    return check_shell_tabs(load_state(project).get('shells', [])) if project else []


def set_shell_tabs(project, shells):
    """Remember the shell tabs for this project. A project folder that is gone has nowhere to keep them: nothing is written."""
    check_shell_tabs(shells)
    if not Path(project).is_dir() or load_state(project).get('shells', []) == shells:
        return False
    state = load_state(project)
    state['shells'] = shells
    save_state(project, state)
    return True


MCP_PANEL_KEY = 'mcp_panel'


def mcp_panel_place(project):
    """Z 2.19.126.71: where the MCP controls panel was left (the top left corner, screen pixels): (x, y), or None when it was never moved (it then opens under the Commit button). Kept on this computer."""
    found = load_state(project).get(MCP_PANEL_KEY) if project else None
    if isinstance(found, dict) and all(isinstance(found.get(key), int) and not isinstance(found.get(key), bool) for key in ('x', 'y')):
        return found['x'], found['y']
    return None


def set_mcp_panel_place(project, x, y):
    """Remember the place of the MCP controls panel. A project folder that is gone has nowhere to keep it: nothing is written."""
    if not Path(project).is_dir() or mcp_panel_place(project) == (x, y):
        return False
    state = load_state(project)
    state[MCP_PANEL_KEY] = {'x': int(x), 'y': int(y)}
    save_state(project, state)
    return True


def run_mode(project):
    """Which set of run settings Run uses: 'debug' or 'runtime' (chosen with the Debug / Runtime buttons of Project settings, kept per project).
    This is NOT the external console box: the two are separate settings."""
    mode = load_state(project).get('mode', 'runtime') if project else 'runtime'
    return check_mode(mode)


def set_run_mode(project, mode):
    state = load_state(project)
    state['mode'] = check_mode(mode)
    save_state(project, state)


def debug_command(path):
    """What Debug mode runs for a launcher: cmd.exe /k <the .bat>, so its window stays open after it ends and the output can be read."""
    return ['cmd.exe', '/k', str(path)]


def launch(project, name, debug=False):
    """Hand project\\<name> to Windows (a .bat opens its own console window; a folder opens in Explorer).
    One process per press of a button; Zygote does not track or stop it.
    With debug=True a .bat runs as `cmd.exe /k <bat>` in a new console, which stays open when the .bat ends. Returns the command text (debug) or None."""
    path = Path(project) / name
    if not path.exists():
        raise ZygoteError(f'{name} not found in {project}')
    if debug and path.suffix.lower() in ('.bat', '.cmd'):
        if not hasattr(subprocess, 'CREATE_NEW_CONSOLE'):
            raise ZygoteError('Debug mode starts launchers in a console window; that needs Windows.')
        command = debug_command(path)
        subprocess.Popen(command, cwd=str(project), creationflags=subprocess.CREATE_NEW_CONSOLE)
        return ' '.join(command)
    open_path(path)
    return None


def tool_version():
    """The version of the Zygote program that is running: first line of .zygote\\VERSION.txt in Zygote's own folder (never the open project's)."""
    path = ZYGOTE_ROOT / DOT / 'VERSION.txt'
    lines = path.read_text(encoding='utf-8').strip().splitlines() if path.is_file() else []
    return lines[0].strip() if lines else '?'


RUNNING_VERSION = tool_version()                    # the version this Zygote started with: its code is in memory, whatever the disk says now


def restart_pending():
    """True when the files on disk are another version than the program running (a new ZIP was dropped on Zygote while it runs)."""
    return tool_version() != RUNNING_VERSION


def header_title(name, since_text):
    """Z 2.20.25.13 (Luis, header compression): the title bar of a project window is the project's name, a dash and the last change: no Zygote name, no Zygote version (the core mark in the header says it).
    A test copy that names itself (LAUNCH) keeps its own title for this run."""
    if LAUNCH['title']:
        return f"{LAUNCH['title']} {LAUNCH['version']}".strip()
    return f'{name} - {since_text}'


def running_title():
    """'Zygote Z_2.14.4', and when the disk holds another version: 'Zygote Z_2.14.4 (disk has Z_2.14.5: restart)'."""
    if LAUNCH['title']:
        return f"{LAUNCH['title']} {LAUNCH['version']}".strip()                  # Z 2.19.126.7: a test copy names itself ("Dude's Zygote Z_2.19.126.6_Dude.1"), this run only
    return f'Zygote {RUNNING_VERSION}' + (f' (disk has {tool_version()}: restart)' if restart_pending() else '')


def restart_needed_for(project):
    """Z 2.20.3 (Luis): the version a restart will bring, while the project is Zygote itself and the files on disk are newer than the code that runs; else ''. The title bar and the header say it in place of "version"."""
    return tool_version() if restart_pending() and clean_path(project) == clean_path(ZYGOTE_ROOT) else ''


def window_title(name, version, project):
    """The window title: the project, then the Zygote that RUNS this window (always the installed one: a project's core copy is a record that travels in ZIPs, it runs nothing),
    then, only while the project's core copy is another version, that copy's version and that the next restart updates it. Z 2.19.120: the title used to name the copy as if it ran."""
    if LAUNCH['title']:
        return f"{LAUNCH['title']} {LAUNCH['version']}".strip()
    is_zygote = clean_path(project) == clean_path(ZYGOTE_ROOT)
    if restart_needed_for(project):
        return f'{name}, restart needed for {restart_needed_for(project)} \u2014 Zygote {RUNNING_VERSION}'
    title = f'{name}, version {version or "?"} \u2014 Zygote {RUNNING_VERSION}'
    copy = None if is_zygote else core_version(project)
    if not is_zygote and copy != RUNNING_VERSION:
        title += f' (core copy {copy or "none"}: the next restart updates it)'
    if restart_pending():
        title += f' (disk has {tool_version()}: restart)'
    return title


def build_date():
    """When this build was made: the first line of .zygote\\BUILD.txt (written when the build is packed), or '?'. Read from the data, never from file dates."""
    path = ZYGOTE_ROOT / DOT / 'BUILD.txt'
    lines = path.read_text(encoding='utf-8').strip().splitlines() if path.is_file() else []
    return lines[0].strip() if lines else '?'


from functional.os_open import file_manager_program, open_folder   # noqa: E402  Z 2.19.126.26: the one module that opens things in the operating system


def show_in_explorer(path):
    """Open an Explorer window on the file's folder with the file selected. 1 process per call (Make ZIP, per press)."""
    if not hasattr(subprocess, 'CREATE_NEW_CONSOLE'):
        raise ZygoteError(f'Showing {path} in Explorer needs Windows.')
    subprocess.Popen(['explorer.exe', f'/select,{path}'])


# ---- which program opens which kind of file (Settings > Tools; kept in this computer's settings) -------------------
TOOLS_DEFAULTS = zpath(ZYGOTE_ROOT, 'assets', 'tools_defaults.json')
WINDOWS_OWN = 'windows'                      # saved for a file type whose person chose "Windows' own choice" (so Zygote's default does not apply)
PROGRAM_FOLDERS = ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA')


def file_extension(path):
    """The file type with its dot, lower case; a name that is only a dot-name (.gitignore) is a type itself."""
    name = Path(path).name.lower()
    if name.startswith('.') and name.count('.') == 1:
        return name
    return Path(path).suffix.lower()


def tool_groups():
    """The groups of Settings > Tools as written in assets/tools_defaults.json: [{'name', 'types', 'prefer', 'fallback'}]. A damaged file fails loud."""
    try:
        data = json.loads(Path(TOOLS_DEFAULTS).read_text(encoding='utf-8'))
        return [{'name': g['name'], 'types': [t.lower() for t in g['types']], 'prefer': g.get('prefer', ''), 'fallback': g.get('fallback', '')} for g in data['groups']]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The tools defaults file cannot be read ({TOOLS_DEFAULTS}): {error}') from error


def split_types(text):
    """'.py, .md; .txt' -> ['.py', '.md', '.txt'] (commas, semicolons or spaces; a missing dot is added). Bad names fail loud."""
    types = []
    for word in re.split(r'[,;\s]+', text or ''):
        if word:
            word = word if word.startswith('.') else '.' + word
            if not re.fullmatch(r'\.[A-Za-z0-9_+-]+', word):
                raise ZygoteError(f'"{word}" is not a file type. Write it like .md or .txt')
            types.append(word.lower())
    return types


def find_program(name):
    """The full path of a program by its file name (notepad++.exe): the search path, then the usual program folders. None when it is not on this computer."""
    if Path(name).is_file():
        return str(name)
    found = shutil.which(name)
    if found:
        return found
    stem = Path(name).stem
    for variable in PROGRAM_FOLDERS:
        base = os.environ.get(variable)
        if base:
            for folder in sorted(Path(base).glob(f'{stem}*')) + sorted(Path(base).glob(f'Programs/{stem}*')):
                if (folder / name).is_file():
                    return str(folder / name)
    return None


def system_program(extension):
    """The program Windows has for a file type (its own file association, read in this process), else None."""
    if os.name != 'nt':
        return None
    size = ctypes.c_uint(520)
    buffer = ctypes.create_unicode_buffer(520)
    if ctypes.windll.shlwapi.AssocQueryStringW(0, 2, extension, None, buffer, ctypes.byref(size)) != 0:    # 2 = the executable
        return None
    return buffer.value or None


def registry_programs(extension):
    """The programs Windows lists as able to open a file type (its Open with list), as paths found on this computer. Empty off Windows."""
    if os.name != 'nt':
        return []
    import winreg
    found = []
    path = rf'Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\{extension}\OpenWithList'
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            for index in range(winreg.QueryInfoKey(key)[1]):
                name, value, _ = winreg.EnumValue(key, index)
                if name != 'MRUList' and isinstance(value, str) and value.lower().endswith('.exe'):
                    program = find_program(value)
                    if program and program not in found:
                        found.append(program)
    except OSError:
        pass
    return found


def default_program(extension):
    """The program Zygote's defaults give a file type: the group's preferred program if it is on this computer, else the fallback, else None (Windows' own)."""
    for group in tool_groups():
        if extension in group['types']:
            for name in (group['prefer'], group['fallback']):
                found = find_program(name) if name else None
                if found:
                    return found
    return None


def program_for(path):
    """The program that opens this file: the person's choice, else Zygote's default for the type, else None (Windows' own)."""
    extension = file_extension(path) or '.txt'                 # a file with no file type (LICENSE) is text: it opens with the program chosen for .txt
    chosen = associations().get(extension)
    if chosen == WINDOWS_OWN:
        return None
    return chosen or default_program(extension)


def program_choices(extension):
    """The programs offered in the drop list of one file type: the defaults' programs, then Windows' own association and Open with list. No doubles."""
    choices = []
    for group in tool_groups():
        if extension in group['types']:
            for name in (group['prefer'], group['fallback']):
                found = find_program(name) if name else None
                if found:
                    choices.append(found)
    for found in [system_program(extension)] + registry_programs(extension):
        if found and found not in choices:
            choices.append(found)
    return choices


def associations():
    """{'.md': 'C:\\...\\Code.exe', ...}: the programs the person chose for file types. Others use Windows' own choice."""
    return dict(load_settings().get('tools', {}))


def check_association(extension, program):
    if not re.fullmatch(r'\.[A-Za-z0-9_+-]+', extension or ''):
        raise ZygoteError(f'"{extension}" is not a file type. Write it like .md or .txt')
    if program != WINDOWS_OWN and not Path(program).is_file():
        raise ZygoteError(f'The program was not found: {program}')


def save_associations(mapping):
    for extension, program in mapping.items():
        check_association(extension, program)
    save_setting('tools', dict(sorted(mapping.items())))


def set_association(extension, program):
    mapping = associations()
    mapping[extension.lower()] = program
    save_associations(mapping)


def remove_association(extension):
    mapping = associations()
    mapping.pop(extension.lower(), None)
    save_associations(mapping)


# ---- Command line tools (Tools menu): a name, a command with <file> and <folder>, and how it runs ---------------------------------------------------------------
DANGEROUS_COMMANDS = ('del', 'erase', 'rd', 'rmdir', 'move', 'ren', 'rename')       # a tool that starts with one of these may never touch a protected item
COMMAND_KEYS = ('name', 'command', 'console', 'keep_open')


def check_command_tool(tool):
    """One tool as it is saved: a name (it becomes a menu entry), a command, and the two ticks. A blank name or command is refused."""
    name, command = str(tool.get('name', '')).strip(), separate_tokens(str(tool.get('command', '')).strip())
    if not name:
        raise ZygoteError('A command line tool needs a menu name.')
    if not command:
        raise ZygoteError(f'The tool "{name}" needs a command.')
    return {'name': name, 'command': command, 'console': bool(tool.get('console', True)), 'keep_open': bool(tool.get('keep_open', False))}


def command_tool_defaults():
    try:
        data = json.loads(Path(TOOLS_DEFAULTS).read_text(encoding='utf-8'))
        return [check_command_tool(one) for one in data['commands']]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The tools defaults file cannot be read ({TOOLS_DEFAULTS}): {error}') from error


def command_tools():
    """The command line tools of this computer: what the person saved, else the starters (tree, dir) from the defaults file."""
    saved = load_settings().get('command_tools')
    return command_tool_defaults() if saved is None else [check_command_tool(one) for one in saved]


def save_command_tools(tools):
    checked = [check_command_tool(one) for one in tools]
    names = [one['name'].lower() for one in checked]
    for name in names:
        if names.count(name) > 1:
            raise ZygoteError(f'Two tools are called "{name}": every menu name is used once.')
    save_setting('command_tools', checked)
    return checked


# ---- the commands folder (Z 2.19.126.61 as `tools`; renamed `commands` in Z 2.19.126.73): one small JSON file per command at the workbench level, beside app --------------
COMMANDS_FOLDER = 'commands'                                  # Z 2.19.126.73: the folder was called `tools`; same files, same behavior, new name
OLD_COMMANDS_FOLDER = 'tools'                                 # an old project that still has it gets it renamed once, said (rename_old_commands_folder)
TOOL_FILE_KEYS = ('name', 'command', 'console', 'keep_open', 'input', 'optional', 'mcp', 'mcp_send_file', 'mcp_flags', 'mcp_chatbot_file')       # ONE pattern for every tool file; later builds add scope, exclude and project
TOOL_INPUTS = ('none', 'file')


def check_tool_file(data, source):
    """One tool file as it is read: name and command are needed; every other key has a default (console true, keep_open false (Z 2.20.25.40); input none; optional, mcp, mcp_send_file and mcp_chatbot_file false; mcp_flags none). A key
    that is not in the pattern, or a wrong kind of value, is refused with the file's name (nothing is guessed)."""
    if not isinstance(data, dict):
        raise ZygoteError(f'{source}: a command file is one JSON object.')
    for key in data:
        if key not in TOOL_FILE_KEYS:
            raise ZygoteError(f'{source}: "{key}" is not a key of the command pattern ({", ".join(TOOL_FILE_KEYS)}).')
    name, command = str(data.get('name', '')).strip() or Path(str(source)).stem, str(data.get('command', '')).strip()       # Z 2.19.126.93 (Luis): no display name in the file: the file's name is shown
    if not name or not command:
        raise ZygoteError(f'{source}: a command needs a "command" (its "name" is optional: the file name is shown without one).')
    kind = data.get('input', 'none')
    if kind not in TOOL_INPUTS:
        raise ZygoteError(f'{source}: "input" is one of {", ".join(TOOL_INPUTS)}, not {kind!r}.')
    tool = {'name': name, 'command': command, 'input': kind}
    for key, default in (('console', True), ('keep_open', False), ('optional', False), ('mcp', False), ('mcp_send_file', False), ('mcp_chatbot_file', False)):
        value = data.get(key, default)
        if not isinstance(value, bool):
            raise ZygoteError(f'{source}: "{key}" is true or false.')
        tool[key] = value
    flags = data.get('mcp_flags', [])
    if not isinstance(flags, list) or not all(isinstance(one, str) and re.fullmatch(r'-{1,2}[A-Za-z0-9][A-Za-z0-9_-]*', one) for one in flags):
        raise ZygoteError(f'{source}: "mcp_flags" is a list of flags such as "--clipboard" (letters, numbers, - and _ only).')
    tool['mcp_flags'] = flags                                  # the only flags the bridge may add to this tool's command (nothing else is accepted)
    return tool


TEMP_FOLDER = 'app_tree/temp'                                          # Z 2.19.126.66: the one folder of the workbench the bridge may write into (what a chatbot generates)
TEMP_LIMIT = 200_000                                          # characters of one generated file


def temp_rel(project):
    """Z 2.20.24 (Luis): the temp folder of the project, relative to its top: app_tree/temp, or `temp` at the top for a project from before the move that still has one there (nothing moves by itself)."""
    return 'temp' if (clean_path(project) / 'temp').is_dir() and not (clean_path(project) / TEMP_FOLDER).is_dir() else TEMP_FOLDER


def chatbot_file_name(text):
    """The name a chatbot gave a generated file, made plain: letters, numbers and underscores (a space or a dash becomes an underscore), one extension, never a path.
    Nothing usable left: ZygoteError. (Luis, 2026-12-08: no spaces, no dashes, underscores between words.)"""
    last = str(text or '').replace('\\', '/').split('/')[-1].strip()
    stem, dot, extension = last.rpartition('.')
    if not dot:
        stem, extension = last, ''
    stem = re.sub(r'_+', '_', re.sub(r'[^A-Za-z0-9_]', '_', stem)).strip('_')
    extension = re.sub(r'[^A-Za-z0-9]', '', extension)
    if not stem:
        raise ZygoteError(f'The file name "{text}" has no letters or numbers to make a name from.')
    return stem + ('.' + extension if extension else '')


def free_temp_path(project, name):
    """The path in the temp folder (made if needed) for a file of this name, cleaned as chatbot_file_name does; a name already there gets _2, _3 ... (nothing is overwritten)."""
    folder = clean_path(project) / temp_rel(project)
    folder.mkdir(parents=True, exist_ok=True)
    clean = chatbot_file_name(name)
    stem, dot, extension = clean.rpartition('.')
    if not dot:
        stem, extension = clean, ''
    path, number = folder / clean, 1
    while path.exists():
        number += 1
        path = folder / (f'{stem}_{number}' + ('.' + extension if extension else ''))
    return path


def write_temp_file(project, name, content):
    """Write what a chatbot generated into the temp folder of the workbench under its cleaned name; a name already there gets _2, _3 ... (nothing is overwritten).
    Returns the path written (relative to the project, with slashes)."""
    content = str(content)
    if len(content) > TEMP_LIMIT:
        raise ZygoteError(f'A generated file is at most {TEMP_LIMIT} characters; this one has {len(content)}.')
    path = free_temp_path(project, name)
    path.write_text(content, encoding='utf-8')
    return f'{temp_rel(project)}/{path.name}'


TEMP_COPY_LIMIT = 5_000_000                                   # bytes of one downloaded file the bridge copies into temp


def copy_to_temp(project, source):
    """Z 2.19.126.71: a file the chat gave (downloaded into the chat's own downloads folder) is COPIED into the temp folder under its cleaned name (a number on a clash); the download stays where it is.
    Returns the path of the copy relative to the project, with slashes."""
    source = Path(source)
    size = source.stat().st_size
    if size > TEMP_COPY_LIMIT:
        raise ZygoteError(f'{source.name} is {size} bytes; the bridge copies at most {TEMP_COPY_LIMIT} bytes into temp. It stays in the chat\'s downloads folder.')
    path = free_temp_path(project, source.name)
    path.write_bytes(source.read_bytes())
    return f'{temp_rel(project)}/{path.name}'


def rename_old_commands_folder(project):
    """Z 2.19.126.73: a project that has the old `tools` folder (with command files in it) and no `commands` folder gets it renamed. Returns the line to say, or ''."""
    project = clean_path(project)
    old, new = project / OLD_COMMANDS_FOLDER, project / COMMANDS_FOLDER
    if new.exists() or not old.is_dir() or not any(old.glob('*.json')):
        return ''
    old.rename(new)
    return f'The folder {OLD_COMMANDS_FOLDER} was renamed {COMMANDS_FOLDER}.'


def folder_tools(project):
    """The commands folder of the project read now: [(file name, tool or None, problem or '')] sorted by file name. No folder: nothing. A file that cannot be read is listed with its problem
    (the menu shows it, never hides it)."""
    folder = clean_path(project) / COMMANDS_FOLDER
    if not folder.is_dir():
        return []
    found = []
    for path in sorted(folder.glob('*.json'), key=lambda one: one.name.lower()):
        try:
            found.append((path.name, check_tool_file(json.loads(path.read_text(encoding='utf-8')), f'{COMMANDS_FOLDER}/{path.name}'), ''))
        except (OSError, ValueError, ZygoteError) as error:
            found.append((path.name, None, str(error)))
    return found


# ---- Z 2.19.126.76: the Zygote commands (.zygote/commands, filled at the core pull) and the path tokens --------------------------------------------------------------
ZYGOTE_COMMANDS_FOLDER = f'{DOT}/commands'                    # what Zygote's own workbench `commands` folder held at the last core pull (read-only in a project)
ZYGOTE_PREFIX = 'Zygote '                                    # the menu words in front of every Zygote command
TOKEN_DECLARED_FILE = 'tokens.json'                           # in app/data: the tokens Zygote defines, each with a default location relative to the project and a few words
TOKEN_USER_FILE = 'tokens.json'                               # in .zygote/user: this project's own values (a core update never touches it)
TOKEN_NAME = re.compile(r'<([a-z][a-z0-9_]*)>')              # Z 2.19.126.95 (Luis): token names are all lowercase (vflow_path); the run-time words below are filled when the command runs
RUNTIME_WORDS = ('file', 'folder', 'selected_file', 'selected_folder', 'selected_line', 'selected_line_number', 'selected_text')


def token_words_in(line):
    """The names of the path tokens in a command line (the run-time words are not among them), each once."""
    return [name for name in dict.fromkeys(TOKEN_NAME.findall(line)) if name not in RUNTIME_WORDS]


def copy_zygote_commands(project):
    """At the core pull: what Zygote's workbench `commands` folder holds now becomes the project's .zygote/commands, replacing the earlier set (no flag, no separate stock folder: to hold a
    command back, take it out of Zygote's commands folder). Returns the number of files."""
    project = clean_path(project)
    target, source = project / DOT / 'commands', ZYGOTE_ROOT / COMMANDS_FOLDER
    if target.exists():
        shutil.rmtree(target)
    files = sorted(source.glob('*.json')) if source.is_dir() else []
    if files:
        target.mkdir()
        for path in files:
            shutil.copyfile(path, target / path.name)
    return len(files)


def zygote_tools(project):
    """The Zygote commands of this project read now, like folder_tools: [(file name, tool or None, problem)]. The name of each tool carries the prefix 'Zygote ' (menu words)."""
    folder = clean_path(project) / DOT / 'commands'
    if not folder.is_dir():
        return []
    found = []
    for path in sorted(folder.glob('*.json'), key=lambda one: one.name.lower()):
        try:
            tool = check_tool_file(json.loads(path.read_text(encoding='utf-8')), f'{ZYGOTE_COMMANDS_FOLDER}/{path.name}')
            tool['name'] = ZYGOTE_PREFIX + tool['name']
            found.append((path.name, tool, ''))
        except (OSError, ValueError, ZygoteError) as error:
            found.append((path.name, None, str(error)))
    return found


def token_declared():
    """The tokens Zygote defines: {name: {'default': relative path, 'about': words}}."""
    return json.loads((ZYGOTE_ROOT / 'app' / 'data' / TOKEN_DECLARED_FILE).read_text(encoding='utf-8'))


def token_user_values(project):
    """This project's own token values from .zygote/user (empty when there are none)."""
    path = clean_path(project) / DOT / 'user' / TOKEN_USER_FILE
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise ZygoteError(f'{DOT}/user/{TOKEN_USER_FILE} cannot be read ({error}).') from error
    if not isinstance(data, dict):
        raise ZygoteError(f'{DOT}/user/{TOKEN_USER_FILE} is one JSON object: token name and path.')
    return {str(key): str(value) for key, value in data.items()}


STANDARD_TOKENS = (                                           # Z 2.19.126.93: the tokens the program fills from what is in view (read-only rows in Command settings): (word, one line of what it does)
    ('selected_file', 'The file selected in the folder view. With none selected a command that needs it says so (an optional one starts without it).'),
    ('selected_folder', 'The folder selected in the folder view; with nothing selected, the project root.'),
    ('selected_line', 'The line the cursor is on in a text view. Not filled yet: the text views do not feed it.'),
    ('selected_line_number', 'The number of that line. Not filled yet.'),
    ('selected_text', 'The text selected in a text view. Not filled yet.'),
)
STOCK_PATH_TOKENS = ('project_root', 'project_libs', 'project_commands', 'project_assets', 'project_downloads', 'zygote_root')   # Z 2.19.126.96 (Luis): always mean the same place; listed only when that folder exists


def stock_token_paths(project):
    """{name: folder} of the stock path tokens whose folder exists now (a plain exists test: no timer, no cache). The project's own: root, Libs, commands, assets (.zygote/assets, else app_tree/assets), downloads; and Zygote's folder."""
    found = {}
    if project is not None:
        root = clean_path(project)
        options = {'project_root': [root], 'project_libs': [root / 'Libs'], 'project_commands': [root / COMMANDS_FOLDER],
                   'project_assets': [root / DOT / 'assets', root / 'app_tree' / 'assets'], 'project_downloads': [root / DOWNLOADS_NAME]}
        for name, places in options.items():
            here = next((one for one in places if one.is_dir()), None)
            if here is not None:
                found[name] = here
    found['zygote_root'] = Path(ZYGOTE_ROOT)
    return {name: found[name] for name in STOCK_PATH_TOKENS if name in found}


def relative_when_zygote(project, text):
    """Z 2.19.126.96 (Luis): when Zygote works on Zygote, an absolute path typed or pasted into a token box becomes a path relative to the project root (forward slashes). Anything else is returned as typed."""
    text = str(text).strip()
    if project is None or not is_zygote_project(project) or not (os.path.isabs(text) or re.match(r'^[A-Za-z]:[\\/]', text)):
        return text
    try:
        return os.path.relpath(text, clean_path(project)).replace('\\', '/')
    except ValueError:
        return text                                           # another drive: no relative path exists
CUSTOM_TOKEN_NAME = re.compile(r'^[a-z][a-z0-9_]*$')


def looks_like_path(text):
    """A value that names a place on disk (a slash, a backslash, a drive, or a leading dot): checked to exist. Anything else is plain text."""
    text = str(text).strip()
    return bool(re.search(r'[\\/]', text)) or bool(re.match(r'^[A-Za-z]:', text)) or text.startswith('.')


def check_custom_tokens(values):
    """The person's own tokens as they are saved: {NAME: text}. A name is lowercase letters, digits and underscores; a value is plain text or a path and holds NO token (no nesting, so no loops)."""
    checked = {}
    for name, value in values.items():
        name, value = bare_token_name(name), str(value).strip()
        if not name and not value:
            continue
        if name in STOCK_PATH_TOKENS or name in RUNTIME_WORDS:
            raise ZygoteError(f'The token name "{name}" is one of the standard tokens. Choose another name.')
        if not CUSTOM_TOKEN_NAME.match(name):
            raise ZygoteError(f'The token name "{name}" is lowercase letters, digits and underscores, starting with a letter (for example my_server).')
        if name in checked:
            raise ZygoteError(f'Two tokens are called {name}: every token name is used once.')
        if re.search(r'<[A-Za-z_][A-Za-z0-9_]*>', value):
            raise ZygoteError(f'The token {name} holds another token. A token holds plain text or a path only (a token inside a token could loop).')
        checked[name] = value
    return checked


def bare_token_name(name):
    """Z 2.20.25.40 (Luis): a token name is the same with or without its angle brackets (<runner> and runner are one token): the brackets are added only where the token is used in a command."""
    name = str(name).strip()
    while len(name) >= 2 and name.startswith('<') and name.endswith('>'):
        name = name[1:-1].strip()
    return name


def separate_tokens(command):
    """Z 2.20.25.40 (Luis): a command never needs a hand-placed space between two tokens: `<runner><file>` is saved as `<runner> <file>` (the editor does this when Save is pressed, so the saved JSON is clean)."""
    return re.sub(r'(<[a-z][a-z0-9_]*>)(?=<[a-z][a-z0-9_]*>)', r'\1 ', str(command))


def save_custom_tokens(project, values):
    """Write this project's own tokens to .zygote/user/tokens.json (checked first). Returns the dict written."""
    checked = check_custom_tokens(values)
    path = clean_path(project) / DOT / 'user' / TOKEN_USER_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(checked, indent=2), encoding='utf-8')
    return checked


def new_command_name(project):
    """'new command 1', then 2 ... : the first file name in the project's commands folder that is free."""
    folder = clean_path(project) / COMMANDS_FOLDER
    number = 1
    while (folder / f'new command {number}.json').exists():
        number += 1
    return f'new command {number}'


def check_command_file_text(text, source):
    """The text of a command file as the editor's Check button reads it: the tool when it is good, else ZygoteError that names the key or the line that is wrong."""
    try:
        data = json.loads(text)
    except ValueError as error:
        line = getattr(error, 'lineno', 0)
        raise ZygoteError(f'{source}: not valid JSON' + (f' (line {line})' if line else '') + f': {error}') from error
    return check_tool_file(data, source)


def token_state(project, name):
    """One token read fresh (a plain exists test: no timer, no process, no cache): (absolute path, '') when it is good, else ('', the reason in plain words).
    The user's value wins over Zygote's default; a relative path is relative to the project root."""
    if name in STOCK_PATH_TOKENS:                             # Z 2.19.126.96: the standard path tokens are fixed; nobody overrides them
        here = stock_token_paths(project).get(name)
        return (str(here), '') if here is not None else ('', f'<{name}> is a folder this project does not have.')
    declared, user = token_declared(), token_user_values(project)
    if name not in declared and name not in user:
        return '', f'<{name}> is not a token Zygote knows or this project defines.'
    given = user.get(name, '').strip() or (declared[name]['default'] if name in declared else '')
    if not given:
        return '', f'<{name}> has no path yet.'
    if name in user and name not in declared and not looks_like_path(given):                 # Z 2.19.126.93 (Luis): a token of the person's own may hold plain text (an address, a port): it is used as typed
        return given, ''
    path = (clean_path(project) / given).resolve() if not os.path.isabs(given) else Path(given)
    if not path.exists():
        return '', f'<{name}> points to {path}, which cannot be found.'
    return str(path), ''


def command_problem(project, tool):
    """Why this command cannot run now ('' = it can): the first of its tokens that is empty or points to a wrong place. The menu greys the item with this reason; running it says the same words."""
    for name in token_words_in(tool['command']):
        path, problem = token_state(project, name)
        if problem:
            return problem
    return ''


def fill_tokens(project, line):
    """The tokens of the command filled in with their paths (quoted where the command line needs it). A token that is not good: ZygoteError with the reason."""
    for name in token_words_in(line):
        path, problem = token_state(project, name)
        if problem:
            raise ZygoteError(problem)
        line = line.replace(f'<{name}>', f'"{path}"' if re.search(r'[\s&()^%!;,=]', path) else path)
    return line


def spoken_key(text):
    """Z 2.19.126.69: a name as it is spoken: case, spaces, underscores and dashes do not matter."""
    return re.sub(r'[\s_\-]+', '', str(text)).lower()


def all_commands(project):
    """The project's own commands, then the Zygote commands (both read now, so a new file shows at once: no restart): [(file name, tool or None, problem)]."""
    own = folder_tools(project)
    own_names = {spoken_key(tool['name']) for one, tool, problem in own if tool is not None} | {spoken_key(Path(one).stem) for one, tool, problem in own}
    stock = [one for one in zygote_tools(project) if spoken_key(one[1]['name'][len(ZYGOTE_PREFIX):] if one[1] else Path(one[0]).stem) not in own_names]    # Z 2.19.126.90 (Luis): the project's own command of the same name hides Zygote's
    return own + stock


def find_folder_tool(project, name):
    """The command with this menu name (not case sensitive), among the project's commands and the Zygote ones. Not there, or its file is broken: said with the reason."""
    for file_name, tool, problem in all_commands(project):
        if tool is not None and spoken_key(tool['name']) == spoken_key(name):
            return tool
        if tool is None and spoken_key(Path(file_name).stem) == spoken_key(name):
            raise ZygoteError(problem)
    raise ZygoteError(f'There is no command "{name}" in the commands folders ({COMMANDS_FOLDER} and {ZYGOTE_COMMANDS_FOLDER}). Commands there: {", ".join(one[1]["name"] for one in all_commands(project) if one[1]) or "none"}.')


# ---- the MCP bridge (Z 2.19.126.61): the host and the port come from data/mcp.json; this computer's own setting mcp_port wins ----------------------------------
def project_fingerprint(project):
    """Z 2.19.126.62: what a project's MCP bridge and a chatbot that holds the project's files both know without sending it: SHA-256 of the project folder's name, the text of
    .zygote/VERSION.txt and the last line of .zygote/BUILD.txt, one per line. It changes with every build, so a chat that holds an older copy of the files makes a proof that is refused."""
    import hashlib
    project = Path(project)
    try:
        version = (project / '.zygote' / 'VERSION.txt').read_text(encoding='utf-8').strip().splitlines()[0].strip()          # Z 2.20.25.35: line one only
        lines = [line.strip() for line in (project / '.zygote' / 'BUILD.txt').read_text(encoding='utf-8').splitlines() if line.strip()]
    except OSError as error:
        raise ZygoteError(f'The project fingerprint cannot be made ({error}): .zygote/VERSION.txt and .zygote/BUILD.txt are needed.') from error
    if not version or not lines:
        raise ZygoteError('The project fingerprint cannot be made: .zygote/VERSION.txt or .zygote/BUILD.txt is empty.')
    return hashlib.sha256('\n'.join((project.name, version, lines[-1])).encode('utf-8')).hexdigest()


MCP_FILE = Path(__file__).resolve().parents[1] / 'data' / 'mcp.json'


def mcp_settings():
    """{'host', 'port'} of the bridge. The host is always this computer (127.0.0.1); the port is the one in data/mcp.json unless this computer's settings name another (mcp_port)."""
    try:
        data = json.loads(MCP_FILE.read_text(encoding='utf-8'))
        host, port = str(data['host']), int(load_settings().get('mcp_port') or data['port'])
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The MCP settings cannot be read ({MCP_FILE}): {error}') from error
    if host != '127.0.0.1' or not 1024 <= port <= 65535:
        raise ZygoteError(f'The MCP bridge listens on 127.0.0.1 only, with a port from 1024 to 65535 (got {host}:{port}).')
    return {'host': host, 'port': port}


def mcp_bridge_call(path, post):
    """Z 2.19.126.69: one plain call to this computer's bridge port (a library call: no process, no proxy). The answer as a dict, or None when nothing answers or the answer is not JSON."""
    import http.client
    settings = mcp_settings()
    connection = http.client.HTTPConnection(settings['host'], settings['port'], timeout=0.5)
    try:
        connection.request('POST' if post else 'GET', path, body=b'' if post else None)
        answer = connection.getresponse()
        data = json.loads(answer.read().decode('utf-8'))
        return data if answer.status == 200 and isinstance(data, dict) else None
    except (OSError, ValueError):
        return None
    finally:
        connection.close()


def mcp_bridge_post(path, data):
    """Z 2.19.126.72: one plain POST with a JSON body to this computer's bridge port (a library call). The answer as a dict, or None."""
    import http.client
    settings = mcp_settings()
    connection = http.client.HTTPConnection(settings['host'], settings['port'], timeout=5)
    try:
        connection.request('POST', path, body=json.dumps(data).encode('utf-8'), headers={'Content-Type': 'application/json'})
        answer = connection.getresponse()
        text = json.loads(answer.read().decode('utf-8'))
        return text if answer.status == 200 and isinstance(text, dict) else None
    except (OSError, ValueError):
        return None
    finally:
        connection.close()


def mcp_bridge_payload():
    """Who started the bridge that answers on this computer ({'zygote': True, 'project', 'started'}), or None when nothing that is a Zygote bridge answers."""
    data = mcp_bridge_call('/zygote', False)
    return data if data and data.get('zygote') is True else None


def mcp_bridge_token(project_name):
    """The token of this project from the bridge that answers here (the same one every time: Z 2.19.126.77), or None."""
    from urllib.parse import quote
    data = mcp_bridge_call(f'/zygote/token?project={quote(project_name)}', True)
    return data.get('token') if data else None


def mcp_texts():
    """The tunnel's settings and the words Zygote puts in the chat box, from data/mcp.json: {'tunnel': {...}, 'texts': {...}}."""
    try:
        data = json.loads(MCP_FILE.read_text(encoding='utf-8'))
        return {'tunnel': dict(data['tunnel']), 'texts': dict(data['texts']), 'connectors_page': str(data['connectors_page']), 'connectors': dict(data['connectors'])}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The MCP texts cannot be read ({MCP_FILE}): {error}') from error


def mcp_connector(project, words=None):
    """Z 2.20.23 (Luis): the connection page and the numbered steps of the chatbot in use (the ticked chatbot of the project), from data/mcp.json:
    {'company': name, 'page': address, 'steps': text}. A chatbot with no entry gets the Claude one (the first) and its own name, so the panel never has nothing."""
    words = words or mcp_texts()
    company = chatbot_name(current_chat_address(project)) if current_chat_address(project) else 'Claude'
    table = words['connectors']
    one = table.get(company) or table['Claude']
    steps = '\n'.join(f'{number}. {line}' for number, line in enumerate(one['steps'], 1))
    return {'company': company, 'page': str(one['page']), 'steps': steps}


def mcp_help_words(project, words=None):
    """Z 2.20.25 (Luis): the paragraph that goes into the chat with the first MCP words: the steps of the chatbot in use, and the one question the chatbot asks ("Would you like some help
    setting up your MCP?"). From data/mcp.json (texts.steps_help); the live address and token are never in it."""
    words = words or mcp_texts()
    one = mcp_connector(project, words)
    return words['texts']['steps_help'].format(company=one['company'], steps=one['steps'])


def quoted_path(project, path):
    """A path as the command sees it: relative to the project root ('.' for the root itself), in the system's own slashes, in double quotes."""
    rel = project_relative(project, path)
    if rel is None:
        raise ZygoteError(f'{path} is outside the project: a tool works inside the project only.')
    text = rel.replace('/', os.sep) if rel else '.'
    return f'"{text}"' if re.search(r'[\s&()^%!;,=]', text) else text          # quotes only where the command line needs them (a plain relative path is safest bare)


def command_tool_line(project, command, file='', folder='', optional=False):
    """The command with <file> and <folder> filled in. <file> with no selected file: "select a file first". <folder> with no folder in view: the project root."""
    command = command.replace('<selected_file>', '<file>').replace('<selected_folder>', '<folder>')     # Z 2.19.126.93 (Luis): the clearer names; <file> and <folder> keep working
    line = fill_tokens(project, command)                           # Z 2.19.126.76: <vflow_path> and the other tokens first (the same words the menu shows when it greys the item)
    if '<file>' in line:
        if not file and optional:
            line = re.sub(r'\s*<file>', '', line)                    # Z 2.19.126.61: an optional file with none chosen: the tool starts without it (VFlow opens empty)
        elif not file:
            raise ZygoteError('Select a file first (this tool works on the selected file).')
        else:
            line = line.replace('<file>', quoted_path(project, file))
    if '<folder>' in line:
        line = line.replace('<folder>', quoted_path(project, folder or project))
    return line


def command_copy(project, command):
    """Z 2.20.25.40 (Luis, from the VFlow deploy notes): which COPY of a program a command starts, read now from the files (no cache): the first path token of the command that
    exists, and the nearest folder above it that holds .zygote/VERSION.txt. Returns {'kind': 'project'|'deployed'|'', 'version', 'project_version', 'older', 'where', 'note'}; kind '' when
    the command names no path that sits in a folder with a version (nothing is guessed). `older` is True when the deployed copy's version is not the project's."""
    root = clean_path(project)
    project_version = read_version(root) or ''
    for name in token_words_in(command):
        path, problem = token_state(project, name)
        if problem or not path:
            continue
        here = Path(path)
        for level, folder in enumerate([here] + list(here.parents)):
            if level > 12 or folder == folder.parent:
                break
            if (folder / '.zygote' / 'VERSION.txt').is_file():
                version = read_version(folder) or ''
                if folder.resolve() == root.resolve():
                    return {'kind': 'project', 'version': version, 'project_version': project_version, 'older': False, 'where': '',
                            'note': f"starts the project's own copy ({version or 'no version'})"}
                where = project_relative(root, folder) or str(folder)
                older = bool(version) and version != project_version
                note = f'starts the DEPLOYED copy in {where} ({version or "no version"}); the project is {project_version or "without a version"}'
                if older:
                    note += ': the deployed copy is not this version, press Deploy to bring it up to date'
                return {'kind': 'deployed', 'version': version, 'project_version': project_version, 'older': older, 'where': where, 'note': note}
            if folder.resolve() == root.resolve():
                break
        break                                                     # the first token that exists decides: no guessing among the others
    return {'kind': '', 'version': '', 'project_version': project_version, 'older': False, 'where': '', 'note': ''}


def command_danger(project, line):
    """The warning text when the finished command line would delete, move or rename a protected item (the project itself, .zygote, .git, zip, START_HERE.md,
    the launcher, the app_tree folder, anything outside the project), else ''. Only the command's name is looked at: del, erase, rd, rmdir, move, ren, rename."""
    import shlex
    try:
        words = shlex.split(line, posix=False)
    except ValueError:
        words = line.split()
    if not words or Path(words[0].strip('"')).stem.lower() not in DANGEROUS_COMMANDS:
        return ''
    root = clean_path(project)
    for word in words[1:]:
        word = word.strip('"')
        if not word or word.startswith('/') and len(word) <= 3 or word.startswith('-'):
            continue                                                  # a switch such as /s or /q
        target = Path(os.path.normpath(root / word.replace('\\', '/')))
        if any(mark in word for mark in '*?'):
            target = target.parent                                    # a wildcard acts on what is in that folder
        rel = project_relative(root, target)
        if rel is None:
            return f'{words[0]} was stopped: {word} is outside the project.'
        if rel == '' and target != root / word.replace('\\', '/'):
            return f'{words[0]} was stopped: {word} at the project root could reach protected items (START_HERE.md, the launcher). Name the files, or work in a folder.'
        if rel == '' or not can_trash(root, target):
            return f'{words[0]} was stopped: {word} is protected (the project itself, .zygote, .git, zip, START_HERE.md, the launcher and the app tree folder cannot be deleted, moved or renamed).'
    return ''


def open_external_tool(line, folder, keep_open):
    """Run one command line in an external console window (one process, from a menu press). Windows: cmd.exe /k (stays open) or /c (closes), the line passed
    whole so its quotes arrive as typed. Other systems: the known terminal, which waits for Enter. Returns the command text, None when there is no terminal."""
    if hasattr(subprocess, 'CREATE_NEW_CONSOLE'):
        text = f'cmd.exe {"/k" if keep_open else "/c"} {line}'
        subprocess.Popen(text, cwd=str(folder), creationflags=subprocess.CREATE_NEW_CONSOLE)
        return text
    return open_external_console(['/bin/sh', '-c', line], folder)


def command_shell_words(line, keep_open=True):
    """The program and words that run one command line: Windows cmd.exe /c, other systems sh -c."""
    if hasattr(subprocess, 'CREATE_NEW_CONSOLE'):
        return ['cmd.exe', '/c', line]
    return ['/bin/sh', '-c', line]


def run_program(program, path):
    """Hand one file to one program. One process per call; Zygote does not wait for it or track it."""
    exe = program if Path(program).is_file() else shutil.which(program)
    if not exe:
        raise ZygoteError(f'The program "{program}" was not found. Pick another one in Settings > Tools.')
    subprocess.Popen([exe, str(path)])


def open_file(path):
    """Double-click: the program chosen for this file type, or else the one Windows has."""
    program = program_for(path)
    if program:
        run_program(program, path)
    else:
        open_path(path)


def open_as_text(path):
    run_program(NOTEPAD, path)


# ---- help (shown inside the window: no process, no browser) ----------------------------------------------------
def zygote_help_path():
    return zpath(ZYGOTE_ROOT, 'help', 'zygote.html')


def project_help_path(project):
    return zpath(project, 'help', 'README.md')


def read_help(path):
    path = Path(path)
    if not path.is_file():
        raise ZygoteError(f'The help page was not found: {path}')
    return path.read_text(encoding='utf-8')


# ---- command-line windows (DOCTRINE Part 4, item 6: one process per press of a CLI button) ---------------------------
from functional.os_open import CLI_PROGRAMS, ERROR_CANCELLED_CODE, cli_admin_parameters, open_cli, quote_for_powershell   # noqa: E402


from functional.os_open import file_manager_label, plain_os_error, run_script   # noqa: E402


from functional.os_open import open_path   # noqa: E402


ENV_LOCATION = pathsetup.ENV_LOCATION                                # Z 2.20.15 (Luis): where Zygote is installed on this computer, as an OS environment variable
ENV_PYTHON = pathsetup.ENV_PYTHON                                    # Zygote's own windowless Python, as an OS environment variable
SHORTCUT_TARGET = f'%{ENV_PYTHON}%'                             # a shortcut names the variables, never a path of one computer
SHORTCUT_START_IN = f'%{ENV_LOCATION}%'                         # Luis's test: a dot FAILS, an empty one works, %ZYGOTE_LOCATION% works (an undefined variable is ignored)


def stamp_link(link, target, arguments, start_in, icon=None):
    """Write one .lnk (pywin32, in-process COM): target, arguments, start-in folder, the icon (Zygote's own when none is given), minimized."""
    try:
        import win32com.client
    except ImportError as error:
        raise ZygoteError('Making the shortcut needs Windows and the pywin32 package (.zygote\\config\\requirements.txt).') from error
    Path(link).unlink(missing_ok=True)                    # Z 2.20.20: ALWAYS a fresh file: an old .lnk (a copy from another computer) keeps hidden data (a network share, the old resolved target) that Explorer follows first
    shortcut = win32com.client.Dispatch('WScript.Shell').CreateShortCut(str(link))
    shortcut.TargetPath = str(target)
    shortcut.Arguments = arguments
    shortcut.WorkingDirectory = str(start_in)             # "Start in": the project, which Zygote offers as the current folder
    shortcut.IconLocation = str(icon or ICON_FILE)
    shortcut.WindowStyle = 7                              # minimized
    shortcut.Save()
    return Path(link)


# ---- the launcher a project can carry: Launch Zygote.exe ----------------------------------------------------------------------------
# A hand-written C program (.zygote\tools\c\run_project.c) that finds the folder it sits in and starts the installed Zygote on that folder. Zygote
# compiles it with the compiler of its own environment (the `ziglang` package) and gives it the one absolute path, where Zygote is installed.
LAUNCHER_DIR = zpath(ZYGOTE_ROOT, 'tools', 'c')
LAUNCHER_C = LAUNCHER_DIR / 'run_project.c'
LAUNCHER_RC = LAUNCHER_DIR / 'run_project.rc'                 # the icon (Windows)
LAUNCHER_BUILD = LAUNCHER_DIR / 'build'
LAUNCHER_NAME = 'Launch Zygote.exe' if os.name == 'nt' else 'launch_zygote'     # the name of the program Zygote builds, and the name a project's launcher had before 2.14.9
LEGACY_LAUNCHERS = ('Run project.exe', 'run_project')          # the name before 2.13.9: still never zipped; an ordinary file otherwise, so it can be thrown away
LAUNCHER_NAMES = (LAUNCHER_NAME,) + LEGACY_LAUNCHERS
LAUNCHER_IS_SHORTCUT = os.name == 'nt'                         # Windows: the launcher is a shortcut (.lnk), not a compiled program (Defender called the compiled one a virus)
LAUNCHER_SUFFIX = '_ZIDE.lnk' if LAUNCHER_IS_SHORTCUT else '_zide'    # (Z 2.20.9: _ZIDE.lnk; a launcher of an older name is renamed by case) a project's launcher is named after the project: VFlow_Zide.lnk (several shortcuts stay apart)
LEGACY_SUFFIXES = ('_Zyde.exe', '_Zyde.lnk', '_zyde')    # the launchers of 2.14.9-2.14.21 (before the name Zide): never zipped, but no longer made, renamed or protected
COMPILE_SECONDS = 600


def launcher_name(project):
    """The name of the project's launcher at its root: the project's name (made safe for a file name) + _Zide.lnk, e.g. VFlow_Zide.lnk (Windows)."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', project_name(project)).strip(' .') or 'Zygote'
    return name + LAUNCHER_SUFFIX


def is_live_launcher_name(name):
    """True for the names of a launcher in use: the project's own (<project>_Zide.exe) and the one it had before 2.14.9 (Launch Zygote.exe)."""
    name = str(name)
    return name.lower() == LAUNCHER_NAME.lower() or name.lower().endswith(LAUNCHER_SUFFIX.lower())


def is_launcher_name(name):
    """True for any name a launcher has had (also the older Run project.exe): never zipped. Only the live ones are protected, renamed or pinned at the top."""
    return is_live_launcher_name(name) or str(name) in LAUNCHER_NAMES or any(str(name).lower().endswith(old.lower()) for old in LEGACY_SUFFIXES)


def find_launchers(project):
    """The launchers in use sitting at the project's root, by any of their live names."""
    root = clean_path(project)
    try:
        return sorted(path for path in root.iterdir() if path.is_file() and is_live_launcher_name(path.name))
    except OSError:
        return []


def rename_launcher(project):
    """Give an existing launcher the project's name (Launch Zygote.exe, or the name before the project was renamed, becomes VFlow_Zide.exe). Only a rename:
    nothing is compiled and no content changes. Returns the sentence for the Log, or None when there is nothing to do. A second launcher that
    cannot take the name (the right name is already there) is named and left alone."""
    root, wanted = clean_path(project), launcher_name(project)
    others = [path for path in find_launchers(project) if path.name != wanted]
    if not others:
        return None
    if (root / wanted).exists():
        return f'{wanted} is already there; {", ".join(path.name for path in others)} was left as it is.'
    first = others[0]
    first.rename(root / wanted)
    return f'{first.name} is now {wanted}. A shortcut that pointed at the old name needs to be made again.'


def c_string(text):
    """A path as the inside of a C string literal."""
    return str(text).replace('\\', '\\\\').replace('"', '\\"')


LAUNCHER_FORMAT = b'ZYGOTE_LAUNCHER_FORMAT_3'                      # inside the program: it is the one that reads the pointer file


def launcher_is_current(path):
    """True when the launcher file exists and is the pointer-reading program (not an older one with an install path built in)."""
    path = Path(path)
    if LAUNCHER_IS_SHORTCUT and path.suffix.lower() == '.lnk':
        return path.is_file()
    return path.is_file() and LAUNCHER_FORMAT in path.read_bytes()


def run_compiler(command, out, what):
    """ONE compiler run (the ziglang package of .zygote\\env) for any of the checked-in C programs. Raises ZygoteError with the compiler's own words."""
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=COMPILE_SECONDS, creationflags=flags)     # stdin given: Zygote runs under pythonw, which has none, and Windows then says "[WinError 6] The handle is invalid"
    except subprocess.TimeoutExpired as error:
        raise ZygoteError(f'The compiler did not finish in {COMPILE_SECONDS} seconds.') from error
    if done.returncode != 0 or not out.is_file():
        raise ZygoteError(f'The {what} program was not built. The compiler (the ziglang package in .zygote\\env) said:\n{done.stdout}{done.stderr}'.strip())
    return out


def compile_launcher(out=None, target=None):
    """Compile run_project.c once (one compiler run) into app_tree\\tools\\c\\build. Nothing about this computer goes into the program: it finds Zygote
    through the `zygote` command on the PATH when it runs. Raises ZygoteError with the compiler's own words."""
    windows = (os.name == 'nt') if target is None else ('windows' in target)
    out = Path(out) if out else LAUNCHER_BUILD / LAUNCHER_NAME
    out.parent.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, '-m', 'ziglang', 'cc', str(LAUNCHER_C), '-O2', '-g0', '-o', str(out)]
    if windows:
        command += [str(LAUNCHER_RC), '-Wl,--subsystem,windows']
    if target:
        command += ['-target', target]
    return run_compiler(command, out, 'Launch Zygote')


# ---- the setup program: one file = a small C program with a ZIP attached to its end -------------------------------------------------
# Make ZIP > EXE (or both) joins .zygote\tools\c\setup_stub.c (compiled once for that press) and the ZIP. Run on another computer it unpacks the ZIP
# into a new folder beside itself and, for a Zygote program folder, finds Python (asks once to download it), builds the environment and starts Zygote.
SETUP_C = LAUNCHER_DIR / 'setup_stub.c'
PACKAGE_KINDS = ('zip', 'exe', 'both')


SETUP_ICON_RC = LAUNCHER_DIR / 'setup_icon.rc'                 # hand-written: `1 ICON "program.ico"`; the project's icon is copied beside a copy of it, nothing is generated


def compile_setup_stub(out, target=None, icon=None):
    """Compile setup_stub.c (one compiler run) to `out`. Returns the path of the program. `icon` (an .ico file) is the program's own icon on Windows
    (Zygote's when none is given); an icon the compiler refuses is said, not replaced."""
    import tempfile
    windows = (os.name == 'nt') if target is None else ('windows' in target)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        resource = LAUNCHER_RC
        if windows and icon and Path(icon).is_file() and Path(icon).suffix.lower() == '.ico':
            resource = Path(tmp) / 'setup_icon.rc'
            shutil.copyfile(SETUP_ICON_RC, resource)
            shutil.copyfile(icon, Path(tmp) / 'program.ico')
        command = [sys.executable, '-m', 'ziglang', 'cc', str(SETUP_C), '-O2', '-g0', '-o', str(out)]
        if windows:
            command += [str(resource), '-lurlmon', '-ladvapi32', '-luser32', '-Wl,--subsystem,windows']
        if target:
            command += ['-target', target]
        return run_compiler(command, out, 'Setup')


def make_setup_exe(zip_path, exe_path, target=None, icon=None):
    """Write exe_path = the setup program followed by the ZIP (the ZIP is read, never changed). Returns exe_path."""
    import tempfile
    exe_path = Path(exe_path)
    windows = (os.name == 'nt') if target is None else ('windows' in target)
    with tempfile.TemporaryDirectory() as tmp:
        stub = compile_setup_stub(Path(tmp) / ('stub.exe' if windows else 'stub'), target, icon)
        exe_path.parent.mkdir(parents=True, exist_ok=True)
        with open(exe_path, 'wb') as out, open(stub, 'rb') as head, open(zip_path, 'rb') as payload:
            shutil.copyfileobj(head, out)
            shutil.copyfileobj(payload, out)
    exe_path.chmod(0o755)
    return exe_path


def package_paths(zip_dest, kind):
    """The files a Make ZIP choice writes: the ZIP, the setup program (the same name with .exe) or both."""
    if kind not in PACKAGE_KINDS:
        raise ZygoteError(f'Unknown choice for Make ZIP: {kind}')
    zip_dest = Path(zip_dest)
    return [path for wanted, path in (('zip' if kind != 'exe' else None, zip_dest), ('exe' if kind != 'zip' else None, zip_dest.with_suffix('.exe'))) if wanted]


def make_package(project, zip_dest, kind, include_user=False, include_credentials=False, target=None):
    """Make ZIP's three choices: 'zip' (the ZIP), 'exe' (the setup program only; the ZIP inside is a temporary file) or 'both'.
    The ZIP holds ONE top folder named like the project (drag it out, open it, run Setup.bat). The ZIP inside the EXE has no top folder: the program
    unpacks into a new folder beside itself, and that folder is the project. Returns (the number of files in the ZIP, the paths written)."""
    import tempfile
    written = package_paths(zip_dest, kind)
    choices = dict(include_user=include_user, include_credentials=include_credentials)
    count = None
    if kind != 'exe':
        count = make_zip(project, zip_dest, top=project_name(project), **choices)
    if kind != 'zip':
        with tempfile.TemporaryDirectory() as tmp:
            inside = Path(tmp) / Path(zip_dest).name
            flat = make_zip(project, inside, **choices)
            make_setup_exe(inside, written[-1], target)
        count = flat if count is None else count
    return count, written


RINGS_FILE = system_picture('project-rings.png')    # Zygote's double ring with the middle blanked (data)


def ringed_icon_image(project):
    """The picture of the ringed project icon (the double ring with the project's program icon inside), a QImage: what the window shows in its title bar and the taskbar while a
    project is open (Z 2.19.95), so a minimized project does not look like the running product. The SAME picture function (launcher_icon.compose) makes the launcher's icon file.
    Zygote itself (its own folder as the project) has no rings: None."""
    from functional import launcher_icon as maker
    if clean_path(project) == clean_path(ZYGOTE_ROOT):
        return None
    try:
        return maker.compose(RINGS_FILE, program_icon_file(project))
    except ValueError as error:
        raise ZygoteError(str(error)) from error


def launcher_icon(project):
    """The icon file of the project's launcher: the double ring with the project's own program icon inside (empty rings when it has none), made again each
    time into .zygote\\user\\launcher.ico. A project without an icon of its own shows Zygote's in the rings. Zygote itself (the core, not a project) shows its
    own icon alone, no rings. A program icon that is gone is said, not replaced."""
    from functional import launcher_icon as maker
    out = clean_path(project) / DOT / 'user' / 'launcher.ico'
    try:
        if clean_path(project) == clean_path(ZYGOTE_ROOT):
            return str(maker.write_plain(ICON_FILE, out))
        return str(maker.write_icon(RINGS_FILE, program_icon_file(project), out))
    except ValueError as error:
        raise ZygoteError(str(error)) from error


def notify_icons():
    """Tell Windows that icons changed (SHCNE_ASSOCCHANGED), so a new launcher icon shows instead of the cached one. An API call in this process.
    False where there is no Windows shell."""
    if not hasattr(ctypes, 'windll'):
        return False
    ctypes.windll.shell32.SHChangeNotify(0x08000000, SHCNF_FLUSHNOWAIT, None, None)      # SHCNE_ASSOCCHANGED; Z 2.20.14: returns at once (see OPEN_PINS: the desktop freeze after a core update, cause unproven)
    return True


def make_launcher(project, force=False):
    """Put the project's launcher (<project>_Zide.lnk on Windows) at the root of the project. It is made here for this computer and never shipped (Make ZIP
    leaves it out). An older name (Launch Zygote.exe, or the name before the project was renamed) is renamed to the new one first.
    WINDOWS: the launcher is a shortcut to this Zygote's own windowless Python with the project, carrying the project's program icon (Zygote's when it has
    none). Nothing is compiled, so there is nothing for an antivirus to call a virus, and a new icon is only a rewrite of the shortcut. It is written again
    each time (it is quick), so a moved project gets a launcher that points at where it is now. Dragged out of the workbench, a copy of it is a shortcut.
    OTHER SYSTEMS: the compiled C program, as before; `force` compiles it again. Returns the path in the project."""
    rename_launcher(project)
    if LAUNCHER_IS_SHORTCUT:
        dest = clean_path(project) / launcher_name(project)
        link = stamp_link(dest, SHORTCUT_TARGET, shortcut_arguments(clean_path(project)), SHORTCUT_START_IN, launcher_icon(project))
        notify_icons()                                                       # Windows keeps old icons in a cache: it is told that icons changed
        return link
    built = LAUNCHER_BUILD / LAUNCHER_NAME
    if force or not launcher_is_current(built):
        compile_launcher()
    dest = clean_path(project) / launcher_name(project)
    if force or not launcher_is_current(dest):
        shutil.copyfile(built, dest)
        dest.chmod(0o755)
    return dest


# ---- the project's own copy of Zygote (.zygote\core) -----------------------------------------------------------------------------
CORE_REL = DOT + '/core'
CORE_LEGAL_FILES = ('LICENSE', 'NOTICE')           # the core's own licence and credit (Apache 2.0); LICENSE stays word for word, the name and the link are in NOTICE


def installed_version():
    return (ZYGOTE_ROOT / DOT / 'VERSION.txt').read_text(encoding='utf-8').strip().splitlines()[0].strip()          # Z 2.20.25.35: line one only (line two is the project name)


def core_version(project):
    """The Zygote version copied into the project's .zygote\\core, or None when none was copied."""
    path = clean_path(project) / DOT / 'core' / 'VERSION.txt'
    return path.read_text(encoding='utf-8').strip().splitlines()[0].strip() if path.is_file() else None


def core_number(project):
    """Z 2.19.113: the ONE place the header's Core number comes from, for every project. A project reads the core copied into its .zygote\\core; Zygote itself IS the core, so it reads its own version.
    None when a project has no core copy."""
    if clean_path(project) == ZYGOTE_ROOT:
        return installed_version()
    return core_version(project)


def refresh_core_at_start(project):
    """Z 2.19.120: a project that is opened (or restarted) and holds a core copy of another version than the installed Zygote gets the copy refreshed, with no question: the
    program that runs is the installed one, so there is nothing to choose. The old copy is kept in the core history (update_core does that). Returns (old, new, files) or None
    when nothing was done: Zygote itself, no .zygote folder, no core copy yet (the "add the Zygote folder" question deals with that one), or the copy is already current."""
    project = clean_path(project)
    if project == ZYGOTE_ROOT or not (project / DOT).is_dir():
        return None
    old, new = core_version(project), installed_version()
    if old is None or old == new:
        return None
    return old, new, update_core(project)


def copy_core_app(destination):
    """Copy the installed Zygote's app folder into `destination` (an empty folder). A failure is ONE clear sentence: the first file and how many failed, not the raw list."""
    try:
        shutil.copytree(ZYGOTE_ROOT / 'app', destination, ignore=shutil.ignore_patterns('__pycache__'), dirs_exist_ok=True)
    except shutil.Error as error:
        failures = error.args[0]
        first = failures[0] if failures else ('', '', 'unknown')
        raise ZygoteError(f'The core could not be copied: {len(failures)} file(s) failed, the first is {first[0]} ({first[2]}). Is another Zygote updating this project at the same time?') from error


def update_core(project):
    """Copy the installed Zygote's app folder and version into the project's .zygote\\core, replacing the earlier copy. Returns the number of files."""
    project = clean_path(project)
    if project == ZYGOTE_ROOT:
        raise ZygoteError('This is the installed Zygote itself: there is nothing to copy it into.')
    if not (project / DOT).is_dir():
        raise ZygoteError(f'{project} has no .zygote folder.')
    core_dir = project / DOT / 'core'
    core_dir.mkdir(exist_ok=True)
    old = core_dir / 'app'
    before = core_version(project)
    shutil.rmtree(core_dir / 'app.new', ignore_errors=True)       # Z 2.20.16: the fixed folder of the older versions, left by an interrupted update: cleared (nothing uses that name now)
    fresh = Path(tempfile.mkdtemp(prefix='app.new.', dir=core_dir))     # Z 2.20.16 (Luis's log): a staging folder of this run alone, so two Zygotes updating one project at once can no longer write into the same folder
    try:
        copy_core_app(fresh)
        snapshot = write_core_snapshot(project)                   # Z 2.19.76: the old core is kept (the last KEEP_CORES) before it is replaced
        if old.exists():
            shutil.rmtree(old)
        fresh.rename(old)
    finally:
        shutil.rmtree(fresh, ignore_errors=True)                  # only this run's own staging folder, and only when it was not renamed into place
    for name in CORE_LEGAL_FILES:                                  # Z 2.19.108: the licence and the credit travel with the core, so every ZIP that carries the core carries them
        if (ZYGOTE_ROOT / name).is_file():
            shutil.copyfile(ZYGOTE_ROOT / name, core_dir / name)
    kept = core_dir / 'baseline'                                   # Z 2.19.111: the baseline files (the doctrine among them) are carried IN the core too: an immutable copy, replaced whole each time
    if kept.exists():
        shutil.rmtree(kept)
    if BASELINE.is_dir():
        shutil.copytree(BASELINE, kept, ignore=shutil.ignore_patterns('__pycache__'))
    (core_dir / 'VERSION.txt').write_text(installed_version() + '\n', encoding='utf-8')
    copy_zygote_commands(project)                                   # Z 2.19.126.76: Zygote's own commands travel with the core (.zygote/commands)
    given = give_setup(project)                                     # Z 2.20.25.4 (Luis): every project carries its setup; an existing project gets what it lacks with every core update, nothing it has is replaced
    ignored = ensure_launcher_ignored(project)                      # Z 2.20.25.10 (Luis): the launcher icon stays out of git
    made = ensure_readme(project)                                   # Z 2.20.25.8 (Luis): every project has a README by default (not when the person declined it)
    install = add_install_section(project)                          # Z 2.20.25.7 (Luis): the README's Install section
    count = sum(1 for item in old.rglob('*') if item.is_file())
    record_core_event(project, before, installed_version(), f'Core copied ({count} files)' + (f'; the old core is kept as {snapshot}' if snapshot else '') + (f'; {given} setup file(s) added' if given else '') + ('; .gitignore keeps the launcher icon out' if ignored else '') + ('; README made' if made else '') + ('; README got its Install section' if install else ''))
    return count


# ---- Z 2.19.76: the core's own history and the old cores kept (.zygote\user\core_undo: this computer's record, never in a ZIP) ----------------------------------
KEEP_CORES = 3
CORE_SNAPSHOT_NAME = re.compile(r'^core_(\d{4,})\.zip$')
CORE_HISTORY_FILE = 'CORE_HISTORY.json'


def core_undo_dir(project):
    return clean_path(project) / DOT / 'user' / 'core_undo'


def load_core_history(project):
    """The core's history, oldest first: [{'when', 'from', 'to', 'what'}]. A damaged file raises."""
    path = core_undo_dir(project) / CORE_HISTORY_FILE
    if not path.is_file():
        return []
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except ValueError as error:
        raise ZygoteError(f'{path} is damaged ({error}). Fix or delete it.') from error


def record_core_event(project, old, new, what):
    """One line in the core's history: when, the version before, the version after, and one short text."""
    folder = core_undo_dir(project)
    folder.mkdir(parents=True, exist_ok=True)
    events = load_core_history(project)
    events.append({'when': now().isoformat(timespec='seconds'), 'from': old, 'to': new, 'what': what})
    write_json_whole(folder / CORE_HISTORY_FILE, events)


CORE_ARCHIVE_PREFIX = 'CORE_HISTORY_ARCHIVE_'


def archive_core_history(project, last_index):
    """Pack the core history lines 0..last_index into core_undo\\CORE_HISTORY_ARCHIVE_<number>.zip (events.json inside) and put one archive line in their place. The ZIP is read
    back before the history changes. The kept old cores are not touched. Returns the archive line."""
    events = load_core_history(project)
    if not 0 <= last_index < len(events):
        raise ZygoteError('There is no such core history line to archive up to.')
    packed = events[:last_index + 1]
    folder = core_undo_dir(project)
    number = 1
    while (folder / f'{CORE_ARCHIVE_PREFIX}{number:03d}.zip').exists():
        number += 1
    name = f'{CORE_ARCHIVE_PREFIX}{number:03d}.zip'
    with zipfile.ZipFile(folder / name, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('events.json', json.dumps(packed, indent=2))
    with zipfile.ZipFile(folder / name) as archive:
        if len(json.loads(archive.read('events.json').decode('utf-8'))) != len(packed):
            raise ZygoteError(f'{name} could not be read back: the core history was not changed.')
    count = sum(entry_count(one) for one in packed)
    line = {'when': packed[0]['when'], 'from': None, 'to': None, 'what': f'Archived {count} entries', 'archive': {'zip': name, 'count': count, 'first': packed[0]['when'], 'last': packed[-1]['when']}}
    write_json_whole(folder / CORE_HISTORY_FILE, [line] + events[last_index + 1:])
    return line


def delete_snapshots(project, names):
    """Remove the chosen drop snapshots (zip\\undo). Every name is checked first: one that is not there fails loud and nothing is removed. Returns how many were removed."""
    folder = snapshot_dir(project)
    for name in names:
        if not SNAPSHOT_NAME.match(name) or not (folder / name).is_file():
            raise ZygoteError(f'The snapshot {name} was not found in {folder}. Nothing was removed.')
    for name in names:
        (folder / name).unlink()
    if folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()                                         # the undo folder the drops made, empty now (the zip folder itself stays)
    return len(names)


def core_snapshot_files(project):
    folder = core_undo_dir(project)
    found = [p for p in folder.glob('core_*.zip') if CORE_SNAPSHOT_NAME.match(p.name)] if folder.is_dir() else []
    return sorted(found, key=lambda p: p.name)


def write_core_snapshot(project, prune=True):
    """Pack the project's present core (.zygote\\core\\app and VERSION.txt) into core_undo\\core_NNNN.zip, read it back, and keep only the newest KEEP_CORES.
    Returns the file name, or None when the project has no core yet."""
    core_dir = clean_path(project) / DOT / 'core'
    app = core_dir / 'app'
    if not app.is_dir():
        return None
    folder = core_undo_dir(project)
    folder.mkdir(parents=True, exist_ok=True)
    numbers = [int(CORE_SNAPSHOT_NAME.match(p.name).group(1)) for p in core_snapshot_files(project)]
    name = f'core_{max(numbers, default=0) + 1:04d}.zip'
    count = 0
    with zipfile.ZipFile(folder / name, 'w', zipfile.ZIP_DEFLATED) as zf:
        for item in sorted(app.rglob('*')):
            if item.is_file() and '__pycache__' not in item.parts:
                zf.write(item, 'app/' + item.relative_to(app).as_posix())
                count += 1
        zf.writestr('manifest.json', json.dumps({'version': core_version(project), 'saved': now().isoformat(timespec='seconds'), 'files': count}, indent=2) + '\n')
    with zipfile.ZipFile(folder / name) as zf:                    # read back before the old core is touched
        if zf.testzip() is not None or sum(1 for n in zf.namelist() if n.startswith('app/')) != count:
            raise ZygoteError(f'{name} could not be read back: the core was not changed.')
    if prune:
        prune_core_snapshots(project)
    return name


def prune_core_snapshots(project):
    for old in core_snapshot_files(project)[:-KEEP_CORES]:
        old.unlink()


def list_core_snapshots(project):
    """The kept old cores, newest first: [{'name', 'version', 'saved', 'files'}]. One that cannot be read raises."""
    found = []
    for path in reversed(core_snapshot_files(project)):
        with zipfile.ZipFile(path) as zf:
            manifest = json.loads(zf.read('manifest.json').decode('utf-8'))
        manifest['name'] = path.name
        found.append(manifest)
    return found


def revert_core(project, name):
    """Put the chosen old core back. The core that is there now is kept first (so the revert can be undone); the chosen snapshot is used up."""
    project = clean_path(project)
    if not CORE_SNAPSHOT_NAME.match(name):
        raise ZygoteError(f'Not a core snapshot name: {name}')
    chosen = core_undo_dir(project) / name
    if not chosen.is_file():
        raise ZygoteError(f'The core snapshot {name} was not found in {chosen.parent}. Nothing was changed.')
    core_dir = project / DOT / 'core'
    restore = core_dir / 'app.restore'
    if restore.exists():
        shutil.rmtree(restore)
    with zipfile.ZipFile(chosen) as zf:
        if zf.testzip() is not None:
            raise ZygoteError(f'{name} is damaged. Nothing was changed.')
        manifest = json.loads(zf.read('manifest.json').decode('utf-8'))
        for member in zf.namelist():
            if member.startswith('app/') and not member.endswith('/'):
                target = restore / member[4:]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read(member))
    current = core_version(project)
    write_core_snapshot(project, prune=False)
    chosen.unlink()
    if (core_dir / 'app').exists():
        shutil.rmtree(core_dir / 'app')
    restore.rename(core_dir / 'app')
    (core_dir / 'VERSION.txt').write_text(manifest['version'] + '\n', encoding='utf-8')
    prune_core_snapshots(project)
    record_core_event(project, current, manifest['version'], f'Reverted: the core is back at {manifest["version"]}')
    return {'from': current, 'to': manifest['version']}


def remember_update(project, what):
    """The last real update of the project's core, kept as data in the computer's record (never zipped): when, and what it did."""
    state = load_state(project)
    state['last_update'] = {'when': now().isoformat(timespec='seconds'), 'what': what}
    save_state(project, state)


def last_update_text(project):
    """'Updated at 14:52, 46 new icons added' (the date first when it was not today) for the last real update, or '' when there was none."""
    found = load_state(project).get('last_update')
    if not isinstance(found, dict) or not found.get('when'):
        return ''
    when = datetime.datetime.fromisoformat(found['when'])
    stamp = f'{when:%H:%M}' if when.date() == now().date() else f'{when:%Y-%m-%d %H:%M}'
    return f'Updated at {stamp}' + (f', {found["what"]}' if found.get('what') else '')


def zygote_python():
    """Zygote's own windowless Python (pythonw.exe in .zygote\\env). A shortcut starts it directly: no batch file, no console."""
    env = ZYGOTE_ROOT / '.venv' if (ZYGOTE_ROOT / 'deploy.json').is_file() else ZYGOTE_ROOT / DOT / 'env'      # a deployed folder's start script built .venv (bootstrap.py says the same)
    path = env / 'Scripts' / 'pythonw.exe'
    if not path.is_file():
        raise ZygoteError(f'{path} was not found. Run app_tree\\bat\\RUN.bat once so that Zygote builds its environment, then make the shortcut again.')
    return path


def shortcut_project_path(project):
    """The project as a shortcut names it: relative to Zygote's folder (the "Start in" folder), like ..\\Parser_Ada, so the pair moves together. A project on
    another drive has no relative path: it is named in full."""
    try:
        return os.path.relpath(str(project), str(ZYGOTE_ROOT))
    except ValueError:
        return str(project)


LOCATE_DEPTH = 2                                               # Z 2.20.17: how many folder levels below each standard place are looked at
LOCATE_LIMIT = 20000                                           # ... and how many folders at most, so the search always ends


def locate_places():
    """The fixed list of places a project that is not where its shortcut says is looked for (Z 2.20.17, Luis): the folder beside Zygote, the Desktop, Documents and Downloads
    (also those kept in OneDrive) and the user's own folder. Nothing else, and in this order."""
    home = Path.home()
    places = [ZYGOTE_ROOT.parent, home / 'Desktop', home / 'Documents', home / 'Downloads']
    places += [home / 'OneDrive' / one for one in ('Desktop', 'Documents')]
    places.append(home)
    return places


class ProjectSearch:
    """The search for a project folder by its exact name (Z 2.20.17; Z 2.20.19: it can be stopped). A library walk over the fixed places, no process. `stop` is set by the person (the Browse
    button of the locating panel): the walk ends at the next folder. Several matches are all kept, in the order found: the caller asks, it never takes the newest."""

    def __init__(self, name, places=None, depth=LOCATE_DEPTH, limit=LOCATE_LIMIT):
        self.name, self.depth, self.limit = name, depth, limit
        self.places = places if places is not None else locate_places()
        self.found, self.seen, self.looked = [], set(), 0
        self.stop = threading.Event()

    def run(self):
        for place in self.places:
            if place.is_dir() and not self.stop.is_set():
                self.walk(place, self.depth)
        return self.found

    def walk(self, folder, depth):
        try:
            children = sorted((entry for entry in os.scandir(folder) if entry.is_dir(follow_symlinks=False) and not entry.name.startswith('.')), key=entry_name)
        except OSError:
            return
        for entry in children:
            self.looked += 1
            if self.looked > self.limit or self.stop.is_set():
                return
            path = Path(entry.path)
            if entry.name == self.name and (path / DOT).is_dir():
                real = os.path.normcase(str(path.resolve()))
                if real not in self.seen:
                    self.seen.add(real)
                    self.found.append(path)
            elif depth > 1:
                self.walk(path, depth - 1)


def entry_name(entry):
    return entry.name.lower()


def find_project_folders(name, places=None, depth=LOCATE_DEPTH, limit=LOCATE_LIMIT):
    """Every folder called exactly `name` that holds a .zygote folder, below the standard places (the whole search, not stoppable: tests and plain callers)."""
    return ProjectSearch(name, places, depth, limit).run()


def shortcut_arguments(project):
    """What a project's shortcut hands to the Python: Zygote's main.py (by the location variable) and the project to open (a relative path)."""
    return f'"%{ENV_LOCATION}%\\app\\main.py" --project "{shortcut_project_path(project)}"'


def read_link(link):
    """(target, arguments, start-in folder) of a .lnk, or None when it is not there (or this is not Windows)."""
    if os.name != 'nt' or not Path(link).is_file():
        return None
    import win32com.client
    shortcut = win32com.client.Dispatch('WScript.Shell').CreateShortCut(str(link))
    return shortcut.TargetPath, shortcut.Arguments, shortcut.WorkingDirectory


SHARE_IN_LINK = re.compile(rb'\\\\[A-Za-z0-9_.$-]+\\')                # a network share (\\\\machine\\share) written in the bytes of a .lnk


def link_has_share(link):
    """Z 2.20.20: True when a .lnk holds a network share inside it (hidden data of the computer that made it: the Properties tab never shows it). A shortcut of ours never holds one."""
    try:
        return SHARE_IN_LINK.search(Path(link).read_bytes()) is not None
    except OSError:
        return False


def link_matches(found, target, arguments, start_in):
    """True when what read_link found is what a fresh stamp would write (case and slash direction do not count in a path)."""
    if found is None:
        return False
    same = lambda one, two: os.path.normcase(os.path.normpath(str(one))) == os.path.normcase(os.path.normpath(str(two)))
    return same(found[0], target) and found[1].replace('/', '\\').lower() == arguments.replace('/', '\\').lower() and same(found[2], start_in)


def shortcuts_wrong(project):
    """The shortcuts of a project that are missing or hold another place (the project was moved, renamed, or came from a ZIP): [file name, ...]. Windows only
    (elsewhere there is nothing to check and the list is empty). Nothing is written here."""
    if not LAUNCHER_IS_SHORTCUT:
        return []
    root, wrong = clean_path(project), []
    arguments = shortcut_arguments(root)
    launcher = root / launcher_name(root)
    if not link_matches(read_link(launcher), SHORTCUT_TARGET, arguments, SHORTCUT_START_IN) or link_has_share(launcher):
        wrong.append(launcher.name)
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', project_name(root)).strip(' .') or 'project'
    user = root / DOT / 'user' / f'{safe} (Zygote).lnk'
    if not link_matches(read_link(user), SHORTCUT_TARGET, arguments, SHORTCUT_START_IN) or link_has_share(user):
        wrong.append(user.name)
    return wrong


def create_shortcut(project, name):
    """Stamp the shortcut that starts THIS Zygote on that project: .zygote\\user\\<name> (Zygote).lnk, always with Zygote's own icon. Needs Windows and
    pywin32 (no extra process). It runs pythonw.exe directly and holds this computer's paths, so it stays in the private user folder. The launcher at
    the project root is `Launch Zygote.exe` (make_launcher), no longer a shortcut. Returns the list of shortcuts made."""
    project = Path(project)
    zygote_python()                                       # fails loud when Zygote's environment is missing, before a shortcut that could not run is written
    folder = project / DOT / 'user'
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob('* (Zygote).lnk'):
        old.unlink()
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name).strip(' .') or 'project'
    arguments = shortcut_arguments(project)
    return [stamp_link(folder / f'{safe} (Zygote).lnk', SHORTCUT_TARGET, arguments, SHORTCUT_START_IN, ICON_FILE)]   # always Zygote's own icon: the shortcut runs Zygote


# ---- the program icon of a project (Project settings > Assets) ------------------------------------------------------------------------


def icons_dir(project):
    return zpath(clean_path(project), 'assets', 'icons')


def png_dir(project):
    """Z 2.20.25: the project's folder for PNG pictures (app_tree/assets/PNG)."""
    return zpath(clean_path(project), 'assets', 'PNG')


LIBRARY_ROOTS = {'.ico': 'ICO', '.svg': 'SVG', '.png': 'PNG'}          # Z 2.20.25.2 (Luis): the icon library lands on the workbench itself, one folder per format


def library_dir(project, suffix):
    """Z 2.20.25.2: the workbench folder (top of the project) that holds the icon library's files of one format: ICO, SVG or PNG. The library is the designer's bench: it comes and goes with the
    ticks in Configuration > IDE settings, and a project's app_tree/assets/icons only collects what the product uses."""
    return clean_path(project) / LIBRARY_ROOTS[suffix]


def icon_library_folders(project):
    """The folders the Icons panel shows, as (label, folder): the library's three on the workbench and, last, what the product uses (app_tree/assets/icons)."""
    return [('Icons (.ico)', library_dir(project, '.ico')), ('Drawings (.svg)', library_dir(project, '.svg')), ('Pictures (.png)', library_dir(project, '.png')),
            ('Used by the product (app_tree/assets/icons)', icons_dir(project))]


def icon_picker_start(project):
    """Where the program icon's and the file icon's Browse start: the workbench's ICO library when it is there, else what the product already uses, else Zygote's own set."""
    for folder in (library_dir(project, '.ico'), icons_dir(project)):
        if folder.is_dir():
            return folder
    return ICON_SET


def icon_library_files(folder):
    """The files of one folder of the icon library, by name (README.md and the credits file are not icons). [] when the folder is not there."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    return [path for path in sorted(folder.iterdir(), key=lambda one: one.name.lower()) if path.is_file() and path.suffix.lower() in ('.ico', '.svg', '.png', '.icns')]


def svg_dir(project):
    """Z 2.20.25: the project's folder for drawings (app_tree/assets/SVG): the icon library's .svg files go here when the person ticks them, never into the icons folder."""
    return zpath(clean_path(project), 'assets', 'SVG')


def icon_into_project(project, path, replace=None):
    """Z 2.19.126.31: an icon picked with Browse (anywhere on the computer) becomes part of the project: when it is not already in the icons folder (app_tree\\assets\\icons) it is COPIED there under its own name,
    and the project-relative path (forward slashes) is returned, so the project still works when it is moved. The same file already there is not copied again. A DIFFERENT file of that name there asks `replace(path)` first
    (never silently replaced): False answers '' and nothing is copied. A path that is not a file raises."""
    source = Path(path)
    if not source.is_file():
        raise ZygoteError(f'The icon {source} is not a file.')
    folder = icons_dir(project)
    target = folder / source.name
    if source.resolve() != target.resolve():
        if target.exists() and not filecmp.cmp(source, target, shallow=False):
            if replace is None or not replace(target):
                return ''
        if not target.exists() or not filecmp.cmp(source, target, shallow=False):
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    return target.relative_to(clean_path(project)).as_posix()




ASSETS_CREDITS_REL = 'app_tree/assets/CREDITS.txt'


def carry_credits(project):
    """Z 2.20.25.1 (Luis): the one credits file (every picture, music and third-party notice Zygote carries) goes to the top of the project's app_tree/assets when pictures are pulled in. Never replaced; Zygote's own folder has it."""
    target = zpath(clean_path(project), 'assets', 'CREDITS.txt')
    if target.resolve() != CREDITS_FILE.resolve() and CREDITS_FILE.is_file() and not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(CREDITS_FILE, target)


def copy_icon_set(project):
    """A new project starts with the whole icon set in its own icons folder (so Browse shows them; the credits are in the core). A file the project has already is
    never replaced. Returns the number of files copied. Zygote's own folder is not a target (it already is the set)."""
    target = icons_dir(project)
    if target == ICON_SET:
        return 0
    target.mkdir(parents=True, exist_ok=True)
    count = 0
    for source in sorted(ICON_SET.iterdir()):
        if source.is_file() and source.name != 'README.md' and not (target / source.name).exists():
            shutil.copy2(source, target / source.name)
            count += 1
    carry_credits(project)
    return count


def icon_changes(project):
    """(missing, differing): the names in Zygote's icon set that this project's icons folder lacks, and those it has with other contents (compared by contents, never by date).
    Zygote's own folder is not compared with itself."""
    target = icons_dir(project)
    if target == ICON_SET:
        return [], []
    missing, differing = [], []
    for source in sorted(ICON_SET.iterdir()):
        if not source.is_file() or source.name == 'README.md':
            continue
        mine = target / source.name
        if not mine.exists():
            missing.append(source.name)
        elif not filecmp.cmp(source, mine, shallow=False):
            differing.append(source.name)
    return missing, differing


def refresh_icons(project, replace=(), add_missing=True):
    """The refresh of the icon set: the missing icons are added when `add_missing` (the update does not: the layout panel's icon lines add them when ticked); the names in
    `replace` (the ones the person ticked) are replaced. Returns (added, replaced) counts."""
    missing, differing = icon_changes(project)
    target = icons_dir(project)
    target.mkdir(parents=True, exist_ok=True)
    for name in missing if add_missing else ():
        shutil.copy2(ICON_SET / name, target / name)
    chosen = [name for name in replace if name in differing]
    for name in chosen:
        shutil.copy2(ICON_SET / name, target / name)
    return (len(missing) if add_missing else 0), len(chosen)


def saved_icon(project, key, what):
    """The saved icon of this kind (state key `key`: 'icon' for the program, 'file_icon' for the files it opens) or None. Raises when the saved file is gone: shown, never replaced silently."""
    rel = load_state(project).get(key)
    if not rel:
        return None
    path = clean_path(project) / rel
    if not path.is_file():
        raise ZygoteError(f'The {what} icon {rel} is not in the project any more. Choose it again in Settings > Project settings… > Assets.')
    return path


def program_icon(project):
    """The saved program icon (a .ico inside the project's icons folder) or None."""
    return saved_icon(project, 'icon', 'program')


def file_icon(project):
    """Z 2.19.126.12: the saved icon of the files the program opens (a .ico inside the project's icons folder) or None."""
    return saved_icon(project, 'file_icon', 'file')


def program_icon_file(project):
    """The icon file to show: the project's own, else Zygote's."""
    return program_icon(project) or ICON_FILE


def free_icon_path(project, name):
    """A path in the icons folder for this file name that no other file uses (name.ico, then name (2).ico, name (3).ico …)."""
    folder = icons_dir(project)
    stem, suffix = Path(name).stem, Path(name).suffix
    path = folder / name
    number = 2
    while path.exists():
        path = folder / f'{stem} ({number}){suffix}'
        number += 1
    return path


def safe_file_name(name, default):
    """A name that is fine as a Windows file name (no forbidden characters, no trailing dots or spaces); `default` when nothing is left."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', name or '').strip(' .') or default


def icon_target(project, name):
    """Where the icon of a project named `name` goes: the icons folder, <project name>.ico (the default name of a new icon)."""
    return icons_dir(project) / (safe_file_name(name, 'icon') + '.ico')


def plan_icon(project, text, current):
    """What the icon line asks for, checked without changing anything. `current` is the icon file the line showed last (or None).
    ('none', None, None): an empty line. ('file', path, None): an existing .ico file. ('rename', current, target): the line holds a name that
    is not a file, so the current icon is renamed to it (the file stays in the icons folder; no .ico typed = .ico added)."""
    text = (text or '').strip().strip('"')
    if not text:
        return ('none', None, None)
    path = Path(text)
    path = clean_path(path if path.is_absolute() else clean_path(project) / path)
    if path.is_file():
        return ('file', check_icon(project, text), None)
    folder = icons_dir(project)
    if current is None or not Path(current).is_file() or clean_path(current).parent != folder:
        raise ZygoteError(f'The program icon is not a file: {path}')
    typed = Path(text)
    if typed.parent != Path('.') and clean_path(typed if typed.is_absolute() else clean_path(project) / typed).parent != folder:
        raise ZygoteError(f'The program icon is not a file: {path}. To rename the current icon, type a name only. The file stays in {folder}')
    name = typed.name.rstrip('. ')
    if not name:
        raise ZygoteError('The icon needs a name.')
    if Path(name).suffix == '':
        name += '.ico'
    if Path(name).suffix.lower() != '.ico':
        raise ZygoteError(f'The program icon must be a .ico file: {name}')
    return ('rename', clean_path(current), folder / safe_file_name(name, 'icon.ico'))


def rename_icon(project, current, target):
    """Rename the current icon file to the target (replacing a file there: the caller has asked first). Returns the path relative to the project."""
    current, target = clean_path(current), clean_path(target)
    if current != target:
        os.replace(current, target)
    return target.relative_to(clean_path(project)).as_posix()


def check_icon(project, text, what='program'):
    """Check a typed or dropped program icon without changing anything: a .ico file. Returns its path, or None for an empty text (no icon)."""
    text = (text or '').strip().strip('"')
    if not text:
        return None
    path = Path(text)
    path = clean_path(path if path.is_absolute() else clean_path(project) / path)
    if not path.is_file():
        raise ZygoteError(f'The {what} icon is not a file: {path}')
    if path.suffix.lower() != '.ico':
        raise ZygoteError(f'The {what} icon must be a .ico file: {path.name}. Drop a picture (.png, .bmp, .jpg …) on the icon line to make an icon from it.')
    return path


def icon_relative(project, text):
    """Take the program icon: a .ico file. One outside the project's icons folder is COPIED there (the project carries it). The same file already
    there is used as it is. Returns the path relative to the project ('' for an empty text = no icon)."""
    path = check_icon(project, text)
    if path is None:
        return ''
    root = clean_path(project)
    folder = icons_dir(project)
    if path.parent == folder:
        return path.relative_to(root).as_posix()
    existing = folder / path.name
    if existing.is_file() and existing.read_bytes() == path.read_bytes():
        return existing.relative_to(root).as_posix()
    target = free_icon_path(project, path.name)
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy2(path, target)
    return target.relative_to(root).as_posix()


def set_icon(project, key, text):
    """Save an icon of this kind (copying it into the project when it comes from elsewhere). An empty text clears it. Returns the saved relative path."""
    rel = icon_relative(project, text)
    state = load_state(project)
    if rel:
        state[key] = rel
    else:
        state.pop(key, None)
    save_state(project, state)
    return rel


def set_program_icon(project, text):
    return set_icon(project, 'icon', text)


def set_file_icon(project, text):
    """Z 2.19.126.12: save the icon of the files the program opens. Only a .ico (no picture conversion here); an empty text clears it."""
    check_icon(project, text, 'file')
    return set_icon(project, 'file_icon', text)


# ---- adopting a plain folder: add the .zygote tree to it ---------------------------------------------------------------
BASELINE = zpath(ZYGOTE_ROOT, 'assets', 'baseline')      # the files a folder gets (data: Zygote copies from here and never changes it)
ROOT_GITIGNORE = zpath(ZYGOTE_ROOT, 'assets', 'root_gitignore.txt')       # the project's top-level .gitignore, written by adopt only when the project has none
TEMP_IGNORE_RULE = '/app_tree/temp/'


def tree_size(path):
    """Z 2.19.126.80: the bytes of a file, or of everything inside a folder (read when the pointer rests on the item; nothing runs in the background). A file that cannot be read counts 0."""
    path = Path(path)
    if path.is_file():
        return path.stat().st_size
    total = 0
    for folder, _, names in os.walk(path):
        for name in names:
            try:
                total += (Path(folder) / name).stat().st_size
            except OSError:
                continue
    return total


def ensure_temp_ignored(project):
    """Z 2.19.126.78: the temp folder (what a chatbot generated through MCP) is never committed or pushed. The project's top .gitignore gets the rule when it lacks it (a project made before the rule, or
    one with its own .gitignore). Returns True when the rule was added. No .gitignore: nothing is written here (adopt writes the whole file)."""
    top_ignore = clean_path(project) / '.gitignore'
    if not top_ignore.is_file():
        return False
    lines = top_ignore.read_text(encoding='utf-8').splitlines()
    if any(one.strip() in (TEMP_IGNORE_RULE, '/temp/', 'temp/', '/temp', 'temp', 'app_tree/temp/', 'app_tree/temp') for one in lines):
        return False
    text = '\n'.join(lines) + ('\n' if lines else '') + '\n# What a chatbot generated through MCP (temp folder): never committed or shipped.\n' + TEMP_IGNORE_RULE + '\n'
    top_ignore.write_text(text, encoding='utf-8')
    return True
STARTING_VERSION = '0.0.1'


def baseline_files():
    """The files of the baseline, as paths relative to .zygote (forward slashes)."""
    return sorted(p.relative_to(BASELINE).as_posix() for p in BASELINE.rglob('*') if p.is_file())


def missing_baseline(project):
    """The baseline files this project does not have yet."""
    return [rel for rel in baseline_files() if not zpath(project, rel).exists()]


def adopt_declined(project):
    return str(clean_path(project)).lower() in [str(p).lower() for p in load_settings().get('adopt_declined', [])]


def decline_adoption(project):
    declined = list(load_settings().get('adopt_declined', []))
    declined.append(str(clean_path(project)))
    save_setting('adopt_declined', declined)


def should_offer_adoption(project):
    """True when the folder lacks part of the baseline, is not Zygote's own folder, and the person did not already say no here."""
    project = clean_path(project)
    return project != ZYGOTE_ROOT and not is_legacy_layout(project) and bool(missing_baseline(project)) and not adopt_declined(project)


def version_prefix(name):
    """The first part of a starting version: the project's first letter in capital (Z_test -> Z, RocketCityMusicDev_ZIDE -> R), P when the name does not start with a letter. Z 2.20.25.27 (Luis): the long project name
    ate the header and every ZIP name; the folder keeps the full name, the version line says R_0.0.1."""
    first = (name or '').strip()[:1].upper()
    return first if first.isalpha() and first.isascii() else 'P'


def start_here_text(project, name, version):
    today = now().date().isoformat()
    return (f'# START HERE \u2014 {name}\n\n'
            f'> **Project:** {name}. **Version:** read `.zygote\\VERSION.txt` (first line). This file is the running build log; '
            f'started from the folder {Path(project).name} on {today}.\n\n'
            f'## State\n- {version}: the Zygote tree (`.zygote`) was added to the folder on {today}. Nothing that was already there was changed.\n')


ZYGOTE_OUTER_HUE = 285            # the hue of Zygote's own purple (#1e052b): a new project never gets a color near it
NEW_LOOK_LIGHTNESS = 0.28         # dark enough for white text (contrast with white is at least 4.5 : 1 for every hue at this lightness and saturation)
NEW_LOOK_SATURATION = 0.55


def random_outer(chooser=random):
    """A color for a new project's outer container: any hue except Zygote's own band (+-30 degrees), saturation and lightness fixed so that white text
    stays readable. `chooser` is the random module (tests hand in a fixed one). Returns '#rrggbb'."""
    while True:
        hue = chooser.randrange(360)
        gap = abs(hue - ZYGOTE_OUTER_HUE)
        if min(gap, 360 - gap) > 30:
            break
    red, green, blue = colorsys.hls_to_rgb(hue / 360, NEW_LOOK_LIGHTNESS, NEW_LOOK_SATURATION)
    return '#%02x%02x%02x' % (round(red * 255), round(green * 255), round(blue * 255))


def give_new_look(project):
    """A new project gets its own color (dark theme) unless it already saved a look. Returns the color, or None when the project had one."""
    state = load_state(project)
    if 'outer_color' in state or 'theme' in state:
        return None
    outer = random_outer()
    save_look(project, False, outer)
    return outer


def adopt_project(project, name):
    """Add the baseline to a plain folder. Only what is missing is written; nothing that exists is replaced or changed.
    Also writes .zygote\\VERSION.txt (<NAME>_0.0.1) when the project has no version, and START_HERE.md when there is none.
    Also writes the top-level .gitignore (ignore rules for .zygote, zip, deploy) when the project has none; .zygote itself holds no .gitignore.
    Returns {'added': [...], 'version': str, 'version_written': bool, 'start_here': 'written' or 'kept'}."""
    project = clean_path(project)
    if not project.is_dir():
        raise ZygoteError(f'Project folder not found: {project}')
    if project == ZYGOTE_ROOT:
        raise ZygoteError('This is Zygote\'s own folder: it already has the tree.')
    added = []
    for rel in missing_baseline(project):
        target = zpath(project, rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((BASELINE / rel).read_bytes())
        added.append(rel)
    top_ignore = project / '.gitignore'
    ignore_written = not top_ignore.exists()
    if ignore_written:
        top_ignore.write_bytes(ROOT_GITIGNORE.read_bytes())
    version = read_version(project)
    version_written = version is None
    if version_written:
        version = f'{version_prefix(name)}_{STARTING_VERSION}'
        (project / DOT / 'VERSION.txt').write_text(version_text(version, name), encoding='utf-8')
    start_here = project / 'START_HERE.md'
    kept = start_here.exists()
    if not kept:
        start_here.write_text(start_here_text(project, name, version), encoding='utf-8')
    give_setup(project)                                            # Z 2.19.126.54: the setup folder and the project's own env folder are part of every project
    give_project_env(project)
    ensure_readme(project)                                         # Z 2.20.25.8 (Luis): every project has a README by default
    outer = give_new_look(project)
    return {'outer': outer, 'added': added, 'gitignore_written': ignore_written, 'version': version, 'version_written': version_written, 'start_here': 'kept' if kept else 'written'}


# ---- The standard layout: what Update project's core offers when a project lacks it (data in assets/standard_layout.json) ----------------
LAYOUT_FILE = zpath(ZYGOTE_ROOT, 'assets', 'standard_layout.json')
LAYOUT_NOTES = zpath(ZYGOTE_ROOT, 'assets', 'layout')


def standard_layout():
    """The items of assets/standard_layout.json. Raises with the plain reason when the file is not usable."""
    try:
        items = json.loads(LAYOUT_FILE.read_text(encoding='utf-8'))['items']
        for one in items:
            one['key'], one['kind'], one['default']
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'{LAYOUT_FILE} is missing or damaged ({error}). Unpack the build ZIP again.') from error
    return items


def tree_files_missing(project):
    """The baseline files that belong in the app tree and are not in this project yet."""
    return [rel for rel in missing_baseline(project) if rel.replace('\\', '/').split('/')[0] in TREE_FOLDERS]


def icon_source(one):
    """Z 2.20.25: the folder of Zygote that an `icons` item of the layout copies from: the drawings (suffix .svg) come from app_tree/assets/SVG, the rest from app_tree/assets/icons."""
    return {'.svg': SVG_FOLDER, '.png': PNG_FOLDER}.get(one.get('suffix'), ICON_SET)


def icon_line_folder(project, one):
    """Z 2.20.25.2 (Luis): where an `icons` item puts its files in a project: the library folder of its format on the workbench (ICO, SVG or PNG)."""
    return library_dir(project, one.get('suffix', '.ico'))


def icon_names(one):
    """The file names of Zygote's icon library that an `icons` item of the layout covers, by its format (suffix; .ico when it has none). The .svg and .png items list the drawings and pictures that have an
    icon of the same name in the icon set (the other pictures of those folders are Zygote's own and are never offered). Only files of that format are listed: README.md and the credits never."""
    suffix = one.get('suffix', '.ico')
    names = [path for path in sorted(icon_source(one).iterdir()) if path.is_file() and path.suffix.lower() == suffix]
    if suffix != '.ico':
        stems = {path.stem.lower() for path in ICON_SET.iterdir() if path.suffix.lower() == '.ico'}
        names = [path for path in names if path.stem.lower() in stems]
    return [path.name for path in names]


def folder_removable(folder, note):
    """True for a folder that is empty or holds only the README Zygote made (identical to its note): such a folder may be removed from the layout panel."""
    inside = list(folder.iterdir())
    if not inside:
        return True
    return len(inside) == 1 and inside[0].name == 'README.md' and note.is_file() and inside[0].read_bytes() == note.read_bytes()


def layout_picture_for(one):
    return system_picture(one['picture']) if one.get('picture') else layout_picture(one['key'])


DEPENDENCIES_REL = 'app_tree/dependencies.json'                      # the project's own list of what a deployed program needs (Deploy reads it; so does the layout panel)
ICONS_REL = 'app_tree/assets/icons'


def dependency_paths(project):
    """The paths the project's dependency list names (required ones and optional ones), as 'a/b/c' text. None when the file cannot be read (the caller then treats everything
    as used: nothing is removed on a guess). [] when the project has no list."""
    path = clean_path(project) / DEPENDENCIES_REL
    if not path.is_file():
        return []
    try:
        entries = json.loads(path.read_text(encoding='utf-8')).get('dependencies')
        return [str(one['path']).replace('\\', '/').strip('/') for one in entries]
    except (ValueError, AttributeError, KeyError, TypeError):
        return None


def layout_folder(project, one, names=None):
    """Z 2.20.24: the folder of a standard folder item that the project has, or None. Its home is under the project top when the item says "home" (temp, extras, examples: app_tree); an older project that
    keeps it at the top is found there (nothing is moved by itself, so nothing that reads the old place breaks)."""
    project = clean_path(project)
    key, home = one['key'], one.get('home') or ''
    if home:
        inside = project / home / key
        if inside.is_dir():
            return inside
    names = names if names is not None else {path.name.lower(): path for path in project.iterdir()}
    top = names.get(key.lower())
    return top if top is not None and top.is_dir() else None


def layout_home_path(project, one):
    """Where a new folder item is made: under its home when it has one."""
    return clean_path(project) / (one.get('home') or '') / one['key']


def folder_in_use(project, key):
    """The reason the project uses the folder `key` (a sentence), or ''. In use: the saved entry point (either mode) is inside it, or a REQUIRED dependency path is inside it."""
    project = clean_path(project)
    key = key.lower().replace('\\', '/').strip('/')
    inside = lambda text: (str(text).replace('\\', '/').strip('/').lower() + '/').startswith(key + '/')          # the path is the folder or inside it (a key may be app_tree/extras)
    for mode in ('runtime', 'debug'):
        entry = entry_point(project, mode)
        if entry and inside(entry):
            return f'the {mode} entry point ({entry}) is in it'
    path = project / DEPENDENCIES_REL
    if path.is_file():
        try:
            for one in json.loads(path.read_text(encoding='utf-8')).get('dependencies') or []:
                if one.get('kind') == 'required' and inside(one.get('path', '')):
                    return f'the dependency list ({DEPENDENCIES_REL}) requires {one.get("path")}'
        except (ValueError, AttributeError, TypeError):
            return f'the dependency list ({DEPENDENCIES_REL}) cannot be read, so nothing is removed'
    return ''


def icons_in_use(project):
    """{icon file name: why the project uses it} for the icons folder: the saved program icon, and the icons the dependency list names. The key '*' means all of them
    (the list carries the whole icons folder, or it cannot be read)."""
    project = clean_path(project)
    used = {}
    saved = load_state(project).get('icon')
    if saved and str(saved).replace('\\', '/').lower().startswith(ICONS_REL):
        used[Path(saved).name] = 'it is the program icon (Project settings)'
    listed = dependency_paths(project)
    if listed is None:
        return {'*': f'{DEPENDENCIES_REL} cannot be read'}
    for rel in listed:
        if rel.lower() == ICONS_REL:
            return {'*': f'{DEPENDENCIES_REL} carries the whole icons folder'}
        if rel.lower().startswith(ICONS_REL + '/'):
            used[Path(rel).name] = f'{DEPENDENCIES_REL} lists it'
    return used


def layout_none_reason(project):
    """Why layout_state gave nothing (so the Zygote IDE panel has nothing to show): the words the person is told."""
    project = clean_path(project)
    if project == ZYGOTE_ROOT:
        return "This is Zygote's own folder: it has no project layout to tick."
    return 'This project is on the older layout. Update the project\'s core first (it moves the project to the standard layout), then open Zygote IDE again.'


def carry_state(project, what):
    """The top-level files the panel's last section carries (Z 2.20.7, Luis): (present, state, enabled, note) for README.md, LICENSE and NOTICE. The license ones
    follow the license record (Project > License settings); NOTICE is active for the Apache license only."""
    project = clean_path(project)
    record = license_record(project)
    kind = record['type'] if record else ''
    if what == 'readme':
        there = (project / 'README.md').is_file()
        return there, 'checked', True, ''
    if what == 'license':
        name = record['file'] if record else LICENSE_FILE
        there = (project / name).is_file()
        usable = kind not in ('', 'Custom')
        return there, 'checked' if there else 'unchecked', usable or there, '' if usable or there else ' Choose a license type in Project > License settings first.'
    there = (project / NOTICE_FILE).is_file()
    apache = kind == 'Apache-2.0'
    return there, 'checked' if there else 'unchecked', apache or there, '' if apache or there else ' It is active when the license type is Apache-2.0.'


NOTICE_FILE = 'NOTICE'


def notice_text(project):
    """The NOTICE file of an Apache project: its name and the copyright line."""
    record = license_record(project)
    return f'{project_name(project)}\n{copyright_line(record) if record else ""}\n'


def apply_carry(project, one, add, remove):
    """One tick of the panel's last section. Returns (done sentence or '', refused sentence or ''). Removing moves the file to the recycle bin of the project."""
    project = clean_path(project)
    what = one['what']
    record = license_record(project)
    name = {'readme': 'README.md', 'license': record['file'] if record else LICENSE_FILE, 'notice': NOTICE_FILE}[what]
    target = project / name
    if remove and one['present'] and target.is_file():
        trash_path(project, target)
        if what == 'readme':
            set_readme_declined(project, True)                    # Z 2.20.25.8: the person unticked it: the default README is not made again behind their back
        return f'{name} removed (it is in the recycle bin)', ''
    if not (add and not one['present']):
        return '', ''
    if what == 'readme':
        set_readme_declined(project, False)
        apply_readme(project, readme_new_text(project))
        return 'README.md added', ''
    if what == 'license':
        if not record or record['type'] in ('', 'Custom'):
            return '', f'{name} was not added: choose a license type in Project > License settings first.'
        return f'{name} {write_license_file(project, record)}', ''
    if not record or record['type'] != 'Apache-2.0':
        return '', f'{name} was not added: it is for the Apache-2.0 license.'
    target.write_text(notice_text(project), encoding='utf-8')
    return f'{name} added', ''


def icon_line_state(project, one):
    """Z 2.20.25.2 (Luis): what one library line of the panel (ICO, SVG or PNG) shows for the project's library folder on the workbench. Ticked = the whole library is there; halfway = some of it is;
    unticked = none of it. `have` are the library names in the folder, `free` those with exactly Zygote's contents (Zygote put them there: unticking removes them), `kept` the person's own files of this
    format (other names, or a library name with other contents): they are never removed, the line only counts them (NEW). The box is always the person's to change."""
    wanted = icon_names(one)
    source, target = icon_source(one), icon_line_folder(project, one)
    if clean_path(project) == ZYGOTE_ROOT:                          # Zygote's own folder (the read-only view) carries the whole library in app_tree/assets: every line is ticked
        out = dict(present=True, state='checked', enabled=False, count=0, names=[], have=list(wanted), free=[], kept=[])
        out['tip'] = f'Zygote carries the whole library ({len(wanted)} files) in app_tree/assets; a project ticks it to bring it to its workbench.'
        return out
    have = [name for name in wanted if (target / name).is_file()]
    missing = [name for name in wanted if name not in have]
    free = [name for name in have if filecmp.cmp(source / name, target / name, shallow=False)]
    suffix = one.get('suffix', '.ico')
    own = [path.name for path in sorted(target.iterdir()) if path.is_file() and path.suffix.lower() == suffix and path.name not in free] if target.is_dir() else []
    state = 'unchecked' if not have else 'checked' if not missing else 'partial'
    out = dict(present=not missing and bool(have), state=state, enabled=True, count=len(missing), names=missing, have=have, free=free, kept=own)
    place = f'{LIBRARY_ROOTS[suffix]}\\'
    if own:
        out['stamp'] = f'{len(own)} YOURS'
    if not have:
        out['tip'] = f'Ticking brings the whole library ({len(wanted)} files) into {place} on the workbench.'
    elif not missing:
        out['tip'] = f'All {len(wanted)} are in {place}. Unticking removes them (to the recycle bin of the project).'
    else:
        shown = ', '.join(missing[:6]) + (f' and {len(missing) - 6} more' if len(missing) > 6 else '')
        out['tip'] = f'{len(have)} of {len(wanted)} are in {place}. Ticking adds the rest: {shown}. Unticking removes the ones that are there.'
    if own:
        out['tip'] += f' {len(own)} file{"s" if len(own) != 1 else ""} in it {"are" if len(own) != 1 else "is"} yours (not Zygote\'s): they stay, and so does the folder.'
    return out


def layout_state(project, read_only=False):
    """Every standard item with what this project has, for the panel on Update project's core. [] for Zygote's own folder and for a project that still keeps the older layout
    (that one is moved first). Each entry: the layout file's fields plus present, state ('checked' | 'unchecked' | 'partial'), enabled (the person may change the box),
    tip (the hover text), picture, count (files that would be added: the tree, an icon line), names (the icons missing). A folder or file counts as there in any letter case."""
    project = clean_path(project)
    if is_legacy_layout(project) or (project == ZYGOTE_ROOT and not read_only):          # Z 2.20.7: Zygote's own folder shows the same panel, read only
        return []
    names = {path.name.lower(): path for path in project.iterdir()}
    out = []
    for one in standard_layout():
        entry = dict(one, count=0, names=[], picture=layout_picture_for(one), tip=one.get('tip', ''))
        required = bool(one.get('required'))
        if one['kind'] == 'fixed':
            there = one['key'].lower() in names
            entry.update(present=there, state='checked', enabled=False)
        elif one['kind'] == 'carry':
            there, state, enabled, note = carry_state(project, one['what'])
            entry.update(present=there, state=state, enabled=enabled, tip=entry['tip'] + note)
        elif one['kind'] == 'tree':
            entry['names'] = tree_files_missing(project)
            entry['count'] = len(entry['names'])
            entry.update(present=not entry['count'], state='checked', enabled=False)
            if entry['count']:
                entry['tip'] += f' {entry["count"]} missing file{"s" if entry["count"] != 1 else ""} will be added when you press Continue.'
        elif one['kind'] == 'file':
            there = one['key'].lower() in names
            entry.update(present=there, state='checked', enabled=False, count=0 if there else 1)
            if not there:
                entry['tip'] += ' It will be added when you press Continue.'
        elif one['kind'] == 'icons':
            entry.update(icon_line_state(project, one))
        else:
            folder = layout_folder(project, one, names)
            if folder is None:
                entry.update(present=False, state='checked' if (one['default'] or required) else 'unchecked', enabled=not required)
            else:
                removable = folder_removable(folder, LAYOUT_NOTES / f'{one["key"]}.README.md')
                reason = folder_in_use(project, folder.relative_to(project).as_posix())
                entry.update(present=True, state='checked', enabled=not required and not reason, modified=not removable, in_use=reason)
                if reason:
                    entry['stamp'] = 'IN USE'
                    entry['tip'] += f' It is in use: {reason}. It cannot be unticked.'
                elif not required:
                    entry['tip'] += (' Unticking removes it (to the recycle bin of the project).' if removable
                                     else f' It holds {len(list(folder.iterdir()))} item(s) that are yours: it will not be removed, you remove it by hand.')
        if required:
            entry['stamp'] = 'REQUIRED'
        elif one.get('recommended') and not entry.get('stamp'):
            entry['stamp'] = 'RECOMMENDED'                       # Z 2.20.9 (Luis): the yellow word on what Zygote recommends for a new project (the data says which: "recommended" in standard_layout.json)
        if read_only:
            entry['enabled'] = False
        out.append(entry)
    return out


def apply_layout(project, add, remove):
    """Do what the panel said: make the items in `add` that are missing (the required ones that are missing are always made); remove the items in `remove`: a folder only
    when it holds nothing but what Zygote made (empty, or Zygote's README), else it is refused; an icon line moves the files with Zygote's names to the recycle bin of the
    project. Returns {'done': one sentence per change, 'refused': one sentence per removal that was not done}. Nothing that exists is changed otherwise."""
    project = clean_path(project)
    done, refused = [], []
    for one in layout_state(project):
        key = one['key']
        if one['kind'] == 'fixed':
            if not one['present']:
                (project / key).mkdir()                                  # Z 2.20.7: the zip folder is part of every project's shape, there from the start
                done.append(f'{key}\\ added')
            continue
        if one['kind'] == 'carry':
            line, refusal = apply_carry(project, one, key in add, key in remove)
            if line:
                done.append(line)
            if refusal:
                refused.append(refusal)
            continue
        if key in remove and one['present'] and one['kind'] == 'folder' and not one.get('required'):
            folder = layout_folder(project, one)
            if one.get('in_use'):
                refused.append(f'Could not remove {key}: it is in use ({one["in_use"]}).')
            elif one.get('modified'):
                old_place = ' It is the OLD place: this folder now lives in ' + one['home'] + ' (the housekeeper moves old ones).' if one.get('home') and folder.parent == project else ''
                refused.append(f'Could not remove {key}: it has been modified. Remove it by hand if you want.{old_place}')
            else:
                trash_path(project, folder)
                done.append(f'{key}\\ removed (it is in the recycle bin)')
        elif key in remove and one['kind'] == 'icons' and one.get('free'):
            folder = icon_line_folder(project, one)
            for name in one['free']:
                trash_path(project, folder / name)
            kept = f'; {len(one["kept"])} of yours stay' if one.get('kept') else ''
            if not any(folder.iterdir()):
                folder.rmdir()                                           # Z 2.20.25.2 (Luis): a library folder that is empty is not kept: the workbench stays clean
                kept += '; the empty folder is gone'
            done.append(f'icons: {len(one["free"])} moved to the recycle bin ({one["label"]}){kept}')
        elif (key in add or one.get('required')) and not one['present']:
            if one['kind'] == 'tree':
                for rel in tree_files_missing(project):
                    target = zpath(project, rel)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes((BASELINE / rel).read_bytes())
                done.append(f'{TREE}: {one["count"]} file{"s" if one["count"] != 1 else ""} added')
            elif one['kind'] == 'file':
                (project / key).write_text(start_here_text(project, project_name(project), read_version(project) or ''), encoding='utf-8')
                done.append(f'{key} added')
            elif one['kind'] == 'icons':
                target = icon_line_folder(project, one)
                if one['names']:
                    target.mkdir(parents=True, exist_ok=True)
                for name in one['names']:
                    shutil.copy2(icon_source(one) / name, target / name)
                done.append(f'icons: {len(one["names"])} added ({one["label"]})')
            else:
                folder = layout_home_path(project, one)
                folder.mkdir(parents=True)
                note = LAYOUT_NOTES / f'{key}.README.md'
                if note.is_file():
                    (folder / 'README.md').write_bytes(note.read_bytes())
                done.append(f'{key}\\ added')
    for rel in tree_files_missing(project):                 # Z 2.19.110: a project must end with every standard file (DOCTRINE.md, OPEN_PINS.md ...): a missing one is said loudly
        refused.append(f'{rel} is still missing after the update: it could not be added.')
    return {'done': done, 'refused': refused}


def give_optional_folders(project):
    """Z 2.19.126.52: a NEW project starts with every folder of the standard layout made (the optional ones too: Libs, extras, examples, test_files ...), empty but for Zygote's
    README note. Untick one in Update project's core to remove it. A folder that is there is left alone. Returns the keys made."""
    keys = [one['key'] for one in standard_layout() if one['kind'] == 'folder']
    return keys and apply_layout(project, keys, [])['done']


# ---- Contents: read and edit a text file inside Zygote (no process); every Save keeps what was there in zip\edits ----------------
MAX_TEXT_BYTES = 2_000_000
EDIT_NAME = re.compile(r'^edit_(\d{4,})\.zip$')


def edits_dir(project):
    return zip_folder(project) / 'edits'


def read_text_file(path):
    """{'text', 'bom', 'newline'} of a text file (UTF-8, no NUL bytes, up to 2 MB). Anything else raises: it is not offered as text."""
    path = Path(path)
    if not path.is_file():
        raise ZygoteError(f'Not a file: {path}')
    if path.stat().st_size > MAX_TEXT_BYTES:
        raise ZygoteError(f'{path.name} is larger than {MAX_TEXT_BYTES // 1_000_000} MB: not shown as text.')
    data = path.read_bytes()
    if b'\x00' in data:
        raise ZygoteError(f'{path.name} holds binary data: not shown as text.')
    bom = data.startswith(b'\xef\xbb\xbf')
    try:
        text = data[3:].decode('utf-8') if bom else data.decode('utf-8')
    except UnicodeDecodeError as error:
        raise ZygoteError(f'{path.name} is not UTF-8 text: not shown as text.') from error
    newline = '\r\n' if b'\r\n' in data else '\n'
    return {'text': text.replace('\r\n', '\n'), 'bom': bom, 'newline': newline}


def is_text_file(path):
    try:
        read_text_file(path)
    except ZygoteError:
        return False
    return True


def editable_in(project, path):
    """True when the file is inside the project and not in a sacred folder (.git, zip, .zygote\\user, credentials, logs, env)."""
    if project is None:
        return False
    try:
        rel = Path(path).resolve().relative_to(Path(project).resolve()).as_posix()
    except ValueError:
        return False
    return not is_sacred(rel)


def next_edit_name(project):
    folder = edits_dir(project)
    numbers = [int(m.group(1)) for m in (EDIT_NAME.match(p.name) for p in folder.glob('*.zip')) if m] if folder.is_dir() else []
    return f'edit_{max(numbers, default=0) + 1:04d}.zip'


def save_text_file(project, path, text, bom, newline):
    """Write the edited text back (same BOM and line endings as before). First the old file goes into zip\\edits\\edit_NNNN.zip
    (manifest.json holds the file and the moment; files\\<file> holds what was there). Returns the snapshot name."""
    project, path = Path(project), Path(path)
    if not editable_in(project, path):
        raise ZygoteError(f'{path.name} is read-only here (outside the project, or in a folder that belongs to this computer).')
    rel = path.resolve().relative_to(project.resolve()).as_posix()
    before = path.read_bytes()
    name = next_edit_name(project)
    edits_dir(project).mkdir(parents=True, exist_ok=True)
    manifest = {'file': rel, 'saved': now().isoformat(timespec='seconds'), 'bytes_before': len(before)}
    with zipfile.ZipFile(edits_dir(project) / name, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('manifest.json', json.dumps(manifest, indent=2))
        zf.writestr('files/' + rel, before)
    data = text.replace('\n', newline).encode('utf-8')
    path.write_bytes((b'\xef\xbb\xbf' if bom else b'') + data)
    return name


# ---- what Run does: the entry point of the mode (Project settings), else a real RUN.bat, else the settings panel opens -------------------
RUN_MODES = ('debug', 'runtime')           # a project keeps one run configuration per mode: runner, entry point, command line arguments


def check_mode(mode):
    if mode not in RUN_MODES:
        raise ZygoteError(f'unknown run mode: {mode} (use debug or runtime)')
    return mode


def run_settings(project, mode):
    """{'runner', 'entry', 'args'} of one mode ('' for what is not set). A project from before Z 2.5 has one entry point: it counts for runtime."""
    check_mode(mode)
    state = load_state(project)
    saved = dict(state.get('run', {}).get(mode, {}))
    if mode == 'runtime' and 'runtime' not in state.get('run', {}) and state.get('entry'):
        saved['entry'] = state['entry']
    return {'runner': saved.get('runner', ''), 'entry': saved.get('entry', ''), 'args': saved.get('args', '')}


ZYGOTE_ENTRY = 'app/main.py'                                    # where Zygote itself starts: the one special case (Run starts Zygote its own way; Deploy supplies this, saving nothing)


def own_entry(project):
    """The entry point Zygote knows for the project without being told: Zygote's own folder only ('' for every other project). Run and Deploy both ask here."""
    return ZYGOTE_ENTRY if clean_path(project) == ZYGOTE_ROOT else ''


ENTRY_DATA = Path(__file__).resolve().parents[1] / 'data' / 'entry_names.json'            # Z 2.19.126.23: the likely startup files, their folders and the size of the history are DATA, not code


def entry_data():
    """{'names', 'folders', 'history'} of app/data/entry_names.json. Loud when the file is missing or wrong: no list is typed in the code."""
    try:
        data = json.loads(Path(ENTRY_DATA).read_text(encoding='utf-8'))
        names, folders, history = list(data['names']), list(data['folders']), int(data['history'])
        extra = {key: data[key] for key in ('signatures', 'scan_folders', 'scan_suffixes', 'scan_max_files', 'scan_head_bytes', 'own_entry', 'starter', 'starter_language', 'starter_blank', 'starter_files', 'starter_top')}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'{ENTRY_DATA} is missing or wrong ({error}). It lists the likely startup files, their folders, the scan signatures and the history size.') from error
    return {'names': names, 'folders': folders, 'history': history, **extra}


def entry_candidates(project):
    """The files that may be the program's start, for the person to pick from: ENTRY_NAMES at the top of the project and in app and app_tree (never .zygote, deploy, zip
    or an environment). Relative paths with forward slashes. Zygote only lists; nothing is chosen or saved here."""
    root = clean_path(project)
    data = entry_data()
    named = [(folder + '/' if folder else '') + name for folder in data['folders'] for name in data['names'] if (root / folder / name).is_file()]
    return named + [one for one in scan_entries(root) if one not in named]


def scan_entries(root):
    """Z 2.19.126.87 (Luis): the little scanner. Reads the first part of the code files in the scan folders (entry_names.json) for a startup signature such as
    `if __name__ == '__main__'`. Relative paths, sorted, bounded by scan_max_files; unreadable files are skipped (they are not candidates). No process, no file written."""
    data = entry_data()
    found, seen = [], 0
    for folder in data['scan_folders']:
        base = Path(root) / folder
        if not base.is_dir():
            continue
        for path in sorted(one for one in base.iterdir() if one.is_file() and one.suffix in data['scan_suffixes']):
            seen += 1
            if seen > data['scan_max_files']:
                return found
            try:
                head = path.read_bytes()[:data['scan_head_bytes']].decode('utf-8', 'replace')
            except OSError:
                continue
            if any(mark in head for mark in data['signatures']):
                found.append(path.relative_to(root).as_posix())
    return found


def scan_folder_entries(folder):
    """The same scan on a folder that is not a project yet (the dropped code): the names found, relative to that folder."""
    return scan_entries(clean_path(folder))


def starter_text(files=None):
    """Z 2.20.12 (Luis): the words in a new project's starter main.py. Blank: it says blank and asks to hook up a chatbot and say what to build. Dropped files (a list of the names, or (count, names)):
    "let's build with the files you gave me", the names (the first ten, and it says so when there are more), and the same ask. A docstring only: nothing in it runs."""
    data = entry_data()
    if not files:
        return data['starter_blank']
    count, names = files
    top = data['starter_top']
    shown = names[:top]
    more = f', the first {top} are listed' if count > len(shown) else ''
    return data['starter_files'].format(count=f'{count:,}', top=more, names='\n'.join('  ' + one.replace('"', "'").replace('\\', '/') for one in shown))


def give_entry_point(project, suggested=(), files=None):
    """Z 2.19.126.87 (Luis): a NEW project sets its own entry point so the Runtime settings show one at once. Dropped code: the first suggestion that is a file in the project. Otherwise a small
    starter file (entry_names.json: own_entry, starter) is written where none exists, and that is the entry. Saved for Runtime only when Runtime has none. Returns the entry."""
    data = entry_data()
    root = clean_path(project)
    entry = next((one for one in suggested if (root / one).is_file()), '')
    if not entry:
        entry = data['own_entry']
        target = root / entry
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(starter_text(files), encoding='utf-8')                # Z 2.20.12: blank or about the dropped files
    from functional import languages                           # Z 2.19.126.88: the starter's language is picked, so its runner is known and the settings are filled in
    language, runner = '', ''
    if data['starter_language'] in languages.offered(project):
        language = languages.set_language(project, data['starter_language'])
        found = languages.real_runners(language, project=project)
        runner = found[0] if found else ''
    if not run_settings(project, 'runtime')['entry']:
        current = run_settings(project, 'runtime')
        set_run_settings(project, 'runtime', current['runner'] or runner, entry, current['args'])
    remember_run(project, entry, {})
    return entry


def run_all(project):
    return {mode: run_settings(project, mode) for mode in RUN_MODES}


def entry_relative(project, text):
    """Check a typed or dropped entry point: a file inside the project. Returns the relative path ('' for an empty text = no entry point)."""
    text = (text or '').strip().strip('"')
    if not text:
        return ''
    root = clean_path(project)
    path = Path(text)
    path = clean_path(path if path.is_absolute() else root / path)
    try:
        rel = path.relative_to(root)
    except ValueError:
        raise ZygoteError(f'{path} is outside the project folder {root}. The entry point must be a file inside the project.') from None
    if not path.is_file():
        raise ZygoteError(f'The entry point is not a file: {path}')
    return rel.as_posix()


def set_run_settings(project, mode, runner, entry, args):
    """Save one mode's runner, entry point (checked: a file inside the project) and command line arguments. Returns what was saved."""
    check_mode(mode)
    split_words(runner)                                          # Z 2.20.25.41 (Luis): a quote that is never closed is refused in words at Save; nothing is stripped or fixed silently
    split_words(args)
    saved = {'runner': (runner or '').strip(), 'entry': entry_relative(project, entry), 'args': (args or '').strip()}
    state = load_state(project)
    state.setdefault('run', {})[mode] = saved
    if mode == 'runtime':
        state.pop('entry', None)                                 # the single entry point of Z 2.4 lives in 'runtime' now
    save_state(project, state)
    return saved


ENTRY_OFFERED_KEY = 'entry_offered'


def placeholder_entry_blocks_run_bat(project):
    """Z 2.20.25.28 (handoff item 5): the new project's starter file (app/main.py: 'Hook up a chatbot', its own words) is the entry point Run takes FIRST, so a real RUN.bat the chat brought never ran. Returns the RUN.bat (relative path) when
    the runtime entry is still that untouched starter and a real RUN.bat exists; '' otherwise, and '' once the question was asked (the record). Nothing is changed by this."""
    project = clean_path(project)
    if load_state(project).get(ENTRY_OFFERED_KEY, False):
        return ''
    entry = run_settings(project, 'runtime')['entry']
    if entry != entry_data()['own_entry'] or not (project / entry).is_file():
        return ''
    text = (project / entry).read_text(encoding='utf-8', errors='replace')
    if 'Hook up a chatbot (Chatbot window)' not in text:
        return ''
    return default_entry(project)


def clear_placeholder_entry(project, clear):
    """The answer to the question: Yes clears the runtime entry (Run then starts the RUN.bat; the starter file stays, to be deleted by the person); either answer is recorded, asked once."""
    project = clean_path(project)
    if clear:
        current = run_settings(project, 'runtime')
        set_run_settings(project, 'runtime', current['runner'], '', current['args'])
    state = load_state(project)
    state[ENTRY_OFFERED_KEY] = True
    save_state(project, state)


def run_history(project):
    """{'entry': [recent entry points], 'args': {'debug': [...], 'runtime': [...]}}, newest first. It lives in THIS computer's file (never in a ZIP, never deployed): only a
    convenience for trying things. A deployed package carries the current entry point and arguments only."""
    saved = load_state(project).get('run_history', {})
    return {'entry': list(saved.get('entry', [])), 'args': {mode: list(saved.get('args', {}).get(mode, [])) for mode in RUN_MODES}}


def remember_run(project, entry, args):
    """Push the entry point (once for both modes) and each mode's arguments ({mode: text}) to the front of their lists: the same text moves up instead of repeating, and the lists
    keep the last few (entry_names.json: history). Empty texts are not remembered."""
    size = entry_data()['history']
    state = load_state(project)
    saved = state.setdefault('run_history', {})
    found = [entry] + [word for word in saved.get('entry', []) if word != entry] if entry else list(saved.get('entry', []))
    saved['entry'] = found[:size]
    held = saved.setdefault('args', {})
    for mode in RUN_MODES:
        text = (args.get(mode) or '').strip()
        old = list(held.get(mode, []))
        held[mode] = ([text] + [word for word in old if word != text] if text else old)[:size]
    save_state(project, state)
    return run_history(project)


def other_mode(mode):
    return 'runtime' if check_mode(mode) == 'debug' else 'debug'


def other_mode_values(project, mode):
    """What Run could take from the other mode when this mode's field is EMPTY and the other's is filled: {'runner': text, 'args': text} with only those fields. {} when nothing
    qualifies. Nothing is changed here: Run asks first."""
    mine, theirs = run_settings(project, mode), run_settings(project, other_mode(mode))
    return {field: theirs[field] for field in ('runner', 'args') if not mine[field] and theirs[field]}


def use_other_mode(project, mode, values):
    """The person said Yes: put these values (from other_mode_values) into this mode's saved settings; it is theirs from then on. Returns what was saved."""
    mine = run_settings(project, mode)
    mine.update({field: values[field] for field in ('runner', 'args') if field in values})
    return set_run_settings(project, mode, mine['runner'], mine['entry'], mine['args'])


OUTPUT_FIELDS = ('runner', 'open_by_association')


def output_settings(project):
    """{'runner': the OUTPUT FILE RUNNER command line ('' = none), 'open_by_association': bool, default False}: what to do with the file the program writes. Saved with the project.
    A command line entry, an absolute path allowed; there is no special Deploy handling."""
    saved = load_state(project).get('output', {})
    return {'runner': str(saved.get('runner', '')).strip(), 'open_by_association': bool(saved.get('open_by_association', False))}


def set_output_settings(project, runner, open_by_association):
    state = load_state(project)
    saved = {'runner': (runner or '').strip(), 'open_by_association': bool(open_by_association)}
    if saved['runner'] or saved['open_by_association']:
        state['output'] = saved
    else:
        state.pop('output', None)
    save_state(project, state)
    return output_settings(project)


def entry_point(project, mode='runtime'):
    return run_settings(project, mode)['entry'] or None


def set_entry_point(project, text, mode='runtime'):
    """Save only the entry point of a mode (an empty text clears it). Returns what was saved."""
    current = run_settings(project, mode)
    return set_run_settings(project, mode, current['runner'], text, current['args'])['entry']


def current_mode(project):
    return run_mode(project)


def run_choice(project, mode=None):
    """('entry', rel) when the project has an entry point for its current mode (debug or runtime); ('bat', rel) when its RUN.bat is a real one;
    ('panel', reason) when there is nothing to run yet (no RUN.bat, or the placeholder RUN.bat Zygote adds to a plain folder)."""
    mode = check_mode(mode) if mode else current_mode(project)          # mode: ask about one mode whatever the project is set to
    entry = entry_point(project, mode)
    if entry:
        if not (Path(project) / entry).is_file():
            raise ZygoteError(f'The {mode} entry point {entry} is not in the project any more. Set it again in Settings > Project settings….')
        return 'entry', entry
    try:
        rel = run_bat_in(project)
    except ZygoteError:
        return 'panel', f'no {mode} entry point is set, and the project has no RUN.bat'
    if (Path(project) / rel).read_bytes() == (BASELINE / 'bat' / 'RUN.bat').read_bytes():
        return 'panel', f'no {mode} entry point is set, and RUN.bat is still the placeholder'
    return 'bat', rel


def split_words(text):
    """A command line typed by a person, cut into words. Quotes group words and are removed; backslashes stay (Windows paths).
    Z 2.20.25.41: a quote that is never closed is said in words (it used to leave a stray quote on the program's path, or raise a bare ValueError)."""
    import shlex
    lexer = shlex.shlex(text or '', posix=False)
    lexer.whitespace_split = True
    try:
        return [word[1:-1] if len(word) > 1 and word[0] == word[-1] and word[0] in '"\'' else word for word in lexer]
    except ValueError as error:
        raise ZygoteError(f'A quote is never closed in: {text}. Close it, or take it out. Nothing is stripped for you.') from error


PYTHON_DOWNLOAD = 'https://www.python.org/downloads/windows/'
STORE_FOLDER = 'windowsapps'                                   # Z 2.20.25.41 (Luis, DOCTRINE): the Microsoft Store alias folder; nothing from it is ever run


def is_store_alias(path):
    """True when a path sits in the Microsoft Store's WindowsApps folder (the `python.exe` alias that opens the Store or a Store Python). Read from the text of the path: nothing is started."""
    return STORE_FOLDER in [part.lower() for part in re.split(r'[\\/]+', str(path))]


def find_runner(project, program):
    """The file of a runner word. Z 2.20.25.41 (Luis): the project's own environments first (.zygote/env, then app_tree/env), then the PATH WITHOUT its Microsoft Store entries.
    A Store alias is never run and never a fallback: when it is all there is, the words say so and give the download of a real Python. Raises when the runner is nowhere."""
    for rel in (() if os.path.isabs(program) else (DOT + '/env/Scripts', DOT + '/env/bin', TREE + '/env/Scripts', TREE + '/env/bin')):      # a full path names its own file: it is not looked for inside the environments
        for name in (program, program + '.exe'):
            candidate = Path(project) / rel / name
            if candidate.is_file():
                return str(candidate)
    if Path(program).is_file():
        if is_store_alias(program):
            raise ZygoteError(store_words(program))
        return program
    kept = [one for one in os.environ.get('PATH', '').split(os.pathsep) if one and not is_store_alias(one)]
    found = shutil.which(program, path=os.pathsep.join(kept))
    if found:
        return found
    alias = shutil.which(program)
    if alias and is_store_alias(alias):
        raise ZygoteError(store_words(alias))
    raise ZygoteError(f'The runner "{program}" was not found in the project environment (.zygote\\env or app_tree\\env) or on the PATH. '
                      f'Install it there, or change the runner in Settings > Project settings\u2026.')


def store_words(path):
    return (f'The only "{Path(path).name}" found is the Microsoft Store alias ({path}). Zygote never runs anything from the Microsoft Store: it is not started and nothing else is tried in its place. '
            f'Install a real Python from {PYTHON_DOWNLOAD} (tick "Add python.exe to PATH"), or put the project\'s own environment in app_tree\\env, then press Run again.')


def runner_choice(project, program):
    """(the file of the runner word, the reason it was chosen), for the Log: where the file sits says which rule found it."""
    found = find_runner(project, program)
    here = Path(found).resolve()
    for rel in (DOT + '/env', TREE + '/env'):
        if here.is_relative_to((Path(project) / rel).resolve()):
            return found, f'the project environment ({rel})'
    if Path(program).is_file() and Path(program) == Path(found):
        return found, 'the runner field names this file'
    return found, 'the PATH (Microsoft Store entries skipped)'


def command_text(runner, entry, args):
    """The command as the settings panel shows it (not looked up, not started)."""
    words = [(runner or '').strip() or '(opened by Windows)', entry or '(no entry point)', (args or '').strip()]
    return ' '.join(word for word in words if word)


def refresh_path():
    """Windows: add to this program's own PATH the folders Windows has now and this program lacks (a program installed after Zygote started, such as Ollama,
    is otherwise not found by the shells and runs started from here). Nothing is removed. Other systems: nothing."""
    if os.name != 'nt':
        return
    import pathsetup
    current = [entry for entry in os.environ.get('PATH', '').split(os.pathsep) if entry]
    known = {os.path.normcase(os.path.normpath(entry)) for entry in current}
    added = [entry for entry in pathsetup.registry_entries() if os.path.normcase(os.path.normpath(entry)) not in known]
    if added:
        os.environ['PATH'] = os.pathsep.join(current + added)


def shell_command():
    """The words that start a command prompt (for the Console's Shell button): the Windows command interpreter, or the user's shell elsewhere.
    On Windows the PATH is refreshed first (refresh_path), so a program installed a moment ago is found in the new shell."""
    refresh_path()
    if os.name == 'nt':
        return [os.environ.get('COMSPEC', 'cmd.exe')]
    return [os.environ.get('SHELL', '/bin/sh')]


def arguments_for(project, paths):
    """Dropped files as the text of a command line: a path inside the project relative to it, any other whole; a path with spaces in quotes."""
    words = []
    for path in paths:
        path = Path(path)
        try:
            shown = path.relative_to(Path(project)).as_posix() or '.'
        except ValueError:
            shown = str(path)
        words.append(f'"{shown}"' if ' ' in shown else shown)
    return ' '.join(words)


def entry_command_why(project, mode, args=None):
    """(the words that run the entry point of a mode, why this runner was chosen), or (None, '') when the mode has no runner (Windows opens the file). Nothing is started.
    args: the arguments for this one run instead of the saved ones (files dropped on the run icon); nothing is saved.
    Z 2.20.25.41 (Luis): a word that carries one stray quote stops the run in words, so a bad path never reaches Windows."""
    saved = run_settings(project, check_mode(mode))
    if not saved['runner']:
        return None, ''
    words = split_words(saved['runner'])
    words[0], why = runner_choice(project, words[0])
    words = words + [str(Path(project) / saved['entry'])] + split_words(saved['args'] if args is None else args)
    for word in words:
        if word.count('"') % 2:
            raise ZygoteError(f'The run command has a stray quote in {word!r}. Check the runner and the arguments in Settings > Project settings\u2026; nothing was started.')
    return words, why


def entry_command(project, mode, args=None):
    """The words that run the entry point of a mode with its runner (nothing is started). None when the mode has no runner: Windows opens the file."""
    return entry_command_why(project, mode, args)[0]


def run_entry_command(project, mode, args=None):
    """Start the entry point of a mode with its runner and arguments. 1 process per press of Run, and only when the console box is NOT ticked
    (ticked: the window runs the same words in its Console tab, see entry_command).
    With no runner the file goes to Windows (its own program for the type), with the arguments when there are any. Returns the command text."""
    saved = run_settings(project, check_mode(mode))
    saved['args'] = saved['args'] if args is None else args
    path = Path(project) / saved['entry']
    command = entry_command(project, mode, args)
    if command is None:
        if not hasattr(os, 'startfile'):
            raise ZygoteError(f'Opening {path} needs Windows (os.startfile is missing on this system)')
        try:
            os.startfile(str(path), arguments=saved['args'], cwd=str(project))
        except OSError as error:
            raise ZygoteError(f'{path.name} could not be started: {plain_os_error(error)}') from error
        return command_text('', saved['entry'], saved['args'])
    subprocess.Popen(command, cwd=str(project))
    return ' '.join(command)


# ---- the look of a project (Project preferences: kept with the project, never global) -------------------------------------------------
def look(project):
    """(light, outer color or None) saved for this project. A project that has none looks like the default: dark, the theme's own color."""
    state = load_state(project)
    return state.get('theme', 'dark') == 'light', state.get('outer_color') or None


def save_look(project, light, outer):
    state = load_state(project)
    state['theme'] = 'light' if light else 'dark'
    if outer:
        state['outer_color'] = outer
    else:
        state.pop('outer_color', None)
    save_state(project, state)


TEXT_COLOR_KEYS = ('menu_text', 'title_text', 'dialog_text')           # Z 2.19.89: the colors of the words, chosen in the Color panel (None = the theme's own)


def check_text_colors(colors):
    """The three text colors as they are saved: every key, each '#rrggbb' or None. Anything else is refused, never repaired."""
    if not isinstance(colors, dict) or set(colors) - set(TEXT_COLOR_KEYS):
        raise ZygoteError(f'The text colors must be a table with the keys {", ".join(TEXT_COLOR_KEYS)}.')
    out = {}
    for key in TEXT_COLOR_KEYS:
        value = colors.get(key) or None
        if value is not None and not (isinstance(value, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', value)):
            raise ZygoteError(f'The color of {key} must look like #1a7a1a, not {value!r}.')
        out[key] = value.lower() if value else None
    return out


def text_colors(project):
    """(menu_text, title_text, dialog_text) colors saved for this project as a table; None for a color the project never chose."""
    return check_text_colors(load_state(project).get('text_colors') or {})


def save_text_colors(project, colors):
    state = load_state(project)
    colors = check_text_colors(colors)
    if any(colors.values()):
        state['text_colors'] = colors
    else:
        state.pop('text_colors', None)
    save_state(project, state)


# ---- Developer, organization and license of a project (Project > License settings…, Project > New…); the record travels in the project's config ------------------
LICENSE_DEFAULTS_FILE = Path(__file__).resolve().parents[1] / 'data' / 'license_defaults.json'
LICENSE_TEXTS = zpath(ZYGOTE_ROOT, 'assets', 'licenses')              # the standard license texts, as data (Apache, GPL and MPL word for word)
LICENSE_TYPES = ('MIT', 'Apache-2.0', 'BSD-3-Clause', 'GPL-3.0', 'MPL-2.0', 'Custom')
LICENSE_FILE = 'LICENSE'
LICENSE_KEYS = ('developer', 'developer_copyright', 'organization', 'organization_copyright', 'year', 'type', 'file')


def license_defaults():
    """What a project starts with: the names Luis declared in data/license_defaults.json, this year, no license type yet."""
    try:
        data = json.loads(LICENSE_DEFAULTS_FILE.read_text(encoding='utf-8'))
        return {'developer': str(data['developer']), 'developer_copyright': bool(data['developer_copyright']), 'organization': str(data['organization']),
                'organization_copyright': bool(data['organization_copyright']), 'year': str(now().year), 'type': str(data.get('type', '')), 'file': LICENSE_FILE}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The license defaults cannot be read ({LICENSE_DEFAULTS_FILE}): {error}') from error


def check_license(record):
    """The record as it is saved (every key, the right kinds). A wrong type or an unsafe file path is refused, never repaired."""
    if not isinstance(record, dict):
        raise ZygoteError('The license record must be a table of settings.')
    out = {'developer': str(record.get('developer', '')).strip(), 'developer_copyright': bool(record.get('developer_copyright', False)),
           'organization': str(record.get('organization', '')).strip(), 'organization_copyright': bool(record.get('organization_copyright', False)),
           'year': str(record.get('year', '')).strip(), 'type': str(record.get('type', '')).strip(), 'file': str(record.get('file', '') or LICENSE_FILE).strip().replace('\\', '/')}
    if out['type'] and out['type'] not in LICENSE_TYPES:
        raise ZygoteError(f'The license type {out["type"]!r} is not one of: {", ".join(LICENSE_TYPES)}.')
    if out['year'] and not re.fullmatch(r'\d{4}(\s*[-,]\s*\d{4})*', out['year']):
        raise ZygoteError(f'The year {out["year"]!r} is not a year (write 2026 or 2024-2026).')
    if out['file'].startswith('/') or re.match(r'^[A-Za-z]:', out['file']) or '..' in out['file'].split('/'):
        raise ZygoteError(f'The license file {out["file"]!r} must be a path inside the project.')
    return out


def license_record(project):
    """The saved record, or None when the project has none yet."""
    saved = load_state(project).get('license')
    return check_license(saved) if saved else None


def save_license(project, record):
    state = load_state(project)
    state['license'] = check_license(record)
    save_state(project, state)
    return state['license']


def copyright_names(record):
    return ', '.join(name for name, ticked in ((record['developer'], record['developer_copyright']), (record['organization'], record['organization_copyright'])) if ticked and name)


def copyright_line(record):
    """The copyright line of a license record: "\u00a9 2026 Luis R. Lopez, RedHorseVR." ('' when nobody is ticked). The ONE place that spells it (the panel's live line and license_notice)."""
    names = copyright_names(record)
    return f'\u00a9 {record["year"] + " " if record["year"] else ""}{names}.' if names else ''


def license_notice(project):
    """The one line a project shows (About box, deploy.json): "© 2026 Luis R. Lopez, RedHorseVR. Licensed under MIT (see LICENSE)." A missing part is left out; '' when
    the project has no record or nothing to say."""
    record = license_record(project)
    if not record:
        return ''
    parts = []
    if copyright_line(record):
        parts.append(copyright_line(record))
    if record['type']:
        if record['type'] == 'Custom':
            parts.append(f'License: see {record["file"]}.')
        else:
            parts.append(f'Licensed under {record["type"]}' + (f' (see {record["file"]}).' if (Path(project) / record['file']).is_file() else '.'))
    return ' '.join(parts)


def license_text(record):
    """The text of a standard license for this record (the copyright line filled in where the license has one). Custom has no standard text: raises."""
    if record['type'] not in LICENSE_TYPES or record['type'] == 'Custom':
        raise ZygoteError('A custom license has no standard text: put your own file in the project and choose it.')
    text = (LICENSE_TEXTS / f'{record["type"]}.txt').read_text(encoding='utf-8')
    line = f'Copyright (c) {record["year"] + " " if record["year"] else ""}{copyright_names(record) or "the authors"}'
    return text.replace('{copyright}', line)


def own_license_file(project, record=None):
    """The project's license file as the License settings box shows it: the file's relative name when the project has a license file that is its own (the record says
    Custom, or the record has no type and the LICENSE file is there), else ''. A LICENSE that Zygote wrote for a standard type is not "its own"."""
    record = record or license_record(project) or {'type': '', 'file': LICENSE_FILE}
    if record['type'] not in ('', 'Custom'):
        return ''
    return record['file'] if (clean_path(project) / record['file']).is_file() else ''


def license_file_in_the_way(project, record):
    """True when a standard type would be written and the project's file of that name holds something else (so the person is asked first)."""
    record = check_license(record)
    target = clean_path(project) / record['file']
    if record['type'] in ('', 'Custom') or not target.is_file():
        return False
    return target.read_text(encoding='utf-8', errors='replace') != license_text(record)


def backup_license(project, rel):
    """Rename a license file to <name>.old (never a delete); when that name is taken, to <name>.<date time>.old, then with a number. Returns the new name."""
    root = clean_path(project)
    source = root / rel
    stamp = now().strftime('%Y%m%d-%H%M%S')
    target, number = root / f'{rel}.old', 1
    if target.exists():
        target = root / f'{rel}.{stamp}.old'
    while target.exists():
        number += 1
        target = root / f'{rel}.{stamp}-{number}.old'
    source.rename(target)
    return target.name


def write_license_file(project, record, replace=False):
    """Put the license file in the project: 'written' (there was none), 'replaced' (replace=True: the old one was renamed to LICENSE.old first), 'kept' (a file of that
    name exists and replace is False: never replaced), 'none' (no type, or Custom)."""
    record = check_license(record)
    if not record['type'] or record['type'] == 'Custom':
        return 'none'
    target = clean_path(project) / record['file']
    status = 'written'
    if target.exists():
        if not replace:
            return 'kept'
        if target.read_text(encoding='utf-8', errors='replace') == license_text(record):
            return 'kept'                                          # the same text is there already: nothing to back up
        backup_license(project, record['file'])
        status = 'replaced'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(license_text(record), encoding='utf-8')
    return status


def adopt_license_file(project, source):
    """Browse in the License settings box: a license file the person found. One inside the project is used where it is; one outside is copied to LICENSE (an old LICENSE
    is renamed to LICENSE.old first). Returns the relative name the record takes (type Custom)."""
    root, source = clean_path(project), clean_path(source)
    if not source.is_file():
        raise ZygoteError(f'The license file is not a file: {source}')
    rel = project_relative(root, source)
    if rel:
        return rel
    target = root / LICENSE_FILE
    if target.exists():
        backup_license(root, LICENSE_FILE)
    shutil.copy2(source, target)
    return LICENSE_FILE


def new_project_base(folder):
    """Z 2.20.2 (Luis): the folder a new project is offered in: NEXT TO the project that is open (or that Zygote was started in), never inside it. `folder` is that project, or a folder inside one
    (the walk up finds the nearest one that has .zygote); the answer is its parent. A folder that is in no project is offered as it is."""
    folder = clean_path(folder)
    for one in [folder, *folder.parents]:
        if (one / DOT).is_dir():
            return one.parent
    return folder


def check_new_project(parent, name):
    """The folder a new project would be: parent/name. The name must be a plain folder name and the folder must not be there already (nothing is ever overwritten)."""
    parent = Path(parent)
    if not parent.is_dir():
        raise ZygoteError(f'The folder {parent} is not there.')
    check_item_name((name or '').strip())
    folder = parent / name.strip()
    if folder.exists():
        raise ZygoteError(f'{folder} is there already. Pick another name or another folder (a new project never replaces a folder).')
    return folder


def create_project(parent, name, record, code=None, keep_out=()):
    """Project > New…: make the folder, give it the Zygote baseline, the license record and (for a standard license) its file. Returns the folder.
    Z 2.19.126.54: `code` = a folder dropped on the panel: its files are zipped and held in the project (hold_existing_code) for the first send to the chat."""
    folder = check_new_project(parent, name)
    record = dict(record)
    source = record.pop('source', '')                          # a license file found with Browse… in the dialog
    record = check_license(record)
    folder.mkdir()
    try:
        adopt_project(folder, name.strip())
        set_project_name(folder, name.strip())
        if source:
            record.update(type='Custom', file=adopt_license_file(folder, source))
        save_license(folder, record)
        write_license_file(folder, record)
        update_core(folder)                                        # the project starts with its own copy of this Zygote: its first open asks nothing
        give_languages(folder)                                     # Z 2.19.126.52: and its own language files, so a new project can set its languages
        give_optional_folders(folder)                              # Z 2.19.126.52: every optional folder of the standard layout (Libs, extras, examples, test_files ...) is made, empty
        give_default_icon(folder)                                  # Z 2.20.25.2 (Luis): the product's icons folder starts with the default icon only
        if code:
            hold_existing_code(folder, code, keep_out)             # Z 2.19.126.54: the dropped code, zipped, waits in the project for the chat (Z 2.20.25.24: without the ticked big folders)
            if keep_out:
                keep_out_folders(folder, code, keep_out)           # Z 2.20.25.24: those come into the project whole, labelled .zignore and listed in .gitignore
                state = load_state(folder)                         # Z 2.20.25.25 (Luis): the intro tells the chat WHAT was left out of the ZIP, so it can ask about it and judge it (a record of this computer, read by the intro words)
                state[HELD_OUT_KEY] = list(keep_out)
                save_state(folder, state)
        if code:                                               # Z 2.20.25.28 (handoff item 2): a project made from dropped code keeps its secrets under app_tree/user, which carries the .zignore label from the start (never in a ZIP or a push)
            secrets = clean_path(folder) / 'app_tree' / 'user'
            secrets.mkdir(parents=True, exist_ok=True)
            set_zignore(folder, secrets, True)
        give_entry_point(folder, files=dropped_listing(code if isinstance(code, (list, tuple)) else [code]) if code else None)       # Z 2.19.126.87: the new project names its own entry point (main.py) and Runtime shows it; Z 2.20.12: its words say blank, or name the files given
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)                  # a half-made project is not left behind
        raise
    return clean_path(folder)


def give_default_icon(project):
    """Z 2.20.25.2 (Luis): a NEW project's app_tree/assets/icons holds one file, the default icon (Zygote's own zygote.ico: the stamped Zygote on white), and it is the project's program icon until the person picks
    another (a pick is copied in beside it). The icon library is not given: it comes only with the ticks in Configuration > IDE settings. A project that already has that file keeps it."""
    target = icons_dir(project) / ICON_FILE.name
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ICON_FILE, target)
    state = load_state(project)
    if not state.get('icon'):
        state['icon'] = target.relative_to(clean_path(project)).as_posix()
        save_state(project, state)
    return target


def give_languages(project):
    """Z 2.19.126.52: a new project gets its own copy of the installed Zygote's .zygote\\languages (the .lang files), so its languages can be set. Only a project
    that has none is given them: a project's own language files are never replaced. Loud when this Zygote has none (a deployment without them is broken). Returns the file count."""
    own = clean_path(project) / DOT / 'languages'
    source = ZYGOTE_ROOT / DOT / 'languages'
    if own.is_dir():
        return 0
    if not source.is_dir():
        raise ZygoteError(f'This Zygote has no {source}: the language files are a required part of it. Deploy it again with Languages ticked in dependencies.json.')
    shutil.copytree(source, own, ignore=shutil.ignore_patterns('__pycache__'))
    return sum(1 for item in own.iterdir() if item.is_file())


# ---- Project history: .zygote\notes\PROJECT_HISTORY.json (travels with the project; dates are inside the data) ---------------------
HISTORY_REL = TREE + '/notes/PROJECT_HISTORY.json'


def history_path(project):
    return Path(project) / HISTORY_REL


def load_history(project):
    path = history_path(project)
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except ValueError as error:
        raise ZygoteError(f'{path} is damaged ({error}). Fix or delete it.') from error


def save_history(project, data):
    path = history_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json_whole(path, data)


def record_event(project, what, drop=None):
    """Add one dated line to the project's history. Only a project that has an app tree keeps a history (a plain folder is left alone).
    The first line also records the Zygote version the history started with. True when written."""
    if not (Path(project) / TREE).is_dir():
        return False
    data = load_history(project)
    tool = tool_version()
    if not data:
        data = {'started_with': tool, 'last_upgraded_to': tool, 'events': []}
    event = {'when': now().isoformat(timespec='seconds'), 'zygote': tool, 'what': what}
    if drop:
        event['drop'] = drop                                   # {zip, before, after, changed, kept, overridden}: what a dropped ZIP did, for the history window
    data['events'].append(event)
    save_history(project, data)
    return True


def note_tool_version(project):
    """When a project is opened: the first time it starts the history; later, a line only when the running Zygote differs from the last one
    that opened it. Returns the line written, or None."""
    if not (Path(project) / TREE).is_dir():
        return None
    data = load_history(project)
    tool = tool_version()
    if not data:
        line = f'History started: first opened with Zygote {tool}'
    elif data.get('last_upgraded_to') != tool:
        before = data.get('last_upgraded_to')
        line = f'Opened with Zygote {tool} (before: {before}; {version_direction(before, tool)})'
    else:
        return None
    record_event(project, line)
    data = load_history(project)
    data['last_upgraded_to'] = tool
    save_history(project, data)
    return line


# ---- History archive: the entries up to a chosen one are packed into a ZIP in the notes folder and replaced by one line ------------------
ARCHIVE_PREFIX = 'HISTORY_ARCHIVE_'


def entry_count(event):
    """How many real entries an event stands for (an archive line stands for the ones inside it)."""
    return event['archive']['count'] if event.get('archive') else 1


def archive_history(project, last_index):
    """Pack events 0..last_index into HISTORY_ARCHIVE_<number>.zip (events.json inside) and put one archive line in their place. The ZIP is written and read back
    before the history changes. Returns the archive line (a dict with 'archive': zip, count, first, last)."""
    data = load_history(project)
    events = data.get('events', [])
    if not 0 <= last_index < len(events):
        raise ZygoteError('There is no such history entry to archive up to.')
    packed = events[:last_index + 1]
    folder = history_path(project).parent
    number = 1
    while (folder / f'{ARCHIVE_PREFIX}{number:03d}.zip').exists():
        number += 1
    name = f'{ARCHIVE_PREFIX}{number:03d}.zip'
    with zipfile.ZipFile(folder / name, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('events.json', json.dumps(packed, indent=2))
    if len(read_archive(project, name)) != len(packed):
        raise ZygoteError(f'{name} could not be read back: the history was not changed.')
    count = sum(entry_count(one) for one in packed)
    line = {'when': packed[0]['when'], 'zygote': tool_version(), 'what': f'Archived {count} entries', 'archive': {'zip': name, 'count': count, 'first': packed[0]['when'], 'last': packed[-1]['when']}}
    data['events'] = [line] + events[last_index + 1:]
    save_history(project, data)
    return line


def read_archive(project, name):
    """The events inside an archive ZIP of this project's notes folder."""
    path = history_path(project).parent / name
    if not path.is_file():
        raise ZygoteError(f'The archive {name} was not found in {path.parent}.')
    with zipfile.ZipFile(path) as archive:
        return json.loads(archive.read('events.json').decode('utf-8'))


def unpack_archive(project, name):
    """Put the entries of an archive back into the history for good (the archive line is replaced by them). The ZIP stays on disk."""
    data = load_history(project)
    events = data.get('events', [])
    for index, event in enumerate(events):
        if event.get('archive', {}).get('zip') == name:
            data['events'] = events[:index] + read_archive(project, name) + events[index + 1:]
            save_history(project, data)
            return
    raise ZygoteError(f'The history has no line for the archive {name}.')


def history_text(project):
    """The history as plain text for the Project history window."""
    data = load_history(project)
    if not data:
        raise ZygoteError('This project has no history yet. It starts when the project is opened with a .zygote folder in it.')
    lines = [f'Started with Zygote:       {data.get("started_with", "?")}',
             f'Last opened with Zygote:   {data.get("last_upgraded_to", "?")}', '', 'Events (oldest first):']
    for event in data.get('events', []):
        lines.append(f'  {datetime.datetime.fromisoformat(event["when"]):%Y-%m-%d %H:%M}   [Zygote {event.get("zygote", "?")}]   {event.get("what", "")}')
    return '\n'.join(lines) + '\n'


# ---- Edit button of Project help ------------------------------------------------------------------------------------------
def edit_file(path):
    """Open a file in a text editor: the program chosen for its type in Settings > Tools, else Notepad. 1 process per press."""
    path = Path(path)
    if not path.is_file():
        raise ZygoteError(f'The file was not found: {path}')
    run_program(program_for(path) or NOTEPAD, path)


# ---- the test dialog: list the tests, run them once per press, follow the output line by line ---------------------------------------
TESTS_REL = TREE + '/tests'


def list_tests(project):
    """The tests found in app_tree\\tests\\test*.py as ids 'module.Class.test_name', read from the source (no process)."""
    import ast
    folder = Path(project) / TESTS_REL
    if not folder.is_dir():
        raise ZygoteError(f'This project has no tests folder ({TESTS_REL.replace("/", chr(92))}).')
    ids = []
    for path in sorted(folder.glob('test*.py')):
        try:
            tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
        except SyntaxError as error:
            raise ZygoteError(f'{path.name} cannot be read: {error}') from error
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                ids.extend(f'{path.stem}.{node.name}.{item.name}' for item in node.body
                           if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith('test'))
    if not ids:
        raise ZygoteError(f'No tests were found in {folder}.')
    return ids


def test_python(project):
    """The project's own Python (its .zygote\\env). Raises when it has none: a test run never borrows another interpreter."""
    for rel in (DOT + '/env/Scripts/python.exe', DOT + '/env/bin/python'):
        if (Path(project) / rel).is_file():
            return str(Path(project) / rel)
    raise ZygoteError(f'This project has no environment ({DOT}\\env), so its tests cannot run. Run the project once so its environment is built.')


def test_command(project):
    return [test_python(project), '-m', 'unittest', 'discover', '-s', TESTS_REL, '-v']


class TestStream:
    """Reads the verbose output of `python -m unittest -v` as it arrives and says which test started and how each ended.
    feed(text) returns events: ('start', id) and ('done', id, status). Output that is not a test line is ignored here."""
    __test__ = False
    HEAD = re.compile(r'^(\w+) \(([\w.]+)\)(.*)$')
    PARTIAL = re.compile(r'^(\w+) \(([\w.]+)\) \.\.\.')
    STATUSES = ('ok', 'FAIL', 'ERROR', 'expected failure', 'unexpected success')

    def __init__(self):
        self.buffer = ''
        self.pending = None             # a test whose line has been seen but whose result has not
        self.announced = None           # the test already announced from a half-written line

    @staticmethod
    def test_id(name, dotted):
        return dotted if dotted.endswith('.' + name) else f'{dotted}.{name}'

    @classmethod
    def status_of(cls, text):
        text = text.strip()
        return text if text in cls.STATUSES or text.startswith('skipped') else None

    def feed(self, text):
        self.buffer += text
        lines = self.buffer.split('\n')
        self.buffer = lines.pop()
        events = []
        for line in lines:
            events.extend(self.line(line.rstrip('\r')))
        match = self.PARTIAL.match(self.buffer)
        if match:
            found = self.test_id(match.group(1), match.group(2))
            if found != self.announced:
                self.announced = found
                self.pending = found
                events.append(('start', found))
        return events

    def line(self, line):
        events = []
        head = self.HEAD.match(line)
        if head:
            found = self.test_id(head.group(1), head.group(2))
            if found != self.announced:
                events.append(('start', found))
            self.announced = None
            self.pending = found
            rest = head.group(3)
            status = self.status_of(rest[5:]) if rest.startswith(' ... ') else None
        elif self.pending is not None:
            status = self.status_of(line.rsplit(' ... ', 1)[1] if ' ... ' in line else line)
        else:
            return events
        if status is not None:
            events.append(('done', self.pending, status))
            self.pending = None
        return events


# ---- the folder view's own file operations (no Qt in here: a window, or later a web page, calls these) ---------------------
TRASH_REL = '.zygote/user/trash'
PROTECTED_FILES = ('START_HERE.md', 'Launch_Project.py')                       # blue files at the project's top, next to zip: never thrown away by accident (a build ZIP still updates them)
EDITABLE_SYSTEM_FILES = ('.gitignore', '.gitmodules')       # right after the blue files, shown green: the person may open and edit them (.gitignore is never deleted)
SYSTEM_TOP = ('.zygote', '.git', 'zip', 'downloads', '.gitignore') + PROTECTED_FILES      # what belongs to Zygote's own structure, not to the person's work


def project_relative(project, path):
    """The path inside the project as 'a/b' (posix), '' for the project itself, None when it lies outside the project."""
    try:
        rel = Path(path).relative_to(Path(project)).as_posix()
    except ValueError:
        return None
    return '' if rel == '.' else rel


def system_block(project=None):
    """The top-level names of what the person cannot change as work, in the order the workbench shows them after the recycle bin: the launcher (the project's
    own name for it, Zygote's shortcut), then the blue folders (.git, .zygote, zip), then the blue files (START_HERE.md), then the green editable ones (.gitignore, .gitmodules), then the other system files."""
    blue = [name for name in SACRED if '/' not in name]
    launchers = [path.name for path in find_launchers(project)] if project is not None else [LAUNCHER_NAME]
    return (launchers + ['.git', '.zygote', 'zip', 'downloads'] + list(PROTECTED_FILES) + list(EDITABLE_SYSTEM_FILES) + [name for name in blue if name not in ('.git', 'zip', 'downloads')]
            + [name for name in SYSTEM_TOP if name not in blue and name != '.zygote' and name not in PROTECTED_FILES + EDITABLE_SYSTEM_FILES])


def is_working(project, path):
    """True for what the person works on: inside the project, and not Zygote's own structure (.zygote, .git, zip, .gitignore, the launcher)."""
    rel = project_relative(project, path)
    if not rel:
        return False
    return not any(under(rel, name) for name in SYSTEM_TOP) and not ('/' not in rel and is_live_launcher_name(rel))      # an older "Run project.exe" is the person's to throw away


def is_app_tree(project, path):
    """True for the app_tree folder itself (it is green and wears Zygote's stamp, though it cannot be thrown away)."""
    return project_relative(project, path) == TREE


def folder_picture(project, path):
    """The picture file that stands for a folder of the project's top level by its name (app_tree: the tree, app: source, Libs: bricks, extras: blocks, deploy: the rocket; START_HERE.md: the brain and book; any letter case), else None."""
    rel = project_relative(project, path)
    return None if rel is None else layout_picture(rel)


def layout_picture(name):
    """The picture that stands for a top-level name (any letter case), else None. The one table: the Workbench and the standard-layout panel use it."""
    names = {TREE: APP_TREE_ICON, 'app': SOURCE_ICON, 'libs': BRICKS_ICON, 'extras': EXTRAS_ICON, 'app_tree/extras': EXTRAS_ICON, 'app_tree/temp': THERMOMETER_ICON, 'deploy': DEPLOY_ICON, 'setup': SETUP_ICON, 'downloads': DOWNLOADS_ICON, 'temp': THERMOMETER_ICON, 'zip': ZIP_FOLDER_ICON, '.git': GIT_FOLDER_ICON, '.zygote': ZYGOTE_FOLDER_ICON, 'tools': TOOLS_ICON, 'commands': TOOLS_ICON, 'stems': STEMS_ICON, 'app_tree/stems': STEMS_ICON, 'test_files': TEST_ICON, 'start_here.md': START_HERE_ICON, ICONS_REL.lower(): ICONS_FOLDER_ICON, 'app_tree/assets/png': ICONS_PNG_ICON, 'app_tree/assets/svg': ICONS_SVG_ICON, LIBRARY_ROOTS['.ico'].lower(): ICONS_FOLDER_ICON, LIBRARY_ROOTS['.svg'].lower(): ICONS_SVG_ICON, LIBRARY_ROOTS['.png'].lower(): ICONS_PNG_ICON}      # Z 2.20.25.15 (Luis): the library folders on the workbench (ICO, SVG, PNG) wear their discs
    return names.get(str(name).lower())


def is_yellow(project, path):
    """True for a FILE inside the zip folder (the snapshots, undo files and ZIPs, which grow large): zip itself is blue, the files in it are the person's to clear.
    Everything else the person may throw away is plain work (the app tree and the rest of the project), see can_trash."""
    rel = project_relative(project, path)
    return bool(rel) and rel not in ('zip', 'downloads') and (under(rel, 'zip') or under(rel, 'downloads')) and Path(path).is_file()


def is_log_file(project, path):
    """A file of the project's logs folder (.zygote/logs): green and deletable (Z 2.19.91), the way the files of zip are yellow and deletable. Never locked, moved or copied (is_working stays False). Its README.md stays."""
    rel = project_relative(project, path)
    return bool(rel) and rel.startswith('.zygote/logs/') and rel.count('/') == 2 and not rel.endswith('/README.md') and Path(path).is_file()


TRASH_PREVIEW_FILES = 5                                         # Z 2.19.126.75: a non-empty folder thrown away shows this many of its files, then an ellipsis


def folder_preview(folder, limit=TRASH_PREVIEW_FILES):
    """Z 2.19.126.75 (Luis, 2026-12-09, the recycle bin guard): ([the first `limit` files of a folder, as paths relative to it, in name order], more) for a folder that holds something; ([], False) for an empty
    folder or a file. `more` is True when there are more files than shown. Folders only hold files in the list; an empty sub-folder counts as nothing."""
    folder = Path(folder)
    if not folder.is_dir():
        return [], False
    names = []
    try:
        for found in sorted(folder.rglob('*'), key=lambda one: str(one).lower()):
            if found.is_file():
                names.append(found.relative_to(folder).as_posix())
                if len(names) > limit:
                    break
    except OSError:
        return names[:limit], len(names) > limit
    return names[:limit], len(names) > limit


def can_trash(project, path):
    """What goes to the trash: working items (the app tree's folders and files too, but not the app_tree folder itself) and the files in zip. The project itself and
    the blue (sacred and frozen) items never do."""
    if is_yellow(project, path) or is_log_file(project, path):
        return True
    rel = project_relative(project, path)
    return rel != TREE and is_working(project, path) and not is_sacred(rel) and not is_structure_folder(rel)


def trash_path(project, path, leftover=False):
    """Move one item into .zygote\\user\\trash (one slot folder per item, with from.json saying where it came from). Returns the slot.
    leftover: a folder the update's own cleanup list names (app_tree\\assets\\cleanup.json, asked once): the one way into the recycle bin for something inside .zygote."""
    project, path = Path(project), Path(path)
    if not leftover and not can_trash(project, path):
        raise ZygoteError(f'{path.name} cannot be thrown away: only the files and folders you work on can (not the project itself, .zygote, .git, zip, START_HERE.md or the launcher).')
    if not path.exists():
        raise ZygoteError(f'{path} does not exist.')
    slot = project / TRASH_REL / uuid.uuid4().hex[:8]
    slot.mkdir(parents=True)
    (slot / 'from.json').write_text(json.dumps({'from': project_relative(project, path), 'when': now().isoformat(timespec='seconds')}, indent=2) + '\n', encoding='utf-8')
    shutil.move(str(path), str(slot / path.name))
    return slot


# ---- the workbench as a small operating system: new folder / text / bitmap, copy, paste, rename ------------------------------------
NEW_ITEMS = {'folder': 'New folder', 'text': 'New Text Document.txt', 'bitmap': 'New Bitmap Image.bmp'}
BAD_NAME_CHARACTERS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED_NAMES = {'con', 'prn', 'aux', 'nul'} | {f'com{n}' for n in range(1, 10)} | {f'lpt{n}' for n in range(1, 10)}


def can_create_in(project, folder):
    """True for a folder where the person may make things: the project's own folder, or a folder they work in (never .zygote, .git, zip or a blue folder)."""
    folder = Path(folder)
    if not folder.is_dir():
        return False
    if project_relative(project, folder) == '':
        return True
    rel = project_relative(project, folder)
    if rel and rel.replace('\\', '/').split('/')[0].lower() == DOWNLOADS_NAME:
        return True                                            # Z 2.20.11 (Luis): the person may drop and paste a ZIP into downloads (and the chats' folders in it): that is where a ZIP waits for the chat's Pull. The folders stay blue and are never trashed.
    return can_trash(project, folder) or (bool(rel) and is_structure_folder(rel) and rel.startswith('app_tree') and is_working(project, folder))      # Z 2.19.126.47: the blue app_tree folders are never trashed, but the person still makes files in them


def can_copy(project, path):
    """Z 2.19.113: anything in the project may be COPIED (a copy changes nothing there, and Paste only goes where the person may make things); never the project folder itself, .zygote or .git. Rename and
    Delete stay with what the person works on (can_trash)."""
    path = Path(path)
    rel = project_relative(project, path)
    return path.exists() and rel not in (None, '') and rel.replace('\\', '/').split('/')[0] not in (DOT, '.git')      # .zygote (credentials, user data) and .git stay closed


def blank_bitmap():
    """The bytes of a valid, all-white 32 x 32 bitmap (24 bits): Paint opens it as a blank picture. Data, not code."""
    side, row = 32, 32 * 3
    pixels = b'\xff' * (row * side)
    header = b'BM' + (54 + len(pixels)).to_bytes(4, 'little') + bytes(4) + (54).to_bytes(4, 'little')
    info = (40).to_bytes(4, 'little') + side.to_bytes(4, 'little') + side.to_bytes(4, 'little') + (1).to_bytes(2, 'little') + (24).to_bytes(2, 'little') \
        + bytes(4) + len(pixels).to_bytes(4, 'little') + (2835).to_bytes(4, 'little') * 2 + bytes(8)
    return header + info + pixels


def free_name(folder, name, copy=False):
    """A name that is not taken in the folder: "New folder", "New folder (2)"; for a copy "a - Copy.txt", "a - Copy (2).txt" (the way Windows does it)."""
    folder = Path(folder)
    stem, suffix = (name, '') if (folder / name).is_dir() or '.' not in name.strip('.') else (Path(name).stem, Path(name).suffix)
    first = f'{stem} - Copy{suffix}' if copy else name
    candidate, number = first, 1
    while (folder / candidate).exists():
        number += 1
        base = f'{stem} - Copy' if copy else stem
        candidate = f'{base} ({number}){suffix}'
    return candidate


def new_item(project, folder, kind):
    """Make a new folder, an empty text document or a blank bitmap in a folder the person works in. Returns the new path."""
    if kind not in NEW_ITEMS:
        raise ZygoteError(f'Unknown new item "{kind}". Known: {", ".join(NEW_ITEMS)}.')
    folder = Path(folder)
    if not can_create_in(project, folder):
        raise ZygoteError(f'Nothing can be made in {folder.name}: it belongs to Zygote. Make it in the project folder or a folder you work in.')
    path = folder / free_name(folder, NEW_ITEMS[kind])
    if kind == 'folder':
        path.mkdir()
    elif kind == 'text':
        path.write_bytes(b'')
    else:
        path.write_bytes(blank_bitmap())
    return path


def check_item_name(name):
    """Fail loudly on a name Windows would refuse (the message says which rule)."""
    if not name or not name.strip():
        raise ZygoteError('The name is empty. Type a name.')
    if name != name.strip() or name.endswith('.'):
        raise ZygoteError(f'"{name}": a name cannot start or end with a space, or end with a dot.')
    if BAD_NAME_CHARACTERS.search(name):
        raise ZygoteError(f'"{name}": a name cannot hold any of  < > : " / \\ | ? *')
    if name.split('.')[0].lower() in RESERVED_NAMES:
        raise ZygoteError(f'"{name}" is a name Windows keeps for itself (CON, PRN, AUX, NUL, COM1-9, LPT1-9). Pick another one.')


def rename_item(project, path, new_name):
    """Rename one item the person works on, in the same folder. A name that is taken is refused (nothing is replaced). Returns the new path."""
    path = Path(path)
    if not can_copy(project, path):
        raise ZygoteError(f'{path.name} cannot be renamed: only the files and folders you work on can (not the project itself, .zygote, .git, zip or the launcher).')
    if not path.exists():
        raise ZygoteError(f'{path} does not exist.')
    check_item_name(new_name)
    target = path.with_name(new_name)
    if new_name == path.name:
        return path
    if target.exists() and new_name.casefold() != path.name.casefold():
        raise ZygoteError(f'Not renamed: {new_name} is there already in {path.parent.name}.')
    os.rename(path, target)
    return target


def can_move_into(project, folder):
    """True for a folder that green items may be moved into: any folder where the person may make things, and also the app_tree folder itself (it cannot be thrown away,
    but its contents are the person's)."""
    folder = Path(folder)
    if folder.is_dir() and project_relative(project, folder) == TREE:
        return True
    return can_create_in(project, folder)


def can_move(project, path):
    """True for what the person may move: the green items (working files and folders). Never the project, app_tree itself, .zygote, .git, zip, the blue items or a launcher;
    and not the files of the zip folder (they stay there)."""
    return is_working(project, path) and not is_yellow(project, path) and can_copy(project, path)


def move_into(project, sources, folder):
    """Move green files and folders into a folder where they may go. Everything is checked first: when one item is refused, nothing at all is moved and the error names it.
    Nothing is replaced (a name that is taken in the folder refuses the move). Returns the new paths."""
    folder = Path(folder)
    if not can_move_into(project, folder):
        raise ZygoteError(f'Nothing can be moved into {folder.name}: it belongs to Zygote.')
    plan = []
    for source in map(Path, sources):
        if not source.exists():
            raise ZygoteError(f'{source.name} is not there any more.')
        if not can_move(project, source):
            raise ZygoteError(f'{source.name} cannot be moved: only the green files and folders you work on can (not the project, app_tree itself, .zygote, .git, zip or the launcher).')
        if source.is_dir() and (folder == source or source in folder.parents):
            raise ZygoteError(f'A folder cannot be moved into itself: {source.name}.')
        target = folder / source.name
        if source.parent == folder:
            continue                                              # already there: nothing to do
        if target.exists():
            raise ZygoteError(f'Not moved: {source.name} is there already in {folder.name}.')
        if any(target == other for _, other in plan):
            raise ZygoteError(f'Not moved: two items are both called {source.name}.')
        plan.append((source, target))
    made = []
    for source, target in plan:
        try:
            shutil.move(str(source), str(target))
        except OSError as error:
            raise ZygoteError(f'Not moved: {source.name} ({error}). Moved before it: {len(made)}.')
        made.append(target)
    return made


def copy_into(project, sources, folder):
    """Copy the sources into a folder the person works in, each under a free name ("a - Copy.txt" when the name is taken). Returns the new paths.
    A folder cannot be copied into itself. Nothing is replaced."""
    folder = Path(folder)
    if not can_create_in(project, folder):
        raise ZygoteError(f'Nothing can be pasted into {folder.name}: it belongs to Zygote.')
    made = []
    for source in map(Path, sources):
        if not source.exists():
            raise ZygoteError(f'{source.name} is not there any more: it was moved or thrown away after it was copied.')
        if not can_copy(project, source):
            raise ZygoteError(f'{source.name} cannot be copied (only what you work on can).')
        if source.is_dir() and (folder == source or source in folder.parents):
            raise ZygoteError(f'A folder cannot be pasted into itself: {source.name}.')
        target = folder / free_name(folder, source.name, copy=(folder / source.name).exists())
        if source.is_dir():
            shutil.copytree(source, target)
        else:
            shutil.copy2(source, target)
        made.append(target)
    return made


def copy_clashes(sources, folder):
    """Z 2.19.126.17: the names among the dropped items that already exist in the folder (so ONE dialog can ask about adding and about replacing together)."""
    return [Path(source).name for source in sources if (Path(folder) / Path(source).name).exists()]


def refusal_reason(project, folder):
    """Z 2.20.1 (Luis): why nothing can be copied or made in this folder, in plain words (a refused drop or paste says it). One text for every place that refuses."""
    folder = Path(folder)
    rel = project_relative(project, folder)
    if not folder.is_dir():
        return f'Nothing can be copied into {folder.name}: it is not a folder.'
    if rel == TREE:
        return 'Nothing can be dropped into app_tree itself: it is Zygote\'s own tree. Drop into one of the folders inside it, or into app. (Green items can still be moved into app_tree.)'
    return f'Nothing can be copied into {folder.name}: it belongs to Zygote. Open a folder you work in first.'


def copy_in_from_outside(project, sources, folder, overwrite=False):
    """Things dropped from the desktop or Explorer, copied into the folder (a folder where the person works, never .zygote, .git, zip or a blue folder). A name that is taken goes under a free name
    ("a - Copy.txt"); with overwrite=True (Z 2.19.126.17, the person's answer in the one dialog) the item that is there goes to the recycle bin first, so nothing is lost, and the dropped one takes the name.
    Nothing is moved or removed at the source. Returns the new paths."""
    folder = Path(folder)
    if not can_create_in(project, folder):
        raise ZygoteError(refusal_reason(project, folder))
    made = []
    for source in map(Path, sources):
        if not source.exists():
            raise ZygoteError(f'{source.name} is not there any more.')
        if source.is_dir() and (folder == source or source in folder.parents):
            raise ZygoteError(f'A folder cannot be copied into itself: {source.name}.')
        target = folder / source.name
        if target.exists() and overwrite and target.resolve() != source.resolve():
            trash_path(project, target)
        else:
            target = folder / free_name(folder, source.name, copy=target.exists())
        if source.is_dir():
            shutil.copytree(source, target)
        else:
            shutil.copy2(source, target)
        made.append(target)
    return made


def fallback_folder(view, thrown):
    """The folder to show after items were thrown away: None when the folder in view is still there, else the nearest folder above the
    highest thrown item that holds it (plain path logic, no disk access)."""
    view = Path(view)
    gone = [Path(path) for path in thrown if Path(path) == view or Path(path) in view.parents]
    if not gone:
        return None
    return min(gone, key=lambda path: len(path.parts)).parent


def trash_folder(project):
    """The folder that holds the trash slots (it may not exist while nothing was thrown away)."""
    return Path(project) / TRASH_REL


def trash_items(project):
    """What is in the trash, newest first: dicts with slot, name, from (the place it came from) and when."""
    room = Path(project) / TRASH_REL
    found = []
    for slot in sorted(room.iterdir()) if room.is_dir() else []:
        record = slot / 'from.json'
        if slot.is_dir() and record.is_file():
            data = json.loads(record.read_text(encoding='utf-8'))
            names = [item.name for item in slot.iterdir() if item.name != 'from.json']
            found.append({'slot': slot, 'name': names[0] if names else '?', 'from': data['from'], 'when': data['when']})
    return sorted(found, key=lambda item: item['when'], reverse=True)


def restore_item(project, slot, folder=None):
    """Put a thrown-away item back: where it came from, or into `folder` (dragged out of the bin onto a folder). Raises when something with that
    name is there now (nothing is overwritten); the item then stays in the trash."""
    slot = Path(slot)
    data = json.loads((slot / 'from.json').read_text(encoding='utf-8'))
    name = Path(data['from']).name
    target = (Path(folder) / name) if folder is not None else Path(project) / data['from']
    if target.exists():
        raise ZygoteError(f'{target.name} exists in {target.parent.name or target.parent}; rename or throw that one away first. The trashed one stays in the trash.')
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(slot / name), str(target))
    shutil.rmtree(slot)
    return target


def empty_trash(project, slots=None):
    """Delete thrown-away items for good (the window asks first): the given slots, or all of them. Returns how many went."""
    wanted = {str(slot) for slot in slots} if slots is not None else None
    count = 0
    for item in trash_items(project):
        if wanted is None or str(item['slot']) in wanted:
            shutil.rmtree(item['slot'])
            count += 1
    return count


def subfolders(path):
    """The names of the folders inside a folder (empty for one that cannot be read)."""
    try:
        with os.scandir(path) as entries:
            return sorted(entry.name for entry in entries if entry.is_dir(follow_symlinks=False))
    except OSError:
        return []


def list_folder(path):
    """What is in a folder, read without Qt: a list of (name, is_dir, size, modified). A folder that cannot be read gives an empty list."""
    found = []
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                try:
                    is_dir = entry.is_dir(follow_symlinks=False)
                    info = entry.stat(follow_symlinks=False)
                    found.append((entry.name, is_dir, 0 if is_dir else info.st_size, info.st_mtime))
                except OSError:
                    found.append((entry.name, False, 0, 0.0))
    except OSError:
        return []
    return found


def read_ahead_plan(project, shown, limit=60):
    """The folders to read ahead of being asked, most likely first: the folder shown, the person's own folders (and their folders one level
    down), and only when the person is already inside .zygote: its folders, with env last. Nothing else is read before it is asked for."""
    project, shown = Path(project), Path(shown)
    shown_rel = project_relative(project, shown) or ''
    inside_system = any(under(shown_rel, name) for name in SYSTEM_TOP)          # the person is already in .zygote (or .git, zip): its folders may be read
    plan = [shown]
    plan += [shown / name for name in subfolders(shown) if inside_system or is_working(project, shown / name)]
    work = [project / name for name in subfolders(project) if is_working(project, project / name)]
    plan += work
    for folder in work:
        plan += [folder / name for name in subfolders(folder)]
    rel = project_relative(project, shown) or ''
    if under(rel, '.zygote'):
        names = subfolders(project / '.zygote')
        plan += [project / '.zygote' / name for name in names if name != 'env'] + ([project / '.zygote' / 'env'] if 'env' in names else [])
    seen, ordered = set(), []
    for folder in plan:
        if folder not in seen:
            seen.add(folder)
            ordered.append(folder)
    return ordered[:limit]


def is_editable_system_file(rel):
    """True for .gitignore and .gitmodules at the project's top: shown green, the person may edit them."""
    return rel in EDITABLE_SYSTEM_FILES


# ---- Z 2.20.5: the new-project panel's default name, and the README that each commit keeps up --------------------------------------------------
def default_project_name(parent):
    """project_1, project_2 ... the first name that is not taken in the folder the project is made in (Luis)."""
    parent, number = Path(parent), 1
    while (parent / f'project_{number}').exists():
        number += 1
    return f'project_{number}'


def readme_block(project):
    """The head of the README: the project's name, its version and its license (one line each). Z 2.20.25.2 (Luis): no "This version" section: the release notes stay in their own file."""
    project = Path(project)
    record = license_record(project)
    lines = [f'# {project_name(project)}', '', f'Version: {read_version(project) or "?"}']
    if record and record.get('type') and record['type'] != '(none)':
        lines.append(f'License: {record["type"]}')
    return '\n'.join(lines) + '\n\n'


README_MODEL = zpath(ZYGOTE_ROOT, 'assets', 'readme_model.md')       # Z 2.20.25 (Luis): the model every project's README is stamped from (Zygote's own README is this model filled in); data, edit the file
GENERIC_ABOUT = '{project} is \u2026 (this line is yours to fill in: say what the project does and how to run it; Project settings > Project description writes it for you).'
DESCRIPTION_AUTO_NOTE = 'Auto-summarized from the code by Zygote: these are not the author\'s words.'
DESCRIPTION_REVIEW_TITLE = 'THIS WAS GENERATED FROM THE CODE SCAN. PLEASE REVIEW.'      # the title over the box in Project settings while the text is the scan's
SCAN_LIMIT = 400                                                   # the most files the code scan looks at: one pass, no process, nothing is run


def project_description(project):
    """(text, auto): the project's description as saved (Project settings > Project description) and whether it is still the code scan's (not reviewed by the person). ('', False) when none."""
    state = load_state(project)
    text = str(state.get('description') or '').strip()
    return text, bool(text and state.get('description_auto'))


def set_project_description(project, text, auto=False):
    """Save the description (it travels with the project). `auto` stays True only for the scan's own text that the person has not edited. An empty text clears both."""
    state = load_state(project)
    text = str(text or '').strip()
    state['description'] = text
    state['description_auto'] = bool(text and auto)
    save_state(project, state)


def scan_description(project):
    """Z 2.20.25 (Luis): ONE pass over the project's source that condenses what it does into a sentence or two, for the person to review: the first words of the docstring of the entry
    point (else of the first files that have one), and how many files of each type the source has. Reads the files of app\\ only (nothing is run, no process, no timer). '' when there is no source."""
    import ast
    project = clean_path(project)
    top = project / 'app'
    if not top.is_dir():
        return ''                                                   # a Zygote project keeps its program in app\\: with none there is nothing to summarize (the root files are Zygote's own)
    files = []
    for path in sorted(top.rglob('*')):
        if len(files) >= SCAN_LIMIT:
            break
        if path.is_file() and not any(part.startswith('.') or part == '__pycache__' for part in path.relative_to(project).parts):
            files.append(path)
    types = {}
    for path in files:
        if path.suffix and path.suffix.lower() not in ('.md', '.txt', '.json', '.png', '.svg', '.ico', '.zip'):
            types[path.suffix.lower()] = types.get(path.suffix.lower(), 0) + 1
    if not types:
        return ''
    entry = str(load_state(project).get('entry') or '')
    ordered = [project / entry] if entry and (project / entry).is_file() else []
    ordered += sorted((path for path in files if path.suffix.lower() == '.py' and path not in ordered), key=lambda one: (one.name not in ('main.py', '__main__.py', 'app.py'), len(one.relative_to(project).parts), str(one)))
    said = ''
    for path in ordered[:8]:
        try:
            doc = ast.get_docstring(ast.parse(path.read_text(encoding='utf-8')))
        except (OSError, SyntaxError, ValueError):
            doc = None
        if doc:
            said = ' '.join(doc.split('\n\n')[0].split())
            said = said[:300].rstrip() + ('…' if len(said) > 300 else '')
            break
    counts = ', '.join(f'{count} {kind} file{"s" if count != 1 else ""}' for kind, count in sorted(types.items(), key=lambda one: (-one[1], one[0]))[:4])
    return (said + ' ' if said else '') + f'The source has {counts}.'


REVISE_ASK = ('Please fix the spelling and wording of this project description. Keep its meaning and its length about the same, and add nothing. '
              'Answer with the revised text only, between a line that says BEGIN REVISED and a line that says END REVISED.\n\n{text}')
REVISE_TALK = ('Please help me write the description of this project for its README. It should open with the words "{name} is" and say what the project does in plain terms. Talk with me first, briefly: ask me one question at a time, three at most, about the spirit of the project '
               '(what it is for, who it is for) and how it works. If you can read the project through the connection, look at it before you ask. What I have so far is below; it may be only a thin scan of the code.\n\n{text}\n\n'
               'When we are done, answer with the final description only, a few plain sentences with no headings, between a line that says BEGIN REVISED and a line that says END REVISED.')
REVISE_THIN = 80                                                  # Z 2.20.25.1 (Luis): a description shorter than this, or still the code scan's, is thin: Revise using AI talks it through instead of fixing spelling
REVISE_BLOCK = re.compile(r'^[ \t]*BEGIN REVISED[ \t]*\r?\n(.*?)\r?\n[ \t]*END REVISED[ \t]*$', re.S | re.M)


def revise_words(text, auto=False, name='the project'):
    """Z 2.20.25.1 (Luis): what Revise using AI sends. A thin description (nearly empty, or still the code scan's) starts a short talk about the project's intent and how it works; a written one only has
    its spelling and wording fixed. Both end with the revised text between the two marker lines."""
    text = str(text or '').strip()
    return (REVISE_TALK if auto or len(text) < REVISE_THIN else REVISE_ASK).format(text=text or '(nothing yet)', name=name)


def revised_from_page(page_text):
    """The newest revised text in the words of a chat page (the text between the two marker lines the chatbot was asked to write), or ''. The question itself holds the markers inside a sentence,
    never on lines of their own, so only an answer matches."""
    found = REVISE_BLOCK.findall(str(page_text or ''))
    return found[-1].strip() if found else ''


def readme_about(project):
    """The text of the README's "For humans" section: the description the person wrote; else the code scan's (labelled as such); else the plain line that says it is theirs to fill in."""
    text, auto = project_description(project)
    if not text or auto:                                              # Z 2.20.25.15 (Luis): the code scan's summary reads like commit notes to a newcomer: it is not put in the README; the line that is the author's to fill in stands instead
        return GENERIC_ABOUT.format(project=project_name(project))
    return text


def readme_new_text(project):
    """Z 2.20.25 (Luis): the README a project gets when it has none: Zygote's section (name, version), then the model (what Zygote is, the part for AIs, the part for humans with the description).
    Zygote's own README is made the same way: Zygote's README is the model."""
    try:
        model = README_MODEL.read_text(encoding='utf-8')
    except OSError as error:
        raise ZygoteError(f'The README model {README_MODEL} cannot be read ({error}). Unpack the build ZIP again.') from error
    built = 'is built in itself: its own workbench is its first project.' if clean_path(project) == ZYGOTE_ROOT else 'is built under Zygote.'
    project = Path(project)
    record = license_record(project)
    version = f'Version to install: {read_version(project) or "?"}' + (f'\n\nLicense: {record["type"]}' if record and record.get('type') and record['type'] != '(none)' else '')
    head = f'# {project_name(project)}\n\n'          # Z 2.20.25.15 (Luis): the Install section comes first, then the version to install and what the project does, For humans, and For AIs last
    return head + model.replace('{project}', project_name(project)).replace('{built}', built).replace('{about}', readme_about(project)).replace('{install}', readme_install(project)).replace('{version}', version)


def readme_install(project):
    """Z 2.20.25.6 (Luis): the Install section near the top of the README: Zygote (Zide) is needed first, then the project's own setup script. Zygote's own README says its Setup does the first part."""
    scripts = '`setup\\Win11_setup.bat` (Windows), `setup/Linux_setup.sh` (Linux) or `setup/MacOS_setup.command` (macOS)'
    if clean_path(project) == ZYGOTE_ROOT:
        return f'Get the project from https://github.com/RedHorseVR, then run {scripts}. Setup builds the environment, puts the command `zygote` on your path and writes the variable `ZYGOTE_LOCATION`. Python 3.11 or newer is needed first.'
    return (f'Install this project using its `setup` folder: run the setup script for your operating system: {scripts}. '
            f'{project_name(project)} is built with Zygote (Zide): where Zygote is not installed yet, Setup says so and points to https://github.com/RedHorseVR (get it there, run its setup, which writes the variable `ZYGOTE_LOCATION`, then run this project\'s setup again). '
            f'Setup sets the project up on this computer (the project icons and the shortcut), finds Zygote, says what is missing if it cannot, and opens this project.')


def set_readme_declined(project, declined):
    """Z 2.20.25.8: the person's own answer to the README default (unticked at the new-project panel, or Carry README unticked): data in the project's record, so the default does not override it."""
    state = load_state(project)
    state['readme_declined'] = bool(declined)
    save_state(project, state)


def ensure_readme(project):
    """Z 2.20.25.8 (Luis: all projects need a README, with the Install header and the project header, as a default): a project without README.md gets one made from the model, unless the person declined it.
    Zygote's own folder has its own. Returns True when it was made."""
    project = clean_path(project)
    if project == ZYGOTE_ROOT or (project / 'README.md').is_file() or load_state(project).get('readme_declined'):
        return False
    apply_readme(project, readme_new_text(project))
    return True


def add_install_section(project):
    """Z 2.20.25.7 (Luis: the README needs an Install section near the top): a project whose README.md has no "## Install" section gets one, before its first "## " section (at the end when it has none). Nothing else in the README
    is touched; the README as it was goes to the project's recycle bin first. A project without a README.md gets nothing here (Carry README makes it). Returns True when a section was added."""
    project = clean_path(project)
    path = project / 'README.md'
    if not path.is_file() or project == ZYGOTE_ROOT:
        return False
    text = path.read_text(encoding='utf-8')
    if re.search(r'(?m)^## Install\b', text):
        return False
    block = '## Install\n\n' + readme_install(project) + '\n\n'
    found = re.search(r'(?m)^## ', text)
    new = text[:found.start()] + block + text[found.start():] if found else text.rstrip('\n') + '\n\n' + block.rstrip('\n') + '\n'
    trash_path(project, path)
    path.write_text(new, encoding='utf-8')
    return True


def apply_readme(project, text):
    """Write the README (Z 2.20.25.2: only when the person asks: Carry README ticked, Create README at the new project, or Use it in Revise using AI; a commit never rewrites it)."""
    (Path(project) / 'README.md').write_text(text, encoding='utf-8')


def use_description(project, text):
    """Z 2.20.25.2 (Luis): Use it: the revised text is saved as the project's description (the person's own now) and the README is rewritten right then, with or without Git. The README that was there goes
    to the recycle bin of the project first. A project without a README.md keeps only the description (the README is made by ticking Carry README). Returns the sentence that says what was done."""
    project = clean_path(project)
    set_project_description(project, text, False)
    path = project / 'README.md'
    if not path.is_file():
        return 'the description is saved. The project has no README.md (tick Carry README in IDE settings to make one).'
    trash_path(project, path)
    apply_readme(project, readme_new_text(project))
    return 'the description is saved and README.md is rewritten (the old one is in the recycle bin).'


def recent_projects():
    """The folders opened before, newest first, only those still there and still Zygote projects (Z 2.20.6)."""
    found = load_settings().get(RECENT_KEY)
    return [one for one in (found if isinstance(found, list) else []) if isinstance(one, str) and (Path(one) / '.zygote').is_dir()]


def recent_entries():
    """Z 2.20.8 (Luis): every folder of the recent list, newest first, also the ones that are gone from the disk (the launcher shows those plain, and its right-click removes them)."""
    found = load_settings().get(RECENT_KEY)
    return [one for one in (found if isinstance(found, list) else []) if isinstance(one, str)]


def forget_recent(folder):
    """Take one entry off the recent list. Only the list entry: the folder on the disk is never touched."""
    save_setting(RECENT_KEY, [one for one in recent_entries() if one != str(folder)])


def dropped_zygote_project(paths):
    """Z 2.20.8 (Luis): a drop on the Zygote icon that is ONE folder holding a .zygote folder is a project to open; anything else is not (None)."""
    paths = [Path(one) for one in paths]
    if len(paths) == 1 and paths[0].is_dir() and (paths[0] / DOT).is_dir():
        return clean_path(paths[0])
    return None


def remember_project(folder):
    """Put a folder at the top of the recent list (the scratch folder of a blank session and Zygote's own folder are never listed)."""
    folder = str(clean_path(folder))
    if folder == str(ZYGOTE_ROOT) or Path(folder).name.startswith(SCRATCH_PREFIX):
        return
    kept = [one for one in recent_projects() if one != folder]
    save_setting(RECENT_KEY, ([folder] + kept)[:RECENT_LIMIT])


def is_workbench_zygote():
    """True for the Zygote that is built in itself (Luis, Z 2.20.7): its own `.zygote/core` holds nothing but a README, because the program is right here. A deployed Zygote carries its
    program in `.zygote/core`, so the folder holds more. One fact about the folder; START_HERE.md and the notes are not read (every project has them)."""
    core_folder = ZYGOTE_ROOT / DOT / 'core'
    return core_folder.is_dir() and all(path.name.lower().startswith('readme') for path in core_folder.iterdir())


def always_open_workbench():
    return bool(load_settings().get(ALWAYS_WORKBENCH_KEY))


def set_always_open_workbench(on):
    save_setting(ALWAYS_WORKBENCH_KEY, bool(on))
