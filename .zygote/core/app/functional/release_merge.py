"""The release cluster of a merge (Z 2.19.126.3): the version files, START_HERE, the commit text and the release notes are never chosen file by file.
After a push request's merge they are rebuilt from the merged result: Main's own copies stay, one line about the merge is added, and what the branch wrote that Main does not hold is added below.
Everything here is plain text work on bytes in, bytes out: nothing is written to disk (rebase.build puts the results into the merged ZIP)."""
import re

from functional import core


def split_lines(data):
    """(lines, line ending) of a file's bytes. The ending is the file's own (CRLF when it holds one)."""
    text = data.decode('utf-8')
    ending = '\r\n' if '\r\n' in text else '\n'
    return text.split(ending), ending


def join_lines(lines, ending):
    return ending.join(lines).encode('utf-8')


def next_version(text):
    """Main's version with its last number raised by one: 'Z_2.19.126.3' -> 'Z_2.19.126.4'. A merge is a new build, so it takes a number of its own and Main pulls it as newer.
    A version that has no numbers at its end raises: nothing is guessed."""
    text = str(text).strip()
    head, _dot, last = text.rpartition('.')
    if not last.isdigit() or not head:
        raise core.ZygoteError(f'The merge cannot name its build: "{text}" does not end in a number.')
    return f'{head}.{int(last) + 1}'


def helper_version(main_version, tag, branch_version):
    """The version a merge for a helper carries (Z 2.19.126.6, rule changed in Z 2.19.126.31): Main's own number stays, the helper's tag and a counter follow it: 'Z_2.19.126.5', 'Dude', 'Z_2.19.126.5_Dude.1' -> 'Z_2.19.126.5_Dude.2'.
    The counter counts the helper's cycles on ONE Main version: it goes on from the branch's only when the branch was made on this same Main version; a NEW Main version starts it again (.0, so the helper's first ZIP on it is .1).
    The merge never takes a number Main has not built."""
    held = re.match(r'^(.+)_' + re.escape(tag) + r'\.(\d+)$', str(branch_version or '').strip())
    same = held is not None and held.group(1).strip() == str(main_version).strip()
    return f'{str(main_version).strip()}_{tag}.{int(held.group(2)) + 1 if same else 0}'


def bare(version):
    """'Z_2.19.126.3' -> '2.19.126.3' (the way START_HERE and the commit text write it after the project's letter). Z 2.20.25.37 (Luis, DOCTRINE): the name in front of the numbers is cut by its shape (whatever comes before the first number that has a dot after it), never by a name written in code."""
    text = str(version).strip()
    return re.sub(r'^.*?[\s_\-]*(?=\d+\.\d)', '', text, count=1)


def put_in(data, before, lines):
    """The file's bytes with `lines` inserted above the first line that holds `before`; at the end (before a last empty line) when no line holds it. `data` None = no such file: nothing to do (None)."""
    if data is None:
        return None
    held, ending = split_lines(data)
    where = next((index for index, line in enumerate(held) if before in line), None)
    if where is None:
        where = len(held) - 1 if held and held[-1] == '' else len(held)
    return join_lines(held[:where] + list(lines) + held[where:], ending)


def lines_only_in(branch, main, start):
    """The lines of the branch's file that begin with `start` and that Main's file does not hold (exact lines). Either file missing: none."""
    if branch is None:
        return []
    have = set(split_lines(main)[0]) if main is not None else set()
    return [line for line in split_lines(branch)[0] if line.startswith(start) and line not in have]


def notes_for_merge(rel, main, branch, name, branch_version, texts):
    """One release notes file: Main has none -> the branch's; the same -> nothing (None); both, different -> Main's text with the branch's below a heading that names the branch."""
    if main is None:
        return branch
    if main == branch:
        return None
    lines, ending = split_lines(main)
    while lines and lines[-1] == '':
        lines.pop()
    head = texts['merge_notes_branch_head'].format(name=name, branch=branch_version)
    return join_lines(lines + ['', head, ''] + split_lines(branch)[0], ending)


def rebuild(project, branch_files, main_read, report):
    """{name: bytes} for the merged ZIP. `branch_files` is {name: bytes} of the branch, `main_read(name)` gives Main's bytes or None, `report` carries 'name', 'tag', 'branch_version', 'taken', 'kept', 'decided'.
    The new version is Main's own with the helper's tag and counter (helper_version). Returns the overrides and the new version text."""
    cluster = core.release_cluster()
    texts = core.chatbot_texts()
    main_version = (main_read(cluster['version_file']) or b'').decode('utf-8').strip()
    version = helper_version(main_version, report['tag'], report['branch_version'])         # Z 2.19.126.6: Main's number stays; the helper's tag and counter follow it
    stamp = core.now()
    line = texts['merge_release_line'].format(version=bare(version), name=report['name'], branch=report['branch_version'], taken=report['taken'], kept=report['kept'], decided=report['decided'])
    made = {cluster['version_file']: (version + '\n').encode('utf-8'),
            cluster['build_file']: f'{stamp:%Y-%m-%d %H:%M} ({version})'.encode('utf-8')}
    commit_extra = lines_only_in(branch_files.get(cluster['commit_file']), main_read(cluster['commit_file']), '- ')
    commit = put_in(main_read(cluster['commit_file']), f'ZYGOTE {main_version}:', ['- ZYGOTE ' + line] + commit_extra)
    if commit is not None:
        made[cluster['commit_file']] = commit
    start_extra = lines_only_in(branch_files.get(cluster['start_file']), main_read(cluster['start_file']), '- Z ')
    start = put_in(main_read(cluster['start_file']), f'- Z {bare(main_version)} (', [f"- Z {bare(version)} ({stamp:%Y-%m-%d}): {line.split(': ', 1)[1]}"] + start_extra)
    if start is not None:
        made[cluster['start_file']] = start
    for rel, data in branch_files.items():
        folder, _slash, leaf = rel.rpartition('/')
        if folder == cluster['notes_folder'] and leaf.startswith(cluster['notes_prefix']):
            joined = notes_for_merge(rel, main_read(rel), data, report['name'], report['branch_version'], texts)
            if joined is not None:
                made[rel] = joined
    own = f"{cluster['notes_folder']}/{cluster['notes_prefix']}{bare(version)}.md"
    made[own] = (texts['merge_notes_title'].format(version=bare(version), date=f'{stamp:%Y-%m-%d}') + '\n\n- ' + line + '\n').encode('utf-8')
    return made, version
