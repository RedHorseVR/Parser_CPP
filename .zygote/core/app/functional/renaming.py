"""Z 2.19.126.60: Project > Clone project and Project > Rename project: ONE name-change path.

Two parts, both plain functions of files (no window, no process):
  - Clone: copy the project to a folder beside it, leave out what belongs to the parent (its chat records, send records, logs, computer record, deployment, .git), give the copy its own name,
    version and look.
  - Name change: when asked, the parent's name in FILE AND FOLDER names becomes the new name (same pattern: Parser_CPP -> Parser_SCAD), and the files that point at a renamed file or folder
    (imports, includes, launcher lines, Zygote's own project record) are changed to point at the new name. NOTHING else inside any file changes.
The plan (every rename, every file edited with its count) is made first and shown; apply writes it, and a failure puts everything back (nothing half renamed).
"""
import re
import shutil
from pathlib import Path

from functional import core
from functional.core import ZygoteError

CLONE_SKIP = ('.git', '__pycache__', 'downloads', 'deploy', '.zygote/user', '.zygote/logs', '.zygote/zip', '.zygote/chatbots', '.zygote/core_zips', 'app_tree/chatbots')
TEXT_EXTENSIONS = {'.py', '.bat', '.cmd', '.sh', '.command', '.json', '.md', '.txt', '.ini', '.cfg', '.toml', '.yaml', '.yml', '.c', '.cpp', '.cc', '.h', '.hpp', '.scad', '.js', '.html', '.css', '.vfc', '.lang', '.spec', '.xml'}
NO_EDIT = ('.git', 'downloads', 'deploy', '.zygote/user', '.zygote/logs', '.zygote/zip', '.zygote/chatbots', 'app_tree/chatbots')
MAX_TEXT_BYTES = 2_000_000
RECORD_REL = '.zygote/config/project.json'                    # Zygote's own project record: its entry point, runner and deploy names follow a renamed file


class NameSpelling:
    """The parent's name as it may be spelled in a file or folder name: any case, with a space, underscore or hyphen (or nothing) between its words. replace() gives the new name
    in the style it found: ALL CAPITALS stays capitals, all lowercase stays lowercase, anything else takes the new name as typed. A name with spaces gets underscores in a name that had none."""

    def __init__(self, old, new):
        words = [word for word in re.split(r'[\s_\-]+', old.strip()) if word]
        if not words:
            raise ZygoteError('The old name is empty: nothing to rename.')
        self.pattern = re.compile(r'[\s_\-]*'.join(re.escape(word) for word in words), re.IGNORECASE)
        self.new = new.strip()

    def style(self, found):
        joined = self.new.replace(' ', '_') if ' ' not in found else self.new
        letters = [one for one in found if one.isalpha()]
        if letters and all(one.isupper() for one in letters):
            return joined.upper()
        if letters and all(one.islower() for one in letters):
            return joined.lower()
        return joined

    def replace(self, text):
        return self.pattern.sub(lambda hit: self.style(hit.group(0)), text)

    def found_in(self, text):
        return self.pattern.search(text) is not None


class TokenEdit:
    """Whole-token replacement of old names of renamed files and folders in a text: a token is not part of a longer word (letters, digits, underscore)."""

    def __init__(self, tokens):
        ordered = sorted(tokens, key=len, reverse=True)
        self.tokens = dict(tokens)
        self.pattern = re.compile(r'(?<![A-Za-z0-9_])(' + '|'.join(re.escape(one) for one in ordered) + r')(?![A-Za-z0-9_])') if ordered else None

    def apply(self, text):
        """(new text, number of changes)."""
        if self.pattern is None:
            return text, 0
        return self.pattern.subn(lambda hit: self.tokens[hit.group(1)], text)


def under(rel, folder):
    return rel == folder or rel.startswith(folder + '/')


def skipped(rel, skip):
    return any(under(rel, one) for one in skip) or rel.split('/')[-1] == '__pycache__'


# ---- the clone ----------------------------------------------------------------------------------------------------------------------------
def default_clone_name(project):
    return f'{core.project_name(project)}_clone'


class IgnoreForClone:
    """shutil.copytree's ignore: leaves out what belongs to the parent (CLONE_SKIP), by path from the project's top."""

    def __init__(self, project):
        self.project = Path(project)

    def __call__(self, folder, names):
        base = Path(folder).relative_to(self.project).as_posix()
        base = '' if base == '.' else base + '/'
        return [name for name in names if skipped(base + name, CLONE_SKIP)]


def clone_project(project, name):
    """Copy `project` to a folder beside it called `name`: a project of its own (new name, version, look), with nothing of the parent's chats, sends, logs or deployment. Returns the new folder.
    Loud when the folder exists (nothing is replaced). A half-made clone is removed."""
    project = core.clean_path(project)
    name = (name or '').strip()
    target = core.check_new_project(project.parent, name)
    shutil.copytree(project, target, ignore=IgnoreForClone(project))
    try:
        state = core.load_state(target)
        for key in ('outer_color', 'theme'):
            state.pop(key, None)                                           # the parent's look is not copied: the clone picks its own (give_new_look)
        state['name'] = name
        core.save_state(target, state)
        core.give_new_look(target)
        version = f'{core.version_prefix(name)}_{core.STARTING_VERSION}'
        (target / core.DOT / 'VERSION.txt').write_text(core.version_text(version, name), encoding='utf-8')
    except Exception:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return core.clean_path(target)


