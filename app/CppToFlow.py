"""CppToFlow - the tree of a C or C++ file (libclang, CppTree) and its text (clang-format's shape, CppScan) as the rows of a flow code file. The parser's one pass: it walks the tree once and writes the rows. It writes no C++ and no commented copy of the source.
A row is a line of the source: the text of a row is the line as clang-format wrote it, never rebuilt from the tree. The tree decides only what a line IS (a function header, an else, a closing brace).
	function, method, constructor    input(void f(int a) {) ... end(})
	class, struct, union, namespace, extern "C" {      input(class A {) ... end(};)
	if / else if / else              branch(if (a) {) path() ... path(} else if (b) {) ... path(} else {) ... bend(})
	for, while, range for            loop(for (...) {) ... lend(})
	do ... while                     loop(do {) ... lend(} while (x);)
	switch                           branch(switch (x) {) path(case 1:) ... path(default:) ... bend(})
	try / catch                      branch(try {) path() ... path(} catch (E e) {) ... bend(})
	#if, #ifdef, #ifndef / #elif, #else / #endif    branch(#ifdef X) path() ... path(#else) ... bend(#endif)   (one with no partner, or one that crosses a block of code, is a generic row)
	#include, #define, any other directive, using    event(...)   (a directive over several lines: its first line, then each line as a generic row)
	a call whose first word is Serial, cout or write  output(...)
	anything else                    set(the statement)
	a bare { } block, a label        generic rows for the braces; a label (`case`, `default` outside a switch, `name:`) is a set row
	a comment on its own line        a set row with no text and the comment      a // comment after code: the comment of that row
A statement over several lines, a multi-line /* */ comment, an enum, a braced list: a note line `;@beginvar`, one generic row for each of its lines exactly as in the source, a note line `;@endvar`. VFlow draws what is between them as one box.
Every line of the source lands in exactly one row, or is a blank line (not carried), or is a line of a box. A line that no node of the tree places (clang could not read it) is a generic row and is counted in `flat`, so it is told to the person and nothing is lost.
The words of the legacy parser (cppParser.py) that choose a kind are carried as constants below: EVENT_WORDS and OUTPUT_WORDS, first word of a statement."""

import re

from FlowFile import BEGIN_VAR, END_VAR, NOTE, Row
from CppScan import CLOSING, MIDDLE, OPENING
import CppTree
import FlowToCpp
import clang.cindex as cindex

K = cindex.CursorKind
FUNCTIONS = (K.FUNCTION_DECL, K.CXX_METHOD, K.CONSTRUCTOR, K.DESTRUCTOR, K.CONVERSION_FUNCTION, K.FUNCTION_TEMPLATE)
CONTAINERS = (
    K.CLASS_DECL,
    K.STRUCT_DECL,
    K.UNION_DECL,
    K.CLASS_TEMPLATE,
    K.CLASS_TEMPLATE_PARTIAL_SPECIALIZATION,
    K.NAMESPACE,
    K.LINKAGE_SPEC,
)
LOOPS = (K.FOR_STMT, K.WHILE_STMT, K.CXX_FOR_RANGE_STMT)
LABELS = (K.CASE_STMT, K.DEFAULT_STMT)
EVENT_WORDS = ("using", "delay")  #   from the legacy parser: a statement that starts with one of these is an event row
OUTPUT_WORDS = ("Serial", "cout", "write")  #   from the legacy parser: a statement that starts with one of these is an output row
FIRST_WORD = re.compile(r"(?:std::)?([A-Za-z_]\w*)")
LABEL_LINE = re.compile(r"^(case\b[^;]*|default)\s*:$")
END = 10**9  #   a line number after every line of any file


