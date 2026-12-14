"""Languages (Z 2.19.126.23): what Zygote knows about a programming language comes from a file, never from the code.

The folder .zygote/languages holds one <LANGUAGE>.lang file per language; it is Zygote's own, inside .zygote (protected with it, never left out of a ZIP). Every project reads the
installed Zygote's folder; a project that has a .zygote/languages of its own (Zygote itself) reads that one.
The language drop list in Project settings is the names of those files. A project saves its language ('' = none); the runner drop list of the panel is that
language's runners for the system this program runs on. Nothing about a language is typed in the code.

A .lang file is blocks: `[NAME]` on a line, then the entries, one per line (a person indents them with a tab; the reader trims). `<SEPARATOR>` is a divider in a
list or menu. The baseline blocks (RUNNERS, CHECKERS, BUILD, RUN, DEBUG, TOOLS) and the systems that may add a block of their own (`RUNNERS-WIN11`) are listed in
app/data/language_blocks.json, not in the code: every file carries the baseline blocks and nothing else until a person adds a system block in the editor.
The first build reads the runners only. Generic blocks add to the system's block; where both hold the same entry, the system's block wins (it is listed first)"""
import json
import os
import platform
from pathlib import Path

from functional import core
from functional.core import ZygoteError

FOLDER_REL = '.zygote/languages'
SUFFIX = '.lang'
SEPARATOR = '<SEPARATOR>'
BLOCKS_DATA = Path(__file__).resolve().parents[1] / 'data' / 'language_blocks.json'      # Z 2.19.126.25: the baseline blocks and the systems, as data


def block_data():
    """{'baseline': [block names], 'systems': [{'suffix', 'label', 'system'}]} from app/data/language_blocks.json. Loud when the file is missing or wrong."""
    try:
        data = json.loads(BLOCKS_DATA.read_text(encoding='utf-8'))
        if not (isinstance(data['baseline'], list) and isinstance(data['systems'], list) and all({'suffix', 'label', 'system'} <= set(one) for one in data['systems'])):
            raise ValueError('"baseline" and "systems" must be lists, and each system needs suffix, label and system')
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ZygoteError(f'The language blocks file {BLOCKS_DATA} cannot be read: {error}') from error
    return data


def baseline():
    """The blocks every language file carries, in order: they are never deleted in the editor."""
    return tuple(block_data()['baseline'])


def systems():
    """The systems that may have a block of their own: [{'suffix': 'WIN11', 'label': 'Win 11', 'system': 'Windows'}, ...]."""
    return block_data()['systems']


def designator(system=None):
    """WIN11, MACOS or LINUX for this system (or the one named). Loud for a system there is no block word for: no guessing."""
    system = system or platform.system()
    for one in systems():
        if one['system'] == system:
            return one['suffix']
    raise ZygoteError(f'No language block is defined for the system {system}.')


def block_kind(name):
    """'baseline' (a block every file carries), 'system' (a baseline block with a system word: RUNNERS-WIN11) or 'other' (any block a person added)."""
    name = (name or '').strip().upper()
    if name in baseline():
        return 'baseline'
    base, _, word = name.rpartition('-')
    if base in baseline() and word in [one['suffix'] for one in systems()]:
        return 'system'
    return 'other'


def folder(project=None):
    """The folder of the .lang files: the project's own .zygote\\languages when it has one (every project ZIP carries it), else the installed Zygote's."""
    if project is not None:
        own = core.clean_path(project) / FOLDER_REL
        if own.is_dir():
            return own
    return core.ZYGOTE_ROOT / FOLDER_REL


def names(project=None):
    """The languages: the names of the .lang files in the folder, sorted. [] when the folder is not there."""
    place = folder(project)
    if not place.is_dir():
        return []
    return sorted(path.stem for path in place.iterdir() if path.is_file() and path.suffix.lower() == SUFFIX)


def parse(text):
    """{BLOCK: [entries]} of one file's text: block names upper case, entries trimmed, blank lines dropped, order kept. Lines before the first block are ignored."""
    blocks = {}
    current = None
    for line in (text or '').replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        word = line.strip().lstrip('﻿')
        if not word:
            continue
        if word.startswith('[') and word.endswith(']'):
            current = word[1:-1].strip().upper()
            blocks.setdefault(current, [])
        elif current is not None:
            blocks[current].append(word)
    return blocks


def offered(project=None):
    """Z 2.19.126.88 (Luis): the languages that may be OFFERED for a new project: the .lang files that have at least one runner (the plain RUNNERS block or any RUNNERS-<system> block). Others wait until a runner is written in."""
    found = []
    for name in names(project):
        blocks = read(name, project)
        if any(entries for block, entries in blocks.items() if block == 'RUNNERS' or block.startswith('RUNNERS-')):
            found.append(name)
    return found


def requirements(language, project=None):
    """The lines of the language's REQUIREMENTS block ([] for no language or no block)."""
    if not (language or '').strip():
        return []
    return read(language, project).get('REQUIREMENTS', [])


def path_of(language, project=None):
    """The file of a language (its name as the drop list shows it); loud when there is none."""
    for name in names(project):
        if name.lower() == str(language).strip().lower():
            return folder(project) / (name + SUFFIX)
    raise ZygoteError(f'There is no language file {language}{SUFFIX} in {folder(project)}.')


