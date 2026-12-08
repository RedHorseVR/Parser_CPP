"""RoundTrip - the check. After the parser has written the flow code file, this reads that file back, writes the C or C++ its rows stand for, and compares it with the source the parser started from.
Both sides are run through clang-format first (CppFormat.py, one process for each text), so the spacing, the braces and the line breaks are the same on both, and only a real difference is left.
Not compared: blank lines (a flow code file does not carry them), the white space at the start and the end of a line (the export puts the indentation back from the structure) and how many spaces stand in front of a // comment that follows code.
An empty difference is a perfect round trip. The export is kept in memory; it is written to a file only when it differs (see parse_CPP.py)."""

import collections
import difflib
import re

import CppFormat
import FlowFile
import FlowToCpp

SPACES_BEFORE_COMMENT = re.compile(r"(?<=\S)\s*//")  #   clang-format leaves the lines around a syntax error as they are, so the space (or none) in front of a // comment can differ there
Check = collections.namedtuple(
    "Check", "exported difference problem"
)  #   the export (clang-format's version of it when it could read it), the unified diff lines, and what went wrong ('' when nothing)


def squeeze(text):
    """The lines of a text for the comparison: no blank lines, no white space at either end."""
    return [SPACES_BEFORE_COMMENT.sub(" //", line.strip()) for line in text.split("\n") if line.strip()]


def difference(original, exported):
    """The unified diff between the two texts (blank lines and indentation left out); empty when they are the same."""
    return list(
        difflib.unified_diff(
            squeeze(original),
            squeeze(exported),
            "source (clang-format)",
            "from the flow file (clang-format)",
            lineterm="",
            n=2,
        )
    )


def check(formatted, flow_path):
    """Read the flow file again, export it, run clang-format on the export, and compare it with `formatted` (the source as clang-format wrote it)."""
    exported = FlowToCpp.export(FlowFile.read_rows(flow_path, notes=True))
    try:
        exported = CppFormat.format_text(exported)
    except CppFormat.FormatError as problem:
        return Check(exported, difference(formatted, exported), "clang-format cannot read the export: %s" % problem)
    return Check(exported, difference(formatted, exported), "")
