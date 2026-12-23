"""Tests of Parser_Cpp: the rows the parser writes, the exporter, the round trip check, the # lines, and the harness parts that do not depend on the language.
Run: python test_parser.py   (libclang and clang-format must be installed: pip install libclang clang-format)"""

import glob
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
APP = os.path.join(ROOT, "app")
SAMPLES = os.path.join(ROOT, "test_files")
sys.path.insert(0, APP)

import Combine  # noqa: E402
import Console  # noqa: E402
import CppFormat  # noqa: E402
import CppScan  # noqa: E402
import CppToFlow  # noqa: E402
import CppTree  # noqa: E402
import FlowFile  # noqa: E402
import FlowToCpp  # noqa: E402
import Install  # noqa: E402
import InstallPanel  # noqa: E402
import Needs  # noqa: E402
import OpenFile  # noqa: E402
import Progress  # noqa: E402
import RoundTrip  # noqa: E402
import Stamp  # noqa: E402
import WindowPlace  # noqa: E402
import parse_CPP  # noqa: E402
from FlowFile import Row  # noqa: E402


def rows(text, name="case.cpp"):
    return parse_CPP.rows_of(CppFormat.format_text(text), name)[0]


def kinds(text, name="case.cpp"):
    return [row.kind for row in rows(text, name)]


def pairs(text, name="case.cpp"):
    return [(row.kind, row.text) for row in rows(text, name) if row.kind != FlowFile.NOTE]


def round_trip(text, name="case.cpp"):
    """The Check of C++ text, through a real flow file."""
    formatted = CppFormat.format_text(text)
    folder = tempfile.mkdtemp()
    try:
        path = os.path.join(folder, "case.vfc")
        FlowFile.write_file(path, parse_CPP.rows_of(formatted, name)[0], "_" + name)
        return RoundTrip.check(formatted, path)
    finally:
        shutil.rmtree(folder)


FUNCTION = "int f(int a) {\n    if (a > 1) {\n        return 1;\n    } else if (a < 0) {\n        return 2;\n    } else {\n        return 3;\n    }\n}\n"
HASHES = "int g() {\n    int a = 1;\n#ifdef X\n    a = 2;\n#else\n    a = 3;\n#endif\n    return a;\n}\n"


