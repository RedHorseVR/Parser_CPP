# PARSER_CPP_0.0.6 (2026-12-07)

## Window of the flow file
- The footer line of every flow file now carries the window: `; left top width height 1 110 378 72 C++.key 0`. Before, every file carried `1210 83 799 852`, so parsed files opened in the same place.
- With a screen: width and height are half of the main screen. The window starts 20 pixels from the top left corner and is moved right by 0 to 15 steps of 10 pixels and, on its own, down by 0 to 15 steps. The window is kept inside the screen.
- With no screen (no display, no tkinter): the standard size 799 x 852 and the same random move.
- Nothing is kept between runs (no counter file). The parser cannot see windows that are already open.
- The parse prints a `window` line: the four numbers and whether the screen was found.
- Written exception 5 in DOCTRINE Part 4: Tk is asked the screen size through a hidden root.
- VFlow: keeping a saved window on a screen that exists is VFlow's job (see the handoff).

## Flags
- `--nocombine` is a second spelling of `--no-combine` (Luis). Both together count as the same flag given twice.

## Pins
- Closed: Zygote Run needs language, runner and entry point (it works once they are set).
- OPEN_PINS.md: 8 lines.

## Tests
- 17 new tests (WindowTests, NoCombineSpellingTests); a test that tkinter is named only in InstallPanel.py and WindowPlace.py.