class Walker:
    def __init__(self, scan, progress=None, demoted=frozenset()):
        self.scan = scan
        self.lines = scan.lines
        self.progress = progress  #   Progress.py: told the line of each statement as it is written (None: nobody is told)
        self.demoted = demoted  #   the #if groups that are written as generic rows
        self.rows = []
        self.row_lines = []  #   the source line each row came from (parallel to rows)
        self.last = 0  #   the last line of the source that has been written
        self.flat = []  #   lines that no node placed: generic rows
        self.boxed = []  #   (first, last) of each statement written as a box
        self.at = self.side_items()

    def side_items(self):
        """first line -> (last line, kind) of every comment on its own lines and every directive."""
        found = {}
        for line in self.scan.standalone:
            found[line] = (line, "comment")
        for first, last in self.scan.blocks.items():
            found[first] = (last, "block")
        for first, directive in self.scan.directives.items():
            found[first] = (directive.last, "directive")
        return found

    def walk(self, root):
        """The rows of a file."""
        self.block(CppTree.children(root), END)
        return self.rows

    def add(self, kind, text, comment=None, line=0):
        self.rows.append(Row(kind, text, comment))
        self.row_lines.append(line)

    # ---- lines that are not statements ------------------------------------------------------------------
    def fill(self, before):
        """Write what stands in the source between the last written line and line `before`: comments, directives, and any code line that no node placed."""
        number = self.last + 1
        limit = min(before, len(self.lines) + 1)
        while number < limit:
            item = self.at.get(number)
            if item is not None:
                self.side(number, item)
            elif self.lines[number - 1].strip():
                self.stray(number)
            number = max(number, self.last) + 1

    def side(self, first, item):
        last, kind = item
        if kind == "comment":
            self.add("set", "", self.scan.standalone[first], first)
        elif kind == "block":
            self.lines_as(first, last, "generic")
        else:
            self.directive(first)
        self.last = max(self.last, last)

    def stray(self, number):
        """A code line the tree did not place: a generic row, exactly as it is."""
        text = self.scan.code_of(number)
        plain = text.endswith(";") and not text.startswith(("}", "{"))  #   one whole statement on its line: the kind its first word gives
        label = LABEL_LINE.match(text)  #   a `case` or `default` line that the tree lost (its statement had an error): still a path of its switch
        kind = "path" if label else self.kind_of(text) if plain else "generic"
        self.add(kind, text, self.scan.trailing.get(number), number)
        if number not in self.scan.inside:
            self.flat.append(number)
        self.last = number

    def lines_as(self, first, last, kind):
        """Lines first..last that stand as they are: one generic row for a single line, a box for several."""
        if first == last:
            self.add(kind, self.lines[first - 1].strip(), None, first)
        else:
            self.box(first, last)

    def box(self, first, last):
        """Several lines as one box: the begin mark, each line a generic row (the white space in front of the first line is left off, each four spaces inside become one tab, the export puts the indentation back from where the box stands), the end mark."""
        self.add(NOTE, BEGIN_VAR, None, first)
        base = self.lines[first - 1][: self.scan.indent(first)]
        for number in range(first, last + 1):
            line = self.lines[number - 1]
            line = line[len(base) :] if line.startswith(base) else line.lstrip()
            run = len(line) - len(line.lstrip(" "))
            self.add("generic", "\t" * (run // 4) + " " * (run % 4) + line[run:].rstrip(), None, number)
        self.add(NOTE, END_VAR, None, last)

    def directive(self, first):
        scan = self.scan
        found = scan.directives[first]
        group = scan.group.get(first)
        text, comment = scan.code_of(first), scan.trailing.get(first)
        conditional = found.word in OPENING + MIDDLE + CLOSING
        if conditional and (group is None or group in self.demoted):
            for number in range(first, found.last + 1):
                self.add("generic", self.lines[number - 1].strip(), None, number)
        elif found.word in OPENING:
            self.add("branch", text, comment, first)
            self.add("path", "", None, first)
        elif found.word in MIDDLE:
            self.add("path", text, comment, first)
        elif found.word in CLOSING:
            self.add("bend", text, comment, first)
        else:
            self.add("event", text, comment if found.last == first else None, first)
            for number in range(first + 1, found.last + 1):
                self.add("generic", self.lines[number - 1].strip(), None, number)

    # ---- the pieces a statement is made of ----------------------------------------------------------------
    def opener(self, kind, first, open_line):
        """The header of a block, from line `first` to the line of its `{`: one row for the first line, each other line a generic row."""
        scan = self.scan
        self.add(kind, scan.code_of(first), scan.trailing.get(first), first)
        for number in range(first + 1, open_line + 1):
            self.add("generic", self.lines[number - 1].strip(), None, number)
        self.last = max(self.last, open_line)

    def closer(self, kind, line):
        """The row of the line that closes a block (`}`, `};`, `} while (x);`, with a comment after it)."""
        self.add(kind, self.scan.code_of(line), self.scan.trailing.get(line), line)
        self.last = max(self.last, line)

    def divider(self, line, open_line):
        """A path: the line that closes one part and opens the next (`} else {`), and the lines after it up to the `{`."""
        self.opener("path", line, open_line)

    def kind_of(self, text):
        word = FIRST_WORD.match(text)
        if word and word.group(1) in EVENT_WORDS:
            return "event"
        if word and word.group(1) in OUTPUT_WORDS:
            return "output"
        return "set"

    def simple(self, node):
        """A statement that holds no block of its own: one row, or a box when it is over several lines."""
        first, last = CppTree.first_line(node), CppTree.last_line(node)
        if last == first:
            text = self.scan.code_of(first)
            self.add(self.kind_of(text), text, self.scan.trailing.get(first), first)
        else:
            self.box(first, last)
            self.boxed.append((first, last))
        self.last = max(self.last, last)

    # ---- statements ---------------------------------------------------------------------------------------
    def block(self, nodes, bound, in_switch=False):
        """The statements of a body, with the comments, directives and stray lines between them. `bound` is the line that closes the body (END: the end of the file)."""
        for node in nodes:
            first = CppTree.first_line(node)
            if first <= self.last:
                continue
            self.fill(first)
            if self.progress is not None:
                self.progress.reach(first)
            if first <= self.last:
                continue
            if in_switch and CppTree.kind(node) in LABELS:
                self.label(node, "path")
            else:
                self.statement(node)
        self.fill(bound)

    def statement(self, node):
        kind = CppTree.kind(node)
        first, last = CppTree.first_line(node), CppTree.last_line(node)
        if last == first or kind is None:
            self.simple(node)
        elif kind in FUNCTIONS:
            self.function(node)
        elif kind in CONTAINERS:
            self.container(node)
        elif kind == K.IF_STMT:
            self.chain(node, self.if_bodies(node))
        elif kind == K.CXX_TRY_STMT:
            self.chain(node, self.try_bodies(node))
        elif kind in LOOPS:
            self.loop(node, False)
        elif kind == K.DO_STMT:
            self.loop(node, True)
        elif kind == K.SWITCH_STMT:
            self.switch(node)
        elif kind == K.COMPOUND_STMT:
            self.bare_block(node)
        elif kind in LABELS or kind == K.LABEL_STMT:
            self.label(node, "set")
        else:
            self.simple(node)

    @staticmethod
    def compound_in(kids):
        """The first body in braces among the children of a statement."""
        for kid in kids:
            if CppTree.kind(kid) == K.COMPOUND_STMT:
                return kid
        return None

    @staticmethod
    def last_compound(kids):
        found = [kid for kid in kids if CppTree.kind(kid) == K.COMPOUND_STMT]
        return found[-1] if found else None

    def function(self, node):
        body = self.last_compound(CppTree.children(node))
        if body is None or CppTree.last_line(body) == CppTree.first_line(body):
            self.simple(node)
            return
        self.opener("input", CppTree.first_line(node), CppTree.first_line(body))
        self.block(CppTree.children(body), CppTree.last_line(body))
        self.closer("end", CppTree.last_line(body))

    def container(self, node):
        first, last = CppTree.first_line(node), CppTree.last_line(node)
        if CppTree.kind(node) == K.LINKAGE_SPEC:
            tokens = [token.spelling for token in node.get_tokens()][:3]
            opened = CppTree.brace_line(node) if tokens[2:] == ["{"] else None
        else:
            opened = CppTree.brace_line(node)
        if opened is None or opened == last:
            self.simple(node)
            return
        self.opener("input", first, opened)
        self.block(CppTree.children(node), last)
        self.closer("end", last)

    def if_bodies(self, node):
        """The body of each part of an if / else if / else chain; None when a part has no braces."""
        bodies = []
        kids = CppTree.children(node)
        while True:
            body = self.compound_in(kids)
            if body is None:
                return None
            bodies.append(body)
            kids_after = kids[kids.index(body) + 1 :]
            if not kids_after:
                return bodies
            after = kids_after[0]
            if CppTree.kind(after) == K.IF_STMT:
                kids = CppTree.children(after)
            elif CppTree.kind(after) == K.COMPOUND_STMT:
                bodies.append(after)
                return bodies
            else:
                return None

    def try_bodies(self, node):
        """The try body and the body of each catch."""
        bodies = []
        for kid in CppTree.children(node):
            if CppTree.kind(kid) == K.CXX_CATCH_STMT:
                body = self.last_compound(CppTree.children(kid))
            else:
                body = kid if CppTree.kind(kid) == K.COMPOUND_STMT else None
            if body is None:
                return None
            bodies.append(body)
        return bodies or None

    def chain(self, node, bodies):
        """A branch: the header, an empty first path, each body, and between two bodies the path (the line that closes one and opens the next); the last line closes the branch."""
        if bodies is None:
            self.simple(node)
            return
        self.opener("branch", CppTree.first_line(node), CppTree.first_line(bodies[0]))
        self.add("path", "", None, CppTree.first_line(node))
        for index, body in enumerate(bodies):
            self.block(CppTree.children(body), CppTree.last_line(body))
            if index + 1 < len(bodies):
                self.divider(CppTree.last_line(body), CppTree.first_line(bodies[index + 1]))
        self.closer("bend", CppTree.last_line(bodies[-1]))

    def loop(self, node, is_do):
        kids = CppTree.children(node)
        body = self.compound_in(kids) if is_do else self.last_compound(kids)
        if body is None:
            self.simple(node)
            return
        self.opener("loop", CppTree.first_line(node), CppTree.first_line(body))
        self.block(CppTree.children(body), CppTree.last_line(body))
        self.closer("lend", CppTree.last_line(node) if is_do else CppTree.last_line(body))

    def switch(self, node):
        body = self.last_compound(CppTree.children(node))
        if body is None:
            self.simple(node)
            return
        self.opener("branch", CppTree.first_line(node), CppTree.first_line(body))
        self.block(CppTree.children(body), CppTree.last_line(body), in_switch=True)
        self.closer("bend", CppTree.last_line(body))

    def bare_block(self, node):
        first, last = CppTree.first_line(node), CppTree.last_line(node)
        self.add("generic", self.lines[first - 1].strip(), None, first)
        self.last = first
        self.block(CppTree.children(node), last)
        self.add("generic", self.lines[last - 1].strip(), None, last)
        self.last = max(self.last, last)

    def label(self, node, kind):
        """`case 1:`, `default:` or `name:`: the row of its line (a path inside a switch, a set row anywhere else), then the statement that follows it."""
        line = CppTree.first_line(node)
        self.add(kind, self.scan.code_of(line), self.scan.trailing.get(line), line)
        self.last = max(self.last, line)
        kids = CppTree.children(node)
        if not kids:
            return
        follows = kids[-1]
        if CppTree.kind(follows) == K.COMPOUND_STMT and CppTree.first_line(follows) == line:
            self.bare_block_after(follows)
        elif CppTree.first_line(follows) > line:
            if CppTree.kind(follows) in LABELS:
                self.label(follows, kind)
            else:
                self.statement(follows)

    def bare_block_after(self, node):
        """A `{` that stands on the line of the label before it (`case 1: {`): the statements, then its `}` as a generic row."""
        last = CppTree.last_line(node)
        self.block(CppTree.children(node), last)
        self.add("generic", self.lines[last - 1].strip(), None, last)
        self.last = max(self.last, last)


def rows_of(scan, root, progress=None):
    """(rows, walker) for a file. An #if whose #else or #endif would close a block of code (or the other way round) is written as generic rows: the walk is made again with that group set aside, until the rows pair up."""
    demoted = set()
    while True:
        walker = Walker(scan, progress, frozenset(demoted))
        rows = walker.walk(root)
        try:
            FlowToCpp.export(rows)
            return rows, walker
        except FlowToCpp.Mismatch as problem:
            groups = {
                scan.group.get(walker.row_lines[index])
                for index in (problem.index, problem.opener)
                if rows[index].text.strip().startswith("#")
            }
            groups.discard(None)
            if not groups - demoted:
                raise
            demoted |= groups
