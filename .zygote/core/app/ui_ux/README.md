# app/ui_ux/
Everything the user sees and touches, in Python with Qt (PySide6). `main_window.py` is the window: toolbar of real buttons, the version/date stack top-right, folder tree left, icon view right, log line; the whole window takes dropped ZIPs and folders. `dialogs.py` holds the open-project dialog (a drop box plus a folder picker) and the confirmation dialog. `theme.py` holds every color, `zoom.py` the per-panel Ctrl+wheel zoom, `models.py` the file model that draws protected folders blue. The icon view sits under a title bar naming the folder shown. The icon lives in `assets\icons\zygote.ico` (windows and shortcuts). `cli.py` draws and handles the two console buttons, `help_window.py` shows a help page inside the window. `panels.py` is the titled panel (a title bar over a view; the Sort and View lists sit in the bar over the folder view). One style block, one rule per selector. `code_window.py` (Z 2.13.0): the read-only code window, tabs with line numbers, red-circle breakpoints, an arrow on the line where the debugger stopped. `debug_control.py`: the one class behind the debug toolbar buttons, the Debug menu and the code window; it types to the debugger in the Console and reads where it stopped from its output.

`resolver_dialog.py` (Z 2.19.116): the stand-in conflict resolver of the push request: one row per conflicting file, Main wins / Branch wins, Confirm waits for every row. Its words are in `data\chatbot_texts.json`.
- language_editor.py: the language editor (Z 2.19.126.24), a window that shows a `.lang` file as a tree; opened by the Language... button of Project settings. Not modal.

`first_run.py` (Z 2.19.126.98): the first minutes of a project made in the new-project panel: `FirstRunGuide` shows the welcome picture (`WelcomeDialog`), then `GuideBubble` (a callout that stays until its step is done) over the chatbot drop list, then over the lit button (sign in, then press Introduction). The chat panel tells it when its state changed (`ChatbotPanel.guide_note`); no timer.
- Z 2.20.1: ToolsDialog has two sub-group boxes (cli_box, json_box), pad_rows keeps 4 empty token rows and 3 empty association rows, state()/baseline/reject() ask Keep/Discard/Cancel; the program combo's first line is empty (= Windows' own choice).
Z 2.20.3: ui_ux/drop_list.py (EditableDropList, TypesLineEdit) shared; ScrollPane.grow; FullNameDelegate.sizeHint; core.restart_needed_for.
Z 2.20.4: main_window.workbench_drag/workbench_drop/drop_refusal/header_zip/preview_zip; dialogs.ZipPreviewDialog; folder_views.inside().

- Z 2.20.5: `finder.py` (Find walk), `find_dialog.py`, `ViewToggle` in folder_views, new-project panel edits in dialogs.py, revert/Find menu items in main_window.

- Z 2.20.6: `StartDialog` in dialogs.py; start flow in main_window (ask_start, start_with_existing); sideways cell width in zoom.py.

