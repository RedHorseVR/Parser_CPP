# PARSER_CPP_0.0.3

Fix. Cause: parse_CPP.py imported CppToFlow and CppTree (which import libclang) at the top, before the needs check ran, so a computer without libclang got a traceback instead of the install question. Rule: a module that needs an installed package is imported after the needs check (as RoundTrip and Black were in Parser_Python).
Fix: both are imported inside `rows_of`. Regression test added. Checked by hiding clang: the run now ends `FAILED (needs): Not installed: libclang, clang-format`, and asks the install question when a console can answer.