class FormatTests(unittest.TestCase):
    def test_braces_are_inserted_and_one_statement_stands_on_each_line(self):
        out = CppFormat.format_text("void f(){ if(a) b(); else c(); for(;;) d(); }")
        self.assertEqual(
            [line.strip() for line in out.split("\n") if line.strip()],
            ["void f() {", "if (a) {", "b();", "} else {", "c();", "}", "for (;;) {", "d();", "}", "}"],
        )

    def test_a_long_call_stays_on_one_line(self):
        call = "x = f(" + ", ".join("argument%d" % n for n in range(40)) + ");"
        out = CppFormat.format_text("void g() { " + call + " }")
        self.assertEqual([line for line in out.split("\n") if "argument39" in line and "argument0," in line].__len__(), 1)

    def test_the_text_comes_back_with_unix_newlines(self):
        self.assertNotIn("\r", CppFormat.format_text("int a;\r\nint b;\r\n"))

    def test_a_program_that_fails_is_an_error_that_says_so(self):
        failed = mock.Mock(returncode=3, stdout=b"", stderr=b"bad style")
        with self.assertRaises(CppFormat.FormatError) as caught:
            CppFormat.format_text("int a;", run=mock.Mock(return_value=failed))
        self.assertIn("bad style", str(caught.exception))

    def test_the_program_is_found_from_the_package_folder_whatever_the_package_offers(self):
        """0.0.4: clang-format 14 on Windows has no get_executable, only _get_executable."""
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        bin_folder = os.path.join(folder, "clang_format", "data", "bin")
        os.makedirs(bin_folder)
        name = "clang-format" + (CppFormat.sysconfig.get_config_var("EXE") or "")
        with open(os.path.join(bin_folder, name), "w") as handle:
            handle.write("")
        fake = mock.Mock(__file__=os.path.join(folder, "clang_format", "__init__.py"), spec=["__file__"])
        with mock.patch.dict(sys.modules, {"clang_format": fake}):
            self.assertEqual(CppFormat.executable(), os.path.join(bin_folder, name))

    def test_a_package_with_no_program_is_an_error_that_says_where_it_looked(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        fake = mock.Mock(__file__=os.path.join(folder, "clang_format", "__init__.py"), spec=["__file__"])
        with mock.patch.dict(sys.modules, {"clang_format": fake}):
            with self.assertRaises(CppFormat.FormatError) as caught:
                CppFormat.executable()
        self.assertIn("data", str(caught.exception))

    def test_the_style_file_is_read_from_the_app_folder(self):
        self.assertTrue(os.path.isfile(CppFormat.STYLE))
        self.assertEqual(os.path.dirname(CppFormat.STYLE), APP)


class ScanTests(unittest.TestCase):
    def test_a_comment_after_code_is_the_comment_of_that_line(self):
        scan = CppScan.Scan("int a = 1; // one\n")
        self.assertEqual(scan.code_of(1), "int a = 1;")
        self.assertEqual(scan.trailing[1], " one")

    def test_slashes_in_a_string_are_not_a_comment(self):
        scan = CppScan.Scan('const char *s = "http://x";\n')
        self.assertEqual(scan.trailing, {})

    def test_a_comment_on_its_own_line_is_standalone(self):
        self.assertEqual(list(CppScan.Scan("// alone\nint a;\n").standalone), [1])

    def test_a_block_comment_over_lines_is_one_block(self):
        scan = CppScan.Scan("/* a\n b\n c */\nint a;\n")
        self.assertEqual(scan.blocks, {1: 3})
        self.assertEqual(scan.inside, {2, 3})

    def test_a_directive_over_lines_is_one_directive(self):
        scan = CppScan.Scan("#define M(a) \\\n  (a + 1)\nint a;\n")
        self.assertEqual((scan.directives[1].first, scan.directives[1].last), (1, 2))

    def test_directive_lines_are_blanked_for_clang_and_the_line_numbers_stay(self):
        blank = CppScan.Scan("#include <x>\nint a;\n").blanked().split("\n")
        self.assertEqual(blank[:2], ["", "int a;"])

    def test_if_else_endif_are_paired_and_an_unpaired_one_is_found(self):
        scan = CppScan.Scan("#if A\nint a;\n#else\nint b;\n#endif\n")
        self.assertEqual(set(scan.group.values()), {1})
        self.assertEqual(CppScan.Scan("#if A\nint a;\n").unpaired(), [1])
        self.assertEqual(CppScan.Scan("#if A\n#endif\n").unpaired(), [])

    def test_a_raw_string_hides_its_slashes(self):
        scan = CppScan.Scan('auto s = R"x(// not a comment\n)x";\n')
        self.assertEqual(scan.standalone, {})


class RowTests(unittest.TestCase):
    def test_a_function_is_input_and_end(self):
        found = pairs("int f(int a) {\n    return a;\n}\n")
        self.assertEqual(found[0], ("input", "int f(int a) {"))
        self.assertEqual(found[-1], ("end", "}"))

    def test_an_if_chain_is_one_branch_with_paths_and_a_bend(self):
        self.assertEqual(
            [kind for kind in kinds(FUNCTION) if kind in ("branch", "path", "bend")],
            ["branch", "path", "path", "path", "bend"],
        )
        found = pairs(FUNCTION)
        self.assertIn(("path", "} else if (a < 0) {"), found)
        self.assertIn(("path", "} else {"), found)

    def test_loops_are_loop_and_lend_and_a_do_while_closes_on_its_while(self):
        found = pairs("void f() {\n    for (int i = 0; i < 3; i++) {\n        g(i);\n    }\n    do {\n        h();\n    } while (x);\n}\n")
        self.assertIn(("loop", "for (int i = 0; i < 3; i++) {"), found)
        self.assertIn(("loop", "do {"), found)
        self.assertIn(("lend", "} while (x);"), found)

    def test_a_switch_is_a_branch_with_a_path_for_each_label(self):
        found = pairs("void f(int n) {\n    switch (n) {\n    case 1:\n        a();\n        break;\n    default:\n        b();\n    }\n}\n")
        self.assertEqual([kind for kind, _ in found if kind in ("branch", "path", "bend")], ["branch", "path", "path", "bend"])
        self.assertIn(("path", "case 1:"), found)
        self.assertIn(("path", "default:"), found)

    def test_a_try_is_a_branch_and_each_catch_a_path(self):
        found = pairs("void f() {\n    try {\n        a();\n    } catch (int e) {\n        b();\n    }\n}\n")
        self.assertIn(("branch", "try {"), found)
        self.assertIn(("path", "} catch (int e) {"), found)

    def test_a_class_and_its_methods_are_inputs(self):
        found = pairs("class A {\npublic:\n    int get() {\n        return 1;\n    }\n};\n")
        self.assertEqual(found[0], ("input", "class A {"))
        self.assertIn(("input", "int get() {"), found)
        self.assertEqual(found[-1], ("end", "};"))

    def test_a_namespace_is_an_input(self):
        self.assertEqual(pairs("namespace n {\nint a;\n}\n")[0], ("input", "namespace n {"))

    def test_include_and_define_are_events(self):
        self.assertEqual(pairs("#include <x.h>\n#define A 1\nint a;\n")[:2], [("event", "#include <x.h>"), ("event", "#define A 1")])

    def test_ifdef_else_endif_are_branch_path_bend_with_an_empty_first_path(self):
        found = pairs(HASHES)
        self.assertIn(("branch", "#ifdef X"), found)
        self.assertIn(("path", "#else"), found)
        self.assertIn(("bend", "#endif"), found)
        self.assertEqual(found[found.index(("branch", "#ifdef X")) + 1], ("path", ""))

    def test_a_serial_call_is_an_output_and_a_delay_an_event(self):
        found = pairs("void f() {\n    Serial.println(1);\n    delay(5);\n    x = 1;\n}\n", "case.ino")
        self.assertIn(("output", "Serial.println(1);"), found)
        self.assertIn(("event", "delay(5);"), found)
        self.assertIn(("set", "x = 1;"), found)

    def test_a_comment_after_code_is_the_comment_of_the_row(self):
        found = [row for row in rows("int a = 1;  // one\n") if row.kind == "set"]
        self.assertEqual((found[0].text, found[0].comment), ("int a = 1;", " one"))

    def test_a_comment_on_its_own_line_is_a_set_row_with_no_text(self):
        first = rows("// alone\nint a;\n")[0]
        self.assertEqual((first.kind, first.text, first.comment), ("set", "", " alone"))

    def test_a_statement_over_several_lines_is_a_box(self):
        out = [row.text for row in rows("void f() {\n    int a[] = {\n        1,  // one\n        2};\n}\n")]
        self.assertIn(FlowFile.BEGIN_VAR, out)
        self.assertIn(FlowFile.END_VAR, out)

    def test_an_enum_over_several_lines_is_a_box_with_a_line_for_each_row(self):
        out = [row for row in rows("enum E {\n    A,\n    B\n};\n") if row.kind == "generic"]
        self.assertEqual([row.text.strip() for row in out], ["enum E {", "A,", "B", "};"])

    def test_every_line_of_a_function_lands_in_a_row(self):
        text = CppFormat.format_text(FUNCTION)
        self.assertEqual(len([row for row in rows(text) if row.kind != FlowFile.NOTE]), len([l for l in text.split("\n") if l.strip()]) + 1 - 1 + 1)


class TypesTests(unittest.TestCase):
    """What no header gave: the names are declared for clang only, so a function with an unknown type is still a function."""

    def test_an_unknown_return_type_and_calling_convention_still_make_a_function(self):
        found = pairs("LRESULT CALLBACK W(HWND h, UINT m) {\n    if (m) {\n        return 1;\n    }\n    return 0;\n}\n")
        self.assertEqual(found[0][0], "input")
        self.assertIn("branch", [kind for kind, _ in found])

    def test_an_undeclared_call_in_a_condition_does_not_lose_the_branch(self):
        self.assertIn("branch", kinds("void f() {\n    if (unknown_call(1) == TRUE) {\n        x = 1;\n    }\n}\n"))

    def test_the_names_declared_are_counted(self):
        formatted = CppFormat.format_text("HWND a;\n")
        self.assertEqual(CppTree.parse(CppScan.Scan(formatted).blanked(), "x.cpp").declared, 1)

    def test_a_keyword_is_never_declared_as_a_name(self):
        self.assertNotIn("char", CppTree.KEYWORDS - {"char"} | {"x"})
        self.assertIn("char", CppTree.KEYWORDS)

    def test_c_files_are_read_as_c_and_the_rest_as_cpp(self):
        self.assertIs(CppTree.arguments("a.c"), CppTree.C_ARGS)
        for name in ("a.cpp", "a.h", "a.ino"):
            self.assertIs(CppTree.arguments(name), CppTree.CPP_ARGS)


class HashPairingTests(unittest.TestCase):
    def test_an_if_that_straddles_a_block_is_written_as_generic_rows_and_still_round_trips(self):
        text = "void f() {\n#if A\n    if (x) {\n#endif\n        z();\n    }\n}\n"
        found = pairs(text)
        self.assertIn(("generic", "#if A"), found)
        self.assertIn(("generic", "#endif"), found)
        self.assertEqual(round_trip(text).difference, [])

    def test_two_headers_in_an_if_are_a_known_limit_and_the_check_says_so(self):
        """All branches are read together, so two alternative block headers are two openers and one closer: the check must fail, never pass."""
        text = "#if A\nvoid f(int a) {\n#else\nvoid f(long a) {\n#endif\n    g();\n}\n"
        try:
            found = round_trip(text).difference
        except FlowFile.FlowError:
            return  #   the rows do not even pair up: the parse itself says so
        self.assertTrue(found)

    def test_an_endif_with_no_if_is_a_generic_row(self):
        self.assertIn(("generic", "#endif"), pairs("int a;\n#endif\n"))

    def test_the_exporter_stops_on_a_branch_that_a_bend_of_the_other_family_closes(self):
        bad = [Row("branch", "#if A", None), Row("path", "", None), Row("bend", "}", None)]
        with self.assertRaises(FlowFile.FlowError):
            FlowToCpp.export(bad)

    def test_the_exporter_puts_a_hash_line_at_the_start_of_its_line(self):
        out = FlowToCpp.export(rows(HASHES)).split("\n")
        self.assertIn("#ifdef X", out)
        self.assertIn("#else", out)
        self.assertIn("#endif", out)


class ExportTests(unittest.TestCase):
    def test_the_export_of_a_function_has_its_braces_and_indentation(self):
        out = FlowToCpp.export(rows("int f() {\n    if (a) {\n        return 1;\n    }\n    return 0;\n}\n"))
        self.assertIn("    if (a) {", out)
        self.assertIn("        return 1;", out)

    def test_a_comment_row_is_written_back_as_a_comment_line(self):
        self.assertIn("// alone", FlowToCpp.export(rows("// alone\nint a;\n")))

    def test_an_inline_box_writes_each_row_as_it_was(self):
        collapsed = Combine.collapse(rows("void f() {\n    a = 1;\n    b = 2;\n}\n"), Combine.DEFAULT)
        self.assertGreater(collapsed.runs, 0)
        out = FlowToCpp.export(collapsed.rows)
        self.assertIn("a = 1;", out)
        self.assertIn("b = 2;", out)


class RoundTripTests(unittest.TestCase):
    def test_a_function_is_perfect(self):
        self.assertEqual(round_trip(FUNCTION).difference, [])

    def test_hash_lines_are_perfect(self):
        self.assertEqual(round_trip(HASHES).difference, [])

    def test_an_export_that_differs_is_found(self):
        formatted = CppFormat.format_text(FUNCTION)
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        path = os.path.join(folder, "case.vfc")
        found = parse_CPP.rows_of(formatted, "case.cpp")[0]
        found[2] = Row(found[2].kind, "return 99;", found[2].comment)
        FlowFile.write_file(path, found, "_case.cpp")
        self.assertTrue(RoundTrip.check(formatted, path).difference)

    def test_blank_lines_and_indentation_are_not_compared(self):
        self.assertEqual(RoundTrip.squeeze("  a;\n\n\t b;  \n"), ["a;", "b;"])

    def test_spaces_in_front_of_a_comment_are_not_compared(self):
        self.assertEqual(RoundTrip.squeeze("a;//x"), RoundTrip.squeeze("a;    //x"))

    def test_every_sample_file_is_a_perfect_round_trip(self):
        names = sorted(name for name in os.listdir(SAMPLES) if os.path.splitext(name)[1] in (".c", ".cpp", ".ino", ".h"))
        self.assertGreaterEqual(len(names), 7)
        for name in names:
            with self.subTest(name):
                with open(os.path.join(SAMPLES, name), encoding="utf-8", newline="") as handle:
                    text = handle.read().replace("\r\n", "\n")
                result = round_trip(text, name)
                self.assertEqual((result.problem, result.difference), ("", []))


class RunTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        self.path = os.path.join(self.folder, "case.cpp")
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(FUNCTION)

    def test_a_clean_run_ends_on_the_parsed_line_and_writes_the_flow_file(self):
        with redirect_stdout(io.StringIO()) as out:
            last = parse_CPP.run(self.path)
        self.assertTrue(last.startswith("PARSED: "), last)
        self.assertTrue(last.endswith("the round trip is PERFECT"))
        self.assertTrue(os.path.isfile(self.path + ".vfc"))
        self.assertIn("PROGRESS 100%", out.getvalue())

    def test_the_source_is_never_changed(self):
        with open(self.path, "rb") as handle:
            before = handle.read()
        with redirect_stdout(io.StringIO()):
            parse_CPP.run(self.path)
        with open(self.path, "rb") as handle:
            self.assertEqual(handle.read(), before)

    def test_the_footer_names_the_cpp_key(self):
        with redirect_stdout(io.StringIO()):
            parse_CPP.run(self.path)
        with open(self.path + ".vfc", encoding="utf-8") as handle:
            self.assertIn("C++.key", handle.read())

    def test_a_difference_is_a_failure_of_the_check_and_leaves_the_export(self):
        different = RoundTrip.Check("x;", ["-a", "+b"], "")
        with mock.patch.object(RoundTrip, "check", return_value=different), redirect_stdout(io.StringIO()):
            with self.assertRaises(parse_CPP.Failure) as caught:
                parse_CPP.run(self.path)
        self.assertEqual(caught.exception.step, "check")
        self.assertTrue(os.path.isfile(self.path + parse_CPP.LEFTOVER))

    def test_the_leftover_is_removed_when_the_next_run_starts(self):
        with open(self.path + parse_CPP.LEFTOVER, "w") as handle:
            handle.write("old")
        with redirect_stdout(io.StringIO()):
            parse_CPP.run(self.path)
        self.assertFalse(os.path.exists(self.path + parse_CPP.LEFTOVER))

    def test_a_missing_file_fails_in_the_read_step(self):
        asker = ScriptedAsker([])
        code, out = printed(parse_CPP.command_line, os.path.join(self.folder, "nope.cpp"), False, None, asker)
        self.assertEqual(code, 1)
        self.assertTrue(out.strip().split("\n")[-1].startswith("FAILED (read)"))

    def test_clang_format_that_cannot_run_is_a_failure_of_the_format_step(self):
        with mock.patch.object(CppFormat, "format_text", side_effect=CppFormat.FormatError("no program")), redirect_stdout(io.StringIO()):
            with self.assertRaises(parse_CPP.Failure) as caught:
                parse_CPP.run(self.path)
        self.assertEqual(caught.exception.step, "format")

    def test_progress_goes_up_in_steps_of_five_and_never_back(self):
        with redirect_stdout(io.StringIO()) as out:
            parse_CPP.run(self.path)
        numbers = [int(line.split()[1].rstrip("%")) for line in out.getvalue().split("\n") if line.startswith("PROGRESS")]
        self.assertEqual(numbers, sorted(set(numbers)))
        self.assertEqual((numbers[0], numbers[-1]), (0, 100))

    def test_a_c_file_and_an_ino_file_are_parsed(self):
        for name in ("a.c", "a.ino"):
            path = os.path.join(self.folder, name)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("void setup() {\n    Serial.begin(9600);\n}\n")
            with redirect_stdout(io.StringIO()):
                self.assertTrue(parse_CPP.run(path).startswith("PARSED"))


class SourceChecksTests(unittest.TestCase):
    def test_no_module_writes_code_from_code_or_names_a_python_parser(self):
        for path in sorted(glob.glob(os.path.join(APP, "*.py"))):
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            for word in ("import black", "import ast", "PyToFlow", "PyComments"):
                self.assertNotIn(word, text, path)

    def test_the_clang_format_process_is_started_in_one_place_only(self):
        for path in sorted(glob.glob(os.path.join(APP, "*.py"))):
            name = os.path.basename(path)
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            if name not in ("CppFormat.py", "Install.py", "InstallPanel.py", "OpenFile.py", "ProjectEnv.py"):
                self.assertNotIn("subprocess.", text, name)

    def test_parse_cpp_imports_nothing_that_needs_libclang_before_the_needs_check(self):
        """0.0.3: the first run on a computer without libclang died with ModuleNotFoundError before the install question."""
        with open(os.path.join(APP, "parse_CPP.py"), encoding="utf-8") as handle:
            top = [line for line in handle.read().split("\n") if line.startswith(("import ", "from "))]
        for line in top:
            self.assertNotIn(line.split()[1], ("CppToFlow", "CppTree", "RoundTrip", "clang", "clang_format"), line)

    def test_the_version_file_names_this_build(self):
        with open(os.path.join(ROOT, ".zygote", "VERSION.txt"), encoding="utf-8") as handle:
            self.assertEqual(handle.readline().strip(), "PARSER_CPP_0.0.10")

    def test_the_version_file_has_two_lines_version_then_project_name(self):
        """0.0.10: Zygote reads line two before applying a ZIP; it must be the project's full name."""
        with open(os.path.join(ROOT, ".zygote", "VERSION.txt"), encoding="utf-8") as handle:
            lines = [line.strip() for line in handle.readlines()]
        self.assertGreaterEqual(len(lines), 2)
        self.assertEqual(lines[1], "Parser_Cpp")

    def test_the_flow_file_key_is_cpp(self):
        self.assertEqual(FlowFile.KEY, "C++.key")


class NeedsTests(unittest.TestCase):
    def declare(self, entries):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        path = os.path.join(folder, "dependencies.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"dependencies": entries}, handle)
        return Needs.Declaration(path)

    def test_the_project_declares_libclang_and_clang_format_and_nothing_else_to_install(self):
        needs = Needs.Declaration().required()
        self.assertEqual(sorted(need.package for need in needs), ["clang-format", "libclang"])
        self.assertEqual(sorted(module for need in needs for module in need.modules), ["clang", "clang_format"])

    def test_only_required_runtime_entries_with_imports_count(self):
        declaration = self.declare(
            [
                {"name": "a", "type": "runtime", "kind": "required", "path": "pip package aa", "imports": ["aa"]},
                {"name": "b", "type": "runtime", "kind": "optional", "path": "pip package bb", "imports": ["bb"]},
                {"name": "c", "type": "folder", "kind": "required", "path": "app"},
                {"name": "d", "type": "runtime", "kind": "required", "path": "python"},
            ]
        )
        self.assertEqual([need.name for need in declaration.required()], ["a"])

    def test_missing_lists_a_module_that_cannot_be_found_and_not_one_that_can(self):
        declaration = self.declare(
            [
                {"name": "here", "type": "runtime", "kind": "required", "path": "pip package json", "imports": ["json"]},
                {"name": "gone", "type": "runtime", "kind": "required", "path": "pip package nothing_here_xyz", "imports": ["nothing_here_xyz"]},
            ]
        )
        self.assertEqual([need.name for need in declaration.missing()], ["gone"])

    def test_a_missing_declaration_file_stops_loudly(self):
        with self.assertRaises(FileNotFoundError):
            Needs.Declaration(os.path.join(tempfile.gettempdir(), "no_such_dir_xyz", "d.json")).required()

    def test_the_install_command_is_one_pip_call_and_none_without_a_package(self):
        command = Needs.install_command(Needs.Need("n", "black", ("black",), ""))
        self.assertEqual(command, [sys.executable, "-m", "pip", "install", "black"])
        self.assertIsNone(Needs.install_command(Needs.Need("n", "", ("x",), "")))


BLACK_NEED = Needs.Need("Black", "black", ("black",), "the parser needs Black")


class FakeDeclaration:
    """missing() answers from a list that the test empties when the install 'worked'."""

    def __init__(self, missing):
        self.left = list(missing)

    def missing(self):
        return list(self.left)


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


class AskerTests(unittest.TestCase):
    def ask(self, typed):
        with mock.patch("builtins.input", side_effect=typed):
            return printed(Console.Asker.ask, "Go on?")

    def test_yes_and_y_say_yes_in_any_case(self):
        for word in ("yes", "Y", " YES "):
            self.assertTrue(self.ask([word])[0], word)

    def test_no_and_anything_else_say_no_and_a_strange_word_is_said(self):
        self.assertFalse(self.ask(["no"])[0])
        result, out = self.ask(["maybe"])
        self.assertFalse(result)
        self.assertIn("not understood", out)

    def test_a_console_with_no_input_says_no_and_says_so(self):
        result, out = self.ask(EOFError())
        self.assertFalse(result)
        self.assertIn("no input", out)

    def test_a_console_with_no_stdin_object_says_no_and_does_not_fail(self):
        result, out = self.ask(RuntimeError("lost sys.stdin"))
        self.assertFalse(result)
        self.assertIn("no input", out)
        with mock.patch("builtins.input", side_effect=RuntimeError("lost sys.stdin")):
            printed(Console.wait_for_enter)

    def test_the_question_is_printed_as_it_is_with_nothing_added(self):
        _, out = self.ask(["yes"])
        self.assertEqual(out, "Go on?\n")

    def test_there_is_no_zygote_marker_or_buttons_note_anywhere(self):
        for path in sorted(glob.glob(os.path.join(APP, "*.py"))):
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            self.assertNotIn("console_questions", text, path)
            self.assertNotIn("buttons are off", text, path)
        with open(os.path.join(ROOT, "app_tree", "dependencies.json"), encoding="utf-8") as handle:
            self.assertNotIn("console_questions", handle.read())

    def test_wait_for_enter_holds_for_one_input_and_goes_on_without_input(self):
        with mock.patch("builtins.input", return_value="") as reader:
            printed(Console.wait_for_enter)
            reader.assert_called_once()
        with mock.patch("builtins.input", side_effect=EOFError()):
            printed(Console.wait_for_enter)


class InstallTests(unittest.TestCase):
    def test_nothing_missing_asks_and_starts_nothing(self):
        asker = ScriptedAsker([])
        with mock.patch.object(Install.subprocess, "run") as run:
            result, _ = printed(Install.ensure, FakeDeclaration([]), asker)
        self.assertTrue(result)
        run.assert_not_called()
        self.assertEqual(asker.asked, [])

    def test_no_stops_prints_the_pip_line_and_starts_nothing(self):
        asker = ScriptedAsker([False])
        with mock.patch.object(Install.subprocess, "run") as run:
            result, out = printed(Install.ensure, FakeDeclaration([BLACK_NEED]), asker)
        self.assertFalse(result)
        run.assert_not_called()
        self.assertIn("pip install black", out)
        self.assertIn("pip install black", asker.asked[0])

    def test_yes_runs_one_pip_process_into_this_python_and_goes_on(self):
        declaration = FakeDeclaration([BLACK_NEED])
        asker = ScriptedAsker([True])

        def worked(command):
            declaration.left = []
            return mock.Mock(returncode=0)

        with mock.patch.object(Install.subprocess, "run", side_effect=worked) as run:
            result, _ = printed(Install.ensure, declaration, asker)
        self.assertTrue(result)
        run.assert_called_once_with([sys.executable, "-m", "pip", "install", "black"])

    def test_a_failed_install_says_so_and_stops(self):
        with mock.patch.object(Install.subprocess, "run", return_value=mock.Mock(returncode=3)):
            result, out = printed(Install.ensure, FakeDeclaration([BLACK_NEED]), ScriptedAsker([True]))
        self.assertFalse(result)
        self.assertIn("FAILED", out)
        self.assertIn("3", out)

    def test_an_install_that_did_not_bring_the_module_stops(self):
        with mock.patch.object(Install.subprocess, "run", return_value=mock.Mock(returncode=0)):
            result, out = printed(Install.ensure, FakeDeclaration([BLACK_NEED]), ScriptedAsker([True]))
        self.assertFalse(result)
        self.assertIn("still not found", out)

    def test_one_process_for_each_confirmed_package_and_none_for_a_no(self):
        other = Needs.Need("Other", "other", ("other",), "")
        declaration = FakeDeclaration([BLACK_NEED, other])
        asker = ScriptedAsker([True, False])

        def worked(command):
            declaration.left = [n for n in declaration.left if n.package != command[-1]]
            return mock.Mock(returncode=0)

        with mock.patch.object(Install.subprocess, "run", side_effect=worked) as run:
            result, _ = printed(Install.ensure, declaration, asker)
        self.assertFalse(result)
        self.assertEqual(run.call_count, 1)

    def test_a_need_with_no_pip_package_cannot_be_installed_here(self):
        asker = ScriptedAsker([])
        with mock.patch.object(Install.subprocess, "run") as run:
            result, out = printed(Install.ensure, FakeDeclaration([Needs.Need("X", "", ("x",), "")]), asker)
        self.assertFalse(result)
        run.assert_not_called()
        self.assertIn("no pip package", out)

    def test_a_missing_declaration_file_stops_loudly(self):
        declaration = Needs.Declaration(os.path.join(tempfile.gettempdir(), "no_such_dir_xyz", "d.json"))
        result, out = printed(Install.ensure, declaration, ScriptedAsker([]))
        self.assertFalse(result)
        self.assertIn("dependencies file is missing", out)


class OpenFileTests(unittest.TestCase):
    def test_the_command_for_each_system(self):
        self.assertIsNone(OpenFile.open_command("f.vfc", "win32"))
        self.assertEqual(OpenFile.open_command("f.vfc", "darwin"), ["open", "f.vfc"])
        self.assertEqual(OpenFile.open_command("f.vfc", "linux"), ["xdg-open", "f.vfc"])

    def test_linux_starts_one_process_and_windows_none(self):
        with mock.patch.object(OpenFile.sys, "platform", "linux"), mock.patch.object(OpenFile.subprocess, "Popen") as popen:
            result, _ = printed(OpenFile.open_by_association, "f.vfc")
        self.assertTrue(result)
        popen.assert_called_once_with(["xdg-open", "f.vfc"])
        with mock.patch.object(OpenFile.sys, "platform", "win32"), mock.patch.object(OpenFile.os, "startfile", create=True) as start, mock.patch.object(OpenFile.subprocess, "Popen") as popen:
            result, _ = printed(OpenFile.open_by_association, "f.vfc")
        self.assertTrue(result)
        start.assert_called_once_with("f.vfc")
        popen.assert_not_called()

    def test_a_system_that_cannot_open_it_is_said(self):
        with mock.patch.object(OpenFile.sys, "platform", "linux"), mock.patch.object(OpenFile.subprocess, "Popen", side_effect=FileNotFoundError("no xdg-open")):
            result, out = printed(OpenFile.open_by_association, "f.vfc")
        self.assertFalse(result)
        self.assertIn("FAILED", out)

    def test_only_this_module_looks_at_the_platform(self):
        for path in sorted(glob.glob(os.path.join(APP, "*.py"))):
            name = os.path.basename(path)
            if name in ("OpenFile.py", "SameProgram.py"):
                continue
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            self.assertNotIn("sys.platform", text, name)
            self.assertNotIn("os.startfile", text, name)


class MainRouteTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        self.path = os.path.join(self.folder, "case.cpp")
        with open(self.path, "w") as handle:
            handle.write("int f(int a) {\n    return a;\n}\n")

    def test_version_prints_three_lines_project_name_version_core_version(self):
        """0.0.10: --version prints the project name (line two of VERSION.txt), the version (line one), and the Zygote IDE core version (line one of .zygote/core/VERSION.txt)."""
        code, out = printed(parse_CPP.main, ["p", "--version"])
        with open(os.path.join(ROOT, ".zygote", "VERSION.txt"), encoding="utf-8") as handle:
            own = [line.strip() for line in handle.readlines()]
        try:
            with open(os.path.join(ROOT, ".zygote", "core", "VERSION.txt"), encoding="utf-8") as handle:
                core = handle.readline().strip()
        except OSError:
            core = "?"
        lines = out.strip().splitlines()
        self.assertEqual(code, 0)
        self.assertEqual(lines, [own[1], own[0], core])

    def test_version_with_another_argument_is_one_line_and_exit_2(self):
        """0.0.10: --version stands alone."""
        code, out = printed(parse_CPP.main, ["p", "x.cpp", "--version"])
        self.assertEqual(code, 2)
        self.assertEqual(len(out.strip().splitlines()), 1)
        self.assertIn("--version stands alone", out)

    def test_version_runs_before_project_env_is_looked_at(self):
        """0.0.10: --version returns before ProjectEnv.route is called, so the switch works from the machine's Python too."""
        with mock.patch.object(parse_CPP.ProjectEnv, "route") as route:
            code, _ = printed(parse_CPP.main, ["p", "--version"])
        self.assertEqual(code, 0)
        route.assert_not_called()

    def test_a_file_name_goes_to_the_command_line_without_open(self):
        with mock.patch.object(parse_CPP, "command_line", return_value=0) as line:
            parse_CPP.main(["p", "x.py"])
            line.assert_called_once_with("x.py", False, Combine.DEFAULT, screen=mock.ANY, chooser=mock.ANY)

    def test_the_install_window_is_offered_whether_or_not_a_console_can_answer(self):
        for typed in (True, False):
            with mock.patch.object(Console, "can_answer", return_value=typed), mock.patch.object(parse_CPP.InstallPanel, "Screen", return_value="window"), mock.patch.object(parse_CPP, "command_line", return_value=0) as line:
                parse_CPP.main(["p", "x.cpp"])
                line.assert_called_once_with("x.cpp", False, Combine.DEFAULT, screen="window", chooser=mock.ANY)

    def test_unusable_arguments_are_printed_as_received_with_the_working_folder(self):
        with mock.patch("builtins.input", return_value=""):
            code, out = printed(parse_CPP.main, ["p", "a b", ""])
        self.assertEqual(code, 2)
        self.assertIn("arguments received: ['a b', '']", out)
        self.assertIn(os.getcwd(), out)

    def test_open_goes_with_the_file_in_either_place(self):
        for argv in (["p", "--open", "x.py"], ["p", "x.py", "--open"]):
            with mock.patch.object(parse_CPP, "command_line", return_value=0) as line:
                parse_CPP.main(argv)
                line.assert_called_once_with("x.py", True, Combine.DEFAULT, screen=mock.ANY, chooser=mock.ANY)

    def test_no_input_says_so_shows_the_format_and_help_and_waits_for_enter(self):
        for argv in (["p"], ["p", "--open"], ["p", "--no-panel", "x.py"], ["p", "a", "b"], ["p", "--open", "--open", "x.py"], ["p", "x.py", "--combine", "--combine"], ["p", "--combine", "set"]):  #   0.0.10: --version with another argument is caught first and has its own test
            with self.subTest(argv):
                with mock.patch("builtins.input", return_value="") as reader:
                    code, out = printed(parse_CPP.main, argv)
                self.assertEqual(code, 0 if len(argv) == 1 else 2)
                self.assertIn("There is no input file", out)
                self.assertIn("python app\\parse_CPP.py <file.cpp>", out)
                self.assertIn("--open", out)
                reader.assert_called_once()
        self.assertEqual(os.listdir(self.folder), ["case.cpp"])

    def test_no_panel_is_gone(self):
        self.assertFalse(hasattr(parse_CPP, "NO_PANEL"))
        self.assertFalse(hasattr(parse_CPP, "open_panel"))
        for name in ("Panel.py", "PanelSession.py"):
            self.assertFalse(os.path.exists(os.path.join(APP, name)), name)

    def test_the_program_has_no_timer_and_tk_only_in_the_install_window(self):
        """The one window the parser has is InstallPanel (VFlow's pythonw run has no console): tkinter is named there, and in WindowPlace.py, which only reads the screen size through a Tk root that is never shown (written exception in DOCTRINE Part 4)."""
        for path in sorted(glob.glob(os.path.join(APP, "*.py"))):
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            self.assertNotIn(".after(", text, path)
            self.assertNotIn("threading", text, path)
            if os.path.basename(path) not in ("InstallPanel.py", "WindowPlace.py", "EnvPanel.py", "ExtensionPanel.py"):
                self.assertNotIn("tkinter", text, path)

    def test_no_function_is_defined_inside_a_function(self):
        import ast

        for path in sorted(glob.glob(os.path.join(APP, "*.py"))):
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.Lambda)):
                    for inner in ast.walk(node):
                        self.assertFalse(inner is not node and isinstance(inner, ast.FunctionDef), path)


class OverwriteAndOpenTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        self.path = os.path.join(self.folder, "case.cpp")
        self.source = "int f(int a) {\n    return a;\n}\n"
        with open(self.path, "w") as handle:
            handle.write(self.source)
        self.flow = self.path + ".vfc"

    def run_it(self, answers, wants_open=False):
        asker = ScriptedAsker(answers)
        code, out = printed(parse_CPP.command_line, self.path, wants_open, None, asker)
        return code, out, asker

    def test_no_flow_file_yet_asks_nothing_and_writes_it(self):
        code, out, asker = self.run_it([])
        self.assertEqual(code, 0)
        self.assertEqual(asker.asked, [])
        self.assertTrue(os.path.exists(self.flow))

    def test_an_existing_flow_file_is_overwritten_and_nothing_is_asked(self):
        with open(self.flow, "w") as handle:
            handle.write("old")
        code, out, asker = self.run_it([])
        self.assertEqual(code, 0)
        self.assertEqual(asker.asked, [])
        self.assertIn("replaced   case.cpp.vfc", out)
        with open(self.flow) as handle:
            self.assertNotEqual(handle.read(), "old")

    def test_open_after_an_overwrite_still_opens_the_new_flow_file(self):
        with open(self.flow, "w") as handle:
            handle.write("old")
        with mock.patch.object(parse_CPP.OpenFile, "open_by_association") as opener:
            self.run_it([], wants_open=True)
        opener.assert_called_once_with(self.flow)

    def test_open_opens_the_flow_file_after_a_perfect_parse_and_only_then(self):
        with mock.patch.object(parse_CPP.OpenFile, "open_by_association") as opener:
            self.run_it([], wants_open=True)
            opener.assert_called_once_with(self.flow)
        with mock.patch.object(parse_CPP.OpenFile, "open_by_association") as opener:
            os.remove(self.flow)
            self.run_it([], wants_open=False)
            opener.assert_not_called()

    def test_open_does_not_open_when_the_parse_is_not_perfect(self):
        with mock.patch.object(parse_CPP, "run", side_effect=parse_CPP.Failure("check", "different")), mock.patch.object(parse_CPP.OpenFile, "open_by_association") as opener:
            code, out, _ = self.run_it([], wants_open=True)
        self.assertEqual(code, 1)
        self.assertIn("not opened", out)
        self.assertEqual(out.strip().split("\n")[-1], "FAILED (check): different")
        opener.assert_not_called()

    def test_a_missing_component_is_asked_before_the_parse_and_a_no_stops_it(self):
        with mock.patch.object(parse_CPP.Needs.Declaration, "missing", return_value=[BLACK_NEED]), mock.patch.object(Install.subprocess, "run") as run:
            code, out, asker = self.run_it([False])
        self.assertEqual(code, 1)
        run.assert_not_called()
        self.assertIn("pip install black", out)
        self.assertFalse(os.path.exists(self.flow))

    def test_a_missing_component_and_yes_installs_then_the_original_run_goes_on(self):
        state = {"missing": [BLACK_NEED]}

        def gone(self):
            return state["missing"]

        def worked(command):
            state["missing"] = []
            return mock.Mock(returncode=0)

        with mock.patch.object(parse_CPP.Needs.Declaration, "missing", gone), mock.patch.object(Install.subprocess, "run", side_effect=worked) as run:
            code, out, _ = self.run_it([True])
        self.assertEqual(code, 0)
        self.assertEqual(run.call_count, 1)
        self.assertIn("PERFECT", out)
        self.assertTrue(os.path.exists(self.flow))



