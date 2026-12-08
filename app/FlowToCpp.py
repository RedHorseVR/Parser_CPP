"""FlowToCpp - the rows of a flow code file as C or C++. This is the check's half of the round trip: the parser writes the rows, this reads them back and writes the code they stand for.
Same tree of what is inside what as VFlow's Export (VFExport.code_text and VFCodeView.tree_items, as the exporter of Parser_Python has it), with the changes C and C++ need:
	input / loop / branch     its line (the header and its `{`), then what is inside one level in
	path                      an empty path writes nothing; any other path is the line that closes one part and opens the next (`} else if (b) {`, `} catch (E e) {`, `case 1:`, `#else`), written level with its branch; a `case` of a switch stands one level in
	end / lend / bend         its line (`}`, `};`, `} while (x);`, `#endif`), written level with what it closes
	generic                   the line exactly as it is (and its comment, after two spaces and //)
	any other row             its text, then two spaces and // and its comment; a row with no text is a comment line, or an empty line
	inline box                the rows between ;@begininline and ;@endinline are generic rows (the --combine pass writes them so): the first word of a row's comment is the kind it had; the export writes each as the row it was
A `#if` (or #ifdef, #ifndef) is a branch whose closing row is the `#endif`; a block of code and a `#if` never close each other. A row that does would be a branch that begins in one and ends in the other: that is a Mismatch (a FlowError that says which two rows), and the parser keeps such `#if` lines as generic rows instead (CppToFlow).
When the parsers share a library this module moves into it, as it is."""

import re

from FlowFile import BEGIN_INLINE, BEGIN_VAR, KINDS, NOTE, FlowError, Row

CLOSERS = {"end": "input", "bend": "branch", "lend": "loop"}
OPENERS = ("input", "loop", "branch")
COMPOUND = OPENERS + tuple(CLOSERS) + ("path",)  #   rows that open, close or divide what is inside them
LINEAR = tuple(kind for kind in KINDS if kind not in COMPOUND and kind != "generic")  #   the rows that run straight through: nothing inside them (derived, never typed)
INDENT = "    "
SWITCH = re.compile(r"switch\b")
HASH = "#"  #   the family of a row whose text is a directive (#if, #else, #endif)
CODE = "c"  #   the family of every other row


class Mismatch(FlowError):
    """A `#` row and a row of code that close each other. `index` is the row (counted from 0) that was found wrong, `opener` the row it tried to close."""

    def __init__(self, message, index, opener):
        super().__init__(message)
        self.index = index
        self.opener = opener


def family(row):
    """HASH for a row that holds a directive, CODE for any other row; None for a row with no text (an empty path)."""
    text = row.text.strip()
    if not text:
        return None
    return HASH if text.startswith("#") else CODE


class Exporter:
    def __init__(self):
        self.lines = []
        self.stack = []  #   [kind, depth of the line that opened it, 1 for a switch (its cases are one level in), family, index of the row, its text]
        self.depth = 0  #   the depth of the lines being written
        self.box = False  #   inside a begin and end mark: the generic rows are code, indented from where the box stands
        self.inline = False  #   inside an inline box: a generic row's comment starts with the kind it had

    def run(self, rows):
        for index, row in enumerate(rows):
            self.one(index, row)
        if self.stack:
            raise FlowError("the rows end with a %s that is never closed" % self.stack[-1][0])
        return "".join(line + "\n" for line in self.lines)

    def one(self, index, row):
        if row.kind == NOTE:
            self.box = row.text in (BEGIN_VAR, BEGIN_INLINE)
            self.inline = row.text == BEGIN_INLINE
        elif row.kind in OPENERS:
            self.put(self.depth, row)
            self.stack.append([row.kind, self.depth, 1 if self.is_switch(row) else 0, family(row), index, row.text.strip()])
            self.depth += 1
        elif row.kind == "path":
            self.path(index, row)
        elif row.kind in CLOSERS:
            self.close(index, row)
        else:
            self.put(self.depth, row)

    @staticmethod
    def is_switch(row):
        return row.kind == "branch" and SWITCH.match(row.text.strip()) is not None

    def top(self, index, row, allowed):
        """The row that is open now, which must be one of `allowed`; its family must be this row's family (an empty row has none to give)."""
        if not self.stack or self.stack[-1][0] not in allowed:
            raise FlowError("row %d: %s closes nothing" % (index + 1, row.kind))
        top = self.stack[-1]
        mine = family(row)
        if mine is not None and top[3] is not None and mine != top[3]:
            raise Mismatch(
                "row %d: %s %r ends a block that was opened by row %d %r (a # line and code do not close each other)"
                % (index + 1, row.kind, row.text.strip(), top[4] + 1, top[5]),
                index,
                top[4],
            )
        return top

    def path(self, index, row):
        if not self.stack or self.stack[-1][0] not in ("branch", "loop"):
            raise FlowError("row %d: a path outside a branch or a loop" % (index + 1))
        opened, extra = self.top(index, row, ("branch", "loop"))[1:3]
        if row.text.strip() or row.comment is not None:
            self.put(opened + extra, row)
        self.depth = opened + 1 + extra

    def close(self, index, row):
        top = self.top(index, row, (CLOSERS[row.kind],))
        self.stack.pop()
        if row.text.strip() or row.comment is not None:
            self.put(top[1], row)
        self.depth = top[1]

    @staticmethod
    def was(row):
        """The row an inline box's generic row stands for (kind from the first word of its comment); None when the comment does not start with a linear kind."""
        word = (row.comment or "").split(" ", 1)[0]
        if word not in LINEAR:
            return None
        return Row(word, row.text, None if row.comment == word else row.comment[len(word) + 1 :])

    def put(self, depth, row):
        if row.kind == "generic" and self.inline and self.was(row) is not None:
            self.put(depth, self.was(row))
        elif row.kind == "generic" and self.box:
            level = len(row.text) - len(row.text.lstrip("\t"))  #   a tab in front of a row of a box is one level
            self.lines.append(INDENT * (depth + level) + row.text[level:] if row.text.strip() else "")
        elif row.kind == "generic":
            self.lines.append(row.text if row.comment is None else row.text + "  //" + row.comment)
        elif not row.text and row.comment is None:
            self.lines.append("")
        elif not row.text:
            self.lines.append(INDENT * depth + "//" + row.comment)
        else:
            indent = "" if family(row) == HASH else INDENT * depth  #   a # line stands at the start of its line
            self.lines.append(indent + row.text + ("" if row.comment is None else "  //" + row.comment))


def export(rows):
    """The C or C++ text of the rows."""
    return Exporter().run(rows)
