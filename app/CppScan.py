"""CppScan - what the tree does not keep, read from the text of a C or C++ source (already in the one shape of clang-format).
The tree (libclang) has no comments and, with an `#if`, only the branch that is on. This reads the text once, character by character, and keeps:
  comments       a `//` comment after code (trailing), a `//` comment on a line of its own (standalone), a /* */ comment that stands alone on its lines (a block, one line or many), and the lines that continue a comment or a raw string that began on an earlier line (inside)
  directives     every `#` line (a `#` that is the first thing on a line, outside any comment or string), with its continuation lines when it ends in a backslash, and the word after the `#`
  groups         which `#else`, `#elif` and `#endif` belong to which `#if`, `#ifdef` or `#ifndef` (by the line of the `#if`; None for one with no partner)
Nothing here looks at the tree and nothing here writes a row. The preprocessor is not run: a directive is only read as text, so every branch of every `#if` is seen, and no include or macro is expanded.
Lines count from 1. A column is a character of the line."""

import collections
import re

Directive = collections.namedtuple("Directive", "first last word")
OPENING = ("if", "ifdef", "ifndef")
MIDDLE = ("elif", "else", "elifdef", "elifndef")
CLOSING = ("endif",)
WORD = re.compile(r"#\s*([A-Za-z_]\w*)")
RAW_PREFIX = re.compile(r"(?<![A-Za-z0-9_])(?:u8|u|U|L)?R$")  #   the letters in front of a quote that make it a raw string: R"x( ... )x"
NEWLINES = re.compile(r"\r\n|\r|\n")


class Scan:
    def __init__(self, text):
        self.lines = NEWLINES.split(text)
        self.trailing = {}  #   line -> text after // of a comment that follows code
        self.standalone = {}  #   line -> text after // of a line that holds only a // comment
        self.comment_col = {}  #   line -> column of the // of both kinds
        self.blocks = {}  #   first line -> last line of a /* */ comment that stands alone on its lines
        self.inside = set()  #   the lines that continue a /* */ comment or a raw string begun on an earlier line
        self.directives = {}  #   first line -> Directive
        self.group = {}  #   first line of a directive -> first line of its #if (None: no partner)
        Reader(self).read()
        self.pair()

    # ---- text ---------------------------------------------------------------------------------------
    def code_of(self, line):
        """The line as code: its // comment cut off, white space at both ends removed."""
        text = self.lines[line - 1]
        cut = self.comment_col.get(line)
        if cut is not None and line in self.trailing:
            text = text[:cut]
        return text.strip()

    def indent(self, line):
        text = self.lines[line - 1]
        return len(text) - len(text.lstrip())

    def blanked(self):
        """The text with every line of a directive empty (so the tree sees all the code of every branch, and the line numbers stay)."""
        gone = set()
        for directive in self.directives.values():
            gone.update(range(directive.first, directive.last + 1))
        return "\n".join("" if number in gone else text for number, text in enumerate(self.lines, 1))

    # ---- #if groups ----------------------------------------------------------------------------------
    def pair(self):
        """Fill `group`: the `#if` that each directive of an #if/#else/#endif belongs to."""
        stack = []
        for first in sorted(self.directives):
            word = self.directives[first].word
            if word in OPENING:
                stack.append(first)
                self.group[first] = first
            elif word in MIDDLE:
                self.group[first] = stack[-1] if stack else None
            elif word in CLOSING:
                self.group[first] = stack.pop() if stack else None

    def unpaired(self):
        """The first lines of the #if directives that are never closed."""
        stack = []
        for first in sorted(self.directives):
            word = self.directives[first].word
            if word in OPENING:
                stack.append(first)
            elif word in CLOSING and stack:
                stack.pop()
        return stack


class Reader:
    """One pass over the lines. It only fills the Scan it is given."""

    def __init__(self, scan):
        self.scan = scan
        self.mode = None  #   None, "block" (inside /* */) or "raw" (inside a raw string)
        self.raw_close = ""
        self.block_first = 0
        self.block_alone = False
        self.directive = None  #   [first line, word] while a directive is being read

    def read(self):
        for number, line in enumerate(self.scan.lines, 1):
            if self.mode is not None:
                self.scan.inside.add(number)
            self.one_line(number, line)
            self.end_of_line(number, line)

    def end_of_line(self, number, line):
        """A directive goes on to the next line when this one ends in a backslash."""
        if self.directive is None or line.rstrip().endswith("\\"):
            return
        first, word = self.directive
        self.scan.directives[first] = Directive(first, number, word)
        self.directive = None

    def one_line(self, number, line):
        i = 0
        code = False  #   code was seen on this line before position i
        while i < len(line):
            if self.mode == "block":
                i = self.in_block(number, line, i, code)
                continue
            if self.mode == "raw":
                i = self.in_raw(line, i)
                code = True
                continue
            char = line[i]
            if char in " \t":
                i += 1
            elif line.startswith("//", i):
                self.line_comment(number, line, i, code)
                return
            elif line.startswith("/*", i):
                i = self.block_start(number, line, i, code)
            elif char == "#" and not code and self.directive is None:
                self.directive = [number, self.word_after(line, i)]
                code = True
                i += 1
            elif char == '"':
                i = self.string(line, i)
                code = True
            elif char == "'":
                i = self.character(line, i)
                code = True
            else:
                code = True
                i += 1

    @staticmethod
    def word_after(line, i):
        found = WORD.match(line, i)
        return found.group(1) if found else ""

    def line_comment(self, number, line, i, code):
        text = line[i + 2 :].rstrip()
        self.scan.comment_col[number] = i
        if code:
            self.scan.trailing[number] = text
        else:
            self.scan.standalone[number] = text

    def block_start(self, number, line, i, code):
        """A /* comment. Returns the position after it, or the end of the line when it goes on."""
        end = line.find("*/", i + 2)
        if end >= 0:
            if not code and not line[end + 2 :].strip() and not line[:i].strip():
                self.scan.blocks[number] = number
            return end + 2
        self.mode = "block"
        self.block_first = number
        self.block_alone = not code
        return len(line)

    def in_block(self, number, line, i, code):
        end = line.find("*/", i)
        if end < 0:
            return len(line)
        self.mode = None
        if self.block_alone and not line[end + 2 :].strip():
            self.scan.blocks[self.block_first] = number
        return end + 2

    def in_raw(self, line, i):
        end = line.find(self.raw_close, i)
        if end < 0:
            return len(line)
        self.mode = None
        return end + len(self.raw_close)

    def string(self, line, i):
        """A string literal that starts at `i` (a raw string may go on to the next lines). Returns the position after it."""
        if RAW_PREFIX.search(line[:i]):
            opened = line.find("(", i + 1)
            if opened > 0:
                self.raw_close = ")" + line[i + 1 : opened] + '"'
                end = line.find(self.raw_close, opened + 1)
                if end >= 0:
                    return end + len(self.raw_close)
                self.mode = "raw"
                return len(line)
        return Reader.quoted(line, i, '"')

    def character(self, line, i):
        """A character literal at `i`; an apostrophe after a letter or a digit is a digit separator (1'000) and is one character."""
        if i > 0 and (line[i - 1].isalnum() or line[i - 1] == "_"):
            return i + 1
        return Reader.quoted(line, i, "'")

    @staticmethod
    def quoted(line, i, quote):
        """The position after a quoted text that starts at `i`; the end of the line when it is not closed there."""
        j = i + 1
        while j < len(line):
            if line[j] == "\\":
                j += 2
            elif line[j] == quote:
                return j + 1
            else:
                j += 1
        return len(line)
