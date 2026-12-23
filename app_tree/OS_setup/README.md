# The project's own setup (one folder per system)
`app_tree/OS_setup/` holds Zygote's own `setup.py` and one folder per system: `Win11`, `MacOS`, `Linux`. Deploy's setup script (`setup.bat`, `setup.sh`, `setup.command`) looks in the folder of the
system it runs on and, when `project_setup.py` is there, offers its steps in the setup panel. Nothing there: setup says so in one line and goes on (a folder with only a note, like Linux and MacOS
today, offers nothing).

The project writes `project_setup.py` by hand (never generated). Three functions, called in setup's own process (no child process):
- `steps(home)` returns a list of `{'key', 'label', 'ticked', 'found'}` (optional `'note'`: one plain line shown beside the tick).
- `make(key, home)` does one step and returns one sentence.
- `remove(key, home)` undoes it and returns one sentence.
`home` is the program folder of the package (`program/`). Nothing else is passed (no second argument, no registry object): a file that needs the registry opens its own. The file may import anything its own system has (Windows-only Python libraries, files placed beside it). Nothing is done before the person presses Continue. A file that cannot be loaded
stops setup with the reason.

Zygote's own baseline needs no file of the project: with `file_extension`, `open_with` (program names, for example start.bat) and the file icon (Project settings) in `deploy.json`, Windows setup offers
"Show the program's icon on its files" and "Rebuild the icon cache" (on by default: the screen goes black for a second and open folder windows close; the child processes are a flagged exception).
The project says what its file type is in `app_tree/dependencies.json`: `"file_type": {"extension": ".vfc", "open_with": ["start.bat"]}`.
List `app_tree/OS_setup` in `dependencies.json` (folder, required) so Deploy carries it. A required entry that is missing stops Deploy and names the entry; `program/deploy_log.txt` lists what was copied.
`app_tree/tools/deploy/EXAMPLE_project_setup_win11.py` is a worked example (a right-click menu entry for the file type).

## The root layer and project_setup.json (Z 2.19.126.38)
`app_tree/OS_setup/project_setup.py` (beside this README, optional) is the ROOT layer: the same three functions, offered for every system, run before the folder of the system. Its steps are not repeated in the system folders. Anything that
works the same on every system lands here; anything that belongs to one system lands in that system's folder.
`project_setup.json` (optional, in the root and in each system folder, hand-written) holds `"script"` (the plain file name of the script in the same folder, default `project_setup.py`) and `"suggest"`: a list of
`{"name": ..., "url": ..., "how": ...}` (`how` optional). The tools are only SUGGESTED: the closing text of setup lists them, root first; nothing is downloaded or installed. A name that is not known, or an item without a name and a link, stops setup and names the file.
`SETUP_NOTES.txt` works in both places (the root's first). Python orchestrates; a native piece (a `.bat`, a `.sh`, a `.command`) is started only by a script of the project, and a new subprocess is proposed before it is built.

## Launching a project (Z 2.20.12)
Every project carries `Launch_Project.py` at its root (blue: never thrown away; Zygote adds it where it is missing and never replaces one that is there) and a tiny launcher for each system in this folder:
`Win11/Project_Launch.bat`, `MacOS/Project_Launch.command`, `Linux/Project_Launch.sh`. The launchers are dumb: they run Zygote on the project and stop on an error. Z 2.20.25.50: the Windows one takes no inputs (it works out the project from its own folder and Zygote from the variables, and echoes them); the Linux and macOS ones still take the Zygote command and the project (not changed yet, untested).
Python (3.8 or newer; the standard library is all it uses) must be installed. Run `python Launch_Project.py` (Windows) or `python3 Launch_Project.py` (Linux, macOS); on Linux or macOS a double-click may open an editor instead
of running the file (UNTESTED). The file finds the `zygote` command (put on the PATH by Zygote's Setup) or the one named with `--zygote <path>`, starts the launcher for this system (the one process of a launch) and opens
THIS folder only. When Zygote is not found a message says so and where to get it.

Z_2.20.25.51: Revert_Last_Good.py (stand-alone, stdlib only, started only by the Revert button of the error window; takes the newest ZIP of another version from the zip folder, replaces app, setup and app_tree except env/user/temp, starts Zygote again; log .zygote/logs/revert.log).