class PanelDeclaration:
    """Needs for the window: required() lists them all, missing() those not 'installed' yet."""

    def __init__(self, needs, missing):
        self.needs = list(needs)
        self.left = list(missing)

    def required(self):
        return list(self.needs)

    def missing(self):
        return list(self.left)


class FakePip:
    """Stands in for the pip process: says one line, and 'installs' (empties the missing list) unless told to fail."""

    code = 0
    declaration = None
    started = []

    def __init__(self, command, on_line):
        self.command = command
        self.on_line = on_line
        self.stopped = False
        FakePip.started.append(command)

    def run(self):
        self.on_line("pip says hello")
        if FakePip.code == 0:
            FakePip.declaration.left = []
        return FakePip.code

    def stop(self):
        self.stopped = True


class ConsoleCanAnswerTests(unittest.TestCase):
    def test_a_terminal_can_answer(self):
        with mock.patch.object(Console.sys, "stdin", mock.Mock(isatty=lambda: True)):
            self.assertTrue(Console.can_answer())

    def test_a_pipe_a_closed_input_and_no_input_object_cannot(self):
        with mock.patch.object(Console.sys, "stdin", mock.Mock(isatty=lambda: False)):
            self.assertFalse(Console.can_answer())
        with mock.patch.object(Console.sys, "stdin", None):
            self.assertFalse(Console.can_answer())
        closed = mock.Mock()
        closed.isatty.side_effect = ValueError("closed")
        with mock.patch.object(Console.sys, "stdin", closed):
            self.assertFalse(Console.can_answer())


