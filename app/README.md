# app
The source of Parser_Cpp. Entry file: `parse_CPP.py` (`python app\parse_CPP.py <file.cpp>`; also .c, .h, .ino).

The harness (same names and jobs as in Parser_Python, language-free): Combine, Console, FlowFile, Install, InstallPanel, Needs, OpenFile, Progress, Stamp.
The language layer (C and C++): 
- `CppFormat.py` - clang-format, ONE process for each text, the style is `cpp.clang-format`.
- `CppScan.py` - the character pass: comments, strings, and the `#` lines (the pairing of #if / #else / #endif).
- `CppTree.py` - libclang in this process: the tree of the text (the `#` lines blanked). Names that no header gave are declared for clang in memory only.
- `CppToFlow.py` - the one walk: tree + scan -> rows.
- `FlowToCpp.py` - rows -> C++ again (the check, and what VFlow's Export must match).
- `RoundTrip.py` - clang-format on both sides, then the comparison.
Needs (read from `app_tree\dependencies.json`): the pip packages `libclang` and `clang-format`.
