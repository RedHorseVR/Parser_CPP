"""Z 2.19.116: the push request (the rebase of a helper's branch onto Main). Plain Python, no Qt, no nested functions.

A helper chat is a branch of Main. The push request pulls the branch's ZIP (BRANCH.zip), merges it with Main's files, and the merged ZIP goes back to the chat. The merge compares
three things per file: what Main last SENT the chat (the checksum in the send record), what Main has NOW, and what the branch gave. Only one side changed = taken in without a question.
Both sides changed the same file (or the branch changed a file Main deleted) = a conflict: the person chooses Main wins or Branch wins, and the version that loses goes to the project's
recycle bin. Nothing here installs anything and Main's own files are never changed.

The state of a push request in progress is saved as data in the helper's record (key `rebase`), so it can be continued, resolved later or aborted: no file marks it."""
import json
import shutil
import uuid
import zipfile
import difflib
import zlib
from pathlib import Path

from functional import core, release_merge

REBASE_KEY = 'rebase'
MERGED_ZIP = 'MERGED.zip'                                  # the one live merged copy in a helper's chat folder (a new push request replaces it)
STAGES = ('pull', 'merge', 'resolve', 'test', 'push')              # the order of a push request: the stage number the bubble shows is the place in this list plus one
MAIN, BRANCH = 'main', 'branch'                            # the two sides of a conflict


def merged_zip(project, helper):
    return core.chat_folder(project, helper) / MERGED_ZIP


def state(project, helper):
    """The push request in progress for this helper, or None: {'stage', 'conflicts': [names], 'choices': {name: 'main' | 'branch'}}."""
    found = (core.helper_record(project, helper) or {}).get(REBASE_KEY)
    return found if isinstance(found, dict) and found.get('stage') in STAGES else None


def save_state(project, helper, stage, conflicts=None, choices=None, take=None, keep=None, cluster=None):
    """Z 2.19.126: also the clean changes the merge brings (take = only the branch changed them, keep = only Main did): the resolver's Contributions half shows them.
    Z 2.19.126.3: `cluster` = the release cluster files that differ (rebuilt after the merge; the resolver names them in one line)."""
    core.update_helper(project, helper, **{REBASE_KEY: {'stage': stage, 'conflicts': list(conflicts or []), 'choices': dict(choices or {}), 'take': list(take or []), 'keep': list(keep or []), 'cluster': list(cluster or [])}})


def clear_state(project, helper):
    core.update_helper(project, helper, **{REBASE_KEY: None})


def stage_number(stage):
    return STAGES.index(stage) + 1


def crc_of(data):
    return zlib.crc32(data)


def branch_files(branch_path):
    """{name inside the project: bytes} of what the branch's ZIP carries that is the person's work: the core, the files Zygote writes itself and the files Zygote never installs are left out."""
    plan = core.inspect_zip(branch_path)
    found = {}
    with zipfile.ZipFile(branch_path) as zf:
        for member, rel in plan['write']:
            if core.under(rel, core.CORE_REL) or rel in core.CHAT_LEAVES_OUT or core.under(rel, '.pytest_cache'):          # Z 2.19.126.30: a tool's cache is never the person's work
                continue
            found[rel] = zf.read(member)
    return found, plan['version']


def main_bytes(project, rel):
    """What Main holds for this name now (bytes), or None when it has no such file."""
    path = Path(project) / rel
    try:
        return path.read_bytes() if path.is_file() else None
    except OSError:
        return None


def judge(base, main, branch):
    """What to do with one file: 'same', 'keep' (only Main changed), 'take' (only the branch changed or added it), 'skip' (Main deleted it and the branch left it alone) or 'conflict'.
    `base` is the checksum Main last sent (None = it never sent this name), `main` and `branch` are the checksums now (None = no such file)."""
    if main is None:
        if base is None:
            return 'take'
        return 'skip' if branch == base else 'conflict'
    if main == branch:
        return 'same'
    if base is not None and branch == base:
        return 'keep'
    if base is not None and main == base:
        return 'take'
    return 'conflict'


