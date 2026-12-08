# PARSER_CPP_0.0.2

One area: `parse_CPP.py` end to end on a C or C++ file, with the round trip check. Language layer replaced; the Parser_Python harness (0.9.1) is kept.

## What changed
1. **New language layer** in `app`: CppFormat (clang-format, one process per text), CppScan (comments, strings, `#` lines), CppTree (libclang in this process), CppToFlow (the one walk), FlowToCpp (rows to C++), RoundTrip (clang-format on both sides).
2. **Rows.** Function, method, class, struct, namespace, extern "C" = input ... end. if / else if / else, try / catch, switch = branch, path, bend. for, while, range for, do-while = loop ... lend. `#include`, `#define`, using, delay = event. Serial, cout, write = output. A statement over several lines, an enum, a multi-line comment = a box (`;@beginvar` ... `;@endvar`). A comment on its own line = a set row with no text.
3. **`#` lines** (own pass, merged with the tree): `#if / #ifdef / #ifndef` = branch with an empty first path, `#else / #elif` = path, `#endif` = bend. A group that crosses a block of code (or has no partner) is written as generic rows.
4. **Needs list cleaned**: only `libclang` and `clang-format` (Black and the Zygote scan entries are gone).
5. **Flow file key** `C++.key` in the footer.
6. `test_files` (the prototype originals + `features.cpp`) and `extras` (prototype files kept for reference).
7. **Not in this build**: detect, recover (see OPEN_PINS.md).

## Known limits (loud, not silent)
- Types that no header gave (HWND) are declared for clang in memory (DOCTRINE Part 4, exception 3); names inside std:: are not.
- All branches of an #if are read together: alternative block headers in one #if fail the check.
- VFC99.cpp has an unbalanced parenthesis in its source: the parse reports 300+ lines it could not place (written as generic rows); the round trip still passes.

## Doctrine
Exceptions written in DOCTRINE.md Part 4 (clang-format process, names for libclang, own `#` scan).

## Tests
RUN_TESTS.bat. Panel tests (9) are skipped without a display. All 7 sample files are a PERFECT round trip.
