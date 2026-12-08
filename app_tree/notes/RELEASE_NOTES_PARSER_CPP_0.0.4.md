# PARSER_CPP_0.0.4

Fix. Cause: CppFormat called `clang_format.get_executable`, which the clang-format 14 package already on the Windows Python does not have (it has a private `_get_executable`), so the format step failed.
Fix: the program is found from where the package sits (`data/bin/clang-format` plus the system's program suffix), the same in every release; a missing program is a loud FormatError that says where it looked. When clang-format stops on the style, the message says the style needs clang-format 15 or newer (InsertBraces) and gives the pip upgrade command.
Regression tests added (a package with only `_get_executable`; a package with no program).
