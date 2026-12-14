"""Needs - what the project says it cannot run without, and which of those are not installed.
The list is read from app_tree/dependencies.json (the file Zygote's Deploy reads): every entry of type runtime and kind required that names the modules it provides (`imports`). Nothing is listed in this code, so a new need is one new entry there and no change here.
An entry whose path reads `pip package <name>` can be installed with pip; the command is made here, and never run here (Install.py runs it, once per package, only after a typed YES)."""

import collections
import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DECLARATION = os.path.join(ROOT, "app_tree", "dependencies.json")
PIP_PREFIX = "pip package "
Need = collections.namedtuple(
    "Need", "name package modules why python", defaults=("",)
)  #   package is '' when the entry does not say a pip package; python is '' or the oldest Python the package runs on, like '3.11'


class Declaration:
    def __init__(self, path=DECLARATION):
        self.path = path

    def entries(self):
        """The dependencies as written; stops loudly when the file is not there."""
        if not os.path.isfile(self.path):
            raise FileNotFoundError("the dependencies file is missing: %s" % self.path)
        with open(self.path, "r", encoding="utf-8") as handle:
            return json.load(handle)["dependencies"]

    def required(self):
        """The Needs of every required runtime entry that names its imports."""
        found = []
        for entry in self.entries():
            if entry.get("type") != "runtime" or entry.get("kind") != "required":
                continue
            if not entry.get("imports"):
                continue
            where = entry.get("path", "")
            package = where[len(PIP_PREFIX) :].strip() if where.startswith(PIP_PREFIX) else ""
            found.append(Need(entry["name"], package, tuple(entry["imports"]), entry.get("why", ""), entry.get("python", "")))
        return found

    def missing(self):
        """The required Needs with at least one module that cannot be found."""
        importlib.invalidate_caches()
        return [need for need in self.required() if not Declaration.present(need)]

    @staticmethod
    def present(need):
        return all(importlib.util.find_spec(module) is not None for module in need.modules)


def too_old(need, running=None):
    """A plain sentence when the running Python is older than the Need asks (its `python` field, like '3.11'); None when it is fine or the entry asks nothing."""
    if not need.python:
        return None
    running = running or sys.version_info[:2]
    wanted = tuple(int(part) for part in need.python.split("."))
    if tuple(running) >= wanted:
        return None
    return "%s needs Python %s or newer; this is Python %d.%d (%s). Run the parser with a newer Python." % (
        need.name, need.python, running[0], running[1], sys.executable)


def install_command(need):
    """The one command that installs a Need (a list, no shell); None when the entry names no pip package."""
    if not need.package:
        return None
    return [sys.executable, "-m", "pip", "install", need.package]


def command_text(command):
    """The command as the person would type it."""
    return " ".join('"%s"' % part if " " in part else part for part in command)