# ---- the name change ----------------------------------------------------------------------------------------------------------------------
class NamePlan:
    """What a name change would do: `renames` = [(old rel path, new rel path)] (deepest first, so a folder is renamed after what is in it), `edits` = {rel path: change count}."""

    def __init__(self):
        self.renames = []
        self.edits = {}
        self.tokens = {}

    def is_empty(self):
        return not self.renames and not self.edits

    def lines(self):
        """The list shown before anything is written."""
        out = [f'Rename: {old}  ->  {new}' for old, new in self.renames]
        out += [f'Update the names inside {rel}: {count} change{"s" if count != 1 else ""}' for rel, count in sorted(self.edits.items())]
        return out


def entries(project):
    """Every file and folder under the project that a name change may touch, as relative posix paths, not following into skipped folders."""
    project = Path(project)
    found = []
    for path in sorted(project.rglob('*')):
        rel = path.relative_to(project).as_posix()
        if skipped(rel, NO_EDIT) or under(rel, core.DOT + '/core') or under(rel, core.DOT + '/languages') or under(rel, core.DOT + '/bin'):
            continue
        found.append(rel)
    return found


def make_plan(project, old, new):
    """The plan to change the name `old` into `new` in file and folder names and in the references to them. Writes nothing."""
    project = Path(project)
    spelling = NameSpelling(old, new)
    plan = NamePlan()
    seen = entries(project)
    for rel in seen:
        leaf = rel.split('/')[-1]
        if spelling.found_in(leaf):
            changed = spelling.replace(leaf)
            parent = rel.rsplit('/', 1)[0] + '/' if '/' in rel else ''
            plan.renames.append((rel, parent + changed))
            plan.tokens[leaf] = changed
            if (project / rel).is_file() and '.' in leaf:
                stem, suffix = leaf.rsplit('.', 1)
                plan.tokens.setdefault(stem, spelling.replace(stem))
    plan.renames.sort(key=lambda pair: pair[0].count('/'), reverse=True)
    edit = TokenEdit(plan.tokens)
    for rel in seen + [RECORD_REL]:
        path = project / rel
        if not path.is_file() or (path.suffix.lower() not in TEXT_EXTENSIONS) or path.stat().st_size > MAX_TEXT_BYTES:
            continue
        if under(rel, core.DOT) and rel != RECORD_REL:
            continue
        try:
            text = path.read_text(encoding='utf-8')
        except UnicodeDecodeError:
            continue                                                    # not text: never touched
        _new_text, count = edit.apply(text)
        if count:
            plan.edits[rel] = count
    if RECORD_REL in plan.edits and not plan.renames:
        del plan.edits[RECORD_REL]
    return plan


def apply_plan(project, plan):
    """Write the plan: the texts first (each remembered), then the renames deepest first. A failure puts every text and every rename back and raises (loud): nothing is left half renamed."""
    project = Path(project)
    edit = TokenEdit(plan.tokens)
    before = {}
    done = []
    try:
        for rel in plan.edits:
            path = project / rel
            text = path.read_text(encoding='utf-8')
            before[rel] = text
            path.write_text(edit.apply(text)[0], encoding='utf-8')
        for old, new in plan.renames:
            source = project / old
            target = source.with_name(new.rsplit('/', 1)[-1])
            if target.exists():
                raise ZygoteError(f'{new} is there already: nothing was renamed.')
            source.rename(target)
            done.append((source, target))
    except Exception as error:
        for source, target in reversed(done):
            target.rename(source)
        for rel, text in before.items():
            (project / rel).write_text(text, encoding='utf-8')
        if isinstance(error, ZygoteError):
            raise
        raise ZygoteError(f'The rename was undone ({error}). Nothing was changed.') from error
    return len(plan.renames), sum(plan.edits.values())


def rename_version(project, name):
    """The project's VERSION.txt keeps its number and takes the new name's prefix (PARSER_CPP_0.0.5 -> P_0.0.5) on line one, and the FULL new name on line two (Z 2.20.25.35, Luis: the pull check reads both,
    a rename must reach both). Returns the new first line, or None when the project has no version or it does not end in a number."""
    project = Path(project)
    place = next((project / rel for rel in core.VERSION_PLACES if (project / rel).is_file()), None)
    if place is None:
        return None
    lines = place.read_text(encoding='utf-8').splitlines()
    found = re.search(r'_(\d+(?:\.\d+)*)\s*$', lines[0]) if lines else None
    if found is None:
        return None
    lines[0] = f'{core.version_prefix(name)}_{found.group(1)}'
    place.write_text(core.version_text(lines[0], name), encoding='utf-8')
    return lines[0]
