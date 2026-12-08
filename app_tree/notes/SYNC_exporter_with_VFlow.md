# SYNC: the C and C++ exporter and VFlow's Export

FlowToCpp.py is the check's copy of the rules VFlow's Export must follow for a flow file of key C++.key. Not a handoff; the handoff is a pin (OPEN_PINS.md).
- input / loop / branch write their line, what is inside stands one level in (4 spaces).
- path: an empty path writes nothing; any other path is the line that closes one part and opens the next (`} else {`, `} catch (E e) {`, `case 1:`, `#else`), level with its branch; the cases of a switch stand one level in.
- end / lend / bend write their line level with what they close (`}`, `};`, `} while (x);`, `#endif`).
- A `#` line is written at the start of its line. A branch opened by a `#` row is closed only by a `#` row; a block of code and a `#if` never close each other.
- A generic row is written exactly (its comment after two spaces and `//`); inside `;@beginvar` it is code, a tab at its start is one level; inside `;@begininline` the first word of its comment is the kind it had.
- A row with text and a comment: `text  //comment`; a row with no text and a comment: `//comment`; no text, no comment: an empty line.
- Not compared by the check: blank lines, indentation, the spaces before `//`.
