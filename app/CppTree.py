"""CppTree - the tree of a C or C++ source, read by libclang inside this program (a library call: no process, no file written).
What is given to libclang is the text with every directive line made empty (CppScan.blanked): no include is read and no macro is defined, so the tree does not depend on which headers this computer has, and the code of every branch of every #if is in it. The price: a name that a header or a macro would have given is unknown to clang. It reports that as errors (a missing type, a missing function), and the tree still holds the statements around them. The errors are counted and the first one is told to the person; none of them stops the parse.
Language mode by extension: .c is read as C; every other extension (.cpp, .h, .ino and the rest) as C++. No list of extensions is kept: the one thing the extension decides is C or C++.
The tree is only structure: where a function, a class, an if, a loop, a switch or a try begins and ends. The text of every row comes from the lines of the source (CppToFlow), never from the tree."""

import collections
import os
import re

import clang.cindex as cindex

C_ARGS = ["-x", "c", "-w", "-ferror-limit=0"]
CPP_ARGS = ["-x", "c++", "-std=c++17", "-w", "-ferror-limit=0"]  #   -w: no warnings, errors only
Problem = collections.namedtuple("Problem", "line message column")
CONVENTION = re.compile(r"^\s*\w[\w\s\*&:]*?\s+(_*[A-Z][A-Z0-9_]*)\s+\*?\s*[A-Za-z_]\w*\s*\(")  #   a name in capitals between the type and the name of a function (CALLBACK, WINAPI): a calling convention the system headers define
KEYWORDS = frozenset(
    "auto bool break case char class const constexpr continue default do double else enum extern float for goto if inline int long namespace "
    "register return short signed sizeof static struct switch template this typedef typename union unsigned using virtual void volatile while".split()
)  #   words of the language itself: never declared as a name
WORD = re.compile(r"[A-Za-z_]\w*")
HEADER = os.path.abspath(os.sep + "cpp_names.h")  #   the name of the header libclang is given in memory (never a file)
PASSES = 6  #   how many times the text is read while unknown names are being declared
Tree = collections.namedtuple("Tree", "root errors declared")  #   root: the translation unit's cursor; errors: the Problems clang reported in the last reading; declared: how many unknown names (types, macros, functions, values) were declared for it


def arguments(path):
    """The libclang arguments for a file: C for .c, C++ for everything else."""
    return C_ARGS if os.path.splitext(path)[1].lower() == ".c" else CPP_ARGS


def problems(unit, name):
    """The errors in the text itself (a problem of the declared names is not one)."""
    return [
        Problem(item.location.line, item.spelling, item.location.column)
        for item in unit.diagnostics
        if item.severity >= cindex.Diagnostic.Error and item.location.file is not None and os.path.basename(item.location.file.name) == name
    ]


def word_at(blanked, problem):
    """The name that stands at the place of a problem (empty when there is none)."""
    line = blanked.split("\n")[problem.line - 1]
    found = WORD.match(line, problem.column - 1)
    return found.group(0) if found else ""


def prelude(names, plain_c):
    """What stands in front of the text as a header of clang's own (read by libclang, written nowhere): each unknown type name a typedef, each name that is a macro of the system headers (a calling convention, for example) empty, each undeclared function a declaration that takes anything, each undeclared value an int."""
    types, empties, calls, values = names
    anything = "()" if plain_c else "(...)"
    lines = ["typedef int %s;" % name for name in sorted(types)]
    lines += ["#define %s" % name for name in sorted(empties)]
    lines += ["int %s%s;" % (name, anything) for name in sorted(calls)]
    lines += ["extern int %s;" % name for name in sorted(values - calls)]
    return "\n".join(lines) + "\n"


def parse(blanked, path):
    """The Tree of `blanked` text (a file of the name `path`). libclang that cannot be loaded, or text it cannot start on, is an exception for the caller to report.
    A type name that no header gave (HWND, LRESULT) would turn a function header into a variable and its body into lines the tree does not place. So the text is read again, up to PASSES times, with each unknown type name declared as a typedef (and each name that cannot be a type, such as CALLBACK, as an empty macro) in a header that is only given to libclang; the lines and columns of the text do not move."""
    name = "source" + os.path.splitext(path)[1]
    index = cindex.Index.create()
    names = (set(), set(), set(), set())  #   types, empties, calls, values
    types, empties, calls, values = names
    for _ in range(PASSES):
        files = [(name, blanked), (HEADER, prelude(names, arguments(path) is C_ARGS))]
        unit = index.parse(name, args=arguments(path) + ["-include", HEADER], unsaved_files=files)
        found = problems(unit, name)
        before = sum(len(group) for group in names)
        for problem in found:
            word = word_at(blanked, problem)
            if word in KEYWORDS:
                continue
            if problem.message.startswith("unknown type name '") and word:
                types.add(word)
            elif problem.message.startswith("use of undeclared identifier '") and word and word not in types | empties:
                (calls if blanked.split("\n")[problem.line - 1][problem.column - 1 + len(word) :].lstrip().startswith("(") else values).add(word)
            elif problem.message.startswith("cannot combine with previous") and word:
                types.discard(word)
                empties.add(word)
            elif problem.message.startswith("expected ';' after top level declarator"):
                convention = CONVENTION.search(blanked.split("\n")[problem.line - 1])
                if convention and convention.group(1) not in KEYWORDS:
                    empties.add(convention.group(1))
        if before == sum(len(group) for group in names):
            break
    return Tree(unit.cursor, found, sum(len(group) for group in names))


def first_line(cursor):
    return cursor.extent.start.line


def last_line(cursor):
    return cursor.extent.end.line


def position(cursor):
    """Where a cursor starts: (line, column)."""
    return (cursor.extent.start.line, cursor.extent.start.column)


def children(cursor):
    """The children of a cursor in the order they stand in the source; none that have no place in it."""
    own = cursor.translation_unit.spelling
    found = [
        child
        for child in cursor.get_children()
        if first_line(child) > 0 and child.location.file is not None and child.location.file.name == own
    ]  #   not the names declared in the header of clang's own (HEADER)
    return sorted(found, key=position)


def kind(cursor):
    """The kind of a cursor; None for a kind this libclang binding has no name for (the cursor is then handled as a plain statement)."""
    try:
        return cursor.kind
    except ValueError:
        return None


def brace_line(cursor):
    """The line of the first `{` of a cursor (a class, a namespace, an extern "C" block); None when it has none."""
    for token in cursor.get_tokens():
        if token.spelling == "{":
            return token.location.line
    return None
