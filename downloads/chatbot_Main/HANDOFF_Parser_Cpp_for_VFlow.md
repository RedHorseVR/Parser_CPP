FROM Primary (Parser_Cpp) FOR VFlow

# Handoff: what Luis found while testing parsers from VFlow (Dec 7 2026)

Source: Luis's voice test, written down by the Parser_Cpp chat. Parser_Cpp itself was NOT run from VFlow in this test. The run that was tested is the Python parser. Items marked "not verified" were not looked at in code.

## A. Insert parser list and folder names
1. The deployment adds `_runtime` to the end of a deployment folder name (for example `Parser_CPP_runtime`).
2. Folder lookup: VFlow looks for the folder `Parser_CPP`. If it is not found, VFlow looks for `Parser_CPP_runtime` and runs that one. No need to delete the folder in the operating system.
3. The list under "Insert parser": drop a trailing `_runtime` from each name shown. `Parser_CPP_runtime` is shown as `Parser_CPP`.
4. The drag rearrangement (pull an item to the top of that list) was not seen working.
5. Luis said the insert parser "failed to work with the name of the folder and with any parameters". This sentence is unclear. Not verified which of points 2 and 6 it covers.

## B. Command line flag, `--no-combine`
6. Luis typed `--no-combine` in the flag field of the language file, saved, and pressed Parse. Result: return code 2 and a message that mentions the launcher `Parser_Python.bat` ("needs parsing ... Parser_Python.bat").
7. With the flag removed and the file saved again, the parse runs. So the flag did not reach the parser in a usable form.
8. Exit code 2 from the parsers means: the arguments could not be used. Both parsers expect the file name FIRST, then the flags (`file.ext --no-combine`). Not verified how VFlow builds the command: flag before the file, flag and file name as one text, or the flag in a different position.
9. Wanted: the exact command line VFlow ran, shown in the output box, so the place of the flag can be seen. Luis expects `--no-combine` to turn off the default combining and to see the effect immediately in the parse output.

## C. Output box
10. On the failed run the output text box stayed empty. VFlow does not fill it with the parser's standard output.
11. Both parsers print these lines on standard output: `PROGRESS n%`, then `PARSED: ...` or `FAILED (step): ...`. Exit codes: 0 parsed, 1 failed, 2 arguments not usable. Standard output and the exit code should both be shown, also on a failure.

## D. Python parser
12. A Python file was parsed from VFlow with the Python parser chosen and Parse pressed. It worked.

## E. Parser_Cpp specific (from the pushed test files)
13. `test_files/Winproc.cpp.vfc` was re-saved by VFlow: header `LANGUAGE : PYTHON`, footer `export _Winproc.py`, no `C++.key`. Parser_Cpp writes the footer key `C++.key`. This is the open VFlow handoff pin (key stamp after the parse, language picker for C, C++ and Arduino text).
14. Parser_Cpp (PARSER_CPP_0.0.5): entry `app/parse_CPP.py`, inputs .c .cpp .h .ino, same command line as Parser_Python (`--open`, `--version`, `--combine`, `--no-combine`), writes `<file>.vfc` next to the source, overwrites without a question and keeps a Stamp backup. The first run installs libclang and clang-format into the Python that runs it (a window opens when a display exists).
15. Still to test by Luis: Parser_Cpp from VFlow with a `.c` file and a `.cpp` file.

## F. Parser_Cpp dropped on VFlow: launcher not found (Dec 7 2026, 17:09)
16. Luis dropped a small `.c` file on VFlow. The "Parse a file" box said: "There was an error parsing your dropped file. The key C++.key names the parser Parser_Cpp_runtime, and that file is not there." It looked for:
    - `C:\Users\luisr\Desktop\VFlow\Libs\Parser_Cpp_runtime.bat`
    - `C:\Users\luisr\Desktop\VFlow\Libs\Parsers\Parser_Cpp_runtime.bat`
    - `C:\Users\luisr\Desktop\VFlow\Libs\Parsers\Parser_CPP_RUNTIME\program\PARSER_CPP_RUNTIME.bat`
17. The parser never started. This is the launcher search, not Parser_Cpp. The first two paths are the old fallback forms (a loose `.bat` straight in `Libs` or in `Libs\Parsers`). The third is the real rule: `Libs\Parsers\<folder>\program\<FOLDER IN CAPITALS>.bat`.
18. The key holds the name with `_runtime`. Wanted lookup: first the name as written without `_runtime` (`Parser_Cpp`, giving `Libs\Parsers\Parser_Cpp\program\PARSER_CPP.bat`), and if not found the name with `_runtime`. Same rule as point 2, now with this dialog as the evidence.
19. Not verified: which folders exist under `Libs\Parsers`, and what is in the `program` folder of the Parser_Cpp one. Two causes are possible: the folder exists and only the `_runtime` name is tried (point 18), or the Parser_Cpp deployment is not in `Libs\Parsers` at all. Luis checks the folder.
20. The third path also writes the folder name in capitals (`Parser_CPP_RUNTIME`). Windows ignores the case. On Linux and Mac `Parser_CPP_RUNTIME` is a different folder from `Parser_Cpp`.
21. The same dialog should also carry the exit code and the parser's output lines when the launcher is found but the parse fails (see C).

## G. What works on the Parser_Cpp side
22. Both flags exist, as in Parser_Python: `--combine [types]` and `--no-combine`. The combine is on by default (set and process rows). The file name comes first.
23. From Zygote, Luis drops a file from `test_files` on Run test and gets a finished flow file at once. So the parser itself runs. In the console `ascii.c` is PARSED and the round trip is PERFECT.
24. A `.cpp` file (the large one) "seemed to fail" from VFlow; the small `.c` file was then tried and stopped at the launcher error above. So the `.cpp` failure may be the same launcher error. Not verified.

## H. Window numbers in the footer (Parser_Cpp 0.0.6)
25. Confirmed by Luis: VFlow saves the window position and size in the footer line `; left top width height 1 110 378 72 <key> 0`, and the legacy tool follows it. So these four numbers are the window.
26. Parser_Cpp 0.0.6 writes its own numbers there instead of the fixed `1210 83 799 852`: with a screen, half the width and half the height of the main screen, starting 20 pixels from the top left corner and moved right and down, each on its own, by a random 0 to 15 steps of 10 pixels (so many parsed files do not pile up). With no screen: 799 x 852 and the same move.
27. For VFlow: a window saved on a bigger or second screen must always be moved to where it is visible when the file is opened on a smaller or single screen (Luis: "it always moves to where it's visible"). Not verified what VFlow does today.
28. `--nocombine` is accepted as a second spelling of `--no-combine` in Parser_Cpp 0.0.6. Parser_Python has only the hyphen spelling. Luis asked for both there too; not done in this project.
