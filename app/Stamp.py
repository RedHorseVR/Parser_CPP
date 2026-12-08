"""Stamp - what the parser does when a flow file is already there, with no question.
Design (Luis, 2026-12-06): the code file is the source of truth and the .vfc is overwritten as liberally as possible. The one case worth protecting is a flow that was edited in VFlow and never exported. VFlow stamps ONE fingerprint line into the code file every time it exports (HANDOFF_Parser_Python_to_VFlow_export_fingerprint.md: the line is a comment in the export header, next to the export information, and carries `;@exportfingerprint sha256 <hex>`, the fingerprint of the saved flow file's text).
At a parse, with `file.cpp` and a `file.cpp.vfc` possibly on disk:
  - no flow file on disk: write it (NEW).
  - the code file has no stamp (a fresh file; every raw code file today): overwrite, no backup (FRESH).
  - a stamp, and the flow file on disk has that fingerprint: the flow holds what was exported, the outside change in the code wins: overwrite (SAME).
  - a stamp, and the flow file on disk has another fingerprint (or cannot be read): the flow was edited after the export. Keep it as `file.cpp.bak.vfc`, ONE backup, replaced every time, then overwrite (EDITED).
The stamp line is taken out of the text before it is parsed, so it never becomes a row in the flow.
The fingerprint: sha256 of the flow file's text, UTF-8, newlines as \\n. The format is a PROPOSAL until VFlow agrees it; nothing here asks the person anything."""

import hashlib
import os
import re
import shutil

MARK = ";@exportfingerprint"
STAMP_LINE = re.compile(r"^.*" + re.escape(MARK) + r"\s+sha256\s+([0-9a-fA-F]{64})\s*$")
BACKUP_SUFFIX = ".bak.vfc"

NEW = "new"
FRESH = "fresh"
SAME = "same"
EDITED = "edited"


class Stamp:
    @staticmethod
    def split(text):
        """(the fingerprint in the text or None, the text without its stamp lines). A line that holds the mark but not a whole fingerprint is not a stamp and stays."""
        found = None
        kept = []
        for line in text.split("\n"):
            match = STAMP_LINE.match(line)
            if match:
                found = match.group(1).lower()
            else:
                kept.append(line)
        return found, "\n".join(kept)

    @staticmethod
    def fingerprint(text):
        """sha256 of the text, UTF-8, newlines as \\n."""
        normal = text.replace("\r\n", "\n").replace("\r", "\n")
        return hashlib.sha256(normal.encode("utf-8")).hexdigest()

    @staticmethod
    def file_fingerprint(path):
        """The fingerprint of a flow file on disk; None when it cannot be read as text."""
        try:
            with open(path, "r", encoding="utf-8", newline="") as handle:
                return Stamp.fingerprint(handle.read())
        except (OSError, UnicodeDecodeError):
            return None


class Replace:
    """What happens to the flow file that is about to be written."""

    @staticmethod
    def decide(stamp, flow_path):
        if not os.path.exists(flow_path):
            return NEW
        if stamp is None:
            return FRESH
        if Stamp.file_fingerprint(flow_path) == stamp:
            return SAME
        return EDITED

    @staticmethod
    def backup_path(flow_path):
        """file.cpp.vfc -> file.cpp.bak.vfc"""
        return flow_path[: -len(".vfc")] + BACKUP_SUFFIX if flow_path.endswith(".vfc") else flow_path + BACKUP_SUFFIX

    @staticmethod
    def keep_backup(flow_path):
        """Copy the flow file to its one backup, replacing the last one. Returns the backup's path."""
        target = Replace.backup_path(flow_path)
        shutil.copyfile(flow_path, target)
        return target
