"""The "Under construction" convention (Luis, Nov 26 2026): whatever is not completely built yet shows a short toast with a hard hat when it is pressed, and then it RUNS anyway.
Nothing is greyed out and nothing is blocked. The ONE list of marked things is MARKED: taking a name out of it is the whole change when that part is finished.
Names: 'debug' = Debug mode and everything that steps, stops or sets breakpoints."""

MARKED = ('debug',)
TEXT = 'Under construction'


def is_marked(key):
    return key in MARKED