def version_numbers(text):
    """The numbers of a version text ('Z_2.19.126.14', '2.19.126.9_Dude.1' -> (2, 19, 126, 14), (2, 19, 126, 9)), or None when it has none."""
    import re
    found = re.search(r'\d+(?:\.\d+)+', text or '')
    return tuple(int(part) for part in found.group(0).split('.')) if found else None


class CommonBase:
    """Z 2.19.126.13, rewritten Z 2.19.126.34: the ONE place that says what a branch ZIP grew from: the actual files of the ZIP Main last gave the chat (its LAST_SENT.zip), never a record of them.
    There is no fallback: with no copy there is no base (`has_record` False) and the caller says so plainly. Resolver, bubble and both contribution lists all read the merge plan made from it."""

    def __init__(self, branch, sent=None):
        """`sent` = (files, version) read from LAST_SENT.zip, or None when there is no copy."""
        self.source = 'none'
        self.core = self.sent_core = None
        self.crcs = {}
        self.differing = None
        self.has_record = sent is not None
        self.sent_numbers = []
        if sent is not None:
            files, version = sent
            self.source = 'saved copy'
            self.crcs = {rel: crc_of(data) for rel, data in files.items()}
            self.core = self.sent_core = version
            self.differing = sum(1 for rel in set(self.crcs) | set(branch) if self.crcs.get(rel) != (crc_of(branch[rel]) if rel in branch else None))
            self.sent_numbers = [one for one in (version_numbers(version),) if one is not None]

    def older_than_every_send(self, branch_version):
        """Z 2.19.126.13b: True when the branch ZIP's version is older than EVERY send the record remembers: that ZIP was made before the chat was given any of them (a ZIP left from before a Reset and a
        newer send), so it holds nothing of the chat's work on these sends and its differences are old content, never the chat's changes. Unreadable versions say False."""
        mine = version_numbers(branch_version)
        return bool(mine and self.sent_numbers and all(mine < one for one in self.sent_numbers))

    def checksum(self, rel):
        return self.crcs.get(rel)


def plan(project, helper, branch_path):
    """Read both sides and say what the merge does: {'take': [...], 'keep': [...], 'skip': [...], 'same': count, 'conflicts': [...], 'version': the branch's version}. Writes nothing."""
    files, version = branch_files(branch_path)
    copy = core.last_sent(project, helper)
    if copy.present():
        copy.check()                                                         # a copy that is not the file that was saved is loud, never a base
    base_of = CommonBase(files, branch_files(copy.path) if copy.present() else None)       # the saved copy of what the chat was given: the only base
    mine, theirs = version_numbers(core.read_version(project)), version_numbers(version)
    if not base_of.has_record:                                              # no LAST_SENT.zip: nothing is guessed from a record (the caller says so, plainly)
        return {'base_source': 'none', 'main_version': core.read_version(project) or '', 'branch_older': False, 'same_version': False, 'take': [], 'keep': [], 'skip': [], 'same': 0, 'conflicts': [], 'cluster': [], 'version': version, 'base_core': None, 'base_differing': None, 'stale': False, 'sent_core': None, 'no_record': True}
    result = {'base_source': base_of.source, 'main_version': core.read_version(project) or '', 'branch_older': bool(mine and theirs and theirs < mine), 'same_version': bool(mine and theirs and mine == theirs), 'take': [], 'keep': [], 'skip': [], 'same': 0, 'conflicts': [], 'cluster': [], 'version': version, 'base_core': base_of.core, 'base_differing': base_of.differing, 'stale': False, 'sent_core': base_of.sent_core, 'no_record': not base_of.has_record}
    if base_of.older_than_every_send(version):
        result['stale'] = True                                              # the branch ZIP predates every send: nothing of the chat's is in it
        return result
    for rel in sorted(files):
        mine = main_bytes(project, rel)
        kind = judge(base_of.checksum(rel), None if mine is None else crc_of(mine), crc_of(files[rel]))
        if kind == 'same':
            result['same'] += 1
        elif core.in_release_cluster(rel):                               # Z 2.19.126.3: the release cluster is rebuilt after the merge, never chosen
            result['cluster'].append(rel)
        else:
            result[{'conflict': 'conflicts'}.get(kind, kind)].append(rel)
    return result