Z 2.20.7: `main.start_panel_wanted` (launch of Zygote's own folder shows the start panel), `MainWindow.ask_start(from_menu)`, `open_recent`, `leave_start`, `show_layout_read_only`; `LayoutDialog(read_only)` with sections and a line where the section changes; `LazyModel.grown` draws small operating-system icons up to 64 px.

- Z 2.20.8: StartDialog is the open launcher (signal picked, picks counter); MainWindow.run_launcher/launcher_pick/make_from_panel; new_panel_first and icon_drops set by main.py from --new-project and the positional drops; SkippedNamesDialog after a pull with plan["odd"].

Z 2.20.9: the workbench right-click: `folder_menu` has ONE `New` item with a sub-menu; `file_menu` files have Open (= `core.open_path`, the same as the double-click in `open_item`) and Open as text (`view_contents`, the workbench's own text viewer); Open in OS and View contents are gone from files. `StampDelegate` has a yellow RECOMMENDED word. `ChatbotPanel.unpushed_words` lists the files in the pull guard.

Z 2.20.10: `ui_ux/missing_module.py` MissingModuleDialog ("Install it?", Not now; a failure stays in the dialog in words); `MainWindow.guarded` answers a missing module of Zygote's own environment with it (`offer_missing_module`), and every start checks (`check_own_modules`, main.py). `LocationLine.show_crumbs` / `ElidedLabel` active words (root bold in the title colour, names in the warning yellow, a press = `folder_clicked` = `browse`); the caption is "Workbench location" (data/ui_texts.json). `ui_ux/show_url.py` ShowUrlPanel (non-modal; Back, Forward, Copy, Go, Open in outside browser) from `ChatbotView.add_show_url`, right under Reload.

Z_2.20.11: NewProjectDialog review_stem, review_legacy, complete_name.

Z_2.20.12: NewProjectDialog.ask_open / open_instead; MainWindow.open_dropped_project.

Z_2.20.13: StartDialog new look; ask_use_drops removed.

Z_2.20.14: StartDialog stems list and STEM pick; make_from_panel(prefill).

Z_2.20.15: no UI change.

Z_2.20.16: StartDialog connects itemActivated only; main.open_then_show ends the process when a project cannot open.

Z_2.20.17: chatbot_setup add question has the share tick and the picker hover texts; locate_project.py asks for a project that is not where its shortcut says.

Z_2.20.18: header_place.py places the core mark on the menu bar level and the location as one row under the title block; the date is no longer shown; location_line.py is one row.

Z_2.20.19: locate_project.py is the Locating project files panel (Cylon eye, Browse stop); the header has no Update to button.
Z_2.20.20: LocationLine has two lines; Configuration has Clear chatbot cache on exit (main_window clear_cache_*).
Z_2.20.21: LocationLine.head can be lifted into the header (lift_head/drop_head); LauncherDropIcon; RepoLineEdit; github.com button in Git settings.
- Z 2.20.22: MainWindow File > Find, find_menu; HeaderPlace.tell/report/note.
- Z 2.20.23: McpPanel header, rows, split button.
- Z 2.20.25: IconsPanel/IconList, RevisedTextDialog, Project description group, brief description box in NewProjectDialog; MainWindow.icons_panel/revise_description/keep_new_choices.
- Z 2.20.25.1: HeaderPlace.head_slot, Theme fill kept in both themes, LayoutList second tick, ProjectSettingsDialog.open_tall and the blue README note.
- Z 2.20.25.2: RevisedTextDialog top buttons, ProjectSettingsDialog.show_answer_waiting, MainWindow.use_revised_description, ChatbotPanel.watch_revised; gone: SystemCopiesDialog, LayoutList second tick.
- Z 2.20.25.5: MainWindow.restart/clear_cache_at_close, ChatbotPanel.zip_permitted (no question when signed out).
- Z 2.20.25.6: LogPicker.box_edited (boxes never frozen).
- Z 2.20.25.8: the new-project dialog ticks Create README by default.
- Z 2.20.25.10: MessageStrip.set_rest (branch name); Git > Switch branch.
- Z 2.20.25.11: File > Clean workbench files; the old setup question.
- Z 2.20.25.13: HeaderPlace.DropOutline, place_caption, match_heights; head row under the toolbar; zignore_action in the folder menu.
- Z 2.20.25.14: LazyModel.forget_icon; place_location room; MainWindow.change_zignore re-runs the push check.
- Z 2.20.25.15: ChatbotPanel.bold_width; chat_buttons.page_read requests the login share on sign-in; Setup opens the folder.
- Z 2.20.25.16: pull_menu serves the main chat (Cancel); menu_paths.
- Z 2.20.25.17: chatbot_list entries (STAR_MARK, NEW_CHAT_ROLE); ChatbotSetup.choose_new.
- Z_2.20.25.18: ~$ Word lock files out of ZIPs and push check; refused login rename is a Log line
- Z_2.20.25.19: guarded project opening; workbench folder and raised bar kept; focus steps timed
- Z_2.20.25.20: startup guard name restored (19 broke the start); opening guard is guarded_step
- Z_2.20.25.21: focus lag fix (bridge look on one thread, Push light reads once per pass)
- Z_2.20.25.22: push bubble file names carry the parent folder and a hyphen
- Z_2.20.25.23: dialogs.show_login_not_copied; MainWindow Git offer after a pull; chat tells the pull received
- Z_2.20.25.24: NewProjectDialog lists the dropped folder's root folders with sizes and ticks
- Z_2.20.25.25: NewProjectDialog: Refresh scan, Open root, list right-click, refuse window, loose file ticks
- Z_2.20.25.26: BusySplash (busy_create.py); GuideBubble watches the chain of parents; auto install tick in ask_auto_send; green loose file rows
- Z_2.20.25.27: busy_create.run_busy/BusyWorker; AutoSendDialog (dialogs.py); chatbot_panel push_working guard, encoded(), send_incoming(); main_window offer_unplaced
- Z_2.20.25.28: MainWindow.drag_in_progress, offer_clear_entry; finder script version pattern
- Z_2.20.25.29: LitHint(blue), ChatbotPanel.focus_moved, close_send_splash, MainWindow.install_git_zip; login-copy window removed
- Z_2.20.25.30: card finder lastMatch
- Z_2.20.25.31: MainWindow.show_error limit
- Z_2.20.25.32: main_window says the kept ZIP copy after a pull
- Z_2.20.25.33: ChatbotPanel.finder_changed has no own gate (the version number alone decides Pull)
- Z_2.20.25.34: finder_changed Log line names the stamp
- Z_2.20.25.35: no UI change (the pull check refuses a ZIP of another project name)
- Z_2.20.25.36: card script regex fix; command reader; CardFinder.commands; tell_commands Log lines

- Z_2.20.25.37: ChatbotPanel.zip_name is an instance method (prefix from the project VERSION.txt)
- Z_2.20.25.38: start Log line about a missing kept copyZ_2.20.25.39: one page script (cards_script); handoff_script() removed; CardFinder.offered/unoffered; keep_pulled_zip returns 4 values.
Z_2.20.25.40: View.start makes copies (terminal); run_in_console never asks; tell_copy; BusySplash uses the Cylon eye.
Z_2.20.25.41: core.find_runner skips Store entries; entry_command_why; run_project logs the words.
