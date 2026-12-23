"""Tests of the project environment (app_tree/env), the language file, the extension window and the combine kinds. Ported from the stem cell (Parser_Cpp 0.0.19). All fast: nothing is downloaded, nothing is installed, no window opens."""

import io
import os
import re
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
APP = os.path.join(ROOT, "app")
sys.path.insert(0, APP)

import Combine  # noqa: E402
import EnvPanel  # noqa: E402
import ExtensionPanel  # noqa: E402
import FlowFile  # noqa: E402
import InstallPanel  # noqa: E402
import Language  # noqa: E402
import Needs  # noqa: E402
import ProjectEnv  # noqa: E402
import CppFormat  # noqa: E402
import FlowToCpp  # noqa: E402
import parse_CPP  # noqa: E402


def rows(text, name="case.cpp"):
    return parse_CPP.rows_of(CppFormat.format_text(text), name)[0]


class FakeDeclaration:
    """missing() answers from a list that the test empties when the install 'worked'."""

    def __init__(self, missing):
        self.left = list(missing)

    def missing(self):
        return list(self.left)


class EnvDeclaration:
    """Stands in for the declaration: what is missing, and the needs that ask for a Python."""

    def __init__(self, missing, python="3.11"):
        self.left = list(missing)
        self.python = python

    def missing(self):
        return list(self.left)

    def required(self):
        return [Needs.Need("libclang", "libclang==18.1.1", ("libclang",), "", self.python)]


