"""Z 2.19.126.34: LAST_SENT.zip, the ONE kept copy of the exact ZIP Zygote last gave a chat. The same class for Main and for every helper (a different chatbot is only a different chat folder).

It is the base of a merge (what the chat started from) and the source of the versions the buttons and bubbles state: never a note, always the real file.
  * stage(original): BEFORE the ZIP is attached, a copy is made beside the old one (LAST_SENT_PENDING.zip) and checked against the original (SHA-256, and it must open as a ZIP). A copy that
    fails is tried again a few times in the same press (a fixed number, no waiting, no timer); then the send STOPS, loudly. The old base is untouched.
  * promote(): only when the send is CONFIRMED (the page shows the ZIP, or the page took the merged ZIP) the pending copy replaces the old base. A send that never got there (the network
    dropped) leaves the old base as it was. The checksum is kept in DATA (the computer's own record, key last_sent), never in a name.
  * a missing copy is a plain fact (present() is False): nothing is guessed from a record of what was sent.
Both file names are stable (no version, no time); the pending file is a ZIP that is overwritten at the next send, and nothing happens because it exists."""
import hashlib
import os
import shutil
import zipfile
from pathlib import Path

from functional import core

NAME = 'LAST_SENT.zip'
PENDING = 'LAST_SENT_PENDING.zip'
OLD_NAME = 'SENT.zip'                            # before Z 2.19.126.34 (helpers only): moved once to LAST_SENT.zip by migrate_old
KEY = 'last_sent'                                # in the computer's own record (.zygote\user\zygote.json): {chat id: {sha256, version, core, when}}
TRIES = 3                                        # the copy is attempted this many times in ONE press (no pause between them)
CORE_FOLDER = '.zygote/core'                     # the core copy inside a project ZIP
CORE_VERSION = CORE_FOLDER + '/VERSION.txt'


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


