r"""parse_CPP - a C or C++ file in, a flow code file out, and a check that the flow file says the same thing.
	python app\parse_CPP.py <file.cpp>           parse, print, stop     (.c .cpp .h .ino)
	python app\parse_CPP.py --open <file.cpp>    the same, then open the flow file the way the system opens it (a perfect parse only)
	python app\parse_CPP.py <file.cpp> --no-combine       the combine is ON by default: every run of two or more set or process row, in any mix, is wrapped in an inline box; this switches it off
	python app\parse_CPP.py <file.cpp> --combine [types]   choose the types (none named: set, process; output and event only when named)
	python app\parse_CPP.py --version           print the version and stop
1. clang-format writes the source in one shape (one process, in memory: the file you give is never changed).
2. libclang reads that text as a tree (in this process, with every `#` line blanked so all branches of an #if are read together) and the tree is walked once and written as rows: <file.cpp>.vfc, next to the file (CppToFlow). The `#` lines are read by CppScan: #if/#ifdef/#ifndef = branch, #else/#elif = path, #endif = bend. If that file is already there it is overwritten with no question (Stamp.py: a flow file edited after VFlow's last export is kept first as <file.cpp>.bak.vfc).
3. The check reads the .vfc back, writes the C++ it stands for, runs clang-format on that, and compares it with step 1. An empty difference is a perfect round trip; any difference is printed, and the export is saved as <file.cpp>.roundtrip.txt so it can be looked at.
Output a program can read: `PROGRESS <n>%` lines in steps of five percent while the file is walked (percent of the lines of the source), each sent at once; the LAST line of a clean parse is `PARSED: <n> rows written to <file>, the round trip is PERFECT`.
Exit code: 0 for a flow file that was written and verified (PARSED). Anything else exits non-zero, and the LAST line printed says which step failed and why (read, format, parse, combine, write, check, needs). It never waits for an answer when the console has no input: a question then counts as NO.
Not in this build: detect (does the text look like C++) and recover (rows from a text clang cannot read). Lines libclang cannot place become generic rows and are counted and told, nothing is dropped.
With no file name (or arguments it does not know) it says there is no input file, shows how to give one and the help, and waits for Enter: nothing is a default. What the parser needs is read from app_tree/dependencies.json; when something is missing the console asks yes or no and installs it (Install.py)."""

import os
import sys
import traceback

import Combine
import Console
import CppFormat
import CppScan
import EnvPanel
import ExtensionPanel
import FlowFile
import Install
import InstallPanel
import Language
import Needs
import OpenFile
import Progress
import ProjectEnv
import Stamp
import WindowPlace

OPEN = "--open"
COMBINE = "--combine"
NO_COMBINE = "--no-combine"
NO_COMBINE_ALSO = "--nocombine"  #   the same flag spelled without the hyphen (Luis, 0.0.6)
VERSION = "--version"
VERSION_FILE = os.path.join(Needs.ROOT, ".zygote", "VERSION.txt")  #   line one the version, line two the project name
CORE_VERSION_FILE = os.path.join(Needs.ROOT, ".zygote", "core", "VERSION.txt")  #   line one the Zygote IDE version that built it
ABSENT = "?"  #   a line that cannot be read says so: nothing is guessed
HELP = """parse_CPP: a C or C++ file (.c .cpp .h .ino) in, a flow code file (.vfc) out, and a check that the flow file says the same thing.

    python app\\parse_CPP.py <file.cpp>           parse, print, stop
    python app\\parse_CPP.py --open <file.cpp>    the same, then open the flow file by the system's association (a perfect parse only)
    python app\\parse_CPP.py <file.cpp> --no-combine
                                                   switch the combine off (it is on by default). --nocombine means the same.
    python app\\parse_CPP.py <file.cpp> --no-combine [types]
                                                   with types (set, process, output, event): those are never wrapped and end a run; wins over --combine.
    python app\\parse_CPP.py <file.cpp> --combine [types | all]
                                                   choose which linear types are wrapped; no types means set, process, output and event.
                                                   By default every run of two or more linear rows (set, process, output, event, in any mix)
                                                   is wrapped in an inline box; each row keeps its old type in its comment.
                                                   Put the file before --combine, or end the types with another flag.
    python app\\parse_CPP.py --version           print the version and stop

The file you give is never changed. The flow file is written next to it as <file.cpp>.vfc and overwritten if it is already there; no question is asked.
If the code file carries VFlow's export stamp and the flow file on disk was edited after that export, the old flow file is kept once as <file.cpp>.bak.vfc first.
While it works it prints `PROGRESS <n>%` in steps of five percent (lines of the file). The last line of a clean parse is `PARSED: ...`.
Exit code 0 means the flow file was written and verified (PARSED). Anything else exits non-zero and the last line printed says which step failed and why.
libclang and clang-format are needed. If one is missing the console asks yes or no and installs it."""
NO_INPUT = "There is no input file. Give one C or C++ file:"
PARSED_LINE = "PARSED: %d rows written to %s, the round trip is PERFECT"  #   the last line of a clean parse: a program reads the word PARSED
RECOVERED_LINE = "RECOVERED: %d rows written to %s, %d lines could not be parsed (blank generic rows marked 'recovered line'), not verified"  #   the last line of a recovered parse: a program reads the word RECOVERED
LEFTOVER = ".roundtrip.txt"  #   the export of a run that was not perfect: written next to the source, removed when the next run starts


