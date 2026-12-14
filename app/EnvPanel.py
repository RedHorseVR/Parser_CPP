"""EnvPanel - the window that asks to build the project's own environment, for a run that has a screen (the console question stays for a run with none).
Why: nobody should have to go to the keyboard to type YES. One button, Build environment.
What the button does (authority: Luis, 2026-12-08, written in DOCTRINE.md Part 4, exception 7): only after it is pressed, ONE process at a time, each waited for: `<python> -m venv env`, then `<env python> -m pip install -r app_tree/requirements.txt`. Every line is shown in the window. A failure stays in the window with the command that failed. The Copy button puts the whole text of the box on the clipboard. Closing the window (the red X) stops the running process and ends.
outcome: 'built' (both steps worked), 'declined' (the window was closed before the button), 'failed' (a step did not work)."""

import InstallPanel
import Language
import Needs


class Panel:
    def __init__(self, base, commands):
        self.base = base
        self.commands = commands
        self.outcome = "declined"
        self.window = None
        self.tk = None
        self.pip = None
        self.running = False
        self.closed = False

    def build(self, tk_module):
        """Make the window. Raises tk_module.TclError when there is no display."""
        self.tk = tk_module
        self.window = tk_module.Tk()
        self.window.title("%s - build the project environment" % Language.get("name"))
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        tk_module.Label(self.window, text="This project has no environment of its own, and something it needs is missing.", anchor="w", justify="left").pack(fill="x", padx=10, pady=(10, 2))
        tk_module.Label(self.window, text="Python that makes it: %s" % " ".join(self.base), anchor="w", justify="left").pack(fill="x", padx=10, pady=(0, 4))
        for command in self.commands:
            tk_module.Label(self.window, text="will run: %s" % Needs.command_text(command), anchor="w", justify="left").pack(fill="x", padx=10)
        buttons = tk_module.Frame(self.window)
        buttons.pack(pady=8)
        self.button = tk_module.Button(buttons, text="Build environment", command=self.pressed)
        self.button.pack(side="left", padx=4)
        self.copy_button = tk_module.Button(buttons, text="Copy", command=self.copy)  #   0.0.19 (Luis): the text of the box can be copied
        self.copy_button.pack(side="left", padx=4)
        self.log = tk_module.Text(self.window, height=12, width=100, state="disabled")
        self.log.pack(fill="both", expand=True, padx=10, pady=(0, 10))

    def say(self, line):
        """One line into the window and the console."""
        print(line)
        if self.window is None or self.closed:
            return
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")
        self.window.update()

    def pressed(self):
        """The button: the steps one after the other, then the window ends."""
        if self.running:
            return
        self.running = True
        self.button.configure(state="disabled")
        for command in self.commands:
            self.say("> %s" % Needs.command_text(command))
            self.pip = InstallPanel.Pip(command, self.say)
            code = self.pip.run()
            if self.closed:
                break
            if code != 0:
                self.outcome = "failed"
                self.say("FAILED (environment): this step did not work: %s" % Needs.command_text(command))
                self.pip = None
                self.running = False
                self.say("Close this window to stop.")
                return
        self.pip = None
        if not self.closed:
            self.outcome = "built"
        self.window.destroy()

    def copy(self):
        """The Copy button: everything in the box goes to the clipboard."""
        self.window.clipboard_clear()
        self.window.clipboard_append(self.log.get("1.0", "end"))

    def close(self):
        """The red X: a running process is stopped first."""
        self.closed = True
        if self.pip is not None:
            self.pip.stop()
        if not self.running:
            self.window.destroy()


class Screen:
    """What ProjectEnv.route calls: the window, or None when no window can open."""

    @staticmethod
    def ask_and_build(base, commands):
        try:
            import tkinter
        except ImportError:
            return None
        panel = Panel(base, commands)
        try:
            panel.build(tkinter)
        except tkinter.TclError:
            return None
        panel.window.mainloop()
        return panel.outcome