class LastSent:
    """The copy of one chat (Main when `helper` is None)."""

    def __init__(self, project, helper=None):
        self.project, self.helper = project, helper
        self.folder = core.record_folder(project, helper)          # Z 2.19.126.42: .zygote/zip/<chat id>, protected; never under downloads
        self.path = self.folder / NAME
        self.pending = self.folder / PENDING
        self.expected = None                     # the checksum of the proven pending copy (memory: the send in progress)
        self.want = None                         # the checksum of the original a plain send copies

    @property
    def chat_id(self):
        return self.helper or core.MAIN_CHAT_ID

    def present(self):
        return self.path.is_file()

    # ---- what it says (read from the file itself) ---------------------------------------------------------------------------
    def member_line(self, member):
        """The first line of one file inside the saved ZIP, or None when the copy is missing, unreadable, or has no such file. Nothing is guessed."""
        if not self.present():
            return None
        try:
            with zipfile.ZipFile(self.path) as zf:
                names = zf.namelist()
                top = next((name.split('/', 1)[0] + '/' for name in names if name.endswith(member) and name.count('/') > member.count('/')), '')
                text = zf.read(top + member).decode('utf-8', errors='replace').strip().splitlines() if (top + member) in names else []
        except (OSError, zipfile.BadZipFile, KeyError):
            return None
        return text[0].strip() if text else None

    def version(self):
        """The version this chat holds: the first line of .zygote\\VERSION.txt of the saved ZIP (the reader the title bar and every pull use), None when there is no copy."""
        if not self.present():
            return None
        try:
            return core.inspect_zip(self.path)['version']
        except core.ZygoteError:
            return None

    def core_version(self):
        """The Zygote core this chat holds: the first line of .zygote\\core\\VERSION.txt of the saved ZIP (None: no copy, or the ZIP carries no core)."""
        return self.member_line(CORE_VERSION)

    # ---- the record (data) --------------------------------------------------------------------------------------------------
    def record(self):
        found = (core.load_state(self.project).get(KEY) or {}).get(self.chat_id)
        return found if isinstance(found, dict) else {}

    def write_record(self, sha):
        state = core.load_state(self.project)
        every = dict(state.get(KEY) or {})
        every[self.chat_id] = {'sha256': sha, 'version': self.version(), 'core': self.core_version(), 'when': core.now().isoformat(timespec='seconds')}
        state[KEY] = every
        core.save_state(self.project, state)

    def forget_record(self):
        state = core.load_state(self.project)
        every = dict(state.get(KEY) or {})
        if every.pop(self.chat_id, None) is not None:
            state[KEY] = every
            core.save_state(self.project, state)

    def check(self):
        """Raises (loud) when the saved copy is not the file that was recorded: a copy that changed on the disk must never be a merge base."""
        if not self.present():
            raise core.ZygoteError(f'There is no {NAME} for this chat ({self.folder}).')
        want = self.record().get('sha256')
        if want and sha256_of(self.path) != want:
            raise core.ZygoteError(f'{self.path} is not the file that was saved (its checksum differs from the one recorded). It is not used as a base: press Pull, then Push ZIP once to make a new one.')

    # ---- the gated send -----------------------------------------------------------------------------------------------------
    def stage(self, original):
        """Copy `original` beside the old base and prove the copy (checksum equal, opens as a ZIP). Returns the checksum. Raises ZygoteError when TRIES attempts did not give a proven copy
        (the pending copy is removed; the old base is untouched)."""
        original = Path(original)
        if not original.is_file():
            raise core.ZygoteError(f'The ZIP to send is not there: {original}.')
        self.want = sha256_of(original)
        return self.attempts(self.make_copy, self.check_copy, original)

    def stage_core(self, core_zip):
        """Z 2.19.126.35, Push CORE: what the chat will hold after a core-only send is its LAST_SENT.zip with ONLY the core folder (.zygote/core) replaced by the one in `core_zip`; every other member is
        the old copy's, byte for byte. That derived ZIP is proven and kept as pending, like any send. Needs the old copy (without it there is no base to derive from: raises)."""
        core_zip = Path(core_zip)
        if not core_zip.is_file():
            raise core.ZygoteError(f'The core ZIP to send is not there: {core_zip}.')
        self.check()                                                          # raises when there is no old copy, or it is not the file that was saved
        return self.attempts(self.make_derived, self.check_derived, core_zip)

    def attempts(self, make, verify, source):
        """The ONE gate of both sends: `make(source)` writes the pending copy, `verify(source)` returns '' when it is proven or the reason it is not. TRIES attempts in this press, no waiting."""
        problem = ''
        for _attempt in range(TRIES):
            try:
                core.fix_folder_case(self.folder)
                self.folder.mkdir(parents=True, exist_ok=True)
                make(source)
                problem = verify(source)
                if not problem:
                    self.expected = sha256_of(self.pending)
                    return self.expected
            except (OSError, zipfile.BadZipFile) as error:
                problem = str(error)
        self.pending.unlink(missing_ok=True)
        self.expected = None
        raise core.ZygoteError(f'The ZIP was NOT sent: a proven copy of it could not be saved as {NAME} in {self.folder} ({problem}) after {TRIES} tries. Nothing was changed.')

    def make_copy(self, original):
        shutil.copyfile(original, self.pending)

    def check_copy(self, _original):
        if sha256_of(self.pending) != self.want:
            return 'the copy is not the same as the original (checksums differ)'
        with zipfile.ZipFile(self.pending) as zf:
            if zf.testzip() is not None:
                return 'the copy does not open as a ZIP'
        return ''

    def core_prefix(self):
        """The folder the saved ZIP carries everything inside ('' when it has none), so the core folder is found the same way in the old copy and in the derived one."""
        return core.inspect_zip(self.path)['strip']

    def make_derived(self, core_zip):
        prefix = self.core_prefix() + CORE_FOLDER + '/'
        with zipfile.ZipFile(self.path) as old, zipfile.ZipFile(core_zip) as fresh, zipfile.ZipFile(self.pending, 'w', zipfile.ZIP_DEFLATED) as target:
            for info in old.infolist():
                if not info.filename.replace('\\', '/').startswith(prefix):
                    target.writestr(info, old.read(info.filename))                        # a project file of the old copy: untouched
            for info in fresh.infolist():
                if info.is_dir():
                    continue
                if not info.filename.startswith(CORE_FOLDER + '/'):
                    raise core.ZygoteError(f'The core ZIP holds {info.filename}, which is not in the core folder: nothing is sent.')
                target.writestr(self.core_prefix() + info.filename, fresh.read(info.filename))

    def check_derived(self, core_zip):
        prefix = self.core_prefix() + CORE_FOLDER + '/'
        with zipfile.ZipFile(self.path) as old, zipfile.ZipFile(core_zip) as fresh, zipfile.ZipFile(self.pending) as derived:
            if derived.testzip() is not None:
                return 'the derived copy does not open as a ZIP'
            kept = {info.filename: old.read(info.filename) for info in old.infolist() if not info.filename.replace('\\', '/').startswith(prefix) and not info.is_dir()}
            added = {self.core_prefix() + info.filename: fresh.read(info.filename) for info in fresh.infolist() if not info.is_dir()}
            expected = dict(kept, **added)
            found = {info.filename: derived.read(info.filename) for info in derived.infolist() if not info.is_dir()}
            if found != expected:
                return 'the derived copy is not the old copy with only the core replaced'
        return ''

    def promote(self):
        """The send is confirmed: the pending copy becomes the base. Returns the version it holds. A pending copy that is gone or changed is loud, and the old base (now a lie: the chat holds
        the new ZIP) is removed so nothing merges against it."""
        problem = ''
        if not self.pending.is_file():
            problem = 'the pending copy is gone'
        elif self.expected is None or sha256_of(self.pending) != self.expected:
            problem = 'the pending copy is not the one that was proven'
        if problem:
            self.discard()
            raise core.ZygoteError(f'The ZIP was sent, but {NAME} could not be made ({problem}). The old copy was removed so it is not used as a base: press Pull, then Push ZIP once.')
        core.replace_with_retry(self.pending, self.path)
        self.write_record(self.expected)
        self.expected = None
        return self.version()

    def discard(self):
        """The base and the pending copy are gone (a Reset, a failed promotion)."""
        self.pending.unlink(missing_ok=True)
        self.path.unlink(missing_ok=True)
        self.forget_record()
        self.expected = None

    # ---- the one-time move of the old name --------------------------------------------------------------------------------------
    @classmethod
    def migrate_old(cls, project):
        """Every chat folder of the project that holds SENT.zip (the name before this build) and no LAST_SENT.zip: the file is renamed and its checksum recorded. Returns the paths moved (the owner says so)."""
        moved = []
        root = core.downloads_folder(project)
        if not root.is_dir():
            return moved
        for old in sorted(root.glob(f'*/{OLD_NAME}')):
            code = old.parent.name[len(core.CHAT_PREFIX):] if old.parent.name.startswith(core.CHAT_PREFIX) else old.parent.name      # Z 2.19.126.47: the folder is chatbot_<code>
            helper = None if code.lower() == core.MAIN_CHAT_ID.lower() else code
            one = cls(project, helper)
            new = one.path
            if new.exists():
                continue
            one.folder.mkdir(parents=True, exist_ok=True)
            os.replace(old, new)
            moved.append(new)
            one.write_record(sha256_of(new))
        return moved
