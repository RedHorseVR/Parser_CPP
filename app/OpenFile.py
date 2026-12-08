"""OpenFile - open a file the way the computer opens it when you double-click it (the program the system has associated with it).
DECLARED EXCEPTION to "no platform-specific code" (Luis, 2026-12-04), reason: there is no single Python call that opens a file by association on Windows, macOS and Linux. The one place that knows the three is this function; nothing else in the project looks at the platform.
Started only by a typed --open (or Zygote's Run with its tick on, which adds --open): one process on macOS and Linux, none on Windows."""

import os
import subprocess
import sys


def open_command(path, platform):
    """The command that opens a path by association on a platform; None where the system call is used (Windows)."""
    if platform.startswith("win"):
        return None
    if platform == "darwin":
        return ["open", path]
    return ["xdg-open", path]


def open_by_association(path):
    """Open the file. True when the system took it; the reason is printed when it did not."""
    command = open_command(path, sys.platform)
    try:
        if command is None:
            os.startfile(path)
        else:
            subprocess.Popen(command)
    except (OSError, AttributeError) as problem:
        print("  open       FAILED: the system could not open %s (%s)" % (path, problem))
        return False
    print("  open       asked the system to open %s" % path)
    return True
