# parked/chatbot_window/ — NOT IN USE (kept for later)
The Chatbot as a window of its own beside Zygote, which stuck to Zygote like a magnet (Z 2.19.51 - 2.19.54). Since Z 2.19.55 the Chatbot lives only in the Chatbot tab of the bottom area (`ui_ux\chatbot_panel.py`), and Zygote does not use this folder.

| File | What |
|---|---|
| `window_snap.py` | `WindowSnap`: docking two windows (move / resize as one, the outline ghost, the release by mouse events only: no timer), Separate, mirrored minimize / restore, raised as one. Qt only; it knows nothing about Zygote. |
| `chatbot_window.py` | `ChatbotWindow`: the window around the `ChatbotPanel` (title, place and size of the last time, docked the first time, Separate, move of the panel into a tab and back). |
| `tests\` | The cases (`test_window_snap.py`, `test_chatbot_window.py`) and the runner `run_tests.py`. |
| `RUN_TESTS.bat` | Runs only these cases. Zygote's own suite does not run them. |

**To wire it back in:** `main_window.py` has to make a `ChatbotWindow` in `open_chatbot` instead of a `ChatbotPanel` tab, and offer `dock_chatbot()` (put `window.enter_tab(page)` into a new Chatbot tab) and `remove_chatbot_tab()`. It also has to call `snap_to_main()` in its move / resize events and `main_activated()` / `main_state_changed()` in its change event. The two files must be on the import path (`window_snap` is imported by its plain name).

**Pins that went with the window and are moot in the tab** (so none stays logged as pending): window title, place and size memory, snap distance and ghost, stacking / raising as one, minimize mirroring, Separate, Dock / Undock, the shape of an undocked window.