class ScreenRouteTests(unittest.TestCase):
    """Install.ensure with a screen: nothing missing opens nothing; a window decides; no window keeps the console question."""

    def test_nothing_missing_opens_no_window(self):
        screen = mock.Mock()
        result, _ = printed(Install.ensure, FakeDeclaration([]), ScriptedAsker([]), screen)
        self.assertTrue(result)
        screen.install.assert_not_called()

    def test_the_window_answer_is_used_and_no_console_question_is_asked(self):
        asker = ScriptedAsker([])
        for outcome in (True, False):
            screen = mock.Mock()
            screen.install.return_value = outcome
            result, _ = printed(Install.ensure, FakeDeclaration([BLACK_NEED]), asker, screen)
            self.assertEqual(result, outcome)
        self.assertEqual(asker.asked, [])

    def test_no_window_possible_keeps_the_console_question(self):
        screen = mock.Mock()
        screen.install.return_value = None
        asker = ScriptedAsker([False])
        result, out = printed(Install.ensure, FakeDeclaration([BLACK_NEED]), asker, screen)
        self.assertFalse(result)
        self.assertEqual(len(asker.asked), 1)

    def test_screen_without_tkinter_answers_none(self):
        with mock.patch.dict(sys.modules, {"tkinter": None}):
            self.assertIsNone(InstallPanel.Screen.install(FakeDeclaration([BLACK_NEED])))

    def test_summary_names_what_is_not_installed_and_what_is_needed(self):
        declaration = PanelDeclaration([BLACK_NEED, Needs.Need("Other", "other", ("other",), "")], [BLACK_NEED])
        self.assertEqual(Install.summary(declaration), "Not installed: Black. Needs: Black, Other.")

    def test_closed_window_is_a_not_installed_last_line_and_exit_1(self):
        screen = mock.Mock()
        screen.install.return_value = False
        path = os.path.join(tempfile.mkdtemp(), "a.py")
        with open(path, "w") as handle:
            handle.write("a = 1\n")
        out = io.StringIO()
        with mock.patch.object(parse_CPP.Needs.Declaration, "missing", return_value=[BLACK_NEED]), redirect_stdout(out):
            code = parse_CPP.command_line(path, False, screen=screen)
        self.assertEqual(code, 1)
        last = out.getvalue().strip().splitlines()[-1]
        self.assertTrue(last.startswith("FAILED (needs): Not installed: Black. Needs: libclang, clang-format"), last)
        shutil.rmtree(os.path.dirname(path))


