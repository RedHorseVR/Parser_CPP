"""Z 2.20.5 (Luis): Find. One plain walk over a folder: names or contents, one level or all levels, with the folders Zygote never searches skipped. No Qt, no processes, no nested functions.
The walk is a class so a window can run it on a worker thread and stop it by the cancel flag (a message from the Cancel button, not a file)."""
import os
from pathlib import Path

SKIP_NAMES = ('.git', '.zygote', 'notes', 'zip', '__pycache__', 'node_modules', 'downloads', 'temp')      # the Skip ticks, all ON (Luis: ticked, but not untickable)
CONTENT_LIMIT = 4_000_000                                       # a file bigger than this is not read for its contents
NAME, CONTENTS = 'name', 'contents'


class Finder:
    """Walks `root` (a folder) and hands every match to `found(path)`. `mode` is NAME or CONTENTS; `recurse` False = this one level only. `cancelled()` is asked between items."""

    def __init__(self, root, text, mode=NAME, recurse=False, skip=SKIP_NAMES):
        self.root, self.text, self.mode, self.recurse = Path(root), str(text), mode, bool(recurse)
        self.skip = tuple(one.lower() for one in skip)
        self.stopped = False

    def stop(self):
        self.stopped = True

    def skipped(self, name):
        return name.lower() in self.skip

    def name_matches(self, name):
        return self.text.lower() in name.lower()

    def contents_match(self, path):
        """True when the file is a text file that holds the text (a file that cannot be read, is too big or is binary does not match)."""
        try:
            if path.stat().st_size > CONTENT_LIMIT:
                return False
            data = path.read_bytes()
        except OSError:
            return False
        if b'\0' in data[:4096]:
            return False
        return self.text.lower() in data.decode('utf-8', errors='replace').lower()

    def run(self, found):
        """Walk and report: found(path) for each match. Returns True when the walk ended by itself, False when it was stopped."""
        if not self.text:
            return True
        for folder, folders, files in os.walk(self.root):
            if self.stopped:
                return False
            folders[:] = sorted(one for one in folders if not self.skipped(one)) if self.recurse else []
            for name in sorted(files + ([] if self.mode == CONTENTS else folders)):
                if self.stopped:
                    return False
                path = Path(folder) / name
                if (self.name_matches(name) if self.mode == NAME else (path.is_file() and self.contents_match(path))):
                    found(path)
        return True
