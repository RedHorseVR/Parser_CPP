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
- Z 2.20.25.10: core.git_branch, core.ensure_launcher_ignored, git_tools.branches/switch_branch.
- Z 2.20.25.11: old_setup.py (the old setup folder mover).
- Z 2.20.25.12: deploy.WINDOW_START (start_window.bat for programs with a window).
- Z 2.20.25.13: core.header_title; core.ZIGNORE_NAME / is_zignored / set_zignore (package_files skips such folders).
- Z 2.20.25.15: core.is_sign_in_title, carry_in_logins, share_login (replace), layout_picture library roots, readme_new_text order.
- Z 2.20.25.16: no change.
- Z 2.20.25.17: core.is_office_lock.
- Z_2.20.25.18: ~$ Word lock files out of ZIPs and push check; refused login rename is a Log line
- Z_2.20.25.19: guarded project opening; workbench folder and raised bar kept; focus steps timed
- Z_2.20.25.20: startup guard name restored (19 broke the start); opening guard is guarded_step
- Z_2.20.25.21: focus lag fix (bridge look on one thread, Push light reads once per pass)
- Z_2.20.25.22: push bubble file names carry the parent folder and a hyphen
- Z_2.20.25.23: core.hold_git_folder / held_git / restore_held_git / delete_held_git (dropped .git kept zipped in temp)
- Z_2.20.25.24: core.root_folder_sizes / keep_out_folders (ticked big folders: whole in the project, .zignore, .gitignore)
- Z_2.20.25.25: core.root_loose_files / folder_peek / in_use_words; INCOMING_SOURCE.zip in temp carried by package_files; ChatbotPanel.version_held
- Z_2.20.25.26: core.incoming_carried / INCOMING_SENT_KEY; never_zipped exempts INCOMING_SOURCE.zip
- Z_2.20.25.27: core.incoming_carried removed (temp never zipped); incoming_pending, mark_incoming_sent, unplaced_candidates, move_unplaced; version_prefix = first letter
- Z_2.20.25.28: made_zip_path = VERSION; placeholder_entry_blocks_run_bat, clear_placeholder_entry; app_tree/user zignore at create
- Z_2.20.25.29: mute.MuteHold/HOLD, core.waiting_git_zip, core.restore_git_zip
- Z_2.20.25.30: no change
- Z_2.20.25.31: allow-list keeps login_copy_failed*
- Z_2.20.25.32: core.keep_pulled_zip, ZIP_KEEP 3
- Z_2.20.25.33: no change
- Z_2.20.25.34: no change
- Z_2.20.25.35: core.version_lines, project_name_line, version_text, zygote_commands, commands_words; check_drop name line; renaming.rename_version two lines
- Z_2.20.25.36: no change

- Z_2.20.25.37: release_merge.bare cuts the name by shape
- Z_2.20.25.38: core.kept_zip_name, kept_copy_noteZ_2.20.25.39: one page script (cards_script); handoff_script() removed; CardFinder.offered/unoffered; keep_pulled_zip returns 4 values.
Z_2.20.25.40: View.start makes copies (terminal); run_in_console never asks; tell_copy; BusySplash uses the Cylon eye.
Z_2.20.25.41: core.find_runner skips Store entries; entry_command_why; run_project logs the words.