def read(language, project=None):
    return parse(path_of(language, project).read_text(encoding='utf-8-sig'))


def runners(language, system=None, project=None):
    """The runner drop list of a language on a system: the entries of RUNNERS-<system> first, then those of the plain RUNNERS block that are not there already, a separator
    between the two groups when both have entries. [] for no language (none chosen) and for a language with no runner on this system: the panel says "No runners found"."""
    if not (language or '').strip():
        return []
    blocks = read(language, project)
    system_entries = blocks.get('RUNNERS-' + designator(system), [])
    generic = [entry for entry in blocks.get('RUNNERS', []) if entry not in system_entries]
    if system_entries and generic:
        return system_entries + [SEPARATOR] + generic
    return system_entries + generic


def real_runners(language, system=None, project=None):
    """The runners without the dividers."""
    return [entry for entry in runners(language, system, project) if entry != SEPARATOR]


def language(project):
    """The language saved for the project ('' = none chosen)."""
    return core.load_state(project).get('language', '')


def set_language(project, name):
    """Save the project's language: one of the file names, or '' for none. Loud for a name that is no file."""
    name = (name or '').strip()
    if name:
        name = path_of(name, project).stem
    state = core.load_state(project)
    if name:
        state['language'] = name
    else:
        state.pop('language', None)
    core.save_state(project, state)
    return name


def runner_hint(project):
    """The runner put in an EMPTY runner field when an entry point is chosen: the first runner of the project's language on this system ('' when there is none). Nothing is saved by it."""
    found = real_runners(language(project))
    return found[0] if found else ''


def valid_name(name):
    """The file stem a language may be called: letters, digits, underscore, dash, plus and hash (C#, C++), no spaces, no dots, no slashes. Loud for anything else (a name is a file name)."""
    name = (name or '').strip()
    if not name or any(not (one.isalnum() or one in '_-+#') for one in name):
        raise ZygoteError(f'"{name}" is not a language name: use letters, digits, _ - + or # (it is the name of the file {name}{SUFFIX}).')
    return name.upper()


def exists(name, project=None):
    """True when a language file of that name (any capitals) is in the folder."""
    return str(name).strip().lower() in [one.lower() for one in names(project)]


def serialize(blocks):
    """The text of a .lang file for {BLOCK: [entries]}: `[NAME]`, then each entry on a line of its own indented with a tab, a blank line between the blocks."""
    parts = []
    for block, entries in blocks.items():
        parts.append('[' + block + ']\n' + ''.join('\t' + entry + '\n' for entry in entries))
    return '\n'.join(parts)


def write(language, blocks, project=None):
    """Save {BLOCK: [entries]} as <LANGUAGE>.lang in the languages folder (a new name makes a new language). Returns the file written; loud when the name is not a file name."""
    name = valid_name(language)
    place = folder(project)
    place.mkdir(parents=True, exist_ok=True)
    target = place / (name + SUFFIX)
    for one in names(project):
        if one.lower() == name.lower():
            target = place / (one + SUFFIX)          # the file that is there keeps its own capitals
    target.write_text(serialize(blocks), encoding='utf-8')
    return target


EXTENSIONS_DATA = Path(__file__).resolve().parents[1] / 'data' / 'language_extensions.json'    # Z 2.19.126.97: file type -> the name of its language file, as data
SKIP_FOLDERS = ('node_modules', '__pycache__', 'downloads', 'temp')
SCAN_LIMIT = 5000                                                                               # files looked at: never a long walk


def detect(project):
    """The language of the code in a project, by the most common file type that a language file with a runner claims ('' = none found). Dot folders and big dependency folders are skipped."""
    try:
        claims = json.loads(EXTENSIONS_DATA.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise ZygoteError(f'The language extensions file {EXTENSIONS_DATA} cannot be read: {error}') from error
    usable = {name.lower(): name for name in offered(project)}
    counts, seen = {}, 0
    for place, folders, files in os.walk(core.clean_path(project)):
        folders[:] = [one for one in folders if not one.startswith('.') and one not in SKIP_FOLDERS]
        for file in files:
            seen += 1
            language = usable.get(str(claims.get(Path(file).suffix.lower(), '')).lower())
            if language:
                counts[language] = counts.get(language, 0) + 1
        if seen >= SCAN_LIMIT:
            break
    return max(counts, key=counts.get) if counts else ''


def fill_when_empty(project):
    """Z 2.19.126.97 (Luis): once per project, when NO language was chosen (the person's choice always wins; Zygote's own folder stays at none): the language found in the code is saved and the first runner of this
    system is put in every mode whose runner is empty. Returns (language, runner) when something was filled, else None. Asked once only: a person who clears the language is not asked again."""
    state = core.load_state(project)
    if state.get('language') or state.get('language_checked') or core.is_zygote_project(project):
        return None
    state['language_checked'] = True
    core.save_state(project, state)
    found = detect(project)
    if not found:
        return None
    set_language(project, found)
    runner = runner_hint(project)
    if runner:
        for mode in core.RUN_MODES:
            now = core.run_settings(project, mode)
            if not now['runner']:
                core.set_run_settings(project, mode, runner, now['entry'], now['args'])
    return found, runner