def put_in_bin(project, rel, data, note):
    """The version that lost goes to the project's recycle bin (one slot folder with from.json, the way the bin keeps everything). Returns the slot."""
    slot = Path(project) / core.TRASH_REL / uuid.uuid4().hex[:8]
    slot.mkdir(parents=True)
    (slot / 'from.json').write_text(json.dumps({'from': rel, 'when': core.now().isoformat(timespec='seconds'), 'note': note}, indent=2) + '\n', encoding='utf-8')
    (slot / Path(rel).name).write_bytes(data)
    return slot


def undecided(found, choices):
    return [rel for rel in found['conflicts'] if choices.get(rel) not in (MAIN, BRANCH)]


def write_merged(top_zip, dest, top, overrides):
    """Copy a ZIP to `dest`, the names in `overrides` ({name inside the project: bytes}) replaced or added."""
    prefix = top + '/' if top else ''
    wanted = {prefix + rel: data for rel, data in overrides.items()}
    with zipfile.ZipFile(top_zip) as source, zipfile.ZipFile(dest, 'w', zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            if info.filename in wanted:
                continue
            target.writestr(info, source.read(info.filename))
        for name in sorted(wanted):
            target.writestr(name, wanted[name])


def build(project, helper, branch_path, choices):
    """The merged ZIP, in the helper's chat folder: Main's project as it is now, with the branch's files taken in and each conflict as the person chose. The loser of each conflict goes to
    the recycle bin. Raises when a conflict has no choice. Returns {'path', 'taken', 'kept', 'conflicts', 'binned'}. Everything is read again here: nothing is trusted from an earlier look."""
    found = plan(project, helper, branch_path)
    if found['no_record']:
        raise core.ZygoteError('There is no LAST_SENT.zip for this chat, so there is nothing to merge against: the push request cannot build. Pull the chat, then press Push ZIP once.')
    left = undecided(found, choices)
    if left:
        raise core.ZygoteError(f'The push request cannot go yet: no choice for {", ".join(left)}.')
    files, branch_version = branch_files(branch_path)
    overrides = {rel: files[rel] for rel in found['take']}
    binned = []
    for rel in found['conflicts']:
        mine = main_bytes(project, rel)
        if choices[rel] == BRANCH:
            overrides[rel] = files[rel]
            if mine is not None:
                put_in_bin(project, rel, mine, 'lost to the branch in a push request (Main kept it on disk; only the merged ZIP carries the branch version)')
                binned.append(rel)
        else:
            put_in_bin(project, rel, files[rel], 'lost to Main in a push request')
            binned.append(rel)
    cluster, version = release_merge.rebuild(project, files, lambda rel: main_bytes(project, rel), {
        'name': core.helper_short_name((core.helper_record(project, helper) or {}).get('name', '')), 'tag': core.helper_tag(project, helper), 'branch_version': branch_version,
        'taken': len(found['take']), 'kept': len(found['keep']), 'decided': len(found['conflicts'])})
    overrides.update(cluster)
    plain = merged_zip(project, helper).with_name('MERGED_BASE.zip')
    plain.parent.mkdir(parents=True, exist_ok=True)
    core.make_zip(project, plain, top=core.project_name(project))
    dest = merged_zip(project, helper)
    write_merged(plain, dest, core.project_name(project), overrides)
    plain.unlink()
    return {'path': dest, 'version': version, 'cluster': sorted(cluster), 'taken': found['take'], 'kept': found['keep'], 'conflicts': found['conflicts'], 'binned': binned}


def file_diff(project, rel, files):
    """Z 2.19.126.30: what the merge changes in one file, as text for the read-only merge panel: Main's copy against the branch's (`files` is the branch's {name: bytes}). A file Main does not have is all new.
    '' for a binary file, so the panel says so. Writes nothing."""
    theirs = files.get(rel)
    mine = main_bytes(project, rel)
    try:
        after = (theirs or b'').decode('utf-8')
        before = (mine or b'').decode('utf-8')
    except UnicodeDecodeError:
        return ''
    return ''.join(difflib.unified_diff(before.splitlines(True), after.splitlines(True), fromfile='Main: ' + rel, tofile='branch: ' + rel))
