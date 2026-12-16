"""The old setup folder of a project: app_tree/setup became app_tree/OS_setup (Z 2.20.23), and nothing moved what a project had put in the old one (VFlow's project_setup.py, setup.bat,
SETUP_NOTES.txt) nor changed its dependencies.json, so Deploy carried the old folder and the package setup found no project steps, in silence (handoff from VFlow, 2026-12-14).

plan(project) says what is there; run(project, plan) does it. Nothing happens because a file exists: the window asks first (and says it in the Log). Safe to run again.
  - Zygote's own stock files in the old folder (setup.py, python_minimum.json, README.md, Launch_Project.py, Project_Launch.*) are retired once the same file is in app_tree/OS_setup.
  - Everything else is the PROJECT's: it is moved (copied, checked byte for byte, only then removed). A different file already in the new place is never replaced: it is said and both stay.
  - dependencies.json: an entry whose path is app_tree/setup gets the path app_tree/OS_setup (only the text of that one value changes), unless the new path is already listed.
Emptied old folders go. An old folder that still holds something is left and said."""
import re
from pathlib import Path

from functional import core

OLD_REL, NEW_REL = 'app_tree/setup', 'app_tree/OS_setup'
STOCK = ('setup.py', 'python_minimum.json', 'README.md', 'Launch_Project.py', 'Project_Launch.bat', 'Project_Launch.sh', 'Project_Launch.command')
DEPENDENCY_VALUE = re.compile(r'("path"\s*:\s*")app_tree[/\\]+setup[/\\]*(")')


class Plan:
    def __init__(self):
        self.moves = []              # (old file, new file): the project's own files that go to the new place
        self.duplicates = []         # old files that are byte for byte in the new place already: the old copy goes
        self.stock = []              # Zygote's own old files whose twin is in the new place: they go
        self.conflicts = []          # (old file, new file): a DIFFERENT file is in the new place: both stay
        self.dependencies = False    # dependencies.json lists the old folder

    def empty(self):
        return not (self.moves or self.duplicates or self.stock or self.dependencies or self.conflicts)


def plan(project):
    root = core.clean_path(project)
    found = Plan()
    old, new = root / OLD_REL, root / NEW_REL
    if old.is_dir():
        for path in sorted(one for one in old.rglob('*') if one.is_file()):
            target = new / path.relative_to(old)
            if path.name in STOCK:
                if target.is_file():
                    found.stock.append(path)
            elif not target.exists():
                found.moves.append((path, target))
            elif target.is_file() and target.read_bytes() == path.read_bytes():
                found.duplicates.append(path)
            else:
                found.conflicts.append((path, target))
    listing = root / core.DEPENDENCIES_REL
    if listing.is_file():
        text = listing.read_text(encoding='utf-8')
        found.dependencies = bool(DEPENDENCY_VALUE.search(text))
    return found


def words(project, found):
    """The sentences of the question and of the Log: what is there, what will be done."""
    root = core.clean_path(project)
    lines = []
    if found.moves:
        lines.append(f'The project has its own setup files in the old folder {OLD_REL}: ' + ', '.join(str(a.relative_to(root / OLD_REL)).replace('\\', '/') for a, b in found.moves) + f'. They move to {NEW_REL} (copied, checked, then removed).')
    if found.duplicates:
        lines.append(f'{len(found.duplicates)} old setup file(s) are already in {NEW_REL} with the same content: the old copy goes.')
    if found.stock:
        lines.append(f'{len(found.stock)} of Zygote\'s own old setup file(s) in {OLD_REL} are retired: {NEW_REL} has them.')
    if found.conflicts:
        lines.append('A different file is already in the new place for: ' + ', '.join(str(a.relative_to(root / OLD_REL)).replace('\\', '/') for a, b in found.conflicts) + '. Both stay; look at them yourself.')
    if found.dependencies:
        lines.append(f'{core.DEPENDENCIES_REL} still lists {OLD_REL}: it becomes {NEW_REL}.')
    return lines


def run(project, found):
    """Do the plan. Returns the Log lines. A copy that does not match the original stops everything (the original stays, the bad copy goes)."""
    root = core.clean_path(project)
    old = root / OLD_REL
    lines = []
    for source, target in found.moves:
        target.parent.mkdir(parents=True, exist_ok=True)
        data = source.read_bytes()
        target.write_bytes(data)
        if target.read_bytes() != data:
            target.unlink()
            raise core.ZygoteError(f'{source.name} was copied to {target} but the copy does not match: nothing was removed.')
        source.unlink()
        lines.append(f'Moved {source.relative_to(root)} to {target.relative_to(root)}.')
    for path in found.duplicates + found.stock:
        path.unlink()
        lines.append(f'Removed the old {path.relative_to(root)}.')
    if old.is_dir():
        for folder in sorted((one for one in old.rglob('*') if one.is_dir()), key=lambda one: len(one.parts), reverse=True) + [old]:
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
        if old.is_dir():
            lines.append(f'{OLD_REL} still holds files and was left: ' + ', '.join(sorted(str(one.relative_to(old)).replace('\\', '/') for one in old.rglob('*') if one.is_file())) + '.')
    if found.dependencies:
        listing = root / core.DEPENDENCIES_REL
        text = listing.read_text(encoding='utf-8')
        if re.search(r'"path"\s*:\s*"app_tree[/\\]+OS_setup[/\\]*"', text):
            lines.append(f'{core.DEPENDENCIES_REL} lists both {OLD_REL} and {NEW_REL}: it was left for you to remove the old line.')
        else:
            listing.write_text(DEPENDENCY_VALUE.sub(r'\g<1>' + NEW_REL + r'\g<2>', text), encoding='utf-8')
            lines.append(f'{core.DEPENDENCIES_REL} now lists {NEW_REL}.')
    return lines
