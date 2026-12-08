# PARSER_CPP_0.0.7 (2026-12-07)

## Wording (easy pin)
- The `clang` info line printed `18 lines it could not read` on a parse that ends PERFECT, which reads like a failure when nothing failed. It now says `18 lines clang cannot type without the headers (not an error: the round trip below checks the result)`. The first message of clang is still printed after it.

## Nothing else changed
- No code other than that line. The core is Z_2.19.126.59 (from Luis's push).
- OPEN_PINS.md: 8 lines, as before.
- Tests: 1 new (the wording); 161 in all.
