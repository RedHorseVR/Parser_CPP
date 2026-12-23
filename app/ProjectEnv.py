"""ProjectEnv - the project's own Python environment: the folder `app_tree/env`, built from `app_tree/requirements.txt` (0.0.17: moved off the surface of the project; 0.0.19: the requirements file sits ABOVE the folder env, because Zygote treats app_tree/env as sacred and never carries its contents in a pull or a ZIP).
Nothing else on the computer is touched: the machine's Python only makes the folder, and everything is installed inside it. Once `app_tree/env` exists every run starts again with its Python (ONE process, which waits for the run and hands back its exit code). When `app_tree/env` does not exist, one button press or one typed YES builds it on the first run (two processes, once: venv, then pip), whether or not a need is missing (0.1.3: VFlow's link needs the folder to EXIST before it starts anything, and a project whose needs are all met would otherwise never get one). An empty requirements file builds an environment with nothing in it. NO, or no Python new enough on the computer, and the older path (Install.py) goes on as before.
Nothing is fetched from the internet here except the packages in requirements.txt; the Python itself is never downloaded."""

import os
import shutil
import subprocess
import sys

import Language
import Needs

ENV_DIR = os.path.join(Needs.ROOT, "app_tree", "env")  #   inside the app tree, away from the surface
REQUIREMENTS = os.path.join(Needs.ROOT, "app_tree", "requirements.txt")  #   beside the folder env, never inside it: a pull never carries what is inside app_tree/env
SCRIPT = os.path.join(Needs.ROOT, *Language.get("entry").split("/"))  #   the program the environment starts again, from language.json
NEWEST_MINOR = 20  #   the highest 3.N looked for by name


def wanted(declaration):
    """The oldest Python the needs ask for, as (3, 11); (0, 0) when none asks."""
    found = [tuple(int(part) for part in need.python.split(".")) for need in declaration.required() if need.python]
    return max(found) if found else (0, 0)


def python_path(env_dir=None):
    """Where the environment's Python is, or will be (built or not)."""
    env_dir = env_dir or ENV_DIR  #   read at the call, so a test can point the module at a temporary app tree
    inside = ("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")
    return os.path.join(env_dir, *inside)


def interpreter(env_dir=None):
    """The Python of the environment, or None when the folder is not built."""
    path = python_path(env_dir)
    return path if os.path.isfile(path) else None


def inside(env_dir=None):
    """True when this run already uses the environment's Python."""
    env_dir = env_dir or ENV_DIR
    return os.path.realpath(sys.prefix) == os.path.realpath(env_dir)


def base_command(oldest, running=None):
    """The command of a Python on this computer that is new enough to make the environment, as a list; None when there is none.
    The running Python when it is new enough, else python3.N by name (the version is in the name: nothing is started to ask), else the Windows launcher `py -3.N`."""
    running = running or sys.version_info[:2]
    if tuple(running) >= oldest:
        return [sys.executable]
    for minor in range(NEWEST_MINOR, oldest[1] - 1, -1):
        found = shutil.which("python3.%d" % minor)
        if found:
            return [found]
    if shutil.which("py"):
        return ["py", "-%d.%d" % oldest]
    return None


def child(arguments):
    """Run this program again with the environment's Python, wait, and give back its exit code."""
    return subprocess.run([interpreter(), SCRIPT] + list(arguments)).returncode


def commands(base):
    """The two steps that build the environment, in order."""
    return [base + ["-m", "venv", ENV_DIR], [python_path(), "-m", "pip", "install", "-r", REQUIREMENTS]]


def build(steps):
    """Run the steps in the console, one after the other. True when all worked; says what failed."""
    for command in steps:
        print("> %s" % Needs.command_text(command))
        if subprocess.run(command).returncode != 0:
            print("FAILED (environment): this step did not work: %s" % Needs.command_text(command))
            return False
    return True


def route(arguments, declaration, asker, screen=None):
    """Called first thing. An exit code when the run was handed to the environment (or could not be built); None when this run goes on as it is.
    screen (EnvPanel.Screen) asks with a button when there is a display; it gives None when no window can open, and then the console question is asked."""
    if inside():
        return None
    if interpreter() is not None:
        return child(arguments)
    oldest = wanted(declaration)
    base = base_command(oldest)
    if base is None:
        return None
    if not os.path.isfile(REQUIREMENTS):
        print("FAILED (environment): the requirements file is missing, so nothing was built: %s" % REQUIREMENTS)
        return 1
    steps = commands(base)
    outcome = screen.ask_and_build(base, steps) if screen is not None else None
    if outcome is None:
        if not asker.ask("This project has no environment of its own. Build one now in the folder app_tree/env (%s -m venv, then pip install -r app_tree/requirements.txt)? Yes or no?" % " ".join(base)):
            return None
        outcome = "built" if build(steps) else "failed"
    if outcome == "declined":
        return None
    if outcome == "failed":
        return 1
    return child(arguments)
