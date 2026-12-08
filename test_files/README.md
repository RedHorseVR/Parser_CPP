# test_files
C and C++ files to try the parser on: `python app\parse_CPP.py test_files\ascii.c`
ascii.c, VFC99.cpp, VFCMAIN.cpp, Winproc.cpp, ascii_table.ino, switchCase.ino are the prototype's originals, unchanged. `features.cpp` is a small file with a class, a namespace, loops, a switch, a try and an #ifdef.
Run beside them, the parser leaves `<file>.vfc` here (overwritten each time). VFC99.cpp has an unbalanced parenthesis in its source (line 209): the parse tells how many lines it could not place, the round trip still passes.
