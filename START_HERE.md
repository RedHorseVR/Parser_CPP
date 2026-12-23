# START HERE — Parser_Cpp

> **Project:** Parser_Cpp. **Version:** read `.zygote\VERSION.txt` (first line). This file is the running build log; started from the folder Parser_Cpp on 2026-12-07.

## State
- PARSER_CPP_0.0.1: the Zygote tree (`.zygote`) was added to the folder on 2026-12-07. Nothing that was already there was changed.
- PARSER_CPP_0.0.10 (2026-12-21): Stem Parser Harness 0.1.3 taken in (case A: a parser that already has the harness). `app_tree/env` is built on the first run even when nothing is missing, so VFlow's link always finds a Python there; `--version` prints three lines (project name, version, Zygote IDE version) and exits 0; `.zygote/VERSION.txt` has two lines (version, then project name); `app_tree/user/README.md` restored; DOCTRINE Part 4 exception 6 flagged as changed with the 2026-12-21 note. Core Z_2.20.25.78. Release notes: `RELEASE_NOTES_PARSER_CPP_0.0.10.md`.
- PARSER_CPP_0.0.9 (2026-12-12): `language.json` is now `app_tree/language/CPP/language.json` (the stem cell 0.0.20 layout; `FOLDER` in `app/Language.py` names the folder). `app_tree/user/` added. Release notes: `RELEASE_NOTES_PARSER_CPP_0.0.9.md`.
- PARSER_CPP_0.0.8 (2026-12-11): taken from the stem cell as Luis's handoff said: (1) the project's own environment is `app_tree/env`, built by one button (or one typed YES with no screen) from `app_tree/requirements.txt` (BESIDE env: Zygote never carries what is inside it), with a Copy button; (2) `language.json` (now in `app_tree/language/CPP/`) names the language, key, extensions and entry; (3) a file with an extension not in the list opens a Continue/Cancel window (no screen: a warning, parsed anyway); (4) `--combine all`, `--no-combine <kinds>`. Release notes: `RELEASE_NOTES_PARSER_CPP_0.0.8.md`.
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
