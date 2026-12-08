# Open pins

One line per open item, each starting with "- " at the left edge (Zygote counts those lines). Test findings and design decisions go here; the chatbot reads this file first.
- Parser_Cpp: detect (does the text look like C or C++) and recover (rows from a text clang cannot read) as in Parser_Python; today a text that is not C++ is read line by line and ends in a failed check or flat rows.
- Parser_Cpp: read the branches of an #if one at a time (all branches are read together now): two alternative block headers in one #if (`#if A void f(int a) { #else void f(long a) { #endif`) cannot pair and the check fails loudly.
- Parser_Cpp: a type that lives in a header (std::vector, std::string) is not known; a line that uses it can lose its structure (counted as `flat`). Idea: declare the std names the way the other names are declared.
- VFlow: handoff for the C++ rows (a branch/path/bend made from #if/#else/#endif, a path with `case 1:`, boxes of several lines), the exporter rules (SYNC_exporter_with_VFlow.md), the C++.key, and the stamp line as `//` in a C or C++ file. Also for VFlow (0.0.6): the footer window numbers (left, top, width, height) are now half the main screen with a random shift, VFlow must always move a saved window to where it is visible (a file saved on two screens, opened on one).
- Windows: test libclang (pip package libclang) on Luis's Windows Python and the Zygote dependency panel for libclang and clang-format.
- VFlow reads the PROGRESS, PARSED and FAILED lines of parse_CPP.py the same way as for parse_Python.py (not tested here).
- Parser_Cpp: an own environment. An `env` folder in the app tree where the project builds its own libclang and clang-format, so the install no longer changes the host Python. Waits for the Zygote core to deliver the project environment folder and the setups.
- Zygote pins (Luis, for Zygote build 54): command line argument field gets a recent list and a Browse button that opens `test_files`; a way to find and suggest the entry point for a new project; the language folders must arrive in every new project so a runner can be picked.