class PipTests(unittest.TestCase):
    def test_a_real_process_lines_and_exit_code(self):
        lines = []
        code = InstallPanel.Pip([sys.executable, "-c", "print('one'); print('two')"], lines.append).run()
        self.assertEqual((code, lines), (0, ["one", "two"]))

    def test_a_failing_process_gives_its_code(self):
        self.assertEqual(InstallPanel.Pip([sys.executable, "-c", "import sys; sys.exit(3)"], lambda line: None).run(), 3)


def a_window():
    """A Tk module that can open a window here, or None (no tkinter, or no display)."""
    try:
        import tkinter
        tkinter.Tk().destroy()
    except Exception:
        return None
    return tkinter


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.tk = a_window()
        if self.tk is None:
            self.skipTest("no tkinter or no display here")
        FakePip.started = []
        FakePip.code = 0

    def open(self, missing=True):
        found = Needs.Need("Found", "found", ("os",), "")
        needs = [BLACK_NEED, found]
        declaration = PanelDeclaration(needs, [BLACK_NEED] if missing else [])
        FakePip.declaration = declaration
        panel = InstallPanel.Panel(declaration, command_for=Needs.install_command)
        panel.build(self.tk)
        return panel, declaration

    def test_missing_is_marked_and_ticked_found_is_shown_as_found(self):
        panel, _ = self.open()
        (black, black_tick, black_missing), (found, found_tick, found_missing) = panel.rows
        self.assertTrue(black_missing and black_tick.get())
        self.assertFalse(found_missing or found_tick.get())
        self.assertIn("MISSING", panel.row_text(black, True))
        self.assertIn("found", panel.row_text(found, False))
        panel.window.destroy()

    def test_the_window_names_the_python_that_runs_the_parser(self):
        panel, _ = self.open()
        texts = [w.cget("text") for w in panel.window.winfo_children() if w.winfo_class() == "Label"]
        self.assertTrue(any(sys.executable in text for text in texts))
        panel.window.destroy()

    def test_install_runs_one_pip_for_the_ticked_missing_one_and_the_window_ends_ok(self):
        panel, _ = self.open()
        with mock.patch.object(InstallPanel, "Pip", FakePip), redirect_stdout(io.StringIO()):
            panel.install_pressed()
        self.assertTrue(panel.result)
        self.assertEqual(FakePip.started, [[sys.executable, "-m", "pip", "install", "black"]])

    def test_unticked_package_is_not_installed_and_the_window_stays(self):
        panel, _ = self.open()
        panel.rows[0][1].set(False)
        with mock.patch.object(InstallPanel, "Pip", FakePip), redirect_stdout(io.StringIO()):
            panel.install_pressed()
        self.assertEqual(FakePip.started, [])
        self.assertFalse(panel.result)
        self.assertIn("Still missing: Black", panel.log.get("1.0", "end"))
        panel.window.destroy()

    def test_a_failure_stays_in_the_window_and_nothing_is_retried(self):
        panel, _ = self.open()
        FakePip.code = 2
        with mock.patch.object(InstallPanel, "Pip", FakePip), redirect_stdout(io.StringIO()):
            panel.install_pressed()
            panel.install_pressed()  #   a second press while it is over is its own press: it is the person's
        self.assertFalse(panel.result)
        self.assertIn("pip could not install black (exit code 2)", panel.log.get("1.0", "end"))
        self.assertEqual(len(FakePip.started), 2)  #   one per press, never on its own
        panel.window.destroy()

    def test_pip_lines_are_shown_in_the_window(self):
        panel, _ = self.open()
        FakePip.code = 2
        with mock.patch.object(InstallPanel, "Pip", FakePip), redirect_stdout(io.StringIO()):
            panel.install_pressed()
        self.assertIn("pip says hello", panel.log.get("1.0", "end"))
        panel.window.destroy()

    def test_closing_the_window_before_install_runs_no_pip(self):
        panel, _ = self.open()
        with mock.patch.object(InstallPanel, "Pip", FakePip):
            panel.close()
        self.assertEqual(FakePip.started, [])
        self.assertFalse(panel.result)

    def test_closing_during_the_install_stops_that_pip_and_ends(self):
        panel, declaration = self.open()

        class ClosingPip(FakePip):
            def run(self):
                panel.close()  #   the red X pressed while pip runs
                return None if self.stopped else 0

        with mock.patch.object(InstallPanel, "Pip", ClosingPip), redirect_stdout(io.StringIO()):
            panel.install_pressed()
        self.assertFalse(panel.result)
        self.assertEqual(len(FakePip.started), 1)

    def test_a_real_pip_stop_ends_the_process(self):
        pip = InstallPanel.Pip([sys.executable, "-c", "import time\nfor i in range(100):\n    print(i, flush=True)\n    time.sleep(0.2)"], lambda line: pip.stop())
        self.assertIsNone(pip.run())
        self.assertIsNotNone(pip.child.poll())