def clean_text(text):
    return text.replace("\r\n", "\n").replace("\r", "\n")


def rows_of(text, path, progress=None):
    """(rows, walker, tree) of C or C++ text (already as clang-format writes it). progress: a Progress that is told how far the walk is (None: silent)."""
    import CppToFlow  #   these two need libclang: imported here, after the check of what is installed
    import CppTree

    scan = CppScan.Scan(text)
    tree = CppTree.parse(scan.blanked(), path)
    rows, walker = CppToFlow.rows_of(scan, tree.root, progress)
    return rows, walker, tree


def say(line):
    """One line to the console, sent at once: a program that reads the pipe must see it while the parse is running."""
    print(line, flush=True)


def walk_with_progress(formatted, path):
    """(rows, walker, tree) of the text, printing PROGRESS lines in steps of five percent as the walk goes on."""
    progress = Progress.Progress(formatted.count("\n") + 1, say)
    progress.start()
    found = rows_of(formatted, path, progress)
    progress.finish()
    return found


def export_name(path):
    """What VFlow's Export names the code file: an underscore in front of the name, so it never lands on the source."""
    return "_" + os.path.basename(path)


SHOWN = 8  #   the lines of a difference printed on the console; the whole export is in the leftover file (a host that shows only the last lines still sees the summary)
USER_PROBLEMS = (UnicodeDecodeError, OSError, CppFormat.FormatError)  #   what is wrong with the file you gave, not with the parser


CANCELLED_LINE = "CANCELLED: the extension was not accepted, nothing was parsed"  #   the last line of a run the user cancelled at the extension window


class Failure(Exception):
    """A step that did not finish: its name, and what went wrong in plain words."""

    def __init__(self, step, message):
        super().__init__(message)
        self.step = step
        self.message = message

    def line(self):
        """The last line printed: the most useful sentence."""
        return "FAILED (%s): %s" % (self.step, self.message)


class Cancelled(Failure):
    """The user pressed Cancel (or closed the extension window): not a failure of the parser, but the run ends without a flow file and exits non-zero."""

    def __init__(self):
        super().__init__("extension", CANCELLED_LINE)

    def line(self):
        return CANCELLED_LINE


def describe(problem):
    """An exception in plain words: its kind and message, the line of the file when it knows one, and where in the parser it happened when the parser is what failed."""
    words = "%s: %s" % (type(problem).__name__, " ".join(str(problem).split()))  #   one line, whatever the message holds
    line = getattr(problem, "lineno", None)
    if line is not None and "line %s" % line not in words:
        words += " (line %s of the file)" % line
    if not isinstance(problem, USER_PROBLEMS) and problem.__traceback__ is not None:
        frame = traceback.extract_tb(problem.__traceback__)[-1]
        words += " (inside the parser: %s line %d)" % (os.path.basename(frame.filename), frame.lineno)
    return words


def take(step, function, *args):
    """Run one step; anything that goes wrong in it is a Failure that names the step."""
    try:
        return function(*args)
    except Failure:
        raise
    except Exception as problem:
        raise Failure(step, describe(problem)) from problem


def read_text(path):
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return clean_text(handle.read())


def source_line(formatted, text):
    """The number of the first line of the source (as clang-format writes it) that holds this text; None when it is not there."""
    for number, line in enumerate(formatted.split("\n"), 1):
        if line.strip() == text.strip():
            return number
    return None


def where_it_differs(formatted, result):
    """'line N of the source as clang-format writes it: <the line>' for the first line that is different, or '' when the difference holds no source line."""
    for line in result.difference:
        if line.startswith("-") and not line.startswith("---"):
            number = source_line(formatted, line[1:])
            if number is not None:
                return "line %d of the source as clang-format writes it: %s" % (number, line[1:].strip())
    return ""


