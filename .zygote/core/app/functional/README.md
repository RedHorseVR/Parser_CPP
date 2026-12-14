# app/functional/
What Zygote does, apart from how it looks. `core.py` (standard library; fully tested): a project's version and when it changed, its name and record (`user\zygote.json`), folder rename, checking and unpacking a dropped build ZIP with a snapshot of every drop in the zip folder (`zip\undo\`) and reverting to any of them, making a ZIP into `zip\<VERSION>.zip`, handing a file to Windows, stamping the project shortcut (pywin32). It draws nothing. The window asks it; it answers or raises `ZygoteError` with a plain message. `debugger.py` (Z 2.13.0, plain Python, no Qt): language bundles (`.zygote\\language\\<name>\\bundle.json`, copied from the shelf `.zygote\\assets\\language` only on request), breakpoints that mirror the project tree with a fingerprint per file, and `PositionReader` (where the debugger stopped, read from its own output).

`languages.py` (Z 2.19.126.23, plain Python, no Qt): the languages come from the files in `.zygote/languages` (`<LANGUAGE>.lang`, blocks in square brackets, tab-indented entries, `<SEPARATOR>`); the language drop list is the file names, the runner list is the language's `RUNNERS-<this system>` block then the generic `RUNNERS` block; the project's language is saved with the project. Nothing about a language is typed in the code.
`rebase.py` (Z 2.19.116, plain Python, no Qt): the push request. Judges each file from what Main last sent (the checksum in the send record), what Main has now and what the branch's ZIP holds; builds the merged ZIP in the helper's chat folder (`MERGED.zip`); the loser of a conflict goes to the recycle bin; the state of a push request in progress is saved as data in the helper's record (`rebase`).

`json_layout.py` (Z 2.19.126.98, plain Python, no Qt): where the top-level keys of a JSON text sit (`key_lines`) and the rows a form should have to mirror them (`form_rows`): keys on one line share a row, a wide text key always has its own row. Reads only the text.
- Z 2.20.2: core.new_project_base(folder) (next to the project, never inside), core.PREEXISTING_REL, core.refusal_reason; Commands menu lists zygote, line and project commands through add_tool_actions; chatbot_setup.PICK_LINE.

- Z 2.20.5: core: default_project_name, prune_snapshots (ten), write_file_snapshot, README plan/apply, chat_behind adds "added"; git_tools.revert_file (one git call); finder.py.

- Z 2.20.6: core: recent_projects/remember_project, is_workbench_zygote, always_open_workbench, ensure_app_user, folder pictures zip/.git/.zygote.

Z 2.20.7: `core.is_workbench_zygote` reads `.zygote/core` (only a README = the workbench); `layout_state(read_only)`, `carry_state`, `apply_carry`, `notice_text`; `standard_layout.json` items carry `section`, kinds `fixed` and `carry`.

- Z 2.20.8: core.odd_name/odd_names_on_disk/delete_odd_names (inspect_zip fills plan["odd"], install_zip reports it); recent_entries/forget_recent/dropped_zygote_project; OPEN_SWITCH and NEW_PROJECT_SWITCH (start_zygote always passes --open; start_blank_zygote passes --new-project).

Z 2.20.9: `core.CORE_OWNED` / `core.core_owned(rel)`: `.zygote/core` and `.zygote/commands` (what `update_core` writes) are compared by the core's version and never count as changed, new or deleted project files (`stat_fingerprints`, `chat_behind`). `ZIDE_SUFFIX` and the launcher suffix are `_ZIDE`. `layout_state` stamps an optional item RECOMMENDED when standard_layout.json says "recommended".

Z 2.20.10: `functional/own_env.py` reads `.zygote/config/requirements.txt` against the Python Zygote runs on (dist-info on disk, no process): `rows`, `lacking`, `missing_for(error, rows)`, `install(rows)` = ONE pip process, only from the Install it button; `InstallError.version_problem` when pip has nothing for this Python. `core.MissingModule` (the terminal adapter raises it); `core.location_crumbs` gives the Location line as active words. Words and the import-name table: `data/own_env.json`. The retired health files (health.py, health_panel.py, env_check.py, data/health.json, HEALTH_CHECK.md) are deleted: Luis retired the panel in 2.19.126.39 and the leftovers failed two tests.

Z_2.20.11: core.new_project_place, stem_cell_prefix, dropped_listing; can_create_in accepts downloads.

Z_2.20.12: core.LAUNCH_FILE, give_setup copies Launch_Project.py to the root, starter_text.

Z_2.20.13: own_env.python_minimum / python_status; FROZEN gains .zygote/commands and .zygote/stems.

Z_2.20.14: SHORTCUT_START_IN, SHCNF_FLUSHNOWAIT, stem_entries.

Z_2.20.15: shortcut variables, relative project path (core.shortcut_arguments, SHORTCUT_TARGET).

Z_2.20.16: core.copy_core_app, update_core stages in tempfile app.new.*; MainWindow.refresh_core_on_open does not raise.

Z_2.20.17: core.stored_profile / copy_profile / carry_in_profile / request_share / share_login / share_pending_logins (chatbot logins kept in Zygote); core.locate_places / find_project_folders; pathsetup.set_variables; crashlog.trim_crash_log.

Z_2.20.18: no functional change.

Z_2.20.19: core.ProjectSearch (stoppable walk); find_project_folders runs it whole.
Z_2.20.20: core.link_has_share, chatbot_cache_folders, clear_chatbot_cache; stamp_link deletes the old file first.
Z_2.20.21: core.ui_texts has new_project_review_one.
- Z 2.20.22: Setup.stamp_shortcuts; core.layout_picture knows setup; Find import.
- Z 2.20.23: core.mcp_connector; OS_setup rename.
- Z 2.20.24: layout_folder/temp_rel/prune_zips/readme_new_text/SETUP_ICON.
- Z 2.20.25: core.system_picture, svg_dir/png_dir, icon_library_*, project_description/scan_description/readme_about, revised_from_page, mcp_help_words.
- Z 2.20.25.1: core.carry_credits, revise_words, icon_source/icon_line_folder/icon_names for .png, CREDITS_FILE at the top of assets; deploy.PICTURE_RELS.
- Z 2.20.25.2: core.library_dir/icon_line_state/icon_picker_start/give_default_icon/use_description; gone: system_copies, readme_plan, set_readme_on_commit.
- Z 2.20.25.3: no change here (Setup lives in app_tree/OS_setup/setup.py).
- Z 2.20.25.4: core.give_setup_scripts (root setup/ of every project), update_core gives setup.
- Z 2.20.25.6: core.give_setup/give_setup_scripts refresh the stock launch file and scripts; core.readme_install; log_window.DEFAULT 0 h 15 min.
- Z 2.20.25.7: core.add_install_section (README Install section for existing projects, run by update_core).
- Z 2.20.25.8: core.ensure_readme, core.set_readme_declined (README by default, the person's no is kept).
- Z 2.20.25.9: readme_install wording (setup folder, icons).
