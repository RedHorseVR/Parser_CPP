# PARSER_CPP_0.0.9 (2026-12-12)

Core Z_2.20.7 (CORE_GYPN). From the stem cell 0.0.20 and the handoff HANDOFF_ENV_IN_APP_TREE.md.

- `language.json` moved from the project root to `app_tree/language/CPP/language.json`; `app/Language.py` is the stem's, with `FOLDER = "CPP"`. `app_tree/dependencies.json` and the deploy include list in `.zygote/config/project.json` name the new path; the deploy `requirements` line is `app_tree/requirements.txt`. Nothing reads a root `language.json`.
- `app_tree/user/README.md` added (stem).
- A comment alone on a line was already a blank set row with the comment on the right, and a run of them combines: now covered by a test.
- Tests: 3 new (the folder, the paths, the comment rows).

## Not done
- The Plug.py split of HANDOFF_STEM_PARSER_HARNESS.md (waiting for Luis's answer).