def say_difference(path, formatted, result):
    """Print the difference (the first lines of it), save the export, and return the summary for the last line."""
    leftover = path + LEFTOVER
    with open(leftover, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(result.exported)
    print("  check      NOT PERFECT: the flow file does not say the same thing as the source")
    if result.problem:
        print("             " + result.problem)
    for line in result.difference[:SHOWN]:
        print(line)
    if len(result.difference) > SHOWN:
        print("... %d more lines of difference" % (len(result.difference) - SHOWN))
    print("  the export is saved as %s (it is removed when the next run starts)" % leftover)
    if result.problem:
        return "the flow file was written but its export is not C or C++: %s" % result.problem
    first = where_it_differs(formatted, result)
    return "the flow file was written but exports back to different C or C++ (%d lines of difference)%s" % (
        len(result.difference),
        (", first at " + first) if first else "",
    )


def keep_or_replace(stamp, flow_path):
    """Before the flow file is written: say what happens to one already there, and keep it once as the backup when it was edited after the last export."""
    what = Stamp.Replace.decide(stamp, flow_path)
    name = os.path.basename(flow_path)
    if what == Stamp.EDITED:
        backup = Stamp.Replace.keep_backup(flow_path)
        print("  backup     %s was changed after the export it came from: kept as %s" % (name, os.path.basename(backup)))
    if what != Stamp.NEW:
        print("  replaced   %s" % name)


def run(path, combine=Combine.DEFAULT, chooser=None):
    """Parse the file and check it. The PARSED line when the round trip is perfect; a Failure (the step and the reason) for anything else. combine: the types to collapse into inline boxes (default: set, process, output, event; None: none). chooser: ExtensionPanel.Screen.ask or a stand-in; asked once when the extension is not accepted, it answers 'continue', 'cancel' or None (no screen: the warning line is printed and the parse goes on)."""
    import RoundTrip

    leftover = path + LEFTOVER
    if os.path.exists(leftover):
        os.remove(leftover)
    stamp, text = Stamp.Stamp.split(take("read", read_text, path))  #   VFlow's export stamp is read and its line taken out: it is not code
    print("parse_CPP  %s" % path)
    said = take("read", Language.mismatch, path)
    if said:
        answer = chooser(path) if chooser else None
        if answer == ExtensionPanel.CANCEL:
            print("  extension  %s: cancelled in the window" % os.path.splitext(path)[1])
            raise Cancelled()
        print("  warning    %s" % said)  #   told on the console; with a window the user pressed Continue, with none the file is parsed anyway
    formatted = take("format", CppFormat.format_text, text)
    rows, walker, tree = take("parse", walk_with_progress, formatted, path)
    if tree.declared:
        print("  names      %d names that no header gave (types such as HWND, macros such as CALLBACK, functions, values) were declared for clang; nothing of this is written" % tree.declared)
    if tree.errors:
        first = tree.errors[0]
        print("  clang      %d lines clang cannot type without the headers (not an error: the round trip below checks the result); first: line %d: %s" % (len(tree.errors), first.line, first.message))
    if walker.flat:
        print("  flat       %d lines no statement of the tree placed, written as generic rows: first at line %d" % (len(walker.flat), walker.flat[0]))
    if walker.boxed:
        print("  boxes      %d statements over several lines, each one a box (;@beginvar ... ;@endvar)" % len(walker.boxed))
    if combine is not None:
        collapsed = take("combine", Combine.collapse, rows, combine)
        rows = collapsed.rows
        print("  combine    %d rows of %s in %d inline boxes" % (collapsed.rows_in_runs, " ".join(combine), collapsed.runs))
    flow_path = path + ".vfc"
    take("write", keep_or_replace, stamp, flow_path)
    screen = take("write", WindowPlace.Display.size)
    window = WindowPlace.Place(screen).numbers()
    take("write", FlowFile.write_file, flow_path, rows, export_name(path), None, window)
    written = len([r for r in rows if r.kind != FlowFile.NOTE])
    print("  parse      %d rows  ->  %s" % (written, flow_path))
    print("  window     left %d, top %d, %d x %d pixels (%s)" % (window + ("half of the main screen" if screen else "standard size, no screen found",)))
    result = take("check", RoundTrip.check, formatted, flow_path)
    if result.difference or result.problem:
        raise Failure("check", say_difference(path, formatted, result))
    print(
        "  check      PERFECT: the flow file exports back to the same code (the same after clang-format, blank lines and indentation not compared)"
    )
    return PARSED_LINE % (written, flow_path)


def first_line(path, number=0):
    """Line `number` (from 0) of a small text file, stripped; ABSENT when the file or the line is not there."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            lines = handle.readlines()
    except OSError:
        return ABSENT
    return lines[number].strip() if number < len(lines) and lines[number].strip() else ABSENT


def say_version():
    """Three lines, then exit 0: the project name, the version, the Zygote IDE version. Each is read from the project's own files; a line that is not there prints ?."""
    print(first_line(VERSION_FILE, 1))
    print(first_line(VERSION_FILE, 0))
    print(first_line(CORE_VERSION_FILE, 0))
    return 0


def version_alone(args):
    """--version stands alone: with a file or another switch it is one line and exit code 2."""
    print("--version stands alone, it cannot be used with: %s" % " ".join(word for word in args if word != VERSION))
    return 2


def read_arguments(args):
    """(file, wants_open, rule) when the arguments are one file, maybe --open, maybe --combine with the kinds to box (or `all`), maybe --no-combine with the kinds that are never boxed; None for anything else. rule is a Combine.Rule (default: Combine.DEFAULT and no breakers), or None for a bare --no-combine (the combine is off). A bare --no-combine with --combine is refused. The words after a flag, up to the next flag, are its kinds; the file stands before the flags."""
    file_names = []
    types = []
    breakers = []
    wants_open = False
    combine = False
    off = False
    reading = None
    for arg in args:
        if arg == OPEN and not wants_open:
            wants_open = True
            reading = None
        elif arg == COMBINE and not combine:
            combine = True
            reading = types
        elif arg in (NO_COMBINE, NO_COMBINE_ALSO) and not off:
            off = True
            reading = breakers
        elif arg.startswith("--"):
            return None
        elif reading is not None:
            reading.append(arg)
        else:
            file_names.append(arg)
    if len(file_names) != 1 or (off and not breakers and combine):
        return None
    if off and not breakers:
        return file_names[0], wants_open, None
    return file_names[0], wants_open, Combine.Rule(tuple(types) or Combine.DEFAULT, tuple(breakers))


def no_input(args, reason=None):
    """No usable input: say so, show the format and the help, wait for Enter, close. Exit 0 for no arguments at all (the help screen), 2 when arguments were given that cannot be used (nothing was parsed)."""
    if reason:
        print("parse_CPP: %s" % reason)
    elif args:
        print("parse_CPP: these arguments cannot be used: %s" % " ".join(args))
    if args:
        print("parse_CPP: arguments received: %r  (working folder: %s)" % (args, os.getcwd()))
    print(NO_INPUT)
    print("    python app\\parse_CPP.py <file.cpp>")
    print("")
    print(HELP)
    print("")
    Console.wait_for_enter()
    return 2 if args else 0


def start(path, asker, screen=None):
    """Before the parse: the file is there, and what the parser needs is installed. A Failure when not."""
    if not os.path.isfile(path):
        raise Failure("read", "no such file: %s" % path)
    declaration = Needs.Declaration()
    if not take("needs", Install.ensure, declaration, asker, screen):
        raise Failure("needs", Install.summary(declaration))


def command_line(path, wants_open, combine=Combine.DEFAULT, asker=None, screen=None, chooser=None):
    """Parse, print, stop. 0 when the flow file is perfect; 1 for everything else (the last line printed says why)."""
    asker = asker or Console.Asker()
    try:
        take("start", start, path, asker, screen)
        last = run(path, combine, chooser)
    except Failure as failure:
        if wants_open and failure.step == "check":
            print("  open       not opened: the flow file is not perfect")
        say(failure.line())
        return 1
    if wants_open:
        OpenFile.open_by_association(path + ".vfc")
    say(last)  #   the last line printed
    return 0


def main(argv):
    args = argv[1:]
    if args == [VERSION]:
        return say_version()
    if VERSION in args:
        return version_alone(args)
    found = read_arguments(args)
    if found is None:
        return no_input(args)
    rule = found[2]
    wrong = Combine.unknown([name for name in (rule.types + rule.breakers if rule else ()) if name != Combine.ALL])
    if wrong:
        return no_input(args, "--combine and --no-combine take linear rows only (%s, and all for --combine), not: %s" % (", ".join(Combine.LINEAR), " ".join(wrong)))
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)  #   every line leaves at once, also when the output is a pipe
    code = ProjectEnv.route(args, Needs.Declaration(), Console.Asker(), EnvPanel.Screen())  #   the project's own environment (app_tree/env), when there is one or one is wanted (a button when there is a screen)
    if code is not None:
        return code
    screen = InstallPanel.Screen()  #   a window asks when there is a display (also from a console); with no display it opens none and the console question is asked
    return command_line(found[0], found[1], Combine.effective(rule) if rule else None, screen=screen, chooser=ExtensionPanel.Screen.ask)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
