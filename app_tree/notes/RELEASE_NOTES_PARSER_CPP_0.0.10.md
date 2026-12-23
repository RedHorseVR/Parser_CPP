# Release notes — PARSER_CPP_0.0.10

Stem Parser Harness 0.1.3 taken in (case A in `RETROFIT.md`: a parser that already has the harness). The two language-free changes, plus VERSION.txt two lines and `app_tree/user/README.md` restored. Core Z_2.20.25.78.

## What changed

1. **`app_tree/env` is built on the first run even when nothing is missing.** `ProjectEnv.route` no longer skips the build when every need is already in place. Reason: VFlow's link needs the folder to EXIST before it starts anything; a project whose needs are all met would otherwise never get one. One button press or one typed YES, two processes once (venv, then `pip install -r app_tree/requirements.txt`). An empty requirements file builds an environment with nothing in it; `pip install -r` of a comment-only file ends with exit code 0. DOCTRINE Part 4 exception 6 is flagged as changed, with the reason and Luis's authority (2026-12-21).

2. **`--version` prints three lines and exits 0.** The project name (line two of `.zygote/VERSION.txt`), the version (line one of the same), and the Zygote IDE version (line one of `.zygote/core/VERSION.txt`). A line that cannot be read prints `?`. It runs before the arguments are read and before `ProjectEnv.route`, so it works from the machine's Python too. `--version` stands alone: with a file or another switch it prints one line and exits 2.

3. **`.zygote/VERSION.txt` has two lines:** `PARSER_CPP_0.0.10` on one, `Parser_Cpp` on two. Zygote reads line two before applying a ZIP and refuses a ZIP whose project name is not this project's; keep line two exactly in every build.

4. **`app_tree/user/README.md` restored** (the project's own `user` folder, for journals, undo history, buffers and a deployed product's saved configuration; empty until a program writes there).

## Tests

- `test_parser.py`: `test_the_version_file_names_this_build` reads `PARSER_CPP_0.0.10`; new `test_the_version_file_has_two_lines_version_then_project_name`; the old `test_version_prints_the_version_file_first_line_and_parses_nothing` is replaced by `test_version_prints_three_lines_project_name_version_core_version`, `test_version_with_another_argument_is_one_line_and_exit_2` and `test_version_runs_before_project_env_is_looked_at`.
- `test_environment.py`: the old `test_nothing_missing_and_no_environment_goes_on_as_it_is_without_asking` is replaced by `test_nothing_missing_and_no_environment_still_asks_to_build_one` (one question, NO leaves the run as it is).

## Regression tests still run

- Language file under `app_tree/language/CPP/language.json`; dependencies and deploy list the same path (from 0.0.9).
- Comment-only lines parse as blank set rows and combine (from 0.0.9).
- Extension window Continue or Cancel with a screen; warning and parse anyway without (from 0.0.8).
- `--combine all`, `--no-combine <kinds>`, `--nocombine` (from 0.0.6 and 0.0.8).
- Window numbers from WindowPlace; standard size with no display (from 0.0.6).
- Round trip PERFECT on the seven `test_files` samples; progress every five percent (from 0.0.2).

## Files added or changed in this build

- `app/ProjectEnv.py` — stem 0.1.3's copy; the two `if not declaration.missing(): return None` lines are gone; the console question says "This project has no environment of its own" (no "and something it needs is missing").
- `app/parse_CPP.py` — `CORE_VERSION_FILE`, `ABSENT`, `first_line`, new `say_version` (three lines), `version_alone` (one line, exit 2); `main` checks `args == [VERSION]` first, then `VERSION in args`.
- `.zygote/VERSION.txt` — two lines.
- `app_tree/user/README.md` — restored.
- `app_tree/tests/test_parser.py` — new/changed tests above.
- `app_tree/tests/test_environment.py` — replaced route test above.
- `app_tree/notes/DOCTRINE.md` — Part 4 exception 6 flagged as changed with the 2026-12-21 note.
- `app_tree/notes/COMMIT.txt`, `app_tree/notes/RELEASE_NOTES_PARSER_CPP_0.0.10.md`, `START_HERE.md` — the build log, release notes and state.
