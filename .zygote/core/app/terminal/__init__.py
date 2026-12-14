"""The terminal module: ONE contract (`view.TerminalView`) and one adapter per terminal package. The window only knows the contract,
so a different terminal component is swapped in by adding a module here and one line below (see README.md).

Nothing in this module starts anything by itself: a program starts only when the window's Run (or Commit) button calls `start`."""
import importlib
import os

from functional.core import MissingModule, ZygoteError

ADAPTERS = {'termqt': 'terminal.termqt_view'}              # name -> module that holds the adapter class `View`
DEFAULT_ADAPTER = 'termqt'


def make_terminal(name=DEFAULT_ADAPTER, parent=None):
    """A terminal view from the named adapter. Raises (loudly) when the adapter or its package is missing: there is no fallback."""
    if name not in ADAPTERS:
        raise ZygoteError(f'Unknown terminal adapter "{name}". Known: {", ".join(sorted(ADAPTERS))}.')
    os.environ.setdefault('QT_API', 'pyside6')              # qtpy (used by termqt) must pick the Qt that Zygote runs on
    try:
        module = importlib.import_module(ADAPTERS[name])
        return module.View(parent)                          # Z 2.20.10: the package is imported inside the adapter's View too: a missing package is the same answer from both places
    except ImportError as error:
        raise MissingModule(getattr(error, 'name', None) or name, f'The terminal package for "{name}" is not installed in the Zygote environment ({error}). '
                            f'Run app_tree\\bat\\RUN.bat once: it installs what .zygote\\config\\requirements.txt lists.') from error