class ProjectEnvTests(unittest.TestCase):
    """The project's own environment (folder env, built from requirements.txt)."""

    def test_the_oldest_python_asked_is_read_from_the_needs(self):
        self.assertEqual(ProjectEnv.wanted(EnvDeclaration([], "3.11")), (3, 11))
        self.assertEqual(ProjectEnv.wanted(EnvDeclaration([], "")), (0, 0))

    def test_requirements_pin_the_library_and_its_helper(self):
        with open(ProjectEnv.REQUIREMENTS, "r", encoding="utf-8") as handle:
            lines = handle.read().split()
        self.assertEqual(lines, ["libclang==18.1.1", "clang-format==23.1.5"])

    def test_the_environment_and_its_requirements_live_in_the_app_tree_not_the_root(self):
        """0.0.17: env was at the root, easy to damage; it is in app_tree/env now. 0.0.19 (regression): requirements.txt is BESIDE env, not inside it, because Zygote never carries the contents of app_tree/env in a pull, so a file inside it never arrived."""
        expected = os.path.join(ProjectEnv.Needs.ROOT, "app_tree", "env")
        self.assertEqual(os.path.normpath(ProjectEnv.ENV_DIR), os.path.normpath(expected))
        self.assertEqual(os.path.normpath(ProjectEnv.REQUIREMENTS), os.path.normpath(os.path.join(ProjectEnv.Needs.ROOT, "app_tree", "requirements.txt")))
        self.assertTrue(os.path.isfile(ProjectEnv.REQUIREMENTS))
        self.assertFalse(os.path.normpath(ProjectEnv.REQUIREMENTS).startswith(os.path.normpath(expected) + os.sep))
        self.assertFalse(os.path.exists(os.path.join(expected, "requirements.txt")))

    def test_the_build_steps_make_and_fill_the_environment_in_the_app_tree(self):
        steps = ProjectEnv.commands(["py"])
        self.assertEqual(steps[0][-1], ProjectEnv.ENV_DIR)
        self.assertEqual(steps[1][-1], ProjectEnv.REQUIREMENTS)
        self.assertIn("app_tree", steps[0][-1])

    def test_no_environment_folder_means_no_interpreter_and_not_inside(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(ProjectEnv.interpreter(os.path.join(folder, "env")))
            self.assertFalse(ProjectEnv.inside(os.path.join(folder, "env")))

    def test_the_running_python_makes_the_environment_when_it_is_new_enough(self):
        self.assertEqual(ProjectEnv.base_command((3, 11), (3, 12)), [sys.executable])

    def test_a_python_found_by_name_or_the_windows_launcher_when_the_running_one_is_old(self):
        with mock.patch("ProjectEnv.shutil.which", side_effect=lambda name: "/x/python3.12" if name == "python3.12" else None):
            self.assertEqual(ProjectEnv.base_command((3, 11), (3, 10)), ["/x/python3.12"])
        with mock.patch("ProjectEnv.shutil.which", side_effect=lambda name: "C:/py.exe" if name == "py" else None):
            self.assertEqual(ProjectEnv.base_command((3, 11), (3, 10)), ["py", "-3.11"])
        with mock.patch("ProjectEnv.shutil.which", return_value=None):
            self.assertIsNone(ProjectEnv.base_command((3, 11), (3, 10)))

    def test_nothing_missing_and_no_environment_still_asks_to_build_one(self):
        """0.1.3: VFlow's link needs app_tree/env to exist, so the first run asks even when every need is met."""
        asker = ScriptedAsker([False])
        with mock.patch("ProjectEnv.interpreter", return_value=None), mock.patch("ProjectEnv.inside", return_value=False):
            self.assertIsNone(ProjectEnv.route(["a.cpp"], EnvDeclaration([]), asker))
        self.assertEqual(len(asker.asked), 1)  #   asked once; NO leaves the run as it is

    def test_no_to_the_question_builds_nothing_and_goes_on_as_it_is(self):
        asker = ScriptedAsker([False])
        with mock.patch("ProjectEnv.interpreter", return_value=None), mock.patch("ProjectEnv.inside", return_value=False):
            with mock.patch("ProjectEnv.subprocess.run") as run:
                result, _ = printed(ProjectEnv.route, ["a.cpp"], EnvDeclaration(["x"]), asker)
        self.assertIsNone(result)
        run.assert_not_called()
        self.assertEqual(len(asker.asked), 1)

    def test_yes_builds_with_two_processes_then_runs_the_program_once_inside(self):
        asker = ScriptedAsker([True])
        done = mock.Mock(returncode=0)
        with mock.patch("ProjectEnv.interpreter", side_effect=[None, "/e/python"]), mock.patch("ProjectEnv.inside", return_value=False):
            with mock.patch("ProjectEnv.subprocess.run", return_value=done) as run:
                result, _ = printed(ProjectEnv.route, ["a.cpp"], EnvDeclaration(["x"]), asker)
        self.assertEqual(result, 0)
        self.assertEqual(run.call_count, 3)
        self.assertEqual(run.call_args_list[0][0][0][-3:-1], ["-m", "venv"])
        self.assertEqual(run.call_args_list[1][0][0][1:4], ["-m", "pip", "install"])
        self.assertEqual(run.call_args_list[2][0][0], ["/e/python", ProjectEnv.SCRIPT, "a.cpp"])

    def test_an_existing_environment_gets_the_run_and_its_exit_code_comes_back(self):
        with mock.patch("ProjectEnv.interpreter", return_value="/e/python"), mock.patch("ProjectEnv.inside", return_value=False):
            with mock.patch("ProjectEnv.subprocess.run", return_value=mock.Mock(returncode=7)) as run:
                result = ProjectEnv.route(["a.cpp"], EnvDeclaration([]), ScriptedAsker([]))
        self.assertEqual(result, 7)
        self.assertEqual(run.call_count, 1)

    def test_a_run_already_inside_the_environment_is_never_handed_on_again(self):
        with mock.patch("ProjectEnv.inside", return_value=True), mock.patch("ProjectEnv.subprocess.run") as run:
            self.assertIsNone(ProjectEnv.route(["a.cpp"], EnvDeclaration(["x"]), ScriptedAsker([])))
        run.assert_not_called()

    def test_a_failed_step_stops_the_build_loudly(self):
        asker = ScriptedAsker([True])
        with mock.patch("ProjectEnv.interpreter", return_value=None), mock.patch("ProjectEnv.inside", return_value=False):
            with mock.patch("ProjectEnv.subprocess.run", return_value=mock.Mock(returncode=1)):
                result, out = printed(ProjectEnv.route, ["a.cpp"], EnvDeclaration(["x"]), asker)
        self.assertEqual(result, 1)
        self.assertIn("FAILED (environment)", out)


class FakeScreen:
    """Stands in for EnvPanel.Screen: answers with an outcome (None = no window can open)."""

    def __init__(self, outcome):
        self.outcome = outcome
        self.calls = []

    def ask_and_build(self, base, steps):
        self.calls.append((base, steps))
        return self.outcome


class EnvScreenRouteTests(unittest.TestCase):
    """route() with a screen: the button decides, and the console is asked only when no window can open."""

    def run_route(self, outcome, answers):
        asker = ScriptedAsker(answers)
        screen = FakeScreen(outcome)
        done = mock.Mock(returncode=0)
        with mock.patch("ProjectEnv.interpreter", side_effect=[None, "/e/python"]), mock.patch("ProjectEnv.inside", return_value=False):
            with mock.patch("ProjectEnv.subprocess.run", return_value=done) as run:
                result, out = printed(ProjectEnv.route, ["a.cpp"], EnvDeclaration(["x"]), asker, screen)
        return result, run, asker, screen, out

    def test_built_by_the_button_runs_the_child_and_asks_nothing_in_the_console(self):
        result, run, asker, screen, _ = self.run_route("built", [])
        self.assertEqual(result, 0)
        self.assertEqual(run.call_count, 1)
        self.assertEqual(asker.asked, [])
        self.assertEqual(len(screen.calls), 1)

    def test_a_closed_window_is_a_no_and_starts_nothing(self):
        result, run, asker, _, _ = self.run_route("declined", [])
        self.assertIsNone(result)
        run.assert_not_called()
        self.assertEqual(asker.asked, [])

    def test_a_failed_step_in_the_window_ends_the_run_with_1(self):
        result, run, _, _, _ = self.run_route("failed", [])
        self.assertEqual(result, 1)
        run.assert_not_called()

    def test_no_window_means_the_console_question(self):
        result, run, asker, _, _ = self.run_route(None, [True])
        self.assertEqual(result, 0)
        self.assertEqual(len(asker.asked), 1)
        self.assertEqual(run.call_count, 3)


class FakeWindow:
    def __init__(self):
        self.destroyed = False
        self.updates = 0

    def update(self):
        self.updates += 1

    def destroy(self):
        self.destroyed = True


class FakeButton:
    def __init__(self):
        self.state = "normal"

    def configure(self, state):
        self.state = state


class FakeLog:
    def __init__(self):
        self.lines = []

    def configure(self, state):
        pass

    def insert(self, where, text):
        self.lines.append(text)

    def see(self, where):
        pass


class EnvFakePip:
    """Stands in for InstallPanel.Pip: gives the next exit code from a list and says one line."""

    codes = []
    started = []

    def __init__(self, command, on_line):
        EnvFakePip.started.append(command)
        self.on_line = on_line

    def run(self):
        self.on_line("a pip line")
        return EnvFakePip.codes.pop(0)

    def stop(self):
        pass


class FakeInstaller:
    """Stands in for subprocess.run in the install flow: nothing is downloaded and nothing is installed.
    venv step: makes the environment folder with a stub Python. pip step: reads the requirements file and only checks that every line is a well formed pinned name (the stand-in for 'the address is good'), then writes a stub file into the folder (the stand-in for 'installed'). Any other command is the program started again inside the environment: recorded, exit 0."""

    PIN = re.compile(r"^[A-Za-z0-9_.-]+==[0-9][0-9A-Za-z.]*$")

    def __init__(self):
        self.calls = []
        self.checked = []

    def __call__(self, command, *args, **kwargs):
        self.calls.append(list(command))
        if command[-2:-1] == ["venv"]:
            target = command[-1]
            stub = ProjectEnv.python_path(target)
            os.makedirs(os.path.dirname(stub), exist_ok=True)
            with open(stub, "w", encoding="utf-8") as handle:
                handle.write("stub python\n")
        elif command[1:4] == ["-m", "pip", "install"]:
            with open(command[-1], "r", encoding="utf-8") as handle:
                self.checked = handle.read().split()
            for line in self.checked:
                if not self.PIN.match(line):
                    return mock.Mock(returncode=1)
            with open(os.path.join(ProjectEnv.ENV_DIR, "INSTALLED_STUB.txt"), "w", encoding="utf-8") as handle:
                handle.write("\n".join(self.checked) + "\n")
        return mock.Mock(returncode=0)


class FakeDialog:
    """Stands in for the Tk window (EnvPanel.Screen): says it was shown, and the user presses Yes or No. On Yes it runs the real steps one after the other (ProjectEnv.build)."""

    def __init__(self, presses_yes):
        self.presses_yes = presses_yes
        self.shown = 0

    def ask_and_build(self, base, steps):
        self.shown += 1
        if not self.presses_yes:
            return "declined"
        return "built" if ProjectEnv.build(steps) else "failed"


class EnvInstallInTheAppTreeTests(unittest.TestCase):
    """0.0.17 (Luis): the whole first-run install, fast: a stand-in window, a stand-in download check and install, a temporary project. It passes when the stub lands in app_tree/env."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.env = os.path.join(self.root, "app_tree", "env")
        os.makedirs(self.env)
        self.requirements_path = os.path.join(self.root, "app_tree", "requirements.txt")
        with open(ProjectEnv.REQUIREMENTS, "r", encoding="utf-8") as handle:
            self.requirements = handle.read()
        with open(self.requirements_path, "w", encoding="utf-8") as handle:
            handle.write(self.requirements)
        self.patches = [
            mock.patch("ProjectEnv.ENV_DIR", self.env),
            mock.patch("ProjectEnv.REQUIREMENTS", self.requirements_path),
            mock.patch("ProjectEnv.inside", return_value=False),
        ]
        for patch in self.patches:
            patch.start()
        self.addCleanup(lambda: [patch.stop() for patch in self.patches])
        self.addCleanup(shutil.rmtree, self.root, True)

    def test_yes_in_the_window_installs_into_the_app_tree_env_and_runs_inside_it(self):
        installer = FakeInstaller()
        dialog = FakeDialog(True)
        with mock.patch("ProjectEnv.subprocess.run", installer):
            result, _ = printed(ProjectEnv.route, ["a.cpp"], EnvDeclaration(["x"]), ScriptedAsker([]), dialog)
        self.assertEqual(result, 0)
        self.assertEqual(dialog.shown, 1)
        self.assertEqual(installer.checked, ["libclang==18.1.1", "clang-format==23.1.5"])
        self.assertTrue(os.path.isfile(os.path.join(self.env, "INSTALLED_STUB.txt")))
        self.assertEqual(os.listdir(self.root), ["app_tree"])  #   nothing at the root of the project
        started = installer.calls[-1]
        self.assertEqual(started[0], ProjectEnv.python_path(self.env))  #   the program is started again with the environment's Python
        self.assertEqual(started[1:], [ProjectEnv.SCRIPT, "a.cpp"])

    def test_no_in_the_window_leaves_the_app_tree_env_as_it_was(self):
        installer = FakeInstaller()
        with mock.patch("ProjectEnv.subprocess.run", installer):
            result, _ = printed(ProjectEnv.route, ["a.cpp"], EnvDeclaration(["x"]), ScriptedAsker([]), FakeDialog(False))
        self.assertIsNone(result)
        self.assertEqual(installer.calls, [])
        self.assertEqual(os.listdir(self.env), [])

    def test_a_badly_written_requirement_fails_the_install_loudly(self):
        with open(self.requirements_path, "w", encoding="utf-8") as handle:
            handle.write("libclang\n")
        installer = FakeInstaller()
        with mock.patch("ProjectEnv.subprocess.run", installer):
            result, out = printed(ProjectEnv.route, ["a.cpp"], EnvDeclaration(["x"]), ScriptedAsker([]), FakeDialog(True))
        self.assertEqual(result, 1)
        self.assertIn("FAILED (environment)", out)
        self.assertFalse(os.path.exists(os.path.join(self.env, "INSTALLED_STUB.txt")))

    def test_a_missing_requirements_file_stops_loudly_before_anything_is_built(self):
        """0.0.19 (Luis's failure: venv made, then pip found no file). Now nothing starts without the file."""
        os.remove(self.requirements_path)
        installer = FakeInstaller()
        dialog = FakeDialog(True)
        with mock.patch("ProjectEnv.subprocess.run", installer):
            result, out = printed(ProjectEnv.route, ["a.cpp"], EnvDeclaration(["x"]), ScriptedAsker([]), dialog)
        self.assertEqual(result, 1)
        self.assertIn("FAILED (environment): the requirements file is missing", out)
        self.assertIn(self.requirements_path, out)
        self.assertEqual(installer.calls, [])
        self.assertEqual(dialog.shown, 0)
        self.assertEqual(os.listdir(self.env), [])

    def test_an_old_environment_at_the_root_is_not_used(self):
        old = os.path.join(self.root, "env")
        stub = ProjectEnv.python_path(old)
        os.makedirs(os.path.dirname(stub))
        with open(stub, "w", encoding="utf-8") as handle:
            handle.write("stub python\n")
        installer = FakeInstaller()
        dialog = FakeDialog(True)
        with mock.patch("ProjectEnv.subprocess.run", installer):
            printed(ProjectEnv.route, ["a.cpp"], EnvDeclaration(["x"]), ScriptedAsker([]), dialog)
        self.assertEqual(dialog.shown, 1)  #   asked to build: the root env did not count
        self.assertTrue(os.path.isfile(os.path.join(self.env, "INSTALLED_STUB.txt")))

    def test_no_window_means_the_console_is_asked_and_the_install_goes_the_same_way(self):
        installer = FakeInstaller()
        asker = ScriptedAsker([True])
        with mock.patch("ProjectEnv.subprocess.run", installer):
            result, _ = printed(ProjectEnv.route, ["a.cpp"], EnvDeclaration(["x"]), asker, FakeScreen(None))
        self.assertEqual(result, 0)
        self.assertEqual(len(asker.asked), 1)
        self.assertTrue(os.path.isfile(os.path.join(self.env, "INSTALLED_STUB.txt")))


class FakeText:
    def __init__(self, text):
        self.text = text

    def get(self, start, end):
        return self.text


class FakeClipboardWindow:
    def __init__(self):
        self.clipboard = None

    def clipboard_clear(self):
        self.clipboard = ""

    def clipboard_append(self, text):
        self.clipboard += text


class EnvPanelCopyTests(unittest.TestCase):
    """0.0.19 (Luis): the build-environment box has a Copy button; the text of the box goes to the clipboard."""

    def test_copy_puts_the_whole_text_of_the_box_on_the_clipboard(self):
        panel = EnvPanel.Panel(["py"], [])
        panel.window = FakeClipboardWindow()
        panel.log = FakeText("> step one\nERROR: it failed\n")
        panel.copy()
        self.assertEqual(panel.window.clipboard, "> step one\nERROR: it failed\n")

    def test_the_window_has_a_copy_button_next_to_build(self):
        import inspect
        source = inspect.getsource(EnvPanel.Panel.build)
        self.assertIn('text="Copy"', source)
        self.assertIn("command=self.copy", source)


class EnvPanelTests(unittest.TestCase):
    """The window's own logic, with no display: a fake window, button and log."""

    def panel(self, codes):
        EnvFakePip.codes = list(codes)
        EnvFakePip.started = []
        panel = EnvPanel.Panel(["py"], [["py", "-m", "venv", "env"], ["env/python", "-m", "pip", "install", "-r", "r.txt"]])
        panel.window, panel.button, panel.log = FakeWindow(), FakeButton(), FakeLog()
        return panel

    def press(self, panel):
        with mock.patch("EnvPanel.InstallPanel.Pip", EnvFakePip):
            printed(panel.pressed)

    def test_both_steps_working_gives_built_and_closes_the_window(self):
        panel = self.panel([0, 0])
        self.press(panel)
        self.assertEqual(panel.outcome, "built")
        self.assertTrue(panel.window.destroyed)
        self.assertEqual(len(EnvFakePip.started), 2)

    def test_a_failed_first_step_stops_there_and_keeps_the_window_open(self):
        panel = self.panel([1])
        self.press(panel)
        self.assertEqual(panel.outcome, "failed")
        self.assertFalse(panel.window.destroyed)
        self.assertEqual(len(EnvFakePip.started), 1)
        self.assertTrue(any("FAILED (environment)" in line for line in panel.log.lines))

    def test_closing_before_the_button_is_declined(self):
        panel = self.panel([])
        panel.close()
        self.assertEqual(panel.outcome, "declined")
        self.assertTrue(panel.window.destroyed)

    def test_the_button_does_nothing_twice(self):
        panel = self.panel([0, 0])
        panel.running = True
        self.press(panel)
        self.assertEqual(EnvFakePip.started, [])


class ScriptedAsker:
    """Stands in for the console: answers the questions it is given from a list, and remembers them."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.asked = []

    def ask(self, question):
        self.asked.append(question)
        return self.answers.pop(0)


def printed(function, *args):
    out = io.StringIO()
    with redirect_stdout(out):
        result = function(*args)
    return result, out.getvalue()


class CombineRuleTests(unittest.TestCase):
    """--combine names the kinds to box (or all); --no-combine names the kinds that are never boxed and end a run; --no-combine wins (Luis, 2026-12-08). The rule lives in Combine, after the parse."""

    TEXT = "void f() {\n    int a = 1;\n    int b = 2;\n    cout << 1;\n    int c = 3;\n    int d = 4;\n}\n"

    def rule(self, *flags):
        found = parse_CPP.read_arguments(["a.cpp", *flags])
        return None if found is None or found[2] is None else Combine.effective(found[2])

    def boxes(self, *flags):
        kinds_boxed = self.rule(*flags)
        collapsed = Combine.collapse(rows(self.TEXT), kinds_boxed)
        return collapsed.runs

    def test_the_default_boxes_sets_and_processes(self):
        self.assertEqual(self.rule(), Combine.DEFAULT)
        self.assertEqual(self.boxes(), 2)

    def test_all_boxes_every_linear_kind_in_one_run(self):
        self.assertEqual(self.rule("--combine", "all"), FlowFile.LINEAR)
        self.assertEqual(self.boxes("--combine", "all"), 1)

    def test_a_no_combine_kind_breaks_the_run(self):
        self.assertEqual(self.rule("--combine", "all", "--no-combine", "output"), tuple(k for k in FlowFile.LINEAR if k != "output"))
        self.assertEqual(self.boxes("--combine", "all", "--no-combine", "output"), 2)

    def test_the_breaker_row_stays_a_row_of_its_own(self):
        kinds_boxed = self.rule("--combine", "all", "--no-combine", "output")
        found = Combine.collapse(rows(self.TEXT), kinds_boxed).rows
        self.assertEqual([row.kind for row in found if "cout" in row.text], ["output"])

    def test_no_combine_wins_when_a_kind_is_in_both(self):
        self.assertIsNone(self.rule("--combine", "output", "--no-combine", "output"))

    def test_no_combine_with_kinds_keeps_the_default_for_the_rest(self):
        self.assertEqual(self.rule("--no-combine", "process"), ("set",))
        self.assertEqual(self.boxes("--no-combine", "output"), 2)

    def test_a_bare_no_combine_is_off_and_with_a_bare_combine_is_refused(self):
        self.assertIsNone(self.rule("--no-combine"))
        self.assertIsNone(parse_CPP.read_arguments(["a.cpp", "--combine", "--no-combine"]))

    def test_the_second_spelling_takes_kinds_too(self):
        self.assertEqual(self.rule("--combine", "all", "--nocombine", "output"), tuple(k for k in FlowFile.LINEAR if k != "output"))

    def test_a_word_that_is_not_a_linear_kind_is_refused_by_the_main_route(self):
        with mock.patch("sys.stdin", io.StringIO("")), mock.patch("sys.stdout", io.StringIO()) as said:
            code = parse_CPP.main(["parse_CPP.py", "a.cpp", "--no-combine", "banana"])
        self.assertEqual(code, 2)
        self.assertIn("banana", said.getvalue())


class LanguageFolderTests(unittest.TestCase):
    """0.0.9: language.json lives in app_tree/language/CPP (one folder per language), not at the project root."""

    def test_the_file_is_in_the_language_folder_and_not_at_the_root(self):
        self.assertEqual(Language.FOLDER, "CPP")
        self.assertEqual(os.path.normpath(Language.PATH), os.path.normpath(os.path.join(ROOT, "app_tree", "language", "CPP", "language.json")))
        self.assertTrue(os.path.isfile(Language.PATH))
        self.assertFalse(os.path.exists(os.path.join(ROOT, "language.json")))

    def test_the_dependencies_and_the_deploy_list_name_the_same_path(self):
        import json
        with open(os.path.join(ROOT, "app_tree", "dependencies.json"), "r", encoding="utf-8") as handle:
            needs = json.load(handle)
        paths = json.dumps(needs)
        self.assertIn("app_tree/language/CPP/language.json", paths)
        with open(os.path.join(ROOT, ".zygote", "config", "project.json"), "r", encoding="utf-8") as handle:
            project = json.load(handle)
        self.assertIn("app_tree/language/CPP/language.json", project["deploy"]["include"])
        self.assertEqual(project["deploy"]["requirements"], "app_tree/requirements.txt")

    def test_a_comment_alone_on_a_line_is_a_blank_set_row_and_a_run_of_them_combines(self):
        found = rows("void f() {\n    int a = 1;\n    // one\n    // two\n    int b = 2;\n}\n")
        comments = [row for row in found if row.kind == "set" and row.text == ""]
        self.assertEqual([row.comment.strip() for row in comments], ["one", "two"])
        self.assertEqual(Combine.collapse(found, Combine.DEFAULT).runs, 1)


class LanguageTests(unittest.TestCase):
    """language.json is the only place the harness learns its language."""

    def write(self, text):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        path = os.path.join(folder, "language.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def test_project_file_has_every_field(self):
        found = Language.read()
        for field in Language.FIELDS:
            self.assertTrue(found[field])

    def test_missing_file_stops_loudly(self):
        with self.assertRaises(FileNotFoundError):
            Language.read(os.path.join(tempfile.gettempdir(), "no_such_dir_x", "language.json"))

    def test_missing_field_stops_loudly(self):
        with self.assertRaises(ValueError) as caught:
            Language.read(self.write('{"name": "Parser_X", "key": "X.key"}'))
        self.assertIn("extension", str(caught.exception))
        self.assertIn("entry", str(caught.exception))

    def test_footer_key_comes_from_the_file(self):
        self.assertEqual(FlowFile.KEY, Language.get("key"))

    def test_environment_script_comes_from_the_file(self):
        self.assertTrue(ProjectEnv.SCRIPT.endswith(os.path.join(*Language.get("entry").split("/"))))

    def test_row_grammar_lives_in_the_flow_file_module(self):
        self.assertEqual(Combine.LINEAR, FlowFile.LINEAR)
        self.assertEqual(FlowToCpp.LINEAR, FlowFile.LINEAR)




class ExtensionWarningTests(unittest.TestCase):
    """0.0.15: a file with an extension the language does not list is parsed anyway, with a warning."""

    def test_the_accepted_extension_gives_no_warning_in_any_case(self):
        self.assertEqual(Language.mismatch("a/b/case.cpp"), "")
        self.assertEqual(Language.mismatch("CASE.CPP"), "")

    def test_another_extension_gives_a_plain_warning(self):
        self.assertIn("incompatible extension .txt", Language.mismatch("case.txt"))
        self.assertIn("incompatible extension (none)", Language.mismatch("case"))

    def test_the_list_lives_in_language_json_not_in_the_code(self):
        self.assertEqual(Language.get("extensions"), [".c", ".cpp", ".h", ".ino"])

    def test_the_warning_is_printed_and_the_file_is_still_parsed(self):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "case.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("int a = 1;\n")
        code, out = printed(parse_CPP.command_line, path, False)  #   no chooser: no window can open in a test
        self.assertIn("warning    incompatible extension .txt", out)
        self.assertIn("PARSED:", out)

    def test_a_list_that_is_not_a_list_of_dotted_extensions_stops(self):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "language.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write('{"name": "x", "key": "X.key", "extensions": "cpp", "entry": "app/x.py"}')
        with self.assertRaises(ValueError):
            Language.read(path)


class ExtensionDialogTests(unittest.TestCase):
    """0.0.16: a file with an unlisted extension pauses the parse for a window: Continue parses, Cancel parses nothing. The window itself is replaced by a stand-in here."""

    def make(self, name):
        folder = tempfile.mkdtemp()
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("int a = 1;\n")
        return path

    def test_an_accepted_extension_never_asks(self):
        asked = []
        path = self.make("case.cpp")
        code, out = printed(parse_CPP.command_line, path, False, parse_CPP.Combine.DEFAULT, None, None, lambda p: asked.append(p) or "cancel")
        self.assertEqual(asked, [])
        self.assertEqual(code, 0)
        self.assertIn("PARSED:", out)

    def test_continue_parses_the_file(self):
        path = self.make("case.txt")
        code, out = printed(parse_CPP.command_line, path, False, parse_CPP.Combine.DEFAULT, None, None, lambda p: "continue")
        self.assertEqual(code, 0)
        self.assertIn("PARSED:", out)
        self.assertTrue(os.path.exists(path + ".vfc"))

    def test_cancel_parses_nothing_and_ends_with_the_cancelled_line(self):
        path = self.make("case.txt")
        code, out = printed(parse_CPP.command_line, path, False, parse_CPP.Combine.DEFAULT, None, None, lambda p: "cancel")
        self.assertNotEqual(code, 0)
        self.assertEqual(out.strip().splitlines()[-1], parse_CPP.CANCELLED_LINE)
        self.assertFalse(os.path.exists(path + ".vfc"))
        self.assertNotIn("PARSED:", out)

    def test_no_screen_keeps_the_warning_and_parses(self):
        path = self.make("case.txt")
        code, out = printed(parse_CPP.command_line, path, False, parse_CPP.Combine.DEFAULT, None, None, lambda p: None)
        self.assertEqual(code, 0)
        self.assertIn("warning    incompatible extension .txt", out)
        self.assertIn("PARSED:", out)

    def test_the_message_names_the_file_the_parser_and_the_accepted_list(self):
        import ExtensionPanel
        text = ExtensionPanel.message("x/main.cpp", "Parser_Cpp", [".cpp"])
        for word in ("main.cpp", ".cpp", "may be incompatible with Parser_Cpp", ".cpp", "Continue", "Cancel"):
            self.assertIn(word, text)

    def test_closing_the_window_is_a_cancel(self):
        import ExtensionPanel
        self.assertEqual(ExtensionPanel.Panel("a.cpp", "P", [".x"]).outcome, ExtensionPanel.CANCEL)

    def test_the_screen_gives_none_when_no_window_can_open(self):
        import ExtensionPanel
        try:
            import tkinter
            tkinter.Tk().destroy()
            self.skipTest("this machine has a display; a real window would open")
        except Exception:
            pass
        self.assertIsNone(ExtensionPanel.Screen.ask("a.cpp"))


if __name__ == "__main__":
    unittest.main()
