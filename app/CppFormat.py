"""CppFormat - the one shape of a C or C++ source: clang-format, started once for the text it is given.
clang-format is a program, not a library, so using it is a subprocess. Luis authorized exactly this (2026-12-07): ONE process per text, started only from the parse (and once more for the export in the check), nothing running between files. It is run with a timeout, its exit code is checked, and what it says is part of the failure when it fails.
The style is the file cpp.clang-format next to this module, given to clang-format by name (never searched for). The program is the one the pip package `clang-format` carries, found through that package, so no path of this computer is in the code.
No text is changed by this module except through clang-format; the file the person gave is never written."""

import os
import subprocess
import sysconfig

HERE = os.path.dirname(os.path.abspath(__file__))
STYLE = os.path.join(HERE, "cpp.clang-format")
TIMEOUT = 60  #   seconds one clang-format run may take before it is stopped
ASSUMED_NAME = "source.cpp"  #   the name clang-format is told the text has: .h, .ino and .c text are all read as C++ by the formatter (the style says Language: Cpp)


class FormatError(Exception):
    """clang-format could not be found, did not finish, or could not read the text."""


def executable():
    """The clang-format program of the pip package, found from where the package sits (its `data/bin` folder): the helper function the package offers is named differently in different releases, the folder is the same in all. FormatError when the package or the program is not there."""
    try:
        import clang_format
    except ImportError as problem:
        raise FormatError("the pip package clang-format is not installed (%s)" % problem)
    program = os.path.join(os.path.dirname(os.path.abspath(clang_format.__file__)), "data", "bin", "clang-format" + (sysconfig.get_config_var("EXE") or ""))
    if not os.path.isfile(program):
        raise FormatError("the clang-format program is not where the pip package keeps it: %s" % program)
    return program


def command(program):
    """The one command line (a list, no shell): the style file by name, the text on its standard input."""
    return [program, "--style=file:" + STYLE, "--assume-filename=" + ASSUMED_NAME]


def format_text(text, run=subprocess.run):
    """The text in the one shape. FormatError, with what clang-format said, when it cannot be done. `run` is given by the tests only."""
    if not os.path.isfile(STYLE):
        raise FormatError("the style file is missing: %s" % STYLE)
    try:
        done = run(command(executable()), input=text.encode("utf-8"), capture_output=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise FormatError("clang-format did not finish in %d seconds" % TIMEOUT)
    except OSError as problem:
        raise FormatError("clang-format could not be started: %s" % problem)
    if done.returncode != 0:
        said = " ".join(done.stderr.decode("utf-8", "replace").split())
        raise FormatError("clang-format stopped with exit code %d: %s (the style needs clang-format 15 or newer: pip install --upgrade clang-format)" % (done.returncode, said[:300]))
    return done.stdout.decode("utf-8").replace("\r\n", "\n")
