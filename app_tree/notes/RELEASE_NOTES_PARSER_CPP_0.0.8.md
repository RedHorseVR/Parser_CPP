# PARSER_CPP_0.0.8 (2026-12-11)

Core Z_2.19.126.97 (CORE_RLLX). Taken from the stem cell and HANDOFF_ENV_IN_APP_TREE.md.

## Environment in the app tree
- `app_tree/env` is the project's own Python environment; `app_tree/requirements.txt` (libclang==18.1.1, clang-format==23.1.5) sits beside it. A missing requirements file stops the run before anything is built. Build window has a Copy button. DOCTRINE Part 4, exception 6.
- `app_tree/dependencies.json` names `language.json` and the requirements path; `app_tree/env` is never copied. Deploy include/exclude in `.zygote/config/project.json` follow.
- Nothing reads a root `env` or a root `requirements.txt`.

## Language and extensions
- `language.json`: name, key (C++.key), extensions (.c .cpp .h .ino), entry. Harness files `Language.py`, `ExtensionPanel.py`, `EnvPanel.py`, `ProjectEnv.py` are the stem cell's.
- A file with another extension: Continue or Cancel window; Cancel ends with `CANCELLED: the extension was not accepted, nothing was parsed` and no flow file; no screen prints a warning and parses.

## Combine
- `--combine [kinds | all]`, `--no-combine [kinds]` (also `--nocombine`): a no-combine kind is never boxed and wins; a bare `--no-combine` is off; unknown kinds are refused.

## Tests
56 new in `test_environment.py` (nothing downloaded or installed, no window). 217 in all, 9 skipped (no display).

## Not done
- A comment alone on a line as a blank set row (stem item 5): not checked against the C++ walk.
- The one-statement-per-line step: clang-format already does it for C++.
