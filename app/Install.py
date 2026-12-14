"""Install - what happens when the parser needs something that is not installed.
Needs.py reads app_tree/dependencies.json and says what is missing. Here, for each missing need, the console asks YES/NO and shows the exact pip command. ONE pip process runs per confirmed package, started only by the typed YES, into the Python that is running the parser (sys.executable). No loop, no retry, nothing left running. NO stops the run and says the command so you can run it yourself.
The same code runs from the command line, inside Zygote and in a deployed parser."""

import importlib
import subprocess

import Language
import Needs


def install_one(need, asker):
    """Ask, then install one need. True when it is installed afterwards."""
    command = Needs.install_command(need)
    if command is None:
        print("%s is needed and is not installed, and its entry names no pip package, so it cannot be installed here." % need.name)
        return False
    text = Needs.command_text(command)
    if need.why:
        print(need.why)
    if not asker.ask("%s is needed and is not installed. Install it now? This runs: %s  Yes or no?" % (need.name, text)):
        print("Not installed. To install it yourself run: %s" % text)
        return False
    print("> %s" % text)
    done = subprocess.run(command)
    if done.returncode != 0:
        print("FAILED: pip could not install %s (exit code %d)" % (need.package, done.returncode))
        return False
    importlib.invalidate_caches()
    return True


def summary(declaration):
    """The one plain sentence for a run that stopped for what is missing: what is not installed, and what the parser needs."""
    try:
        missing = [need.name for need in declaration.missing()]
        needed = [need.name for need in declaration.required()]
    except FileNotFoundError as problem:
        return "%s" % problem
    return "Not installed: %s. Needs: %s." % (", ".join(missing) or "nothing now", ", ".join(needed))


def ensure(declaration, asker, screen=None):
    """Make sure every required need is installed. True when the parser can go on; the reason is printed when it cannot.
    screen (InstallPanel.Screen) is given when the console cannot answer: a window asks instead. It returns None when no window can open, and then the console question below stays."""
    try:
        missing = declaration.missing()
    except FileNotFoundError as problem:
        print("%s: %s" % (Language.get("name"), problem))
        return False
    for need in missing:
        if Needs.too_old(need) is not None:
            print("STOPPED: %s" % Needs.too_old(need))
            return False
    if missing and screen is not None:
        outcome = screen.install(declaration)
        if outcome is not None:
            return outcome
    for need in missing:
        if not install_one(need, asker):
            return False
    still = declaration.missing()
    if still:
        print("STOPPED: %s is still not found after the install." % still[0].name)
        return False
    return True
