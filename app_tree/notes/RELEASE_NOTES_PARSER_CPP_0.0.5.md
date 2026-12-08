# PARSER_CPP_0.0.5

Two small changes (Luis, voice, 2026-12-07).
1. The install window (Tk) is offered whenever a display exists, also when started from a console, so VFlow and the command line behave alike. InstallPanel.Screen already returned "no window" when there is no display (or no tkinter): then the console question is asked, as before.
2. When arguments cannot be used, the parser prints them exactly as received (`arguments received: [...]`) and the working folder, to find what Zygote's Run passes (exit code 2 in Zygote, while the console run of `test_files\ascii.c` is PARSED, PERFECT).
Tests: 143.
