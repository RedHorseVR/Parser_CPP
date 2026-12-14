"""ExtensionPanel - the window that asks what to do with a file whose extension this parser does not list, for a run that has a screen. Language-free: the parser name and the accepted extensions come from language.json (Language.py).
Why: a printed warning goes by unseen when VFlow runs the parser. The window pauses the parse before anything is read further or written, and says it plainly: this file may be incompatible with <parser>; Continue or Cancel.
outcome: 'continue' (the button) or 'cancel' (the button, or the window closed with the red X). Nothing is parsed or written after a cancel.
With no screen (or no tkinter) Screen.ask returns None and the caller keeps the printed warning and parses anyway."""

import os

import Language

CONTINUE = "continue"
CANCEL = "cancel"


def message(file_path, name, accepted):
    """The sentence block the window shows (pure text, so it is tested without a window)."""
    found = os.path.splitext(file_path)[1] or "(no extension)"
    return "The file %s has the extension %s.\nIt may be incompatible with %s.\n\n%s accepts: %s\n\nContinue parses it anyway. Cancel parses nothing and writes nothing." % (
        os.path.basename(file_path), found, name, name, " ".join(accepted))


class Panel:
    def __init__(self, file_path, name, accepted):
        self.text = message(file_path, name, accepted)
        self.title = "%s - extension may be incompatible" % name
        self.outcome = CANCEL  #   closing the window is a cancel
        self.window = None

    def build(self, tk_module):
        """Make the window. Raises tk_module.TclError when there is no display."""
        self.window = tk_module.Tk()
        self.window.title(self.title)
        self.window.protocol("WM_DELETE_WINDOW", self.cancel)
        tk_module.Label(self.window, text=self.text, anchor="w", justify="left").pack(fill="x", padx=14, pady=(14, 8))
        row = tk_module.Frame(self.window)
        row.pack(pady=(0, 12))
        tk_module.Button(row, text="Continue", width=12, command=self.go_on).pack(side="left", padx=6)
        tk_module.Button(row, text="Cancel", width=12, command=self.cancel).pack(side="left", padx=6)
        self.window.attributes("-topmost", True)

    def go_on(self):
        self.outcome = CONTINUE
        self.window.destroy()

    def cancel(self):
        self.outcome = CANCEL
        self.window.destroy()


class Screen:
    """What parse_SCAD.run calls: ask() gives 'continue' or 'cancel', or None when no window can open."""

    @staticmethod
    def ask(file_path):
        try:
            import tkinter
        except ImportError:
            return None
        panel = Panel(file_path, Language.get("name"), Language.get("extensions"))
        try:
            panel.build(tkinter)
        except tkinter.TclError:
            return None
        panel.window.mainloop()
        return panel.outcome