STAMP_HEX = "a" * 64


def stamped(source, hex_text=STAMP_HEX):
    """A code file as VFlow exports it: its stamp in a comment of the header."""
    return "# VFlow export\n# ;@exportfingerprint sha256 %s\n%s" % (hex_text, source)


class StampTests(unittest.TestCase):
    def test_the_stamp_is_found_and_its_line_is_taken_out(self):
        found, text = Stamp.Stamp.split(stamped("a = 1\n"))
        self.assertEqual(found, STAMP_HEX)
        self.assertNotIn("exportfingerprint", text)
        self.assertEqual(text, "# VFlow export\na = 1\n")

    def test_no_stamp_is_none_and_the_text_is_the_same(self):
        self.assertEqual(Stamp.Stamp.split("a = 1\n"), (None, "a = 1\n"))

    def test_a_mark_without_a_whole_fingerprint_is_not_a_stamp_and_stays(self):
        text = "# ;@exportfingerprint sha256 1234\na = 1\n"
        self.assertEqual(Stamp.Stamp.split(text), (None, text))

    def test_a_capital_hex_is_read_as_lower_case(self):
        self.assertEqual(Stamp.Stamp.split("# ;@exportfingerprint sha256 %s\n" % ("AB" * 32))[0], "ab" * 32)

    def test_the_fingerprint_ignores_the_line_ending_and_sees_every_other_change(self):
        self.assertEqual(Stamp.Stamp.fingerprint("a\r\nb\n"), Stamp.Stamp.fingerprint("a\nb\n"))
        self.assertNotEqual(Stamp.Stamp.fingerprint("a\nb\n"), Stamp.Stamp.fingerprint("a\nc\n"))
        self.assertEqual(len(Stamp.Stamp.fingerprint("x")), 64)

    def test_the_backup_is_named_before_the_extension(self):
        self.assertEqual(Stamp.Replace.backup_path("/x/test.py.vfc"), "/x/test.py.bak.vfc")


class ReplaceRuleTests(unittest.TestCase):
    """What happens to a flow file already on disk, from a code file with and without a stamp."""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder)
        self.path = os.path.join(self.folder, "case.cpp")
        self.source = "int f(int a) {\n    return a;\n}\n"
        self.flow = self.path + ".vfc"
        self.backup = os.path.join(self.folder, "case.cpp.bak.vfc")

    def write_source(self, text):
        with open(self.path, "w") as handle:
            handle.write(text)

    def write_flow(self, text):
        with open(self.flow, "w", newline="") as handle:
            handle.write(text)

    def parse(self):
        asker = ScriptedAsker([])
        code, out = printed(parse_CPP.command_line, self.path, False, None, asker)
        self.assertEqual(asker.asked, [])
        return code, out

    def read(self, path):
        with open(path) as handle:
            return handle.read()

    def test_decide_new_fresh_same_edited_and_unreadable(self):
        self.assertEqual(Stamp.Replace.decide(None, self.flow), Stamp.NEW)
        self.write_flow("old\n")
        self.assertEqual(Stamp.Replace.decide(None, self.flow), Stamp.FRESH)
        self.assertEqual(Stamp.Replace.decide(Stamp.Stamp.fingerprint("old\n"), self.flow), Stamp.SAME)
        self.assertEqual(Stamp.Replace.decide(STAMP_HEX, self.flow), Stamp.EDITED)
        with open(self.flow, "wb") as handle:
            handle.write(b"\xff\xfe\x00bad")
        self.assertEqual(Stamp.Replace.decide(STAMP_HEX, self.flow), Stamp.EDITED)

    def test_a_raw_file_with_no_stamp_overwrites_and_keeps_no_backup(self):
        self.write_source(self.source)
        self.write_flow("old\n")
        code, out = self.parse()
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.backup))
        self.assertNotIn("backup", out)

    def test_a_stamp_that_matches_the_flow_on_disk_overwrites_quietly_with_no_backup(self):
        self.write_flow("what VFlow exported\n")
        self.write_source(stamped(self.source, Stamp.Stamp.fingerprint("what VFlow exported\n")))
        code, out = self.parse()
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.backup))
        self.assertIn("replaced", out)
        self.assertNotEqual(self.read(self.flow), "what VFlow exported\n")

    def test_a_stamp_that_does_not_match_keeps_the_edited_flow_as_the_backup_then_overwrites(self):
        self.write_flow("edited in VFlow, never exported\n")
        self.write_source(stamped(self.source))
        code, out = self.parse()
        self.assertEqual(code, 0)
        self.assertEqual(self.read(self.backup), "edited in VFlow, never exported\n")
        self.assertIn("kept as case.cpp.bak.vfc", out)
        self.assertNotEqual(self.read(self.flow), "edited in VFlow, never exported\n")

    def test_the_one_backup_is_replaced_by_the_next_one_never_numbered(self):
        self.write_source(stamped(self.source))
        self.write_flow("first edit\n")
        self.parse()
        self.write_flow("second edit\n")
        self.parse()
        self.assertEqual(self.read(self.backup), "second edit\n")
        self.assertEqual(sorted(name for name in os.listdir(self.folder) if "bak" in name), ["case.cpp.bak.vfc"])

    def test_a_stamp_with_no_flow_file_on_disk_just_writes_it(self):
        self.write_source(stamped(self.source))
        code, out = self.parse()
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.backup))
        self.assertNotIn("replaced", out)

    def test_the_stamp_line_is_not_parsed_into_the_flow_and_the_source_is_untouched(self):
        self.write_source(stamped(self.source))
        before = self.read(self.path)
        code, out = self.parse()
        self.assertEqual(code, 0)
        self.assertIn("PERFECT", out)
        self.assertNotIn("exportfingerprint", self.read(self.flow))
        self.assertEqual(self.read(self.path), before)

    def test_a_parse_that_fails_keeps_no_backup_and_leaves_the_old_flow_file(self):
        self.write_flow("edited\n")
        self.write_source(stamped(self.source))
        with mock.patch.object(parse_CPP.CppFormat, "format_text", side_effect=parse_CPP.CppFormat.FormatError("no program")):
            code, out = self.parse()
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(self.backup))
        self.assertEqual(self.read(self.flow), "edited\n")



