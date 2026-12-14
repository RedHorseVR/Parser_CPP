"""Language - the one place a parser names its language. Read from app_tree/language/CPP/language.json (one folder per language); nothing about the language is typed anywhere else in the harness files.
name       the project name, shown in window titles and messages (Parser_SCAD)
key        the VFlow language key written in the flow file footer (SCAD.key)
extensions the source file extensions this parser accepts, a list (.scad); a file with another extension is still parsed, with a warning
entry      the program file from the project folder that VFlow and the environment start (app/parse_SCAD.py)
A missing file or a missing field stops loudly: there is no default language."""

import json
import os

import Needs

FOLDER = "CPP"  #   this parser's one language folder under app_tree/language
PATH = os.path.join(Needs.ROOT, "app_tree", "language", FOLDER, "language.json")
FIELDS = ("name", "key", "extensions", "entry")


def read(path=PATH):
    """The language settings as a dictionary; stops loudly when the file or a field is missing."""
    if not os.path.isfile(path):
        raise FileNotFoundError("language.json is missing: %s (it names this parser's language, see HANDOFF.md)" % path)
    with open(path, "r", encoding="utf-8") as handle:
        found = json.load(handle)
    missing = [field for field in FIELDS if not found.get(field)]
    if missing:
        raise ValueError("language.json has no value for: %s" % ", ".join(missing))
    extensions = found["extensions"]
    if not isinstance(extensions, list) or not all(isinstance(item, str) and item.startswith(".") for item in extensions):
        raise ValueError('language.json: "extensions" must be a list of extensions that start with a dot, for example [".scad"]')
    return found


def mismatch(file_path, path=PATH):
    """"" when the extension of the file is one this parser accepts (letters in any case); otherwise a plain sentence for a warning. The file is parsed either way: this only tells."""
    accepted = [item.lower() for item in get("extensions", path)]
    found = os.path.splitext(file_path)[1].lower()
    if found in accepted:
        return ""
    return "incompatible extension %s (this parser takes %s); parsed anyway" % (found or "(none)", " ".join(accepted))


def get(field, path=PATH):
    """One setting by name."""
    return read(path)[field]
