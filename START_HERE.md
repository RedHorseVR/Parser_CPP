# START HERE — Parser_Cpp

> **Project:** Parser_Cpp. **Version:** read `.zygote\VERSION.txt` (first line). This file is the running build log; started from the folder Parser_Cpp on 2026-12-07.

## State
- PARSER_CPP_0.0.1: the Zygote tree (`.zygote`) was added to the folder on 2026-12-07. Nothing that was already there was changed.
- PARSER_CPP_0.0.7 (2026-12-07): wording only, the `clang` info line no longer reads like a failure on a good parse. Release notes: `RELEASE_NOTES_PARSER_CPP_0.0.7.md`.
- PARSER_CPP_0.0.6 (2026-12-07): the window of a flow file is half the main screen with a random shift in 10 pixel steps (standard size with no screen); `--nocombine` is a second spelling of `--no-combine`; the run settings pin is closed. Release notes: `RELEASE_NOTES_PARSER_CPP_0.0.6.md`.
- PARSER_CPP_0.0.5 (2026-12-07): install window whenever a display exists; unusable arguments are printed as received. Open: why Zygote Run gives exit code 2 (the console run of `test_files\ascii.c` is PERFECT).
- PARSER_CPP_0.0.4 (2026-12-07): fix, the clang-format program is found from the package folder (the first Windows run: `module clang_format has no attribute get_executable`). Release notes: `RELEASE_NOTES_PARSER_CPP_0.0.4.md`.
- PARSER_CPP_0.0.3 (2026-12-07): fix, libclang is imported after the needs check (the first Windows run died with ModuleNotFoundError: clang). Release notes: `RELEASE_NOTES_PARSER_CPP_0.0.3.md`.
- PARSER_CPP_0.0.2 (2026-12-07): parse_CPP.py works end to end (libclang + clang-format, own # pass, round trip). 7 sample files in `test_files` are a PERFECT round trip. Release notes: `app_tree/notes/RELEASE_NOTES_PARSER_CPP_0.0.2.md`.

## Next pins (from `app_tree/notes/OPEN_PINS.md`)
1. detect and recover for C++ (as in Parser_Python).
2. Read the branches of an #if one at a time.
3. VFlow handoff: C++ rows, exporter rules (`SYNC_exporter_with_VFlow.md`), C++.key, `//` stamp.

## Layout
`app` code (parse_CPP.py is the entry), `app_tree` components (dependencies.json, tests, notes, bat), `test_files` prototype originals, `extras` prototype leftovers, `Libs` the program's own shared modules.