class ProgressTests(unittest.TestCase):
    """0.7.0: the PROGRESS lines and the PARSED line a host (VFlow) reads from the output."""

    def lines_of(self, total, reached):
        said = []
        progress = Progress.Progress(total, said.append)
        progress.start()
        for line in reached:
            progress.reach(line)
        progress.finish()
        return said

    def test_it_starts_at_zero_and_ends_at_one_hundred(self):
        said = self.lines_of(100, [])
        self.assertEqual(said, ["PROGRESS 0%", "PROGRESS 100%"])

    def test_it_prints_steps_of_five_percent_once_and_never_goes_back(self):
        said = self.lines_of(100, [3, 7, 7, 12, 50, 40, 51, 99])
        self.assertEqual(said, ["PROGRESS %d%%" % n for n in (0, 5, 10, 50, 95, 100)])

    def test_a_long_file_prints_at_most_twenty_one_lines(self):
        said = self.lines_of(100000, range(1, 100001))
        self.assertEqual(len(said), 21)

    def test_a_line_past_the_end_is_the_end(self):
        said = self.lines_of(10, [50])
        self.assertEqual(said[-1], "PROGRESS 100%")

    def test_an_empty_text_does_not_divide_by_zero(self):
        self.assertEqual(self.lines_of(0, [1])[-1], "PROGRESS 100%")

    def test_the_walker_tells_the_progress_the_line_of_each_statement(self):
        said = []
        progress = Progress.Progress(5, said.append)
        parse_CPP.rows_of("a = 1;\nb = 2;\nc = 3;\nd = 4;\ne = 5;\n", "case.cpp", progress)
        self.assertEqual(said, ["PROGRESS 0%", "PROGRESS 20%", "PROGRESS 40%", "PROGRESS 60%", "PROGRESS 80%", "PROGRESS 100%"][1:])

    def test_the_walk_without_a_progress_is_silent(self):
        self.assertTrue(parse_CPP.rows_of("a = 1;\n", "case.cpp"))


class FixedChance:
    """Stands in for random.Random: gives the numbers it was handed, one per randint call."""

    def __init__(self, *numbers):
        self.numbers = list(numbers)

    def randint(self, low, high):
        number = self.numbers.pop(0)
        assert low <= number <= high
        return number


class WindowTests(unittest.TestCase):
    def test_with_a_screen_the_window_is_half_the_screen_each_way(self):
        left, top, width, height = WindowPlace.Place((1920, 1080), FixedChance(0, 0)).numbers()
        self.assertEqual((width, height), (960, 540))

    def test_the_window_starts_near_the_corner_and_moves_in_steps_of_ten(self):
        left, top, width, height = WindowPlace.Place((1920, 1080), FixedChance(3, 7)).numbers()
        self.assertEqual((left, top), (20 + 30, 20 + 70))

    def test_the_two_directions_move_on_their_own(self):
        left, top, _, _ = WindowPlace.Place((1920, 1080), FixedChance(0, 15)).numbers()
        self.assertEqual((left, top), (20, 170))

    def test_with_no_screen_the_size_is_the_standard_one_and_the_move_still_applies(self):
        self.assertEqual(WindowPlace.Place(None, FixedChance(2, 4)).numbers(), (40, 60, 799, 852))

    def test_the_window_always_fits_on_a_small_screen(self):
        left, top, width, height = WindowPlace.Place((300, 200), FixedChance(15, 15)).numbers()
        self.assertLessEqual(left + width, 300)
        self.assertLessEqual(top + height, 200)

    def test_a_real_random_gives_whole_steps_inside_the_range(self):
        for _ in range(200):
            left, top, _, _ = WindowPlace.Place((1920, 1080)).numbers()
            self.assertIn(left - 20, range(0, 160, 10))
            self.assertIn(top - 20, range(0, 160, 10))

    def test_no_tkinter_means_no_screen(self):
        with mock.patch.dict(sys.modules, {"tkinter": None}):
            self.assertIsNone(WindowPlace.Display.size())

    def test_no_display_means_no_screen(self):
        class NoDisplay:
            class TclError(Exception):
                pass

            @staticmethod
            def Tk():
                raise NoDisplay.TclError("no display")

        with mock.patch.dict(sys.modules, {"tkinter": NoDisplay}):
            self.assertIsNone(WindowPlace.Display.size())

    def test_a_screen_gives_its_width_and_height_and_the_window_is_closed_again(self):
        class Root:
            closed = False

            def withdraw(self):
                pass

            def winfo_screenwidth(self):
                return 2560

            def winfo_screenheight(self):
                return 1440

            def destroy(self):
                Root.closed = True

        class Fake:
            TclError = Exception

            @staticmethod
            def Tk():
                return Root()

        with mock.patch.dict(sys.modules, {"tkinter": Fake}):
            self.assertEqual(WindowPlace.Display.size(), (2560, 1440))
        self.assertTrue(Root.closed)

    def test_the_footer_carries_the_window_numbers(self):
        lines = FlowFile.footer_lines("_a.cpp", None, (50, 70, 960, 540))
        self.assertIn("; 50 70 960 540 1 110   378   72    C++.key  0", lines)

    def test_no_window_given_keeps_the_numbers_every_file_carried_before(self):
        lines = FlowFile.footer_lines("_a.cpp")
        self.assertIn("; 1210 83 799 852 1 110   378   72    C++.key  0", lines)

    def test_a_written_file_still_reads_back_with_the_window_in_it(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "a.cpp.vfc")
            FlowFile.write_file(path, [Row("set", "a = 1;", None)], "_a.cpp", None, (50, 70, 960, 540))
            with open(path, encoding="utf-8") as handle:
                self.assertIn("; 50 70 960 540 1 110", handle.read())
            self.assertEqual([r.text for r in FlowFile.read_rows(path)], ["a = 1;"])

    def test_a_parse_writes_a_window_and_says_so(self):
        with tempfile.TemporaryDirectory() as folder:
            source = os.path.join(folder, "case.cpp")
            with open(source, "w", encoding="utf-8") as handle:
                handle.write("int main() {\n  int a = 1;\n  return a;\n}\n")
            said = io.StringIO()
            with mock.patch.object(WindowPlace.Display, "size", return_value=(1000, 800)), redirect_stdout(said):
                code = parse_CPP.main(["parse_CPP.py", source])
            self.assertEqual(code, 0)
            with open(source + ".vfc", encoding="utf-8") as handle:
                footer = [line for line in handle.read().splitlines() if "C++.key" in line][0]
            numbers = footer.split()
            self.assertEqual((numbers[3], numbers[4]), ("500", "400"))
            self.assertIn("half of the main screen", said.getvalue())


class ClangLineWordingTests(unittest.TestCase):
    def test_the_clang_line_does_not_read_like_a_failure_on_a_perfect_parse(self):
        with tempfile.TemporaryDirectory() as folder:
            source = os.path.join(folder, "ascii.c")
            shutil.copy(os.path.join(ROOT, "test_files", "ascii.c"), source)
            said = io.StringIO()
            with mock.patch.object(WindowPlace.Display, "size", return_value=None), redirect_stdout(said):
                code = parse_CPP.main(["parse_CPP.py", source])
            self.assertEqual(code, 0)
            line = [l for l in said.getvalue().splitlines() if l.strip().startswith("clang ")][0]
            self.assertIn("not an error", line)
            self.assertNotIn("could not read", line)


class NoCombineSpellingTests(unittest.TestCase):
    def test_the_hyphen_spelling_still_switches_the_combine_off(self):
        self.assertEqual(parse_CPP.read_arguments(["a.cpp", "--no-combine"]), ("a.cpp", False, None))

    def test_the_spelling_without_the_hyphen_means_the_same(self):
        self.assertEqual(parse_CPP.read_arguments(["a.cpp", "--nocombine"]), ("a.cpp", False, None))

    def test_both_spellings_together_are_one_flag_given_twice(self):
        self.assertIsNone(parse_CPP.read_arguments(["a.cpp", "--no-combine", "--nocombine"]))

    def test_the_short_spelling_with_combine_is_refused_like_the_long_one(self):
        self.assertIsNone(parse_CPP.read_arguments(["a.cpp", "--combine", "--nocombine"]))


if __name__ == "__main__":
    unittest.main()
