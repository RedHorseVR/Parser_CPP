"""InstallPanel - a window of its own that lists what the parser needs and installs what is missing, for a run that has no console to answer.
Why: VFlow runs the parser with its own Python, often pythonw, which has no console and no input, so a console question can never be answered. This window is the question.
What it shows: the Python that is running the parser (sys.executable), and every required runtime need from app_tree/dependencies.json, each with a checkbox. A missing one is marked MISSING and ticked; a found one says where it was found and is not ticked. One button: Install.
What the button does (Luis's written authority of 2026-12-05, a flagged doctrine exception, see RELEASE_NOTES_PARSER_CPP_0.0.2.md and DOCTRINE.md Part 4): only after the person presses Install, ONE pip process at a time (`<sys.executable> -m pip install <package>`), only for the packages that are ticked and named in the dependencies file, into the Python that is running the parser, each started, waited for and finished before the next. Every pip line is shown in the window. When they end the check runs again; nothing is retried, nothing stays running. A failure stays in the window with pip's last lines.
Closing the window (the red X) while pip runs stops that pip and ends. The check at the start only reads (find_spec); it starts nothing.
Run returns True when nothing is missing afterwards, False when the window was closed or the install did not finish, and None when no window can be opened here (no display, no tkinter): the caller then keeps the console question."""

import importlib
import importlib.util
import subprocess
import sys

import Language
import Needs

SHOWN_LAST = 4  #   pip's last lines repeated under a failure


class Pip:
    """One pip process: started, read line by line, waited for."""

    def __init__(self, command, on_line):
        self.command = command
        self.on_line = on_line
        self.child = None
        self.stopped = False

    def run(self):
        """Run to the end and return the exit code (None when stopped from outside)."""
        self.child = subprocess.Popen(
            self.command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace"
        )
        for line in self.child.stdout:
            self.on_line(line.rstrip())
            if self.stopped:
                break
        self.child.stdout.close()
        code = self.child.wait()
        return None if self.stopped else code

    def stop(self):
        """The person closed the window: end this pip and wait for it, so nothing is left running."""
        self.stopped = True
        if self.child is not None and self.child.poll() is None:
            self.child.terminate()


class Panel:
    def __init__(self, declaration, command_for=Needs.install_command):
        self.declaration = declaration
        self.command_for = command_for
        self.rows = []  #   (need, tick variable, was missing)
        self.result = False
        self.pip = None
        self.installing = False
        self.closed = False
        self.window = None
        self.tk = None

    # ---- what is shown ----
    @staticmethod
    def where_found(need):
        """The place the need was found (the first module's file), or '' when it was not."""
        for module in need.modules:
            try:
                spec = importlib.util.find_spec(module)
            except (ImportError, ValueError):
                spec = None
            if spec is None:
                return ""
            return spec.origin or ""
        return ""

    def row_text(self, need, missing):
        if missing:
            return "%s   MISSING   (%s)" % (need.name, need.package or "no pip package named")
        found = Panel.where_found(need)
        return "%s   found   (%s)" % (need.name, found or "this Python")

    def build(self, tk_module):
        """Make the window. Raises tk_module.TclError when there is no display."""
        self.tk = tk_module
        self.window = tk_module.Tk()
        self.window.title("%s - what the parser needs" % Language.get("name"))
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        tk_module.Label(self.window, text="%s needs something that is not installed in the Python that is running it." % Language.get("name"), anchor="w", justify="left").pack(fill="x", padx=10, pady=(10, 2))
        tk_module.Label(self.window, text="This Python: %s" % sys.executable, anchor="w", justify="left").pack(fill="x", padx=10, pady=(0, 8))
        missing_names = set(need.name for need in self.declaration.missing())
        for need in self.declaration.required():
            missing = need.name in missing_names
            tick = tk_module.BooleanVar(value=missing)
            box = tk_module.Checkbutton(self.window, text=self.row_text(need, missing), variable=tick, anchor="w", justify="left", state="normal" if missing else "disabled")
            box.pack(fill="x", padx=10)
            self.rows.append((need, tick, missing))
        self.install_button = tk_module.Button(self.window, text="Install", command=self.install_pressed)
        self.install_button.pack(pady=8)
        self.log = tk_module.Text(self.window, height=12, width=100, state="disabled")
        self.log.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    def say(self, line):
        """One line into the window (and the console, when there is one)."""
        print(line)
        if self.window is None or self.closing():
            return
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")
        self.window.update()

    def closing(self):
        return self.closed

    # ---- what the person does ----
    def install_pressed(self):
        """The Install button: one pip per ticked missing package, one after the other, then the check again."""
        if self.installing:
            return
        self.installing = True
        self.install_button.configure(state="disabled")
        failed = ""
        for need, tick, was_missing in self.rows:
            if not (was_missing and tick.get()):
                continue
            command = self.command_for(need)
            if command is None:
                failed = "%s is ticked but its entry names no pip package, so it cannot be installed here." % need.name
                self.say(failed)
                break
            self.say("> %s" % Needs.command_text(command))
            if self.closed:
                break
            self.pip = Pip(command, self.say)
            code = self.pip.run()
            if self.closed:
                break
            if code != 0:
                failed = "pip could not install %s (exit code %d)." % (need.package, code)
                self.say("FAILED: " + failed)
                break
        self.pip = None
        if self.closed:
            self.window.destroy()  #   the person closed the window during the install: stop here, nothing left running
            return
        importlib.invalidate_caches()
        still = [need.name for need in self.declaration.missing()]
        if not still:
            self.result = True
            self.window.destroy()
            return
        self.say("Still missing: %s. Close this window to stop." % ", ".join(still))
        self.installing = False

    def close(self):
        """The red X: ends the window; a running pip is stopped first."""
        self.closed = True
        if self.pip is not None:
            self.pip.stop()
        if not self.installing:
            self.window.destroy()  #   during an install the loop sees `closed` and ends the window itself

    def finish_after_close(self):
        if self.window is not None:
            try:
                self.window.destroy()
            except self.tk.TclError:
                pass


class Screen:
    """What Install.ensure calls when the console cannot answer."""

    @staticmethod
    def install(declaration):
        try:
            import tkinter
        except ImportError:
            return None
        panel = Panel(declaration)
        try:
            panel.build(tkinter)
        except tkinter.TclError:
            return None
        panel.window.mainloop()
        panel.finish_after_close()
        return panel.result
