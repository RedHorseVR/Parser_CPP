# Win11

This folder is the BASELINE of Zygote for Windows 11: Zygote's own files, blue, put back by every core update. A project cannot change them.

- `Project_Launch.bat`: starts Zygote on the project (run by `Launch_Project.py`). Z 2.20.25.50 (Luis): it takes NO inputs. It finds the project from its own folder (`%~dp0..\..\..`), Zygote from `ZYGOTE_LOCATION` and `ZYGOTE_PYTHONW`, echoes each value between dash lines (so a failure shows what was empty) and starts Zygote.
- `Repair_Paths.py`: removes what Windows left in a project (a dead Python environment, the Store alias, a stray quote) and writes `.zygote/logs/setup.log`. Run by `Launch_Project.py` before Zygote opens the project, and by the hard update and the wiring panel.

- `setup.bat`, `project_setup.py`, `SETUP_NOTES.txt`: the stock file association setup (Z 2.20.25.89). `Launch_Project.py` runs `setup.bat` first on every Setup press; `project_setup.py` reads the File extensions of Project settings (empty: that part is left out).

A project that needs more for Windows (a right-click menu, file icons) adds its OWN file here, beside these. A core update never touches a file whose name is not in this list.
The only two places a project may name this computer are the variables ZYGOTE_LOCATION and ZYGOTE_PYTHON (and ZYGOTE_PYTHONW for a program with no console window).
